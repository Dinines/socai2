"""Select immutable question inputs, assemble outside locks, publish if still current."""

import asyncio
from pathlib import Path
from uuid import uuid5

from pydantic import ValidationError
from sqlalchemy import select

from .baseline_capacity import remaining_seconds
from .baseline_context import reference
from .baseline_store import F, StoreError, digest, encoded
from .investigation_catalog import build_catalog
from .investigation_context_contracts import (
    SCHEMA,
    ContextProfile,
    MemoryContextReceipt,
    MemoryContextRequest,
    PendingContextRequest,
    PreparedContext,
    answer_protocol_for,
)
from .investigation_context_inputs import (
    historical_answers,
    read_materials,
    select_questions,
)
from .investigation_context_packets import ContextWork
from .investigation_continuations import read_plan
from .investigation_memory import active_fields
from .investigation_memory_store import current_materials_match, read_memory
from .investigation_periodic import request_intent
from .investigation_recheck import material_digest
from .investigation_revision import find_revisions
from .investigation_task_budget import (
    context_operation,
    execution_origin,
    in_flight,
    read_decision,
)

ACTION = "investigation_context_prepared"


async def _prior(store, case_id, key, intent):
    prior = await store.receipt(case_id, key, ACTION)
    if prior is None:
        return None
    if prior["request_hash"] != intent:
        raise StoreError("operation_key_conflict")
    return MemoryContextReceipt.model_validate(prior["outcome"])


async def _current_memory(store, case_id, case, expected):
    if case["handling_status"] == "resolved":
        raise StoreError("resolved_case_memory_read_only")
    state = await read_memory(store, case_id)
    if expected is not None and state.sequence != expected:
        raise StoreError("memory_context_changed")
    return state


def pending_question_ids(plan, state):
    """Share the frozen order and completed-sibling rule with read-only previews."""
    if plan.case_id != state.case_id or plan.sequence > state.sequence:
        raise StoreError("memory_context_changed")
    questions = {q.question_id: q for q in state.questions}
    ready = []
    for item in plan.entries:
        if item.blocked_reason is not None:
            continue
        question = questions.get(item.question_id)
        if question is None:
            raise StoreError("memory_context_changed")
        # A sibling may already have been reviewed using this round. Do not
        # discard pending changes that arrived *after* the round was frozen.
        if (
            question.last_recheck_sequence is not None
            and question.last_recheck_sequence > plan.sequence
            and not question.pending_inflow_sequences
            and not question.pending_revision_sequences
        ):
            continue
        ready.append(item.question_id)
    return ready


def pending_request(request, context_id, context, state):
    plan = read_plan(context)
    if plan is None:
        raise StoreError("memory_continuation_not_found", 404)
    ready = pending_question_ids(plan, state)
    if not ready:
        if any(item.blocked_reason for item in plan.entries):
            raise StoreError("memory_continuation_blocked")
        raise StoreError("memory_recheck_not_needed")
    # An assignment may advance the case without changing the selected questions.
    # select_questions checks each frozen version and every pending change.
    return MemoryContextRequest(
        operation_key=request.operation_key,
        run_id=request.run_id,
        context_artifact_id=context_id,
        expected_sequence=state.sequence,
        question_ids=ready,
    )


def load_profile(profile_path):
    try:
        return ContextProfile.model_validate_json(Path(profile_path).read_bytes())
    except (OSError, ValidationError, TypeError):
        raise StoreError("memory_context_profile_invalid", 422) from None


def context_intent(case_id, actor_id, request, profile, origin=None):
    return request_intent(
        case_id, actor_id, request, origin, profile=profile.model_dump(mode="json")
    )


async def prepare_context(
    service, tenant_id, case_id, request, actor, profile_path, workflow
):
    decision = in_flight.get()
    if decision is None:
        return await _prepare(
            service, tenant_id, case_id, request, actor, profile_path, workflow
        )
    if decision.case_id != case_id or decision.request() != request:
        raise StoreError("memory_run_mismatch")
    async with service.transaction(tenant_id, readonly=True) as store:
        seconds = remaining_seconds(
            decision.limits, await store.now(), decision.final_reservation
        )
    if seconds <= 0:
        raise StoreError("final_model_time_reserved", 422)
    try:
        async with asyncio.timeout(seconds):
            return await _prepare(
                service, tenant_id, case_id, request, actor, profile_path, workflow
            )
    except TimeoutError:
        raise StoreError("final_model_time_reserved", 422) from None


