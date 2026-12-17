"""A compact I reply must still prove the same members, exceptions and checks."""
import json
from copy import deepcopy
from types import SimpleNamespace
from uuid import uuid4

import pytest
import test_socai2_incident_batch_plan as planning
from app.socai2 import incident_batch_contract as contract
from app.socai2 import incident_batch_plan as planner
from app.socai2 import incident_batch_synthesis as synthesis
from app.socai2.baseline_store import StoreError, encoded
from app.socai2.case_incident_receipt import check_index
from app.socai2.model_protocol import DEEPSEEK_PROTOCOL, prepare_request
from test_socai2_incident_batch_synthesis import answer_for, envelope, evaluate, plan

run = planning.run


@pytest.mark.asyncio
@pytest.mark.parametrize("count,mode", [
    (40, "legacy"), (56, "frozen-short"), (56, "frozen-v3"), (56, "scoped"),
    (64, "short"), (72, "blocked"),
])
async def test_choose_only_when_needed_and_still_stop_at_the_cap(run, count, mode):
    material = planning.view(count, 900)
    replay = {"frozen-short": synthesis.COMPACT_SYNTHESIS, "frozen-v3": synthesis.TEMPLATE_SYNTHESIS}.get(mode)
    result = await planner.plan_incident(material, reason="incident_message_too_large", replay_protocol=replay, **run)
    frozen = result["receipt"]
    assert sum(len(p["member_aliases"]) for p in frozen["parts"]) == count
    if mode == "blocked":
        assert frozen["mode"] == "not_sent"
        assert frozen["reason"] == "incident_batch_synthesis_output_too_large"
        return
    assert frozen["reason"] is None
    cap = planner.active_policy().model.output_tokens["I"]
    reserve = frozen["reserve"]
    assert reserve["max_output_bytes"] <= cap and reserve["model_calls"] == len(frozen["parts"]) + 1
    if mode == "legacy":
        assert "synthesis_protocol" not in frozen and "expanded_output_bytes" not in reserve
    elif mode in {"frozen-v3", "scoped"}:
        assert frozen["synthesis_protocol"] == (synthesis.TEMPLATE_SYNTHESIS if replay else synthesis.SCOPED_SYNTHESIS)
        assert reserve["expanded_output_bytes"] == reserve["max_output_bytes"] + 32 * count - 521 > cap
    else:
        assert frozen["synthesis_protocol"] == synthesis.COMPACT_SYNTHESIS
        assert reserve["expanded_output_bytes"] == reserve["max_output_bytes"] + 32 * count > cap
        if mode == "short":
            assert reserve["max_output_bytes"] + synthesis.template_overhead(count) > cap


def inputs():
    prepared, context, parts = plan(counter=True)
    old = contract.prepare_synthesis(prepared, context, parts)
    new = contract.prepare_synthesis(prepared, dict(context, synthesis_protocol=synthesis.COMPACT_SYNTHESIS), parts)
    reply = answer_for(old)
    finding = reply["findings"][0]
    finding["counterevidence_ids"] = [finding["source_ids"].pop()]
    finding["source_ids"].append(reply["members"][-1]["source_ids"][0])
    short = deepcopy(reply)
    keys = {"state": "s", "assessment": "t", "source_ids": "r", "limitations": "l"}
    short["members"] = [{keys.get(k, k): v for k, v in row.items()} for row in reply["members"]]
    saved = new["prepared"]
    wire = {"model": "model", "temperature": 0, "max_tokens": 1, "messages": new["messages"],
            "response_format": {"type": "json_schema", "json_schema": {
        "name": synthesis.COMPACT_SYNTHESIS, "strict": True, "schema": new["schema"]}}}
    request = {"reserved_token_upper_bound": 1, "body": wire,
               "incident_boundary": {"member_aliases": saved["member_aliases"]},
               "batch": {"phase": "synthesis", "member_aliases": saved["member_aliases"],
                         "review": deepcopy(saved["batch_review"])}}
    return old, new, reply, short, request


