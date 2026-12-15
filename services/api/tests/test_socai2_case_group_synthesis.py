"""Grouped Case reviews. No database, model calls, or rereads of live material."""

import json
from copy import deepcopy
from uuid import uuid4

import pytest
import test_socai2_case_followup_boundary as final
import test_socai2_case_group_source_sets as provider
import test_socai2_case_model_boundary as initial
from app.socai2 import case_group_synthesis as groups
from app.socai2.baseline_store import StoreError, digest, encoded
from app.socai2.case_group_plan import LEGACY_VERSION, V2_VERSION, VERSION
from jsonschema import Draft202012Validator

configured, sample = initial.configured, initial.sample


def _member(alias, sid, counter=(), *, version=VERSION):
    evidence = ({"evidence_ids": [sid, *counter] if sid else []} if version != LEGACY_VERSION else
                {"support": sid, "counterevidence": list(counter)})
    return {"alert_ref": alias, "assessment": "conflict" if counter else "observed" if sid else "unknown",
            "state": "unresolved" if counter or not sid else "summarized",
            **evidence, "exception": bool(counter),
            "gap": "identity" if counter else "none" if sid else "missing_source", "cross_check": "identity"}


def _bound(ctx, parts, number, version=VERSION):
    key = str(uuid4())
    meta = {"version": version, "source_binding": ctx["source_binding"], "stage": ctx["stage"]}
    plan = {**meta, "type": "case_group_plan", "state": "ready", "parts": [],
            "members": {r["alert_id"]: a for a, r in ctx["members"].items()}}
    for n, aliases in enumerate(parts, 1):
        packet = groups.prepare_part(ctx, n, aliases, version=version)
        body = {"messages": packet["messages"], "response_format": packet["output_format"]}
        plan["parts"].append({"part_no": n, "aliases": aliases, "source_ids": list(packet["source_map"]),
                              "measurement": {"body_sha256": digest(body)}})
        if n == number:
            request = {"body": body, "source_map": packet["source_map"], "input_artifact_ids": [key],
                       "case_group": {**meta, "index": n, "purpose": "local_analysis", "aliases": aliases,
                                      "body_sha256": digest(body), "plan_artifact_id": key}}
    return {"plan": plan, "plan_id": key, "request": request}


def _checked(ctx, parts, *, counter=False, version=VERSION):
    results = []
    for n, aliases in enumerate(parts, 1):
        packet = groups.prepare_part(ctx, n, aliases, version=version)
        reply = {"finding": "待核", "members": [
            _member(a, next((s for s, x in ctx["owner"].items() if x == a), ""),
                    ["K2"] if counter and a == "B" else [], version=version) for a in aliases]}
        Draft202012Validator(packet["output_format"]["json_schema"]["schema"]).validate(reply)
        assert len(encoded(reply)) <= packet["max_output_bytes"]
        results.append(groups.check_part(json.dumps(reply), ctx, **_bound(ctx, parts, n, version)))
    return results


def _answer(edges):
    return [{"id": e["id"], "source_ids": e["source_ids"], "counter_ids": e["counter_ids"],
             "decision": "unresolved", "gap": "identity", "reason": "核对实例"} for e in edges]


@pytest.mark.parametrize("stage", ["C3", "C6"])
def test_original_stage_questions_schema_and_parser(sample, stage):
    context, base, prior = final.fixture(sample)
    ledger = base["input_ledger"]
    aliases = list(base["case_boundary"]["member_aliases"].values())
    activity = ledger["activity_projection"] = {"fingerprint": digest(aliases), "members": {
        aid: {"partition": None, "object_key": None, "event_time": None,
              "material_id": (member.get("material") or {}).get("id"),
              "revision": (member.get("material") or {}).get("revision") or 1}
        for aid, member in sample["context"]["alerts"].items()}}
    comparison = {"state": "initial", "result_id": None}
    if stage == "C3":
        prompt, _ = initial.boundary.messages(base, context, [])
        base["case_group_data"] = {"records": ledger["records"], "messages": prompt, "activity": activity}
        prepared = base
    else:
        prepared = final.inputs.build("C6", context, base, {}, previous=prior, prior_id=uuid4(),
                                      extra={"comparison": comparison})
    ctx = groups.group_context(stage, prepared)
    parts = [aliases[:1], aliases[1:]]
    checked = _checked(ctx, parts)
    budget = groups.synthesis_input(ctx, parts)
    packet = groups.synthesis_input(ctx, parts, checked)
    assert len(encoded(packet["messages"])) <= len(encoded(budget["messages"])) + budget["extra_bytes"]
    assert packet["messages"][2:] == ctx["messages"][2:]
    for question in context.questions:
        if question.id != "coverage":
            assert question.text in packet["messages"][1]["content"]
    stage_input = {**prepared, **packet}
    if stage == "C3":
        answer = initial.answer_for(stage_input, context)
        fmt = initial.adapter.output_format(stage_input, context, {})
    else:
        answer = final.final_answer(stage_input, context, comparison)
        fmt = final.outputs.final_format(stage_input, context, comparison)
    original = deepcopy(fmt)
    if packet["relations"]:
        answer["group_checks"] = _answer(packet["relations"])
    schema = groups.synthesis_format(fmt, ctx, parts)["json_schema"]["schema"]
    Draft202012Validator(schema).validate(answer)
    assert fmt == original
    content = groups.check_synthesis(json.dumps(answer), ctx, checked)
    Draft202012Validator(original["json_schema"]["schema"]).validate(json.loads(content))
    if stage == "C3":
        assert initial.adapter.parse(content, stage_input, context, {})
    else:
        assert final.outputs.parse_final(content, stage_input, context, comparison)


