"""Exercise the real HTTP, option resolution and memory writer with isolated stores."""

import json
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4, uuid5

import pytest
from app.socai2 import investigation_assignees as directory
from app.socai2 import investigation_memory_store as memory
from app.socai2 import investigation_war_room_actions as actions
from app.socai2 import investigation_war_room_options as options
from app.socai2.baseline_contracts import Actor
from app.socai2.baseline_store import BaselineStore, StoreError
from app.socai2.case_service import CaseService
from app.socai2.investigation_memory import apply_change
from app.socai2.investigation_memory_contracts import CaseMemory, MemoryChange
from app.socai2.investigation_question_work import QuestionWork
from app.socai2.investigation_war_room_actions import apply_action
from app.socai2.investigation_war_room_contracts import ConfirmBody
from httpx import ASGITransport, AsyncClient
from investigation_http.adapters.identity import BusinessContext
from investigation_http.dependencies import case_service
from investigation_http.main import app
from sqlalchemy.dialects import postgresql
from test_socai2_investigation_confirm import (
    frozen as frozen,  # noqa: PLC0414
)
from test_socai2_investigation_confirm import (
    linked as linked,  # noqa: PLC0414
)
from test_socai2_investigation_confirm import (
    profile as profile,  # noqa: PLC0414
)
from test_socai2_investigation_confirm import (
    run as run,  # noqa: PLC0414
)
from test_socai2_investigation_confirm import (
    setup_candidate,
)

BASE = "/api/v1/socai2/cases/{case_id}/war-room"
PROFILE = "SOCAI2_WAR_ROOM_ASSIGNEE_PROFILE_FILE"
OWNER = "SOCAI2_OWNER_DIRECTORY_PROFILE_FILE"


def test_action_contract_has_only_scoped_operations():
    spec = json.loads(
        (
            Path(__file__).parents[3]
            / "docs/integration/case-war-room-actions.openapi.json"
        ).read_bytes()
    )
    api = app.openapi()
    suffixes = {
        "/actions": "get",
        "/questions": "post",
        "/questions/{question_id}/assign": "post",
        "/questions/{question_id}/confirm": "post",
        "/questions/{question_id}/investigate": "post",
        "/questions/{question_id}/rechecks": "post",
        "/questions/{question_id}/rechecks/{work_id}": "get",
        "/questions/{question_id}/rechecks/{work_id}/answer": "post",
    }
    assert {p: set(ops) for p, ops in spec["paths"].items()} == {
        BASE + suffix: {method} for suffix, method in suffixes.items()
    }
    for path, methods in spec["paths"].items():
        assert api["paths"][path] == methods
        assert all(p["in"] == "path" for o in methods.values() for p in o["parameters"])
    for name, schema in spec["components"]["schemas"].items():
        assert api["components"]["schemas"][name] == schema
    assert not {
        "OpenQuestion",
        "CandidateSource",
        "CandidatePreview",
        "ConfirmCandidate",
    } & set(spec["components"]["schemas"])


def bind_site(monkeypatch, tmp_path, tenant_id, actor_id):
    path = tmp_path / "binding.json"
    path.write_text(json.dumps({"tenant_id": str(tenant_id), "user_id": str(actor_id)}))
    path.chmod(0o600)
    monkeypatch.setenv(PROFILE, str(path))
    return path


