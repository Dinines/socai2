"""War Room first checks. The Case lock serializes the two producers."""

from dataclasses import dataclass, replace
from typing import Literal
from uuid import UUID, uuid4

from pydantic import Field, ValidationError
from sqlalchemy import select

from app.models.tenant import User

from .analysis_task_store import T, request_fingerprint
from .baseline_contracts import Actor, Contract
from .baseline_store import ACT, TGT, StoreError, digest
from .case_opening_goal import read_opening
from .investigation_memory import _question
from .investigation_memory_contracts import OpenHumanQuestion, OpenQuestion, Version
from .investigation_memory_store import (
    ACTION,
    current_material_pointers,
    current_materials_match,
    read_memory,
)
from .investigation_periodic import REGISTERED, registration, scan_key
from .investigation_recheck import material_digest
from .investigation_task_memory import _original, _unanswered
from .investigation_war_room_contracts import FeedbackReview, RecheckWork
from .investigation_war_room_options import candidate_index

REGISTER = "war_room_question_registered"
ACCEPT = "war_room_first_check"
REQUEST = "war_room_investigate"
INVALID = "memory_recheck_link"


class Selection(Contract):
    question_id: UUID
    question_version: Version
    sequence: Version
    registration_id: UUID
    source_run_id: UUID | None
    source_context_artifact_id: UUID | None
    source_question_id: str | None
    source_question_path: str | None
    scope_revision: int = Field(ge=0, strict=True)
    material_digest: str


class FirstCheck(Contract):
    case_id: UUID
    task_id: UUID
    operation_key: UUID
    request_hash: str
    source: Literal["user", "periodic"]
    questions: list[Selection] = Field(min_length=1)


@dataclass(frozen=True)
class QuestionWork:
    can_investigate: bool
    investigate_reason: str | None
    pending: bool = False
    task_id: UUID | None = None
    accepted_question_version: int | None = None
    accepted_scope_revision: int | None = None
    recheck: RecheckWork | None = None
    feedback_reviews: tuple[FeedbackReview, ...] = ()


async def register_question(store, case_id, operation_key, receipt, actor):
    """Save a provenance marker only on the original War Room open transaction."""
    await store.event(
        case_id,
        operation_key,
        actor.snapshot(),
        REGISTER,
        {
            "question_id": str(receipt.affected_question_ids[0]),
            "sequence": receipt.sequence,
        },
        [],
    )


def _events(store, case_id, action):
    return (
        select(
            ACT.c.operation_id,
            ACT.c.actor,
            TGT.c.after_value["operation_receipt"].label("receipt"),
        )
        .select_from(ACT)
        .join(
            TGT, (ACT.c.id == TGT.c.activity_id) & (ACT.c.tenant_id == TGT.c.tenant_id)
        )
        .where(
            *store.where(
                ACT,
                ACT.c.action == action,
                ACT.c.subject_case_id == case_id,
                TGT.c.case_id == case_id,
            )
        )
    )


def _check_work(raw, case_id, task):
    try:
        work = FirstCheck.model_validate(raw)
    except ValidationError:
        raise StoreError(INVALID) from None
    expected = request_fingerprint(
        "case_investigation",
        "case",
        case_id,
        "check",
        work.source,
        task["submitted_by"],
        {},
    )
    if (
        case_id != work.case_id
        or work.task_id != task["id"]
        or task["kind"] != "case_investigation"
        or task["subject_type"] != "case"
        or task["subject_id"] != case_id
        or task["source"] != work.source
        or task["intent"] != "check"
        or task["request_payload"] != {}
        or task["operation_key"] != work.operation_key
        or task["request_hash"] != expected
        or work.request_hash != expected
        or (work.source == "user") != (task["submitted_by"] is not None)
        or (work.source == "user" and len(work.questions) != 1)
        or len({q.question_id for q in work.questions}) != len(work.questions)
    ):
        raise StoreError(INVALID)
    return work


async def read_work(store, case_id, task):
    raw = await store.receipt(case_id, task["id"], ACCEPT)
    return None if raw is None else _check_work(raw, case_id, task)


async def _accepted(store, case_id):
    index = {}
    query = (
        _events(store, case_id, ACCEPT)
        .join(T, (T.c.tenant_id == ACT.c.tenant_id) & (T.c.id == ACT.c.operation_id))
        .add_columns(T)
    )
    for row in (await store.db.execute(query)).mappings():
        work = _check_work(row["receipt"], case_id, row)
        for item in work.questions:
            if item.question_id in index:
                raise StoreError(INVALID)
            index[item.question_id] = work, item
    return index


async def _registrations(store, case_id):
    rows = (await store.db.execute(_events(store, case_id, REGISTER))).mappings()
    return {UUID(row["receipt"]["question_id"]): row for row in rows}


