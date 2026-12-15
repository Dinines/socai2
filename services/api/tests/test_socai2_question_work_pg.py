"""Direct Case acceptance on the isolated activity PG profile, with the existing gateway stub."""

import json
import os
from pathlib import Path
from uuid import uuid4

import pytest
from app.models.socai2 import RunSteps
from app.models.tenant import Tenant, User
from app.socai2.baseline_contracts import Actor
from app.socai2.baseline_store import ACT, F, StoreError
from app.socai2.investigation_memory_contracts import OpenQuestion
from app.socai2.investigation_memory_store import read_memory
from app.socai2.investigation_question_work import question_work, read_work
from app.socai2.investigation_reply_contracts import ReplyBody
from app.socai2.investigation_task_budget import ACTION, operation
from app.socai2.investigation_war_room_contracts import ConfirmBody, OpenBody
from app.socai2.investigation_war_room_options import catalog_key
from sqlalchemy import insert, select
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import create_async_engine
from test_socai2_activity_flow_pg import PROFILE, Flow, active_policy


async def _open(flow, *, legacy=False):
    catalog = await flow.read.read_investigation_catalog(
        flow.tenant, flow.cid, flow.initial_run
    )
    state = await flow.read.read_investigation_memory(flow.tenant, flow.cid)
    key = next(
        x.question_id
        for x in catalog.questions
        if x.role == "business"
        and x.question_id not in {q.origin.question_key for q in state.questions}
    )
    option = catalog_key(flow.cid, flow.initial_run, catalog.context_artifact_id, key)
    body = OpenBody(
        operation_key=uuid4(), option_id=option, proposition="核对本次连接涉及的终端"
    )
    if legacy:
        body = body.model_copy(update={"next_step": "比对原始观察"})
        await flow.service.write_investigation_memory(
            flow.tenant,
            flow.cid,
            OpenQuestion(
                operation_key=body.operation_key,
                run_id=flow.initial_run,
                context_artifact_id=catalog.context_artifact_id,
                question_key=key,
                proposition=body.proposition,
                next_step=body.next_step,
            ),
            actor=flow.actor,
        )

    async def save():
        return await flow.service.apply_war_room_action(
            flow.tenant, flow.cid, body, actor=flow.actor
        )

    opened = await save()
    assert await save() == opened
    return opened.question_id


async def _status(flow):
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        case = await store.case(flow.cid, lock=False)
        return await question_work(store, case, await read_memory(store, flow.cid))


async def _due(flow, count):
    due = (await flow.states())["case"]["next_check_at"]
    result = await flow.case.check_updates(flow.tenant, due)
    assert result["checked"] == 1 and result["submitted"] == count


async def _check(flow, qid, *, key=None, version=1, actor_id=None):
    receipt = await flow.tasks.investigate_question(
        flow.tenant,
        flow.cid,
        qid,
        operation_key=key or uuid4(),
        expected_version=version,
        actor_id=actor_id or flow.actor.user_id,
    )
    assert receipt["status"] == "accepted" and receipt["subject_id"] == flow.cid
    return receipt["task_id"]


