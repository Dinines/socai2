"""Only same-role, same-field, same-type content in a frozen activity may share display."""

from copy import deepcopy
from uuid import uuid4

from app.socai2.case_activity_projection import (
    index_for_case,
    protected_fields,
    share_fields,
)
from test_socai2_activity_snapshot import POLICY, observation


def snapshot():
    context = {
        "case_id": str(uuid4()),
        "case": {"scope_revision": 1, "tenant_id": str(uuid4())},
        "alerts": {},
        "update_context": {"activity_policy": POLICY.frozen()},
        "citation_roles": {},
    }
    materials = {}
    source = observation()
    for _ in range(8):
        aid, mid = str(uuid4()), str(uuid4())
        header = {
            "id": mid,
            "revision": 1,
            "material_state": "complete",
            "has_raw": True,
        }
        materials[aid] = {
            **header,
            "alert_id": aid,
            "ocsf_json": deepcopy(source["ocsf_json"]),
            "detection": deepcopy(source["detection"]),
        }
        context["alerts"][aid] = {
            "alert": {
                "id": aid,
                "latest_material_id": mid,
                "source_namespace": "lyc",
                "event_time": source["event_time"].isoformat(),
                "event_time_source": source["event_time_source"],
            },
            "material": header,
        }
        context["citation_roles"][f"$.alerts.{aid}.material"] = "source_label"
    return {"context": context, "materials": materials}


def test_material_revision_is_bound_to_the_frozen_index_and_results_keep_types():
    sample = snapshot()
    materials = sample["materials"]
    a, b, c, d, e, f, g, h = materials
    before = index_for_case(sample)
    assert len({m["partition"] for m in before["members"].values()}) == 1
    for aid, value in ((a, 0), (b, False), (c, "0")):
        materials[aid]["ocsf_json"]["status_id"] = value
    materials[d]["revision"] += 1
    sample["context"]["alerts"][e]["alert"]["source_namespace"] = "lyc2"
    del materials[f]["ocsf_json"]["status_id"]
    sample["context"]["alerts"][g]["alert"]["event_time_source"] = "unknown"
    old = sample["context"]["alerts"][h]["material"]
    old.update(id=str(uuid4()), revision=2)
    sample["context"]["alerts"][h]["alert"]["latest_material_id"] = old["id"]
    materials[h].update(old)
    after = index_for_case(sample)
    assert set(after["unclassified_ids"]) == {d, f, g}
    assert len({after["members"][i]["partition"] for i in (a, b, c, e)}) == 4
    assert (
        before["members"][h]["revision"] == 1 and after["members"][h]["revision"] == 2
    )
    assert before["members"][h]["material_id"] != after["members"][h]["material_id"]
    assert before["fingerprint"] != after["fingerprint"]
    assert (
        before["statistics"]["alert_count"]
        == after["statistics"]["alert_count"]
        == len(materials)
    )


def test_counter_and_ambiguous_same_display_do_not_merge_or_migrate_owners():
    sample = snapshot()
    index = index_for_case(sample)
    aliases = {aid: f"A{i}" for i, aid in enumerate(sample["materials"])}
    parts, lines, rows = [], [], []
    for i, (aid, material) in enumerate(sample["materials"].items()):
        sid = f"S{i}"
        ref = {
            "type": "alert_material",
            "id": material["id"],
            "role": "observation",
            "source_path": "$.ocsf_json.dst_endpoint.port",
        }
        rows.append({"id": sid, "alert_ids": [aid], "ref": ref, "value": 0})
        h = len(parts)
        parts.extend(
            [{"kind": "heading"}, {"kind": "source", "heading": h, "ids": [sid]}]
        )
        lines.extend([f"[{aliases[aid]}]", f"[{sid}] " + "字段含义" * 16])
    rows[1]["ref"]["role"] = "human_statement"
    rows[2]["ref"]["source_path"] = "$.ocsf_json.src_endpoint.port"
    rows[3]["value"] = False
    rows[4]["value"] = []
    rows[5]["original_value"] = "0"
    rows.append(
        {
            "id": "P",
            "ref": {"type": "artifact"},
            "prior_reference_resolution": {"visible": {"counterevidence": ["S0"]}},
        }
    )
    initial = deepcopy(rows)
    compressed, text, shared = share_fields(
        index, parts, lines, rows, aliases, protected=protected_fields(rows)
    )
    assert shared == [["S6", "S7"]] and rows == initial
    assert [sid for p in compressed for sid in p.get("ids", [])] == [
        f"S{i}" for i in range(8)
    ]
    assert "A6[S6] A7[S7]" in text[-1]
    assert all(line in text for line in lines[:12])
    assert share_fields(None, parts, lines, rows, aliases) == (parts, lines, [])
