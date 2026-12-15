"""Call run_follow_check with isolated migrated engines and a fresh tenant and user."""
import asyncio
import json
from copy import copy
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

from app.models import socai2 as m
from app.socai2 import case_relations
from app.socai2.analysis_case_executor import CaseTaskExecutor
from app.socai2.analysis_dispatch_store import DispatchRepository
from app.socai2.analysis_incident_executor import IncidentTaskPolicy
from app.socai2.analysis_task_policy import AnalysisTaskPolicy
from app.socai2.analysis_task_store import A, R, T
from app.socai2.analysis_tasks import AnalysisTaskService
from app.socai2.baseline_context import capture
from app.socai2.baseline_contracts import Actor, Start
from app.socai2.case_allocation_contracts import FollowIncident
from app.socai2.case_allocation_policy import CaseAllocationPolicy
from app.socai2.case_contracts import AssociationRequest
from app.socai2.case_execution_input import CaseExecutionPolicy
from app.socai2.case_service import CaseService
from app.socai2.case_update_scanner import AutomaticCaseActor, follow_current
from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker
from test_socai2_war_room_replies_periodic_pg import _baseline


async def _link(store, iid, aid):
    await store.db.execute(insert(m.IncidentAlerts).values(
        tenant_id=store.tenant_id, id=uuid4(), incident_id=iid, alert_id=aid,
        membership_source="fusion", correlation_basis={}, basis_version="v1", source_operation_id=uuid4()))


async def _add_member(service, tenant, iid, namespace):
    aid, mid = uuid4(), uuid4()
    async with service.transaction(tenant) as store:
        await store.db.execute(insert(m.Alerts).values(
            tenant_id=tenant, id=aid, source_namespace=namespace, source_identity_key=str(aid),
            title=aid.hex, event_time=await store.now(), event_time_source="source"))
        await store.db.execute(insert(m.AlertMaterials).values(
            tenant_id=tenant, id=mid, alert_id=aid, revision=1, ocsf_json={"device": {"hostname": aid.hex}},
            detection={}, source_scope={}, retention={}, material_state="complete"))
        await store.db.execute(update(m.Alerts).where(
            m.Alerts.tenant_id == tenant, m.Alerts.id == aid).values(latest_material_id=mid))
        await _link(store, iid, aid)
    return aid, mid


async def _work(reader, tenant, cid):
    async with reader.transaction(tenant, readonly=True) as store:
        return [set((await store.db.execute(select(table.c.id).where(
            *store.where(table, subject == cid)))).scalars())
            for table, subject in ((T, T.c.subject_id), (A, A.c.subject_id), (R, R.c.case_id))]


async def _locked_checks(store, cid, iid, aid, executor):
    """Each savepoint changes one eligibility condition after preselection."""
    policy, tenant = executor.task_service.policy, store.tenant_id
    now = await store.now()
    for change in (
        update(m.Incidents).where(m.Incidents.tenant_id == tenant, m.Incidents.id == iid)
        .values(active_case_id=None),
        update(m.Cases).where(m.Cases.tenant_id == tenant, m.Cases.id == cid)
        .values(handling_status="resolved", resolved_at=now),
        update(m.Alerts).where(m.Alerts.tenant_id == tenant, m.Alerts.id == aid)
        .values(source_namespace="lyc" + uuid4().hex),
        insert(m.CaseAlertExclusions).values(tenant_id=tenant, case_id=cid, alert_id=aid,
                                            operation_key=uuid4(), excluded_at=now),
    ):
        point = await store.db.begin_nested()
        await store.db.execute(change)
        assert await case_relations._automatic_selection(
            store, cid, cid, iid, policy, executor.incident_policy) is None
        await point.rollback()


