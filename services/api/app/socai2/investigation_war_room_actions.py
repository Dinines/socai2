"""Register a human question and its first assignee, or act on an existing question."""

from collections import defaultdict

from . import investigation_memory_store as memory
from .baseline_store import StoreError
from .investigation_assignees import assignees
from .investigation_memory import _question
from .investigation_memory_contracts import (
    AssignQuestion,
    ConfirmCandidate,
    MemoryReceipt,
    OpenHumanQuestion,
    OpenQuestion,
)
from .investigation_question_work import _recheck, question_work
from .investigation_war_room_contracts import (
    ActionReceipt,
    AssignBody,
    ConfirmBody,
    ConfirmReceipt,
    OpenBody,
    OpenReceipt,
    QuestionActions,
    WarRoomActions,
)
from .investigation_war_room_options import (
    candidate_choices,
    candidate_index,
    candidate_key,
    catalog_answers,
    catalog_choices,
    catalog_key,
    current_catalog,
)
from .investigation_war_room_progress import investigation_progress


async def read_actions(store, case_id, actor):
    case = await store.case(case_id, lock=False)
    state = await memory.read_memory(store, case_id)
    closed = case["handling_status"] == "resolved"
    people, options, sources = [], [], {}
    reason = "case_closed" if closed else "no_catalog"
    if not closed:
        people = await assignees(store, actor.user_id)
        catalog = await current_catalog(
            store, case_id, case["scope_revision"], lock=False
        )
        if catalog is not None:
            opened = defaultdict(list)
            for q in state.questions:
                if (
                    q.origin.source_kind == "catalog"
                    and q.origin.run_id == catalog.run_id
                    and q.origin.context_artifact_id == catalog.context_artifact_id
                ):
                    opened[q.origin.question_key].append(q.question_id)
            answers = await catalog_answers(store, catalog)
            options = [
                item.model_copy(
                    update={
                        "registered_question_ids": opened[key],
                        "answer": answers.get(key),
                    }
                )
                for key, item in catalog_choices(catalog)
            ]
            reason = None if options else "no_available_question"
        if state.questions:
            sources = await candidate_index(store, case_id)
    work = await question_work(store, case, state) if state.questions else {}
    questions = []
    for q in state.questions:
        choices, unavailable = (
            ([], "case_closed")
            if closed
            else await candidate_choices(
                store, case, state, q, sources.get(q.question_id)
            )
        )
        current = work[q.question_id]
        if current.recheck and choices:
            choices, unavailable = [], "candidate_stale"
        progress = await investigation_progress(
            store, case_id, q, current, choices, unavailable
        )
        questions.append(
            QuestionActions(
                question_id=q.question_id,
                version=q.version,
                assignment_version=q.assignment_version,
                assignee_id=q.assignee_id,
                can_assign=not closed and bool(people or q.assignee_id),
                can_investigate=current.can_investigate,
                investigate_reason=(
                    "no_pending_input"
                    if not closed and current.task_id and progress is None
                    else current.investigate_reason
                ),
                investigation=progress,
                recheck=current.recheck,
                feedback_reviews=list(current.feedback_reviews),
                candidates=choices,
                candidate_reason=unavailable,
            )
        )
    return WarRoomActions(
        case_id=case_id,
        sequence=state.sequence,
        tenant_id=store.tenant_id,
        actor_id=actor.user_id,
        read_only_reason="case_closed" if closed else None,
        can_open=not closed,
        open_reason="case_closed" if closed else None,
        catalog=options,
        catalog_reason=reason,
        assignees=people,
        questions=questions,
    )


def _open(body, run_id=None, context_id=None, key=None):
    return OpenHumanQuestion(
        **body.model_dump(exclude={"option_id"}),
        run_id=run_id,
        context_artifact_id=context_id,
        question_key=key,
    )


def _confirm(body, question_id, source):
    return ConfirmCandidate(
        operation_key=body.operation_key,
        question_id=question_id,
        source=source,
        expected_version=body.expected_version,
        reason=body.reason,
        checks=body.checks,
        knowledge_item_ids=body.knowledge_item_ids,
    )


