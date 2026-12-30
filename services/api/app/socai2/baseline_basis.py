"""C1-only provenance. These locators are never additional Case evidence."""

from datetime import datetime, timezone

VERSION = "socai2.baseline-basis.v1"


def member_basis(row):
    """Keep first-record time, version time and the effective source distinct."""
    from .investigation_activity import fusion_material_time

    if not row:
        return None
    material = (row.get("source_version") or "").startswith("socai2.fusion-material.")
    if material:
        at = fusion_material_time(row)
        source = "source" if at else "unknown"
    else:
        source = row["event_time_source"]
        at = (datetime.fromisoformat(row["event_time"])
              if row["event_time"] and source in {"source", "derived_source"} else None)
    return {
        "source": row,
        "effective_time": at.astimezone(timezone.utc).isoformat() if at else None,
        "time_source": source,
        "time_path": "/raw_json/event_time" if material else "/event_time",
    }


def incident_basis(item, candidate, bindings):
    """Use the actual unit intersection, but protect ALL inputs of a used I."""
    paths = {path: binding.alert_ids for path, binding in bindings.items() if binding.alert_ids}
    if not paths and not item["diagnosis_usable"]:
        return None
    material = item["analysis_material"]
    selected = candidate.get("selected_basis") or {}
    return {
        "generation": item.get("_generation"),
        "links": candidate.get("link_generations"),
        "source_run_id": material["source_run_id"],
        "paths": paths,
        "selected": {aid: member_basis(row) for aid, row in selected.items()},
        "input_digest": candidate["attempt"]["input_digest"],
        "run_state": candidate["run"]["state"],
        "batch": candidate.get("batch"),
    }
