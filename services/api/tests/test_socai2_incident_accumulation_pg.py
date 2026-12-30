"""R4b scheduling against native admission records, with a model double."""
import json
from dataclasses import replace
from datetime import timedelta
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

import pytest
from app.socai2.analysis_dispatch_store import DispatchRepository
from app.socai2.analysis_tasks import AnalysisTaskService
from app.socai2.baseline_store import BaselineStore
from app.socai2.change_stream import receive_changes
from app.socai2.investigation_activity_trigger_store import read_trigger
from sqlalchemy import text
from test_socai2_activity_flow_pg import PG_PROFILE, Flow, isolated_activity_pg
from test_socai2_changes_pg import member_answers
from test_socai2_incident_initial_wait_pg import initial, member

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not PG_PROFILE, reason="isolated activity PG required")]


@pytest.fixture
async def incident(monkeypatch):
    async with isolated_activity_pg(monkeypatch) as args:
        member_answers(monkeypatch)
        f = Flow(*args, "deadline")
        f.incident.policy = replace(f.incident.policy, scan_batch_size=1,
                                    activity=replace(f.incident.policy.activity, max_wait_seconds=60))
        await member(f)
        await f.execute(await initial(f))
        yield f


async def add(f, *, outcome=2, session=False, changed_at=None):
    """Mirror the committed link, decision and first task used by the 08 producer."""
    tid = await member(f, exception=outcome == 1)
    aid = next(reversed(f.members))
    async with f.tasks.transaction(f.tenant) as store:
        others = (await store.db.execute(text("""
            SELECT l.alert_id,l.id,a.latest_material_id,m.ocsf_json->'status_id' AS result
            FROM socai2.incident_alerts l JOIN socai2.alerts a ON a.tenant_id=l.tenant_id AND a.id=l.alert_id
            JOIN socai2.alert_materials m ON m.tenant_id=l.tenant_id AND m.id=a.latest_material_id
            WHERE l.tenant_id=:t AND l.incident_id=:i AND l.alert_id<>:a
        """), {"t": f.tenant, "i": f.iid, "a": aid})).all()
        prior = [{"alert_id": str(row.alert_id), "membership_id": str(row.id), "eligible": True,
                  "latest_material_id": str(row.latest_material_id), "matches": ["session"],
                  "outcome_change": {"incoming": outcome, "member": row.result} if outcome != row.result else None}
                 for row in others] if session else []
        report = {"incoming": {}, "reasons": ["unique_strong_target"],
                  "candidates": [{"incident_id": str(f.iid), "eligible": True, "members": prior}]}
        at = changed_at or await store.now()
        values = {
            "t": f.tenant, "a": aid, "i": f.iid, "m": f.members[aid], "seq": len(others), "tid": tid,
            "at": at, "reversal": any(item["outcome_change"] for item in prior), "fid": uuid4(),
            "report": json.dumps(report),
        }
        await store.db.execute(text("""
            INSERT INTO socai2.artifacts(id,tenant_id,alert_id,kind,schema_version,content_json,
                mime_type,sha256,size_bytes,captured_at,material_state,source_refs,retention)
            VALUES (:fid,:t,:a,'source_snapshot','lyc.v1','{}','application/json',
                encode(sha256('{}'::bytea),'hex'),2,:at,'complete','[]','{}')
        """), values)
        await store.db.execute(text("""
            INSERT INTO socai2.membership_changes VALUES (:t,:i,:seq,:a,'added',:at,:reversal)
        """), values)
        await store.db.execute(text("""
            INSERT INTO socai2.membership_history(tenant_id,alert_id,incident_id,member_version,membership_id,linked_at)
            SELECT :t,:a,:i,:seq,id,linked_at FROM socai2.incident_alerts
            WHERE tenant_id=:t AND incident_id=:i AND alert_id=:a
        """), values)
        await store.db.execute(text("""
            INSERT INTO socai2.membership_decisions
            VALUES (:t,:a,:m,:fid,:i,:seq,'lyc.v1','join',CAST(:report AS jsonb),:at,:at,:tid,NULL)
        """), values)
    return aid, at


