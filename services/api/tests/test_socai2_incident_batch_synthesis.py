"""Incident batching, deterministic gateway responses and source binding checks."""
import json
import re
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from app.socai2 import incident_batch_contract as batch
from app.socai2 import incident_batch_plan
from app.socai2.baseline_store import StoreError, digest, encoded
from app.socai2.model_protocol import DEEPSEEK_PROTOCOL, prepare_request


def answer_for(body):
    """Valid, intentionally unresolved reply using only fields in the model request."""
    messages = body.get("messages") or body["input"]
    lines = messages[-1]["content"].split("\n")
    if not lines[0].startswith("事件范围 "):
        pool = {}
        owners = []
        fmt = body.get("response_format", {})
        schema = (body.get("schema") or fmt.get("json_schema", {}).get("schema")
                  or fmt.get("format", {}).get("json_schema") or body["text"]["format"]["schema"])
        names = schema["$defs"]["LocalMember"]["properties"]["alert_ref"]["enum"]
        order = names
        for line in lines:
            if line.startswith("本组成员："):
                order = line.split("：", 1)[1].split("、")
            if heading := re.match(r"^[\[【]([^\]｜】]+)｜", line):
                owners = order if heading[1] == "全组" else heading[1].split("、")
            if group := re.match(r"^\[((?:N[0-9]+_S[0-9]+,?)+)\]", line):
                for owner, sid in zip(owners, group[1].split(",")):
                    pool.setdefault(owner, [sid])
            elif not line.startswith("["):
                for owner, sid in re.findall(r"(\w+)\[(N[0-9]+_S[0-9]+)[,\]]", line):
                    pool.setdefault(owner, [sid])
        pool = {name: pool[name] for name in names}
        return {"members": [
            {"alert_ref": alias, "assessment": "unknown", "state": "unresolved",
             "support": ids[0], "counterevidence": [], "exception": False,
             "gap": "context", "cross_check": "none"}
            for alias, ids in pool.items()
        ]}
    checks = json.loads(lines[1].split(" ", 1)[1])
    table = json.loads(lines[2].split(" ", 1)[1])
    fields = table.get("members", table)
    supports = {line.split()[0]: line.split()[3] for line in lines[4:]}
    refs = [next(iter(supports.values()))]
    findings, questions = [], []
    for at in range(0, len(checks), 20):
        group = checks[at:at + 20]
        owners = list(dict.fromkeys(alias for pair in group for alias in (pair["left"], pair["right"])))
        ids = list(dict.fromkeys(sid for pair in group for sid in pair["source_ids"]))
        findings.append({"check_ids": [pair["id"] for pair in group], "alert_refs": owners,
                         "statement": "观察之间的归属关系仍需核对。", "state": "unresolved",
                         "source_ids": ids, "counterevidence_ids": [], "determination": "unresolved",
                         "limitations": ["缺少完整身份关联。"]})
        questions.append({"alert_refs": owners, "text": "这些记录之间有独立的归属依据吗？",
                          "source_ids": [supports[a] for a in owners], "evidence_requirements": ["补充对象归属。"]})
    return {
        "diagnosis": {"summary": "已列出范围内的活动。", "conclusion": "现有证据不足以确认行为归属。",
                      "source_ids": refs, "limitations": ["需核对归属。"]},
        "business_verdict": "needs_review",
        "severity_opinion": {"level": "medium", "reason": "活动影响需进一步核实。",
                             "impact_basis": {"confirmed": [], "potential": []},
                             "source_refs": refs, "limitations": ["缺少独立核实。"]},
        "members": [{"alert_ref": a, "state": "unresolved", "assessment": "归属未明。",
                     "source_ids": [supports[a]], "limitations": []} for a in fields],
        "findings": findings, "open_questions": questions,
    }


def envelope(data):
    return {"choices": [{"message": {"content": encoded(data).decode()}, "finish_reason": "stop"}]}