@pytest.fixture
async def site(run, monkeypatch, tmp_path):
    history = [await run.submit(run.question())]
    job = await setup_candidate(run, monkeypatch)
    user = BusinessContext(uuid4(), run.actor_id, uuid4().hex)
    run.tenant_id = user.tenant_id
    run.where = BaselineStore.where.__get__(run)
    run.members = AsyncMock(return_value=set(history[0].payload.scope.alert_ids))
    monkeypatch.delenv(OWNER, raising=False)
    bind_site(monkeypatch, tmp_path, user.tenant_id, user.user_id)
    receipts = {}

    async def read(store, case_id, sequence=None, *, on_change=None):
        assert case_id == run.state.case_id
        state = CaseMemory(case_id=case_id)
        for change in history[:sequence]:
            apply_change(state, change)
            if on_change:
                on_change(state, change)
        return state

    async def save(case_id, run_id, artifact_id, payload, **kwargs):
        assert case_id == run.state.case_id and run_id is None
        history.append(MemoryChange.model_validate(payload))

    async def event(case_id, key, actor, action, detail, targets):
        assert actor["user_id"] == str(user.user_id)
        assert (case_id, key, action) not in receipts
        receipts[case_id, key, action] = detail
        return uuid4()

    async def one(query):
        if "runs" in str(query):
            return {"id": run.run_id}
        return {"id": run.actor_id, "username": user.email}

    async def execute(query):
        sql = str(query.compile(dialect=postgresql.dialect()))
        assert "jsonb_array_elements" in sql and "tenant_id" in sql and "case_id" in sql
        source = job.view.source
        schema = options.REVIEW_SCHEMA
        return [
            (
                uuid5(source.analysis_id, schema),
                schema,
                str(source.analysis_id),
                str(job.view.question_id),
                job.view.version,
            )
        ]

    @asynccontextmanager
    async def transaction(tenant_id, *, readonly=False):
        assert tenant_id == run.tenant_id
        yield run

    run.one = one
    run.db = SimpleNamespace(execute=execute)
    run.receipt.side_effect = lambda *args: receipts.get(args)
    run.save_input_artifact.side_effect = save
    run.event.side_effect = event
    monkeypatch.setattr(memory, "read_memory", read)
    monkeypatch.setattr(memory, "append_event",AsyncMock())

    async def no_task_index(store, case, state):
        return {
            q.question_id: QuestionWork(
                False,
                "case_closed"
                if case["handling_status"] == "resolved"
                else "no_pending_input",
            )
            for q in state.questions
        }

    monkeypatch.setattr(actions, "question_work", no_task_index)
    monkeypatch.setattr(actions, "_recheck", AsyncMock(return_value=None))
    monkeypatch.setattr(options, "current_materials_match", job.pointer)
    service = CaseService(None)
    monkeypatch.setattr(service, "transaction", transaction)
    monkeypatch.setattr(app.state, "business_context", user, raising=False)
    monkeypatch.setitem(app.dependency_overrides, case_service, lambda: service)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://isolated.local"
    ) as client:
        yield SimpleNamespace(
            client=client,
            path=BASE.format(case_id=run.state.case_id),
            user=user,
            history=history,
            job=job,
            run=run,
            service=service,
        )


async def read(client, path):
    response = await client.get(path)
    assert response.status_code == 200
    return response.json()


async def commit(site, url, body, kind):
    response = await site.client.post(url, json=body)
    assert response.status_code == 200
    receipt = response.json()
    assert receipt["operation_key"] == body["operation_key"]
    assert receipt["case_id"] == str(site.run.state.case_id)
    n = receipt["sequence"]
    view = await read(site.client, site.path + f"?sequence={n}&since_sequence={n - 1}")
    (change,) = view["changes"]
    assert change["kind"] == kind and change["actor_id"] == str(site.user.user_id)
    assert change["affected_question_ids"] == [receipt["question_id"]]
    return receipt, view


@pytest.mark.parametrize("first", [{}, {"next_step": None}])
async def test_open_direction_only_retains_origin_without_starting_analysis(
    site, monkeypatch, first
):
    client, path = site.client, site.path
    before = await read(client, path)
    actions = await read(client, path + "/actions")
    option = actions["catalog"][0]
    direction = f"  {uuid4().hex}\n{uuid4().hex}  "
    start = AsyncMock()
    for method in (
        "start_case",
        "run_investigation_task_memory",
        "run_investigation_memory",
    ):
        monkeypatch.setattr(site.service, method, start)
    opening = {
        "operation_key": str(uuid4()),
        "option_id": option["option_id"],
        "proposition": direction,
    }
    url = path + "/questions"
    receipt, view = await commit(site, url, opening | first, "opened")
    qid = receipt["question_id"]
    assert receipt["sequence"] == before["sequence"] + 1
    assert receipt["assignment_sequence"] == receipt["sequence"] + 1
    stored = site.history[receipt["sequence"] - 1].payload
    assert stored.proposition == direction and stored.next_step is None
    for snapshot in (view, await read(client, path)):
        q = next(row for row in snapshot["questions"] if row["question_id"] == qid)
        assert q["origin_sequence"] == receipt["sequence"]
        assert q["source_kind"] == "catalog"
        assert q["origin_option_id"] == option["option_id"]
        assert q["origin_run_id"] == option["run_id"]
        assert q["opened_by"] == str(site.user.user_id)
        assert q["text"] == option["text"] and q["proposition"] == direction
        assert q["next_step"] is None and q["current"]["status"] == "unanswered"
        assert q["current"]["answer"] is None and q["action_required"]
    replay = opening if first else opening | {"next_step": None}
    assert (await client.post(url, json=replay)).json() == receipt
    conflict = await client.post(url, json=opening | {"next_step": uuid4().hex})
    assert conflict.status_code == 409
    assert len(site.history) == receipt["assignment_sequence"]
    assert not start.called


