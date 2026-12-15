"""Frozen, question-scoped replies are reviewed independently of task feedback."""

import json
from copy import deepcopy
from uuid import uuid4

import pytest
from app.socai2.baseline_store import StoreError
from app.socai2.investigation_answer_review import prepare_questions, review_answers
from app.socai2.investigation_batch_projection import (
    plan_batches,
    prepare_batch,
    review_batch,
)
from app.socai2.investigation_followup import prepare_followup, review_followup
from app.socai2.investigation_reply_context import REPLY_REVIEW
from app.socai2.investigation_reply_review import reply_refs
from app.socai2.investigation_task_feedback import verify_question_additions
from jsonschema import Draft202012Validator
from test_socai2_investigation_answers import context as context  # noqa: PLC0414
from test_socai2_investigation_answers import frozen as frozen  # noqa: PLC0414
from test_socai2_investigation_answers import history as history  # noqa: PLC0414
from test_socai2_investigation_answers import profile as profile  # noqa: PLC0414
from test_socai2_investigation_answers import submission as submission  # noqa: PLC0414
from test_socai2_investigation_batch_projection import response_for, split_context
from test_socai2_investigation_followup import parent as parent  # noqa: PLC0414
from test_socai2_investigation_followup import patch_for, record
from test_socai2_investigation_reply_context import replies as replies  # noqa: PLC0414
from test_socai2_investigation_reply_context import with_replies
from test_socai2_investigation_task_feedback import assessment


@pytest.fixture
def versioned(context, replies):
    replies.case_id = context.case_id
    replies.update_context["question_reply_review"] = REPLY_REVIEW
    for row in replies.update_context["human_replies"]:
        row["reply"]["case_id"] = str(context.case_id)
    return replies


def test_current_only_in_original_scope_and_actual_budget(context, versioned):
    snapshot = versioned.update_context["human_replies"]
    first = snapshot[0]
    context.sources["q1"]["version"] = first["reply"]["target"]["version"] = 2
    historical = deepcopy(first)
    historical["reply"]["target"]["version"] = 1
    historical["reply"]["reply_id"] = str(uuid4())
    historical["version_status"] = "historical"
    whole = deepcopy(first)
    whole["reply"]["target"] = {"kind": "assessment", "revision": 1}
    whole["reason"] = "assessment"
    snapshot[:0] = [whole, historical]
    prepared = with_replies(context, versioned)
    messages, fields, schema = prepare_questions(prepared)
    q1, q2 = json.loads(messages[1]["content"])["questions"]
    current, past = q1["human_statements"]
    assert current["target"]["version_status"] == "current"
    assert past["target"]["version_status"] == "historical" and "ref" not in past
    assert current["ref"] == "q1.r1" and reply_refs(q2) == ["q2.r1"]
    assert current["ref"] not in fields
    assert "reply_checks" in schema["$defs"]["QuestionAnswer"]["properties"]
    limited = with_replies(context, versioned, context.packets[0].bytes_used)
    assert prepare_questions(limited) == prepare_questions(context)
    for row in limited.sources["q1"]["human_replies"]:
        assert row["deferred"] and not row["packets"] and "ref" not in row


@pytest.mark.asyncio
async def test_only_own_reply_is_reviewed_and_confirmable(
    context, versioned, submission
):
    prepared = with_replies(context, versioned)
    _, mapping, schema = prepare_questions(prepared)
    _, rows = submission
    for item in rows:
        item["reply_checks"] = [assessment(item["question"] + ".r1")]
    Draft202012Validator(schema).validate({"answers": rows})
    valid = json.dumps({"answers": rows})
    reviews, _ = review_answers(valid, prepared, mapping)
    original = reviews[0].reply_checks
    assert [q.status for q in reviews] == ["candidate", "candidate"]
    assert original[0].model_dump() == rows[0]["reply_checks"][0]

    async def bind(checks):
        return await verify_question_additions(
            None,
            versioned,
            prepared,
            "q1",
            context.packets[0].view["questions"][0],
            context.sources["q1"],
            reply_checks=checks,
        )

    tasks, direct = await bind(original)
    assert not tasks and direct.keys() == {"q1.r1"}
    for bad in ([], reviews[1].reply_checks):
        with pytest.raises(StoreError, match="memory_candidate_invalid"):
            await bind(bad)
    prepared.sources["q1"]["human_replies"][0]["reply_id"] = str(uuid4())
    with pytest.raises(StoreError, match="memory_candidate_invalid"):
        await bind(original)
    for bad in (
        [],
        [assessment("q1.r1")] * 2,
        [assessment("q2.r1")],
        [assessment("q1.t1")],
        [assessment(next(iter(mapping)))],
        [dict(assessment("q1.r1"), impact=" ")],
        [dict(assessment("q1.r1"), reason="q2.r1")],
    ):
        rows[0]["reply_checks"] = bad
        reviewed, _ = review_answers(json.dumps({"answers": rows}), prepared, mapping)
        assert [q.status for q in reviewed] == ["rejected", "candidate"]