async def _human_origin(store, state, q, marker):
    """A legacy question needs an explicit selection and its original request hash."""
    origin = q.origin
    if marker is None:
        query = _events(store, state.case_id, ACTION).where(
            TGT.c.after_value["operation_receipt"]["outcome"]["sequence"].as_integer()
            == origin.sequence
        )
        record = await store.one(query)
        if record is None:
            return None
        opening = await read_opening(store, state.case_id)
        if opening is not None and opening.goal_id == record["operation_id"]:
            return None
        prior = record["receipt"]
    else:
        record = marker
        if marker["receipt"] != {
            "question_id": str(q.question_id),
            "sequence": origin.sequence,
        }:
            raise StoreError(INVALID)
        prior = await store.receipt(state.case_id, marker["operation_id"], ACTION)
    key = record["operation_id"]
    catalog = origin.source_kind == "catalog"
    fields = {
        "operation_key": key,
        "run_id": origin.run_id if catalog else None,
        "context_artifact_id": origin.context_artifact_id if catalog else None,
        "question_key": origin.question_key if catalog else None,
        "proposition": origin.proposition,
        "next_step": origin.next_step,
    }
    if origin.operation_key is not None:
        if key != origin.operation_key or marker is None:
            return None
        command = OpenHumanQuestion(
            **fields, assignee_id=origin.first_assignee_id,
            parent_question_id=origin.parent_question_id, expected_parent_version=origin.parent_version,
        )
    else:
        command = OpenQuestion(**fields)
    expected = digest(
        {
            "case_id": str(state.case_id),
            "actor_id": str(origin.actor_id),
            "command": type(command).__name__,
            "input": command.model_dump(mode="json"),
        }
    )
    if (
        record["actor"].get("type") != "user"
        or record["actor"].get("user_id") != str(origin.actor_id)
        or not prior
        or prior["request_hash"] != expected
        or prior["outcome"]["sequence"] != origin.sequence
        or prior["outcome"]["affected_question_ids"] != [str(q.question_id)]
    ):
        return None
    return key


async def _selection(store, case, state, q, marker, *, lock):
    if not _unanswered(q):
        return None, "no_pending_input"
    opened = await _human_origin(store, state, q, marker)
    if opened is None:
        return None, "source_unavailable"
    origin = q.origin
    if origin.source_kind != "catalog" and origin.run_id is None:
        members = await current_material_pointers(store, state.case_id, lock=lock)
        if not members:
            return None, "source_unavailable"
        pointers = material_digest(members)
    else:
        context, catalog, _ = await _original(store, state, q)
        pointers = material_digest((a.alert_id, a.material_id) for a in catalog.alerts)
        if context.case["scope_revision"] != case[
            "scope_revision"
        ] or not await current_materials_match(store, state.case_id, pointers, lock=lock):
            return None, "input_changed"
    return Selection(
        question_id=q.question_id,
        question_version=q.version,
        sequence=origin.sequence,
        registration_id=opened,
        source_run_id=origin.run_id,
        source_context_artifact_id=origin.context_artifact_id,
        source_question_id=origin.question_key,
        source_question_path=origin.source_path,
        scope_revision=case["scope_revision"],
        material_digest=pointers,
    ), None


async def question_work(store, case, state):
    """Read task identity, never infer a result from having an acceptance."""
    index = await _accepted(store, state.case_id)
    markers = await _registrations(store, state.case_id)
    candidates = await candidate_index(store, state.case_id) if state.questions else {}
    result = {}
    for q in state.questions:
        marker = markers.get(q.question_id)
        closed = case["handling_status"] == "resolved"
        if q.question_id in index:
            work, item = index[q.question_id]
            value = QuestionWork(
                False,
                "case_closed" if closed else "already_accepted",
                False,
                work.task_id,
                item.question_version,
                item.scope_revision,
            )
        elif closed or candidates.get(q.question_id):
            value = QuestionWork(False, "case_closed" if closed else "no_pending_input")
        else:
            try:
                item, reason = await _selection(
                    store, case, state, q, marker, lock=False
                )
            except StoreError:
                item, reason = None, "source_unavailable"
            value = QuestionWork(
                item is not None, reason, marker is not None and item is not None
            )
        reviews = []
        review = await _recheck(
            store,
            case,
            state,
            q,
            candidates.get(q.question_id, []),
            lock=False,
            reviews=reviews,
        )
        value = replace(
            value, recheck=None if closed else review, feedback_reviews=tuple(reviews)
        )
        result[q.question_id] = value
    return result


