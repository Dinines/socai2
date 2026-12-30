"""New C6 requests constrain parent states. Original single-unit checks still apply."""

import hashlib
import json
from copy import deepcopy
from types import SimpleNamespace
from uuid import uuid4

import pytest
import test_socai2_case_followup_boundary as followup
from app.socai2 import case_c6_delivery, case_group_synthesis
from app.socai2.baseline_reasoning import reasoning_body
from app.socai2.case_followup_input import FINAL_STATEMENT_GUIDE, build
from app.socai2.case_followup_output import final_format
from jsonschema import Draft202012Validator

configured, sample = followup.configured, followup.sample


@pytest.fixture
def request_case(sample):
    context, base, prior = followup.fixture(sample)
    comparison = {"state": "initial", "result_id": None}
    request = build("C6", context, base, {}, previous=prior, prior_id=uuid4(), extra={"comparison": comparison})
    assert request["ready"] and request["messages"][0]["content"].count(FINAL_STATEMENT_GUIDE) == 1
    return request, context, comparison


def wire(request_case, *, provider="chat_completions", profile="vllm_grammar_v1", grouped=False):
    request, context, comparison = request_case
    fmt = final_format(request, context, comparison)
    if grouped:
        aliases = list(request["case_boundary"]["member_aliases"].values())
        ctx = {"members": dict.fromkeys(aliases), "relations": [{"left": aliases[0], "right": aliases[1], "id": "R1"}]}
        fmt = case_group_synthesis.synthesis_format(fmt, ctx, [aliases[:1], aliases[1:]])
    gateway = SimpleNamespace(model="offline", provider=provider, schema_profile=profile)
    body = reasoning_body(gateway, "C6", request["messages"], fmt)
    return (body["text"]["format"] if "text" in body else body["response_format"]["json_schema"])["schema"]


def supported(request):
    source = next(sid for sid, item in request["source_map"].items() if item["ref"]["role"] == "observation"
                  and item["ref"]["type"] == "alert_material")
    return {"state": "supported", "support_ids": [source], "counter_ids": [], "text": "字段可核对。"}


def pending():
    return {"state": "unresolved", "support_ids": [], "counter_ids": [], "text": "范围待核对。"}


def receive(request_case, raw):
    return case_c6_delivery.receive(raw, *request_case, uuid4())


@pytest.mark.parametrize(("provider", "profile", "grouped"), [
    ("chat_completions", "standard", False), ("chat_completions", "vllm_grammar_v1", False),
    ("chat_completions", "vllm_grammar_v1", True), ("deepseek_responses", "standard", False),
])
def test_actual_wire_constrains_each_question_and_the_conclusion(request_case, provider, profile, grouped):
    schema = wire(request_case, provider=provider, profile=profile, grouped=grouped)
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    answer = followup.final_answer(*request_case)
    if grouped:
        refs = list(request_case[0]["source_map"])[:2]
        answer["group_checks"] = [{"id": "R1", "source_ids": refs, "counter_ids": [],
                                   "decision": "unresolved", "gap": "context", "reason": "范围待核。"}]
    assert validator.is_valid(answer)
    for name in ("Answer", "Conclusion"):
        assert all(branch["type"] == "object" for branch in schema["$defs"][name]["anyOf"])
    question, conclusion = answer["analysis"]["questions"][0], answer["conclusion"]
    for field, states, unresolved in ((question, ["answered", "not_applicable"], "unresolved"),
                                      (conclusion, ["supported"], "uncertain")):
        original = deepcopy(field)
        for state in states:
            field.update(state=state, statements=[supported(request_case[0])], limitations=["适用范围有限。"])
            assert validator.is_valid(answer)
            field["statements"].append(pending())
            assert not validator.is_valid(answer)
            field["state"] = unresolved
            assert validator.is_valid(answer)
        field.update(original)


def test_receipt_only_cannot_generate_support_or_remove_pending_path(request_case):
    request, context, comparison = request_case
    receipts = {s: item for s, item in request["source_map"].items() if item["ref"]["role"] == "execution_receipt"}
    assert receipts
    schema = wire(({**request, "source_map": receipts}, context, comparison))
    assert "C6Supported" not in schema["$defs"]
    answer = followup.final_answer(*request_case)
    for name, field, state in [("Answer", answer["analysis"]["questions"][0], "unresolved"),
                               ("Conclusion", answer["conclusion"], "uncertain")]:
        validator = Draft202012Validator(schema).evolve(schema=schema["$defs"][name])
        field.update(state=state, statements=[pending()])
        assert validator.is_valid(field)
        field["statements"][0]["support_ids"] = [next(iter(receipts))]
        assert validator.is_valid(field) == (name == "Answer")
        field["statements"][0]["state"] = "supported"
        assert not validator.is_valid(field)


