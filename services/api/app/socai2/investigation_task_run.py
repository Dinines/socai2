"""One durable decision for in-flight Case tasks and completed-task commands."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field, JsonValue

from .baseline_contracts import Actor, Contract
from .baseline_store import StoreError, digest, encoded
from .investigation_answer_contracts import (
    Execution,
    MemoryAnalysisReceipt,
    QuestionReview,
)
from .investigation_batch_contracts import BatchRecord
from .investigation_context_contracts import ContextProfile, MemoryContextReceipt
from .investigation_memory_contracts import CandidateSource
from .investigation_memory_run import read_memory_result
from .investigation_task_budget import (
    STOP,
    TaskDecision,
    bind,
    in_flight,
    operation,
    read_decision,
)


@dataclass(frozen=True)
class TaskMemoryRuntime:
    profile: ContextProfile
    workflow: Callable


class TaskModelCall(Contract):
    step_number: int
    execution: Execution
    reserved_total_tokens: int
    usage_state: str | None
    input_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None
    error: str | None = None


class TaskMemoryReceipt(Contract):
    state: Literal["not_started", "decided", "prepared", "blocked"] | Execution
    decision: TaskDecision | None = None
    context: MemoryContextReceipt | None = None
    gaps: list[dict[str, JsonValue]] = Field(default_factory=list)
    analysis: MemoryAnalysisReceipt | None = None
    candidate_source: CandidateSource | None = None
    questions: list[QuestionReview] = Field(default_factory=list)
    calls: list[TaskModelCall] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)
    reason: str | None = None


def _call(decision, number, request, response):
    try:
        meter = request["measurement"]
        wire = request["wire"]
        if (
            request["policy_id"] != decision.limits.policy_version
            or datetime.fromisoformat(request["deadline_at"])
            != decision.limits.deadline_at
            or meter["body_sha256"] != digest(wire)
            or meter["wire_bytes"] != len(encoded(wire))
            or meter["output_tokens"] != wire["max_tokens"]
            or not 0 < meter["output_tokens"] <= meter["reserved_total_tokens"]
        ):
            raise StoreError("memory_run_mismatch")
        usage = (response or {}).get("usage") or {}
        return TaskModelCall(
            step_number=number,
            execution=response["execution"] if response else "unknown",
            reserved_total_tokens=request["measurement"]["reserved_total_tokens"],
            usage_state=usage.get("usage_state"),
            input_tokens=usage.get("input_tokens"),
            output_tokens=usage.get("output_tokens"),
            total_tokens=usage.get("total_tokens"),
            error=(response or {}).get("error"),
        )
    except (KeyError, TypeError, ValueError):
        raise StoreError("memory_run_mismatch") from None


def _result(decision, context, record):
    receipt = record.receipt
    if isinstance(record, BatchRecord):
        claim = record.claim
        if (
            claim.policy_id != decision.limits.policy_version
            or claim.deadline_at != decision.limits.deadline_at
            or claim.continuation is not None
        ):
            raise StoreError("memory_run_mismatch")
        kind, owner = "batch", claim
        calls = [
            _call(decision, a.step_number, a.request, a.response)
            for a in record.attempts
        ]
    else:
        kind, owner = "single", record
        calls = [_call(decision, 1, record.request, record.response)]
    versions = {q.question_id: q.version for q in decision.binding.questions}
    if (owner.actor_id, owner.service_origin) != (
        decision.actor_id,
        decision.service_origin,
    ) or any(versions.get(q.question_id) != q.version for q in record.questions):
        raise StoreError("memory_run_mismatch")
    source = (
        CandidateSource(kind=kind, analysis_id=receipt.analysis_id)
        if receipt.candidate_count
        else None
    )
    return TaskMemoryReceipt(
        decision=decision,
        state=receipt.execution,
        context=context,
        analysis=receipt,
        candidate_source=source,
        calls=calls,
        questions=record.questions,
        issues=record.issues,
        reason=record.issues[0]
        if receipt.execution != "returned" and record.issues
        else None,
    )


async def read_task(store, case_id, task_id, run_id):
    decision = await read_decision(store, case_id, run_id)
    if decision is None:
        stopped = await store.receipt(case_id, operation(run_id), STOP)
        if stopped is not None:
            if stopped.get("task_id") != str(task_id) or stopped.get("run_id") != str(run_id):
                raise StoreError("memory_run_mismatch")
            return TaskMemoryReceipt(state="blocked", reason=stopped["reason"])
        return TaskMemoryReceipt(state="not_started")
    if decision.binding.task_id != task_id:
        raise StoreError("memory_run_mismatch")
    return await _saved_result(store, decision)


async def _saved_result(store, decision):
    from .investigation_context import ACTION, context_intent

    case_id, run_id = decision.case_id, decision.binding.run_id
    if decision.reason is not None:
        return TaskMemoryReceipt(
            state="blocked", decision=decision, reason=decision.reason
        )
    stopped = await store.receipt(case_id, operation(run_id), STOP)
    reason = None
    if stopped is not None:
        if stopped.get("request_hash") != digest(
            decision.model_dump(mode="json", exclude_unset=True)
        ):
            raise StoreError("memory_run_mismatch")
        reason = stopped["reason"]
    prior = await store.receipt(case_id, decision.context_operation_key, ACTION)
    if prior is None:
        return TaskMemoryReceipt(
            state="blocked" if reason else "decided", decision=decision, reason=reason
        )
    prepared = MemoryContextReceipt.model_validate(prior["outcome"])
    receipt, context, record = await read_memory_result(
        store, case_id, prepared.artifact_id, allow_unclaimed=True
    )
    decision.check_context(context)
    if receipt.context != prepared or prior.get("request_hash") != context_intent(
        case_id,
        decision.actor_id,
        decision.request(),
        context.profile,
        decision.service_origin,
    ):
        raise StoreError("memory_run_mismatch")
    if record is None:
        reason = reason or receipt.blocked_reason
        return TaskMemoryReceipt(
            state="blocked" if reason else "prepared",
            decision=decision,
            context=prepared,
            reason=reason,
            gaps=context.gaps,
        )
    if reason:
        raise StoreError("memory_run_mismatch")
    return _result(decision, prepared, record)


async def task_charges(store, case_id, run_id):
    """Meter only this Run's primary task requests. These are not new RunSteps."""
    decision = await read_decision(store, case_id, run_id)
    if not decision or not decision.final_reservation or decision.reason:
        return []
    saved = await _saved_result(store, decision)
    if saved.analysis is None:
        return []
    charges = {}
    for call in saved.calls:
        key = (saved.analysis.analysis_id, call.step_number)
        if key in charges:
            raise StoreError("memory_run_mismatch")
        usage = {"usage_state": call.usage_state, "total_tokens": call.total_tokens}
        error = call.error
        if call.usage_state == "reported" and (
            any(
                type(n) is not int or n < 0
                for n in (call.input_tokens, call.output_tokens, call.total_tokens)
            )
            or call.total_tokens != call.input_tokens + call.output_tokens
            or call.total_tokens > call.reserved_total_tokens
        ):
            error = "provider_usage_inconsistent"
        charges[key] = {
            "kind": "model",
            "state": "completed" if call.execution == "returned" else call.execution,
            "usage": usage,
            "reserved_tokens": call.reserved_total_tokens,
            "not_executed": call.execution == "not_sent",
            "error": {"code": error},
        }
    return list(charges.values())


