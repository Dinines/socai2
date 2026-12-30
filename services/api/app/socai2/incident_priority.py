"""Select a bounded incident directory without losing the unreviewed index."""
from collections import defaultdict
from itertools import pairwise
from uuid import UUID

from sqlalchemy import select, text

from .alert_basic_contract import raw_field_role
from .baseline_store import StoreError, digest, encoded
from .incident_batch_contract import _relations
from .incident_model_boundary import fields
from .program_facts import RANK

# Ordered business rules, not a score or a second capacity limit. Preserve a
# representative of each outcome before spending slots on ordinary repeats.
REASONS = (
    "session_outcome_changed", "opposite_peer", "unique_outcome", "previous_counterevidence", "material_changed",
    "human_feedback", "manual_member", "new_outcome", "new_scope",
    "different_outcome", "prior_relation", "strong_relation", "changed_high",
    "activity_group", "incomparable",
)


def _relation_hints(rows):
    """Use the same typed, device-scoped candidate rule as batch synthesis.

    Neither observations nor derived keys are stored twice. Weak matches such
    as a common address or process name never win a slot by themselves.
    """
    entries = {}
    for aid in sorted(rows):
        row = rows[aid]
        if row["material_state"] == "complete":
            entries[aid] = [
                {"field": path.removeprefix("$.ocsf_json."), "value": value,
                 "role": raw_field_role(path), "source_id": path}
                for path, value in fields(row["ocsf_json"], "$.ocsf_json")
            ]
    for relation in _relations(entries):
        if relation["strength"] == "strong":
            yield relation["left"], relation["right"], "strong_relation"


def _prior_hints(members, old, findings, reasons):
    """Use actual finding scopes, not all co-members of a previous Run."""
    owners = {m["material_id"]: aid for scope in (old, members)
              for aid, m in scope.items() if aid in members and m["material_id"]}
    for finding in findings:
        if finding["state"] == "withdrawn":
            continue
        scope = set(finding["scope"]["alert_ids"]) & members.keys()
        for ref in finding["counterevidence"]:
            if ref["type"] == "alert_material" and owners.get(ref["id"]) in scope:
                reasons[owners[ref["id"]]].add("previous_counterevidence")
        for left, right in pairwise(sorted(scope)):
            yield left, right, "prior_relation"


def _ordering_fingerprint(snapshot, rows):
    return digest([snapshot["fingerprint"], {
        aid: [row["linked_at"].isoformat(), row["membership_source"], row["severity"]]
        for aid, row in rows.items()
    }])


