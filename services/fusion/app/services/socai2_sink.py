"""One transaction owns the native receipt, first membership and initial tasks."""
import json
import os
from pathlib import Path
from uuid import uuid5

import structlog

from app.core.operational_logging import exception_fields
from app.services import socai2_membership as membership
from app.services import socai2_projection as p
from app.services.alert_sink import AlertSink, PersistOutcome, PersistResult
from app.services.delivery_recovery import (
    MAX_SNAPSHOT_BYTES,
    DeliveryHold,
    SnapshotLookup,
    make_snapshot,
    restore_snapshot,
)
from app.services.membership_preview import MembershipPolicy
from app.services.membership_preview.identity import content_digest
from app.services.receipt_json import decoded, lake_input, model_value
from app.services.socai2_clues import CLUE_VERSION

logger = structlog.get_logger()
JSON_FIELDS = frozenset({"raw_json", "ocsf_json", "detection", "enrichment", "source_scope", "retention",
    "attributes", "correlation_basis", "content_json", "source_refs"})


async def insert(conn, table, values):
    # Both table and column names are internal constants, never request input.
    columns = list(values)
    args = [p.encoded(v) if key in JSON_FIELDS and v is not None else v for key, v in values.items()]
    sql = f"INSERT INTO socai2.{table} ({','.join(columns)}) VALUES ({','.join('$' + str(i+1) for i in range(len(args)))})"
    return await conn.fetchval(sql + " RETURNING id", *args)


async def write_clues(conn, tenant, aid, mid, objects):
    await conn.execute("""INSERT INTO socai2.clue_index_coverage
        (tenant_id,alert_id,material_id,extractor_version) VALUES ($1,$2,$3,$4)""",
        tenant, aid, mid, CLUE_VERSION)
    for obj in objects:
        await insert(conn, "clue_index", {"id": uuid5(mid, "clue:" + obj["source_path"]),
            "tenant_id": tenant, "alert_id": aid, "material_id": mid, **obj})


