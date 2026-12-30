"""Only a signed C6 statement selection may exceed one direction's 32 references."""
import json
from copy import deepcopy
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
import test_socai2_c6_statement_generation as generation
from app.socai2 import baseline_analysis_contract as analysis
from app.socai2 import baseline_delivery_contract as contract
from app.socai2 import case_c6_completion as completion
from app.socai2 import case_c6_delivery as receiver
from app.socai2 import case_followup_output as output
from app.socai2 import case_previous_analysis as previous
from app.socai2.baseline_delivery_projection import make_publication
from app.socai2.baseline_store import digest, encoded
from app.socai2.citation_quality import new_review
from app.socai2.stage_delivery import VERSION, validate_sources
from jsonschema import Draft202012Validator
from pydantic import ValidationError

configured, sample, request_case = generation.configured, generation.sample, generation.request_case


def _answer(request_case, count):
    prepared, _, _ = request_case
    answer = generation.followup.final_answer(*request_case)
    conclusion = answer["conclusion"]
    first = conclusion["statements"][0]["support_ids"]
    available = [k for k, v in prepared["source_map"].items()
                 if v["ref"]["role"] != "execution_receipt" and not v.get("knowledge")]
    sources = list(dict.fromkeys([*first, *available]))
    assert len(sources) >= count + 1
    selected, opposite = sources[:count], sources[count]
    # First occurrence determines order. One reference shared across sentences
    # must not evict the last, independent reference.
    split = max(2, count - 31)
    statements = [
        {"state": "supported", "text": "已记录前一组。", "support_ids": selected[:split], "counter_ids": []},
        {"state": "supported", "text": "已记录后一组。", "support_ids": selected[split - 1:], "counter_ids": []},
    ]
    question = answer["analysis"]["questions"][0]
    question.update(state="answered", statements=deepcopy(statements))
    last = question["statements"][-1]
    last["counter_ids"] = [last["support_ids"].pop()]
    conclusion.update(statements=statements)
    conclusion["statements"][-1]["counter_ids"] = [opposite]
    return answer, question, selected, opposite


def _assert_value(value, question, selected):
    restored = next(q for q in value.analysis.questions if q.id == question["id"])
    assert restored.evidence_ids == selected
    assert value.conclusion.support_ids == selected


@pytest.mark.parametrize("count", [32, 33, 34, 41, 57])
def test_complete_and_independently_admitted_parents(request_case, count):
    prepared, context, comparison = request_case
    answer, question, selected, opposite = _answer(request_case, count)
    schema = generation.wire(request_case)
    Draft202012Validator(schema).validate(answer)
    text = json.dumps(answer, ensure_ascii=False)
    _assert_value(output.parse_final(text, *request_case), question, selected)
    prepared["citation_review"] = {**new_review(), "original_response_artifact_id": str(uuid4())}
    complete = receiver.parser(prepared, context, comparison)(text)
    _assert_value(complete, question, selected)
    received = prepared["c6_delivery"]
    assert received["full_delivery"] and not received["invalid_units"] and not received["missing_units"]
    for path, expected in (("$.analysis.questions[0]", selected), ("$.conclusion", [*selected, opposite])):
        unit = next(u for u in received["retained_units"] if u["path"] == path)
        assert [r["source_id"] for r in unit["resolved_refs"]] == expected
        assert unit["value"] == json.loads(text[slice(*unit["value_span"])])
        assert not any(issue["code"] == "duplicate_source" for issue in unit["quality_issues"])
    members = {UUID(aid): {"read_state": "read", "analysis_state": "analyzed"} for aid in context.alerts}
    published = make_publication(complete, context, members, prepared, comparison,
                                 {"delivery_state": "complete", "graph_artifact_id": uuid4()}, uuid4(), None)[0]
    public = next(q for q in published.questions if q.id == question["id"])
    assert len(public.evidence_refs) == count
    if count > 32:
        with pytest.raises(ValidationError):
            contract.Delivery.model_validate(received["full_delivery"])
        with pytest.raises(analysis.AnalysisRejected):
            contract.parse(json.dumps(received["full_delivery"]), prepared["source_map"], context,
                           prepared["coverage"], comparison, pending_statements=True)


