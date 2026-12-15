"""Discover current Hindsight disagreements and apply an explicit analyst answer."""

from collections import defaultdict
from uuid import UUID, uuid5

from . import investigation_memory_store as memory
from .baseline_contracts import Actor
from .baseline_store import StoreError, digest
from .investigation_hindsight_store import latest_refresh
from .investigation_memory import _question
from .investigation_memory_contracts import (
    AnswerVersion,
    DirectionSource,
    FieldRef,
    MemoryReceipt,
    ReviewDirections,
)
from .investigation_war_room_contracts import ActionReceipt
from .investigation_war_room_direction_contracts import (
    DirectionChoice,
    DirectionQuestion,
    DirectionReviewBody,
    DirectionReviewItem,
    DirectionReviewOption,
    DirectionReviewPage,
    DirectionReviewRecord,
)


def _option(state, question, basis, answers):
    """Project at the chosen memory position, including its then-valid old fields."""
    prior = answers.get(basis.prior_answer_sequence)
    if (
        prior is None
        or prior.question_id != question.question_id
        or not question.origin.run_id
    ):
        raise StoreError("memory_history_invalid")
    disputed = {item.field for item in basis.items}

    def keep(fields):
        return [
            field
            for field in fields
            if field not in disputed
            and (field.material_id, field.path) not in state._withdrawn
        ]

    # A newer refresh for the same question/version must not accept this choice.
    identity = digest(basis.model_dump(mode="json"))
    return DirectionReviewOption(
        option_id=uuid5(state.case_id, f"war-room:direction:{identity}"),
        run_id=question.origin.run_id,
        prior_answer_sequence=prior.sequence,
        prior_answer=prior.answer,
        items=[DirectionReviewItem(**item.model_dump()) for item in basis.items],
        retained_support=keep(prior.support),
        retained_counter=keep(prior.counter),
    )


class _History:
    """Build records during verified memory replay, before later withdrawals."""

    def __init__(self, question_id):
        self.filter = question_id
        self.answers = {}
        self.reviews = defaultdict(list)
        self.used = set()

    def collect(self, state, change):
        answer = change.payload
        if not isinstance(answer, AnswerVersion):
            return
        qid = answer.question_id
        if self.filter is not None and self.filter != qid:
            return
        self.answers[answer.sequence] = answer
        review = answer.direction_review
        if not review or review.basis.source.kind != "refresh":
            return
        question = _question(state, qid)
        option = _option(state, question, review.basis, self.answers)
        self.used.add(review.basis.source.source_id)
        self.reviews[qid].append(
            DirectionReviewRecord(
                sequence=answer.sequence,
                version=question.version,
                actor_id=answer.actor_id,
                recorded_at=answer.recorded_at,
                option=option,
                decisions=[DirectionChoice(**d.model_dump()) for d in review.decisions],
                verdict=answer.verdict,
                answer=answer.answer,
                change_reason=answer.change_reason,
                gaps=answer.gaps,
                next_step=answer.next_step,
            )
        )


async def _discover(store, case, state, question, history, *, lock):
    """Use the same verification path as read_investigation_disputes."""
    qid = question.question_id
    if not question.origin.run_id or not question.origin.context_artifact_id:
        return None, None, "source_unavailable"
    if not question.current_answer and not question.previous_answer_sequences:
        return None, None, None
    try:
        record = await latest_refresh(store, state.case_id, qid)
        if not record or record.refresh_id in history.used:
            return None, None, None
        conflict = any(
            issue.startswith(("direction_conflict:", "historical_direction_conflict:"))
            for issue in record.issues
        )
        # A legacy candidate may predate comparison with paused evidence. Replay
        # the frozen output too, not just the stored list of issues.
        if not conflict and (
            record.receipt.status != "candidate"
            or record.historical_comparison is not None
            or question.current_answer is not None
            or not question.correction_sequences
        ):
            return None, None, None
        if record.question_id != qid:
            raise StoreError("memory_dispute_invalid")
        if record.version != question.version or record.receipt.freshness == "stale":
            return None, None, "memory_dispute_stale" if conflict else None
        source = DirectionSource(kind="refresh", source_id=record.refresh_id)
        if case["handling_status"] == "resolved" and not conflict:
            # A closed legacy candidate without an actual disagreement remains
            # empty. Verify it without allowing its answer to become current.
            from .investigation_dispute_sources import load_disputes

            await load_disputes(store, state.case_id, source, qid)
            return None, None, "case_closed"
        basis = await memory.current_disputes(
            store, case, state, source, qid, lock=lock
        )
        return _option(state, question, basis, history.answers), source, None
    except StoreError as error:
        if error.code == "memory_dispute_empty":
            return None, None, None
        if error.code in (
            "memory_dispute_ineligible",
            "memory_material_changed",
            "memory_dispute_stale",
        ):
            return None, None, error.code
        if error.code == "resolved_case_memory_read_only":
            return None, None, "case_closed"
        if error.code == "memory_context_changed":
            return None, None, "memory_dispute_stale"
        if error.status not in (404, 409, 422):
            raise
        return None, None, "memory_dispute_invalid"


