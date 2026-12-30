"""Public projections for a human decision. No raw decision report or internal locks."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, StrictBool, StrictInt, model_validator

from .baseline_contracts import Contract

Nonblank = Annotated[str, Field(pattern=r"\S")]


class MembershipIntent(Contract):
    target_incident_id: UUID | None = None
    split: StrictBool = False

    @model_validator(mode="after")
    def one_destination(self):
        if self.split == (self.target_incident_id is not None):
            raise ValueError("Choose one target or split")
        return self


class MembershipVersions(Contract):
    material_id: UUID
    material_revision: StrictInt
    membership_id: UUID
    source_version: StrictInt
    target_version: StrictInt | None
    source_member_version: StrictInt
    target_member_version: StrictInt | None


class MembershipReview(MembershipIntent):
    expected: MembershipVersions
    preview_id: str = Field(pattern="^[0-9a-f]{64}$")
    operation_key: Nonblank
    reason: Nonblank
    basis: Nonblank


class MembershipSide(Contract):
    incident_id: UUID | None
    before_count: int
    after_count: int
    before_risk: str | None
    after_risk: str
    before_priority: float | None
    after_priority: float
    added: list[UUID]
    removed: list[UUID]
    diagnosis: Literal["stop", "check", "initial"]
    affected_task_ids: list[UUID]
    previous_diagnosis_id: UUID | None


class MembershipCase(Contract):
    case_id: UUID
    scope_revision: int
    has_member: bool
    excluded: bool
    linked_incident_ids: list[UUID]
    receiver: bool
    action: str
    transfer_incident_ids: list[UUID]


class MembershipReference(Contract):
    alert_id: UUID
    material_id: UUID
    revision: int
    role: str
    path: str


class MembershipQuestion(Contract):
    case_id: UUID
    question_id: UUID
    version: int
    reason: Literal["referenced_member", "incident_inflow"]
    references: list[MembershipReference]


class MembershipPreview(Contract):
    preview_id: str
    expected: MembershipVersions
    source: MembershipSide
    target: MembershipSide
    cases: list[MembershipCase]
    questions: list[MembershipQuestion]
    rule_version: str


class MembershipReceipt(MembershipPreview):
    decision_id: UUID
    source_incident_id: UUID
    target_incident_id: UUID
    source_change: int
    target_change: int
    membership_id: UUID
    incident_task_id: UUID | None
    receiving_case_id: UUID | None
    case_task_id: UUID | None
    decided_at: AwareDatetime


class MembershipCandidate(Contract):
    incident_id: UUID
    eligible: bool
    reasons: list[str]
    matches: list[str]


class MembershipEntry(Contract):
    membership_id: UUID
    member_version: int | None
    material_id: UUID | None
    source_incident_id: UUID | None
    target_incident_id: UUID
    linked_at: AwareDatetime
    unlinked_at: AwareDatetime | None
    rule_version: str | None
    action: Literal["new_incident", "join", "move", "split", "legacy"]
    decision_id: UUID | None
    actor_id: UUID | None
    basis: str | None
    reasons: list[str]
    candidates: list[MembershipCandidate]
    receipt: MembershipReceipt | None
    alert_task_id: UUID | None
    incident_task_id: UUID | None


class MembershipHistory(Contract):
    items: list[MembershipEntry]
    next_cursor: str | None
