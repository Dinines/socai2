"""Native single-pass C6: known incomplete JSON can request just the unanswered core."""
import json
from copy import deepcopy
from types import SimpleNamespace
from uuid import uuid4

import pytest
import test_socai2_c6_statement_generation as generation
from app.socai2 import case_c6_completion as core
from app.socai2 import case_c6_delivery as delivery
from app.socai2.baseline_analysis_contract import AnalysisRejected
from app.socai2.baseline_execution_schema import compact_execution_wire
from app.socai2.baseline_reasoning import reasoning_body
from app.socai2.case_followup_output import final_format
from app.socai2.stage_delivery import decoded_unit
from jsonschema import Draft202012Validator

configured, sample, request_case = generation.configured, generation.sample, generation.request_case


def prefix(request_case, *, finish="stop", retain=False):
    request, context, comparison = request_case
    fmt = final_format(request, context, comparison)
    raw = generation.followup.final_answer(*request_case)
    analysis = raw["analysis"]
    first = {"analysis": {"summary": analysis["summary"]}}
    rest = {"analysis": {k: deepcopy(analysis[k]) for k in ("members", "questions")},
            "conclusion": raw["conclusion"], "business_verdict": raw["business_verdict"]}
    if retain:
        for key in ("members", "questions"):
            first["analysis"][key] = [rest["analysis"][key].pop(0)]
    text = json.dumps(first, ensure_ascii=False)[:-2] + ', "followups": [{"source_ids": ['
    request["received_finish_reason"] = finish
    request["c6_delivery"] = delivery.receive(text, *request_case, uuid4(), finish_reason=finish)
    request["input_artifact_ids"] = []
    return text, rest, fmt


def extra_for(request, missing):
    payload = {**request, "body": {"messages": deepcopy(request["messages"])}}
    extra = core.prepare(request, payload, {"missing": missing, "initial_response_artifact_id": str(uuid4()),
        "initial_receipt_id": str(uuid4()), "plan_artifact_id": str(uuid4())})
    assert extra["messages"][1:-1] == request["messages"][1:]
    assert extra["source_map"] == request["source_map"]
    extra.update(received_finish_reason="stop", original_content_path=delivery.CONTENT_PATH)
    extra["citation_review"]["original_response_artifact_id"] = str(uuid4())
    return extra


@pytest.mark.parametrize(("finish", "retain"), [("stop", False), ("length", True)])
def test_core_subset_original_spans_and_partial_qualification(request_case, finish, retain):
    request, context, comparison = request_case
    text, rest, fmt = prefix(request_case, finish=finish, retain=retain)
    first = deepcopy(request["c6_delivery"])
    missing = core.targets(request, context)
    extra = extra_for(request, missing)
    for provider, profile in (("chat_completions", "standard"), ("chat_completions", "vllm_grammar_v1"),
                              ("deepseek_responses", "standard")):
        gateway = SimpleNamespace(provider=provider, model="offline", schema_profile=profile)
        body = reasoning_body(gateway, "C6", extra["messages"], core.core_format(fmt, missing),
            wire_transform=lambda data: compact_execution_wire(data, reachable_only=True))
        schema = body["text"]["format"]["schema"] if "text" in body else body["response_format"]["json_schema"]["schema"]
        assert Draft202012Validator(schema).is_valid(rest)
        assert not Draft202012Validator(schema).is_valid({**rest, "impact": {}})
    delta = json.dumps(rest, ensure_ascii=False)
    core.parser(extra, first, context, comparison)(delta)
    assert request["c6_delivery"] == first
    combined = extra["c6_delivery"]
    assert combined["use"]["adoption_eligible"] and combined["delivery"]["state"] == "partial"
    assert combined["full_delivery"] is None and combined["parse"]["truncated"]
    assert any(g["reason_code"] == "json_incomplete" for g in combined["missing_units"])
    assert len(combined["retained_units"]) == len({u["path"] for u in combined["retained_units"]})
    for unit in combined["retained_units"]:
        source = delta if unit["path"].startswith("$.supplement.") else text
        original = {"raw": {"choices": [{"message": {"content": source}}]}}
        assert decoded_unit(original, unit["original_content_path"], unit["value_span"], unit["value_sha256"]) == unit["value"]


