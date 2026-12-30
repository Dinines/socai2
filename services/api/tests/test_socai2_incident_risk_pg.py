"""Committed incident grading and automatic escalation on isolated PostgreSQL."""

from ipaddress import ip_address
from uuid import uuid4

import pytest
from app.models import socai2 as m
from app.socai2.risk_reads import RiskService
from app.socai2.risk_runtime import run_one
from httpx import ASGITransport, AsyncClient
from investigation_http.dependencies import risk_service
from investigation_http.external_routes import risk_levels
from sqlalchemy import select, text
from test_socai2_activity_flow_pg import PG_PROFILE, Flow, isolated_activity_pg
from test_socai2_alert_list_filters_pg import http_app
from test_socai2_incident_escalation_pg import configure, counts
from test_socai2_incident_initial_wait_pg import initial
from test_socai2_risk_projection_pg import PATH, POLICY, get, positive_triage


async def related_activities(f):
    device_uid = uuid4().hex
    with positive_triage():
        for index, port in enumerate(f.ports):
            if index:
                f.event_time = await f.repo.now()
                f.dst = str(ip_address(int(ip_address(f.dst)) ^ 1))
            await f.add(port, device_uid=device_uid)


async def schedule_grading(f, defer):
    # Control only the isolated tenant's pending work, leaving both producers intact.
    async with f.service.transaction(f.tenant) as store:
        await store.db.execute(
            text("""
            UPDATE socai2.risk_work
               SET due_at=clock_timestamp()+make_interval(secs=>:delay)
             WHERE tenant_id=:tenant AND action='grade' AND finished_at IS NULL
        """),
            {"tenant": f.tenant, "delay": 3600 if defer else 0},
        )


async def drain(f):
    for _ in range(30):
        if not await run_one(f.service, f.tenant, POLICY):
            return
    pytest.fail("incident risk batch did not drain")


async def reasons(f):
    async with f.read.transaction(f.tenant, readonly=True) as store:
        return set(
            (
                await store.db.scalars(
                    select(m.Activities.detail["reason"].astext).where(
                        m.Activities.tenant_id == f.tenant,
                        m.Activities.subject_incident_id == f.iid,
                        m.Activities.action == "incident_automatic_escalation",
                    )
                )
            ).all()
        )


async def check_risk(f, *, linked):
    app = http_app(f.tenant, f.actor, f.read.sessions)
    app.include_router(risk_levels.router, prefix="/api/v1")
    app.dependency_overrides[risk_service] = lambda: RiskService(f.read.sessions)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        detail = await get(client, f"{PATH}/incident/{f.iid}")
        assert detail["current"]["level"] == "high"
        assert detail["current"]["rule_id"] == "confirmed_sequence"
        assert [r["refs"] for r in detail["factors"] if r["role"] == "sequence"] == [
            [
                *map(str, f.members),
                "$.ocsf_json.device.uid",
                "$.ocsf_json.dst_endpoint.ip",
            ]
        ]
        page = await get(client, kind="incident", level="high", sort_order="desc")
        assert page["levels"] == {str(f.iid): detail["current"]}
        [row] = page["page"]["items"]
        assert row["facts"]["id"] == str(f.iid)
        assert bool(row["case_receiving"]["active_case_id"]) is linked
        assert {
            "severity_source",
            "active_member_count",
            "unknown_status_member_count",
            "detection_sources",
        } <= row["derived"].keys()
        ordinary = await get(client, "/api/v1/socai2/incidents")
        assert ordinary["items"] == [row]


@pytest.mark.asyncio
@pytest.mark.skipif(not PG_PROFILE, reason="isolated activity PG required")
@pytest.mark.parametrize("diagnosis_first", [False, True])
async def test_real_risk_and_diagnosis_order(monkeypatch, tmp_path, diagnosis_first):
    async with isolated_activity_pg(monkeypatch) as args:
        configure(monkeypatch, tmp_path)
        f = Flow(*args, "exception")
        f.clock = await f.repo.now()
        await related_activities(f)
        if diagnosis_first:
            await f.execute(await initial(f))
            await schedule_grading(f, True)
            blocked = "risk_unavailable"
        else:
            blocked = "diagnosis_missing"
        await drain(f)
        assert await counts(f) == (0, 0, 1)
        assert await reasons(f) == {blocked}

        if diagnosis_first:
            await schedule_grading(f, False)
        else:
            await check_risk(f, linked=False)
            await f.execute(await initial(f))
        calls = f.calls.copy()
        await drain(f)
        await check_risk(f, linked=True)
        final_reasons = await reasons(f)
        assert "incident_already_linked" not in final_reasons
        assert final_reasons == {blocked, "current_diagnosis_high_risk"}
        assert await counts(f) == (1, 1, 2)
        assert f.calls == calls