def _case(*, conflict=True):
    records, passages, sources, members = [], [], {}, {}
    aliases = {"first": "A", "second": "B"}

    def add(kind, text, **meta):
        passages.append(({"kind": kind, "length": len(text), **meta}, text))

    def field(aid, sid, key, value):
        ref = {"type": "alert_material", "id": members[aid]["material_id"], "role": "observation",
               "source_path": "$.ocsf_json." + key}
        records.append({"id": sid, "alert_ids": [aid], "ref": ref, "block": "material", "value": value})
        sources[sid] = {"ref": ref, "alert_ids": [aid], "visible_value_sha256": digest(value)}

    add("questions", "核对活动的范围")
    add("predecessor_reference", "前案仅作背景")
    for i, (aid, alias) in enumerate(aliases.items(), 1):
        members[aid] = {"material_id": str(uuid4()), "revision": 1, "partition": "p", "object_key": "o"}
        field(aid, f"S{i}", "process.uid", "shared")
        field(aid, f"D{i}", "device.uid", "device")
        field(aid, f"K{i}", "process.pid", i if conflict else 1)
        field(aid, f"U{i}", "file.size", 0)
        add("heading", alias)
        add("source", f"[K{i}] process.pid", ids=[f"K{i}"])
        add("source", f"[U{i}] file.size", ids=[f"U{i}"])
    add("heading", "观察")
    add("source", "A[S1] B[S2] process.uid", ids=["S1", "S2"])
    add("source", "A[D1] B[D2] device.uid", ids=["D1", "D2"])
    body = "\n".join(t for p, t in passages)
    return {"case_boundary": {"member_aliases": aliases,
                              "c3_passages": {"body_sha256": digest(body), "parts": [p for p, _ in passages]}},
            "source_map": sources, "case_group_data": {"records": records, "activity": {"members": members},
                "passages": passages,
                "messages": [{"role": "system", "content": "初判"}, {"role": "user", "content": body}]}}


PARTS = [["A"], ["B"]]


def test_two_ends_with_sole_counter_and_original_response_offsets():
    ctx = groups.group_context("C3", _case())
    packet = groups.prepare_part(ctx, 1, PARTS[0])
    assert "A[S1]" in packet["messages"][1]["content"] and "B[S2]" not in packet["messages"][1]["content"]
    assert set(packet["source_map"]) == {"S1", "K1", "D1", "U1"}
    checked = _checked(ctx, PARTS, counter=True)
    data = groups.synthesis_input(ctx, PARTS, checked)
    assert "前案仅作背景" in data["messages"][1]["content"]
    assert set(data["source_map"]) == {"S1", "S2", "K1", "K2", "D1", "D2"}
    [edge] = data["relations"]
    assert edge["source_ids"] == ["S1", "S2"] and "K2" in edge["counter_ids"] and edge["pending"]
    # C3/C6 preserve original text spans and UTF-8 hashes even if the
    # provider orders the additional property first or in the middle.
    pairs = [("summary", "保留原文"), ("members", [{"evidence_ids": ["K2"]}])]
    for pos in range(3):
        raw = json.dumps(dict([*pairs[:pos], ("group_checks", _answer([edge])), *pairs[pos:]]),
                         ensure_ascii=False, indent=2)
        clean = groups.check_synthesis(raw, ctx, checked)
        assert len(raw) == len(clean) and json.loads(clean) == dict(pairs)
        assert all(raw.index(key) == clean.index(key) for key, _ in pairs)


