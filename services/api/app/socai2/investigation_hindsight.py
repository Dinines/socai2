"""Explicit fixed-question refresh. Only the SDK invocation runs outside the case lock."""

import asyncio
from time import monotonic

from .baseline_model_view import blocked_message
from .baseline_store import StoreError, digest, encoded
from .investigation_answer_review import PRIOR_DIRECTION
from .investigation_catalog import build_catalog
from .investigation_context import read_context
from .investigation_hindsight_contracts import (
    HistoricalComparison,
    MemoryRefreshReceipt,
    RefreshClaim,
    RefreshLimits,
    RefreshReply,
    RefreshResult,
    refresh_contract_hash,
    sync_errors,
)
from .investigation_hindsight_projection import project, review, source_issues
from .investigation_hindsight_store import (
    bank_for,
    latest_refresh,
    prior_refresh,
    refresh_id_for,
    save_claim,
    save_result,
)
from .investigation_memory_store import current_materials_match, read_memory
from .investigation_recheck import material_digest
from .runtime_policy import active_policy


async def _current(store, case, snapshot, question_id, version, pointers):
    # A scope change outside this one question still invalidates the frozen packet.
    if (
        case["handling_status"] == "resolved"
        or case["scope_revision"] != snapshot.scope_revision
    ):
        return False
    memory = await read_memory(store, snapshot.case_id)
    return (
        memory.sequence == snapshot.sequence
        and any(
            q.question_id == question_id and q.version == version
            for q in memory.questions
        )
        and await current_materials_match(store, snapshot.case_id, pointers)
    )


async def historical_comparison(
    store, context, projection
) -> HistoricalComparison | None:
    """A correction can pause the answer while other, unchanged evidence survives."""
    target = next(iter(projection.mapping.values()))["packet_question"]
    source = context.sources[target]
    previous = source.get("previous_answer_sequences")
    if (
        source.get("answer_sequence") is not None
        or not previous
        or not any(seq > previous[-1] for seq in source.get("correction_sequences", []))
        or not any(
            q["ref"] == target and q["applicability"] == "needs_review"
            for q in context.packets[0].view["questions"]
        )
    ):
        return None
    sequence = previous[-1]
    memory = await read_memory(store, context.case_id, sequence=sequence)
    answer = next(
        (
            q.current_answer
            for q in memory.questions
            if q.question_id == projection.question_id
        ),
        None,
    )
    if answer is None or answer.sequence != sequence:
        raise StoreError("memory_history_invalid")
    # Use the original material identity, never an alias reused after a correction.
    identity = ("alert_id", "material_id", "revision", "path", "role")
    available = {
        tuple(field[k] for k in identity): ref
        for ref, field in projection.mapping.items()
        if not PRIOR_DIRECTION.keys() & set(field["uses"])
    }
    directions = {}
    for direction, fields in (("support", answer.support), ("counter", answer.counter)):
        for field in fields:
            original = field.model_dump(mode="json")
            ref = available.get(tuple(original[k] for k in identity))
            if ref is not None:
                directions[ref] = direction
    if not directions:
        return None
    return HistoricalComparison(answer_sequence=sequence, directions=directions)


def _previous_units(parent):
    if parent is None:
        return {}
    reply = parent.reply
    if reply and reply.execution == "not_sent":
        return parent.previous_units
    # A timeout can leave a partially updated bank. Never reconstruct it by guessing.
    if not reply or sync_errors(parent.plan, reply):
        raise StoreError("memory_refresh_previous_unconfirmed")
    # Native extraction can fail after every field write was confirmed. The SDK
    # keeps the old document, so only the unit receipt can carry forward.
    if reply.execution == "returned" and not reply.error:
        return reply.units
    if (
        reply.execution == "failed"
        and reply.error == "structured_output_failed"
        and not _usage_errors(parent.limits, reply.usage)
    ):
        return reply.units
    raise StoreError("memory_refresh_previous_unconfirmed")


def _limits(policy):
    return RefreshLimits(
        # The investigation call allowance is for Run model steps only.
        max_model_calls=None,
        max_total_tokens=policy.case.max_total_tokens,
        max_output_tokens=policy.model.output_tokens["Deep"],
        context_tokens=policy.model.context_tokens,
        deadline_seconds=policy.case.deadline_seconds,
        single_model_timeout_seconds=policy.single_model_timeout_seconds,
    )


