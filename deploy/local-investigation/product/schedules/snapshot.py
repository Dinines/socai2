"""Read only. Sent to the selected local dispatcher, never imported by the worker."""

import asyncio
import hashlib
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

from sqlalchemy import text


def stamp(value):
    return value.astimezone(UTC).isoformat() if value is not None else None


# Eligibility follows AnalysisTaskStore.automatic_status. The scanner visits even
# stopped subjects: a change of material or capacity may lift the stop.
SUBJECTS = """
WITH registered AS (
 SELECT s.*, coalesce(i.created_at,c.created_at) AS created,
        coalesce(i.handling_status,c.handling_status) AS handling
   FROM socai2.analysis_subject_state s
   LEFT JOIN socai2.incidents i ON s.subject_type='incident'
     AND i.tenant_id=s.tenant_id AND i.id=s.subject_id
   LEFT JOIN socai2.cases c ON s.subject_type='case'
     AND c.tenant_id=s.tenant_id AND c.id=s.subject_id
  WHERE s.tenant_id=:tenant AND s.subject_type IN ('incident','case')
), classified AS (
 SELECT *, CASE WHEN created IS NULL THEN 'missing'
   WHEN handling='resolved' THEN 'closed'
   WHEN now() >= coalesce(last_normal_completed_at,created)
       + make_interval(secs=>:window) THEN 'expired'
   WHEN automatic_stop_reason IS NOT NULL THEN 'stopped'
   ELSE 'eligible' END AS gate FROM registered
)
SELECT gate,count(*) AS total, count(*) FILTER(WHERE next_check_at<=now()) AS due,
       min(next_check_at) AS earliest, max(last_normal_completed_at) AS last_normal
  FROM classified WHERE subject_type=:subject GROUP BY gate
"""
TASKS = """
SELECT max(submitted_at) AS last_submitted_at,
       max(submitted_at) FILTER (WHERE source='periodic') AS last_periodic_submit_at,
       max(ended_at) FILTER (WHERE state='skipped' AND reason_code='no_changes')
         AS last_no_changes_at,
       count(*) FILTER (WHERE state='skipped' AND reason_code='no_changes') AS no_changes,
       count(*) FILTER (WHERE state='accepted') AS accepted,
       count(*) FILTER (WHERE state='running') AS running,
       count(*) FILTER (WHERE state='waiting' AND next_retry_at IS NULL) AS waiting,
       count(*) FILTER (WHERE state='waiting' AND next_retry_at IS NOT NULL) AS retry_waiting,
       count(*) FILTER (WHERE state='waiting' AND next_retry_at<=now()) AS retry_due,
       min(next_retry_at) FILTER (WHERE state='waiting') AS next_retry_at
  FROM socai2.analysis_tasks WHERE tenant_id=:tenant AND subject_type=:subject
"""
ATTEMPTS = """
WITH ended AS (
 SELECT coalesce(a.local_ended_at,a.interruption_observed_at) AS at,
        CASE WHEN a.local_state='interrupted' THEN 'interrupted'
          WHEN a.outcome='completed' AND t.state='skipped' THEN 'skipped'
          WHEN a.outcome IN ('completed','failed','unknown') THEN a.outcome
          ELSE 'unknown' END AS result,
        t.source='periodic' AS periodic, a.attempt_no>1 AS retry
   FROM socai2.analysis_attempts a JOIN socai2.analysis_tasks t
     ON a.tenant_id=t.tenant_id AND a.task_id=t.id
  WHERE a.tenant_id=:tenant AND a.subject_type=:subject AND a.local_state!='running'
)
SELECT result,max(at) AS latest, max(at) FILTER (WHERE periodic) AS periodic_at,
       max(at) FILTER (WHERE retry) AS retry_at FROM ended GROUP BY result
"""


def latest(rows, key):
    at = max((r[key] for r in rows if r[key]), default=None)
    results = sorted(r["result"] for r in rows if at and r[key] == at)
    return {"at": stamp(at), "outcomes": results}


