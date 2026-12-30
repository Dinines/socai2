import pytest
from response_advice_pg_sources import seed
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker
from test_socai2_activity_flow_pg import PG_PROFILE, isolated_activity_pg
from test_socai2_response_advice_tasks_pg import Gateway, register, worker


@pytest.mark.asyncio
@pytest.mark.skipif(not PG_PROFILE, reason="isolated PG profile required")
async def test_invalid_source_does_not_block_next_advice(monkeypatch):
    async with isolated_activity_pg(monkeypatch) as (writer, reader, tenant, _):
        sessions = async_sessionmaker(writer, expire_on_commit=False)
        first = await register(sessions, tenant, await seed(sessions, tenant, "alert"))
        async with writer.begin() as conn:
            await conn.execute(
                text("""
                    UPDATE socai2.response_advice_tasks
                       SET source = source - 'material_revision'
                     WHERE tenant_id = :tenant AND id = :id
                """),
                {"tenant": tenant, "id": first},
            )
        second = await register(
            sessions, tenant, await seed(sessions, tenant, "incident")
        )
        gateway = Gateway()
        consumer = worker(sessions, gateway)
        assert await consumer.run_one(tenant) is None
        assert not gateway.calls
        assert await consumer.run_one(tenant) == second
        assert len(gateway.calls) == 1

        async with reader.connect() as conn:
            rows = await conn.execute(
                text("""
                    SELECT id, state, error_code, attempt
                      FROM socai2.response_advice_tasks
                     WHERE tenant_id = :tenant
                     ORDER BY created_at, id
                """),
                {"tenant": tenant},
            )
            assert rows.all() == [
                (first, "failed", "advice_source_invalid", 0),
                (second, "completed", None, 1),
            ]
