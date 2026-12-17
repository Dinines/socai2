"""Exercise the V5 business view with typed observations, never a live provider."""
from copy import deepcopy
from types import SimpleNamespace
from uuid import uuid4

import pytest
from app.socai2 import incident_batch_contract as batch
from app.socai2 import incident_batch_synthesis as synthesis
from app.socai2 import incident_synthesis_v5
from app.socai2.baseline_store import StoreError, digest, encoded
from app.socai2.model_protocol import DEEPSEEK_PROTOCOL, prepare_request


def envelope(data):
    return {"choices": [{"finish_reason": "stop", "message": {"content": encoded(data).decode()}}]}


def inputs(*, observations=None):
    ordinary = {"job.result": 0, "job.action": "record", "job.object": "report", "device.uid": "host"}
    observations = observations or {"A": ordinary, "B": ordinary, "C": {"process.name": "one"},
                                     "D": {"process.name": "one"}}
    aliases, sources, records, members = {}, {}, [], []
    for alias, fields in observations.items():
        aid, material = str(uuid4()), str(uuid4())
        aliases[aid] = alias
        members.append({"alert_id": aid, "included": len(fields), "triage_eligible": False,
                        "triage_freshness": "unverified"})
        for field, value in fields.items():
            sid = f"N1_S{len(sources) + 1}"
            sources[sid] = {"ref": {"type": "alert_material", "id": material, "external": None,
                                     "row_keys": [], "source_path": "$.ocsf_json." + field, "role": "observation"},
                            "visible_value_sha256": digest(value), "alert_ids": [aid]}
            records.append({"semantic_field": field, "value": value, "source_ids": [sid]})
    prepared = {"source_map": sources, "member_aliases": aliases, "records": records, "user": "",
                "data": {"members": members, "items": [], "omissions": {}}}
    context = batch.batch_context(prepared)
    order = list(aliases.values())
    context.update(selected_aliases=order, unselected_count=0, parts=[order[::2], order[1::2]],
                   synthesis_protocol=synthesis.DIRECT_SYNTHESIS, max_answer_bytes=32768, max_projection_bytes=131072)
    signed = []
    for n, names in enumerate(context["parts"], 1):
        subset = {a: b for a, b in aliases.items() if b in names}
        local = batch.prepare_part({**prepared, "member_aliases": subset}, n, context)["prepared"]
        rows = []
        for name in reversed(names):
            weak = "process.name" in observations[name]
            rows.append({"alert_ref": name, "assessment": "unknown" if weak else "observed",
                         "state": "unresolved" if weak else "summarized",
                         "support": context["fields"][name][0]["source_id"], "counterevidence": [],
                         "gap": "identity" if weak else "none", "exception": False,
                         "cross_check": "identity" if weak else "none"})
        signed.append(batch.check_part(envelope({"members": rows}), local, n, context))
    return prepared, context, signed


def wire(packet):
    return {"model": "offline", "temperature": 0, "max_tokens": 100,
            "messages": packet["messages"], "response_format": {"type": "json_schema", "json_schema": {
                "name": synthesis.DIRECT_SYNTHESIS, "strict": True, "schema": packet["schema"]}}}


def test_candidate_scopes_and_wire():
    prepared, context, signed = inputs()
    context["fields"] = dict(reversed(context["fields"].items()))
    context["unselected_count"] = 2
    prepared["data"]["members"][0]["view_coverage"] = "partial"
    reserve = batch.prepare_synthesis(prepared, context)
    packet = batch.prepare_synthesis(prepared, context, signed)
    review = packet["prepared"]["batch_review"]
    assert review["candidate_groups"] == [{"group_ref": "G1", "alert_refs": ["A", "B"]}]
    assert review["required_singles"] == [{"alert_ref": a, "reasons": ["cross_check", "endpoint"]} for a in "CD"]
    assert len(review["checks"]) == 1
    assert "member_texts" not in packet["schema"]["properties"]
    assert '"unselected_count":2' in packet["messages"][1]["content"]
    assert "部分材料未核：A" in packet["messages"][1]["content"]
    assert review["part_digests"] == [digest(part) for part in signed]
    assert reserve["reserve_extra_tokens"] > packet["reserve_extra_tokens"] == 0
    assert len(encoded(packet["messages"])) <= len(encoded(reserve["messages"]))
    base = wire(packet)
    for body in (base, prepare_request(SimpleNamespace(provider=DEEPSEEK_PROTOCOL), base),
                 prepare_request(SimpleNamespace(schema_profile="vllm_grammar_v1"), base, max_structure_whitespace=2)):
        synthesis.check_synthesis_wire(body, context, review)
        altered = deepcopy(review)
        altered["candidate_groups"][0]["alert_refs"].reverse()
        with pytest.raises(StoreError, match=synthesis.PROTOCOL_ERROR):
            synthesis.check_synthesis_wire(body, altered)
    base["response_format"]["json_schema"]["schema"]["properties"]["members"]["maxItems"] += 1
    with pytest.raises(StoreError, match=synthesis.PROTOCOL_ERROR):
        synthesis.check_synthesis_wire(base, review)


