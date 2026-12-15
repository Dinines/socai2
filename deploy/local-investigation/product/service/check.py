"""Verify the local investigation reader. Emit statuses only, never records or IDs."""

import asyncio
import json
import logging
import os
import stat
import subprocess
import sys
from ipaddress import ip_address
from pathlib import Path
from uuid import UUID

import tomllib
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import dialect
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT / "services/api"))

from app.models.socai2 import Socai2Base
from app.socai2.case_contracts import CaseQueueQuery
from app.socai2.case_service import CaseService
from app.socai2.exploration import ExplorationService
from app.socai2.exploration_contracts import ExplorationQuery
from app.socai2.exploration_state import ExplorationStateService
from app.socai2.investigation_memory_store import SCHEMA

READ_TABLES = {
    "cases",
    "case_alerts",
    "case_incidents",
    "case_assessments",
    "case_assessment_members",
    "case_assessment_sources",
    "artifacts",
    "runs",
    "run_members",
    "results",
    "alerts",
    "alert_objects",
    "incidents",
    "incident_alerts",
    "tasks",
    "task_revisions",
    "analysis_attempts",
    "alert_materials",
    "result_members",
    "response_links",
}


def require(ok, reason):
    if not ok:
        raise SystemExit(reason)


def local_reader(profile):
    def docker(*args):
        return subprocess.check_output(
            ["docker", *args],
            stderr=subprocess.DEVNULL,
            timeout=profile["command_timeout_seconds"],
            text=True,
        ).strip()

    def service(name):
        (identity,) = docker(
            "ps",
            "-q",
            "--filter",
            "label=com.docker.compose.project=" + profile["project"],
            "--filter",
            "label=com.docker.compose.service=" + name,
        ).split()
        (item,) = json.loads(docker("container", "inspect", identity))
        require(item["State"]["Running"], "station_service_not_running")
        return item, item["NetworkSettings"]["Networks"][profile["network"]]

    endpoint = docker("context", "inspect", "--format", "{{.Endpoints.docker.Host}}")
    require(
        endpoint.startswith("unix://")
        and os.getenv("DOCKER_HOST", endpoint).startswith("unix://"),
        "local_docker_required",
    )
    http, net = service(profile["http_service"])
    pg, pg_net = service(profile["postgres_service"])
    env = dict(entry.split("=", 1) for entry in http["Config"]["Env"])
    reader = make_url(env["DATABASE_URL"])
    require(
        net["NetworkID"] == pg_net["NetworkID"]
        and reader.host in pg_net["Aliases"]
        and reader.database == env["SOCAI2_SERVICE_DATABASE_NAME"]
        and reader.database
        and reader.username
        and reader.drivername == "postgresql+asyncpg",
        "reader_target_mismatch",
    )
    require(
        any(
            env.get(k, "").lower() in ("true", "1", "yes")
            for k in ("SOCAI2_CASE_API_ENABLED", "SOCAI2_PAGE_READ_ENABLED")
        ),
        "case_get_disabled",
    )
    (binding,) = pg["NetworkSettings"]["Ports"][f"{reader.port}/tcp"]
    require(ip_address(binding["HostIp"]).is_loopback, "postgres_loopback_required")
    # Do not forward host/port overrides or downgrade TLS on an unfamiliar profile.
    require(set(reader.query) == {"sslmode"}, "unsupported_reader_parameters")
    ssl = reader.query["sslmode"]
    ctx = Path(env["SOCAI2_HTTP_CONTEXT_FILE"])
    (mount,) = [
        m
        for m in http["Mounts"]
        if m["Type"] == "bind" and not m["RW"] and ctx.is_relative_to(m["Destination"])
    ]
    path = (Path(mount["Source"]) / ctx.relative_to(mount["Destination"])).resolve(
        strict=True
    )
    require(
        path.is_relative_to(ROOT / ".local")
        and stat.S_IMODE(path.stat().st_mode) == 0o600,
        "private_http_context_required",
    )
    tenant = UUID(json.loads(path.read_bytes())["tenant_id"])
    return tenant, create_async_engine(
        reader.set(host=binding["HostIp"], port=int(binding["HostPort"]), query={}),
        hide_parameters=True,
        connect_args={
            "ssl": False if ssl == "disable" else ssl,
            "timeout": profile["connect_timeout_seconds"],
            "command_timeout": profile["command_timeout_seconds"],
            "server_settings": {"default_transaction_read_only": "on"},
        },
    )


