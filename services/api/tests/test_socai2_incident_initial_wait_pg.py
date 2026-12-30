"""First-batch admission and actual dispatch on the opt-in isolated activity database."""
from dataclasses import replace
from datetime import timedelta
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from app.socai2.analysis_dispatch_store import DispatchRepository
from app.socai2.analysis_tasks import AnalysisTaskService
from investigation_http.adapters.analysis_tasks import task_view
from investigation_http.analysis_task_contracts import AnalysisTaskDetail
from sqlalchemy import text
from test_socai2_activity_flow_pg import PG_PROFILE, Flow, isolated_activity_pg

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not PG_PROFILE, reason="isolated activity PG required")]


@pytest.fixture
async def flow(monkeypatch):
    async with isolated_activity_pg(monkeypatch) as args:
        f = Flow(*args, "deadline")
        f.tasks.policy = replace(f.tasks.policy, incident_initial_wait_seconds=45,
                                 incident_initial_urgent_severities=("critical",))
        yield f


async def member(f, *, exception=False):
    with patch.object(f, "execute", new_callable=AsyncMock) as run:
        await f.add(f.ports[0], exception=exception)
    return run.await_args.args[0]


async def initial(f, *, operation_key=None, source="ingress"):
    receipt = await f.tasks.submit(f.tenant, kind="incident_diagnosis", subject_id=f.iid, intent="initial",
                                   source=source, operation_key=operation_key or uuid4(),
                                   submitted_by=f.actor.user_id if source == "user" else None)
    return receipt["task_id"]


async def detail(f, tid):
    row = await f.tasks.read_task(f.tenant, "incident", f.iid, tid)
    AnalysisTaskDetail.model_validate(task_view(row))
    return row


@pytest.mark.parametrize("source", ["user", "ingress"])
async def test_fixed_first_batch_and_replay(flow, source):
    f = flow
    first = await member(f)
    aid, mid = next(iter(f.members.items()))
    key = uuid4()
    tid = await initial(f, operation_key=key, source=source)
    saved = await detail(f, tid)
    wait = saved["initial_wait"]
    assert wait["reason_code"] == "awaiting_triage"
    assert wait["first_batch"] == [{"alert_id": str(aid), "material_id": str(mid), "triage_task_id": str(first)}]
    assert wait["ready_at"] == wait["deadline_at"] == saved["submitted_at"] + timedelta(seconds=45)
    await member(f)
    changed = replace(f.tasks.policy, incident_initial_wait_seconds=0)
    f.tasks = AnalysisTaskService(f.tasks.sessions, changed)
    f.repo = DispatchRepository(f.tasks, f.tenant)
    assert await initial(f, operation_key=key, source=source) == tid
    assert await initial(f, source=source) == tid
    assert (await detail(f, tid))["initial_wait"] == wait


async def test_disabled_and_existing_triage(flow):
    f = flow
    await member(f)
    f.tasks.policy = replace(f.tasks.policy, incident_initial_wait_seconds=0)
    tid = await initial(f)
    row = await detail(f, tid)
    assert row["initial_wait"]["reason_code"] == "disabled"
    assert row["initial_wait"]["ready_at"] == row["submitted_at"]
    assert await f.repo.eligibility(tid) == "ready"


