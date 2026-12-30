"""Atomic append and point-in-time reads of the Case's own memory changes."""

import hashlib
from collections.abc import Callable
from uuid import UUID, uuid5

from pydantic import ValidationError
from sqlalchemy import and_, select, text
from sqlalchemy.exc import IntegrityError

from app.models.socai2 import AlertMaterials

from .baseline_context import reference
from .baseline_store import ACT, CA, A, F, StoreError, digest, encoded
from .case_allocation_contracts import CaseAllocationReceipt
from .case_service import USERS
from .investigation_catalog import build_catalog
from .investigation_confirmation import confirmation_command, validate_confirmation
from .investigation_direction_review import validate_basis
from .investigation_memory import (
    _question,
    active_fields,
    answer_fields,
    apply_change,
    prepare_change,
    prepare_inflow,
    prepare_revision,
)
from .investigation_memory_contracts import (
    AnswerVersion,
    Assignment,
    AssignQuestion,
    CaseMembership,
    CaseMemory,
    ConfirmCandidate,
    FeedbackDependency,
    IncidentInflow,
    IncomingMember,
    MaterialRevision,
    MemoryChange,
    MemoryReceipt,
    OpenHumanQuestion,
    QuestionOpened,
    ReviewDirections,
)
from .investigation_memory_events import (
    ACTION,
    INVALID,
    SCHEMA,
    append_event,
    checked_record,
    entries,
    event_record,
    source_identity,
)
from .investigation_recheck import material_digest
from .investigation_revision import find_revisions


def _decode(row) -> MemoryChange:
    content = row["content_json"]
    if row["material_state"] != "complete" or not isinstance(content, dict):
        raise StoreError("memory_history_invalid")
    body = encoded(content)
    if (
        row["size_bytes"] != len(body)
        or row["sha256"] != hashlib.sha256(body).hexdigest()
    ):
        raise StoreError("memory_history_invalid")
    try:
        change = MemoryChange.model_validate(content)
    except ValidationError:
        raise StoreError("memory_history_invalid") from None
    if (
        change.payload.actor_id != row["created_by"]
        or change.payload.recorded_at != row["captured_at"]
    ):
        raise StoreError("memory_history_invalid")
    return change


async def read_memory(
    store,
    case_id: UUID,
    sequence: int | None = None,
    *,
    on_change: Callable[[CaseMemory, MemoryChange], None] | None = None,
) -> CaseMemory:
    if sequence is not None and (
        type(sequence) is not int or not 1 <= sequence < 2**63
    ):
        raise StoreError("invalid_memory_sequence", 422)
    state = CaseMemory(case_id=case_id)
    await _replay(store, state, sequence, on_change)
    return state


async def _replay(store, state, sequence=None, on_change=None, *, progress=None):
    case_id = state.case_id
    rows = await entries(store, case_id, sequence)
    scopes, contexts = {}, {}
    head, pending = None, []
    first_assignment = None
    async for row in rows.mappings():
        if progress is not None:
            progress["sequence"] = state.sequence + 1
        head = row["last_sequence"]
        if row["version"] != head or not row["id"]:
            raise StoreError(INVALID)
        if head is None and progress is None:
            raise StoreError("memory_migration_required")
        change = _decode(row)
        # A complete import must include both events of a manual registration.
        # A historical prefix, or the writer between these two appends, may
        # legitimately stop at the opening event.
        if progress is not None:
            item = change.payload
            if first_assignment is not None and (
                not isinstance(item, Assignment)
                or (row["operation_id"], item.question_id, item.actor_id, item.assignee_id)
                != first_assignment
            ):
                raise StoreError(INVALID)
            first_assignment = None
            if isinstance(item, QuestionOpened) and item.operation_key is not None:
                first_assignment = (
                    uuid5(item.operation_key, "war-room-first-assignment"),
                    item.question_id, item.actor_id, item.first_assignee_id,
                )
        apply_change(state, change)
        record = checked_record(store, state, change, row, _sources(change.payload))
        if head is None:
            if row["event"] is not None:
                raise StoreError(INVALID)
            await _verify_legacy_sources(store, change)
            pending.append((change, record))
        elif (
            row["event"] != record or row["event_time"] != change.payload.recorded_at
            or head < state.sequence
        ):
            raise StoreError(INVALID)
        if isinstance(change.payload, QuestionOpened) and change.payload.source_kind != "catalog":
            from .investigation_first_check import BOUND

            qid = change.payload.question_id
            receipt = await store.receipt(case_id, qid, BOUND)
            if receipt is not None:
                scopes.setdefault(receipt["sequence"], []).append((qid, receipt))
        for qid, receipt in scopes.pop(state.sequence, ()):
            from .investigation_first_check import restore_manual_scope

            await restore_manual_scope(store, state, qid, receipt, contexts)
        if on_change is not None:
            on_change(state, change)
    if progress is not None:
        progress["sequence"] = state.sequence + 1
        if first_assignment is not None:
            raise StoreError(INVALID)
    if head is not None and state.sequence != min(sequence or head, head):
        raise StoreError(INVALID)
    if sequence is None and scopes:
        raise StoreError(INVALID)
    if sequence is not None and state.sequence != sequence:
        raise StoreError("memory_sequence_not_found", 404)
    # No partial visibility, even to the rest of the importing transaction.
    for change, record in pending:
        progress["sequence"] = change.payload.sequence
        await append_event(store, state, change, record)
    return "migrated" if pending else "verified"