async def run_follow_check(writer, reader, tenant, user):
    sessions = async_sessionmaker(writer, expire_on_commit=False)
    service = CaseService(sessions)
    read = CaseService(async_sessionmaker(reader, expire_on_commit=False))
    tasks = AnalysisTaskService(sessions, AnalysisTaskPolicy.load())
    config = json.loads((Path(__file__).resolve().parents[3] / "deploy/local-investigation"
                         / "analysis-aic-executors.activity.example.json").read_text())
    incident = IncidentTaskPolicy.from_config(config["incident"])
    assert incident.activity is not None
    case = config["case"]
    batch = case.pop("scan_batch_size")
    executor = CaseTaskExecutor(service, CaseExecutionPolicy.from_config(case), tasks, batch,
                                replace(CaseAllocationPolicy.load(), max_alerts=2), incident_policy=incident)
    legacy = copy(executor)
    legacy.incident_policy = replace(incident, activity=None)
    actor = Actor(user_id=user, name=user.hex)
    repo = DispatchRepository(tasks, tenant)
    cid, claim, _, scope, _ = await _baseline(legacy, repo, actor)
    original, = scope.alert_ids
    iid = uuid4()
    async with service.transaction(tenant) as store:
        namespace = (await store.case(cid, lock=False))["source_namespace"]
        await store.db.execute(insert(m.Incidents).values(
            tenant_id=tenant, id=iid, source_namespace=namespace, source_incident_id=str(iid), title=iid.hex))
        await _link(store, iid, original)
    await service.associate(tenant, cid, AssociationRequest(
        operation_key=uuid4(), expected_scope_revision=claim.scope_revision, incident_ids=[iid]), actor=actor)
    before = await read.read_investigation_memory(tenant, cid)
    question, = before.questions
    assert question.origin.scope.kind == "whole_case" and question.current_answer is not None
    work = await _work(read, tenant, cid)
    aid, mid = await _add_member(service, tenant, iid, namespace)
    assert await follow_current(legacy, tenant, cid, automatic=True) == []
    # Exercise a real expired window without changing the original completion or its attempt.
    short = replace(tasks.policy, automatic_window_seconds=1)
    await asyncio.sleep(short.automatic_window_seconds)
    async with service.transaction(tenant) as store:
        assert await store.members(cid) == {original}
        assert await case_relations._automatic_selection(store, cid, cid, iid, short, incident) is None
        assert await case_relations._automatic_selection(
            store, cid, cid, iid, tasks.policy, legacy.incident_policy) is None
        await _locked_checks(store, cid, iid, aid, executor)

    receipt, = await follow_current(executor, tenant, cid, automatic=True)
    allocation, = receipt.allocations
    assert allocation.case_id == cid and allocation.added_alert_ids == [aid] and not allocation.initial_task
    async with service.transaction(tenant) as store:
        for key in (receipt.operation_key, uuid4()):
            result = await case_relations.follow(
                store, cid, iid, FollowIncident(operation_key=key, incident_id=iid),
                AutomaticCaseActor(), executor.allocation_policy, tasks.policy,
                automatic=True, incident_policy=incident)
            assert result == (receipt if key == receipt.operation_key else None)
            assert bool(await store.receipt(cid, key, "case_event_followed")) == (key == receipt.operation_key)
    after = await read.read_investigation_memory(tenant, cid)
    paused, = after.questions
    inflow, = after.inflows
    added, = inflow.added
    assert after.sequence == before.sequence + 1 == inflow.sequence
    assert inflow.operation_key == receipt.operation_key and inflow.incident_id == iid
    assert (added.alert_id, added.material_id, added.revision) == (aid, mid, 1)
    assert paused.question_id == question.question_id and paused.applicability == "needs_review"
    assert paused.current_answer is None and paused.pending_inflow_sequences == [inflow.sequence]
    assert (await read.read_investigation_memory(tenant, cid, sequence=before.sequence)) == before
    assert (await read.read_investigation_memory(tenant, cid, sequence=after.sequence)) == after
    async with read.transaction(tenant, readonly=True) as store:
        assert await store.members(cid) == {original, aid}
        context = await capture(store.db, tenant, cid, Start(
            operation_key=uuid4(), expected_scope_revision=allocation.scope_revision), incident_policy=incident)
        event = context.incidents[str(iid)]
        assert event.linked_from_case and set(event.case_member_ids) == {original, aid}
        assert event.analysis_material is None and not event.diagnosis_usable
        assert "incident_terminal_material_unavailable" in event.limitations
    assert await follow_current(executor, tenant, cid, automatic=True) == []
    assert await read.read_investigation_memory(tenant, cid) == after
    assert await _work(read, tenant, cid) == work

    extra, _ = await _add_member(service, tenant, iid, namespace)
    continuation, = await follow_current(executor, tenant, cid, automatic=True)
    successor = continuation.receiving_case_id
    assert successor != cid and continuation.continuation_root_case_id == cid
    created, = [item for item in continuation.allocations if item.created]
    assert created.case_id == successor and created.previous_case_id == cid
    assert created.added_alert_ids == [extra] and created.initial_task.subject_id == successor
    assert await _work(read, tenant, successor) == [{created.initial_task.task_id}, set(), set()]
    assert not (await read.read_investigation_memory(tenant, successor)).questions
    assert await read.read_investigation_memory(tenant, cid) == after
    assert await follow_current(executor, tenant, successor, automatic=True) == []