def inputs(*, weak=False):
    source_map, members, records, aliases = {}, [], [], {}
    host, process, session = [uuid4().hex for _ in range(3)]
    for i in range(3):
        aid, material = str(uuid4()), str(uuid4())
        aliases[aid] = f"A{i + 1}"
        members.append({"alert_id": aid, "included": 3, "triage_eligible": False,
                        "triage_freshness": "unverified"})
        fields = {"device.uid": host, "time": i}
        if i != 2:
            fields["session.uid"] = session
        if i:
            fields["process.name" if weak else "process.uid"] = process
        for field, value in fields.items():
            sid = f"N1_S{len(source_map) + 1}"
            path = "$.ocsf_json." + field
            source_map[sid] = {"ref": {"type": "alert_material", "id": material, "external": None,
                                      "row_keys": [], "source_path": path, "role": "observation"},
                               "visible_value_sha256": digest(value), "alert_ids": [aid]}
            records.append({"semantic_field": field, "value": value, "source_ids": [sid]})
    return {"source_map": source_map, "member_aliases": aliases, "records": records,
            "data": {"members": members, "items": [], "omissions": {}}, "user": ""}


def local_reply(prepared, context, n):
    part = {"member_aliases": {a: b for a, b in prepared["member_aliases"].items()
                              if b in context["parts"][n - 1]}, "source_map": prepared["source_map"],
            "user": ""}
    part["user"] = "\n".join(f"[{a}｜观察]\n[{context['fields'][a][0]['source_id']}]"
                             for a in part["member_aliases"].values())
    request = batch.prepare_part(part, n, context)
    return request["prepared"], answer_for(request)


def plan(*, weak=False, counter=False, prepared=None):
    prepared = prepared or inputs(weak=weak)
    context = batch.batch_context(prepared)
    context["parts"] = [[alias] for alias in prepared["member_aliases"].values()]
    parts = []
    for n in range(1, 4):
        local, reply = local_reply(prepared, context, n)
        if n == 3 and counter:
            reply["members"][0].update(
                counterevidence=[context["relations"][-1]["source_ids"][-1]],
                assessment="conflict", exception=True, cross_check="identity")
        parts.append(batch.check_part(envelope(reply), local, n, context))
    return prepared, context, parts


def evaluate(request, reply):
    return batch.check_synthesis(envelope(reply), request["prepared"], uuid4(),
                                 {"usage_state": "reported", "total_tokens": 1},
                                 {"reserved_token_upper_bound": 1})


def test_implicit_chain_and_signed_counterevidence():
    prepared, context, parts = plan(counter=True)
    assert len(context["relations"]) == 2
    first, second = context["relations"]
    assert first["right"] == second["left"]
    assert first["source_ids"][1] != second["source_ids"][0]
    reserve = batch.prepare_synthesis(prepared, context)
    synthesis = batch.prepare_synthesis(prepared, context, parts)
    assert len(encoded(synthesis["messages"])) <= len(encoded(reserve["messages"]))
    assert synthesis["schema"] == reserve["schema"]
    reply = answer_for(synthesis)
    finding = reply["findings"][0]
    counter = finding["source_ids"].pop()
    local_counter = parts[-1]["members"][0]["counterevidence"][0]
    assert synthesis["prepared"]["source_map"][counter] == prepared["source_map"][local_counter]
    finding["counterevidence_ids"] = [counter]
    finding["source_ids"].append(reply["members"][-1]["source_ids"][0])
    received = evaluate(synthesis, reply)
    assert received["rejection"] is None
    assert len(received["validated_members"]) == 3
    projected = received["result"].findings[-1]
    assert [r.model_dump(mode="json") for r in projected.counterevidence] == [
        synthesis["prepared"]["source_map"][counter]["ref"]]
    original = next(r for r in received["retained_units"] if r["path"] == "$.findings[0]")
    start, end = original["value_span"]
    assert json.loads(encoded(reply).decode()[start:end]) == finding
    assert original["value"] == finding
    assert len(original["resolved_refs"]) == 5


