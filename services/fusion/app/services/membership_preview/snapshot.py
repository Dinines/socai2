"""Read committed Fusion facts once, without taking locks or consulting Redis."""

import json
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import UUID

from app.models.alert import RawAlert
from app.services import socai2_projection as projection
from app.services.delivery_recovery import DeliveryHold, restore_snapshot
from app.services.receipt_json import decoded, encoded, lake_input

from .identity import content_digest, freeze, identity_issue, thaw


@dataclass(frozen=True)
class Member:
    # JSON text keeps nested evidence independent of both caller and report mutations.
    reference: str = field(repr=False)
    material: str | None = field(repr=False)
    issues: tuple[str, ...]


@dataclass(frozen=True)
class Candidate:
    incident_id: UUID
    row_version: int
    handling_status: str
    resolved_at: datetime | None
    source_namespace: str
    members: tuple[Member, ...]
    blocked: bool


@dataclass(frozen=True)
class Snapshot:
    incoming: str = field(repr=False)
    received_at: datetime
    original: str | None = field(repr=False)
    candidates: tuple[Candidate, ...]
    issues: tuple[str, ...]
    candidate_count: int | None


def _read_material(row, key):
    if not row[key]:
        return None, None, "missing"
    doc = decoded(row[key])
    ref = {k: doc[k] for k in ("id", "revision", "received_at", "source_version", "material_state", "sha256")}
    if doc["material_state"] != "complete" or doc["retention"].get("truncated") is not False:
        return ref, None, "incomplete"
    if doc["source_version"] != projection.VERSION:
        return ref, None, "unsupported_version"
    try:
        raw = doc["raw_json"]
        alert = thaw(encoded(raw))
        if not lake_input(alert):
            doc = json.loads(row[key])
        content = {k: doc[k] for k in ("raw_text", "raw_json", "ocsf_json", "detection", "enrichment", "source_scope")}
        if (
            raw.keys() != RawAlert.model_fields.keys()
            or projection.digest(content) != doc["sha256"]
            or projection.retained(content) != doc["retention"]
            or str(projection.material_id(alert)) != doc["id"]
        ):
            return ref, None, "integrity_unproven"
        if (
            alert.tenant_id != row["tenant_id"]
            or alert.deterministic_id() != row["alert_id"]
            or alert.fingerprint() != row["source_identity_key"]
            or row["source_namespace"] != projection.STORE_NAMESPACE
            or row["source_alert_id"] != raw["source_alert_id"]
            or alert.connector_id != row["connector_id"]
            or alert.connector_type != row["connector_type"]
        ):
            return ref, None, "identity_mismatch"
        if issue := identity_issue(alert):
            return ref, None, issue
        return ref, alert, None
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
        return ref, None, "invalid"


def _member_ref(row, current):
    return {
        "alert_id": str(row["alert_id"]),
        "alert_version": row["alert_version"],
        "source_namespace": row["source_namespace"],
        "source_identity_key": row["source_identity_key"],
        "latest_material_id": str(row["latest_material_id"]) if row["latest_material_id"] else None,
        "current_material": current,
        "membership": json.loads(row["membership"]) if row["membership"] else None,
    }