async def _prepare(store, case_id, case, request, identity, actor):
    policy = active_policy()
    context = await read_context(store, case_id, request.prepared_artifact_id)
    original_id, original = await store.read_context_record(case_id, context.run_id)
    if original_id != context.context_artifact_id:
        raise StoreError("memory_context_changed")
    catalog = build_catalog(context.run_id, original_id, original)
    pointers = material_digest((a.alert_id, a.material_id) for a in catalog.alerts)
    qid = request.question_id
    parent = await latest_refresh(store, case_id, qid)
    if parent and (parent.case_id!=case_id or parent.question_id!=qid or
                   (parent.bank_id,parent.model_id)!=bank_for(store.tenant_id,case_id,qid)):
        raise StoreError("memory_refresh_question_mismatch")
    previous_units = _previous_units(parent)
    projection = project(context, qid, parent.projection if parent else None)
    if not await _current(store, case, context, qid, projection.version, pointers):
        raise StoreError("memory_context_changed")
    # Do not derive the installed contract from an attempt that never left us.
    previous_contract_hash = None
    if parent and previous_units:
        previous_contract_hash = (
            parent.previous_contract_hash
            if parent.reply.execution == "not_sent"
            else refresh_contract_hash(
                parent.projection.query, parent.projection.response_schema
            )
        )
    if len(
        encoded(
            [
                projection.query,
                projection.response_schema,
                *projection.documents.values(),
            ]
        )
    ) > policy.model.max_prepared_bytes or any(
        blocked_message(s) for s in (projection.query, *projection.documents.values())
    ):
        raise StoreError("memory_refresh_input_rejected", 422)
    bank, model = bank_for(store.tenant_id, case_id, qid)
    return RefreshClaim(
        **request.model_dump(),
        refresh_id=identity,
        case_id=case_id,
        run_id=context.run_id,
        sequence=context.sequence,
        scope_revision=context.scope_revision,
        material_digest=pointers,
        version=projection.version,
        ordinal=parent.ordinal + 1 if parent else 1,
        actor_id=actor.user_id,
        claimed_at=await store.now(),
        parent_refresh_id=parent.refresh_id if parent else None,
        policy_id=policy.identity,
        limits=_limits(policy),
        bank_id=bank,
        model_id=model,
        previous_units=previous_units,
        previous_contract_hash=previous_contract_hash,
        projection=projection,
        historical_comparison=await historical_comparison(store, context, projection),
    )


async def _dispatch(gateway, plan, seconds):
    if seconds <= 0:
        return RefreshReply(execution="not_sent", error="deadline_before_dispatch")
    try:
        async with asyncio.timeout(seconds):
            reply = await gateway.refresh(plan)
            # Validate the boundary even for a provider returning a plain dictionary.
            return RefreshReply.model_validate(reply)
    except TimeoutError:
        return RefreshReply(execution="unknown", error="refresh_timeout")
    except Exception:  # noqa: BLE001 -- provider exceptions can include prompts or credentials
        return RefreshReply(execution="unknown", error="refresh_execution_unknown")


def _usage_errors(limits, usage):
    if (
        not usage.model_calls
        or usage.input_tokens is None
        or usage.output_tokens is None
    ):
        return ["refresh_usage_unconfirmed"]
    if (
        limits.exceeds_call_limit(usage.model_calls)
        or usage.input_tokens + usage.output_tokens > limits.max_total_tokens
        or usage.output_tokens > limits.max_output_tokens * usage.model_calls
    ):
        return ["refresh_budget_exceeded"]
    return []


def _plan_errors(projection, usage):
    if projection.call_plan is None:
        return []
    stages = usage.stages
    if not stages or set(stages) - {item.stage for item in projection.call_plan}:
        return ["refresh_plan_unconfirmed"]
    embedded = stages.count("embed")
    if (
        embedded != usage.embedding_calls
        or len(stages) - embedded != usage.model_calls
        or "extract" not in stages
        or not {"document", "synthesis"}.intersection(stages[: stages.index("extract")])
    ):
        return ["refresh_plan_unconfirmed"]
    return []


def _result(claim, reply, current, completed_at):
    accepted = reply.execution == "returned" and reply.error is None
    issues = []
    checked = None
    coverage = "unknown"
    if accepted:
        errors = sync_errors(claim.plan, reply)
        coverage = (
            "partial"
            if errors or source_issues(claim.projection, reply)
            else "complete"
        )
        issues.extend(errors)
        issues.extend(_usage_errors(claim.limits, reply.usage))
        issues.extend(_plan_errors(claim.projection, reply.usage))
        checked = review(
            claim.projection, reply, historical_comparison=claim.historical_comparison
        )
        issues.extend(checked.issues)
    else:
        issues.append(reply.error or "refresh_unavailable")
    if not current:
        status = "history"
    elif not accepted or not reply.content:
        status = "unavailable"
    elif issues or coverage != "complete" or checked.status != "candidate":
        status = "needs_review"
    else:
        status = "candidate"
    receipt = MemoryRefreshReceipt(
        refresh_id=claim.refresh_id,
        execution=reply.execution,
        freshness="current" if current else "stale",
        coverage=coverage,
        status=status,
    )
    return RefreshResult(
        receipt=receipt,
        reply=reply,
        review=checked,
        issues=list(dict.fromkeys(issues)),
        completed_at=completed_at,
    )


async def refresh_question(service, tenant_id, case_id, request, actor, gateway):
    identity = refresh_id_for(
        case_id, request.prepared_artifact_id, request.question_id
    )
    intent = digest(
        {
            "request": request.model_dump(mode="json"),
            "actor": str(actor.user_id),
            "case": str(case_id),
        }
    )
    async with service.transaction(tenant_id) as store:
        await service.actor(store, actor)
        case = await store.case(case_id)
        prior = await prior_refresh(store, case_id, request, identity, intent)
        if prior:
            return prior
        if gateway is None:
            raise StoreError("memory_refresh_gateway_required", 422)
        started = monotonic()
        claim = await _prepare(store, case_id, case, request, identity, actor)
        await save_claim(store, claim, actor, intent)

    remaining = claim.limits.deadline_seconds - (monotonic() - started)
    reply = await _dispatch(gateway, claim.plan, remaining)
    async with service.transaction(tenant_id) as store:
        case = await store.case(case_id)
        current = await _current(
            store, case, claim, claim.question_id, claim.version, claim.material_digest
        )
        result = _result(claim, reply, current, await store.now())
        await save_result(store, claim, result)
        return result.receipt
