"""Direct reply identity from the C1 snapshot through native question confirmation."""

import json
import os
from uuid import uuid4

import pytest
from app.socai2.investigation_context_contracts import SOURCE_MAP_PROTOCOL
from app.socai2.investigation_memory_contracts import OpenHumanQuestion
from app.socai2.investigation_memory_run import read_memory_result
from app.socai2.investigation_reply_context import REPLY_REVIEW
from app.socai2.investigation_reply_contracts import ReplyBody
from app.socai2.investigation_war_room_contracts import ConfirmBody
from test_socai2_activity_flow_pg import Gateway
from test_socai2_investigation_task_feedback_pg import linked_task
from test_socai2_manual_questions_pg import manual_case as manual_case  # noqa: PLC0414
from test_socai2_manual_questions_pg import memory, register
from test_socai2_question_work_pg import _check, _due

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        not os.environ.get("SOCAI2_ACTIVITY_FLOW_PG"),
        reason="isolated PG profile required",
    ),
]


@pytest.mark.parametrize("delegated", [False, True])
async def test_direct_statement_to_original_question(
    manual_case, monkeypatch, delegated
):
    flow, _, initial = manual_case
    await flow.execute(initial)
    registered, _ = await register(
        flow,
        OpenHumanQuestion(operation_key=uuid4(), proposition="记录之间有何联系？"),
    )
    (qid,) = registered.affected_question_ids

    async def reply(body):
        return await flow.service.reply_to_war_room(
            flow.tenant,
            flow.cid,
            ReplyBody(
                operation_key=uuid4(),
                target={"kind": "question", "question_id": qid, "version": 1},
                body=body,
            ),
            actor=flow.actor,
        )

    before, calls = await flow.task_ids(), flow.calls.copy()
    direct = await reply("此时间范围内只核实了其中一次活动。")
    task = await linked_task(flow, qid, direct.body) if delegated else None
    assert await flow.task_ids() == before and flow.calls == calls
    original = Gateway.complete

    async def complete(self, wire, timeout):
        result = await original(self, wire, timeout)
        if (
            wire.get("response_format", {}).get("json_schema", {}).get("name")
            != "investigation_answers"
        ):
            return result
        (q,) = json.loads(wire["messages"][1]["content"])["questions"]
        (statement,) = q["human_statements"]
        assert statement["body"] == direct.body
        message = result["choices"][0]["message"]
        value = json.loads(message["content"])
        (answer,) = value["answers"]
        answer["reply_checks"] = {
            statement["ref"]: {
                "decision": "partial",
                "reason": direct.body,
                "impact": "仅限已核范围，其他活动仍需核查。",
            }
        }
        if delegated:
            (feedback,) = q["task_feedback"]
            assert statement["ref"] != feedback["ref"]
            answer["feedback_checks"] = {
                feedback["ref"]: {
                    "decision": "pending",
                    "reason": feedback["body"],
                    "impact": "相同陈述无法独立证明活动之间存在联系。",
                }
            }
        message["content"] = json.dumps(value)
        return result

    monkeypatch.setattr(Gateway, "complete", complete)
    tid = await _check(flow, qid)
    rid = await flow.execute(tid)
    saved = await flow.read.read_investigation_task_memory(
        flow.tenant, flow.cid, tid, rid
    )
    assert saved.candidate_source and len(saved.calls) == 1
    estimate = saved.decision.final_preflight
    assert estimate.mode == "single" and estimate.calls == 1
    assert estimate.reserved_tokens == sum(estimate.charges)
    assert estimate.source_binding and estimate.reason is None
    assert saved.decision.final_reservation["model_calls"] >= estimate.calls
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        _, c1 = await store.read_context_record(flow.cid, rid)
        assert c1.update_context["question_reply_review"] == REPLY_REVIEW
        _, packet, record = await read_memory_result(
            store, flow.cid, saved.context.artifact_id
        )
        (answer,) = json.loads(record.response["content"])["answers"]
        assert packet.answer_protocol == SOURCE_MAP_PROTOCOL
        assert ("feedback_checks" in answer) == delegated
        (ref,) = answer["reply_checks"]
        raw = {"ref": ref, **answer["reply_checks"][ref]}
        (checked,) = saved.questions[0].reply_checks
        assert raw == checked.model_dump(mode="json")
        (ledger,) = packet.sources[answer["question"]]["human_replies"]
        frozen = c1.update_context["human_replies"][ledger["position"] - 1]["reply"]
        assert frozen == direct.model_dump(mode="json")
        assert ledger["reply_id"] == str(direct.reply_id)
        assert ledger["ref"] == raw["ref"] and ledger["packets"]
        assert raw["ref"] not in record.mapping
        assert (
            str(direct.reply_id) not in record.request["wire"]["messages"][1]["content"]
        )
    preview = await flow.read.read_investigation_candidate(
        flow.tenant, flow.cid, saved.candidate_source, qid
    )
    assert preview.reply_checks == [checked]
    (source,) = preview.reply_sources.values()
    assert source.reply_id == direct.reply_id and source.author_id == flow.actor.user_id
    assert source.question_id == qid and source.version == 1
    assert source.statement_sha256 == ledger["statement_sha256"]
    actions = await flow.read.read_war_room_actions(
        flow.tenant, flow.cid, actor=flow.actor
    )
    (choice,) = actions.questions[0].candidates
    assert "reply_checks" not in choice.model_dump()
    if task:
        (linked,) = choice.feedback_checks
        assert linked.task_revision_id == task.current_revision_id
        assert linked.decision == "pending" and checked.decision == "partial"
    else:
        assert not choice.feedback_checks and not preview.feedback_checks
    before, calls = await flow.task_ids(), flow.calls.copy()
    later = await reply(uuid4().hex)
    assert later.reply_id != direct.reply_id
    if not delegated:
        await _due(flow, 0)
    assert await flow.task_ids() == before and flow.calls == calls
    assert preview == await flow.read.read_investigation_candidate(
        flow.tenant, flow.cid, saved.candidate_source, qid
    )
    receipt = await flow.service.apply_war_room_action(
        flow.tenant,
        flow.cid,
        ConfirmBody(
            operation_key=uuid4(),
            option_id=choice.option_id,
            expected_version=1,
            reason="仅确认已核范围。",
            checks=[],
        ),
        actor=flow.actor,
        question_id=qid,
    )
    (question,) = (await memory(flow)).questions
    assert receipt.sequence == question.current_answer.sequence
    assert (
        question.current_answer.confirmation.result_artifact_id
        == preview.result_artifact_id
    )


