"""R4b 10. Interleave commits at the model boundary, using the native dispatcher and PG."""
from dataclasses import replace
from datetime import timedelta
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

import pytest
from app.socai2.baseline_store import BaselineStore
from app.socai2.case_contracts import CaseCreate
from app.socai2.subject_management import SubjectManagementService
from app.socai2.subject_management_contracts import (
    AlertManagementFields,
    IncidentManagementFields,
    SelectedAlert,
    SelectedSubject,
)
from sqlalchemy import text
from test_socai2_activity_flow_pg import PG_PROFILE, Flow, Gateway, isolated_activity_pg
from test_socai2_changes_pg import feedback, member_answers
from test_socai2_incident_accumulation_pg import add, scan
from test_socai2_incident_initial_wait_pg import initial, member

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not PG_PROFILE, reason="isolated activity PG required")]


@pytest.fixture
async def flow(monkeypatch):
    async with isolated_activity_pg(monkeypatch) as args:
        member_answers(monkeypatch)
        f = Flow(*args, "deadline")
        f.incident.policy = replace(f.incident.policy, activity=replace(
            f.incident.policy.activity, max_wait_seconds=60, count_threshold=20))
        f.case.incident_policy = f.incident.policy
        yield f


async def interleave(f, tid, change):
    """Commit the new facts on separate connections while the original reply is still outstanding."""
    complete = Gateway.complete
    called = False

    async def delayed(gateway, wire, timeout):
        nonlocal called
        reply = await complete(gateway, wire, timeout)
        if not called and gateway.task["id"] == tid:
            called = True
            await change()
        return reply

    with patch.object(Gateway, "complete", delayed):
        rid = await f.execute(tid)
    assert called
    return rid


async def saved(f, rid):
    async with f.read.transaction(f.tenant, readonly=True) as store:
        return await store.one(text("""
            SELECT d.state,d.id,d.id IS NOT DISTINCT FROM i.latest_diagnosis_id AS published,
              f.content_json->'input_selection' AS selection, f.content_json->'change_view' AS frozen,
              (SELECT count(*) FROM socai2.change_events e WHERE e.tenant_id=i.tenant_id
               AND e.change_kind='incident_diagnosis' AND e.after_ref->>'diagnosis_id'=d.id::text) AS notices
            FROM socai2.incident_diagnoses d JOIN socai2.incidents i
              ON i.tenant_id=d.tenant_id AND i.id=d.incident_id
            JOIN socai2.artifacts f ON f.tenant_id=i.tenant_id AND f.id=d.input_artifact_id
            WHERE i.tenant_id=:t AND i.id=:i AND d.source_run_id=:rid
        """).bindparams(t=f.tenant, i=f.iid, rid=rid))


async def assign(f, aid):
    await SubjectManagementService(f.tasks.sessions).apply(
        f.tenant, "alerts", [SelectedAlert(id=aid, expected_row_version=1)],
        AlertManagementFields(owner_id=f.actor.user_id), uuid4(), f.actor)


async def change_incident(f, **fields):
    async with f.tasks.transaction(f.tenant, readonly=True) as store:
        version = (await store.subject("incident", f.iid))["row_version"]
    await SubjectManagementService(f.tasks.sessions).apply(
        f.tenant, "incidents", [SelectedSubject(id=f.iid, expected_row_version=version)],
        IncidentManagementFields(**fields), uuid4(), f.actor)


