"""Case-local investigation memory. These internal commands do not adopt a Case verdict."""

import re
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    Field,
    PrivateAttr,
    field_validator,
    model_serializer,
    model_validator,
)

from .baseline_contracts import Contract, Scope

Text = Annotated[str, Field(pattern=r"\S")]
Version = Annotated[int, Field(strict=True, ge=1)]
Verdict = Literal["supported", "refuted", "unresolved"]


class FieldRef(Contract):
    material_id: UUID
    path: str = Field(max_length=2000)

    @field_validator("path")
    @classmethod
    def validate_pointer(cls, path: str) -> str:
        if not path.startswith(("/raw_json/", "/ocsf_json/")) or re.search(
            r"~(?![01])", path
        ):
            raise ValueError("Expected a JSON Pointer into a saved observation")
        return path


class OpenQuestion(Contract):
    operation_key: UUID
    run_id: UUID
    context_artifact_id: UUID
    question_key: Text
    proposition: Text
    next_step: Text | None = None


class OpenHumanQuestion(Contract):
    """Resolved War Room intent. The HTTP layer never accepts Run or C1 IDs."""

    operation_key: UUID
    proposition: Text
    next_step: Text | None = None
    assignee_id: UUID | None = None
    run_id: UUID | None = None
    context_artifact_id: UUID | None = None
    question_key: Text | None = None
    parent_question_id: UUID | None = None
    expected_parent_version: Version | None = None

    @model_validator(mode="after")
    def check_source(self):
        catalog = (self.run_id, self.context_artifact_id, self.question_key)
        parent = (self.parent_question_id, self.expected_parent_version)
        if (any(catalog) and not all(catalog)) or (any(parent) and not all(parent)) or (
            any(catalog) and any(parent)
        ):
            raise ValueError("Expected either one whole source or an independent question")
        return self


class AnswerContent(Contract):
    question_id: UUID
    verdict: Verdict
    answer: Text
    change_reason: Text
    gaps: list[Text]
    next_step: Text | None
    alternatives: list[Text] = Field(default_factory=list)
    disputed: list[Text] = Field(default_factory=list)
    limits: list[Text] = Field(default_factory=list)

    @model_validator(mode="after")
    def require_followup(self):
        if self.verdict == "unresolved" and (not self.gaps or not self.next_step):
            raise ValueError("An unresolved answer needs an explicit gap and next step")
        return self


class WriteAnswer(AnswerContent):
    operation_key: UUID
    expected_version: Version
    support: list[FieldRef]
    counter: list[FieldRef]


Direction = Literal["support", "counter", "context", "unknown"]


class DirectionSource(Contract):
    kind: Literal["followup", "refresh"]
    source_id: UUID


class DirectionDecision(Contract):
    ref: Text
    direction: Direction
    reason: Text


class ReviewDirections(WriteAnswer):
    """Explicit human answer. Source labels are resolved by the service."""

    source: DirectionSource
    decisions: list[DirectionDecision] = Field(min_length=1)

    @model_validator(mode="after")
    def require_decisions(self):
        if len({d.ref for d in self.decisions}) != len(self.decisions):
            raise ValueError("Duplicate field decision")
        if self.verdict != "unresolved" and any(
            d.direction == "unknown" for d in self.decisions
        ):
            raise ValueError("An undecided direction requires an unresolved answer")
        return self


class CandidateSource(Contract):
    kind: Literal["single", "batch"]
    analysis_id: UUID


class CandidateMemberCheck(Contract):
    ref: Text
    finding: Literal["support", "counter", "unrelated"]
    reason: Text


class ConfirmCandidate(Contract):
    knowledge_item_ids: list[UUID] = Field(default_factory=list, exclude_if=lambda v: not v)
    operation_key: UUID
    question_id: UUID
    expected_version: Version
    source: CandidateSource
    reason: Text
    checks: list[CandidateMemberCheck] = Field(default_factory=list)


