import asyncio
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

from app.socai2.analysis_dispatch_store import DispatchRepository
from app.socai2.analysis_task_store import AnalysisTaskStore
from app.socai2.baseline_store import digest
from app.socai2.stage_reader import StageReader


async def check():
    tenant, iid, tid, aid, rid, fid, did, sid = [uuid4() for _ in range(8)]
    now = datetime.now(UTC)
    common = {"tenant_id": tenant, "kind": "incident_diagnosis", "subject_id": iid, "subject_type": "incident"}
    attempt = dict(common, id=aid, task_id=tid, run_id=rid, local_state="running", input_digest=digest({}))
    task = dict(common, id=tid, state="running", intent="initial")
    run = {
        "tenant_id": tenant,
        "id": rid,
        "kind": "incident_diagnosis",
        "state": "running",
        "requested_at": now,
        "requested_by": None,
        "started_at": now,
        "ended_at": None,
        "executor_version": None,
        "input_artifact_id": fid,
        "stop_reason": None,
        "delivery_state": "none",
        "row_version": 0,
    }
    diagnosis = {
        "tenant_id": tenant,
        "id": did,
        "source_run_id": rid,
        "revision": 1,
        "state": "running",
        "summary": None,
        "diagnosis": None,
        "open_questions": None,
        "input_artifact_id": fid,
        "source_fingerprint": digest({}),
        "producer": "I",
        "requested_at": now,
        "generated_at": None,
        "error": None,
        "business_verdict": None,
    }
    step = {"tenant_id": tenant, "id": sid, "run_id": rid, "state": "running"}
    objects = {
        "analysis_attempts": attempt,
        "analysis_tasks": task,
        "runs": run,
        "incident_diagnoses": diagnosis,
        "run_steps": step,
        "analysis_subject_state": {},
    }

    class Fake:
        async def execute(self, stmt, *params):
            if stmt.is_select:
                assert stmt.get_final_froms()[0].name == "analysis_attempts"
                return SimpleNamespace(mappings=lambda: [attempt])
            if stmt.is_update:
                table = stmt.table.name
                for k, v in stmt._values.items():
                    if hasattr(v, "value"):
                        objects[table][getattr(k, "name", k)] = v.value
                return None
            return SimpleNamespace(scalar_one=lambda: "unavailable")

    store = AnalysisTaskStore(Fake(), tenant, SimpleNamespace(incident_check_interval_seconds=1))
    store.task = AsyncMock(return_value=task)
    store.now = AsyncMock(return_value=now)

    @asynccontextmanager
    async def transaction(tenant_id):
        yield store

    repository = DispatchRepository(SimpleNamespace(transaction=transaction), tenant)
    assert await repository.interrupt_remaining() == 1
    assert task["state"] == "failed" and attempt["local_state"] == "interrupted" and run["state"] == "unknown"
    assert diagnosis["state"] == step["state"] == "running"
    reader = StageReader(store, run["kind"], iid)
    store.one = AsyncMock(side_effect=[diagnosis, None])
    reader.partial_analysis = AsyncMock(return_value=None)
    out = await reader.entry(run, {"latest_diagnosis_id": None})
    assert out.run.state == "unknown" and out.result.state == "running" and out.result.error_code is None
    print("SYNTHETIC RESTART STATE DIVERGENCE REPRODUCED")


if __name__ == "__main__":
    asyncio.run(check())