async def test_reserved_grouped_delivery_keeps_the_question_unreviewed(
    manual_case, monkeypatch
):
    from collections import defaultdict

    import test_socai2_activity_flow_pg as activity
    from test_socai2_case_group_execution_pg import GroupGateway

    flow, _, initial = manual_case
    await flow.execute(initial)
    for offset in range(1, 4):
        await flow.add(flow.ports[0] + offset, exception=offset == 1)
    before = await flow.task_ids()
    await _due(flow, 1)
    (update,) = (await flow.task_ids()).keys() - before.keys()
    await flow.execute(update)
    registered, _ = await register(
        flow,
        OpenHumanQuestion(
            operation_key=uuid4(), proposition="不同成员的范围有何区别？"
        ),
    )
    (qid,) = registered.affected_question_ids
    direct = await flow.service.reply_to_war_room(
        flow.tenant,
        flow.cid,
        ReplyBody(
            operation_key=uuid4(),
            target={"kind": "question", "question_id": qid, "version": 1},
            body="仅核过当前范围中的一条记录。",
        ),
        actor=flow.actor,
    )
    task = await linked_task(flow, qid, direct.body)
    flow.ordinary, flow.metered = {}, defaultdict(int)
    flow.oversize = {"C3", "C6"}
    monkeypatch.setattr(activity, "Gateway", GroupGateway)
    before = flow.calls["case"]
    tid = await _check(flow, qid)
    rid = await flow.execute(tid)
    saved = await flow.read.read_investigation_task_memory(
        flow.tenant, flow.cid, tid, rid
    )
    assert saved.decision.final_preflight.mode == "grouped"
    assert saved.decision.final_preflight.calls == 3
    assert flow.metered["C6", flow.ordinary["C6"]] == 2
    assert flow.calls["case"] - before == 6
    assert saved.state == "blocked" and saved.reason == "final_model_call_reserved"
    assert not saved.candidate_source and not saved.calls and not saved.questions
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        _, c1 = await store.read_context_record(flow.cid, rid)
        assert c1.update_context["human_replies"][0]["reply"]["reply_id"] == str(
            direct.reply_id
        )
        assert c1.update_context["question_task_origins"][str(task.id)][
            "revision_id"
        ] == str(task.current_revision_id)
    (question,) = (await memory(flow)).questions
    assert not question.current_answer
    actions = await flow.read.read_war_room_actions(
        flow.tenant, flow.cid, actor=flow.actor
    )
    assert not actions.questions[0].candidates
    status = actions.questions[0].investigation
    assert status.state == "blocked" and status.stop_reason == saved.reason
