"""One V5 original may yield several owner-specific Case materials."""
from copy import deepcopy
from uuid import uuid4

import pytest
from app.socai2 import incident_batch_contract as batch
from app.socai2.baseline_store import encoded
from app.socai2.case_incident_material import bindings, project, source_members
from app.socai2.case_incident_receipt import check_index
from app.socai2.runtime_policy import DIRECT_SYNTHESIS
from test_socai2_incident_batch_synthesis import answer_for
from test_socai2_incident_template_receipt import request_for
from test_socai2_incident_v5 import envelope, inputs, wire


def packet_and_reply():
    prepared, context, signed = inputs()
    context["selected_aliases"] = list("ACBD")
    packet = batch.prepare_synthesis(prepared, context, signed)
    request = request_for(packet)
    request["body"] = wire(packet)
    reply = answer_for(packet)
    members = {m["alert_ref"]: m for m in reply["members"]}
    reply["members"] = [dict(members[name], kind="single", reason="required", limitations=["身份尚待核对"],
                              counterevidence_ids=[]) for name in ("D", "C")]
    group, = packet["prepared"]["batch_review"]["candidate_groups"]
    reply["members"].insert(1, {"kind": "group", "group_ref": group["group_ref"],
                                "applies_to": ["B", "A"], "assessment": "原始记录可核实该活动。", "limitations": []})
    return packet, request, reply


def signed_reply(*, split=False, data=None):
    packet, request, reply = deepcopy(data) if data else packet_and_reply()
    review = request["batch"]["review"]
    if split:
        group = reply["members"].pop(1)
        reply["members"].extend({"kind": "single", "reason": "distinct", "alert_ref": name,
            "state": review["rows"][name]["state"], "assessment": group["assessment"], "limitations": [],
            "source_ids": [review["rows"][name]["support"]], "counterevidence_ids": []} for name in ("A", "B"))
    payload = envelope(reply)
    receipt = batch.check_synthesis(payload, packet["prepared"], uuid4(),
        {"usage_state": "reported", "total_tokens": 1}, request)
    assert receipt["rejection"] is None and receipt["delivery"]["state"] == "complete"
    analysis = receipt["analysis"]
    for saved, raw in zip(analysis["findings"], reply["findings"], strict=True):
        for key in ("source_ids", "counterevidence_ids", "check_ids", "determination"):
            assert saved[key] == raw[key]
    response = {"synthesis_protocol": DIRECT_SYNTHESIS, "raw": payload,
                "validated_members": deepcopy(receipt["validated_members"]),
                "scope_metrics": {**receipt["scope_metrics"], "received_analysis_bytes": len(encoded(analysis))}}
    selected = [m["alert_id"] for m in analysis["members"]]
    source = {"members": [], "input_selection": {"selected_alert_ids": selected}}
    return request, receipt, response, source


def material(request, receipt, response, source):
    analysis = receipt["analysis"]
    index = check_index(receipt, request, analysis, response=response)
    return project(receipt, analysis, source, str(uuid4()), request["source_map"], member_index=index)


def test_single_original_interleaved_members():
    request, receipt, response, source = signed_reply()
    units, _ = material(request, receipt, response, source)
    path = "$.members[1]"
    grouped, = [u for u in receipt["retained_units"] if u["path"] == path]
    assert grouped["declared_scope"] == {"alert_refs": ["A", "B"]}
    assert receipt["use"]["material_paths"].count(path) == 1
    members = [u for u in units if u["path"].startswith("$.members[")]
    assert [u["path"] for u in members] == [path, "$.members[2]", path, "$.members[0]"]
    for row, unit in zip(receipt["validated_members"], members, strict=True):
        assert unit["scope"] == {"alert_ids": [row["alert_id"]]}
        assert unit["source_refs"] == [request["source_map"][sid]["ref"] for sid in row["source_ids"]]
    assert members[0]["source_refs"] != members[2]["source_refs"]
    assert members[0]["value"] == members[2]["value"]
    assert len([f for f in receipt["result"].findings if f.id.startswith("member:")]) == 4