class ConfirmedMember(Contract):
    alert_id: UUID
    ref: Text
    model_direction: Direction
    model_reason: Text


class FirstCheckProof(Contract):
    case_id: UUID
    question_id: UUID
    source_run_id: UUID | None
    source_context_artifact_id: UUID | None
    task_id: UUID
    attempt_id: UUID
    run_id: UUID
    context_artifact_id: UUID
    scope_revision: Version
    material_digest: str


class CandidateConfirmation(Contract):
    source: CandidateSource
    prepared_artifact_id: UUID
    result_artifact_id: UUID
    run_id: UUID
    sequence: Version
    version: Version
    reason: Text
    members: list[ConfirmedMember] = Field(default_factory=list)
    first_check: FirstCheckProof | None = None

    @model_serializer(mode="wrap")
    def retain_original_format(self, handler):
        body = handler(self)
        if self.first_check is None:
            body.pop("first_check", None)
        return body


class MemberCheck(Contract):
    inflow_sequence: Version
    alert_id: UUID
    field: FieldRef
    finding: Literal["support", "counter", "unrelated"]
    reason: Text


class RecheckAnswer(WriteAnswer):
    run_id: UUID
    context_artifact_id: UUID
    target_question_id: Text
    checks: list[MemberCheck]


class ReplacementCheck(Contract):
    revision_sequence: Version
    previous: FieldRef
    field: FieldRef
    finding: Literal["support", "counter", "unrelated"]
    reason: Text


class ReplaceAnswer(RecheckAnswer):
    replacements: list[ReplacementCheck]


class CorrectField(Contract):
    operation_key: UUID
    field: FieldRef
    reason: Text


class AssignQuestion(Contract):
    operation_key: UUID
    question_id: UUID
    expected_assignment_version: int = Field(strict=True, ge=0)
    assignee_id: UUID | None


MemoryCommand = (
    OpenQuestion
    | ReplaceAnswer
    | RecheckAnswer
    | ReviewDirections
    | ConfirmCandidate
    | WriteAnswer
    | CorrectField
    | AssignQuestion
)


class BoundField(FieldRef):
    alert_id: UUID
    revision: Version
    role: Literal["observation", "source_label"]


class DirectionDispute(Contract):
    ref: Text
    field: BoundField
    prior_direction: Literal["support", "counter"]
    model_direction: Direction
    model_reason: Text


class DirectionBasis(Contract):
    source: DirectionSource
    question_id: UUID
    version: Version
    sequence: Version
    prepared_artifact_id: UUID
    result_artifact_id: UUID
    prior_answer_sequence: Version
    items: list[DirectionDispute] = Field(min_length=1)


class DirectionReview(Contract):
    basis: DirectionBasis
    decisions: list[DirectionDecision] = Field(min_length=1)


class CheckedMember(MemberCheck):
    field: BoundField


class PendingRevision(Contract):
    revision_sequence: Version
    previous: BoundField


class CheckedReplacement(ReplacementCheck):
    previous: BoundField
    field: BoundField


class RecheckRecord(Contract):
    run_id: UUID
    context_artifact_id: UUID
    target_question_id: Text
    target_question_path: Text
    scope: Scope
    scope_revision: Version
    material_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    checks: list[CheckedMember]
    replacements: list[CheckedReplacement] = Field(default_factory=list)


class Stamp(Contract):
    sequence: Version
    actor_id: UUID
    recorded_at: AwareDatetime


