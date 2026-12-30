"""Check model accounting against isolated executor calls and persisted receipts."""

import pytest
from app.socai2 import statistics_models as models
from app.socai2.model_errors import ModelCallError
from app.socai2.statistics_contracts import StatisticsQuery
from app.socai2.statistics_core import aggregate
from test_socai2_activity_flow_pg import PG_PROFILE, Flow, Gateway, isolated_activity_pg


async def _page(flow, **kwargs):
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        cutoff = await store.now()
        query = StatisticsQuery(as_of=cutoff, **kwargs)
        facts = await models.load(store, query, cutoff)
        return aggregate("models", models, facts, query, cutoff)


@pytest.mark.asyncio
@pytest.mark.skipif(not PG_PROFILE, reason="isolated PG profile required")
async def test_model_steps(monkeypatch):
    async with isolated_activity_pg(monkeypatch) as (writer, reader, tenant, actor):
        flow = Flow(writer, reader, tenant, actor, "models")
        await flow.baseline()
        page = await _page(flow, dimension="scene")
        n = sum(flow.calls.values())
        assert page.total == page.summary["model_calls"].value == n
        assert page.summary["tasks"].value == page.summary["attempts"].value == 3
        assert len(page.groups) == 3
        assert page.summary["cost"].value is None
        assert page.summary["unpriced_calls"].value == n
        assert page.summary["total_tokens"].value == (
            page.summary["input_tokens"].value + page.summary["output_tokens"].value
        )
        assert all(
            i.dimensions["model"]
            and {"step_id", "task_id", "attempt_id", "run_id", "request_id"}
            <= i.refs.keys()
            for i in page.items
        )
        assert not (await _page(flow, source_namespace="lyc-unused")).items
        assert not (await _page(flow, time_to=min(i.at for i in page.items))).items


@pytest.mark.asyncio
@pytest.mark.skipif(not PG_PROFILE, reason="isolated PG profile required")
async def test_model_dispatch(monkeypatch):
    failures = iter(
        [
            ModelCallError({"exception_type": "ConnectTimeout"}),
            ModelCallError({"exception_type": "ReadTimeout", "http_status": 504}),
            TimeoutError(),
        ]
    )

    async def fail(*args, **kwargs):
        raise next(failures)

    async with isolated_activity_pg(monkeypatch) as (writer, reader, tenant, actor):
        flow = Flow(writer, reader, tenant, actor, "models")
        monkeypatch.setattr(Gateway, "complete", fail)
        monkeypatch.setattr(flow, "execute", flow.dispatch)
        for _ in range(3):
            with pytest.raises((ModelCallError, TimeoutError)):
                await flow.add(flow.ports[0])
        changed = await _page(flow, dimension="state")
        assert changed.summary["model_calls"].value == 1
        assert changed.summary["model_calls"].unknown == 1
        for name in ("timeout_calls", "unknown_calls", "unknown_token_calls"):
            assert changed.summary[name].value == 1
        assert changed.summary["total_tokens"].unknown == 1
        assert changed.summary["total_tokens"].value is None
        assert changed.summary["latency_seconds"].value is None
        assert changed.summary["failure_rate"].denominator == 0
