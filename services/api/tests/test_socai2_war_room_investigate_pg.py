"""Isolated PostgreSQL and the public HTTP surface. Only the model and external lookups are controlled."""

import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from app.models.tenant import Tenant, User
from app.socai2.baseline_contracts import Actor
from app.socai2.case_contracts import CaseCreate
from app.socai2.human_task_service import HumanTaskService
from app.socai2.investigation_memory_contracts import OpenQuestion
from app.socai2.investigation_war_room_options import catalog_choices
from app.socai2.owner_directory import OWNER_PROJECTION_KEY
from httpx import ASGITransport, AsyncClient
from investigation_http.adapters.analysis_submissions import AnalysisSubmissionBackend
from investigation_http.adapters.analysis_tasks import AnalysisTaskBackend
from investigation_http.adapters.identity import BusinessContext
from investigation_http.dependencies import (
    analysis_submission_service,
    analysis_task_service,
    case_service,
    task_service,
)
from investigation_http.main import app
from sqlalchemy import URL, insert
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from test_socai2_activity_flow_pg import PROFILE, Flow, active_policy

PG = os.environ.get("SOCAI2_QUESTION_ACTIONS_PG")


async def _register(client, path):
    options = (await client.get(path + "/actions")).raise_for_status().json()
    receipt = await client.post(
        path + "/questions",
        json={
            "operation_key": str(uuid4()),
            "option_id": options["catalog"][0]["option_id"],
            "proposition": "请核对本案记录之间的关系。",
        },
    )
    qid = receipt.raise_for_status().json()["question_id"]
    return qid


async def _action(client, path, qid):
    options = (await client.get(path + "/actions")).raise_for_status().json()
    return next(q for q in options["questions"] if q["question_id"] == qid)


async def _admit(flow, client, path):
    before = await flow.task_ids()
    calls = dict(flow.calls)
    qid = await _register(client, path)
    pending = await _action(client, path, qid)
    assert pending["can_investigate"] and pending["investigate_reason"] is None
    assert pending["investigation"]["state"] == "pending"
    assert pending["investigation"]["accepted_scope_revision"] is None
    assert await flow.task_ids() == before
    url = f"{path}/questions/{qid}/investigate"
    body = {"operation_key": str(uuid4()), "expected_version": pending["version"]}
    for invalid in (
        {**body, "actor_id": str(uuid4())},
        {**body, "mode": "rerun"},
        {**body, "expected_version": True},
        {**body, "expected_version": 0},
    ):
        assert (await client.post(url, json=invalid)).status_code == 422
    assert (await client.post(url + "?mode=check", json=body)).status_code == 422
    wrong = {**body, "expected_version": pending["version"] + 1}
    stale = await client.post(url, json=wrong)
    assert (
        stale.status_code == 409
        and stale.json()["detail"]["code"] == "memory_version_conflict"
    )
    assert await flow.task_ids() == before
    response = await client.post(url, json=body)
    assert response.status_code == 202
    receipt = response.json()
    assert receipt["subject_type"] == "case" and receipt["subject_id"] == str(flow.cid)
    assert receipt["status"] == "accepted"
    for operation in (body, {**body, "operation_key": str(uuid4())}):
        replay = await client.post(url, json=operation)
        assert replay.status_code == 202 and replay.json() == receipt
    conflict = await client.post(url, json=wrong)
    assert (
        conflict.status_code == 409
        and conflict.json()["detail"]["code"] == "operation_conflict"
    )
    current = await _action(client, path, qid)
    assert (
        not current["can_investigate"]
        and current["investigate_reason"] == "already_accepted"
    )
    accepted = current["investigation"]
    assert accepted["state"] == "accepted" and accepted["task_id"] == receipt["task_id"]
    assert accepted["accepted_question_version"] == pending["version"]
    assert accepted["accepted_scope_revision"] >= 0
    assert all(
        accepted[k] is None
        for k in (
            "run_id",
            "attempt_no",
            "question_version",
            "scope_revision",
            "checked_scope",
            "next_step",
            "stop_reason",
        )
    )
    assert (
        accepted["fields"]
        == accepted["queries"]
        == accepted["gaps"]
        == current["candidates"]
        == []
    )
    detail = (await client.get(receipt["status_url"])).raise_for_status().json()
    assert detail["task_id"] == accepted["task_id"] and detail["source"] == "user"
    assert detail["attempts"] == [] and detail["subject_id"] == str(flow.cid)
    assert flow.calls == calls
    memory = await flow.read.read_investigation_memory(flow.tenant, flow.cid)
    assert (
        next(q for q in memory.questions if str(q.question_id) == qid).current_answer
        is None
    )
    return qid, receipt


