"""Isolated PG. Verify the change of a selected version through dispatch, publication and C1."""
import json
from collections import Counter
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4, uuid5

import pytest
from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker
from test_socai2_activity_flow_pg import PG_PROFILE, Gateway, isolated_activity_pg
from test_socai2_activity_follow_pg import _add_member, run_follow_check

from app.models import socai2 as m
from app.socai2.analysis_dispatch_store import DispatchRepository
from app.socai2.analysis_dispatch_types import Completion
from app.socai2.analysis_dispatcher import AttemptContext
from app.socai2.analysis_incident_executor import (
    IncidentTaskExecutor,
    IncidentTaskPolicy,
)
from app.socai2.analysis_task_policy import AnalysisTaskPolicy
from app.socai2.analysis_task_store import S, T
from app.socai2.analysis_tasks import AnalysisTaskService
from app.socai2.baseline_context import capture
from app.socai2.baseline_contracts import Actor, Start
from app.socai2.case_contracts import CaseCreate
from app.socai2.case_service import CaseService
from app.socai2.incident_inputs import CHANGE_VERSION
from app.socai2.response_advice_sources import resolve_source
from app.socai2.stage_reader import StageReader
from app.socai2.stage_results import F, StageResultService
from app.socai2.subject_risk_opinions import read as read_risk


async def _revise(service, tenant, aid, revision=2):
    mid = uuid4()
    async with service.transaction(tenant) as store:
        await store.db.execute(insert(m.AlertMaterials).values(
            tenant_id=tenant, id=mid, alert_id=aid, revision=revision, ocsf_json={"device": {"hostname": uuid4().hex}},
            detection={}, source_scope={}, retention={}, material_state="complete"))
        await store.db.execute(update(m.Alerts).where(
            m.Alerts.tenant_id == tenant, m.Alerts.id == aid).values(latest_material_id=mid))


