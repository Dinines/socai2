"""Delegation and observation references must never share an evidence namespace."""

import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from app.socai2.baseline_store import StoreError
from app.socai2.investigation_answer_review import prepare_questions, review_answers
from app.socai2.investigation_batch_projection import (
    plan_batches,
    prepare_batch,
    review_batch,
)
from app.socai2.investigation_task_feedback import (
    attach_feedback,
    feedback_for_questions,
    verify_question_additions,
)
from jsonschema import Draft202012Validator
from test_socai2_investigation_answers import context as context  # noqa: PLC0414
from test_socai2_investigation_answers import frozen as frozen  # noqa: PLC0414
from test_socai2_investigation_answers import history as history  # noqa: PLC0414
from test_socai2_investigation_answers import profile as profile  # noqa: PLC0414
from test_socai2_investigation_answers import submission as submission  # noqa: PLC0414
from test_socai2_investigation_batch_projection import response_for, split_context


def selected(context, *, fault=None, limit=None):
    source = context.sources["q1"]
    aliases = {
        m["alert_id"]: m["alert"] for m in context.sources.values() if "alert_id" in m
    }
    task_id, revision_id = str(uuid4()), str(uuid4())
    revision = {
        "case_id": str(context.case_id),
        "id": revision_id,
        "task_id": task_id,
        "revision": 2,
        "completed_by": str(uuid4()),
        "completed_at": context.captured_at.isoformat(),
        "state": "completed",
        "result_scope": dict(source["scope"]),
        "result_text": uuid4().hex,
    }
    if fault == "outside_scope":
        revision["result_scope"]["alert_ids"] = [str(uuid4())]
    original = SimpleNamespace(
        case_id=context.case_id,
        alerts={
            m["alert_id"]: SimpleNamespace(
                material={"id": m["material_id"], "revision": m["revision"]}, objects=[]
            )
            for m in context.sources.values()
            if "alert_id" in m
        },
        tasks={
            task_id: SimpleNamespace(
                task_id=task_id,
                revision=revision,
                usable_feedback=fault != "unusable_feedback",
            )
        },
        citation_roles={f"$.tasks.{task_id}.revision": "human_statement"},
        update_context={
            "question_task_origins": {
                task_id: {
                    "question_id": source["question_id"],
                    "version": source["version"]
                    + int(fault == "other_question_version"),
                    "revision_id": revision_id,
                }
            }
        },
    )
    result = context.model_copy(deep=True)
    rows = feedback_for_questions(original, result.sources, aliases)
    assert rows.keys() == {"q1"}
    packets = attach_feedback(
        result.packets, result.sources, rows, limit or result.profile.max_packet_bytes
    )
    return original, result.model_copy(update={"packets": packets})


def assessment(ref):
    return {
        "ref": ref,
        "decision": "partial",
        "reason": uuid4().hex,
        "impact": uuid4().hex,
    }


@pytest.mark.parametrize(
    "fault",
    ["outside_scope", "other_question_version", "unusable_feedback", "packet_budget"],
)
def test_inapplicable_or_oversize_feedback_does_not_change_legacy_wire(context, fault):
    limit = context.packets[0].bytes_used if fault == "packet_budget" else None
    _, result = selected(context, fault=fault, limit=limit)
    assert prepare_questions(result) == prepare_questions(context)
    (row,) = result.sources["q1"]["task_feedback"]
    assert row.get("deferred_reason", row["reason"]) == fault and not row["packets"]


async def test_only_matching_aliases_and_unmodified_bindings_are_eligible(
    context, submission
):
    mapping, rows = submission
    c1, result = selected(context)
    messages, projected, schema = prepare_questions(result)
    q1, q2 = json.loads(messages[1]["content"])["questions"]
    assert mapping == projected and "task_feedback" not in q2
    (statement,) = q1["task_feedback"]
    ref = statement["ref"]
    assert statement["role"] == "human_statement" and ref not in mapping
    rows[0]["feedback_checks"] = [assessment(ref)]
    rows[1]["feedback_checks"] = []
    Draft202012Validator(schema).validate({"answers": rows})
    reviewed, errors = review_answers(json.dumps({"answers": rows}), result, projected)
    assert not errors and reviewed[0].feedback_checks[0].decision == "partial"
    assert all(item.status == "candidate" for item in reviewed)
    for bad in (
        [],
        [assessment(ref), assessment(ref)],
        [assessment("q2.t1")],
        [assessment(next(iter(mapping)))],
        [{**assessment(ref), "reason": " "}],
    ):
        rows[0]["feedback_checks"] = bad
        reviewed, _ = review_answers(json.dumps({"answers": rows}), result, projected)
        assert [item.status for item in reviewed] == ["rejected", "candidate"]
    result.sources["q1"]["task_feedback"][0]["completed_by"] = str(uuid4())
    with pytest.raises(StoreError, match="memory_candidate_invalid"):
        await verify_question_additions(
            None,
            c1,
            result,
            "q1",
            context.packets[0].view["questions"][0],
            context.sources["q1"],
        )


def test_merge_uses_exactly_one_copy_of_the_review_and_requires_response(context):
    _, result = selected(split_context(context))
    plan = plan_batches(result)
    reviews = {}
    assert any(step.phase == "synthesis" for step in plan.steps)
    for step in plan.steps:
        messages, schema = prepare_batch(result, plan, step, reviews)
        q = json.loads(messages[1]["content"])["question"]
        output = response_for(plan, step)
        if step.phase == "synthesis":
            (item,) = q["task_feedback"]
            assert step.feedback_refs == [item["ref"]]
            assert review_batch(json.dumps(output), plan, step, reviews).issues
            output[step.question]["feedback_checks"] = [assessment(item["ref"])]
        else:
            assert "task_feedback" not in q
        Draft202012Validator(schema).validate(output)
        checked = review_batch(json.dumps(output), plan, step, reviews)
        assert not checked.issues
        if step.phase == "synthesis":
            assert [row.ref for row in checked.feedback_checks] == step.feedback_refs
        reviews[step.number] = checked