def test_followup_uses_its_own_reply_decision(context, versioned, parent):
    prepared = with_replies(context, versioned)
    data = json.loads(parent.response["content"])
    for item in data["answers"]:
        item["reply_checks"] = [assessment(item["question"] + ".r1")]
    saved = record(prepared, json.dumps(data))
    messages, _, schema, targets = prepare_followup(prepared, saved)
    (sent,) = json.loads(messages[-1]["content"])["questions"]
    patch = patch_for(targets)
    (target,) = targets
    row = patch["answers"][target]
    reviewed, _, _ = review_followup(json.dumps(patch), prepared, saved, targets)
    assert reviewed[0].status == "rejected" and not reviewed[0].reply_checks
    row["reply_checks"] = [
        {**assessment(reply_refs(sent)[0]), "decision": "not_adopted"}
    ]
    Draft202012Validator(schema).validate(patch)
    reviewed, _, _ = review_followup(json.dumps(patch), prepared, saved, targets)
    assert reviewed[0].status == "candidate"
    assert reviewed[0].reply_checks[0].model_dump() == row["reply_checks"][0]
    assert saved.questions[0].reply_checks[0].decision == "partial"
    assert reviewed[1] == saved.questions[1]


def test_batch_only_reviews_once_in_whole_or_synthesis(context, versioned):
    prepared = with_replies(split_context(context), versioned)
    plan = plan_batches(prepared)
    reviews = {}
    assert any(step.phase == "synthesis" for step in plan.steps)
    for step in plan.steps:
        messages, schema = prepare_batch(prepared, plan, step, reviews)
        question = json.loads(messages[1]["content"])["question"]
        output = response_for(plan, step)
        if step.phase == "packet":
            assert not step.reply_refs
        else:
            assert reply_refs(question) == step.reply_refs == [f"{step.question}.r1"]
            assert review_batch(json.dumps(output), plan, step, reviews).issues
            output[step.question]["reply_checks"] = [assessment(step.reply_refs[0])]
        Draft202012Validator(schema).validate(output)
        checked = review_batch(json.dumps(output), plan, step, reviews)
        assert not checked.issues
        assert [r.ref for r in checked.reply_checks] == step.reply_refs
        reviews[step.number] = checked


def test_no_review_required_for_historical_sibling(context, versioned, submission):
    _, past = versioned.update_context["human_replies"]
    past["reply"]["target"]["version"] = 1
    context.sources["q2"]["version"] = 2
    past["version_status"] = "historical"
    prepared = with_replies(context, versioned)
    _, mapping, schema = prepare_questions(prepared)
    _, rows = submission
    rows[0]["reply_checks"] = [assessment("q1.r1")]
    Draft202012Validator(schema).validate({"answers": rows})
    reviews, _ = review_answers(json.dumps({"answers": rows}), prepared, mapping)
    assert [q.status for q in reviews] == ["candidate", "candidate"]
    assert reviews[0].reply_checks and not reviews[1].reply_checks
    rows[1]["reply_checks"] = [assessment("q2.r1")]
    reviews, _ = review_answers(json.dumps({"answers": rows}), prepared, mapping)
    assert [q.status for q in reviews] == ["candidate", "rejected"]
