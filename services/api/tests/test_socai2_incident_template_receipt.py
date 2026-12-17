"""The text table is signed once and can never become an extra Case finding."""
from copy import deepcopy
from uuid import uuid4

import pytest
from app.socai2 import incident_batch_synthesis as synthesis
from app.socai2.case_incident_material import project
from app.socai2.case_incident_receipt import check_index
from app.socai2.stage_delivery import decoded_unit
from test_socai2_incident_batch_synthesis import (
    answer_for,
    envelope,
    evaluate,
    inputs,
    plan,
)
from test_socai2_incident_synthesis_compact import receive


def request_for(packet):
    target = packet["prepared"]
    review = target["batch_review"]
    return {"reserved_token_upper_bound": 1, "source_map": target["source_map"],
            "body": {"response_format": {"type": "json_schema", "json_schema": {
                "name": review["synthesis_protocol"], "strict": True, "schema": packet["schema"]}}},
            "incident_boundary": {"member_aliases": target["member_aliases"]},
            "batch": {"phase": "synthesis", "member_aliases": target["member_aliases"],
                      "review": deepcopy(review)}}


def ordinary_members():
    # Keep local observations without cross-part identity links.
    prepared = inputs()
    records = [r for r in prepared["records"] if r["semantic_field"] in {"device.uid", "time"}]
    selected = {sid for r in records for sid in r["source_ids"]}
    prepared.update(records=records, source_map={k: v for k, v in prepared["source_map"].items() if k in selected})
    prepared, context, parts = plan(prepared=prepared)
    legacy = synthesis.prepare_synthesis(prepared, context, parts)
    reply = answer_for(legacy)
    assert not reply["findings"]
    reply["members"].reverse()
    last = reply["members"][-1]
    # One member supplies its own longer, ordered list. The others inherit only support.
    last["source_ids"] = [sid for sid in legacy["prepared"]["source_map"]
                          if sid.startswith(last["alert_ref"] + ".")][::-1]
    assert len(last["source_ids"]) > 1
    version = synthesis.TEMPLATE_SYNTHESIS
    packet = synthesis.prepare_synthesis(prepared, dict(context, synthesis_protocol=version), parts)
    request = request_for(packet)
    compact = {**reply, "member_texts": [{"s": last["state"], "t": last["assessment"],
                                          "l": last["limitations"]}],
               "members": [{"alert_ref": m["alert_ref"], "t": 1, "r": m["source_ids"] if m is last else []}
                           for m in reply["members"]]}
    return packet, compact, request, evaluate(legacy, reply)


def test_shared_text_has_its_own_original_and_only_members_reach_c1():
    packet, reply, request, legacy = ordinary_members()
    original = {"raw": envelope(deepcopy(reply))}
    receipt = receive(packet, reply, request)
    assert receipt["rejection"] is None and receipt["result"] is not None
    assert receipt["analysis"] == legacy["analysis"] and receipt["result"] == legacy["result"]
    check_index(receipt, request, receipt["analysis"], response={"synthesis_protocol": synthesis.TEMPLATE_SYNTHESIS})
    units = receipt["retained_units"]
    for key in ("members", "member_texts"):
        recorded = [u for u in units if u["kind"] == key]
        for i, (raw, unit) in enumerate(zip(reply[key], recorded, strict=True)):
            assert unit["path"] == f"$.{key}[{i}]"
            assert decoded_unit(original, unit["original_content_path"], unit["value_span"],
                                unit["value_sha256"]) == unit["value"] == raw
            if key == "member_texts":
                assert unit["path"] not in receipt["use"]["material_paths"]
                assert not unit["resolved_refs"] and unit["declared_scope"] is None
            else:
                member = receipt["analysis"]["members"][i]
                assert [r["source_id"] for r in unit["resolved_refs"]] == member["source_ids"]
                assert all(r["alert_ids"] == [member["alert_id"]] for r in unit["resolved_refs"])
    selected = list(request["incident_boundary"]["member_aliases"])
    source = {"members": [], "input_selection": {"selected_alert_ids": selected}}
    args = (source, str(uuid4()), request["source_map"])
    assert project(receipt, receipt["analysis"], *args) == project(legacy, legacy["analysis"], *args)