async def business(db, tenant, policy):
    """Tenant totals only. No task body, subject identifier, evidence or credential."""
    verified = await db.scalar(
        text("""
        SELECT current_setting('transaction_read_only')='on'
            AND current_setting('transaction_isolation')='repeatable read'
            AND public.current_tenant_id()=CAST(:tenant AS uuid)
    """),
        {"tenant": tenant},
    )
    if not verified:
        raise ValueError("unverified scope")
    result = {}
    for subject in ("alert", "incident", "case"):
        args = {"tenant": tenant, "subject": subject, "window": policy.automatic_window_seconds}
        tasks = (await db.execute(text(TASKS), args)).mappings().one()
        attempts = (await db.execute(text(ATTEMPTS), args)).mappings().all()
        row = {k: stamp(v) if isinstance(v, datetime) else v for k, v in tasks.items()}
        row.update(
            last_attempt=latest(attempts, "latest"),
            last_retry_attempt=latest(attempts, "retry_at"),
            last_failure_at=stamp(next((v["latest"] for v in attempts if v["result"] == "failed"), None)),
            last_unknown_at=stamp(
                max(
                    (
                        v["latest"]
                        for v in attempts
                        if v["result"] in {"unknown", "interrupted"} and v["latest"]
                    ),
                    default=None,
                )
            ),
        )
        if subject != "alert":
            groups = (await db.execute(text(SUBJECTS), args)).mappings().all()
            eligible = next((g for g in groups if g["gate"] == "eligible"), {})
            row.update(
                interval_seconds=getattr(policy, subject + "_check_interval_seconds"),
                automatic_window_seconds=policy.automatic_window_seconds,
                registered=sum(g["total"] for g in groups),
                eligible=eligible.get("total", 0),
                due=sum(g["due"] for g in groups),
                eligible_due=eligible.get("due", 0),
                gates={g["gate"]: g["total"] for g in groups},
                next_due_at=stamp(min((g["earliest"] for g in groups if g["earliest"]), default=None)),
                next_eligible_at=stamp(eligible.get("earliest")),
                last_normal_at=stamp(
                    max((g["last_normal"] for g in groups if g["last_normal"]), default=None)
                ),
                last_checked_at=None,
                last_periodic_attempt=latest(attempts, "periodic_at"),
            )
        result[subject] = row
    return result


def process(profile, path):
    expected = ["-m", "app.socai2.analysis_dispatch_runtime", "--profile", path]
    matches = []
    for item in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            args = os.fsdecode(item.read_bytes()).rstrip("\0").split("\0")
            if args[-4:] == expected and item.parent.joinpath("exe").samefile("/proc/self/exe"):
                matches.append(item.parent)
        except OSError:
            continue
    if len(matches) != 1:
        raise ValueError("dispatcher process mismatch")
    (proc,) = matches
    sockets, locked = set(), False
    for fd in (proc / "fd").iterdir():
        try:
            target = os.readlink(fd)
            if target == profile["dispatch"]["lock_file"]:
                info = (proc / "fdinfo" / fd.name).read_text()
                locked = any("FLOCK" in line and "WRITE" in line for line in info.splitlines())
            if target.startswith("socket:["):
                sockets.add(target[8:-1])
        except OSError:
            continue
    pg_port = urlsplit(Path(profile["database_url_file"]).read_text().strip()).port
    ports = []
    for family in ("tcp", "tcp6"):
        source = proc / "net" / family
        if source.exists():
            for line in source.read_text().splitlines()[1:]:
                cols = line.split()
                if cols[9] in sockets and cols[3] == "01" and int(cols[2].split(":")[-1], 16) == pg_port:
                    ports.append(int(cols[1].split(":")[-1], 16))
    return proc, locked, ports


