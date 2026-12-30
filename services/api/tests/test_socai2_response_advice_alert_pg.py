"""Exercise the production publication hook and consumer using native A inputs."""

import asyncio
import json
from pathlib import Path
from uuid import uuid4

import pytest
import test_socai2_response_advice_tasks_pg as pg
from response_advice_pg_sources import _add
from sqlalchemy import select, text, update
from test_socai2_response_advice import choice

from app.models import socai2 as m
from app.socai2.analysis_alert_executor import AlertTaskExecutor
from app.socai2.analysis_dispatch_runtime import load_profile
from app.socai2.baseline_service import BaselineService
from app.socai2.response_advice_runtime import configure_advice, consume
from app.socai2.response_advice_tasks import ResponseAdviceService
from app.socai2.runtime_policy import active_policy
from app.socai2.stage_results import A, AlertOutput, R, StageResultService

database = pg.database

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(not pg.PROFILE, reason="isolated advice profile required"),
]


async def new_alert(owner, tenant, *, source_ip=None, detection=None, observed_ms=None):
    # The reader-only installer assumes the existing processing role already
    # has its V1 triage privileges. Provision just those in the isolated DB.
    async with owner.begin() as db:
        role = db.get_bind().dialect.identifier_preparer.quote_identifier(
            json.loads(Path(pg.PROFILE).read_text())["writer"]
        )
        for grants in (
            "UPDATE ON socai2.alerts,socai2.incidents",
            "INSERT ON socai2.artifacts,socai2.alert_assessments",
            "INSERT,UPDATE ON socai2.runs,socai2.run_steps",
        ):
            await db.execute(text(f"GRANT {grants} TO {role}"))
    identity, material = uuid4(), uuid4()
    async with BaselineService(owner).transaction(tenant) as store:
        await _add(
            store,
            A,
            id=identity,
            source_namespace="lyc_advice",
            connector_type="lyc_advice",
            source_identity_key=str(identity),
            title="非工作时间的远程登录",
            latest_material_id=material,
            event_time=await store.now(),
            event_time_source="source",
        )
        await _add(
            store,
            m.AlertMaterials.__table__,
            id=material,
            alert_id=identity,
            revision=1,
            detection=detection or {},
            source_scope={"source": "lyc_advice"},
            material_state="complete",
            retention={},
            ocsf_json={
                "activity": {"action": "远程登录", "outcome": "成功"},
                **({"class_uid": 3002, "time": observed_ms} if observed_ms is not None else {}),
                **({"src_endpoint": {"ip": source_ip}} if source_ip else {}),
                "actor": {"user": {"name": "operator"}},
                "device": {"hostname": "office-workstation"},
                "process": {"name": "sshd"},
            },
        )
    return identity


async def publication(stage, tenant, alert):
    policy = active_policy()
    async with stage.transaction(tenant) as store:
        limits = policy.alert_basic.limits(await store.now(), policy.identity)
    run = await stage.begin(
        tenant, "alert_basic", alert, uuid4(), producer="test_triage", limits=limits
    )
    output = AlertOutput(
        verdict="needs_review",
        rationale="需确认远程登录是否获授权",
        score_state="not_provided",
        explanation="缺少授权记录",
        generation_method="source",
        source_refs=[],
        recommendations=[],
        limitations=[],
    )
    return run["run_id"], output


class AdviceGateway(pg.Gateway):
    async def complete(self, wire, timeout):
        response = await super().complete(wire, timeout)
        item = choice(target_id="T1", knowledge_ids=[], playbook_ids=[])
        response["choices"][0]["message"]["content"] = json.dumps({"items": [item]})
        return response


def setup_runtime(writer, tmp_path, gateway):
    executor = AlertTaskExecutor(
        StageResultService(writer), gateway_factory=lambda: gateway
    )
    config = pg.ROOT / "deploy/local-investigation"
    policy = config / "response-advice.example.toml"
    assert configure_advice({"alert_triage": executor}, policy) is None
    assert executor.service.on_alert_published is None
    selected = tmp_path / "advice.toml"
    selected.write_text(
        policy.read_text().replace("enabled = false", "enabled = true", 1)
    )
    dispatcher = tmp_path / "dispatcher.json"
    profile = json.loads((config / "analysis-aic-dispatch.example.json").read_text())
    dispatcher.write_text(
        json.dumps({**profile, "response_advice_policy_file": str(selected)})
    )
    worker = configure_advice(
        {"alert_triage": executor},
        load_profile(dispatcher)["response_advice_policy_file"],
        gateway_factory=lambda: gateway,
    )
    assert (
        worker.projectors.keys() == {"alert"}
        and executor.service.on_incident_published is None
    )
    return executor.service, worker


