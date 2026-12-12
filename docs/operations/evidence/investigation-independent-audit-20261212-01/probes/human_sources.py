# Synthetic ORM test on SQLite in memory. No external data or network.
# Actor lookup and activity writes are stubbed. No PostgreSQL triggers or locks.
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from uuid import uuid4

from app.socai2.baseline_context import feedback_validity
from app.socai2.baseline_contracts import Actor
from app.socai2.baseline_store import CA, BaselineStore, StoreError
from app.socai2.human_task_contracts import TaskCreate, TaskEdit
from app.socai2.human_task_service import A, C, HumanTaskService, M, O, T, V
from sqlalchemy import create_engine, delete, insert, select, update

conn = create_engine("sqlite:///:memory:").connect()
conn.exec_driver_sql("attach ':memory:' as socai2")
for t in [A, C, CA, T, V, M, O]:
    sql = ",".join(
        c.name
        + " "
        + ("INTEGER DEFAULT 1" if c.name in ("scope_revision", "row_version", "revision") else "TEXT")
        for c in t.columns
    )
    conn.exec_driver_sql(f"CREATE TABLE {t.fullname} ({sql})")


class DB:
    async def execute(self, *args):
        return conn.execute(*args)


class Store(BaselineStore):
    async def case(self, cid, **kw):
        return (await self.db.execute(select(C.c.id, C.c.scope_revision).where(C.c.id == cid))).mappings().one()

    async def now(self):
        return datetime.now(timezone.utc)

    async def receipt(self, *args):
        return None

    async def event(self, *args):
        pass


class Service(HumanTaskService):
    @asynccontextmanager
    async def transaction(self, tenant_id, **kwargs):
        yield Store(DB(), tenant_id)

    async def actor(self, *args):
        pass


async def test():
    tenant, case, a, b, uid, mid = [uuid4() for _ in range(6)]
    actor = Actor(user_id=uid, name="x")
    service = Service(None)
    conn.execute(insert(C).values(tenant_id=tenant, id=case, scope_revision=1, row_version=1))
    for aid in [a, b]:
        conn.execute(insert(A).values(tenant_id=tenant, id=aid))
        conn.execute(insert(CA).values(tenant_id=tenant, id=uuid4(), case_id=case, alert_id=aid))
    conn.execute(insert(M).values(id=mid, alert_id=b, tenant_id=tenant))

    def fields(ids):
        return {
            "title": "x",
            "state": "completed",
            "result_text": "x",
            "source_refs": [{"type": "alert_material", "id": mid}],
            "operation_key": uuid4(),
            "result_scope": {
                "kind": "selected_alerts",
                "alert_ids": ids,
                "object_keys": [],
                "window_start": None,
                "window_end": None,
                "limitations": [],
            },
        }

    first = await service.write(
        tenant, case, TaskCreate(**fields([a, b]), expected_scope_revision=1), actor=actor
    )
    conn.execute(delete(CA).where(CA.c.alert_id == b))
    conn.execute(update(C).where(C.c.id == case).values(scope_revision=2))
    try:
        await service.write(tenant, case, TaskCreate(**fields([a]), expected_scope_revision=2), actor=actor)
    except StoreError as e:
        assert e.code == "task_source_reference_outside_case"
    else:
        raise AssertionError()
    print("new_task_outside_ref_rejected")
    metadata = TaskEdit(
        **{**fields([a, b]), "title": "y"},
        expected_scope_revision=2,
        expected_row_version=first.task.row_version,
    )
    original = first
    first = await service.write(tenant, case, metadata, actor=actor, task_id=first.task.id)
    assert first.changed and first.task.current.completed_at == original.task.current.completed_at
    assert feedback_validity(first.task.current.model_dump(mode="json"), [a])[0] is False
    print("metadata_only_historical_scope_preserved_but_ineligible")
    edit = TaskEdit(
        **{**fields([a]), "title": "y"}, expected_scope_revision=2, expected_row_version=first.task.row_version
    )
    after = await service.write(tenant, case, edit, actor=actor, task_id=first.task.id)
    assert after.changed and after.task.current.source_refs[0].id == mid
    assert after.task.current.revision == first.task.current.revision + 1
    assert feedback_validity(after.task.current.model_dump(mode="json"), [a]) == (True, [])
    print("reconfirmed_task_outside_ref_allowed_by_write_and_c1")


if __name__ == "__main__":
    try:
        asyncio.run(test())
    finally:
        conn.close()