class QuestionOpened(Stamp):
    kind: Literal["opened"] = "opened"
    question_id: UUID
    source_kind: Literal["catalog", "manual", "followup"] = "catalog"
    operation_key: UUID | None = None
    first_assignee_id: UUID | None = None
    parent_question_id: UUID | None = None
    parent_version: Version | None = None
    run_id: UUID | None
    context_artifact_id: UUID | None
    question_key: Text | None
    source_path: str | None
    text: str
    scope: Scope | None
    evidence_requirements: list[str]
    proposition: Text
    next_step: Text | None = None

    @model_validator(mode="after")
    def check_origin(self):
        pointers = (self.run_id, self.context_artifact_id, self.question_key, self.source_path, self.scope)
        if self.source_kind == "catalog" and not all(pointers):
            raise ValueError("Incomplete source catalog")
        if self.source_kind != "catalog" and (
            not self.operation_key or self.text != self.proposition or self.evidence_requirements
            or (any(pointers) and not all(pointers))
        ):
            raise ValueError("Invalid human question")
        if (self.operation_key is None) != (self.first_assignee_id is None):
            raise ValueError("Missing first assignment")
        if (self.parent_question_id is None) != (self.parent_version is None) or (
            self.source_kind == "followup"
        ) != (self.parent_version is not None):
            raise ValueError("Invalid parent version")
        return self

    @model_serializer(mode="wrap")
    def preserve_legacy_open(self, handler):
        body = handler(self)
        if self.operation_key is None:
            for key in ("source_kind", "operation_key", "first_assignee_id",
                        "parent_question_id", "parent_version"):
                body.pop(key, None)
        return body


class AnswerVersion(AnswerContent, Stamp):
    kind: Literal["answered"] = "answered"
    support: list[BoundField]
    counter: list[BoundField]
    previous_sequence: Version | None
    recheck: RecheckRecord | None = None
    direction_review: DirectionReview | None = None
    confirmation: CandidateConfirmation | None = None

    @model_serializer(mode="wrap")
    def serialize_answer(self, handler):
        # Preserve the shape of previous answers, including historical exports.
        data = handler(self)
        if self.direction_review is None:
            data.pop("direction_review", None)
        if self.confirmation is None:
            data.pop("confirmation", None)
        return data


class FieldCorrection(Stamp):
    kind: Literal["corrected"] = "corrected"
    field: FieldRef
    reason: Text


class RevisionField(Contract):
    previous: BoundField
    material_id: UUID | None
    revision: Version | None
    reason: Literal["changed", "unavailable"]

    @model_validator(mode="after")
    def check_replacement(self):
        if (self.material_id is None) != (self.revision is None):
            raise ValueError("A replacement must identify both material and revision")
        if self.material_id == self.previous.material_id or (
            self.reason == "changed"
            and (self.revision is None or self.revision <= self.previous.revision)
        ):
            raise ValueError("Expected a different material version")
        return self


class MaterialRevision(Contract):
    kind: Literal["material_revision"] = "material_revision"
    sequence: Version
    recorded_at: AwareDatetime
    actor_id: None = None
    service_name: Text
    service_version: Text
    changes: list[RevisionField] = Field(min_length=1)

    @model_validator(mode="after")
    def check_unique_fields(self):
        paths = {(c.previous.material_id, c.previous.path) for c in self.changes}
        if len(paths) != len(self.changes):
            raise ValueError("Duplicate material field")
        return self


class Assignment(Stamp):
    kind: Literal["assigned"] = "assigned"
    question_id: UUID
    assignee_id: UUID | None


class IncomingMember(Contract):
    alert_id: UUID
    material_id: UUID | None
    revision: Version | None

    @model_validator(mode="after")
    def require_version_pair(self):
        if (self.material_id is None) != (self.revision is None):
            raise ValueError("Expected a material and its revision, or neither")
        return self


class FeedbackDependency(Contract):
    task_id: UUID
    task_revision_id: UUID
    question_id: UUID | None
    origin_question_version: Version | None


class CaseMembership(Stamp):
    """A single manual change to one Case. Moves have two independent records."""

    kind: Literal["case_membership"] = "case_membership"
    operation_key: UUID
    scope_revision: Version
    added: list[IncomingMember]
    removed_alert_ids: list[UUID]
    feedback: list[FeedbackDependency]

    @model_validator(mode="after")
    def validate_delta(self):
        identities = [m.alert_id for m in self.added] + self.removed_alert_ids
        if not identities or len(set(identities)) != len(identities):
            raise ValueError("Expected a nonempty Case membership difference")
        return self


