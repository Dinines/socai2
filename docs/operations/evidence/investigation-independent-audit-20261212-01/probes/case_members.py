# Offline audit only. Run from the repository root, with PYTHONPATH=services/api.
# ORM statements run in SQLite memory, without PostgreSQL triggers, locks,
# tenant role setup or server defaults. Activity writes are stubbed.
import asyncio
from datetime import datetime, timezone
from uuid import uuid4

from app.socai2.baseline_analysis_contract import Analysis
from app.socai2.baseline_contracts import Actor
from app.socai2.baseline_delivery_contract import Conclusion
from app.socai2.baseline_store import BaselineStore, StoreError
from app.socai2.case_allocation import CA, A, C, X
from app.socai2.case_allocation_policy import CaseAllocationPolicy
from app.socai2.case_contracts import MemberChange, MoveMembers
from app.socai2.case_relations import move, replace
from pydantic import ValidationError
from sqlalchemy import create_engine, insert, select, update

conn = create_engine("sqlite:///:memory:").connect()
conn.exec_driver_sql("attach ':memory:' as socai2")
for t in [A, C, CA, X]:
    sql = ",".join(
        c.name + " " + ("INTEGER" if c.name in ("scope_revision", "row_version") else "TEXT") for c in t.columns
    )
    if t is X:
        sql += ",unique(tenant_id,case_id,alert_id)"
    conn.exec_driver_sql(f"CREATE TABLE {t.fullname} ({sql})")


class DB:
    async def execute(self, *args):
        return conn.execute(*args)


class Store(BaselineStore):
    async def case(self, cid, **kw):
        return (
            (
                await self.db.execute(
                    select(
                        C.c.id,
                        C.c.scope_revision,
                        C.c.continuation_root_case_id,
                        C.c.previous_case_id,
                        C.c.receiving_case_id,
                        C.c.handling_status,
                        C.c.source_namespace,
                    ).where(C.c.id == cid)
                )
            )
            .mappings()
            .one()
        )

    async def now(self):
        return datetime.now(timezone.utc)

    async def receipt(self, *args):
        return None

    async def event(self, *args):
        pass


async def test():
    tenant, root, tail, a, b, uid = [uuid4() for _ in range(6)]
    s = Store(DB(), tenant)
    for cid, prev, aid in [(root, None, a), (tail, root, b)]:
        conn.execute(
            insert(C).values(
                tenant_id=tenant,
                id=cid,
                continuation_root_case_id=root,
                previous_case_id=prev,
                receiving_case_id=tail if prev is None else None,
                handling_status="in_progress",
                scope_revision=1,
                row_version=1,
                source_namespace="x",
            )
        )
        conn.execute(insert(A).values(tenant_id=tenant, id=aid, source_namespace="x"))
        conn.execute(insert(CA).values(tenant_id=tenant, id=uuid4(), case_id=cid, alert_id=aid))
    req = MoveMembers(
        operation_key=uuid4(),
        target_case_id=root,
        expected_source_scope_revision=1,
        expected_target_scope_revision=1,
        alert_ids=[b],
    )
    actor = Actor(user_id=uid, name="x")
    policy = CaseAllocationPolicy(max_alerts=1, source_page_size=1, default_limit=1, max_limit=1)
    before = await s.members(tail), await s.members(root)
    result = await move(s, tail, req, actor, policy, None)
    assert result.source.removed_alert_ids == [b] and result.moved_alert_ids == [b]
    assert result.source.changed and result.allocation.changed and result.allocation.receiving_case_id == tail
    assert (await s.members(tail), await s.members(root)) == before
    assert (await s.case(tail))["scope_revision"] == 3
    print("same_receiver_move_reproduced")
    conn.execute(update(C).where(C.c.id == tail).values(handling_status="resolved"))
    point = conn.begin_nested()
    try:
        await replace(
            s,
            root,
            MemberChange(operation_key=uuid4(), expected_scope_revision=1, alert_ids=[]),
            actor,
            policy,
            None,
        )
    except StoreError as exc:
        assert exc.code == "resolved_case_scope_policy_not_enabled"
        print("closed_receiver_remove_only_block_reproduced")
    else:
        raise AssertionError()
    point.rollback()
    assert (await s.members(tail), await s.members(root)) == before
    conn.execute(update(C).where(C.c.id == tail).values(handling_status="in_progress"))
    await replace(
        s,
        root,
        MemberChange(operation_key=uuid4(), expected_scope_revision=1, alert_ids=[]),
        actor,
        policy,
        None,
    )
    assert (await s.members(tail), await s.members(root)) == (before[0], set())
    print("open_receiver_remove_only_control_passed")
    bound = Analysis.model_json_schema()["properties"]["members"]["maxItems"]
    assert bound == Conclusion.model_json_schema()["properties"]["alert_ids"]["maxItems"] == 200
    cap = CaseAllocationPolicy(max_alerts=bound + 1, source_page_size=1, default_limit=1, max_limit=1)
    ids = [uuid4() for _ in range(cap.max_alerts)]
    try:
        Conclusion(text="x", state="uncertain", alert_ids=ids, support_ids=[], limitations=[])
    except ValidationError as exc:
        assert [e["loc"] for e in exc.errors()] == [("alert_ids",)]
    else:
        raise AssertionError()
    print("capacity_exceeds_member_contract_reproduced")


if __name__ == "__main__":
    try:
        asyncio.run(test())
    finally:
        conn.close()
