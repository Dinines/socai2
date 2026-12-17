"""The final I schema must encode the exact private positions and evidence limits."""
from copy import deepcopy
from types import SimpleNamespace

import pytest
import test_socai2_incident_batch_plan as planning
from app.socai2 import incident_batch_contract as contract
from app.socai2 import incident_batch_synthesis as synthesis
from app.socai2.baseline_store import StoreError, encoded
from app.socai2.model_protocol import DEEPSEEK_PROTOCOL, prepare_request
from jsonschema import Draft202012Validator
from test_socai2_incident_batch_synthesis import answer_for, envelope, plan
from test_socai2_incident_synthesis_compact import receive

run = planning.run


def scoped(prepared, context, parts):
    context = dict(context, synthesis_protocol=synthesis.SCOPED_SYNTHESIS)
    reservation = contract.prepare_synthesis(prepared, context)
    packet = contract.prepare_synthesis(prepared, context, parts)
    final = packet["prepared"]
    review = final["batch_review"]
    slots = review["private_slots"]
    answer = answer_for(packet)
    rows = answer["members"]
    answer["member_texts"] = [
        {"s": row["state"], "t": row["assessment"], "l": row["limitations"]}
        for row in rows[:len(slots) + int(len(slots) < len(rows))]]
    answer["members"] = [
        {"alert_ref": a, "t": slots.get(a, len(slots) + 1), "r": row["source_ids"] if a in slots else []}
        for row in reversed(rows) for a in (row["alert_ref"],)]
    wire = {"model": "model", "temperature": 0, "max_tokens": 1, "messages": packet["messages"],
            "response_format": {"type": "json_schema", "json_schema": {
                "name": synthesis.SCOPED_SYNTHESIS, "strict": True, "schema": packet["schema"]}}}
    request = {"reserved_token_upper_bound": 1, "body": wire, "source_map": final["source_map"],
               "incident_boundary": {"member_aliases": final["member_aliases"]},
               "batch": {"phase": "synthesis", "member_aliases": final["member_aliases"],
                         "review": deepcopy(review)}}
    return packet, answer, request, reservation


def relation_packet(count):
    prepared, context, parts = plan()
    context["relations"] = context["relations"][:count]
    return scoped(prepared, context, parts)


@pytest.mark.parametrize("checks,private", [(0, 0), (1, 2), (2, 3)])
def test_reserved_and_actual_private_slots_on_every_wire(checks, private):
    packet, answer, request, upper = relation_packet(checks)
    review = request["batch"]["review"]
    assert len(review["private_slots"]) == private
    assert list(review["private_slots"].values()) == list(range(1, private + 1))
    assert packet["schema"]["properties"]["member_texts"]["minItems"] == private + int(private < 3)
    assert len(packet["schema"]["$defs"]["Member"]["anyOf"]) == private + int(private < 3)
    assert Draft202012Validator(packet["schema"]).is_valid(answer)
    assert receive(packet, answer, request)["rejection"] is None
    assert len(encoded(packet["schema"])) <= len(encoded(upper["schema"]))
    assert len(encoded(packet["messages"])) <= len(encoded(upper["messages"]))
    wire = request["body"]
    for body in (wire, prepare_request(SimpleNamespace(provider=DEEPSEEK_PROTOCOL), wire),
                 prepare_request(SimpleNamespace(schema_profile="vllm_grammar_v1"), wire, max_structure_whitespace=2)):
        reversed_review = deepcopy(review)
        for key in ("private_slots", "rows"):
            reversed_review[key] = dict(reversed(reversed_review[key].items()))
        synthesis.check_synthesis_wire(body, reversed_review)
        with pytest.raises(StoreError):
            synthesis.check_synthesis_wire(body, {"synthesis_protocol": synthesis.TEMPLATE_SYNTHESIS})
        wrong = deepcopy(reversed_review)
        wrong["private_slots"]["foreign"] = 1
        with pytest.raises(StoreError):
            synthesis.check_synthesis_wire(body, wrong)


@pytest.mark.parametrize("defect", ["swapped", "implicit", "shared", "ordinary", "bool", "source", "one_side"])
def test_private_positions_and_whole_relationship_required(defect):
    packet, answer, request, _ = relation_packet(1)
    slots = request["batch"]["review"]["private_slots"]
    left, right = [row for row in answer["members"] if row["alert_ref"] in slots]
    normal, = [row for row in answer["members"] if row["alert_ref"] not in slots]
    if defect == "swapped":
        left["t"], right["t"] = right["t"], left["t"]
    elif defect == "implicit":
        left["r"] = []
    elif defect == "shared":
        right["t"] = left["t"]
    elif defect == "ordinary":
        normal["t"] = left["t"]
    elif defect == "bool":
        left["t"] = True
    elif defect == "source":
        ids = answer["findings"][0]["source_ids"]
        sources = request["source_map"]
        ids[0] = next(s for s, row in sources.items() if s not in ids and row["alert_ids"] == sources[ids[0]]["alert_ids"])
    elif defect == "one_side":
        question = answer["open_questions"][0]
        question["alert_refs"] = question["alert_refs"][:-1]
        question["source_ids"].pop()
    if defect not in {"source", "one_side"}:
        assert not Draft202012Validator(packet["schema"]).is_valid(answer)
    result = receive(packet, answer, request)
    assert result["rejection"] and not result["retained_units"]
    if defect == "source":
        assert result["rejection"] == "incident_batch_endpoint_missing"
    if defect == "one_side":
        assert result["rejection"] == "incident_batch_unresolved_gap_missing"


def many_members():
    prepared = planning.view(41, 8)
    prepared["data"]["omissions"] = {}
    for source in prepared["source_map"].values():
        source["ref"].update(row_keys=[], external=None)
    context = contract.batch_context(prepared)
    aliases = list(prepared["member_aliases"].values())
    context["parts"] = [aliases[:-1], aliases[-1:]]
    parts = []
    for n, names in enumerate(context["parts"], 1):
        local = {"member_aliases": {aid: a for aid, a in prepared["member_aliases"].items() if a in names},
                 "source_map": prepared["source_map"], "part_protocol": contract.PART_PROTOCOL}
        rows = [{"alert_ref": a, "state": "unresolved", "assessment": "unknown", "gap": "context",
                 "support": context["fields"][a][0]["source_id"], "counterevidence": [],
                 "cross_check": "none", "exception": False} for a in names]
        parts.append(contract.check_part(envelope({"members": rows}), local, n, context))
    return scoped(prepared, context, parts)


@pytest.mark.parametrize("kind,cap", [("unresolved", 30), ("question", 30), ("inferred", 40)])
def test_only_evidenced_scopes_within_each_limit(run, kind, cap):
    packet, answer, request, _ = many_members()
    rows = request["batch"]["review"]["rows"]
    schema = Draft202012Validator(packet["schema"])
    for n in (cap, cap + 1):
        names = list(rows)[:n]
        sources = [rows[name]["support"] for name in names]
        scope = {"alert_refs": names, "source_ids": sources}
        if kind != "question":
            answer["findings"] = [{**scope, "state": kind, "statement": "本组已记录活动，身份仍待核实。",
                "counterevidence_ids": [], "check_ids": [], "limitations": ["缺少身份依据"],
                "determination": "unresolved" if kind == "unresolved" else "limited"}]
        if kind != "inferred":
            answer["open_questions"] = [{**scope, "text": "记录能否独立确认身份？",
                                          "evidence_requirements": ["关联的身份记录"]}]
        assert schema.is_valid(answer) == (n == cap)
        result = receive(packet, answer, request)
        assert (result["rejection"] is None) == (n == cap)
