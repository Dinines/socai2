"""R4c. Native Case writes, independent reads, and an isolated PostgreSQL profile."""
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from app.models import socai2 as m
from app.socai2.baseline_context import capture
from app.socai2.baseline_contracts import Start
from app.socai2.baseline_evidence_tools import catalog
from app.socai2.baseline_store import StoreError
from app.socai2.case_contracts import CaseCreate, MoveMembers
from app.socai2.case_execution_input import prepare
from app.socai2.case_update_scanner import follow_current
from app.socai2.human_task_contracts import TaskCreate, TaskEdit
from app.socai2.human_task_service import HumanTaskService
from app.socai2.investigation_memory_contracts import OpenHumanQuestion
from sqlalchemy import insert, update
from test_socai2_activity_flow_pg import PG_PROFILE, Flow, isolated_activity_pg
from test_socai2_activity_follow_material_pg import _revise
from test_socai2_baseline_basis_pg import start_flow
from test_socai2_incident_initial_wait_pg import member

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not PG_PROFILE, reason="isolated PG profile required")]


async def create(f, **selection):
    return await f.service.create_case(f.tenant, CaseCreate(
        operation_key=uuid4(), title=uuid4().hex, **selection), actor=f.actor)


async def test_follow_is_not_collection_authorization(monkeypatch):
    async with isolated_activity_pg(monkeypatch) as args:
        f = Flow(*args, "legacy")
        await member(f)
        first = next(iter(f.members))
        cid = (await create(f, incident_ids=[f.iid])).primary_case_id
        single = (await create(f, alert_ids=[first])).primary_case_id
        await member(f)
        second, = set(f.members) - {first}
        async with f.service.transaction(f.tenant) as store:
            for aid, host in ((first, "host-a"), (second, "host-b"), (second, "host-a")):
                await store.db.execute(insert(m.AlertObjects).values(
                    id=uuid4(), tenant_id=f.tenant, alert_id=aid, material_id=f.members[aid],
                    object_type="host", object_role="entity", object_key="host:" + host,
                    namespace="fixture", raw_value=host, normalized_value=host, source_path="/device", attributes={}))
            await store.db.execute(update(m.Alerts).where(
                m.Alerts.tenant_id == f.tenant, m.Alerts.id == second).values(
                    event_time=f.event_time + timedelta(days=1)))

        async def frozen():
            async with f.read.transaction(f.tenant, readonly=True) as store:
                version = (await store.case(cid, lock=False))["scope_revision"]
                context = await capture(store.db, f.tenant, cid, Start(operation_key=uuid4(), expected_scope_revision=version))
                return prepare(context, f.case.policy, SimpleNamespace(max_rows_per_query=1))

        before = catalog(await frozen(), f.tenant)
        assert before["bindings"]
        receipt, = await follow_current(f.case, f.tenant, cid, automatic=True)
        assert receipt.allocations[0].added_alert_ids == [second]
        assert not await follow_current(f.case, f.tenant, single, automatic=True)
        assert not await follow_current(f.case, f.tenant, cid, automatic=True)
        current = await frozen()
        assert set(current.scope.alert_ids) == {first, second}
        assert current.query_preparation["query_scope_pending_alert_ids"] == [str(second)]
        after = catalog(current, f.tenant)
        assert after["bindings"] == before["bindings"]
        assert {"alert_id": str(second), "reason": "query_scope_confirmation_required"} in after["omissions"]
        async with f.read.transaction(f.tenant, readonly=True) as store:
            assert await store.members(single) == {first}
        assert not f.calls


