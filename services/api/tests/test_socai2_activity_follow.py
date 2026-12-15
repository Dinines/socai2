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
    item = SimpleNamespace(linked_from_case=True, analysis_material=None)
    capture = AsyncMock(return_value=SimpleNamespace(incidents={str(iid): item}))
    follow = AsyncMock(return_value=object())
    monkeypatch.setattr(scanner, "capture", capture)
    monkeypatch.setattr(scanner.case_relations, "follow", follow)
    return executor, tenant, cid, item, db, capture, follow


@pytest.mark.parametrize("with_policy", [False, True])
async def test_legacy_waits_for_linked_terminal_material(scan, with_policy):
    executor, tenant, cid, item, _, capture, follow = scan
    if with_policy:
        executor.incident_policy = SimpleNamespace()
    assert await scanner.follow_current(executor, tenant, cid, automatic=True) == []
    item.analysis_material = object()
    item.linked_from_case = False
    assert await scanner.follow_current(executor, tenant, cid, automatic=True) == []
    follow.assert_not_awaited()
    item.linked_from_case = True
    assert await scanner.follow_current(executor, tenant, cid, automatic=True) == [follow.return_value]
    assert capture.await_count == 3
    assert follow.await_args.kwargs["incident_policy"] is getattr(executor, "incident_policy", None)


@pytest.mark.parametrize("automatic", [False, True])
async def test_follow_forwards_only_automatic_policy_and_honors_locked_refusal(scan, automatic):
    executor, tenant, cid, _, db, capture, follow = scan
    executor.incident_policy = SimpleNamespace(activity=object())
    follow.return_value = None
    assert await scanner.follow_current(executor, tenant, cid, automatic=automatic) == []
    capture.assert_not_awaited()
    follow.assert_awaited_once()
    kwargs = follow.await_args.kwargs
    assert kwargs["automatic"] is automatic
    assert kwargs["incident_policy"] is (executor.incident_policy if automatic else None)
    assert ("case_incidents" in str(db.execute.await_args.args[0])) is automatic
