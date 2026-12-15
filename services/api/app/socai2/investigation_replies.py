"""Case activity records for version-bound human statements, outside the memory stream."""

from uuid import uuid5

from pydantic import ValidationError
from sqlalchemy import DateTime, cast, func, select

from app.models.socai2 import CaseAssessments

from .baseline_store import ACT, TGT, StoreError, digest
from .investigation_memory import _question
from .investigation_memory_store import read_memory
from .investigation_reply_contracts import (
    QuestionTarget,
    Reply,
    ReplyItem,
    ReplyPage,
    SavedAssessmentTarget,
)

ACTION = "war_room_reply_created"
ASSESSMENTS = CaseAssessments.__table__


def _identity(case_id, operation):
    return uuid5(case_id, f"{ACTION}:{operation}")


async def _bind(store, case_id, case, target):
    if isinstance(target, QuestionTarget):
        state = await read_memory(store, case_id)
        current = _question(state, target.question_id)
        if current.version != target.version:
            raise StoreError("memory_version_conflict")
        return target
    if case["current_assessment_id"] != target.assessment_id:
        raise StoreError("assessment_version_conflict")
    row = await store.one(
        select(ASSESSMENTS.c.revision).where(
            *store.where(
                ASSESSMENTS,
                ASSESSMENTS.c.case_id == case_id,
                ASSESSMENTS.c.id == target.assessment_id,
                ASSESSMENTS.c.validity == "accepted",
                ASSESSMENTS.c.origin != "system",
            )
        )
    )
    if not row:
        raise StoreError("assessment_version_conflict")
    return SavedAssessmentTarget(**target.model_dump(), revision=row["revision"])


def _restore(case_id, key, author_id, receipt):
    try:
        reply = Reply.model_validate(receipt["outcome"])
    except (TypeError, KeyError, ValidationError):
        raise StoreError("war_room_reply_invalid") from None
    if (
        reply.case_id != case_id
        or reply.reply_id != _identity(case_id, key)
        or str(reply.author_id) != str(author_id)
    ):
        raise StoreError("war_room_reply_invalid")
    return reply


async def save_reply(store, case_id, actor, body):
    case = await store.case(case_id)
    intent = digest(
        {
            "actor_id": str(actor.user_id),
            "case_id": str(case_id),
            "request": body.model_dump(mode="json"),
        }
    )
    prior = await store.receipt(case_id, body.operation_key, ACTION)
    if prior is not None:
        if prior.get("request_hash") != intent:
            raise StoreError("operation_key_conflict")
        return _restore(case_id, body.operation_key, actor.user_id, prior)
    if case["handling_status"] == "resolved":
        raise StoreError("resolved_case_memory_read_only")
    target = await _bind(store, case_id, case, body.target)
    reply = Reply(
        reply_id=_identity(case_id, body.operation_key),
        case_id=case_id,
        target=target,
        body=body.body,
        author_id=actor.user_id,
        author_name_snapshot=actor.name,
        created_at=await store.now(),
    )
    # The case target carries the structured receipt. No comment, assessment,
    # memory event, assignment, task, or model request is written by this operation.
    await store.event(
        case_id,
        body.operation_key,
        actor.snapshot(),
        ACTION,
        {"request_hash": intent, "outcome": reply.model_dump(mode="json")},
        [],
    )
    return reply


def _query(store, case_id):
    receipt = TGT.c.after_value["operation_receipt"]
    outcome = receipt["outcome"]
    query = (
        select(ACT.c.operation_id, ACT.c.actor, receipt)
        .select_from(ACT)
        .join(
            TGT, (TGT.c.activity_id == ACT.c.id) & (TGT.c.tenant_id == ACT.c.tenant_id)
        )
        .where(
            *store.where(
                ACT,
                ACT.c.subject_case_id == case_id,
                ACT.c.action == ACTION,
                TGT.c.case_id == case_id,
                TGT.c.result_state == "succeeded",
            )
        )
    )
    return query.order_by(
        cast(outcome["created_at"].as_string(), DateTime(timezone=True)),
        outcome["reply_id"].as_string(),
    )


async def case_replies(store, case_id, *, reply_ids=None):
    """C1 holds the same case lock as save_reply. Never depend on a reader's page."""
    query = _query(store, case_id)
    if reply_ids is not None:
        # A predecessor snapshot binds exact replies. Do not parse unrelated
        # statements created later in the originating Case.
        saved = TGT.c.after_value["operation_receipt"]["outcome"]["reply_id"]
        query = query.where(saved.as_string().in_([str(rid) for rid in reply_ids]))
    rows = await store.db.execute(query)
    return [_restore(case_id, key, author.get("user_id"), saved) for key, author, saved in rows]


async def read_replies(store, case_id, actor, *, limit, offset):
    if not 1 <= limit <= 100 or not 0 <= offset <= 100000:
        raise StoreError("invalid_input", 422)
    case = await store.case(case_id, lock=False)
    query = _query(store, case_id)
    total = (
        await store.db.execute(select(func.count()).select_from(query.order_by(None).subquery()))
    ).scalar_one()
    rows = await store.db.execute(query.offset(offset).limit(limit))
    versions = None
    items = []
    for key, author, saved in rows:
        reply = _restore(case_id, key, author.get("user_id"), saved)
        target = reply.target
        if isinstance(target, QuestionTarget):
            if versions is None:
                state = await read_memory(store, case_id)
                versions = {q.question_id: q.version for q in state.questions}
            current = versions.get(target.question_id) == target.version
        else:
            current = case["current_assessment_id"] == target.assessment_id
        items.append(ReplyItem(**reply.model_dump(), is_current=current))
    end = offset + len(items)
    return ReplyPage(
        case_id=case_id,
        tenant_id=store.tenant_id,
        actor_id=actor.user_id,
        read_only_reason="case_closed"
        if case["handling_status"] == "resolved"
        else None,
        items=items,
        total=total,
        next_offset=end if end < total else None,
    )
