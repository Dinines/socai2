"""Deterministic activity grouping and change classification, without services."""

from copy import deepcopy
from dataclasses import FrozenInstanceError, replace
from datetime import datetime, timedelta, timezone
from ipaddress import IPv4Address
from secrets import randbits
from uuid import uuid4

import pytest
from app.socai2.baseline_store import StoreError
from app.socai2.investigation_activity import (
    FUSION_MATERIAL,
    ActivityPolicy,
    build_activity_snapshot,
    compare_activity,
)

POLICY = ActivityPolicy(
    version="v1",
    window_seconds=3600,
    group_paths=["/detection/type_id"],
    scope_paths=["/ocsf_json/src_endpoint/ip"],
    object_paths=["/ocsf_json/dst_endpoint/ip"],
    result_path="/ocsf_json/status_id",
    count_threshold=4,
    max_wait_seconds=60,
)


def observation(origin=None):
    if origin is not None:
        return dict(deepcopy(origin), alert_id=uuid4(), material_id=uuid4())
    return {
        "alert_id": uuid4(),
        "material_id": uuid4(),
        "revision": 1,
        "source_namespace": "lyc" + uuid4().hex,
        "event_time": datetime.now(timezone.utc).replace(
            minute=0, second=0, microsecond=0
        ),
        "event_time_source": "source",
        "material_state": "complete",
        "sha256": None,
        "ocsf_json": {
            "src_endpoint": {"ip": str(IPv4Address(randbits(32)))},
            "dst_endpoint": {"ip": str(IPv4Address(randbits(32)))},
            "status_id": False,
        },
        "detection": {"type_id": 0},
        "triage": None,
        "feedback": None,
    }


def _change_endpoint(row, name):
    endpoint = row["ocsf_json"][name]
    endpoint["ip"] = str(IPv4Address(int(IPv4Address(endpoint["ip"])) ^ 1))


@pytest.fixture
def freeze():
    tenant_id, subject_id = uuid4(), uuid4()

    def capture(*rows, policy=POLICY, kind="incident"):
        return build_activity_snapshot(tenant_id, kind, subject_id, policy, rows)

    return capture


def test_policy_is_deeply_frozen_and_rejects_unknown_or_ambiguous_inputs():
    values = POLICY.frozen()
    policy = ActivityPolicy(**values)
    values["group_paths"].clear()
    assert policy == POLICY
    with pytest.raises(FrozenInstanceError):
        policy.window_seconds = 1
    for change in (
        {"version": None},
        {"window_seconds": False},
        {"max_wait_seconds": 0},
        {"count_threshold": 1.0},
        {"scope_paths": []},
        {"object_paths": POLICY.result_path},
        {"group_paths": POLICY.group_paths * 2},
        {"group_paths": ["/detection/~3"]},
        {"result_path": "/ocsf_json"},
        {"scope_paths": ["/tenant_id"]},
    ):
        with pytest.raises(ValueError):
            replace(policy, **change)


def test_members_are_counted_once_with_distinct_objects_and_stable_order(freeze):
    a = observation()
    b, c = observation(a), observation(a)
    _change_endpoint(c, "dst_endpoint")
    c["event_time"] += timedelta(seconds=1)
    first, current = freeze(a), freeze(a, b, c, b)
    assert compare_activity(None, first)["kind"] == "material"
    assert current == freeze(c, a, b)
    assert compare_activity(first, freeze(a, a))["kind"] == "unchanged"
    assert compare_activity(first, current)["kind"] == "accumulated"
    (group,) = current["groups"].values()
    stats = group["statistics"]
    assert stats == current["statistics"]
    assert stats["alert_count"] == 3 and stats["distinct_object_count"] == 2
    assert stats["independent_action_count"] is None
    assert stats["first_event_time"] < stats["last_event_time"]
    fields = first["members"][str(a["alert_id"])]["fields"]
    assert fields[POLICY.group_paths[0]] == {"value": 0, "role": "source_label"}
    assert fields[POLICY.scope_paths[0]]["role"] == "observation"
    assert fields[POLICY.result_path]["value"] is False
    crossing = compare_activity(first, freeze(a, b, c, observation(a)))
    assert crossing["kind"] == "material" and "count_threshold" in crossing["reasons"]


def test_result_distribution_keeps_both_sides_and_distinguishes_false_from_zero(freeze):
    a = observation()
    b = observation(a)
    b["ocsf_json"]["status_id"] = 0
    later = freeze(a, b)
    (group,) = later["groups"].values()
    assert group["divergent_results"]
    assert {tuple(r["member_ids"]) for r in group["results"].values()} == {
        (str(a["alert_id"]),),
        (str(b["alert_id"]),),
    }
    assert "new_result" in compare_activity(freeze(a), later)["reasons"]


