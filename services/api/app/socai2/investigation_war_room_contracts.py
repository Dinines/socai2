"""Business selections for War Room. Internal analysis and C1 keys stay server-side."""

from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from .baseline_contracts import Contract, EvidenceRef, Scope
from .investigation_memory_contracts import (
    BoundField,
    CandidateMemberCheck,
    Text,
    Verdict,
    Version,
)
from .investigation_war_room import Count

Finding = Literal["support", "counter", "unrelated"]


class CatalogAnswer(Contract):
    result_id: UUID
    state: Literal["open", "answered", "unresolved", "not_attempted"]
    answer: str | None
    scope: Scope
    evidence_refs: list[EvidenceRef]
    limitations: list[str]


class CatalogOption(Contract):
    option_id: UUID
    run_id: UUID
    text: str
    evidence_requirements: list[str]
    scope: Scope
    registered_question_ids: list[UUID] = Field(default_factory=list)
    answer: CatalogAnswer | None = None


class AssigneeOption(Contract):
    user_id: UUID
    display_name: Text


class CandidateEvidence(Contract):
    ref: Text
    direction: Literal["support", "counter", "context", "unknown"]
    reason: Text
    field: BoundField
    inflow_sequence: Version | None
    allowed_findings: list[Finding]


class RequiredCheck(Contract):
    inflow_sequence: Version
    alert_id: UUID
    refs: list[Text]


class CandidateFeedbackCheck(Contract):
    task_id: UUID
    task_revision_id: UUID
    revision: Version
    decision: Literal["adopted", "partial", "pending", "not_adopted"]
    reason: Text
    impact: Text


class KnowledgeAssessment(Contract):
    verdict: str
    rationale: str


class CandidateKnowledgeRef(Contract):
    item_id: UUID
    alias: str
    event_time: str
    triage: KnowledgeAssessment | None
    feedback: KnowledgeAssessment | None


class CandidateOption(Contract):
    knowledge_refs: list[CandidateKnowledgeRef] = Field(default_factory=list)
    option_id: UUID
    run_id: UUID
    version: Version
    sequence: Version
    verdict: Verdict
    answer: Text
    change_reason: Text
    gaps: list[Text]
    next_step: Text | None
    fields: list[CandidateEvidence]
    required_checks: list[RequiredCheck]
    feedback_checks: list[CandidateFeedbackCheck]


class InvestigationQuery(Contract):
    source: Text
    state: Literal[
        "unavailable", "not_queried", "empty", "failed", "unknown", "returned"
    ]
    scope: Scope | None
    reason: Text | None


class QuestionInvestigation(Contract):
    state: Literal["pending", "accepted", "running", "checked", "blocked", "unknown"]
    task_id: UUID | None
    attempt_no: Version | None
    run_id: UUID | None
    accepted_question_version: Version | None
    accepted_scope_revision: Count | None
    question_version: Version | None
    scope_revision: Version | None
    checked_scope: Scope | None
    fields: list[BoundField]
    queries: list[InvestigationQuery]
    gaps: list[Text]
    next_step: Text | None
    stop_reason: Text | None


class RecheckBody(Contract):
    operation_key: UUID
    expected_version: Version
    expected_scope_revision: Count
    basis_digest: str = Field(pattern=r"^[0-9a-f]{64}$")


class FeedbackChange(Contract):
    task_id: UUID
    previous_revision_id: UUID | None
    task_revision_id: UUID
    change: Literal["added", "changed", "withdrawn"]


class RecheckWork(Contract):
    work_id: UUID | None
    question_id: UUID
    question_version: Version
    scope_revision: Count
    answer_sequence: Version | None
    basis_digest: str
    materials: dict[UUID, UUID | None]
    feedback: list[FeedbackChange]
    state: Literal["available", "accepted", "answered", "stale"]
    answered_sequence: Version | None = None


class FeedbackReview(Contract):
    """Coverage of a human statement, independent of agreement or adoption."""

    task_id: UUID
    task_revision_id: UUID
    revision: Version
    checked: bool
    reason: Literal[
        "checked",
        "unchanged",
        "candidate_checked",
        "added",
        "changed",
        "withdrawn",
        "withdrawal_checked",
        "outside_scope",
        "awaiting_feedback",
    ]
    checked_revision_id: UUID | None
    answer_sequence: Version | None


class QuestionActions(Contract):
    feedback_reviews: list[FeedbackReview] = Field(default_factory=list)
    recheck: RecheckWork | None = None
    question_id: UUID
    version: Version
    assignment_version: Count
    assignee_id: UUID | None
    can_assign: bool
    can_investigate: bool
    investigate_reason: (
        Literal[
            "case_closed",
            "no_pending_input",
            "already_accepted",
            "input_changed",
            "source_unavailable",
        ]
        | None
    )
    investigation: QuestionInvestigation | None
    candidates: list[CandidateOption]
    candidate_reason: (
        Literal["case_closed", "no_candidate", "candidate_stale", "revision_pending"]
        | None
    )


class WarRoomActions(Contract):
    case_id: UUID
    sequence: Count
    tenant_id: UUID
    actor_id: UUID
    read_only_reason: Literal["case_closed"] | None
    can_open: bool
    open_reason: Literal["case_closed"] | None
    catalog: list[CatalogOption]
    catalog_reason: Literal["case_closed", "no_catalog", "no_available_question"] | None
    assignees: list[AssigneeOption]
    questions: list[QuestionActions]


class OpenBody(Contract):
    operation_key: UUID
    proposition: Text
    next_step: Text | None = None
    option_id: UUID | None = None
    parent_question_id: UUID | None = None
    expected_parent_version: Version | None = None
    assignee_id: UUID | None = None

    @model_validator(mode="after")
    def validate_source(self):
        if (self.parent_question_id is None) != (self.expected_parent_version is None):
            raise ValueError("parent question and version must occur together")
        if self.parent_question_id is not None and self.option_id is not None:
            raise ValueError("choose a catalog item or a parent question")
        return self


class AssignBody(Contract):
    operation_key: UUID
    expected_assignment_version: Count
    assignee_id: UUID | None


class ConfirmBody(Contract):
    knowledge_item_ids: list[UUID] = Field(default_factory=list)
    operation_key: UUID
    option_id: UUID
    expected_version: Version
    reason: Text
    checks: list[CandidateMemberCheck]


class ActionReceipt(Contract):
    case_id: UUID
    question_id: UUID
    operation_key: UUID
    sequence: Version


class ConfirmReceipt(ActionReceipt):
    adopted_knowledge_item_ids: list[UUID]


class OpenReceipt(ActionReceipt):
    assignment_sequence: Version | None = None