async def _admission(flow, *, sibling=False):
    await flow.baseline()
    initial, counts = await flow.task_ids(), flow.calls.copy()
    legacy = await _open(flow, legacy=True)
    old = (await _status(flow))[legacy]
    assert old.can_investigate and not old.pending
    await _due(flow, 0)
    await flow.service.reply_to_war_room(
        flow.tenant,
        flow.cid,
        ReplyBody(
            operation_key=uuid4(),
            target={"kind": "question", "question_id": legacy, "version": 1},
            body="任务归属待核对",
        ),
        actor=flow.actor,
    )
    await _due(flow, 0)
    selected = await _open(flow)
    assert (await _status(flow))[selected].pending
    assert await flow.task_ids() == initial
    key = uuid4()
    tid = await _check(flow, selected, key=key)
    assert await _check(flow, selected, key=key) == tid
    assert await _check(flow, selected) == tid
    for qid, kwargs, code in (
        (legacy, {"key": key}, "operation_key_conflict"),
        (selected, {"key": key, "version": 2}, "operation_key_conflict"),
        (selected, {"key": key, "actor_id": uuid4()}, "operation_key_conflict"),
        (selected, {"version": 2}, "memory_version_conflict"),
    ):
        with pytest.raises(StoreError) as exc:
            await _check(flow, qid, **kwargs)
        assert exc.value.code == code
    await _due(flow, 0)
    waiting = await _open(flow)
    other = await _open(flow) if sibling else None
    await _due(flow, 1)
    before = await _status(flow)
    assert (
        before[waiting].task_id
        and before[waiting].investigate_reason == "already_accepted"
    )
    automatic = await _check(flow, waiting)
    assert automatic == before[waiting].task_id and automatic != tid
    await _due(flow, 0)
    assert (await _status(flow))[legacy].task_id is None
    old_id = await _check(flow, legacy)
    assert (await flow.task_ids()).keys() - initial.keys() == {tid, automatic, old_id}
    assert flow.calls == counts
    for task_id, qid, source in (
        (tid, selected, "user"),
        (automatic, waiting, "periodic"),
        (old_id, legacy, "user"),
    ):
        task = await flow.repo.task(task_id)
        async with flow.read.transaction(flow.tenant, readonly=True) as store:
            work = await read_work(store, flow.cid, task)
            assert work.source == source
            expected = {waiting, other} if other and task_id == automatic else {qid}
            assert {q.question_id for q in work.questions} == expected
    if other:
        assert await _check(flow, other) == automatic
    return tid, selected, automatic, waiting