async def scan(f, *, submitted=False, now=None):
    # Prior diagnoses may occupy a whole zero-target source page.
    while not (await receive_changes(f.tasks, f.tenant, "incident", limit=1))["received"]:
        async with f.tasks.transaction(f.tenant, readonly=True) as store:
            if not (await store.db.execute(text("""
                SELECT EXISTS (SELECT FROM socai2.change_streams s JOIN socai2.change_offsets o USING(tenant_id)
                    WHERE s.tenant_id=:t AND o.consumer='incident' AND s.position>o.position)
            """), {"t": f.tenant})).scalar_one():
                break
    counts = await f.incident.check_updates(f.tenant, now or await f.repo.now())
    assert counts == {"checked": 1, "submitted": int(submitted)}
    async with f.tasks.transaction(f.tenant, readonly=True) as store:
        return await read_trigger(store, "incident", f.iid, phase="scan")


async def test_late_receipt_fixed_deadline_replay_restart_and_quiet_wakeup(incident):
    f = incident
    start = await f.repo.now() - timedelta(seconds=30)
    await add(f, changed_at=start)
    first = await scan(f)
    deadline = start + timedelta(seconds=60)
    assert first.decision.first_pending_at == start and first.decision.deadline_at == deadline
    updates = await f.tasks.read_updates(f.tenant, "incident", f.iid)
    assert updates["next_check_at"] == deadline
    assert updates["items"][0]["processing_reason"] and updates["items"][0]["deadline_at"] == deadline
    f.tasks = AnalysisTaskService(f.tasks.sessions, f.tasks.policy)
    f.repo = DispatchRepository(f.tasks, f.tenant)
    f.incident.task_service = f.tasks
    await add(f)
    second = await scan(f)
    assert second.decision == first.decision
    assert len(second.pending_members) == 2
    updates = await f.tasks.read_updates(f.tenant, "incident", f.iid)
    assert all(item["deadline_at"] == deadline and item["reason_code"] == "activity_wait" for item in updates["items"])
    assert not (await f.incident.check_updates(f.tenant, deadline - timedelta(microseconds=1)))["checked"]
    due = await scan(f, submitted=True, now=deadline)
    assert due.decision.reason == "activity_due"
    with patch.object(BaselineStore, "now", AsyncMock(return_value=deadline)):
        rid = await f.execute(due.task_id)
    updates = await f.tasks.read_updates(f.tenant, "incident", f.iid, run_id=UUID(str(rid)))
    assert updates["coverage"]["verified"] == 2 and all(item["selected"] for item in updates["items"])
    assert not (await f.incident.check_updates(f.tenant, deadline))["submitted"]


@pytest.mark.parametrize("threshold", [True, False])
async def test_overdue_on_first_scan_or_threshold(incident, threshold):
    f = incident
    if threshold:
        f.incident.policy = replace(f.incident.policy, activity=replace(f.incident.policy.activity, count_threshold=3))
        # Start with the configured policy committed as the processing basis.
        request = await f.tasks.submit(f.tenant, kind="incident_diagnosis", subject_id=f.iid,
                                       source="user", intent="rerun", submitted_by=f.actor.user_id, operation_key=uuid4())
        await f.execute(request["task_id"])
        await add(f)
        assert (await scan(f)).decision.action == "wait"
    await add(f, changed_at=None if threshold else await f.repo.now() - timedelta(seconds=65))
    decision = await scan(f, submitted=True)
    if threshold:
        assert "count_threshold" in decision.reasons
    else:
        assert decision.decision.reason == "activity_due"
    await f.execute(decision.task_id)


async def test_comparable_session_reversals_then_repeat(incident):
    f = incident
    y, _ = await add(f, outcome=1, session=True)
    first = await scan(f, submitted=True)
    assert "new_result" in first.reasons
    await f.execute(first.task_id)
    x, _ = await add(f, session=True)
    second = await scan(f, submitted=True)
    assert "session_outcome_changed" in second.reasons
    f.incident.policy = replace(f.incident.policy, max_alerts_per_diagnosis=2)
    source = (await f.incident.load(await f.repo.task(second.task_id))).value
    assert source["input_selection"]["selected_alert_ids"] == [str(x), str(y)]
    await f.execute(second.task_id)
    await add(f, session=True)
    repeated = await scan(f)
    assert repeated.decision.action == "wait" and repeated.change == "accumulated"
    assert "session_outcome_changed" not in repeated.reasons


