"""R4e on fresh isolated tenants, with native A/I attempts and a local risk port."""
import asyncio
import json
from datetime import timedelta
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

import httpx
import pytest
from app.models import socai2 as m
from app.socai2.baseline_store import StoreError
from app.socai2.case_contracts import CaseCreate
from app.socai2.case_opening_goal import (
    IncidentInvestigationRequest,
    OpeningGoal,
    read_opening,
)
from app.socai2.incident_escalation import IncidentRiskVersion
from app.socai2.investigation_memory_store import read_memory
from app.socai2.investigation_opening import ensure_opening
from app.socai2.model_errors import ModelCallError
from app.socai2.stage_results import StageResultService
from fastapi import FastAPI
from investigation_http.adapters.analysis_tasks import AnalysisTaskBackend
from investigation_http.adapters.identity import BusinessContext
from investigation_http.adapters.services import CaseBackend
from investigation_http.dependencies import analysis_task_service, case_service
from investigation_http.external_routes import analysis_submissions, updates
from sqlalchemy import func, select
from test_socai2_activity_flow_pg import (
    PG_PROFILE,
    PROFILE,
    Flow,
    Gateway,
    isolated_activity_pg,
)
from test_socai2_activity_follow_material_pg import _revise
from test_socai2_baseline_basis_pg import rerun
from test_socai2_incident_initial_wait_pg import initial, member

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not PG_PROFILE, reason="isolated PG profile required")]


@pytest.fixture
async def flow(monkeypatch):
    async with isolated_activity_pg(monkeypatch) as args:
        f = Flow(*args, "exception")
        f.clock = await f.repo.now()
        yield f


def configure(monkeypatch, tmp_path, *, capacity=None):
    config = json.loads((PROFILE / "case-allocation.json").read_text())
    config["automatic_incident_escalation"] = True
    if capacity is not None:
        config["case"]["max_alerts"] = capacity
    path = tmp_path / "case-allocation.json"
    path.write_text(json.dumps(config))
    monkeypatch.setenv("SOCAI2_CASE_ALLOCATION_CONFIG_FILE", str(path))


def client(f):
    app = FastAPI()
    app.state.business_context = BusinessContext(f.tenant, f.actor.user_id, f.actor.name)
    app.include_router(analysis_submissions.incident_router)
    app.include_router(updates.router)
    app.dependency_overrides[case_service] = lambda: CaseBackend(f.service.sessions)
    app.dependency_overrides[analysis_task_service] = lambda: AnalysisTaskBackend(f.read.sessions)
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def request_for(f, *, goal=True):
    async with f.read.transaction(f.tenant, readonly=True) as store:
        version = await store.one(select(m.Incidents.row_version).where(
            m.Incidents.tenant_id == f.tenant, m.Incidents.id == f.iid))
    return IncidentInvestigationRequest(
        operation_key=uuid4(), expected_row_version=version["row_version"],
        title=uuid4().hex, description=uuid4().hex,
        opening_goal=OpeningGoal(question_key="detection_facts", proposition=" " + uuid4().hex,
                                next_step=uuid4().hex) if goal else None)


async def counts(f):
    async with f.read.transaction(f.tenant, readonly=True) as store:
        return tuple([(await store.db.execute(select(func.count()).select_from(table)
                       .where(table.tenant_id == f.tenant, *extra))).scalar_one() for table, extra in (
            (m.Cases, []), (m.AnalysisTasks, [m.AnalysisTasks.subject_type == "case"]),
            (m.Activities, [m.Activities.action == "incident_automatic_escalation"]))])


async def diagnosed(f):
    await f.add(f.ports[0])
    f.first_incident = await f.execute(await initial(f))


async def manual(f, command):
    return await f.service.create_incident_investigation(f.tenant, f.iid, command, actor=f.actor)


async def high(store, incident_id):
    return IncidentRiskVersion(tenant_id=store.tenant_id, incident_id=incident_id,
                               revision=1, level="high", state="current")


async def automatic(f, *, key=None, reader=high):
    return await f.service.evaluate_incident_escalation(
        f.tenant, f.iid, key or uuid4(), actor=f.actor, risk_reader=reader)


