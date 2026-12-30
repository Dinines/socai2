"""Bounded references to prior case-level human decisions, frozen at C1."""
from collections import Counter
from pathlib import Path
from typing import Literal

from pydantic import Field
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from .baseline_contracts import Contract
from .baseline_store import digest, encoded

KEY = "case_history"
VERSION = "socai2.case-history.v1"


class Policy(Contract):
    version: Literal["socai2.case-history.v1"]
    max_keys: int = Field(strict=True, gt=0)
    max_alerts_per_key: int = Field(strict=True, gt=0)
    max_cases_per_alert: int = Field(strict=True, gt=0)
    max_references: int = Field(strict=True, gt=0)
    max_matches_per_reference: int = Field(strict=True, gt=0)
    max_bytes: int = Field(strict=True, gt=0)


# Never load the entire source material, or compare a title, label or verdict.
NETWORK = ("src_endpoint.ip", "dst_endpoint.ip", "connection_info.protocol_name",
           "dst_endpoint.port", "class_uid", "activity_id", "status_id")
PROCESS = ("process.name", "activity.action")
FIELDS = (*NETWORK, *PROCESS)


def _projection(alias):
    return "jsonb_build_object(" + ", ".join(
        f"'{path}', {alias}.ocsf_json #> '{{{path.replace('.', ',')}}}'" for path in FIELDS
    ) + ")"


def match_activity(current, prior):
    """Do not treat missing, untyped, or contradictory attributes as matching."""
    def same(key):
        a, b = current.get(key), prior.get(key)
        if type(a) is not type(b) or a != b:
            return False
        if key in (*NETWORK[:3], *PROCESS):
            return isinstance(a, str) and bool(a.strip())
        return type(a) is int and (0 < a <= 65535 if key == "dst_endpoint.port" else a > 0)

    if any(current.get(k) is not None or prior.get(k) is not None for k in NETWORK[:4]):
        keys = NETWORK
    elif same("process.name"):
        keys = PROCESS if any(row.get("activity.action") is not None for row in (prior, current)) else (
            "process.name", "class_uid", "activity_id")
    else:
        return None
    if all(same(k) for k in keys):
        return {k: current[k] for k in keys}
    return None


