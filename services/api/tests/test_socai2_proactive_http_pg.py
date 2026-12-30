"""Proactive creation and readback through the external HTTP app on isolated PG."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from app.models import socai2 as m
from app.socai2.proactive_evidence import model_observations
from httpx import ASGITransport, AsyncClient
from investigation_http.adapters.case_investigations import CaseInvestigationBackend
from investigation_http.adapters.identity import BusinessContext
from investigation_http.adapters.services import CaseBackend
from investigation_http.dependencies import (
    case_investigation_history_service,
    case_service,
)
from investigation_http.main import app
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker
from test_socai2_activity_flow_pg import PG_PROFILE, Flow, isolated_activity_pg

CASES = "/api/v1/socai2/cases"
pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(not PG_PROFILE, reason="isolated PG profile required"),
]


@pytest.fixture
async def proactive_http(monkeypatch):
    async with isolated_activity_pg(monkeypatch) as (writer, reader, tenant, actor):
        flow = Flow(writer, reader, tenant, actor, "proactive")
        context = BusinessContext(tenant, actor.user_id, actor.name)
        monkeypatch.setattr(app.state, "business_context", context, raising=False)
        sessions = async_sessionmaker(writer, expire_on_commit=False)
        monkeypatch.setitem(
            app.dependency_overrides, case_service, lambda: CaseBackend(sessions)
        )
        monkeypatch.setitem(
            app.dependency_overrides,
            case_investigation_history_service,
            lambda: CaseInvestigationBackend(sessions),
        )
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://isolated.local"
        ) as client:
            yield flow, client


def proactive_body():
    end = datetime.now(UTC).replace(microsecond=0)
    return {
        "operation_key": str(uuid4()),
        "title": "核查设备活动",
        "goal": "核实指定时段的设备登录记录",
        "object": {"kind": "asset", "device_id": uuid4().hex},
        "time_from": (end - timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
        "time_to": end.isoformat().replace("+00:00", "Z"),
        "human_clue": "值班人员提出核查请求",
    }


async def create_proactive(client, body):
    response = await client.post(CASES + "/proactive", json=body)
    assert response.status_code == 201
    return response.json()


async def read_http(client, path):
    response = await client.get(path)
    assert response.status_code == 200
    return response.json()


async def assert_no_investigation(flow, *, case_only=False):
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        for model, key in (
            (m.AnalysisTasks, m.AnalysisTasks.subject_id),
            (m.Tasks, m.Tasks.case_id),
            (m.Runs, m.Runs.case_id),
        ):
            query = (
                select(func.count())
                .select_from(model)
                .where(model.tenant_id == flow.tenant)
            )
            if case_only:
                query = query.where(key == flow.cid)
            assert await store.db.scalar(query) == 0


async def test_proactive_creation_and_preparation(proactive_http):
    flow, client = proactive_http
    body = proactive_body()
    ordinary = {"operation_key": str(uuid4()), "title": body["title"]}
    rejected = await client.post(CASES, json=ordinary)
    assert rejected.status_code == 422
    assert "alert or incident selection required" in rejected.json()["detail"][0]["msg"]

    receipt = await create_proactive(client, body)
    assert await create_proactive(client, body) == receipt
    assert receipt["origin"] == "proactive" and receipt["status"] == "pending"
    assert receipt["scope_version"] == 1
    scope = receipt["scope"]
    for key, value in body.items():
        if key != "object":
            assert scope[key] == value
    assert scope["object"].items() >= body["object"].items()

    cid = receipt["case_id"]
    flow.cid = UUID(cid)
    page = await read_http(client, CASES)
    assert page["total"] == 1
    (item,) = page["items"]
    assert item["case"]["id"] == cid and item["case"]["title"] == body["title"]
    assert item["member_count"] == item["open_task_count"] == 0
    detail = await read_http(client, f"{CASES}/{cid}")
    assert detail["case"]["id"] == cid and detail["case"]["risk"] is not None
    assert detail["members"] == detail["linked_incidents"] == []
    assert await read_http(client, f"{CASES}/{cid}/preparation") == receipt

    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        for model in (m.Alerts, m.CaseAlerts, m.CaseIncidents):
            query = (
                select(func.count())
                .select_from(model)
                .where(model.tenant_id == flow.tenant)
            )
            assert await store.db.scalar(query) == 0
        query = text(
            "SELECT case_id FROM socai2.case_preparations WHERE tenant_id=:tenant"
        )
        assert (await store.db.scalars(query, {"tenant": flow.tenant})).all() == [
            flow.cid
        ]
    await assert_no_investigation(flow)


async def saved_plan(flow, client):
    plan = await read_http(client, f"{CASES}/{flow.cid}/investigation-plan")
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        query = text(
            "SELECT plan FROM socai2.case_investigation_plans "
            "WHERE tenant_id=:tenant AND case_id=:cid ORDER BY plan_version"
        )
        saved = await store.db.scalars(query, {"tenant": flow.tenant, "cid": flow.cid})
        assert saved.all() == [plan]
    assert plan["case_id"] == str(flow.cid) and plan["plan_version"] == 1
    return plan


@pytest.mark.parametrize("generated", [True, False], ids=["matched", "empty"])
async def test_proactive_plan_before_investigation(
    proactive_http, generated, monkeypatch
):
    from app.socai2 import knowledge_config
    from app.socai2.investigation_plan import prepare_next

    flow, client = proactive_http
    body = proactive_body()
    if generated:
        await flow.add(flow.ports[0], device_uid=body["object"]["device_id"])
        body["time_from"] = (flow.event_time - timedelta(minutes=1)).isoformat()
        body["time_to"] = (flow.event_time + timedelta(minutes=1)).isoformat()

    receipt = await create_proactive(client, body)
    flow.cid = UUID(receipt["case_id"])
    path = f"{CASES}/{flow.cid}"
    pending = await read_http(client, path + "/investigation-plan")
    assert pending["status"] == "pending" and pending["plan_version"] is None
    question = {
        "question": body["goal"],
        "evidence_needed": "设备活动记录",
        "next_step": "核对设备标识与记录时间",
        "refs": ["A1"],
    }
    inputs = []

    async def planner(view):
        inputs.append(view)
        if generated:
            return {"questions": [question], "suggestion": None}
        return None

    monkeypatch.setattr(knowledge_config, "configured", lambda: False)
    lake = SimpleNamespace(profile=SimpleNamespace(scopes=[]))
    result = await prepare_next(flow.service, flow.tenant, planner=planner, lake=lake)
    assert result is not None
    plan = await saved_plan(flow, client)
    assert result.model_dump(mode="json") == plan
    preparation = await read_http(client, path + "/preparation")
    assert plan["scope_version"] == receipt["scope_version"]
    assert plan["status"] == preparation["status"] == "awaiting_confirmation"
    assert plan["goal"] == body["goal"] and plan["questions"]
    (view,) = inputs
    assert view["goal"] == body["goal"]
    assert view["object"] == body["object"]
    assert view["observations"] == model_observations(plan["observations"])
    if generated:
        assert plan["model_status"] == "generated" and question in plan["questions"]
        (hit,) = plan["alerts"]
        assert hit["material_id"] == str(flow.members[UUID(hit["alert_id"])])
        assert hit["paths"] and hit["ref"] == "A1"
        assert hit["ref"] in plan["observations"]
        assert plan["sources"]["alerts"] == "matched"
    else:
        assert plan["model_status"] == "fallback" and plan["gaps"]
        assert plan["alerts"] == [] and plan["sources"]["alerts"] == "empty"
        assert plan["sources"]["logs"] == "unavailable"
        assert plan["sources"]["knowledge"] == "not_queried"
    assert (await read_http(client, path))["members"] == []
    # The matching fixture has a completed alert triage independent of the Case.
    await assert_no_investigation(flow, case_only=generated)


async def test_incident_first_plan_keeps_opening_goal(proactive_http, monkeypatch):
    from app.socai2 import investigation_plan
    from app.socai2.investigation_memory_store import read_memory
    from test_socai2_incident_escalation_pg import diagnosed, manual, request_for

    flow, client = proactive_http
    await diagnosed(flow)
    command = await request_for(flow)
    receipt = await manual(flow, command)
    flow.cid = receipt.allocation.primary_case_id
    (allocation,) = receipt.allocation.allocations
    goal = command.opening_goal
    draft = {
        "question": goal.proposition,
        "next_step": goal.next_step,
        "evidence_needed": "核对成员原始记录",
        "refs": ["A1"],
    }
    inputs = []

    async def generate(service, tenant_id, policy, view, receipt):
        inputs.append(view)
        receipt["execution"] = "returned"
        return {"questions": [draft], "suggestion": None}

    monkeypatch.setattr(investigation_plan, "generate", generate)
    run_id = await flow.execute(allocation.initial_task.task_id)
    (view,) = inputs
    assert view["goal"] == goal.proposition
    assert view["human_next_step"] == goal.next_step
    plan = await saved_plan(flow, client)
    assert plan["status"] == "automatic"
    assert plan["goal"] == goal.proposition
    assert plan["model_status"] == "generated" and draft in plan["questions"]
    assert {UUID(hit["alert_id"]) for hit in plan["alerts"]} == set(flow.members)
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        frozen = (await store.read_context(flow.cid, run_id)).update_context[
            "investigation_plan"
        ]
        assert frozen["goal"] == plan["goal"]
        assert frozen["plan_version"] == plan["plan_version"]
        # Observation aliases are local to the draft, not evidence IDs in C1.
        assert frozen["questions"] == [
            {k: v for k, v in item.items() if k != "refs"} for item in plan["questions"]
        ]
        (question,) = (await read_memory(store, flow.cid)).questions
        assert question.origin.proposition == command.opening_goal.proposition


async def change_once(client, path, plan, **fields):
    command = {
        "operation_key": str(uuid4()),
        "scope_version": plan["scope_version"],
        "plan_version": plan["plan_version"],
        "reason": "按原调查目标核对关联设备",
        **fields,
    }
    first = await client.post(path, json=command)
    assert first.status_code == 200
    replay = await client.post(path, json=command)
    assert replay.status_code == 200 and replay.json() == first.json()
    return first.json()


async def prepare_scope(flow, monkeypatch, suggestion=None, *, lake=None):
    from app.socai2 import knowledge_config
    from app.socai2.investigation_plan import prepare_next

    async def planner(view):
        question = {
            "question": view["goal"],
            "next_step": "逐项核验设备身份",
            "evidence_needed": "设备活动记录",
            "refs": list(view["observations"]),
        }
        return {"questions": [question], "suggestion": suggestion}

    monkeypatch.setattr(knowledge_config, "configured", lambda: False)
    return await prepare_next(
        flow.service,
        flow.tenant,
        planner=planner,
        lake=lake or SimpleNamespace(profile=SimpleNamespace(scopes=[])),
    )


async def assert_no_follow(flow, client, path, expected):
    detail = await read_http(client, path)
    assert len(detail["members"]) == len(expected)
    assert detail["linked_incidents"] == []
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        assert await store.members(flow.cid) == expected
        query = select(m.Incidents.active_case_id).where(
            m.Incidents.tenant_id == flow.tenant, m.Incidents.id == flow.iid
        )
        assert (await store.db.scalars(query)).one() is None


async def test_select_hit_then_accept_scope_suggestion(proactive_http, monkeypatch):
    flow, client = proactive_http
    body = proactive_body()
    other = {"kind": "asset", "device_id": uuid4().hex}
    await flow.add(flow.ports[0], device_uid=body["object"]["device_id"])
    (first,) = flow.members
    await flow.add(flow.ports[1], device_uid=other["device_id"])
    body["time_from"] = (flow.event_time - timedelta(minutes=1)).isoformat()
    body["time_to"] = (flow.event_time + timedelta(minutes=1)).isoformat()
    receipt = await create_proactive(client, body)
    flow.cid = UUID(receipt["case_id"])
    path = f"{CASES}/{flow.cid}"
    await prepare_scope(flow, monkeypatch, other)
    plan = await saved_plan(flow, client)
    assert other.items() <= plan["suggestion"].items()
    (hit,) = plan["alerts"]
    assert (UUID(hit["alert_id"]), UUID(hit["material_id"])) == (
        first,
        flow.members[first],
    )
    before = await read_http(client, path + "/preparation")
    assert before["scope"]["additional_objects"] == []
    assert await prepare_scope(flow, monkeypatch) is None
    await assert_no_follow(flow, client, path, set())
    await assert_no_investigation(flow, case_only=True)

    selected = await change_once(
        client,
        path + "/select-alert",
        plan,
        alert_id=hit["alert_id"],
        material_id=hit["material_id"],
    )
    assert selected["case_id"] == receipt["case_id"]
    for key in ("alert_id", "material_id"):
        assert selected[key] == hit[key]
    assert await saved_plan(flow, client) == plan
    await assert_no_follow(flow, client, path, {first})
    await assert_no_investigation(flow, case_only=True)

    changed = await change_once(client, path + "/scope", plan, accept_suggestion=True)
    assert changed == await read_http(client, path + "/preparation")
    assert changed["scope_version"] == plan["scope_version"] + 1
    assert changed["status"] == "pending" and not changed["increment_authorized"]
    assert changed["scope"]["additional_objects"] == [plan["suggestion"]]
    assert changed["scope"]["object"] == before["scope"]["object"]
    await prepare_scope(flow, monkeypatch)
    revised = await read_http(client, path + "/investigation-plan")
    assert revised["status"] == "awaiting_confirmation"
    assert revised["plan_version"] == plan["plan_version"] + 1
    assert {UUID(row["alert_id"]) for row in revised["alerts"]} == set(flow.members)
    await assert_no_follow(flow, client, path, {first})
    await assert_no_investigation(flow, case_only=True)


async def test_manual_scope_after_first_run_queues_increment(
    proactive_http, monkeypatch
):
    from app.socai2 import investigation_plan
    from test_socai2_incident_escalation_pg import diagnosed, manual, request_for

    async def no_model(*args):
        return None

    monkeypatch.setattr(investigation_plan, "generate", no_model)
    flow, client = proactive_http
    await diagnosed(flow)
    receipt = await manual(flow, await request_for(flow))
    flow.cid = receipt.allocation.primary_case_id
    (allocation,) = receipt.allocation.allocations
    run_id = await flow.execute(allocation.initial_task.task_id)
    plan = await saved_plan(flow, client)
    path = f"{CASES}/{flow.cid}"
    tasks = await flow.task_ids()
    body = proactive_body()
    changed = await change_once(
        client,
        path + "/scope",
        plan,
        **{k: body[k] for k in ("object", "time_from", "time_to")},
    )
    assert changed == await read_http(client, path + "/preparation")
    assert changed["origin"] == "incident" and changed["increment_authorized"]
    assert changed["status"] == "pending" and changed["reason"]
    assert changed["scope"]["goal"] == plan["goal"]
    assert body["object"].items() <= changed["scope"]["object"].items()
    await prepare_scope(flow, monkeypatch)
    ready = await read_http(client, path + "/preparation")
    assert ready["increment_authorized"] and ready["status"] == "started"
    start = await read_http(client, path + "/plan-start")
    assert start["scope_version"] == changed["scope_version"]
    assert start["plan_version"] == plan["plan_version"] + 1
    assert start["state"] == "accepted"
    tid = UUID(start["task_id"])
    assert tid not in tasks
    assert (await flow.repo.task(tid))["intent"] == "rerun"
    assert await prepare_scope(flow, monkeypatch) is None
    assert await flow.task_ids() == {**tasks, tid: "case"}
    _, _, outcome, result = await flow.dispatch(tid)
    assert outcome.outcome == result["status"] == "completed"
    increment = (await read_http(client, path + "/plan-start"))["report"]
    assert increment["run_id"] == str(result["latest_run_id"]) != str(run_id)
    assert [increment["result_id"]] == [str(r["id"]) for r in result["results"]]
    assert increment["plan_version"] == start["plan_version"]
    assert increment["scope_version"] == changed["scope_version"]
    assert increment["delivery"] == "partial" and increment["gaps"]
    assert increment["model_status"] == "no_evidence" and increment["verdict"] is None
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        frozen = (await store.read_context(flow.cid, run_id)).update_context[
            "investigation_plan"
        ]
        assert frozen["plan_version"] == plan["plan_version"]
