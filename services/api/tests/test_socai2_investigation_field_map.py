"""Verify the frozen single-question protocol without a live model."""

import json
from copy import deepcopy
from uuid import uuid4

import pytest
from app.socai2.baseline_store import StoreError, encoded
from app.socai2.investigation_answer_review import prepare_questions, review_answers
from app.socai2.investigation_context_contracts import (
    FIELD_MAP_PROTOCOL,
    SOURCE_MAP_PROTOCOL,
    PreparedContext,
    answer_protocol_for,
)
from app.socai2.investigation_followup import prepare_followup, review_followup
from jsonschema import Draft202012Validator
from pydantic import ValidationError
from test_socai2_investigation_answers import context as context  # noqa: PLC0414
from test_socai2_investigation_answers import frozen as frozen  # noqa: PLC0414
from test_socai2_investigation_answers import history as history  # noqa: PLC0414
from test_socai2_investigation_answers import profile as profile  # noqa: PLC0414
from test_socai2_investigation_answers import submission as submission  # noqa: PLC0414
from test_socai2_investigation_followup import patch_for, record
from test_socai2_investigation_reply_context import replies as replies  # noqa: PLC0414


def wire_rows(wire, rows):
    """Model double only. Generate the output shape declared by this request."""
    schema = wire["response_format"]["json_schema"]["schema"]
    checks = schema["$defs"]["QuestionAnswer"]["properties"]["checks"]
    if checks["type"] == "object":
        (row,) = rows
        fields = row["checks"]
        assert [x["ref"] for x in fields] == checks["required"]
        row["checks"] = {
            item["ref"]: {"direction": item["direction"], "reason": item["reason"]}
            for item in fields
        }
    return rows


@pytest.fixture
def one(context):
    snapshot = context.model_copy(deep=True)
    (packet,) = snapshot.packets
    view = packet.view
    view["questions"] = view["questions"][:1]
    for key in ("materials", "history"):
        view[key] = [item for item in view[key] if item["question"] == "q1"]
    packet = packet.model_copy(update={"bytes_used": len(encoded(view))})
    return snapshot.model_copy(update={"packets": [packet]})


def by_ref(row):
    return {
        **row,
        "checks": {
            item["ref"]: {"direction": item["direction"], "reason": item["reason"]}
            for item in reversed(row["checks"])
        },
    }


def test_frozen_wire_is_versioned_without_changing_internal_answers(
    one, submission, context
):
    previous = one.model_dump(mode="json")
    assert "answer_protocol" not in previous
    assert PreparedContext.model_validate(previous).model_dump(mode="json") == previous
    tagged = one.model_copy(update={"answer_protocol": FIELD_MAP_PROTOCOL})
    assert PreparedContext.model_validate(tagged.model_dump(mode="json")) == tagged
    old_messages, fields, old_schema = prepare_questions(one)
    messages, mapping, schema = prepare_questions(tagged)
    assert mapping == fields and old_messages[1] == messages[1]
    old = submission[1][0]
    checks = schema["$defs"]["QuestionAnswer"]["properties"]["checks"]
    assert checks["required"] == list(mapping) == list(checks["properties"])
    assert checks["additionalProperties"] is False
    raw = json.dumps({"answers": [by_ref(old)]})
    legacy = json.dumps({"answers": [old]})
    Draft202012Validator(schema).validate(json.loads(raw))
    Draft202012Validator(old_schema).validate(json.loads(legacy))
    current = review_answers(raw, tagged, mapping)
    assert current == review_answers(legacy, one, fields)
    reordered = dict(reversed(mapping.items()))
    assert current == review_answers(raw, tagged, reordered)
    assert current[0][0].status == "candidate"
    assert review_answers(legacy, tagged, mapping)[0][0].status == "rejected"
    assert review_answers(raw, one, fields)[0][0].status == "rejected"
    for invalid in (
        dict(previous, answer_protocol="unknown"),
        dict(context.model_dump(mode="json"), answer_protocol=FIELD_MAP_PROTOCOL),
        dict(previous, answer_protocol=FIELD_MAP_PROTOCOL, mode="batched"),
    ):
        with pytest.raises(ValidationError):
            PreparedContext.model_validate(invalid)
    with pytest.raises(StoreError):
        prepare_questions(one.model_copy(update={"answer_protocol": "unknown"}))