async def _verify_execution(flow, client, path, qid, receipt):
    task_id = UUID(receipt["task_id"])
    run_id = await flow.execute(task_id)
    assert run_id != flow.initial_run
    calls = dict(flow.calls)
    saved = await flow.read.read_investigation_task_memory(
        flow.tenant, flow.cid, task_id, run_id
    )
    binding = saved.decision.binding
    assert binding.selection == "first_check" and saved.candidate_source
    assert [q.question_id for q in binding.questions] == [UUID(qid)]
    detail = (await client.get(receipt["status_url"])).raise_for_status().json()
    (attempt,) = detail["attempts"]
    fresh = await _action(client, path, qid)
    checked = fresh["investigation"]
    (option,) = fresh["candidates"]
    assert checked["state"] == "checked"
    assert checked["task_id"] == receipt["task_id"]
    assert checked["attempt_no"] == attempt["attempt_no"]
    assert checked["run_id"] == attempt["run_id"] == option["run_id"] == str(run_id)
    assert (
        checked["question_version"] == binding.questions[0].version == option["version"]
    )
    assert checked["scope_revision"] == binding.scope_revision
    assert (
        checked["gaps"] == option["gaps"]
        and checked["next_step"] == option["next_step"]
    )
    assert checked["fields"] == [item["field"] for item in option["fields"]]
    assert checked["fields"] and set(checked["checked_scope"]["alert_ids"]) == {
        field["alert_id"] for field in checked["fields"]
    }
    prior = await flow.read.read_investigation_memory(flow.tenant, flow.cid)
    assert (
        next(q for q in prior.questions if str(q.question_id) == qid).current_answer
        is None
    )
    assert not option["required_checks"]
    command = {
        "operation_key": str(uuid4()),
        "option_id": option["option_id"],
        "expected_version": fresh["version"],
        "reason": "已复核本次候选的范围及依据。",
        "checks": [],
    }
    url = f"{path}/questions/{qid}/confirm"
    reply = (await client.post(url, json=command)).raise_for_status().json()
    assert reply["question_id"] == qid and reply["sequence"] == prior.sequence + 1
    assert (await client.post(url, json=command)).raise_for_status().json() == reply
    latest = await _action(client, path, qid)
    assert latest["version"] > fresh["version"] and latest["investigation"] is None
    assert not latest["can_investigate"] and not latest["candidates"]
    memory = await flow.read.read_investigation_memory(flow.tenant, flow.cid)
    answer = next(
        q for q in memory.questions if str(q.question_id) == qid
    ).current_answer
    proof = answer.confirmation.first_check
    assert proof.task_id == task_id and proof.attempt_id == binding.attempt_id
    assert proof.run_id == run_id and proof.source_run_id == flow.initial_run
    assert proof.context_artifact_id == binding.context_artifact_id
    assert flow.calls == calls


