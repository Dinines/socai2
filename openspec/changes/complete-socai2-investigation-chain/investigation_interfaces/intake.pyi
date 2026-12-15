"""01–02 告警业务签名。消息约束沿用上级 JSON Schema，以下为内部调用设计。"""
from typing import Literal, TypeAlias, TypedDict

from .history import (  # noqa: F401 - 标出分诊调用的历史查询入口
    HistoryDetail,
    find_history,
)
from .shared import Ack, Context, Evidence, EvidenceRef, Failure, QuestionRef
from .wire import (
    AcceptAlert,
    AlertChanged,
    FindHistory,
    GetAlert,
    GetAttempt,
    GetReceipt,
    HistoryPage,
    Receipt,
    Risk,
    Snapshot,
    TriageJob,
    TriageResult,
    Version,
)

# 接收与分组
class Inspected(TypedDict):
    command: AcceptAlert
    identity_policy_ref: str
    body_digest: str | None
    observations: list[Evidence]
    hold_reason: Literal["missing_identity", "invalid_material", "scope_conflict", "revision_conflict"] | None

class Admission(TypedDict):
    outcome: Literal["created", "revised", "duplicate", "held"]
    reason: Literal["missing_identity", "immutable_conflict", "missing_predecessor",
                    "revision_conflict", "invalid_material", "scope_conflict"] | None
    version: Version | None
    previous_material_id: str | None
    first_change_no: int | None

class GroupKey(TypedDict):
    rule_ref: str
    start: str
    end: str
    match_refs: list[str]

class GroupView(TypedDict):
    group_id: str
    key: GroupKey
    members: list[Version]
    first_at: str
    last_at: str
    exceptions: list[EvidenceRef]
    highest_risk_member: Version | None

class GroupCounts(TypedDict):
    deliveries: int
    alerts: int
    groups: int
    ungrouped: int
    confirmed_occurrences: int | None
    consolidation_ratio: float | None

def accept_alert(ctx: Context, command: AcceptAlert) -> Receipt | Failure: ...
def accept_batch(ctx: Context, commands: list[AcceptAlert]) -> list[Receipt | Failure] | Failure: ...
def check_delivery(ctx: Context, command: AcceptAlert) -> Receipt | None | Failure: ...
def inspect_report(ctx: Context, command: AcceptAlert) -> Inspected | Failure: ...
def classify_report(ctx: Context, report: Inspected) -> Admission | Failure: ...
def commit_receipt(ctx: Context, report: Inspected, decision: Admission) -> Receipt | Failure: ...
def recheck_held(ctx: Context, receipt_id: str, command: AcceptAlert) -> Receipt | Failure: ...
def get_receipt(ctx: Context, query: GetReceipt) -> Receipt | Failure: ...
def get_alert(ctx: Context, query: GetAlert) -> Snapshot | Failure: ...
def get_observations(ctx: Context, facts_ref: str) -> list[Evidence] | Failure: ...
def group_key(ctx: Context, occurred_at: str | None, facts: list[Evidence]) -> GroupKey | None | Failure: ...
def regroup_alert(ctx: Context, expected: AlertChanged, rule_ref: str) -> Snapshot | Failure: ...
def get_group(ctx: Context, group_id: str, as_of: str) -> GroupView | Failure: ...
def group_counts(ctx: Context, rule_ref: str, start: str, end: str, as_of: str) -> GroupCounts | Failure: ...

# 先登记工作，再冻结作业
class TriageWork(TypedDict):
    work_id: str
    source: AlertChanged
    reason: Literal["initial", "revision", "recheck"]

class Background(TypedDict):
    source_ref: str
    status: Literal["matched", "empty", "partial", "failed", "unknown", "not_queried"]
    records: list[Evidence]
    receipt_ref: str

class Basis(TypedDict):
    work: TriageWork
    snapshot: Snapshot
    facts: list[Evidence]
    context: list[Background]
    history: HistoryPage
    comparisons: list[HistoryDetail]
    as_of: str
    policy_ref: str

def notify_urgent(ctx: Context, snapshot: Snapshot) -> list[Ack] | Failure: ...
def prepare_triage(ctx: Context, work: TriageWork) -> TriageJob | Failure: ...
def collect_context(ctx: Context, snapshot: Snapshot, facts: list[Evidence]) -> list[Background] | Failure: ...
def plan_history(ctx: Context, snapshot: Snapshot, facts: list[Evidence]) -> FindHistory | None | Failure: ...
def history_for_triage(ctx: Context, work: TriageWork, query: FindHistory | None) -> HistoryPage | Failure: ...
def freeze_job(ctx: Context, basis: Basis) -> TriageJob | Failure: ...

# 只把 ModelInput 交给模型。证据别名与原件的绑定留在后台。
FieldValue: TypeAlias = str | int | float | bool | None | list[FieldValue] | dict[str, FieldValue]
Verdict: TypeAlias = Literal["true_positive", "false_positive", "benign", "needs_review"]

class VisibleField(TypedDict):
    evidence_id: str
    role: Literal["observation", "detection", "human", "history", "inference"]
    field: str
    value: FieldValue