@pytest.mark.parametrize("activity", [True, False])
async def test_late_member_triage_feedback_one_followup(flow, activity):
    f = flow
    if not activity:
        f.incident.policy = f.case.incident_policy = replace(f.incident.policy, activity=None)
    triage = await member(f)
    first = next(iter(f.members))
    tid = await initial(f)
    # A queued addition is selected at freeze. Another one will arrive after freeze.
    queued, _ = await add(f)
    assert (await f.incident.check_updates(f.tenant, await f.repo.now())) == {"checked": 1, "submitted": 0}
    case = await f.service.create_case(f.tenant, CaseCreate(
        operation_key=uuid4(), title="核查活动", incident_ids=[f.iid]), actor=f.actor)

    async def late():
        await add(f)
        await f.execute(triage)
        key = uuid4()
        receipt = await feedback(f, first, key)
        assert await feedback(f, first, key) == receipt
        await assign(f, first)
        assert (await f.incident.check_updates(f.tenant, await f.repo.now())) == {"checked": 1, "submitted": 0}
        assert not (await f.incident.check_updates(f.tenant, await f.repo.now()))["submitted"]

    rid = await interleave(f, tid, late)
    old = await saved(f, rid)
    assert old["state"] == "completed" and not old["published"] and not old["notices"]
    assert set(old["selection"]["selected_alert_ids"]) == {str(first), str(queued)}
    assert all(not x["triage"] and not x["feedback"] for x in old["frozen"]["members"])
    before = await f.tasks.read_updates(f.tenant, "incident", f.iid, run_id=UUID(str(rid)))
    assert before["coverage"]["verified"] == 1
    updates = await f.tasks.read_updates(f.tenant, "incident", f.iid)
    assert [i["change_kind"] for i in updates["items"] if i["pending"]] == [
        "alert_feedback", "alert_triage", "member_added"]
    assert all(not i["work"] for i in updates["items"] if i["pending"])
    case_updates = await f.tasks.read_updates(f.tenant, "case", case.primary_case_id)
    assert all(i["change_kind"] != "incident_diagnosis" for i in case_updates["items"])
    assert (await f.incident.check_updates(f.tenant, await f.repo.now()))["submitted"] == 1
    next_task = (await f.tasks.read_updates(f.tenant, "incident", f.iid))["items"][0]["analysis_task_id"]
    assert not (await f.incident.check_updates(f.tenant, await f.repo.now()))["submitted"]
    current = await saved(f, await f.execute(next_task))
    assert current["published"] and current["notices"] == 1
    selected = next(m for m in current["frozen"]["members"] if m["alert_id"] == str(first))
    assert selected["feedback"] and selected["triage"]
    after = await f.tasks.read_updates(f.tenant, "incident", f.iid)
    assert after["coverage"]["verified"] == 4 and all(i["processed"] for i in after["items"])
    assert not (await f.incident.check_updates(f.tenant, after["next_check_at"]))["submitted"]
    assert f.calls["incident"] == 2 and f.calls["alert"] == 1 and not f.calls["case"]


async def test_first_freeze_ordinary_deadline_then_another_freeze(flow):
    f = flow
    await member(f)
    deadlines = []

    async def ordinary():
        _, start = await add(f)
        deadlines.append(start + timedelta(seconds=60))
        pending = await scan(f)
        assert pending.decision.deadline_at == deadlines[-1]
        await add(f)
        assert (await scan(f)).decision.deadline_at == deadlines[-1]

    tid = await initial(f)
    rid = await interleave(f, tid, ordinary)
    assert not (await saved(f, rid))["published"]
    updates = await f.tasks.read_updates(f.tenant, "incident", f.iid)
    deadline = deadlines[-1]
    assert updates["next_check_at"] == deadline
    assert not (await f.incident.check_updates(f.tenant, deadline - timedelta(microseconds=1)))["submitted"]
    tid = (await scan(f, now=deadline, submitted=True)).task_id
    assert not (await f.incident.check_updates(f.tenant, deadline))["submitted"]
    with patch.object(BaselineStore, "now", AsyncMock(return_value=deadline)):
        rid = await interleave(f, tid, ordinary)
    assert not (await saved(f, rid))["published"]
    after = await f.tasks.read_updates(f.tenant, "incident", f.iid)
    assert after["coverage"]["verified"] == 2 and after["coverage"]["pending"] == 2
    assert after["next_check_at"] == deadlines[1] > deadline
    task = await scan(f, now=deadlines[1], submitted=True)
    with patch.object(BaselineStore, "now", AsyncMock(return_value=deadlines[1])):
        assert (await saved(f, await f.execute(task.task_id)))["published"]
    assert f.calls["incident"] == 3