def test_equal_values_have_independent_owners_and_nonempty_cells():
    prepared, context, parts = plan()
    synthesis = batch.prepare_synthesis(prepared, context, parts)
    source_map = synthesis["prepared"]["source_map"]
    table = json.loads(synthesis["messages"][1]["content"].split("\n")[2].split(" ", 1)[1])
    assert len({row[0] for row in table["members"].values()}) == 1
    for aid, alias in prepared["member_aliases"].items():
        for index, cell in enumerate(table["members"][alias], 1):
            sid = f"{alias}.{index}"
            if not cell:
                assert sid not in source_map
                continue
            assert source_map[sid]["alert_ids"] == [aid]
            assert source_map[sid]["visible_value_sha256"] == digest(table["values"][cell - 1])


@pytest.mark.parametrize("violation", ["missing", "foreign", "missing_end", "weak", "counter", "gap"])
def test_synthesis_does_not_publish_incomplete_evidence(violation):
    request = batch.prepare_synthesis(*plan(weak=True, counter=violation == "counter"))
    reply = answer_for(request)
    item = reply["findings"][0]
    if violation == "missing":
        item["check_ids"].pop()
    if violation == "foreign":
        reply["members"][0]["source_ids"] = reply["members"][1]["source_ids"]
    if violation == "missing_end":
        item["source_ids"].pop()
    if violation == "weak":
        item.update(state="inferred", determination="supported")
    if violation == "gap":
        reply["open_questions"] = []
    received = evaluate(request, reply)
    assert received["result"] is None and received["rejection"]
    assert not received["retained_units"] and not received["use"]["conclusion_available"]


def test_local_coverage_and_version_checked_before_synthesis():
    prepared, context, parts = plan()
    local, reply = local_reply(prepared, context, 1)
    reply["members"][0]["support"] = parts[-1]["members"][0]["support"]
    with pytest.raises(StoreError):
        batch.check_part(envelope(reply), local, 1, context)
    with pytest.raises(StoreError):
        batch.prepare_synthesis(prepared, context, parts[:-1])
    next(iter(prepared["source_map"].values()))["ref"]["id"] = str(uuid4())
    with pytest.raises(StoreError):
        batch.prepare_synthesis(prepared, context, parts)


async def test_empty_member_pool_refuses_plan_before_any_request():
    prepared = inputs()
    owner = next(iter(prepared["member_aliases"]))
    for src in prepared["source_map"].values():
        if src["alert_ids"] == [owner]:
            src["ref"]["role"] = "source_label"
    now = datetime.now(UTC)
    limits = SimpleNamespace(max_tokens=131072, max_model_calls=8, deadline_at=now + timedelta(seconds=300))
    result = await incident_batch_plan.plan_incident(prepared, reason="incident_message_too_large",
        gateway=None, limits=limits, steps=[], now=now)
    assert result["reason"] == "incident_batch_member_evidence_unavailable"
    assert not result["parts"] and result["receipt"]["mode"] == "not_sent"


def test_v2_support_can_locate_a_statement_without_claiming_an_observation():
    prepared = inputs()
    owner = next(iter(prepared["member_aliases"]))
    for src in prepared["source_map"].values():
        if src["alert_ids"] == [owner]:
            src["ref"]["role"] = "human_statement"
    prepared, context, parts = plan(prepared=prepared)
    local, reply = local_reply(prepared, context, 1)
    row = reply["members"][0]
    assert row["assessment"] == "unknown" and row["gap"] == "context" and row["state"] == "unresolved"
    final = batch.prepare_synthesis(prepared, context, parts)["prepared"]
    mapped = final["batch_review"]["rows"][row["alert_ref"]]
    assert mapped["state"] == "unresolved" and mapped["gap"] == "context"
    assert final["source_map"][mapped["support"]]["ref"]["role"] == "human_statement"

    row.update(assessment="observed", state="summarized", gap="none")
    with pytest.raises(StoreError, match="incident_batch_observation_required"):
        batch.check_part(envelope(reply), local, 1, context)
    parts[0]["members"][0].update(row)
    with pytest.raises(StoreError, match="incident_batch_observation_required"):
        batch.prepare_synthesis(prepared, context, parts)


