"""Manual question, origin and assignment on the existing isolated Case PG profile."""

import json
import os
from pathlib import Path
from uuid import uuid4

import pytest
from app.models.tenant import Tenant, User
from app.socai2.baseline_contracts import Actor
from app.socai2.baseline_store import R, StoreError
from app.socai2.case_contracts import CaseCreate
from app.socai2.case_update_scanner import follow_current
from app.socai2.investigation_first_check import read_first_check
from app.socai2.investigation_memory_contracts import (
    AssignQuestion,
    OpenHumanQuestion,
    OpenQuestion,
)
from app.socai2.investigation_memory_run import read_memory_result
from app.socai2.investigation_memory_store import open_human_question
from app.socai2.investigation_war_room_contracts import ConfirmBody
from app.socai2.investigation_war_room_options import current_catalog
from sqlalchemy import insert, select
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import create_async_engine
from test_socai2_activity_flow_pg import PROFILE, Flow, active_policy
from test_socai2_question_work_pg import _check, _due, _status

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        not os.environ.get("SOCAI2_ACTIVITY_FLOW_PG"),
        reason="isolated PG profile required",
    ),
]


@pytest.fixture
async def manual_case(monkeypatch):
    path = Path(os.environ["SOCAI2_ACTIVITY_FLOW_PG"]).resolve()
    assert path.is_relative_to(PROFILE.parents[1] / ".local/validation")
    url = URL.create("postgresql+asyncpg", **json.loads(path.read_text()))
    assert url.host in {"127.0.0.1", "::1", "localhost"}
    for variable, name in {
        "SOCAI2_ANALYSIS_TASKS_CONFIG_FILE": "analysis-tasks.json",
        "SOCAI2_CASE_ALLOCATION_CONFIG_FILE": "case-allocation.json",
        "SOCAI2_INVESTIGATION_POLICY": "investigation-policy-case-v1.toml",
        "SOCAI2_SUBJECT_RISK_CONFIG_FILE": "subject-risk.json",
        "SOCAI2_INVESTIGATION_MEMORY_PROFILE": "investigation-memory-context.json",
    }.items():
        monkeypatch.setenv(variable, str(PROFILE / name))
    active_policy.cache_clear()
    writer, reader = (create_async_engine(url, hide_parameters=True) for _ in range(2))
    tenant, user, other = uuid4(), uuid4(), uuid4()
    actor = Actor(user_id=user, name=user.hex[:12])
    try:
        async with writer.begin() as conn:
            await conn.execute(
                insert(Tenant.__table__).values(
                    id=tenant, name=tenant.hex, slug=tenant.hex
                )
            )
            for uid in (user, other):
                await conn.execute(
                    insert(User.__table__).values(
                        id=uid,
                        tenant_id=tenant,
                        username=uid.hex[:12],
                        email=f"{uid.hex}@local.invalid",
                        hashed_password=uuid4().hex,
                        is_active=True,
                    )
                )
        flow = Flow(writer, reader, tenant, actor, "exception")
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
        receipt = await flow.service.create_case(
            tenant,
            CaseCreate(
                operation_key=uuid4(), title="网络活动核实", incident_ids=[flow.iid]
            ),
            actor=actor,
        )
        flow.cid = receipt.primary_case_id
        yield flow, other, receipt.allocations[0].initial_task.task_id
    finally:
        active_policy.cache_clear()
        await reader.dispose()
        await writer.dispose()


async def register(flow, command):
    async with flow.service.transaction(flow.tenant) as store:
        return await open_human_question(store, flow.cid, command, flow.actor)


async def memory(flow, sequence=None):
    return await flow.read.read_investigation_memory(
        flow.tenant, flow.cid, sequence=sequence
    )


