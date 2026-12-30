"""Full membership and immutable received versions in the caller's transaction."""

from uuid import UUID, uuid4

from sqlalchemy import bindparam, insert, select, text
from sqlalchemy.dialects.postgresql import JSONB

from app.models.socai2 import AlertMaterials, Incidents

from .baseline_context import Context, reference
from .baseline_store import C, F, StoreError, digest, encoded
from .incident_inputs import assessment_sql
from .investigation_activity import (
    SCHEMA,
    ActivityPolicy,
    activity_fingerprint,
    build_activity_snapshot,
    compare_activity,
    fusion_material_time,
    material_fields,
)
from .investigation_catalog import _alert as _catalog_alert

_MATERIAL = AlertMaterials.__table__
_PARENTS = {"case": C, "incident": Incidents.__table__}


def _parent(subject_type):
    if subject_type not in _PARENTS:
        raise ValueError("invalid activity subject")
    return _PARENTS[subject_type]


# Match the selected I input's validated A and latest human statement, but over
# all members. Never join these pointers for Case. They enter Case through I.
_JUDGMENTS = f"""
    , t.id AS triage_id, t.input_material_id AS triage_material_id,
      CASE WHEN r.state='completed' AND t.input_material_id=m.id
        THEN {assessment_sql("to_jsonb(t)")} END AS triage,
      f.id AS feedback_id, f.input_material_id AS feedback_material_id,
      CASE WHEN f.input_material_id=m.id THEN {assessment_sql("to_jsonb(f)")} END AS feedback,
      ARRAY(
        -- Fusion serializes admissions per tenant. Compare the nearest
        -- still-current, eligible same-session predecessor, not every old
        -- contrary result in the activity. Pre-ledger links use linked_at
        -- and the stable alert UUID to break equal reception times.
        SELECT candidate.aid FROM (
          SELECT peer.alert_id::text AS aid, prior->'outcome_change' AS reversal
          FROM socai2.membership_changes ch
          JOIN socai2.membership_history h USING(tenant_id,incident_id,member_version,alert_id)
          JOIN socai2.membership_decisions d USING(tenant_id,incident_id,member_version,alert_id)
          CROSS JOIN LATERAL jsonb_array_elements(d.report->'candidates') target
          CROSS JOIN LATERAL jsonb_array_elements(target->'members') prior
          JOIN socai2.incident_alerts peer ON peer.tenant_id=l.tenant_id AND peer.incident_id=l.incident_id
            AND peer.id::text=prior->>'membership_id' AND peer.alert_id::text=prior->>'alert_id'
          JOIN socai2.alerts original ON original.tenant_id=peer.tenant_id AND original.id=peer.alert_id
            AND original.latest_material_id::text=prior->>'latest_material_id'
          LEFT JOIN socai2.membership_history prev ON prev.tenant_id=peer.tenant_id
            AND prev.incident_id=peer.incident_id AND prev.alert_id=peer.alert_id
            AND prev.membership_id=peer.id AND prev.unlinked_at IS NULL
          WHERE ch.tenant_id=l.tenant_id AND ch.incident_id=l.incident_id AND ch.alert_id=l.alert_id
            AND h.membership_id=l.id AND h.unlinked_at IS NULL AND ch.change_kind='added' AND ch.outcome_changed
            AND d.material_id=m.id AND d.action='join' AND target->>'incident_id'=l.incident_id::text
            AND target->'eligible'='true'::jsonb AND prior->'eligible'='true'::jsonb
            AND prior->'matches' ? 'session' AND (prev.member_version IS NULL OR prev.member_version<ch.member_version)
          ORDER BY prev.member_version DESC NULLS LAST,peer.linked_at DESC,peer.alert_id
          LIMIT 1
        ) candidate
        WHERE jsonb_typeof(candidate.reversal)='object'
          AND candidate.reversal->'incoming' <> candidate.reversal->'member'
      ) AS opposite_peers"""
_JUDGMENT_JOINS = """
    LEFT JOIN socai2.alert_assessments t
      ON t.tenant_id=a.tenant_id AND t.alert_id=a.id AND t.id=a.latest_triage_id AND t.kind='triage'
    LEFT JOIN socai2.runs r
      ON r.tenant_id=t.tenant_id AND r.alert_id=a.id AND r.id=t.source_run_id AND r.kind='alert_basic'
    LEFT JOIN socai2.alert_assessments f
      ON f.tenant_id=a.tenant_id AND f.alert_id=a.id AND f.id=a.latest_feedback_id AND f.kind='human_feedback'"""