@asynccontextmanager
async def manual_http_site(
    monkeypatch, tmp_path, *, profile=PG, member="05", with_catalog=False
):
    """Isolated tenant, actual owner directory and unchanged native HTTP application."""
    path = Path(profile).resolve()
    assert path.is_relative_to(PROFILE.parents[1] / ".local/validation")
    url = URL.create("postgresql+asyncpg", **json.loads(path.read_bytes()))
    assert url.host in {"127.0.0.1", "::1", "localhost"}
    assert (
        url.database
        == json.loads((path.parent / "settings.json").read_bytes())["members"][member]
    )
    for key, name in {
        "SOCAI2_ANALYSIS_TASKS_CONFIG_FILE": "analysis-tasks.json",
        "SOCAI2_CASE_ALLOCATION_CONFIG_FILE": "case-allocation.json",
        "SOCAI2_INVESTIGATION_POLICY": "investigation-policy-case-v1.toml",
        "SOCAI2_SUBJECT_RISK_CONFIG_FILE": "subject-risk.json",
        "SOCAI2_INVESTIGATION_MEMORY_PROFILE": "investigation-memory-context.json",
    }.items():
        monkeypatch.setenv(key, str(PROFILE / name))
    active_policy.cache_clear()
    writer, reader = (create_async_engine(url, hide_parameters=True) for _ in range(2))
    tenant, uid, other = uuid4(), uuid4(), uuid4()
    actor = Actor(user_id=uid, name=uid.hex[:12])
    try:
        for key, binding in {
            "SOCAI2_OWNER_DIRECTORY_PROFILE_FILE": {"user_ids": [str(other)]},
            "SOCAI2_WAR_ROOM_ASSIGNEE_PROFILE_FILE": {"user_id": str(uid)},
        }.items():
            target = tmp_path / key
            target.write_text(json.dumps({"tenant_id": str(tenant), **binding}))
            target.chmod(0o600)
            monkeypatch.setenv(key, str(target))
        async with writer.begin() as conn:
            await conn.execute(
                insert(Tenant.__table__).values(
                    id=tenant, name=tenant.hex, slug=tenant.hex
                )
            )
            await conn.execute(
                insert(User.__table__).values(
                    id=uid,
                    tenant_id=tenant,
                    username=actor.name,
                    email=f"{uid.hex}@example.invalid",
                    hashed_password=uuid4().hex,
                    is_active=True,
                )
            )
            await conn.execute(
                insert(User.__table__).values(
                    id=other,
                    tenant_id=tenant,
                    username=other.hex,
                    email=f"{other.hex}@example.invalid",
                    hashed_password=uuid4().hex,
                    is_active=False,
                    preferences={
                        OWNER_PROJECTION_KEY: {
                            "display_name": other.hex,
                            "provider": "spirithub",
                        }
                    },
                )
            )
        flow = Flow(writer, reader, tenant, actor, "exception")
        if with_catalog:
            await flow.baseline()
        else:
            await flow.add(flow.ports[0])
            task = await flow.tasks.submit(
                tenant,
                kind="incident_diagnosis",
                subject_id=flow.iid,
                intent="initial",
                source="ingress",
                operation_key=uuid4(),
            )
            flow.first_incident = await flow.execute(task["task_id"])
            allocation = await flow.service.create_case(
                tenant,
                CaseCreate(
                    operation_key=uuid4(), title=uuid4().hex, incident_ids=[flow.iid]
                ),
                actor=actor,
            )
            flow.cid = allocation.primary_case_id
            flow.initial_task = allocation.allocations[0].initial_task.task_id
        tasks = HumanTaskService(async_sessionmaker(writer, expire_on_commit=False))
        monkeypatch.setitem(app.dependency_overrides, task_service, lambda: tasks)
        submit = AnalysisSubmissionBackend(
            async_sessionmaker(writer, expire_on_commit=False)
        )
        read = AnalysisTaskBackend(async_sessionmaker(reader, expire_on_commit=False))
        monkeypatch.setattr(
            app.state,
            "business_context",
            BusinessContext(tenant, uid, actor.name),
            raising=False,
        )
        monkeypatch.setitem(
            app.dependency_overrides, analysis_submission_service, lambda: submit
        )
        monkeypatch.setitem(
            app.dependency_overrides, analysis_task_service, lambda: read
        )
        monkeypatch.setitem(
            app.dependency_overrides, case_service, lambda: flow.service
        )
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://isolated.local"
        ) as client:
            base = f"/api/v1/socai2/cases/{flow.cid}/war-room"
            yield flow, client, base, other
    finally:
        active_policy.cache_clear()
        await reader.dispose()
        await writer.dispose()


