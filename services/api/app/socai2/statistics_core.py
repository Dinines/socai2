"""Aggregate projected business facts, never raw records or an HTTP page."""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime

from .baseline_store import StoreError
from .statistics_contracts import (
    MetricDefinition,
    MetricReading,
    StatisticsDetail,
    StatisticsPage,
    StatisticsSlice,
)


@dataclass(frozen=True)
class Metric:
    kind: str
    formula: str

    def definition(self, code):
        unit = "count"
        if self.kind in {"ratio", "compression"}:
            unit = "ratio"
        elif code.endswith("_seconds"):
            unit = "seconds"
        elif code.endswith("_tokens"):
            unit = "tokens"
        elif code == "cost":
            unit = "currency"
        return MetricDefinition(kind=self.kind, formula=self.formula, unit=unit)


@dataclass(frozen=True)
class Fact:
    kind: str
    key: str
    at: datetime | None
    source: str | None
    # Missing key = outside the population. A present null is an unknown contribution.
    values: dict[str, int | float | str | None]
    dimensions: dict[str, str | None]
    refs: dict[str, str]
    times: dict[str, datetime | None] = field(default_factory=dict)


def seconds(start, end):
    if start is not None and end is not None and start <= end:
        return (end - start).total_seconds()
    return None


def _reading(rows, name, metric):
    samples = [r.values[name] for r in rows if name in r.values]
    known = [v for v in samples if v is not None]
    n = len(known)
    denominator = None
    if metric.kind == "distinct":
        value = numerator = len(set(known))
    elif metric.kind == "sum":
        value = numerator = sum(known)
    else:
        denominator = n
        numerator = n - len(set(known)) if metric.kind == "compression" else sum(known)
        value = numerator / n if n else None
    if samples and not known:
        numerator = value = None
    return MetricReading(
        **metric.definition(name).model_dump(),
        value=value,
        numerator=numerator,
        denominator=denominator,
        valid=n,
        unknown=len(samples) - n,
        excluded=len(rows) - len(samples),
    )


def _summarize(rows, metrics):
    return {key: _reading(rows, key, metric) for key, metric in metrics.items()}


def _slices(rows, metrics, key):
    buckets = defaultdict(list)
    for row in rows:
        buckets[key(row)].append(row)
    return [
        StatisticsSlice(key=k, rows=len(part), metrics=_summarize(part, metrics))
        for k, part in sorted(buckets.items(), key=lambda kv: (kv[0] is None, kv[0]))
    ]


def check_scope(query, module):
    if query.metric is not None and query.metric not in module.METRICS:
        raise StoreError("unsupported_metric", 422)
    if query.dimension is not None and query.dimension not in (
        "source",
        *module.DIMENSIONS,
    ):
        raise StoreError("unsupported_dimension", 422)


def aggregate(resource, module, facts, query, as_of):
    metrics = module.METRICS
    if query.metric:
        metrics = {query.metric: metrics[query.metric]}

    def dimension(row):
        return (
            row.source
            if query.dimension == "source"
            else row.dimensions.get(query.dimension)
        )

    def included(row):
        if query.source_namespace is not None and row.source != query.source_namespace:
            return False
        if query.group is not None and (dimension(row) or "") != query.group:
            return False
        if row.at is None:
            return query.time_from is None and query.time_to is None
        return (query.time_from is None or row.at >= query.time_from) and (
            query.time_to is None or row.at < query.time_to
        )

    rows = [row for row in facts if included(row)]
    summary = _summarize(rows, metrics)
    trend = _slices(
        rows,
        metrics,
        lambda r: r.at.astimezone(UTC).date().isoformat() if r.at else None,
    )
    groups = _slices(rows, metrics, dimension) if query.dimension else []
    # Drill-down includes unknowns. Keep excluded counts in the original population.
    if query.metric:
        rows = [row for row in rows if query.metric in row.values]
    rows.sort(key=lambda r: (r.at is not None, r.at, r.kind, r.key), reverse=True)
    end = query.cursor + query.limit
    items = [
        StatisticsDetail(
            kind=r.kind,
            key=r.key,
            at=r.at,
            source=r.source,
            dimensions=r.dimensions,
            refs=r.refs,
            times=r.times,
            values={k: v for k, v in r.values.items() if k in metrics},
        )
        for r in rows[query.cursor : end]
    ]
    return StatisticsPage(
        resource=resource,
        as_of=as_of,
        scope=query.model_copy(update={"as_of": as_of}),
        summary=summary,
        trend=trend,
        groups=groups,
        total=len(rows),
        items=items,
        next_cursor=end if end < len(rows) else None,
    )
