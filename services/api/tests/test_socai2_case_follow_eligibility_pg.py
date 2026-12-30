"""Run one follow race per isolated tenant, committing changes between prefilter and lock."""
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest
from app.models import socai2 as m
from app.socai2 import case_relations
from app.socai2.analysis_dispatch_store import DispatchRepository
from app.socai2.analysis_dispatch_types import (
    Completion,
    ExecutionFailure,
    classify_failure,
)
from app.socai2.analysis_dispatcher import AttemptContext
from app.socai2.analysis_incident_executor import (
    IncidentTaskExecutor,
    IncidentTaskPolicy,
)
from app.socai2.analysis_task_policy import AnalysisTaskPolicy
from app.socai2.analysis_tasks import AnalysisTaskService
from app.socai2.baseline_contracts import Actor
from app.socai2.case_allocation_policy import CaseAllocationPolicy
from app.socai2.case_contracts import CaseCreate, MemberChange
from app.socai2.case_service import CaseService
from app.socai2.case_update_scanner import follow_current
from app.socai2.model_errors import INPUT_CONTRACT_REJECTED
from app.socai2.stage_results import StageResultService
from socai2_test_model_view import synthetic_measure
from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker
from test_socai2_activity_flow_pg import PG_PROFILE, isolated_activity_pg


@pytest.mark.asyncio
@pytest.mark.skipif(not PG_PROFILE, reason="isolated PG profile required")
@pytest.mark.parametrize("scenario", [
    "stale", "switched", "closed", "expired", "excluded", "complete", "manual",
    "missing_policy", "changed_limit", "prefilter_limit", "same_selection", "retry",
])
async def test_eligibility_under_lock(monkeypatch, scenario):
    async with isolated_activity_pg(monkeypatch) as (writer, reader, tenant, actor):
        await run_follow_check(writer, reader, tenant, actor.user_id, scenario)


class InputGuard:
    """Produce a real locally terminal I receipt without sending any request."""
    provider = "chat_completions"
    schema_profile = "vllm_grammar_v1"
    model = "synthetic"
    measure = staticmethod(synthetic_measure)

    async def configure(self, *_):
        return True

    async def complete(self, *_):
        raise ExecutionFailure(INPUT_CONTRACT_REJECTED, stage="execute", not_executed=True)


class ConnectFailure(InputGuard):
    async def complete(self, *_):
        raise ConnectionRefusedError


async def run_incident(sessions, tasks, tenant, iid, policy, *, retry=False):
    repo = DispatchRepository(tasks, tenant)
    executor = IncidentTaskExecutor(StageResultService(sessions), tasks, policy,
        gateway_factory=ConnectFailure if retry else InputGuard)
    submission = await tasks.submit(tenant, kind="incident_diagnosis", subject_id=iid,
        intent="rerun" if retry else "initial", source="user" if retry else "ingress", operation_key=uuid4())
    task = await repo.task(submission["task_id"])
    attempt = await repo.prepare(task, started_at=await repo.now())
    material = await executor.load(task)
    attempt = await repo.begin(task, material, attempt_id=attempt["id"])
    try:
        result = await executor.execute(AttemptContext(repo, task, attempt), material)
    except ConnectionRefusedError as exc:
        assert retry
        result = classify_failure(exc, stage="execute")
    ended = await repo.finish(Completion(task, attempt["id"], await repo.now(), result))
    if retry:
        assert result.retryable and ended["state"] == "waiting" and ended["next_retry_at"] is not None
    else:
        assert result.error_code == INPUT_CONTRACT_REJECTED and ended["state"] == "failed"
    return material.value["input_selection"]["selected_alert_ids"]


