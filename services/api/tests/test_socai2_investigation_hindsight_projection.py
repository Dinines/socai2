"""Exercise field-level Hindsight projection and review without a provider."""

import json
from copy import deepcopy
from uuid import UUID, uuid4

import pytest
from app.socai2.baseline_store import StoreError
from app.socai2.investigation_hindsight_contracts import RefreshReply
from app.socai2.investigation_hindsight_projection import project, review, source_issues
from test_socai2_case_material_mirrors import profile as profile  # noqa: PLC0414
from test_socai2_investigation_answers import candidate
from test_socai2_investigation_answers import context as context  # noqa: PLC0414
from test_socai2_investigation_catalog import frozen as frozen  # noqa: PLC0414
from test_socai2_investigation_context_history import (
    history as history,  # noqa: PLC0414
)


def question_id(context, index=0):
    ref = context.packets[0].view["questions"][index]["ref"]
    return UUID(context.sources[ref]["question_id"])


@pytest.fixture
def projection(context):
    return project(context, question_id(context))


def test_one_question_has_fixed_query_and_individual_unlabelled_fields(context):
    packet = context.packets[0].view
    first, second = packet["questions"]
    first["answer"]["answer"] = uuid4().hex
    packet["history"][0]["triage"] = uuid4().hex
    for index, item in enumerate((first, second)):
        result = project(context, question_id(context, index))
        assert result.question_id == question_id(context, index)
        assert json.loads(result.query.splitlines()[-1]) == {
            key: item[key] for key in ("text", "proposition", "evidence_requirements")
        }
        visible = result.query + "".join(result.documents.values())
        assert str(context.case_id) not in visible
        assert str(result.question_id) not in visible
        assert first["answer"]["answer"] not in visible
        assert packet["history"][0]["triage"] not in visible
        if index == 0:
            assert second["text"] not in visible
        assert len(result.documents) == sum(
            len(m["fields"])
            for m in packet["materials"]
            if m["question"] == item["ref"]
        )
        for ref, binding in result.mapping.items():
            assert ref.startswith("q1.m")
            assert binding["question"] == "q1"
            assert binding["packet_question"] == item["ref"]
            assert binding["alert_id"] not in visible
            assert binding["material_id"] not in visible
            view = json.loads(result.documents[binding["document_id"]])
            assert view.keys() <= {
                "ref",
                "scope",
                "alert",
                "event_time",
                "new_alert_pending",
                "path",
                "role",
                "value",
            }
            assert view["scope"].keys() <= {
                "kind",
                "window_start",
                "window_end",
                "limitations",
            }
            original = next(
                field
                for material in packet["materials"]
                if material["ref"] == binding["material"]
                for field in material["fields"]
                if field["path"] == binding["path"]
            )
            assert view["ref"] == ref
            assert binding["uses"] == original["uses"]
            assert all(view[k] == original[k] for k in ("path", "role", "value"))


def next_packet(context):
    return context.model_copy(update={"artifact_id": uuid4()}, deep=True)


def test_scope_window_and_limitations_follow_each_field_without_stored_ids(context):
    scope = context.sources["q1"]["scope"]
    scope.update(
        window_start=context.captured_at.isoformat(),
        window_end=context.captured_at.isoformat(),
        limitations=[uuid4().hex],
        object_keys=[uuid4().hex],
    )
    result = project(context, question_id(context))
    for document in result.documents.values():
        assert json.loads(document)["scope"] == {
            k: scope[k] for k in ("kind", "window_start", "window_end", "limitations")
        }


