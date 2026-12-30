"""Alert grading from committed triage and human feedback on isolated PostgreSQL."""

import json
from unittest.mock import patch
from uuid import uuid4

import pytest
from app.socai2.risk_reads import RiskService
from app.socai2.risk_runtime import run_one
from app.socai2.subject_management import SubjectManagementService
from app.socai2.subject_management_contracts import FeedbackFields, SelectedAlert
from httpx import ASGITransport, AsyncClient
from investigation_http.dependencies import risk_service
from investigation_http.external_routes import risk_levels
from test_socai2_activity_flow_pg import PG_PROFILE, Flow, Gateway, isolated_activity_pg
from test_socai2_alert_list_filters_pg import http_app, listing

PATH = "/api/v1/socai2/risk-levels"
POLICY = {"version": "v1", "ttl_seconds": 3600, "require_impact": False}


def positive_triage():
    complete = Gateway.complete

    async def positive(self, wire, timeout):
        reply = await complete(self, wire, timeout)
        message = reply["choices"][0]["message"]
        answer = json.loads(message["content"])
        if "evidence_ids" in answer:
            answer.update(verdict="true_positive", confidence=0.9)
            message["content"] = json.dumps(answer)
        return reply

    return patch.object(Gateway, "complete", positive)


async def triage_alerts(flow):
    with positive_triage():
        for port in flow.ports:
            await flow.add(port)
    await flow.add(flow.ports[-1] + 1)
    return tuple(flow.members)


async def grade(flow):
    service = flow.service
    assert await run_one(service, flow.tenant, POLICY)
    for _ in range(20):
        if not await run_one(service, flow.tenant, POLICY):
            return
    pytest.fail("alert grading did not drain the isolated batch")


async def get(client, path=PATH, **params):
    response = await client.get(path, params=params)
    assert response.status_code == 200
    return response.json()


@pytest.mark.asyncio
@pytest.mark.skipif(not PG_PROFILE, reason="isolated activity PG required")
async def test_alert_regrade_and_history(monkeypatch):
    async with isolated_activity_pg(monkeypatch) as args:
        flow = Flow(*args, "legacy")
        corrected, retained, pending = await triage_alerts(flow)
        calls = flow.calls.copy()
        app = http_app(flow.tenant, flow.actor, flow.read.sessions)
        app.include_router(risk_levels.router, prefix="/api/v1")
        app.dependency_overrides[risk_service] = lambda: RiskService(flow.read.sessions)
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            original = await listing(client)
            facts = {row["facts"]["id"]: row["facts"] for row in original["items"]}
            assert set(facts) == set(map(str, flow.members))

            await grade(flow)
            detail_path = f"{PATH}/alert/{corrected}"
            before = await get(client, detail_path)
            assert before["current"]["level"] == "medium" and before["factors"]
            assert before["current"]["revision"] == 1
            assert (await listing(client))["items"] == original["items"]

            selected = SelectedAlert(
                id=corrected, expected_row_version=facts[str(corrected)]["row_version"]
            )
            await SubjectManagementService(flow.tasks.sessions).apply(
                flow.tenant,
                "alerts",
                [selected],
                FeedbackFields(disposition="false_positive", reason="人工核实误报"),
                uuid4(),
                flow.actor,
                feedback=True,
            )
            changed = await listing(client)
            await grade(flow)
            current = await get(client, detail_path)
            assert current["current"]["level"] == "low"
            assert current["current"]["revision"] == 2
            assert current["current"] == current["selected"]
            assert {("feedback", "exclude"), ("triage", "superseded")} <= {
                (item["role"], item["effect"])
                for item in current["factors"]
                if item["refs"]
            }
            assert before["current"] in current["history"]
            history = await get(client, detail_path, revision=1)
            assert history["current"] == current["current"]
            assert history["selected"] == before["current"]
            assert history["factors"] == before["factors"]
            assert (await listing(client))["items"] == changed["items"]
            assert flow.calls == calls

            low = await get(client, kind="alert", level="low")
            assert low["page"]["filtered_total"] == 1
            assert [row["facts"]["id"] for row in low["page"]["items"]] == [
                str(corrected)
            ]
            for order, ranked in (
                ("asc", [corrected, retained]),
                ("desc", [retained, corrected]),
            ):
                params = {"kind": "alert", "sort_order": order, "limit": 2}
                first = await get(client, **params)
                cursor = first["page"]["next_cursor"]
                assert cursor
                last = await get(client, cursor=cursor, **params)
                assert last["page"]["next_cursor"] is None
                rows = first["page"]["items"] + last["page"]["items"]
                assert {row["facts"]["id"]: row for row in rows} == {
                    row["facts"]["id"]: row for row in changed["items"]
                }
                assert [row["facts"]["id"] for row in rows] == list(
                    map(str, [*ranked, pending])
                )
                assert first["levels"][str(corrected)] == current["current"]
                assert first["levels"][str(retained)]["level"] == "medium"
                assert last["levels"][str(pending)]["level"] is None
                assert "judgement_required" in last["levels"][str(pending)]["gaps"]
