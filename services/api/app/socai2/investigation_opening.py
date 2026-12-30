"""Register a manual upgrade goal once, under the preparing task's Case lock."""

from uuid import UUID, uuid5

from pydantic import ValidationError
from sqlalchemy import select

from app.models.tenant import User

from .baseline_contracts import Actor
from .baseline_store import StoreError, digest
from .case_opening_goal import OpeningRecord, OpeningStatus, read_opening
from .case_question_continuation import question_at
from .investigation_memory_contracts import MemoryReceipt, OpenQuestion
from .investigation_memory_store import ACTION, SCHEMA, read_memory, write_memory


def _command(record: OpeningRecord, run_id: UUID, context_id: UUID) -> OpenQuestion:
    goal = record.opening_goal
    return OpenQuestion(
        operation_key=record.goal_id,
        run_id=run_id,
        context_artifact_id=context_id,
        question_key=goal.question_key,
        proposition=goal.proposition,
        next_step=goal.next_step,
    )


async def _original_receipt(store, record: OpeningRecord, prior) -> MemoryReceipt:
    """Verify the opened version independently of later answers and assignments."""
    try:
        receipt = MemoryReceipt.model_validate(prior["outcome"])
    except (KeyError, TypeError, ValidationError):
        raise StoreError("case_opening_binding_invalid") from None
    if receipt.artifact_id != uuid5(record.case_id, f"{SCHEMA}:{record.goal_id}"):
        raise StoreError("case_opening_binding_invalid")
    state = await read_memory(store, record.case_id, sequence=receipt.sequence)
    origin = next(
        (q.origin for q in state.questions if q.origin.sequence == receipt.sequence),
        None,
    )
    goal = record.opening_goal
    if (
        origin is None
        or receipt.affected_question_ids != [origin.question_id]
        or origin.actor_id != record.actor_id
        or origin.scope.kind != record.scope
        or origin.question_key != goal.question_key
        or origin.proposition != goal.proposition
        or origin.next_step != goal.next_step
    ):
        raise StoreError("case_opening_binding_invalid")
    # Match write_memory's original intent, including the first Run and C1.
    # The current attempt cannot stand in for either of those identities.
    original = _command(record, origin.run_id, origin.context_artifact_id)
    intent = digest(
        {
            "case_id": str(record.case_id),
            "actor_id": str(record.actor_id),
            "command": type(original).__name__,
            "input": original.model_dump(mode="json"),
        }
    )
    if prior.get("request_hash") != intent:
        raise StoreError("case_opening_binding_invalid")
    return receipt


async def opening_status(store, case_id: UUID) -> OpeningStatus:
    """Read only the original registration. Never create a question from a GET."""
    record = await read_opening(store, case_id)
    receipt = None
    if record is not None:
        prior = await store.receipt(case_id, record.goal_id, ACTION)
        if prior is not None:
            receipt = await _original_receipt(store, record, prior)
    return OpeningStatus(
        status="registered" if receipt else "pending" if record else "unspecified",
        goal_id=record.goal_id if record else None,
        question_id=receipt.affected_question_ids[0] if receipt else None,
        question_sequence=receipt.sequence if receipt else None,
    )


async def ensure_opening(store, case_id: UUID, run_id: UUID) -> MemoryReceipt | None:
    """Called only after binding the attempt, in the same transaction as claim."""
    record = await read_opening(store, case_id)
    if record is None:
        return None
    if record.case_id != case_id:
        raise StoreError("case_opening_goal_invalid")
    prior = await store.receipt(case_id, record.goal_id, ACTION)
    if prior is not None:
        return await _original_receipt(store, record, prior)

    # The first successful attempt may belong to a different user or a scheduler.
    users = User.__table__
    user = await store.one(
        select(users.c.username).where(
            *store.where(users, users.c.id == record.actor_id)
        )
    )
    if not user or not (user["username"] or "").strip():
        raise StoreError("case_task_actor_unavailable", 422)
    actor = Actor(user_id=record.actor_id, name=user["username"])
    context_id, context = await store.read_context_record(case_id, run_id)
    _, question = question_at(context.questions, record.opening_goal.question_key)
    incident = context.incidents.get(str(record.incident_id))
    if (
        context.case_id != case_id
        or context.scope.kind != record.scope
        or question.scope != context.scope
        or not context.scope.alert_ids
        or not incident
        or not incident.linked_from_case
    ):
        raise StoreError("case_opening_goal_scope_mismatch")
    return await write_memory(
        store, case_id, _command(record, run_id, context_id), actor
    )
