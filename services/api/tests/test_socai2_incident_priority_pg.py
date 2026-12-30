"""Isolated native ingestion, I publication and Case read of a bounded directory."""
import json
import os
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest
import test_socai2_activity_flow_pg as activity
from sqlalchemy import insert, update
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import create_async_engine
from test_socai2_activity_follow_material_pg import _revise
from test_socai2_incident_batch_execution_pg import BatchGateway

from app.models.tenant import Tenant, User
from app.socai2.baseline_context import capture
from app.socai2.baseline_contracts import Actor, Start
from app.socai2.incident_inputs import CHANGE_VERSION
from app.socai2.incident_priority import read_incident_selection
from app.socai2.investigation_activity import compare_activity
from app.socai2.investigation_activity_store import expand_activity_member
from app.socai2.investigation_activity_trigger_store import read_progress
from app.socai2.runtime_policy import active_policy
from app.socai2.stage_reader import StageReader
from app.socai2.stage_results import source_input

PG = os.environ.get("SOCAI2_INCIDENT_PRIORITY_PG")


async def _check(writer, reader, tenant, actor, batch):
    flow = activity.Flow(writer, reader, tenant, actor, "exception")
    flow.clock = await flow.repo.now()
    policy = replace(flow.incident.policy, max_alerts_per_diagnosis=2)
    flow.incident.policy = flow.case.incident_policy = policy
    for offset in range(4):
        await flow.add(flow.ports[0] + offset, exception=not offset)
    early, omitted, _, recent = flow.members
    async with flow.service.transaction(tenant) as store:
        alerts = activity.m.Alerts
        await store.db.execute(update(alerts).where(alerts.tenant_id == tenant, alerts.id == early).values(severity="low"))
        await store.db.execute(update(alerts).where(alerts.tenant_id == tenant, alerts.id != early).values(severity="high"))
    async with flow.read.transaction(tenant, readonly=True) as store:
        legacy = await source_input(store, "incident_diagnosis", flow.iid, validated_triage=True, incident_limit=2)
        assert legacy["input_selection"]["policy"] == "recently_linked"
        assert str(early) not in legacy["input_selection"]["selected_alert_ids"]
    job = await flow.tasks.submit(tenant, kind="incident_diagnosis", subject_id=flow.iid, intent="initial",
                                  source="ingress", operation_key=uuid4())
    unseen = {omitted, list(flow.members)[2]}
    messages_seen = []

    class InspectGateway(BatchGateway if batch else activity.Gateway):
        async def complete(self, wire, timeout):
            content = json.dumps(wire.get("messages") or wire["input"], ensure_ascii=False)
            assert "目录外另有2条未核" in content
            assert all(str(aid) not in content and str(flow.members[aid]) not in content for aid in unseen)
            messages_seen.append(True)
            return await super().complete(wire, timeout)

    with patch.object(activity, "Gateway", InspectGateway):
        run = await flow.execute(job["task_id"])
    assert len(messages_seen) == (3 if batch else 1)
    assert await flow.incident.service.freshness(tenant, run)
    receipt = await flow.service.create_case(tenant, activity.CaseCreate(
        operation_key=uuid4(), title="连接活动调查", incident_ids=[flow.iid]), actor=actor)
    case, = receipt.allocations
    flow.cid = case.case_id
    state = (await flow.states())["incident"]

    async def case_read():
        async with flow.read.transaction(tenant, readonly=True) as store:
            context = await capture(store.db, tenant, case.case_id, Start(
                operation_key=uuid4(), expected_scope_revision=case.scope_revision), incident_policy=policy)
            assert set(context.alerts) == set(map(str, flow.members))
            return context.incidents[str(flow.iid)]

    async with flow.read.transaction(tenant, readonly=True) as store:
        frozen = await read_incident_selection(store, flow.iid, run)
        selected = frozen["input_selection"]
        assert selected["policy"] == "activity_priority"
        assert selected["selected_alert_ids"] == [str(early), str(recent)]
        assert selected["total_member_count"] == 4 and selected["omitted_count"] == 2
        index = frozen["selection_priority"]["directory"]
        assert index[str(omitted)]["status"] == "outside_limit"
        assert "unique_outcome" in index[str(early)]["reasons"]
        progress = await read_progress(store, state)
        expanded = await expand_activity_member(store, "incident", flow.iid, progress.activity_id, omitted)
        assert expanded["material_id"] == index[str(omitted)]["material_id"] == str(flow.members[omitted])
        history = StageReader(store, "incident_diagnosis", flow.iid)
        entry = await history.entry(await history.run(run), await history.subject())
        assert entry.is_current_pointer and entry.valid_for_current_input and entry.input_selection is None
        level = entry.result.diagnosis["program_facts"]["incident_severity"]
        assert level["state"] == "partial_member_scope" and level["severity_auto"] is None
        assert set(level["missing_member_ids"]) == set(map(str, unseen))
        assert entry.analysis_coverage.state == "partial"
        assert set(entry.analysis_coverage.covered_alert_ids) == {early, recent}
        assert "incident_priority_selection_internal" in entry.analysis_coverage.limitations
    initial = await case_read()
    assert initial.diagnosis_usable and initial.analysis_material["source_run_id"] == str(run)
    assert initial.analysis_material["input_selection"] == selected
    assert set(initial.analysis_material["case_selected_alert_ids"]) == {str(early), str(recent)}
    fresh = await flow.incident.load({"tenant_id": tenant, "subject_id": flow.iid})
    assert fresh.value["selection_priority"] == frozen["selection_priority"]
    assert fresh.completed_comparison.state == "same"
    assert fresh.value["change_view"]["version"] == CHANGE_VERSION
    for item in fresh.value["change_view"]["members"]:
        slot = index[item["alert_id"]]
        assert (item["material_id"], item["revision"]) == (slot["material_id"], slot["revision"])
    assert fresh.value["input_selection"]["selected_alert_ids"] == selected["selected_alert_ids"]
    assert await flow.incident.check_updates(tenant, state["next_check_at"]) == {"checked": 1, "submitted": 0}

    # A correction outside the frozen I selection belongs to a future check.
    # A selected correction prevents current reuse, not historical retrieval.
    await _revise(flow.service, tenant, omitted)
    assert (await case_read()).analysis_material == initial.analysis_material
    assert await flow.incident.service.freshness(tenant, run)
    updated = await flow.incident.load({"tenant_id": tenant, "subject_id": flow.iid})
    directory_change = compare_activity(fresh.activity.snapshot, updated.activity.snapshot)
    assert directory_change["kind"] == "material" and "material_changed" in directory_change["reasons"]
    rerun = await flow.tasks.submit(tenant, kind="incident_diagnosis", subject_id=flow.iid,
                                   intent="rerun", source="user", operation_key=uuid4(), submitted_by=actor.user_id)
    class CorrectionGateway(activity.Gateway):
        async def complete(self, wire, timeout):
            await _revise(flow.service, tenant, early)
            return await super().complete(wire, timeout)

    with patch.object(activity, "Gateway", CorrectionGateway):
        changed = await flow.execute(rerun["task_id"])
    assert not await flow.incident.service.freshness(tenant, run)
    assert (await case_read()).analysis_material is None
    async with flow.read.transaction(tenant, readonly=True) as store:
        assert await read_incident_selection(store, flow.iid, run) == frozen
        assert await expand_activity_member(store, "incident", flow.iid, progress.activity_id, omitted) == expanded
        history = StageReader(store, "incident_diagnosis", flow.iid)
        assert (await history.entry(await history.run(run), await history.subject())).freshness == "stale"
        late = await history.entry(await history.run(changed), await history.subject())
        assert late.freshness == "stale" and not late.is_current_pointer


