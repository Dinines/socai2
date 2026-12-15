"""Internal, immutable input and read contracts for a question memory snapshot."""

from typing import Literal
from uuid import UUID

from pydantic import (
    AwareDatetime,
    Field,
    JsonValue,
    StrictBool,
    field_validator,
    model_validator,
)

from .baseline_contracts import Contract
from .investigation_memory_contracts import FieldRef, Version
from .investigation_periodic import MemoryOwner

SCHEMA = "socai2.investigation-context.v1"
FIELD_MAP_PROTOCOL = "socai2.question-field-map.v1"
SOURCE_MAP_PROTOCOL = "socai2.question-field-map.v2"
Mode = Literal["single", "batched", "blocked"]
Coverage = Literal["complete", "partial"]
HistoryStatus = Literal[
    "matched", "empty", "not_queried", "partial", "failed", "unknown"
]


class PendingContextRequest(Contract):
    """Select the pending questions already linked by this Run's C1."""

    operation_key: UUID
    run_id: UUID


class MemoryContextRequest(Contract):
    operation_key: UUID
    run_id: UUID
    context_artifact_id: UUID
    expected_sequence: Version
    question_ids: list[UUID] = Field(min_length=1)

    @field_validator("question_ids")
    @classmethod
    def unique_questions(cls, value):
        if len(value) != len(set(value)):
            raise ValueError("Duplicate question")
        return value


class ContextProfile(Contract):
    max_packet_bytes: Version
    max_concurrency: Version
    use_history: StrictBool
    observation_paths: list[str] = Field(min_length=1)

    @field_validator("observation_paths")
    @classmethod
    def material_paths(cls, value):
        if len(set(value)) != len(value):
            raise ValueError("Duplicate material selector")
        for path in value:
            if len(path) > 2000:
                raise ValueError("Observation pointer too long")
            FieldRef.validate_pointer(path)
        return value


class ContextPacket(Contract):
    number: Version
    bytes_used: Version
    view: dict[str, list[dict[str, JsonValue]]]


class MemoryContextReceipt(Contract):
    artifact_id: UUID
    sequence: Version
    mode: Mode
    packet_count: int = Field(strict=True, ge=0)
    coverage: Coverage
    history_status: HistoryStatus


def uses_field_map(packets, gaps):
    return (
        not gaps and len(packets) == 1
        and len(packets[0].view.get("questions", [])) == 1
    )


def answer_protocol_for(packets, gaps):
    """Choose once from the final, budgeted view, never from current case state."""
    if not uses_field_map(packets, gaps):
        return None
    question = packets[0].view["questions"][0]
    if any(
        item.get("ref")
        for key in ("task_feedback", "human_statements")
        for item in question.get(key, [])
    ):
        return SOURCE_MAP_PROTOCOL
    return FIELD_MAP_PROTOCOL


class PreparedContext(MemoryOwner):
    artifact_id: UUID
    case_id: UUID
    run_id: UUID
    context_artifact_id: UUID
    sequence: Version
    scope_revision: Version
    captured_at: AwareDatetime
    profile: ContextProfile
    mode: Mode
    coverage: Coverage
    sources: dict[str, dict[str, JsonValue]]
    packets: list[ContextPacket]
    gaps: list[dict[str, JsonValue]]
    history: dict[str, JsonValue]
    # Persist the choice before metering. An unmarked snapshot must replay byte for byte.
    answer_protocol: Literal[
        "socai2.question-field-map.v1", "socai2.question-field-map.v2"
    ] | None = Field(default=None, exclude_if=lambda value: value is None)

    @model_validator(mode="after")
    def check_protocol(self):
        if self.answer_protocol is not None and (
            self.answer_protocol not in (FIELD_MAP_PROTOCOL, SOURCE_MAP_PROTOCOL)
            or self.mode != "single"
            or self.coverage != "complete"
            or not uses_field_map(self.packets, self.gaps)
            or (
                self.answer_protocol == SOURCE_MAP_PROTOCOL
                and answer_protocol_for(self.packets, self.gaps) != SOURCE_MAP_PROTOCOL
            )
        ):
            raise ValueError("Protocol does not match the frozen question packet")
        return self

    def receipt(self) -> MemoryContextReceipt:
        return MemoryContextReceipt(
            artifact_id=self.artifact_id,
            sequence=self.sequence,
            mode=self.mode,
            packet_count=len(self.packets),
            coverage=self.coverage,
            history_status=self.history["status"],
        )
