"""Copy explicitly selected, authenticated production subjects into the V1 investigation schema.

Authenticate the original notification and source receipt. Its alert identity
is stable. Only the native writer can select the investigation incident.
"""
import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

import asyncpg
from projection_config import load_profile

SOURCE = """
SELECT id,tenant_id,source_incident_id,snapshot
FROM socai2_ops.prod_alert_sources($1::uuid,$2::uuid,$3::boolean)
ORDER BY id
"""


class IngressError(ValueError):
    def __init__(self, code, subject=None):
        super().__init__(code)
        self.receipt = {"error": code}
        if subject is not None:
            self.receipt["subject_id"] = str(subject)


def source_delivery(row, tenant, subject, by_incident):
    from app.models.alert import RawAlert
    from app.services.delivery_recovery import restore_snapshot

    value = row["snapshot"]
    if not value:
        raise IngressError("source_alert_snapshot_unavailable", row["id"])
    try:
        snapshot = json.loads(value) if isinstance(value, str) else value
        raw = RawAlert.model_validate(snapshot["fused"]["alert"])
        fused = restore_snapshot(snapshot, raw)
    except (ValueError, KeyError, TypeError, RuntimeError) as exc:
        raise IngressError("source_snapshot_invalid", row["id"]) from exc
    if (fused.tenant_id != tenant or row["tenant_id"] != tenant or fused.id != row["id"]
            or str(fused.incident_id) != row["source_incident_id"]
            or (fused.incident_id if by_incident else fused.id) != subject):
        raise IngressError("source_identity_mismatch", subject)
    return fused, snapshot


async def sync_subject(conn, sink, tenant, subject, by_incident, *, source_prefetch, expected_incident=None,
                       incident_scopes=None):
    from app.services.alert_sink import PersistOutcome
    from app.services.socai2_projection import snapshot_id

    # A native selection retains event following, even when an old upstream
    # event happens to have the same ID. Never union the two populations.
    if by_incident and expected_incident is None and await conn.fetchval(
            "SELECT EXISTS(SELECT FROM socai2.incidents WHERE tenant_id=$1 AND id=$2)", tenant, subject):
        if incident_scopes is not None:
            incident_scopes[str(subject)] = {"kind": "native"}
        return 0
    selected = []
    found = False
    projected = 0
    async for row in conn.cursor(SOURCE, tenant, subject, by_incident, prefetch=source_prefetch):
        found = True
        fused, snapshot = source_delivery(row, tenant, subject, by_incident)
        if expected_incident is not None and fused.incident_id != expected_incident:
            raise IngressError("notification_incident_mismatch", subject)
        previous = await conn.fetchval("""
            SELECT coalesce(d.report->>'input_snapshot_sha256', f.content_json->>'sha256')
            FROM socai2.artifacts f
            LEFT JOIN socai2.membership_decisions d
              ON d.tenant_id=f.tenant_id AND d.alert_id=f.alert_id AND d.artifact_id=f.id
            WHERE f.tenant_id=$1 AND f.alert_id=$2 AND f.id=$3""", tenant, fused.id, snapshot_id(fused.id))
        if previous is not None and previous != snapshot["sha256"]:
            raise IngressError("source_identity_mismatch", fused.id)
        # Never compare the upstream digest to a freshly assigned native
        # incident. Pre-142 deliveries used the upstream snapshot verbatim.
        outcome = await sink._write(conn, fused, fused.alert, snapshot)
        if outcome not in (PersistOutcome.INSERTED, PersistOutcome.DUPLICATE):
            raise IngressError("ingress_unavailable")
        projected += int(outcome is PersistOutcome.INSERTED)
        if by_incident:
            selected.append(str(fused.id))
    if not found:
        if by_incident or expected_incident is not None:
            raise IngressError("source_subject_absent", subject)
        # The native V1 writer may already own a subject without a public row.
        if not await conn.fetchval("SELECT EXISTS(SELECT FROM socai2.alerts WHERE tenant_id=$1 AND id=$2)",
                                   tenant, subject):
            raise IngressError("source_subject_absent", subject)
    if by_incident and incident_scopes is not None:
        # Scope is the authenticated upstream selection, never all members
        # of whatever native incidents the writer happened to choose.
        incident_scopes[str(subject)] = {"kind": "upstream", "alert_ids": list(dict.fromkeys(selected))}
    return projected