async def run_material_check(writer, reader, tenant, user, mode="manual"):
    sessions = async_sessionmaker(writer, expire_on_commit=False)
    cases = CaseService(sessions)
    read = CaseService(async_sessionmaker(reader, expire_on_commit=False))
    tasks = AnalysisTaskService(sessions, AnalysisTaskPolicy.load())
    repo = DispatchRepository(tasks, tenant)
    config = json.loads((Path(__file__).resolve().parents[3] / "deploy/local-investigation"
                         / "analysis-aic-executors.activity.example.json").read_text())
    limit = 3 if mode == "activity" else 2 if mode == "outside" else 1
    policy = replace(IncidentTaskPolicy.from_config(config["incident"]), max_alerts_per_diagnosis=limit)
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
    changed = selected
    if mode == "outside":
        changed, _ = await _add_member(cases, tenant, iid, source)
    if mode == "feedback":
        fid = uuid4()
        async with cases.transaction(tenant) as store:
            await store.db.execute(insert(m.AlertAssessments).values(
                id=fid, alert_id=selected, tenant_id=tenant, input_material_id=original, kind="human_feedback",
                producer="user", actor={"user_id": str(user)}, assessed_at=await store.now(),
                operation_key=str(uuid4()), verdict="needs_review"))
            await store.db.execute(update(m.Alerts).where(m.Alerts.id == selected,
                m.Alerts.tenant_id == tenant).values(latest_feedback_id=fid))

    stage = StageResultService(sessions)
    executor = IncidentTaskExecutor(stage, tasks, policy if mode == "activity" else legacy)
    flow = SimpleNamespace(read=read, tenant=tenant, calls=Counter())

    async def check(intent="check", *, tid=None, skip=None, late=False, before_freeze=False):
        if not tid:
            request = await tasks.submit(tenant, kind="incident_diagnosis", subject_id=iid,
                intent=intent, source="user", operation_key=uuid4(), submitted_by=user)
            tid = request["task_id"]
        task = await repo.task(tid)
        attempt = await repo.prepare(task, started_at=await repo.now())
        material = await executor.load(task)
        selected_ids = material.value["input_selection"]["selected_alert_ids"]
        assert str(selected) in selected_ids and str(changed) in selected_ids
        assert material.value["input_selection"]["policy"] == "recently_linked"
        attempt = await repo.begin(task, material, attempt_id=attempt["id"])
        if skip:
            assert attempt is None
            saved = await tasks.read_task(tenant, "incident", iid, tid)
            assert saved["status"] == "skipped" and saved["reason_code"] == skip
            assert not saved["latest_run_id"] and len(saved["attempts"]) == 1
            return None
        if before_freeze:
            await _revise(cases, tenant, changed, revision=3)

        class Stub(Gateway):
            async def complete(self, wire, timeout):
                if late:
                    await _revise(cases, tenant, changed)
                return await super().complete(wire, timeout)

        executor.gateway_factory = lambda: Stub(flow, task)
        result = await executor.execute(AttemptContext(repo, task, attempt), material)
        ended = await repo.finish(Completion(task, attempt["id"], await repo.now(), result))
        assert ended["state"] == "completed"
        saved = await tasks.read_task(tenant, "incident", iid, tid)
        rid = saved["latest_run_id"]
        assert rid is not None and len(saved["attempts"]) == 1
        async with read.transaction(tenant, readonly=True) as store:
            row = await store.one(select(F).where(*store.where(
                F, F.c.incident_id == iid, F.c.run_id == rid, F.c.kind == "input_snapshot")))
            view = row["content_json"]["change_view"]
            assert view["version"] == CHANGE_VERSION
            assert [m["alert_id"] for m in view["members"]] == sorted(selected_ids)
            assert all(m["triage"] is None for m in view["members"])
            item = next(m for m in view["members"] if m["alert_id"] == str(changed))
            assert (item["feedback"] is not None) == (mode == "feedback")
            assert item["material_id"] and item["revision"] == (3 if before_freeze else 1 if late or intent == "initial" else 2)
            if late:
                run = await StageReader(store, "incident_diagnosis", iid).run(rid)
                result = await store.one(select(F.c.content_json).where(*store.where(
                    F, F.c.id == uuid5(rid, "publication"), F.c.run_id == rid)))
                assert not result["content_json"]["outcome"]["adopted"]
                assert (await read_risk(store, run, "application"))["reason_code"] == "frozen_scope_changed"
        return rid

    async def event(current):
        async with read.transaction(tenant, readonly=True) as store:
            context = await capture(store.db, tenant, case.case_id, Start(
                operation_key=uuid4(), expected_scope_revision=case.scope_revision), incident_policy=current)
            return context.incidents[str(iid)]

    async def verify(rid, fresh):
        assert await stage.freshness(tenant, rid) is fresh
        async with read.transaction(tenant, readonly=True) as store:
            history = StageReader(store, "incident_diagnosis", iid)
            entry = await history.entry(await history.run(rid), await history.subject())
            assert entry.is_current_pointer and entry.valid_for_current_input is fresh
            assert entry.freshness == ("current" if fresh else "stale")
            assert (await resolve_source(store, "incident", iid)).state == entry.freshness
            assert (await resolve_source(store, "incident", iid, run_id=rid,
                result_id=entry.result.id)).state == "historical"

    async def scan(submitted):
        async with tasks.transaction(tenant, readonly=True) as store:
            state = await store.one(select(S).where(*store.where(S, S.c.subject_id == iid)))
        assert await executor.check_updates(tenant, state["next_check_at"]) == {"checked": 1, "submitted": submitted}
        async with tasks.transaction(tenant, readonly=True) as store:
            row = await store.one(select(T.c.id).where(*store.where(T, T.c.subject_id == iid,
                T.c.state == "accepted", T.c.source == "periodic", T.c.intent == "check")))
            assert bool(row) == bool(submitted)
            return row["id"] if row else None

    rid = await check("initial")
    first = await event(policy)
    assert first.diagnosis_usable and first.analysis_material["source_run_id"] == str(rid)
    if mode == "outside":
        assert str(changed) not in first.case_member_ids
    if mode != "activity":
        await _revise(cases, tenant, omitted)
        assert (await event(policy)).analysis_material == first.analysis_material
    await verify(rid, True)
    await check(skip="no_changes")
    await scan(0)
    if mode == "late":
        late = await check("rerun", late=True)
        assert late != rid and not await stage.freshness(tenant, late)
    else:
        await _revise(cases, tenant, changed)
    for current in (legacy, None, policy):
        stale = await event(current)
        assert stale.analysis_material is None and not stale.diagnosis_usable and stale.diagnosis is None
        assert "incident_terminal_material_unavailable" in stale.limitations
    await verify(rid, False)
    changed_input = await executor.load({"tenant_id": tenant, "subject_id": iid})
    assert changed_input.completed_comparison.state == "changed"
    delta, = changed_input.completed_comparison.changes
    assert delta["alert_id"] == str(changed) and delta["fields"] == ["material_id", "revision"]
    tid = await scan(1) if mode in ("periodic", "activity") else None
    newer = await check(tid=tid, before_freeze=mode == "freeze")
    assert newer != rid
    await verify(newer, True)
    fresh = await event(policy)
    assert fresh.diagnosis_usable and fresh.analysis_material["source_run_id"] == str(newer)
    await check(skip="no_changes")
    await scan(0)
    if mode == "manual":
        assert await check("rerun") != newer
    async with read.transaction(tenant, readonly=True) as store:
        saved = (await store.db.execute(select(m.Artifacts.content_json).where(
            m.Artifacts.tenant_id == tenant, m.Artifacts.incident_id == iid,
            m.Artifacts.id == UUID(first.analysis_material["input"]["id"])))).scalar_one()
        assert next(m for m in saved["members"] if m["alert"]["id"] == str(selected))["material"]["id"] == str(original)


