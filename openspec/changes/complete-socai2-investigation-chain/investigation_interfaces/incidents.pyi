"""03 事件关联、诊断及 04 办理分流。签名说明见 03-incidents.md。"""
from typing import Literal, TypedDict

from .history import Impact as HistoryImpact
from .intake import VisibleField
from .shared import (
    Ack,
    CaseDelta,
    CaseRef,
    Context,
    Evidence,
    EvidenceRef,
    Failure,
    IncidentRef,
    QuestionRef,
)
from .wire import AlertChanged, FindHistory, HistoryPage, Risk, Snapshot, Version

# 03 按告警变化关联。候选不占用正式成员关系。
class GetIncident(TypedDict):
    incident_id: str
    revision: int | None

class Member(TypedDict):
    version: Version
    change_no: int
    occurred_at: str | None
    risk: Risk
    basis: list[EvidenceRef]
    link_reason: str

class Candidate(TypedDict):
    incident: IncidentRef
    support: list[EvidenceRef]
    counter: list[EvidenceRef]
    gaps: list[str]

class Association(TypedDict):
    prior_ref: str | None
    change: AlertChanged
    previous: list[IncidentRef]
    candidates: list[Candidate]
    outcome: Literal["attach", "create", "standalone", "review"]
    target: IncidentRef | None
    basis: list[EvidenceRef]
    reason: str
    missing: list[str]

class AssignmentReview(TypedDict):
    expected_ref: str
    outcome: Literal["attach", "create", "standalone"]
    target: IncidentRef | None
    evidence: list[EvidenceRef]
    reason: str

class IncidentJob(TypedDict):
    job_id: str
    incident: IncidentRef
    policy_ref: str
    as_of: str

class IncidentView(TypedDict):
    incident: IncidentRef
    previous: IncidentRef | None
    state: Literal["active", "empty"]
    members: list[Member]
    timeline: list[EvidenceRef]
    undated: list[EvidenceRef]
    risk: Risk
    job: IncidentJob | None
    diagnosis_ref: str | None
    pending: list[str]
    change_ref: str

class Impact(TypedDict):
    change_ref: str
    origin_ref: str
    before: list[IncidentRef]
    after: list[IncidentRef]
    alert: AlertChanged | None
    added: list[EvidenceRef]
    withdrawn: list[EvidenceRef]
    affected_scope_refs: list[str]
    reason_ref: str

def consume_alert(ctx: Context, change: AlertChanged) -> Ack | Failure: ...
def read_changes(ctx: Context, change: AlertChanged) -> list[Snapshot] | Failure: ...
def find_incidents(ctx: Context, snapshot: Snapshot, observations: list[Evidence]) -> list[Candidate] | Failure: ...
def associate_alert(ctx: Context, snapshot: Snapshot, candidates: list[Candidate]) -> Association | Failure: ...
def resolve_assignment(ctx: Context, review: AssignmentReview) -> Ack | Failure: ...
def commit_association(ctx: Context, decision: Association) -> Ack | Failure: ...
def invalidate_incidents(ctx: Context, impact: HistoryImpact) -> Ack | Failure: ...
def get_association(ctx: Context, ref: str) -> Association | Failure: ...
def get_incident(ctx: Context, query: GetIncident) -> IncidentView | Failure: ...
def get_impact(ctx: Context, change_ref: str) -> Impact | Failure: ...
def get_change_receipt(ctx: Context, origin_ref: str) -> Ack | Failure: ...

# 03 模型只见 IncidentInput。成员、依据别名仅在该次请求内有效。
class MemberInput(TypedDict):
    member: str
    occurred_at: str | None
    observations: list[VisibleField]
    labels: list[VisibleField]
    assessments: list[VisibleField]
    feedback: list[VisibleField]
    gaps: list[str]

class IncidentInput(TypedDict):
    members: list[MemberInput]
    relations: list[VisibleField]
    comparisons: list[VisibleField]
    questions: list[str]
    gaps: list[str]

class IncidentRequest(TypedDict):
    job: IncidentJob
    body: IncidentInput
    member_aliases: dict[str, Version]
    evidence_aliases: dict[str, EvidenceRef]
    omitted: list[Version]
    history: list[HistoryPage]
    prompt_ref: str
    schema_ref: str

class Finding(TypedDict):
    kind: Literal["observed", "link", "explanation", "exception", "impact", "open"]
    members: list[str]
    text: str
    support: list[str]
    counter: list[str]
    limitations: list[str]

class IncidentAnswer(TypedDict):
    findings: list[Finding]
    open_questions: list[Finding]

class IncidentReply(TypedDict):
    raw_ref: str
    answer: IncidentAnswer | None
    usage_ref: str | None

class CheckedDiagnosis(TypedDict):
    accepted: list[Finding]
    rejected_paths: list[str]
    assessed: list[Version]
    unresolved: list[Version]
    uncovered: list[Version]

class Diagnosis(TypedDict):
    job: IncidentJob
    state: Literal["complete", "partial", "failed", "unknown", "not_sent"]
    current_at_commit: bool
    request_ref: str | None
    reply_ref: str | None
    checked: CheckedDiagnosis | None
    risk: Risk
    error: Failure | None
    impact_ref: str | None

