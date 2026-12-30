"""Frozen task feedback through C1, a model double and native confirmation."""

import json
import os
from uuid import uuid4

import pytest
from app.socai2.baseline_contracts import Scope
from app.socai2.baseline_store import StoreError, digest
from app.socai2.human_task_contracts import TaskCreate, TaskEdit
from app.socai2.human_task_service import HumanTaskService
from app.socai2.investigation_context_contracts import SOURCE_MAP_PROTOCOL
from app.socai2.investigation_memory_contracts import AssignQuestion, OpenHumanQuestion
from app.socai2.investigation_memory_run import read_memory_result
from app.socai2.investigation_war_room_contracts import ConfirmBody
from httpx import ASGITransport, AsyncClient
from investigation_http.adapters.identity import BusinessContext
from investigation_http.dependencies import case_service, task_service
from investigation_http.main import app
from test_socai2_activity_flow_pg import Gateway
from test_socai2_manual_questions_pg import manual_case as manual_case  # noqa: PLC0414
from test_socai2_manual_questions_pg import memory, register
from test_socai2_question_work_pg import _check

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        not os.environ.get("SOCAI2_ACTIVITY_FLOW_PG"),
        reason="isolated PG profile required",
    ),
]


async def linked_task(flow, qid, text, *, existing=None,assignee=None):
    service = HumanTaskService(flow.service.sessions)
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        case = await store.case(flow.cid, lock=False)
    data = {
        "title": "核实成员范围",
        "expected_scope_revision": case["scope_revision"],
        "assignee_id": assignee or flow.actor.user_id,
    }
    if existing is None:
        created = await service.write(
            flow.tenant,
            flow.cid,
            TaskCreate(
                operation_key=uuid4(),
                origin_question_id=qid,
                expected_question_version=1 if qid else None,
                **data,
            ),
            actor=flow.actor,
        )
        existing = created.task
    scope = Scope(
        kind="selected_alerts",
        alert_ids=list(flow.members),
        object_keys=[],
        window_start=None,
        window_end=None,
        limitations=[],
    )
    done = await service.write(
        flow.tenant,
        flow.cid,
        TaskEdit(
            operation_key=uuid4(),
            expected_row_version=existing.row_version,
            state="completed",
            result_scope=scope,
            result_text=text,
            **data,
        ),
        actor=flow.actor,
        task_id=existing.id,
    )
    return done.task


async def read_feedback(flow, monkeypatch, done, *, stale=False):
    user = BusinessContext(flow.tenant, flow.actor.user_id, flow.actor.name)
    tasks = HumanTaskService(flow.service.sessions)
    monkeypatch.setattr(app.state, "business_context", user, raising=False)
    monkeypatch.setitem(app.dependency_overrides, case_service, lambda: flow.read)
    monkeypatch.setitem(app.dependency_overrides, task_service, lambda: tasks)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://isolated.local"
    ) as client:
        path = f"/api/v1/socai2/cases/{flow.cid}"
        read = await client.get(f"{path}/war-room/actions")
        (question,) = read.raise_for_status().json()["questions"]
        if stale:
            assert question["candidates"] == []
            assert question["candidate_reason"] == "candidate_stale"
            tid, rid = done.id, done.current_revision_id
        else:
            (candidate,) = question["candidates"]
            (source,) = (
                row
                for row in candidate["feedback_checks"]
                if row["task_id"] == str(done.id)
            )
            tid, rid = source["task_id"], source["task_revision_id"]
        detail = await client.get(f"{path}/tasks/{tid}/revisions/{rid}")
        assert detail.raise_for_status().json() == done.current.model_dump(mode="json")
        return question


