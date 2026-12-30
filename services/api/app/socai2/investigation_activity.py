"""Versioned observations for one Incident or Case, independent of model selection."""

import re
from dataclasses import asdict, dataclass
from datetime import datetime, timezone

from .baseline_store import StoreError, digest
from .case_data import material_role
from .investigation_revision import checked_leaf

SCHEMA = "socai2.investigation-activity.v1"
FUSION_MATERIAL = "socai2.fusion-material.v1"


def _check_path(path):
    if (
        not isinstance(path, str)
        or not path.startswith(("/ocsf_json/", "/detection/"))
        or any(not part.strip() for part in path.split("/")[1:])
        or re.search(r"~(?![01])", path)
    ):
        raise ValueError("invalid activity material pointer")


@dataclass(frozen=True, kw_only=True)
class ActivityPolicy:
    version: str
    window_seconds: int
    group_paths: tuple[str, ...]
    scope_paths: tuple[str, ...]
    object_paths: tuple[str, ...]
    result_path: str
    count_threshold: int
    max_wait_seconds: int

    def __post_init__(self):
        if self.version != "v1" or any(
            type(v) is not int or v < 1
            for v in (self.window_seconds, self.count_threshold, self.max_wait_seconds)
        ):
            raise ValueError("invalid activity policy")
        for name in ("group_paths", "scope_paths", "object_paths"):
            paths = getattr(self, name)
            if not isinstance(paths, (list, tuple)) or not paths:
                raise ValueError("invalid activity material paths")
            for path in paths:
                _check_path(path)
            if len(set(paths)) != len(paths):
                raise ValueError("duplicate activity material pointer")
            object.__setattr__(self, name, tuple(paths))
        _check_path(self.result_path)

    def frozen(self):
        return {
            k: list(v) if isinstance(v, tuple) else v for k, v in asdict(self).items()
        }


def material_fields(row, policy):
    """Keep exact typed leaves. A detection label cannot become an observation."""
    fields, missing = {}, []
    paths = (
        *policy.group_paths,
        *policy.scope_paths,
        *policy.object_paths,
        policy.result_path,
    )
    for path in dict.fromkeys(paths):
        try:
            value = checked_leaf(row, path)
        except StoreError:
            missing.append(path)
            continue
        parts = [
            part.replace("~1", "/").replace("~0", "~") for part in path.split("/")[1:]
        ]
        fields[path] = {"value": value, "role": material_role(parts, value)}
    return fields, missing


def fusion_material_time(row):
    """Mirror Fusion received_fields.parse_received_time on the versioned RawAlert leaf.

    The API process has no Fusion app package. socai2_projection.project saves
    this normalized leaf even when the source supplied time outside OCSF.
    """
    if row["source_version"] != FUSION_MATERIAL or row["material_state"] != "complete":
        return None
    value = row.get("material_event_time")
    try:
        if isinstance(value, datetime):
            at = value
        elif type(value) in (int, float):
            at = datetime.fromtimestamp(
                value / 1000 if value > 1e11 else value, timezone.utc
            )
        elif isinstance(value, str) and value:
            at = datetime.fromisoformat(value.replace("Z", "+00:00"))
        else:
            return None
        if at.tzinfo is None:
            at = at.replace(tzinfo=timezone.utc)
        return at.astimezone(timezone.utc)
    except (ValueError, OverflowError, OSError):
        return None