def diagnose_incident(ctx: Context, job: IncidentJob) -> Diagnosis | Failure: ...
def plan_comparisons(ctx: Context, incident: IncidentView, job: IncidentJob) -> list[FindHistory] | Failure: ...
def prepare_incident(ctx: Context, job: IncidentJob, incident: IncidentView, history: list[HistoryPage]) -> IncidentRequest | Failure: ...
def call_incident_model(ctx: Context, request: IncidentRequest) -> IncidentReply | Failure: ...
def check_diagnosis(ctx: Context, request: IncidentRequest, reply: IncidentReply) -> CheckedDiagnosis | Failure: ...
def score_incident(ctx: Context, incident: IncidentView, checked: CheckedDiagnosis | None) -> Risk | Failure: ...
def finish_diagnosis(ctx: Context, job: IncidentJob, result: CheckedDiagnosis | Failure, risk: Risk) -> Diagnosis | Failure: ...
def get_diagnosis(ctx: Context, job_id: str) -> Diagnosis | Failure: ...
def get_diagnosis_input(ctx: Context, request_ref: str) -> IncidentRequest | Failure: ...

# 04 办理范围、触发理由和首题。首次升级只接受明确的事件版本。
class Goal(TypedDict):
    proposition: str
    topic: Literal["facts", "relations", "interpretation", "authorization", "impact"]
    title: str
    scope_ref: str
    next_step: str

class PromoteIncident(TypedDict):
    incident: IncidentRef
    scope_ref: str
    referral_ref: str | None
    goal: str
    questions: list[Goal]
    evidence: list[EvidenceRef]
    reason: str

class OpeningQuestion(Goal):
    question: QuestionRef

class Opening(TypedDict):
    case: CaseRef
    goal: str
    scope_ref: str
    incidents: list[IncidentRef]
    questions: list[OpeningQuestion]
    evidence: list[EvidenceRef]

class Promotion(TypedDict):
    outcome: Literal["opened", "covered", "review"]
    incident: IncidentRef
    scope_ref: str
    case: CaseRef | None
    delta_id: str | None
    reason_ref: str

class Rule(TypedDict):
    rule_ref: str
    field: Literal["incident_level", "incident_score", "member_score"]
    minimum_level: Literal["low", "medium", "high"] | None
    minimum_score: float | None

class PromotionPolicy(TypedDict):
    policy_ref: str
    mode: Literal["manual", "automatic"]
    combine: Literal["any", "all"]
    rules: list[Rule]
    goal_template_ref: str | None

class Evaluation(TypedDict):
    evaluation_ref: str
    incident: IncidentRef
    scope_ref: str
    policy_ref: str
    state: Literal["manual", "match", "no_match", "insufficient"]
    matched_rules: list[str]
    missing_rules: list[str]
    members: list[Version]
    proposal: PromoteIncident | None

class CaseImpact(TypedDict):
    case: CaseRef
    state: Literal["active", "closed"]
    decision: Literal["update", "candidate", "review_closed", "unaffected"]
    scope_refs: list[str]
    incidents: list[IncidentRef]
    removed_incidents: list[IncidentRef]
    questions: list[QuestionRef]
    added: list[EvidenceRef]
    withdrawn: list[EvidenceRef]
    reason_ref: str

class PromotionScope(TypedDict):
    scope_ref: str
    incident: IncidentRef
    subject_refs: list[str]
    activity_refs: list[str]
    start: str | None
    end: str | None
    goal_refs: list[str]

class Route(TypedDict):
    route_ref: str
    scope_ref: str
    alert: AlertChanged | None
    incident: IncidentRef | None
    state: Literal["review", "candidate", "awaiting_promotion", "completed", "opened", "updated", "review_closed", "unaffected"]
    case: CaseRef | None
    questions: list[QuestionRef]
    reason_ref: str
    follow_up: str | None
    signal_id: str | None
    delta_id: str | None

class RouteDecision(TypedDict):
    expected_route_ref: str
    action: Literal["review", "complete", "confirm_link", "reject_link"]
    evidence: list[EvidenceRef]
    reason: str
    follow_up: str | None

class Routing(TypedDict):
    change_ref: str
    routes: list[Route]
    promotions: list[Promotion]
    evaluation_refs: list[str]

def route_change(ctx: Context, change: Impact) -> Routing | Failure: ...
def affected_cases(ctx: Context, change: Impact) -> list[CaseImpact] | Failure: ...
def route_case(ctx: Context, change: Impact, impact: CaseImpact) -> Route | Failure: ...
def build_case_delta(ctx: Context, change: Impact, impact: CaseImpact) -> CaseDelta | Failure: ...
def remaining_scopes(ctx: Context, change: Impact, cases: list[CaseImpact]) -> list[PromotionScope] | Failure: ...
def evaluate_promotion(ctx: Context, incident: IncidentRef, scope_ref: str, policy: PromotionPolicy) -> Evaluation | Failure: ...
def promote_incident(ctx: Context, request: PromoteIncident) -> Promotion | Failure: ...
def ensure_opening(ctx: Context, request: PromoteIncident, evaluation_ref: str | None) -> Promotion | Failure: ...
def decide_route(ctx: Context, decision: RouteDecision) -> Route | Failure: ...
def get_routing(ctx: Context, change_ref: str) -> Routing | Failure: ...
def get_promotion(ctx: Context, request_id: str) -> Promotion | Failure: ...
def get_opening(ctx: Context, reason_ref: str) -> Opening | Failure: ...
def get_promotion_scope(ctx: Context, scope_ref: str) -> PromotionScope | Failure: ...
def get_evaluation(ctx: Context, evaluation_ref: str) -> Evaluation | Failure: ...
def get_route(ctx: Context, route_ref: str) -> Route | Failure: ...
