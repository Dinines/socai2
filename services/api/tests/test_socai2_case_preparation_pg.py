"""Isolated PG check of an accepted Case update whose signal changes before C1.

The caller supplies an already started dispatcher with only the Case executor,
a fresh tenant with a prior Run, a controlled gateway, and a committed change
to make after begin. No direct writes to task, attempt or Run state.
"""
from unittest.mock import patch

from app.models import socai2 as m
from app.socai2 import baseline_context
from app.socai2.analysis_task_store import A, S, T
from sqlalchemy import select


async def material_ids(store):
    result = {}
    for table in (m.Runs, m.RunMembers, m.RunSteps, m.Artifacts, m.Results, m.ResultMembers):
        rows = await store.db.scalars(select(table.id).where(table.tenant_id == store.tenant_id))
        result[table] = set(rows)
    return result


async def subject(store, case_id):
    return await store.one(select(S).where(*store.where(S, S.c.subject_type == "case", S.c.subject_id == case_id)))


async def scan(executor, tenant, case_id, *, submitted):
    async with executor.task_service.transaction(tenant, readonly=True) as store:
        state = await subject(store, case_id)
    counts = await executor.check_updates(tenant, state["next_check_at"])
    assert counts["checked"] == 1 and counts["submitted"] == int(submitted)


async def run_checks(dispatcher, case_id, after_begin, *, skip_reason=None, after_admission=None):
    repo = dispatcher.repository
    tenant = repo.tenant_id
    executor = dispatcher.executors["case_investigation"]
    assert executor.gateway_factory is not None
    await scan(executor, tenant, case_id, submitted=True)
    async with repo.service.transaction(tenant, readonly=True) as store:
        query = select(T).where(*store.where(T, T.c.subject_id == case_id, T.c.kind == "case_investigation",
            T.c.intent == "check", T.c.source == "periodic", T.c.state == "accepted"))
        [task] = (await store.db.execute(query)).mappings().all()
        previous = await subject(store, case_id)
        before = await material_ids(store)
    if after_admission:
        await after_admission(task)
    execute = executor.execute
    captures = []

    async def change_before_freeze(context, material):
        assert context.task["id"] == task["id"] and context.attempt["run_id"] is None
        await after_begin(context, material)
        # load() has already completed. The final gate must use the very C1
        # snapshot which would be persisted, without a second read.
        with patch.object(baseline_context, "capture", wraps=baseline_context.capture) as capture:
            result = await execute(context, material)
            captures.append(capture.await_count)
            return result

    with (
        patch.object(executor, "execute", change_before_freeze),
        patch.object(executor, "gateway_factory", wraps=executor.gateway_factory) as factory,
        patch.object(repo, "finish", wraps=repo.finish) as finish,
    ):
        await dispatcher.tick()
        assert set(dispatcher.active) == {task["id"]}
        await dispatcher.active[task["id"]][1]
        await dispatcher.tick()
        assert not dispatcher.active and not dispatcher.receipts
        assert captures == [1]
        assert factory.call_count == finish.await_count == int(skip_reason is None)

    final = await repo.task(task["id"])
    assert final["ended_at"] and not final["retry_count"] and final["next_retry_at"] is None
    async with repo.service.transaction(tenant, readonly=True) as store:
        [attempt] = (await store.db.execute(select(A).where(*store.where(A, A.c.task_id == task["id"])))).mappings().all()
        assert attempt["local_state"] == "ended" and attempt["local_ended_at"] and not attempt["error_code"]
        current = await subject(store, case_id)
        after = await material_ids(store)
        if skip_reason is not None:
            assert final["state"] == "skipped" and final["reason_code"] == skip_reason
            assert attempt["run_id"] is None and attempt["input_artifact_id"] is None
            assert before == after
            for key in ("last_completed_attempt_id", "last_normal_completed_at", "stopped_task_id",
                        "stopped_input_digest", "automatic_stop_reason"):
                assert current[key] == previous[key]
        else:
            assert final["state"] == "completed" and current["last_completed_attempt_id"] == attempt["id"]
            assert after[m.Runs] - before[m.Runs] == {attempt["run_id"]}
            assert attempt["input_artifact_id"] in after[m.Artifacts] - before[m.Artifacts]
    return final, dict(attempt)
