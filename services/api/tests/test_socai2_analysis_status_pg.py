"""Read the actual task, stage receipts and saved result through an independent connection."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from app.socai2 import baseline_enrichment_sources
from app.socai2.analysis_dispatcher import AnalysisDispatcher
from app.socai2.case_contracts import CaseCreate
from app.socai2.model_errors import ModelCallError
from app.socai2.response_advice_tasks import ResponseAdviceService
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from investigation_http.adapters.analysis_tasks import AnalysisTaskBackend
from investigation_http.adapters.identity import (
    BusinessContext,
    configure_trusted_access,
)
from investigation_http.dependencies import analysis_task_service
from investigation_http.external_routes.analysis_tasks import router
from test_socai2_activity_flow_pg import PG_PROFILE, Flow, Gateway, isolated_activity_pg
from test_socai2_incident_initial_wait_pg import initial, member

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not PG_PROFILE, reason="requires isolated activity PG")]


@pytest.fixture
async def flow(monkeypatch):
    async with isolated_activity_pg(monkeypatch) as args:
        yield Flow(*args, "deadline")


def client(f, tenant=None):
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    configure_trusted_access(app)
    app.state.business_context = BusinessContext(tenant or f.tenant, f.actor.user_id, f.actor.name)
    app.dependency_overrides[analysis_task_service] = lambda: AnalysisTaskBackend(f.read.sessions, policy=f.tasks.policy)
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def path(kind, sid):
    return f"/api/v1/socai2/{kind}s/{sid}/analysis-status"


async def subject(f, kind):
    if kind == "alert":
        tid = await member(f)
        return next(iter(f.members)), tid
    await f.add(f.ports[0])
    tid = await initial(f)
    if kind == "incident":
        return f.iid, tid
    await f.execute(tid)
    receipt = await f.service.create_case(
        f.tenant, CaseCreate(operation_key=uuid4(), title="核实材料", incident_ids=[f.iid]), actor=f.actor)
    return receipt.primary_case_id, receipt.allocations[0].initial_task.task_id


async def failure(f, tid, mode, tmp_path):
    task = dict(await f.repo.task(tid), _claimed_at=await f.repo.now())
    await f.repo.enqueued(tid)
    gateway = Gateway(f, task)
    errors = {
        "unavailable": ConnectionRefusedError("private-provider-detail"),
        "retry": ModelCallError({"exception_type": "ConnectTimeout"}),
        "timeout": TimeoutError("private-provider-detail"),
        "malformed": ModelCallError({
            "http_status": 200, "failure_phase": "response_envelope",
            "response_received": True, "envelope_reason": "json_decode_failed",
        }),
    }
    gateway.complete = AsyncMock(side_effect=errors.get(mode), return_value={"choices": []})
    dispatcher = AnalysisDispatcher(f.repo, None,
        SimpleNamespace(receipt_directory=tmp_path, execution_timeout_seconds=60), f.executors)
    with (
        patch.object(f.executors[task["kind"]], "gateway_factory", lambda *_: gateway),
        patch.object(baseline_enrichment_sources, "connected", return_value=False),
        patch.object(baseline_enrichment_sources, "query", f._empty_query),
        patch.object(f.executors["alert_triage"], "query", f._empty_query),
    ):
        completion = await dispatcher._run(task)
    await f.repo.finish(completion)
    gateway.complete.assert_awaited()


@pytest.mark.parametrize("kind", ["alert", "incident"])
async def test_scheduled_retry_keeps_failed_run_but_waits_to_suggest_review(flow, kind, tmp_path):
    f = flow
    sid, tid = await subject(f, kind)
    await failure(f, tid, "retry", tmp_path)
    state = await f.repo.task(tid)
    assert state["state"] == "waiting" and state["reason_code"] == "retry_scheduled"
    advice = await ResponseAdviceService(f.read.sessions).read(f.tenant, kind, sid)
    assert advice.review_hint is None
    async with client(f) as api:
        url = path(kind, sid)
        current = (await api.get(url)).raise_for_status().json()
        assert current["task_state"] == "waiting" and current["status"] == "queued"
        past = (await api.get(url, params={"run_id": current["run_id"]})).raise_for_status().json()
        assert past["status"] == "failed"


@pytest.mark.parametrize("kind", ["alert", "incident", "case"])
@pytest.mark.parametrize("mode, expected", [
    ("unavailable", "failed"), ("timeout", "unknown"),
    ("malformed", "no_judgment"), ("empty", "no_judgment"),
])
async def test_gateway_failure(flow, kind, mode, expected, tmp_path):
    f = flow
    if mode == "unavailable":
        # Exercise terminal unavailability here. The scheduled retry is tested separately.
        f.tasks.policy = replace(f.tasks.policy, retry_limit=0)
    sid, tid = await subject(f, kind)
    await failure(f, tid, mode, tmp_path)
    before = await f.tasks.read_task(f.tenant, kind, sid, tid)
    attempt, = before["attempts"]
    run_id = attempt["run_id"]
    assert run_id
    url = path(kind, sid)
    async with client(f) as api:
        response = (await api.get(url)).raise_for_status()
        assert "private-provider-detail" not in response.text
        status = response.json()
        assert status == (await api.get(url, params={"run_id": str(run_id)})).raise_for_status().json()
        assert status["run_id"] == str(run_id) and status["task_id"] == str(tid)
        assert status["attempt_id"] and status["stage"] and status["missing"] and status["next_step"]
        assert status["verdict"] is None and status["current_result_id"] is None and status["result_id"] is None
        assert status["status"] == expected
        if mode == "timeout":
            assert status["run_state"] == "unknown" and "先核实" in status["next_step"]
            assert "失败" not in status["explanation"] and "重试" not in status["next_step"]
        if mode == "unavailable":
            assert "不可用" in status["explanation"]
        if kind in ("alert", "incident"):
            advice = await ResponseAdviceService(f.read.sessions).read(f.tenant, kind, sid)
            assert advice.source_state == "missing" and advice.state == "not_generated"
            assert advice.task_id is None and advice.advice is None
            assert advice.review_hint and status["next_step"] in advice.review_hint
            assert "待复核" in advice.review_hint
    after = await f.tasks.read_task(f.tenant, kind, sid, tid)
    assert before["attempts"] == after["attempts"] and before["results"] == after["results"]


@pytest.mark.parametrize("kind", ["alert", "incident", "case"])
async def test_saved_judgment_and_history(flow, kind, tmp_path):
    f = flow
    sid, tid = await subject(f, kind)
    run_id = await f.execute(tid)
    url = path(kind, sid)
    async with client(f) as api:
        first = (await api.get(url)).raise_for_status().json()
        assert first["verdict"] == "needs_review"
        assert first["status"] == ("partial" if first["delivery_state"] == "partial" else "needs_review")
        assert first["result_id"] and first["run_id"] == str(run_id)
        assert first["current_result_id"] == first["result_id"]
        assert first["evidence_step_ids"]
        assert first == (await api.get(url, params={"run_id": str(run_id)})).json()
        assert (await api.get(url, params={"run_id": str(uuid4())})).status_code == 404
        assert (await api.get(url, params={"extra": "1"})).status_code == 422
        assert (await api.get(url, params=[("run_id", str(run_id))] * 2)).status_code == 422
        if kind != "alert":
            alert_url = path("alert", next(iter(f.members)))
            assert (await api.get(alert_url, params={"run_id": str(run_id)})).status_code == 404
            repeat = await f.tasks.submit(f.tenant, kind=(await f.repo.task(tid))["kind"], subject_id=sid,
                                          intent="rerun", source="user", submitted_by=f.actor.user_id, operation_key=uuid4())
            await failure(f, repeat["task_id"], "timeout", tmp_path)
            latest = (await api.get(url)).raise_for_status().json()
            assert latest["status"] == "unknown" and latest["verdict"] is None and latest["result_id"] is None
            assert latest["current_result_id"] == first["result_id"] and "其他轮次" in latest["explanation"]
            assert first == (await api.get(url, params={"run_id": str(run_id)})).json()
    async with client(f, uuid4()) as other:
        assert (await other.get(url, params={"run_id": str(run_id)})).status_code == 404


@pytest.mark.parametrize("mode", ["failed", "unknown", "skipped"])
async def test_preparation_without_run(flow, mode):
    f = flow
    await f.add(f.ports[0])
    url = path("incident", f.iid)
    async with client(f) as api:
        assert (await api.get(url)).json()["status"] == "not_submitted"
        previous = await f.execute(await initial(f))
        receipt = await f.tasks.submit(f.tenant, kind="incident_diagnosis", subject_id=f.iid,
                                       intent="check", source="user", submitted_by=f.actor.user_id, operation_key=uuid4())
        tid = receipt["task_id"]
        queued = (await api.get(url)).raise_for_status().json()
        assert queued["status"] == "queued" and queued["run_id"] is None and queued["verdict"] is None
        async with f.tasks.transaction(f.tenant) as store:
            attempt = await store.start_attempt(tid)
        running = (await api.get(url)).raise_for_status().json()
        assert running["status"] == "running" and running["attempt_id"] == str(attempt["id"])
        async with f.tasks.transaction(f.tenant) as store:
            if mode == "skipped":
                await store.skip_preparation(attempt["id"], "no_changes")
            else:
                await store.finish_attempt(attempt["id"], outcome=mode, error_code="call_timeout", error_stage="input")
        status = (await api.get(url)).raise_for_status().json()
        assert status["status"] == mode and status["task_id"] == str(tid)
        assert status["attempt_id"] == running["attempt_id"] and status["run_id"] is None
        assert status["verdict"] is None and status["current_result_id"] and status["result_id"] is None
        prior = (await api.get(url, params={"run_id": str(previous)})).raise_for_status().json()
        assert prior["result_id"] == status["current_result_id"] and prior["verdict"] == "needs_review"


async def test_manual_feedback_does_not_repair_an_attempt(flow, tmp_path):
    from test_socai2_feedback_reviews_pg import REVIEW, seen, submit
    from test_socai2_feedback_reviews_pg import client as feedback

    f = flow
    sid, tid = await subject(f, "alert")
    await failure(f, tid, "malformed", tmp_path)
    async with feedback(f) as actions:
        body = submit(await seen(actions, sid))
        receipt = (await actions.post(REVIEW, json=body)).raise_for_status().json()
    async with client(f) as api:
        status = (await api.get(path("alert", sid))).raise_for_status().json()
        assert status["status"] == "no_judgment" and status["result_id"] is None and status["verdict"] is None
        assert status["human_assessment_id"] == receipt["items"][0]["feedback_id"]
        assert "人工" in status["explanation"]


@pytest.mark.parametrize("kind", ["alert", "incident", "case"])
async def test_response_without_verdict(flow, kind):
    import json

    f = flow
    sid, tid = await subject(f, kind)
    complete = Gateway.complete

    async def omit_verdict(gateway, wire, timeout):
        response = await complete(gateway, wire, timeout)
        message = response["choices"][0]["message"]
        answer = json.loads(message["content"])
        answer.pop("verdict" if kind == "alert" else "business_verdict", None)
        message["content"] = json.dumps(answer)
        return response

    with patch.object(Gateway, "complete", omit_verdict):
        await f.dispatch(tid)
    async with client(f) as api:
        status = (await api.get(path(kind, sid))).raise_for_status().json()
        assert status["verdict"] is None
        assert status["status"] in {"no_judgment", "partial"}
        if status["status"] == "partial":
            assert status["result_id"] or status["evidence_step_ids"]


async def test_case_human_decision_is_separate_after_failure(flow, tmp_path):
    from app.socai2.case_adoption_contracts import HumanAssessmentRequest

    f = flow
    sid, tid = await subject(f, "case")
    run_id = await f.execute(tid)
    async with f.tasks.transaction(f.tenant, readonly=True) as store:
        case = await store.subject("case", sid)
    receipt = await f.service.create_human_assessment(
        f.tenant, sid, HumanAssessmentRequest(
            operation_key=uuid4(), expected_assessment_id=case["current_assessment_id"],
            expected_scope_revision=case["scope_revision"], human_verdict="benign",
            conclusion="人工核实完成", reason="已有人工核查记录"), actor=f.actor)
    repeat = await f.tasks.submit(f.tenant, kind="case_investigation", subject_id=sid, intent="rerun",
                                  source="user", submitted_by=f.actor.user_id, operation_key=uuid4())
    await failure(f, repeat["task_id"], "malformed", tmp_path)
    async with client(f) as api:
        url = path("case", sid)
        status = (await api.get(url)).raise_for_status().json()
        assert status["status"] == "no_judgment" and status["verdict"] is None
        assert status["human_assessment_id"] == str(receipt.assessment_id) and status["current_result_id"] is None
        prior = (await api.get(url, params={"run_id": str(run_id)})).raise_for_status().json()
        assert prior["human_assessment_id"] == str(receipt.assessment_id)
        assert prior["verdict"] == "needs_review" and prior["result_id"]


@pytest.mark.parametrize("mode", ["empty", "failed", "timeout"])
async def test_lookup_receipts_do_not_decide_verdict(flow, mode):
    from app.models.socai2 import AlertObjects
    from sqlalchemy import insert
    from sqlalchemy.exc import DBAPIError

    f = flow
    sid, tid = await subject(f, "alert")
    # Give the selector a real object from this fixture's current OCSF version.
    async with f.tasks.transaction(f.tenant) as store:
        await store.db.execute(insert(AlertObjects).values(
            id=uuid4(), tenant_id=f.tenant, alert_id=sid, material_id=f.members[sid],
            object_type="ip", object_role="entity", object_key="ip:" + f.src,
            namespace="fixture", raw_value=f.src, normalized_value=f.src, source_path="/src_endpoint/ip", attributes={}))
    if mode == "timeout":
        f._empty_query = AsyncMock(side_effect=TimeoutError())
    elif mode == "failed":
        f._empty_query = AsyncMock(side_effect=DBAPIError(None, {}, OSError("private-query-detail")))
    await f.execute(tid)
    async with client(f) as api:
        response = (await api.get(path("alert", sid))).raise_for_status()
        status = response.json()
        assert "private-query-detail" not in response.text and status["verdict"] == "needs_review"
        assert status["run_state"] == "completed"
        assert ("查询未命中" in status["explanation"]) == (mode == "empty")
        assert ("查询失败" in status["explanation"]) == (mode == "failed")
        assert ("查询结果待核实" in status["explanation"]) == (mode == "timeout")


async def test_unknown_attempt_uses_late_terminal_run_without_rewriting_history(flow, tmp_path):
    f = flow
    sid, tid = await subject(f, "alert")
    await failure(f, tid, "timeout", tmp_path)
    url = path("alert", sid)
    async with client(f) as api:
        before = (await api.get(url)).raise_for_status().json()
        assert before["status"] == "unknown"
        attempt, = (await f.tasks.read_task(f.tenant, "alert", sid, tid))["attempts"]
        await f.executors["alert_triage"].service.stop(f.tenant, attempt["run_id"], state="failed", code="call_timeout")
        status = (await api.get(url)).raise_for_status().json()
        assert status["status"] == "failed" and status["verdict"] is None
        assert status["attempt_id"] == before["attempt_id"] and status["run_id"] == before["run_id"]
        saved, = (await f.tasks.read_task(f.tenant, "alert", sid, tid))["attempts"]
        assert saved["outcome"] == "unknown"


async def test_direct_analysis_has_no_task_reference(flow):
    f = flow
    sid, tid = await subject(f, "alert")
    original = await f.execute(tid)
    stage = f.executors["alert_triage"].service
    gateway = Gateway(f, await f.repo.task(tid))
    gateway.configure = AsyncMock(return_value=False)
    gateway.complete = AsyncMock()
    run = await stage.execute_alert(f.tenant, sid, uuid4(), gateway=gateway, query=f._empty_query)
    async with client(f) as api:
        url = path("alert", sid)
        status = (await api.get(url)).raise_for_status().json()
        assert status["task_id"] is None and status["attempt_id"] is None
        assert status["status"] == "failed" and status["verdict"] is None and "未发出" in status["explanation"]
        assert status["run_id"] == str(run["run_id"])
        prior = (await api.get(url, params={"run_id": str(original)})).raise_for_status().json()
        assert prior["result_id"] == status["current_result_id"] and prior["verdict"]
    gateway.complete.assert_not_awaited()


async def test_failed_preliminary_does_not_hide_valid_final_judgment(flow):
    from httpx import ConnectTimeout

    f = flow
    sid, tid = await subject(f, "case")
    complete = Gateway.complete
    first = True

    async def fail_first(gateway, wire, timeout):
        nonlocal first
        if first:
            first = False
            raise ConnectTimeout("synthetic")
        return await complete(gateway, wire, timeout)

    with patch.object(Gateway, "complete", fail_first):
        await f.dispatch(tid)
    async with client(f) as api:
        status = (await api.get(path("case", sid))).raise_for_status().json()
        assert status["verdict"] == "needs_review" and status["result_id"]
        assert status["status"] == "partial" and status["missing"]
        assert "初判" in status["explanation"] and "综合" in status["explanation"]


async def test_rejected_case_conclusion_only_exposes_retained_steps(flow):
    import json

    from app.models.socai2 import Artifacts, Results
    from app.socai2.stage_delivery import VERSION
    from sqlalchemy import select

    f = flow
    sid, tid = await subject(f, "case")
    complete = Gateway.complete

    async def omit_conclusion(gateway, wire, timeout):
        response = await complete(gateway, wire, timeout)
        message = response["choices"][0]["message"]
        answer = json.loads(message["content"])
        answer.pop("conclusion", None)
        message["content"] = json.dumps(answer)
        return response

    with patch.object(Gateway, "complete", omit_conclusion):
        _, _, _, read = await f.dispatch(tid)
    run_id = read["latest_run_id"]
    async with f.tasks.transaction(f.tenant, readonly=True) as store:
        result, artifact = Results.__table__, Artifacts.__table__
        rejected = await store.one(select(result.c.id).where(*store.where(result, result.c.case_id == sid,
            result.c.source_run_id == run_id, result.c.validation_state == "rejected")))
        retained = (await store.db.execute(select(artifact.c.step_id).where(*store.where(
            artifact, artifact.c.case_id == sid, artifact.c.run_id == run_id, artifact.c.schema_version == VERSION,
            artifact.c.content_json["stage"].astext == "C6",
            artifact.c.content_json[("use", "material_paths", "0")].astext.is_not(None))))).scalars().all()
        assert rejected and retained
    async with client(f) as api:
        status = (await api.get(path("case", sid))).raise_for_status().json()
        assert status["status"] == "partial" and status["verdict"] is None
        assert status["current_result_id"] is None and status["result_id"] is None
        assert {str(step) for step in retained} <= set(status["evidence_step_ids"])