def _original(row, alert, artifact, receipt):
    first, original, first_issue = _read_material(row, "first_material")
    current, _, current_issue = _read_material(row, "current_material")
    ref = _member_ref(row, current)
    ref.update(
        first_material=first,
        first_decision=None,
        first_content_digest=content_digest(original) if original else None,
        current_incident_id=ref["membership"]["incident_id"] if ref["membership"] else None,
        receipt=receipt,
    )
    issues = []
    if first_issue:
        issues.append("first_material_" + first_issue)
    if current_issue:
        issues.append("current_material_" + current_issue)
    if not ref["membership"]:
        issues.append("current_membership_missing")
    if row["alert_id"] != alert.deterministic_id() or row["source_identity_key"] != alert.fingerprint():
        issues.append("stored_identity_mismatch")
    if original and lake_input(original):
        lake = lake_input(original)
        if (
            not receipt
            or receipt["source_subject_id"] != lake["source_subject_id"]
            or receipt["source_event_id"] != lake["source_event_id"]
            or receipt["source_version"] != lake["lake_ref"]["source_version"]
            or receipt["lake_database"] != lake["lake_database"]
            or receipt["source_namespace"] != lake["lake_ref"]["source_namespace"]
            or receipt["alert_id"] != ref["alert_id"]
            or receipt["material_id"] != first["id"]
        ):
            issues.append("lake_receipt_unproven")
    elif receipt:
        issues.append("unexpected_lake_receipt")
    if not artifact:
        issues.append("first_result_missing")
    else:
        try:
            body = decoded(artifact["content_json"])
            if (
                artifact["material_state"] != "complete"
                or artifact["schema_version"] != f"fusion.first-result.v{body['version']}"
                or projection.retained(body, numeric_canonical=body["version"] == 2)["retained_sha256"]
                != artifact["sha256"]
            ):
                raise ValueError("invalid_first_result")
            fused = restore_snapshot(body, original or alert, max_bytes=artifact["size_bytes"])
            if original and content_digest(fused.alert) != content_digest(original):
                issues.append("first_result_material_mismatch")
            ref["first_decision"] = {
                "artifact_id": str(artifact["id"]),
                "schema_version": artifact["schema_version"],
                "incident_id": str(fused.incident_id),
                "decision": fused.fusion_decision.value,
                # Retain only stored rule facts. A missing basis stays unknown.
                "correlation_basis": json.loads(artifact["content_json"])["fused"].get("correlation_basis"),
            }
        except (DeliveryHold, ValueError, TypeError, KeyError):
            issues.append("first_result_unproven")
    ref["issues"] = issues
    return encoded(ref)


_MEMBER_COLUMNS = """
    a.tenant_id, a.id AS alert_id, a.row_version AS alert_version,
    a.source_namespace, a.source_identity_key, a.source_alert_id, a.connector_id,
    a.connector_type, a.latest_material_id, to_jsonb(l)::text AS membership,
    to_jsonb(m)::text AS current_material
"""
_CURRENT_JOIN = """
    LEFT JOIN socai2.alert_materials m
      ON m.tenant_id=a.tenant_id AND m.alert_id=a.id AND m.id=a.latest_material_id
"""


async def _lookup_original(conn, alert):
    tenant, aid = alert.tenant_id, alert.deterministic_id()
    receipt = None
    if lake_input(alert) and await conn.fetchval("SELECT to_regclass('socai2.lake_alert_receipts') IS NOT NULL"):
        raw = await conn.fetchval(
            """SELECT to_jsonb(r)::text FROM socai2.lake_alert_receipts r
               WHERE r.tenant_id=$1 AND r.source_subject_id=$2""",
            tenant,
            alert.source_alert_id,
        )
        receipt = json.loads(raw) if raw else None
    rows = await conn.fetch(
        f"""SELECT {_MEMBER_COLUMNS}, to_jsonb(f)::text AS first_material
            FROM socai2.alerts a
            LEFT JOIN socai2.incident_alerts l ON l.tenant_id=a.tenant_id AND l.alert_id=a.id
            {_CURRENT_JOIN}
            LEFT JOIN socai2.alert_materials f ON f.tenant_id=a.tenant_id AND f.alert_id=a.id AND f.revision=1
            WHERE a.tenant_id=$1 AND (a.id=$2 OR (a.source_namespace=$3 AND a.source_identity_key=$4)
                  OR a.id=$5)""",
        tenant,
        aid,
        projection.STORE_NAMESPACE,
        alert.fingerprint(),
        UUID(receipt["alert_id"]) if receipt else None,
    )
    if len(rows) != 1:
        if rows or receipt:
            return encoded({"issues": ["ambiguous_or_missing_saved_identity"], "receipt": receipt})
        return None
    saved = rows[0]["alert_id"]
    artifact = await conn.fetchrow(
        """SELECT id, schema_version, content_json::text, material_state, sha256, size_bytes
           FROM socai2.artifacts
           WHERE tenant_id=$1 AND alert_id=$2 AND id=$3 AND kind='source_snapshot'""",
        tenant,
        saved,
        projection.snapshot_id(saved),
    )
    return _original(rows[0], alert, artifact, receipt)


