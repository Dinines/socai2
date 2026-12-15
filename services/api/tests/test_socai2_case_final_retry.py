import asyncio
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from app.socai2 import analysis_case_executor as case
from app.socai2.analysis_dispatch_types import (
    ExecutionFailure,
    classify_failure,
    model_dispatch_fact,
)
from app.socai2.baseline_store import F, R
from app.socai2.stage_delivery import VERSION
from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    MetaData,
    String,
    Table,
    Uuid,
    create_engine,
)


@pytest.fixture
def finish_case(monkeypatch):
    tenant, run_id, receipt_id, step_id = (uuid4() for _ in range(4))
    metadata = MetaData()
    receipts = Table(F.name, metadata, *[Column(key, Uuid) for key in ("id", "tenant_id", "run_id", "step_id")],
                     Column("kind", String), Column("schema_version", String))
    steps = Table("run_steps", metadata, *[Column(key, Uuid) for key in ("id", "tenant_id", "run_id")],
                  Column("kind", String), Column("stage_code", String), Column("state", String),
                  Column("ended_at", DateTime), Column("error", JSON))
    engine = create_engine("sqlite://", execution_options={"schema_translate_map": {F.schema: None}})
    metadata.create_all(engine)

    def finish(*, run_state="failed", reason="service_unavailable", stage="C6", delivery="none", linked=True,
               dispatched=False, retryable=True, retry_after=None):
        run = {"id": run_id, "state": run_state, "stop_reason": reason}
        closing = {"type": "delivery_receipt", "run_id": str(run_id), "reason": reason, "stage_delivery": {
            "artifact_id": str(receipt_id if linked else uuid4()), "delivery": {"state": delivery}}}
        monkeypatch.setattr(case, "BaselineExecutor", lambda *a, **kw: AsyncMock(return_value=closing))
        error = {"code": reason, "request_dispatched": dispatched, "retryable": retryable}
        if retry_after is not None:
            error["retry_after"] = retry_after
        with engine.begin() as db:
            db.execute(receipts.insert(), {"id": receipt_id, "tenant_id": tenant, "run_id": run_id, "step_id": step_id,
                                           "kind": "source_snapshot", "schema_version": VERSION})
            db.execute(steps.insert(), {"id": uuid4(), "tenant_id": tenant, "run_id": run_id, "kind": "model",
                                        "stage_code": "C3", "state": "completed", "ended_at": datetime.now(UTC)})
            db.execute(steps.insert(), {"id": step_id, "tenant_id": tenant, "run_id": run_id, "kind": "model",
                                        "stage_code": stage, "state": "failed", "ended_at": datetime.now(UTC), "error": error})

            async def one(stmt):
                if stmt.get_final_froms() == [R]:
                    return run
                return db.execute(stmt).mappings().one_or_none()

            @asynccontextmanager
            async def transaction(*args, **kwargs):
                yield SimpleNamespace(one=one, where=lambda table, *conditions: (table.c.tenant_id == tenant, *conditions))

            executor = SimpleNamespace(service=SimpleNamespace(transaction=transaction), gateway_factory=None,
                                       lake_factory=None, prepare=AsyncMock(return_value=SimpleNamespace(run_id=run_id)))
            return asyncio.run(case.CaseTaskExecutor.execute(executor, SimpleNamespace(task={"tenant_id": tenant}), None))

    try:
        yield finish
    finally:
        engine.dispose()


def test_final_unsent_failure_can_retry_after_earlier_case_work(finish_case):
    deadline = datetime.now(UTC) + timedelta(minutes=2)
    failure = ExecutionFailure("service_unavailable", stage="execute", not_executed=True, temporary=True, retry_after=deadline)
    classified = classify_failure(failure, stage="execute")
    result = finish_case(dispatched=model_dispatch_fact(failure), retryable=classified.retryable,
                         retry_after=classified.retry_after.isoformat())
    assert result.outcome == "failed" and result.retryable and result.retry_after == deadline


@pytest.mark.parametrize("kwargs", [
    {"run_state": "unknown", "reason": "call_timeout", "dispatched": None},
    {"run_state": "completed", "delivery": "partial"}, {"delivery": "partial"},
    {"stage": "C3"}, {"linked": False}, {"retryable": False}, {"dispatched": True}, {"dispatched": None},
    {"reason": "invalid_input"}, {"retry_after": "invalid"},
])
def test_other_failures_or_incomplete_final_evidence_do_not_authorize_retry(finish_case, kwargs):
    result = finish_case(**kwargs)
    assert not result.retryable and result.retry_after is None
