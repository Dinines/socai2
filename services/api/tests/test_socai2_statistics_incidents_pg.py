"""Incident statistics on the existing isolated PostgreSQL flow."""

from uuid import uuid4

import pytest
from app.models import socai2 as m
from app.socai2 import statistics_incidents as incidents
from app.socai2.grouping_contracts import GroupingQuery
from app.socai2.grouping_summary import GroupingSummaryService
from app.socai2.statistics_contracts import StatisticsQuery
from app.socai2.statistics_core import aggregate
from sqlalchemy.ext.asyncio import async_sessionmaker
from test_socai2_activity_flow_pg import PG_PROFILE, Flow, isolated_activity_pg
from test_socai2_activity_snapshot_pg import _add
from test_socai2_membership_reviews_pg import ReviewFlow

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(not PG_PROFILE, reason="isolated activity PG required"),
]


async def _read(f, **scope):
    query = StatisticsQuery(**scope)
    async with f.tasks.transaction(f.tenant, readonly=True) as store:
        at = query.as_of or await store.now()
        facts = await incidents.load(store, query, at)
        return aggregate("incidents", incidents, facts, query, at)


async def test_grouping_and_first_diagnosis(monkeypatch):
    async with isolated_activity_pg(monkeypatch) as args:
        f = Flow(*args, "deadline")
        await f.baseline()
        await f.add(f.ports[1])
        async with f.tasks.transaction(f.tenant) as store:
            await _add(
                store,
                m.Alerts,
                title="Alert",
                source_namespace="lyc-ungrouped",
                source_identity_key=uuid4().hex,
                event_time=f.event_time,
                event_time_source="source",
            )
        page = await _read(f, time_from=f.event_time, dimension="diagnosis")
        summary = await GroupingSummaryService(f.tasks.sessions).read(
            f.tenant, GroupingQuery(time_from=f.event_time)
        )
        for key in (
            "alert_count",
            "grouped_alert_count",
            "ungrouped_alert_count",
            "incident_count",
            "compression_rate",
        ):
            assert page.summary[key].value == getattr(summary, key)
        assert page.summary["compression_rate"].value == 0.5
        assert page.summary["ungrouped_alert_count"].value == 1
        assert page.summary["diagnosis_seconds"].valid == 1
        assert page.summary["escalated_incident_count"].value == 1
        assert page.summary["escalation_rate"].denominator == 1
        detail = await _read(f, metric="diagnosis_seconds")
        assert detail.total == 1
        assert detail.items[0].refs["run_id"] == str(f.first_incident)
        assert detail.items[0].refs["case_id"] == str(f.cid)


async def test_corrected_membership_and_single_alert_case(monkeypatch):
    async with isolated_activity_pg(monkeypatch) as (writer, _, tenant, actor):
        f = ReviewFlow(
            async_sessionmaker(writer, expire_on_commit=False), tenant, actor
        )
        await f.add(f.old, f.moving, "high")
        await f.add(f.target, f.other, "low")
        await f.create(alert_ids=[f.moving])
        before = await _read(f)
        assert before.summary["escalation_rate"].value == 0
        await f.create(incident_ids=[f.target])
        _, command = await f.plan()
        await f.review(command)
        after = await _read(f)
        assert after.summary["incident_count"].value == 1
        assert after.summary["escalation_rate"].value == 1
        assert {x.refs["incident_id"] for x in after.items} == {str(f.target)}
        historical = await _read(f, as_of=before.as_of)
        assert historical.items == before.items
        assert historical.summary["incident_count"].value == 2
