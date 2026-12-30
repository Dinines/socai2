"""Run-wide admission for question analysis before C6 or after task completion."""

from contextvars import ContextVar
from uuid import UUID, uuid5

from pydantic import Field, ValidationError
from sqlalchemy import select

from app.models.socai2 import RunSteps

from .baseline_analysis import budget_reason
from .baseline_capacity import reservation_for
from .baseline_contracts import Contract, Limits
from .baseline_failure import accounted_steps
from .baseline_store import F, StoreError, digest
from .case_final_preflight import C6Preflight, source_binding
from .investigation_answer_contracts import REQUEST_SCHEMA, MemoryAnalysisRequest
from .investigation_batch_contracts import CLAIM_SCHEMA, BatchContinuationRequest
from .investigation_context_contracts import SCHEMA, MemoryContextRequest
from .investigation_memory_contracts import CandidateSource
from .investigation_memory_run import analysis_key
from .investigation_periodic import MemoryOwner, ServiceOrigin
from .investigation_task_memory import (
    InapplicableMemory,
    TaskMemoryPreview,
    _binding,
    check_scan,
    resolve,
    task_row,
)
from .runtime_policy import active_policy

ACTION = "investigation_task_memory_bound"
STOP = "investigation_task_memory_stopped"


def operation(run_id):
    return uuid5(run_id, "socai2.task-memory.v1")


def context_operation(run_id):
    return uuid5(operation(run_id), SCHEMA)


class BaselineCharge(Contract):
    step_id: UUID
    stage_code: str
    state: str
    reported_tokens: int | None
    reserved_tokens: int | None
    not_executed: bool

    def step(self):
        return {
            "kind": "model",
            "state": self.state,
            "usage": {"usage_state": "reported", "total_tokens": self.reported_tokens}
            if self.reported_tokens is not None
            else None,
            "reserved_tokens": self.reserved_tokens,
            "not_executed": self.not_executed,
        }


class TaskDecision(MemoryOwner):
    case_id: UUID
    task_source: str
    submitted_by: UUID | None
    profile_sha256: str
    context_operation_key: UUID
    binding: TaskMemoryPreview
    limits: Limits
    baseline: list[BaselineCharge]
    existing_analyses: list[CandidateSource]
    reason: str | None
    final_reservation: dict[str, int] | None = None
    final_preflight: C6Preflight | None = Field(default=None, exclude_if=lambda v: v is None)

    def prepared_id(self):
        return uuid5(self.case_id, f"{SCHEMA}:{self.context_operation_key}")

    def request(self):
        return MemoryContextRequest(
            operation_key=self.context_operation_key,
            run_id=self.binding.run_id,
            context_artifact_id=self.binding.context_artifact_id,
            expected_sequence=self.binding.sequence,
            question_ids=[q.question_id for q in self.binding.questions],
        )

    def check_context(self, context):
        bound = self.binding
        if (
            self.reason is not None
            or context.artifact_id != self.prepared_id()
            or context.case_id != self.case_id
            or context.run_id != bound.run_id
            or context.context_artifact_id != bound.context_artifact_id
            or context.scope_revision != bound.scope_revision
            or context.sequence != bound.sequence
            or context.actor_id != self.actor_id
            or context.service_origin != self.service_origin
            or digest(context.profile.model_dump(mode="json")) != self.profile_sha256
            or sum("question_id" in s for s in context.sources.values())
            != len(bound.questions)
        ):
            raise StoreError("memory_run_mismatch")
        for i, question in enumerate(bound.questions, 1):
            source = context.sources.get(f"q{i}", {})
            if (
                source.get("question_id") != str(question.question_id)
                or source.get("version") != question.version
                or source.get("run_id") != str(question.source_run_id)
                or source.get("context_artifact_id")
                != str(question.source_context_artifact_id)
                or source.get("pending_inflow_sequences")
                != question.pending_inflow_sequences
                or source.get("pending_revision_sequences")
                != question.pending_revision_sequences
            ):
                raise StoreError("memory_run_mismatch")


# Only the executing task can enter its running phase. Direct commands still
# use the same persisted bindings, without accepting a caller-supplied flag.
in_flight: ContextVar[TaskDecision | None] = ContextVar("in_flight", default=None)