async def test_registration_without_catalog(manual_case):
    flow, other, initial = manual_case
    tasks, calls = await flow.task_ids(), flow.calls.copy()
    question = OpenHumanQuestion(
        operation_key=uuid4(), proposition="哪些终端建立了连接？"
    )
    with pytest.raises(StoreError) as unavailable:
        await register(flow, question.model_copy(update={"assignee_id": uuid4()}))
    assert unavailable.value.code == "memory_assignee_not_found"
    assert (await memory(flow)).sequence == 0
    registered, assigned = await register(flow, question)
    assert registered.sequence == 1 and assigned == 2
    state = await memory(flow)
    (q,) = state.questions
    assert q.origin.text == q.origin.proposition == question.proposition
    assert q.origin.actor_id == flow.actor.user_id == q.assignee_id
    assert q.origin.source_kind == "manual" and q.next_step is None
    assert (
        q.origin.run_id
        is q.origin.scope
        is q.origin.context_artifact_id
        is q.origin.source_path
        is None
    )
    assert state.sequence == assigned and q.version == q.assignment_version == 1
    assert (await _status(flow))[q.question_id].pending
    await flow.service.write_investigation_memory(
        flow.tenant,
        flow.cid,
        AssignQuestion(
            operation_key=uuid4(),
            question_id=q.question_id,
            expected_assignment_version=1,
            assignee_id=other,
        ),
        actor=flow.actor,
    )
    assert await register(
        flow, question.model_copy(update={"assignee_id": flow.actor.user_id})
    ) == (registered, assigned)
    with pytest.raises(StoreError) as different:
        await register(flow, question.model_copy(update={"assignee_id": other}))
    assert different.value.code == "operation_key_conflict"
    current = (await memory(flow)).questions[0]
    assert (
        current.assignee_id == other
        and current.assignment_version == 2
        and current.version == 1
    )
    assert (await memory(flow, assigned)).questions[0].assignee_id == flow.actor.user_id
    follow = OpenHumanQuestion(
        operation_key=uuid4(),
        proposition="哪些连接没有成功？",
        parent_question_id=q.question_id,
        expected_parent_version=1,
        assignee_id=other,
    )
    with pytest.raises(StoreError) as conflict:
        await register(flow, follow.model_copy(update={"expected_parent_version": 2}))
    assert conflict.value.code == "memory_version_conflict"
    second, assigned_two = await register(flow, follow)
    parent, child = (await memory(flow)).questions
    assert child.origin.source_kind == "followup" and child.origin.run_id is None
    assert child.origin.parent_question_id == parent.question_id != child.question_id
    assert child.origin.parent_version == 1 and not child.current_answer
    assert child.assignee_id == other and child.origin.actor_id == flow.actor.user_id
    assert second.sequence == 4 and assigned_two == 5
    assert await flow.task_ids() == tasks and flow.calls == calls

    rid = await flow.execute(initial)
    catalog = await flow.read.read_investigation_catalog(flow.tenant, flow.cid, rid)
    source = next(x for x in catalog.questions if x.role == "business")
    old = OpenQuestion(
        operation_key=uuid4(),
        run_id=rid,
        context_artifact_id=catalog.context_artifact_id,
        question_key=source.question_id,
        proposition="哪些字段来自原始观察？",
    )
    saved = await flow.service.write_investigation_memory(
        flow.tenant, flow.cid, old, actor=flow.actor
    )
    assert (
        await flow.service.write_investigation_memory(
            flow.tenant, flow.cid, old, actor=flow.actor
        )
        == saved
    )
    assert (await memory(flow)).questions[-1].assignment_version == 0
    first = OpenHumanQuestion(
        **old.model_copy(
            update={"operation_key": uuid4(), "proposition": "连接源地址是什么？"}
        ).model_dump()
    )
    a, _ = await register(flow, first)
    b, _ = await register(
        flow,
        first.model_copy(
            update={"operation_key": uuid4(), "proposition": "目标端口有哪些？"}
        ),
    )
    assert a.affected_question_ids != b.affected_question_ids
    with pytest.raises(StoreError) as duplicate:
        await register(flow, first.model_copy(update={"operation_key": uuid4()}))
    assert duplicate.value.code == "memory_question_exists"


async def execute_manual(flow, tid, qid, command):
    before = await memory(flow)
    rid = await flow.execute(tid)
    state = await memory(flow)
    q = next(q for q in state.questions if q.question_id == qid)
    assert state.sequence == before.sequence and q.current_answer is None
    assert q.origin.run_id == rid and q.origin.scope is not None
    assert q.origin.operation_key == command.operation_key
    public = await flow.read.read_investigation_catalog(flow.tenant, flow.cid, rid)
    assert len(public.questions) == 6 and str(qid) not in {
        item.question_id for item in public.questions
    }
    saved = await flow.read.read_investigation_task_memory(
        flow.tenant, flow.cid, tid, rid
    )
    assert [item.question_id for item in saved.questions] == [qid]
    assert len(saved.calls) == 1 and saved.candidate_source is not None
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        cid, context = await store.read_context_record(flow.cid, rid)
        plan = read_first_check(context)
        assert (
            cid == q.origin.context_artifact_id
            and plan.run_id == rid
            and plan.task_id == tid
        )
        (item,) = plan.questions
        assert item.question_id == qid and item.source_run_id is None
        assert item.source_question_id is None and item.target_question_id == str(qid)
        assert item.target_question_path == q.origin.source_path
        _, packet, record = await read_memory_result(
            store, flow.cid, saved.context.artifact_id
        )
        (sent,) = json.loads(record.request["wire"]["messages"][1]["content"])[
            "questions"
        ]
        assert packet.sources[sent["ref"]]["question_id"] == str(qid)
        assert sent["proposition"] == command.proposition
    return rid