class ModelInput(TypedDict):
    observations: list[VisibleField]
    detection: list[VisibleField]
    context: list[VisibleField]
    history: list[VisibleField]
    gaps: list[str]

class Recommendation(TypedDict):
    question: str
    action: str
    reason: str
    evidence_ids: list[str]

class Mapping(TypedDict):
    tactic_id: str | None
    technique_id: str | None
    evidence_ids: list[str]

class Decision(TypedDict):
    verdict: Verdict
    rationale: str
    evidence_ids: list[str]
    confidence: float | None

class ModelAnswer(Decision):
    recommendations: list[Recommendation]
    attck_mappings: list[Mapping]

class Attempt(TypedDict):
    job: TriageJob
    run_id: str
    attempt_no: int
    basis: Basis

class Prepared(TypedDict):
    body: ModelInput
    aliases: dict[str, EvidenceRef]
    omitted_refs: list[EvidenceRef]
    prompt_ref: str
    schema_ref: str

class Reply(TypedDict):
    raw_reply_ref: str
    usage_ref: str | None
    answer: ModelAnswer | None

class Checked(TypedDict):
    core: Decision | None
    recommendations: list[Recommendation] | None
    attck_mappings: list[Mapping] | None
    retained_refs: list[str]
    rejected_paths: list[str]
    mapping_state: Literal["available", "partial", "unavailable"]
    quality: Literal["passed", "review", "failed"]
    review_refs: list[str]

class Assessment(TypedDict):
    version: Version
    run_id: str
    basis_ref: str
    checked: Checked
    aliases: dict[str, EvidenceRef]
    catalog_ref: str | None
    factors_ref: str | None

def run_triage(ctx: Context, job: TriageJob) -> TriageResult | Failure: ...
def begin_attempt(ctx: Context, job: TriageJob) -> Attempt | TriageResult | Failure: ...
def build_triage_input(ctx: Context, attempt: Attempt) -> Prepared | Failure: ...
def call_triage_model(ctx: Context, attempt: Attempt, prepared: Prepared) -> Reply | Failure: ...
def check_triage_reply(ctx: Context, attempt: Attempt, prepared: Prepared, reply: Reply) -> Checked | Failure: ...
def check_mapping(ctx: Context, prepared: Prepared, mapping: Mapping) -> list[EvidenceRef] | Failure: ...
def finish_attempt(ctx: Context, attempt: Attempt, result: Checked | Failure, factors: Factors | None, risk: Risk | None) -> TriageResult | Failure: ...
def get_attempt(ctx: Context, query: GetAttempt) -> TriageResult | Failure: ...
def get_assessment(ctx: Context, assessment_ref: str) -> Assessment | Failure: ...

# 风险重算、人工修订与变化交接
class Factors(TypedDict):
    credibility: float | None
    credibility_refs: list[EvidenceRef]
    false_positive_reasons: list[str]
    counter_reasons: list[str]
    asset: float | None
    vulnerability: float | None
    intelligence: float | None
    anomaly: float | None
    missing: list[str]
    sources_ref: str

class Feedback(TypedDict):
    version: Version
    prior_ref: str | None
    assessment_ref: str | None
    action: Literal["confirm", "correct", "withdraw"]
    verdict: Verdict | None
    reason: str
    evidence: list[EvidenceRef]

class PriorityView(TypedDict):
    urgent: list[AlertChanged]
    scored: list[AlertChanged]
    pending: list[AlertChanged]

class Review(TypedDict):
    version: Version
    question: QuestionRef
    prior_ref: str | None
    text: str
    scope_ref: str
    evidence: list[EvidenceRef]
    checked: list[str]
    gaps: list[str]
    next_step: str | None
    status: Literal["open", "resolved"]

def derive_factors(ctx: Context, basis: Basis, checked: Checked | None) -> Factors | Failure: ...
def score_alert(ctx: Context, factors: Factors, policy_ref: str | None) -> Risk | Failure: ...
def get_factors(ctx: Context, factors_ref: str) -> Factors | Failure: ...
def prioritize_alerts(ctx: Context, changes: list[AlertChanged]) -> PriorityView | Failure: ...
def rescore_alert(ctx: Context, expected: AlertChanged, basis_ref: str) -> Snapshot | Failure: ...
def record_feedback(ctx: Context, expected: AlertChanged, feedback: Feedback) -> Snapshot | Failure: ...
def get_feedback(ctx: Context, feedback_ref: str) -> Feedback | Failure: ...
def save_review(ctx: Context, expected: AlertChanged, review: Review) -> Snapshot | Failure: ...
def get_review(ctx: Context, review_ref: str) -> Review | Failure: ...
def assign_review(ctx: Context, question: QuestionRef, assignee_ref: str | None) -> Ack | Failure: ...
def invalidate_basis(ctx: Context, withdrawn: EvidenceRef) -> list[AlertChanged] | Failure: ...
def append_change(ctx: Context, previous_no: int, snapshot: Snapshot) -> AlertChanged | Failure: ...
def publish_alert_change(ctx: Context, change: AlertChanged, target: Literal["history", "incidents"]) -> Ack | Failure: ...
