"""Calculated grades are independent of source severity and human management."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import field_validator, model_validator

from .baseline_contracts import Contract
from .enums import AlertStatus, WorkStatus
from .list_query_contracts import (
    AlertListQuery,
    AlertSort,
    IncidentListQuery,
    IncidentSort,
)
from .page_contracts import IncidentSubjectPage, SubjectPage

RiskKind = Literal["alert", "incident"]
Level = Literal["high", "medium", "low"]


class RiskQuery(AlertListQuery):
    kind: RiskKind
    level: Literal["high", "medium", "low", "pending"] | None = None
    ids: str | None = None
    before_id: None = None

    handling_status: AlertStatus | WorkStatus | None = None
    sort_by: AlertSort | IncidentSort | None = None

    @model_validator(mode="after")
    def validate_kind(self):
        model = IncidentListQuery if self.kind == "incident" else AlertListQuery
        model.model_validate(
            self.model_dump(
                mode="json", exclude={"kind", "level", "ids"}, exclude_none=True
            )
        )
        return self

    @field_validator("ids")
    @classmethod
    def valid_ids(cls, value):
        if value is not None:
            parts = value.split(",")
            if len(parts) > 50:
                raise ValueError("too many ids")
            return ",".join(str(UUID(part)) for part in parts)
        return value


class RiskSummary(Contract):
    revision: int | None
    level: Level | None
    rule_id: str | None
    gaps: list[str]
    assessed_at: datetime | None
    valid_until: datetime | None


class RiskFactor(Contract):
    key: str
    role: str
    effect: str
    reason: str
    refs: list[str]


class RiskDetail(Contract):
    kind: RiskKind
    subject_id: UUID
    current: RiskSummary
    selected: RiskSummary
    history: list[RiskSummary]
    factors: list[RiskFactor]


class RiskPage(Contract):
    page: IncidentSubjectPage | SubjectPage
    levels: dict[str, RiskSummary]