@pytest.mark.parametrize("grouped", [False, True])
def test_revised_system_prompt_reserves_group_rules_and_keeps_the_original_input(grouped):
    observations = None if grouped else {"A": {"process.name": "one"}, "B": {"process.name": "one"}}
    prepared, original, signed = inputs(observations=observations)
    revised = dict(original, synthesis_prompt_version=2)
    reserve = batch.prepare_synthesis(prepared, revised)
    old = batch.prepare_synthesis(prepared, original, signed)
    actual = batch.prepare_synthesis(prepared, revised, signed)
    assert actual["schema"] == old["schema"]
    assert actual["messages"][1] == old["messages"][1]
    assert old["messages"][0]["content"] == incident_synthesis_v5.SYSTEM
    prompt = actual["messages"][0]["content"]
    assert "仅members须覆盖全部入选告警" in prompt and "关系两端须在同一题且各有来源" in prompt
    assert "诊断与等级各引必要依据" in prompt and "默认reason=required" in prompt
    assert ("kind=group" in prompt) is grouped and ("distinct" in prompt) is grouped
    assert "kind=group" in reserve["messages"][0]["content"]
    assert len(encoded(actual["messages"])) <= len(encoded(reserve["messages"]))
    assert len(encoded(prompt)) <= len(encoded(reserve["messages"][0]["content"])) < len(encoded(incident_synthesis_v5.SYSTEM))
    for item, expected, other in ((old, original, revised), (actual, revised, original)):
        review = item["prepared"]["batch_review"]
        synthesis.check_synthesis_wire(wire(item), expected, review)
        with pytest.raises(StoreError, match=synthesis.PROTOCOL_ERROR):
            synthesis.check_synthesis_wire(wire(item), other, review)


@pytest.mark.parametrize("change", ["group", "typed_value", "missing_action", "object", "missing_scope", "required"])
def test_compare_typed_observations_before_grouping(change):
    fields = {"activity_id": 1, "status_id": False, "dst_endpoint.ip": "test", "dst_endpoint.port": 0}
    observations = {"A": fields, "B": dict(fields)}
    if change == "typed_value":
        observations["B"]["status_id"] = 0
    elif change == "missing_action":
        for row in observations.values():
            row.pop("activity_id")
    elif change == "object":
        observations["B"]["dst_endpoint.port"] = 1
    elif change == "missing_scope":
        for row in observations.values():
            row.pop("dst_endpoint.ip")
    # Insert a different process in the other packet. A shared IP across
    # packets is itself a required relationship, even with equal fields.
    prepared, context, signed = inputs(observations={"A": fields, "C": {"time": 0}, "B": observations["B"]})
    if change == "required":
        for part in signed:
            part["members"][0]["exception"] = True
    packet = batch.prepare_synthesis(prepared, context, signed)
    review = packet["prepared"]["batch_review"]
    assert len(review["candidate_groups"]) == int(change == "group")
    assert len(review["required_singles"]) == (1 if change == "group" else 3)


@pytest.mark.parametrize(("limit", "code"), [("max_answer_bytes", "synthesis_output_too_large"),
                                            ("max_projection_bytes", "projection_too_large")])
def test_no_capacity_to_keep_all_members(limit, code):
    prepared, context, signed = inputs()
    context[limit] = 100
    for accepted in (None, signed):
        with pytest.raises(StoreError, match=code):
            batch.prepare_synthesis(prepared, context, accepted)