def check_columns(rows):
    def sql_type(value):
        return value.upper().replace("CHARACTER(", "CHAR(").replace(" ", "")

    actual = {
        (t, c): (sql_type(typ), nullable)
        for t, c, typ, nullable, allowed in rows
        if allowed
    }
    pg = dialect()
    for name in READ_TABLES:
        table = Socai2Base.metadata.tables["socai2." + name]
        for col in table.c:
            expected = sql_type(col.type.compile(dialect=pg)), col.nullable
            require(
                actual.get((name, col.name)) == expected,
                f"reader_column_mismatch: {name}.{col.name}",
            )


async def choose(service, tenant, url):
    async with service.transaction(tenant, readonly=True) as store:
        db = store.db
        bound = await db.scalar(
            text("""
            SELECT current_database()=:database AND current_user=:reader
                AND current_setting('app.current_tenant_id')=:tenant
                AND public.current_tenant_id()=CAST(:tenant AS uuid)
                AND current_setting('transaction_read_only')='on'
                AND current_setting('transaction_isolation')='repeatable read'
        """),
            {"database": url.database, "reader": url.username, "tenant": str(tenant)},
        )
        require(bound, "database_or_transaction_mismatch")
        print("reader_binding_read_only PASS")
        check_columns(
            await db.execute(
                text("""
            SELECT c.relname, a.attname, format_type(a.atttypid,a.atttypmod),
                   NOT a.attnotnull, has_column_privilege(c.oid,a.attname,'SELECT')
            FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid
            WHERE c.relnamespace='socai2'::regnamespace AND c.relname=ANY(:tables)
              AND a.attnum>0 AND NOT a.attisdropped
        """),
                {"tables": sorted(READ_TABLES)},
            )
        )
        print("reader_columns PASS")
        # This checks the storage contract even when there is no case to open.
        require(
            await db.scalar(
                text("""
                SELECT convalidated AND position('source_snapshot' IN pg_get_constraintdef(oid))>0
                FROM pg_constraint WHERE conrelid='socai2.artifacts'::regclass
                  AND conname='artifacts_kind_enum'
            """)
            ),
            "source_snapshot_kind_unavailable",
        )
        print("memory_storage_shape PASS")
        # Always check the tenant directly, even if the list and join are empty.
        visible = (
            await db.execute(
                text("""
            SELECT EXISTS (SELECT FROM socai2.cases WHERE tenant_id=:tenant) AS cases,
                   EXISTS (SELECT FROM socai2.artifacts WHERE tenant_id=:tenant
                     AND case_id IS NOT NULL AND run_id IS NULL
                     AND kind='source_snapshot' AND schema_version=:schema) AS memory
        """),
                {"tenant": tenant, "schema": SCHEMA},
            )
        ).one()
        # Prefer a real memory stream, then an active case with members and a
        # completed investigation. No free-text or source-specific matching.
        row = (
            await db.execute(
                text("""
            WITH available AS (
                SELECT c.id, c.business_updated_at, c.handling_status IN ('new','in_progress') AS active,
                  EXISTS (SELECT FROM socai2.artifacts f WHERE f.tenant_id=c.tenant_id
                    AND f.case_id=c.id AND f.run_id IS NULL AND f.kind='source_snapshot'
                    AND f.schema_version=:schema) AS memory,
                  EXISTS (SELECT FROM socai2.case_alerts a WHERE a.tenant_id=c.tenant_id
                    AND a.case_id=c.id) AS members,
                  EXISTS (SELECT FROM socai2.runs r WHERE r.tenant_id=c.tenant_id
                    AND r.case_id=c.id AND r.kind='baseline' AND r.state='completed') AS investigated
                FROM socai2.cases c WHERE c.tenant_id=:tenant
            )
            SELECT id, memory FROM available WHERE memory OR active
            ORDER BY memory DESC, active DESC, members DESC, investigated DESC,
                     business_updated_at DESC, id DESC LIMIT 1
        """),
                {"tenant": tenant, "schema": SCHEMA},
            )
        ).one_or_none()
        require(visible.memory == bool(row and row.memory), "memory_candidate_mismatch")
        return row, visible.cases


