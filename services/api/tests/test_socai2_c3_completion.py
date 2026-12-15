"""Direct C3 boundary/merge checks; no model substitute or generation calls."""
import copy
import json
from pathlib import Path
from uuid import uuid4

import pytest
import test_socai2_case_model_boundary as base
from app.socai2 import case_c3_completion as completion
from app.socai2 import case_c3_delivery as units
from app.socai2 import case_c3_passages as passages
from app.socai2 import case_followup_input as followup
from app.socai2 import case_output_adapter as output
from app.socai2.baseline_analysis_contract import AnalysisRejected
from app.socai2.baseline_context import Context, reference
from app.socai2.baseline_store import digest
from app.socai2.case_c3_question_sources import question_sources
from app.socai2.case_c3_sections import SECTIONS, read_sections
from app.socai2.citation_quality import new_review
from jsonschema import Draft202012Validator
from jsonschema import ValidationError as SchemaError

configured, sample = base.configured, base.sample
ROOT = Path(__file__).resolve().parents[3]


def test_saved_real_truncation_retains_six_sections_with_citation_issues():
    folder = ROOT / "docs/operations/evidence/c3-capacity-20261114-01"
    plan = json.loads((folder / "plan.json").read_text())
    text = (folder / "C02-4096/answer.txt").read_text()
    sections, review = read_sections(text), new_review()
    assert list(sections["retained"]) == list(SECTIONS[:-1]) and sections["missing"] == ["followups"]
    for key, (start, end) in sections["value_spans"].items():
        assert json.loads(text[start:end]) == sections["retained"][key]
    original = copy.deepcopy(sections["retained"])
    restored = completion.validate_sections(original, plan["prepared"], Context.model_validate(plan["context"]),
        plan["bindings"], restored=True, citation_review=review)
    assert original == sections["retained"] and "followups" not in restored and review["issues"]


@pytest.mark.parametrize("missing", [["followups"], ["questions", "domains"]])
def test_missing_fields_frozen_context_and_merge_preserve_originals(sample, missing):
    context, prepared = base.prepared_sample(sample)
    answer = base.answer_for(prepared, context)
    retained = {k: v for k, v in answer.items() if k not in missing}
    scanned = read_sections(json.dumps(retained, ensure_ascii=False))
    assert set(scanned["missing"]) == set(missing)
    completion.validate_sections(retained, prepared, context, {})
    fmt = completion.subset_format(output.output_format(prepared, context, {}), missing)
    schema = fmt["json_schema"]["schema"]
    assert set(schema["properties"]) == set(schema["required"]) == set(missing)
    assert schema["additionalProperties"] is False
    reply = {key: answer[key] for key in missing}
    Draft202012Validator(schema).validate(reply)
    with pytest.raises(SchemaError):
        Draft202012Validator(schema).validate({**reply, "summary": "Replacement"})
    accepted = completion.parse_reply(json.dumps(reply), missing, prepared, context, {})
    wire, merged = completion.merge(retained, accepted.model_dump(), prepared, context, {}, new_review())
    assert wire == answer and [wire[k] for k in retained] == list(retained.values())
    assert len(merged.questions) == 6
    request = {"body": {"messages": prepared["messages"]}, "case_boundary": prepared["case_boundary"],
        "source_map": prepared["source_map"], "binding_map": {}, "input_artifact_ids": ["frozen-view"]}
    request_before = copy.deepcopy(request)
    supplement = completion.prepare_completion(prepared, request, retained, missing, "first-response")
    assert request == request_before
    assert supplement["messages"][1:-1] != request["body"]["messages"][1:]
    assert all(
        request["source_map"][sid] == source for sid, source in supplement["source_map"].items())
    if missing == ["followups"]:
        assert set(supplement["source_map"]) < set(request["source_map"])
    assert supplement["case_boundary"]["member_aliases"] == request["case_boundary"]["member_aliases"]
    prior = json.loads(supplement["messages"][-1]["content"])
    assert prior["role"] == "prior_analysis" and set(prior["retained_sections"]) <= set(retained)
    assert expanded_prior(prior) == {k: retained[k] for k in prior["retained_sections"]}
    assert "一次返回summary" not in supplement["messages"][0]["content"]
    assert supplement["section_completion"]["attempt"] == 1

    # Old requests have no producer index. Their own frozen policy and messages remain authoritative.
    old = copy.deepcopy(request)
    old["case_boundary"].pop("c3_passages")
    legacy = completion.prepare_completion(prepared, old, retained, missing, "first-response")
    assert legacy["messages"][1:-1] == old["body"]["messages"][1:]
    assert legacy["source_map"] == old["source_map"]
    assert "shared_prior_fields" not in json.loads(legacy["messages"][-1]["content"])