def test_withdrawal_keeps_other_refs_and_reappearance_gets_a_new_document(
    context, projection
):
    changed = next_packet(context)
    materials = changed.packets[0].view["materials"]
    group = next(m for m in materials if m["question"] == "q1" and len(m["fields"]) > 1)
    removed = group["fields"].pop(0)
    group["fields"].reverse()
    materials.reverse()
    old = next(
        entry["document_id"]
        for entry in projection.mapping.values()
        if entry["material"] == group["ref"] and entry["path"] == removed["path"]
    )
    revised = project(changed, projection.question_id, projection)
    assert revised.subject == projection.subject
    assert revised.query != projection.query
    assert revised.response_schema != projection.response_schema
    assert revised.call_plan == projection.call_plan
    assert set(
        revised.response_schema["properties"]["q1"]["properties"]["checks"]["required"]
    ) == set(revised.mapping)
    assert all(ref in revised.query for ref in revised.mapping)
    assert revised.documents == {
        k: v for k, v in projection.documents.items() if k != old
    }
    assert revised.mapping == {
        k: v for k, v in projection.mapping.items() if v["document_id"] != old
    }
    restored = project(next_packet(context), projection.question_id, revised)
    assert old not in restored.documents
    assert restored.documents.items() >= revised.documents.items()
    assert len(restored.documents) == len(projection.documents)


def test_reuse_requires_same_source_version_and_visible_input(context, projection):
    changed = next_packet(context)
    material = changed.packets[0].view["materials"][0]
    field = material["fields"][0]
    field["uses"] = []
    assert (
        project(changed, projection.question_id, projection).documents
        == projection.documents
    )
    field["value"] = uuid4().hex
    revised = project(changed, projection.question_id, projection)
    assert len(projection.documents.keys() - revised.documents.keys()) == 1
    changed = next_packet(context)
    changed.sources[material["ref"]]["revision"] += 1
    revised = project(changed, projection.question_id, projection)
    assert len(projection.documents.keys() - revised.documents.keys()) == len(
        material["fields"]
    )


def test_wrong_subject_and_incomplete_packet_are_not_projected(context, projection):
    with pytest.raises(StoreError, match="question_mismatch"):
        project(context, uuid4())
    with pytest.raises(StoreError, match="question_mismatch"):
        project(context, question_id(context, 1), projection)
    with pytest.raises(StoreError, match="complete_packet_required"):
        project(context.model_copy(update={"mode": "batched"}), projection.question_id)


def keyed(output):
    row = deepcopy(output)
    question = row.pop("question")
    checks = row.pop("checks")
    row["checks"] = {item.pop("ref"): item for item in checks}
    return {question: row}


@pytest.fixture
def reply(projection):
    units = {doc: [uuid4().hex] for doc in projection.documents}
    return RefreshReply(
        execution="returned",
        content=" ".join(projection.mapping),
        structured_output=keyed(candidate("q1", projection.mapping, "supported")),
        units=units,
        facts=[facts[0] for facts in units.values()],
    )


def test_split_field_requires_all_facts_in_based_on(projection, reply):
    ref, binding = next(iter(projection.mapping.items()))
    additional = uuid4().hex
    reply.units[binding["document_id"]].append(additional)
    assert source_issues(projection, reply) == [f"partial_source:{ref}"]
    assert review(projection, reply).status == "rejected"
    reply.facts.append(additional)
    assert source_issues(projection, reply) == []
    checked = review(projection, reply)
    assert checked.status == "candidate"
    assert keyed(checked.answer.model_dump()) == reply.structured_output


@pytest.mark.parametrize(
    "fault", ["missing", "conflict", "wrong_question", "wrong_field"]
)
def test_rejected_direction_or_check_keeps_visible_response_and_source_coverage(
    projection, reply, fault
):
    output = deepcopy(reply.structured_output)
    checks = output["q1"]["checks"]
    ref = next(ref for ref, check in checks.items() if check["direction"] == "counter")
    if fault == "missing":
        del checks[ref]
        issue = f"missing_check:{ref}"
    elif fault == "conflict":
        checks[ref]["direction"] = "support"
        issue = f"direction_conflict:{ref}"
    elif fault == "wrong_question":
        output["q2"] = output.pop("q1")
        issue = "unexpected_question"
    else:
        checks[ref.replace("q1.", "q2.")] = checks.pop(ref)
        issue = "unknown_field_reference"
    changed = reply.model_copy(update={"structured_output": output})
    checked = review(projection, changed)
    assert checked.status == "rejected" and checked.answer is None
    assert issue in checked.issues
    assert source_issues(projection, changed) == [] and changed.content == reply.content


