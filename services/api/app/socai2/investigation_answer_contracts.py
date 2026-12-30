"""Contracts for a single model pass over an immutable investigation packet."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, AwareDatetime, Field, JsonValue

from .baseline_contracts import Contract
from .investigation_memory_contracts import (
    BoundField,
    CandidateSource,
    FirstCheckProof,
    Verdict,
    Version,
)
from .investigation_periodic import MemoryOwner

REQUEST_SCHEMA = "socai2.investigation-answer-request.v1"
RESPONSE_SCHEMA = "socai2.investigation-answer-response.v1"
REVIEW_SCHEMA = "socai2.investigation-answer-review.v1"


def _nonblank(value: str) -> str:
    if not value.strip() or "\x00" in value:
        raise ValueError("Empty or invalid answer text")
    value.encode("utf-8")
    return value


# Retain the model's exact spelling. Local checks do not depend on a
# provider's support for regular expressions in the wire schema.
Text = Annotated[str, AfterValidator(_nonblank)]
Execution = Literal["returned", "not_sent", "failed", "unknown"]
Delivery = Literal["complete", "partial", "none"]
Freshness = Literal["current", "stale", "unknown"]


class MemoryAnalysisRequest(Contract):
    operation_key: UUID
    prepared_artifact_id: UUID


class MemoryFollowupRequest(Contract):
    operation_key: UUID
    analysis_id: UUID


class FieldCheck(Contract):
    ref: Text
    direction: Literal["support", "counter", "context", "unknown"]
    reason: Text


class FeedbackCheck(Contract):
    ref: Text
    decision: Literal["adopted", "partial", "pending", "not_adopted"]
    reason: Text
    impact: Text


class ReplyCheck(FeedbackCheck):
    """Assessment of a direct statement, separate from a delegated task result."""


class FollowupChange(Contract):
    question: str
    ref: str
    issue: Literal["missing_check", "direction_conflict"]
    before: FieldCheck | None
    after: FieldCheck | None
    status: Literal["checked", "disputed", "missing", "invalid"]


class QuestionAnswer(Contract):
    question: Text
    verdict: Verdict
    answer: Text
    checks: list[FieldCheck]
    change_reason: Text
    gaps: list[Text]
    next_step: Text | None


class AnswerOutput(Contract):
    answers: list[QuestionAnswer]


class QuestionReview(Contract):
    knowledge_refs: list[Text] = Field(default_factory=list, exclude_if=lambda v: not v)
    question: str
    question_id: UUID
    version: Version
    status: Literal["candidate", "rejected"]
    answer: QuestionAnswer | None
    issues: list[str]
    feedback_checks: list[FeedbackCheck] = Field(default_factory=list, exclude_if=lambda v: not v)
    reply_checks: list[ReplyCheck] = Field(default_factory=list, exclude_if=lambda v: not v)


class MemoryAnalysisReceipt(Contract):
    analysis_id: UUID
    execution: Execution
    delivery: Delivery
    freshness: Freshness
    candidate_count: int = Field(ge=0)
    rejected_count: int = Field(ge=0)


class MemoryAnalysisRecord(MemoryOwner):
    receipt: MemoryAnalysisReceipt
    case_id: UUID
    prepared_artifact_id: UUID
    run_id: UUID
    sequence: Version
    claimed_at: AwareDatetime
    completed_at: AwareDatetime | None
    request: dict[str, JsonValue]
    mapping: dict[str, dict[str, JsonValue]]
    response: dict[str, JsonValue] | None
    questions: list[QuestionReview]
    issues: list[str]
    parent_analysis_id: UUID | None = None
    changes: list[FollowupChange] = Field(default_factory=list)


class CandidateField(Contract):
    ref: Text
    field: BoundField
    inflow_sequence: Version | None


class CandidateReplySource(Contract):
    reply_id: UUID
    question_id: UUID
    version: Version
    author_id: UUID
    position: Version
    statement_sha256: Text


class CandidateFeedbackSource(Contract):
    task_id: UUID
    task_revision_id: UUID
    revision: Version


class CandidatePreview(Contract):
    knowledge_refs: list[Text] = Field(default_factory=list, exclude=True)
    source: CandidateSource
    question_id: UUID
    version: Version
    sequence: Version
    prepared_artifact_id: UUID
    result_artifact_id: UUID
    run_id: UUID
    context_artifact_id: UUID
    target_question_id: Text
    answer: QuestionAnswer
    fields: list[CandidateField]
    feedback_checks: list[FeedbackCheck] = Field(default_factory=list, exclude_if=lambda v: not v)
    reply_checks: list[ReplyCheck] = Field(default_factory=list, exclude_if=lambda v: not v)
    reply_sources: dict[Text, CandidateReplySource] = Field(
        default_factory=dict, exclude_if=lambda v: not v
    )
    feedback_sources: dict[Text, CandidateFeedbackSource] = Field(
        default_factory=dict, exclude_if=lambda v: not v
    )
    first_check: FirstCheckProof | None = None