async def test_move_feedback_and_prior_question(monkeypatch):
    async with isolated_activity_pg(monkeypatch) as args:
        f = Flow(*args, "exception")
        f.clock = await f.repo.now()
        await f.baseline()
        old = next(iter(f.members))
        await member(f)
        other, = set(f.members) - {old}
        target = (await create(f, alert_ids=[other])).primary_case_id
        original, = f.original.questions
        humans = HumanTaskService(f.tasks.sessions)
        command = TaskCreate(operation_key=uuid4(), title=uuid4().hex, assignee_id=f.actor.user_id,
            origin_question_id=original.question_id, expected_question_version=original.version,
            expected_scope_revision=1, state="completed", result_text=uuid4().hex, result_scope=original.origin.scope)
        task = (await humans.write(f.tenant, f.cid, command, actor=f.actor)).task
        move = MoveMembers(operation_key=uuid4(), target_case_id=target, expected_source_scope_revision=1,
                           expected_target_scope_revision=1, alert_ids=[old])
        out = await f.service.move_members(f.tenant, f.cid, move, actor=f.actor)
        assert await f.service.move_members(f.tenant, f.cid, move, actor=f.actor) == out
        state = await f.read.read_investigation_memory(f.tenant, f.cid)
        q, = state.questions
        assert q.version == original.version + 1 and q.current_answer is None and q.applicability == "needs_review"
        change, = state.inflows
        assert change.removed_alert_ids == [old] and not change.added
        ref, = change.feedback
        assert (ref.task_id, ref.task_revision_id) == (task.id, task.current_revision_id)
        assert (ref.question_id, ref.origin_question_version) == (q.question_id, original.version)
        assert await f.read.read_investigation_memory(f.tenant, f.cid, sequence=f.original.sequence) == f.original
        assert not (await f.read.read_investigation_memory(f.tenant, target)).questions
        assert (await humans.list(f.tenant, target))["total"] == 0
        updates = await f.tasks.read_updates(f.tenant, "case", f.cid)
        removed = updates["items"][0]
        assert removed["after_ref"]["memory_sequence"] == change.sequence
        assert removed["after_ref"]["feedback_count"] == 1
        added = (await f.tasks.read_updates(f.tenant, "case", target))["items"][0]
        assert added["upstream_change_id"] == removed["change_id"]
        with pytest.raises(StoreError, match="memory_recheck_scope"):
            await f.service.write_investigation_memory(f.tenant, f.cid, OpenHumanQuestion(operation_key=uuid4(),
                run_id=f.initial_run, context_artifact_id=q.origin.context_artifact_id,
                question_key=q.question_key, proposition=uuid4().hex), actor=f.actor)
        cancelled = await humans.write(f.tenant, f.cid, TaskEdit(operation_key=uuid4(), title=command.title,
            assignee_id=f.actor.user_id, expected_scope_revision=out.source.scope_revision,
            expected_row_version=task.row_version, state="cancelled"), actor=f.actor, task_id=task.id)
        row = (await f.tasks.read_updates(f.tenant, "case", f.cid))["items"][0]
        assert row["after_ref"]["review_state"] == "withdrawn"
        assert row["after_ref"]["origin_question_id"] == str(q.question_id)
        assert row["before_ref"]["task_revision_id"] == str(task.current_revision_id)
        assert row["task_revision_id"] == str(cancelled.task.current_revision_id)


async def test_frozen_reference_users_include_old_receiver_and_closed_single(monkeypatch):
    async with isolated_activity_pg(monkeypatch) as args:
        f, aid, tid = await start_flow(args, single=False)
        await f.execute(tid)
        selected = await create(f, alert_ids=[aid])
        await f.execute(selected.allocations[0].initial_task.task_id)
        new = await create(f, incident_ids=[f.iid])
        await f.execute(new.allocations[0].initial_task.task_id)
        untouched = (await create(f, alert_ids=[aid])).primary_case_id
        closed = selected.primary_case_id
        async with f.service.transaction(f.tenant) as store:
            await store.db.execute(update(m.Cases).where(m.Cases.tenant_id == f.tenant, m.Cases.id == closed)
                                   .values(handling_status="resolved", resolved_at=await store.now()))
            await store.db.execute(update(m.Incidents).where(m.Incidents.tenant_id == f.tenant, m.Incidents.id == f.iid)
                                   .values(latest_diagnosis_id=None))
        await _revise(f.service, f.tenant, aid)
        for cid in (f.cid, closed, new.primary_case_id, untouched):
            page = await f.tasks.read_updates(f.tenant, "case", cid)
            notices = [i for i in page["items"] if i["change_kind"] in {
                "incident_diagnosis_withdrawn", "alert_material_changed"}]
            if cid == untouched:
                assert not notices
                continue
            assert len(notices) == 2
            for row in notices:
                assert set(row["target_case_ids"]) == {f.cid, closed, new.primary_case_id}
                assert row["pending"] is (cid != closed) and not row["verified"]
        async with f.read.transaction(f.tenant, readonly=True) as store:
            assert (await store.case(closed, lock=False))["handling_status"] == "resolved"
            assert await store.members(closed) == {aid}
