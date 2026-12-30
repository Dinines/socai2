"""Delegate from a real question without treating task feedback as a confirmed answer."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
import test_socai2_activity_flow_pg as activity
from app.socai2.baseline_store import digest
from app.socai2.human_task_contracts import TaskCreate, TaskMutation
from investigation_http.main import app
from test_socai2_war_room_investigate_pg import (
    PG,
    _action,
    _ask_and_delegate,
    manual_http_site,
)


def test_human_task_contract_matches_native_http():
    spec = json.loads(
        (
            Path(__file__).resolve().parents[3]
            / "docs/integration/case-human-tasks.openapi.json"
        ).read_bytes()
    )
    native = app.openapi()
    assert spec["paths"] == {
        p: routes
        for p, routes in native["paths"].items()
        if p.startswith("/api/v1/socai2/cases/{case_id}/tasks")
    }
    for name, schema in spec["components"]["schemas"].items():
        assert schema == native["components"]["schemas"][name]


async def _post(client, path, body):
    return (await client.post(path, json=body)).raise_for_status().json()


async def _get(client, path):
    return (await client.get(path)).raise_for_status().json()


async def _ordinary_task(flow, client, url, core):
    old = {**core, "operation_key": str(uuid4())}
    created = await _post(client, url, old)
    task = created["task"]
    assert not task["origin_question_id"] and not task["origin_question_version"]
    payload = TaskCreate(**old).model_dump(
        mode="json", exclude={"origin_question_id", "expected_question_version"}
    )
    legacy = digest(
        {"task_id": task["id"], "actor": str(flow.actor.user_id), "request": payload}
    )
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        saved = await store.receipt(
            flow.cid, UUID(old["operation_key"]), "human_task_created"
        )
        assert saved["request_hash"] == legacy
        original = saved["outcome"]
        original["task"].pop("origin_question_id")
        original["task"].pop("origin_question_version")
        assert TaskMutation.model_validate(original).model_dump(mode="json") == created
    assert await _post(client, url, old | {"origin_question_id": None}) == created
    return task


async def _check_and_confirm(flow, client, base, qid, completed_task):
    url = f"{base}/questions/{qid}"
    receipt = await _post(
        client,
        url + "/investigate",
        {
            "operation_key": str(uuid4()),
            "expected_version": 1,
        },
    )
    sent_refs = []

    class FeedbackGateway(activity.Gateway):
        async def complete(self, wire, timeout):
            response = await super().complete(wire, timeout)
            schema = wire.get("response_format", {}).get("json_schema", {})
            if schema.get("name") != "investigation_answers":
                return response
            questions = json.loads(wire["messages"][1]["content"])["questions"]
            by_question = {q["ref"]: q.get("task_feedback", []) for q in questions}
            message = response["choices"][0]["message"]
            body = json.loads(message["content"])
            for answer in body["answers"]:
                statements = by_question[answer["question"]]
                if not statements:
                    continue
                checks = {}
                for statement in statements:
                    assert statement["body"] == completed_task["current"]["result_text"]
                    ref = statement["ref"]
                    sent_refs.append(ref)
                    checks[ref] = {
                        "decision": "pending",
                        "reason": "委托反馈仍需核对原始观察。",
                        "impact": "保留本题待核状态，未将反馈视作已确认事实。",
                    }
                answer["feedback_checks"] = checks
            message["content"] = json.dumps(body)
            return response

    task_id = UUID(receipt["task_id"])
    with patch.object(activity, "Gateway", FeedbackGateway):
        rid = await flow.execute(task_id)
    (ref,) = sent_refs
    saved = await flow.read.read_investigation_task_memory(
        flow.tenant, flow.cid, task_id, rid
    )
    (review,) = saved.questions
    assert review.question_id == UUID(qid) and review.version == 1
    assert [check.ref for check in review.feedback_checks] == [ref]
    current = await _action(client, base, qid)
    assert current["investigation"]["state"] == "checked"
    (choice,) = current["candidates"]
    assert choice["run_id"] == str(rid)
    (check,) = choice["feedback_checks"]
    assert check["task_id"] == completed_task["id"]
    assert check["task_revision_id"] == completed_task["current_revision_id"]
    assert check["revision"] == completed_task["current"]["revision"]
    assert check["decision"] == "pending"
    await _post(
        client,
        url + "/confirm",
        {
            "operation_key": str(uuid4()),
            "option_id": choice["option_id"],
            "expected_version": 1,
            "reason": uuid4().hex,
            "checks": [],
        },
    )
    (q,) = (await _get(client, base))["questions"]
    assert q["current"]["version"] == 2 and q["current"]["answer"] == choice["answer"]
    assert q["source_kind"] == "manual" and q["origin_run_id"] is None
    assert q["origin_option_id"] is None


@pytest.mark.asyncio
@pytest.mark.skipif(not PG, reason="requires a dedicated local PG profile")
async def test_task_feedback_stays_tied_to_the_delegated_version(monkeypatch, tmp_path):
    async with manual_http_site(monkeypatch, tmp_path) as site:
        flow, client, base, other = site
        question = await _ask_and_delegate(*site)
        parent = base.removesuffix("/war-room")
        url = parent + "/tasks"
        assert (await _get(client, url))["total"] == 0
        async with flow.read.transaction(flow.tenant, readonly=True) as store:
            case = await store.case(flow.cid, lock=False)
            members = await store.members(flow.cid)
        core = {"expected_scope_revision": case["scope_revision"], "title": uuid4().hex}
        before, calls = await flow.task_ids(), dict(flow.calls)
        snapshot = await _get(client, base)
        ordinary = await _ordinary_task(flow, client, url, core)
        qid = question["question_id"]
        origin = {"origin_question_id": qid, "expected_question_version": 1}
        due = datetime.now(UTC) + timedelta(days=1)
        request = core | origin | {
            "operation_key": str(uuid4()),
            "assignee_id": str(other),
            "due_at": due.isoformat(),
        }
        for delta, status in (
            ({"origin_question_id": None}, 422),
            ({"expected_question_version": True}, 422),
            ({"origin_result_id": str(uuid4())}, 422),
            ({"assignee_id": None}, 422),
            ({"origin_question_id": str(uuid4())}, 404),
            ({"assignee_id": str(uuid4())}, 404),
            ({"expected_question_version": 2}, 409),
        ):
            assert (await client.post(url, json=request | delta)).status_code == status
        created = await _post(client, url, request)
        task = created["task"]
        tid = task["id"]
        linked = url + "/" + tid
        assert (
            task["origin_question_id"] == qid and task["origin_question_version"] == 1
        )
        assert await _get(client, linked) == task
        assert await _post(client, url, request) == created
        assert (
            await client.post(url, json=request | {"title": uuid4().hex})
        ).status_code == 409
        # Explicit self-delegation remains possible with no personnel list.
        monkeypatch.delenv("SOCAI2_OWNER_DIRECTORY_PROFILE_FILE")
        monkeypatch.delenv("SOCAI2_WAR_ROOM_ASSIGNEE_PROFILE_FILE")
        assigned = core | {
            "assignee_id": str(flow.actor.user_id),
            "operation_key": str(uuid4()),
            "due_at": (due + timedelta(days=1)).isoformat(),
        }
        another = (await _post(client, url, assigned | origin))["task"]
        assert another["id"] != tid and another["origin_question_id"] == qid
        for item, command in ((task, request), (another, assigned)):
            assert item["origin_question_version"] == 1
            assert item["current"]["assignee_id"] == command["assignee_id"]
            assert datetime.fromisoformat(item["current"]["due_at"]) == datetime.fromisoformat(
                command["due_at"]
            )
        edit = assigned | {
            "operation_key": str(uuid4()),
            "expected_row_version": task["row_version"],
        }
        assert (await client.put(linked, json=edit | origin)).status_code == 422
        updated = (
            (await client.put(linked, json=edit)).raise_for_status().json()["task"]
        )
        assert (
            updated["origin_question_id"] == qid
            and updated["origin_question_version"] == 1
        )
        assert updated["current"]["assignee_id"] == str(flow.actor.user_id)
        assert await _get(client, url + "/" + another["id"]) == another
        feedback = edit | {
            "operation_key": str(uuid4()),
            "expected_row_version": updated["row_version"],
            "state": "completed",
            "result_text": uuid4().hex,
            "result_scope": {
                "kind": "selected_alerts",
                "alert_ids": list(map(str, members)),
                "object_keys": [],
                "window_start": None,
                "window_end": None,
                "limitations": [],
            },
        }
        completed = (await client.put(linked, json=feedback)).raise_for_status().json()
        assert (
            await client.put(linked, json=feedback)
        ).raise_for_status().json() == completed
        assert (
            await client.put(linked, json=feedback | {"operation_key": str(uuid4())})
        ).status_code == 409
        latest = await _get(client, linked)
        assert latest == completed["task"]
        assert (
            latest["origin_question_version"] == 1
            and latest["origin_question_id"] == qid
        )
        assert latest["current"]["result_text"] == feedback["result_text"]
        assert latest["current"]["completed_by"] == str(flow.actor.user_id)
        history = (await _get(client, linked + "/revisions"))["items"]
        assert history == [latest["current"], updated["current"], task["current"]]
        assert (
            await _get(client, linked + "/revisions/" + latest["current_revision_id"])
            == latest["current"]
        )
        items = (await _get(client, url))["items"]
        assert {t["id"] for t in items if t["origin_question_id"] == qid} == {
            tid,
            another["id"],
        }
        assert next(t for t in items if t["id"] == ordinary["id"]) == ordinary
        activities = (await _get(client, parent + "/activities"))["items"]
        assert any(row["action"] == "human_task_created" for row in activities)
        assert any(row["action"] == "human_task_updated" for row in activities)
        assert await _get(client, base) == snapshot
        assert await flow.task_ids() == before and flow.calls == calls
        async with flow.read.transaction(flow.tenant, readonly=True) as store:
            after = await store.case(flow.cid, lock=False)
            assert after["current_assessment_id"] == case["current_assessment_id"]
        await _check_and_confirm(flow, client, base, qid, latest)
        assert (await _get(client, linked))["origin_question_version"] == 1
        assert await _post(client, url, request) == created
        stale = request | {
            "operation_key": str(uuid4()),
            "assignee_id": str(flow.actor.user_id),
        }
        assert (await client.post(url, json=stale)).status_code == 409
