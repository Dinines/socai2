"""Analyst-authored scope, independent of collected observations."""
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, IPvAnyAddress, model_validator

from .baseline_contracts import Contract

Identity = Annotated[str, Field(min_length=1, max_length=4096, pattern=r"\S")]
Port = Annotated[int, Field(ge=0, le=65535)]


class ProactiveObject(Contract):
    kind: Literal["asset", "account", "process", "file", "connection"]
    device_id: Identity | None = None
    address: Identity | None = None
    domain: Identity | None = None
    account: Identity | None = None
    instance_id: Identity | None = None
    path: Identity | None = None
    hash_algorithm: Identity | None = None
    hash_value: Identity | None = None
    src_ip: IPvAnyAddress | None = None
    dst_ip: IPvAnyAddress | None = None
    protocol: Identity | None = None
    src_port: Port | None = None
    dst_port: Port | None = None

    @model_validator(mode="after")
    def identity(self):
        alternatives = {
            "asset": [{"device_id"}, {"address"}],
            "account": [{"domain", "account"}],
            "process": [{"device_id", "instance_id"}],
            "file": [{"device_id", "path"}, {"hash_algorithm", "hash_value"}],
            "connection": [{"src_ip", "dst_ip", "protocol", "src_port", "dst_port"}],
        }[self.kind]
        present = self.model_dump(exclude_none=True).keys() - {"kind"}
        if present not in alternatives and present != set.union(*alternatives):
            raise ValueError("incomplete or unrelated object identity")
        return self


class ProactiveCaseCreate(Contract):
    operation_key: UUID
    title: str = Field(min_length=1, max_length=200, pattern=r"\S")
    goal: str = Field(min_length=1, max_length=20000, pattern=r"\S")
    object: ProactiveObject
    additional_objects: list[ProactiveObject] = Field(default_factory=list)
    time_from: AwareDatetime
    time_to: AwareDatetime
    human_clue: str | None = Field(default=None, max_length=20000)

    @model_validator(mode="after")
    def valid_window(self):
        if self.time_from >= self.time_to:
            raise ValueError("time_from must precede time_to")
        return self


class CasePreparation(Contract):
    case_id: UUID
    origin: Literal["alert", "incident", "proactive"]
    scope_version: int
    status: str
    scope: ProactiveCaseCreate | None
    increment_authorized: bool = False
    reason: str | None = None


class CaseScopeChange(Contract):
    operation_key: UUID
    scope_version: int = Field(ge=0)
    plan_version: int | None = Field(ge=1)
    reason: Identity
    object: ProactiveObject | None = None
    time_from: AwareDatetime | None = None
    time_to: AwareDatetime | None = None
    accept_suggestion: bool = False
    goal: str | None = Field(default=None, min_length=1, max_length=20000, pattern=r"\S")


class CaseAlertSelection(Contract):
    operation_key: UUID
    scope_version: int = Field(ge=1)
    plan_version: int = Field(ge=1)
    alert_id: UUID
    material_id: UUID
    reason: Identity


class CaseSelectedAlert(Contract):
    case_id: UUID
    scope_version: int
    plan_version: int
    alert_id: UUID
    material_id: UUID
    reason: Identity


class PlanQuestion(Contract):
    question: Identity
    evidence_needed: Identity
    next_step: Identity
    refs: list[str]


class PlanAlert(Contract):
    alert_id: str
    material_id: str
    event_time: str | None
    paths: list[str]
    ref: str


class PlanAssetFinding(Contract):
    ref_id: str
    basis: str
    observed_at: AwareDatetime
    severity: str | None
    component: str | None
    protocol: str | None
    port: Port | None
    title: str | None


class PlanAssetBackground(Contract):
    target: str
    role: str
    as_of: AwareDatetime
    mapping_status: str
    sources: dict[str, str]
    findings: list[PlanAssetFinding]
    gaps: list[str]


class CaseInvestigationPlan(Contract):
    case_id: UUID
    scope_version: int
    plan_version: int | None
    status: str
    goal: str | None
    model_status: str
    questions: list[PlanQuestion]
    gaps: list[str]
    sources: dict[str, str]
    alerts: list[PlanAlert]
    logs: list[str]
    knowledge: list[str]
    observations: dict[str, dict[str, object]]
    suggestion: ProactiveObject | None
    asset_background: list[PlanAssetBackground] = Field(default_factory=list)


class CasePlanConfirm(Contract):
    operation_key: UUID
    scope_version: int = Field(ge=1)
    plan_version: int = Field(ge=1)
    questions: list[Identity] = Field(default_factory=list)


class CasePlanReport(Contract):
    run_id: UUID
    result_id: UUID
    plan_version: int
    scope_version: int
    delivery: Literal["complete", "partial"]
    model_status: Literal["generated", "unavailable", "invalid", "unknown", "no_evidence"]
    conclusion: str | None
    verdict: Literal["malicious", "benign", "false_positive", "needs_review"] | None
    impact: str | None
    refs: list[str]
    observations: dict[str, dict[str, object]]
    gaps: list[str]
    member_count: int
    covered_count: int
    adoption: str


class CasePlanStart(Contract):
    case_id: UUID
    scope_version: int
    plan_version: int | None
    task_id: UUID | None
    state: str
    questions: list[str]
    report: CasePlanReport | None