async def run_follow_check(writer, reader, tenant, user, scenario):
    assert scenario in {"stale", "switched", "closed", "expired", "excluded", "complete", "manual",
                        "missing_policy", "changed_limit", "prefilter_limit", "same_selection", "retry"}
    sessions = async_sessionmaker(writer, expire_on_commit=False)
    cases, read = CaseService(sessions), CaseService(async_sessionmaker(reader, expire_on_commit=False))
    tasks = AnalysisTaskService(sessions, AnalysisTaskPolicy.load())
    allocation = replace(CaseAllocationPolicy.load(), max_alerts=2)
    policy = IncidentTaskPolicy(max_alerts_per_diagnosis=4 if scenario == "same_selection" else 1, scan_batch_size=1)
    executor = SimpleNamespace(service=cases, task_service=tasks, allocation_policy=allocation, incident_policy=policy)
    actor, iid = Actor(user_id=user, name="Follow"), uuid4()
    old, excluded, filler = uuid4(), uuid4(), uuid4()
    fresh = [uuid4(), uuid4()]
    late = uuid4()

    async def snapshot():
        async with read.transaction(tenant, readonly=True) as store:
            rows = {}
            for model in (m.Cases, m.CaseAlerts, m.CaseIncidents, m.CaseAlertExclusions, m.Incidents,
                          m.IncidentAlerts, m.AnalysisTasks, m.AnalysisAttempts, m.AnalysisSubjectState,
                          m.Activities, m.ActivityTargets, m.Runs):
                table = model.__table__
                rows[model] = [dict(r) for r in (await store.db.execute(select(table)
                    .where(table.c.tenant_id == tenant).order_by(*table.primary_key))).mappings()]
            return rows

    async def link(members, *, earlier=False):
        async with cases.transaction(tenant) as store:
            at = await store.now() - timedelta(days=int(earlier))
            await store.db.execute(insert(m.IncidentAlerts), [{"tenant_id": tenant, "id": uuid4(), "incident_id": iid,
                "alert_id": aid, "membership_source": "manual", "linked_at": at, "correlation_basis": {},
                "basis_version": "v1", "source_operation_id": uuid4()} for aid in members])

    async with cases.transaction(tenant) as store:
        await store.db.execute(insert(m.Incidents).values(tenant_id=tenant, id=iid, source_namespace="lyc-follow",
            source_incident_id=str(iid), title="Follow"))
        for aid in [old, excluded, filler, *fresh, late]:
            mid = uuid4()
            await store.db.execute(insert(m.Alerts).values(tenant_id=tenant, id=aid, source_namespace="lyc-follow",
                source_identity_key=str(aid), title="Follow", event_time=await store.now(), event_time_source="source"))
            await store.db.execute(insert(m.AlertMaterials).values(tenant_id=tenant, id=mid, alert_id=aid, revision=1,
                raw_text="Follow", raw_json={"flag": False}, detection={}, source_scope={}, retention={},
                material_state="complete"))
            await store.db.execute(update(m.Alerts).where(m.Alerts.tenant_id == tenant, m.Alerts.id == aid)
                .values(latest_material_id=mid))
    await link([old, excluded])
    created = await cases.create_case(tenant, CaseCreate(operation_key=uuid4(), title="Follow", incident_ids=[iid]),
        actor=actor)
    cid = created.primary_case_id
    await cases.change_members(tenant, cid, MemberChange(operation_key=uuid4(),
        expected_scope_revision=created.allocations[0].scope_revision, alert_ids=[old, filler]), actor=actor)
    await link(fresh)
    if scenario != "manual":
        selected = await run_incident(sessions, tasks, tenant, iid, policy)
        if scenario == "same_selection":
            assert set(selected) == set(map(str, [old, excluded, *fresh]))
            executor.incident_policy = IncidentTaskPolicy(max_alerts_per_diagnosis=5, scan_batch_size=1)
        else:
            assert len(selected) == 1 and selected[0] in set(map(str, fresh))
        if scenario == "prefilter_limit":
            executor.incident_policy = IncidentTaskPolicy(max_alerts_per_diagnosis=2, scan_batch_size=1)
    before = None
    follow = case_relations.follow

    async def after_prefilter(*args, **kwargs):
        nonlocal before
        assert before is None
        if scenario == "retry":
            await run_incident(sessions, tasks, tenant, iid, policy, retry=True)
        elif scenario == "missing_policy":
            kwargs["incident_policy"] = None
        elif scenario == "changed_limit":
            kwargs["incident_policy"] = IncidentTaskPolicy(max_alerts_per_diagnosis=2, scan_batch_size=1)
        elif scenario in {"stale", "complete"}:
            # An older link changes the full membership but leaves the I selection current.
            await link([late], earlier=scenario == "complete")
        elif scenario == "switched":
            await cases.create_case(tenant, CaseCreate(operation_key=uuid4(), title="Other", incident_ids=[iid]),
                actor=actor)
        elif scenario in {"closed", "expired", "excluded"}:
            async with cases.transaction(tenant) as store:
                now = await store.now()
                case = update(m.Cases).where(m.Cases.tenant_id == tenant, m.Cases.id == cid)
                if scenario == "closed":
                    await store.db.execute(case.values(handling_status="resolved", resolved_at=now,
                        resolved_by=user, resolution_note="Closed"))
                elif scenario == "expired":
                    await store.db.execute(case.values(created_at=now - timedelta(seconds=tasks.policy.automatic_window_seconds)))
                else:
                    await store.db.execute(insert(m.CaseAlertExclusions), [{"tenant_id": tenant, "case_id": cid,
                        "alert_id": aid, "excluded_at": now, "excluded_by": user, "operation_key": uuid4()} for aid in fresh])
        before = await snapshot()
        return await follow(*args, **kwargs)

    with patch.object(case_relations, "follow", after_prefilter):
        receipts = await follow_current(executor, tenant, cid, automatic=scenario != "manual")
    assert before is not None
    after = await snapshot()
    if scenario in {"switched", "closed", "expired", "excluded", "missing_policy"}:
        assert receipts == [] and before == after
        return
    expected = [*fresh, late] if scenario in {"complete", "stale"} else fresh
    receipt, = receipts
    assert sorted(aid for item in receipt.allocations for aid in item.added_alert_ids) == sorted(expected)
    assert receipt.excluded_alert_ids == [excluded] and before[m.CaseAlertExclusions] == after[m.CaseAlertExclusions]
    assert sorted(r["alert_id"] for r in after[m.CaseAlerts]) == sorted([old, filler, *expected])
    assert {r["alert_id"] for r in after[m.CaseAlerts] if r["case_id"] == cid} == {old, filler}
    assert after[m.Incidents][0]["active_case_id"] == receipt.receiving_case_id != cid
    assert next(r for r in after[m.Cases] if r["id"] == cid)["receiving_case_id"] == receipt.receiving_case_id
    added = {item.case_id: item.initial_task.task_id for item in receipt.allocations if item.created}
    assert len(added) == (len(expected) + 1) // 2
    assert sorted((r["subject_id"], r["id"]) for r in after[m.AnalysisTasks] if r["subject_id"] in added) == sorted(added.items())
    assert before[m.Runs] == after[m.Runs]
    assert not await follow_current(executor, tenant, receipt.receiving_case_id, automatic=scenario != "manual")
    assert await snapshot() == after
