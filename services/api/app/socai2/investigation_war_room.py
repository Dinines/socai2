"""One shared, read-only Case view projected from the verified memory stream."""

from collections import Counter, defaultdict
from typing import Annotated, Literal
from uuid import UUID, uuid5

from pydantic import AwareDatetime, Field

from .baseline_contracts import Contract
from .baseline_store import StoreError
from .investigation_memory_contracts import (
    AnswerVersion,
    Assignment,
    BoundField,
    CaseMembership,
    CaseMemory,
    FieldCorrection,
    IncidentInflow,
    MaterialRevision,
    MembershipCorrection,
    MemoryChange,
    QuestionMemory,
    QuestionOpened,
    Verdict,
    Version,
)

Count = Annotated[int, Field(strict=True, ge=0)]
Status = Literal["unanswered", "needs_review", "unresolved", "supported", "refuted"]


def catalog_key(case_id, run_id, context_id, question_key):
    return uuid5(case_id, f"war-room:catalog:{run_id}:{context_id}:{question_key}")


class RoomState(Contract):
    status: Status
    version: Version
    assignment_version: Count
    assignee_id: UUID | None
    answer_sequence: Version | None
    answer: str | None


class RoomQuestion(Contract):
    question_id: UUID
    text: str
    proposition: str
    origin_sequence: Version
    source_kind: Literal["manual", "catalog", "followup"]
    parent_question_id: UUID | None
    parent_version: Version | None
    origin_run_id: UUID | None
    origin_option_id: UUID | None
    opened_by: UUID
    opened_at: AwareDatetime
    before: RoomState | None
    current: RoomState
    previous_answer_sequence: Version | None
    change_sequences: list[Version]
    action_required: bool
    support: list[BoundField]
    counter: list[BoundField]
    alternatives: list[str]
    limits: list[str]
    disputed: list[str]
    change_reason: str | None
    pending_reasons: list[str]
    next_step: str | None
    pending_inflow_sequences: list[Version]
    pending_revision_sequences: list[Version]


class AnswerChange(Contract):
    previous_answer_sequence: Version | None
    previous_verdict: Verdict | None
    verdict: Verdict
    comparison: Literal["first", "same_verdict", "changed_verdict"]


class RoomChange(Contract):
    sequence: Version
    kind: Literal[
        "opened",
        "answered",
        "assigned",
        "incident_inflow",
        "corrected",
        "material_revision",
    ]
    recorded_at: AwareDatetime
    actor_id: UUID | None
    service_name: str | None
    affected_question_ids: list[UUID]
    incident_id: UUID | None
    added_count: Count | None
    assignee_id: UUID | None
    reason: str | None
    answer_change: AnswerChange | None


class RoomCounts(Contract):
    total: Count
    supported: Count
    refuted: Count
    unresolved: Count
    needs_review: Count
    unanswered: Count
    action_required: Count
    unassigned: Count
    added_alerts: Count


class RoomHandover(Contract):
    progress_sequences: list[Version]
    assignment_sequences: list[Version]
    affected_question_ids: list[UUID]
    followup_question_ids: list[UUID]


class WarRoom(Contract):
    case_id: UUID
    sequence: Count
    since_sequence: Count
    counts: RoomCounts
    questions: list[RoomQuestion]
    changes: list[RoomChange]
    handover: RoomHandover


def _handover(questions: list[RoomQuestion], changes: list[RoomChange]) -> RoomHandover:
    """Index the chosen interval, but keep earlier unfinished work visible."""
    progress, assignments, affected = [], [], set()
    for change in changes:
        if change.kind == "assigned":
            assignments.append(change.sequence)
        else:
            progress.append(change.sequence)
            affected.update(change.affected_question_ids)

    # Stable sorting keeps registration order within each urgency group.
    order = {"needs_review": 0, "unanswered": 1, "unresolved": 1}
    pending = [q for q in questions if q.action_required]
    pending.sort(key=lambda q: order.get(q.current.status, 2))
    return RoomHandover(
        progress_sequences=progress,
        assignment_sequences=assignments,
        affected_question_ids=[
            q.question_id for q in questions if q.question_id in affected
        ],
        followup_question_ids=[q.question_id for q in pending],
    )


def _change(change: MemoryChange, previous: tuple[int, Verdict] | None) -> RoomChange:
    item = change.payload
    reason = None
    answer_change = None
    if isinstance(item, QuestionOpened):
        reason = item.proposition
    elif isinstance(item, AnswerVersion):
        reason = item.confirmation.reason if item.confirmation else item.change_reason
        if previous is None:
            comparison = "first"
        elif previous[1] == item.verdict:
            comparison = "same_verdict"
        else:
            comparison = "changed_verdict"
        answer_change = AnswerChange(
            previous_answer_sequence=previous[0] if previous else None,
            previous_verdict=previous[1] if previous else None,
            verdict=item.verdict,
            comparison=comparison,
        )
    elif isinstance(item, (FieldCorrection, MembershipCorrection)):
        reason = item.reason
    elif isinstance(item, CaseMembership):
        reason = f"人工调整案件成员，加入 {len(item.added)} 条，移除 {len(item.removed_alert_ids)} 条"
    return RoomChange(
        sequence=item.sequence,
        kind="corrected" if isinstance(item, (CaseMembership, MembershipCorrection)) else item.kind,
        recorded_at=item.recorded_at,
        actor_id=item.actor_id,
        service_name=item.service_name
        if isinstance(item, (IncidentInflow, MaterialRevision))
        else None,
        affected_question_ids=change.affected_question_ids,
        incident_id=item.incident_id if isinstance(item, (IncidentInflow, MembershipCorrection)) else None,
        added_count=len(item.added) if isinstance(item, (IncidentInflow, CaseMembership)) else None,
        assignee_id=item.assignee_id if isinstance(item, Assignment) else None,
        reason=reason,
        answer_change=answer_change,
    )