async def test_http_goal_replay_registration_and_progress(flow):
    f = flow
    await diagnosed(f)
    command = await request_for(f)
    path = f"/socai2/incidents/{f.iid}/investigation-cases"
    body = command.model_dump(mode="json")
    async with client(f) as http:
        for invalid in ({"title": " "}, {"alert_ids": []}, {"expected_row_version": True},
                        {"opening_goal": {**body["opening_goal"], "next_step": " "}}):
            assert (await http.post(path, json={**body, **invalid})).status_code == 422
        assert (await http.post(path, json={**body, "expected_row_version": command.expected_row_version + 1})).status_code == 409
        first, second = await asyncio.gather(http.post(path, json=body), http.post(path, json=body))
        assert first.status_code == second.status_code == 201
        data = first.json()
        assert second.json() == data and data["incident_id"] == str(f.iid)
        assert (await http.post(path, json={**body, "description": uuid4().hex})).status_code == 409
        allocation = data["allocation"]
        f.cid = UUID(allocation["primary_case_id"])
        item, = allocation["allocations"]
        assert item["case_id"] == allocation["receiving_case_id"] == str(f.cid)
        assert set(item["added_alert_ids"]) == set(map(str, f.members))
        assert item["initial_task"]["status_url"] and item["case_url"]
        status = f"/socai2/cases/{f.cid}/update-status"
        pending = (await http.get(status)).json()["opening"]
        assert pending == data["opening"] and pending["status"] == "pending"
        assert pending["question_id"] is None and pending["question_sequence"] is None
        async with f.read.transaction(f.tenant, readonly=True) as store:
            original = await read_opening(store, f.cid)
            assert original.opening_goal == command.opening_goal and str(original.goal_id) == pending["goal_id"]
            assert (await store.case(f.cid, lock=False))["description"] == command.description
            assert not (await read_memory(store, f.cid)).questions
        assert (await http.post(path, json=(await request_for(f)).model_dump(mode="json"))).status_code == 409
        run_id = await f.execute(UUID(item["initial_task"]["task_id"]))
        async with f.service.transaction(f.tenant) as store:
            await store.case(f.cid)
            receipt = await ensure_opening(store, f.cid, run_id)
        async with f.read.transaction(f.tenant, readonly=True) as store:
            question, = (await read_memory(store, f.cid)).questions
            assert question.origin.proposition == command.opening_goal.proposition
        registered = (await http.get(status)).json()["opening"]
        assert registered == dict(pending, status="registered", question_id=str(question.origin.question_id),
                                  question_sequence=receipt.sequence)
        assert (await http.post(path, json=body)).json() == data
        assert await counts(f) == (1, 1, 0)


async def test_split_rejects_goal_then_unspecified_preserves_real_allocations(flow, monkeypatch, tmp_path):
    f = flow
    configure(monkeypatch, tmp_path, capacity=1)
    await member(f)
    await member(f)
    with pytest.raises(StoreError, match="case_opening_goal_scope_mismatch"):
        await manual(f, await request_for(f))
    assert await counts(f) == (0, 0, 0)
    command = await request_for(f, goal=False)
    result = await manual(f, command)
    assert result == await manual(f, command)
    assert result.opening.status == "unspecified"
    first, second = result.allocation.allocations
    assert result.allocation.receiving_case_id == second.case_id
    assert set(first.added_alert_ids + second.added_alert_ids) == set(f.members)
    for item in (first, second):
        status = await f.tasks.read_updates(f.tenant, "case", item.case_id)
        assert status["opening"]["status"] == "unspecified"
    with pytest.raises(StoreError, match="incident_already_linked"):
        await manual(f, await request_for(f))
    assert await counts(f) == (2, 2, 0)


async def test_disabled_missing_diagnosis_and_legacy_creation(flow, monkeypatch, tmp_path):
    f = flow
    await member(f)
    read_risk = AsyncMock()
    assert (await automatic(f, reader=read_risk)).reason == "automatic_disabled"
    configure(monkeypatch, tmp_path)
    assert (await automatic(f, reader=read_risk)).reason == "diagnosis_missing"
    read_risk.assert_not_called()
    request = CaseCreate(operation_key=uuid4(), title=uuid4().hex, incident_ids=[f.iid])
    created = await f.service.create_case(f.tenant, request, actor=f.actor)
    assert created == await f.service.create_case(f.tenant, request, actor=f.actor)
    assert (await automatic(f)).reason == "incident_already_linked"
    assert await counts(f) == (1, 1, 3)


