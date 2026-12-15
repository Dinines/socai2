"""One optional job on the existing dispatcher. The local command only edits control state."""

import asyncio
import fcntl
import hashlib
import json
import os
from contextlib import ExitStack, contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

ENV = "SOCAI2_INVESTIGATION_HISTORY_SCHEDULE"
ACTIONS = ("status", "check", "run-now", "enable", "disable", "interval")
READOUT = (
    "enabled",
    "interval_seconds",
    "state",
    "reason",
    "pending",
    "last_checked_at",
    "last_run_at",
    "next_due_at",
    "counts",
    "last_result",
)


def config(path):
    file = Path(path)
    if not file.is_absolute():
        raise ValueError("absolute schedule required")
    raw = file.read_bytes()
    cfg = json.loads(raw)
    directory = Path(cfg["state_directory"])
    if (
        not directory.is_absolute()
        or not directory.is_dir()
        or directory.is_symlink()
        or type(cfg["enabled"]) is not bool
        or not all(
            type(cfg[key]) is int and cfg[key] > 0
            for key in ("interval_seconds", "timeout_seconds")
        )
    ):
        raise ValueError("schedule unavailable")
    return cfg, directory, hashlib.sha256(raw).hexdigest()


@contextmanager
def exclusive(path, *, create=False):
    """Lock the mounted file itself. A second writer cannot enter."""
    with Path(path).open("a" if create else "rb") as fd:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def save(path, value):
    """Commit either the complete old generation or the complete new one."""
    tmp = path.with_name(uuid4().hex + ".tmp")
    with tmp.open("xb") as out:
        os.fchmod(out.fileno(), 0o600)
        out.write(json.dumps(value, allow_nan=False).encode())
        out.flush()
        os.fsync(out.fileno())
    tmp.replace(path)
    directory = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def read(directory, binding):
    doc = json.loads((directory / "status.json").read_bytes())
    if doc["schedule_sha256"] != binding:
        raise ValueError("schedule changed")
    return doc


def due(doc, now):
    return (
        (now + timedelta(seconds=doc["interval_seconds"])).isoformat()
        if doc["enabled"] and not doc["intent"]
        else None
    )


def running(directory):
    try:
        with (directory / "owner.lock").open("rb") as fd:
            # A simultaneous status reader must not masquerade as an active owner.
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
            return False
    except BlockingIOError:
        return True


def display(doc, *, online, now):
    view = {key: doc[key] for key in READOUT}
    if doc["intent"] and (not online or doc["state"] != "running"):
        view.update(state="unknown", reason="write_unconfirmed", next_due_at=None)
    elif not online:
        view.update(state="unavailable", reason="dispatcher_offline", next_due_at=None)
    elif (
        doc["state"] not in {"running", "waiting"}
        and not doc["pending"]
        and doc["enabled"]
        and datetime.fromisoformat(doc["next_due_at"]) <= now
    ):
        view.update(state="due", reason=None)
    actions = ["status"]
    if online and not doc["intent"] and doc["state"] != "running":
        actions += ["disable" if doc["enabled"] else "enable", "interval"]
        if not doc["pending"]:
            actions += ["check", "run-now"]
    return {
        **view,
        "available": online and view["state"] != "unknown",
        "actions": actions,
    }


def control(path, action="status", *, seconds=None, now=None):
    """No vector, PG or model calls. Never start a second scheduler."""
    now = now or datetime.now(UTC)
    if (
        action not in ACTIONS
        or (action == "interval" and (type(seconds) is not int or seconds <= 0))
        or (action != "interval" and seconds is not None)
    ):
        raise ValueError("invalid control")
    try:
        _, directory, binding = config(path)
        doc = read(directory, binding)
        view = display(doc, online=running(directory), now=now)
    except (KeyError, OSError, ValueError, TypeError):
        view = {
            **dict.fromkeys(READOUT),
            "available": False,
            "state": "unconfigured",
            "reason": "schedule_not_loaded",
            "actions": ["status"],
        }
    if action == "status":
        return view
    if action not in view["actions"]:
        return {**view, "accepted": False}
    try:
        with exclusive(directory / "command.lock"):
            doc = read(directory, binding)
            view = display(doc, online=running(directory), now=now)
            if action not in view["actions"]:
                return {**view, "accepted": False}
            if action in {"check", "run-now"}:
                doc.update(pending=action, state="queued", reason=None)
            else:
                if action == "interval":
                    doc["interval_seconds"] = seconds
                else:
                    doc["enabled"] = action == "enable"
                doc["next_due_at"] = due(doc, now)
                if not doc["pending"]:
                    doc.update(
                        state="idle" if doc["enabled"] else "paused", reason=None
                    )
            save(directory / "status.json", doc)
            return {**display(doc, online=True, now=now), "accepted": True}
    except BlockingIOError:
        return {**view, "accepted": False, "reason": "busy"}


class Deferred(Exception):
    """A normal dispatch got priority after this job started."""


