"""Isolated PG. An unchanged I change_view does not prove current material versions."""
import json
from collections import Counter
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from app.models import socai2 as m
from app.socai2.analysis_dispatch_store import DispatchRepository
from app.socai2.analysis_dispatch_types import Completion
from app.socai2.analysis_dispatcher import AttemptContext
from app.socai2.analysis_incident_executor import (
    IncidentTaskExecutor,
    IncidentTaskPolicy,
)
from app.socai2.analysis_task_policy import AnalysisTaskPolicy
from app.socai2.analysis_tasks import AnalysisTaskService
from app.socai2.baseline_context import capture
from app.socai2.baseline_contracts import Actor, Start
from app.socai2.case_contracts import CaseCreate
from app.socai2.case_service import CaseService
from app.socai2.stage_results import StageResultService
from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker
from test_socai2_activity_flow_pg import Gateway
from test_socai2_activity_follow_pg import _add_member


async def _revise(service, tenant, aid):
    mid = uuid4()
    async with service.transaction(tenant) as store:
        await store.db.execute(insert(m.AlertMaterials).values(
            tenant_id=tenant, id=mid, alert_id=aid, revision=2, ocsf_json={"device": {"hostname": uuid4().hex}},
            detection={}, source_scope={}, retention={}, material_state="complete"))
        await store.db.execute(update(m.Alerts).where(
            m.Alerts.tenant_id == tenant, m.Alerts.id == aid).values(latest_material_id=mid))


async def run_material_check(writer, reader, tenant, user):
    sessions = async_sessionmaker(writer, expire_on_commit=False)
    cases = CaseService(sessions)
    read = CaseService(async_sessionmaker(reader, expire_on_commit=False))
    tasks = AnalysisTaskService(sessions, AnalysisTaskPolicy.load())
    repo = DispatchRepository(tasks, tenant)
    config = json.loads((Path(__file__).resolve().parents[3] / "deploy/local-investigation"
                         / "analysis-aic-executors.activity.example.json").read_text())
    policy = replace(IncidentTaskPolicy.from_config(config["incident"]), max_alerts_per_diagnosis=1)
    legacy = replace(policy, activity=None)
    source, iid = "lyc" + uuid4().hex, uuid4()
    async with cases.transaction(tenant) as store:
        await store.db.execute(insert(m.Incidents).values(
            tenant_id=tenant, id=iid, source_namespace=source, source_incident_id=str(iid), title=iid.hex))
    omitted, _ = await _add_member(cases, tenant, iid, source)
    selected, original = await _add_member(cases, tenant, iid, source)
    receipt = await cases.create_case(tenant, CaseCreate(
        title=uuid4().hex, operation_key=uuid4(), incident_ids=[iid]), actor=Actor(user_id=user, name=user.hex))
    case, = receipt.allocations

    async def diagnose():
        request = await tasks.submit(tenant, kind="incident_diagnosis", subject_id=iid,
                                     intent="rerun", source="user", operation_key=uuid4(), submitted_by=user)
        task = await repo.task(request["task_id"])
        stub = Gateway(SimpleNamespace(read=read, tenant=tenant, calls=Counter()), task)
        executor = IncidentTaskExecutor(StageResultService(sessions), tasks, legacy, gateway_factory=lambda: stub)
        attempt = await repo.prepare(task, started_at=await repo.now())
        material = await executor.load(task)
        assert material.value["input_selection"]["selected_alert_ids"] == [str(selected)]
        attempt = await repo.begin(task, material, attempt_id=attempt["id"])
        result = await executor.execute(AttemptContext(repo, task, attempt), material)
        ended = await repo.finish(Completion(task, attempt["id"], await repo.now(), result))
        assert ended["state"] == "completed"
        return material.value["change_view"]

    async def event(current):
        async with read.transaction(tenant, readonly=True) as store:
            context = await capture(store.db, tenant, case.case_id, Start(
                operation_key=uuid4(), expected_scope_revision=case.scope_revision), incident_policy=current)
            return context.incidents[str(iid)]

    first_view = await diagnose()
    assert all(m["triage"] is None and m["feedback"] is None for m in first_view["members"])
    first = await event(policy)
    assert first.diagnosis_usable
    await _revise(cases, tenant, omitted)
    assert (await event(policy)).analysis_material == first.analysis_material
    await _revise(cases, tenant, selected)
    assert (await event(legacy)).analysis_material == first.analysis_material
    assert (await event(None)).analysis_material == first.analysis_material
    stale = await event(policy)
    assert stale.analysis_material is None and not stale.diagnosis_usable and stale.diagnosis is None
    assert "incident_terminal_material_unavailable" in stale.limitations
    assert await diagnose() == first_view
    fresh = await event(policy)
    assert fresh.diagnosis_usable and fresh.analysis_material["source_run_id"] != first.analysis_material["source_run_id"]
    async with read.transaction(tenant, readonly=True) as store:
        saved = (await store.db.execute(select(m.Artifacts.content_json).where(
            m.Artifacts.tenant_id == tenant, m.Artifacts.incident_id == iid,
            m.Artifacts.id == first.analysis_material["input"]["id"]))).scalar_one()
        assert saved["members"][0]["material"]["id"] == str(original)