async def test_published_triage_enqueues_once_and_reads_same_version(
    database, tmp_path, monkeypatch
):
    tenant, owner, writer, reader = database
    alert = await new_alert(owner, tenant)
    gateway = AdviceGateway()
    stage, worker = setup_runtime(writer, tmp_path, gateway)
    run, output = await publication(stage, tenant, alert)
    read = ResponseAdviceService(reader)
    assert (await read.read(tenant, "alert", alert)).source is None
    saved = await stage.finish(tenant, run, output, alert_delivery_state="complete")
    assert saved["adopted"] and await stage.finish(tenant, run, output) == saved
    queued = await read.read(tenant, "alert", alert)
    assert queued.state == "queued" and not gateway.calls
    assert (
        queued.source.run_id == run
        and str(queued.source.result_id) == saved["result_id"]
    )
    stop = asyncio.Event()

    async def on_call():
        assert (await read.read(tenant, "alert", alert)).state == "running"
        stop.set()

    gateway.on_request = on_call
    await asyncio.wait_for(consume(worker, tenant, 0.05, stop), 5)
    assert await worker.run_one(tenant) is None and len(gateway.calls) == 1
    view = await read.read(tenant, "alert", alert)
    assert view.state == "completed" and view.advice.status == "complete"
    http = await pg.http_read(monkeypatch, reader, tenant, queued.source, {})
    assert http.status_code == 200 and http.json() == view.model_dump(mode="json")
    assert "operation_plan" not in http.text
    plan = await worker.read_operations(tenant, "alert", alert, view.task_id)
    assert (
        len(plan.operations) == 1
        and plan.operations[0].operation_id == view.advice.items[0].id
    )
    async with read.transaction(tenant, readonly=True) as store:
        row = await store.one(
            select(R.c.escalation_decision, R.c.state).where(R.c.id == run)
        )
        assert row["state"] == "completed" and row["escalation_decision"] is None


async def test_unadopted_and_registration_error_leave_triage_intact(
    database, tmp_path, monkeypatch
):
    tenant, owner, writer, reader = database
    alert = await new_alert(owner, tenant)
    stage, worker = setup_runtime(writer, tmp_path, AdviceGateway())
    run, output = await publication(stage, tenant, alert)
    async with BaselineService(owner).transaction(tenant) as store:
        await store.db.execute(
            update(A).where(A.c.id == alert).values(title="登录待核")
        )
    assert not (await stage.finish(tenant, run, output))["adopted"]
    assert await worker.run_one(tenant) is None

    async def failed_write(store, source):
        await store.db.execute(text("select 1/0"))

    monkeypatch.setattr(
        "app.socai2.response_advice_runtime.enqueue_advice", failed_write
    )
    run, output = await publication(stage, tenant, alert)
    assert (await stage.finish(tenant, run, output))["adopted"]
    result = await ResponseAdviceService(reader).read(tenant, "alert", alert)
    assert result.source.run_id == run and result.state == "not_generated"
    assert await worker.run_one(tenant) is None


async def test_benign_no_escalation_survives_independent_advice(database, tmp_path):
    if active_policy().alert_io is None:
        pytest.skip("current alert execution policy required")
    tenant, owner, writer, reader = database
    alert = await new_alert(owner, tenant)
    stage, worker = setup_runtime(writer, tmp_path, AdviceGateway())

    class TriageGateway(pg.Gateway):
        async def complete(self, wire, timeout):
            response = await super().complete(wire, timeout)
            schema = wire["response_format"]["json_schema"]["schema"]
            branch = next(
                item["properties"]
                for item in schema["anyOf"]
                if item["properties"]["verdict"]["enum"] == ["benign"]
            )
            evidence = branch["evidence_ids"]["items"]["enum"][0]
            response["choices"][0]["message"]["content"] = json.dumps(
                {
                    "verdict": "benign",
                    "confidence": 1.0,
                    "rationale": "受控分诊判定",
                    "evidence_ids": [evidence],
                    "recommendations": [],
                    "attck_mappings": [],
                }
            )
            return response

    async def query(service, tenant_id, name, args):
        async with service.transaction(tenant_id, readonly=True) as store:
            return [], await store.now()

    result = await stage.execute_alert(
        tenant, alert, uuid4(), gateway=TriageGateway(), query=query
    )
    assert result["state"] == "completed"
    reads = ResponseAdviceService(reader)
    for state in ("queued", "completed"):
        advice = await reads.read(tenant, "alert", alert)
        assert advice.state == state
        async with reads.transaction(tenant, readonly=True) as store:
            row = await store.one(
                select(R.c.escalation_decision).where(R.c.id == advice.source.run_id)
            )
            assert row["escalation_decision"] == "not_escalated"
        if state == "queued":
            assert await worker.run_one(tenant)
