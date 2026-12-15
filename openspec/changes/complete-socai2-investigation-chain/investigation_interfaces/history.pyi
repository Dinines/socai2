"""历史告警记忆。所有查询都要同时限制行为时间、已知时间和可见范围。"""
from typing import Literal, TypedDict

from .shared import (
    Ack,
    CaseRef,
    Context,
    Evidence,
    EvidenceRef,
    Failure,
    IncidentRef,
    QuestionRef,
)
from .wire import AlertChanged, FindHistory, HistoryHit, HistoryPage, Snapshot, Version

class Entry(TypedDict):
    change: AlertChanged
    observed_at: str | None
    known_from: str
    known_until: str | None
    subject_refs: list[str]
    activity_refs: list[str]
    observations: list[EvidenceRef]
    judgment_ref: str | None
    feedback_ref: str | None
    disposition_ref: str | None

class Coverage(TypedDict):
    query_id: str
    as_of: str
    branches: list[str]
    missing_sources: list[str]
    returned: int
    truncated: bool
    reasons: list[str]

class Candidates(TypedDict):
    entries: list[Entry]
    coverage: Coverage

class Comparison(TypedDict):
    against: Version
    history: Version
    matches: list[str]
    differences: list[str]
    unknown: list[str]
    observation_refs: list[EvidenceRef]
    historical_judgment_ref: str | None
    historical_feedback_ref: str | None

class Disposition(TypedDict):
    case: CaseRef
    version: Version
    execution_ref: str
    verification_ref: str | None
    effective_at: str | None
    target_refs: list[str]
    outcome: Literal["verified", "ineffective", "pending", "unknown"]
    recorded_at: str

class HistoryDetail(TypedDict):
    comparison: Comparison
    evidence: list[Evidence]
    dispositions: list[Disposition]
    current_use: Literal["reference", "withdrawn", "unchecked"]

class Use(TypedDict):
    evidence: EvidenceRef
    purpose: Literal["comparison", "support", "counter", "decision", "lesson"]
    artifact_ref: str
    incident: IncidentRef | None
    case: CaseRef | None
    question: QuestionRef | None

class Impact(TypedDict):
    event_id: str
    withdrawn: list[EvidenceRef]
    uses: list[Use]
    suspended_lesson_refs: list[str]
    reason_ref: str

class Lesson(TypedDict):
    lesson_id: str
    revision: int
    case: CaseRef
    preconditions: list[str]
    steps: list[str]
    exceptions: list[str]
    basis: list[EvidenceRef]
    reviewed_by: str
    reviewed_at: str

class LessonSearch(TypedDict):
    as_of: str
    activity_refs: list[str]
    subject_refs: list[str]
    limit: int

def index_alert(ctx: Context, change: AlertChanged) -> Ack | Failure: ...
def build_entry(ctx: Context, snapshot: Snapshot, observations: list[Evidence]) -> Entry | Failure: ...
def commit_entry(ctx: Context, entry: Entry, previous_no: int) -> Ack | Failure: ...
def record_disposition(ctx: Context, disposition: Disposition) -> Ack | Failure: ...

def find_history(ctx: Context, query: FindHistory) -> HistoryPage | Failure: ...
def collect_candidates(ctx: Context, query: FindHistory) -> Candidates | Failure: ...
def rank_entries(ctx: Context, query: FindHistory, batch: Candidates) -> Candidates | Failure: ...
def compare_entry(ctx: Context, query: FindHistory, entry: Entry) -> Comparison | Failure: ...
def save_history_page(ctx: Context, query: FindHistory, selected: Candidates, comparisons: list[Comparison]) -> HistoryPage | Failure: ...
def get_history_page(ctx: Context, query_id: str) -> HistoryPage | Failure: ...
def get_coverage(ctx: Context, coverage_ref: str) -> Coverage | Failure: ...
def expand_hit(ctx: Context, query_id: str, hit: HistoryHit) -> HistoryDetail | Failure: ...

def register_uses(ctx: Context, uses: list[Use]) -> Ack | Failure: ...
def invalidate_uses(ctx: Context, event_id: str, withdrawn: list[EvidenceRef], reason_ref: str) -> Impact | Failure: ...
def publish_impact(ctx: Context, impact: Impact) -> Ack | Failure: ...
def publish_lesson(ctx: Context, lesson: Lesson) -> Ack | Failure: ...
def recall_lessons(ctx: Context, query: LessonSearch) -> list[Lesson] | Failure: ...
def withdraw_lesson(ctx: Context, lesson_id: str, revision: int, reason_ref: str) -> Impact | Failure: ...
