"""Atomic append and point-in-time reads of the Case's own memory changes."""

import hashlib
from collections.abc import Callable
from uuid import UUID, uuid5

from pydantic import ValidationError
from sqlalchemy import BigInteger, and_, func, literal, select

from app.models.socai2 import AlertMaterials

from .baseline_context import reference
from .baseline_store import CA, A, F, StoreError, digest, encoded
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
    AssignQuestion,
    CaseMemory,
    ConfirmCandidate,
    IncidentInflow,
    IncomingMember,
    MaterialRevision,
    MemoryChange,
    MemoryReceipt,
    OpenHumanQuestion,
    QuestionOpened,
    ReviewDirections,
)
from .investigation_recheck import material_digest
from .investigation_revision import find_revisions

SCHEMA = "socai2.investigation-memory.v1"
ACTION = "investigation_memory_appended"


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
    # JSONB numeric ordering, not timestamp or lexical order (10 follows 9).
    position = F.c.content_json["payload"]["sequence"]
    query = (
        select(
            F.c.content_json,
            F.c.sha256,
            F.c.size_bytes,
            F.c.material_state,
            F.c.created_by,
            F.c.captured_at,
        )
        .where(
            *store.where(
                F,
                F.c.case_id == case_id,
                F.c.run_id.is_(None),
                F.c.kind == "source_snapshot",
                F.c.schema_version == SCHEMA,
            )
        )
        .order_by(position)
    )
    if sequence is not None:
        # Include duplicate positions at the requested boundary so validation
        # rejects a fork instead of silently choosing one of the two changes.
        query = query.where(
            position <= func.to_jsonb(literal(sequence, type_=BigInteger))
        )
    rows = await store.db.stream(query)
    scopes, contexts = {}, {}
    async for row in rows.mappings():
        change = _decode(row)
        apply_change(state, change)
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
    if sequence is not None and state.sequence != sequence:
        raise StoreError("memory_sequence_not_found", 404)
    return state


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
    if isinstance(item, IncidentInflow):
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


async def _save_change(store, identity, change: MemoryChange) -> None:
    await store.save_input_artifact(
        change.case_id,
        None,
        identity,
        change.model_dump(mode="json"),
        kind="source_snapshot",
        schema=SCHEMA,
        captured_at=change.payload.recorded_at,
        refs=_sources(change.payload),
        actor_id=change.payload.actor_id,
    )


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


async def append_incident_inflow(
    store, receipt: CaseAllocationReceipt, incident_id: UUID, actor
) -> None:
    """Run inside follow's transaction, with each receiving Case already locked."""
    for allocation in receipt.allocations:
        if allocation.created or not allocation.added_alert_ids:
            continue
        cid = allocation.case_id
        state = await read_memory(store, cid)
        if not state.questions:
            continue
        source = actor.snapshot()
        item = IncidentInflow(
            sequence=state.sequence + 1,
            actor_id=actor.user_id,
            service_name=source["service_name"],
            service_version=source["service_version"],
            recorded_at=await store.now(),
            operation_key=receipt.operation_key,
            incident_id=incident_id,
            scope_revision=allocation.scope_revision,
            added=await _incoming_members(store, allocation.added_alert_ids),
        )
        identity = uuid5(cid, f"{SCHEMA}:follow:{receipt.operation_key}:{incident_id}")
        await _save_change(store, identity, prepare_inflow(state, item))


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
    await _save_change(store, identity, prepare_revision(state, item))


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
        return MemoryReceipt.model_validate(prior["outcome"])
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
        request, confirmation = confirmation_command(question, request, preview)
    basis = None
    if isinstance(request, ReviewDirections):
        basis = await current_disputes(
            store, case, state, request.source, request.question_id, lock=True
        )
    change = await prepare_change(
        store, state, request, actor.user_id, await store.now(), direction_basis=basis
    )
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
        if await find_revisions(
            store, [*active_fields(prior_question), *answer_fields(answer)]
        ):
            raise StoreError("memory_material_changed")
    receipt = MemoryReceipt(
        sequence=change.payload.sequence,
        artifact_id=uuid5(case_id, f"{SCHEMA}:{request.operation_key}"),
        affected_question_ids=change.affected_question_ids,
    )
    await _save_change(store, receipt.artifact_id, change)
    await store.event(
        case_id,
        request.operation_key,
        actor.snapshot(),
        ACTION,
        {"request_hash": intent, "outcome": receipt.model_dump(mode="json")},
        [],
    )
    return receipt
