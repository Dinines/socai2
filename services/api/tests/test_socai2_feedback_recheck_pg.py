"""Two questions explicitly relying on the same immutable feedback revision."""

import os
from uuid import uuid4

import pytest
from app.socai2.baseline_contracts import Scope
from app.socai2.human_task_contracts import TaskCreate, TaskReference
from app.socai2.human_task_service import HumanTaskService
from app.socai2.investigation_memory_contracts import WriteAnswer
from app.socai2.investigation_war_room_contracts import RecheckBody, RecheckWork
from httpx import ASGITransport, AsyncClient
from investigation_http.adapters.identity import BusinessContext
from investigation_http.adapters.services import CaseBackend
from investigation_http.dependencies import case_service
from investigation_http.main import app
from test_socai2_investigation_task_feedback_pg import linked_task
from test_socai2_manual_questions_pg import manual_case as manual_case  # noqa: PLC0414
from test_socai2_manual_questions_pg import memory
from test_socai2_question_work_pg import _open

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        not os.environ.get("SOCAI2_ACTIVITY_FLOW_PG"),
        reason="isolated PG profile required",
    ),
]


def answer(qid, version):
    return WriteAnswer(
        operation_key=uuid4(),
        question_id=qid,
        expected_version=version,
        verdict="unresolved",
        answer=uuid4().hex,
        change_reason="待核人工说明",
        gaps=["缺少独立观察"],
        next_step="补取原始观察",
        support=[],
        counter=[],
    )


async def test_shared_feedback_local_review(manual_case, monkeypatch):
    flow, other, initial = manual_case
    flow.initial_run = await flow.execute(initial)
    tasks = HumanTaskService(flow.service.sessions)
    first, second, unrelated = [await _open(flow) for _ in range(3)]
    calls = flow.calls.copy()

    async def actions():
        data = await flow.read.read_war_room_actions(
            flow.tenant, flow.cid, actor=flow.actor
        )
        return {q.question_id: q.recheck for q in data.questions}

    monkeypatch.setattr(
        app.state,
        "business_context",
        BusinessContext(flow.tenant, flow.actor.user_id, flow.actor.name),
        raising=False,
    )
    monkeypatch.setitem(
        app.dependency_overrides,
        case_service,
        lambda: CaseBackend(flow.service.sessions),
    )

    async def request(qid, method, suffix, body, status):
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://isolated.local"
        ) as client:
            path = f"/api/v1/socai2/cases/{flow.cid}/war-room/questions/{qid}/rechecks"
            response = await client.request(
                method,
                path + suffix,
                json=body.model_dump(mode="json") if body else None,
            )
        assert response.status_code == status
        if status < 300:
            return RecheckWork.model_validate(response.json())

    async def submit(qid, basis):
        body = RecheckBody(
            operation_key=uuid4(),
            expected_version=basis.question_version,
            expected_scope_revision=basis.scope_revision,
            basis_digest=basis.basis_digest,
        )
        return await request(qid, "POST", "", body, 202)

    async def complete(work, body, status=200):
        return await request(
            work.question_id, "POST", f"/{work.work_id}/answer", body, status
        )

    async def read(work):
        return await request(work.question_id, "GET", f"/{work.work_id}", None, 200)

    for qid in (first, second, unrelated):
        await flow.service.write_investigation_memory(
            flow.tenant, flow.cid, answer(qid, 1), actor=flow.actor
        )
    before = await memory(flow)
    shared = await linked_task(flow, None, uuid4().hex)
    scope = Scope(
        kind="selected_alerts",
        alert_ids=list(flow.members),
        object_keys=[],
        window_start=None,
        window_end=None,
        limitations=[],
    )
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        revision = (await store.case(flow.cid, lock=False))["scope_revision"]
    for qid in (first, second):
        await tasks.write(
            flow.tenant,
            flow.cid,
            TaskCreate(
                operation_key=uuid4(),
                title="核实范围",
                state="completed",
                result_text=uuid4().hex,
                result_scope=scope,
                expected_scope_revision=revision,
                origin_question_id=qid,
                expected_question_version=2,
                assignee_id=flow.actor.user_id,
                source_refs=[
                    TaskReference(type="task_revision", id=shared.current_revision_id)
                ],
            ),
            actor=flow.actor,
        )
        choice = (await actions())[qid]
        assert choice.feedback[0].change == "added"
        work = await submit(qid, choice)
        assert await submit(qid, choice) == work == await read(work)
        body = answer(qid, 2)
        done = await complete(work, body)
        assert done.state == "answered" and done == await read(work) == await complete(
            work, body
        )
    assert not any((await actions()).values())
    reassigned = await linked_task(
        flow, None, shared.current.result_text, existing=shared, assignee=other
    )
    assert not any((await actions()).values())
    changed = await linked_task(
        flow, None, uuid4().hex, existing=reassigned, assignee=other
    )
    choices = await actions()
    assert choices[unrelated] is None
    for qid in (first, second):
        (item,) = choices[qid].feedback
        assert (
            item.change == "changed"
            and item.previous_revision_id == shared.current_revision_id
        )
        assert item.task_revision_id == changed.current_revision_id
    left, right = [await submit(qid, choices[qid]) for qid in (first, second)]
    assert left.work_id != right.work_id
    await complete(left, answer(first, 3))
    assert (await actions())[first] is None
    assert (await read(right)).state == "accepted"
    await linked_task(flow, None, uuid4().hex, existing=changed, assignee=other)
    assert (await read(right)).state == "stale"
    await complete(right, answer(second, 3), 409)
    assert await memory(flow, before.sequence) == before
    assert flow.calls == calls