@pytest.mark.parametrize("violation", ["missing_text", "extra_material", "owner", "ref", "position",
                                       "response_protocol", "analysis", "alias", "binding"])
def test_c1_rechecks_template_bindings(violation):
    packet, reply, request, _ = ordinary_members()
    receipt = receive(packet, reply, request)
    assert receipt["rejection"] is None
    response = {"synthesis_protocol": synthesis.TEMPLATE_SYNTHESIS}
    units = receipt["retained_units"]
    text = next(u for u in units if u["kind"] == "member_texts")
    first, other, *_ = [u for u in units if u["kind"] == "members"]
    if violation == "missing_text":
        units.remove(text)
    elif violation == "extra_material":
        receipt["use"]["material_paths"].append(text["path"])
    elif violation == "owner":
        request["source_map"][first["resolved_refs"][0]["source_id"]]["alert_ids"] = other["resolved_refs"][0]["alert_ids"]
    elif violation == "ref":
        first["resolved_refs"] = other["resolved_refs"]
    elif violation == "position":
        first["value_span"] = other["value_span"]
    elif violation == "response_protocol":
        response["synthesis_protocol"] = synthesis.COMPACT_SYNTHESIS
    elif violation == "analysis":
        receipt["analysis"]["members"].reverse()
    elif violation == "alias":
        first["declared_scope"] = other["declared_scope"]
    elif violation == "binding":
        first["value"]["t"] = True
    with pytest.raises(ValueError):
        check_index(receipt, request, receipt["analysis"], response=response)


def test_rejected_template_does_not_create_a_member_or_case_index():
    packet, reply, request, _ = ordinary_members()
    reply.pop("member_texts")
    receipt = receive(packet, reply, request)
    assert receipt["rejection"] and not receipt["retained_units"]
    assert not receipt["analysis"] and not receipt["use"]["material_paths"]
    check_index(receipt, request, receipt["analysis"], response={"synthesis_protocol": synthesis.TEMPLATE_SYNTHESIS})


def scoped_reply():
    """Two distinct cross-part checks and one opposing source in a new mock reply."""
    prepared, context, parts = plan(counter=True)
    version = synthesis.SCOPED_SYNTHESIS
    packet = synthesis.prepare_synthesis(prepared, dict(context, synthesis_protocol=version), parts)
    request = request_for(packet)
    review = request["batch"]["review"]
    rows, slots = review["rows"], review["private_slots"]
    reply = answer_for(synthesis.prepare_synthesis(prepared, context, parts))
    members = {m["alert_ref"]: m for m in reply["members"]}
    assert len(slots) == len(members) == 3 and len(review["checks"]) == 2
    reply["member_texts"] = [{"s": members[a]["state"], "t": members[a]["assessment"],
                              "l": members[a]["limitations"]} for a in sorted(members)]
    reply["members"] = [{"alert_ref": alias, "t": slots[alias], "r": [rows[alias]["support"]]}
                        for alias in sorted(members, reverse=True)]
    finding, question = reply["findings"][0], reply["open_questions"][0]
    reply.update(findings=[], open_questions=[])
    for check in review["checks"]:
        names = [check["left"], check["right"]]
        primary = [rows[name]["support"] for name in names]
        opposing = [sid for name in names for sid in rows[name]["counterevidence"]]
        support = list(dict.fromkeys(s for s in primary + check["source_ids"] if s not in opposing))
        reply["findings"].append(dict(finding, alert_refs=names, source_ids=support,
                                      counterevidence_ids=opposing, check_ids=[check["id"]]))
        reply["open_questions"].append(dict(question, alert_refs=names, source_ids=primary))
    return packet, request, reply


