"""Explicit analysis of complete, multi-packet investigation memory."""

import asyncio
from collections import defaultdict
from time import monotonic

from .baseline_analysis import budget_reason
from .baseline_capacity import remaining_seconds
from .baseline_store import StoreError
from .investigation_answer_gateway import execute_call, prepare_call
from .investigation_answers import _current
from .investigation_batch_contracts import (
    CLAIM_SCHEMA,
    REQUEST_SCHEMA,
    RESPONSE_SCHEMA,
    RESULT_SCHEMA,
    BatchAttempt,
    BatchClaim,
    BatchContinuation,
    BatchContinuationRequest,
    PacketDecision,
)
from .investigation_batch_projection import (
    plan_batches,
    prepare_batch_input,
    review_batch,
)
from .investigation_batch_store import (
    ACTION,
    analysis_id_for,
    prior_claim,
    read_batches,
    reused_reviews,
    save_part,
    summarize,
    summary_payload,
)
from .investigation_catalog import build_catalog
from .investigation_context import read_context
from .investigation_periodic import request_intent
from .investigation_recheck import material_digest
from .investigation_task_budget import claim_budget, execution_origin
from .runtime_policy import active_policy


def bound_plan(context, catalog, *, recorded=None):
    """Every field must belong to the exact material in the frozen Run."""
    plan = plan_batches(context, recorded=recorded)
    members = {
        str(member.alert_id): (str(member.material_id), member.revision)
        for member in catalog.alerts
        if member.available
    }
    if any(
        members.get(field["alert_id"]) != (field["material_id"], field["revision"])
        for field in plan.mapping.values()
    ):
        raise StoreError("memory_field_version_mismatch")
    return plan


def _reservation(policy, steps, final=None, *, measured=None):
    count = sum(step.phase == "synthesis" for step in steps)
    # Only live task plans have an end-of-run allowance. Before the first send,
    # each independent future packet/whole is metered on its real wire. The
    # synthesis needs accepted reviews, so keep its configured allowance.
    known = ([measured[s.number] for s in steps if s.phase != "synthesis"]
             if measured is not None else [])
    if not count and not known:
        return final
    model = policy.model
    per_call = (
        model.final_reserved_input_tokens
        + model.output_tokens["Deep"]
        + model.tokenizer["safety_tokens"]
    )
    local = {
        "model_calls": count + len(known),
        "reserved_tokens": count * per_call + sum(known),
        "seconds": (count * policy.final_reserve_seconds + len(known)
                    if measured is not None else policy.final_reserve_seconds),
    }
    return {key: value + (final or {}).get(key, 0) for key, value in local.items()}


async def _future_charges(service, tenant_id, gateway, plan, context, limits, policy, baseline, final):
    """The first step is measured by _prepare. Never fabricate synthesis inputs."""
    if not final:
        return None
    pending = plan.steps[1:]
    reserve = _reservation(policy, pending, final)
    measured = {}
    for step in pending:
        if step.phase == "synthesis":
            continue
        messages, schema, _ = prepare_batch_input(context, plan, step, {})
        async with service.transaction(tenant_id, readonly=True) as store:
            now = await store.now()
        _, request = await prepare_call(
            service, tenant_id, gateway, messages, schema, now,
            limits=limits, used=baseline, reservation=reserve,
        )
        measured[step.number] = request["measurement"]["reserved_total_tokens"]
    return measured


async def _prepare(
    service,
    tenant_id,
    gateway,
    claim,
    context,
    step,
    reviews,
    limits,
    attempts,
    reservation,
    baseline,
):
    messages, schema, compression = prepare_batch_input(
        context, claim.plan, step, reviews
    )
    async with service.transaction(tenant_id, readonly=True) as store:
        now = await store.now()
        seconds = remaining_seconds(limits, now, reservation)
    if seconds <= 0:
        raise StoreError(
            "final_model_time_reserved" if reservation else "deadline_reached", 422
        )
    used = baseline + [
        {"kind": "model", "state": "completed", "usage": a.response["usage"],
         "reserved_tokens": a.request["measurement"]["reserved_total_tokens"]}
        for a in attempts
    ]
    try:
        async with asyncio.timeout(seconds):
            gateway, request = await prepare_call(
                service,
                tenant_id,
                gateway,
                messages,
                schema,
                now,
                limits=limits,
                used=used,
                reservation=reservation,
            )
    except TimeoutError:
        raise StoreError("deadline_reached", 422) from None
    if request["policy_id"] != claim.policy_id:
        raise StoreError("memory_batch_policy_changed")
    if compression:
        # Private audit metadata is not part of the provider wire or its meter.
        request = {**request, "compression": compression.model_dump(mode="json")}
    async with service.transaction(tenant_id) as store:
        case = await store.case(claim.case_id)
        if not await _current(store, case, context, claim.material_digest):
            raise StoreError("memory_context_changed")
        before_save = monotonic()
        now = await store.now()
        reason = budget_reason(
            used,
            limits,
            request["measurement"]["wire_bytes"],
            now,
            reserve_calls=reservation["model_calls"] if reservation else 0,
            reservation=reservation,
            measurement=request["measurement"],
        )
        if reason:
            raise StoreError(reason, 422)
        request_id = await save_part(
            store, claim, REQUEST_SCHEMA, {"request": request}, now, step.number
        )
    remaining = remaining_seconds(limits, now, reservation) - (
        monotonic() - before_save
    )
    return gateway, request_id, request, remaining