@pytest.mark.asyncio
@pytest.mark.skipif(not PG, reason="requires a dedicated local PG profile")
async def test_registered_direction_to_original_investigation(monkeypatch, tmp_path):
    async with manual_http_site(monkeypatch, tmp_path, with_catalog=True) as site:
        flow, client, base, _ = site
        qid, receipt = await _admit(flow, client, base)
        await _verify_execution(flow, client, base, qid, receipt)


async def _ask_and_delegate(flow, client, base, other):
    actions = (await client.get(base + "/actions")).raise_for_status().json()
    assert not actions["catalog"] and actions["can_open"]
    assert actions["open_reason"] is None and actions["catalog_reason"] == "no_catalog"
    uid = str(flow.actor.user_id)
    assert {a["user_id"] for a in actions["assignees"]} == {uid, str(other)}
    url = base + "/questions"
    body = {"operation_key": str(uuid4()), "proposition": uuid4().hex}
    for fields, status in (
        ({"assignee_id": str(uuid4())}, 404),
        ({"actor_id": str(uuid4())}, 422),
        ({"parent_question_id": str(uuid4())}, 422),
        ({"option_id": str(uuid4())}, 409),
        (
            {
                "expected_parent_version": 1,
                "parent_question_id": str(uuid4()),
                "option_id": str(uuid4()),
            },
            422,
        ),
    ):
        assert (await client.post(url, json=body | fields)).status_code == status
    answer = (await client.post(url, json=body)).raise_for_status().json()
    assert answer["sequence"] == actions["sequence"] + 1
    assert answer["assignment_sequence"] == answer["sequence"] + 1
    qid = answer["question_id"]
    signed = (
        (await client.get(base, params={"sequence": answer["assignment_sequence"]}))
        .raise_for_status()
        .json()
    )
    (q,) = signed["questions"]
    assert q["question_id"] == qid and q["source_kind"] == "manual"
    assert q["opened_by"] == uid == q["current"]["assignee_id"]
    assert q["origin_run_id"] is None and q["origin_option_id"] is None
    assert q["text"] == q["proposition"] == body["proposition"]
    assert [c["kind"] for c in signed["changes"]][-2:] == ["opened", "assigned"]
    assert q["current"]["version"] == q["current"]["assignment_version"] == 1
    response = await client.post(
        f"{url}/{qid}/assign",
        json={
            "operation_key": str(uuid4()),
            "expected_assignment_version": 1,
            "assignee_id": str(other),
        },
    )
    changed = response.raise_for_status().json()
    assert changed["sequence"] == answer["assignment_sequence"] + 1
    assert "assignment_sequence" not in changed
    assert (
        await client.post(url, json=body | {"assignee_id": uid})
    ).raise_for_status().json() == answer
    assert (
        await client.post(url, json=body | {"assignee_id": str(other)})
    ).status_code == 409
    latest = (await client.get(base)).raise_for_status().json()
    (q,) = latest["questions"]
    assert q["current"]["assignee_id"] == str(other) and q["opened_by"] == uid
    assert q["current"]["version"] == 1 and q["current"]["assignment_version"] == 2
    assert q["current"]["answer"] is None
    return q