# Probe existing tenant/object and tenant/alert indexes before joining any Case.
# The extra candidate at each limit only signals incomplete coverage.
_QUERY = text(f"""
WITH keys AS MATERIALIZED (
    SELECT q.*, {_projection('m')} AS activity
    FROM jsonb_to_recordset(CAST(:keys AS jsonb)) AS q(
        idx int, alert_id uuid, material_id uuid, event_time timestamptz,
        object_type text, namespace text, object_key text, normalized_value text)
    JOIN socai2.alert_materials m ON m.tenant_id=:tenant AND m.alert_id=q.alert_id
        AND m.id=q.material_id AND m.material_state='complete'
), candidates AS MATERIALIZED (
    SELECT k.idx, k.activity, o.id AS object_id, o.alert_id, o.material_id,
           o.event_time, ca.case_id, o.position > :max_alerts AS alert_cut,
           ca.position > :max_cases AS case_cut
    FROM keys k
    JOIN LATERAL (
        SELECT pair.*, row_number() OVER (ORDER BY pair.event_time DESC, pair.alert_id) AS position
        FROM (
            SELECT DISTINCT ON (obj.alert_id) obj.id, obj.alert_id, obj.material_id, a.event_time
            FROM socai2.alert_objects obj
            JOIN socai2.alerts a ON a.tenant_id=:tenant AND a.id=obj.alert_id
              AND a.latest_material_id=obj.material_id AND a.event_time<k.event_time
            WHERE obj.tenant_id=:tenant AND obj.object_type=k.object_type
              AND obj.normalized_value=k.normalized_value AND obj.namespace=k.namespace
              AND obj.object_key=k.object_key AND obj.alert_id <> ALL(CAST(:exclude AS uuid[]))
              AND EXISTS (SELECT 1 FROM socai2.case_alerts link WHERE link.tenant_id=:tenant
                AND link.alert_id=obj.alert_id AND link.case_id<>:case)
            ORDER BY obj.alert_id, obj.id
        ) pair
        ORDER BY pair.event_time DESC, pair.alert_id LIMIT (:max_alerts+1)
    ) o ON true
    LEFT JOIN LATERAL (
        SELECT l.case_id, row_number() OVER (ORDER BY j.adopted_at DESC, l.case_id) AS position
        FROM socai2.case_alerts l
        JOIN socai2.cases c ON c.tenant_id=:tenant AND c.id=l.case_id
        JOIN socai2.case_assessments j ON j.tenant_id=:tenant AND j.case_id=c.id AND j.id=c.current_assessment_id
        WHERE l.tenant_id=:tenant AND l.alert_id=o.alert_id AND j.adopted_at<=:cut
        ORDER BY j.adopted_at DESC, l.case_id LIMIT (:max_cases+1)
    ) ca ON true
), decisions AS MATERIALIZED (
    SELECT c.id, j.id AS assessment_id, j.revision, j.scope_revision, j.human_verdict,
           j.adopted_at, j.conclusion, j.reason, r.id AS run_id,
           ARRAY(SELECT cm.alert_id FROM socai2.case_assessment_members cm
             WHERE cm.tenant_id=:tenant AND cm.case_id=c.id AND cm.assessment_id=j.id
             ORDER BY cm.alert_id) AS covered,
           ARRAY(SELECT l.alert_id FROM socai2.case_alerts l
             WHERE l.tenant_id=:tenant AND l.case_id=c.id ORDER BY l.alert_id) AS members,
           ARRAY(SELECT m.alert_id FROM socai2.run_members rm
             LEFT JOIN socai2.alerts a ON a.tenant_id=:tenant AND a.id=rm.alert_id AND a.latest_material_id=rm.material_id
             LEFT JOIN socai2.alert_materials m ON m.tenant_id=:tenant AND m.alert_id=a.id
               AND m.id=rm.material_id AND m.material_state='complete' AND m.received_at<=j.formed_at
             WHERE rm.tenant_id=:tenant AND rm.case_id=c.id AND rm.run_id=r.id ORDER BY rm.alert_id) AS verified
    FROM (SELECT DISTINCT case_id FROM candidates WHERE NOT alert_cut AND NOT case_cut) x
    JOIN socai2.cases c ON c.tenant_id=:tenant AND c.id=x.case_id
    JOIN socai2.case_assessments j ON j.tenant_id=:tenant AND j.case_id=c.id AND j.id=c.current_assessment_id
    LEFT JOIN LATERAL (
        SELECT run.id FROM socai2.runs run
        WHERE run.tenant_id=:tenant AND run.case_id=c.id AND run.kind='baseline'
          AND run.scope_revision=j.scope_revision AND run.state='completed' AND run.ended_at<=j.formed_at
        ORDER BY run.ended_at DESC, run.id LIMIT 1
    ) r ON true
    WHERE c.id<>:case AND coalesce(c.continuation_root_case_id,c.id)<>:root
      AND NOT EXISTS (
          SELECT 1 FROM socai2.case_alerts other JOIN socai2.case_alerts own
            ON own.tenant_id=:tenant AND own.case_id=:case AND own.alert_id=other.alert_id
          WHERE other.tenant_id=:tenant AND other.case_id=c.id)
      AND j.origin='human' AND j.validity='accepted' AND j.scope_revision=c.scope_revision
      AND j.human_verdict IN ('false_positive','malicious')
      AND j.formed_at<=j.adopted_at AND j.adopted_at<=:cut
      AND btrim(j.reason)<>'' AND btrim(j.conclusion)<>''
)
SELECT x.*, d.assessment_id, d.revision, d.scope_revision, d.human_verdict, d.adopted_at,
       d.run_id, cardinality(d.members) AS member_count, m.revision AS material_revision,
       d.members && CAST(:exclude AS uuid[]) AS overlaps,
       d.members=d.covered AND d.members=d.verified AS aligned,
       CASE WHEN octet_length(d.reason)+octet_length(d.conclusion)<=:max_bytes THEN d.reason END AS reason,
       CASE WHEN octet_length(d.reason)+octet_length(d.conclusion)<=:max_bytes THEN d.conclusion END AS conclusion,
       {_projection('m')} AS prior_activity
FROM candidates x LEFT JOIN decisions d ON d.id=x.case_id
LEFT JOIN socai2.alert_materials m ON m.tenant_id=:tenant AND m.id=x.material_id AND m.alert_id=x.alert_id
ORDER BY d.adopted_at DESC NULLS LAST, d.id, x.idx, x.alert_id, x.object_id
""")


def _keys(context):
    for aid, member in sorted(context.alerts.items()):
        material = member.material
        when = member.alert.get("event_time")
        if not (material and material.get("material_state") == "complete" and when):
            continue
        for obj in member.objects:
            if obj.get("object_type") not in {"host", "ip"} or obj.get("material_id") != material["id"]:
                continue
            keys = {k: obj.get(k) for k in ("object_type", "namespace", "object_key", "normalized_value")}
            if all(isinstance(v, str) and v.strip() for v in keys.values()):
                yield {**keys, "alert_id": aid, "event_time": when, "material_id": material["id"],
                       "material_revision": material["revision"], "object_id": obj["id"]}