@pytest.mark.parametrize("mode", ["standard", "supersede", "interrupted", "same_text","reassign_task","added"])
async def test_task_feedback_to_question_candidate(manual_case, monkeypatch, mode):
    flow, other, initial = manual_case
    await flow.execute(initial)
    registered, _ = await register(
        flow,
        OpenHumanQuestion(
            operation_key=uuid4(), proposition="当前记录可支持哪些范围？"
        ),
    )
    (qid,) = registered.affected_question_ids
    calls = flow.calls.copy()
    text = "仅已核实所列成员，其他范围仍未知。"
    done = await linked_task(flow, qid, text)
    tasks = {str(done.id): done}
    if mode == "same_text":
        second = await linked_task(flow, qid, uuid4().hex)
        second = await linked_task(flow, qid, text, existing=second)
        assert second.current.revision != done.current.revision
        tasks[str(second.id)] = second
    ordinary = await linked_task(flow, None, uuid4().hex)
    assert flow.calls == calls and done.current.revision == 2
    assert not (await memory(flow)).questions[0].current_answer
    original, measure = Gateway.complete, Gateway.measure

    async def metered(self, wire, stage):
        self.stage = stage
        return await measure(self, wire, stage)

    async def complete(self, wire, timeout):
        if mode == "interrupted" and self.stage == "C6":
            raise TimeoutError()
        value = await original(self, wire, timeout)
        if (
            wire.get("response_format", {}).get("json_schema", {}).get("name")
            == "investigation_answers"
        ):
            (q,) = json.loads(wire["messages"][1]["content"])["questions"]
            assert len(q["task_feedback"]) == len(tasks)
            assert all(stmt["body"] == text for stmt in q["task_feedback"])
            message = value["choices"][0]["message"]
            result = json.loads(message["content"])
            result["answers"][0]["feedback_checks"] = {
                statement["ref"]: {
                    "decision": "pending",
                    "reason": text,
                    "impact": "限定在声明成员内，仍待核实其他范围。",
                }
                for statement in reversed(q["task_feedback"])
            }
            message["content"] = json.dumps(result)
        return value

    monkeypatch.setattr(Gateway, "measure", metered)
    monkeypatch.setattr(Gateway, "complete", complete)
    task_id = await _check(flow, qid)
    if mode == "interrupted":
        _, _, outcome, result = await flow.dispatch(task_id)
        assert outcome.outcome == "unknown" and result["status"] == "failed"
        run_id = result["latest_run_id"]
    else:
        run_id = await flow.execute(task_id)
    saved = await flow.read.read_investigation_task_memory(
        flow.tenant, flow.cid, task_id, run_id
    )
    assert saved.candidate_source and len(saved.calls) == 1
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        _, c1 = await store.read_context_record(flow.cid, run_id)
        links = c1.update_context["question_task_origins"]
        assert links.keys() == tasks.keys() and str(ordinary.id) in c1.tasks
        _, packet, record = await read_memory_result(
            store, flow.cid, saved.context.artifact_id
        )
        wire = record.request["wire"]["messages"][1]["content"]
        (question,) = json.loads(wire)["questions"]
        for statement in question["task_feedback"]:
            assert statement["body"] == text and statement["role"] == "human_statement"
            assert statement["scope"]["alerts"] == [question["materials"][0]["alert"]]
        for private in (
            *tasks,
            *(t.current_revision_id for t in tasks.values()),
            flow.actor.user_id,
            ordinary.current.result_text,
        ):
            assert str(private) not in wire
        bindings = packet.sources[question["ref"]]["task_feedback"]
        by_ref = {b["ref"]: tasks[b["task_id"]] for b in bindings}
        assert len(by_ref) == len(tasks)
        for binding in bindings:
            current = by_ref[binding["ref"]]
            assert binding["revision_id"] == str(current.current_revision_id)
            assert binding["completed_by"] == str(flow.actor.user_id)
            assert (
                binding["revision"] == current.current.revision
                and binding["completed_at"]
            )
            assert binding["materials"].keys() == set(map(str, flow.members))
        assert packet.answer_protocol == SOURCE_MAP_PROTOCOL
        reply = json.loads(record.response["content"])["answers"][0]
        assert "reply_checks" not in reply
        by_key = reply["feedback_checks"]
        refs = [item["ref"] for item in question["task_feedback"]]
        assert list(by_key) == list(reversed(refs))
        raw = [{"ref": ref, **by_key[ref]} for ref in refs]
        checks = saved.questions[0].feedback_checks
        assert [c.model_dump(mode="json") for c in checks] == raw
    before = await memory(flow)
    calls = flow.calls.copy()
    preview = await flow.read.read_investigation_candidate(
        flow.tenant, flow.cid, saved.candidate_source, qid
    )
    assert preview.feedback_checks == checks
    actions = await flow.read.read_war_room_actions(
        flow.tenant, flow.cid, actor=flow.actor
    )
    (choice,) = actions.questions[0].candidates
    assert preview.feedback_sources.keys() == by_ref.keys()
    expected = []
    for item in raw:
        task = by_ref[item["ref"]]
        source = preview.feedback_sources[item["ref"]]
        assert source.task_id == task.id
        assert source.task_revision_id == task.current_revision_id
        assert source.revision == task.current.revision
        expected.append(
            {
                "task_id": str(task.id),
                "task_revision_id": str(task.current_revision_id),
                "revision": task.current.revision,
                **{k: item[k] for k in ("decision", "reason", "impact")},
            }
        )
    for task in tasks.values():
        question = await read_feedback(flow, monkeypatch, task)
        assert question["question_id"] == str(qid)
        assert question["version"] == preview.version == choice.version
        assert question["candidates"] == [choice.model_dump(mode="json")]
        assert question["candidates"][0]["feedback_checks"] == expected
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        _, _, after = await read_memory_result(
            store, flow.cid, saved.context.artifact_id
        )
        assert digest(after.response) == digest(record.response)
        assert after.receipt == record.receipt
    assert (await memory(flow)) == before and flow.calls == calls
    if mode == "standard":
        await flow.service.write_investigation_memory(
            flow.tenant,
            flow.cid,
            AssignQuestion(
                operation_key=uuid4(),
                question_id=qid,
                expected_assignment_version=question["assignment_version"],
                assignee_id=other,
            ),
            actor=flow.actor,
        )
        changed = await read_feedback(flow, monkeypatch, done)
        assert changed["assignee_id"] == str(other)
        assert changed["version"] == question["version"]
        assert changed["candidates"] == question["candidates"]
    command = ConfirmBody(
        operation_key=uuid4(),
        option_id=choice.option_id,
        expected_version=1,
        reason="核对原题的观察及反馈范围",
        checks=[],
    )
    if mode=="reassign_task":
        from types import SimpleNamespace
        from unittest.mock import AsyncMock

        from app.socai2 import human_task_service

        monkeypatch.setattr(human_task_service,"assignees",AsyncMock(return_value=[SimpleNamespace(user_id=other)]))
        assigned = await linked_task(flow,qid,text,existing=done,assignee=other)
        assert assigned.current_revision_id!=done.current_revision_id
        assert assigned.current.completed_at==done.current.completed_at
        assert (await read_feedback(flow, monkeypatch, done))["candidates"]==question["candidates"]
    if mode == "added":
        new = await linked_task(flow, qid, uuid4().hex)
        pending = await read_feedback(flow, monkeypatch, done, stale=True)
        (change,) = pending["recheck"]["feedback"]
        assert change["change"] == "added" and change["task_id"] == str(new.id)
        with pytest.raises(StoreError, match="memory_candidate_stale"):
            await flow.service.apply_war_room_action(
                flow.tenant, flow.cid, command, actor=flow.actor, question_id=qid
            )
        assert not (await memory(flow)).questions[0].current_answer
        assert flow.calls == calls
        return
    if mode == "supersede":
        await linked_task(flow, qid, uuid4().hex, existing=done)
        pending = await read_feedback(flow, monkeypatch, done, stale=True)
        assert pending["recheck"]["feedback"][0]["previous_revision_id"] == str(done.current_revision_id)
        with pytest.raises(StoreError) as err:
            await flow.read.read_investigation_candidate(
                flow.tenant, flow.cid, saved.candidate_source, qid
            )
        assert err.value.code == "memory_candidate_stale"
        with pytest.raises(StoreError):
            await flow.service.apply_war_room_action(
                flow.tenant,
                flow.cid,
                command,
                actor=flow.actor,
                question_id=qid,
            )
        assert not (await memory(flow)).questions[0].current_answer
        return
    receipt = await flow.service.apply_war_room_action(
        flow.tenant,
        flow.cid,
        command,
        actor=flow.actor,
        question_id=qid,
    )
    (q,) = (await memory(flow)).questions
    assert receipt.sequence == q.current_answer.sequence
    assert (
        q.current_answer.confirmation.result_artifact_id == preview.result_artifact_id
    )

    if mode == "standard":
        assert (await flow.read.read_war_room_actions(
            flow.tenant, flow.cid, actor=flow.actor
        )).questions[0].recheck is None
        revised = await linked_task(flow, qid, uuid4().hex, existing=done)
        actions = await flow.read.read_war_room_actions(flow.tenant, flow.cid, actor=flow.actor)
        check = actions.questions[0].recheck
        assert check.question_version == q.version and check.answer_sequence == receipt.sequence
        assert check.feedback[0].task_revision_id == revised.current_revision_id
