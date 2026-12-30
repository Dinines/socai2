"""One explicit investigation request owns one context and one analysis route."""

import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, sentinel
from uuid import UUID, uuid4

import pytest
import test_socai2_investigation_answer_service as singles
import test_socai2_investigation_batch_service as batches
from app.socai2.baseline_contracts import Actor
from app.socai2.baseline_store import StoreError, digest, encoded
from app.socai2.case_service import CaseService
from app.socai2.investigation_context_contracts import (
    MemoryContextRequest,
    PendingContextRequest,
)
from app.socai2.investigation_memory_run import MemoryRunReceipt

profile, frozen, history = batches.profile, batches.frozen, batches.history
context, batched, setup = batches.context, batches.batched, batches.setup
submission, single, job = singles.submission, singles.job, batches.job


@pytest.fixture(params=[("explicit", "single"), ("pending", "batched")])
def route(request, context, batched, single, job,history):
    source, mode = request.param
    snapshot = batched if mode == "batched" else context
    case, tenant = snapshot.case_id, job.store.tenant_id
    actor = Actor(user_id=snapshot.actor_id, name=uuid4().hex)
    if source == "pending":
        command = PendingContextRequest(operation_key=uuid4(), run_id=snapshot.run_id)
    else:
        command = MemoryContextRequest(
            operation_key=uuid4(),
            run_id=snapshot.run_id,
            context_artifact_id=snapshot.context_artifact_id,
            expected_sequence=snapshot.sequence,
            question_ids=[
                item["question_id"]
                for item in snapshot.sources.values()
                if "question_id" in item
            ],
        )

    # Share the batch service's keyed artifact store and the existing fake gateways.
    store, service = job.store, CaseService(None)
    stored = store.one
    transactions = []
    result = SimpleNamespace(snapshot=snapshot, command=command, rows=job.rows)

    async def one(statement):
        if snapshot.artifact_id in statement.compile().params.values():
            body = result.snapshot.model_dump(mode="json")
            return {
                "material_state": "complete",
                "blob_ref": None,
                "content_json": body,
                "size_bytes": len(encoded(body)),
                "sha256": digest(body),
                "created_by": snapshot.actor_id,
                "captured_at": snapshot.captured_at,
            }
        row = await stored(statement)
        return {**row, "blob_ref": None} if row is not None else None

    @asynccontextmanager
    async def transaction(tenant_id, *, readonly=False):
        assert tenant_id == tenant
        transactions.append(readonly)
        yield store

    store.one = one
    service.transaction, service.actor = transaction, AsyncMock()
    service.write_investigation_memory = AsyncMock(side_effect=AssertionError)
    result.prepare = AsyncMock(return_value=snapshot.receipt())
    unexpected = AsyncMock(side_effect=AssertionError)
    if source == "pending":
        service.prepare_pending_investigation_context = result.prepare
        service.prepare_investigation_context = unexpected
    else:
        service.prepare_investigation_context = result.prepare
        service.prepare_pending_investigation_context = unexpected
    if mode == "batched":
        service.analyze_investigation_context = unexpected
        result.dispatch, result.fresh = job.gateway.complete, job.fresh
        result.calls = len(job.plan.steps)
    else:
        store.db = history
        service.analyze_investigation_batches = unexpected
        result.dispatch, result.fresh = single.dispatch, single.fresh
        result.calls = 1

    async def run():
        return await service.run_investigation_memory(
            tenant,
            case,
            command,
            actor=actor,
            profile_path=sentinel.profile,
            workflow=sentinel.workflow,
            gateway=job.gateway,
        )

    async def read():
        start = len(transactions)
        try:
            return await service.read_investigation_memory_run(
                tenant, case, snapshot.artifact_id
            )
        finally:
            assert transactions[start:] == [True]

    result.run, result.read = run, read
    return result