async def run_task(
    service, tenant_id, case_id, task_id, run_id, actor, *, current=None, gateway=None
):
    from .case_final_preflight import before_questions
    from .case_update_scanner import AutomaticCaseActor

    runtime = service.task_memory
    scan = current.scan if current else None
    if scan is not None:
        if type(actor) is not AutomaticCaseActor or actor.snapshot() != scan.actor:
            raise StoreError("case_actor_not_in_tenant", 403)
    elif not isinstance(actor, Actor) or not isinstance(actor.user_id, UUID):
        raise StoreError("case_actor_not_in_tenant", 403)
    if runtime is None:
        raise StoreError("memory_task_runtime_not_configured", 503)
    async with service.transaction(tenant_id) as store:
        if scan is None:
            await service.actor(store, actor)
        decision = await bind(
            store, case_id, task_id, run_id, actor, runtime.profile, current=current
        )

    if current and decision is not None and decision.reason is None:
        estimate = await before_questions(service, tenant_id, decision, gateway)
        async with service.transaction(tenant_id) as store:
            decision = await bind(
                store, case_id, task_id, run_id, actor, runtime.profile,
                current=current, measured=(decision, estimate),
            )

    if decision is not None and decision.reason is None:
        token = in_flight.set(decision if current else None)
        try:
            await service.run_investigation_memory(
                tenant_id,
                case_id,
                decision.request(),
                actor=actor,
                profile_path=runtime.profile,
                workflow=runtime.workflow,
                gateway=gateway,
            )
        except StoreError as exc:
            # A durable claim owns its outcome. Only pre-claim stops need an
            # independent receipt; persistence failures are never a new verdict.
            async with service.transaction(tenant_id) as store:
                await store.case(case_id)
                saved = await read_task(store, case_id, task_id, run_id)
                if saved.state not in {"decided", "prepared"}:
                    raise
                await store.event(
                    case_id,
                    operation(run_id),
                    actor.snapshot(),
                    STOP,
                    {
                        "request_hash": digest(decision.model_dump(mode="json")),
                        "reason": exc.code,
                    },
                    [],
                )
        finally:
            in_flight.reset(token)
    return await service.read_investigation_task_memory(
        tenant_id, case_id, task_id, run_id
    )