def select_priority(snapshot, rows, limit, *, previous=None, findings=()):
    """Build the private index. Only the selected IDs go back to the source SQL."""
    members = snapshot["members"]
    if snapshot["subject_type"] != "incident" or members.keys() != rows.keys() or limit < 1:
        raise StoreError("incident_priority_directory_invalid")
    if len(members) <= limit:
        return None
    old = previous["members"] if previous else {}
    order = sorted(sorted(members), key=lambda aid: rows[aid]["linked_at"], reverse=True)
    order.sort(key=lambda aid: RANK.get(rows[aid]["severity"], -1), reverse=True)
    rank = {aid: index for index, aid in enumerate(order)}
    reasons = {aid: set() for aid in order}
    for aid, member in members.items():
        earlier = old.get(aid)
        if (earlier and earlier["material_id"] != member["material_id"]) or (
            not earlier and (member["revision"] or 0) > 1
        ):
            reasons[aid].add("material_changed")
        if not earlier and member.get("opposite_peers"):
            reasons[aid].add("session_outcome_changed")
            for peer in member["opposite_peers"]:
                if peer in reasons:
                    reasons[peer].add("opposite_peer")
        if member["feedback"]:
            reasons[aid].add("human_feedback")
        if rows[aid]["membership_source"] == "manual":
            reasons[aid].add("manual_member")
        if (previous and rows[aid]["severity"] in ("high", "critical")
                and (not earlier or member["triage"] and
                     (earlier["triage"] or {}).get("digest") != member["triage"]["digest"])):
            reasons[aid].add("changed_high")
        if member["gaps"]:
            reasons[aid].add("incomparable")

    links = list(_prior_hints(members, old, findings, reasons))
    links.extend(_relation_hints(rows))
    neighbours = defaultdict(set)
    for left, right, why in links:
        reasons[left].add(why)
        reasons[right].add(why)
        neighbours[left].add(right)
        neighbours[right].add(left)

    def priority(aid):
        return next((i for i, reason in enumerate(REASONS) if reason in reasons[aid]), len(REASONS))

    for group in snapshot["groups"].values():
        if group["divergent_results"]:
            for variant in group["results"].values():
                if variant["count"] == 1:
                    reasons[variant["member_ids"][0]].add("unique_outcome")
    anchors = {aid: priority(aid) for aid in order}
    def nearest(aid):
        return min((anchors[p] for p in neighbours[aid]), default=len(REASONS))

    for key, group in snapshot["groups"].items():
        before = previous["groups"].get(key) if previous else None
        for result, variant in group["results"].items():
            # One already protected member can also represent the variant.
            representative = min(variant["member_ids"],
                                 key=lambda aid: (min(anchors[aid], nearest(aid)), rank[aid]))
            selected = reasons[representative]
            if group["divergent_results"] and variant["count"] > 1:
                selected.add("different_outcome")
            if previous and not before:
                selected.add("new_scope")
            elif before and result not in before["results"]:
                selected.add("new_outcome")
            if not selected:
                selected.add("activity_group")

    # A companion of the protected observation precedes unrelated pairs.
    # Promote one hop only. No peer may displace a unique observation.
    priorities = {aid: priority(aid) for aid in order}
    def importance(aid):
        peer = min((priorities[p] for p in neighbours[aid]), default=len(REASONS))
        return min(priorities[aid], max(peer, REASONS.index("prior_relation"))), peer

    candidates = sorted(order, key=importance)
    chosen = candidates[:limit]
    included = set(chosen)
    directory = {}
    for aid in candidates:
        member = members[aid]
        directory[aid] = {
            "material_id": member["material_id"], "revision": member["revision"],
            "reasons": [name for name in REASONS if name in reasons[aid]] or ["severity_recency"],
            "status": "selected" if aid in included else "outside_limit",
        }
    return {
        "version": "socai2.incident-priority.v1", "activity_fingerprint": snapshot["fingerprint"],
        "ordering_fingerprint": _ordering_fingerprint(snapshot, rows),
        "selected_alert_ids": chosen, "directory": directory,
        "relations": [{"left": left, "right": right, "reason": why,
                       "outside_limit": [aid for aid in (left, right) if aid not in included]}
                      for left, right, why in links],
    }


async def priority_plan(store, snapshot, state, rows, limit):
    from .incident_inputs import checked_view_sql
    from .investigation_activity_trigger_store import (
        read_progress,
        read_trigger_activity,
    )

    if len(snapshot["members"]) <= limit:
        return None
    basis = await read_progress(store, state)
    previous = await read_trigger_activity(store, basis) if basis else None
    prior = await store.one(text(f"""
        SELECT d.id, d.source_run_id, d.diagnosis->'findings' AS findings,
               CASE WHEN {checked_view_sql("f.content_json", "d.incident_id")} IS NOT NULL
                    THEN f.content_json->'selection_priority' END AS plan
        FROM socai2.incidents i JOIN socai2.incident_diagnoses d
          ON d.tenant_id=i.tenant_id AND d.incident_id=i.id AND d.id=i.latest_diagnosis_id
        LEFT JOIN socai2.artifacts f ON f.tenant_id=d.tenant_id AND f.incident_id=i.id
          AND f.run_id=d.source_run_id AND f.id=d.input_artifact_id AND f.kind='input_snapshot'
          AND f.sha256=d.source_fingerprint AND f.material_state='complete'
        WHERE i.tenant_id=:tenant AND i.id=:id AND d.state='completed'
          AND d.diagnosis->>'validation_state'='accepted'
    """).bindparams(tenant=store.tenant_id, id=UUID(snapshot["subject_id"])))
    # With identical inputs, advancing the processed baseline must not replace
    # a protected correction by a different member or make the Run stale.
    saved = prior and prior["plan"]
    if (basis and isinstance(saved, dict) and prior["source_run_id"] == basis.run_id
            and isinstance(saved.get("selected_alert_ids"), list) and len(saved["selected_alert_ids"]) == limit
            and saved.get("ordering_fingerprint") == _ordering_fingerprint(snapshot, rows)):
        return saved
    plan = select_priority(snapshot, rows, limit, previous=previous, findings=prior["findings"] if prior else ())
    plan["basis_activity_id"] = str(basis.activity_id) if basis else None
    plan["basis_diagnosis_id"] = str(prior["id"]) if prior else None
    return plan