async def execution_origin(service, store, case_id, actor, command):
    """A service can only prepare and claim the exact request of this callback."""
    from .case_update_scanner import AutomaticCaseActor

    if actor.user_id is not None:
        await service.actor(store, actor)
        return None
    decision = in_flight.get()
    if (
        type(actor) is not AutomaticCaseActor
        or not decision
        or not decision.service_origin
        or decision.case_id != case_id
        or decision.service_origin.registration.tenant_id != store.tenant_id
        or actor.snapshot() != decision.service_origin.registration.actor
        or decision.reason
        or not decision.final_reservation
    ):
        raise StoreError("case_actor_not_in_tenant", 403)
    prepared_id = decision.prepared_id()
    if command != decision.request() and command != MemoryAnalysisRequest(
        operation_key=analysis_key(prepared_id), prepared_artifact_id=prepared_id
    ):
        raise StoreError("memory_run_mismatch")
    return decision.service_origin


async def _verify_service_decision(store, decision):
    # The original attempt may have ended by now. Check its immutable references
    # instead of reapplying the running-state test or using today's materials.
    origin, bound = decision.service_origin, decision.binding
    row = await task_row(store, decision.case_id, bound.task_id, bound.run_id)
    await check_scan(store, row, decision.case_id, bound.task_id, origin.registration)
    try:
        limits = Limits.model_validate(row["limits"])
    except ValidationError:
        raise StoreError("memory_run_mismatch") from None
    artifacts = {
        ref.get("id")
        for ref in row["refs"] or []
        if isinstance(ref, dict)
        and ref.get("type") == "artifact"
        and isinstance(ref.get("id"), str)
    }
    if (
        decision.task_source != row["source"]
        or decision.submitted_by is not None
        or origin.run_id != bound.run_id
        or origin.attempt_id != bound.attempt_id
        or row["attempt_id"] != bound.attempt_id
        or row["input_artifact_id"] != bound.input_artifact_id
        or row["policy_artifact_id"] != bound.policy_artifact_id
        or not {str(bound.context_artifact_id), str(bound.policy_artifact_id)}
        <= artifacts
        or row["scope_revision"] != bound.scope_revision
        or bound.selection not in {"pending", "first_check", "none"}
        or (
            not decision.reason
            and (not bound.questions or not decision.final_reservation)
        )
        or limits != decision.limits
    ):
        raise StoreError("memory_run_mismatch")


async def read_decision(store, case_id, run_id):
    key = operation(run_id)
    data = await store.receipt(case_id, key, ACTION)
    if data is None:
        return None
    try:
        decision = TaskDecision.model_validate(data)
    except ValidationError:
        raise StoreError("memory_run_mismatch") from None
    if (
        decision.case_id != case_id
        or decision.binding.run_id != run_id
        or decision.context_operation_key != context_operation(run_id)
    ):
        raise StoreError("memory_run_mismatch")
    if decision.service_origin is not None:
        await _verify_service_decision(store, decision)
    return decision


async def _existing(store, case_id, run_id):
    # These Case artifacts are intentionally detached from the baseline Run.
    # Their *payload* identifies the Run, including a claim with no reply yet.
    rows = await store.db.execute(
        select(F.c.id, F.c.schema_version)
        .where(
            *store.where(
                F,
                F.c.case_id == case_id,
                F.c.run_id.is_(None),
                F.c.schema_version.in_([REQUEST_SCHEMA, CLAIM_SCHEMA]),
                F.c.content_json["run_id"].as_string() == str(run_id),
                F.c.content_json["parent_analysis_id"].as_string().is_(None),
            )
        )
        .order_by(F.c.id)
    )
    return [
        CandidateSource(
            kind="single" if schema == REQUEST_SCHEMA else "batch", analysis_id=identity
        )
        for identity, schema in rows.all()
    ]