def test_uses_sdk_projection_and_keeps_raw_document_separate(projection, reply):
    schema = projection.response_schema
    assert "$ref" not in json.dumps(schema)
    assert schema["required"] == ["q1"]
    assert schema["additionalProperties"] is False
    fields = schema["properties"]["q1"]["properties"]
    assert "question" not in fields
    assert set(fields["checks"]["required"]) == set(projection.mapping)
    for prop in fields["checks"]["properties"].values():
        assert set(prop["properties"]) == {"direction", "reason"}
        assert prop["additionalProperties"] is False
    raw = json.dumps(reply.structured_output)
    for value, issue in [
        (None, "missing_structured_output"),
        ({"answers": [reply.structured_output]}, "unexpected_question"),
    ]:
        # A JSON-looking document must not replace the missing/invalid extraction.
        altered = reply.model_copy(update={"structured_output": value, "content": raw})
        checked = review(projection, altered)
        assert checked.answer is None and checked.issues == [issue]


def test_projected_reference_must_be_in_document(projection, reply):
    ref = next(iter(projection.mapping))
    altered = reply.model_copy(
        update={"content": reply.content.replace(ref, ref + "0")}
    )
    checked = review(projection, altered)
    assert checked.answer is None and f"missing_document_ref:{ref}" in checked.issues


def test_strict_single_answer_and_returned_execution_required(projection, reply):
    legacy = candidate("q1", projection.mapping, "supported")
    projection = projection.model_copy(update={"subject": None, "call_plan": None})
    reply = reply.model_copy(update={"structured_output": legacy})
    assert review(projection, reply).status == "candidate"
    projection = projection.model_copy(update={"response_schema": None})
    reply = reply.model_copy(
        update={"content": json.dumps(legacy), "structured_output": None}
    )
    assert review(projection, reply).status == "candidate"
    for content in (
        None,
        json.dumps({"answers": [json.loads(reply.content)]}),
        '{"question":"q1",' + reply.content[1:],
        reply.content + " extra",
    ):
        checked = review(projection, reply.model_copy(update={"content": content}))
        assert checked.status == "rejected" and checked.answer is None
    assert (
        review(projection, reply.model_copy(update={"execution": "unknown"})).status
        == "rejected"
    )


@pytest.mark.parametrize(
    "fault",
    [
        "missing_source",
        "unknown_fact",
        "duplicate_fact",
        "duplicate_source_fact",
        "unknown_source_document",
        "retired_source_document",
    ],
)
def test_actual_fact_attribution_is_independent_of_valid_answer(
    projection, reply, fault
):
    first, second, *_ = reply.units
    if fault == "missing_source":
        reply.facts.remove(reply.units[first][0])
    elif fault == "unknown_fact":
        reply.facts.append(uuid4().hex)
    elif fault == "duplicate_fact":
        reply.facts.append(reply.facts[0])
    elif fault == "duplicate_source_fact":
        reply.units[second].append(reply.units[first][0])
    elif fault == "unknown_source_document":
        reply.units[uuid4().hex] = [uuid4().hex]
    else:
        reply.retired.append(first)
    checked = review(projection, reply)
    assert checked.status == "rejected" and checked.answer is None
    assert any(
        issue.split(":")[0] == fault for issue in source_issues(projection, reply)
    )
    assert checked.issues == source_issues(projection, reply)


def test_rejects_reference_override_or_unrelated_field(projection, reply):
    raw = deepcopy(reply.structured_output)
    field = next(iter(raw["q1"]["checks"].values()))
    field["ref"] = uuid4().hex
    assert review(
        projection, reply.model_copy(update={"structured_output": raw})
    ).issues == ["invalid_answer"]
    other = reply.model_copy(update={"content": reply.content + " q2.m1.1"})
    assert "unknown_field_reference" in review(projection, other).issues


def test_query_can_change_checklist_but_not_subject(context, projection):
    changed = next_packet(context)
    changed.packets[0].view["questions"][0]["proposition"] = uuid4().hex
    with pytest.raises(StoreError, match="question_mismatch"):
        project(changed, projection.question_id, projection)
