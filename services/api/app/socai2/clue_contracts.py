"""Shared read contract for current-material clues."""

from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, model_validator

from .baseline_contracts import Contract


class ClueQuery(Contract):
    object_id: UUID | None = None
    time_from: AwareDatetime | None = None
    time_to: AwareDatetime | None = None
    limit: int = Field(default=20, ge=1, le=100)
    cursor: str | None = Field(default=None, min_length=1, max_length=4096)

    @model_validator(mode="after")
    def validate_query(self):
        if (self.time_from is None) != (self.time_to is None) or (
            self.time_from is not None and self.time_from >= self.time_to
        ):
            raise ValueError("invalid_window")
        if self.cursor and not self.object_id:
            raise ValueError("cursor_requires_seed")
        return self


class ClueCoverage(Contract):
    alert_id: UUID
    material_id: UUID | None
    indexed: bool


class ClueObject(Contract):
    object_id: UUID
    alert_id: UUID
    material_id: UUID
    event_time: AwareDatetime | None
    object_type: str
    source_path: str
    value: str
    value_kind: str | None
    device: str | None
    algorithm: str | None
    searchable: bool


class ClueHit(Contract):
    alert_id: UUID
    material_id: UUID
    event_time: AwareDatetime
    source_paths: list[str]
    reason: str


class CluePage(Contract):
    subject_type: Literal["alert", "incident", "case"]
    subject_id: UUID
    status: Literal[
        "available",
        "matched",
        "empty",
        "unindexed",
        "identity_insufficient",
        "time_required",
    ]
    coverage: list[ClueCoverage]
    objects: list[ClueObject]
    seed: ClueObject | None
    hits: list[ClueHit]
    total: int = Field(ge=0, description="命中告警数。未查询时为零，请结合状态判断。")
    unindexed_count: int | None = Field(
        description="同来源窗口内其他告警缺少当前结构化索引的数量，未查询时为空。"
    )
    next_cursor: str | None
    time_from: AwareDatetime | None
    time_to: AwareDatetime | None
