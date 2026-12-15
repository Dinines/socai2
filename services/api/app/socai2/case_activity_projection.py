"""Share equal Case fields without merging owners, roles or citation identifiers."""

from collections import defaultdict
from datetime import datetime

from .baseline_store import digest, encoded
from .investigation_activity import ActivityPolicy, build_activity_snapshot


def _member(aid, item, material, context):
    # Use the original C1 selection and the matching frozen material read by
    # BaselineStore. Never re-read today's alert or an incident's top members.
    alert, original = item["alert"], item.get("material") or {}
    raw = material.get("raw_json")
    at = alert.get("event_time")
    if isinstance(at, str):
        try:
            at = datetime.fromisoformat(at)
        except ValueError:
            at = None
    available = (
        original.get("has_raw") is True
        and original.get("material_state") == "complete"
        and original.get("id") == alert.get("latest_material_id")
        and alert.get("id") == material.get("alert_id") == aid
        and context["citation_roles"].get(f"$.alerts.{aid}.material") == "source_label"
        and all(
            original.get(k) == material.get(k)
            for k in ("id", "revision", "sha256", "source_version", "material_state")
        )
    )
    return {
        "alert_id": aid,
        "material_id": original.get("id"),
        "revision": original.get("revision"),
        "material_state": original.get("material_state")
        if available
        else "unavailable",
        "sha256": original.get("sha256"),
        "source_version": original.get("source_version"),
        "source_namespace": alert.get("source_namespace"),
        "event_time": at if isinstance(at, datetime) else None,
        "event_time_source": alert.get("event_time_source"),
        "material_event_time": raw.get("event_time") if isinstance(raw, dict) else None,
        "ocsf_json": material.get("ocsf_json"),
        "detection": material.get("detection"),
    }


def index_for_case(sample):
    """The index is an internal locator for C3 and C6, never model evidence."""
    context = sample["context"]
    policy = (context.get("update_context") or {}).get("activity_policy")
    if policy is None:
        return None
    policy = ActivityPolicy(**policy)
    snapshot = build_activity_snapshot(
        context["case"]["tenant_id"],
        "case",
        context["case_id"],
        policy,
        (
            _member(aid, item, sample["materials"].get(aid) or {}, context)
            for aid, item in context["alerts"].items()
        ),
        scope_revision=context["case"]["scope_revision"],
    )
    members = {}
    for aid, member in snapshot["members"].items():
        result = member["fields"].get(policy.result_path)
        members[aid] = {
            **{
                k: member[k]
                for k in ("material_id", "revision", "event_time", "object_key", "gaps")
            },
            "partition": digest(
                [
                    member["group_key"],
                    context["alerts"][aid]["material"].get("source_version"),
                    result,
                ]
            )
            if member["group_key"]
            else None,
        }
    return {
        "members": members,
        "statistics": snapshot["statistics"],
        "fingerprint": snapshot["fingerprint"],
        "unclassified_ids": snapshot["unclassified_ids"],
    }


def _cell(part, line, rows, index, protected):
    if part["kind"] != "source" or part.keys() - {"kind", "heading", "ids", "length"}:
        return None
    sources = [rows[sid] for sid in part["ids"]]
    first = sources[0]
    if len(first["alert_ids"]) != 1:
        return None
    aid = first["alert_ids"][0]
    member = index["members"].get(aid)
    if not member or not member["partition"]:
        return None
    role = first["ref"]["role"]
    if role not in {"observation", "source_label"}:
        return None
    fields = []
    for row in sources:
        ref = row["ref"]
        if (
            row["alert_ids"] != [aid]
            or ref["role"] != role
            or ref["type"] != "alert_material"
            or ref["id"] != member["material_id"]
            or not ref.get("source_path")
            or row.get("original_scope")
            or ref.get("row_keys")
            or encoded(ref) in protected
        ):
            return None
        fields.append((ref["source_path"], digest(row["value"])))
    # Only strip an exact program-generated citation prefix. Identical visible
    # text alone is insufficient, e.g. a typed literal and its display label.
    for separator in (",", " / "):
        prefix = "[" + separator.join(part["ids"]) + "] "
        if line.startswith(prefix):
            return (
                (member["partition"], role, tuple(fields), line[len(prefix) :]),
                aid,
                prefix,
            )
    return None


def protected_fields(records):
    """Preserve source distinctions that C6 may no longer have in its projection."""
    rows = {r["id"]: r for r in records}
    for row in records:
        if (
            row["ref"]["type"] == "alert_material"
            and "original_value" in row
            and digest(row["original_value"]) != digest(row["value"])
        ):
            yield row["ref"]
        visible = row.get("prior_reference_resolution", {}).get("visible")
        if isinstance(visible, dict):
            for sid in visible.get("counterevidence", []):
                if sid in rows:
                    yield rows[sid]["ref"]


def share_fields(index, parts, lines, records, aliases, *, protected=()):
    """Project after each stage's selection. Keep the source ledger unchanged."""
    if not index:
        return parts, lines, []
    rows = {r["id"]: r for r in records}
    excluded = {encoded(ref) for ref in protected}
    fields = defaultdict(list)
    for i, (part, line) in enumerate(zip(parts, lines, strict=True)):
        candidate = _cell(part, line, rows, index, excluded)
        if candidate:
            key, aid, prefix = candidate
            fields[key].append((i, aid, prefix))

    # Only members with the same field and value share a line. Keep the
    # member-to-ID pairing on each line, including C3 completion subsets.
    sections = defaultdict(list)
    for (partition, role, _, text), entries in fields.items():
        owners = tuple(aid for _, aid, _ in entries)
        if len(set(owners)) < 2 or len(set(owners)) != len(owners):
            continue
        refs = " ".join(aliases[aid] + prefix.rstrip() for _, aid, prefix in entries)
        sections[partition, role, owners].append(
            ([i for i, _, _ in entries], refs + " " + text)
        )
    if not sections:
        return parts, lines, []

    result, output, groups = [], [], []
    shared = {
        i
        for entries in sections.values()
        for positions, _ in entries
        for i in positions
    }
    used = {
        p["heading"] for i, p in enumerate(parts) if i not in shared and "heading" in p
    }
    headings = {}
    for i, (part, line) in enumerate(zip(parts, lines, strict=True)):
        if i in shared:
            continue
        if part["kind"] == "heading":
            if i not in used:
                continue
            headings[i] = len(result)
        if "heading" in part:
            part = {**part, "heading": headings[part["heading"]]}
        result.append(part)
        output.append(line)
    for (_, role, owners), entries in sections.items():
        label = "原始观察" if role == "observation" else "来源标签"
        objects = {index["members"][a]["object_key"] for a in owners}
        heading = f"[{label}｜{len(owners)} 条告警、{len(objects)} 个对象共用下列字段，按成员分别引用，不证明同一行为]"
        h = len(result)
        result.append({"kind": "heading", "length": len(heading)})
        output.append(heading)
        for positions, text in entries:
            ids = [sid for pos in positions for sid in parts[pos]["ids"]]
            result.append(
                {"kind": "source", "length": len(text), "ids": ids, "heading": h}
            )
            output.append(text)
            groups.append(ids)
    before, after = "\n".join(lines), "\n".join(output)
    if len(after) >= len(before) or len(encoded(after)) >= len(encoded(before)):
        return parts, lines, []
    return result, output, groups