def test_reject_non_exact_keys_before_any_candidate(one, submission):
    tagged = one.model_copy(update={"answer_protocol": FIELD_MAP_PROTOCOL})
    _, mapping, schema = prepare_questions(tagged)
    row = by_ref(submission[1][0])
    (first, second, *_) = row["checks"]
    validator = Draft202012Validator(schema)
    for key, value in (
        ("question", "q2"),
        ("checks", {**row["checks"], "extra": row["checks"][first]}),
        ("checks", {**row["checks"], second: {**row["checks"][second], "ref": first}}),
        ("checks", {**row["checks"], first: {"direction": "context"}}),
        ("checks", {k: v for k, v in row["checks"].items() if k != first}),
    ):
        body = {"answers": [{**row, key: value}]}
        assert not validator.is_valid(body)
        assert (
            review_answers(json.dumps(body), tagged, mapping)[0][0].status == "rejected"
        )
    wrong = deepcopy(row)
    wrong["checks"]["q2.m1.1"] = wrong["checks"].pop(first)
    assert (
        review_answers(json.dumps({"answers": [wrong]}), tagged, mapping)[0][0].status
        == "rejected"
    )
    # A conformant-looking object after a permissive JSON decoder is still invalid.
    good = json.dumps({"answers": [row]})
    key = json.dumps(first) + ":"
    duplicate = good.replace(key, key + "{}, " + key, 1)
    assert json.loads(duplicate) == json.loads(good)
    for bad in (duplicate, json.dumps({"answers": [row, row]})):
        questions, issues = review_answers(bad, tagged, mapping)
        assert issues == ["invalid_output"] and questions[0].answer is None


def test_omission_requires_actual_followup_and_keeps_original(one, submission):
    tagged = one.model_copy(update={"answer_protocol": FIELD_MAP_PROTOCOL})
    item = by_ref(submission[1][0])
    ref = next(
        key for key, check in item["checks"].items() if check["direction"] == "context"
    )
    missing = item["checks"].pop(ref)
    raw = json.dumps({"answers": [item]})
    saved = record(tagged, raw)
    assert saved.questions[0].status == "rejected"
    assert saved.questions[0].issues == [f"missing_check:{ref}"]
    *_, targets = prepare_followup(tagged, saved)
    assert targets == {"q1": {ref: "missing_check"}}
    patch = patch_for(targets)
    patch["answers"]["q1"]["checks"][ref] = missing
    result, _, _ = review_followup(json.dumps(patch), tagged, saved, targets)
    assert result[0].status == "candidate"
    restored = saved.model_copy(update={"mapping": dict(reversed(saved.mapping.items()))})
    assert review_followup(json.dumps(patch), tagged, restored, targets)[0] == result
    assert saved.response["content"] == raw and saved.questions[0].answer is None


def _human_packet(one, replies):
    from app.socai2.investigation_reply_context import REPLY_REVIEW
    from test_socai2_investigation_reply_context import with_replies
    from test_socai2_investigation_task_feedback import selected

    replies.case_id = one.case_id
    replies.update_context["question_reply_review"] = REPLY_REVIEW
    for item in replies.update_context["human_replies"]:
        item["reply"]["case_id"] = str(one.case_id)
    _, delegated = selected(one)
    return with_replies(delegated, replies)


def test_both_human_checks_are_still_required(one, submission, replies):
    from test_socai2_investigation_task_feedback import assessment

    combined = _human_packet(one, replies).model_copy(
        update={"answer_protocol": FIELD_MAP_PROTOCOL}
    )
    messages, mapping, schema = prepare_questions(combined)
    (q,) = json.loads(messages[1]["content"])["questions"]
    row = by_ref(submission[1][0])
    row["feedback_checks"] = [assessment(q["task_feedback"][0]["ref"])]
    row["reply_checks"] = [assessment(q["human_statements"][0]["ref"])]
    validator = Draft202012Validator(schema)
    validator.validate({"answers": [row]})
    saved = record(combined, json.dumps({"answers": [row]}))
    assert saved.questions[0].status == "candidate"
    assert (
        saved.questions[0].feedback_checks[0].model_dump() == row["feedback_checks"][0]
    )
    assert saved.questions[0].reply_checks[0].model_dump() == row["reply_checks"][0]
    for key in ("reply_checks", "feedback_checks"):
        absent = {"answers": [{**row, key: []}]}
        assert (
            review_answers(json.dumps(absent), combined, mapping)[0][0].status
            == "rejected"
        )
        assert (
            review_answers(
                json.dumps({"answers": [{k: v for k, v in row.items() if k != key}]}),
                combined,
                mapping,
            )[0][0].status
            == "rejected"
        )


@pytest.fixture
def mapped_sources(one, submission, replies):
    from test_socai2_investigation_task_feedback import assessment

    extra = deepcopy(replies.update_context["human_replies"][0])
    extra["reply"]["reply_id"] = str(uuid4())
    replies.update_context["human_replies"].append(extra)
    combined = _human_packet(one, replies)
    protocol = answer_protocol_for(combined.packets, combined.gaps)
    assert protocol == SOURCE_MAP_PROTOCOL
    packet = combined.model_copy(update={"answer_protocol": protocol})
    messages, mapping, schema = prepare_questions(packet)
    assert "空数组" not in messages[0]["content"]
    (q,) = json.loads(messages[1]["content"])["questions"]
    row = by_ref(submission[1][0])
    answer = schema["$defs"]["QuestionAnswer"]
    for name, source in (
        ("reply_checks", "human_statements"),
        ("feedback_checks", "task_feedback"),
    ):
        refs = [item["ref"] for item in q[source]]
        assert len(refs) == (2 if name == "reply_checks" else 1)
        assert name in answer["required"]
        checks = answer["properties"][name]
        assert checks["required"] == refs and checks["additionalProperties"] is False
        row[name] = {}
        for ref in reversed(refs):
            item = assessment(ref)
            del item["ref"]
            row[name][ref] = item
    Draft202012Validator(schema).validate({"answers": [row]})
    return packet, mapping, row


