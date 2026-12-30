"""Select only feedback actually addressed to or used by this question."""

from uuid import UUID

from sqlalchemy import text

from .baseline_contracts import Scope
from .baseline_store import StoreError, digest
from .investigation_memory_store import current_material_pointers
from .investigation_task_feedback import _applies
from .investigation_task_memory import _original
from .investigation_war_room_contracts import (
    FeedbackChange,
    FeedbackReview,
    RecheckWork,
)
from .investigation_war_room_options import catalog_answers


async def _checked(store, cid, question, candidates):
    """Recover the exact packet, even after its candidate has become stale."""
    from .investigation_candidate_sources import load_candidate
    from .investigation_context import read_context

    answer = question.current_answer
    if answer and answer.confirmation:
        packet = await read_context(
            store, cid, answer.confirmation.prepared_artifact_id
        )
        sources = [
            s
            for s in packet.sources.values()
            if s.get("question_id") == str(question.question_id)
            and s.get("version") == answer.confirmation.version
        ]
        if len(sources) != 1:
            raise StoreError("memory_candidate_invalid")
        source = sources[0]
    elif not answer:
        target = next((s for v, s in candidates if v == question.version), None)
        if target is None:
            return None
        review, _, _, packet = await load_candidate(
            store, cid, target, question.question_id
        )
        source = packet.sources[review.question]
    else:
        return set()
    return {
        UUID(row["revision_id"])
        for row in source.get("task_feedback", [])
        if row["reason"] == "task_feedback" and row["packets"]
    }


