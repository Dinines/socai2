"""Build a deterministic preview. The same reads run again under the writer's locks."""

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

from pydantic import BaseModel, Field, StrictInt, ValidationError
from sqlalchemy import select, text

from .analysis_task_policy import AnalysisTaskPolicy
from .baseline_store import A, StoreError, digest
from .case_allocation import IA, I
from .case_allocation_policy import CaseAllocationPolicy
from .membership_cases import CasePlan, case_plan
from .membership_contracts import MembershipPreview
from .subject_risk import load_policy
from .subject_risk_opinions import LEVELS


class ReviewLimits(BaseModel):
    """Only the hard limits of the shared profile apply to human placement."""

    rule_version: str = Field(pattern=r"\S")
    max_members: StrictInt = Field(gt=0)
    max_span_seconds: StrictInt = Field(gt=0)
    window_seconds: StrictInt = Field(gt=0)

    @classmethod
    def load(cls):
        try:
            path = Path(os.environ["SOCAI2_MEMBERSHIP_CONFIG_FILE"])
            if path.is_absolute():
                return cls.model_validate_json(path.read_bytes())
        except (OSError, KeyError, ValidationError):
            pass
        raise StoreError("membership_configuration_invalid", 503)


@dataclass
class Impact:
    preview: dict
    link: dict
    alert: dict
    cases: CasePlan
    allocation: CaseAllocationPolicy
    tasks: AnalysisTaskPolicy
    risk: dict


_MEMBERS = """
SELECT l.id,l.alert_id,l.incident_id,a.latest_material_id,a.severity,a.event_time,
       a.source_namespace,a.connector_id,a.connector_type,
       coalesce(d.report#>>'{incoming,source_reference,source}',m.raw_json->>'source') origin,
       d.report#>>'{incoming,source_reference,lake_namespace}' lake_namespace
FROM socai2.incident_alerts l
JOIN socai2.alerts a ON a.tenant_id=l.tenant_id AND a.id=l.alert_id
LEFT JOIN socai2.alert_materials m ON m.tenant_id=a.tenant_id AND m.id=a.latest_material_id AND m.alert_id=a.id
LEFT JOIN socai2.membership_decisions d ON d.tenant_id=a.tenant_id AND d.alert_id=a.id
WHERE l.tenant_id=:t AND l.incident_id=ANY(CAST(:ids AS uuid[])) ORDER BY a.id
"""


def _destination(target, incoming, members, limits):
    if target["handling_status"] not in ("new", "in_progress") or target["resolved_at"]:
        raise StoreError("membership_target_closed")
    if len(members) >= limits.max_members:
        raise StoreError("membership_target_full")
    if target["source_namespace"] != incoming["source_namespace"] or any(
        m[key] != incoming[key]
        for m in members
        for key in (
            "source_namespace",
            "connector_id",
            "connector_type",
            "origin",
            "lake_namespace",
        )
    ):
        raise StoreError("membership_source_mismatch")
    # The human supplies the association evidence. Do not use submission time
    # as event time or apply automatic delivery lateness to a historical review.
    at = incoming["event_time"]
    times = [m["event_time"] for m in members if m["event_time"]]
    if (
        at
        and times
        and (
            min(abs((at - t).total_seconds()) for t in times) > limits.window_seconds
            or (max([at, *times]) - min([at, *times])).total_seconds()
            > limits.max_span_seconds
        )
    ):
        raise StoreError("membership_target_time")


def _maximum(members):
    return max(
        (m["severity"] for m in members if m["severity"] in LEVELS),
        key=LEVELS.index,
        default=None,
    )


def _side(row, before, after, alert, risk, tasks, *, source):
    row = row or {}
    level = (
        row.get("severity_override")
        or _maximum(after)
        or risk["unknown_initial_severity"]
    )
    if row.get("severity_source") in ("manual", "manual_override"):
        level = row["severity"]
    manual = (
        row.get("priority_state") == "available"
        and row["priority_source"] != "severity_mapping"
    )
    return {
        "incident_id": row.get("id"),
        "before_count": len(before),
        "after_count": len(after),
        "before_risk": row.get("severity")
        or row.get("severity_override")
        or _maximum(before),
        "after_risk": level,
        "before_priority": row.get("priority_value"),
        "after_priority": row["priority_value"]
        if manual
        else risk["priority_by_severity"][level],
        "added": [] if source else [alert],
        "removed": [alert] if source else [],
        "diagnosis": "stop" if not after else "initial" if not row else "check",
        "affected_task_ids": [
            t["id"] for t in tasks if t["subject_id"] == row.get("id")
        ],
        "previous_diagnosis_id": row.get("latest_diagnosis_id"),
    }