def test_preflight_rejects_an_indivisible_relation_and_stale_local():
    prepared, context, signed = inputs()
    signed[0]["source_binding"] = "stale"
    with pytest.raises(StoreError, match="part_identity_invalid"):
        batch.prepare_synthesis(prepared, context, signed)
    context["selected_aliases"].reverse()
    context["selected_aliases"].pop()
    with pytest.raises(StoreError, match=synthesis.PROTOCOL_ERROR):
        batch.prepare_synthesis(prepared, context)
    fields = {f"evidence.{i}": i for i in range(21)}
    prepared, context, _ = inputs(observations={"A": fields, "B": fields})
    context["relations"] = [{"left": "A", "right": "B", "id": "R1", "strength": "weak",
                             "kind": "session", "attribute": "uid", "source_ids": list(prepared["source_map"])}]
    with pytest.raises(StoreError, match="endpoint_capacity"):
        batch.prepare_synthesis(prepared, context)


def example(*, revised_prompt=False, version=None):
    prepared, context, signed = inputs()
    if revised_prompt:
        context["synthesis_prompt_version"] = 2
    if version is not None:
        context["synthesis_prompt_version"] = version
    packet = batch.prepare_synthesis(prepared, context, signed)
    rows = packet["prepared"]["batch_review"]["rows"]
    c, d = rows["C"]["support"], rows["D"]["support"]
    single = [{"kind": "single", "alert_ref": a, "state": "unresolved", "reason": "required",
               "source_ids": [rows[a]["support"]], "counterevidence_ids": [],
               "assessment": "实例归属未核实。", "limitations": ["缺少实例标识。"]} for a in "DC"]
    reply = {"members": [*single, {"kind": "group", "group_ref": "G1", "applies_to": "all",
                                  "assessment": "可见作业结果记录。", "limitations": []}],
             "diagnosis": {"summary": "可见作业记录。", "conclusion": "仍有归属需要核实。", "limitations": [],
                           "source_ids": [row["support"] for row in rows.values()]},
             "business_verdict": "needs_review",
             "severity_opinion": {"level": "medium", "reason": "待核实影响范围。",
                                  "impact_basis": {"confirmed": [], "potential": []},
                                  "source_refs": [c, d], "limitations": ["归属待核。"]},
             "findings": [{"statement": "同名不能确定实例。", "state": "unresolved",
                           "determination": "unresolved", "check_ids": ["R1"], "alert_refs": ["C", "D"],
                           "source_ids": [c, d], "counterevidence_ids": [], "limitations": ["缺少实例标识。"]}],
             "open_questions": [{"text": "两个进程是否属于同一实例？", "alert_refs": ["C", "D"],
                                 "source_ids": [c, d], "evidence_requirements": ["核实双方实例标识。"]}]}
    if version == 3:
        for item in reply["findings"] + reply["open_questions"]:
            del item["alert_refs"]
    return packet, reply


def receive(packet, reply, *, finish="stop", mutate=None):
    prepared = packet["prepared"]
    request = {"body": wire(packet), "reserved_token_upper_bound": 1, "source_map": prepared["source_map"],
               "batch": {"member_aliases": prepared["member_aliases"], "phase": "synthesis",
                         "review": prepared["batch_review"]}}
    if mutate:
        request = deepcopy(request)
        mutate(request)
    payload = envelope(reply)
    payload["choices"][0]["finish_reason"] = finish
    return batch.check_synthesis(payload, prepared, uuid4(), {"usage_state": "reported", "total_tokens": 1}, request)


def test_direct_answer_recovers_original_order_and_actual_unit_paths():
    packet, reply = example()
    result = receive(packet, reply)
    assert result["rejection"] is None
    assert "member_scopes" not in result
    assert result["scope_metrics"]["answer_bytes"] == len(encoded(reply))
    units = [u for u in result["retained_units"] if u["kind"] == "members"]
    assert len(units) == 3 and units[-1]["path"] == "$.members[2]"
    assert units[-1]["declared_scope"] == {"alert_refs": ["A", "B"]}
    prepared = packet["prepared"]
    members = result["analysis"]["members"]
    assert [prepared["member_aliases"][m["alert_id"]] for m in members] == list("ABCD")
    assert [m["source_ids"] for m in members] == [[prepared["batch_review"]["rows"][a]["support"]] for a in "ABCD"]


@pytest.mark.parametrize("revised", [False, True])
def test_pending_link_needs_one_whole_question_even_if_two_questions_cover_all_its_members(revised):
    packet, reply = example(revised_prompt=revised)
    whole, = reply["open_questions"]
    accepted = receive(packet, reply)
    assert accepted["rejection"] is None and len(accepted["validated_members"]) == 4
    # Each question is independently source-complete. Only their union covers the relation.
    split = [dict(whole, alert_refs=[alias], source_ids=[source]) for alias, source in
             zip(whole["alert_refs"], whole["source_ids"], strict=True)]
    refused = receive(packet, dict(reply, open_questions=split))
    assert refused["rejection"] == "incident_batch_unresolved_gap_missing"
    assert refused["scope_metrics"]["path"] == "$.findings[0]"
    assert refused["delivery"]["state"] == "none" and not refused["retained_units"]
    assert not refused["use"]["material_paths"] and not refused["validated_members"]