async def _original(store, case_id, prior, body, question_id):
    # Restore pointers at the committed position, even after another answer,
    # a new C1 or closure. write_memory verifies actor and the entire intent.
    receipt = MemoryReceipt.model_validate(prior["outcome"])
    if len(receipt.affected_question_ids) != 1:
        raise StoreError("operation_key_conflict")
    qid = receipt.affected_question_ids[0]
    state = await memory.read_memory(store, case_id, receipt.sequence)
    q = _question(state, qid)
    if isinstance(body, OpenBody):
        origin = q.origin
        if origin.sequence != receipt.sequence:
            raise StoreError("operation_key_conflict")
        if origin.source_kind != "catalog":
            if body.option_id is not None:
                raise StoreError("operation_key_conflict")
            return _open(body)
        pointers = origin.run_id, origin.context_artifact_id, origin.question_key
        if body.option_id != catalog_key(case_id, *pointers):
            raise StoreError("operation_key_conflict")
        if origin.operation_key is not None:
            return _open(body, *pointers)
        if body.assignee_id is not None:
            raise StoreError("operation_key_conflict")
        return OpenQuestion(
            operation_key=body.operation_key,
            proposition=body.proposition,
            next_step=body.next_step,
            run_id=origin.run_id,
            context_artifact_id=origin.context_artifact_id,
            question_key=origin.question_key,
        )
    elif isinstance(body, ConfirmBody) and question_id == qid:
        answer = q.current_answer
        if answer and answer.sequence == receipt.sequence and answer.confirmation:
            source = answer.confirmation.source
            if body.option_id == candidate_key(
                case_id, qid, body.expected_version, source
            ):
                return _confirm(body, question_id, source)
    raise StoreError("operation_key_conflict")


async def _resolve(store, case_id, case, body, actor, question_id, prior):
    if prior is None and case["handling_status"] == "resolved":
        raise StoreError("resolved_case_memory_read_only")
    if isinstance(body, AssignBody):
        if prior is None and body.assignee_id is not None:
            people = await assignees(store, actor.user_id, selected=body.assignee_id)
            if body.assignee_id not in {person.user_id for person in people}:
                raise StoreError("memory_assignee_not_found", 404)
        return AssignQuestion(question_id=question_id, **body.model_dump())
    if prior is not None:
        return await _original(store, case_id, prior, body, question_id)
    if isinstance(body, OpenBody):
        if body.assignee_id is not None and body.assignee_id != actor.user_id:
            people = await assignees(store, actor.user_id, selected=body.assignee_id)
            if body.assignee_id not in {person.user_id for person in people}:
                raise StoreError("memory_assignee_not_found", 404)
        if body.option_id is None:
            return _open(body)
        catalog = await current_catalog(
            store, case_id, case["scope_revision"], lock=True
        )
        if catalog is not None:
            for key, option in catalog_choices(catalog):
                if body.option_id == option.option_id:
                    return _open(body, catalog.run_id, catalog.context_artifact_id, key)
    elif isinstance(body, ConfirmBody):
        index = await candidate_index(store, case_id, question_id)
        for version, source in index.get(question_id, []):
            if body.option_id == candidate_key(case_id, question_id, version, source):
                if version != body.expected_version:
                    raise StoreError("memory_version_conflict")
                state = await memory.read_memory(store, case_id)
                question = _question(state, question_id)
                if await _recheck(store, case, state, question, [(version, source)], lock=True):
                    raise StoreError("memory_candidate_stale")
                return _confirm(body, question_id, source)
    raise StoreError("memory_option_stale")


async def apply_action(store, case_id, body, actor, *, question_id=None):
    if (question_id is None) != isinstance(body, OpenBody):
        raise StoreError("invalid_input", 422)
    case = await store.case(case_id)
    prior = await store.receipt(case_id, body.operation_key, memory.ACTION)
    command = await _resolve(store, case_id, case, body, actor, question_id, prior)
    assignment_sequence = None
    if isinstance(command, OpenHumanQuestion):
        receipt, assignment_sequence = await memory.open_human_question(
            store, case_id, command, actor
        )
    else:
        receipt = await memory.write_memory(store, case_id, command, actor)
    if len(receipt.affected_question_ids) != 1:
        raise StoreError("memory_history_invalid")
    fields = {
        "case_id": case_id,
        "question_id": receipt.affected_question_ids[0],
        "operation_key": body.operation_key,
        "sequence": receipt.sequence,
    }
    if isinstance(body, OpenBody):
        return OpenReceipt(**fields, assignment_sequence=assignment_sequence)
    if isinstance(body, ConfirmBody):
        # write_memory adopts all selected IDs atomically and verifies the full
        # command hash on replay, even when a source has since been withdrawn.
        return ConfirmReceipt(**fields, adopted_knowledge_item_ids=command.knowledge_item_ids)
    return ActionReceipt(**fields)