async def inspect_impact(store, aid, intent, *, lock=False):
    tenant = store.tenant_id
    limits, risk = ReviewLimits.load(), load_policy()
    allocation, tasks = CaseAllocationPolicy.load(), AnalysisTaskPolicy.load()
    alert_query = select(
        A.c.id, A.c.latest_material_id, A.c.title, A.c.source_namespace
    ).where(*store.where(A, A.c.id == aid))
    alert = await store.one(alert_query.with_for_update() if lock else alert_query)
    if not alert:
        raise StoreError("subject_not_found", 404)
    link_query = select(IA).where(*store.where(IA, IA.c.alert_id == aid))
    link = await store.one(link_query.with_for_update() if lock else link_query)
    if not link:
        raise StoreError("membership_missing")
    material = await store.one(
        text("""SELECT revision FROM socai2.alert_materials
        WHERE tenant_id=:t AND id=:m AND alert_id=:a""").bindparams(
            t=tenant, a=aid, m=alert["latest_material_id"]
        )
    )
    if not material:
        raise StoreError("membership_material_missing")
    src, dst = link["incident_id"], intent.target_incident_id
    if src == dst:
        raise StoreError("membership_same_incident")
    ids = sorted([src, dst] if dst else [src])
    params = {"t": tenant, "ids": ids}
    # Task start locks the task before its incident. Follow that order and
    # reject a busy dependency instead of waiting in the reverse order.
    pending = """SELECT id,subject_id,state,retry_count,started_at FROM socai2.analysis_tasks
        WHERE tenant_id=:t AND kind='incident_diagnosis' AND subject_id=ANY(CAST(:ids AS uuid[]))
        AND state IN ('accepted','waiting','running') ORDER BY id"""
    if lock:
        await store.db.execute(text(pending + " FOR UPDATE NOWAIT"), params)
    incidents = select(I).where(*store.where(I, I.c.id.in_(ids))).order_by(I.c.id)
    rows = (
        await store.db.execute(
            incidents.with_for_update(nowait=True) if lock else incidents
        )
    ).mappings()
    events = {row["id"]: row for row in rows}
    if len(events) != len(ids):
        raise StoreError("subject_not_found", 404)
    pending_rows = (
        (
            await store.db.execute(
                text(pending + (" FOR UPDATE NOWAIT" if lock else "")), params
            )
        )
        .mappings()
        .all()
    )
    source, target = events[src], events.get(dst)
    members = (
        (
            await store.db.execute(
                text(_MEMBERS + (" FOR UPDATE OF a,l NOWAIT" if lock else "")), params
            )
        )
        .mappings()
        .all()
    )
    incoming = next(m for m in members if m["alert_id"] == aid)
    old = [m for m in members if m["incident_id"] == src]
    new = [m for m in members if m["incident_id"] == dst]
    if target:
        _destination(target, incoming, new, limits)
    versions = dict(
        (
            await store.db.execute(
                text("""
        SELECT incident_id,max(member_version) FROM socai2.membership_changes
        WHERE tenant_id=:t AND incident_id=ANY(CAST(:ids AS uuid[])) GROUP BY incident_id"""),
                params,
            )
        ).all()
    )
    cases = await case_plan(store, aid, source, target, allocation, tasks, lock=lock)
    payload = {
        "expected": {
            "material_id": alert["latest_material_id"],
            "material_revision": material["revision"],
            "membership_id": link["id"],
            "source_version": source["row_version"],
            "target_version": target["row_version"] if target else None,
            "source_member_version": versions.get(src, 0),
            "target_member_version": versions.get(dst, 0) if target else None,
        },
        "source": _side(
            source,
            old,
            [m for m in old if m["alert_id"] != aid],
            aid,
            risk,
            pending_rows,
            source=True,
        ),
        "target": _side(
            target, new, [*new, incoming], aid, risk, pending_rows, source=False
        ),
        "rule_version": limits.rule_version,
        "cases": cases.cases,
        "questions": cases.questions,
    }
    binding = [
        tenant,
        aid,
        payload,
        dict(link),
        [dict(m) for m in members],
        [dict(t) for t in pending_rows],
        cases.dependencies,
        limits.model_dump(),
        risk,
        asdict(allocation),
        asdict(tasks),
    ]
    signature = digest(json.loads(json.dumps(binding, default=str)))
    preview = MembershipPreview(preview_id=signature, **payload).model_dump(mode="json")
    return Impact(preview, dict(link), dict(alert), cases, allocation, tasks, risk)