def _state(question: QuestionMemory) -> RoomState:
    answer = question.current_answer
    return RoomState(
        status=answer.verdict if answer else question.applicability,
        version=question.version,
        assignment_version=question.assignment_version,
        assignee_id=question.assignee_id,
        answer_sequence=answer.sequence if answer else None,
        answer=answer.answer if answer else None,
    )


def _question(case_id, question: QuestionMemory, before, sequences) -> RoomQuestion:
    # A paused answer remains reachable by its historical sequence. Its evidence
    # and limitations must not be presented as current after an invalidation.
    answer = question.current_answer
    prior = question.previous_answer_sequences
    current = _state(question)
    origin = question.origin
    from_catalog = origin.source_kind == "catalog"
    return RoomQuestion(
        question_id=question.question_id,
        text=question.origin.text,
        proposition=question.origin.proposition,
        origin_sequence=question.origin.sequence,
        source_kind=origin.source_kind,
        parent_question_id=origin.parent_question_id,
        parent_version=origin.parent_version,
        origin_run_id=origin.run_id if from_catalog else None,
        origin_option_id=(
            catalog_key(
                case_id, origin.run_id, origin.context_artifact_id, origin.question_key
            )
            if from_catalog
            else None
        ),
        opened_by=origin.actor_id,
        opened_at=origin.recorded_at,
        before=_state(before) if before else None,
        current=current,
        previous_answer_sequence=prior[-1] if prior else None,
        change_sequences=sequences,
        action_required=bool(
            current.status in {"unanswered", "needs_review", "unresolved"}
            or question.pending_reasons
            or question.next_step
            or (answer and answer.disputed)
        ),
        support=answer.support if answer else [],
        counter=answer.counter if answer else [],
        alternatives=answer.alternatives if answer else [],
        limits=answer.limits if answer else [],
        disputed=answer.disputed if answer else [],
        change_reason=answer.change_reason if answer else None,
        pending_reasons=question.pending_reasons,
        next_step=question.next_step,
        pending_inflow_sequences=question.pending_inflow_sequences,
        pending_revision_sequences=question.pending_revision_sequences,
    )


class WarRoomProjection:
    """Observe the same verified prefix as read_memory without querying it twice."""

    def __init__(self, since_sequence: int | None = None):
        if since_sequence is not None and (
            type(since_sequence) is not int or not 0 <= since_sequence < 2**63
        ):
            raise StoreError("invalid_war_room_since_sequence", 422)
        self._automatic = since_sequence is None
        self._start = since_sequence or 0
        self._before: tuple[QuestionMemory, ...] = ()
        self._pending: tuple[int, tuple[QuestionMemory, ...], int] | None = None
        self._changes: list[RoomChange] = []
        self._answers: dict[UUID, tuple[int, Verdict]] = {}

    def observe(self, state: CaseMemory, change: MemoryChange) -> None:
        """Called immediately after apply_change. Each question version is immutable."""
        # A pause clears the current answer, yet its verdict remains the
        # comparison point, including when it predates the selected interval.
        item = change.payload
        previous = None
        if isinstance(item, AnswerVersion):
            previous = self._answers.get(item.question_id)
            self._answers[item.question_id] = item.sequence, item.verdict
        if state.sequence <= self._start:
            if state.sequence == self._start:
                self._before = tuple(state.questions)
            return
        if self._pending and not isinstance(item, Assignment):
            # The previous answer is now a comparison point. Later assignments
            # belong to the interval and cannot conceal that answer's successor.
            self._start, self._before, offset = self._pending
            self._changes = self._changes[offset:]
            self._pending = None
        self._changes.append(_change(change, previous))
        if self._automatic and isinstance(item, AnswerVersion):
            self._pending = (state.sequence, tuple(state.questions), len(self._changes))

    def finish(self, state: CaseMemory) -> WarRoom:
        if self._start > state.sequence:
            raise StoreError("invalid_war_room_since_sequence", 422)
        before = {q.question_id: q for q in self._before}
        affected = defaultdict(list)
        for change in self._changes:
            for qid in change.affected_question_ids:
                affected[qid].append(change.sequence)
        questions = [
            _question(
                state.case_id, q, before.get(q.question_id), affected[q.question_id]
            )
            for q in state.questions
        ]
        statuses = Counter(q.current.status for q in questions)
        counts = RoomCounts(
            total=len(questions),
            supported=statuses["supported"],
            refuted=statuses["refuted"],
            unresolved=statuses["unresolved"],
            needs_review=statuses["needs_review"],
            unanswered=statuses["unanswered"],
            action_required=sum(q.action_required for q in questions),
            unassigned=sum(q.current.assignee_id is None for q in questions),
            added_alerts=sum(
                c.added_count for c in self._changes if c.added_count is not None
            ),
        )
        return WarRoom(
            case_id=state.case_id,
            since_sequence=self._start,
            sequence=state.sequence,
            counts=counts,
            questions=questions,
            changes=self._changes,
            handover=_handover(questions, self._changes),
        )