def _member(row, policy, incident):
    fields, missing = material_fields(row, policy)
    gaps = []
    if missing:
        gaps.append("missing_fields")
    if (
        not row["material_id"]
        or not row["revision"]
        or row["material_state"] != "complete"
    ):
        gaps.append("incomplete_material")
    if not row["source_namespace"]:
        gaps.append("missing_source")
    # Fusion keeps the first alert clock on redelivery. A revision can move,
    # supply or withdraw time, so a missing versioned value has no fallback.
    fusion = (row.get("source_version") or "").startswith("socai2.fusion-material.")
    if fusion:
        at = fusion_material_time(row)
        time_source = "source" if at is not None else "unknown"
    else:
        at, time_source = row["event_time"], row["event_time_source"]
    window = None
    if (
        time_source not in ("source", "derived_source")
        or at is None
        or at.utcoffset() is None
    ):
        gaps.append("unknown_time")
        at = None
    else:
        at = at.astimezone(timezone.utc)
        elapsed = at - datetime(1970, 1, 1, tzinfo=timezone.utc)
        # Stable UTC half-open windows, independent of arrival order and scan time.
        window = (elapsed.days * 86400 + elapsed.seconds) // policy.window_seconds
    member = {
        "alert_id": str(row["alert_id"]),
        "material_id": str(row["material_id"]) if row["material_id"] else None,
        "revision": row["revision"],
        "material_state": row["material_state"],
        "sha256": row["sha256"],
        "source_namespace": row["source_namespace"],
        "event_time": at.isoformat(timespec="microseconds") if at else None,
        "event_time_source": time_source,
        "window": window,
        "fields": fields,
        "missing_paths": missing,
        "gaps": gaps,
        "group_key": None,
        "object_key": None,
    }
    if fusion:
        member["source_version"] = row["source_version"]
        member["event_time_path"] = (
            "/raw_json/event_time" if row["source_version"] == FUSION_MATERIAL else None
        )
    if not gaps:
        # Object values can vary *inside* the declared scope. Roles must still match.
        member["group_key"] = digest(
            [
                row["source_namespace"],
                window,
                time_source,
                [fields[p] for p in policy.group_paths],
                [fields[p] for p in policy.scope_paths],
                [fields[p]["role"] for p in policy.object_paths],
            ]
        )
        member["object_key"] = digest(
            [row["source_namespace"], [fields[p] for p in policy.object_paths]]
        )
    if incident:
        if row.get("opposite_peers"):
            member["opposite_peers"] = list(row["opposite_peers"])
        for name, role in (
            ("triage", "prior_analysis"),
            ("feedback", "human_statement"),
        ):
            member[name] = None
            if row[name] is not None:
                member[name] = {
                    "role": role,
                    "assessment_id": str(row[name + "_id"]),
                    "input_material_id": str(row[name + "_material_id"])
                    if row[name + "_material_id"]
                    else None,
                    "digest": digest(row[name]),
                }
    return member


def _statistics(members):
    times = [m["event_time"] for m in members if m["event_time"]]
    return {
        "alert_count": len(members),
        "distinct_object_count": len(
            {m["object_key"] for m in members if m["object_key"]}
        ),
        "unknown_count": sum(bool(m["gaps"]) for m in members),
        "first_event_time": min(times, default=None),
        "last_event_time": max(times, default=None),
        "independent_action_count": None,
    }


def _groups(members, policy):
    groups = {}
    for aid, member in members.items():
        key = member["group_key"]
        if key is None:
            continue
        group = groups.setdefault(
            key,
            {
                "window": member["window"],
                "member_ids": [],
                "results": {},
            },
        )
        group["member_ids"].append(aid)
        result = member["fields"][policy.result_path]
        variant = group["results"].setdefault(
            digest(result),
            {
                **result,
                "member_ids": [],
                "count": 0,
            },
        )
        variant["member_ids"].append(aid)
        variant["count"] += 1
    for group in groups.values():
        group["statistics"] = _statistics([members[aid] for aid in group["member_ids"]])
        # Keep both sides. A minority outcome is never discarded or assigned a verdict.
        group["divergent_results"] = len(group["results"]) > 1
    return groups


def _semantic(member):
    # New assessment IDs alone are bookkeeping. The exact IDs stay on the snapshot.
    return {
        name: (value and value["digest"]) if name in ("triage", "feedback") else value
        for name, value in member.items()
    }


def activity_fingerprint(snapshot):
    return digest(
        {
            **{
                k: snapshot[k]
                for k in (
                    "schema_version",
                    "tenant_id",
                    "subject_type",
                    "subject_id",
                    "policy",
                    "groups",
                    "statistics",
                    "unclassified_ids",
                )
            },
            "members": {aid: _semantic(m) for aid, m in snapshot["members"].items()},
        }
    )