async def _charges(store, run_id, limits, snapshot, context, *, executor_version=None, preflight=None):
    policy = active_policy()
    expected = policy.snapshot()
    if context.query_preparation is not None:
        expected["case_execution"] = {
            key: context.query_preparation.get(key)
            for key in ("query_window", "log_query")
        }
    now = await store.now()
    if (
        snapshot != expected
        or limits.policy_version != policy.identity
        or not policy.case.allows(limits, now)
    ):
        return [], "memory_task_policy_mismatch", None
    steps = RunSteps.__table__
    rows = await store.db.execute(
        select(
            steps.c.id,
            steps.c.kind,
            steps.c.state,
            steps.c.stage_code,
            steps.c.input_artifact_id,
            steps.c.output_artifact_id,
            steps.c.usage,
            steps.c.error,
        )
        .where(
            *store.where(
                steps,
                steps.c.run_id == run_id,
                (steps.c.kind == "model") | (steps.c.stage_code == "C1.executor"),
                steps.c.state.not_in(["planned", "skipped"]),
            )
        )
        .order_by(steps.c.seq)
    )
    frozen = rows.mappings().all()
    reserve = None
    if executor_version is not None:
        final = await reservation_for(
            store, {"id": run_id, "executor_version": executor_version}, frozen
        )
        keys = ("model_calls", "reserved_tokens", "seconds")
        if (
            not isinstance(final, dict)
            or final.get("policy_sha256") != policy.sha256
            or any(type(final.get(k)) is not int or final[k] <= 0 for k in keys)
        ):
            raise StoreError("final_reservation_invalid")
        reserve = {k: final[k] for k in keys}
        if preflight and not preflight.reason:
            reserve = preflight.protect(reserve)
    models = [step for step in frozen if step["kind"] == "model"]
    if any(step["state"] in {"running", "unknown"} for step in models):
        return [], "prior_model_execution_unknown", reserve
    try:
        charged = await accounted_steps(store, run_id, models)
    except StoreError as exc:
        return [], exc.code, reserve
    # First pass checks only the past. Revisit every dimension under the
    # original Case lock once actual C6 needs are known.
    protected = reserve if preflight else None
    reason = budget_reason(
        charged,
        limits,
        0,
        await store.now(),
        reserve_calls=protected["model_calls"] if protected else 0,
        reservation=protected,
    )
    baseline = []
    for step in charged:
        usage = step["usage"] or {}
        total = usage.get("total_tokens")
        reported = (
            usage.get("usage_state") == "reported" and type(total) is int and total >= 0
        )
        baseline.append(
            BaselineCharge(
                step_id=step["id"],
                stage_code=step["stage_code"],
                state=step["state"],
                reported_tokens=total if reported else None,
                reserved_tokens=step.get("reserved_tokens"),
                not_executed=step.get("not_executed", False),
            )
        )
    if reason == "token_measurement_missing":
        reason = None
        if protected:
            used = sum(
                c.reported_tokens
                if c.reported_tokens is not None
                else 0
                if c.not_executed
                else c.reserved_tokens
                for c in baseline
            )
            if used + reserve["reserved_tokens"] >= limits.max_tokens:
                reason = "final_model_tokens_reserved"
    return baseline, reason, reserve


