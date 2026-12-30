"""Seek by the observed link interval, never infer past decisions from today's rules."""

import base64
import json

from sqlalchemy import text

from .analysis_tasks import cursor_point
from .baseline_store import StoreError, digest
from .membership_contracts import MembershipHistory

_HISTORY = """
WITH changes AS (
 SELECT * FROM socai2.membership_reviews WHERE tenant_id=:t AND alert_id=:a
), intervals AS (
 SELECT h.membership_id,h.member_version,h.incident_id,h.linked_at,h.unlinked_at,
   coalesce(d.material_id,r.material_id) material_id,d.rule_version,d.action,d.report,
   d.alert_task_id,d.incident_task_id,r.source_incident_id,r.decision_id,r.actor_id,r.request,r.receipt
 FROM socai2.membership_history h
 LEFT JOIN socai2.membership_decisions d USING(tenant_id,alert_id,incident_id,member_version)
 LEFT JOIN changes r ON r.target_incident_id=h.incident_id AND r.target_change=h.member_version
 WHERE h.tenant_id=:t AND h.alert_id=:a
), legacy AS (
 SELECT id,incident_id,linked_at,NULL::timestamptz ended FROM socai2.incident_alerts
 WHERE tenant_id=:t AND alert_id=:a
 UNION ALL
 SELECT (previous_link->>'id')::uuid,source_incident_id,(previous_link->>'linked_at')::timestamptz,decided_at
 FROM changes
), all_links AS (
 SELECT * FROM intervals
 UNION ALL
 SELECT id,NULL,incident_id,linked_at,ended,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL
 FROM legacy WHERE NOT EXISTS(SELECT FROM intervals WHERE membership_id=legacy.id)
)
SELECT * FROM all_links WHERE CAST(:at AS timestamptz) IS NULL OR
 (linked_at,membership_id)<(:at,CAST(:mid AS uuid))
 ORDER BY linked_at DESC,membership_id DESC LIMIT :n
"""


def _entry(row):
    report = row["report"] or {}
    receipt, request = row["receipt"], row["request"]
    action = ("split" if request["split"] else "move") if request else row["action"]
    return {
        "membership_id": row["membership_id"],
        "member_version": row["member_version"],
        "material_id": row["material_id"],
        "source_incident_id": row["source_incident_id"],
        "target_incident_id": row["incident_id"],
        "linked_at": row["linked_at"],
        "unlinked_at": row["unlinked_at"],
        "rule_version": receipt["rule_version"] if receipt else row["rule_version"],
        "action": action or "legacy",
        "decision_id": row["decision_id"],
        "actor_id": row["actor_id"],
        "basis": request["basis"] if request else None,
        "reasons": [request["reason"]]
        if request
        else report.get("reasons", ["历史依据未记录"]),
        "candidates": [
            {
                "incident_id": c["incident_id"],
                "eligible": c["eligible"],
                "reasons": c["reasons"],
                "matches": c.get("active_matches", []),
            }
            for c in report.get("candidates", [])
        ],
        "receipt": receipt,
        "alert_task_id": row["alert_task_id"],
        "incident_task_id": receipt["incident_task_id"]
        if receipt
        else row["incident_task_id"],
    }


async def history(store, alert, limit, cursor):
    scope = digest(["membership-history", str(store.tenant_id), str(alert)])
    at, mid = cursor_point(cursor, scope) if cursor is not None else (None, None)
    if not await store.one(
        text("SELECT id FROM socai2.alerts WHERE tenant_id=:t AND id=:a").bindparams(
            t=store.tenant_id, a=alert
        )
    ):
        raise StoreError("subject_not_found", 404)
    rows = (
        (
            await store.db.execute(
                text(_HISTORY),
                {
                    "t": store.tenant_id,
                    "a": alert,
                    "at": at,
                    "mid": mid,
                    "n": limit + 1,
                },
            )
        )
        .mappings()
        .all()
    )
    token = None
    if len(rows) > limit:
        last = rows[limit - 1]
        marker = {
            "scope": scope,
            "at": last["linked_at"].isoformat(),
            "id": str(last["membership_id"]),
        }
        token = base64.urlsafe_b64encode(json.dumps(marker).encode()).decode()
    return MembershipHistory(
        items=[_entry(row) for row in rows[:limit]], next_cursor=token
    ).model_dump(mode="json")