def build_activity_snapshot(
    tenant_id, subject_type, subject_id, policy, rows, *, scope_revision=None
):
    """Freeze receipt only. Processing and checked coverage belong to actual Run results."""
    if subject_type not in ("incident", "case") or not isinstance(
        policy, ActivityPolicy
    ):
        raise ValueError("invalid activity subject or policy")
    members = {}
    for row in rows:
        if row["alert_id"] is None:
            continue
        member = _member(row, policy, subject_type == "incident")
        aid = member["alert_id"]
        if aid in members and digest(members[aid]) != digest(member):
            raise StoreError("activity_ambiguous_member")
        members[aid] = member
    members = dict(sorted(members.items()))
    snapshot = {
        "schema_version": SCHEMA,
        "tenant_id": str(tenant_id),
        "subject_type": subject_type,
        "subject_id": str(subject_id),
        "scope_revision": scope_revision,
        "policy": policy.frozen(),
        "members": members,
        "groups": _groups(members, policy),
        "statistics": _statistics(members.values()),
        "unclassified_ids": [aid for aid, m in members.items() if m["gaps"]],
    }
    snapshot["fingerprint"] = activity_fingerprint(snapshot)
    return snapshot


def compare_activity(previous: dict | None, current: dict, *, selected=None, newly_selected=()) -> dict:
    """Compare against the caller's *processed* baseline, never another subject's coverage."""
    if previous is not None and any(
        previous[key] != current[key]
        for key in ("tenant_id", "subject_type", "subject_id")
    ):
        raise StoreError("activity_subject_mismatch")
    old = previous["members"] if previous is not None else {}
    new = current["members"]
    added = sorted(new.keys() - old.keys())
    removed = sorted(old.keys() - new.keys())
    changed = sorted(
        aid
        for aid in old.keys() & new.keys()
        if digest(_semantic(old[aid])) != digest(_semantic(new[aid]))
    )
    reasons = set()
    if previous is None:
        reasons.add("initial")
    elif (
        previous["policy"] != current["policy"]
        or previous["schema_version"] != current["schema_version"]
    ):
        reasons.add("policy_changed")
    else:
        if removed:
            reasons.add("members_removed")
        for aid in changed:
            before, after = _semantic(old[aid]), _semantic(new[aid])
            for key in ("triage", "feedback"):
                earlier, latest = before.pop(key, None), after.pop(key, None)
                # Shared slots use the verified business projection. For an
                # existing member promoted from outside the frozen selection,
                # require both a changed judgment and a usable selected signal.
                if earlier != latest and (selected is None or (
                        aid in newly_selected and latest is not None and selected[aid].get(key))):
                    reasons.add(key + "_changed")
            if digest(before) != digest(after):
                reasons.add("material_changed")
        path = current["policy"]["result_path"]
        threshold = current["policy"]["count_threshold"]
        known_triage = {}
        for aid in added:
            m = new[aid]
            if m.get("opposite_peers"):
                # A validated same-session reversal can repeat a result that
                # already occurred elsewhere in this activity group.
                reasons.add("session_outcome_changed")
            key = m["group_key"]
            if key is None:
                reasons.add("incomparable")
                continue
            group = previous["groups"].get(key)
            if not group:
                reasons.add("new_group_or_scope")
                continue
            outcome = digest(m["fields"][path])
            result = group["results"].get(outcome)
            if result is None:
                reasons.add("new_result")
            elif m.get("triage") and (selected is None or selected.get(aid, {}).get("triage")):
                if (key, outcome) not in known_triage:
                    known_triage[key, outcome] = {
                        old[i]["triage"]["digest"]
                        for i in result["member_ids"]
                        if old[i]["triage"]
                    }
                if m["triage"]["digest"] not in known_triage[key, outcome]:
                    reasons.add("triage_changed")
            if m.get("feedback") and (selected is None or selected.get(aid, {}).get("feedback")):
                reasons.add("feedback_changed")
            if (
                len(group["member_ids"])
                < threshold
                <= len(current["groups"][key]["member_ids"])
            ):
                reasons.add("count_threshold")
    kind = "material" if reasons else "accumulated" if added else "unchanged"
    return {
        "kind": kind,
        "reasons": sorted(reasons) or [kind],
        "added": added,
        "changed": changed,
        "removed": removed,
    }
