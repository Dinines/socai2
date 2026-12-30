"""External update views keep historical evidence separate from current applicability."""
from datetime import datetime
from typing import Literal
from uuid import UUID

from investigation_http.case_allocation_contracts import CaseAllocationReceipt
from investigation_http.contracts import OpeningStatus
from investigation_http.run_record_contracts import RecordView


class IncidentInvestigationReceipt(RecordView):
    incident_id: UUID
    allocation: CaseAllocationReceipt
    opening: OpeningStatus


class UpdateCoverage(RecordView):
    total: int
    received: int
    processed: int
    verified: int | None
    pending: int | None


class UpdateWork(RecordView):
    task_id: UUID
    task_state: str
    attempt_id: UUID | None
    attempt_outcome: str | None
    run_id: UUID | None
    run_state: str | None
    execution_state: str
    frozen_sequence: int | None
    selected: bool | None
    verified_at: datetime | None
    proof: dict[str, str] | None
    reason_code: str


class UpdateItem(RecordView):
    change_id: UUID
    change_sequence: int
    subject_type: Literal["incident", "case"]
    subject_id: UUID
    source_type: str
    source_id: UUID
    source_version: int
    change_kind: str
    operation_key: str
    upstream_change_id: UUID | None
    before_ref: dict[str, str | int | None] | None
    after_ref: dict[str, str | int | None] | None
    target_case_ids: list[UUID]
    receiving_case_ids: list[UUID]
    impact: str
    occurred_at: datetime
    received_at: datetime | None
    processed_at: datetime | None
    verified_at: datetime | None
    received: bool
    processed: bool
    selected: bool | None
    verified: bool
    pending: bool
    processing_reason: str | None
    reason_code: str
    next_action: str
    deadline_at: datetime | None
    retry_at: datetime | None
    analysis_task_id: UUID | None
    human_task_id: UUID | None
    task_revision_id: UUID | None
    work: list[UpdateWork]


class UpdatePage(RecordView):
    observed_at: datetime
    subject_id: UUID
    change_sequence: int | None
    next_check_at: datetime | None
    coverage: UpdateCoverage
    items: list[UpdateItem]
    next_cursor: str | None


class IncidentUpdates(UpdatePage):
    subject_type: Literal["incident"]
    scope_revision: int | None
    active_case_id: UUID | None


class UpdateAssessment(RecordView):
    id: UUID
    revision: int
    origin: str
    scope_revision: int
    run_id: UUID | None


class UpdateFreshness(RecordView):
    state: str
    reasons: list[str]


class CaseUpdateStatus(UpdatePage):
    subject_type: Literal["case"]
    scope_revision: int
    current_assessment: UpdateAssessment | None
    input_freshness: UpdateFreshness
    verification: Literal["pending", "verified", "unverified"] | None
    opening: OpeningStatus | None = None