async def test_post_then_read_history_and_confirm_original_after_other_changes(
    site, monkeypatch
):
    client, path = site.client, site.path
    actions = await read(client, path + "/actions")
    original = actions["questions"][0]
    qid = original["question_id"]
    (choice,) = original["candidates"]
    assert actions["actor_id"] == str(site.user.user_id)
    assert actions["tenant_id"] == str(site.user.tenant_id)
    assert choice["sequence"] == actions["sequence"] == 1
    assert not choice["required_checks"]
    assert choice["feedback_checks"] == []
    assert all(not f["allowed_findings"] for f in choice["fields"])
    assert not {"source", "context_artifact_id", "analysis_id"} & set(choice)
    assert (await read(client, path))["questions"][0]["current"]["answer"] is None
    assert actions["can_open"] and actions["open_reason"] is None
    assert len(actions["catalog"]) == 3
    assert [qid] in [item["registered_question_ids"] for item in actions["catalog"]]
    opening = {
        "operation_key": str(uuid4()),
        "option_id": actions["catalog"][0]["option_id"],
        "proposition": uuid4().hex,
        "next_step": uuid4().hex,
    }
    opened, view = await commit(site, path + "/questions", opening, "opened")
    new_qid = opened["question_id"]
    other = next(q for q in view["questions"] if q["question_id"] == new_qid)
    assert other["current"]["status"] == "unanswered"
    assert (
        other["proposition"] == opening["proposition"]
        and other["next_step"] == opening["next_step"]
    )
    url = f"{path}/questions/{qid}"
    (self_option,) = actions["assignees"]
    assert self_option == {
        "user_id": str(site.user.user_id),
        "display_name": site.user.email,
    }
    owner = uuid4()
    projection = SimpleNamespace(id=owner, display_name=uuid4().hex)
    scope = SimpleNamespace(tenant_id=site.user.tenant_id)
    monkeypatch.setenv(OWNER, "enabled")
    monkeypatch.setattr(directory.OwnerDirectoryScope, "load", lambda: scope)
    monkeypatch.setattr(
        directory,
        "read_owner_directory",
        AsyncMock(return_value=SimpleNamespace(next_offset=None, items=[projection])),
    )
    assert len((await read(client, path + "/actions"))["assignees"]) == 2
    for n, selected in enumerate([self_option["user_id"], str(owner), None]):
        assignment = {
            "operation_key": str(uuid4()),
            "expected_assignment_version": n,
            "assignee_id": selected,
        }
        assigned, view = await commit(site, url + "/assign", assignment, "assigned")
        current = next(q for q in view["questions"] if q["question_id"] == qid)[
            "current"
        ]
        assert (
            current["assignment_version"] == n + 1
            and current["version"] == original["version"]
        )
        assert current["assignee_id"] == selected and current["answer"] is None
    refreshed = await read(client, path + "/actions")
    by_id = {q["question_id"]: q for q in refreshed["questions"]}
    assert by_id[qid]["candidates"] == [choice]
    assert by_id[new_qid]["candidate_reason"] == "no_candidate"
    confirmation = {
        "operation_key": str(uuid4()),
        "expected_version": choice["version"],
        "option_id": choice["option_id"],
        "reason": uuid4().hex,
        "checks": [],
    }
    wrong = await client.post(f"{path}/questions/{new_qid}/confirm", json=confirmation)
    assert wrong.status_code == 409
    confirmed, view = await commit(site, url + "/confirm", confirmation, "answered")
    assert site.job.pointer.await_args.kwargs == {"lock": True}
    answer = next(q for q in view["questions"] if q["question_id"] == qid)
    assert answer["current"]["answer"] == choice["answer"] and answer["support"]
    assert answer["current"]["version"] == choice["version"] + 1
    assert answer["current"]["assignment_version"] == 3
    assert not (await read(client, path + "/actions"))["questions"][0]["candidates"]
    stale = await client.post(
        url + "/confirm", json={**confirmation, "operation_key": str(uuid4())}
    )
    assert stale.status_code == 409
    site.job.case["handling_status"] = "resolved"
    locked = await read(client, path + "/actions")
    assert locked["read_only_reason"] == "case_closed" and not locked["catalog"]
    assert not locked["can_open"] and locked["open_reason"] == "case_closed"
    assert all(not row["can_assign"] for row in locked["questions"])
    for endpoint, body, receipt in (
        (path + "/questions", opening, opened),
        (url + "/assign", assignment, assigned),
        (url + "/confirm", confirmation, confirmed),
    ):
        assert (await client.post(endpoint, json=body)).json() == receipt
    changed = await client.post(
        url + "/confirm", json={**confirmation, "reason": uuid4().hex}
    )
    assert (
        changed.status_code == 409
        and changed.json()["detail"]["code"] == "operation_key_conflict"
    )
    assert len(site.history) == confirmed["sequence"]