def test_source_maps_use_frozen_role_order_and_exclude_unselected(one, mapped_sources):
    packet, mapping, row = mapped_sources
    assert answer_protocol_for(one.packets, one.gaps) == FIELD_MAP_PROTOCOL
    with pytest.raises(ValidationError):
        PreparedContext.model_validate(
            dict(one.model_dump(mode="json"), answer_protocol=SOURCE_MAP_PROTOCOL)
        )
    history = one.model_copy(deep=True)
    history.packets[0].view["questions"][0]["human_statements"] = [
        {"target": {"kind": "question", "version_status": "historical"}}
    ]
    assert answer_protocol_for(history.packets, []) == FIELD_MAP_PROTOCOL
    assert answer_protocol_for(packet.packets, [{"reason": "gap"}]) is None
    raw = json.dumps({"answers": [row]})
    saved = record(packet, raw)
    (check,) = saved.questions
    assert check.status == "candidate" and saved.response["content"] == raw
    assert [item.ref for item in check.reply_checks] == list(reversed(row["reply_checks"]))
    assert [item.ref for item in check.feedback_checks] == list(row["feedback_checks"])
    first = next(iter(row["reply_checks"]))
    duplicate = raw.replace(
        json.dumps(first) + ": ", f'{json.dumps(first)}: {{}}, {json.dumps(first)}: ', 1
    )
    assert json.loads(duplicate) == json.loads(raw) and duplicate != raw
    assert review_answers(duplicate, packet, mapping)[1] == ["invalid_output"]
    for name, other in (
        ("reply_checks", "feedback_checks"),
        ("feedback_checks", "reply_checks"),
    ):
        ref = next(iter(row[name]))
        value = row[name][ref]
        for bad in (
            [{**value, "ref": ref}],
            {k: v for k, v in row[name].items() if k != ref},
            {**row[name], **row[other]},
            {**row[name], ref: {**value, "ref": ref}},
            {**row[name], ref: {**value, "reason": " "}},
            {**row[name], ref: {**value, "decision": "unsupported"}},
        ):
            attempt = json.dumps({"answers": [{**row, name: bad}]})
            result, _ = review_answers(attempt, packet, mapping)
            assert result[0].status == "rejected" and result[0].answer is None


def test_source_maps_followup_only_for_preexisting_field_gaps(mapped_sources):
    packet, _, row = mapped_sources
    first = next(iter(row["reply_checks"]))
    bad = {**row, "reply_checks": {first: row["reply_checks"][first]}}
    with pytest.raises(StoreError) as exc:
        prepare_followup(packet, record(packet, json.dumps({"answers": [bad]})))
    assert exc.value.code == "memory_followup_no_targets"
    ref = next(k for k, v in row["checks"].items() if v["direction"] == "context")
    missing = row["checks"].pop(ref)
    raw = json.dumps({"answers": [row]})
    parent = record(packet, raw)
    messages, _, schema, targets = prepare_followup(packet, parent)
    assert "空数组" not in messages[0]["content"]
    assert targets == {"q1": {ref: "missing_check"}}
    patch = patch_for(targets)
    answer = patch["answers"]["q1"]
    answer["checks"][ref] = missing
    for name in ("reply_checks", "feedback_checks"):
        answer[name] = deepcopy(row[name])
    answer["reply_checks"][first]["decision"] = "pending"
    Draft202012Validator(schema).validate(patch)
    (result,), _, _ = review_followup(json.dumps(patch), packet, parent, targets)
    assert result.status == "candidate"
    assert {i.ref: i.decision for i in result.reply_checks}[first] == "pending"
    del answer["feedback_checks"]
    assert review_followup(json.dumps(patch), packet, parent, targets)[0][0].status == "rejected"
    assert parent.response["content"] == raw


@pytest.mark.parametrize("absent", ["reply_checks", "feedback_checks"])
def test_source_maps_omit_absent_roles_and_reject_empty_substitutes(
    mapped_sources, absent
):
    packet, _, row = mapped_sources
    packet = packet.model_copy(deep=True)
    q = packet.packets[0].view["questions"][0]
    task = absent == "feedback_checks"
    q.pop("task_feedback" if task else "human_statements")
    packet.sources[q["ref"]].pop("task_feedback" if task else "human_replies")
    messages, mapping, schema = prepare_questions(packet)
    assert "空数组" not in messages[0]["content"]
    assert absent not in schema["$defs"]["QuestionAnswer"]["properties"]
    del row[absent]
    value = {"answers": [row]}
    Draft202012Validator(schema).validate(value)
    assert review_answers(json.dumps(value), packet, mapping)[0][0].status == "candidate"
    for empty in ({}, []):
        row[absent] = empty
        assert review_answers(json.dumps(value), packet, mapping)[0][0].status == "rejected"