def database_url():
    dsn = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://", 1)
    parsed = urlsplit(dsn)
    if (parsed.scheme, parsed.path, parsed.username, parsed.hostname, parsed.port) != (
            "postgresql", "/" + os.environ["SOCAI2_SERVICE_DATABASE_NAME"], os.environ["SOCAI2_PROCESSING_INGRESS_ROLE"],
            os.environ["SOCAI2_PROCESSING_DB_HOST"], int(os.environ["SOCAI2_PROCESSING_DB_PORT"])):
        raise IngressError("invalid_ingress_database")
    return dsn


async def check_identity(conn, tenant):
    await conn.execute("SELECT set_config('app.current_tenant_id',$1,true)", str(tenant))
    ready = await conn.fetchval("""
        SELECT current_database()=$3 AND current_user=$1 AND public.current_tenant_id()=$2::uuid
         AND NOT (rolsuper OR rolcreatedb OR rolcreaterole OR rolbypassrls OR rolreplication)
         AND row_security_active('socai2.alerts'::regclass)
         AND has_function_privilege('socai2_ops.prod_alert_sources(uuid,uuid,boolean)','EXECUTE')
        FROM pg_catalog.pg_roles WHERE rolname=current_user""", os.environ["SOCAI2_PROCESSING_INGRESS_ROLE"], tenant,
        os.environ["SOCAI2_SERVICE_DATABASE_NAME"])
    if ready is not True:
        raise IngressError("invalid_ingress_database")


async def project(tenant, alerts, incidents, *, config, expected_incident=None):
    from app.services.socai2_analysis_tasks import load_policy
    from app.services.socai2_sink import Socai2AlertSink

    dsn = database_url()
    conn = await asyncpg.connect(dsn, timeout=config["connect_timeout_seconds"], command_timeout=config["command_timeout_seconds"])
    try:
        # All requested members are visible together, or the transaction rolls back.
        async with conn.transaction():
            await check_identity(conn, tenant)
            await conn.execute("SELECT set_config('lock_timeout',$1,true)", str(config["lock_timeout_ms"]) + "ms")
            await conn.execute("SELECT pg_advisory_xact_lock(hashtext('socai2 production snapshot ingest'),hashtext($1))",
                               str(tenant))
            projected = 0
            incident_scopes = {}
            sink = Socai2AlertSink(dsn, analysis_policy=load_policy(config["analysis_policy_file"]))
            for by_incident, ids in ((False, alerts), (True, incidents)):
                for subject in sorted(set(ids)):
                    projected += await sync_subject(conn, sink, tenant, subject, by_incident,
                        source_prefetch=config["source_prefetch"], expected_incident=expected_incident,
                        incident_scopes=incident_scopes)
    finally:
        await conn.close()
    return {"status": "ready", "source": os.environ["SOCAI2_SERVICE_DATABASE_NAME"], "alert_ids_requested": len(set(alerts)),
            "incident_ids_requested": len(set(incidents)), "projected": projected,
            "tenant_id": str(tenant), "incident_scopes": incident_scopes}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--tenant", type=UUID, required=True)
    parser.add_argument("--alert-id", action="append", type=UUID, default=[])
    parser.add_argument("--incident-id", action="append", type=UUID, default=[])
    args = parser.parse_args()
    if not args.alert_id and not args.incident_id:
        parser.error("select one or more alerts or incidents")
    config = load_profile(args.profile)
    if not Path(config["source_pythonpath"]).is_dir():
        raise IngressError("source_runtime_unavailable")
    sys.path.insert(0, config["source_pythonpath"])
    try:
        response = asyncio.run(project(args.tenant, args.alert_id, args.incident_id, config=config))
    except IngressError as exc:
        print(json.dumps(exc.receipt))
        return 1
    except Exception:  # noqa: BLE001 -- never expose connection strings, queries or source data
        print(json.dumps({"error": "ingress_unavailable"}))
        return 1
    print(json.dumps(response))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
