"""Change journal and two existing scanners on isolated PostgreSQL. No live model calls."""
import asyncio
import json
import os
from datetime import timedelta
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

import pytest
import test_socai2_membership_reviews_pg as reviews_pg
from app.socai2.analysis_dispatch_store import DispatchRepository
from app.socai2.analysis_dispatch_types import Material
from app.socai2.analysis_incident_executor import (
    IncidentTaskExecutor,
    IncidentTaskPolicy,
)
from app.socai2.baseline_store import StoreError, digest
from app.socai2.change_stream import receive_changes
from app.socai2.subject_management import SubjectManagementService
from app.socai2.subject_management_contracts import FeedbackFields, SelectedAlert
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from investigation_http.adapters.analysis_tasks import AnalysisTaskBackend
from investigation_http.adapters.identity import BusinessContext
from investigation_http.dependencies import analysis_task_service
from investigation_http.external_routes.updates import router
from sqlalchemy import text
from test_socai2_activity_flow_pg import PG_PROFILE, Flow, Gateway, isolated_activity_pg

flow = reviews_pg.flow

pytestmark = pytest.mark.asyncio
reviews = pytest.mark.skipif(not os.getenv("SOCAI2_MEMBERSHIP_REVIEWS_PG"), reason="isolated review PG required")
execution = pytest.mark.skipif(not PG_PROFILE, reason="isolated activity PG required")


async def feedback(f, aid, key):
    return await SubjectManagementService(f.tasks.sessions).apply(
        f.tenant, "alerts", [SelectedAlert(id=aid, expected_row_version=1)],
        FeedbackFields(disposition="needs_review", reason="核实观察"), key, f.actor, feedback=True)


def client(f):
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.state.business_context = BusinessContext(f.tenant, f.actor.user_id, f.actor.name)
    app.dependency_overrides[analysis_task_service] = lambda: AnalysisTaskBackend(f.tasks.sessions, policy=f.tasks.policy)
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@reviews
async def test_review_receivers_checkpoint_replay_http(flow):
    f = flow
    old_case = await f.create(alert_ids=[f.moving])
    new_case = await f.create(incident_ids=[f.target])
    _, request = await f.plan()
    decision = await f.review(request)
    assert await f.review(request) == decision
    first = await f.tasks.read_updates(f.tenant, "incident", f.old)
    assert first["coverage"]["received"] == 0
    removed, = first["items"]
    assert removed["target_case_ids"] == [old_case]
    target = await f.tasks.read_updates(f.tenant, "incident", f.target)
    added, = target["items"]
    assert added["upstream_change_id"] == removed["change_id"]
    assert list(map(str, added["receiving_case_ids"])) == [str(new_case)]
    async with client(f) as api:
        prefix = "/api/v1/socai2"
        url = f"{prefix}/cases/{new_case}/update-status"
        case = (await api.get(url, params={"limit": 1})).json()
        assert case["current_assessment"] is None and case["verification"] is None
        assert case["items"][0]["upstream_change_id"] == str(added["change_id"])
        assert case["items"][0]["analysis_task_id"] and not case["items"][0]["verified"]
        cursor = case["next_cursor"]
        assert cursor
        page = (await api.get(url, params={"cursor": cursor})).json()
        assert page["observed_at"] == case["observed_at"]
        assert page["items"][0]["change_sequence"] < case["items"][0]["change_sequence"]
        assert (await api.get(f"{prefix}/cases/{old_case}/update-status", params={"cursor": cursor})).status_code == 422
        assert (await api.get(url, params={"cursor": cursor, "run_id": uuid4()})).status_code == 422
        assert (await api.get(url, params={"limit": 0})).status_code == 422
        assert (await api.get(f"{prefix}/incidents/{uuid4()}/updates")).status_code == 404
        response = await api.get(f"{prefix}/incidents/{f.target}/updates", params={"change_id": added["change_id"]})
        assert response.status_code == 200 and response.json()["coverage"]["received"] == 0
    assert (await receive_changes(f.tasks, f.tenant, "incident", limit=1)) == {"position": 1, "received": 0}
    # Recreate the service with the same DB, and consume through the zero-target pages.
    tasks = type(f.tasks)(f.tasks.sessions, f.tasks.policy)
    for expected in range(2, 6):
        assert (await receive_changes(tasks, f.tenant, "incident", limit=1))["position"] == expected
    assert (await tasks.read_updates(f.tenant, "incident", f.target))["coverage"]["received"] == 1
    assert (await tasks.read_updates(f.tenant, "case", new_case))["coverage"]["received"] == 0
    async with tasks.transaction(f.tenant) as store:
        await store.db.execute(text("UPDATE socai2.change_offsets SET position=0 WHERE tenant_id=:t AND consumer='incident'"),
                               {"t": f.tenant})
    assert await receive_changes(tasks, f.tenant, "incident", limit=20) == {"position": 5, "received": 0}
    assert (await tasks.read_updates(f.tenant, "incident", f.target))["items"][0]["processed_at"] is None