@pytest.mark.parametrize(("state", "kind"), [
    ("answered", "known"), ("not_applicable", "known"), ("unresolved", "known"),
    ("unresolved", "mixed"), ("unresolved", "unreferenced"),
])
def test_legal_parent_states_remain_admissible(request_case, state, kind):
    answer = followup.final_answer(*request_case)
    statement = supported(request_case[0])
    statement["text"] = '字段“v2.1”记录的值为 0.5。'
    statements = {"known": [statement], "mixed": [statement, pending()], "unreferenced": [pending()]}[kind]
    answer["analysis"]["questions"][0].update(state=state, statements=statements, limitations=["范围有限。"])
    conclusion = answer["conclusion"]
    conclusion["state"] = "supported"
    for item in conclusion["statements"]:
        item["state"] = "supported"
    validator = Draft202012Validator(wire(request_case))
    for mixed in (False, True):
        if mixed:
            conclusion["state"] = "uncertain"
            conclusion["statements"].append(pending())
        assert validator.is_valid(answer)
        assert receive(request_case, json.dumps(answer, ensure_ascii=False))["full_delivery"] is not None


def test_gateway_bypass_keeps_three_rejections_and_signed_siblings(request_case):
    answer = followup.final_answer(*request_case)
    questions = answer["analysis"]["questions"]
    validator = Draft202012Validator(wire(request_case))
    assert validator.is_valid(answer)
    questions[2]["statements"][0]["text"] = "需要核对。另有疑问。"
    # Sentence boundaries are checked on the original response, not by a
    # provider-specific regex that can also reject valid single statements.
    assert validator.is_valid(answer)
    for index, state in enumerate(("answered", "not_applicable")):
        questions[index].update(state=state, statements=[supported(request_case[0]), pending()])
    assert not validator.is_valid(answer)
    raw = json.dumps(answer, ensure_ascii=False)
    received = receive(request_case, raw)
    assert received["delivery"]["state"] == "partial" and received["use"]["adoption_eligible"]
    assert received["full_delivery"] is None
    errors = [e["reason_code"] for e in received["invalid_units"]]
    assert len(errors) == 3 and errors.count("c6_pending_statement_requires_pending_parent") == 2
    assert errors.count("c6_statement_needs_one_sentence") == 1
    assert [e["path"] for e in received["missing_units"]] == ["$.analysis.questions"]
    assert any(u["path"] == "$.conclusion" for u in received["retained_units"])
    for unit in received["retained_units"]:
        start, end = unit["value_span"]
        text = raw[start:end]
        assert json.loads(text) == unit["value"]
        assert hashlib.sha256(text.encode()).hexdigest() == unit["value_sha256"]
    assert json.loads(raw) == answer


def test_single_sentence_option_only_narrows_streamed_statement_text(request_case, monkeypatch):
    from dataclasses import replace

    from app.socai2 import runtime_policy

    request, context, comparison = request_case
    fmt = final_format(request, context, comparison)
    original = deepcopy(fmt)
    gateway = SimpleNamespace(model="offline", provider="chat_completions", schema_profile="standard")
    policy = runtime_policy.active_policy()

    def submit(stream):
        return reasoning_body(gateway, "C6", request["messages"], fmt, stream=stream)["response_format"]

    assert submit(True) == original
    selected = replace(policy.model, schema_profile="standard", incident_max_structure_whitespace=None,
                       c6_stream_single_sentence=True)
    with monkeypatch.context() as patch:
        patch.setattr(runtime_policy, "active_policy", lambda: replace(policy, model=selected))
        constrained = submit(True)
        assert fmt == original == submit(False)
    schema = constrained["json_schema"]["schema"]
    Draft202012Validator.check_schema(schema)
    defs = schema["$defs"]
    for key in ("C6Supported", "C6PendingQuestion", "C6PendingConclusion"):
        validator = Draft202012Validator(defs[key]["properties"]["text"])
        assert validator.is_valid("“版本 1.2，地址 192.0.2.1，目标 service.example.test。”")
        assert validator.is_valid("还需核对授权")
        assert not validator.is_valid("尚无授权材料。需要补查。")
        assert not validator.is_valid("情况待核\n请核实。")
        assert not validator.is_valid("是否授权？未证实。")
        assert not validator.is_valid("文" * 1201)
        defs[key]["properties"]["text"] = original["json_schema"]["schema"]["$defs"][key]["properties"]["text"]
    assert constrained == original
