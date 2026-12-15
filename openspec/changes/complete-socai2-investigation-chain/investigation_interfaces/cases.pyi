"""05 持续调查的设计合同。只有 AnalysisInput 和 AnalysisOutput 跨越分析模型边界。"""
from typing import Literal, TypeAlias, TypedDict

from .shared import (
    Ack,
    CaseDelta,
    CaseProgress,
    CaseRef,
    CaseUpdate,
    Context,
    Evidence,
    EvidenceRef,
    Failure,
    IncidentRef,
    QuestionProgress,
    QuestionRef,
)

Topic: TypeAlias = Literal["facts", "relations", "interpretation", "authorization", "impact"]
Mode: TypeAlias = Literal["whole", "partitioned", "incremental"]
Pass: TypeAlias = Literal["whole", "partition", "reconcile"]

class Impact(TypedDict):
    case: CaseRef
    questions: list[QuestionRef]
    invalidated_summaries: list[str]
    inspect_all: bool
    reason_ref: str

class NewQuestion(TypedDict):
    proposition: str
    case: CaseRef
    topic: Topic
    title: str
    scope_ref: str
    basis: list[EvidenceRef]
    next_step: str | None
    assignee_ref: str | None

class Assignment(TypedDict):
    case_id: str
    question: QuestionRef
    prior_assignment_ref: str | None
    assignee_ref: str | None

class Feedback(TypedDict):
    case_id: str
    question: QuestionRef
    kind: Literal["reply", "amend", "withdraw", "change_scope", "correct_answer"]
    request_ref: str | None
    previous: EvidenceRef | None
    scope_ref: str | None
    statement: str
    basis: list[EvidenceRef]

class EvidenceRequest(TypedDict):
    case_id: str
    question: QuestionRef
    gap: str
    method: Literal["read", "human"]
    scope_ref: str
    query_ref: str | None

class EvidenceResult(TypedDict):
    request_ref: str
    result_ref: str
    status: Literal["matched", "empty", "partial", "failed", "unknown", "not_queried"]
    evidence: list[EvidenceRef]
    receipt_ref: str

class QuestionNote(TypedDict):
    note: EvidenceRef
    author_ref: str
    recorded_at: str
    request_ref: str | None
    scope_ref: str
    text: str
    replaced_by: EvidenceRef | None
    withdrawn: bool

class QuestionDetail(TypedDict):
    notes: list[QuestionNote]
    pending_reasons: list[str]
    last_check_state: Literal["unchecked", "partial", "checked", "unknown"]
    case: CaseRef
    topic: Topic
    progress: QuestionProgress
    assignment_ref: str | None
    revisions: list[QuestionRef]
    alternatives: list[str]
    disputed: list[str]
    feedback: list[EvidenceRef]
    waiting: list[str]
    results: list[EvidenceResult]
    response_refs: list[str]
    summary_refs: list[str]

def locate_impact(ctx: Context, delta: CaseDelta) -> Impact | Failure: ...
def apply_delta(ctx: Context, delta: CaseDelta) -> Ack | Failure: ...
def open_question(ctx: Context, item: NewQuestion) -> QuestionRef | Failure: ...
def assign_question(ctx: Context, change: Assignment) -> Ack | Failure: ...
def submit_feedback(ctx: Context, feedback: Feedback) -> Ack | Failure: ...
def request_evidence(ctx: Context, request: EvidenceRequest) -> Ack | Failure: ...
def record_evidence(ctx: Context, result: EvidenceResult) -> Ack | Failure: ...
def get_progress(ctx: Context, case_id: str) -> CaseProgress | Failure: ...
def get_question(ctx: Context, case_id: str, question: QuestionRef) -> QuestionDetail | Failure: ...

class RunRequest(TypedDict):
    selection: Literal["fixed", "latest_on_claim"]
    case: CaseRef
    run_id: str
    focus: list[QuestionRef]
    recheck_all: bool

class Basis(TypedDict):
    case: CaseRef
    run_id: str
    prior_report_ref: str | None
    questions: list[QuestionRef]
    incidents: list[IncidentRef]
    delta_ids: list[str]
    active: list[EvidenceRef]
    withdrawn: list[EvidenceRef]
    target: list[QuestionRef]
    inspect_all: bool
    policy_ref: str

class Unit(TypedDict):
    unit_id: str
    phase: Pass
    questions: list[QuestionRef]
    evidence: list[EvidenceRef]
    summary_refs: list[str]
    input_tokens: int
    reserved_output_tokens: int

class Plan(TypedDict):
    run_id: str
    mode: Mode
    reason_ref: str
    units: list[Unit]

class PromptQuestion(TypedDict):
    proposition: str
    required_fact_keys: list[str]
    required_joins: dict[str, str]
    key: str
    topic: Topic
    title: str
    scope: str
    previous_answer: str | None
    previous_limits: list[str]
    open_issues: list[str]

class PromptFact(TypedDict):
    key: str
    subject_keys: list[str]
    role: Literal["observation", "detection", "human", "history", "inference", "execution"]
    scope: str
    observed_time: str | None
    statement: str
    prior_support_for: list[str]
    prior_counter_to: list[str]
    change: Literal["new", "retained", "corrected", "withdrawn"]

class PromptTarget(TypedDict):
    key: str
    subject: str
    scope: str