async def test_late_counterstatement_and_withdrawal(manual_case):
    from app.socai2.baseline_contracts import Actor
    from app.socai2.baseline_store import StoreError
    from app.socai2.human_task_contracts import TaskEdit

    flow, other, initial = manual_case
    flow.initial_run = await flow.execute(initial)
    qid = await _open(flow)
    calls = flow.calls.copy()
    ids = flow.tenant, flow.cid, qid
    await flow.service.write_investigation_memory(
        *ids[:2], answer(qid, 1), actor=flow.actor
    )
    tasks = HumanTaskService(flow.service.sessions)
    colleague = Actor(user_id=other, name=other.hex[:12])
    scope = Scope(
        kind="selected_alerts",
        alert_ids=list(flow.members),
        object_keys=[],
        window_start=None,
        window_end=None,
        limitations=[],
    )
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        revision = (await store.case(flow.cid, lock=False))["scope_revision"]

    async def delegate(actor):
        return (
            await tasks.write(
                *ids[:2],
                TaskCreate(
                    operation_key=uuid4(),
                    title=uuid4().hex,
                    assignee_id=actor.user_id,
                    expected_scope_revision=revision,
                    origin_question_id=qid,
                    expected_question_version=2,
                ),
                actor=actor,
            )
        ).task

    async def respond(task, actor, statement):
        return (
            await tasks.write(
                *ids[:2],
                TaskEdit(
                    operation_key=uuid4(),
                    title=task.current.title,
                    assignee_id=actor.user_id,
                    expected_scope_revision=revision,
                    expected_row_version=task.row_version,
                    state="completed" if statement else "cancelled",
                    result_text=statement,
                    result_scope=scope if statement else None,
                ),
                task_id=task.id,
                actor=actor,
            )
        ).task

    async def actions():
        data = await flow.read.read_war_room_actions(*ids[:2], actor=colleague)
        question = next(q for q in data.questions if q.question_id == qid)
        return question.recheck, {r.task_id: r for r in question.feedback_reviews}

    async def accept():
        basis, _ = await actions()
        body = RecheckBody(
            operation_key=uuid4(),
            expected_version=basis.question_version,
            expected_scope_revision=basis.scope_revision,
            basis_digest=basis.basis_digest,
        )
        return await flow.service.accept_recheck(*ids, body, actor=flow.actor)

    async def complete(work, body):
        return await flow.service.answer_recheck(
            *ids, work.work_id, body, actor=flow.actor
        )

    first, second = await delegate(flow.actor), await delegate(colleague)
    first = await respond(first, flow.actor, "同意")
    work = await accept()
    body = answer(qid, 2)
    done = await complete(work, body)
    second = await respond(second, colleague, "不同意")
    assert await complete(work, body) == done
    basis, rows = await actions()
    assert (
        rows[first.id].checked
        and rows[first.id].answer_sequence == done.answered_sequence
    )
    assert rows[first.id].checked_revision_id == first.current_revision_id
    assert not rows[second.id].checked and rows[second.id].reason == "added"
    assert [c.task_id for c in basis.feedback] == [second.id]
    stale = await accept()
    second = await respond(second, colleague, "不同意，补充依据")
    with pytest.raises(StoreError, match="memory_candidate_stale"):
        await complete(stale, answer(qid, 3))
    await complete(await accept(), answer(qid, 3))
    basis, rows = await actions()
    assert (
        basis is None
        and rows[second.id].checked_revision_id == second.current_revision_id
    )
    revised = await respond(second, colleague, "仍不同意")
    stale = await accept()
    cancelled = await respond(revised, colleague, None)
    with pytest.raises(StoreError, match="memory_candidate_stale"):
        await complete(stale, answer(qid, 4))
    basis, rows = await actions()
    assert basis.feedback[0].change == rows[second.id].reason == "withdrawn"
    assert not rows[second.id].checked
    assert rows[second.id].checked_revision_id == second.current_revision_id
    assert rows[second.id].task_revision_id == cancelled.current_revision_id
    await complete(await accept(), answer(qid, 4))
    basis, rows = await actions()
    assert basis is None and rows[second.id].reason == "withdrawal_checked"
    assert rows[second.id].checked_revision_id == cancelled.current_revision_id
    assert flow.calls == calls