async def read_direction_reviews(
    store, case_id: UUID, *, question_id: UUID | None = None
) -> DirectionReviewPage:
    case = await store.case(case_id, lock=False)
    history = _History(question_id)
    state = await memory.read_memory(store, case_id, on_change=history.collect)
    selected = (
        [_question(state, question_id)] if question_id is not None else state.questions
    )
    questions = []
    for question in selected:
        option, _, reason = await _discover(
            store, case, state, question, history, lock=False
        )
        questions.append(
            DirectionQuestion(
                question_id=question.question_id,
                version=question.version,
                options=[option] if option else [],
                reviews=history.reviews[question.question_id],
                unavailable_reason=reason,
            )
        )
    return DirectionReviewPage(
        case_id=case_id, sequence=state.sequence, questions=questions
    )


def _command(body, question_id, source, option):
    choices = {decision.ref: decision.direction for decision in body.decisions}
    if len(choices) != len(body.decisions) or choices.keys() != {
        item.ref for item in option.items
    }:
        raise StoreError("memory_dispute_coverage", 422)

    def pointers(direction, retained):
        fields = [
            *retained,
            *(item.field for item in option.items if choices[item.ref] == direction),
        ]
        return [
            FieldRef(material_id=field.material_id, path=field.path) for field in fields
        ]

    return ReviewDirections(
        **body.model_dump(exclude={"option_id"}),
        question_id=question_id,
        source=source,
        support=pointers("support", option.retained_support),
        counter=pointers("counter", option.retained_counter),
    )


async def _original(store, case_id, question_id, body, prior):
    # Idempotent replay must use the exact committed source even after a new
    # refresh, correction, another formal answer, or closure.
    receipt = MemoryReceipt.model_validate(prior["outcome"])
    if receipt.affected_question_ids != [question_id]:
        raise StoreError("operation_key_conflict")
    history = _History(question_id)
    await memory.read_memory(
        store, case_id, receipt.sequence, on_change=history.collect
    )
    answer = history.answers.get(receipt.sequence)
    if (
        not answer
        or not answer.direction_review
        or answer.direction_review.basis.source.kind != "refresh"
    ):
        raise StoreError("operation_key_conflict")
    record = history.reviews[question_id][-1]
    if record.option.option_id != body.option_id or body.decisions != record.decisions:
        raise StoreError("operation_key_conflict")
    source = answer.direction_review.basis.source
    return _command(body, question_id, source, record.option)


async def apply_direction_review(
    store, case_id: UUID, question_id: UUID, body: DirectionReviewBody, actor: Actor
) -> ActionReceipt:
    case = await store.case(case_id)
    prior = await store.receipt(case_id, body.operation_key, memory.ACTION)
    if prior is not None:
        command = await _original(store, case_id, question_id, body, prior)
    else:
        if case["handling_status"] == "resolved":
            raise StoreError("resolved_case_memory_read_only")
        history = _History(question_id)
        state = await memory.read_memory(store, case_id, on_change=history.collect)
        question = _question(state, question_id)
        if question.version != body.expected_version:
            raise StoreError("memory_version_conflict")
        option, source, reason = await _discover(
            store, case, state, question, history, lock=True
        )
        if option is None:
            raise StoreError(reason or "memory_option_stale")
        if option.option_id != body.option_id:
            raise StoreError("memory_option_stale")
        command = _command(body, question_id, source, option)
    receipt = await memory.write_memory(store, case_id, command, actor)
    if receipt.affected_question_ids != [question_id]:
        raise StoreError("memory_history_invalid")
    return ActionReceipt(
        case_id=case_id,
        question_id=question_id,
        operation_key=body.operation_key,
        sequence=receipt.sequence,
    )