class Schedule:
    def __init__(self, path, clock, job, idle):
        self.path, self.clock, self.job, self.idle = path, clock, job, idle
        self.cfg, self.directory, self.binding = config(path)
        self.file = self.directory / "status.json"
        self.worker = None
        with ExitStack() as locks:
            locks.enter_context(exclusive(self.directory / "owner.lock", create=True))
            locks.enter_context(exclusive(job.profile_path))
            job.validate(self.cfg)
            with exclusive(self.directory / "command.lock", create=True):
                if self.file.exists():
                    doc = read(self.directory, self.binding)
                    if doc["intent"]:
                        doc.update(
                            state="unknown",
                            reason="write_unconfirmed",
                            next_due_at=None,
                        )
                    elif doc["state"] == "running":
                        doc.update(
                            state="failed",
                            reason="interrupted_before_write",
                            pending=None,
                        )
                        doc["next_due_at"] = due(doc, self.clock())
                else:
                    doc = {
                        **dict.fromkeys(READOUT),
                        "schedule_sha256": self.binding,
                        "enabled": self.cfg["enabled"],
                        "interval_seconds": self.cfg["interval_seconds"],
                        "state": "idle" if self.cfg["enabled"] else "paused",
                        "active": None,
                        "intent": None,
                    }
                    doc["next_due_at"] = due(doc, self.clock())
                save(self.file, doc)
            self.locks = locks.pop_all()

    def poll(self):
        if self.worker and not self.worker.done():
            return "running"
        try:
            if self.worker:
                task, self.worker = self.worker, None
                task.result()
            doc = read(self.directory, self.binding)
            if doc["intent"]:
                return "unknown"
            if not doc["pending"] and (
                not doc["enabled"]
                or self.clock() < datetime.fromisoformat(doc["next_due_at"])
            ):
                return "idle"
            if not self.idle():
                if doc["state"] != "waiting":
                    with exclusive(self.directory / "command.lock"):
                        doc = read(self.directory, self.binding)
                        if doc["pending"] or doc["enabled"]:
                            doc.update(state="waiting", reason="business_busy")
                            save(self.file, doc)
                return "waiting"
            self.worker = asyncio.create_task(
                self._execute(), name="alert-reference-maintenance"
            )
            return "scheduled"
        except Exception:  # noqa: BLE001 - optional maintenance must never stop normal queue ownership.
            return "unavailable"

    async def _execute(self):
        with exclusive(self.directory / "command.lock"):
            doc = read(self.directory, self.binding)
            if doc["intent"] or not self.idle():
                return
            action = doc["pending"]
            if not action:
                if not doc["enabled"] or self.clock() < datetime.fromisoformat(
                    doc["next_due_at"]
                ):
                    return
                action = "periodic"
            doc.update(state="running", reason=None)
            save(self.file, doc)

            def intent(batch):
                if action == "check" or doc["intent"]:
                    raise ValueError("write not permitted")
                if not self.idle():
                    raise Deferred
                if config(self.path)[2] != self.binding:
                    raise ValueError("schedule changed")
                doc["intent"] = batch
                save(self.file, doc)

            counts = {}
            try:
                if config(self.path)[2] != self.binding:
                    raise ValueError("schedule changed")
                async with asyncio.timeout(self.cfg["timeout_seconds"]):
                    state, counts, active = await self.job.run(
                        self.cfg, action, doc["active"], intent
                    )
                doc.update(active=active, intent=None, state=state, reason=None)
            except Deferred:
                doc.update(state="waiting", reason="business_busy")
                save(self.file, doc)
                return
            except (Exception, asyncio.CancelledError) as exc:  # noqa: BLE001 - preserve the durable write boundary on every exit.
                reason = (
                    "maintenance_timeout"
                    if isinstance(exc, TimeoutError)
                    else "maintenance_failed"
                )
                if str(exc) in {
                    "history_handoff_mismatch",
                    "history_database_mismatch",
                    "history_embedding_mismatch",
                    "history_collection_conflict",
                    "history_points_mismatch",
                    "history_refresh_plan_changed",
                    "history_source_missing",
                    "history_source_changed",
                    "history_superseded",
                }:
                    reason = str(exc)
                if doc["intent"]:
                    doc.update(state="unknown", reason="write_unconfirmed")
                else:
                    doc.update(state="failed", reason=reason)
            stamp = self.clock()
            doc.update(last_checked_at=stamp.isoformat(), pending=None, counts=counts)
            if action != "check":
                doc.update(last_run_at=stamp.isoformat(), next_due_at=due(doc, stamp))
            doc["last_result"] = {
                "action": action,
                "state": doc["state"],
                "reason": doc["reason"],
            }
            save(self.file, doc)

    async def close(self):
        try:
            if self.worker:
                self.worker.cancel()
                await asyncio.gather(self.worker, return_exceptions=True)
        finally:
            self.locks.close()
