"""Show this local site's schedules. Only history controls can change state."""

import argparse
import hashlib
import json
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import tomllib
from catalog import inventory, render

HERE = Path(__file__).resolve().parent
SCHEDULE = "SOCAI2_INVESTIGATION_HISTORY_SCHEDULE"
ACTIONS = ("status", "check", "run-now", "enable", "disable", "interval")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def mount(mounts, target, writable=False):
    """Resolve the most specific mount, including profiles mounted by directory."""
    path = Path(target)
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError
    root = max((p for p in mounts if path.is_relative_to(p)), key=len)
    item = mounts[root]
    if item["Type"] != "bind" or item["RW"] != writable:
        raise ValueError
    return Path(item["Source"]) / path.relative_to(root)


def unconfigured(state="unconfigured", reason="schedule_not_loaded"):
    return {
        "enabled": None,
        "interval_seconds": None,
        "state": state,
        "reason": reason,
        "available": False,
        "last_checked_at": None,
        "last_run_at": None,
        "next_due_at": None,
        "pending": None,
        "counts": None,
        "last_result": None,
        "actions": ["status"],
    }


def verify_receipt(doc):
    """The CLI may return state, aggregate counts and action receipts only."""
    if not isinstance(doc, dict) or set(doc) not in (set(unconfigured()), {*unconfigured(), "accepted"}):
        raise ValueError
    if type(doc["available"]) is not bool or not set(doc["actions"]) <= set(ACTIONS):
        raise ValueError
    if doc["pending"] not in (None, "check", "run-now"):
        raise ValueError
    for field in ("enabled", "accepted"):
        if doc.get(field) is not None and type(doc[field]) is not bool:
            raise ValueError
    if doc["interval_seconds"] is not None and type(doc["interval_seconds"]) is not int:
        raise ValueError
    for key in ("last_checked_at", "last_run_at", "next_due_at"):
        if doc[key] is not None:
            value = datetime.fromisoformat(doc[key])
            if not value.tzinfo:
                raise ValueError
            doc[key] = value.astimezone(UTC).isoformat()
    if doc["counts"] is not None and (
        not set(doc["counts"]) <= {"upsert", "retire", "gaps", "points", "kept"}
        or not all(type(number) is int and number >= 0 for number in doc["counts"].values())
    ):
        raise ValueError
    recent = doc["last_result"]
    if recent is not None and (
        set(recent) != {"action", "state", "reason"}
        or recent["action"] not in ("check", "run-now", "periodic")
    ):
        raise ValueError
    for row in (doc, recent):
        if row is None:
            continue
        if row["state"] not in {
            "unconfigured",
            "unavailable",
            "paused",
            "idle",
            "due",
            "queued",
            "running",
            "waiting",
            "checked",
            "unchanged",
            "completed",
            "partial",
            "empty",
            "failed",
            "unknown",
        }:
            raise ValueError
        if row["reason"] not in {
            None,
            "write_unconfirmed",
            "dispatcher_offline",
            "schedule_not_loaded",
            "busy",
            "business_busy",
            "maintenance_timeout",
            "maintenance_failed",
            "interrupted_before_write",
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
            raise ValueError
    return doc


class Station:
    def __init__(self, path):
        self.cfg = tomllib.loads(path.read_text())
        self.zone = ZoneInfo(self.cfg["display_timezone"])
        site = tomllib.loads((path.parent / self.cfg["site_file"]).read_text())
        self.timeout = site["command_timeout_seconds"]
        target = tomllib.loads((path.parent / self.cfg["dispatcher_file"]).read_text())
        (context,) = self.inspect("context", "inspect")
        if os.getenv("DOCKER_HOST") or not context["Endpoints"]["docker"]["Host"].startswith("unix://"):
            raise ValueError
        (self.ref,) = self.command(
            "ps",
            "-q",
            "--no-trunc",
            "--filter",
            "label=com.docker.compose.project=" + site["project"],
            "--filter",
            "label=com.docker.compose.service=" + target["service"],
        ).split()
        (info,) = self.inspect("container", "inspect", self.ref)
        if (
            not info["State"]["Running"]
            or info["State"]["Restarting"]
            or not info["Image"]
            .removeprefix("sha256:")
            .startswith(target["expected_image_id"].removeprefix("sha256:"))
        ):
            raise ValueError
        self.boot = info["State"]["StartedAt"]
        self.mounts = {m["Destination"]: m for m in info["Mounts"]}
        self.env = dict(x.split("=", 1) for x in info["Config"]["Env"])
        cmd = info["Config"]["Cmd"]
        if cmd[-4:-1] != ["-m", "app.socai2.analysis_dispatch_runtime", "--profile"]:
            raise ValueError
        self.path = cmd[-1]

    def command(self, *args, data=None):
        return subprocess.run(
            ["docker", *args], input=data, timeout=self.timeout, check=True, capture_output=True
        ).stdout.decode()

    def inspect(self, *args):
        return json.loads(self.command(*args))

    def read(self):
        boot = datetime.fromisoformat(self.boot).timestamp()
        profile = mount(self.mounts, self.path)
        lifecycle = mount(self.mounts, json.loads(profile.read_bytes())["lifecycle_policy_file"])
        data = (HERE / "snapshot.py").read_bytes()
        report = json.loads(
            self.command("exec", "-i", self.ref, "python", "-B", "-", self.path, str(boot), data=data)
        )
        if report.pop("mounts") != [digest(profile), digest(lifecycle)]:
            raise ValueError
        return report

    def history(self, action, seconds, report):
        path = self.env.get(SCHEDULE)
        if not path:
            return unconfigured() if action == "status" else {**unconfigured(), "accepted": False}
        cli = self.cfg["controller"]
        profile = json.loads(mount(self.mounts, path).read_bytes())
        files = {cli: mount(self.mounts, cli), path: mount(self.mounts, path)}
        if (
            digest(files[cli]) != digest(HERE.parent / "history-reference/schedule.py")
            or not mount(self.mounts, profile["state_directory"], writable=True).is_dir()
        ):
            raise ValueError
        for key in ("previous_receipt_file", "ready_file"):
            files[profile[key]] = mount(self.mounts, profile[key])
        for kind in ("MEMORY_PROFILE", "HISTORY_PROFILE", "HISTORY_MANIFEST"):
            location = self.env["SOCAI2_INVESTIGATION_" + kind]
            files[location] = mount(self.mounts, location)
        # File bind replacements can leave the container with the previous inode.
        pins = "import hashlib,json,pathlib,sys;print(json.dumps([hashlib.sha256(pathlib.Path(f).read_bytes()).hexdigest() for f in sys.argv[1:]]))"
        if self.inspect("exec", self.ref, "python", "-B", "-c", pins, *files) != [
            digest(p) for p in files.values()
        ]:
            raise ValueError
        state = report["runtime"]
        if action != "status" and not all(
            state[k] for k in ("enabled", "config_unchanged", "locked", "postgres", "redis")
        ):
            return {**unconfigured("unavailable", "dispatcher_unverified"), "accepted": False}
        (before,) = self.inspect("container", "inspect", self.ref)
        if before["State"]["StartedAt"] != self.boot:
            raise ValueError
        args = ["exec", self.ref, "python", "-B", cli, action, "--config", path]
        if seconds is not None:
            args.extend(("--seconds", str(seconds)))
        try:
            output = self.command(*args)
        except subprocess.CalledProcessError as exc:
            if exc.returncode != 1:
                raise
            output = exc.stdout
        result = verify_receipt(json.loads(output))
        if action != "status" and "accepted" not in result:
            raise ValueError
        return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--config", type=Path, required=True, help="本机站点选择文件")
    parser.add_argument("--json", action="store_true", help="输出结构化清单")
    parser.add_argument("command", choices=("list", "history"), nargs="?", default="list")
    parser.add_argument("action", choices=ACTIONS, nargs="?")
    parser.add_argument("--seconds", type=int)
    args = parser.parse_args(argv)
    if args.command == "list" and args.action:
        parser.error("只有 history 支持控制命令")
    if (
        (args.action == "interval") != (args.seconds is not None)
        or args.seconds is not None
        and args.seconds < 1
    ):
        parser.error("只有 interval 需要正整数 --seconds")
    action = args.action or "status"
    result = {}
    failed = False
    zone = UTC
    try:
        site = Station(args.config.resolve(strict=True))
        zone = site.zone
        result = site.read()
        history = site.history(action, args.seconds, result)
    except (KeyError, ValueError, TypeError, IndexError, OSError, subprocess.SubprocessError):
        failed = True
        if result and action != "status":
            history = unconfigured("unknown", "control_unconfirmed")
        else:
            history = unconfigured("unavailable", "dispatcher_unverified")
    view = inventory(result, history)
    if result and not result["tasks"]:
        failed = True
    if args.command == "history" and args.json:
        view = history
    print(json.dumps(view, ensure_ascii=False) if args.json else render(view, zone))
    if failed:
        return 2
    if action != "status":
        return 0 if history.get("accepted") else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