@pytest.mark.parametrize("defect", ["omission", "one_end", "reversal", "counter", "outside", "weak", "duplicate"])
def test_complete_member_coverage_never_substitutes_for_a_cross_check(defect):
    ctx = groups.group_context("C3", _case())
    checked = _checked(ctx, PARTS)
    packet = groups.synthesis_input(ctx, PARTS, checked)
    [check] = _answer(packet["relations"])
    raw = {"summary": "待核", "group_checks": [check]}
    if defect == "omission":
        raw.pop("group_checks")
    elif defect == "one_end":
        check["source_ids"].pop()
    elif defect == "reversal":
        check["source_ids"].reverse()
    elif defect == "counter":
        check["counter_ids"] = []
    elif defect == "outside":
        raw["members"] = [{"evidence_ids": ["predecessor_reference"]}]
    elif defect == "weak":
        check.update(decision="supported", gap="none")
    else:
        raw["group_checks"].append(check)
    with pytest.raises(StoreError):
        groups.check_synthesis(json.dumps(raw), ctx, checked)


def test_same_typed_instance_requires_matching_scope_and_verified_parts():
    prepared = _case(conflict=False)
    ctx = groups.group_context("C3", prepared)
    checked = _checked(ctx, PARTS)
    [check] = _answer(groups.synthesis_input(ctx, PARTS, checked)["relations"])
    check.update(decision="supported", gap="none")
    raw = {"group_checks": [check], "summary": "核查范围"}
    assert json.loads(groups.check_synthesis(json.dumps(raw), ctx, checked)) == {"summary": raw["summary"]}
    for invalid in [checked[:1], [checked[0]] * 2, list(reversed(checked))]:
        with pytest.raises(StoreError):
            groups.synthesis_input(ctx, PARTS, invalid)
    prepared["case_group_data"]["activity"]["members"]["first"]["revision"] += 1
    revised = groups.group_context("C3", prepared)
    with pytest.raises(StoreError, match="binding_invalid"):
        groups.synthesis_input(revised, PARTS, checked)
    prepared["case_group_data"]["records"][0]["value"] = False
    with pytest.raises(StoreError, match="source_invalid"):
        groups.group_context("C3", prepared)


@pytest.mark.parametrize("stage", ["C3", "C6"])
def test_bound_local_directions_and_normalized_synthesis_budget(stage):
    ctx = groups.group_context(stage, _case())
    current = _checked(ctx, PARTS, counter=True)
    old = _checked(ctx, PARTS, counter=True, version=LEGACY_VERSION)
    assert current == old == _checked(ctx, PARTS, counter=True, version=V2_VERSION)
    for n, aliases in enumerate(PARTS, 1):
        packet = groups.prepare_part(ctx, n, aliases)
        props = packet["output_format"]["json_schema"]["schema"]["$defs"]["LocalMember"]["properties"]
        assert set(props) == {"alert_ref", "assessment", "state", "evidence_ids", "exception", "gap", "cross_check"}
        assert props["evidence_ids"]["maxItems"] == 2 and "uniqueItems" not in props["evidence_ids"]
        assert packet["max_output_bytes"] == groups.prepare_part(ctx, n, aliases, version=V2_VERSION)["max_output_bytes"]
        assert packet["max_output_bytes"] < groups.prepare_part(ctx, n, aliases, version=LEGACY_VERSION)["max_output_bytes"]
    budget = groups.synthesis_input(ctx, PARTS)
    normalized = sum(groups.prepare_part(ctx, n, a, version=LEGACY_VERSION)["max_output_bytes"]
                     for n, a in enumerate(PARTS, 1))
    assert budget["extra_bytes"] >= normalized
    packet = groups.synthesis_input(ctx, PARTS, current)
    assert len(encoded(packet["messages"])) <= len(encoded(budget["messages"])) + budget["extra_bytes"]
    assert packet == groups.synthesis_input(ctx, PARTS, old)
    [edge] = packet["relations"]
    assert edge["pending"] and "K2" in edge["counter_ids"] and "K2" in packet["source_map"]
    # Missing the sole known opposite still fails if the local did not select it.
    checked = _checked(ctx, PARTS)
    [edge] = groups.synthesis_input(ctx, PARTS, checked)["relations"]
    assert "K2" in edge["counter_ids"]
    [check] = _answer([edge])
    check["counter_ids"] = []
    with pytest.raises(StoreError):
        groups.check_synthesis(json.dumps({"group_checks": [check]}), ctx, checked)


