"""Check question-local evidence and partial acceptance without a model or database."""

import json
from uuid import UUID, uuid4

import pytest
from app.socai2.investigation_answer_review import prepare_questions, review_answers
from app.socai2.investigation_catalog import build_catalog
from app.socai2.investigation_context_contracts import ContextProfile, PreparedContext
from app.socai2.investigation_context_inputs import Selection
from app.socai2.investigation_context_packets import ContextWork
from jsonschema import Draft202012Validator
from test_socai2_case_material_mirrors import (
    profile as profile,  # noqa: PLC0414 -- shared synthetic fixture
)
from test_socai2_investigation_catalog import (
    frozen as frozen,  # noqa: PLC0414 -- shared synthetic fixture
)
from test_socai2_investigation_context_history import (
    history as history,  # noqa: PLC0414 -- offline history service
)
from test_socai2_investigation_memory import FrozenRun, answer


@pytest.fixture
async def context(history):
    """Two questions about the same alerts. Only the first has a prior judgment."""
    source = history.context
    first = source.questions[0].model_copy(update={"scope": source.scope})
    second = first.model_copy(update={"id": uuid4().hex, "text": uuid4().hex})
    source.questions[:] = [first, second]
    run = FrozenRun(source)
    rows = {str(row["alert_id"]): row for row in run.rows}
    for aid, row in rows.items():
        row["ocsf_json"]["process"].update(
            history.materials[aid]["ocsf_json"]["process"]
        )
    await run.submit(run.question())
    await run.submit(run.question(1))
    pid, name = run.field(), run.field("/ocsf_json/process/name")
    await run.submit(answer(run.state.questions[0], support=[pid], counter=[name]))
    catalog = build_catalog(run.run_id, run.artifact_id, source)
    selections = [
        Selection(q, target)
        for q, target in zip(run.state.questions, catalog.questions, strict=True)
    ]
    settings = ContextProfile(
        max_packet_bytes=65536,
        max_concurrency=2,
        use_history=True,
        observation_paths=[pid.path, name.path, "/raw_json/flags/0/a~1b~0c"],
    )
    work = ContextWork(
        history, history.tenant, run.state, source, selections, rows, settings
    )
    numbers = work.plan(await work.required(), await work.recall())
    for number in numbers:
        work.render(number)
    packets = work.finish(numbers)
    assert len(packets) == 1 and not work.gaps and work.history["items"]
    return PreparedContext(
        artifact_id=uuid4(),
        case_id=source.case_id,
        run_id=run.run_id,
        context_artifact_id=run.artifact_id,
        sequence=run.state.sequence,
        scope_revision=1,
        actor_id=run.actor_id,
        captured_at=source.captured_at,
        profile=settings,
        mode="single",
        coverage="complete",
        sources=work.sources,
        packets=packets,
        gaps=work.gaps,
        history=work.history,
    )


def candidate(question, mapping, verdict):
    checks = []
    for ref, source in mapping.items():
        if source["question"] != question:
            continue
        direction = next(iter(source["uses"]), "context")
        if verdict == "refuted" and source["role"] == "observation":
            direction = "counter"
        checks.append({"ref": ref, "direction": direction, "reason": uuid4().hex})
    return {
        "question": question,
        "verdict": verdict,
        "answer": uuid4().hex,
        "checks": checks,
        "change_reason": uuid4().hex,
        "gaps": [],
        "next_step": None,
    }


@pytest.fixture
def submission(context):
    _, mapping, _ = prepare_questions(context)
    first, second = context.packets[0].view["questions"]
    return mapping, [
        candidate(first["ref"], mapping, "supported"),
        candidate(second["ref"], mapping, "refuted"),
    ]


def test_visible_fields_are_unique_per_question_and_bind_original_evidence(context):
    messages, mapping, schema = prepare_questions(context)
    text = messages[1]["content"]
    questions = json.loads(text)["questions"]
    assert len(questions) == 2
    seen = set()
    for question in questions:
        assert question["history"]
        assert context.sources[question["ref"]]["question_id"] not in text
        for item in question["materials"]:
            for field in item["fields"]:
                ref = field["ref"]
                assert ref not in seen
                seen.add(ref)
                bound = mapping[ref]
                assert bound["question"] == question["ref"]
                assert bound["alert"] == item["alert"]
                original = context.sources[bound["material"]]
                for key in ("alert_id", "material_id", "revision"):
                    assert bound[key] == original[key]
                assert (
                    bound["alert_id"] not in text and bound["material_id"] not in text
                )
                assert field["path"] in original["paths"]
                for key in ("path", "role", "uses"):
                    assert bound[key] == field[key]
    assert seen == set(mapping)
    assert len(seen) == sum(
        len(item["fields"]) for item in context.packets[0].view["materials"]
    )
    assert set(schema["$defs"]["FieldCheck"]["properties"]["ref"]["enum"]) == seen
    rows = [
        candidate(questions[0]["ref"], mapping, "supported"),
        candidate(questions[1]["ref"], mapping, "refuted"),
    ]
    payload = {"answers": rows}
    Draft202012Validator(schema).validate(payload)
    reviews, issues = review_answers(json.dumps(payload), context, mapping)
    assert not issues and len(reviews) == 2
    for review, row in zip(reviews, rows, strict=True):
        assert review.status == "candidate" and not review.issues
        assert review.question_id == UUID(
            context.sources[row["question"]]["question_id"]
        )
        assert review.answer.model_dump() == row


