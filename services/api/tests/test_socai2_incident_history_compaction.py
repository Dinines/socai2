"""Incident overflow keeps the frozen history scope and callable source IDs."""
import asyncio
import copy
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
import test_socai2_incident_model_boundary as incident_fixture
from app.socai2 import incident_diagnosis_executor as executor
from app.socai2 import incident_history_compaction as history
from app.socai2 import incident_model_boundary as boundary
from app.socai2 import incident_output_adapter as output
from app.socai2 import runtime_policy
from app.socai2.baseline_store import StoreError, digest, encoded
from app.socai2.incident_query_receipts import receipts, reference_roles
from app.socai2.stage_results import validate_refs
from jsonschema import Draft202012Validator
from test_socai2_incident_model_boundary import answer, build, load_profile

sample = incident_fixture.sample


def replace_rows(receipt, rows):
    body = receipt["content_json"]
    body.update(rows=rows, returned_rows=len(rows), state="completed")
    receipt.update(sha256=digest(body), size_bytes=len(encoded(body)))


@pytest.fixture
def repeated(sample):
    source = sample[0]
    histories = [(aid, row) for aid, row in receipts(source) if row["content_json"]["tool_name"] == "history"]
    (aid, first), (other, second) = histories[:2]
    assert aid != other
    original = copy.deepcopy(next(item for _, row in histories for item in row["content_json"].get("rows", [])
                                  if item["record"].get("triage")))
    original.update(object_key=str(uuid4()), match_basis="object")
    original["record"].update(observed_count=0, authorized=False, permissions_after=[],
                              feedback={"comment": "授权范围待核。"})
    duplicate = {**copy.deepcopy(original), "object_key": str(uuid4())}
    replace_rows(first, [original, duplicate])
    replace_rows(second, [copy.deepcopy(original)])
    for _, row in histories[2:]:
        replace_rows(row, [])
    for member in source["members"]:
        member["triage"].update(source_refs=[], recommendations=[])
    return SimpleNamespace(first=first, second=second, aid=aid, other=other,
                           profile=load_profile({"profile": "incident-input-v1.json"}))


def test_history_roundtrip_keeps_each_position_and_only_allows_visible_ids(sample, repeated):
    full = build(sample)
    before = copy.deepcopy(full)
    short = history.compact(sample[0], full, repeated.profile, {"context_fits": False})
    assert full == before
    visible = short["source_map"]
    restored = json.loads(encoded(visible))
    groups = json.loads(encoded(short["boundary"]))["history_compaction"]["other_sources_by_representative"]
    assert len(groups) == 3
    assert {visible[sid]["ref"]["role"] for sid in groups} == {"source_label", "prior_analysis", "human_statement"}
    for sid, hidden in groups.items():
        assert len(hidden) == 1
        old, entry = next(iter(hidden.items()))
        assert sid in visible and old not in visible
        assert entry["alert_ids"] == visible[sid]["alert_ids"] == [repeated.aid]
        assert entry["ref"]["id"] == visible[sid]["ref"]["id"] == repeated.first["id"]
        assert entry["ref"]["source_path"] == visible[sid]["ref"]["source_path"].replace("$.rows.0", "$.rows.1")
        assert entry["ref"]["role"] == visible[sid]["ref"]["role"]
        restored.update(hidden)
    assert restored == json.loads(encoded(full["source_map"]))
    assert history.NOTICE in short["user"]
    assert {item["id"] for item in short["data"]["items"]} == set(visible)
    assert all(m["included"] == sum(m["alert_id"] in entry["alert_ids"] for entry in visible.values())
               for m in short["data"]["members"])
    assert any(src["ref"]["id"] == repeated.second["id"] and src["alert_ids"] == [repeated.other]
               for src in visible.values())
    validate_refs({"source_refs": [s["ref"] for s in restored.values()]}, *sample, reference_roles(sample[0]))

    schema = output.candidate_schema(short)
    history.share_enums(schema)
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    body = answer(short)
    body.update(business_verdict="needs_review")
    sid = next(iter(groups))
    body["diagnosis"]["source_ids"].append(sid)
    validator.validate(body)
    result, _ = output.parse(json.dumps(body), short)
    assert visible[sid]["ref"] in result.model_dump(mode="json")["source_refs"]
    body["diagnosis"]["source_ids"][-1] = next(iter(groups[sid]))
    assert not validator.is_valid(body)
    body["diagnosis"]["source_ids"][-1] = sid
    target = next(m for m in body["members"] if m["alert_ref"] == short["member_aliases"][repeated.other])
    target["source_ids"] = [sid]
    with pytest.raises(StoreError):
        output.parse(json.dumps(body), short)