@pytest.mark.parametrize("defect", ["raw_33", "overflow", "foreign", "opposed", "cross_opposed", "receipt",
                                    "member", "labels", "invalid_shape"])
@pytest.mark.parametrize("parent", ["question", "conclusion"])
def test_illegal_original_never_borrows_extra_capacity(request_case, defect, parent):
    prepared, _, _ = request_case
    answer, q, selected, _ = _answer(request_case, 57)
    raw = q if parent == "question" else answer["conclusion"]
    first, second = raw["statements"]
    if defect in {"member", "invalid_shape", "receipt", "cross_opposed", "foreign"}:
        first["support_ids"].append(selected[0])
    if defect == "raw_33":
        first["support_ids"] = [selected[0]] * 33
    elif defect == "overflow":
        first["support_ids"] = selected[:33]
    elif defect == "foreign":
        first["support_ids"][0] = uuid4().hex
    elif defect == "opposed":
        first["counter_ids"] = [selected[0]]
    elif defect == "cross_opposed":
        second["counter_ids"] = [selected[0]]
    elif defect == "member":
        prepared["source_map"][selected[0]]["alert_ids"] = [str(uuid4())]
    elif defect == "labels":
        first["support_ids"] = [selected[0]] * 2
        prepared["source_map"][selected[0]]["ref"]["role"] = "source_label"
    elif defect == "invalid_shape":
        first["support_ids"].append(1)
    else:
        prepared["source_map"][selected[0]]["ref"]["role"] = "execution_receipt"
    text = json.dumps(answer, ensure_ascii=False)
    with pytest.raises(analysis.AnalysisRejected):
        output.parse_final(text, *request_case, citation_review=new_review())
    received = receiver.receive(text, *request_case, uuid4())
    path = "$.analysis.questions[0]" if parent == "question" else "$.conclusion"
    assert any(unit["path"] == path for unit in received["invalid_units"])
    assert received["full_delivery"] is None and received["delivery"]["state"] == "partial"
    assert any(unit["path"] == "$.analysis.questions[1]" for unit in received["retained_units"])


@pytest.mark.parametrize("direction", ["support_ids", "counter_ids"])
def test_each_duplicate_keeps_original_occurrences_and_one_warning(request_case, direction):
    prepared, context, comparison = request_case
    answer, q, selected, opposite = _answer(request_case, 57)
    if direction == "counter_ids":
        # Independent quality issues on these same parents must survive.
        q.update(state="unresolved", limitations=[])
        answer["conclusion"].update(state="uncertain", limitations=[])
    duplicates = {}
    for path, parent in (("$.analysis.questions[0]", q), ("$.conclusion", answer["conclusion"])):
        index = 0 if direction == "support_ids" else 1
        chosen = parent["statements"][index][direction]
        chosen.extend([chosen[0]] * (32 - len(chosen)))
        duplicates[f"{path}.statements[{index}].{direction}"] = list(chosen)
    text = json.dumps(answer, ensure_ascii=False)
    assert not Draft202012Validator(generation.wire(request_case, profile="standard")).is_valid(answer)
    with pytest.raises(analysis.AnalysisRejected, match="c6_statement_duplicate_source"):
        output.parse_final(text, *request_case)
    prepared["citation_review"] = {**new_review(), "original_response_artifact_id": str(uuid4())}
    _assert_value(receiver.parser(prepared, context, comparison)(text), q, selected)
    received = prepared["c6_delivery"]
    assert received["full_delivery"] and not received["invalid_units"]
    quality = received["quality"]
    assert quality["state"] == "issues_recorded"
    assert [v["path"] for v in quality["issues"] if v["code"] == "duplicate_source"] == list(duplicates)
    for path, original in duplicates.items():
        unit_path = path.split(".statements[")[0]
        unit = next(u for u in received["retained_units"] if u["path"] == unit_path)
        assert unit["value"] == json.loads(text[slice(*unit["value_span"])])
        assert [s["source_id"] for s in unit["resolved_refs"]] == (
            [*selected, opposite] if unit_path == "$.conclusion" else selected)
        issue = {"code": "duplicate_source", "path": path, "action": "retain_judgment", "source_ids": original}
        assert issue in quality["issues"] and unit["quality_issues"].count(issue) == 1
        if direction == "counter_ids":
            code = "uncertain_conclusion_needs_limits" if unit_path == "$.conclusion" else "question_limitations_required"
            assert any(v["code"] == code for v in unit["quality_issues"])
            assert any(v["code"] == code for v in quality["issues"])
        assert [p for p in quality["processing"] if p["path"] == path] == [
            {"path": path, "action": "deduplicate_source_list", "before": original, "after": list(dict.fromkeys(original))}]
        reference, = [r for r in quality["references"] if r["path"] == path]
        assert [r["source_id"] for r in reference["resolved"]] == reference["source_ids"] == original
    assert json.loads(text) == answer