@pytest.mark.parametrize("stage", ["C3", "C6"])
def test_local_protocol_bound_to_plan_not_response_shape(stage):
    ctx = groups.group_context(stage, _case())
    for version in (LEGACY_VERSION, V2_VERSION, VERSION):
        bound = _bound(ctx, PARTS, 1, version)
        group = bound["request"]["case_group"]
        if version == LEGACY_VERSION:
            del group["version"], group["stage"]
        row = _member("A", "S1", version=version)
        content = json.dumps({"finding": "待核", "members": [row]})
        assert groups.check_part(content, ctx, **bound)["members"][0]["support"] == "S1"
        for invalid in [_member("A", "S1", ["S1"], version=version),
                        _member("A", "S1", ["S2"], version=version), _member("A", "S2", version=version),
                        {**row, "assessment": "conflict", "state": "unresolved"},
                        _member("A", "S1", version=VERSION if version == LEGACY_VERSION else LEGACY_VERSION)]:
            with pytest.raises(StoreError):
                groups.check_part(json.dumps({"finding": "待核", "members": [invalid]}), ctx, **bound)
        for key, value in [("version", "unknown"), ("version", None),
                           ("version", V2_VERSION if version == VERSION else VERSION),
                           ("index", 2), ("aliases", ["B"]), ("body_sha256", ""), ("source_binding", ""),
                           ("stage", "C3" if stage == "C6" else "C6"), ("plan_artifact_id", str(uuid4()))]:
            wrong = {**bound["request"], "case_group": {**group, key: value}}
            with pytest.raises(StoreError):
                groups.check_part(content, ctx, **{**bound, "request": wrong})
        with pytest.raises(StoreError):
            groups.check_part(content, ctx, **{**bound, "plan": None})
        for missing in ({"input_artifact_ids": []}, {"body": {}}, {"source_map": {}}):
            with pytest.raises(StoreError):
                groups.check_part(content, ctx, **{**bound, "request": {**bound["request"], **missing}})
        if version != LEGACY_VERSION:
            del group["version"]
            with pytest.raises(StoreError, match="version_invalid"):
                groups.check_part(content, ctx, **bound)


@pytest.mark.parametrize("stage", ["C3", "C6"])
@pytest.mark.parametrize("version", [V2_VERSION, VERSION])
def test_empty_duplicate_wrong_role_and_members(stage, version):
    case = _case()
    case["case_group_data"]["records"][1]["ref"]["role"] = "source_label"
    ctx = groups.group_context(stage, case)
    bound = _bound(ctx, PARTS, 1, version)
    row = _member("A", "S1")
    uncertain = {**row, "assessment": "unknown", "state": "unresolved", "gap": "context"}
    reply = json.dumps({"finding": "待核", "members": [uncertain]})
    assert groups.check_part(reply, ctx, **bound)["members"][0]["state"] == "unresolved"
    for rows in [[], [row, row], [_member("A", "")], [{**row, "support": "S1"}],
                 [{**row, "evidence_ids": ["S1", "K1"]}], [{**row, "evidence_ids": ["D1"]}],
                 [{**row, "evidence_ids": ["S1", "K1", "U1"]}], [{**row, "evidence_ids": [""]}]]:
        with pytest.raises(StoreError):
            groups.check_part(json.dumps({"finding": "待核", "members": rows}), ctx, **bound)
    bound["request"]["source_map"].pop("S1")
    with pytest.raises(StoreError):
        groups.check_part(reply, ctx, **bound)


@pytest.mark.parametrize("stage", ["C3", "C6"])
def test_no_observation_retains_gap_and_the_original_schema(stage):
    prepared = _case()
    for row in prepared["case_group_data"]["records"]:
        row["ref"]["role"] = "source_label"
    ctx = groups.group_context(stage, prepared)
    checked = _checked(ctx, PARTS)
    assert all(p["members"][0]["gap"] == "missing_source" for p in checked)
    assert not groups.synthesis_input(ctx, PARTS, checked)["relations"]
    original = {"summary": "仍待核"}
    text = json.dumps(original)
    assert groups.check_synthesis(text, ctx, checked) == text
    checked[0]["members"][0].update(assessment="observed", state="summarized")
    with pytest.raises(StoreError, match="source_missing"):
        groups.synthesis_input(ctx, PARTS, checked)