def incident_receipt(profile, proc, boot):
    """Only this executor currently logs a distinct successful scan event."""
    try:
        cfg = json.loads(Path(profile["logging_profile_file"]).read_bytes())
        log = Path(cfg["directory"]) / f"{cfg['service']}.{cfg['instance']}.{proc.name}.jsonl"
        with log.open("rb") as stream:
            stream.seek(max(0, os.fstat(stream.fileno()).st_size - 262144))
            lines = stream.readlines()
        for raw in reversed(lines):
            if b'"incident_periodic_check"' not in raw:
                continue
            event = json.loads(raw)
            when = datetime.fromisoformat(event["timestamp"])
            if (
                event["message"] == "incident_periodic_check"
                and event["module"] == "app.socai2.analysis_incident_executor"
                and event["process"] == int(proc.name)
                and when.timestamp() >= boot
            ):
                return stamp(when)
    except (KeyError, ValueError, OSError, TypeError):
        pass
    return None


async def snapshot(path, boot):
    from app.socai2.analysis_dispatch_runtime import load_profile
    from app.socai2.analysis_task_policy import AnalysisTaskPolicy
    from app.socai2.analysis_tasks import AnalysisTaskService
    from app.socai2.baseline_store import StoreError
    from redis import Redis, RedisError
    from sqlalchemy.exc import SQLAlchemyError
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    p = load_profile(path)
    proc, locked, ports = process(p, path)
    lifecycle = Path(p["lifecycle_policy_file"])
    policy = AnalysisTaskPolicy(**json.loads(lifecycle.read_bytes()))
    d = p["dispatch"]
    paths = [Path(path), lifecycle]
    runtime = {
        "enabled": p["enabled"],
        "locked": locked,
        "interval_seconds": d["poll_interval_seconds"],
        "config_unchanged": all(f.stat().st_mtime <= boot for f in paths),
        "redis": False,
        "postgres": False,
        "last_connection_activity_at": None,
        "receipts_pending": None,
        "last_checked_at": None,
        "next_due_at": None,
    }
    out = {
        "runtime": runtime,
        "tasks": {},
        "retry_limit": policy.retry_limit,
        "retry_delay_seconds": policy.retry_delay_seconds,
        "mounts": [hashlib.sha256(f.read_bytes()).hexdigest() for f in paths],
    }
    receipts = Path(d["receipt_directory"])
    if receipts.is_dir():
        runtime["receipts_pending"] = sum(f.suffix in {".json", ".tmp"} for f in receipts.iterdir())
    try:
        with Redis.from_url(
            Path(p["redis_url_file"]).read_text().strip(),
            socket_timeout=p["redis_socket_timeout_seconds"],
            socket_connect_timeout=p["redis_connect_timeout_seconds"],
        ) as redis:
            runtime["redis"] = bool(redis.ping())
    except (RedisError, OSError, ValueError):
        runtime["redis"] = False
    engine = create_async_engine(
        Path(p["database_url_file"]).read_text().strip(),
        hide_parameters=True,
        connect_args=p["database_connect_args"],
    )
    try:
        tenant = UUID(p["tenant_id"])
        service = AnalysisTaskService(async_sessionmaker(engine, expire_on_commit=False), policy)
        async with service.transaction(tenant, readonly=True) as store:
            seen = await store.db.scalar(
                text("""
                SELECT max(state_change) FROM pg_stat_activity
                 WHERE datname=current_database() AND usename=current_user
                   AND client_addr=inet_client_addr() AND pid<>pg_backend_pid()
                   AND client_port=ANY(CAST(:ports AS int[]))
            """),
                {"ports": ports},
            )
            out["tasks"] = await business(store.db, tenant, policy)
            runtime["last_connection_activity_at"] = stamp(seen)
            runtime["postgres"] = True
            out["tasks"]["incident"]["last_checked_at"] = incident_receipt(p, proc, boot)
    except (SQLAlchemyError, StoreError, OSError, ValueError):
        out["tasks"] = {}
    finally:
        await engine.dispose()
    return out


if __name__ == "__main__":
    print(json.dumps(asyncio.run(snapshot(sys.argv[1], float(sys.argv[2])))))