class IncidentInflow(Contract):
    """An allocation fact, never a human answer or a withdrawal of evidence."""

    kind: Literal["incident_inflow"] = "incident_inflow"
    sequence: Version
    recorded_at: AwareDatetime
    operation_key: UUID
    incident_id: UUID
    scope_revision: Version
    actor_id: UUID | None
    service_name: Text | None = None
    service_version: Text | None = None
    added: list[IncomingMember] = Field(min_length=1)
    feedback: list[FeedbackDependency] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_allocation(self):
        if (self.service_name is None) != (self.service_version is None) or (
            (self.actor_id is None) == (self.service_name is None)
        ):
            raise ValueError("Expected one user or a versioned service")
        if len({member.alert_id for member in self.added}) != len(self.added):
            raise ValueError("Duplicate incoming alert")
        return self


class MembershipCorrection(Stamp):
    """The member remains in this Case. Only the event association changed."""

    kind: Literal["membership_review"] = "membership_review"
    decision_id: UUID
    alert_id: UUID
    incident_id: UUID
    target_incident_id: UUID
    reason: Text


class MemoryReceipt(Contract):
    sequence: Version
    artifact_id: UUID
    affected_question_ids: list[UUID]


class MemoryChange(Contract):
    # Legacy records stopped watching answer fields when a question was paused.
    dependency_policy: Literal["current_only", "until_review"] = "current_only"
    case_id: UUID
    affected_question_ids: list[UUID]
    payload: (
        QuestionOpened
        | AnswerVersion
        | FieldCorrection
        | Assignment
        | IncidentInflow
        | CaseMembership
        | MaterialRevision
        | MembershipCorrection
    ) = Field(discriminator="kind")


class QuestionMemory(Contract):
    question_id: UUID
    question_key: str
    origin: QuestionOpened
    version: Version
    assignment_version: int = 0
    assignee_id: UUID | None = None
    applicability: Literal["unanswered", "current", "needs_review"] = "unanswered"
    previous_answer_sequences: list[int] = Field(default_factory=list)
    correction_sequences: list[int] = Field(default_factory=list)
    pending_inflow_sequences: list[int] = Field(default_factory=list)
    pending_revision_sequences: list[int] = Field(default_factory=list)
    pending_revision_fields: list[PendingRevision] = Field(default_factory=list)
    paused_fields: list[BoundField] = Field(default_factory=list)
    checked_replacements: list[CheckedReplacement] = Field(default_factory=list)
    replacement_versions: dict[UUID, IncomingMember] = Field(default_factory=dict)
    checked_members: list[CheckedMember] = Field(default_factory=list)
    last_recheck_sequence: Version | None = None
    current_answer: AnswerVersion | None = None
    pending_reasons: list[str] = Field(default_factory=list)
    next_step: str | None


class CaseMemory(BaseModel, extra="forbid"):
    """Working projection of an immutable prefix. Lookup sets are never persisted."""

    case_id: UUID
    sequence: int = 0
    questions: list[QuestionMemory] = Field(default_factory=list)
    corrections: list[FieldCorrection] = Field(default_factory=list)
    inflows: list[IncidentInflow | CaseMembership] = Field(default_factory=list)
    material_revisions: list[MaterialRevision] = Field(default_factory=list)
    _allocations: set[tuple[UUID, UUID | None]] = PrivateAttr(default_factory=set)
    # The latest formal field labels survive a pause, for comparison only.
    _last_directions: dict[UUID, dict[BoundField, str]] = PrivateAttr(
        default_factory=dict
    )
    _used: dict[tuple[UUID, str], UUID] = PrivateAttr(default_factory=dict)
    _withdrawn: set[tuple[UUID, str]] = PrivateAttr(default_factory=set)