def signed_scoped_reply():
    packet, request, reply = scoped_reply()
    receipt = receive(packet, reply, request)
    assert receipt["rejection"] is None and receipt["result"] is not None
    # Reproduce the signed index stored by incident_batch_execution.
    for saved, raw in zip(receipt["analysis"]["findings"], reply["findings"], strict=True):
        for key in ("source_ids", "counterevidence_ids", "check_ids", "determination"):
            saved[key] = raw[key]
    return request, reply, receipt, {"synthesis_protocol": synthesis.SCOPED_SYNTHESIS}


def test_c1_reads_scoped_findings_and_questions_with_signed_polarity():
    request, reply, receipt, response = signed_scoped_reply()
    check_index(receipt, request, receipt["analysis"], response=response)
    aids = list(request["incident_boundary"]["member_aliases"])
    source = {"members": [], "input_selection": {"selected_alert_ids": aids}}
    result, _ = project(receipt, receipt["analysis"], source, str(uuid4()), request["source_map"])
    by_path = {u["path"]: u for u in result}
    assert sum(len(f["counterevidence_ids"]) for f in reply["findings"]) == 1
    for key in ("findings", "open_questions"):
        for i, raw in enumerate(reply[key]):
            item = by_path[f"$.{key}[{i}]"]
            assert item["scope"]["alert_ids"] == sorted(receipt["analysis"][key][i]["alert_ids"])
            positive, negative = raw["source_ids"], raw.get("counterevidence_ids", [])
            assert item["source_refs"] == [request["source_map"][s]["ref"] for s in positive + negative]
            if key == "findings":
                assert item["value"]["source_directions"] == ["support"] * len(positive) + ["counterevidence"] * len(negative)


@pytest.mark.parametrize("violation", ["slot", "protocol", "finding_order", "question_scope", "question_source", "frozen_owner"])
def test_c1_rejects_mismatched_scoped_receipts(violation):
    request, _, receipt, response = signed_scoped_reply()
    finding = next(u for u in receipt["retained_units"] if u["kind"] == "findings" and u["value"]["counterevidence_ids"])
    question = next(u for u in receipt["retained_units"] if u["kind"] == "open_questions")
    if violation == "slot":
        member = next(u for u in receipt["retained_units"] if u["kind"] == "members")
        member["value"]["t"] = 1
    elif violation == "protocol":
        response["synthesis_protocol"] = synthesis.TEMPLATE_SYNTHESIS
    elif violation == "finding_order":
        finding["resolved_refs"].reverse()
    elif violation == "question_scope":
        question["declared_scope"]["alert_refs"] = question["declared_scope"]["alert_refs"][:1]
    elif violation == "question_source":
        question["resolved_refs"].pop()
    elif violation == "frozen_owner":
        left, right = question["value"]["source_ids"]
        request["source_map"][left]["alert_ids"] = request["source_map"][right]["alert_ids"]
    with pytest.raises(ValueError):
        check_index(receipt, request, receipt["analysis"], response=response)


@pytest.mark.parametrize("violation,code", [
    ("slot", synthesis.PROTOCOL_ERROR),
    ("only_counterevidence", "incident_batch_support_missing"),
    ("wrong_scope", "incident_batch_source_scope_invalid"),
])
def test_rejected_scoped_answer_cannot_leave_case_material(violation, code):
    packet, request, reply = scoped_reply()
    if violation == "slot":
        reply["members"][0]["t"] = reply["members"][1]["t"]
    elif violation == "only_counterevidence":
        finding = reply["findings"][0]
        finding["counterevidence_ids"].extend(finding["source_ids"])
        finding["source_ids"] = []
    else:
        reply["open_questions"][0]["source_ids"].pop()
    receipt = receive(packet, reply, request)
    assert receipt["rejection"] == code
    assert not receipt["validated_members"] and not receipt["retained_units"] and not receipt["analysis"]
    assert not receipt["use"]["material_paths"] and not receipt["use"]["conclusion_available"]
    check_index(receipt, request, {}, response={"synthesis_protocol": synthesis.SCOPED_SYNTHESIS})
