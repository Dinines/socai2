"""Versioned human statements. A reply never supplies a new judgment or evidence."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, field_validator

from .baseline_contracts import Contract
from .investigation_memory_contracts import Version
from .investigation_war_room import Count

ReplyText = Annotated[str, Field(min_length=1, max_length=20000, pattern=r"\S")]


class AssessmentTarget(Contract):
    kind: Literal["assessment"]
    assessment_id: UUID


class SavedAssessmentTarget(AssessmentTarget):
    revision: Version


class QuestionTarget(Contract):
    kind: Literal["question"]
    question_id: UUID
    version: Version


class ReplyBody(Contract):
    operation_key: UUID
    target: AssessmentTarget | QuestionTarget = Field(discriminator="kind")
    body: ReplyText

    @field_validator("body")
    @classmethod
    def plain_text(cls, value):
        if not value.strip() or "\x00" in value:
            raise ValueError("Expected nonblank text")
        return value


class Reply(Contract):
    reply_id: UUID
    case_id: UUID
    target: SavedAssessmentTarget | QuestionTarget = Field(discriminator="kind")
    body: ReplyText
    author_id: UUID
    author_name_snapshot: str
    created_at: AwareDatetime


class ReplyItem(Reply):
    is_current: bool


class ReplyPage(Contract):
    case_id: UUID
    tenant_id: UUID
    actor_id: UUID
    read_only_reason: Literal["case_closed"] | None
    items: list[ReplyItem]
    total: Count
    next_offset: Count | None