def expanded_prior(message):
    sections = copy.deepcopy(message["retained_sections"])
    for group in message.get("shared_prior_fields", []):
        for section, owners in group["applies_to"].items():
            for row in sections[section]:
                if owners == "all_listed" or row[passages.PRIOR_IDENTITIES[section]] in owners:
                    assert not row.keys() & group["fields"].keys()
                    row.update(copy.deepcopy(group["fields"]))
    return sections


def test_shared_prose_preserves_partial_owners_distinct_evidence_and_requested_items():
    repeated = "同一段已签收的待核说明。\n" * 16
    prior = {"members": [{"alert_id": "A1", "limitations": [repeated]}],
             "questions": [{"id": q, "answer": repeated if q != "q2" else "另外的判断",
                            "limitations": [repeated], "evidence_ids": [q]}
                           for q in ("q1", "q2", "q3")],
             "findings": [{"id": "F1", "limitations": [repeated], "statement": repeated}],
             "followups": [{"question_id": "q3", "objective": repeated}]}
    snapshot = copy.deepcopy(prior)
    value = passages.prior_message(prior, ["findings", "followups"])
    assert prior == snapshot and expanded_prior(value) == prior
    assert value["retained_sections"]["findings"] == prior["findings"]
    assert value["retained_sections"]["followups"] == prior["followups"]
    groups = value["shared_prior_fields"]
    assert any(g["applies_to"] == {"questions": ["q1", "q3"]} and g["fields"] == {"answer": repeated} for g in groups)
    assert any(g["applies_to"] == {"members": "all_listed", "questions": "all_listed"}
               and g["fields"] == {"limitations": [repeated]} for g in groups)
    assert [q["evidence_ids"] for q in value["retained_sections"]["questions"]] == [["q1"], ["q2"], ["q3"]]
    small = {"questions": [{"id": "first", "answer": "a"}, {"id": "second", "answer": "a"}]}
    assert "shared_prior_fields" not in passages.prior_message(small, ["followups"])


@pytest.mark.parametrize("missing", [["conflicts"], ["followups"], ["conflicts", "followups"], ["members"]])
def test_passages_keep_both_sides_and_shared_originals_once(missing):
    # Source prose can contain both newlines and text resembling a heading.
    rows = [
        ("scope", "scope", {}), ("questions", "questions", {}), ("objects", "objects", {}),
        ("limits", "limits", {}), ("heading", "shared scope", {}),
        ("shared_limit", "scope of A1 and A2", {"heading": 4, "ids": ["S1", "S2"]}),
        ("heading", "A1 and A2 / original role", {}),
        ("source", "[S1,S1b] one original\n[heading inside text]", {"heading": 6, "ids": ["S1", "S1b"]}),
        ("source", "[S2] counter, see S3", {"heading": 6, "ids": ["S2"], "requires": ["S3"]}),
        ("source", "[S3] original passage", {"heading": 6, "ids": ["S3"]}),
        ("source", "[S4] what was queried", {"heading": 6, "ids": ["S4"], "gap_context": True}),
        ("source", "[S5] independent field", {"heading": 6, "ids": ["S5"]}),
        ("source", "[S6] prior counter in the same scope", {"heading": 6, "ids": ["S6"], "counter_members": ["A2"]}),
    ]
    body = "\n".join(text for _, text, _ in rows)
    index = {"version": passages.VERSION, "body_sha256": digest(body),
             "parts": [{"kind": kind, "length": len(text), **meta} for kind, text, meta in rows]}
    request = {"source_map": {sid: {"ref": sid} for _, _, meta in rows for sid in meta.get("ids", [])},
               "case_boundary": {"c3_passages": index}}
    messages = [{"role": "system", "content": "initial"}, {"role": "user", "content": body},
                {"role": "user", "content": "frozen tools"}]
    prior = {"findings": [{"alert_ids": ["A1", "A2"], "support_ids": ["S1"], "counter_ids": ["S2"]}]}
    business, sources = passages.select_passages(request, messages, prior, missing)
    text = business[0]["content"]
    for i in (5, 6, 7, 8, 9, 12):
        assert text.count(rows[i][1]) == 1
    assert {"S1", "S1b", "S2", "S3", "S6"} <= sources.keys()
    assert ("S5" in sources) == ("members" in missing)
    assert ("S4" in sources) == ("followups" in missing or "members" in missing)
    assert (messages[-1] in business) == ("followups" in missing)
    assert ("questions" in text) == (missing != ["conflicts"])
    # With no prior findings there are no sides to compare.
    _, none = passages.select_passages(request, messages, {}, ["conflicts"])
    assert not none
    inconsistent = copy.deepcopy(request)
    inconsistent["case_boundary"]["c3_passages"]["parts"][8]["requires"] = ["outside"]
    with pytest.raises(AnalysisRejected, match="passage_index_invalid"):
        passages.select_passages(inconsistent, messages, prior, missing)
    messages[1] = {"role": "user", "content": body + "other"}
    with pytest.raises(AnalysisRejected, match="passage_index_invalid"):
        passages.select_passages(request, messages, prior, missing)


