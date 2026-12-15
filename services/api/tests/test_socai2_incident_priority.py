"""Event capacity applies to diagnosis, not to stored activity or membership."""
from copy import deepcopy
from datetime import timedelta
from uuid import uuid4

from app.socai2.incident_priority import select_priority
from app.socai2.investigation_activity import build_activity_snapshot
from test_socai2_activity_snapshot import POLICY, observation


def records(count):
    first = observation()
    return [
        dict(observation(first), severity="high", membership_source="fusion",
             linked_at=first["event_time"] + timedelta(seconds=n))
        for n in range(count)
    ]


def choose(rows, limit, **extra):
    snapshot = build_activity_snapshot(uuid4(), "incident", uuid4(), POLICY, rows)
    return select_priority(snapshot, {str(row["alert_id"]): row for row in rows}, limit, **extra)


def ids(rows):
    return [str(row["alert_id"]) for row in rows]


def test_early_corrected_low_exception_beats_recent_duplicates_and_preserves_all_pointers():
    rows = records(120)
    before = build_activity_snapshot(uuid4(), "incident", uuid4(), POLICY, rows)
    rows[0].update(severity="low", material_id=uuid4(), revision=2)
    rows[0]["ocsf_json"]["status_id"] = 0  # Boolean false and integer zero differ.
    assert choose(rows, 120) is None
    result = choose(rows, 100, previous=before)
    assert result["selected_alert_ids"] == ids([rows[0], *rows[-1:-100:-1]])
    assert set(result["directory"]) == set(ids(rows))
    early = result["directory"][ids(rows)[0]]
    assert early["revision"] == 2 and early["material_id"] == str(rows[0]["material_id"])
    assert {"unique_outcome", "material_changed", "new_outcome"} <= set(early["reasons"])
    assert sum(item["status"] == "outside_limit" for item in result["directory"].values()) == 20
    for row in rows:
        assert result["directory"][str(row["alert_id"])]["material_id"] == str(row["material_id"])
    assert "ocsf_json" not in str(result)


def test_rare_outcome_protects_one_representative_and_keeps_other_outcome():
    rows = records(12)
    for row in rows[:4]:
        row["ocsf_json"]["status_id"] = True
        row["severity"] = "low"
    plan = choose(rows, 3)
    assert set(plan["selected_alert_ids"]) == set(ids([rows[-1], rows[-2], rows[3]]))
    assert choose(rows[::-1], 3)["selected_alert_ids"] == plan["selected_alert_ids"]


def test_connected_peer_outranks_independent_strong_pair_and_missing_end_remains_explicit():
    rows = records(6)
    rows[0]["ocsf_json"]["status_id"] = True
    for pair in (rows[:2], rows[-2:]):
        machine, instance = uuid4().hex, uuid4().hex
        for row in pair:
            row["ocsf_json"].update(device={"uid": machine}, process={"uid": instance})
    for row in rows[:2]:
        row["severity"] = "low"
    assert choose(rows, 2)["selected_alert_ids"] == ids(rows[:2])
    single = choose(rows, 1)
    aid, peer = ids(rows[:2])
    assert single["selected_alert_ids"] == [aid]
    assert single["directory"][peer]["status"] == "outside_limit"
    assert next(link for link in single["relations"] if aid in (link["left"], link["right"]))["outside_limit"] == [peer]


def test_feedback_and_previous_counterevidence_outweigh_recent_high_repeats():
    rows = records(6)
    for row in rows[:3]:
        row["severity"] = "low"
    rows[2].update(feedback={"verdict": "needs_review"}, feedback_id=uuid4(),
                   feedback_material_id=rows[2]["material_id"])
    findings = [{"state": "unresolved", "scope": {"alert_ids": ids(rows[:2])},
                 "counterevidence": [{"type": "alert_material", "id": str(rows[0]["material_id"])}]}]
    plan = choose(rows, 3, findings=findings)
    assert set(plan["selected_alert_ids"]) == set(ids(rows[:3]))
    assert "previous_counterevidence" in plan["directory"][ids(rows)[0]]["reasons"]
    assert "human_feedback" in plan["directory"][ids(rows)[2]]["reasons"]


def test_group_change_then_risk_and_stable_key():
    rows = records(5)
    before = build_activity_snapshot(uuid4(), "incident", uuid4(), POLICY, deepcopy(rows[1:]))
    rows[0]["ocsf_json"]["src_endpoint"]["ip"] = rows[0]["ocsf_json"]["dst_endpoint"]["ip"]
    rows[0]["severity"] = "low"
    rows[1]["severity"] = "critical"
    rows[3]["linked_at"] = rows[4]["linked_at"]
    assert choose(rows, 3, previous=before)["selected_alert_ids"] == [
        *ids(rows[:2]), min(ids(rows[3:]))]