class Socai2AlertSink(AlertSink):
    def __init__(self, *args, analysis_policy=None, membership_policy=None, material_max_bytes=MAX_SNAPSHOT_BYTES,
                 snapshot_max_bytes=MAX_SNAPSHOT_BYTES, **kwargs):
        from app.services.socai2_analysis_tasks import load_policy
        super().__init__(*args, **kwargs)
        self.analysis_policy = analysis_policy if analysis_policy is not None else load_policy()
        self.membership_policy = (membership.load_membership_policy() if membership_policy is None
                                  else MembershipPolicy.model_validate(membership_policy))
        if any(type(v) is not int or v <= 0 for v in (material_max_bytes, snapshot_max_bytes)):
            raise ValueError("invalid_delivery_byte_budget")
        self.material_max_bytes, self.snapshot_max_bytes = material_max_bytes, snapshot_max_bytes

    async def lookup_delivery(self, alert):
        pool = await self._ensure_pool()
        if pool is None:
            raise DeliveryHold("socai2 delivery database unavailable")
        try:
            async with pool.acquire() as conn, conn.transaction(readonly=True):
                await conn.execute("SELECT set_config('app.current_tenant_id',$1,true)", str(alert.tenant_id))
                row = await conn.fetchrow("""SELECT a.id,f.content_json FROM socai2.alerts a
                    LEFT JOIN socai2.artifacts f ON f.tenant_id=a.tenant_id AND f.alert_id=a.id AND f.id=$3
                    WHERE a.tenant_id=$1 AND a.id=$2 AND a.source_namespace=$4 AND a.source_identity_key=$5""",
                    alert.tenant_id, alert.deterministic_id(), p.snapshot_id(alert.deterministic_id()),
                    p.STORE_NAMESPACE, alert.fingerprint())
                if row is None:
                    return SnapshotLookup(False)
                snapshot = decoded(row["content_json"])
                if snapshot is not None:
                    restore_snapshot(snapshot, alert, max_bytes=self.snapshot_max_bytes)
                return SnapshotLookup(True, snapshot, str(row["id"]))
        except DeliveryHold:
            raise
        except Exception as exc:
            logger.error("socai2_sink.lookup_failed", **exception_fields(), operation="lookup_delivery",
                         stage="lookup", dependency="postgres", error_code="service_unavailable")
            raise DeliveryHold("socai2 delivery lookup failed") from exc

    async def persist(self, fused, *, replay=None, delivery_snapshot=None):
        alert = replay if replay is not None else fused.alert
        if (alert.tenant_id != fused.tenant_id or alert.fingerprint() != fused.alert.fingerprint()
                or fused.id != alert.deterministic_id()):
            return PersistResult(PersistOutcome.FAILED)
        pool = await self._ensure_pool()
        if pool is None:
            return PersistResult(PersistOutcome.UNAVAILABLE, str(fused.id))
        try:
            async with pool.acquire() as conn, conn.transaction(isolation="read_committed"):
                await conn.execute("SELECT set_config('app.current_tenant_id',$1,true)", str(alert.tenant_id))
                outcome = await self._write(conn, fused, alert, delivery_snapshot)
            # Return durable only after COMMIT (including deferred checks).
            return PersistResult(outcome, str(fused.id))
        except Exception as exc:  # noqa: BLE001 -- one row failure is observable, never a durable duplicate
            logger.error("socai2_sink.persist_failed", **exception_fields(exc),
                         operation="persist_alert_and_register_tasks", stage="persist", dependency="postgres",
                         subject_type="alert", subject_id=str(fused.id), error_code="save_unconfirmed")
            return PersistResult(PersistOutcome.FAILED)

    async def persist_many(self, fused_batch):
        # Same transaction and recovery semantics as single writes; a bad item
        # rolls back its own transaction and cannot erase a preceding item.
        return [await self.persist(fused) for fused in fused_batch]

    async def _write(self, conn, fused, alert, snapshot, *, lake_engine=None):
        """Also used inside the lake receipt transaction. No caller can select an incident."""
        tenant, aid = alert.tenant_id, alert.deterministic_id()
        if bool(lake_input(alert)) != (lake_engine is not None):
            raise DeliveryHold("lake material requires the native lake receipt transaction")
        received_at = await membership.lock_ingress(conn, tenant)
        if len(p.encoded(model_value(alert)).encode("utf-8")) > self.material_max_bytes:
            raise DeliveryHold("socai2 received material exceeds delivery bound")
        if snapshot is not None:
            restored = restore_snapshot(snapshot, fused.alert, max_bytes=self.snapshot_max_bytes)
            if model_value(restored) != model_value(fused):
                raise DeliveryHold("socai2 snapshot differs from fused result")
        report = await membership.decide_locked(conn, alert, self.membership_policy, received_at)
        platform = "platform_detection" in alert.field_metadata
        if report["action"] in ("replay", "conflict"):
            if report["action"] == "conflict":
                await membership.record_conflict(conn, alert, report, received_at)
                if platform:
                    return PersistOutcome.CONFLICT
            elif platform:
                await membership.record_detection(conn, alert, report, p.snapshot_id(aid))
            return PersistOutcome.DUPLICATE

        if lake_engine is not None:
            fused = await lake_engine.process_unassigned(alert)
        if (fused is None or fused.tenant_id != tenant or fused.id != aid or fused.alert.id != aid
                or fused.alert.deterministic_id() != aid or content_digest(fused.alert) != content_digest(alert)
                or (platform and fused.alert.field_metadata.get("platform_detection")
                    != alert.field_metadata["platform_detection"])):
            raise DeliveryHold("socai2 first delivery input mismatch")
        if alert.connector_id is not None and not await conn.fetchval(
                "SELECT 1 FROM public.connectors WHERE id=$1 AND tenant_id=$2", alert.connector_id, tenant):
            raise DeliveryHold("socai2 source connector is not in tenant")

        if snapshot is not None:
            # A projected upstream delivery has its own immutable digest.
            # Its incident is never the authoritative native assignment.
            report["input_snapshot_sha256"] = snapshot["sha256"]
        fused = membership.assign(fused, report)
        now = await conn.fetchval("SELECT clock_timestamp()")
        snapshot = make_snapshot(fused, max_bytes=self.snapshot_max_bytes)
        sid, mid = p.snapshot_id(aid), p.material_id(alert)
        fields, material, refs, objects = p.project(fused, alert, sid)
        await insert(conn, "alerts", {"id": aid, "tenant_id": tenant,
            "source_namespace": p.STORE_NAMESPACE, "source_identity_key": alert.fingerprint(), **fields})
        retention = p.retained(snapshot, numeric_canonical=snapshot["version"] == 2)
        await insert(conn, "artifacts", {"id": sid, "tenant_id": tenant, "alert_id": aid,
            "kind": "source_snapshot", "schema_version": f"fusion.first-result.v{snapshot['version']}", "content_json": snapshot,
            "mime_type": "application/json", "sha256": retention["retained_sha256"],
            "size_bytes": retention["retained_size_bytes"], "captured_at": now, "material_state": "complete",
            "source_refs": [], "retention": retention})
        await insert(conn, "alert_materials", {"id": mid, "tenant_id": tenant, "alert_id": aid,
            "revision": 1, "received_at": received_at, "source_version": p.VERSION, **material})
        for ref in refs:
            identity = uuid5(mid, p.encoded([ref["source_namespace"], ref["source_event_id"], ref["relation_kind"]]))
            await insert(conn, "alert_source_refs", {"id": identity, "tenant_id": tenant, "alert_id": aid, "material_id": mid, **ref})
        for obj in objects:
            identity = uuid5(mid, p.encoded([obj["object_key"], obj["source_path"]]))
            await insert(conn, "alert_objects", {"id": identity, "tenant_id": tenant, "alert_id": aid, "material_id": mid, **obj})
        await write_clues(conn, tenant, aid, mid, p.clue_objects(alert, material, mid))
        await conn.execute("""UPDATE socai2.alerts SET
            latest_material_id=$3,source_updated_at=$4,business_updated_at=$4,row_version=row_version+1,
            first_seen_at=least(first_seen_at,$5),last_seen_at=greatest(last_seen_at,$5)
            WHERE tenant_id=$1 AND id=$2""", tenant, aid, mid, now, fields["event_time"])
        incident_id = fused.incident_id
        new_incident = report["action"] == "new_incident"
        if new_incident:
            await insert(conn, "incidents", {"id": incident_id, "tenant_id": tenant,
                "source_namespace": p.STORE_NAMESPACE, "source_incident_id": str(incident_id),
                "title": "关联事件 · " + fused.alert.title})
        link_id = uuid5(aid, "socai2.fusion.membership.v1")
        await insert(conn, "incident_alerts", {"id": link_id, "tenant_id": tenant,
            "incident_id": incident_id, "alert_id": aid, "linked_at": now, "membership_source": "fusion",
            "correlation_basis": membership.correlation(report, sid),
            "basis_version": report["rule_version"], "source_operation_id": sid})
        if new_incident:
            # Explicit file, shared database algorithm; never initialize old rows on retry.
            path = Path(os.environ["SOCAI2_SUBJECT_RISK_CONFIG_FILE"])
            if not path.is_absolute():
                raise ValueError("absolute subject risk profile required")
            policy = json.loads(path.read_text())
            await conn.fetchval("SELECT socai2.initialize_subject_risk($1,'incident',$2,$3::jsonb)",
                tenant, fused.incident_id, p.encoded(policy))
        await conn.execute("""UPDATE socai2.incidents SET business_updated_at=greatest(business_updated_at,$3),row_version=row_version+1
            WHERE tenant_id=$1 AND id=$2""", tenant, incident_id, now)
        from app.services.socai2_analysis_tasks import register_initial
        alert_task = await register_initial(conn, tenant, aid, now, self.analysis_policy)
        incident_task = None
        if new_incident:
            incident_task = await register_initial(conn, tenant, incident_id, now, self.analysis_policy, subject_type="incident")
        await membership.record_assignment(
            conn, fused, report, material_id=mid, artifact_id=sid, membership_id=link_id,
            received_at=received_at, decided_at=now, alert_task=alert_task, incident_task=incident_task,
        )
        if platform:
            await membership.record_detection(conn, alert, report, sid)
        return PersistOutcome.INSERTED