@pytest.mark.parametrize("stage", ["C3", "C6"])
@pytest.mark.parametrize("available", [("A", "B"), (), ("A",)])
def test_group_observation_availability_uses_only_direct_visible_members(stage, available):
    prepared = _case()
    aliases = ["A", "B"]
    for row in prepared["case_group_data"]["records"]:
        if prepared["case_boundary"]["member_aliases"][row["alert_ids"][0]] not in available:
            row["ref"]["role"] = "source_label" if row["id"].startswith("S") else "human_statement"
    ctx = groups.group_context(stage, prepared)
    bound = _bound(ctx, [aliases], 1)
    body = bound["request"]["body"]
    assert ("missing_source" in body["messages"][0]["content"]) == (len(available) < len(aliases))
    members = [_member(alias, f"S{n}" if alias in available else "") for n, alias in enumerate(aliases, 1)]
    if available:
        members[0].update(assessment="unknown", state="unresolved", gap="context")
    good = {"members": members, "finding": "待核"}
    groups.check_part(json.dumps(good), ctx, **bound)
    contradictory = deepcopy(good)
    if available:
        contradictory["members"][0].update(assessment="observed", gap="missing_source")
    else:
        contradictory["members"][0]["gap"] = "context"
    with pytest.raises(StoreError, match="part_state_invalid" if available else "part_source_missing"):
        groups.check_part(json.dumps(contradictory), ctx, **bound)
    wrong_scope = deepcopy(good)
    wrong_scope["members"][-1] = _member("B", "" if "B" in available else "S2")
    with pytest.raises(StoreError):
        groups.check_part(json.dumps(wrong_scope), ctx, **bound)
    for kind, profile in (("chat_completions", "standard"), ("chat_completions", "vllm_grammar_v1"),
                          ("deepseek_responses", "standard")):
        schema = provider.wire(body["response_format"], kind, profile)
        member = schema["$defs"]["LocalMember"]
        branches = member.get("anyOf", [member])
        assert len(branches) == (2 if len(available) == 1 else 1)
        assert all(b["type"] == "object" and b["additionalProperties"] is False
                   and set(b["required"]) == b["properties"].keys() for b in branches)
        assert sorted(a for b in branches for a in b["properties"]["alert_ref"]["enum"]) == aliases
        validator = Draft202012Validator(schema)
        validator.validate(good)
        assert not validator.is_valid(contradictory) and not validator.is_valid(wrong_scope)
    previous = _bound(ctx, [aliases], 1, V2_VERSION)
    schema = previous["request"]["body"]["response_format"]["json_schema"]["schema"]
    assert Draft202012Validator(schema).is_valid(contradictory)
    with pytest.raises(StoreError, match="part_state_invalid" if available else "part_source_missing"):
        groups.check_part(json.dumps(contradictory), ctx, **previous)


@pytest.mark.parametrize("stage", ["C3", "C6"])
def test_lost_member_source_cannot_be_reclassified_as_unavailable(stage, monkeypatch):
    ctx = groups.group_context(stage, _case())
    bound = _bound(ctx, PARTS, 1)
    source = next(s for s, owner in ctx["owner"].items() if owner == "A" and s != "S1")
    del bound["request"]["source_map"][source]
    bound["plan"]["parts"][0]["source_ids"].remove(source)
    with pytest.raises(StoreError, match="unseen_source"):
        groups.check_part(json.dumps({"finding": "待核", "members": [_member("A", "S1")]}), ctx, **bound)
    texts, sources = groups.select(ctx, aliases=["A"])
    del sources[source]
    monkeypatch.setattr(groups, "select", lambda *args, **kwargs: (texts, sources))
    with pytest.raises(StoreError, match="unseen_source"):
        groups.prepare_part(ctx, 1, ["A"])


def test_unknown_scope_cannot_confirm_even_matching_instance_keys():
    prepared = _case(conflict=False)
    prepared["case_group_data"]["activity"]["members"]["first"].update(gaps=["unknown_time"], partition=None)
    ctx = groups.group_context("C3", prepared)
    checked = _checked(ctx, PARTS)
    data = groups.synthesis_input(ctx, PARTS, checked)
    [edge] = data["relations"]
    assert edge["scope_pending"] and edge["pending"]
    [check] = _answer([edge])
    check.update(decision="supported", gap="none")
    with pytest.raises(StoreError, match="direction_invalid"):
        groups.check_synthesis(json.dumps({"group_checks": [check]}), ctx, checked)