async def bind(store, case_id, task_id, run_id, actor, profile, *, current=None, measured=None):
    """Return an unsaved proposal only for a live, eligible question.

    The caller measures C6 outside this transaction, then supplies that proposal
    and estimate together. No provisional decision can authorize a model call.
    """
    case = await store.case(case_id)
    if current and current.actor_id != actor.user_id:
        raise StoreError("analysis_attempt_subject_mismatch")
    profile_hash = digest(profile.model_dump(mode="json"))
    prior = await read_decision(store, case_id, run_id)
    if prior is not None:
        if (prior.binding.task_id, prior.actor_id, prior.profile_sha256) != (
            task_id,
            actor.user_id,
            profile_hash,
        ):
            raise StoreError("operation_key_conflict")
        # Even an early stop without a reservation belongs to the executing
        # attempt. Only read_task may inspect it irrespective of task outcome.
        await _binding(store, case_id, task_id, run_id, current=current)
        return None
    stopped = await store.receipt(case_id, operation(run_id), STOP)
    if stopped is not None:
        # The first in-flight bind stopped before there was a question or a
        # proposal. A later explicit command must not start a second decision.
        row, _ = await _binding(store, case_id, task_id, run_id, current=current)
        if (stopped.get("attempt_id") != str(row["attempt_id"]) or stopped.get("task_id") != str(task_id)
                or stopped.get("run_id") != str(run_id)):
            raise StoreError("memory_run_mismatch")
        return None
    proposal, preflight = measured if measured else (None, None)
    try:
        binding, row, snapshot, context = await resolve(
            store, case_id, task_id, run_id, case, current=current
        )
    except InapplicableMemory as exc:
        if not current:
            raise
        if not proposal:
            # No question was selected. Preserve a stop without manufacturing
            # a selection, sequence number or budget for today's memory.
            key = operation(run_id)
            receipt = {"task_id": str(task_id), "attempt_id": str(current.attempt_id),
                       "run_id": str(run_id), "reason": exc.code}
            await store.event(case_id, key, actor.snapshot(), STOP, receipt, [])
            return None
        # Keep the original unreviewed scope. Never apply the previous
        # estimate to a replacement question or a changed material revision.
        stopped = proposal.model_copy(update={"reason": exc.code, "final_preflight": preflight})
        await store.event(
            case_id, operation(run_id), actor.snapshot(), ACTION, stopped.model_dump(mode="json"), []
        )
        return stopped
    try:
        limits = Limits.model_validate(row["limits"])
    except ValidationError:
        raise StoreError("memory_task_limits_invalid") from None
    existing = await _existing(store, case_id, run_id)
    baseline, reason, reserve = [], binding.reason, None
    if existing:
        reason = "memory_analysis_already_claimed"
    elif binding.selection == "explicit" and any(
        not (q.pending_inflow_sequences or q.pending_revision_sequences)
        for q in binding.questions
    ):
        # A failed registration Run has no current cross-Run confirmation path.
        reason = "memory_opening_other_run"
    elif reason is None:
        baseline, reason, reserve = await _charges(
            store,
            run_id,
            limits,
            snapshot,
            context,
            executor_version=row["executor_version"] if current else None,
            preflight=preflight,
        )
    if preflight:
        if proposal.binding != binding or preflight.source_binding != await source_binding(store, case_id, run_id):
            reason = "memory_context_changed"
            binding = proposal.binding
        elif proposal.limits != limits or proposal.baseline != baseline:
            reason = reason or "memory_task_policy_mismatch"
        elif preflight.reason:
            reason = preflight.reason
    key = operation(run_id)
    decision = TaskDecision(
        case_id=case_id,
        actor_id=actor.user_id,
        service_origin=ServiceOrigin(
            registration=current.scan, attempt_id=binding.attempt_id, run_id=run_id
        )
        if current and current.scan
        else None,
        task_source=row["source"],
        submitted_by=row["submitted_by"],
        profile_sha256=profile_hash,
        context_operation_key=context_operation(run_id),
        binding=binding,
        limits=limits,
        baseline=baseline,
        existing_analyses=existing,
        reason=reason,
        final_reservation=reserve,
        final_preflight=preflight,
    )
    if current and not measured and not decision.reason:
        return decision
    await store.event(
        case_id, key, actor.snapshot(), ACTION, decision.model_dump(mode="json"), []
    )
    return decision


async def claim_budget(store, context, command, actor, *, parent=None):
    """Called under the same Case lock as bind, including independent entry points."""
    decision = await read_decision(store, context.case_id, context.run_id)
    if actor.user_id is None and (not decision or decision != in_flight.get()):
        raise StoreError("memory_run_mismatch")
    if decision is None:
        return None
    if (
        decision.reason
        or isinstance(command, BatchContinuationRequest)
        or (
            parent is None
            and (
                command.operation_key != analysis_key(context.artifact_id)
                or actor.user_id != decision.actor_id
            )
        )
        or await store.receipt(context.case_id, operation(context.run_id), STOP)
    ):
        raise StoreError("memory_analysis_already_claimed")
    decision.check_context(context)
    if decision.limits.policy_version != active_policy().identity:
        raise StoreError("memory_task_policy_mismatch")
    if decision.final_reservation is not None:
        if parent is None and in_flight.get() != decision:
            raise StoreError("memory_analysis_already_claimed")
        if parent is not None:
            # A later explicit supplement must charge the actual final call,
            # not the pre-final reservation. Its parent is charged by prepare_call.
            _, policy = await _binding(
                store, context.case_id, decision.binding.task_id, context.run_id
            )
            _, original = await store.read_context_record(
                context.case_id, context.run_id
            )
            charged, reason, _ = await _charges(
                store, context.run_id, decision.limits, policy, original
            )
            if reason:
                raise StoreError(reason, 422)
            return decision.model_copy(
                update={"baseline": charged, "final_reservation": None}
            )
    return decision