@reviews
async def test_delivery_failure_rotation_and_distinct_repeated_content(flow):
    f = flow
    for iid in (f.old, f.target):
        async with f.tasks.transaction(f.tenant) as store:
            await store.register("incident", iid, await store.now())
    key = uuid4()
    await feedback(f, f.moving, key)
    await feedback(f, f.moving, key)
    await feedback(f, f.other, uuid4())
    worker = IncidentTaskExecutor(None, f.tasks, IncidentTaskPolicy(1, 1))
    material = Material(digest({}), {})
    failed = True

    async def load(_store, sid):
        if sid == f.old and failed:
            raise StoreError("check_unavailable")
        return material

    worker.load_in_store = load
    repo = DispatchRepository(f.tasks, f.tenant)
    now = await repo.now()
    assert await worker.check_updates(f.tenant, now) == {"checked": 1, "submitted": 0}
    assert await worker.check_updates(f.tenant, now) == {"checked": 1, "submitted": 1}
    unhealthy, = (await f.tasks.read_updates(f.tenant, "incident", f.old))["items"]
    assert unhealthy["received"] and unhealthy["pending"] and not unhealthy["processed"]
    assert unhealthy["processing_reason"] == "check_unavailable"
    assert unhealthy["operation_key"] == str(key)
    failed = False
    later = now + timedelta(seconds=f.tasks.policy.incident_check_interval_seconds)
    assert (await worker.check_updates(f.tenant, later))["submitted"] == 1
    await feedback(f, f.moving, uuid4())
    assert (await worker.check_updates(f.tenant, later))["submitted"] == 0
    history = (await f.tasks.read_updates(f.tenant, "incident", f.old))["items"]
    assert len(history) == 2 and len({i["analysis_task_id"] for i in history}) == 1
    assert all(i["processed"] and i["pending"] and i["selected"] is None for i in history)
    with pytest.raises(StoreError, match="subject_not_found"):
        await f.tasks.read_updates(uuid4(), "incident", f.old)


@reviews
async def test_rollback_and_late_commit_keep_a_contiguous_position(flow):
    f = flow
    # Force the deferred writer before commit to exercise the slow-lock case.
    async def write(store):
        await store.db.execute(text("""
            INSERT INTO socai2.membership_changes VALUES (:t,:i,1,:a,'added',clock_timestamp(),false)
        """), {"t": f.tenant, "i": f.old, "a": f.moving})
        await store.db.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))

    with pytest.raises(RuntimeError):
        async with f.tasks.transaction(f.tenant) as store:
            await write(store)
            raise RuntimeError
    async with f.tasks.transaction(f.tenant) as store:
        await write(store)
        slow = asyncio.create_task(feedback(f, f.other, uuid4()))
        assert await receive_changes(f.tasks, f.tenant, "incident", limit=2) == {"position": 0, "received": 0}
    await slow
    assert await receive_changes(f.tasks, f.tenant, "incident", limit=2) == {"position": 2, "received": 2}


def member_answers(monkeypatch):
    """Exercise positive member proof with the same per-member evidence aliases."""
    complete = Gateway.complete

    async def reviewed(self, wire, timeout):
        value = await complete(self, wire, timeout)
        message = value["choices"][0]["message"]
        body = json.loads(message["content"])
        for member in body.get("analysis", body).get("members", []):
            member["state"] = "summarized" if "alert_ref" in member else "analyzed"
        message["content"] = json.dumps(body)
        return value

    monkeypatch.setattr(Gateway, "complete", reviewed)