async def test_priority_freeze_new_scope_without_selected_change(flow):
    f = flow
    f.incident.policy = replace(f.incident.policy, max_alerts_per_diagnosis=1)
    await member(f)
    await member(f)

    async def late():
        await add(f, outcome=1)
        await scan(f)

    rid = await interleave(f, await initial(f), late)
    old = await saved(f, rid)
    assert old["selection"]["policy"] == "activity_priority"
    assert not old["published"] and not old["notices"]
    assert not await f.incident.service.freshness(f.tenant, rid)
    task = await scan(f, submitted=True)
    assert (await saved(f, await f.execute(task.task_id)))["published"]


async def test_closed_while_running(flow):
    f = flow
    await member(f)

    async def close():
        await change_incident(f, handling_status="resolved", resolution_note="已办理")

    rid = await interleave(f, await initial(f), close)
    old = await saved(f, rid)
    assert not old["published"] and not old["notices"]
    await feedback(f, next(iter(f.members)), uuid4())
    assert not (await f.incident.check_updates(f.tenant, await f.repo.now()))["submitted"]
    entry, = (await f.tasks.read_updates(f.tenant, "incident", f.iid))["items"]
    assert entry["reason_code"] == "closed" and entry["pending"]


async def priority_pair(f):
    f.incident.policy = f.case.incident_policy = replace(f.incident.policy, max_alerts_per_diagnosis=1)
    outside = await member(f)
    await member(f)
    low, high = f.members
    async with f.tasks.transaction(f.tenant) as store:
        await store.db.execute(text("""
            UPDATE socai2.alerts SET severity=CASE WHEN id=:aid THEN 'low' ELSE 'high' END
            WHERE tenant_id=:t
        """), {"aid": low, "t": f.tenant})
    task = await f.repo.task(await initial(f))
    assert (await f.incident.load(task)).value["input_selection"]["selected_alert_ids"] == [str(high)]
    return task, low, outside


@pytest.mark.parametrize("promote", [True, False])
async def test_outside_judgment_only_blocks_publication_on_reselection(flow, promote):
    f = flow
    task, low, outside = await priority_pair(f)

    async def late():
        if promote:
            await feedback(f, low, uuid4())
        else:
            await f.execute(outside)
        current = await f.incident.load(task)
        assert (str(low) in current.value["input_selection"]["selected_alert_ids"]) == promote
        await scan(f)

    rid = await interleave(f, task["id"], late)
    old = await saved(f, rid)
    assert old["published"] != promote and old["notices"] == int(not promote)
    assert await f.incident.service.freshness(f.tenant, rid) != promote
    decision = await scan(f, submitted=promote)
    if promote:
        assert (await saved(f, await f.execute(decision.task_id)))["published"]
    assert not (await f.incident.check_updates(f.tenant, await f.repo.now()))["submitted"]


async def test_stopped_input_outside_triage_then_selected_feedback(flow):
    from app.socai2.model_errors import ModelCallError

    f = flow
    task, low, outside = await priority_pair(f)
    failed = ModelCallError({"http_status": 422, "fields": {"code": "invalid_schema"}})
    with patch.object(Gateway, "complete", AsyncMock(side_effect=failed)):
        _, _, outcome, result = await f.dispatch(task["id"])
    assert outcome.outcome == "failed" and result["status"] == "failed"
    await f.execute(outside)
    assert (await f.incident.load(task)).stopped_comparison.state == "same"
    assert (await scan(f)).decision.reason == "automatic_attempts_stopped"
    await feedback(f, low, uuid4())
    assert (await f.incident.load(task)).stopped_comparison.state == "changed"
    decision = await scan(f, submitted=True)
    assert (await saved(f, await f.execute(decision.task_id)))["published"]
    updates = await f.tasks.read_updates(f.tenant, "incident", f.iid)
    assert not (await f.incident.check_updates(f.tenant, updates["next_check_at"]))["submitted"]


