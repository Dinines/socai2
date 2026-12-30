"""Verify one read-only business projection through the public ASGI routes."""

import json
from pathlib import Path

import pytest
from app.socai2.grouping_contracts import GroupingQuery
from app.socai2.grouping_summary import GroupingSummaryService
from app.socai2.statistics_service import StatisticsService
from investigation_http.dependencies import statistics_service
from investigation_http.main import app
from test_socai2_proactive_http_pg import (
    create_proactive,
    proactive_body,
)
from test_socai2_proactive_http_pg import (
    proactive_http as proactive_http,  # noqa: PLC0414
)
from test_socai2_proactive_http_pg import (
    pytestmark as pytestmark,  # noqa: PLC0414
)

ROOT = "/api/v1/socai2/statistics"


@pytest.fixture
async def stats_http(proactive_http, monkeypatch):
    flow, client = proactive_http
    service = StatisticsService(flow.read.sessions)
    monkeypatch.setitem(app.dependency_overrides, statistics_service, lambda: service)
    return flow, client


@pytest.mark.asyncio
async def test_alert_cohort_trend_and_drilldown(stats_http):
    flow, client = stats_http
    for port in flow.ports:
        await flow.add(port)
    before = await flow.task_ids()
    catalog = (await client.get(ROOT + "/catalog")).json()
    saved = Path(__file__).resolve().parents[3] / "docs/integration/soc-operations-metrics.catalog.json"
    assert catalog == json.loads(saved.read_text())
    assert catalog["resources"]["alerts"]["mttd_seconds"]["unit"] == "seconds"
    assert catalog["resources"]["incidents"]["compression_rate"]["unit"] == "ratio"
    assert "mttr_recovery_seconds" in catalog["unavailable"]
    params = {"dimension": "source", "limit": 1}
    response = await client.get(ROOT + "/alerts", params=params)
    assert response.status_code == 200
    page = response.json()
    assert page["total"] == page["summary"]["alerts"]["value"] == 2
    assert page["summary"]["triage_rate"]["denominator"] == 2
    assert page["summary"]["mttd_seconds"]["value"] is None
    assert page["summary"]["mttd_seconds"]["unknown"] == 2
    assert sum(bucket["rows"] for bucket in page["trend"]) == 2
    assert page["groups"][0]["metrics"]["alerts"]["value"] == 2
    params.update(as_of=page["as_of"], cursor=page["next_cursor"])
    other = (await client.get(ROOT + "/alerts", params=params)).json()
    assert other["summary"] == page["summary"]
    assert other["next_cursor"] is None
    assert {p["items"][0]["refs"]["alert_id"] for p in (page, other)} == set(
        map(str, flow.members)
    )
    assert (
        await client.get(ROOT + "/alerts", params={"metric": "no_such_metric"})
    ).status_code == 422
    current = await GroupingSummaryService(flow.read.sessions).read(
        flow.tenant, GroupingQuery()
    )
    grouped = (
        await client.get(
            ROOT + "/incidents",
            params={
                "as_of": current.observed_at.isoformat(),
            },
        )
    ).json()
    for field in (
        "alert_count",
        "grouped_alert_count",
        "ungrouped_alert_count",
        "incident_count",
        "compression_rate",
    ):
        assert grouped["summary"][field]["value"] == getattr(current, field)
    calls = (
        await client.get(
            ROOT + "/models",
            params={
                "metric": "model_calls",
                "dimension": "scene",
            },
        )
    ).json()
    assert calls["summary"]["model_calls"]["value"] == 2
    assert len({item["refs"]["step_id"] for item in calls["items"]}) == 2
    knowledge = await client.get(ROOT + "/knowledge", params={"dimension": "stage"})
    assert knowledge.status_code == 200
    assert {"hit_rate", "citation_rate", "publications"} <= knowledge.json()[
        "summary"
    ].keys()
    human = await client.get(ROOT + "/human", params={"metric": "delegations"})
    assert human.status_code == 200
    assert human.json()["summary"]["delegations"]["value"] == 0
    assert await flow.task_ids() == before


@pytest.mark.asyncio
async def test_zero_alert_investigation_in_statistics(stats_http):
    _, client = stats_http
    receipt = await create_proactive(client, proactive_body())
    response = await client.get(
        ROOT + "/investigations", params={"dimension": "origin"}
    )
    assert response.status_code == 200
    page = response.json()
    assert any(
        item["refs"].get("case_id") == receipt["case_id"]
        and item["dimensions"]["origin"] == "proactive"
        for item in page["items"]
    )
    assert (await client.get(ROOT + "/alerts")).json()["total"] == 0