@execution
async def test_real_freeze_case_coverage_and_reference_invalidation(monkeypatch):
    async with isolated_activity_pg(monkeypatch) as args:
        member_answers(monkeypatch)
        f = Flow(*args, "legacy")
        await f.baseline()
        assert (await f.incident.check_updates(f.tenant, await f.repo.now()))["submitted"] == 0
        assert (await f.case.check_updates(f.tenant, await f.repo.now()))["submitted"] == 0
        incident = await f.tasks.read_updates(f.tenant, "incident", f.iid, run_id=UUID(str(f.first_incident)))
        item, = incident["items"]
        assert item["change_kind"] == "alert_triage" and item["processed"] and item["selected"]
        assert item["verified"] and item["work"][0]["proof"]["diagnosis_id"]
        async with client(f) as api:
            url = f"/api/v1/socai2/cases/{f.cid}/update-status"
            before = (await api.get(url)).json()
            member = next(row for row in before["items"] if row["change_kind"] == "case_member_added")
            assert member["verified"] and member["work"][0]["proof"]["result_id"]
            assert before["input_freshness"]["state"] == "current" and before["verification"] == "verified"
            empty = (await api.get(url, params={"run_id": uuid4()})).json()
            assert empty["items"] == [] and empty["coverage"]["verified"] is None
            assert empty["verification"] == before["verification"]
            await feedback(f, next(iter(f.members)), uuid4())
            assert (await f.case.check_updates(f.tenant, await f.repo.now()))["submitted"] == 0
            after = (await api.get(url)).json()
            assert after["input_freshness"]["state"] == "stale" and after["verification"] == "pending"
            narrow = (await api.get(url, params={"change_id": member["change_id"]})).json()
            assert narrow["coverage"]["pending"] == 0 and narrow["verification"] == after["verification"]
            assert after["items"][0]["impact"] == "reference_changed" and after["items"][0]["pending"]


@execution
async def test_interrupted_after_result_recovers_coverage_without_requeue(monkeypatch):
    async with isolated_activity_pg(monkeypatch) as args:
        member_answers(monkeypatch)
        f = Flow(*args, "legacy")
        await f.add(f.ports[0])
        task = await f.tasks.submit(f.tenant, kind="incident_diagnosis", subject_id=f.iid,
                                    intent="initial", source="ingress", operation_key=uuid4())
        with patch.object(f.repo, "finish", AsyncMock()):
            await f.dispatch(task["task_id"])
        assert await f.repo.interrupt_remaining() == 1
        item, = (await f.tasks.read_updates(f.tenant, "incident", f.iid))["items"]
        assert item["verified"] and item["work"][0]["execution_state"] == "completed"
        assert item["work"][0]["attempt_outcome"] == "unknown"
        assert (await f.incident.check_updates(f.tenant, await f.repo.now()))["submitted"] == 0


@reviews
async def test_case_move_and_human_assignment_feedback(flow):
    from app.socai2.case_contracts import MoveMembers
    from app.socai2.human_task_contracts import TaskCreate, TaskEdit
    from app.socai2.human_task_service import HumanTaskService

    f = flow
    origin = await f.create(alert_ids=[f.moving])
    target = await f.create(alert_ids=[f.other])
    move = MoveMembers(operation_key=uuid4(), target_case_id=target,
                       expected_source_scope_revision=1, expected_target_scope_revision=1,
                       alert_ids=[f.moving])
    receipt = await f.cases.move_members(f.tenant, origin, move, actor=f.actor)
    assert await f.cases.move_members(f.tenant, origin, move, actor=f.actor) == receipt
    for cid, kind in ((origin, "case_member_removed"), (target, "case_member_added")):
        page = await f.tasks.read_updates(f.tenant, "case", cid)
        current = page["items"][0]
        assert current["change_kind"] == kind and current["operation_key"] == str(move.operation_key)
        assert current["source_version"] == page["scope_revision"] and current["pending"]
    tasks = HumanTaskService(f.tasks.sessions)
    request = TaskCreate(operation_key=uuid4(), title="核查", state="completed", result_text="保留复核",
        expected_scope_revision=2, result_scope={"kind": "selected_alerts", "alert_ids": [f.moving],
            "object_keys": [], "window_start": None, "window_end": None, "limitations": []})
    result = await tasks.write(f.tenant, target, request, actor=f.actor)
    rename = TaskEdit(operation_key=uuid4(), title="核查进度", state=request.state,
        result_text=request.result_text, result_scope=request.result_scope,
        expected_scope_revision=2, expected_row_version=result.task.row_version)
    await tasks.write(f.tenant, target, rename, task_id=result.task.id, actor=f.actor)
    page = await f.tasks.read_updates(f.tenant, "case", target)
    feedback_item, = (i for i in page["items"] if i["change_kind"] == "task_feedback")
    assert feedback_item["human_task_id"] == str(result.task.id)
    assert feedback_item["operation_key"] == str(request.operation_key)
    assert feedback_item["task_revision_id"] == str(result.task.current_revision_id)
    assert feedback_item["pending"] and feedback_item["analysis_task_id"] is None


