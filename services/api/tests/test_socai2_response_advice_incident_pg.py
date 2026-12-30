"""Final incident publication, internal operation bindings and dedicated GET on PostgreSQL."""

import json
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
import test_socai2_response_advice_tasks_pg as pg
from response_advice_pg_sources import _add
from socai2_test_model_view import synthetic_measure
from sqlalchemy import text, update
from test_socai2_incident_batch_synthesis import answer_for
from test_socai2_response_advice_alert_pg import AdviceGateway, new_alert

from app.models import socai2 as m
from app.socai2.analysis_dispatch_store import DispatchRepository
from app.socai2.analysis_dispatcher import AttemptContext
from app.socai2.analysis_task_policy import AnalysisTaskPolicy
from app.socai2.analysis_tasks import AnalysisTaskService
from app.socai2.baseline_service import BaselineService
from app.socai2.baseline_store import StoreError
from app.socai2.response_advice_runtime import configure_advice
from app.socai2.response_advice_tasks import ResponseAdviceService
from app.socai2.runtime_policy import active_policy
from app.socai2.stage_results import (
    A,
    I,
    IncidentOutput,
    StageResultService,
    source_input,
)

database = pg.database
pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(not pg.PROFILE, reason="isolated advice profile required"),
]


async def new_incident(owner, tenant):
    members = [
        await new_alert(owner, tenant, source_ip=ip)
        for ip in ("192.0.2.11", "192.0.2.12")
    ]
    incident = uuid4()
    async with BaselineService(owner).transaction(tenant) as store:
        role = store.db.get_bind().dialect.identifier_preparer.quote_identifier(
            json.loads(Path(pg.PROFILE).read_text())["writer"]
        )
        await store.db.execute(
            text(f"GRANT INSERT, UPDATE ON socai2.incident_diagnoses TO {role}")
        )
        await _add(
            store,
            I,
            id=incident,
            source_namespace="lyc_advice",
            source_incident_id=str(incident),
            title="多次远程登录待核实",
        )
        for alert in members:
            await _add(
                store,
                m.IncidentAlerts.__table__,
                id=uuid4(),
                incident_id=incident,
                alert_id=alert,
                membership_source="manual",
                correlation_basis={},
                basis_version="1",
                source_operation_id=uuid4(),
            )
    return incident, members


def runtime(writer, directory, gateway=None):
    stage = StageResultService(writer)
    profile = directory / "worker.toml"
    template = pg.ROOT / "deploy/local-investigation/response-advice.example.toml"
    profile.write_text(
        template.read_text().replace("enabled = false", "enabled = true", 2)
    )
    executors = {
        k: SimpleNamespace(service=stage)
        for k in ("alert_triage", "incident_diagnosis")
    }
    worker = configure_advice(
        executors, profile, gateway_factory=(lambda: gateway) if gateway else None
    )
    return stage, worker


async def publish(stage, tenant, incident, members, *, partial=False, selected=False):
    policy = active_policy()
    async with stage.transaction(tenant) as store:
        limits = policy.incident_diagnosis.limits(await store.now(), policy.identity)
    operation = uuid4()
    dispatch = {}
    if selected:
        async with stage.transaction(tenant, readonly=True) as store:
            frozen = await source_input(
                store,
                "incident_diagnosis",
                incident,
                validated_triage=True,
                with_queries=True,
                with_citation_quality=True,
                incident_limit=len(members),
            )
        lifecycle = pg.ROOT / "deploy/local-investigation/analysis-tasks.json"
        service = AnalysisTaskService(stage.sessions, AnalysisTaskPolicy(**json.loads(lifecycle.read_text())))
        repo = DispatchRepository(service, tenant)
        request = await service.submit(tenant, kind="incident_diagnosis", subject_id=incident,
            intent="check", source="periodic", operation_key=operation)
        task = await repo.task(request["task_id"])
        attempt = await repo.prepare(task, started_at=await repo.now())
        context = AttemptContext(repo, task, attempt)
        operation = context.operation_key
        dispatch = {"frozen_source": frozen, "dispatch_context": context}
    claim = await stage.begin(
        tenant,
        "incident_diagnosis",
        incident,
        operation,
        **dispatch,
        producer="test_final_diagnosis",
        limits=limits,
    )
    output = IncidentOutput(
        summary="登录记录待核对",
        conclusion="请核对登录授权",
        business_verdict="needs_review",
        findings=[],
        source_refs=[],
        open_questions=[],
        limitations=[],
    )
    assessed = [{"alert_id": str(a), "state": "summarized"} for a in members]
    if partial:
        assessed[-1]["state"] = "not_reviewed"
    run = claim["run_id"]
    result = await stage.finish(tenant, run, output, validated_members=assessed)
    assert result["adopted"]
    assert result == await stage.finish(tenant, run, output, validated_members=assessed)
    if selected:
        async with service.transaction(tenant) as store:
            await store.finish_attempt(attempt["id"], outcome="completed")
    return run