@pytest.mark.parametrize("section", ["members", "conclusion"])
def test_single_missing_section_does_not_redo_other_core(request_case, section):
    request, context, comparison = request_case
    fmt = final_format(*request_case)
    initial = generation.followup.final_answer(*request_case)
    if section == "conclusion":
        remaining = {"conclusion": initial.pop("conclusion")}
    else:
        remaining = {"analysis": {"members": initial["analysis"].pop("members")}}
    initial["analysis"] = {k: v for k, v in initial["analysis"].items() if k in {"members", "questions"}}
    initial = {k: v for k, v in initial.items() if k in {"analysis", "business_verdict", "conclusion"}}
    text = json.dumps(initial, ensure_ascii=False)[:-1] + ', "impact": {'
    request["received_finish_reason"] = "stop"
    first = request["c6_delivery"] = delivery.receive(text, *request_case, uuid4())
    request["input_artifact_ids"] = []
    missing = core.targets(request, context)
    assert {k for k, v in missing.items() if v} == {section}
    extra = extra_for(request, missing)
    schema = core.core_format(fmt, missing)["json_schema"]["schema"]
    assert Draft202012Validator(schema).is_valid(remaining)
    core.parser(extra, first, context, comparison)(json.dumps(remaining))
    assert extra["c6_delivery"]["use"]["adoption_eligible"]
    assert extra["c6_delivery"]["retained_units"][:len(first["retained_units"])] == first["retained_units"]


@pytest.mark.parametrize("mode", ["transport", "group", "invalid", "admitted", "unknown", "complete", "empty",
                                  "unresolved_source", "scope_conflict"])
def test_no_second_request_outside_missing_core(request_case, mode):
    request, context, _ = request_case
    prefix(request_case)
    received = request["c6_delivery"]
    if mode == "transport":
        request["transport_stage_delivery"] = {"state": "unknown"}
    elif mode == "group":
        request["case_group_result"] = {"stage": "C6"}
    elif mode == "invalid":
        received["invalid_units"].append({"reason_code": "duplicate_json_key"})
    elif mode == "admitted":
        received["use"]["adoption_eligible"] = True
    elif mode == "unknown":
        request["received_finish_reason"] = None
    elif mode == "complete":
        received["parse"]["reasons"] = []
    elif mode == "empty":
        received["retained_units"] = []
    elif mode == "scope_conflict":
        received["quality"]["issues"].append({"code": "member_source_coverage_missing"})
    elif mode == "unresolved_source":
        received["quality"]["references"].append({"unresolved_ids": [uuid4().hex]})
    assert core.targets(request, context) is None


@pytest.mark.parametrize("mode", ["duplicate", "foreign_source", "missing", "outside", "scope", "multisentence",
                                  "parent", "prefix", "length", "unrequested"])
def test_reject_conflicting_extra_or_incomplete_answer(request_case, mode):
    request, context, comparison = request_case
    _, rest, _ = prefix(request_case, retain=True)
    first = request["c6_delivery"]
    extra = extra_for(request, core.targets(request, context))
    prior = deepcopy(first)
    question = rest["analysis"]["questions"][0]
    if mode == "duplicate":
        rest["analysis"]["questions"].append(question)
    elif mode == "foreign_source":
        rest["analysis"]["members"][0]["evidence_ids"] = [uuid4().hex]
    elif mode == "missing":
        rest["analysis"]["members"].pop()
    elif mode == "outside":
        question["id"] = uuid4().hex
    elif mode == "scope":
        rest["conclusion"]["alert_ids"].pop()
    elif mode == "multisentence":
        question["statements"][0]["text"] += "。另需核验。"
    elif mode == "parent":
        question.update(state="answered", statements=[generation.pending()])
    elif mode == "length":
        extra["received_finish_reason"] = "length"
    elif mode == "unrequested":
        rest["analysis"]["findings"] = []
    text = json.dumps(rest)
    with pytest.raises(AnalysisRejected):
        core.parser(extra, first, context, comparison)(text[:-1] if mode == "prefix" else text)
    assert first == prior and "c6_delivery" not in extra


@pytest.mark.parametrize("qualified", [True, False])
def test_missing_members_and_verdict_use_already_signed_conclusion(request_case, qualified):
    request, context, _ = request_case
    final_format(*request_case)
    original = generation.followup.final_answer(*request_case)
    if not qualified:
        original["conclusion"].update(state="uncertain", statements=[generation.pending()])
    first_body = {"conclusion": original["conclusion"],
                  "analysis": {"questions": original["analysis"]["questions"]}}
    wire = json.dumps(first_body)[:-1] + ","
    request["received_finish_reason"] = "stop"
    first = request["c6_delivery"] = delivery.receive(wire, *request_case, uuid4())
    request["input_artifact_ids"] = []
    missing = core.targets(request, context)
    assert {key for key, flag in missing.items() if flag} == {"business_verdict", "members"}
    extra = extra_for(request, missing)
    supplement = json.dumps({"analysis": {"members": original["analysis"]["members"]},
                             "business_verdict": "malicious"})
    parse = core.parser(extra, first, context, request_case[2])
    if not qualified:
        with pytest.raises(AnalysisRejected, match="business_verdict_needs_observation"):
            parse(supplement)
        assert "c6_delivery" not in extra
        return
    parse(supplement)
    joined = extra["c6_delivery"]
    assert joined["use"]["adoption_eligible"]
    assert joined["retained_output"]["fields"]["business_verdict"] == "malicious"
    assert [u for u in joined["retained_units"] if u["path"] == "$.conclusion"] == [
        u for u in first["retained_units"] if u["path"] == "$.conclusion"]