async def _execution(flow, tid, selected, automatic, waiting):
    from app.socai2.investigation_first_check import read_first_check
    from app.socai2.investigation_memory_run import read_memory_result

    for task_id, qid in ((tid, selected), (automatic, waiting)):
        expected = {
            key
            for key, status in (await _status(flow)).items()
            if status.task_id == task_id
        }
        assert len(expected) == (1 if task_id == tid else 2)
        rid = await flow.execute(task_id)
        async with flow.read.transaction(flow.tenant, readonly=True) as store:
            context_id, context = await store.read_context_record(flow.cid, rid)
            assert "memory_continuations" not in context.update_context
            first = read_first_check(context)
            assert first and first.run_id == rid and first.task_id == task_id
            assert {q.question_id for q in first.questions} == expected
            entry = first.questions[0]
            assert (
                entry.source_run_id == flow.initial_run and entry.blocked_reason is None
            )
            assert entry.target_question_id == entry.source_question_id
        saved = await flow.read.read_investigation_task_memory(
            flow.tenant, flow.cid, task_id, rid
        )
        binding = saved.decision.binding
        assert binding.selection == "first_check"
        assert (
            binding.attempt_id == first.attempt_id
            and binding.context_artifact_id == context_id
        )
        assert {q.question_id for q in binding.questions} == expected
        assert (
            saved.candidate_source
            and {q.question_id for q in saved.questions} == expected
        )
        assert len(saved.calls) == 1 and saved.calls[0].execution == "returned"
        memory = await flow.read.read_investigation_memory(flow.tenant, flow.cid)
        async with flow.read.transaction(flow.tenant, readonly=True) as store:
            _, packet, record = await read_memory_result(
                store, flow.cid, saved.context.artifact_id
            )
            assert packet.mode == "single"
            user = json.loads(record.request["wire"]["messages"][1]["content"])
            sent = {
                packet.sources[q["ref"]]["question_id"]: (q["text"], q["proposition"])
                for q in user["questions"]
            }
            assert sent == {
                str(q.question_id): (q.origin.text, q.origin.proposition)
                for q in memory.questions
                if q.question_id in expected
            }
            assert all(text != proposition for text, proposition in sent.values())
        assert (
            next(q for q in memory.questions if q.question_id == qid).current_answer
            is None
        )
        actions = await flow.read.read_war_room_actions(
            flow.tenant, flow.cid, actor=flow.actor
        )
        question = next(q for q in actions.questions if q.question_id == qid)
        (choice,) = question.candidates
        assert choice.run_id == rid and not choice.required_checks
        body = ConfirmBody(
            operation_key=uuid4(),
            option_id=choice.option_id,
            expected_version=1,
            reason="记录现有范围及缺口",
            checks=[],
        )

        async def confirm(chosen, command):
            return await flow.service.apply_war_room_action(
                flow.tenant, flow.cid, command, actor=flow.actor, question_id=chosen
            )

        with pytest.raises(StoreError) as wrong:
            await confirm(waiting if qid == selected else selected, body)
        assert wrong.value.code == "memory_option_stale"
        receipt = await confirm(qid, body)
        assert await confirm(qid, body) == receipt
        with pytest.raises(StoreError):
            await confirm(qid, body.model_copy(update={"operation_key": uuid4()}))
        memory = await flow.read.read_investigation_memory(flow.tenant, flow.cid)
        answer = next(
            q for q in memory.questions if q.question_id == qid
        ).current_answer
        assert (
            memory.sequence == receipt.sequence
            and answer.confirmation.reason == body.reason
        )
        proof = answer.confirmation.first_check
        assert proof.run_id == rid and proof.source_run_id == flow.initial_run
        assert proof.task_id == task_id and proof.attempt_id == binding.attempt_id
        assert (
            proof.context_artifact_id == context_id
            and proof.material_digest == first.material_digest
        )
        async with flow.read.transaction(flow.tenant, readonly=True) as store:
            steps = RunSteps.__table__
            stage = {
                x["stage_code"]: x
                for x in (
                    await store.db.execute(
                        select(
                            steps.c.stage_code, steps.c.started_at, steps.c.ended_at
                        ).where(
                            *store.where(
                                steps,
                                steps.c.run_id == rid,
                                steps.c.stage_code.in_(["C4.routing", "C6"]),
                            )
                        )
                    )
                ).mappings()
            }
            started = await store.one(
                select(ACT.c.occurred_at).where(
                    *store.where(
                        ACT,
                        ACT.c.subject_case_id == flow.cid,
                        ACT.c.operation_id == operation(rid),
                        ACT.c.action == ACTION,
                    )
                )
            )
            ended = await store.one(
                select(F.c.captured_at).where(
                    *store.where(
                        F,
                        F.c.case_id == flow.cid,
                        F.c.id == answer.confirmation.result_artifact_id,
                    )
                )
            )
            assert (
                stage["C4.routing"]["ended_at"]
                <= started["occurred_at"]
                <= ended["captured_at"]
                <= stage["C6"]["started_at"]
            )
    await _due(flow, 0)


@pytest.mark.asyncio
@pytest.mark.skipif(
    not os.environ.get("SOCAI2_ACTIVITY_FLOW_PG"), reason="isolated PG profile required"
)
async def test_first_question_work(monkeypatch):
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
    tenant, user = uuid4(), uuid4()
    actor = Actor(user_id=user, name=user.hex[:12])
    try:
        async with writer.begin() as conn:
            await conn.execute(
                insert(Tenant.__table__).values(
                    id=tenant, name=tenant.hex, slug=tenant.hex
                )
            )
            await conn.execute(
                insert(User.__table__).values(
                    id=user,
                    tenant_id=tenant,
                    username=actor.name,
                    email=f"{user.hex}@local.invalid",
                    hashed_password=uuid4().hex,
                    is_active=True,
                )
            )
        flow = Flow(writer, reader, tenant, actor, "exception")
        await _execution(flow, *await _admission(flow, sibling=True))
    finally:
        active_policy.cache_clear()
        await reader.dispose()
        await writer.dispose()
