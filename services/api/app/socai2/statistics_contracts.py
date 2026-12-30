"""Read-only operational metrics. Amounts and denominators remain inspectable."""

from typing import Literal

from pydantic import AwareDatetime, Field, model_validator

from .baseline_contracts import Contract
from .grouping_contracts import GroupingQuery


class StatisticsQuery(GroupingQuery):
    time_from: AwareDatetime | None = Field(
        None, description="本资源业务时间起点，含，须带时区"
    )
    time_to: AwareDatetime | None = Field(
        None, description="本资源业务时间终点，不含，须带时区"
    )
    source_namespace: str | None = Field(
        None, min_length=1, max_length=256, description="精确匹配来源"
    )
    as_of: AwareDatetime | None = Field(
        None, description="截至时点，默认数据库观察时间，翻页须固定"
    )
    metric: str | None = Field(None, min_length=1, max_length=96)
    dimension: str | None = Field(None, min_length=1, max_length=64)
    group: str | None = Field(
        None, max_length=256, description="指定维度的值，空字符串为未记录"
    )
    limit: int = Field(50, ge=1, le=200)
    cursor: int = Field(
        0, ge=0, description="上页 next_cursor，保留同一 as_of 及筛选条件"
    )

    @model_validator(mode="after")
    def paired(self):
        if self.group is not None and self.dimension is None:
            raise ValueError("dimension_required")
        if self.cursor and self.as_of is None:
            raise ValueError("as_of_required_for_cursor")
        return self


class MetricDefinition(Contract):
    kind: Literal["sum", "mean", "ratio", "distinct", "compression"]
    unit: Literal["count", "seconds", "ratio", "tokens", "currency"]
    formula: str


class StatisticsCatalog(Contract):
    resources: dict[str, dict[str, MetricDefinition]]
    dimensions: dict[str, list[str]]
    unavailable: dict[str, str]


class MetricReading(MetricDefinition):
    value: int | float | None
    numerator: int | float | None
    denominator: int | None
    valid: int
    unknown: int
    excluded: int


class StatisticsSlice(Contract):
    key: str | None
    rows: int
    metrics: dict[str, MetricReading]


class StatisticsDetail(Contract):
    kind: str
    key: str
    at: AwareDatetime | None
    source: str | None
    dimensions: dict[str, str | None]
    refs: dict[str, str]
    times: dict[str, AwareDatetime | None]
    values: dict[str, int | float | str | None]


class StatisticsPage(Contract):
    resource: str
    as_of: AwareDatetime
    scope: StatisticsQuery
    summary: dict[str, MetricReading]
    trend: list[StatisticsSlice]
    groups: list[StatisticsSlice]
    total: int
    items: list[StatisticsDetail]
    next_cursor: int | None