async def _verify_legacy_sources(store, change):
    """Verify ownership of old immutable references without requiring current pointers."""
    item = change.payload
    artifacts = {UUID(ref["id"]) for ref in _sources(item) if ref["type"] == "artifact"}
    if artifacts:
        found = await store.db.execute(select(F.c.id).where(*store.where(
            F, F.c.case_id == change.case_id, F.c.id.in_(artifacts)
        )))
        if set(found.scalars()) != artifacts:
            raise StoreError(INVALID)
    if isinstance(item, QuestionOpened) and item.run_id is not None:
        from .investigation_memory import _source

        _, _, original = await _source(
            store, change.case_id, item.run_id, item.context_artifact_id, item.question_key
        )
        if (original.scope, original.source_path, original.text, original.evidence_requirements) != (
            item.scope, item.source_path, item.text, item.evidence_requirements
        ):
            raise StoreError(INVALID)
    members = []
    if isinstance(item, AnswerVersion):
        members = [(r.material_id, r.alert_id, r.revision) for r in answer_fields(item)]
    if isinstance(item, (IncidentInflow, CaseMembership)):
        members = [(r.material_id, r.alert_id, r.revision) for r in item.added if r.material_id]
    if isinstance(item, MaterialRevision):
        members = [(c.material_id, c.previous.alert_id, c.revision)
                   for c in item.changes if c.material_id]
    if members:
        m = AlertMaterials.__table__
        found = await store.db.execute(select(m.c.id, m.c.alert_id, m.c.revision).where(
            *store.where(m, m.c.id.in_([v[0] for v in members]))
        ))
        if set(found) != set(members):
            raise StoreError(INVALID)


async def _migrate(store, state, progress):
    await store.case(state.case_id)
    result = await _replay(store, state, progress=progress)
    return {"state": result, "sequence": state.sequence}


async def migrate_memory(store, case_id):
    """Run after 140 with the same writer/tenant transaction as a command."""
    return await _migrate(store, CaseMemory(case_id=case_id), {})


async def migrate_tenant_memory(store):
    """Report the offending Case and first failing position to the local operator."""
    ids = select(F.c.case_id).where(*store.where(F, F.c.case_id.is_not(None),
        F.c.schema_version == SCHEMA)).union(select(ACT.c.subject_case_id).where(
            *store.where(ACT, ACT.c.action == ACTION))).order_by("case_id")
    report = {}
    for cid in (await store.db.execute(ids)).scalars().all():
        state = CaseMemory(case_id=cid)
        progress = {"sequence": 1}
        try:
            async with store.db.begin_nested():
                report[cid] = await _migrate(store, state, progress)
        except (StoreError, IntegrityError, KeyError, ValueError, TypeError) as error:
            report[cid] = {"state": "rejected", "sequence": progress["sequence"],
                           "code": getattr(error, "code", None) or INVALID}
    return report


def _sources(item):
    if isinstance(item, MaterialRevision):
        # The replacement may even lack this field. Keep its pointer in the
        # change record, without granting it the prior field's evidence role.
        return [
            reference(
                "alert_material",
                c.previous.material_id,
                c.previous.role,
                c.previous.path,
            )
            for c in item.changes
        ]
    if isinstance(item, (IncidentInflow, CaseMembership)):
        return [
            reference("alert_material", member.material_id, "observation")
            for member in item.added
            if member.material_id is not None
        ]
    if isinstance(item, QuestionOpened):
        if item.context_artifact_id is None:
            return []
        return [reference("artifact", item.context_artifact_id, "execution_receipt")]
    if isinstance(item, AnswerVersion):
        refs = [
            reference("alert_material", ref.material_id, ref.role, ref.path)
            for ref in answer_fields(item)
        ]
        if item.confirmation:
            info = item.confirmation
            refs.extend(
                reference("artifact", identity, "execution_receipt")
                for identity in (
                    info.source.analysis_id,
                    info.prepared_artifact_id,
                    info.result_artifact_id,
                )
            )
        if item.direction_review:
            basis = item.direction_review.basis
            refs.extend(
                reference("artifact", identity, "execution_receipt")
                for identity in (basis.prepared_artifact_id, basis.result_artifact_id)
            )
        if item.recheck:
            refs.append(
                reference(
                    "artifact", item.recheck.context_artifact_id, "execution_receipt"
                )
            )
        return refs
    return []


