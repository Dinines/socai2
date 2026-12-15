"""One explicit request to prepare question memory and run its eligible analysis."""

from typing import Literal
from uuid import uuid5

from .baseline_contracts import Contract
from .baseline_store import StoreError
from .investigation_answer_contracts import MemoryAnalysisReceipt, MemoryAnalysisRequest
from .investigation_context_contracts import (
    MemoryContextReceipt,
    MemoryContextRequest,
    PendingContextRequest,
    PreparedContext,
)


class MemoryRunReceipt(Contract):
    context: MemoryContextReceipt
    analysis: MemoryAnalysisReceipt | None = None
    blocked_reason: Literal["context_blocked", "incomplete_coverage"] | None = None


def analysis_key(prepared_id):
    return uuid5(prepared_id, "socai2.memory-run.analysis.v1")


def _blocked(context: PreparedContext) -> MemoryRunReceipt | None:
    receipt = context.receipt()
    count = receipt.packet_count
    expected_mode = "blocked" if not count else "single" if count == 1 else "batched"
    if receipt.mode != expected_mode or bool(context.gaps) != (
        receipt.coverage == "partial"
    ):
        raise StoreError("memory_context_invalid")
    if not count:
        return MemoryRunReceipt(context=receipt, blocked_reason="context_blocked")
    if receipt.coverage != "complete":
        return MemoryRunReceipt(context=receipt, blocked_reason="incomplete_coverage")
    return None


async def run_memory(
    service, tenant_id, case_id, request, *, actor, profile_path, workflow, gateway
):
    if isinstance(request, PendingContextRequest):
        prepare = service.prepare_pending_investigation_context
    elif isinstance(request, MemoryContextRequest):
        prepare = service.prepare_investigation_context
    else:
        raise StoreError("memory_context_invalid", 422)

    receipt = await prepare(
        tenant_id,
        case_id,
        request,
        actor=actor,
        profile_path=profile_path,
        workflow=workflow,
    )
    context = await service.read_investigation_context(
        tenant_id, case_id, receipt.artifact_id
    )
    if (
        context.case_id != case_id
        or context.run_id != request.run_id
        or context.actor_id != actor.user_id
        or context.receipt() != receipt
        or (
            isinstance(request, MemoryContextRequest)
            and (
                context.context_artifact_id != request.context_artifact_id
                or context.sequence != request.expected_sequence
            )
        )
    ):
        raise StoreError("memory_run_mismatch")
    blocked = _blocked(context)
    if blocked:
        return blocked

    # The context and analysis have separate durable claims. Re-entering here
    # after a timeout must find the original analysis, even if still unknown.
    command = MemoryAnalysisRequest(
        operation_key=analysis_key(receipt.artifact_id),
        prepared_artifact_id=receipt.artifact_id,
    )
    analyze = (
        service.analyze_investigation_context
        if receipt.mode == "single"
        else service.analyze_investigation_batches
    )
    # Analysis owns its own immutable inputs. Drop the potentially large view
    # before entering it, then verify persisted bindings on both new and
    # replayed claims through exactly the same read path.
    del context
    analysis = await analyze(tenant_id, case_id, command, actor=actor, gateway=gateway)
    saved = await service.read_investigation_memory_run(
        tenant_id, case_id, receipt.artifact_id
    )
    if (
        saved.context != receipt
        or saved.analysis is None
        or saved.analysis.analysis_id != analysis.analysis_id
    ):
        raise StoreError("memory_run_mismatch")
    return saved


async def read_memory_run(store, case_id, prepared_artifact_id):
    receipt, _, _ = await read_memory_result(store, case_id, prepared_artifact_id)
    return receipt


async def read_memory_result(
    store, case_id, prepared_artifact_id, *, allow_unclaimed=False
):
    """Read the original receipt and its verified parts in one snapshot."""
    from . import investigation_answer_store as singles
    from . import investigation_batch_store as batches
    from .investigation_context import read_context

    context = await read_context(store, case_id, prepared_artifact_id)
    blocked = _blocked(context)
    if blocked:
        return blocked, context, None

    try:
        if context.mode == "single":
            identity = singles.analysis_id_for(case_id, prepared_artifact_id)
            record = await singles.read_analysis(
                store, case_id, identity, expected_scope_revision=context.scope_revision
            )
            binding = record
        else:
            identity = batches.analysis_id_for(case_id, prepared_artifact_id)
            record = await batches.read_batches(store, case_id, identity)
            binding = record.claim
            if binding.scope_revision != context.scope_revision:
                raise StoreError("memory_run_mismatch")
    except StoreError as exc:
        if allow_unclaimed and exc.code in {
            "memory_analysis_not_found",
            "memory_batch_not_found",
        }:
            return MemoryRunReceipt(context=context.receipt()), context, None
        raise

    if (
        record.receipt.analysis_id != identity
        or binding.case_id != case_id
        or binding.run_id != context.run_id
        or binding.service_origin != context.service_origin
        or binding.prepared_artifact_id != prepared_artifact_id
        or binding.sequence != context.sequence
    ):
        raise StoreError("memory_run_mismatch")
    return (
        MemoryRunReceipt(context=context.receipt(), analysis=record.receipt),
        context,
        record,
    )