@pytest.mark.skipif(not PG, reason="isolated PG profile required")
@pytest.mark.parametrize("batch", [False, True])
async def test_priority_is_frozen_once_and_shared_by_publication_and_c1(monkeypatch, batch):
    path = Path(PG).resolve()
    assert path.is_relative_to(activity.PROFILE.parents[1] / ".local/validation")
    url = URL.create("postgresql+asyncpg", **json.loads(path.read_text()))
    assert url.host in {"127.0.0.1", "::1", "localhost"}
    for variable, name in {
        "SOCAI2_ANALYSIS_TASKS_CONFIG_FILE": "analysis-tasks.json",
        "SOCAI2_CASE_ALLOCATION_CONFIG_FILE": "case-allocation.json",
        "SOCAI2_INVESTIGATION_POLICY": "investigation-policy-case-v1.toml",
        "SOCAI2_SUBJECT_RISK_CONFIG_FILE": "subject-risk.json",
        "SOCAI2_INVESTIGATION_MEMORY_PROFILE": "investigation-memory-context.json",
    }.items():
        monkeypatch.setenv(variable, str(activity.PROFILE / name))
    active_policy.cache_clear()
    writer, reader = (create_async_engine(url, hide_parameters=True) for _ in range(2))
    tenant, user = uuid4(), uuid4()
    actor = Actor(user_id=user, name=user.hex[:12])
    try:
        async with writer.begin() as conn:
            await conn.execute(insert(Tenant.__table__).values(id=tenant, name=tenant.hex, slug=tenant.hex))
            await conn.execute(insert(User.__table__).values(id=user, tenant_id=tenant, username=actor.name,
                email=f"{user.hex}@{tenant.hex}.internal", hashed_password=uuid4().hex, is_active=False))
        await _check(writer, reader, tenant, actor, batch)
    finally:
        active_policy.cache_clear()
        await reader.dispose()
        await writer.dispose()
