"""Immutable manual upgrade intent, independent of the first successful Run."""

from typing import Literal
from uuid import UUID, uuid5

from pydantic import Field, ValidationError, model_validator
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import MultipleResultsFound

from .baseline_contracts import Actor, Contract
from .baseline_store import C, F, StoreError, digest, encoded
from .case_allocation import CI
from .case_allocation_contracts import CaseAllocationReceipt
from .case_contracts import CaseCreate, Label
from .investigation_memory_contracts import Text

SCHEMA = "socai2.case-opening-goal.v1"
_INVALID = "case_opening_goal_invalid"


def created_case_id(tenant_id: UUID, operation_key: UUID) -> UUID:
    """The original creation key distinguishes the opening from later associations."""
    return uuid5(tenant_id, "socai2.case.create:" + str(operation_key))


class OpeningGoal(Contract):
    question_key: Literal[
        "detection_facts",
        "member_relationships",
        "behavior_nature",
        "authorization",
        "impact",
    ]
    proposition: Text
    next_step: Text


class IncidentInvestigationRequest(Contract):
    operation_key: UUID
    title: Label = Field(pattern=r"\S")
    description: str | None = Field(default=None, max_length=20000)
    expected_row_version: int = Field(strict=True, ge=1)
    opening_goal: OpeningGoal | None = Field(default=None, description="省略或为空时明确未指定调查目标。")


class OpeningStatus(Contract):
    status: Literal["unspecified", "pending", "registered"]
    goal_id: UUID | None
    question_id: UUID | None
    question_sequence: int | None


class IncidentInvestigationReceipt(Contract):
    incident_id: UUID
    allocation: CaseAllocationReceipt
    opening: OpeningStatus


class CaseCreateWithGoal(CaseCreate):
    opening_goal: OpeningGoal

    @model_validator(mode="after")
    def one_incident(self):
        if len(self.incident_ids) != 1 or self.alert_ids:
            raise ValueError(
                "An opening goal requires exactly one incident and no separate alerts"
            )
        return self


class OpeningRecord(Contract):
    goal_id: UUID
    case_id: UUID
    incident_id: UUID
    operation_key: UUID
    actor_id: UUID
    scope: Literal["whole_case"]
    source: Literal["manual_upgrade"]
    opening_goal: OpeningGoal


async def save_opening(
    store,
    case_id: UUID,
    request: CaseCreateWithGoal,
    actor: Actor,
    receipt: CaseAllocationReceipt,
) -> None:
    """Keep the goal and allocation in the caller's Case creation transaction."""
    if (
        len(request.incident_ids) != 1
        or request.alert_ids
        or receipt.operation_key != request.operation_key
        or receipt.requested_case_id is not None
        or receipt.primary_case_id != case_id
        or receipt.continuation_root_case_id != case_id
        or receipt.receiving_case_id != case_id
        or len(receipt.allocations) != 1
        or len(receipt.incident_receivers) != 1
        or receipt.excluded_alert_ids
    ):
        raise StoreError("case_opening_goal_scope_mismatch")
    allocation = receipt.allocations[0]
    receiver = receipt.incident_receivers[0]
    if (
        not allocation.created
        or allocation.case_id != case_id
        or allocation.previous_case_id is not None
        or allocation.linked_incident_ids != request.incident_ids
        or receiver.incident_id != request.incident_ids[0]
        or receiver.active_case_id != case_id
    ):
        raise StoreError("case_opening_goal_scope_mismatch")
    record = OpeningRecord(
        goal_id=uuid5(case_id, SCHEMA),
        case_id=case_id,
        incident_id=receiver.incident_id,
        operation_key=request.operation_key,
        actor_id=actor.user_id,
        scope="whole_case",
        source="manual_upgrade",
        opening_goal=request.opening_goal,
    )
    await store.save_input_artifact(
        case_id,
        None,
        record.goal_id,
        record.model_dump(mode="json"),
        kind="source_snapshot",
        schema=SCHEMA,
        captured_at=await store.now(),
        refs=[],
        actor_id=actor.user_id,
    )


async def read_opening(store, case_id: UUID) -> OpeningRecord | None:
    goal_id = uuid5(case_id, SCHEMA)
    # A displaced or duplicate snapshot is corrupt, not a legacy Case without a goal.
    query = (
        select(F)
        .where(
            *store.where(
                F,
                or_(
                    F.c.id == goal_id,
                    and_(F.c.case_id == case_id, F.c.schema_version == SCHEMA),
                ),
            )
        )
        .limit(2)
    )
    try:
        row = await store.one(query)
    except MultipleResultsFound:
        raise StoreError(_INVALID) from None
    if row is None:
        return None
    body = row["content_json"]
    if (
        row["id"] != goal_id
        or row["case_id"] != case_id
        or row["tenant_id"] != store.tenant_id
        or row["run_id"] is not None
        or row["step_id"] is not None
        or row["kind"] != "source_snapshot"
        or row["schema_version"] != SCHEMA
        or row["material_state"] != "complete"
        or row["blob_ref"] is not None
        or not isinstance(body, dict)
        or row["size_bytes"] != len(encoded(body))
        or row["sha256"] != digest(body)
    ):
        raise StoreError(_INVALID)
    try:
        record = OpeningRecord.model_validate(body)
    except ValidationError:
        raise StoreError(_INVALID) from None
    if (
        record.goal_id != goal_id
        or record.case_id != case_id
        or created_case_id(store.tenant_id, record.operation_key) != case_id
        or record.actor_id != row["created_by"]
    ):
        raise StoreError(_INVALID)

    # Validate the original link and creator. The active receiver can change later.
    binding = await store.one(
        select(C.c.id)
        .join(CI, (C.c.id == CI.c.case_id) & (C.c.tenant_id == CI.c.tenant_id))
        .where(
            *store.where(C, C.c.id == case_id, C.c.created_by == record.actor_id),
            CI.c.incident_id == record.incident_id,
            CI.c.linked_by == record.actor_id,
            CI.c.source_operation_id == record.operation_key,
        )
    )
    if binding is None:
        raise StoreError(_INVALID)
    return record