async def _save_change(store, state, identity, change: MemoryChange, **command) -> None:
    apply_change(state, change)
    refs = _sources(change.payload)
    content = change.model_dump(mode="json")
    record = event_record(store.tenant_id, state, change, identity, refs, content, **command)
    await store.save_input_artifact(
        change.case_id,
        None,
        identity,
        content,
        kind="source_snapshot",
        schema=SCHEMA,
        captured_at=change.payload.recorded_at,
        refs=refs,
        actor_id=change.payload.actor_id,
    )
    await append_event(store, state, change, record)


async def _incoming_members(store, ids: list[UUID]) -> list[IncomingMember]:
    # An alert without an original still creates a gap. Do not load raw content
    # here or substitute a different revision on a later historical read.
    material = AlertMaterials.__table__
    query = (
        select(
            A.c.id.label("alert_id"),
            material.c.id.label("material_id"),
            material.c.revision,
        )
        .select_from(
            A.outerjoin(
                material,
                and_(
                    material.c.tenant_id == A.c.tenant_id,
                    material.c.alert_id == A.c.id,
                    material.c.id == A.c.latest_material_id,
                ),
            )
        )
        .where(*store.where(A, A.c.id.in_(ids)))
        .order_by(A.c.id)
    )
    rows = (await store.db.execute(query)).mappings().all()
    if len(rows) != len(ids):
        raise StoreError("memory_inflow_member_missing")
    return [IncomingMember.model_validate(row) for row in rows]


async def _affected_feedback(store, cid, question_ids, removed):
    """Keep the actual revision at the time of the delta, never the task body."""
    from .human_task_service import _question_sources

    rows = (await store.db.execute(text("""
        SELECT v.task_id,v.id,
          v.result_scope->>'kind'='whole_case' OR
          v.result_scope->'alert_ids' ?| CAST(:removed AS text[]) AS affected
        FROM socai2.tasks t JOIN socai2.task_revisions v
          ON v.tenant_id=t.tenant_id AND v.case_id=t.case_id AND v.task_id=t.id AND v.id=t.current_revision_id
        WHERE t.tenant_id=:t AND t.case_id=:cid AND v.state='completed' AND btrim(v.result_text)<>''
        ORDER BY v.task_id
    """), {"t": store.tenant_id, "cid": cid, "removed": list(map(str, removed))})).all()
    targets = await _question_sources(store, cid, [r.task_id for r in rows])
    result = []
    for row in rows:
        origin = targets.get(row.task_id, {})
        qid = origin.get("origin_question_id")
        if row.affected or qid in question_ids:
            result.append(FeedbackDependency(task_id=row.task_id, task_revision_id=row.id,
                question_id=qid, origin_question_version=origin.get("origin_question_version")))
    return result


async def append_member_changes(
    store, receipt: CaseAllocationReceipt, incident_id: UUID | None, actor, removals
) -> None:
    """One event per affected Case, including a move's separate source chain."""
    additions = {a.case_id: a.added_alert_ids for a in receipt.allocations if a.added_alert_ids and not a.created}
    for cid in sorted(additions.keys() | removals.keys()):
        state = await read_memory(store, cid)
        removed = removals.get(cid, [])
        common = {
            "sequence": state.sequence + 1,
            "actor_id": actor.user_id,
            "recorded_at": await store.now(),
            "operation_key": receipt.operation_key,
            "scope_revision": (await store.case(cid))["scope_revision"],
            "added": await _incoming_members(store, additions[cid]) if cid in additions else [],
            "feedback": [],
        }
        if incident_id is not None:
            source = actor.snapshot()
            item = IncidentInflow(**common, incident_id=incident_id,
                service_name=source["service_name"], service_version=source["service_version"])
        else:
            item = CaseMembership(**common, removed_alert_ids=removed)
        change = prepare_inflow(state, item)
        item.feedback.extend(await _affected_feedback(store, cid, change.affected_question_ids, removed))
        if state.questions or item.feedback:
            await _save_change(store, state, source_identity(cid, item), change)


