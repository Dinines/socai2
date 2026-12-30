"""Case follow preselection, independently of the incident executor and database."""
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from app.socai2 import case_update_scanner as scanner


@pytest.fixture
def scan(monkeypatch):
    tenant, cid, iid = uuid4(), uuid4(), uuid4()
    db = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(scalars=lambda: [iid])))
    case = {"continuation_root_case_id": cid, "scope_revision": 1}
    store = SimpleNamespace(db=db, case=AsyncMock(return_value=case),
                            where=lambda table, *filters: (table.c.tenant_id == tenant, *filters))

    @asynccontextmanager
    async def transaction(tenant_id, *, readonly=False):
        assert tenant_id == tenant
        yield store

    executor = SimpleNamespace(service=SimpleNamespace(transaction=transaction),
                               allocation_policy=object(), task_service=SimpleNamespace(policy=object()))
    follow = AsyncMock(return_value=object())
    monkeypatch.setattr(scanner.case_relations, "follow", follow)
    return executor, tenant, cid, db, follow


@pytest.mark.parametrize("automatic", [False, True])
@pytest.mark.parametrize("activity", [False, True])
async def test_follow_checks_link_and_receiver_without_reading_model(scan, automatic, activity):
    executor, tenant, cid, db, follow = scan
    executor.incident_policy = SimpleNamespace(activity=object() if activity else None)
    receipt = follow.return_value
    assert await scanner.follow_current(executor, tenant, cid, automatic=automatic) == [receipt]
    query = str(db.execute.await_args.args[0])
    assert "case_incidents" in query and "active_case_id" in query
    assert "incident_diagnoses" not in query and "latest_diagnosis_id" not in query
    kwargs = follow.await_args.kwargs
    assert kwargs["automatic"] is automatic
    assert kwargs["incident_policy"] is (executor.incident_policy if automatic else None)
    follow.return_value = None
    assert await scanner.follow_current(executor, tenant, cid, automatic=automatic) == []
