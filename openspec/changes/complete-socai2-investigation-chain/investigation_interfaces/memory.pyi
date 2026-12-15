"""V2 内部调查记忆合同。读写均受 Context.scope 约束。没有数据库或模型实现。"""
from typing import Literal, TypedDict

from .cases import Basis, Prepared, QuestionNote, Reviewed, Summary, Topic
from .shared import (
    Ack,
    CaseDelta,
    CaseProgress,
    CaseRef,
    Context,
    EvidenceRef,
    Failure,
    QuestionRef,
)

class PartitionMark(TypedDict):
    stream_ref: str
    partition: str
    epoch: str
    received: int | None
    routed: int | None
    indexed: int | None
    unresolved_refs: list[str]

class ProcessingCut(TypedDict):
    cut_ref: str
    domain_ref: str
    as_of: str
    positions: list[PartitionMark]
    history_view_ref: str | None
    history_state: Literal["complete", "partial", "not_requested"]
    gap_refs: list[str]

class Origin(TypedDict):
    kind: Literal["triage", "incident", "case"]
    subject_ref: str
    source_revision: str
    context_artifact_ref: str | None
    source_path: str | None
    run_id: str | None
    question_key: str

class QuestionLink(TypedDict):
    origin: Origin
    case: CaseRef
    target: QuestionRef
    relation: Literal["continued", "split", "related"]
    scope_ref: str
    reason_ref: str

class Claim(TypedDict):
    case_id: str
    question: QuestionRef
    topic: Topic
    claim_id: str
    title: str
    proposition: str | None
    scope_ref: str
    dependency_group_refs: list[str]

class Binding(TypedDict):
    binding_ref: str
    claim: Claim
    evidence: EvidenceRef
    scope_ref: str
    direction: Literal["supports", "opposes", "context", "unclear"]
    authority: Literal["source", "human", "reviewed", "candidate"]
    attribution_ref: str
    effective_from: str | None
    effective_until: str | None
    known_at: str
    required: bool

class Replacement(TypedDict):
    old: EvidenceRef
    replacement: EvidenceRef | None
    scope_ref: str
    reason_ref: str

class FieldChange(TypedDict):
    change_ref: str
    known_at: str
    replacements: list[Replacement]
    added: list[EvidenceRef]
    origin_ref: str

class ChangeImpact(TypedDict):
    change_ref: str
    invalidated_use_refs: list[str]
    pending_domain_refs: list[str]
    deltas: list[CaseDelta]

class RequiredItem(TypedDict):
    item_id: str
    delta_id: str
    member_ref: str
    binding_ref: str | None
    evidence: EvidenceRef | None
    dependency_ref: str | None

class FrozenQuestion(TypedDict):
    claim: Claim
    input_revision: int
    scope_revision: int
    previous_answer_ref: str | None
    required: list[RequiredItem]
    required_join_refs: list[str]
    dependency_version_refs: list[str]
    missing_refs: list[str]

class MemoryBasis(TypedDict):
    basis: Basis
    cut: ProcessingCut
    lifecycle_revision: int
    snapshot_ref: str
    questions: list[FrozenQuestion]
    budget_ref: str
    schema_ref: str

class CheckRecord(TypedDict):
    question: QuestionRef
    item_id: str
    unit_id: str | None
    state: Literal["unsent", "sent", "checked", "unknown", "reused", "rejected"]
    direction: Literal["supports", "opposes", "context", "unclear"] | None
    verification: Literal["pending", "accepted", "disputed", "rejected"]
    proof_ref: str | None
    reused_check_ref: str | None

class JoinRecord(TypedDict):
    question: QuestionRef
    join_ref: str
    unit_ids: list[str]
    state: Literal["pending", "checked", "unknown", "rejected"]
    proof_ref: str | None

class CheckBatch(TypedDict):
    snapshot_ref: str
    run_id: str
    records: list[CheckRecord]
    joins: list[JoinRecord]

class BasisDecision(TypedDict):
    question: QuestionRef
    checked_cut_ref: str
    state: Literal["reusable", "recheck", "unknown"]
    reason_refs: list[str]