@pytest.mark.parametrize(("issue", "code"), [("missing", "member_missing"), ("duplicate", "member_duplicate"),
                                            ("unknown", "member_group_unknown"), ("endpoint", "endpoint_missing"),
                                            ("question", "unresolved_gap_missing"), ("truncated", "synthesis_incomplete"),
                                            ("request", "synthesis_protocol_invalid")])
def test_reject_mismatched_request_or_unassigned_claim(issue, code):
    packet, reply = example()
    if issue == "missing":
        reply["members"].pop()
    elif issue == "duplicate":
        reply["members"].append(reply["members"][-1])
    elif issue == "unknown":
        reply["members"][-1]["group_ref"] = "G99"
    elif issue == "endpoint":
        reply["findings"][0].update(alert_refs=["C"], source_ids=reply["findings"][0]["source_ids"][:1])
    elif issue == "question":
        reply["open_questions"][0].update(alert_refs=["C"], source_ids=reply["open_questions"][0]["source_ids"][:1])
    result = receive(packet, reply, finish="length" if issue == "truncated" else "stop",
                     mutate=(lambda req: req["source_map"].clear()) if issue == "request" else None)
    assert result["rejection"] == "incident_batch_" + code
    assert not any(result[k] for k in ("analysis", "retained_units", "result", "validated_members"))
    assert not result["use"]["material_paths"]


def revised(*, upgrade=False):
    prepared, context, signed = inputs()
    if upgrade:
        local = next(m for m in signed[0]["members"] if m["alert_ref"] == "A")
        local.update(state="unresolved", assessment="unknown", gap="context")
    packet = batch.prepare_synthesis(prepared, context, signed)
    _, reply = example()
    reply["members"].pop()
    primary = {"kind": "single", "reason": "revised", "alert_ref": "A",
               "assessment": "确认作业活动。" if upgrade else "作业记录需要核实。",
               "source_ids": ["A.1", "A.2"], "counterevidence_ids": [] if upgrade else ["A.3"],
               "state": "summarized" if upgrade else "unresolved",
               "limitations": [] if upgrade else ["另有反向依据。"]}
    reply["members"].extend([primary,
        {"kind": "single", "reason": "required" if upgrade else "distinct", "alert_ref": "B",
         "state": "summarized", "assessment": "可见作业记录。", "limitations": [],
         "source_ids": ["B.1"], "counterevidence_ids": []}])
    reply["findings"].append({"statement": "补充核对作业原始记录，原判断需调整。",
                              "state": "inferred" if upgrade else "unresolved",
                              "determination": "supported" if upgrade else "unresolved", "alert_refs": ["A"],
                              "check_ids": [], "source_ids": list(primary["source_ids"]),
                              "counterevidence_ids": list(primary["counterevidence_ids"]),
                              "limitations": list(primary["limitations"])})
    if not upgrade:
        reply["open_questions"].append({"alert_refs": ["A"], "text": "作业记录能否核实？",
                                        "source_ids": ["A.1"], "evidence_requirements": ["核实作业。"]})
    return packet, reply


@pytest.mark.parametrize("upgrade", [True, False])
def test_revision_preserves_direction_and_original_local(upgrade):
    packet, reply = revised(upgrade=upgrade)
    review = packet["prepared"]["batch_review"]
    original = digest(review)
    result = receive(packet, reply)
    assert result["rejection"] is None and digest(review) == original
    assert result["analysis"]["members"][0]["source_ids"] == ["A.1", "A.2"]
    claim = result["analysis"]["findings"][-1]
    assert claim["source_ids"] == ["A.1", "A.2"]
    assert claim["counterevidence_ids"] == ([] if upgrade else ["A.3"])
    assert len(result["result"].findings[-1].counterevidence) == int(not upgrade)
    assert result["analysis"]["members"][0]["state"] != review["rows"]["A"]["state"]


@pytest.mark.parametrize("issue", ["no_new_observation", "support_split", "opposed_as_positive", "negative_missing",
                                  "wrong_reason", "unresolved_upgrade"])