async def test_run_dispatches_once_and_reads_the_same_candidates(route):
    receipt = await route.run()
    assert isinstance(receipt, MemoryRunReceipt) and receipt.blocked_reason is None
    assert receipt.context == route.snapshot.receipt()
    assert receipt.analysis.delivery == "complete" and receipt.analysis.candidate_count
    assert route.prepare.await_args.args[2] == route.command
    claim = route.rows[0]["content_json"]
    assert UUID(claim["prepared_artifact_id"]) == receipt.context.artifact_id
    assert UUID(claim["operation_key"]) != route.command.operation_key
    count = len(route.rows)
    assert await route.read() == receipt
    assert await route.run() == receipt
    assert len(route.rows) == count and route.dispatch.await_count == route.calls


@pytest.mark.parametrize(
    "route", [("pending", "single"), ("explicit", "batched")], indirect=True
)
async def test_interrupted_claim_is_readable_and_replay_never_resends(route):
    route.dispatch.side_effect = asyncio.CancelledError
    with pytest.raises(asyncio.CancelledError):
        await route.run()
    count = len(route.rows)
    saved = await route.read()
    assert saved.analysis.execution == "unknown" and saved.analysis.delivery == "none"
    assert saved.blocked_reason is None
    assert await route.run() == saved
    assert len(route.rows) == count
    route.dispatch.assert_awaited_once()


@pytest.mark.parametrize("blocked", [True, False])
async def test_incomplete_or_blocked_context_never_enters_analysis(route, blocked):
    updates = {"coverage": "partial", "gaps": [{"reason": "packet_budget"}]}
    if blocked:
        updates.update(mode="blocked", packets=[])
    route.snapshot = route.snapshot.model_copy(update=updates)
    route.prepare.return_value = route.snapshot.receipt()
    receipt = await route.run()
    assert receipt.context == route.snapshot.receipt() and receipt.analysis is None
    assert receipt.blocked_reason == (
        "context_blocked" if blocked else "incomplete_coverage"
    )
    assert await route.read() == receipt
    assert not route.rows
    route.fresh.assert_not_awaited()
    route.dispatch.assert_not_awaited()


async def test_expired_context_does_not_fall_back_or_create_a_claim(route):
    route.fresh.return_value = False
    with pytest.raises(StoreError, match="memory_context_changed"):
        await route.run()
    missing = (
        "memory_batch_not_found"
        if route.snapshot.mode == "batched"
        else "memory_analysis_not_found"
    )
    with pytest.raises(StoreError, match=missing):
        await route.read()
    assert not route.rows
    route.dispatch.assert_not_awaited()


@pytest.mark.parametrize("fault", ["receipt", "mode", "gaps"])
async def test_inconsistent_context_is_rejected_before_analysis(route, fault):
    receipt = route.snapshot.receipt()
    if fault == "receipt":
        route.prepare.return_value = receipt.model_copy(
            update={"packet_count": receipt.packet_count + 1}
        )
        error = "memory_run_mismatch"
    else:
        change = (
            {"mode": "blocked"}
            if fault == "mode"
            else {"gaps": [{"reason": "packet_budget"}]}
        )
        route.snapshot = route.snapshot.model_copy(update=change)
        route.prepare.return_value = route.snapshot.receipt()
        error = "memory_context_invalid"
    with pytest.raises(StoreError, match=error):
        await route.run()
    route.fresh.assert_not_awaited()
    route.dispatch.assert_not_awaited()
    assert not route.rows


@pytest.mark.parametrize("field", ["run_id", "sequence", "scope_revision"])
async def test_read_requires_the_original_analysis_binding(route, field):
    await route.run()
    newer = uuid4() if field == "run_id" else getattr(route.snapshot, field) + 1
    route.snapshot = route.snapshot.model_copy(update={field: newer})
    with pytest.raises(StoreError, match="memory_run_mismatch"):
        await route.read()
    with pytest.raises(StoreError, match="memory_run_mismatch"):
        await route.run()
    assert route.dispatch.await_count == route.calls