async def test_real_replenishment_claim_and_freeze(flow, tmp_path, monkeypatch):
    from collections import defaultdict, deque

    from app.socai2.analysis_dispatch_config import KINDS, DispatchPolicy
    from app.socai2.analysis_dispatch_redis import AnalysisQueues
    from app.socai2.analysis_dispatcher import AnalysisDispatcher
    from test_socai2_activity_flow_pg import Gateway
    from test_socai2_changes_pg import member_answers

    f = flow
    member_answers(monkeypatch)
    first = await member(f)
    tid = await initial(f)
    task = await f.repo.task(tid)
    later = await member(f)
    await f.repo.enqueued(first)
    assert [t["id"] for t in await f.repo.pending_tasks(1)] == [later]
    assert await f.repo.eligibility(tid) == "wait"
    assert await f.repo.prepare(task, started_at=await f.repo.now()) is None
    assert await f.repo.begin(task, load_failed=True) is None
    async with f.tasks.transaction(f.tenant) as store:
        assert await store.start_attempt(tid) is None

    lists = defaultdict(deque)
    redis = AsyncMock()
    redis.rpush.side_effect = lambda k, v: lists[k].append(v)
    redis.llen.side_effect = lambda k: len(lists[k])
    redis.lpop.side_effect = lambda k: lists[k].popleft()
    redis.hget.return_value = None
    policy = DispatchPolicy("lyc", 1, 1, 60, 1, KINDS, str(tmp_path), str(tmp_path / "lock"))
    queues = AnalysisQueues(redis, policy.namespace, f.tenant)
    dispatcher = AnalysisDispatcher(f.repo, queues, policy, {"incident_diagnosis": f.incident})
    await dispatcher.start()
    await queues.push(task)  # stale queue hint, independently of PG pagination
    await dispatcher.tick()
    assert not dispatcher.active
    redis.hset.assert_not_awaited()
    waiting = await detail(f, tid)
    assert waiting["attempts"] == [] and waiting["retry_count"] == 0 and waiting["status"] == "accepted"
    await f.execute(first)
    assert (await f.repo.task(later))["state"] == "accepted"
    with patch.object(f.incident, "gateway_factory", lambda: Gateway(f, task)):
        await dispatcher.tick()
        assert set(dispatcher.active) == {tid}
        await dispatcher.active[tid][1]
        await dispatcher.tick()
    done = await detail(f, tid)
    assert done["initial_wait"]["reason_code"] == "triage_ready"
    assert done["initial_wait"]["ready_at"] < done["initial_wait"]["deadline_at"]
    assert done["status"] == "completed" and len(done["attempts"]) == 1 and done["results"]
    assert (await f.incident.check_updates(f.tenant, await f.repo.now()))["submitted"] == 0
    assert not dispatcher.active and not f.calls["case"]


async def test_first_batch_all_terminal_and_retry_never_rearms(flow):
    f = flow
    a, b = await member(f), await member(f)
    tid = await initial(f)
    for index, alert in enumerate((a, b)):
        assert await f.repo.eligibility(tid) == "wait"
        async with f.tasks.transaction(f.tenant) as store:
            attempt = await store.start_attempt(alert)
            await store.finish_attempt(attempt["id"], outcome="failed", error_code="invalid_input")
    task = await f.repo.task(tid)
    assert await f.repo.eligibility(tid) == "ready"
    released = (await detail(f, tid))["initial_wait"]
    assert released["reason_code"] == "triage_terminal"
    source = (await f.incident.load(task)).value
    assert all(not v["usable"] for v in source["triage_validation"].values())
    assert all(m["material"] and m["triage"] is None for m in source["members"])
    async with f.tasks.transaction(f.tenant) as store:
        attempt = await store.start_attempt(tid)
        await store.finish_attempt(attempt["id"], outcome="failed", error_code="unavailable", retryable=True)
    assert await f.repo.eligibility(tid) == "wait"
    row = await detail(f, tid)
    assert row["initial_wait"] == released and row["next_retry_at"] and row["retry_count"] == 0


@pytest.mark.parametrize("mode", ["deadline", "urgent", "expired", "closed", "empty"])
async def test_first_batch_boundary_and_retirement(flow, mode):
    from app.socai2.baseline_store import BaselineStore

    f = flow
    await member(f)
    tid = await initial(f)
    wait = (await detail(f, tid))["initial_wait"]
    if mode == "deadline":
        with patch.object(BaselineStore, "now", AsyncMock(return_value=wait["deadline_at"] - timedelta(microseconds=1))):
            assert await f.repo.eligibility(tid) == "wait"
        with patch.object(BaselineStore, "now", AsyncMock(return_value=wait["deadline_at"])):
            assert tid in {t["id"] for t in await f.repo.pending_tasks(10)}
            assert await f.repo.eligibility(tid) == "ready"
    else:
        statements = {
            "urgent": "UPDATE socai2.alerts SET severity='critical' WHERE tenant_id=:t",
            "expired": "UPDATE socai2.incidents SET created_at=created_at-interval '10 days' WHERE tenant_id=:t",
            "closed": "UPDATE socai2.incidents SET handling_status='resolved' WHERE tenant_id=:t",
            "empty": "DELETE FROM socai2.incident_alerts WHERE tenant_id=:t",
        }
        async with f.tasks.transaction(f.tenant) as store:
            await store.db.execute(text(statements[mode]), {"t": f.tenant})
        assert tid in {t["id"] for t in await f.repo.pending_tasks(10)}
        assert await f.repo.eligibility(tid) == ("ready" if mode == "urgent" else "discard")
    row = await detail(f, tid)
    assert not row["attempts"] and row["initial_wait"]["deadline_at"] == wait["deadline_at"]
    if mode in {"urgent", "deadline"}:
        assert row["initial_wait"]["reason_code"] == mode
    else:
        assert row["status"] == "skipped"