def test_question_sources_follow_frozen_members_versions_and_positions(configured):
    from app.socai2.incident_model_boundary import fields

    materials, alerts, rows = {}, {}, []
    for aid in ("a", "b"):
        mid = aid + "-1"
        event = {"device": {"hostname": "same"}, "src_endpoint": {"hostname": "same"},
                 "dst_endpoint": {"hostname": "peer"}, "time": 0, "unrelated": "same",
                 "process": {"pid": 0, "parent_process": {"pid": 1}}}
        materials[aid] = {"id": mid, "alert_id": aid, "material_state": "complete",
                          "ocsf_json": event, "raw_json": copy.deepcopy(event)}
        obj = {"object_key": "shared", "object_type": "host", "namespace": "inventory",
               "source_path": "$.device.hostname", "raw_value": "same",
               "material_id": mid, "alert_id": aid}
        alerts[aid] = {"material": {"id": mid}, "objects": [obj,
            {**obj, "source_path": "$.ocsf_json.unrelated", "material_id": "other-revision"},
            {**obj, "source_path": "$.ocsf_json.src_endpoint.hostname", "alert_id": "another-member"},
            {**obj, "source_path": "$.ocsf_json.dst_endpoint.hostname"}]}
        for key in ("ocsf_json", "raw_json"):
            for path, value in fields(event, "$." + key):
                rows.append({"id": aid + path, "ref": reference("alert_material", mid, "observation", path),
                             "alert_ids": [aid], "original_value": value})
    whole = {"kind": "whole_case", "alert_ids": ["a", "b"], "object_keys": ["shared"]}
    explicit = {**whole, "kind": "explicit_objects", "alert_ids": ["a"]}
    questions = [{"id": q, "scope": scope} for q, scope in (
        ("facts", explicit), ("peers", whole), ("scoped_peers", explicit), ("empty", {**explicit, "object_keys": []}))]
    direct = reference("alert_material", "b-1", "observation", "$.ocsf_json.unrelated")
    questions.append({"id": "custom", "scope": {**whole, "alert_ids": ["b"]},
                      "evidence_refs": [direct, {**direct, "id": "a-1"}]})
    purposes = {"facts": ["registered_objects"], "peers": ["shared_objects", "record_participants"],
                "scoped_peers": ["registered_objects", "record_participants"], "empty": ["registered_objects"]}
    context = {"alerts": alerts, "scope": whole}
    links = question_sources(questions, context, materials, rows, purposes)
    assert links["facts"] == links["scoped_peers"] == ["a$.ocsf_json.device.hostname"]
    assert set(links["peers"]) == {aid + "$.ocsf_json." + path for aid in ("a", "b")
        for path in ("device.hostname", "src_endpoint.hostname", "dst_endpoint.hostname",
                     "process.pid", "process.parent_process.pid")}
    assert links["custom"] == ["b$.ocsf_json.unrelated"] and "empty" not in links

    objects_only = [{"id": "facts", "scope": {**explicit, "alert_ids": []}}]
    assert question_sources(objects_only, context, materials, rows, purposes)["facts"] == [
        "a$.ocsf_json.device.hostname", "b$.ocsf_json.device.hostname"]
    alerts["b"]["objects"][0]["namespace"] = "other-inventory"
    assert not any(".device." in s for s in question_sources(questions, context, materials, rows, purposes)["peers"])

    # An unqualified legacy path is ambiguous across two different event copies.
    materials["a"]["raw_json"]["device"]["hostname"] = "different"
    assert "facts" not in question_sources(questions, context, materials, rows, purposes)
    alerts["a"]["objects"] = []
    alerts["b"]["material"]["id"] = "other-revision"
    remaining = question_sources(questions, context, materials, rows, purposes)
    assert set(remaining) == {"peers"}
    assert set(remaining["peers"]) == {s for s in links["peers"] if s.startswith("a") and ".device." not in s}


