"""Business view of same-question disagreements. Source IDs stay server-side."""

from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, model_validator

from .baseline_contracts import Contract
from .investigation_memory_contracts import (
    BoundField,
    DirectionDecision,
    DirectionDispute,
    Text,
    Verdict,
    Version,
)
from .investigation_war_room import Count


class DirectionChoice(DirectionDecision):
    """One explicit decision for one field."""


class DirectionReviewItem(DirectionDispute):
    """Comparison against the prior formal direction, without a source leaf."""


class DirectionReviewOption(Contract):
    option_id: UUID
    run_id: UUID
    prior_answer_sequence: Version
    prior_answer: Text
    items: list[DirectionReviewItem] = Field(min_length=1)
    retained_support: list[BoundField]
    retained_counter: list[BoundField]


class DirectionReviewBody(Contract):
    operation_key: UUID
    option_id: UUID
    expected_version: Version
    decisions: list[DirectionChoice] = Field(min_length=1)
    verdict: Verdict
    answer: Text
    change_reason: Text
    gaps: list[Text]
    next_step: Text | None

    @model_validator(mode="after")
    def require_manual_decisions(self):
        if len({d.ref for d in self.decisions}) != len(self.decisions):
            raise ValueError("Duplicate field decision")
        if (
            any(d.direction == "unknown" for d in self.decisions)
            and self.verdict != "unresolved"
        ):
            raise ValueError("An undecided field requires an unresolved answer")
        if self.verdict == "unresolved" and (not self.gaps or not self.next_step):
            raise ValueError("An unresolved answer needs a gap and a next step")
        return self


class DirectionReviewRecord(Contract):
    sequence: Version
    version: Version
    actor_id: UUID
    recorded_at: AwareDatetime
    option: DirectionReviewOption
    decisions: list[DirectionChoice] = Field(min_length=1)
    verdict: Verdict
    answer: Text
    change_reason: Text
    gaps: list[Text]
    next_step: Text | None


class DirectionQuestion(Contract):
    question_id: UUID
    version: Version
    options: list[DirectionReviewOption]
    reviews: list[DirectionReviewRecord]
    unavailable_reason: (
        Literal[
            "case_closed",
            "source_unavailable",
            "memory_dispute_ineligible",
            "memory_dispute_invalid",
            "memory_dispute_stale",
            "memory_material_changed",
        ]
        | None
    )


class DirectionReviewPage(Contract):
    case_id: UUID
    sequence: Count
    questions: list[DirectionQuestion]