async def _new_task(store, case_id, selections, actor, material):
    automatic = material is not None
    task, created = await store._accept(
        kind="case_investigation",
        subject_id=case_id,
        intent="check",
        source="periodic" if automatic else "user",
        operation_key=uuid4(),
        submitted_by=None if automatic else actor.user_id,
        observed_input_digest=material.digest if automatic else None,
    )
    if not created:
        raise StoreError("operation_key_conflict")
    if automatic:
        proof = registration(store.tenant_id, case_id, task["id"], task)
        await store.event(
            case_id,
            scan_key(task["id"]),
            proof.actor,
            REGISTERED,
            proof.model_dump(mode="json"),
            [],
        )
    work = FirstCheck(
        case_id=case_id,
        task_id=task["id"],
        operation_key=task["operation_key"],
        source=task["source"],
        request_hash=task["request_hash"],
        questions=selections,
    )
    await store.event(
        case_id,
        task["id"],
        proof.actor if automatic else actor.snapshot(),
        ACCEPT,
        work.model_dump(mode="json"),
        [],
    )
    return work


async def accept_question_work(
    store,
    case,
    *,
    operation_key=None,
    actor_id=None,
    question_id=None,
    expected_version=None,
    material=None,
):
    """Both producers call with the Case locked. Only a due scan supplies material."""
    cid = case["id"]
    automatic = material is not None
    actor = None
    if not automatic:
        if (
            not all(isinstance(v, UUID) for v in (operation_key, actor_id, question_id))
            or type(expected_version) is not int
            or expected_version < 1
        ):
            raise StoreError("invalid_input", 422)
        intent = digest(
            {
                "case_id": str(cid),
                "actor_id": str(actor_id),
                "question_id": str(question_id),
                "expected_version": expected_version,
            }
        )
        prior = await store.receipt(cid, operation_key, REQUEST)
        if prior is not None:
            if prior["request_hash"] != intent:
                raise StoreError("operation_key_conflict")
            return UUID(prior["task_id"])
        if await store.one(
            select(ACT.c.id)
            .where(
                *store.where(
                    ACT, ACT.c.action == REQUEST, ACT.c.operation_id == operation_key
                )
            )
            .limit(1)
        ):
            raise StoreError("operation_key_conflict")
        name = (
            await store.db.execute(
                select(User.username).where(
                    User.tenant_id == store.tenant_id, User.id == actor_id
                )
            )
        ).scalar_one_or_none()
        if not name:
            raise StoreError("case_task_actor_unavailable", 422)
        actor = Actor(user_id=actor_id, name=name)
    if case["handling_status"] in {"resolved", "completed"}:
        raise StoreError("subject_closed")
    markers = await _registrations(store, cid)
    if automatic and not markers:
        return None
    index = await _accepted(store, cid)
    if automatic and markers.keys() <= index.keys():
        return None
    state = await read_memory(store, cid)
    if automatic:
        questions = [
            q
            for q in state.questions
            if q.question_id in markers and q.question_id not in index
        ]
        if not questions:
            return None
    else:
        q = _question(state, question_id)
        if q.version != expected_version:
            raise StoreError("memory_version_conflict")
        questions = [] if question_id in index else [q]
    if questions:
        candidates = await candidate_index(store, cid, question_id)
        selections = []
        for q in questions:
            if candidates.get(q.question_id):
                continue
            item, _ = await _selection(
                store, case, state, q, markers.get(q.question_id), lock=True
            )
            if item is not None:
                selections.append(item)
        if not selections:
            if automatic:
                return None
            raise StoreError("memory_recheck_not_needed")
        work = await _new_task(store, cid, selections, actor, material)
        if automatic:
            return work.task_id
        item = selections[0]
    else:
        work, item = index[question_id]
    await store.event(
        cid,
        operation_key,
        actor.snapshot(),
        REQUEST,
        {
            "request_hash": intent,
            "task_id": str(work.task_id),
            "selection": item.model_dump(mode="json"),
        },
        [],
    )
    return work.task_id


RECHECK = "war_room_feedback_recheck"
RECHECK_REQUEST = "war_room_feedback_request"
RECHECK_ANSWER = "war_room_feedback_answer"


async def _basis(store, case, state, q, candidates, *, lock, reviews=None):
    from .investigation_feedback_review import review_basis

    prior = None
    if q.current_answer:
        query = _events(store, state.case_id, RECHECK_ANSWER).where(
            TGT.c.after_value["operation_receipt"]["work"][
                "answered_sequence"
            ].as_integer()
            == q.current_answer.sequence
        )
        row = await store.one(query)
        if row:
            prior = row["receipt"]
    return await review_basis(
        store, case, state, q, candidates, prior, lock=lock, reviews=reviews
    )


def _work_id(cid, basis):
    from uuid import uuid5

    return uuid5(cid, f"{RECHECK}:{basis.basis_digest}")


async def _recheck(store, case, state, q, candidates, *, lock, reviews=None):
    try:
        pair = await _basis(
            store, case, state, q, candidates, lock=lock, reviews=reviews
        )
    except StoreError:
        if lock:
            raise
        return None
    if not pair:
        return None
    work, _ = pair
    saved = await store.receipt(state.case_id, _work_id(state.case_id, work), RECHECK)
    return RecheckWork.model_validate(saved["work"]) if saved else work