async def test_final_only_current_and_pinned(database, tmp_path, monkeypatch):
    tenant, owner, writer, reader = database
    incident, members = await new_incident(owner, tenant)
    gateway = AdviceGateway()
    stage, worker = runtime(writer, tmp_path, gateway)
    reads = ResponseAdviceService(reader)
    run = await publish(stage, tenant, incident, members)
    q = await reads.read(tenant, "incident", incident)
    assert (
        q.state == "queued"
        and q.source.run_id == run
        and q.source.diagnosis_revision == 1
    )
    assert await worker.run_one(tenant) == q.task_id
    view = await reads.read(tenant, "incident", incident)
    assert view.state == "completed" and view.advice.status == "complete"
    assert set(view.advice.items[0].member_refs) == set(members)
    plan = await worker.read_operations(tenant, "incident", incident, q.task_id)
    assert plan.source == view.source and plan.operations[0].target_ref == str(incident)
    http = await pg.http_read(monkeypatch, reader, tenant, view.source, {})
    assert (
        http.status_code == 200
        and http.json() == view.model_dump(mode="json")
        and "operation_plan" not in http.text
    )
    await publish(stage, tenant, incident, members, partial=True)
    current = await reads.read(tenant, "incident", incident)
    assert current.source.diagnosis_revision == 2 and current.advice is None
    with pytest.raises(StoreError, match="advice_source_not_found"):
        await worker.read_operations(tenant, "incident", incident, q.task_id)
    old = await pg.http_read(
        monkeypatch,
        reader,
        tenant,
        view.source,
        {"run_id": run, "result_id": view.source.result_id},
    )
    assert old.json()["advice"] == http.json()["advice"]
    assert (
        await worker.run_one(tenant) == current.task_id
        and await worker.run_one(tenant) is None
    )
    assert (await reads.read(tenant, "incident", incident)).advice.status == "partial"
    assert len(gateway.calls) == 2


async def test_batched_diagnosis_only_enqueues_after_final(
    database, tmp_path, monkeypatch
):
    monkeypatch.setenv(
        "SOCAI2_SUBJECT_RISK_CONFIG_FILE",
        str(pg.ROOT / "deploy/local-investigation/subject-risk.json"),
    )
    tenant, owner, writer, reader = database
    incident, _ = await new_incident(owner, tenant)
    stage, worker = runtime(writer, tmp_path, AdviceGateway())
    reads = ResponseAdviceService(reader)

    class GroupGateway(pg.Gateway):
        measured = 0

        async def measure(self, wire, stage):
            stats = await synthetic_measure(wire, stage)
            self.measured += 1
            if self.measured == 1:
                stats["context_fits"] = False
            return stats

        async def complete(self, wire, timeout):
            assert (await reads.read(tenant, "incident", incident)).task_id is None
            assert await worker.run_one(tenant) is None
            response = await super().complete(wire, timeout)
            response["choices"][0]["message"]["content"] = json.dumps(answer_for(wire))
            return response

    gateway = GroupGateway()
    result = await stage.execute_incident(tenant, incident, uuid4(), gateway=gateway)
    assert result["state"] == "completed" and len(gateway.calls) == 3
    queued = await reads.read(tenant, "incident", incident)
    assert queued.state == "queued"
    assert (
        await worker.run_one(tenant) == queued.task_id
        and await worker.run_one(tenant) is None
    )
    assert (await reads.read(tenant, "incident", incident)).state == "completed"


async def test_selected_material_change_retires_operations(database, tmp_path):
    tenant, owner, writer, reader = database
    incident, members = await new_incident(owner, tenant)
    stage, worker = runtime(writer, tmp_path, AdviceGateway())
    reads = ResponseAdviceService(reader)
    run = await publish(stage, tenant, incident, members, selected=True)
    task = await worker.run_one(tenant)
    previous = await reads.read(tenant, "incident", incident)
    assert previous.state == "completed" and previous.source.run_id == run
    async with BaselineService(owner).transaction(tenant) as store:
        material = uuid4()
        await _add(
            store,
            m.AlertMaterials.__table__,
            id=material,
            alert_id=members[0],
            revision=2,
            detection={},
            source_scope={"source": "lyc_advice"},
            material_state="complete",
            retention={},
        )
        await store.db.execute(
            update(A).where(A.c.id == members[0]).values(latest_material_id=material)
        )
    now = await reads.read(tenant, "incident", incident)
    assert now.source_state == "stale" and now.advice is None
    assert (
        await reads.read(
            tenant,
            "incident",
            incident,
            run_id=run,
            result_id=previous.source.result_id,
        )
    ).advice == previous.advice
    with pytest.raises(StoreError, match="advice_source_not_current"):
        await worker.read_operations(tenant, "incident", incident, task)


async def test_mismatched_internal_step_is_never_released(database, tmp_path):
    tenant, owner, writer, _reader = database
    incident, members = await new_incident(owner, tenant)
    stage, worker = runtime(writer, tmp_path, AdviceGateway())
    await publish(stage, tenant, incident, members)
    task = await worker.run_one(tenant)
    assert await worker.read_operations(tenant, "incident", incident, task)
    async with worker.transaction(tenant) as store:
        await store.db.execute(
            text("""
            UPDATE socai2.response_advice_attempts
               SET receipt=jsonb_set(receipt,'{operation_plan,operations,0,target_ref}',to_jsonb(CAST(:other AS text)))
             WHERE tenant_id=:tenant AND task_id=:task
        """),
            {"other": str(uuid4()), "tenant": tenant, "task": task},
        )
    with pytest.raises(StoreError, match="service_unavailable"):
        await worker.read_operations(tenant, "incident", incident, task)
