"""Public cross-incident relation projections."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class JointCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    incident_id: UUID
    version: str
    revision: int
    status: Literal["candidate", "weak", "excluded"]
    scope_token: str | None
    support: list[str]
    exclusions: list[str]
    gaps: list[str]
    paths: list[str]


class JointCandidatePage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    incident_id: UUID
    version: str
    available: bool
    items: list[JointCandidate]
    next_cursor: str | None


class JointMember(BaseModel):
    model_config = ConfigDict(extra="forbid")
    incident_id: UUID
    version: str = Field(min_length=1)
    scope_token: str | None


class JointRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation_key: str = Field(min_length=1, max_length=128, pattern=r"\S")
    members: list[JointMember] = Field(min_length=2)


class JointReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: UUID


class JointFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    incident_ids: list[UUID]
    conclusion: Literal["related", "unrelated", "uncertain"]
    explanation: str
    support: list[str]
    counter: list[str]
    gaps: list[str]


class JointView(JointReceipt):
    anchor_id: UUID
    created_at: datetime
    status: Literal["pending", "not_sent", "failed", "unknown", "succeeded"]
    members: list[JointMember]
    facts: list[str]
    exclusions: list[str]
    gaps: list[str]
    paths: list[str]
    stale: bool
    changed_ids: list[UUID]
    reason: str | None
    findings: list[JointFinding]


class JointHistory(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[JointView]
