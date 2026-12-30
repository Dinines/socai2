"""Migration 146 must retain the checks on non-null references in both guards."""
from datetime import timedelta
from uuid import uuid4

import pytest
from app.socai2.analysis_task_store import S, T
from sqlalchemy import insert, select, update
from sqlalchemy.exc import IntegrityError
from test_socai2_activity_flow_pg import PG_PROFILE, Flow, isolated_activity_pg
from test_socai2_incident_initial_wait_pg import initial, member

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not PG_PROFILE, reason="isolated activity PG required")]


async def test_state_guard_rejects_foreign_attempt_wrong_completion_and_nonfailed_stop(monkeypatch):
    async with isolated_activity_pg(monkeypatch) as args:
        f = Flow(*args, "deadline")
        triage = await member(f)
        await f.execute(triage)
        diagnosis = await initial(f)
        await f.execute(diagnosis)
        incident = (S.c.tenant_id == f.tenant, S.c.subject_type == "incident", S.c.subject_id == f.iid)
        async with f.tasks.transaction(f.tenant, readonly=True) as store:
            alert = await store.one(select(S).where(*store.where(S, S.c.subject_type == "alert")))
            current = await store.one(select(S).where(*incident))
        assert alert["last_attempt_id"] and current["last_completed_attempt_id"]
        for reason, invalid in (
            ("analysis_last_attempt_invalid", {"last_attempt_id": alert["last_attempt_id"]}),
            ("analysis_completed_attempt_invalid",
             {"last_normal_completed_at": current["last_normal_completed_at"] + timedelta(seconds=1)}),
            ("analysis_stopped_task_invalid", {"stopped_task_id": diagnosis, "automatic_stop_reason": "failed"}),
        ):
            with pytest.raises(IntegrityError, match=reason):
                async with f.tasks.transaction(f.tenant) as store:
                    await store.db.execute(update(S).where(*incident).values(**invalid))
        async with f.tasks.transaction(f.tenant, readonly=True) as store:
            assert await store.one(select(S).where(*incident)) == current


async def test_task_guard_rejects_invalid_actor_and_knowledge_source(monkeypatch):
    async with isolated_activity_pg(monkeypatch) as args:
        f = Flow(*args, "deadline")
        triage = await member(f)
        async with f.tasks.transaction(f.tenant, readonly=True) as store:
            task = await store.one(select(T).where(*store.where(T, T.c.id == triage)))
        for reason, invalid in (
            ("analysis_actor_not_in_tenant", {"source": "user", "submitted_by": uuid4()}),
            ("analysis_knowledge_source_invalid",
             {"kind": "knowledge_sync", "source": "knowledge", "source_run_id": uuid4(), "source_result_id": uuid4()}),
        ):
            with pytest.raises(IntegrityError, match=reason):
                async with f.tasks.transaction(f.tenant) as store:
                    await store.db.execute(insert(T).values(
                        {**task, "id": uuid4(), "operation_key": uuid4(), **invalid}))