@pytest.mark.skipif(not PG_PROFILE, reason="isolated PG profile required")
@pytest.mark.parametrize("mode", ["manual", "periodic", "activity", "feedback", "outside", "late", "freeze"])
async def test_activity_follow_material(monkeypatch, mode):
    async with isolated_activity_pg(monkeypatch) as (writer, reader, tenant, actor):
        await run_material_check(writer, reader, tenant, actor.user_id, mode)


@pytest.mark.skipif(not PG_PROFILE, reason="isolated PG profile required")
async def test_activity_receives_members_before_diagnosis(monkeypatch):
    async with isolated_activity_pg(monkeypatch) as (writer, reader, tenant, actor):
        await run_follow_check(writer, reader, tenant, actor.user_id)


@pytest.mark.skipif(not PG_PROFILE, reason="isolated PG profile required")
@pytest.mark.parametrize("scenario", ["completed", "stopped", "unknown", "capacity", "invalid_stop", "invalid_complete",
                                     "unknown_extension", "bad_digest", "missing_attempt"])
async def test_legacy_selected_input(monkeypatch, scenario):
    """Create each v1 fixture once, including its own original digests. Never edit a saved Run."""
    from app.socai2.baseline_store import digest
    from app.socai2.incident_inputs import LEGACY_CHANGE_VERSION
    from app.socai2.stage_results import D, IncidentOutput, R, artifact, source_input

    async with isolated_activity_pg(monkeypatch) as (writer, reader, tenant, actor):
        sessions = async_sessionmaker(writer, expire_on_commit=False)
        stage = StageResultService(sessions)
        tasks = AnalysisTaskService(sessions, AnalysisTaskPolicy.load())
        repo = DispatchRepository(tasks, tenant)
        executor = IncidentTaskExecutor(stage, tasks, IncidentTaskPolicy(2, 1))
        iid, rid, fid, namespace = uuid4(), uuid4(), uuid4(), "lyc" + uuid4().hex
        async with stage.transaction(tenant) as store:
            await store.db.execute(insert(m.Incidents).values(
                tenant_id=tenant, id=iid, source_namespace=namespace, source_incident_id=str(iid), title=iid.hex))
        aid, _ = await _add_member(stage, tenant, iid, namespace)
        stopped = scenario in {"stopped", "unknown", "capacity", "invalid_stop", "unknown_extension"}
        invalid = scenario not in {"completed", "stopped", "unknown", "capacity"}
        async with tasks.transaction(tenant) as store:
            source = await source_input(store, "incident_diagnosis", iid, validated_triage=True,
                incident_limit=1 if scenario == "capacity" else 2)
            if scenario == "capacity":
                source["capacity_profile"] = {**executor.capacity_profile(), "max_alerts_per_diagnosis": 1}
            view = source["change_view"]
            view["version"] = LEGACY_CHANGE_VERSION
            for member in view["members"]:
                del member["material_id"], member["revision"]
            if scenario == "invalid_stop":
                del source["members"][0]["material"]["revision"]
            if scenario == "invalid_complete":
                source["input_selection"]["selected_alert_ids"] = None
            if scenario == "unknown_extension":
                source["query_receipts_version"] = None
            if scenario != "missing_attempt":
                task = await store.accept(kind="incident_diagnosis", subject_id=iid, intent="initial",
                    source="ingress", operation_key=uuid4(), observed_input_digest=digest(view))
                attempt = await store.start_attempt(task["id"])
            now = await store.now()
            run = {"id": rid, "kind": "incident_diagnosis", "incident_id": iid}
            await artifact(store, run, fid, "input_snapshot", source, now, [])
            await store.db.execute(insert(R).values(**run, tenant_id=tenant, title=iid.hex, purpose="legacy selection",
                trigger="refresh", state="running", started_at=now, input_artifact_id=fid,
                operation_key=str(uuid4()), request_hash=digest(source), executor_version="legacy_fixture"))
            await store.db.execute(insert(D).values(id=uuid5(rid, "diagnosis"), tenant_id=tenant, incident_id=iid,
                source_run_id=rid, revision=1, state="running", requested_at=now, input_artifact_id=fid,
                source_fingerprint=digest(source), producer="legacy_fixture"))
            if scenario != "missing_attempt":
                await store.bind_run(attempt["id"], rid, input_digest=digest({}) if scenario == "bad_digest" else digest(view))
        if stopped:
            outcome = "unknown" if scenario == "unknown" else "failed"
            reason = {"unknown": "call_timeout", "capacity": "capacity_exceeded"}.get(scenario, "execution_failed")
            await stage.stop(tenant, rid, state=outcome, code=reason)
        else:
            outcome, reason = "completed", None
            result = await stage.finish(tenant, rid, IncidentOutput(summary=iid.hex, conclusion=iid.hex,
                findings=[], source_refs=[], open_questions=[], limitations=[]))
            assert result["adopted"] is (not invalid)
        if scenario != "missing_attempt":
            async with tasks.transaction(tenant) as store:
                await store.finish_attempt(attempt["id"], outcome=outcome, error_code=reason)
        async with StageResultService(async_sessionmaker(reader)).transaction(tenant, readonly=True) as store:
            history = StageReader(store, "incident_diagnosis", iid)
            entry = await history.entry(await history.run(rid), await history.subject())
            assert entry.run.state == outcome and entry.result is not None
            assert entry.freshness == ("unverified" if invalid else "current")
            assert entry.valid_for_current_input is (not invalid and not stopped)
            if invalid:
                assert entry.input_selection is None
            if scenario == "missing_attempt":
                return

        async def admission(*, changed):
            request = await tasks.submit(tenant, kind="incident_diagnosis", subject_id=iid,
                intent="check", source="user", operation_key=uuid4(), submitted_by=actor.user_id)
            task = await repo.task(request["task_id"])
            claim = await repo.prepare(task, started_at=await repo.now())
            current = await executor.load(task)
            decision = current.stopped_comparison if stopped else current.completed_comparison
            assert decision.state == ("unverifiable" if invalid else "changed" if changed else "same")
            ready = await repo.begin(task, current, attempt_id=claim["id"])
            assert current.capacity_changed == (scenario == "capacity")
            if invalid and stopped or not invalid and not changed and not current.capacity_changed:
                assert ready is None
                saved = await tasks.read_task(tenant, "incident", iid, task["id"])
                assert saved["latest_run_id"] is None
                assert saved["reason_code"] == ("automatic_attempts_stopped" if stopped else "no_changes")
                return
            assert ready is not None
            flow = SimpleNamespace(read=stage, tenant=tenant, calls=Counter())
            executor.gateway_factory = lambda: Gateway(flow, task)
            result = await executor.execute(AttemptContext(repo, task, ready), current)
            ended = await repo.finish(Completion(task, claim["id"], await repo.now(), result))
            assert ended["state"] == "completed"
            async with tasks.transaction(tenant, readonly=True) as store:
                latest = await store.one(select(S).where(*store.where(S, S.c.subject_id == iid)))
                assert latest["last_completed_attempt_id"] == claim["id"] and not latest["automatic_stop_reason"]

        await admission(changed=False)
        if scenario != "capacity" and (not invalid or stopped):
            await _revise(stage, tenant, aid)
            await admission(changed=True)
        async with tasks.transaction(tenant, readonly=True) as store:
            original = await store.one(select(F).where(*store.where(F, F.c.id == fid, F.c.run_id == rid)))
            assert original["sha256"] == digest(source) and original["content_json"] == source
            if stopped:
                old = await store.one(select(R).where(*store.where(R, R.c.id == rid)))
                assert old["state"] == outcome and old["stop_reason"] == reason