async def refresh_revisions(store, case_id, actor) -> None:
    """Reconcile prior citations independently of allocation and model scheduling."""
    # Leave cases without investigation memory off the write-lock path.
    registered = await store.one(
        select(F.c.id)
        .where(
            *store.where(
                F,
                F.c.case_id == case_id,
                F.c.run_id.is_(None),
                F.c.kind == "source_snapshot",
                F.c.schema_version == SCHEMA,
            )
        )
        .limit(1)
    )
    if (
        registered is None
        or (await store.case(case_id))["handling_status"] == "resolved"
    ):
        return
    state = await read_memory(store, case_id)
    changes = await find_revisions(
        store, (ref for q in state.questions for ref in active_fields(q))
    )
    if not changes:
        return
    source = actor.snapshot()
    item = MaterialRevision(
        sequence=state.sequence + 1,
        recorded_at=await store.now(),
        service_name=source["service_name"],
        service_version=source["service_version"],
        changes=changes,
    )
    identity = uuid5(case_id, f"{SCHEMA}:material-revision:{item.sequence}")
    await _save_change(store, state, identity, prepare_revision(state, item))


async def _verify_current_basis(store, case_id, revision, review):
    if revision != review.scope_revision:
        raise StoreError("memory_recheck_scope")
    if not await current_materials_match(store, case_id, review.material_digest):
        raise StoreError("memory_recheck_material")


async def current_materials_match(store, case_id, expected_digest, *, lock=True):
    return material_digest(await current_material_pointers(store, case_id, lock=lock)) == expected_digest


async def current_material_pointers(store, case_id, *, lock):
    # The Case lock protects membership. Lock the selected alert pointers too,
    # so a material replacement cannot commit between validation and append.
    query = (
        select(A.c.id, A.c.latest_material_id)
        .join(CA, and_(CA.c.alert_id == A.c.id, CA.c.tenant_id == A.c.tenant_id))
        .where(*store.where(CA, CA.c.case_id == case_id))
        .order_by(A.c.id)
    )
    if lock:
        query = query.with_for_update(read=True, of=A)
    return (await store.db.execute(query)).all()


async def current_disputes(store, case, state, source, question_id, *, lock):
    """Read the frozen source. On submission lock the current material pointers too."""
    from .investigation_dispute_sources import load_disputes

    if case["handling_status"] == "resolved":
        raise StoreError("resolved_case_memory_read_only")
    question = next((q for q in state.questions if q.question_id == question_id), None)
    if question is None:
        raise StoreError("memory_question_not_found", 404)
    basis, packet = await load_disputes(store, state.case_id, source, question_id)
    validate_basis(state, question, basis)
    origin = question.origin
    if (
        basis.source != source
        or basis.sequence != packet.sequence
        or basis.prepared_artifact_id != packet.artifact_id
        or packet.case_id != state.case_id
        or packet.scope_revision != case["scope_revision"]
        or packet.context_artifact_id != origin.context_artifact_id
        or packet.run_id != origin.run_id
    ):
        raise StoreError("memory_dispute_stale")
    original_id, original = await store.read_context_record(
        state.case_id, origin.run_id
    )
    if original_id != origin.context_artifact_id:
        raise StoreError("memory_context_changed")
    catalog = build_catalog(origin.run_id, original_id, original)
    pointers = material_digest((a.alert_id, a.material_id) for a in catalog.alerts)
    if not await current_materials_match(store, state.case_id, pointers, lock=lock):
        raise StoreError("memory_material_changed")
    return basis


async def open_human_question(store, case_id, command, actor) -> tuple[MemoryReceipt, int]:
    """The transaction owns the Case lock through both writes and the first-check marker."""
    from .investigation_question_work import register_question

    if not isinstance(command, OpenHumanQuestion):
        raise StoreError("invalid_memory_command", 422)
    await store.case(case_id)
    command = command.model_copy(update={"assignee_id": command.assignee_id or actor.user_id})
    prior = await store.receipt(case_id, command.operation_key, ACTION)
    opened = await _append(store, case_id, command, actor)
    assignment = AssignQuestion(
        operation_key=uuid5(command.operation_key, "war-room-first-assignment"),
        question_id=opened.affected_question_ids[0],
        expected_assignment_version=0, assignee_id=command.assignee_id,
    )
    if prior is not None and await store.receipt(case_id, assignment.operation_key, ACTION) is None:
        raise StoreError("memory_history_invalid")
    assigned = await _append(store, case_id, assignment, actor)
    if assigned.sequence != opened.sequence + 1 or assigned.affected_question_ids != opened.affected_question_ids:
        raise StoreError("memory_history_invalid")
    if prior is None:
        await register_question(store, case_id, command.operation_key, opened, actor)
    return opened, assigned.sequence