def _choose(rows, keys, policy, omitted):
    selected, pairs = {}, set()
    for row in rows:
        if row["alert_cut"] or row["case_cut"]:
            omitted["candidate_limit"] += 1
            continue
        if not row["assessment_id"] or row["overlaps"]:
            omitted["not_independent_or_ineligible"] += 1
            continue
        if not row["run_id"] or not row["aligned"]:
            omitted["scope_or_material_unverified"] += 1
            continue
        if not row["reason"]:
            omitted["input_budget"] += 1
            continue
        activity = match_activity(row["activity"], row["prior_activity"])
        if not activity:
            omitted["different_or_incomplete_activity"] += 1
            continue
        aid = str(row["assessment_id"])
        if aid not in selected:
            if len(selected) >= policy.max_references:
                omitted["reference_limit"] += 1
                continue
            selected[aid] = {
                "case_id": str(row["case_id"]), "assessment_id": aid, "run_id": str(row["run_id"]),
                "revision": row["revision"], "scope_revision": row["scope_revision"],
                "adopted_at": row["adopted_at"].isoformat(), "member_count": row["member_count"],
                "verdict": row["human_verdict"], "conclusion": row["conclusion"], "reason": row["reason"],
                "matches": [],
            }
        current = keys[row["idx"]]
        pair = aid, current["alert_id"], row["alert_id"]
        if pair in pairs:
            continue
        pairs.add(pair)
        if len(selected[aid]["matches"]) >= policy.max_matches_per_reference:
            omitted["match_limit"] += 1
            continue
        match = {
            "member_id": current["alert_id"], "material_id": current["material_id"],
            "material_revision": current["material_revision"], "object_id": current["object_id"],
            "prior_member_id": str(row["alert_id"]), "prior_material_id": str(row["material_id"]),
            "prior_material_revision": row["material_revision"], "prior_object_id": str(row["object_id"]),
            "object_type": current["object_type"], "activity": activity, "event_time": row["event_time"].isoformat(),
        }
        selected[aid]["matches"].append(match)
    return list(selected.values())


async def _lookup(store, context, policy, omitted):
    keys = []
    for key in _keys(context):
        if len(keys) == policy.max_keys:
            omitted["key_limit"] += 1
            break
        keys.append({**key, "idx": len(keys)})
    if not keys:
        omitted["no_comparable_key"] += 1
        return []
    async with store.db.begin_nested():
        rows = (await store.db.execute(_QUERY, {
            "tenant": store.tenant_id, "case": context.case_id,
            "root": context.case.get("continuation_root_case_id") or context.case_id,
            "keys": encoded(keys).decode(), "exclude": list(context.scope.alert_ids),
            "max_alerts": policy.max_alerts_per_key, "max_cases": policy.max_cases_per_alert,
            "max_bytes": policy.max_bytes, "cut": context.captured_at,
        })).mappings().all()
        selected = _choose(rows, keys, policy, omitted)
        if selected and "comparison_context" in (context.update_context or {}):
            # ensure_opening runs immediately after C1 in this same claim.
            # A previously registered opening on an earlier run is not a new target.
            from .case_opening_goal import read_opening
            from .investigation_memory_store import ACTION
            opening = await read_opening(store, context.case_id)
            if opening and await store.receipt(context.case_id, opening.goal_id, ACTION) is None:
                omitted["question_budget_protected"] += 1
                return []
    if not selected and not omitted:
        omitted["no_matching_history"] += 1
    return selected


def _reserved(update):
    first = update.get("first_check", {}).get("questions", [])
    pending = update.get("memory_continuations", {}).get("entries", [])
    return "question_continuation" in update or any(
        e.get("target_question_path") and not e.get("blocked_reason") for e in (*first, *pending)
    )


async def freeze(store, context):
    update = context.update_context or {}
    result = {"version": VERSION, "as_of": context.captured_at.isoformat(), "items": []}
    omitted = Counter()
    if context.case.get("previous_case_id") or update.get("predecessor_reference"):
        omitted["successor_handoff"] += 1
    elif _reserved(update):
        omitted["question_budget_protected"] += 1
    else:
        try:
            policy = Policy.model_validate_json(Path(__file__).with_suffix(".json").read_bytes())
            result.update(policy_sha256=digest(policy.model_dump()), max_bytes=policy.max_bytes)
            result["items"] = await _lookup(store, context, policy, omitted)
        except (SQLAlchemyError, OSError, ValueError):
            omitted["history_unavailable"] += 1
    result["omissions"] = dict(omitted)
    return context.model_copy(update={"update_context": {**update, KEY: result}})


async def current_references(store, context):
    """A frozen human comparison is optional. Check it again without adding new history."""
    source = (context.update_context or {}).get(KEY)
    if not source or not source.get("items"):
        return context
    allowed = []
    try:
        policy = Policy.model_validate_json(Path(__file__).with_suffix(".json").read_bytes())
        if (source.get("policy_sha256") == digest(policy.model_dump())
                and source["as_of"] == context.captured_at.isoformat()):
            eligible = await _lookup(store,context,policy,Counter())
            allowed = [item for item in source["items"] if item in eligible]
    except (SQLAlchemyError, OSError, ValueError, KeyError):
        pass
    if len(allowed)==len(source["items"]):
        return context
    revised = {**source, "items": allowed,"omissions":{**source["omissions"],
               "history_dependency_changed":len(source["items"])-len(allowed)}}
    return context.model_copy(update={"update_context":{**context.update_context, KEY:revised}})