class QuestionPublication(TypedDict):
    input_question: QuestionRef
    result_question: QuestionRef | None
    run_id: str
    state: Literal["published", "unchanged", "stale", "incomplete", "disputed", "closed"]
    answer_ref: str | None
    decision: BasisDecision
    outstanding_refs: list[str]

class AnswerVersion(TypedDict):
    answer_ref: str
    previous_ref: str | None
    claim: Claim
    run_id: str
    snapshot_ref: str
    verdict: Literal["supported", "refuted", "unresolved"]
    answer: str
    support: list[str]
    counter: list[str]
    disputed: list[str]
    alternatives: list[str]
    limits: list[str]
    change_reason: str
    outstanding: list[str]
    next_step: str | None
    recorded_at: str

class CaseMoment(TypedDict):
    case: CaseRef
    sequence: int
    recorded_at: str
    cause_ref: str
    events: list[Literal["opened", "delta", "review", "answer", "assignment", "report", "closure", "reopened"]]
    changed_questions: list[QuestionRef]
    changed_artifact_refs: list[str]

class QuestionMemory(TypedDict):
    claim: Claim
    origins: list[QuestionLink]
    bindings: list[Binding]
    notes: list[QuestionNote]
    previous_answer_refs: list[str]
    applicability: Literal["unanswered", "current", "needs_review", "unknown"]
    current_answer: AnswerVersion | None
    next_step: str | None
    pending_reasons: list[str]
    last_check_state: Literal["unchecked", "partial", "checked", "unknown"]
    pending_refs: list[str]
    last_check_ref: str | None
    assignment_ref: str | None

class MemoryView(TypedDict):
    moment: CaseMoment
    goal: str
    scope_ref: str
    progress: CaseProgress
    questions: list[QuestionMemory]
    unavailable_refs: list[str]

class ContextSelection(TypedDict):
    snapshot_ref: str
    unit_id: str
    required_item_ids: list[str]
    direct_item_ids: list[str]
    summaries: list[Summary]
    summary_item_ids: dict[str, list[str]]
    deferred_item_ids: list[str]
    excluded_optional_refs: list[str]
    input_tokens: int
    reserved_output_tokens: int
    fits: bool

class RunMemory(TypedDict):
    frozen: MemoryBasis
    checks: list[CheckBatch]
    publications: list[QuestionPublication]
    report_ref: str | None

def read_processing_cut(ctx: Context, domain_ref: str, include_history: bool) -> ProcessingCut | Failure: ...
def link_question(ctx: Context, link: QuestionLink) -> Ack | Failure: ...
def bind_memory(ctx: Context, binding: Binding) -> Ack | Failure: ...
def apply_field_change(ctx: Context, change: FieldChange) -> ChangeImpact | Failure: ...
def freeze_memory(ctx: Context, basis: Basis, cut: ProcessingCut) -> MemoryBasis | Failure: ...
def record_checks(ctx: Context, batch: CheckBatch) -> Ack | Failure: ...
def check_question_basis(ctx: Context, frozen: MemoryBasis, question: QuestionRef) -> BasisDecision | Failure: ...
def publish_question_progress(ctx: Context, frozen: MemoryBasis, question: QuestionRef, reviews: list[Reviewed]) -> QuestionPublication | Failure: ...
def read_question_memory(ctx: Context, case_id: str, question: QuestionRef) -> QuestionMemory | Failure: ...
def get_run_memory(ctx: Context, case_id: str, run_id: str) -> RunMemory | Failure: ...
def select_context(ctx: Context, frozen: MemoryBasis, unit_id: str) -> ContextSelection | Failure: ...
def map_checks(ctx: Context, prepared: Prepared, reviewed: Reviewed) -> CheckBatch | Failure: ...
def read_memory_at(ctx: Context, case_id: str, sequence: int | None) -> MemoryView | Failure: ...
def get_answer(ctx: Context, case_id: str, answer_ref: str) -> AnswerVersion | Failure: ...