def test_revision_requires_positive_and_negative_in_a_single_finding(issue):
    packet, reply = revised(upgrade=issue in {"no_new_observation", "support_split", "unresolved_upgrade"})
    claim, single = reply["findings"][-1], reply["members"][-2]
    if issue == "no_new_observation":
        single["source_ids"].pop()
    elif issue == "support_split":
        extra = deepcopy(claim)
        extra["source_ids"] = [claim["source_ids"].pop()]
        reply["findings"].append(extra)
    elif issue == "opposed_as_positive":
        claim["source_ids"].append(claim["counterevidence_ids"].pop())
    elif issue == "negative_missing":
        claim["counterevidence_ids"].clear()
    elif issue == "wrong_reason":
        single["reason"] = "distinct"
    else:
        claim.update(state="unresolved", determination="unresolved", limitations=["依据不足。"])
        reply["open_questions"].append({"alert_refs": ["A"], "text": "作业记录能否核实？",
                                        "source_ids": ["A.1"], "evidence_requirements": ["核实作业。"]})
    result = receive(packet, reply)
    assert result["rejection"] in {"incident_batch_revision_observation_missing",
                                   "incident_batch_revision_finding_missing", "incident_batch_member_revision_required"}
    assert result["scope_metrics"]["path"] == "$.members[2]"
    assert not result["result"] and not result["use"]["material_paths"] and not result["retained_units"]


@pytest.mark.parametrize("direction", ["identity", "chronology", "ownership", "outcome"])
def test_identity_link_does_not_close_unrelated_cross_checks(direction):
    obs = {"process.uid": "instance", "device.uid": "host"}
    prepared, context, signed = inputs(observations={"C": obs, "D": obs})
    signed[0]["members"][0]["cross_check"] = direction
    packet = batch.prepare_synthesis(prepared, context, signed)
    _, reply = example()
    reply["members"].pop()
    for row in reply["members"]:
        row.update(source_ids=[row["alert_ref"] + ".1"], state="summarized")
    ids = ["C.1", "D.1"]
    reply["diagnosis"]["source_ids"] = reply["severity_opinion"]["source_refs"] = ids
    reply["findings"][0].update(source_ids=ids, state="inferred", determination="supported")
    reply["open_questions"] = []
    result = receive(packet, reply)
    assert result["rejection"] == (None if direction == "identity" else "incident_batch_exception_missing")


@pytest.mark.parametrize("host", ["device.hostname", "device.name"])
def test_three_comparable_observations_and_one_local_exception(host):
    from app.socai2.alert_basic_contract import raw_field_role

    # Exercise the real I role and path classifier, independent of the 56-member replay.
    fields = {"activity.action": "record", "activity.outcome": "completed",
              host: "sample", "user.uid": "target"}
    prepared, _, _ = inputs(observations={a: {**fields, "event_time": i} for i, a in enumerate("ABCD")})
    for entry in prepared["source_map"].values():
        ref = entry["ref"]
        assert raw_field_role(ref["source_path"]) == "observation"
    for record in prepared["records"]:
        record.pop("semantic_field")
    context = batch.batch_context(prepared)
    context.update(selected_aliases=list("ABCD"), unselected_count=0, parts=[["C", "D"], ["A", "B"]],
                   synthesis_protocol=synthesis.DIRECT_SYNTHESIS, max_answer_bytes=32768, max_projection_bytes=131072)
    signed = []
    for n, names in enumerate(context["parts"], 1):
        aliases = {a: b for a, b in prepared["member_aliases"].items() if b in names}
        local = batch.prepare_part({**prepared, "member_aliases": aliases}, n, context)["prepared"]
        rows = [{"alert_ref": a, "assessment": "observed", "state": "summarized",
                 "support": context["fields"][a][0]["source_id"], "counterevidence": [],
                 "exception": a == "D", "gap": "none", "cross_check": "none"} for a in reversed(names)]
        signed.append(batch.check_part(envelope({"members": rows}), local, n, context))
    packet = batch.prepare_synthesis(prepared, context, signed)
    review = packet["prepared"]["batch_review"]
    assert review["candidate_groups"] == [{"group_ref": "G1", "alert_refs": list("ABC")}]
    assert review["required_singles"] == [{"alert_ref": "D", "reasons": ["exception"]}]
    _, reply = example()
    reply["members"].pop(1)
    reply["members"][0].update(state="summarized", assessment="该成员对应的记录须单独核对。",
                                source_ids=["D.1"], limitations=["例外原因尚不明确。"])
    reply["diagnosis"].update(source_ids=["A.1", "B.1", "C.1", "D.1"], conclusion="仍需单独核实例外。")
    reply["severity_opinion"]["source_refs"] = ["D.1"]
    reply["findings"][0].update(alert_refs=["D"], check_ids=[], source_ids=["D.1"],
                                statement="例外是否影响归属仍需核对。")
    reply["open_questions"][0].update(alert_refs=["D"], source_ids=["D.1"], text="例外是否影响判断？")
    result = receive(packet, reply)
    assert result["rejection"] is None
    assert [m["source_ids"] for m in result["validated_members"]] == [[name + ".1"] for name in "ABCD"]
    members = [unit for unit in result["retained_units"] if unit["kind"] == "members"]
    assert len(members) == 2 and members[1]["declared_scope"]["alert_refs"] == list("ABC")
    reply["findings"] = []
    assert receive(packet, reply)["rejection"] == "incident_batch_exception_missing"