async def _prepare(service, tenant_id, case_id, request, actor, profile_path, workflow):
    # Task-bound callers use the exact profile validated at application startup.
    profile = (
        profile_path
        if isinstance(profile_path, ContextProfile)
        else load_profile(profile_path)
    )
    async with service.transaction(tenant_id, readonly=True) as store:
        origin = await execution_origin(service, store, case_id, actor, request)
        intent = context_intent(case_id, actor.user_id, request, profile, origin)
        case = await store.case(case_id, lock=False)
        prior = await _prior(store, case_id, request.operation_key, intent)
        if prior:
            return prior
        pending = isinstance(request, PendingContextRequest)
        state = await _current_memory(
            store, case_id, case, None if pending else request.expected_sequence
        )
        context_id, context = await store.read_context_record(case_id, request.run_id)
        if pending:
            request = pending_request(request, context_id, context, state)
        catalog = build_catalog(request.run_id, context_id, context)
        revision = context.case.get("scope_revision")
        if (
            context_id != request.context_artifact_id
            or catalog.case_id != case_id
            or type(revision) is not int
            or revision != case["scope_revision"]
            or set(context.scope.alert_ids) != await store.members(case_id)
        ):
            raise StoreError("memory_context_changed")
        selected = await select_questions(store, state, request, context, catalog)
        if request.operation_key == context_operation(request.run_id):
            decision = await read_decision(store, case_id, request.run_id)
            if (
                not decision
                or decision.reason
                or (decision.final_reservation and decision != in_flight.get())
                or decision.request() != request
                or decision.actor_id != actor.user_id
                or decision.service_origin != origin
                or decision.profile_sha256 != digest(profile.model_dump(mode="json"))
            ):
                raise StoreError("memory_run_mismatch")
            selected = await historical_answers(store, state, selected)
        member_ids = set().union(*(s.members for s in selected))
        materials = await read_materials(store, catalog, member_ids, context)
        pointers = material_digest((a.alert_id, a.material_id) for a in catalog.alerts)

    work = ContextWork(service, tenant_id, state, context, selected, materials, profile)
    packets = work.finish(await workflow(work, max_concurrency=profile.max_concurrency))
    artifact_id = uuid5(case_id, f"{SCHEMA}:{request.operation_key}")
    async with service.transaction(tenant_id) as store:
        case = await store.case(case_id)
        prior = await _prior(store, case_id, request.operation_key, intent)
        if prior:
            return prior
        await _current_memory(store, case_id, case, request.expected_sequence)
        if (
            revision != case["scope_revision"]
            or not await current_materials_match(store, case_id, pointers)
            or await find_revisions(
                store, (ref for s in selected for ref in active_fields(s.memory))
            )
        ):
            raise StoreError("memory_context_changed")
        snapshot = PreparedContext(
            artifact_id=artifact_id,
            case_id=case_id,
            run_id=request.run_id,
            context_artifact_id=context_id,
            sequence=state.sequence,
            scope_revision=revision,
            actor_id=actor.user_id,
            service_origin=origin,
            captured_at=await store.now(),
            profile=profile,
            mode="blocked"
            if not packets
            else "single"
            if len(packets) == 1
            else "batched",
            coverage="partial" if work.gaps else "complete",
            answer_protocol=answer_protocol_for(packets, work.gaps),
            sources=work.sources,
            packets=packets,
            gaps=work.gaps,
            history=work.history,
        )
        receipt = snapshot.receipt()
        await store.save_input_artifact(
            case_id,
            None,
            artifact_id,
            snapshot.model_dump(mode="json"),
            kind="source_snapshot",
            schema=SCHEMA,
            captured_at=snapshot.captured_at,
            refs=[reference("artifact", context_id, "execution_receipt")],
            actor_id=actor.user_id,
        )
        await store.event(
            case_id,
            request.operation_key,
            actor.snapshot(),
            ACTION,
            {"request_hash": intent, "outcome": receipt.model_dump(mode="json")},
            [],
        )
    return receipt


async def read_context(store, case_id, artifact_id) -> PreparedContext:
    row = await store.one(
        select(F).where(
            *store.where(
                F,
                F.c.case_id == case_id,
                F.c.id == artifact_id,
                F.c.run_id.is_(None),
                F.c.step_id.is_(None),
                F.c.kind == "source_snapshot",
                F.c.schema_version == SCHEMA,
            )
        )
    )
    if row is None:
        raise StoreError("memory_context_not_found", 404)
    content = row["content_json"]
    if (
        row["material_state"] != "complete"
        or row["blob_ref"] is not None
        or not isinstance(content, dict)
        or row["size_bytes"] != len(encoded(content))
        or row["sha256"] != digest(content)
    ):
        raise StoreError("memory_context_invalid")
    try:
        result = PreparedContext.model_validate(content)
        result.receipt()
    except (ValidationError, KeyError):
        raise StoreError("memory_context_invalid") from None
    if (
        result.artifact_id != artifact_id
        or result.case_id != case_id
        or result.actor_id != row["created_by"]
        or result.captured_at != row["captured_at"]
        or any(
            p.number != i
            or p.bytes_used > result.profile.max_packet_bytes
            or p.bytes_used != len(encoded(p.view))
            for i, p in enumerate(result.packets, 1)
        )
    ):
        raise StoreError("memory_context_invalid")
    if result.service_origin is not None:
        decision = await read_decision(store, case_id, result.run_id)
        if decision is None:
            raise StoreError("memory_run_mismatch")
        decision.check_context(result)
        intent = context_intent(
            case_id, None, decision.request(), result.profile, result.service_origin
        )
        if (
            await _prior(store, case_id, decision.context_operation_key, intent)
            != result.receipt()
        ):
            raise StoreError("memory_run_mismatch")
    return result
