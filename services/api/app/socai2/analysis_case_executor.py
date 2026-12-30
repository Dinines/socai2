"""Full Case tasks execute C1-C6 with immutable materials and preceding Run selection."""
from dataclasses import replace
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import insert, select, update

from app.models.socai2 import RunSteps
from app.models.tenant import User

from .analysis_dispatch_store import preparation_skip_reason
from .analysis_dispatch_types import Material, Outcome, PreparationSkipped
from .analysis_incident_executor import IncidentTaskPolicy
from .analysis_incident_executor import executors as ai_executors
from .analysis_task_store import A, AnalysisTaskStore, S, T
from .baseline_context import capture
from .baseline_contracts import FULL_EXECUTOR_VERSION, Actor, Start
from .baseline_executor import BaselineExecutor
from .baseline_service import BaselineService
from .baseline_store import F, R, StoreError, digest
from .case_allocation_policy import CaseAllocationPolicy
from .case_comparison import select_previous
from .case_execution_input import CaseExecutionPolicy
from .case_question_continuation import QuestionSelection
from .case_service import CaseService
from .case_update_inputs import VERSION, business_view, unchanged
from .case_update_scanner import AutomaticCaseActor, check_updates, refresh_current
from .investigation_opening import ensure_opening
from .investigation_periodic import read_registration
from .investigation_task_application import task_memory_runtime
from .investigation_task_memory import CurrentAttempt, supported_task
from .investigation_task_run import run_task
from .runtime_policy import active_policy
from .stage_delivery import VERSION as STAGE_DELIVERY_VERSION


async def case_outcome(store, run, closing):
    if run["state"] == "completed":
        return Outcome("completed")
    outcome = Outcome("unknown" if run["state"] in {"running", "unknown"} else "failed",
                      run["stop_reason"] or "case_execution_failed", "case")
    if (run["state"] != "failed" or run["stop_reason"] != "service_unavailable" or not isinstance(closing, dict)
            or closing.get("type") != "delivery_receipt" or closing.get("run_id") != str(run["id"])
            or closing.get("reason") != run["stop_reason"]):
        return outcome
    receipt = closing.get("stage_delivery")
    if not isinstance(receipt, dict) or not isinstance(receipt.get("delivery"), dict) or receipt["delivery"].get("state") != "none":
        return outcome
    try:
        receipt_id = UUID(str(receipt.get("artifact_id")))
    except ValueError:
        return outcome

    # The finalizer returns the receipt for its own C6 call. Read only the
    # owning model step's recorded error from the same tenant and Run.
    steps = RunSteps.__table__
    proof = await store.one(select(steps.c.error).select_from(F.join(steps, F.c.step_id == steps.c.id)).where(
        *store.where(F, F.c.id == receipt_id, F.c.run_id == run["id"], F.c.kind == "source_snapshot",
                     F.c.schema_version == STAGE_DELIVERY_VERSION),
        *store.where(steps, steps.c.run_id == run["id"], steps.c.stage_code == "C6", steps.c.kind == "model",
                     steps.c.state == "failed", steps.c.ended_at.is_not(None)),
    ))
    error = proof["error"] if proof else None
    if (not isinstance(error, dict) or error.get("code") != run["stop_reason"] or error.get("retryable") is not True
            or error.get("request_dispatched") is not False):
        return outcome
    retry_after = error.get("retry_after")
    if retry_after is not None:
        try:
            retry_after = datetime.fromisoformat(retry_after)
        except (TypeError, ValueError):
            return outcome
        if retry_after.tzinfo is None:
            return outcome
    return replace(outcome, retryable=True, retry_after=retry_after)