async def _execute(
    service, tenant_id, gateway, claim, context, limits, policy, baseline, final
):
    attempts, issues = [], []
    carried = reused_reviews(claim)
    reviews = dict(carried)
    steps = claim.plan.steps
    if len(baseline) + len(steps) - len(carried) > limits.max_model_calls:
        return [], ["model_call_budget_exhausted"]
    try:
        measured = await _future_charges(
            service, tenant_id, gateway, claim.plan, context, limits, policy, baseline, final)
    except StoreError as exc:
        return [], [exc.code]
    for step in steps:
        if step.number in carried:
            continue
        reservation = _reservation(policy, steps[step.number :], final, measured=measured)
        try:
            gateway, request_id, request, remaining = await _prepare(
                service,
                tenant_id,
                gateway,
                claim,
                context,
                step,
                reviews,
                limits,
                attempts,
                reservation,
                baseline,
            )
        except StoreError as exc:
            issues.append(f"{exc.code}:{step.number}")
            if (
                exc.code == "memory_batch_inputs_unavailable"
                and step.phase == "synthesis"
            ):
                # One question's failed check need not prevent the next question.
                continue
            break
        response = await execute_call(gateway, request, remaining)
        review = None
        if response["execution"] == "returned" and response["error"] is None:
            review = review_batch(response["content"], claim.plan, step, reviews)
            reviews[step.number] = review
        async with service.transaction(tenant_id) as store:
            response_id = await save_part(
                store,
                claim,
                RESPONSE_SCHEMA,
                {
                    "response": response,
                    "review": review.model_dump(mode="json") if review else None,
                },
                await store.now(),
                step.number,
            )
        attempts.append(
            BatchAttempt(
                step_number=step.number,
                request_id=request_id,
                response_id=response_id,
                request=request,
                response=response,
                review=review,
            )
        )
        if review is None:
            issues.append(
                f"{response['error'] or 'model_result_unavailable'}:{step.number}"
            )
            break
    return attempts, issues


async def _frozen_inputs(store, case_id, prepared_id):
    context = await read_context(store, case_id, prepared_id)
    original_id, original = await store.read_context_record(case_id, context.run_id)
    if original_id != context.context_artifact_id:
        raise StoreError("memory_context_changed")
    catalog = build_catalog(context.run_id, original_id, original)
    pointers = material_digest((a.alert_id, a.material_id) for a in catalog.alerts)
    return context, catalog, pointers


async def _original_packets(store, record, allowed):
    claim = record.claim
    previous, catalog, pointers = await _frozen_inputs(
        store, claim.case_id, claim.prepared_artifact_id
    )
    if (
        previous.run_id != claim.run_id
        or previous.service_origin != claim.service_origin
        or previous.sequence != claim.sequence
        or previous.scope_revision != claim.scope_revision
        or pointers != claim.material_digest
        or bound_plan(previous, catalog, recorded=claim.plan) != claim.plan
    ):
        raise StoreError("memory_batch_source_invalid")
    return previous, record, allowed