@pytest.mark.parametrize("stream", [False, True])
def test_partial_receipt_and_business_read_by_id(request_case, tmp_path, stream):
    prepared, context, _ = request_case
    answer, q, selected, opposite = _answer(request_case, 41)
    q["statements"][0]["support_ids"].append(selected[0])
    answer["conclusion"]["statements"][-1]["counter_ids"].append(opposite)
    text = json.dumps({"analysis": {"questions": [q]}, "conclusion": answer["conclusion"]}, ensure_ascii=False)
    tenant, run, request, response, receipt_id, summary = (str(uuid4()) for _ in range(6))
    case = str(context.case_id)
    received = receiver.receive(text, *request_case, response, **(
        {"finish_reason": None, "original_content_path": "$.payload.received_text"} if stream else {}))
    assert received["delivery"]["state"] == "partial" and not received["use"]["adoption_eligible"]
    original = {"payload": {"received_text": text}} if stream else {"raw": {"choices": [{"message": {"content": text}}]}}
    receipt = {
        "schema_version": VERSION, "type": "stage_delivery", "stage": "C6", "run_id": run, "step_id": str(uuid4()),
        "input_artifact_id": request, "originals": [{"artifact_id": response,
            "kind": "received_fragment" if stream else "response", "sha256": digest(original)}],
        "execution": {"kind": "model", "call_state": "unknown" if stream else "completed",
                      "local_state": "ended", "request_dispatched": True,
                      "finish_reason": None if stream else "stop", "local_ended_at": datetime.now(UTC).isoformat(), "error": None,
                      "retry_allowed": False, "retry_reason": "none"},
        **{key: received[key] for key in ("parse", "delivery", "retained_units", "missing_units",
                                           "invalid_units", "quality", "use")}}
    validate_sources(receipt, {response: original})
    report = {"type": "delivery_report", "stage_delivery": {"artifact_id": receipt_id},
              "retained_output": received["retained_output"]}
    for key, body in ((str(uuid4()), context.model_dump(mode="json")), (request, {"payload": prepared}),
                      (response, original), (receipt_id, receipt), (summary, report)):
        body = json.loads(json.dumps(body, default=str))
        (tmp_path / key).write_bytes(encoded({
            "id": key, "case_id": case, "run_id": run, "tenant_id": tenant, "material_state": "complete",
            "kind": "source_snapshot", "schema_version": body.get("schema_version", "fixture.v1"),
            "content_json": body, "sha256": digest(body), "size_bytes": len(encoded(body))}))
    rows = [json.loads(path.read_bytes()) for path in tmp_path.iterdir()]
    reader = previous.Sources(rows, tenant, case, run)
    report = reader.read(summary)
    saved = reader.receipt(report["stage_delivery"]["artifact_id"])
    units = {u["path"]: u for u in saved["retained_units"]}
    assert units["$.analysis.questions[0]"]["value"] == q
    assert [r["source_id"] for r in units["$.conclusion"]["resolved_refs"]] == [*selected, opposite]
    replay = {**saved, "retained_output": report["retained_output"], "full_delivery": None}
    _assert_value(receiver.admitted_value(replay, prepared), q, selected)
    projected = previous.project(rows, tenant, case, run, context.alerts)
    assert {u["kind"] for u in projected["units"]} == {"questions", "conclusion"}
    assert all(u["receipt_artifact_id"] == receipt_id for u in projected["units"])
    changed = deepcopy(replay)
    changed["retained_units"][-1]["resolved_refs"].pop()
    with pytest.raises(analysis.AnalysisRejected, match="c6_statement_reference_mismatch"):
        receiver.admitted_value(changed, prepared)
    assert len([r for r in saved["quality"]["processing"] if r["action"] == "deduplicate_source_list"]) == 2
    for damage in ("issue", "unit", "type", "before", "after", "mapping", "parent", "direction", "missing"):
        changed = deepcopy(replay)
        quality = changed["quality"]
        if damage == "issue":
            quality["issues"].clear()
        elif damage == "unit":
            changed["retained_units"][0]["quality_issues"].clear()
        elif damage == "type":
            changed["retained_units"][0]["quality_issues"] = None
        elif damage == "missing":
            del quality["processing"]
        elif damage in ("before", "after"):
            quality["processing"][0][damage].pop()
        elif damage == "mapping":
            next(r for r in quality["references"] if r["path"].endswith(".statements[0].support_ids"))["resolved"].pop()
        elif damage == "parent":
            changed["retained_output"]["fields"]["analysis"]["questions"][0]["evidence_ids"].pop()
        else:
            quality["processing"][-1]["path"] = quality["processing"][0]["path"]
        with pytest.raises(analysis.AnalysisRejected):
            receiver.admitted_value(changed, prepared)