def test_followup_shows_only_pending_question_links_without_repeating_fields():
    rows = [("questions", "original questions", {"question_ids": ["q1", "q2", "q3"]}),
            ("heading", "observations", {}),
            *[("source", "original field " + sid, {"ids": [sid], "heading": 1}) for sid in ("t", "o", "p")]]
    body = "\n".join(value for _, value, _ in rows)
    index = {"version": passages.VERSION, "parts": [{"kind": k, "length": len(v), **m} for k, v, m in rows],
             "body_sha256": digest(body), "question_sources": {"q1": ["o"], "q2": ["p"], "q3": ["o"]}}
    messages = [{"role": "system", "content": "initial"}, {"role": "user", "content": body}]
    request = {"case_boundary": {"c3_passages": index}, "source_map": {
        s: {"ref": reference("alert_material", "m", "observation", "$." + s)} for s in ("t", "o", "p")}}
    prior = {"questions": [{"id": q, "state": state, "evidence_ids": ["t"]} for q, state in
                           (("q1", "unresolved"), ("q2", "answered"), ("q3", "unresolved"))]}
    business, sources = passages.select_passages(request, messages, prior, ["followups"])
    text = business[0]["content"]
    assert set(sources) == {"t", "o"} and text.count("original field o") == 1
    assert "q1：o" in text and "q3：o" in text and "q2：" not in text
    prior["followups"] = [{"question_id": "q2"}]
    assert "q2：p" in passages.select_passages(request, messages, prior, ["followups"])[0][0]["content"]
    assert set(passages.select_passages(request, messages, prior, ["conflicts"])[1]) == {"t"}
    index["question_sources"]["q1"] = ["unoffered"]
    with pytest.raises(AnalysisRejected, match="passage_index_invalid"):
        passages.select_passages(request, messages, prior, ["followups"])
    del index["question_sources"]
    assert set(passages.select_passages(request, messages, prior, ["followups"])[1]) == {"t"}


def test_guarded_optional_background_preserves_the_supplement_notice(sample, monkeypatch):
    from app.socai2 import baseline_model_view

    sample["context"]["case"]["guard_test"] = True
    original_guard = baseline_model_view.blocked
    monkeypatch.setattr(baseline_model_view, "blocked", lambda value:
        (isinstance(value, dict) and value.get("guard_test") is True) or original_guard(value))
    context, prepared = base.prepared_sample(sample)
    retained = base.answer_for(prepared, context)
    retained.pop("followups")
    request = {**prepared, "body": {"messages": prepared["messages"]}, "binding_map": {}, "input_artifact_ids": []}
    extra = completion.prepare_completion(prepared, request, retained, ["followups"], "first-response")
    notice = "部分背景原文被输入检查排除；不能视作完整材料。"
    assert prepared["messages"][1]["content"].endswith(notice)
    assert extra["messages"][1]["content"].count(notice) == 1
    assert all(s["ref"]["source_path"] != "$.case" for s in extra["source_map"].values())