async def _continuation(store, command, context, plan, policy):
    from .investigation_packet_reuse import decide_packets

    previous = await read_batches(store, context.case_id, command.previous_analysis_id)
    prior = previous.claim
    targets = {s.question_id: s.version for s in plan.steps if s.phase == "packet"}
    versions = {s.question_id: s.version for s in prior.plan.steps}
    if (
        not targets
        or not targets.keys() <= versions.keys()
        or prior.sequence >= context.sequence
        or prior.scope_revision > context.scope_revision
        or any(version < versions[qid] for qid, version in targets.items())
        or not any(version > versions[qid] for qid, version in targets.items())
        or previous.completed_at is None
        or previous.completed_at > context.captured_at
    ):
        raise StoreError("memory_batch_continuation_scope")
    unavailable = None
    if prior.policy_id != policy.identity:
        unavailable = "policy_changed"
    elif previous.receipt.freshness != "current":
        unavailable = "prior_unverified"
    if unavailable:
        decisions = [
            PacketDecision(step_number=s.number, reason=unavailable)
            for s in plan.steps
            if s.phase == "packet"
        ]
    else:
        local = {
            s.number
            for s in prior.plan.steps
            if s.phase == "packet" and s.question_id in targets
        }
        # Follow direct references to real generations only. Do not recursively
        # copy a chain of rewritten aliases, count prior usage or import a verdict.
        origins = defaultdict(set)
        if prior.continuation:
            for decision in prior.continuation.decisions:
                if decision.step_number not in local or not decision.reuse:
                    continue
                reuse = decision.reuse
                local.remove(decision.step_number)
                origins[reuse.source_analysis_id].add(reuse.source_step_number)
        sources = [await _original_packets(store, previous, local)]
        for identity, numbers in origins.items():
            source = await read_batches(store, context.case_id, identity)
            if (
                source.claim.sequence >= prior.sequence
                or source.completed_at is None
                or source.completed_at > prior.started_at
                or source.receipt.freshness != "current"
                or source.claim.policy_id != policy.identity
                or not numbers <= {a.step_number for a in source.attempts}
            ):
                raise StoreError("memory_batch_source_invalid")
            sources.append(await _original_packets(store, source, numbers))
        decisions = decide_packets(context, plan, sources)
    return BatchContinuation(
        previous_analysis_id=prior.analysis_id,
        previous_prepared_artifact_id=prior.prepared_artifact_id,
        previous_run_id=prior.run_id,
        previous_sequence=prior.sequence,
        decisions=decisions,
    )


async def analyze_batches(service, tenant_id, case_id, command, actor, gateway):
    identity = analysis_id_for(case_id, command.prepared_artifact_id)
    async with service.transaction(tenant_id) as store:
        origin = await execution_origin(service, store, case_id, actor, command)
        intent = request_intent(case_id, actor.user_id, command, origin)
        case = await store.case(case_id)
        prior = await prior_claim(
            store, case_id, identity, command.operation_key, intent
        )
        if prior is not None:
            return prior
        policy = active_policy()
        context, catalog, pointers = await _frozen_inputs(
            store, case_id, command.prepared_artifact_id
        )
        if not await _current(store, case, context, pointers):
            raise StoreError("memory_context_changed")
        decision = await claim_budget(store, context, command, actor)
        baseline = [step.step() for step in decision.baseline] if decision else []
        final = decision.final_reservation if decision else None
        plan = bound_plan(context, catalog)
        continuation = None
        if isinstance(command, BatchContinuationRequest):
            continuation = await _continuation(store, command, context, plan, policy)
        started = await store.now()
        limits = (
            decision.limits
            if decision
            else policy.case.limits(started, policy.identity)
        )
        if decision:
            if started >= limits.deadline_at:
                raise StoreError("deadline_reached", 422)
            if len(baseline) + len(plan.steps) > limits.max_model_calls:
                raise StoreError("model_call_budget_exhausted", 422)
            if (
                final
                and len(baseline) + len(plan.steps) + final["model_calls"]
                > limits.max_model_calls
            ):
                raise StoreError("final_model_call_reserved", 422)
            if (
                final
                and remaining_seconds(
                    limits, started, _reservation(policy, plan.steps[1:], final)
                )
                <= 0
            ):
                raise StoreError("final_model_time_reserved", 422)
        claim = BatchClaim(
            analysis_id=identity,
            operation_key=command.operation_key,
            case_id=case_id,
            run_id=context.run_id,
            actor_id=actor.user_id,
            service_origin=origin,
            prepared_artifact_id=context.artifact_id,
            sequence=context.sequence,
            scope_revision=context.scope_revision,
            material_digest=pointers,
            started_at=started,
            deadline_at=limits.deadline_at,
            policy_id=policy.identity,
            plan=plan,
            continuation=continuation,
        )
        reused_reviews(claim)
        body = claim.model_dump(mode="json", exclude_unset=True)
        await save_part(store, claim, CLAIM_SCHEMA, body, started)
        await store.event(
            case_id,
            command.operation_key,
            actor.snapshot(),
            ACTION,
            {"request_hash": intent, "analysis_id": str(identity)},
            [],
        )

    attempts, issues = await _execute(
        service, tenant_id, gateway, claim, context, limits, policy, baseline, final
    )
    async with service.transaction(tenant_id) as store:
        case = await store.case(case_id)
        current = await _current(store, case, context, pointers)
        now = await store.now()
        record = summarize(
            claim, attempts, "current" if current else "stale", issues, now
        )
        await save_part(store, claim, RESULT_SCHEMA, summary_payload(record), now)
        return record.receipt