async def _capture_c1(store, case_id, policy, context: Context):
    """Use C1's directory, including gaps. No live membership or latest pointer."""
    tenant = str(store.tenant_id)
    if (
        str(context.case_id) != str(case_id)
        or context.case.get("id") != str(case_id)
        or context.case.get("tenant_id") != tenant
        or context.scope.kind != "whole_case"
        or set(map(str, context.scope.alert_ids)) != set(context.alerts)
        or type(context.case.get("scope_revision")) is not int
    ):
        raise StoreError("activity_context_mismatch")
    frozen = []
    for aid, item in context.alerts.items():
        if (
            item.alert.get("tenant_id") != tenant
            or item.membership.get("tenant_id") != tenant
            or item.membership.get("case_id") != str(case_id)
        ):
            raise StoreError("activity_context_mismatch")
        entry = _catalog_alert(aid, item, context)
        material = item.material or {}
        frozen.append(
            {
                "alert_id": aid,
                "source_namespace": item.alert.get("source_namespace"),
                "event_time": item.alert.get("event_time"),
                "event_time_source": item.alert.get("event_time_source"),
                "material_id": material.get("id"),
                "revision": entry.revision,
                "sha256": material.get("sha256"),
                "source_version": material.get("source_version"),
                "available": entry.available,
            }
        )
    sql = text("""
        SELECT f.*, CASE WHEN f.material_id IS NULL THEN NULL
                         WHEN m.id IS NULL THEN 'unavailable' ELSE m.material_state END AS material_state,
               m.ocsf_json, m.detection, m.raw_json->'event_time' AS material_event_time
          FROM jsonb_to_recordset(:frozen) AS f(
               alert_id uuid, source_namespace text, event_time timestamptz, event_time_source text,
               material_id uuid, revision bigint, sha256 text, source_version text, available boolean)
          LEFT JOIN socai2.alert_materials m ON f.available AND m.tenant_id=:tenant
           AND m.alert_id=f.alert_id AND m.id=f.material_id AND m.revision=f.revision
           AND m.sha256 IS NOT DISTINCT FROM f.sha256 AND m.source_version IS NOT DISTINCT FROM f.source_version
           AND m.material_state='complete'
        """).bindparams(bindparam("frozen", type_=JSONB))
    rows = (
        await store.db.execute(sql, {"tenant": store.tenant_id, "frozen": frozen})
    ).mappings()
    return build_activity_snapshot(
        store.tenant_id,
        "case",
        case_id,
        policy,
        rows,
        scope_revision=context.case["scope_revision"],
    )


async def capture_activity(
    store,
    subject_type,
    subject_id,
    policy: ActivityPolicy,
    *,
    case_context: Context | None = None,
    incident_directory: dict | None = None,
) -> dict:
    """One statement, including an empty subject. No recent-directory LIMIT."""
    parent = _parent(subject_type)
    incident = subject_type == "incident"
    if incident_directory is not None and not incident:
        raise StoreError("activity_context_mismatch")
    if not isinstance(policy, ActivityPolicy):
        raise TypeError("invalid activity policy")
    if case_context is not None:
        if incident:
            raise StoreError("activity_context_mismatch")
        return await _capture_c1(store, subject_id, policy, case_context)
    sql = text(f"""
        SELECT {"NULL" if incident else "s.scope_revision"} AS scope_revision,
               l.alert_id, a.event_time, a.event_time_source, a.source_namespace,
               m.id AS material_id, m.revision, m.material_state, m.sha256, m.ocsf_json, m.detection,
               m.source_version, m.raw_json->'event_time' AS material_event_time
               {_JUDGMENTS if incident else ""}
               {", l.linked_at, l.membership_source, a.severity" if incident_directory is not None else ""}
          FROM socai2.{parent.name} s
          LEFT JOIN socai2.{subject_type}_alerts l
            ON l.tenant_id=s.tenant_id AND l.{subject_type}_id=s.id
          LEFT JOIN socai2.alerts a ON a.tenant_id=l.tenant_id AND a.id=l.alert_id
          LEFT JOIN socai2.alert_materials m
            ON m.tenant_id=a.tenant_id AND m.alert_id=a.id AND m.id=a.latest_material_id
          {_JUDGMENT_JOINS if incident else ""}
         WHERE s.tenant_id=:tenant AND s.id=:subject_id
         ORDER BY l.alert_id""")
    rows = (
        (
            await store.db.execute(
                sql, {"tenant": store.tenant_id, "subject_id": subject_id}
            )
        )
        .mappings()
        .all()
    )
    if not rows:
        raise StoreError("activity_subject_not_found", 404)
    if incident_directory is not None:
        # Selection uses the same statement as the activity index. These transient
        # rows never become additional business fields or part of its fingerprint.
        incident_directory.update((str(row["alert_id"]), row) for row in rows if row["alert_id"])
    return build_activity_snapshot(
        store.tenant_id,
        subject_type,
        subject_id,
        policy,
        rows,
        scope_revision=rows[0]["scope_revision"],
    )


def _check_snapshot(snapshot, tenant_id, subject_type, subject_id):
    if (
        snapshot["schema_version"] != SCHEMA
        or snapshot["tenant_id"] != str(tenant_id)
        or snapshot["subject_type"] != subject_type
        or snapshot["subject_id"] != str(subject_id)
        or snapshot["fingerprint"] != activity_fingerprint(snapshot)
    ):
        raise StoreError("activity_snapshot_invalid")


