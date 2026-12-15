"""Control and dispatcher isolation. All state lives in the temporary job directory."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from app.socai2.analysis_dispatcher import AnalysisDispatcher
from app.socai2.investigation_history_schedule import Schedule, control, exclusive


class Job:
    def __init__(self, profile_path):
        self.profile_path = profile_path
        self.runs = []
        self.blocked = None
        self.crash = False

    def validate(self, cfg):
        pass

    async def run(self, cfg, action, active, intent):
        self.runs.append(action)
        if self.blocked:
            await self.blocked.wait()
        if self.crash:
            intent("reserved")
            raise TimeoutError
        return "checked" if action == "check" else "unchanged", {"kept": 1}, active


def harness(root):
    path = root / "config.json"
    path.write_text(
        json.dumps(
            {
                "enabled": False,
                "state_directory": str(root),
                "interval_seconds": 3600,
                "timeout_seconds": 1,
            }
        )
    )
    clock = SimpleNamespace(now=datetime.now(UTC))
    job = Job(path)

    def cli(action="status", seconds=None):
        return control(path, action, seconds=seconds, now=clock.now)

    return path, clock, job, cli


@pytest.mark.asyncio
async def test_manual_schedule_and_due(tmp_path):
    path, clock, job, cli = harness(tmp_path)
    assert cli()["state"] == "unconfigured" and not cli("run-now")["accepted"]
    assert len(list(tmp_path.iterdir())) == 1
    idle = False
    task = Schedule(path, lambda: clock.now, job, lambda: idle)
    try:
        assert cli()["state"] == "paused"
        assert cli("check")["accepted"] and not cli("run-now")["accepted"]
        assert task.poll() == "waiting" and cli()["pending"] == "check" and not job.runs
        idle = True
        assert task.poll() == "scheduled"
        await task.worker
        assert cli()["state"] == "checked" and cli()["last_run_at"] is None
        assert cli("run-now")["accepted"]
        task.poll()
        await task.worker
        assert (
            job.runs == ["check", "run-now"]
            and not cli()["enabled"]
            and not cli()["next_due_at"]
        )
        assert cli("enable")["accepted"]
        for bad in (0, True, -1, 1.1):
            with pytest.raises(ValueError):
                cli("interval", bad)
        assert cli("interval", 2)["accepted"]
        clock.now += timedelta(seconds=2)
        assert cli()["state"] == "due"
        assert task.poll() == "scheduled" and task.poll() == "running"
        await task.worker
        assert task.poll() == "idle" and job.runs.count("periodic") == 1
        with pytest.raises(BlockingIOError), exclusive(path):
            pass
        assert cli("disable")["accepted"] and cli()["next_due_at"] is None
    finally:
        await task.close()
    assert not cli()["available"]


@pytest.mark.asyncio
async def test_timeout_and_unknown_preserve_intent(tmp_path):
    path, clock, job, cli = harness(tmp_path)
    task = Schedule(path, lambda: clock.now, job, lambda: True)
    try:
        job.blocked = asyncio.Event()
        cli("check")
        task.poll()
        await task.worker
        assert cli()["reason"] == "maintenance_timeout"
        job.blocked = None
        job.crash = True
        cli("enable")
        cli("run-now")
        task.poll()
        await task.worker
        assert cli()["state"] == "unknown" and cli()["next_due_at"] is None
    finally:
        await task.close()
    task = Schedule(path, lambda: clock.now, job, lambda: True)
    try:
        clock.now += timedelta(days=1)
        assert not cli("disable")["accepted"] and not cli("run-now")["accepted"]
        assert task.poll() == "unknown" and len(job.runs) == 2
    finally:
        await task.close()


@pytest.mark.asyncio
async def test_dispatcher_prioritizes_work_without_waiting_for_history(tmp_path):
    path, clock, job, cli = harness(tmp_path)
    queues = SimpleNamespace(
        redis=SimpleNamespace(ping=AsyncMock(), llen=AsyncMock(return_value=0)),
        pending="pending",
    )
    policy = SimpleNamespace(
        receipt_directory=str(tmp_path), priorities=(), max_running_tasks=1
    )
    dispatcher = AnalysisDispatcher(None, queues, policy, {}, clock=lambda: clock.now)
    dispatcher.started = True
    dispatcher._replenish = AsyncMock()
    dispatcher._flush_receipts = AsyncMock()
    assert "history_maintenance" not in await dispatcher.tick()
    schedule = Schedule(path, dispatcher.clock, job, dispatcher._history_idle)
    dispatcher.history_schedule = schedule
    try:
        cli("check")
        dispatcher.receipts = {"write": object()}
        assert (await dispatcher.tick())["history_maintenance"] == "waiting"
        assert not job.runs
        dispatcher.receipts.clear()
        job.blocked = asyncio.Event()
        assert (await dispatcher.tick())["history_maintenance"] == "scheduled"
        await asyncio.sleep(0)
        assert (await dispatcher.tick())["history_maintenance"] == "running"
        assert dispatcher._flush_receipts.await_count == 4
        job.blocked.set()
        await schedule.worker
        assert cli()["state"] == "checked"
    finally:
        await schedule.close()