class CaseTaskExecutor:
    def __init__(self, service, policy, task_service, scan_batch_size, allocation_policy, *,
                 incident_policy: IncidentTaskPolicy, gateway_factory=None, lake_factory=None):
        if type(scan_batch_size) is not int or scan_batch_size < 1:
            raise ValueError("invalid Case scan batch size")
        self.investigation_plan_policy = None
        self.service, self.policy = service, policy
        self.incident_policy = incident_policy
        self.task_service, self.scan_batch_size, self.allocation_policy = task_service, scan_batch_size, allocation_policy
        self.gateway_factory, self.lake_factory = gateway_factory, lake_factory

    def capacity_profile(self):
        policy = active_policy()
        return {"query": self.policy.snapshot(), "max_total_tokens": policy.case.max_total_tokens,
            "context_tokens": policy.model.context_for("C3"), "max_prepared_bytes": policy.model.max_prepared_bytes,
            "final_reserved_input_tokens": policy.model.final_reserved_input_tokens,
            "final_reserved_calls": policy.model.final_reserved_calls,
            "output_tokens": {key: policy.model.output_tokens[key] for key in ("C3", "Deep", "C6")},
            "tokenizer": dict(policy.model.tokenizer),
            "input_profile": policy.case_io.identity if policy.case_io else None}

    async def load_in_store(self, store, case_id, *, automatic):
        case = await store.case(case_id, lock=False)
        context = await capture(store.db, store.tenant_id, case_id,
            Start(expected_scope_revision=case["scope_revision"], operation_key=uuid4()),
            incident_policy=self.incident_policy if automatic else None)
        if not context.alerts:
            raise StoreError("baseline_scope_empty")
        material, _ = await self.compare_context(store, case_id, context, automatic=automatic)
        return material

    async def compare_context(self, store, case_id, context, *, automatic):
        view = business_view(context)
        activity_policy = getattr(self.incident_policy, "activity", None)
        receiving = {iid: item for iid, item in context.incidents.items()
            if item.linked_from_case and item.incident.get("active_case_id") == str(case_id)} if automatic or activity_policy else {}
        selected = set(receiving) if automatic else None
        state = await store.one(select(S).where(*store.where(S,
            S.c.subject_type == "case", S.c.subject_id == case_id)))
        completed_id, stopped_id, capacity_changed = None, None, False
        if state:
            if state["last_completed_attempt_id"]:
                attempt = await store.one(select(A).where(*store.where(A, A.c.id == state["last_completed_attempt_id"])))
                if attempt and attempt["run_id"]:
                    old = await store.read_context(case_id, attempt["run_id"])
                    if unchanged(old, view, selected):
                        completed_id = attempt["id"]
            if state["stopped_task_id"]:
                attempt = await store.one(select(A).where(*store.where(A, A.c.task_id == state["stopped_task_id"]))
                    .order_by(A.c.attempt_no.desc()).limit(1))
                if attempt and attempt["run_id"] and attempt["input_artifact_id"]:
                    old = await store.read_context(case_id, attempt["run_id"])
                    if unchanged(old, view, selected):
                        stopped_id = state["stopped_task_id"]
                    if state["automatic_stop_reason"] == "capacity_exceeded":
                        prior_capacity = (old.update_context or {}).get("capacity_profile")
                        capacity_changed = prior_capacity is not None and prior_capacity != self.capacity_profile()
        activity = None
        if activity_policy is not None:
            from .investigation_activity_store import capture_activity
            from .investigation_activity_trigger import ActivityInput, case_signals

            snapshot = await capture_activity(store, "case", case_id, activity_policy, case_context=context)
            activity = ActivityInput(snapshot, case_signals(view, receiving))
        return Material(digest(view), view, capacity_changed, completed_id, stopped_id, activity), state

    async def load(self, task):
        if task["intent"] not in {"initial", "check", "rerun"}:
            raise StoreError("case_update_executor_not_available", 503)
        from .proactive_execution import load
        confirmed = await load(self.service, task)
        if confirmed is not None:
            return confirmed
        await refresh_current(self, task["tenant_id"], task["subject_id"], automatic=task["source"] != "user")
        async with self.service.transaction(task["tenant_id"], readonly=True) as store:
            return await self.load_in_store(store, task["subject_id"], automatic=task["source"] != "user")

    async def check_updates(self, tenant_id, now):
        return await check_updates(self, tenant_id, now)

    async def prepare(self, context):
        task, tenant_id, case_id = context.task, context.task["tenant_id"], context.task["subject_id"]
        plan = None
        if task["intent"] == "initial":
            from .investigation_plan import prepare_ordinary

            try:
                plan = await prepare_ordinary(self.service, tenant_id, case_id, policy=self.investigation_plan_policy)
            except Exception:  # noqa: BLE001 -- planning cannot prevent the original investigation
                import logging
                logging.getLogger(__name__).warning("ordinary_case_plan_unavailable")
        async with self.service.transaction(tenant_id) as store:
            case = await store.case(case_id)
            guidance = {}
            if plan and plan.scope_version == case["scope_revision"]:
                guidance["investigation_plan"] = {
                    "plan_version": plan.plan_version, "goal": plan.goal,
                    "questions": [q.model_dump(exclude={"refs"}) for q in plan.questions]}

            actor = AutomaticCaseActor()
            if task["submitted_by"] is not None:
                user = (await store.db.execute(select(User.username).where(
                    User.tenant_id == tenant_id, User.id == task["submitted_by"]))).scalar_one_or_none()
                if not user:
                    raise StoreError("case_task_actor_unavailable", 422)
                actor = Actor(user_id=task["submitted_by"], name=user)
            now, run_id = await store.now(), uuid4()
            comparison = await select_previous(store, case_id, await store.members(case_id))
            rid = UUID(comparison["comparison_result_id"]) if comparison["comparison_result_id"] else None
            automatic = task["source"] != "user"
            # A periodic signal may disappear between begin() and C1. Keep the
            # task outside this savepoint so an ineligible check can end normally.
            pending = await store.db.begin_nested() if automatic and task["intent"] == "check" else None
            await store.db.execute(insert(R).values(id=run_id, tenant_id=tenant_id, case_id=case_id,
                kind="baseline", title="完整基础调查", purpose="调查当前 Case 全部关联告警",
                trigger="retry" if context.attempt["attempt_no"] > 1 else "case_created" if task["intent"] == "initial"
                    else "manual" if task["source"] == "user" else "refresh",
                scope_revision=case["scope_revision"], scope_updated_at=now, scope_kind="whole_case",
                state="pending_update", requested_by=task["submitted_by"], requested_at=now))
            policy = active_policy()
            selection = task["request_payload"].get("question_continuation")
            first = context.attempt.get("_first_check")
            activity = getattr(self.incident_policy, "activity", None)
            claim = await store.claim(case_id, run_id,
                Start(expected_scope_revision=case["scope_revision"], operation_key=context.operation_key,
                    comparison_result_id=rid),
                actor=actor, executor_version=FULL_EXECUTOR_VERSION,
                incident_policy=self.incident_policy if automatic else None,
                limits=policy.case.limits(now, policy.identity), attempt_id=context.attempt["id"], query_policy=self.policy,
                question_selection=QuestionSelection.model_validate(selection) if selection is not None else None,
                continue_pending=selection is None and task["intent"] in {"check", "rerun"},
                first_check=first,
                update_context={"version": VERSION, "comparison_context": comparison, **guidance,
                    **({"activity_policy": activity.frozen()} if activity is not None else {}),
                    "capacity_profile": self.capacity_profile()})
            frozen = await store.read_context(case_id, run_id)
            record = None
            if pending is not None or getattr(self.incident_policy, "activity", None) is not None:
                material, state = await self.compare_context(store, case_id, frozen, automatic=automatic)
                if material.activity is not None:
                    from .investigation_activity_trigger_store import (
                        prepare_activity,
                        save_preparation,
                    )

                    record = await prepare_activity(store, task, context.attempt["id"], state, material)
            if pending is not None:
                reason = await preparation_skip_reason(store, state, material, activity_record=record)
                if first and reason == "no_changes" and not state["automatic_stop_reason"]:
                    reason = None
                    if record is not None:
                        from .investigation_activity_trigger import Decision

                        record = record.model_copy(update={
                            "decision": Decision(action="submit", reason="first_check")
                        })
                if reason:
                    await pending.rollback()
                    if record is not None:
                        await save_preparation(store, state, material, record)
                    tasks = AnalysisTaskStore(store.db, tenant_id, self.task_service.policy)
                    await tasks.skip_preparation(context.attempt["id"], reason)
                    return PreparationSkipped(reason)
                await pending.commit()
            if record is not None:
                context.attempt["_activity_trigger"] = record
            actual_digest = digest(frozen.update_context["business_view"])
            policy_id = (await store.db.execute(select(F.c.id).where(*store.where(F,
                F.c.run_id == run_id, F.c.schema_version == "socai2.runtime-policy.v1")))).scalar_one()
            await store.db.execute(update(T).where(*store.where(T, T.c.id == task["id"])).values(
                observed_input_digest=actual_digest))
            await context.bind_in_transaction(store, run_id, input_digest=actual_digest, policy_artifact_id=policy_id,
                previous_run_id=UUID(comparison["previous_run_id"]) if comparison["previous_run_id"] else None,
                comparison_result_id=rid)
            scan = None
            if (isinstance(actor, AutomaticCaseActor) and isinstance(self.service, CaseService)
                    and self.service.task_memory is not None
                    and (task["source"], task["intent"]) == ("periodic", "check")):
                scan = await read_registration(store, case_id, task["id"])
            await ensure_opening(store, case_id, run_id)
        # This context belongs to one attempt. The worker is shared by concurrent Cases.
        context.case_actor = actor
        context.case_scan = scan
        return claim

    async def execute(self, context, material):
        from .proactive_execution import ConfirmedPlan, execute
        if isinstance(getattr(material, "value", None), ConfirmedPlan):
            return await execute(self.service, context, material)
        # load() only gates preparation. Freeze the latest Case once, in claim's
        # transaction; never substitute whatever membership exists on completion.
        claim = await self.prepare(context)
        if isinstance(claim, PreparationSkipped):
            return claim
        gateway = self.gateway_factory(claim) if self.gateway_factory else None
        lake = self.lake_factory(claim) if self.lake_factory else None
        task = context.task
        actor = getattr(context, "case_actor", None)
        scan = getattr(context, "case_scan", None)
        before_finalize = None
        if (isinstance(self.service, CaseService) and self.service.task_memory is not None
                and (scan is not None or (isinstance(actor, Actor) and supported_task(task)))):
            async def before_finalize(bound):
                current = CurrentAttempt(context.attempt["id"], bound, actor.user_id, scan)
                await run_task(self.service, task["tenant_id"], task["subject_id"], task["id"],
                    bound.run_id, actor, current=current, gateway=gateway)
        closing = await BaselineExecutor(self.service, task["tenant_id"], gateway=gateway, lake=lake,
                                         before_finalize=before_finalize)(claim)
        async with self.service.transaction(context.task["tenant_id"], readonly=True) as store:
            run = await store.one(select(R).where(*store.where(R, R.c.id == claim.run_id)))
            return await case_outcome(store, run, closing)


def executors(config, task_service):
    if set(config) != {"investigation_policy_file", "incident", "case"}:
        raise ValueError("invalid A/I/Case executor configuration")
    active_policy().require_execution_profiles()
    result = ai_executors({key: config[key] for key in ("investigation_policy_file", "incident")}, task_service)
    case = dict(config["case"])
    if "scan_batch_size" not in case:
        raise ValueError("explicit Case scan batch size required")
    scan_batch_size = case.pop("scan_batch_size")
    memory = task_memory_runtime(required=False)
    service = (CaseService(task_service.sessions, task_memory=memory) if memory is not None
               else BaselineService(task_service.sessions))
    result["case_investigation"] = CaseTaskExecutor(service,
        CaseExecutionPolicy.from_config(case), task_service, scan_batch_size, CaseAllocationPolicy.load(),
        incident_policy=result["incident_diagnosis"].policy)
    return result
