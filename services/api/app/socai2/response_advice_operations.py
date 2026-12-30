"""Trusted internal operation bindings. No tools, commands, credentials or execution grants."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from .baseline_contracts import Contract
from .baseline_store import digest
from .response_advice import (
    AdviceAnswer,
    AdviceContext,
    AdviceSource,
    Key,
    ResponseAdvice,
    Text,
    assemble,
)
from .response_advice_catalog import TargetType


class Operation(Contract):
    operation_id: UUID
    sequence: int = Field(strict=True, ge=1, le=3)
    target_type: TargetType
    target_ref: Key
    member_refs: tuple[UUID, ...]
    evidence_refs: tuple[Key, ...] = Field(min_length=1)
    preconditions: tuple[Text, ...]
    verification: Text


class VerifyActivity(Operation):
    action_type: Literal["verify_activity"]
    # The record IDs and field references above identify the inputs to a verification.
    question: Text


class InspectAsset(Operation):
    action_type: Literal["inspect_asset"]
    target_type: Literal["asset", "endpoint"]
    asset_refs: tuple[Key, ...] = Field(min_length=1)


class MonitorActivity(Operation):
    action_type: Literal["monitor_activity"]
    signal_refs: tuple[Key, ...] = Field(min_length=1)
    observation_minutes: int = Field(strict=True, gt=0)
    escalation_condition: Text


class ReviewOnly(Operation):
    action_type: Literal["no_intervention"]
    manual_review_only: Literal[True]
    reopen_condition: Text


BoundOperation = Annotated[
    VerifyActivity | InspectAsset | MonitorActivity | ReviewOnly,
    Field(discriminator="action_type"),
]


class OperationPlan(Contract):
    schema_version: Literal["socai2.response-operations.v1"]
    source: AdviceSource
    advice_sha256: str
    operations: tuple[BoundOperation, ...] = Field(min_length=1, max_length=3)


def bind_operations(
    context: AdviceContext, answer: AdviceAnswer, advice: ResponseAdvice
) -> OperationPlan:
    """Bind aliases in their original order. Never interpret generated prose as parameters."""
    if (
        assemble(
            context,
            answer,
            advice.generated_at,
            incomplete_scope=advice.status == "partial",
        )
        != advice
    ):
        raise ValueError("operation delivery mismatch")
    operations = []
    for item, choice in zip(advice.items, answer.items, strict=True):
        target = context.targets[choice.target_id]
        fields = item.model_dump(include=set(Operation.model_fields) | {"action_type"})
        fields["operation_id"] = item.id
        if item.action_type == "verify_activity":
            fields["question"] = item.instruction
        elif item.action_type == "inspect_asset":
            fields["asset_refs"] = tuple(
                context.evidence[key].ref
                for key in sorted(target.evidence_ids)
                if context.evidence[key].role == "observation"
            )
        elif item.action_type == "monitor_activity":
            selected = target.signal_ids.intersection(choice.evidence_ids)
            if not selected:
                raise ValueError("monitoring requires a cited signal")
            # Each incident signal is the same observation across the frozen
            # members. On a single alert only explicitly selected signals apply.
            if context.source.subject_type == "incident":
                selected = target.signal_ids
            elif selected & target.address_pair and not target.address_pair <= selected:
                raise ValueError("monitoring requires both endpoints of an address pair")
            fields.update(
                signal_refs=tuple(
                    context.evidence[key].ref for key in sorted(selected)
                ),
                observation_minutes=item.observation_minutes,
                escalation_condition=item.escalation_condition,
            )
        elif item.action_type == "no_intervention":
            fields.update(
                manual_review_only=True, reopen_condition=item.escalation_condition
            )
        else:
            raise ValueError("operation binding unavailable")
        operations.append(fields)
    return OperationPlan.model_validate(
        {
            "schema_version": "socai2.response-operations.v1",
            "source": context.source,
            "advice_sha256": digest(advice.model_dump(mode="json")),
            "operations": operations,
        }
    )
