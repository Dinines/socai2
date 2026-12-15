"""V2 业务用例补充。结构用于内部端口和受控读取投影，不替换现有告警消息。"""
from typing import Literal, TypedDict

from .cases import EvidenceResult, StageReport
from .incidents import Association, Goal, PromotionScope, Route
from .memory import Origin
from .response import Closure, ReviewResult, ReviewSignal
from .shared import (
    Ack,
    CaseRef,
    Context,
    EvidenceRef,
    Failure,
    IncidentRef,
    QuestionRef,
)
from .wire import Version

class AlertRouting(TypedDict):
    version: Version
    expected_ref: str
    association: Association
    routes: list[Route]

class Limits(TypedDict):
    subject_refs: list[str]
    activity_refs: list[str]
    start: str | None
    end: str | None
    selected: list[Version]
    follow: Literal["incident", "selected"]

class ScopePreview(TypedDict):
    scope: PromotionScope
    limits: Limits
    excluded_refs: list[str]
    suggested_goal: str | None
    suggested_questions: list[Goal]
    origins: list[Origin]
    conflicts: list[str]

class MembershipChange(TypedDict):
    case: CaseRef
    scope_ref: str
    incident: IncidentRef
    action: Literal["exclude", "restore", "stop_following"]
    member: Version | None
    reason: str

class Resolution(TypedDict):
    route_ref: str
    previous_ref: str | None
    scope_ref: str
    version: Version | None
    incident: IncidentRef | None
    decision: Literal["completed", "revised", "withdrawn"]
    reason: str
    revisit_when: str | None
    evidence: list[EvidenceRef]
    known_at: str

class Gap(TypedDict):
    case: CaseRef
    question: QuestionRef
    scope_ref: str
    missing: str
    subject_refs: list[str]
    start: str | None
    end: str | None

class QueryPlan(TypedDict):
    gap: Gap
    query_ref: str | None
    method: Literal["read", "human", "unavailable"]
    source_ref: str | None
    budget_ref: str
    reason_ref: str

class Notice(TypedDict):
    notice_ref: str
    source_kind: Literal["incident", "case"]
    source_ref: str
    revision: int
    reason_ref: str
    state: Literal["pending", "sent", "failed", "unknown"]
    receipt_ref: str | None

class KnowledgeUse(TypedDict):
    reference_ref: str
    version_ref: str
    conditions: list[str]
    relevance: str
    state: Literal["applicable", "inapplicable", "uncertain"]
    content_ref: str

class ReportItem(TypedDict):
    item_ref: str
    kind: Literal["finding", "entity", "indicator", "relationship", "timeline", "technique", "impact"]
    scope_ref: str
    state: Literal["confirmed", "pending", "unknown", "not_applicable"]
    text: str
    occurred_at: str | None
    endpoint_refs: list[str]
    basis: list[EvidenceRef]
    questions: list[QuestionRef]
    supersedes_ref: str | None

class ReportView(TypedDict):
    report: StageReport
    overview: str
    assessed_level_ref: str | None
    effective_level_ref: str | None
    items: list[ReportItem]
    knowledge: list[KnowledgeUse]
    markdown_ref: str

class Archive(TypedDict):
    closure: Closure
    signals: list[ReviewSignal]
    decisions: list[ReviewResult]

def get_alert_routing(ctx: Context, alert_id: str) -> AlertRouting | Failure: ...
def preview_promotion(ctx: Context, incident: IncidentRef, limits: Limits) -> ScopePreview | Failure: ...
def change_membership(ctx: Context, command: MembershipChange) -> Ack | Failure: ...
def record_resolution(ctx: Context, resolution: Resolution) -> Ack | Failure: ...
def read_resolutions(ctx: Context, query_id: str, comparison_ref: str) -> list[Resolution] | Failure: ...
def plan_evidence(ctx: Context, gap: Gap) -> QueryPlan | Failure: ...
def execute_read(ctx: Context, request_ref: str, query_ref: str) -> EvidenceResult | Failure: ...
def notify_review(ctx: Context, source_ref: str, revision: int, reason_ref: str) -> Notice | Failure: ...
def get_notice(ctx: Context, notice_ref: str) -> Notice | Failure: ...
def select_knowledge(ctx: Context, snapshot_ref: str, question: QuestionRef, purpose: str) -> list[KnowledgeUse] | Failure: ...
def get_report_view(ctx: Context, case_id: str, run_id: str, report_ref: str) -> ReportView | Failure: ...
def list_archives(ctx: Context, case_id: str) -> list[Archive] | Failure: ...
