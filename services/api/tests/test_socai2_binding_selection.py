"""C3 offers fixed query scopes using the host actually queried by the lake."""
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID

import pytest
from app.socai2.baseline_contracts import Limits
from app.socai2.baseline_dispatch import offered_bindings, ranked_bindings
from app.socai2.baseline_evidence_tools import (
    TOOLS,
    binding_unavailable_reason,
    confirmed_binding_unavailable,
)
from app.socai2.baseline_store import encoded


def field(name, path, value, *, conflict=False):
    return {"name": name, "source_path": "$.ocsf_json." + path, "value": value, "conflict": conflict}


def binding(host, tool, members):
    key = '["host","' + host + '"]'
    return {"hostname": host, "tool_name": tool, "alert_ids": members,
        "objects": [{"object_key": key, "alert_id": aid} for aid in members],
        "scope": {"window_start": "2026-11-06T12:49:00Z", "window_end": "2026-11-06T12:51:00Z"}}


def test_selector_preserves_matching_scopes_before_catalog_byte_limit():
    aids = [str(UUID(int=i)) for i in range(1, 4)]
    kinds = ("process_activity", "process_activity", "authentication_activity")
    members = {aid: {"fields": [field("event_kind", "class_uid", kind),
        field("device_name", "device.name", "source"), field("dst_hostname", "dst_endpoint.hostname", "remote")]}
        for aid, kind in zip(aids, kinds, strict=True)}
    # All decoy IDs sort first and claim the same member coverage. The hash by
    # itself and member count alone cannot identify the query's source host.
    bindings = {f"a{i}": binding(f"remote-{i}", "process_activity", aids) for i in range(9)}
    bindings.update({"zz-" + tool: binding("source", tool, aids) for tool in TOOLS})
    now = datetime.now(UTC)
    limits = Limits(max_model_calls=4, max_tool_calls=4, max_tokens=48000, max_rows_per_query=200,
        deadline_at=now + timedelta(seconds=120), policy_version="test")
    options, mapping, excluded = offered_bindings({"bindings": bindings}, limits, now, [],
        SimpleNamespace(configured=lambda: True), members=members)
    assert [(o["hostname"], o["tool_name"]) for o in options[:3]] == [
        ("source", "process_activity"), ("source", "authentication_activity"), ("source", "network_connections")]
    assert excluded and len(encoded(options)) <= 1800
    assert all(e["reason"] == "binding_catalog_input_limit" for e in excluded)
    assert {e["binding_id"] for e in excluded}.isdisjoint(b["binding_id"] for b in mapping.values())
    for opt in options:
        original = bindings[mapping[opt["binding_id"]]["binding_id"]]
        assert original["alert_ids"] == opt["alert_ids"] and original["hostname"] == opt["hostname"]
        assert {o["object_key"] for o in original["objects"]} == set(opt["object_keys"])


def test_lake_host_precedence_conflicts_and_legacy_materials():
    aid = "member"
    hosts = ("first", "second", "third")
    catalog = {"bindings": {host: binding(host, "process_activity", [aid]) for host in hosts}}

    def first(fields):
        return ranked_bindings(catalog, {aid: {"fields": fields}})[0][0]

    src = field("src_hostname", "src_endpoint.hostname", "second")
    assert first([src, field("device_name", "device.name", "third")]) == "third"
    assert first([src, field("device_name", "device.hostname", "third")]) == "second"
    assert first([field("dst_hostname", "dst_endpoint.hostname", "third")]) == "first"
    assert first([src, field("device_name", "device.name", "third", conflict=True)]) == "first"
    assert first([field("src_hostname", "src_endpoint.hostname", "SECOND")]) == "first"
    assert first([{"name": "device_name", "value": "third"}]) == "first"
    assert first([{k: v for k, v in src.items() if k != "conflict"}]) == "first"
    assert [bid for bid, _ in ranked_bindings(catalog, None)] == list(hosts)


