"""R4d. Native alert reads, manual writes and durable change references on isolated PG."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
import test_socai2_changes_pg as changes
from app.models import socai2 as m
from app.socai2.analysis_dispatcher import AnalysisDispatcher
from app.socai2.case_contracts import CaseCreate
from app.socai2.model_errors import ModelCallError
from app.socai2.page_reader import PageReadService
from app.socai2.subject_management import SubjectManagementService
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from investigation_http.adapters.identity import (
    BusinessContext,
    configure_trusted_access,
)
from investigation_http.dependencies import page_service, subject_service
from investigation_http.external_routes.pages import router
from sqlalchemy import text
from test_socai2_activity_flow_pg import PG_PROFILE, Flow, Gateway, isolated_activity_pg
from test_socai2_activity_snapshot_pg import _add, _material
from test_socai2_incident_initial_wait_pg import initial, member

flow = changes.flow
pytestmark = pytest.mark.asyncio
ALERTS = "/api/v1/socai2/alerts"
REVIEW = ALERTS + "/feedback-reviews"


def client(f):
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    configure_trusted_access(app)
    app.state.business_context = BusinessContext(f.tenant, f.actor.user_id, f.actor.name)
    app.dependency_overrides[subject_service] = lambda: SubjectManagementService(f.service.sessions)
    app.dependency_overrides[page_service] = lambda: PageReadService(f.tasks.sessions)
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def seen(api, aid):
    facts = (await api.get(f"{ALERTS}/{aid}")).raise_for_status().json()["facts"]
    return {
        "id": facts["id"],
        "expected_row_version": facts["row_version"],
        "expected_material_id": facts["latest_material_id"],
        "expected_feedback_id": facts["latest_feedback_id"],
    }


def submit(*items, disposition="false_positive"):
    return {
        "operation_key": str(uuid4()),
        "items": list(items),
        "feedback": {"disposition": disposition, "reason": "人工核实"},
    }


async def counts(f):
    async with f.tasks.transaction(f.tenant, readonly=True) as store:
        return (
            await store.db.execute(
                text("""
            SELECT (SELECT count(*) FROM socai2.alert_assessments WHERE tenant_id=:t AND kind='human_feedback'),
                   (SELECT count(*) FROM socai2.activities WHERE tenant_id=:t AND action='alert_feedback_recorded'),
                   (SELECT count(*) FROM socai2.change_events WHERE tenant_id=:t AND change_kind='alert_feedback'),
                   (SELECT count(*) FROM socai2.analysis_tasks WHERE tenant_id=:t)
        """),
                {"t": f.tenant},
            )
        ).one()


@changes.reviews
async def test_atomic_conflicts_replay_scope_and_assignment(flow):
    f = flow
    a, b = sorted([f.moving, f.other])
    async with client(f) as api:
        first, second = await seen(api, a), await seen(api, b)
        async with f.cases.transaction(f.tenant) as store:
            await _material(
                store, b, {"detection": {}, "ocsf_json": {}, "raw_json": {"source": "lyc-review"}}, 2
            )
        rejected = await api.post(REVIEW, json=submit(first, second))
        assert rejected.status_code == 409 and rejected.json() == {
            "detail": "alert_material_version_conflict",
            "conflicts": [{"id": str(b), "material_changed": True, "feedback_changed": False}],
        }
        assert await seen(api, a) == first and await counts(f) == (0, 0, 0, 0)
        second = await seen(api, b)
        command = submit(second, first)
        assignment = {
            "operation_key": str(uuid4()),
            "expected_row_version": first["expected_row_version"],
            "owner_id": str(f.actor.user_id),
        }
        (await api.patch(f"{ALERTS}/{a}/management", json=assignment)).raise_for_status()
        assert await counts(f) == (0, 0, 0, 0)
        saved, replay = await asyncio.gather(api.post(REVIEW, json=command), api.post(REVIEW, json=command))
        result = saved.raise_for_status().json()
        assert replay.raise_for_status().json() == result
        assert result["changed_count"] == 2 and result["operation_key"] == command["operation_key"]
        assert len({item["activity_id"] for item in result["items"]}) == 2
        for record, expected in zip(result["items"], (first, second), strict=True):
            assert record["facts"]["id"] == expected["id"]
            assert record["expected_row_version"] == expected["expected_row_version"]
            assert record["input_material_id"] == expected["expected_material_id"]
            assert record["previous_feedback_id"] is record["previous_triage_id"] is None
            path = f"{ALERTS}/{expected['id']}"
            view = (await api.get(path)).raise_for_status().json()
            assert view["facts"] == record["facts"] and view["triage"] is None
            assert view["facts"]["handling_status"] == "completed"
            assert view["feedback"]["id"] == record["feedback_id"] == record["facts"]["latest_feedback_id"]
            assert view["feedback"]["input_material_id"] == record["input_material_id"]
            activities = (await api.get(path + "/records/activities")).raise_for_status().json()["items"]
            (act,) = [item for item in activities if item["action"] == "alert_feedback_recorded"]
            assert act["id"] == record["activity_id"] and act["subject_alert_id"] == expected["id"]
            assert act["detail"]["expected_version"] == expected["expected_row_version"]
            (target,) = act["matching_targets"]
            assert target["before_value"]["latest_feedback_id"] is None
            assert target["after_value"]["latest_feedback_id"] == record["feedback_id"]
        assert result["items"][0]["facts"]["owner_id"] == str(f.actor.user_id)
        assert result["items"][0]["facts"]["row_version"] == first["expected_row_version"] + 2
        current = await seen(api, a)
        rejected = await api.post(REVIEW, json=submit(current, second))
        assert rejected.status_code == 409 and rejected.json() == {
            "detail": "alert_feedback_version_conflict",
            "conflicts": [{"id": str(b), "material_changed": False, "feedback_changed": True}],
        }
        for changed in (
            dict(command, items=[first]),
            dict(command, items=[current, second]),
            dict(command, feedback=dict(command["feedback"], reason="补充判断")),
        ):
            error = await api.post(REVIEW, json=changed)
            assert error.status_code == 409 and error.json() == {"detail": "operation_key_conflict"}
        assert await counts(f) == (2, 2, 2, 0)
        assignment.update(operation_key=str(uuid4()), owner_id=None)
        (await api.patch(f"{ALERTS}/{a}/management", json=assignment)).raise_for_status()
        assert (await seen(api, a))["expected_feedback_id"] == current["expected_feedback_id"]
        assert (await api.post(REVIEW, json=dict(command, items=[first, second]))).json() == result
        assert await counts(f) == (2, 2, 2, 0)
        updated = (await api.post(REVIEW, json=submit(current, disposition="true_positive"))).raise_for_status()
        (item,) = updated.json()["items"]
        assert item["previous_feedback_id"] == current["expected_feedback_id"]
        assert item["facts"]["handling_status"] == "in_progress" and item["facts"]["owner_id"] is None
        assert await counts(f) == (3, 3, 3, 0)
        assert (await api.post(REVIEW, json=command)).json() == result


@changes.reviews
async def test_explicit_nulls_and_legacy_requests(flow):
    f = flow
    async with f.cases.transaction(f.tenant) as store:
        aid = await _add(
            store,
            m.Alerts,
            source_namespace="lyc-review",
            connector_type="lyc-review",
            source_identity_key=uuid4().hex,
            title="待补判",
        )
    async with client(f) as api:
        item = await seen(api, aid)
        assert item["expected_material_id"] is item["expected_feedback_id"] is None
        for field in ("expected_material_id", "expected_feedback_id"):
            missing = {key: value for key, value in item.items() if key != field}
            assert (await api.post(REVIEW, json=submit(missing))).status_code == 422
        assert (await api.post(REVIEW, json=submit(item, item))).status_code == 422
        assert (await api.post(REVIEW, json=submit(dict(item, id=str(uuid4()))))).status_code == 404
        assert (await api.post(REVIEW, json=submit(dict(item, id=str(f.moving))))).status_code == 409
        assert await counts(f) == (0, 0, 0, 0)
        result = (await api.post(REVIEW, json=submit(item))).raise_for_status().json()
        assert result["items"][0]["input_material_id"] is None
        assert (await api.get(f"{ALERTS}/{aid}")).json()["feedback"]["input_material_id"] is None
        assert await counts(f) == (1, 1, 0, 0)
        legacy = {"id": str(aid), "expected_row_version": item["expected_row_version"]}
        single = {
            "operation_key": str(uuid4()),
            "expected_row_version": legacy["expected_row_version"],
            "disposition": "needs_review",
            "reason": "人工复核",
        }
        old = (await api.post(f"{ALERTS}/{aid}/feedback", json=single)).raise_for_status().json()
        second = await seen(api, f.moving)
        batch = submit(legacy, {"id": second["id"], "expected_row_version": second["expected_row_version"]})
        saved = (await api.post(ALERTS + "/feedback-batch", json=batch)).raise_for_status().json()
        assert set(saved["items"][0]) == set(old) == {"kind", "facts", "changed", "feedback_id", "activity_id"}
        assert len({item["activity_id"] for item in saved["items"]}) == 1
        assert (await api.post(f"{ALERTS}/{aid}/feedback", json=single)).json() == old
        assert (await api.post(ALERTS + "/feedback-batch", json=batch)).json() == saved
        assert await counts(f) == (4, 3, 1, 0)


@pytest.mark.skipif(not PG_PROFILE, reason="requires isolated activity PG")
async def test_late_triage_and_manual_feedback_only_notify_incident(monkeypatch):
    async with isolated_activity_pg(monkeypatch) as args:
        changes.member_answers(monkeypatch)
        f = Flow(*args, "deadline")
        triage = await member(f)
        aid = next(iter(f.members))
        await f.execute(await initial(f))
        case = await f.service.create_case(
            f.tenant, CaseCreate(operation_key=uuid4(), title="核实范围", incident_ids=[f.iid]), actor=f.actor
        )
        await f.execute(case.allocations[0].initial_task.task_id)
        async with client(f) as api:
            before = await seen(api, aid)
            await f.execute(triage)
            view = (await api.get(f"{ALERTS}/{aid}")).raise_for_status().json()
            assert view["triage"]["id"] == view["facts"]["latest_triage_id"]
            previous_calls, tasks = f.calls.copy(), (await counts(f))[-1]
            result = (
                (await api.post(REVIEW, json=submit(before, disposition="needs_review")))
                .raise_for_status()
                .json()
            )
            assert result["items"][0]["previous_triage_id"] == view["triage"]["id"]
            assert result["items"][0]["facts"]["latest_triage_id"] == view["triage"]["id"]
            assert not (await f.case.check_updates(f.tenant, await f.repo.now()))["submitted"]
            assert await counts(f) == (1, 1, 1, tasks) and f.calls == previous_calls
        updates = await f.tasks.read_updates(f.tenant, "incident", f.iid)
        assert [i["change_kind"] for i in updates["items"]][:2] == ["alert_feedback", "alert_triage"]
        changed = await f.tasks.read_updates(f.tenant, "case", case.primary_case_id)
        refs = [i for i in changed["items"] if i["change_kind"] in {"alert_feedback", "alert_triage"}]
        assert len(refs) == 2 and all(i["impact"] == "reference_changed" and not i["work"] for i in refs)


@pytest.mark.skipif(not PG_PROFILE, reason="requires isolated activity PG")
@pytest.mark.parametrize("mode", ["unavailable", "timeout", "empty", "malformed"])
async def test_review_without_a_triage_answer(monkeypatch, tmp_path, mode):
    async with isolated_activity_pg(monkeypatch) as args:
        f = Flow(*args, "deadline")
        tid = await member(f)
        aid = next(iter(f.members))
        task = dict(await f.repo.task(tid), _claimed_at=await f.repo.now())
        await f.repo.enqueued(tid)
        gateway = Gateway(f, task)
        errors = {
            "unavailable": ConnectionRefusedError(),
            "timeout": TimeoutError(),
            "malformed": ModelCallError(
                {
                    "http_status": 200,
                    "failure_phase": "response_envelope",
                    "response_received": True,
                    "envelope_reason": "json_decode_failed",
                }
            ),
        }
        gateway.complete = AsyncMock(side_effect=errors.get(mode), return_value={"choices": []})
        executor = f.executors["alert_triage"]
        executor.gateway_factory = lambda: gateway
        executor.query = f._empty_query
        policy = SimpleNamespace(receipt_directory=tmp_path, execution_timeout_seconds=60)
        dispatcher = AnalysisDispatcher(f.repo, None, policy, f.executors)
        completion = await dispatcher._run(task)
        await f.repo.finish(completion)
        failed = await f.tasks.read_task(f.tenant, "alert", aid, tid)
        (attempt,) = failed["attempts"]
        assert attempt["outcome"] == ("unknown" if mode == "timeout" else "failed")
        async with client(f) as api:
            command = submit(await seen(api, aid))
            receipt = (await api.post(REVIEW, json=command)).raise_for_status().json()
            assert receipt["items"][0]["previous_triage_id"] is None
            view = (await api.get(f"{ALERTS}/{aid}")).raise_for_status().json()
            assert view["triage"] is None and view["feedback"]["id"] == receipt["items"][0]["feedback_id"]
            assert (await api.post(REVIEW, json=command)).json() == receipt
        after = await f.tasks.read_task(f.tenant, "alert", aid, tid)
        assert after["attempts"] == failed["attempts"] and after["status"] == failed["status"]
        assert await counts(f) == (1, 1, 1, 1)
        gateway.complete.assert_awaited_once()