async def _candidates(conn, tenant, blocked, limit):
    # Apply an optional bound to incidents, never to a flattened join of members.
    incidents = await conn.fetch(
        """SELECT id, row_version, handling_status, resolved_at, source_namespace,
                  count(*) OVER () AS total
           FROM socai2.incidents WHERE tenant_id=$1 ORDER BY id LIMIT $2""",
        tenant,
        limit,
    )
    members = defaultdict(list)
    rows = await conn.fetch(
        f"""SELECT l.incident_id, {_MEMBER_COLUMNS}
            FROM socai2.incident_alerts l
            JOIN socai2.alerts a ON a.tenant_id=l.tenant_id AND a.id=l.alert_id
            {_CURRENT_JOIN}
            WHERE l.tenant_id=$1 AND l.incident_id=ANY($2::uuid[])
            ORDER BY l.incident_id,l.alert_id""",
        tenant,
        [i["id"] for i in incidents],
    )
    for row in rows:
        current, alert, issue = _read_material(row, "current_material")
        members[row["incident_id"]].append(
            Member(
                encoded(_member_ref(row, current)),
                freeze(alert) if alert else None,
                ("current_material_" + issue,) if issue else (),
            )
        )
    candidates = tuple(
        Candidate(
            i["id"],
            i["row_version"],
            i["handling_status"],
            i["resolved_at"],
            i["source_namespace"],
            tuple(members[i["id"]]),
            i["id"] in blocked,
        )
        for i in incidents
    )
    return candidates, incidents[0]["total"] if incidents else 0


async def capture_snapshot(
    conn, alert: RawAlert, *, received_at: datetime, blocked_incident_ids=(), candidate_limit: int | None = None
) -> Snapshot:
    """Caller supplies an asyncpg connection and the actual receipt clock.

    An enclosing transaction is allowed only when it is already read-only
    with a stable snapshot. Never silently weaken either guarantee.
    """
    if not isinstance(received_at, datetime) or received_at.utcoffset() is None:
        raise ValueError("aware_receipt_time_required")
    if candidate_limit is not None and (type(candidate_limit) is not int or candidate_limit < 1):
        raise ValueError("invalid_candidate_limit")
    incoming = freeze(alert)
    alert = thaw(incoming)
    blocked = frozenset(UUID(str(i)) for i in blocked_incident_ids)
    received_at = received_at.astimezone(UTC)
    nested = conn.is_in_transaction()
    async with conn.transaction() if nested else conn.transaction(isolation="repeatable_read", readonly=True):
        previous = await conn.fetchval("SELECT current_setting('app.current_tenant_id', true)")
        if previous and UUID(previous) != alert.tenant_id:
            raise ValueError("tenant_scope_mismatch")
        if nested and not await conn.fetchval(
            """SELECT current_setting('transaction_read_only')='on'
               AND current_setting('transaction_isolation') IN ('repeatable read','serializable')"""
        ):
            raise ValueError("stable_read_only_transaction_required")
        if issue := identity_issue(alert):
            return Snapshot(incoming, received_at, None, (), (issue,), None)
        if not previous:
            await conn.fetchval("SELECT set_config('app.current_tenant_id',$1,true)", str(alert.tenant_id))
        original = await _lookup_original(conn, alert)
        if original is not None:
            result = Snapshot(incoming, received_at, original, (), (), None)
        else:
            candidates, count = await _candidates(conn, alert.tenant_id, blocked, candidate_limit)
            issues = ("candidate_limit",) if count != len(candidates) else ()
            result = Snapshot(incoming, received_at, None, candidates, issues, count)
        if nested and not previous:
            await conn.fetchval("SELECT set_config('app.current_tenant_id',$1,true)", previous)
        return result