def test_too_many_mutually_incompatible_relationships_stop_before_dispatch():
    fields = {f"observation.{i}": i for i in range(108)}
    prepared, context, _ = inputs(observations={"A": fields, "B": fields})
    sids = {name: [entry["source_id"] for entry in context["fields"][name]] for name in "AB"}
    for i in range(9):
        links = [ref for a in "AB" for ref in sids[a][12*i:12*i + 12]]
        context["relations"].append({"id": f"R{i + 1}", "kind": "process", "attribute": "id",
                                     "left": "A", "right": "B", "strength": "weak", "source_ids": links})
    with pytest.raises(StoreError, match="incident_batch_finding_capacity"):
        batch.prepare_synthesis(prepared, context)


def test_identity_conflict_cannot_be_upgraded_even_with_another_observation():
    prepared, context, signed = inputs()
    local = next(m for m in signed[0]["members"] if m["alert_ref"] == "A")
    local.update(state="unresolved", assessment="unknown", gap="identity")
    context["relations"].append({"left": "A", "right": "B", "id": "R2", "kind": "session",
                                 "attribute": "uid", "identity_conflict": True, "strength": "weak",
                                 "source_ids": [context["fields"][a][0]["source_id"] for a in "AB"]})
    packet = batch.prepare_synthesis(prepared, context, signed)
    _, reply = revised(upgrade=True)
    reply["findings"].append({"statement": "归属冲突未解。", "state": "unresolved", "determination": "unresolved",
                              "alert_refs": ["A", "B"], "check_ids": ["R2"], "source_ids": ["A.1", "B.1"],
                              "counterevidence_ids": [], "limitations": ["缺少独立依据。"]})
    reply["open_questions"].append({"alert_refs": ["A", "B"], "text": "是否同一实例？",
                                    "source_ids": ["A.1", "B.1"], "evidence_requirements": ["核实例标识。"]})
    result = receive(packet, reply)
    assert result["rejection"] == "incident_batch_identity_conflict"
    assert result["scope_metrics"]["path"] == "$.members[2]"


def test_detection_labels_cannot_supply_the_activity_or_its_result():
    from app.socai2.alert_basic_contract import raw_field_role

    fields = {"activity_id": 0, "status_id": 0, "device.name": "sample", "user.uid": "target"}
    prepared, _, _ = inputs(observations=dict.fromkeys("AB", fields))
    for entry in prepared["source_map"].values():
        ref = entry["ref"]
        ref["role"] = raw_field_role(ref["source_path"])
    context = batch.batch_context(prepared)
    for entries in context["fields"].values():
        assert {entry["field"] for entry in entries} == {"device.name", "user.uid"}
    context.update(selected_aliases=list("AB"), parts=[["A"], ["B"]],
                   synthesis_protocol=synthesis.DIRECT_SYNTHESIS, max_answer_bytes=32768, max_projection_bytes=131072)
    signed = []
    for i, alias in enumerate("AB", 1):
        owners = {aid: a for aid, a in prepared["member_aliases"].items() if a == alias}
        item = batch.prepare_part({**prepared, "member_aliases": owners}, i, context)
        local = {"alert_ref": alias, "state": "summarized", "assessment": "observed", "gap": "none",
                 "exception": False, "support": context["fields"][alias][0]["source_id"],
                 "counterevidence": [], "cross_check": "none"}
        signed.append(batch.check_part(envelope({"members": [local]}), item["prepared"], i, context))
    packet = batch.prepare_synthesis(prepared, context, signed)
    assert packet["prepared"]["batch_review"]["candidate_groups"] == []