async def test_invalid_selection_actor_scope_and_versions_are_rejected(site):
    client, path = site.client, site.path
    actions = await read(client, path + "/actions")
    original = actions["questions"][0]
    qid = original["question_id"]
    question = f"{path}/questions/{qid}"
    option = original["candidates"][0]
    assert (await client.get(path + "/actions?sequence=1")).status_code == 422
    opening = {
        "operation_key": str(uuid4()),
        "option_id": actions["catalog"][0]["option_id"],
        "proposition": uuid4().hex,
        "next_step": uuid4().hex,
    }
    assignment = {
        "operation_key": str(uuid4()),
        "expected_assignment_version": 0,
        "assignee_id": None,
    }
    confirmation = {
        "operation_key": str(uuid4()),
        "option_id": option["option_id"],
        "expected_version": option["version"],
        "reason": uuid4().hex,
        "checks": [],
    }
    for url, payload, status in (
        (path + "/questions", {**opening, "actor_id": str(uuid4())}, 422),
        (path + "/questions", {**opening, "context_artifact_id": str(uuid4())}, 422),
        (path + "/questions", {**opening, "option_id": str(uuid4())}, 409),
        (path + "/questions", {**opening, "proposition": " "}, 422),
        (path + "/questions", {**opening, "next_step": " "}, 422),
        (path + "/questions", {**opening, "next_step": False}, 422),
        (
            question + "/assign",
            {**assignment, "expected_assignment_version": True},
            422,
        ),
        (question + "/assign", {**assignment, "expected_assignment_version": 1}, 409),
        (question + "/assign", {**assignment, "assignee_id": str(uuid4())}, 404),
        (question + "/confirm", {**confirmation, "source": {}}, 422),
        (question + "/confirm", {**confirmation, "answer": uuid4().hex}, 422),
        (question + "/confirm", {**confirmation, "expected_version": 2}, 409),
        (question + "/confirm?tenant_id=" + str(uuid4()), confirmation, 422),
    ):
        assert (await client.post(url, json=payload)).status_code == status
    assert len(site.history) == 1


