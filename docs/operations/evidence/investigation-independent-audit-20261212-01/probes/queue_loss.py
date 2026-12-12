import asyncio
from collections import defaultdict
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

from app.socai2.analysis_dispatch_redis import AnalysisQueues
from app.socai2.analysis_dispatch_store import DispatchRepository
from app.socai2.analysis_dispatcher import AnalysisDispatcher
from app.socai2.analysis_task_store import AnalysisTaskStore, T
from app.socai2.baseline_store import digest
from sqlalchemy import create_engine, insert


async def check(directory):
    engine = create_engine("sqlite://")
    tenant, tid = uuid4(), uuid4()
    now = datetime.now(UTC)
    with engine.connect() as db:
        db.exec_driver_sql("ATTACH DATABASE ':memory:' AS socai2")
        db.exec_driver_sql(
            "CREATE TABLE socai2.analysis_tasks (" + ",".join(f"{c.name} TEXT" for c in T.columns) + ")"
        )
        db.execute(
            insert(T).values(
                tenant_id=tenant,
                id=tid,
                subject_id=uuid4(),
                subject_type="alert",
                kind="alert_triage",
                operation_key=uuid4(),
                intent="initial",
                source="ingress",
                state="accepted",
                submitted_at=now,
                request_hash=digest({}),
                request_payload={},
                retry_count=0,
                retry_limit=0,
                retry_delay_seconds=0,
            )
        )

        class SQL:
            async def execute(self, q):
                return db.execute(q)

        store = AnalysisTaskStore(SQL(), tenant, None)
        store.now = AsyncMock(return_value=now)

        @asynccontextmanager
        async def transaction(tenant_id, readonly=False):
            yield store

        repo = DispatchRepository(SimpleNamespace(transaction=transaction), tenant)

        class Queue:
            def __init__(self):
                self.lines = defaultdict(list)

            async def rpush(self, key, val):
                self.lines[key].append(val)

            async def llen(self, key):
                return len(self.lines[key])

            async def ping(self):
                return True

        redis = Queue()
        queues = AnalysisQueues(redis, "synthetic", tenant)
        policy = SimpleNamespace(
            replenish_limit=3, max_running_tasks=1, priorities=["alert_triage"], receipt_directory=directory
        )
        app = AnalysisDispatcher(repo, queues, policy, {})
        app.started = True
        await app._replenish()
        assert not app.replenish_all and str(tid) in redis.lines[queues.normal("alert_triage")]
        redis.lines = defaultdict(list)  # Model loss of only the in-memory queue between two polls.
        for _ in range(3):
            status = await app.tick()
            assert not status.get("dependency_unavailable") and not status["normal_examined"]
        assert (await repo.task(tid))["state"] == "accepted"
        assert not any(redis.lines.values())
        assert not await repo.pending_tasks(3)
        assert [x["id"] for x in await repo.pending_tasks(3, all_waiting=True)] == [tid]
        app.replenish_all = True
        await app._replenish()
        assert str(tid) in redis.lines[queues.normal("alert_triage")]
        print("SYNTHETIC LOST QUEUE GAP REPRODUCED")
    engine.dispose()


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        asyncio.run(check(directory))