async def write_memory(store, case_id, request, actor) -> MemoryReceipt:
    if isinstance(request, OpenHumanQuestion):
        opened, _ = await open_human_question(store, case_id, request, actor)
        return opened
    return await _append(store, case_id, request, actor)


async def _append(store, case_id, request, actor) -> MemoryReceipt:
    # All commands share one lock and action. Even a replay received after a
    # correction or closure returns its original receipt without republishing.
    case = await store.case(case_id)
    intent = digest(
        {
            "case_id": str(case_id),
            "actor_id": str(actor.user_id),
            "command": type(request).__name__,
            "input": request.model_dump(mode="json"),
        }
    )
    prior = await store.receipt(case_id, request.operation_key, ACTION)
    if prior is not None:
        if prior["request_hash"] != intent:
            raise StoreError("operation_key_conflict")
        saved = MemoryReceipt.model_validate(prior["outcome"])
        await read_memory(store, case_id, saved.sequence)
        return saved
    if case["handling_status"] == "resolved":
        raise StoreError("resolved_case_memory_read_only")
    if isinstance(request, AssignQuestion) and request.assignee_id is not None:
        assignee = await store.one(
            select(USERS.c.id).where(
                USERS.c.id == request.assignee_id, USERS.c.tenant_id == store.tenant_id
            )
        )
        if not assignee:
            raise StoreError("memory_assignee_not_found", 404)
    state = await read_memory(store, case_id)
    confirmation = None
    if isinstance(request, ConfirmCandidate):
        from .investigation_candidates import current_candidate

        preview = await current_candidate(
            store, case, state, request.source, request.question_id, lock=True
        )
        question = _question(state, request.question_id)
        if request.knowledge_item_ids:
            from .knowledge_answer import record_adoption

            await record_adoption(store, case_id, request)
        request, confirmation = confirmation_command(question, request, preview)
    basis = None
    if isinstance(request, ReviewDirections):
        basis = await current_disputes(
            store, case, state, request.source, request.question_id, lock=True
        )
    change = await prepare_change(
        store, state, request, actor.user_id, await store.now(), direction_basis=basis
    )
    # A previously frozen catalog remains readable, but a new question
    # cannot use a removed member as part of the current scope.
    if (isinstance(change.payload, QuestionOpened) and change.payload.scope
            and not set(change.payload.scope.alert_ids) <= await store.members(case_id)):
        raise StoreError("memory_recheck_scope")
    if confirmation is not None:
        answer = change.payload.model_copy(update={"confirmation": confirmation})
        validate_confirmation(state, question, answer)
        change = change.model_copy(update={"payload": answer})
    if isinstance(change.payload, AnswerVersion) and change.payload.recheck:
        await _verify_current_basis(
            store, case_id, case["scope_revision"], change.payload.recheck
        )
        if change.payload.recheck.replacements:
            prior_question = next(
                q
                for q in state.questions
                if q.question_id == change.payload.question_id
            )
            if await find_revisions(store, active_fields(prior_question)):
                raise StoreError("memory_material_changed")
    elif isinstance(change.payload, AnswerVersion):
        # Before the next periodic scan a late answer could otherwise erase
        # a changed dependency simply by leaving it out of its citations.
        answer = change.payload
        prior_question = next(
            q for q in state.questions if q.question_id == answer.question_id
        )
        scope = prior_question.origin.scope
        members = await store.members(case_id)
        if scope and (not set(scope.alert_ids) <= members
                      or scope.kind == "whole_case" and set(scope.alert_ids) != members):
            raise StoreError("memory_recheck_scope")
        if await find_revisions(
            store, [*active_fields(prior_question), *answer_fields(answer)]
        ):
            raise StoreError("memory_material_changed")
    receipt = MemoryReceipt(
        sequence=change.payload.sequence,
        artifact_id=uuid5(case_id, f"{SCHEMA}:{request.operation_key}"),
        affected_question_ids=change.affected_question_ids,
    )
    activity = await store.event(
        case_id,
        request.operation_key,
        actor.snapshot(),
        ACTION,
        {"request_hash": intent, "outcome": receipt.model_dump(mode="json")},
        [],
    )
    await _save_change(store, state, receipt.artifact_id, change, operation=request.operation_key,
                       activity=activity, request_hash=intent)
    return receipt