async def read_activity(
    store, subject_type, subject_id, artifact_id=None
) -> dict | None:
    """Read by immutable locator, or by receipt order even for equal capture times."""
    _parent(subject_type)
    query = select(
        F.c.id, F.c.content_json, F.c.sha256, F.c.size_bytes, F.c.material_state
    ).where(
        *store.where(
            F,
            F.c[subject_type + "_id"] == subject_id,
            F.c.kind == "source_snapshot",
            F.c.schema_version == SCHEMA,
            F.c.run_id.is_(None),
        )
    )
    if artifact_id is not None:
        query = query.where(F.c.id == artifact_id)
    else:
        query = query.order_by(F.c.content_json["sequence"].as_integer().desc()).limit(
            1
        )
    row = await store.one(query)
    if row is None:
        return None
    value = row["content_json"]
    if (
        not isinstance(value, dict)
        or row["material_state"] != "complete"
        or row["sha256"] != digest(value)
        or row["size_bytes"] != len(encoded(value))
        or value.get("artifact_id") != str(row["id"])
    ):
        raise StoreError("activity_snapshot_invalid")
    _check_snapshot(value, store.tenant_id, subject_type, subject_id)
    return value


async def save_activity(store, snapshot, *, now) -> UUID:
    """Serialize receipt order on its subject. Only completed work advances processing."""
    subject_type = snapshot["subject_type"]
    subject_id = UUID(snapshot["subject_id"])
    parent = _parent(subject_type)
    _check_snapshot(snapshot, store.tenant_id, subject_type, subject_id)
    lock = (
        select(parent.c.id)
        .where(*store.where(parent, parent.c.id == subject_id))
        .with_for_update()
    )
    if await store.one(lock) is None:
        raise StoreError("activity_subject_not_found", 404)
    previous = await read_activity(store, subject_type, subject_id)
    # A Case scope revision still identifies the exact receipt for a Run.
    # Its number alone cannot turn unchanged observations into a new judgment.
    if (
        previous
        and previous["fingerprint"] == snapshot["fingerprint"]
        and previous["scope_revision"] == snapshot["scope_revision"]
    ):
        return UUID(previous["artifact_id"])
    identity = uuid4()
    value = {
        **snapshot,
        "artifact_id": str(identity),
        "sequence": previous["sequence"] + 1 if previous else 1,
        "previous_artifact_id": previous["artifact_id"] if previous else None,
        # Receipt-to-receipt changes are independent of the processed decision basis.
        "delta": compare_activity(previous, snapshot),
    }
    refs = [
        reference("alert_material", member["material_id"], field["role"], path)
        for member in snapshot["members"].values()
        if member["material_id"]
        for path, field in member["fields"].items()
    ]
    size, sha = len(encoded(value)), digest(value)
    await store.db.execute(
        insert(F).values(
            tenant_id=store.tenant_id,
            id=identity,
            **{subject_type + "_id": subject_id},
            kind="source_snapshot",
            schema_version=SCHEMA,
            mime_type="application/json",
            content_json=value,
            sha256=sha,
            size_bytes=size,
            captured_at=now,
            material_state="complete",
            source_refs=refs,
            retention={
                "original_size_bytes": size,
                "retained_size_bytes": size,
                "original_sha256": sha,
                "retained_sha256": sha,
                "truncated": False,
                "reason": None,
                "omitted_paths": [],
            },
        )
    )
    return identity


async def expand_activity_member(
    store, subject_type, subject_id, artifact_id, alert_id
) -> dict:
    """Resolve selected fields from that version's original, never from the latest pointer."""
    if artifact_id is None:
        raise StoreError("activity_version_required", 422)
    snapshot = await read_activity(store, subject_type, subject_id, artifact_id)
    member = snapshot and snapshot["members"].get(str(alert_id))
    if not member or not member["material_id"]:
        raise StoreError("activity_material_not_found", 404)
    m = _MATERIAL
    row = await store.one(
        select(
            m.c.ocsf_json,
            m.c.detection,
            m.c.sha256,
            m.c.material_state,
            m.c.source_version,
            m.c.raw_json["event_time"].label("material_event_time"),
        ).where(
            *store.where(
                m,
                m.c.alert_id == alert_id,
                m.c.id == UUID(member["material_id"]),
                m.c.revision == member["revision"],
            )
        )
    )
    if (
        not row
        or row["sha256"] != member["sha256"]
        or row["material_state"] != member["material_state"]
    ):
        raise StoreError("activity_material_mismatch")
    if "source_version" in member:
        at = fusion_material_time(row)
        frozen = at.isoformat(timespec="microseconds") if at else None
        if (
            row["source_version"] != member["source_version"]
            or frozen != member["event_time"]
        ):
            raise StoreError("activity_material_mismatch")
    fields, missing = material_fields(row, ActivityPolicy(**snapshot["policy"]))
    if digest(fields) != digest(member["fields"]) or missing != member["missing_paths"]:
        raise StoreError("activity_material_mismatch")
    return {**member, "fields": fields}