async def priority_freshness(store, incident_id, attempt_id, source):
    """An omitted member can gain a slot without changing any frozen ID.

    Reuse the task selector with the bound policy. The live directory is a
    veto only: never copy it into historical evidence or a Case snapshot.
    """
    from .analysis_task_store import S
    from .incident_inputs import frozen_priority
    from .investigation_activity import ActivityPolicy
    from .investigation_activity_store import capture_activity
    from .investigation_activity_trigger_store import (
        read_trigger,
        read_trigger_activity,
    )

    chosen = frozen_priority(source)
    if chosen is None:
        return "current"
    try:
        frozen = await read_trigger(store, "incident", incident_id, attempt_id=attempt_id)
        if not frozen:
            return "unverified"
        original = await read_trigger_activity(store, frozen)
        rows = {}
        snapshot = await capture_activity(store, "incident", incident_id, ActivityPolicy(**original["policy"]),
                                          incident_directory=rows)
        if snapshot["members"].keys() != original["members"].keys():
            return "stale"
        order = source["selection_priority"]["ordering_fingerprint"]
        if order == _ordering_fingerprint(snapshot, rows):
            return "current"
        # R1 keeps an omitted material correction for the next selection.
        # It cannot retroactively invalidate the frozen evidence. A new
        # effective A/H, on the other hand, can displace a selected member.
        old, live = original["members"], snapshot["members"]
        if order == _ordering_fingerprint(original, rows) and not any(
            live[aid].get(field)
            and live[aid][field]["digest"] != (old[aid].get(field) or {}).get("digest")
            for aid in live.keys() - set(chosen) for field in ("triage", "feedback")
        ):
            return "current"
        state = await store.one(select(S).where(*store.where(
            S, S.c.subject_type == "incident", S.c.subject_id == incident_id)))
        plan = await priority_plan(store, snapshot, state, rows, source["input_selection"]["limit"])
        return "current" if plan and set(plan["selected_alert_ids"]) == set(chosen) else "stale"
    except (StoreError, TypeError, ValueError, KeyError):
        return "unverified"


def bind_priority(source, plan, rows):
    """Refuse a mixed capture if material changed between selection and fetch."""
    selection = source["input_selection"]
    chosen = plan["selected_alert_ids"] if plan else selection["selected_alert_ids"]
    if (selection["selected_alert_ids"] != chosen or selection["total_member_count"] != len(rows)
            or len(set(chosen)) != len(chosen) or not set(chosen) <= rows.keys()
            or {item["alert"]["id"] for item in source["members"]} != set(chosen)):
        raise StoreError("incident_priority_scope_changed")
    for item in source["members"]:
        row = rows[item["alert"]["id"]]
        material = item["material"] or {}
        if (material.get("id") != (str(row["material_id"]) if row["material_id"] else None)
                or material.get("revision") != row["revision"]
                or item["alert"]["severity"] != row["severity"]
                or (item["triage"] or {}).get("id") != (str(row["triage_id"]) if row["triage_id"] else None)
                or (item["feedback"] or {}).get("id") != (str(row["feedback_id"]) if row["feedback_id"] else None)):
            raise StoreError("incident_priority_scope_changed")
    if plan:
        source["selection_priority"] = plan


async def read_incident_selection(store, incident_id, run_id):
    """Read the original selection and omission index without reranking history."""
    from .incident_inputs import SELECTION_VERSION, coverage
    from .stage_results import D, F, R

    row = await store.one(select(F, D.c.diagnosis).select_from(
        R.join(F, (F.c.tenant_id == R.c.tenant_id) & (F.c.run_id == R.c.id)
               & (F.c.id == R.c.input_artifact_id) & (F.c.incident_id == R.c.incident_id))
        .outerjoin(D, (D.c.tenant_id == R.c.tenant_id) & (D.c.source_run_id == R.c.id)
                   & (D.c.incident_id == R.c.incident_id))
    ).where(*store.where(R, R.c.incident_id == incident_id, R.c.id == run_id,
                         R.c.kind == "incident_diagnosis", F.c.kind == "input_snapshot")))
    if not row:
        raise StoreError("incident_selection_not_found", 404)
    source = row["content_json"]
    if (row["material_state"] != "complete" or row["blob_ref"] is not None or not isinstance(source, dict)
            or digest(source) != row["sha256"] or len(encoded(source)) != row["size_bytes"]):
        raise StoreError("incident_selection_snapshot_invalid")
    if source.get("selection_version") != SELECTION_VERSION:
        return None
    return {"input_artifact_id": str(row["id"]), "input_selection": source["input_selection"],
            "selection_priority": source.get("selection_priority"),
            "analysis_coverage": coverage(source, row["diagnosis"])}