@pytest.mark.parametrize(("change", "reason"), [
    ({"gap": "missing_source"}, "incident_batch_missing_source"),
    ({"support": ""}, "incident_batch_member_source_invalid"),
    ({"assessment": "conflict"}, "incident_batch_counterevidence_missing"),
    ({"state": "summarized"}, "incident_batch_member_state_invalid"),
    ({"counterevidence": None}, "incident_batch_member_source_invalid"),
])
def test_v2_local_refuses_invalid_rows_and_preserves_reason(change, reason):
    prepared, context, _ = plan()
    local, reply = local_reply(prepared, context, 1)
    row = reply["members"][0]
    row.update(change)
    if row["counterevidence"] is None:
        row["counterevidence"] = [row["support"]]
    with pytest.raises(StoreError, match=reason):
        batch.check_part(envelope(reply), local, 1, context)


def test_protocol_binding_includes_the_wire_and_unnamed_grammar():
    prepared, context, parts = plan()
    local, _ = local_reply(prepared, context, 1)
    output = batch.prepare_part(local, 1, context)
    props = output["schema"]["$defs"]["LocalMember"]["properties"]
    assert props["gap"]["enum"] == ["none", "identity", "time", "context"]
    assert "missing_source" not in output["messages"][0]["content"]
    fmt = {"type": "json_schema", "json_schema": {
        "name": batch.PART_PROTOCOL, "strict": True, "schema": output["schema"]}}
    body = {"model": "", "messages": output["messages"], "temperature": 0,
            "max_tokens": 100, "response_format": fmt}
    for wire in (body, prepare_request(SimpleNamespace(provider=DEEPSEEK_PROTOCOL), body),
                 prepare_request(SimpleNamespace(schema_profile="vllm_grammar_v1"), body, max_structure_whitespace=2)):
        batch.check_part_wire(wire, context, local, parts[0])
        with pytest.raises(StoreError, match="incident_batch_part_protocol_invalid"):
            batch.check_part_wire(wire, {}, {}, {})
    fmt["json_schema"]["name"] = batch.LEGACY_PART_PROTOCOL
    with pytest.raises(StoreError, match="incident_batch_part_protocol_invalid"):
        batch.check_part_wire(body, context, local)
    props["gap"]["enum"].append("missing_source")
    batch.check_part_wire(body, {}, {}, {})


def test_only_wholly_unmarked_legacy_reviews_can_use_old_rules():
    prepared, context, parts = plan()
    local, reply = local_reply(prepared, context, 1)
    assert context["part_protocol"] == parts[0]["part_protocol"] == local["part_protocol"] == batch.PART_PROTOCOL
    for broken in (None, "unknown", batch.LEGACY_PART_PROTOCOL):
        with pytest.raises(StoreError, match="incident_batch_part_protocol_invalid"):
            batch.check_part(envelope(reply), dict(local, part_protocol=broken), 1, context)
    del local["part_protocol"]
    with pytest.raises(StoreError, match="incident_batch_part_protocol_invalid"):
        batch.check_part(envelope(reply), local, 1, context)
    del parts[0]["part_protocol"]
    with pytest.raises(StoreError, match="incident_batch_part_protocol_invalid"):
        batch.prepare_synthesis(prepared, context, parts)
    del context["part_protocol"]
    for part in parts[1:]:
        del part["part_protocol"]
    assert batch.check_part(envelope(reply), local, 1, context) == parts[0]
    assert batch.prepare_synthesis(prepared, context, parts)["prepared"]["batch_review"]["rows"]
    reply["members"][0]["gap"] = "missing_source"
    with pytest.raises(StoreError, match="incident_batch_missing_source"):
        batch.check_part(envelope(reply), local, 1, context)