async def review_basis(store, case, state, q, candidates, prior, *, lock, reviews=None):
    from .human_task_service import _question_sources

    scope = q.origin.scope
    if (
        not scope
        or q.pending_inflow_sequences
        or q.pending_revision_sequences
        or q.last_recheck_sequence
    ):
        return None
    cid = state.case_id
    # Compare only the effective revision, retaining the immutable pointers for inspection.
    rows = (
        await store.db.execute(
            text("""
        SELECT r.task_id,r.id,r.revision,t.current_revision_id,r.source_refs,r.result_scope,
               encode(sha256(convert_to(socai2.task_feedback_signature(to_jsonb(r))::text,
                                        'UTF8')), 'hex') AS signature
        FROM socai2.tasks t JOIN socai2.task_revisions r
          ON r.tenant_id=t.tenant_id AND r.case_id=t.case_id AND r.task_id=t.id
        WHERE t.tenant_id=:tenant AND t.case_id=:cid ORDER BY r.task_id,r.revision
    """),
            {"tenant": store.tenant_id, "cid": cid},
        )
    ).all()
    if not rows:
        return None
    by_revision = {r.id: r for r in rows}
    current = {r.task_id: r for r in rows if r.id == r.current_revision_id}
    origins = await _question_sources(store, cid, list(current))
    # Only a continuous sequence of reviews inherits the original delegations.
    # A later independent answer must not pick up arbitrary old question versions.
    versions = {q.version}
    if prior:
        versions.update(
            prior.get("origin_versions", [prior["work"]["question_version"]])
        )
    elif q.current_answer and q.current_answer.confirmation:
        versions.add(q.current_answer.confirmation.version)
    direct = {
        tid
        for tid, link in origins.items()
        if link["origin_question_id"] == q.question_id
        and link["origin_question_version"] in versions
    }
    if not direct and not q.current_answer and not candidates:
        return None
    context, catalog, _ = await _original(store, state, q)
    withdrawn = {}
    ready = True
    if prior is not None:
        checked = {UUID(rid) for rid in prior["effective"]}
        for rid in prior.get("withdrawals", []):
            row = by_revision.get(UUID(rid))
            if row is None:
                raise StoreError("memory_recheck_link")
            withdrawn[row.task_id] = row
    else:
        checked = await _checked(store, cid, q, candidates)
        if checked is None:
            ready, checked = False, set()
        if q.origin.source_kind == "catalog":
            answer = (await catalog_answers(store, catalog)).get(q.origin.question_key)
            if answer:
                checked.update(
                    ref.id
                    for ref in answer.evidence_refs
                    if ref.type == "task_revision" and ref.role == "human_statement"
                )
    # A second question can depend on the same revision through a cited task.
    # Local reviews already froze their dependency set. Do not re-add a withdrawn
    # revision just because its old pointer is still present in the citing task.
    reviewed = set(checked)
    references = set(checked) if prior is None else set()
    for tid in direct:
        row = current[tid]
        if row.signature:
            declared = Scope.model_validate(row.result_scope)
            if _applies(declared, scope, set(declared.alert_ids), context):
                references.add(row.id)
    for rid in references:
        if rid not in by_revision:
            raise StoreError("memory_recheck_link")
        checked.update(
            UUID(ref["id"])
            for ref in by_revision[rid].source_refs
            if ref["type"] == "task_revision"
        )
    baseline = {r.task_id: r for r in rows if r.id in checked}
    if not checked <= by_revision.keys() or not baseline.keys() <= current.keys():
        raise StoreError("memory_recheck_link")
    if not baseline and not direct and not withdrawn:
        return None
    pointers = dict(await current_material_pointers(store, cid, lock=lock))
    members = set(scope.alert_ids)
    if not members <= pointers.keys() or (
        scope.kind == "whole_case" and members != pointers.keys()
    ):
        return None
    materials = {aid: pointers[aid] for aid in members}
    # The existing material review path owns replacement and inflow checks.
    if materials != {
        a.alert_id: a.material_id for a in catalog.alerts if a.alert_id in members
    }:
        return None
    changes, effective, signatures = [], [], {}
    previous_feedback = {r.task_id for r in rows if r.signature}
    withdrawals = []
    for tid in sorted(direct | baseline.keys() | withdrawn.keys()):
        row, old = current[tid], baseline.get(tid)
        signature = row.signature
        if signature:
            declared = Scope.model_validate(row.result_scope)
            if not _applies(declared, scope, set(declared.alert_ids), context):
                signature = None
        if signature:
            effective.append(row.id)
        signatures[str(tid)] = signature
        same = signature == (old.signature if old else None)
        previous = old if old and old.id in reviewed else withdrawn.get(tid)
        if not signature and (old or tid in withdrawn):
            withdrawals.append(str(withdrawn[tid].id if tid in withdrawn else row.id))
        if reviews is not None:
            if not signature:
                if tid in withdrawn:
                    reason = "withdrawal_checked"
                elif row.signature:
                    reason = "outside_scope"
                elif tid in previous_feedback:
                    reason = "withdrawn"
                else:
                    reason = "awaiting_feedback"
            elif not previous or tid in withdrawn:
                reason = "added"
            elif not same:
                reason = "changed"
            elif not q.current_answer:
                reason = "candidate_checked"
            else:
                reason = "checked" if row.id == previous.id else "unchanged"
            reviews.append(
                FeedbackReview(
                    task_id=tid,
                    task_revision_id=row.id,
                    revision=row.revision,
                    checked=reason
                    in {
                        "checked",
                        "candidate_checked",
                        "unchanged",
                        "withdrawal_checked",
                    },
                    reason=reason,
                    checked_revision_id=previous.id if previous else None,
                    answer_sequence=q.current_answer.sequence
                    if previous and q.current_answer
                    else None,
                )
            )
        if same:
            continue
        changes.append(
            FeedbackChange(
                task_id=tid,
                previous_revision_id=old.id if old else None,
                task_revision_id=row.id,
                change="withdrawn" if not signature else "changed" if old else "added",
            )
        )
    if not changes or not ready:
        return None
    work = RecheckWork(
        work_id=None,
        question_id=q.question_id,
        question_version=q.version,
        scope_revision=case["scope_revision"],
        answer_sequence=q.current_answer.sequence if q.current_answer else None,
        materials=materials,
        feedback=changes,
        basis_digest="",
        state="available",
    )
    fingerprint = digest(
        {
            "case": str(cid),
            "question": work.model_dump(mode="json", exclude={"feedback"}),
            "feedback": signatures,
        }
    )
    return work.model_copy(update={"basis_digest": fingerprint}), {
        "effective": list(map(str, effective)),
        "origin_versions": sorted(versions),
        "withdrawals": withdrawals,
    }