@pytest.mark.parametrize("change", ["subject", "version", "basis", "missing", "scope", "triage", "recommendation"])
def test_unverified_matches_and_pinned_paths_stay_visible(sample, repeated, change):
    rows = repeated.first["content_json"]["rows"]
    second = rows[1]
    if change == "subject":
        second["record_id"] = second["record"]["id"] = str(uuid4())
    elif change == "version":
        second["record"]["observed_count"] = False
    elif change == "basis":
        second["match_basis"] += "_other"
    elif change == "missing":
        second.pop("object_key")
    elif change == "scope":
        second["namespace"] = str(uuid4())
    else:
        member = next(m for m in sample[0]["members"] if m["alert"]["id"] == repeated.aid)
        ref = {"id": repeated.first["id"], "type": "artifact", "source_path": "$.rows.1.record.triage"}
        if change == "triage":
            member["triage"]["source_refs"] = [ref]
        else:
            member["triage"]["recommendations"] = [{"source_refs": [ref]}]
    replace_rows(repeated.first, rows)
    full = build(sample)
    assert history.compact(sample[0], full, repeated.profile, {"context_fits": False}) is None


def values(node, defs):
    if "$ref" in node:
        return values(defs[node["$ref"].split("/")[-1]], defs)
    if "anyOf" in node:
        return [sid for part in node["anyOf"] for sid in values(part, defs)]
    return node["enum"]


def test_factored_roles_preserve_each_set_and_unknown_constraints(sample, repeated):
    prepared = history.compact(sample[0], build(sample), repeated.profile, {"context_fits": False})
    schema = output.candidate_schema(prepared)
    before = copy.deepcopy(schema)
    history.share_enums(schema)
    assert schema != before
    original, shared = before["$defs"], schema["$defs"]
    for name in ("SourceId", "MemberSourceId"):
        assert sorted(values(shared[name], shared)) == original[name]["enum"]

    def severity(obj):
        return obj["properties"]["severity_opinion"]["properties"]["source_refs"]["items"]

    assert sorted(values(severity(schema), shared)) == severity(before)["enum"]
    severity(before)["minLength"] = 1
    guarded = copy.deepcopy(before)
    history.share_enums(guarded)
    assert guarded == before


@pytest.mark.parametrize("fits", [(True,), (False, True), (False, False)])
def test_admission_only_after_context_rejection_and_original_batch_fallback(sample, repeated, fits):
    model = runtime_policy.active_policy().model
    messages, _, _, prepared = boundary.build(*sample, repeated.profile)
    calls = []

    async def measure(body, stage):
        assert stage == "I"
        calls.append(digest(body))
        return {"context_fits": fits[len(calls) - 1], "body_sha256": calls[-1]}

    gateway = SimpleNamespace(model=model.alias, measure=measure)
    original = executor.single_request(gateway, model, messages, prepared)
    body, selected, measurement = asyncio.run(executor.measure_single(
        gateway, original, messages, prepared, sample[0], repeated.profile, model, 30))
    assert len(calls) == len(fits)
    assert measurement["body_sha256"] == digest(body)
    if fits == (False, True):
        assert selected is not prepared and calls[1] != calls[0]
        assert selected["boundary"]["history_compaction"]["original_measurement"]["body_sha256"] == calls[0]
        assert digest(body) == calls[1]
    else:
        assert selected is prepared and body is original
        assert digest(body) == calls[0] and "history_compaction" not in selected["boundary"]


@pytest.mark.parametrize("guard", ["message", "bytes", "meter"])
def test_compacted_request_still_requires_guards_and_meter(sample, repeated, monkeypatch, guard):
    model = runtime_policy.active_policy().model
    messages, _, _, prepared = boundary.build(*sample, repeated.profile)
    calls = []

    async def measure(body, stage):
        calls.append(digest(body))
        if len(calls) == 2:
            raise StoreError("token_meter_unavailable", 503)
        return {"context_fits": False, "body_sha256": calls[0]}

    gateway = SimpleNamespace(model=model.alias, measure=measure)
    original = executor.single_request(gateway, model, messages, prepared)
    if guard == "message":
        monkeypatch.setattr(boundary, "message_capacity", lambda *_: "incident_message_too_large")
    if guard == "bytes":
        monkeypatch.setattr(executor, "draft_limit", lambda: 1)
    attempt = executor.measure_single(gateway, original, messages, prepared, sample[0], repeated.profile, model, 30)
    if guard == "meter":
        with pytest.raises(StoreError) as err:
            asyncio.run(attempt)
        assert err.value.code == "token_meter_unavailable" and len(calls) == 2
    else:
        body, selected, _ = asyncio.run(attempt)
        assert selected is prepared and body is original and len(calls) == 1
