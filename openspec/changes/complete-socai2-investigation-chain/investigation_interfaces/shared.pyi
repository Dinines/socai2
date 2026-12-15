"""拟议的内部类型。scope、幂等键与时间由可信边界构造，不接收模型指定。"""
from typing import Literal, TypedDict

class Context(TypedDict):
    scope: str
    request_id: str
    actor_ref: str
    policy_ref: str
    now: str

class Failure(TypedDict):
    code: Literal[
        "invalid_contract", "invalid_profile", "delivery_conflict", "not_found",
        "dependency_unavailable", "commit_unknown", "stale_basis", "conflict",
        "gap", "not_allowed", "insufficient_evidence", "unavailable", "closed",
        "invalid_output", "over_budget", "unknown_execution"
    ]
    correlation_id: str
    detail_ref: str | None

class Ack(TypedDict):
    status: Literal["applied", "duplicate", "pending", "ignored"]
    ref: str

class IncidentRef(TypedDict):
    incident_id: str
    revision: int

class CaseRef(TypedDict):
    case_id: str
    revision: int  # 调查材料变更序号，不是模型轮次

class QuestionRef(TypedDict):
    question_id: str
    revision: int

class EvidenceRef(TypedDict):
    source_id: str
    version_id: str
    path: str

class Evidence(TypedDict):
    ref: EvidenceRef
    role: Literal["observation", "detection", "human", "history", "inference", "execution"]
    occurred_at: str | None
    known_at: str
    subject_refs: list[str]
    content_ref: str

class CaseDelta(TypedDict):
    scope: str
    delta_id: str
    case: CaseRef
    cause: Literal["opened", "incident_changed", "corrected", "removed", "supplement",
                   "response", "feedback", "reopened", "invalidated"]
    incidents: list[IncidentRef]
    removed_incidents: list[IncidentRef]
    added: list[EvidenceRef]
    withdrawn: list[EvidenceRef]
    questions: list[QuestionRef]
    reason_ref: str
    occurred_at: str | None
    recorded_at: str

class QuestionProgress(TypedDict):
    question: QuestionRef
    title: str
    state: Literal["open", "review", "resolved"]
    conclusion: str | None
    scope_ref: str
    support: list[EvidenceRef]
    counter: list[EvidenceRef]
    checked: list[str]
    gaps: list[str]
    next_step: str | None
    assignee_ref: str | None
    updated_at: str

class CaseProgress(TypedDict):
    case: CaseRef
    state: Literal["active", "closed"]
    incidents: list[IncidentRef]
    covered_revision: int
    pending_delta_ids: list[str]
    questions: list[QuestionProgress]
    report_ref: str | None
    last_change: str
    response_refs: list[str]

class CaseUpdate(TypedDict):
    scope: str
    update_id: str
    case: CaseRef
    questions: list[QuestionRef]
    withdrawn: list[EvidenceRef]
    report_ref: str | None
    reason_ref: str

def append_delta(ctx: Context, delta: CaseDelta) -> CaseDelta | Failure: ...
def read_delta(ctx: Context, case: CaseRef) -> CaseDelta | Failure: ...
def resolve_evidence(ctx: Context, ref: EvidenceRef) -> Evidence | Failure: ...