async def test_existing_case_freeze_new_member_and_current_diagnosis(flow):
    f = flow
    await member(f)
    await f.execute(await initial(f))
    case = await f.service.create_case(f.tenant, CaseCreate(
        operation_key=uuid4(), title="复核成员", incident_ids=[f.iid]), actor=f.actor)
    f.cid = case.primary_case_id
    tid = case.allocations[0].initial_task.task_id

    async def late():
        await add(f, outcome=1, session=True)
        await f.execute((await scan(f, submitted=True)).task_id)
        counts = await f.case.check_updates(f.tenant, await f.repo.now())
        assert counts["allocations"] == 1 and counts["submitted"] == 0
        assert not (await f.case.check_updates(f.tenant, await f.repo.now()))["submitted"]
        assert (await f.repo.task(tid))["state"] == "running"

    rid = await interleave(f, tid, late)
    async with f.read.transaction(f.tenant, readonly=True) as store:
        assert len((await store.read_context(f.cid, rid)).alerts) == 1
    updates = await f.tasks.read_updates(f.tenant, "case", f.cid)
    assert updates["current_assessment"] is None
    assert {i["change_kind"] for i in updates["items"] if not i["work"]} >= {
        "case_member_added", "incident_diagnosis"}
    assert (await f.case.check_updates(f.tenant, await f.repo.now()))["submitted"] == 1
    assert not (await f.case.check_updates(f.tenant, await f.repo.now()))["submitted"]
    updates = await f.tasks.read_updates(f.tenant, "case", f.cid)
    next_task = updates["items"][0]["analysis_task_id"]
    assert next_task and next_task != tid
    current = await f.execute(next_task)
    async with f.read.transaction(f.tenant, readonly=True) as store:
        frozen = await store.read_context(f.cid, current)
        assert len(frozen.alerts) == 2
        assert frozen.incidents[str(f.iid)].diagnosis_usable
    updates = await f.tasks.read_updates(f.tenant, "case", f.cid)
    assert not (await f.case.check_updates(f.tenant, updates["next_check_at"]))["submitted"]


async def test_case_feedback_alone_is_not_a_case_trigger(flow):
    f = flow
    await member(f)
    await f.execute(await initial(f))
    case = await f.service.create_case(f.tenant, CaseCreate(
        operation_key=uuid4(), title="复核原始依据", incident_ids=[f.iid]), actor=f.actor)
    f.cid = case.primary_case_id

    async def late():
        await feedback(f, next(iter(f.members)), uuid4())
        assert not (await f.case.check_updates(f.tenant, await f.repo.now()))["submitted"]

    await interleave(f, case.allocations[0].initial_task.task_id, late)
    updates = await f.tasks.read_updates(f.tenant, "case", f.cid)
    assert not updates["current_assessment"]
    item = next(i for i in updates["items"] if i["change_kind"] == "alert_feedback")
    assert item["pending"] and not item["work"] and item["impact"] == "reference_changed"
    assert not (await f.case.check_updates(f.tenant, updates["next_check_at"]))["submitted"]


async def test_equivalent_reissue_owner_and_expiry(flow):
    f = flow
    await member(f)
    aid = next(iter(f.members))
    await feedback(f, aid, uuid4())

    async def reissue():
        await feedback(f, aid, uuid4())
        await assign(f, aid)
        await change_incident(f, owner_id=f.actor.user_id)
        await scan(f)

    rid = await interleave(f, await initial(f), reissue)
    assert (await saved(f, rid))["published"]
    assert not (await f.incident.check_updates(f.tenant, await f.repo.now()))["submitted"]
    updates = await f.tasks.read_updates(f.tenant, "incident", f.iid)
    new, original = updates["items"]
    assert new["pending"] and not new["work"] and original["verified"]
    await add(f, outcome=1)
    expired = await f.repo.now() + timedelta(seconds=f.tasks.policy.automatic_window_seconds)
    assert not (await f.incident.check_updates(f.tenant, expired))["submitted"]
    latest = (await f.tasks.read_updates(f.tenant, "incident", f.iid))["items"][0]
    assert latest["reason_code"] == "expired" and latest["next_action"] == "manual_review"