def receive(new, short, request):
    return contract.check_synthesis(envelope(short), new["prepared"], uuid4(),
                                    {"usage_state": "reported", "total_tokens": 1}, request)


def test_lossless_member_mapping_preserves_evidence_signs_and_raw_positions():
    old, new, reply, short, request = inputs()
    assert old["max_output_bytes"] - new["max_output_bytes"] == 32 * len(short["members"])
    assert len(encoded(reply)) - len(encoded(short)) == 32 * len(short["members"])
    assert old["prepared"]["source_map"] == new["prepared"]["source_map"]
    assert old["schema"]["properties"] == new["schema"]["properties"]
    review = request["batch"]["review"]
    legacy = evaluate(old, reply)
    result = receive(new, short, request)
    assert result["rejection"] is None and result["result"] is not None
    assert result["analysis"] == legacy["analysis"] and result["result"] == legacy["result"]
    assert result["result"].findings[-1].counterevidence
    # The common unit receiver joins both directions before the executor
    # stores the signed finding. Restore that persisted view for C1.
    for saved, original in zip(result["analysis"]["findings"], reply["findings"], strict=True):
        for key in ("source_ids", "counterevidence_ids", "check_ids", "determination"):
            saved[key] = original[key]
    check_index(result, request, result["analysis"], response={"synthesis_protocol": review["synthesis_protocol"]})
    with pytest.raises(ValueError):
        check_index(result, request, result["analysis"], response={})
    units = [u for u in result["retained_units"] if u["kind"] == "members"]
    for raw, unit in zip(short["members"], units, strict=True):
        start, end = unit["value_span"]
        assert json.loads(result["content"][start:end]) == raw == unit["value"]
    assert evaluate(old, short)["result"] is None


def test_compact_protocol_matches_request_for_named_and_structural_wire():
    _, _, _, _, request = inputs()
    wire, review = request["body"], request["batch"]["review"]
    for body in (wire, prepare_request(SimpleNamespace(provider=DEEPSEEK_PROTOCOL), wire),
                 prepare_request(SimpleNamespace(schema_profile="vllm_grammar_v1"), wire, max_structure_whitespace=2)):
        synthesis.check_synthesis_wire(body, review)
        with pytest.raises(StoreError):
            synthesis.check_synthesis_wire(body, {})
        with pytest.raises(StoreError):
            synthesis.check_synthesis_wire(body, review, {})


@pytest.mark.parametrize("violation", [
    "missing_key", "extra_key", "wrong_type", "member", "foreign", "counter", "relation",
    "gap", "bytes", "version", "other_version", "wire", "duplicate",
])
def test_bad_short_answer_never_borrows_capacity_or_reverts_to_legacy(violation):
    _, new, _, short, request = inputs()
    row = short["members"][0]
    if violation == "missing_key":
        row.pop("l")
    elif violation == "extra_key":
        row["state"] = row["s"]
    elif violation == "wrong_type":
        row["t"] = []
    elif violation == "member":
        short["members"].pop()
    elif violation == "foreign":
        row["r"] = short["members"][1]["r"]
    elif violation == "counter":
        short["findings"][0]["counterevidence_ids"] = []
    elif violation == "relation":
        short["findings"][0]["check_ids"].pop()
    elif violation == "gap":
        short["open_questions"].clear()
    elif violation == "bytes":
        new["prepared"]["batch_review"]["output_limit"] = len(encoded(short)) - 1
        request["batch"]["review"] = deepcopy(new["prepared"]["batch_review"])
    elif violation == "version":
        request["batch"]["review"].pop("synthesis_protocol")
    elif violation == "other_version":
        request["batch"]["review"]["synthesis_protocol"] = None
    elif violation == "wire":
        request["body"]["response_format"]["json_schema"]["name"] = synthesis.LEGACY_SYNTHESIS
    elif violation == "duplicate":
        short["members"][1] = row
    rejected = receive(new, short, request)
    assert rejected["result"] is None and rejected["rejection"]
    assert not rejected["retained_units"] and not rejected["use"]["conclusion_available"]