async def test_only_current_high_risk_and_automatic_replay(flow, monkeypatch, tmp_path):
    f = flow
    await diagnosed(f)
    configure(monkeypatch, tmp_path)
    risk = IncidentRiskVersion(tenant_id=f.tenant, incident_id=f.iid, revision=1, state="current", level="high")
    for value, expected in (
        (None, "risk_unavailable"), (object(), "risk_invalid"),
        (risk.model_copy(update={"tenant_id": uuid4()}), "risk_invalid"),
        (risk.model_copy(update={"incident_id": uuid4()}), "risk_invalid"),
        (risk.model_copy(update={"level": None}), "risk_unknown"),
        (risk.model_copy(update={"level": "medium"}), "risk_not_high"),
        (risk.model_copy(update={"state": "stale"}), "risk_stale"),
        (risk.model_copy(update={"valid_until": f.clock - timedelta(seconds=1)}), "risk_expired"),
    ):
        assert (await automatic(f, reader=AsyncMock(return_value=value))).reason == expected
    for exception, expected in ((TimeoutError, "risk_timeout"), (RuntimeError, "risk_failed")):
        assert (await automatic(f, reader=AsyncMock(side_effect=exception))).reason == expected
    assert await counts(f) == (0, 0, 10)
    key = uuid4()
    first, second = await asyncio.gather(automatic(f, key=key), automatic(f, key=key))
    assert first == second and first.created and first.created.opening.status == "unspecified"
    assert first.risk_version == 1 and first.diagnosis_id and first.reason == "current_diagnosis_high_risk"
    assert await automatic(f, key=key, reader=None) == first
    assert (await automatic(f)).reason == "incident_already_linked"
    assert await counts(f) == (1, 1, 12)


async def test_automatic_race_manual_and_no_duplicate(flow, monkeypatch, tmp_path):
    f = flow
    await diagnosed(f)
    configure(monkeypatch, tmp_path)
    command = await request_for(f)
    auto, human = await asyncio.gather(automatic(f), manual(f, command), return_exceptions=True)
    if isinstance(human, StoreError):
        assert human.code == "subject_row_version_conflict" and auto.created
    else:
        assert human.opening.status == "pending" and auto.reason == "incident_already_linked"
    assert await counts(f) == (1, 1, 1)


async def test_service_actor_and_initial_investigation(flow, monkeypatch, tmp_path):
    f = flow
    await diagnosed(f)
    configure(monkeypatch, tmp_path)
    key = uuid4()
    result = await f.service.evaluate_incident_escalation(f.tenant, f.iid, key, risk_reader=high)
    f.cid = result.created.allocation.primary_case_id
    item, = result.created.allocation.allocations
    assert (await f.repo.task(item.initial_task.task_id))["submitted_by"] is None
    async with f.read.transaction(f.tenant, readonly=True) as store:
        assert (await store.case(f.cid, lock=False))["created_by"] is None
        activity = await store.one(select(m.Activities.actor, m.Activities.detail).where(
            m.Activities.tenant_id == f.tenant, m.Activities.subject_incident_id == f.iid,
            m.Activities.operation_id == key))
        assert activity["actor"]["type"] == "service" and activity["detail"]["reason"] == result.reason
    run_id = await f.execute(item.initial_task.task_id)
    plan = await f.read.read_investigation_plan(f.tenant, f.cid)
    assert plan.status == "automatic" and plan.plan_version == 1
    async with f.read.transaction(f.tenant, readonly=True) as store:
        context = await store.read_context(f.cid, run_id)
        assert context.update_context["investigation_plan"]["plan_version"] == plan.plan_version
    assert await counts(f) == (1, 1, 1)


@pytest.mark.parametrize("fault", ["failed", "absent_verdict", "stale", "partial"])
async def test_diagnosis_guards_keep_manual_available(flow, monkeypatch, tmp_path, fault):
    f = flow
    await diagnosed(f)
    configure(monkeypatch, tmp_path)
    if fault == "stale":
        await _revise(f.service, f.tenant, next(iter(f.members)))
    elif fault == "failed":
        rejected = ModelCallError({"http_status": 422, "fields": {"code": "invalid_schema"}})
        with patch.object(Gateway, "complete", AsyncMock(side_effect=rejected)):
            _, _, outcome, _ = await f.dispatch(await rerun(f, "incident_diagnosis", f.iid))
        assert outcome.outcome == "failed"
    else:
        finish = StageResultService.finish

        async def incomplete(service, tenant, rid, output, **kwargs):
            if fault == "absent_verdict":
                output = output.model_copy(update={"business_verdict": None})
            else:
                kwargs["incident_delivery_state"] = "partial"
            return await finish(service, tenant, rid, output, **kwargs)

        with patch.object(StageResultService, "finish", incomplete):
            await f.execute(await rerun(f, "incident_diagnosis", f.iid))
    reader = AsyncMock()
    result = await automatic(f, reader=reader)
    reader.assert_not_called()
    assert result.created is None and result.diagnosis_id
    assert result.reason == {"stale": "diagnosis_stale", "absent_verdict": "diagnosis_unverified"}.get(
        fault, "diagnosis_incomplete")
    assert (await manual(f, await request_for(f))).opening.status == "pending"
    assert await counts(f) == (1, 1, 1)