def test_supplement_cannot_recover_a_withheld_alias_at_merge(sample):
    context, prepared = base.prepared_sample(sample)
    answer = base.answer_for(prepared, context)
    answer.pop("followups")
    first = units.receive(json.dumps(answer), prepared, context, {}, uuid4())
    request = {"case_boundary": prepared["case_boundary"], "body": {"input": prepared["messages"]},
               "source_map": prepared["source_map"], "binding_map": {}, "input_artifact_ids": []}
    extra = completion.prepare_units(prepared, request, first, ["followups"], str(uuid4()))
    excluded = next(sid for sid in prepared["source_map"] if sid not in extra["source_map"])
    row = {"mode": "human", "binding_id": None, "question_id": answer["questions"][0]["id"],
           "alert_ids": [answer["members"][0]["alert_id"]], "object_keys": [], "priority": "supporting",
           "objective": "Verify the gap.", "required_evidence": "Original record.", "source_ids": [excluded]}
    received = units.receive(json.dumps({"followups": [row]}), extra, context, {}, uuid4(),
                             prefix="$.supplement", prior_analysis=first["analysis"])
    merged = units.combine(first, received, ["followups"], prepared, context, {}, supplement_prepared=extra)
    unit, = [u for u in merged["retained_units"] if u["path"].startswith("$.supplement")]
    assert unit["value"] == row and not unit["resolved_refs"]
    assert any(excluded in q["unresolved_ids"] for q in merged["quality"]["references"])
    assert any(q["action"] == "exclude_sources_not_sent_on_attempt" for q in merged["quality"]["processing"])
    assert merged["analysis"]["followups"][0]["source_ids"] == [] and not merged["use"]["dispatch_paths"]
    assert all(u in merged["retained_units"] for u in first["retained_units"])


def test_complete_values_missing_only_outer_close_do_not_need_a_reply(sample):
    context, prepared = base.prepared_sample(sample)
    answer = base.answer_for(prepared, context)
    answer["summary"] = '保留转义："引号"、反斜杠\\、\n和括号{}[]。'
    text = json.dumps(answer, ensure_ascii=False)
    scanned = read_sections(text[:-1])
    assert scanned["closing_delimiter_only"] and scanned["missing"] == []
    wire, _ = completion.merge(scanned["retained"], {}, prepared, context, {}, new_review())
    assert wire == answer and wire["followups"] == wire["findings"] == wire["conflicts"] == []


@pytest.mark.parametrize("text", ['{"summary":"x","summary":', '{"summary":"x","members":[{"alert_id":"A1","alert_id":',
    '{"summary":"x","members":[true false', '{"summary":"x","members":"bad\\x', '{}'])
def test_ambiguous_or_invalid_prefix_is_not_a_completion_target(text):
    with pytest.raises(AnalysisRejected):
        read_sections(text)


@pytest.mark.parametrize("fault", ["unknown_member", "duplicate_member", "invalid_type"])
def test_invalid_retained_structure_is_not_treated_as_missing(sample, fault):
    context, prepared = base.prepared_sample(sample)
    answer = base.answer_for(prepared, context)
    answer.pop("followups")
    if fault == "unknown_member":
        answer["members"][0]["alert_id"] = "unknown"
    elif fault == "duplicate_member":
        answer["members"].append(copy.deepcopy(answer["members"][0]))
    else:
        answer["questions"] = None
    with pytest.raises(AnalysisRejected):
        completion.validate_sections(answer, prepared, context, {})


@pytest.mark.parametrize("reply", [{}, {"followups": [], "summary": "overwrite"}, {"followups": [{"question_id": "unknown"}]}])
def test_unqualified_supplement_cannot_replace_retained_fields(sample, reply):
    context, prepared = base.prepared_sample(sample)
    with pytest.raises(AnalysisRejected):
        completion.parse_reply(json.dumps(reply), ["followups"], prepared, context, {})


def test_incomplete_c3_sections_reach_c6_without_invented_missing_fields(sample):
    context, prepared = base.prepared_sample(sample)
    answer = base.answer_for(prepared, context)
    answer.pop("followups")
    received = units.receive(json.dumps(answer), prepared, context, {}, "00000000-0000-0000-0000-000000000078")
    restored = received["analysis"]
    previous = {"analysis": restored, "validation": "structure_scope_checked", "source_map": prepared["source_map"],
        "basis": {"stage_delivery": units.summary(received, "00000000-0000-0000-0000-000000000079"),
                  "citation_review": received["quality"]}}
    result = followup.build("C6", context, prepared, {}, previous=previous,
        prior_id="00000000-0000-0000-0000-000000000077", extra={"comparison": {"state": "initial", "result_id": None}})
    assert result["ready"]
    row = next(row for row in result["followup_boundary"]["records"] if row["block"] == "C3")
    assert row["ref"]["role"] == "prior_analysis" and row["value"]["summary"] == restored["summary"]
    assert row["value"]["missing_sections"] == ["followups"] and "followups" not in row["value"]
    assert "C3仅完成已列出的部分" in result["messages"][1]["content"]