async def check_case(sessions, service, tenant, row):
    cid, has_memory = row
    listing = await service.read_cases(tenant, CaseQueueQuery(q=str(cid)))
    require(any(entry.case.id == cid for entry in listing.items), "case_queue_mismatch")
    detail = await service.read_case(tenant, cid)
    require(
        detail["case"].id == cid
        and detail["page_data"] == await service.read_page_data(tenant, cid),
        "case_detail_mismatch",
    )
    print("case_detail PASS")
    memory = await service.read_investigation_memory(tenant, cid)
    room = await service.read_investigation_war_room(tenant, cid)
    require(
        memory.case_id == room.case_id == cid
        and memory.sequence == room.sequence
        and bool(memory.sequence) == has_memory
        and room.counts.total == len(memory.questions)
        and [q.question_id for q in room.questions]
        == [q.question_id for q in memory.questions],
        "memory_room_mismatch",
    )
    if not has_memory:
        require(
            not room.since_sequence
            and not room.changes
            and not any(room.counts.model_dump().values())
            and not any(room.handover.model_dump().values()),
            "invalid_empty_room",
        )
        print("war_room EMPTY_PASS")
    else:
        require(memory.questions, "memory_questions_missing")
        print("war_room PASS")
    state = ExplorationStateService(sessions)
    base = await state.read_base(tenant, cid)
    saved = await state.read(tenant, cid)
    require(
        base.case_id == cid
        and (
            saved.snapshot is None
            or saved.snapshot.case_id == saved.snapshot.base.case_id == cid
        ),
        "exploration_case_mismatch",
    )
    print("exploration_base_and_snapshot_read PASS")
    page = await ExplorationService(sessions).read(tenant, cid, ExplorationQuery())
    require(
        page.scope.seed_kind == "case"
        and page.scope.case_scope_revision == detail["case"].scope_revision,
        "candidate_scope_mismatch",
    )
    print("exploration_candidates_read PASS")
    require(
        memory == await service.read_investigation_memory(tenant, cid), "memory_changed"
    )


def handoff(path, cid):
    payload = {"case_id": str(cid)}
    if not path.exists():
        with os.fdopen(
            os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w"
        ) as stream:
            json.dump(payload, stream)
            stream.write("\n")
    require(
        not path.is_symlink()
        and path.is_file()
        and stat.S_IMODE(path.stat().st_mode) == 0o600
        and json.loads(path.read_bytes()) == payload,
        "handoff_not_verified",
    )
    print("private_handoff PASS")


async def check(directory):
    require(
        directory.resolve().parent == ROOT / ".local/validation"
        and not directory.is_symlink()
        and directory.is_dir()
        and stat.S_IMODE(directory.stat().st_mode) == 0o700,
        "private_batch_required",
    )
    output = directory / "service-case.json"
    require(not output.is_symlink(), "invalid_handoff")
    tenant, engine = local_reader(tomllib.loads((HERE / "local-sf.toml").read_text()))
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    service = CaseService(sessions)
    try:
        row, visible = await choose(service, tenant, engine.url)
        page = await service.read_cases(tenant, CaseQueueQuery())
        require(
            visible == bool(page.items) == bool(page.total)
            and (page.items or page.next_cursor is None),
            "invalid_default_queue",
        )
        print(
            "default_case_queue PASS" if page.items else "default_case_queue EMPTY_PASS"
        )
        if row is None:
            require(not output.exists(), "stale_handoff")
            print("same_case BLOCKED_NO_ELIGIBLE_CASE")
            return 2
        await check_case(sessions, service, tenant, row)
        handoff(output, row.id)
        return 0
    finally:
        await engine.dispose()


if __name__ == "__main__":
    os.umask(0o077)
    logging.disable(logging.CRITICAL)
    require(len(sys.argv) == 2, "Usage: check.py PRIVATE_BATCH_DIRECTORY")
    try:
        sys.exit(asyncio.run(check(Path(sys.argv[1]))))
    except Exception as exc:  # noqa: BLE001 - never expose database or Docker errors
        # Database exceptions can contain values and credentials.
        raise SystemExit(f"service_check FAILED ({type(exc).__name__})") from None
