"""Internal contracts for explicit analysis of a frozen multi-packet context."""

from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, JsonValue

from .baseline_contracts import Contract
from .investigation_answer_contracts import (
    FeedbackCheck,
    FieldCheck,
    MemoryAnalysisReceipt,
    MemoryAnalysisRequest,
    QuestionAnswer,
    QuestionReview,
    ReplyCheck,
    Text,
)
from .investigation_memory_contracts import Version
from .investigation_periodic import MemoryOwner

CLAIM_SCHEMA = "socai2.investigation-batch-plan.v1"
REQUEST_SCHEMA = "socai2.investigation-batch-request.v1"
RESPONSE_SCHEMA = "socai2.investigation-batch-response.v1"
RESULT_SCHEMA = "socai2.investigation-batch-result.v1"


class BatchStep(Contract):
    number: Version
    phase: Literal["packet", "whole", "synthesis"]
    question: Text
    question_id: UUID
    version: Version
    packet_numbers: list[Version] = Field(min_length=1)
    field_refs: list[Text] = Field(min_length=1)
    purpose: Text
    prompt_question: Text
    inputs: list[Text] = Field(min_length=1)
    outputs: list[Text] = Field(min_length=1)
    feedback_refs: list[Text] = Field(default_factory=list, exclude_if=lambda v: not v)
    reply_refs: list[Text] = Field(default_factory=list, exclude_if=lambda v: not v)


class BatchPlan(Contract):
    steps: list[BatchStep] = Field(min_length=1)
    mapping: dict[Text, dict[str, JsonValue]] = Field(min_length=1)


class BatchRelation(Contract):
    refs: list[Text] = Field(min_length=2)
    finding: Literal["consistent", "conflicting", "unrelated", "unknown"]
    reason: Text


class BatchReview(Contract):
    checks: list[FieldCheck] = Field(default_factory=list)
    finding: Text | None = None
    feedback_checks: list[FeedbackCheck] = Field(default_factory=list, exclude_if=lambda v: not v)
    reply_checks: list[ReplyCheck] = Field(default_factory=list, exclude_if=lambda v: not v)
    gaps: list[Text] = Field(default_factory=list)
    relations: list[BatchRelation] = Field(default_factory=list)
    answer: QuestionAnswer | None = None
    issues: list[Text] = Field(default_factory=list)


class BatchContinuationRequest(MemoryAnalysisRequest):
    previous_analysis_id: UUID


class PacketReuse(Contract):
    source_analysis_id: UUID
    source_step_number: Version
    source_response_id: UUID
    refs: dict[Text, Text] = Field(min_length=1)
    review: BatchReview


class PacketDecision(Contract):
    step_number: Version
    reason: Literal[
        "verified",
        "new_or_changed",
        "context_changed",
        "prior_unverified",
        "reference_changed",
        "policy_changed",
    ]
    reuse: PacketReuse | None = None


class BatchContinuation(Contract):
    previous_analysis_id: UUID
    previous_prepared_artifact_id: UUID
    previous_run_id: UUID
    previous_sequence: Version
    decisions: list[PacketDecision] = Field(min_length=1)


class BatchClaim(MemoryOwner):
    analysis_id: UUID
    operation_key: UUID
    case_id: UUID
    run_id: UUID
    prepared_artifact_id: UUID
    sequence: Version
    scope_revision: Version
    material_digest: Text
    started_at: AwareDatetime
    deadline_at: AwareDatetime
    policy_id: Text
    plan: BatchPlan
    continuation: BatchContinuation | None = None


class BatchAttempt(Contract):
    step_number: Version
    request_id: UUID
    response_id: UUID | None
    request: dict[str, JsonValue]
    response: dict[str, JsonValue] | None
    review: BatchReview | None


class BatchRecord(Contract):
    claim: BatchClaim
    attempts: list[BatchAttempt]
    receipt: MemoryAnalysisReceipt
    questions: list[QuestionReview]
    issues: list[str]
    completed_at: AwareDatetime | None