@pytest.mark.parametrize(("start", "end", "expected"), [
    (None, "2026-01-01T01:00:00Z", "query_window_not_defined"),
    ("2026-01-01T00:00:00Z", None, "query_window_not_defined"),
    ("invalid", "2026-01-01T01:00:00Z", "query_window_invalid"),
    ("2026-01-01T00:00:00", "2026-01-01T01:00:00Z", "query_window_invalid"),
    ("2026-01-01T08:00:00+08:00", "2026-01-01T00:00:00Z", "query_window_empty"),
    ("2026-01-01T01:00:00Z", "2026-01-01T00:00:00Z", "query_window_empty"),
    ("2026-01-01T08:00:00+08:00", "2026-01-01T00:01:00Z", None),
])
def test_query_eligibility_uses_an_ordered_pair_of_absolute_times(start, end, expected):
    candidate = {"tool_name": "process_activity", "scope": {"window_start": start, "window_end": end}}
    assert binding_unavailable_reason(candidate, SimpleNamespace(configured=lambda: True)) == expected


@pytest.mark.parametrize(("projection", "confirmed"), [
    ({"state": "skipped", "binding_unavailable": True}, True),
    ({"state": "failed", "binding_unavailable": True}, True),
    ({"state": "failed", "reason": "lake_source_unavailable"}, False),
    ({"state": "skipped", "reason": "tool_budget_exhausted"}, False),
    ({"state": "unknown", "binding_unavailable": True}, False),
    ({"state": "completed"}, False),
])
def test_reselection_requires_an_explicit_binding_failure(projection, confirmed):
    assert confirmed_binding_unavailable(projection) is confirmed


@pytest.mark.asyncio
async def test_deep_checks_each_frozen_binding_like_c3(monkeypatch):
    from app.socai2 import case_followup_loader as loader
    from app.socai2.baseline_evidence_tools import VERSION

    now = datetime.now(UTC)
    scope = {"window_start": (now - timedelta(minutes=5)).isoformat(), "window_end": now.isoformat()}
    absent = {"window_start": None, "window_end": None}
    first, second = (str(UUID(int=i)) for i in (1, 2))
    good = binding("node-one", "process_activity", [first])
    missing = binding("node-two", "process_activity", [second])
    snapshot = {**missing, "tool_name": "product_host_details", "contract_version": VERSION,
                "source_alert_id": second, "connector_id": str(UUID(int=3))}
    good["scope"], missing["scope"], snapshot["scope"] = scope, absent, absent
    catalog = {"bindings": {"good": good, "missing": missing, "snapshot": snapshot}}
    limits = Limits(max_model_calls=4, max_tokens=5000, max_tool_calls=3, max_rows_per_query=10,
                    deadline_at=now + timedelta(hours=1), policy_version="test")
    context = SimpleNamespace(scope=SimpleNamespace(model_dump=lambda **_: scope))
    run = {"limits": limits.model_dump(mode="json")}
    steps = []

    async def frozen(*_):
        return run, context, {}, {}, {"catalog": catalog}, [], steps, now

    monkeypatch.setattr(loader, "load", frozen)
    monkeypatch.setattr(loader, "build", lambda *_, **fields: fields)
    monkeypatch.setattr(loader, "inputs", lambda prepared, *_: prepared)
    lake = SimpleNamespace(configured=lambda: True)
    options, mapping, excluded = offered_bindings(catalog, limits, now, steps, lake)
    deep = await loader.deep(None, None, None, None, "question", None, None, lake)
    assert {v["binding_id"] for v in mapping.values()} == set(deep["binding_map"].values()) == {"good", "snapshot"}
    assert {o["tool_name"] for o in options} == {o["tool_name"] for o in deep["options"]}
    assert excluded == [{"binding_id": "missing", "reason": "query_window_not_defined"}]
    assert binding_unavailable_reason(snapshot, lake) is None
    steps.append({"stage_code": "C4.query", "name": "good", "kind": "tool", "state": "skipped", "output_artifact_id": None})
    deep = await loader.deep(None, None, None, None, "question", None, None, lake)
    assert set(deep["binding_map"].values()) == {"snapshot"}
    lake.unavailable_reason = lambda b: "product_source_not_enabled" if b is snapshot else None
    deep = await loader.deep(None, None, None, None, "question", None, None, lake)
    assert not deep["binding_map"]
    assert binding_unavailable_reason(snapshot, lake) == "product_source_not_enabled"
