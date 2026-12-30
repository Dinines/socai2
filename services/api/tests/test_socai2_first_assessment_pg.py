"""Exercise first human judgment before any case investigation result exists."""

import os
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from investigation_http.adapters.identity import BusinessContext
from investigation_http.adapters.services import CaseBackend
from investigation_http.dependencies import case_service
from investigation_http.main import app
from sqlalchemy import text
from test_socai2_manual_questions_pg import manual_case  # noqa: F401


@pytest.mark.asyncio
@pytest.mark.skipif(
    not os.environ.get("SOCAI2_ACTIVITY_FLOW_PG"), reason="isolated PG profile required"
)
async def test_first_human_assessment(manual_case, monkeypatch):  # noqa: F811
    flow, _, _ = manual_case
    actor = flow.actor
    monkeypatch.setattr(
        app.state,
        "business_context",
        BusinessContext(flow.tenant, actor.user_id, actor.name),
        raising=False,
    )
    service = CaseBackend(flow.service.sessions)
    monkeypatch.setitem(app.dependency_overrides, case_service, lambda: service)
    path = f"/api/v1/socai2/cases/{flow.cid}"
    endpoint = path + "/assessments"
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://localhost"
    ) as client:

        async def read(url):
            response = await client.get(url)
            assert response.status_code == 200
            return response.json()

        async def save(body, expected=200):
            response = await client.post(endpoint, json=body)
            assert response.status_code == expected
            return response.json()

        prior = await read(path)
        assert (
            prior["case"]["current_assessment_id"] is None
            and prior["current_assessment"] is None
        )
        request = {
            "operation_key": str(uuid4()),
            "expected_assessment_id": None,
            "expected_scope_revision": prior["case"]["scope_revision"],
            "human_verdict": "needs_review",
            "conclusion": uuid4().hex,
            "reason": uuid4().hex,
        }
        first = await save(request)
        assert (
            first["previous_assessment_id"] is None
            and first["assessment_revision"] == 1
        )
        assert await save(request) == first
        assert (await read(path))["case"]["current_assessment_id"] == first[
            "assessment_id"
        ]
        async with flow.read.transaction(flow.tenant, readonly=True) as store:
            event = (
                await store.db.execute(
                    text("""
                SELECT t.before_value, t.after_value
                FROM socai2.activities a JOIN socai2.activity_targets t
                  ON a.id=t.activity_id AND a.tenant_id=t.tenant_id
                WHERE a.tenant_id=:t AND a.subject_case_id=:c AND t.case_id=:c
                  AND a.operation_id=:op AND a.action='case_human_assessment_created'
            """),
                    {"t": flow.tenant, "c": flow.cid, "op": request["operation_key"]},
                )
            ).one()
            assert event.before_value["current_assessment_id"] is None
            assert event.after_value["operation_receipt"]["outcome"] == first

        revised = {
            **request,
            "operation_key": str(uuid4()),
            "human_verdict": "benign",
            "conclusion": uuid4().hex,
        }
        assert (await save(revised, 409))["detail"] == "assessment_version_conflict"
        revised.update(
            operation_key=str(uuid4()), expected_assessment_id=first["assessment_id"]
        )
        second = await save(revised)
        assert second["previous_assessment_id"] == first["assessment_id"]
        assert second["assessment_revision"] == 2
        assert (await save({**revised, "operation_key": str(uuid4())}, 409))[
            "detail"
        ] == "assessment_version_conflict"
        assert (await read(path))["case"]["current_assessment_id"] == second[
            "assessment_id"
        ]
        latest, original = (await read(endpoint))["items"]
        for row, body, receipt in (
            (latest, revised, second),
            (original, request, first),
        ):
            assert row["id"] == receipt["assessment_id"]
            assert row["previous_assessment_id"] == body["expected_assessment_id"]
            assert row["origin"] == "human" and row["adopted_by"] == str(actor.user_id)
            assert (
                row["business_verdict"] is None
                and not row["results"]
                and not row["sources"]
            )
            for key in ("conclusion", "reason", "human_verdict"):
                assert row[key] == body[key]
