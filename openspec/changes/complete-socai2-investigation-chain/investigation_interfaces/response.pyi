"""06 人工决策、执行反馈、效果及复查。所有命令只描述业务合同。"""
from typing import Literal, TypedDict

from .cases import StageReport
from .history import Disposition, Lesson
from .shared import (
    Ack,
    CaseRef,
    CaseUpdate,
    Context,
    EvidenceRef,
    Failure,
    IncidentRef,
    QuestionRef,
)
from .wire import Version

class PlanRef(TypedDict):
    plan_id: str
    revision: int

class Step(TypedDict):
    step_id: str
    target_refs: list[str]
    action_ref: str
    parameter_ref: str
    depends_on: list[str]
    expected_effect: str
    verification_method_ref: str

class PlanRequest(TypedDict):
    case: CaseRef
    report_ref: str
    questions: list[QuestionRef]
    suggestion_refs: list[str]
    basis: list[EvidenceRef]
    steps: list[Step]
    impact: str
    origin: Literal["analyst", "assistant", "policy"]
    previous: PlanRef | None
    reason: str

class Controls(TypedDict):
    mode: Literal["manual", "reviewed", "automatic", "blocked"]
    risk: Literal["high", "medium", "low", "unknown"]
    required_reviews: list[str]
    policy_ref: str
    reasons: list[str]

class Plan(TypedDict):
    ref: PlanRef
    request: PlanRequest
    controls: Controls
    state: Literal["proposed", "approved", "deferred", "rejected", "recheck", "superseded"]

class DecisionRequest(TypedDict):
    plan: PlanRef
    expected_case: CaseRef
    decision: Literal["approve", "reject", "defer"]
    reason: str
    follow_up: str | None

class Decision(TypedDict):
    decision_id: str
    request: DecisionRequest
    actor_ref: str
    policy_ref: str
    recorded_at: str

class Recheck(TypedDict):
    case: CaseRef
    affected_plans: list[PlanRef]
    held_steps: list[str]
    in_flight: list[str]
    completed: list[str]
    reason_ref: str

class ReleaseRequest(TypedDict):
    decision_id: str
    step_id: str
    expected_case: CaseRef
    expected_report_ref: str

class WorkOrder(TypedDict):
    order_id: str
    request: ReleaseRequest
    plan: PlanRef
    mode: Literal["manual", "reviewed", "automatic"]
    basis_token: str
    state: Literal["ready", "on_hold", "submitted", "running", "unknown", "failed", "partial", "finished"]

class Execution(TypedDict):
    order_id: str
    receipt_id: str
    status: Literal["submitted", "running", "unknown", "failed", "partial", "finished"]
    actual_target_refs: list[str]
    effective_at: str | None
    received_at: str
    evidence: list[EvidenceRef]
    unresolved_targets: list[str]

class TargetCheck(TypedDict):
    target_ref: str
    alerts: list[Version]
    incidents: list[IncidentRef]
    link_basis: list[EvidenceRef]
    observations: list[EvidenceRef]
    coverage_ref: str

class EffectInput(TypedDict):
    order_id: str
    receipt_id: str
    checks: list[TargetCheck]
    observation_end: str

class TargetEffect(TypedDict):
    target_ref: str
    status: Literal["verified", "ineffective", "pending", "unknown"]
    evidence: list[EvidenceRef]
    reason: str

class Effect(TypedDict):
    effect_id: str
    order_id: str
    receipt_id: str
    status: Literal["verified", "ineffective", "pending", "unknown"]
    results: list[TargetEffect]
    reason: str

class ResponseView(TypedDict):
    case: CaseRef
    plans: list[Plan]
    decisions: list[Decision]
    orders: list[WorkOrder]
    executions: list[Execution]
    effects: list[Effect]

class Remainder(TypedDict):
    question: QuestionRef
    residual_risk: str
    next_step: str
    revisit_when: str

class CloseRequest(TypedDict):
    case: CaseRef
    report_ref: str
    reason: str
    no_action_reason: str | None
    remaining: list[Remainder]

class ClosureCheck(TypedDict):
    request: CloseRequest
    blockers: list[str]
    checked_questions: list[QuestionRef]
    response_refs: list[str]
    basis_token: str

class Closure(TypedDict):
    closure_id: str
    check: ClosureCheck
    closed_by: str
    closed_at: str

class ReviewSignal(TypedDict):
    scope: str
    signal_id: str
    case: CaseRef
    origin_ref: str
    evidence: list[EvidenceRef]
    questions: list[QuestionRef]
    reason_ref: str

class ReviewDecision(TypedDict):
    closure_id: str
    signal_ids: list[str]
    decision: Literal["maintain", "reopen", "refer_incident"]
    reason: str
    incident: IncidentRef | None

class ReviewResult(TypedDict):
    decision: ReviewDecision
    reviewed_by: str
    reviewed_at: str
    reopened: CaseRef | None
    referral_ref: str | None

def consume_update(ctx: Context, update: CaseUpdate) -> Ack | Failure: ...
def assess_change(ctx: Context, update: CaseUpdate, view: ResponseView) -> Recheck | Failure: ...
def hold_affected(ctx: Context, change: Recheck) -> Ack | Failure: ...
def propose_plan(ctx: Context, request: PlanRequest) -> Plan | Failure: ...
def classify_plan(ctx: Context, report: StageReport, request: PlanRequest) -> Controls | Failure: ...
def get_plan(ctx: Context, plan: PlanRef) -> Plan | Failure: ...
def decide_plan(ctx: Context, request: DecisionRequest) -> Decision | Failure: ...
def write_decision_feedback(ctx: Context, decision: Decision) -> Ack | Failure: ...
def release_step(ctx: Context, request: ReleaseRequest) -> WorkOrder | Failure: ...
def dispatch_step(ctx: Context, order_id: str) -> WorkOrder | Failure: ...
def get_order(ctx: Context, order_id: str) -> WorkOrder | Failure: ...
def record_execution(ctx: Context, receipt: Execution) -> Ack | Failure: ...
def verify_effect(ctx: Context, data: EffectInput) -> Effect | Failure: ...
def write_feedback(ctx: Context, execution: Execution, effect: Effect | None) -> Ack | Failure: ...
def linked_dispositions(ctx: Context, data: EffectInput, result: Effect) -> list[Disposition] | Failure: ...
def get_response(ctx: Context, case_id: str) -> ResponseView | Failure: ...
def check_closure(ctx: Context, request: CloseRequest) -> ClosureCheck | Failure: ...
def close_case(ctx: Context, request: CloseRequest, basis_token: str) -> Closure | Failure: ...
def get_closure(ctx: Context, closure_id: str) -> Closure | Failure: ...
def flag_review(ctx: Context, signal: ReviewSignal) -> Ack | Failure: ...
def list_reviews(ctx: Context, closure_id: str) -> list[ReviewSignal] | Failure: ...
def resolve_review(ctx: Context, request: ReviewDecision) -> ReviewResult | Failure: ...
def approve_lesson(ctx: Context, closure_id: str, draft_ref: str, reason: str) -> Lesson | Failure: ...