@pytest.mark.parametrize("activity", [True, False])
async def test_outside_selection_retains_receipt_without_new_work(monkeypatch, activity):
    async with isolated_activity_pg(monkeypatch) as args:
        f = Flow(*args, "deadline" if activity else "legacy")
        f.incident.policy = replace(f.incident.policy, max_alerts_per_diagnosis=1)
        outside = await member(f)
        aid = next(iter(f.members))
        await member(f)
        other = next(reversed(f.members))
        async with f.tasks.transaction(f.tenant) as store:
            await store.db.execute(text("""
                UPDATE socai2.alerts SET severity=CASE WHEN id=:aid THEN 'low' ELSE 'high' END
                WHERE tenant_id=:t
            """), {"aid": aid, "t": f.tenant})
        tid = await initial(f)
        await f.execute(tid)
        task = await f.repo.task(tid)
        prior = await f.incident.load(task)
        await f.execute(outside)
        after = await f.incident.load(task)
        assert after.digest == prior.digest and after.completed_comparison.state == "same"
        assert after.value["input_selection"]["selected_alert_ids"] == [str(other)]
        assert (await f.incident.check_updates(f.tenant, await f.repo.now())) == {"checked": 1, "submitted": 0}
        entry, = (await f.tasks.read_updates(f.tenant, "incident", f.iid))["items"]
        assert entry["processed"] and entry["pending"] and not entry["verified"] and not entry["work"]
        assert f.calls["incident"] == 1 and f.calls["alert"] == 1 and not f.calls["case"]


@pytest.mark.parametrize("activity", [True, False])
@pytest.mark.parametrize("human", [False, True])
async def test_effective_then_equivalent_then_unavailable(monkeypatch, activity, human):
    from test_socai2_activity_snapshot_pg import _assess, _point

    async with isolated_activity_pg(monkeypatch) as args:
        f = Flow(*args, "deadline" if activity else "legacy")
        await member(f)
        aid, mid = next(iter(f.members.items()))
        await f.execute(await initial(f))
        for issued in (1, 2, 3):
            async with f.tasks.transaction(f.tenant) as store:
                if issued == 3:
                    await _point(store, aid, **{"latest_feedback_id" if human else "latest_triage_id": None})
                else:
                    await _assess(store, aid, mid, await store.now(), human=human)
            counts = await f.incident.check_updates(f.tenant, await f.repo.now())
            assert counts == {"checked": 1, "submitted": int(issued == 1)}
            updates = await f.tasks.read_updates(f.tenant, "incident", f.iid)
            entry = updates["items"][0]
            assert entry["received"] and entry["processed"]
            if issued == 1:
                assert entry["analysis_task_id"] and not entry["verified"]
                await f.execute(entry["analysis_task_id"])
            else:
                assert entry["pending"] and not entry["analysis_task_id"] and not entry["verified"]
        assert f.calls["incident"] == 2 and not f.calls["case"]


@pytest.mark.parametrize("intent", ["check", "rerun"])
async def test_manual_commands_remain_independent_during_accumulation(incident, intent):
    f = incident
    await add(f)
    assert (await scan(f)).decision.action == "wait"
    request = {
        "kind": "incident_diagnosis", "subject_id": f.iid, "source": "user", "intent": intent,
        "submitted_by": f.actor.user_id, "operation_key": uuid4(),
    }
    tid = (await f.tasks.submit(f.tenant, **request))["task_id"]
    assert (await f.tasks.submit(f.tenant, **request))["task_id"] == tid
    await f.execute(tid)
    if intent == "rerun":
        request["operation_key"] = uuid4()
        next_id = (await f.tasks.submit(f.tenant, **request))["task_id"]
        assert next_id != tid
        await f.execute(next_id)
    assert (await f.incident.check_updates(f.tenant, await f.repo.now()))["submitted"] == 0