@pytest.mark.parametrize("during", [True, False])
@pytest.mark.parametrize("promote", [True, False])
async def test_ordinary_arrival_and_outside_judgment(flow, during, promote):
    f = flow
    task, low, outside = await priority_pair(f)
    high = next(reversed(f.members))
    deadline = None

    async def late():
        nonlocal deadline
        incoming, first_at = await add(f)
        deadline = first_at + timedelta(seconds=60)
        async with f.tasks.transaction(f.tenant) as store:
            await store.db.execute(text("""
                UPDATE socai2.alerts SET severity='low' WHERE tenant_id=:t AND id=:id
            """), {"t": f.tenant, "id": incoming})
        if during:
            assert (await scan(f)).decision.deadline_at == deadline
        if promote:
            await feedback(f, low, uuid4())
        else:
            await f.execute(outside)
        current = await f.incident.load(task)
        assert current.value["input_selection"]["selected_alert_ids"] == [str(low if promote else high)]
        if during:
            assert (await scan(f)).decision.reason == "task_pending"

    old = await saved(f, await interleave(f, task["id"], late))
    assert not old["published"] and old["selection"]["selected_alert_ids"] == [str(high)]
    now = await f.repo.now()
    assert now < deadline
    if promote:
        decision = await scan(f, submitted=True, now=now)
        assert not (await f.incident.check_updates(f.tenant, now))["submitted"]
        result = await saved(f, await f.execute(decision.task_id))
        assert result["published"] and result["selection"]["selected_alert_ids"] == [str(low)]
        assert not (await f.incident.check_updates(f.tenant, deadline))["submitted"]
    else:
        assert not (await f.incident.check_updates(f.tenant, now))["submitted"]
        updates = await f.tasks.read_updates(f.tenant, "incident", f.iid)
        assert updates["next_check_at"] == deadline
        assert (await scan(f, submitted=True, now=deadline)).decision.reason == "activity_due"


@pytest.mark.parametrize("after_begin", [False, True])
async def test_closed_between_claim_and_binding(flow, after_begin):
    from app.socai2.analysis_dispatch_types import PreparationSkipped
    from app.socai2.analysis_dispatcher import AttemptContext

    f = flow
    await member(f)
    task = await f.repo.task(await initial(f))
    prepared = await f.repo.prepare(task, started_at=await f.repo.now())
    material = await f.incident.load(task)
    if after_begin:
        attempt = await f.repo.begin(task, material, attempt_id=prepared["id"])
        assert attempt
    await add(f)
    assert (await scan(f)).decision.reason == "task_pending"
    await change_incident(f, handling_status="resolved", resolution_note="已办理")
    with patch.object(f.incident, "gateway_factory", lambda: Gateway(f, task)):
        if after_begin:
            result = await f.incident.execute(AttemptContext(f.repo, task, attempt), material)
            assert isinstance(result, PreparationSkipped) and result.reason == "closed_before_start"
        else:
            assert await f.repo.begin(task, material, attempt_id=prepared["id"]) is None
    assert not f.calls["incident"]
    detail = await f.tasks.read_task(f.tenant, "incident", f.iid, task["id"])
    assert detail["status"] == "skipped" and detail["reason_code"] == "closed_before_start"
    attempt, = detail["attempts"]
    assert attempt["local_state"] == "ended" and not attempt["run_id"]
    async with f.tasks.transaction(f.tenant, readonly=True) as store:
        assert not await store.one(text("""
            SELECT id FROM socai2.analysis_attempts
            WHERE tenant_id=:t AND id=:id AND (input_artifact_id IS NOT NULL OR input_digest IS NOT NULL)
        """).bindparams(t=f.tenant, id=prepared["id"]))
        assert not await store.one(text("""
            SELECT id FROM socai2.runs WHERE tenant_id=:t AND incident_id=:i
        """).bindparams(t=f.tenant, i=f.iid))
        status = await store.automatic_status("incident", f.iid)
        assert status["ineligible_reason"] == "closed" and not status["last_normal_completed_at"]
    assert not (await f.incident.check_updates(f.tenant, await f.repo.now()))["submitted"]
    entry, = (await f.tasks.read_updates(f.tenant, "incident", f.iid))["items"]
    assert entry["reason_code"] == "closed" and entry["pending"] and not entry["verified"]