@execution
async def test_completed_without_member_proof_and_change_after_freeze(monkeypatch):
    async with isolated_activity_pg(monkeypatch) as args:
        f = Flow(*args, "legacy")
        await f.add(f.ports[0])
        task = await f.tasks.submit(f.tenant, kind="incident_diagnosis", subject_id=f.iid,
                                    intent="initial", source="ingress", operation_key=uuid4())
        finish = f.repo.finish

        async def late(receipt):
            await feedback(f, next(iter(f.members)), uuid4())
            return await finish(receipt)

        with patch.object(f.repo, "finish", late):
            run = await f.execute(task["task_id"])
        old = await f.tasks.read_updates(f.tenant, "incident", f.iid, run_id=UUID(str(run)))
        item, = old["items"]
        assert item["selected"] and not item["verified"] and item["pending"]
        assert item["work"][0]["reason_code"] == "coverage_missing"
        after = await f.tasks.read_updates(f.tenant, "incident", f.iid)
        addition = after["items"][0]
        assert addition["change_sequence"] > item["work"][0]["frozen_sequence"]
        assert addition["work"] == [] and addition["pending"]


@execution
async def test_unknown_receipt_blocks_automatic_check_and_preserves_later_change(monkeypatch):
    from app.socai2.analysis_dispatcher import AttemptContext
    from app.socai2.stage_results import INCIDENT_EXECUTOR_VERSION

    async with isolated_activity_pg(monkeypatch) as args:
        f = Flow(*args, "legacy")
        await f.add(f.ports[0])
        submitted = await f.tasks.submit(f.tenant, kind="incident_diagnosis", subject_id=f.iid,
                                         intent="initial", source="ingress", operation_key=uuid4())
        task = await f.repo.task(submitted["task_id"])
        attempt = await f.repo.prepare(task, started_at=await f.repo.now())
        material = await f.incident.load(task)
        live = await f.repo.begin(task, material, attempt_id=attempt["id"])
        context = AttemptContext(f.repo, task, live)
        saved = await f.incident.service.begin(
            f.tenant, task["kind"], f.iid, context.operation_key, producer=INCIDENT_EXECUTOR_VERSION,
            limits=None, dispatch_context=context, frozen_source=material.value, freeze_input=f.incident.freeze_input)
        assert await f.repo.interrupt_remaining() == 1
        await feedback(f, next(iter(f.members)), uuid4())
        now = await f.repo.now()
        assert (await f.incident.check_updates(f.tenant, now))["submitted"] == 0
        page = await f.tasks.read_updates(f.tenant, "incident", f.iid)
        assert all(i["pending"] and i["next_action"] == "reconcile_execution" for i in page["items"])
        assert page["items"][0]["work"] == []
        assert page["items"][1]["work"][0]["run_state"] == "unknown"
        async with f.tasks.transaction(f.tenant) as store:
            await store.db.execute(text("""
                UPDATE socai2.runs SET state='failed',ended_at=clock_timestamp(),row_version=row_version+1
                WHERE tenant_id=:t AND id=:r AND state='unknown'
            """), {"t": f.tenant, "r": saved["run_id"]})
        later = now + timedelta(seconds=f.tasks.policy.incident_check_interval_seconds)
        assert (await f.incident.check_updates(f.tenant, later))["submitted"] == 1
        page = await f.tasks.read_updates(f.tenant, "incident", f.iid)
        assert page["items"][1]["work"][-1]["execution_state"] == "failed"
        assert all(i["pending"] and i["processed"] for i in page["items"])


@reviews
async def test_locked_subject_rotates_without_waiting_for_the_business_writer(flow):
    f = flow
    async with f.tasks.transaction(f.tenant) as store:
        for iid in (f.old, f.target):
            await store.register("incident", iid, await store.now())
    await feedback(f, f.moving, uuid4())
    await feedback(f, f.other, uuid4())
    worker = IncidentTaskExecutor(None, f.tasks, IncidentTaskPolicy(1, 2))
    worker.load_in_store = AsyncMock(return_value=Material(digest({}), {}))
    async with f.tasks.transaction(f.tenant) as writer:
        await writer.subject("incident", f.old, lock=True)
        count = await asyncio.wait_for(worker.check_updates(f.tenant, await writer.now()), timeout=5)
        assert count["submitted"] == 1
    first, = (await f.tasks.read_updates(f.tenant, "incident", f.old))["items"]
    assert first["processing_reason"] == "subject_busy" and first["pending"] and first["retry_at"]
    assert (await worker.check_updates(f.tenant, first["retry_at"]))["submitted"] == 1