def test_exception_in_member_summary_is_not_a_finding():
    prepared, context, parts = plan()
    parts[-1]["members"][0]["exception"] = True
    request = batch.prepare_synthesis(prepared, context, parts)
    reply = answer_for(request)
    item = reply["findings"][0]
    support = reply["members"][-1]["source_ids"][0]
    assert reply["members"][-1]["alert_ref"] in item["alert_refs"] and support not in item["source_ids"]
    assert evaluate(request, reply)["rejection"] == "incident_batch_exception_missing"
    item["source_ids"].append(support)
    assert evaluate(request, reply)["result"] is not None


def test_split_support_and_counterevidence_do_not_discharge_the_same_check():
    request = batch.prepare_synthesis(*plan(counter=True))
    reply = answer_for(request)
    item = reply["findings"][0]
    alias = reply["members"][-1]["alert_ref"]
    local = request["prepared"]["batch_review"]["rows"][alias]
    opposing = local["counterevidence"][0]
    # The check cites the right endpoint, but in the wrong direction. A second,
    # unrelated finding mentions it as counterevidence with a different basis.
    item["source_ids"].append(local["support"])
    other = next(sid for sid, ref in request["prepared"]["source_map"].items()
                 if sid not in item["source_ids"] and ref["alert_ids"] ==
                 request["prepared"]["source_map"][opposing]["alert_ids"])
    reply["findings"].append({**item, "check_ids": [], "alert_refs": [alias],
                              "source_ids": [other], "counterevidence_ids": [opposing]})
    assert evaluate(request, reply)["rejection"] == "incident_batch_counterevidence_missing"
    item["source_ids"].remove(opposing)
    item["counterevidence_ids"] = [opposing]
    assert evaluate(request, reply)["result"] is not None


def test_local_cross_check_without_other_endpoint_needs_a_gap():
    prepared, context, parts = plan()
    parts[-1]["members"][0]["cross_check"] = "identity"
    request = batch.prepare_synthesis(prepared, context, parts)
    reply = answer_for(request)
    member = reply["members"][-1]
    unsupported = {**reply["findings"][0], "check_ids": [], "alert_refs": [member["alert_ref"]],
                   "source_ids": member["source_ids"], "state": "inferred", "determination": "supported"}
    reply["findings"].append(unsupported)
    assert evaluate(request, reply)["rejection"] == "incident_batch_exception_missing"
    unsupported.update(state="unresolved", determination="unresolved")
    assert evaluate(request, reply)["result"] is not None


@pytest.mark.parametrize("path", ["process.uid", "device.uid"])
def test_conflicting_scope_preserves_the_previous_field_and_forces_review(path):
    prepared = inputs()
    owner = list(prepared["member_aliases"])[1]
    original = next(sid for sid, entry in prepared["source_map"].items()
                    if entry["alert_ids"] == [owner] and entry["ref"]["source_path"] == "$.ocsf_json." + path)
    prior = prepared["source_map"][original]
    sid, value = f"N1_S{len(prepared['source_map']) + 1}", uuid4().hex
    raw_path = "$.raw_json.raw_event." + path
    prepared["source_map"][sid] = {**prior, "ref": {**prior["ref"], "source_path": raw_path},
                                   "visible_value_sha256": digest(value)}
    prepared["records"].append({"semantic_field": path, "value": value, "source_ids": [sid],
                                "source_paths": [raw_path], "header": (("A2",), "observation")})
    prepared, context, parts = plan(prepared=prepared)
    link = next(r for r in context["relations"] if r["kind"] == "process")
    assert link["identity_conflict"] and link["strength"] == "weak"
    assert {original, sid} <= set(link["source_ids"])
    request = batch.prepare_synthesis(prepared, context, parts)
    reply = answer_for(request)
    assert evaluate(request, reply)["result"] is not None
    reply["findings"][0].update(state="inferred", determination="supported")
    assert evaluate(request, reply)["rejection"] == "incident_batch_identity_conflict"
    prepared["records"][-1]["header"] = (("A3",), "observation")
    with pytest.raises(StoreError):
        batch.batch_context(prepared)