def _intent(case_id, question_id, body, actor, work_id=None):
    return digest(
        {
            "case_id": str(case_id),
            "question_id": str(question_id),
            "actor": str(actor.user_id),
            "work_id": str(work_id),
            "body": body.model_dump(mode="json"),
        }
    )


async def accept_recheck(store, case_id, question_id, body, actor):
    from .baseline_store import require_open_case

    case = await store.case(case_id)
    intent = _intent(case_id, question_id, body, actor)
    prior = await store.receipt(case_id, body.operation_key, RECHECK_REQUEST)
    if prior:
        if prior["request_hash"] != intent:
            raise StoreError("operation_key_conflict")
        return RecheckWork.model_validate(prior["work"])
    require_open_case(case)
    state = await read_memory(store, case_id)
    q = _question(state, question_id)
    if (
        q.version != body.expected_version
        or case["scope_revision"] != body.expected_scope_revision
    ):
        raise StoreError("memory_version_conflict")
    candidates = (await candidate_index(store, case_id, question_id)).get(
        question_id, []
    )
    pair = await _basis(store, case, state, q, candidates, lock=True)
    if not pair or pair[0].basis_digest != body.basis_digest:
        raise StoreError("memory_candidate_stale")
    basis, coverage = pair
    wid = _work_id(case_id, basis)
    saved = await store.receipt(case_id, wid, RECHECK)
    if saved:
        work = RecheckWork.model_validate(saved["work"])
    else:
        work = basis.model_copy(update={"work_id": wid, "state": "accepted"})
        await store.event(
            case_id,
            wid,
            actor.snapshot(),
            RECHECK,
            {
                "work": work.model_dump(mode="json"),
                **coverage,
            },
            [],
        )
    await store.event(
        case_id,
        body.operation_key,
        actor.snapshot(),
        RECHECK_REQUEST,
        {"request_hash": intent, "work": work.model_dump(mode="json")},
        [],
    )
    return work


async def _saved_work(store, case_id, question_id, work_id):
    saved = await store.receipt(case_id, work_id, RECHECK)
    if not saved or saved["work"]["question_id"] != str(question_id):
        raise StoreError("memory_recheck_not_found", 404)
    return saved


async def read_recheck(store, case_id, question_id, work_id):
    case = await store.case(case_id, lock=False)
    saved = await _saved_work(store, case_id, question_id, work_id)
    answer = await store.one(
        _events(store, case_id, RECHECK_ANSWER).where(
            TGT.c.after_value["operation_receipt"]["work"]["work_id"].as_string()
            == str(work_id)
        )
    )
    if answer:
        return RecheckWork.model_validate(answer["receipt"]["work"])
    state = await read_memory(store, case_id)
    candidates = (await candidate_index(store, case_id, question_id)).get(
        question_id, []
    )
    current = await _recheck(
        store, case, state, _question(state, question_id), candidates, lock=False
    )
    if case["handling_status"] != "resolved" and current and current.work_id == work_id:
        return current
    return RecheckWork.model_validate(saved["work"]).model_copy(
        update={"state": "stale"}
    )


async def answer_recheck(store, case_id, question_id, work_id, body, actor):
    from .baseline_store import require_open_case
    from .investigation_memory_store import write_memory

    case = await store.case(case_id)
    intent = _intent(case_id, question_id, body, actor, work_id)
    prior = await store.receipt(case_id, body.operation_key, RECHECK_ANSWER)
    if prior:
        if prior["request_hash"] != intent:
            raise StoreError("operation_key_conflict")
        return RecheckWork.model_validate(prior["work"])
    require_open_case(case)
    saved = await _saved_work(store, case_id, question_id, work_id)
    state = await read_memory(store, case_id)
    q = _question(state, question_id)
    candidates = (await candidate_index(store, case_id, question_id)).get(
        question_id, []
    )
    work = await _recheck(store, case, state, q, candidates, lock=True)
    if (
        not work
        or work.work_id != work_id
        or body.question_id != question_id
        or body.expected_version != q.version
    ):
        raise StoreError("memory_candidate_stale")
    receipt = await write_memory(store, case_id, body, actor)
    work = work.model_copy(
        update={"state": "answered", "answered_sequence": receipt.sequence}
    )
    await store.event(
        case_id,
        body.operation_key,
        actor.snapshot(),
        RECHECK_ANSWER,
        {
            "request_hash": intent,
            "work": work.model_dump(mode="json"),
            "effective": saved["effective"],
            "origin_versions": saved.get("origin_versions", [work.question_version]),
            "withdrawals": saved.get("withdrawals", []),
        },
        [],
    )
    return work