class QueryView(TypedDict):
    name: str
    status: Literal["matched", "empty", "partial", "failed", "unknown", "not_queried"]
    result_keys: list[str]

class PromptReference(TypedDict):
    key: str
    conditions: list[str]
    excerpt: str

class Examination(TypedDict):
    kind: Literal["fact", "join"]
    key: str
    outcome: Literal["examined", "unknown", "not_examined"]
    direction: Literal["supports", "opposes", "context", "unclear"]
    reason: str
    basis_keys: list[str]

class AnalysisInput(TypedDict):
    references: list[PromptReference]
    phase: Pass
    goal: str
    questions: list[PromptQuestion]
    targets: list[PromptTarget]
    material: list[PromptFact]
    queries: list[QueryView]
    limits: list[str]

class Judgment(TypedDict):
    verdict: Literal["supported", "refuted", "unresolved"]
    examinations: list[Examination]
    key: str
    scope: str
    status: Literal["answered", "uncertain"]
    answer: str
    support: list[str]
    counter: list[str]
    alternatives: list[str]
    disputed: list[str]
    limits: list[str]
    change_reason: str
    next_step: str | None

class SuggestedQuestion(TypedDict):
    proposition: str
    topic: Topic
    title: str
    scope: str
    basis: list[str]
    next_step: str

class SuggestedMeasure(TypedDict):
    question_key: str
    target_keys: list[str]
    action: str
    reason: str
    basis_keys: list[str]
    expected_effect: str

class AnalysisOutput(TypedDict):
    answers: list[Judgment]
    new_questions: list[SuggestedQuestion]
    recommendations: list[SuggestedMeasure]

class Prepared(TypedDict):
    run_id: str
    unit_id: str
    prompt: AnalysisInput
    mapping_ref: str

class Reviewed(TypedDict):
    run_id: str
    unit_id: str
    mapping_ref: str
    accepted: list[Judgment]
    proposed: list[SuggestedQuestion]
    recommendations: list[SuggestedMeasure]
    rejected: list[QuestionRef]
    audit_ref: str

class Summary(TypedDict):
    summary_ref: str
    case: CaseRef
    question: QuestionRef
    scope_ref: str
    text: str
    support: list[EvidenceRef]
    counter: list[EvidenceRef]
    members: list[EvidenceRef]
    occurrences: int | None
    first_at: str | None
    last_at: str | None
    limits: list[str]
    source_unit_ids: list[str]
    valid: bool

class Coverage(TypedDict):
    question: QuestionRef
    received: list[str]
    included: list[str]
    checked: list[str]
    unchecked: list[EvidenceRef]
    outcome: Literal["unexamined", "unknown", "unchanged", "changed"]

class Recommendation(TypedDict):
    recommendation_ref: str
    case: CaseRef
    report_ref: str
    question: QuestionRef
    target_refs: list[str]
    action: str
    reason: str
    basis: list[EvidenceRef]
    expected_effect: str
    audit_ref: str

class StageReport(TypedDict):
    report_ref: str
    case: CaseRef
    run_id: str
    prior_report_ref: str | None
    changes: list[str]
    questions: list[QuestionProgress]
    coverage: list[Coverage]
    summaries: list[str]
    remaining_risks: list[str]
    recommendation_refs: list[str]

class RunResult(TypedDict):
    case: CaseRef
    run_id: str
    mode: Mode | None
    state: Literal["planned", "running", "finished", "failed", "unknown", "unsent"]
    delivery: Literal["none", "partial", "complete"]
    publication: Literal["pending", "published", "superseded", "withheld"]
    report_ref: str | None
    unit_audit_refs: list[str]
    errors: list[Failure]

def schedule_run(ctx: Context, request: RunRequest) -> RunResult | Failure: ...
def run_investigation(ctx: Context, request: RunRequest) -> RunResult | Failure: ...
def freeze_basis(ctx: Context, request: RunRequest) -> Basis | Failure: ...
def plan_units(ctx: Context, basis: Basis) -> Plan | Failure: ...
def prepare_unit(ctx: Context, basis: Basis, unit: Unit) -> Prepared | Failure: ...
def analyze(ctx: Context, prompt: AnalysisInput) -> AnalysisOutput | Failure: ...
def validate_answers(ctx: Context, prepared: Prepared, output: AnalysisOutput) -> Reviewed | Failure: ...
def summarize(ctx: Context, basis: Basis, reviewed: Reviewed) -> list[Summary] | Failure: ...
def get_summary(ctx: Context, case_id: str, summary_ref: str) -> Summary | Failure: ...
def expand_summary(ctx: Context, case_id: str, summary_ref: str) -> list[Evidence] | Failure: ...
def plan_reconciliation(ctx: Context, basis: Basis, summaries: list[Summary]) -> list[Unit] | Failure: ...
def assemble_report(ctx: Context, basis: Basis, reviews: list[Reviewed]) -> StageReport | Failure: ...
def publish_report(ctx: Context, basis: Basis, report: StageReport) -> RunResult | Failure: ...
def enqueue_update(ctx: Context, update: CaseUpdate) -> Ack | Failure: ...
def get_run(ctx: Context, case_id: str, run_id: str) -> RunResult | Failure: ...
def get_report(ctx: Context, case_id: str, report_ref: str) -> StageReport | Failure: ...
def get_recommendation(ctx: Context, case_id: str, recommendation_ref: str) -> Recommendation | Failure: ...