@pytest.mark.parametrize("change", [
    "alert_owner", "incident_owner", "alert_tags", "incident_tags", "alert_close", "alert_reopen", "evidence", "resolved",
])
async def test_batch_assignment_keeps_evidence_checks(flow, change):
    import test_socai2_activity_flow_pg as activity
    from app.socai2.stage_reader import StageReadService
    from test_socai2_incident_batch_execution_pg import BatchGateway

    f = flow
    f.incident.policy = f.case.incident_policy = replace(f.incident.policy, max_alerts_per_diagnosis=2)
    await member(f)
    await member(f)
    aid = next(iter(f.members))

    async def manage_alert(**fields):
        receipt = await SubjectManagementService(f.tasks.sessions).apply(
            f.tenant, "alerts", [SelectedAlert(id=aid, expected_row_version=1)],
            AlertManagementFields(**fields), uuid4(), f.actor)
        assert receipt.changed_count == 1

    class DuringBatch(BatchGateway):
        async def complete(self, wire, timeout):
            reply = await super().complete(wire, timeout)
            if self.sent == 1:
                if change == "alert_owner":
                    await assign(f, aid)
                elif change == "incident_owner":
                    await change_incident(f, owner_id=f.actor.user_id)
                elif change == "alert_tags":
                    await manage_alert(tags=[uuid4().hex])
                elif change == "incident_tags":
                    await change_incident(f, tags=[uuid4().hex])
                elif change in {"alert_close", "alert_reopen"}:
                    await manage_alert(handling_status="completed", reason="已办理")
                    if change == "alert_reopen":
                        await manage_alert(handling_status="in_progress")
                elif change == "resolved":
                    await change_incident(f, handling_status="resolved", resolution_note="已办理")
                else:
                    await feedback(f, aid, uuid4())
                assert not (await f.incident.check_updates(f.tenant, await f.repo.now()))["submitted"]
            return reply

    with patch.object(activity, "Gateway", DuringBatch):
        rid = await f.execute(await initial(f))
    assert f.calls["incident"] == 3
    entry = await StageReadService(f.tasks.sessions).read_entry(f.tenant, "incident_diagnosis", f.iid, rid)
    management_only = change not in {"evidence", "resolved"}
    assert entry.is_current_pointer == management_only
    assert entry.valid_for_current_input == management_only
    assert (await saved(f, rid))["notices"] == int(management_only)
    updates = await f.tasks.read_updates(f.tenant, "incident", f.iid)
    assert (await f.incident.check_updates(f.tenant, updates["next_check_at"]))["submitted"] == int(change == "evidence")


async def test_batch_management_fields_do_not_hide_source_tags(flow):
    import json

    from app.socai2.incident_inputs import batch_basis
    from app.socai2.stage_inputs import _batch_sql

    # The page and the original material can both have a field named tags.
    material = {"raw_json": {"tags": [uuid4().hex]}, "detection": {"tags": [uuid4().hex]}}
    member = {"alert": {"tags": [uuid4().hex], "handling_status": "completed"}, "material": material}
    source = {"parent": {"tags": [uuid4().hex]}, "input_selection": {}, "members": [member]}
    expected = {"parent": {}, "input_selection": {}, "members": [{"alert": {}, "material": material}]}
    assert batch_basis(source) == expected
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        sql = _batch_sql("CAST(:body AS jsonb)")
        result = await store.db.execute(text(f"SELECT {sql}"), {"body": json.dumps(source)})
        assert result.scalar_one() == expected
    assert source["parent"]["tags"] and member["alert"]["tags"]