@pytest.mark.parametrize(
    "fault,issue",
    [
        ("cross_question", "other_question_reference"),
        ("reverse", "direction_conflict"),
        ("omit", "missing_check"),
        ("repeat", "duplicate_check"),
        ("history", "unknown_field_reference"),
        ("blank_reason", "invalid_answer"),
        ("duplicate", "duplicate_question"),
        ("absent", "missing_question"),
    ],
)
def test_one_bad_question_keeps_the_other_candidate(context, submission, fault, issue):
    mapping, answers = submission
    first, second = answers
    checks = first["checks"]
    if fault == "cross_question":
        same = mapping[checks[0]["ref"]]
        checks[0]["ref"] = next(
            ref
            for ref, source in mapping.items()
            if source["question"] == second["question"]
            and source["material_id"] == same["material_id"]
            and source["path"] == same["path"]
        )
    elif fault == "reverse":
        next(c for c in checks if c["direction"] == "counter")["direction"] = "support"
    elif fault == "omit":
        checks.pop()
    elif fault == "repeat":
        checks.append(checks[0])
    elif fault == "history":
        key = context.packets[0].view["history"][0]["ref"]
        checks.append({**checks[0], "ref": key, "direction": "support"})
    elif fault == "blank_reason":
        checks[0]["reason"] = "  "
    elif fault == "duplicate":
        answers.append(first)
    else:
        answers.remove(first)
    reviews, _ = review_answers(json.dumps({"answers": answers}), context, mapping)
    rejected, retained = reviews
    assert rejected.question == first["question"] and rejected.status == "rejected"
    assert issue in {reason.partition(":")[0] for reason in rejected.issues}
    assert rejected.answer is None
    assert retained.status == "candidate" and retained.answer.model_dump() == second


def test_source_labels_cannot_be_the_only_decisive_evidence(context, submission):
    mapping, answers = submission
    for check in answers[1]["checks"]:
        role = mapping[check["ref"]]["role"]
        check["direction"] = "counter" if role == "source_label" else "context"
    reviews, _ = review_answers(json.dumps({"answers": answers}), context, mapping)
    assert reviews[0].status == "candidate"
    assert (
        reviews[1].status == "rejected" and "observation_required" in reviews[1].issues
    )


@pytest.mark.parametrize("missing", [None, "gaps", "next_step"])
def test_unresolved_needs_both_gap_and_followup(context, submission, missing):
    mapping, answers = submission
    second = answers[1]
    second.update(verdict="unresolved", gaps=[uuid4().hex], next_step=uuid4().hex)
    for check in second["checks"]:
        check["direction"] = "unknown"
    if missing:
        second[missing] = [] if missing == "gaps" else None
    reviews, _ = review_answers(json.dumps({"answers": answers}), context, mapping)
    assert reviews[0].status == "candidate"
    assert reviews[1].status == ("rejected" if missing else "candidate")
    if missing:
        assert "followup_required" in reviews[1].issues


def test_unparseable_output_has_global_issues_and_no_candidates(context, submission):
    mapping, _ = submission
    reviews, issues = review_answers("{", context, mapping)
    assert "invalid_output" in issues and len(reviews) == 2
    assert all(r.status == "rejected" and r.answer is None for r in reviews)


@pytest.mark.parametrize("field", ["answer", "change_reason", "reason"])
def test_explicit_cross_question_alias_in_text_cannot_evade_check(
    context, submission, field
):
    mapping, rows = submission
    other = rows[1]["checks"][0]["ref"]
    own = rows[0]["checks"][0]["ref"]
    container = rows[0]["checks"][0] if field == "reason" else rows[0]
    container[field] = f"依据{other}。"
    result, issues = review_answers(json.dumps({"answers": rows}), context, mapping)
    assert not issues and "other_question_reference" in result[0].issues
    assert result[1].status == "candidate"
    container[field] = f"依据{own}。"
    result, _ = review_answers(json.dumps({"answers": rows}), context, mapping)
    assert result[0].status == "candidate"