def test_missing_material_time_scope_or_result_cannot_supply_comparability(freeze):
    a = observation()
    for change in (
        {"event_time": None, "event_time_source": "unknown"},
        {"material_state": "truncated"},
        {"material_id": None},
        {"detection": {}},
        {"ocsf_json": {**a["ocsf_json"], "src_endpoint": {}}},
        {"ocsf_json": {**a["ocsf_json"], "status_id": []}},
    ):
        b = {**observation(a), **change}
        current = freeze(a, b)
        assert current["unclassified_ids"] == [str(b["alert_id"])]
        assert current["statistics"]["unknown_count"] == 1
        assert "incomparable" in compare_activity(freeze(a), current)["reasons"]
        assert compare_activity(current, freeze(b, a))["kind"] == "unchanged"


def test_frozen_pointer_handles_escaped_keys_and_canonical_array_index(freeze):
    a = observation()
    path = "/detection/~0~1/0"
    a["detection"]["~/"] = [False]
    current = freeze(a, policy=replace(POLICY, result_path=path))
    assert current["members"][str(a["alert_id"])]["fields"][path]["value"] is False
    assert freeze(a, policy=replace(POLICY, result_path=path + "0"))["unclassified_ids"]


def test_fusion_time_uses_only_the_supported_revision_leaf(freeze):
    a = observation()
    aid = str(a["alert_id"])
    when = a["event_time"] + timedelta(seconds=POLICY.window_seconds)
    expected = when.isoformat(timespec="microseconds")
    for leaf in (
        when.isoformat().replace("+00:00", "Z"),
        when.replace(tzinfo=None).isoformat(),
        when.astimezone(timezone(timedelta(hours=1))).isoformat(),
        int(when.timestamp()),
        when.timestamp() * 1000,
    ):
        current = freeze(
            dict(a, source_version=FUSION_MATERIAL, material_event_time=leaf)
        )
        assert current["members"][aid]["event_time"] == expected
        assert current["members"][aid]["event_time_source"] == "source"
    for version, leaf in (
        (FUSION_MATERIAL, None),
        (FUSION_MATERIAL, False),
        (FUSION_MATERIAL, {}),
        (FUSION_MATERIAL, str(uuid4())),
        (FUSION_MATERIAL + ".next", when.isoformat()),
    ):
        current = freeze(dict(a, source_version=version, material_event_time=leaf))
        member = current["members"][aid]
        assert "unknown_time" in member["gaps"] and member["window"] is None
        assert member["event_time"] is None and member["event_time_source"] == "unknown"
    assert freeze(a) == freeze(
        dict(a, source_version=POLICY.version, material_event_time=expected)
    )


def test_new_scope_source_or_window_does_not_borrow_coverage(freeze):
    a = observation()
    b = observation(a)
    _change_endpoint(b, "src_endpoint")
    for new in (
        b,
        dict(observation(a), source_namespace=observation()["source_namespace"]),
        dict(
            observation(a),
            event_time=a["event_time"] + timedelta(seconds=POLICY.window_seconds),
        ),
    ):
        current = freeze(a, new)
        assert len(current["groups"]) == 2
        assert "new_group_or_scope" in compare_activity(freeze(a), current)["reasons"]
    with pytest.raises(StoreError, match="activity_subject_mismatch"):
        compare_activity(freeze(a), freeze(a, kind="case"))
    assert (
        "policy_changed"
        in compare_activity(
            freeze(a), freeze(a, policy=replace(POLICY, max_wait_seconds=1))
        )["reasons"]
    )


def test_correction_replaces_contribution_only_in_current_version(freeze):
    a = observation()
    old = freeze(a)
    revision = dict(a, material_id=uuid4(), revision=2)
    revised = freeze(revision)
    delta = compare_activity(old, revised)
    assert delta["kind"] == "material" and delta["changed"] == [str(a["alert_id"])]
    assert not delta["added"] and not delta["removed"]
    assert revised["statistics"]["alert_count"] == 1
    assert old["members"][str(a["alert_id"])]["revision"] == 1
    assert compare_activity(revised, freeze())["removed"] == delta["changed"]
    with pytest.raises(StoreError, match="activity_ambiguous_member"):
        freeze(a, revision)


@pytest.mark.parametrize(
    ("name", "role"), [("triage", "prior_analysis"), ("feedback", "human_statement")]
)
def test_only_actual_judgment_changes_reach_incident_not_case(freeze, name, role):
    a = observation()
    assessed = {
        **a,
        name: {"rationale": str(uuid4())},
        name + "_id": uuid4(),
        name + "_material_id": a["material_id"],
    }
    current = freeze(assessed)
    assert current["members"][str(a["alert_id"])][name]["role"] == role
    assert name + "_changed" in compare_activity(freeze(a), current)["reasons"]
    assert freeze(a, kind="case") == freeze(assessed, kind="case")
    reissued = freeze({**assessed, name + "_id": uuid4()})
    assert current["fingerprint"] == reissued["fingerprint"]
    assert compare_activity(current, reissued)["kind"] == "unchanged"
    added = observation(assessed)
    added[name + "_material_id"] = added["material_id"]
    delta = compare_activity(current, freeze(assessed, added))
    assert delta["kind"] == ("material" if name == "feedback" else "accumulated")