@pytest.mark.asyncio
@pytest.mark.skipif(not PG, reason="requires a dedicated local PG profile")
async def test_free_question_and_followup(monkeypatch, tmp_path):
    async with manual_http_site(monkeypatch, tmp_path) as site:
        flow, client, base, other = site
        before, calls = await flow.task_ids(), dict(flow.calls)
        q = await _ask_and_delegate(*site)
        body = {
            "operation_key": str(uuid4()),
            "proposition": uuid4().hex,
            "parent_question_id": q["question_id"],
            "expected_parent_version": 1,
            "assignee_id": str(other),
        }
        url = base + "/questions"
        assert (
            await client.post(url, json=body | {"expected_parent_version": 2})
        ).status_code == 409
        assert (
            await client.post(url, json=body | {"expected_parent_version": True})
        ).status_code == 422
        receipt = (await client.post(url, json=body)).raise_for_status().json()
        assert (await client.post(url, json=body)).raise_for_status().json() == receipt
        latest = (await client.get(base)).raise_for_status().json()
        assert len(latest["questions"]) == 2
        child = next(
            x for x in latest["questions"] if x["question_id"] == receipt["question_id"]
        )
        assert child["parent_question_id"] == q["question_id"] != child["question_id"]
        assert child["source_kind"] == "followup" and child["parent_version"] == 1
        assert child["origin_run_id"] is None and child["origin_option_id"] is None
        assert child["current"]["assignee_id"] == str(other)
        assert latest["sequence"] == receipt["assignment_sequence"]
        pending = (await _action(client, base, child["question_id"]))["investigation"]
        assert pending["state"] == "pending" and pending["task_id"] is None
        assert await flow.task_ids() == before and flow.calls == calls


@pytest.mark.asyncio
@pytest.mark.skipif(not PG, reason="requires a dedicated local PG profile")
async def test_prior_question_receipt_and_catalog_answer(monkeypatch, tmp_path):
    async with manual_http_site(monkeypatch, tmp_path, with_catalog=True) as site:
        flow, client, base, _ = site
        before, calls = await flow.task_ids(), dict(flow.calls)
        directory = (await client.get(base + "/actions")).raise_for_status().json()
        option = next(x for x in directory["catalog"] if x["registered_question_ids"])
        assert option["run_id"] == str(flow.initial_run)
        assert any(x["answer"] is not None for x in directory["catalog"])
        assert any(
            x["answer"]
            and x["answer"]["result_id"]
            and x["answer"]["scope"]
            and x["answer"]["answer"]
            for x in directory["catalog"]
        )
        known = flow.original.questions[0]
        assert str(known.question_id) in option["registered_question_ids"]
        option = next(
            x for x in directory["catalog"] if not x["registered_question_ids"]
        )
        catalog = await flow.read.read_investigation_catalog(
            flow.tenant, flow.cid, flow.initial_run
        )
        key = next(
            key
            for key, choice in catalog_choices(catalog)
            if str(choice.option_id) == option["option_id"]
        )
        command = OpenQuestion(
            operation_key=uuid4(),
            run_id=catalog.run_id,
            context_artifact_id=catalog.context_artifact_id,
            question_key=key,
            proposition=uuid4().hex,
        )
        original = await flow.service.write_investigation_memory(
            flow.tenant, flow.cid, command, actor=flow.actor
        )
        old_body = {
            "option_id": option["option_id"],
            "operation_key": str(command.operation_key),
            "proposition": command.proposition,
        }
        restored = (
            (await client.post(base + "/questions", json=old_body))
            .raise_for_status()
            .json()
        )
        assert (
            restored["sequence"] == original.sequence
            and restored["assignment_sequence"] is None
        )
        view = (await client.get(base)).raise_for_status().json()
        assert view["sequence"] == original.sequence
        row = next(
            x for x in view["questions"] if x["question_id"] == restored["question_id"]
        )
        assert (
            row["current"]["assignee_id"] is None
            and not row["current"]["assignment_version"]
        )
        assert (
            row["source_kind"] == "catalog"
            and row["origin_option_id"] == option["option_id"]
        )
        assert await flow.task_ids() == before and flow.calls == calls
