"""Supplement only the missing or disputed checks of a frozen two-question answer."""

import json
from uuid import uuid4

import pytest
from app.socai2.baseline_store import StoreError, digest
from app.socai2.investigation_answer_contracts import MemoryAnalysisRecord
from app.socai2.investigation_answer_review import prepare_questions, review_answers
from app.socai2.investigation_answer_store import analysis_id_for, make_receipt
from app.socai2.investigation_followup import prepare_followup, review_followup
from jsonschema import Draft202012Validator
from test_socai2_investigation_answers import candidate
from test_socai2_investigation_answers import (
    context as context,  # noqa: PLC0414 -- shared synthetic fixtures
)
from test_socai2_investigation_answers import (
    frozen as frozen,  # noqa: PLC0414
)
from test_socai2_investigation_answers import (
    history as history,  # noqa: PLC0414
)
from test_socai2_investigation_answers import (
    profile as profile,  # noqa: PLC0414
)
from test_socai2_investigation_answers import (
    submission as submission,  # noqa: PLC0414
)


def record(context, content):
    messages, mapping, schema = prepare_questions(context)
    questions, issues = review_answers(content, context, mapping)
    analysis_id = analysis_id_for(context.case_id, context.artifact_id)
    wire = {
        "messages": messages,
        "response_format": {"json_schema": {"schema": schema}},
    }
    return MemoryAnalysisRecord(
        receipt=make_receipt(analysis_id, "returned", "current", questions, issues),
        case_id=context.case_id,
        prepared_artifact_id=context.artifact_id,
        run_id=context.run_id,
        sequence=context.sequence,
        actor_id=context.actor_id,
        claimed_at=context.captured_at,
        completed_at=context.captured_at,
        request={"wire": wire, "measurement": {"body_sha256": digest(wire)}},
        mapping=mapping,
        response={
            "execution": "returned",
            "finish_reason": "stop",
            "content": content,
            "error": None,
        },
        questions=questions,
        issues=issues,
    )


@pytest.fixture
def parent(context, submission):
    _, answers = submission
    checks = answers[0]["checks"]
    # Remove the supporting observation and reverse the counterexample on
    # the same material. The other question cites the same original fields.
    checks.remove(next(c for c in checks if c["direction"] == "support"))
    next(c for c in checks if c["direction"] == "counter")["direction"] = "support"
    next(c for c in checks if c["direction"] == "context")["reason"] = (
        f" {uuid4().hex} "
    )
    return record(context, json.dumps({"answers": answers}))


def patch_for(targets):
    (question,) = targets
    checks = {
        ref: {
            "direction": "support" if issue == "missing_check" else "counter",
            "reason": uuid4().hex,
        }
        for ref, issue in targets[question].items()
    }
    return {
        "answers": {
            question: {
                "verdict": "supported",
                "answer": uuid4().hex,
                "change_reason": uuid4().hex,
                "gaps": [],
                "next_step": None,
                "checks": checks,
            }
        }
    }


def test_prompt_hides_previous_decisions_and_schema_requires_only_target_checks(
    context, parent
):
    messages, mapping, schema, targets = prepare_followup(context, parent)
    assert mapping == parent.mapping
    rejected, accepted = parent.questions
    q = rejected.question
    expected = {
        ref: "missing_check" if source["uses"] == ["support"] else "direction_conflict"
        for ref, source in mapping.items()
        if source["question"] == q and source["uses"]
    }
    assert targets == {q: expected} and len(expected) == 2
    content = messages[1]["content"]
    (visible,) = json.loads(content)["questions"]
    assert visible["ref"] == q
    assert not {"answer", "history", "pending", "issues"} & visible.keys()
    assert accepted.answer.answer not in content
    previous = json.loads(parent.response["content"])["answers"][0]
    assert previous["answer"] not in content
    assert all(c["reason"] not in content for c in previous["checks"])
    fields = [f for m in visible["materials"] for f in m["fields"]]
    assert {f["ref"] for f in fields} == {
        ref for ref, field in mapping.items() if field["question"] == q
    }
    assert all("uses" not in f and "direction" not in f for f in fields)
    assert {f["ref"] for f in fields if f["needs_check"]} == set(expected)
    patch = patch_for(targets)
    validator = Draft202012Validator(schema)
    validator.validate(patch)
    row = schema["properties"]["answers"]["properties"][q]
    fields_schema = row["properties"]["checks"]
    assert set(fields_schema["properties"]) == set(expected)
    for obj in (
        schema,
        schema["properties"]["answers"],
        row,
        fields_schema,
        *fields_schema["properties"].values(),
    ):
        assert obj["additionalProperties"] is False
        assert set(obj["properties"]) == set(obj["required"])
    checks = patch["answers"][q]["checks"]
    checks.pop(next(iter(expected)))
    assert not validator.is_valid(patch)


def test_completed_patch_preserves_every_readonly_check_and_other_candidate(
    context, parent
):
    before = parent.model_copy(deep=True)
    *_, targets = prepare_followup(context, parent)
    patch = patch_for(targets)
    reviews, issues, changes = review_followup(
        json.dumps(patch), context, parent, targets
    )
    assert not issues and parent == before
    merged, retained = reviews
    assert retained == before.questions[1]
    q = merged.question
    assert (
        merged.status == "candidate"
        and merged.answer.answer == patch["answers"][q]["answer"]
    )
    original = json.loads(before.response["content"])["answers"][0]
    old = {c["ref"]: c for c in original["checks"]}
    current = {c.ref: c.model_dump() for c in merged.answer.checks}
    for ref in old.keys() - targets[q].keys():
        assert current[ref] == old[ref]
    assert {change.ref: change.issue for change in changes} == targets[q]
    for change in changes:
        assert change.question == q and change.status == "checked"
        assert (change.before.model_dump() if change.before else None) == old.get(
            change.ref
        )
        assert change.after.model_dump() == current[change.ref]