def test_regrouping_alone_is_not_new_memory():
    data = packet_and_reply()
    before, initial = material(*signed_reply(data=data))
    after, changed = material(*signed_reply(data=data, split=True))
    assert before != after
    assert initial == changed


def test_partial_case_preserves_full_relationship_and_question_scope():
    request, receipt, response, source = signed_reply()
    projected, _ = material(request, receipt, response, source)
    incident_id = str(uuid4())
    selected = source["input_selection"]["selected_alert_ids"]
    # One member from the shared judgment, one from the two-ended relationship.
    case_members = selected[:2]
    incident = {"analysis_material": {"input_selection": source["input_selection"], "units": projected}}
    frozen = bindings(incident_id, incident, case_members)
    shared = [b for b in frozen.values() if b.unit["path"] == "$.members[1]"]
    assert [b.alert_ids for b in shared] == [[selected[0]], []]
    for field in ("findings", "open_questions"):
        path, bound = next((k, b) for k, b in frozen.items() if b.unit["path"] == f"$.{field}[0]")
        original = sorted(receipt["analysis"][field][0]["alert_ids"])
        assert original == sorted([selected[1], selected[3]])
        assert bound.metadata()["original_scope"] == {"alert_ids": original}
        assert bound.alert_ids == source_members(incident, path, case_members) == [selected[1]]
        assert len(bound.unit["source_refs"]) == 2
        if field == "findings":
            assert bound.unit["value"]["determination"] == "unresolved"


@pytest.mark.parametrize("fault", ["path", "span", "index", "validation", "use", "refs", "selection", "bytes"])
def test_readback_rejects_mismatches(fault):
    request, receipt, response, source = signed_reply()
    signed = [u for u in receipt["retained_units"] if u["kind"] == "members"]
    if fault == "path":
        signed[0]["path"], signed[1]["path"] = signed[1]["path"], signed[0]["path"]
        receipt["use"]["material_paths"] = [u["path"] for u in receipt["retained_units"]]
    elif fault == "span":
        signed[0]["value_span"][1] += 1
    elif fault == "index":
        receipt["analysis"]["members"].reverse()
    elif fault == "validation":
        response["validated_members"].pop()
    elif fault == "use":
        receipt["use"]["material_paths"].pop()
    elif fault == "refs":
        signed[1]["resolved_refs"].reverse()
    elif fault == "selection":
        source["input_selection"]["selected_alert_ids"].reverse()
    elif fault == "bytes":
        response["scope_metrics"]["projection_bytes"] += 1
    with pytest.raises(ValueError):
        material(request, receipt, response, source)


def test_polarity_is_attached_to_sources_before_sorting():
    request, receipt, response, source = signed_reply()
    analysis = receipt["analysis"]
    index = check_index(receipt, request, analysis, response=response)
    finding, = [u for u in receipt["retained_units"] if u["kind"] == "findings"]
    first, second = finding["resolved_refs"][:2]
    def signal(counter):
        analysis["findings"][0]["counterevidence_ids"] = [counter["source_id"]]
        return project(receipt, analysis, source, str(uuid4()), request["source_map"], member_index=index)
    units, initial = signal(second)
    finding["resolved_refs"].reverse()
    reordered, same = signal(second)
    assert units != reordered and initial == same
    assert initial != signal(first)[1]


def test_refusal_does_not_expand_truncated_answer():
    packet, request, reply = packet_and_reply()
    payload = envelope(reply)
    payload["choices"][0]["finish_reason"] = "length"
    receipt = batch.check_synthesis(payload, packet["prepared"], uuid4(),
        {"usage_state": "reported", "total_tokens": 1}, request)
    assert receipt["invalid_units"][0]["reason_code"] == "incident_batch_synthesis_incomplete"
    assert "projection_bytes" not in receipt["scope_metrics"]
    assert not receipt["validated_members"] and not receipt["use"]["material_paths"]
    assert check_index(receipt, request, {}, response={"synthesis_protocol": DIRECT_SYNTHESIS}) == {}