async def test_each_new_member_requires_compatible_observation(linked, monkeypatch):
    job = await setup_candidate(linked, monkeypatch)
    option = options.candidate_option(linked.state.case_id, job.view)
    assert len(option.required_checks) == len(linked.checks) > 0
    members = {(c.inflow_sequence, c.alert_id): c.refs for c in option.required_checks}
    for item in option.fields:
        if item.inflow_sequence and item.field.role == "observation":
            assert item.ref in members[item.inflow_sequence, item.field.alert_id]
            assert set(item.allowed_findings) == {"support", "counter", "unrelated"}
    request = job.request
    body = ConfirmBody(
        option_id=option.option_id,
        operation_key=request.operation_key,
        expected_version=option.version,
        reason=request.reason,
        checks=request.checks,
    )
    assert body.checks
    linked.tenant_id = uuid4()
    linked.where = BaselineStore.where.__get__(linked)
    source = job.view.source
    row = (
        uuid5(source.analysis_id, options.REVIEW_SCHEMA),
        options.REVIEW_SCHEMA,
        str(source.analysis_id),
        str(request.question_id),
        request.expected_version,
    )
    linked.db = SimpleNamespace(execute=AsyncMock(return_value=[row]))
    actor = Actor(user_id=uuid4(), name=uuid4().hex)

    async def submit(choice):
        return await apply_action(
            linked, linked.state.case_id, choice, actor, question_id=request.question_id
        )

    other_case = options.candidate_key(
        uuid4(), request.question_id, option.version, source
    )
    with pytest.raises(StoreError, match="memory_option_stale"):
        await submit(body.model_copy(update={"option_id": other_case}))
    with pytest.raises(StoreError, match="memory_candidate_coverage"):
        await submit(body.model_copy(update={"checks": body.checks[:-1]}))
    linked.save_input_artifact.assert_not_awaited()
    await submit(body)
    assert job.saved().payload.confirmation.source == job.view.source


async def test_batch_index_is_bound_to_the_saved_review():
    source, question = uuid4(), uuid4()
    schema = options.RESULT_SCHEMA
    row = (uuid5(source, schema), schema, str(source), str(question), 1)
    db = SimpleNamespace(execute=AsyncMock(return_value=[row]))
    store = BaselineStore(db, uuid4())
    case = uuid4()
    index = await options.candidate_index(store, case, question)
    ((version, bound),) = index[question]
    assert bound.kind == "batch" and bound.analysis_id == source and version == 1
    db.execute.return_value = [(uuid4(), *row[1:])]
    with pytest.raises(StoreError, match="memory_candidate_invalid"):
        await options.candidate_index(store, case)


async def test_explicit_assignee_binding_only(monkeypatch, tmp_path):
    monkeypatch.delenv(OWNER, raising=False)
    monkeypatch.delenv(PROFILE, raising=False)
    tenant, actor = uuid4(), uuid4()
    store = BaselineStore(SimpleNamespace(), tenant)
    store.one = AsyncMock(return_value={"username": uuid4().hex})
    assert await directory.assignees(store, actor) == []
    path = bind_site(monkeypatch, tmp_path, tenant, actor)
    with pytest.raises(StoreError, match="war_room_assignee_binding_mismatch"):
        await directory.assignees(store, uuid4())
    assert (await directory.assignees(store, actor))[0].user_id == actor
    assert await directory.assignees(store, actor, selected=uuid4()) == []
    path.chmod(0o644)
    with pytest.raises(StoreError, match="war_room_assignee_profile_invalid"):
        await directory.assignees(store, actor)


async def test_withdrawal_invalidates_only_one_choice(monkeypatch):
    first, second = uuid4(),uuid4()
    state = SimpleNamespace(case_id=uuid4())
    question = SimpleNamespace(question_id=uuid4(),version=1,pending_revision_sequences=[])
    async def preview(store,case,memory,source,qid,*,lock):
        assert not lock and qid == question.question_id
        if source==first:
            raise StoreError("memory_field_withdrawn")
        return SimpleNamespace(source=source, knowledge_refs=[])
    monkeypatch.setattr(options, "current_candidate",preview)
    monkeypatch.setattr(options, "candidate_option",lambda cid,value:value.source)
    assert await options.candidate_choices(None,None,state,question,[(1,first),(1,second)])==([second],None)
    assert await options.candidate_choices(None,None,state,question,[(1,first)])==([],"candidate_stale")