def test_supplement_keeps_separate_originals_and_parent_scope(request_case):
    prepared, context, _ = request_case
    answer, q, selected, _ = _answer(request_case, 41)
    q["statements"][0]["support_ids"].append(selected[0])
    answer["conclusion"]["statements"][0]["support_ids"].append(selected[0])
    first = receiver.receive(json.dumps({"analysis": {"members": answer["analysis"]["members"]}}),
                             *request_case, uuid4(), finish_reason="length")
    addition = {"analysis": {"questions": [q]}, "conclusion": answer["conclusion"]}
    delta = receiver.receive(json.dumps(addition), *request_case, uuid4(), core_only=True)
    missing = {"questions": [q["id"]], "members": [], "conclusion": True, "business_verdict": False}
    merged = completion.combine(first, delta, missing, context, prepared["source_map"])
    _assert_value(receiver.admitted_value(merged, prepared), q, selected)
    assert merged["delivery"]["state"] == "partial"
    assert len({u["original_artifact_id"] for u in merged["retained_units"]}) == 2
    assert "$.supplement.analysis.questions[0]" in merged["use"]["material_paths"]
    assert [v["path"] for v in merged["quality"]["processing"]] == [
        "$.supplement.analysis.questions[0].statements[0].support_ids", "$.supplement.conclusion.statements[0].support_ids"]


def test_last_source_still_needs_question_scope(request_case):
    prepared, _, _ = request_case
    answer, _, selected, _ = _answer(request_case, 41)
    prepared["followup_boundary"]["knowledge_citation_scopes"] = {selected[-1]: []}
    content = json.dumps(answer)
    with pytest.raises(analysis.AnalysisRejected, match="c6_knowledge_question_outside_scope"):
        output.parse_final(content, *request_case)
    received = receiver.receive(content, *request_case, uuid4())
    assert {"path": "$.analysis.questions[0]", "reason_code": "c6_knowledge_question_outside_scope"} in received["invalid_units"]
