"""V3 binds final member prose without changing the public incident analysis."""
from copy import deepcopy
from types import SimpleNamespace

import pytest
from app.socai2 import incident_batch_contract as contract
from app.socai2 import incident_batch_synthesis as synthesis
from app.socai2.baseline_store import StoreError, encoded
from app.socai2.model_protocol import DEEPSEEK_PROTOCOL, prepare_request
from test_socai2_incident_batch_synthesis import answer_for, evaluate, plan
from test_socai2_incident_synthesis_compact import receive


def candidate(*, special=False):
    prepared, context, parts = plan(counter=special)
    if not special:
        context["relations"] = []
    old = contract.prepare_synthesis(prepared, context, parts)
    item = contract.prepare_synthesis(prepared, dict(context, synthesis_protocol=synthesis.TEMPLATE_SYNTHESIS), parts)
    reply = answer_for(old)
    if special:
        finding = reply["findings"][0]
        finding["counterevidence_ids"] = [finding["source_ids"].pop()]
        finding["source_ids"].append(reply["members"][-1]["source_ids"][0])
    reply["members"].reverse()  # Force a different order from the frozen rows.
    texts = [{"s": row["state"], "t": row["assessment"], "l": row["limitations"]} for row in reply["members"]]
    bindings = [{"alert_ref": row["alert_ref"], "t": i if special else 1, "r": row["source_ids"] if special else []}
                for i, row in enumerate(reply["members"], 1)]
    raw = deepcopy({**reply, "member_texts": texts if special else texts[:1], "members": bindings})
    saved = item["prepared"]
    wire = {"model": "model", "temperature": 0, "max_tokens": 1, "messages": item["messages"],
            "response_format": {"type": "json_schema", "json_schema": {
                "name": synthesis.TEMPLATE_SYNTHESIS, "strict": True, "schema": item["schema"]}}}
    request = {"reserved_token_upper_bound": 1, "body": wire, "source_map": deepcopy(saved["source_map"]),
               "incident_boundary": {"member_aliases": saved["member_aliases"]},
               "batch": {"phase": "synthesis", "member_aliases": saved["member_aliases"],
                         "review": deepcopy(saved["batch_review"])}}
    return old, reply, item, raw, request


@pytest.mark.parametrize("special", [False, True])
def test_complete_answer_expands_in_wire_order_with_same_signs(special):
    old, reply, item, raw, request = candidate(special=special)
    untouched = deepcopy(raw)
    review = request["batch"]["review"]
    assert synthesis.expand_members(raw["members"], raw["member_texts"], review) == reply["members"]
    result = receive(item, raw, request)
    legacy = evaluate(old, reply)
    assert result["rejection"] is None and result["result"] is not None
    assert result["analysis"] == legacy["analysis"] and result["result"] == legacy["result"]
    assert raw == untouched


def test_template_signature_and_empty_source_array_for_all_supported_wires():
    _, _, _, _, request = candidate()
    wire, review = request["body"], request["batch"]["review"]
    for body in (wire, prepare_request(SimpleNamespace(provider=DEEPSEEK_PROTOCOL), wire),
                 prepare_request(SimpleNamespace(schema_profile="vllm_grammar_v1"), wire, max_structure_whitespace=2)):
        synthesis.check_synthesis_wire(body, review)
        fmt = body.get("response_format") or body["text"]["format"]
        schema = fmt["format"]["json_schema"] if fmt["type"] == "structural_tag" else fmt.get("json_schema", fmt)["schema"]
        member = schema["$defs"]["Member"]
        assert member["properties"]["r"].get("minItems", 0) == 0
        with pytest.raises(StoreError):
            synthesis.check_synthesis_wire(body, {"synthesis_protocol": synthesis.COMPACT_SYNTHESIS})
        with pytest.raises(StoreError):
            synthesis.check_synthesis_wire(body, review, {})
        member["properties"]["t"]["type"] = "string"
        with pytest.raises(StoreError):
            synthesis.check_synthesis_wire(body, review)


@pytest.mark.parametrize("index", [False, True, 0, -1, 1.0, 2, "1"])
def test_text_number_is_a_strict_integer_within_answer(index):
    _, _, item, raw, request = candidate()
    raw["members"][0]["t"] = index
    assert receive(item, raw, request)["rejection"] == synthesis.PROTOCOL_ERROR


@pytest.mark.parametrize("field,value", [
    ("gap", "identity"), ("state", "summarized"), ("assessment", "observed"), ("assessment", "conflict"),
    ("exception", True), ("cross_check", "identity"), ("counterevidence", ["extra"]),
])
def test_differing_or_special_local_rows_cannot_share(field, value):
    _, _, _, raw, request = candidate()
    review = request["batch"]["review"]
    binding = raw["members"][-1]
    row = review["rows"][binding["alert_ref"]]
    binding["r"] = [row["support"]]
    row[field] = value
    with pytest.raises(StoreError, match=synthesis.PROTOCOL_ERROR):
        synthesis.expand_members(raw["members"], raw["member_texts"], review)


@pytest.mark.parametrize("invalid", [
    "foreign", "unused", "duplicate", "missing", "counter", "endpoint", "shared", "row", "map", "wire", "expanded",
])
def test_template_failures_never_reach_delivery(invalid):
    _, _, item, raw, request = candidate(special=invalid in {"counter", "endpoint", "shared"})
    first, last = raw["members"][0], raw["members"][-1]
    rows = request["batch"]["review"]["rows"]
    if invalid == "foreign":
        first["r"] = [rows[last["alert_ref"]]["support"]]
    elif invalid == "unused":
        raw["member_texts"].append(raw["member_texts"][0])
    elif invalid == "duplicate":
        first["alert_ref"] = last["alert_ref"]
    elif invalid == "missing":
        raw["members"].pop()
    elif invalid == "counter":
        first["r"].extend(rows[first["alert_ref"]]["counterevidence"])
    elif invalid == "endpoint":
        last["r"] = []
    elif invalid == "shared":
        last["t"] = first["t"]
        raw["member_texts"].pop()
    elif invalid == "row":
        rows[last["alert_ref"]]["support"] = rows[first["alert_ref"]]["support"]
    elif invalid == "map":
        request["source_map"].clear()
    elif invalid == "wire":
        raw["diagnosis"]["limitations"] = ["量" * 1500]
        assert len(encoded(raw)) > item["max_output_bytes"]
    elif invalid == "expanded":
        raw["member_texts"][0]["t"] = "文" * 600
        assert len(encoded(raw)) <= item["max_output_bytes"]
    result = receive(item, raw, request)
    assert result["rejection"] and not result["retained_units"] and not result["validated_members"]
    if invalid in {"wire", "expanded"}:
        assert result["rejection"] == "incident_batch_output_too_large"


def test_worst_case_uses_all_references_and_largest_index_width():
    for n in (1, 9, 10, 56, 100):
        assert synthesis.template_overhead(n) == 17 + n * (7 + len(str(n)))