async def test_manual_and_followup_investigation(manual_case):
    flow, _, initial = manual_case
    command = OpenHumanQuestion(
        operation_key=uuid4(), proposition="哪些终端建立了连接？"
    )
    registered, _ = await register(flow, command)
    (qid,) = registered.affected_question_ids
    await flow.execute(initial)
    assert (await memory(flow)).questions[0].origin.run_id is None
    tid = await _check(flow, qid)
    await _due(flow, 0)
    rid = await execute_manual(flow, tid, qid, command)
    actions = await flow.read.read_war_room_actions(
        flow.tenant, flow.cid, actor=flow.actor
    )
    (choice,) = actions.questions[0].candidates
    assert choice.run_id == rid
    receipt = await flow.service.apply_war_room_action(
        flow.tenant,
        flow.cid,
        ConfirmBody(
            operation_key=uuid4(),
            option_id=choice.option_id,
            expected_version=1,
            reason="保留现有材料能核对的范围",
            checks=[],
        ),
        actor=flow.actor,
        question_id=qid,
    )
    (parent,) = (await memory(flow)).questions
    assert parent.current_answer.sequence == receipt.sequence
    assert parent.current_answer.confirmation.run_id == rid
    assert parent.current_answer.confirmation.first_check.source_run_id is None
    follow = OpenHumanQuestion(
        operation_key=uuid4(),
        proposition="哪些目标端口存在不同的连接结果？",
        parent_question_id=qid,
        expected_parent_version=parent.version,
    )
    new, _ = await register(flow, follow)
    (child,) = new.affected_question_ids
    await _due(flow, 1)
    task = (await _status(flow))[child].task_id
    assert task and await _check(flow, child) == task
    await execute_manual(flow, task, child, follow)
    await _due(flow, 0)
    earlier, current = (await memory(flow)).questions
    assert earlier.current_answer == parent.current_answer
    assert (
        current.question_id == child
        and current.origin.parent_version == earlier.version
    )
    before = await flow.task_ids()
    await flow.add(flow.ports[0], exception=True)
    await _due(flow, 1)
    added = (await flow.task_ids()).keys() - before.keys()
    (continued,) = [
        identity
        for identity in added
        if (await flow.repo.task(identity))["subject_type"] == "case"
    ]
    changed = await memory(flow)
    assert {q.question_id for q in changed.questions} == {qid, child}
    assert all(q.pending_inflow_sequences for q in changed.questions)
    assert changed.questions[0].previous_answer_sequences == [receipt.sequence]
    assert (await memory(flow, receipt.sequence)).questions[
        0
    ].current_answer == parent.current_answer
    next_run = await flow.execute(continued)
    saved = await flow.read.read_investigation_task_memory(
        flow.tenant, flow.cid, continued, next_run
    )
    assert saved.decision.binding.selection == "pending"
    assert {item.question_id for item in saved.questions} == {qid, child}
    assert len(saved.calls) == 1
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        _, packet, record = await read_memory_result(
            store, flow.cid, saved.context.artifact_id
        )
        sent = json.loads(record.request["wire"]["messages"][1]["content"])["questions"]
        assert {
            packet.sources[item["ref"]]["question_id"]: item["proposition"]
            for item in sent
        } == {str(qid): command.proposition, str(child): follow.proposition}
    await _due(flow, 0)


@pytest.mark.parametrize("outdated", [False, True])
async def test_direct_investigation_before_catalog(manual_case, outdated):
    flow, _, initial = manual_case
    if outdated:
        await flow.execute(initial)
        await flow.add(flow.ports[0], exception=True)
        await follow_current(flow.case, flow.tenant, flow.cid, automatic=True)
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        case = await store.case(flow.cid, lock=False)
        runs = (
            (
                await store.db.execute(
                    select(R.c.id).where(
                        *store.where(R, R.c.case_id == flow.cid, R.c.kind == "baseline")
                    )
                )
            )
            .scalars()
            .all()
        )
        assert len(runs) == int(outdated)
        assert (
            await current_catalog(store, flow.cid, case["scope_revision"], lock=False)
            is None
        )
    command = OpenHumanQuestion(operation_key=uuid4(), proposition="连接涉及哪些对端？")
    registered, _ = await register(flow, command)
    (qid,) = registered.affected_question_ids
    tid = await _check(flow, qid)
    assert tid != initial and await _check(flow, qid) == tid
    await execute_manual(flow, tid, qid, command)
    if not outdated:
        assert (await flow.repo.task(initial))["state"] == "accepted"
    await _due(flow, 0)