@pytest.mark.parametrize("status", ["disputed", "missing", "invalid"])
def test_unresolved_conflict_never_falls_back_to_an_old_direction(
    context, parent, status
):
    *_, targets = prepare_followup(context, parent)
    patch = patch_for(targets)
    (q,) = targets
    ref = next(k for k, issue in targets[q].items() if issue == "direction_conflict")
    checks = patch["answers"][q]["checks"]
    if status == "disputed":
        checks[ref]["direction"] = "support"
    elif status == "missing":
        del checks[ref]
    else:
        checks[ref]["reason"] = " "
    reviews, _, changes = review_followup(json.dumps(patch), context, parent, targets)
    assert reviews[0].status == "rejected" and reviews[0].answer is None
    assert reviews[1] == parent.questions[1]
    conflict = next(c for c in changes if c.ref == ref)
    assert conflict.before.direction == "support" and conflict.status == status
    if status == "disputed":
        assert conflict.after.direction == "support"
        assert conflict.after.reason == checks[ref]["reason"]
        assert conflict.after.reason != conflict.before.reason
    else:
        assert conflict.after is None


def test_missing_response_keeps_the_other_candidate_and_no_replacement_checks(
    context, parent
):
    *_, targets = prepare_followup(context, parent)
    reviews, issues, changes = review_followup(None, context, parent, targets)
    assert issues and reviews[0].status == "rejected"
    assert reviews[1] == parent.questions[1]
    assert {c.ref: c.issue for c in changes} == targets[reviews[0].question]
    assert all(c.status == "missing" and c.after is None for c in changes)


@pytest.mark.parametrize("other_question", [False, True])
def test_no_new_checks_can_overwrite_readonly_or_other_question_fields(
    context, parent, other_question
):
    *_, targets = prepare_followup(context, parent)
    patch = patch_for(targets)
    (q,) = targets
    extra = next(
        ref
        for ref, source in parent.mapping.items()
        if (source["question"] != q) == other_question and ref not in targets[q]
    )
    patch["answers"][q]["checks"][extra] = {
        "direction": "support",
        "reason": uuid4().hex,
    }
    reviews, _, changes = review_followup(json.dumps(patch), context, parent, targets)
    assert reviews[0].status == "rejected" and "unexpected_check" in reviews[0].issues
    assert reviews[1] == parent.questions[1]
    assert extra not in {change.ref for change in changes}


@pytest.mark.parametrize(
    "fault,reason",
    [
        ("unfinished", "ineligible"),
        ("unknown", "ineligible"),
        ("stale", "ineligible"),
        ("child", "ineligible"),
        ("mapping", "source_mismatch"),
        ("review", "source_mismatch"),
        ("parse", "ineligible"),
        ("mixed_errors", "no_targets"),
        ("complete", "no_targets"),
    ],
)
def test_ineligible_parent_cannot_generate_another_request(
    context, parent, fault, reason
):
    if fault == "unfinished":
        parent = parent.model_copy(update={"completed_at": None})
    elif fault == "unknown":
        parent.response["execution"] = "unknown"
    elif fault == "stale":
        parent = parent.model_copy(
            update={"receipt": parent.receipt.model_copy(update={"freshness": "stale"})}
        )
    elif fault == "child":
        parent = parent.model_copy(update={"parent_analysis_id": uuid4()})
    elif fault == "mapping":
        next(iter(parent.mapping.values()))["material_id"] = str(uuid4())
    elif fault == "review":
        parent.questions[0].issues.clear()
    elif fault == "parse":
        parent = record(context, "{")
    elif fault == "mixed_errors":
        raw = json.loads(parent.response["content"])
        checks = raw["answers"][0]["checks"]
        checks.append(checks[0])
        parent = record(context, json.dumps(raw))
    else:
        good = candidate(parent.questions[0].question, parent.mapping, "supported")
        answers = [good, parent.questions[1].answer.model_dump()]
        parent = record(context, json.dumps({"answers": answers}))
    with pytest.raises(StoreError, match=f"memory_followup_{reason}"):
        prepare_followup(context, parent)


@pytest.mark.parametrize("field", ["answer", "change_reason"])
@pytest.mark.parametrize("foreign", [True, False])
def test_prose_cannot_claim_unassigned_or_foreign_fields(
    context, parent, field, foreign
):
    *_, targets = prepare_followup(context, parent)
    (q,) = targets
    patch = patch_for(targets)
    ref = (
        next(ref for ref, info in parent.mapping.items() if info["question"] != q)
        if foreign
        else f"{q}.m{len(parent.mapping) + 1}.1"
    )
    patch["answers"][q][field] = f"依据{ref}判断"
    reviews, _, changes = review_followup(json.dumps(patch), context, parent, targets)
    assert reviews[0].status == "rejected"
    assert (
        "other_question_reference" if foreign else "unknown_field_reference"
    ) in reviews[0].issues
    assert reviews[1] == parent.questions[1]
    assert all(c.status == "checked" for c in changes)
