"""Internal contracts for one explicit, source-bound Hindsight refresh."""

from typing import Annotated, Literal, Protocol
from uuid import UUID

from pydantic import AwareDatetime, Field, JsonValue

from .baseline_contracts import Contract
from .baseline_store import digest
from .investigation_answer_contracts import Execution, Freshness, QuestionReview, Text
from .investigation_memory_contracts import Version

CLAIM_SCHEMA = "socai2.investigation-refresh-request.v1"
RESULT_SCHEMA = "socai2.investigation-refresh-result.v1"
Count = Annotated[int, Field(strict=True, ge=0)]


class MemoryRefreshRequest(Contract):
    operation_key: UUID
    prepared_artifact_id: UUID
    question_id: UUID


class RefreshLimits(Contract):
    # Required on every snapshot. A number preserves the original plugin cap
    # for older refreshes. Null means only time and token bounds apply.
    max_model_calls: Version | None
    max_total_tokens: Version
    max_output_tokens: Version
    context_tokens: Version
    deadline_seconds: Version
    single_model_timeout_seconds: Version

    def exceeds_call_limit(self, calls: int) -> bool:
        return self.max_model_calls is not None and calls > self.max_model_calls


Stage = Literal[
    "embed", "search", "recall", "select", "document", "synthesis", "extract"
]


class RefreshStage(Contract):
    stage: Stage
    purpose: Text
    question: Text
    inputs: list[Text] = Field(min_length=1)
    outputs: list[Text] = Field(min_length=1)


def refresh_contract_hash(query, response_schema):
    """Pin what the previous dispatch actually configured on the provider."""
    return digest({"query": query, "response_schema": response_schema})


class RefreshUsage(Contract):
    stages: list[Stage] | None = None
    model_calls: Count | None = None
    embedding_calls: Count | None = None
    input_tokens: Count | None = None
    output_tokens: Count | None = None


class RefreshProjection(Contract):
    question_id: UUID
    version: Version
    query: Text
    documents: dict[Text, Text] = Field(min_length=1)
    mapping: dict[Text, dict[str, JsonValue]] = Field(min_length=1)
    subject: dict[Text, JsonValue] | None = None
    call_plan: list[RefreshStage] | None = Field(default=None, min_length=1)
    response_schema: dict[str, JsonValue] | None = None


class RefreshPlan(Contract):
    """Only this subset crosses the SDK boundary. No prior answers or evidence labels."""

    bank_id: Text
    model_id: Text
    query: Text
    documents: dict[Text, Text] = Field(min_length=1)
    previous_units: dict[Text, list[Text]]
    previous_contract_hash: str | None = None
    call_plan: list[RefreshStage] | None = Field(default=None, min_length=1)
    limits: RefreshLimits
    response_schema: dict[str, JsonValue] | None = None


class RefreshReply(Contract):
    execution: Execution
    error: str | None = Field(
        default=None, pattern=r"^[a-z][a-z0-9_]*$", max_length=100
    )
    content: Text | None = None
    structured_output: JsonValue | None = None
    units: dict[Text, list[Text]] = Field(default_factory=dict)
    retired: list[Text] = Field(default_factory=list)
    facts: list[Text] = Field(default_factory=list)
    usage: RefreshUsage = Field(default_factory=RefreshUsage)


class RefreshGateway(Protocol):
    async def refresh(self, plan: RefreshPlan) -> RefreshReply: ...


class MemoryRefreshReceipt(Contract):
    refresh_id: UUID
    execution: Execution
    freshness: Freshness
    coverage: Literal["complete", "partial", "unknown"]
    status: Literal["candidate", "needs_review", "history", "unavailable"]


class HistoricalComparison(Contract):
    """Earlier formal directions retained solely for local comparison."""

    answer_sequence: Version
    directions: dict[Text, Literal["support", "counter"]] = Field(min_length=1)


class RefreshClaim(MemoryRefreshRequest):
    refresh_id: UUID
    case_id: UUID
    run_id: UUID
    sequence: Version
    scope_revision: Version
    material_digest: str
    version: Version
    ordinal: Version
    actor_id: UUID
    claimed_at: AwareDatetime
    parent_refresh_id: UUID | None
    policy_id: str
    limits: RefreshLimits
    bank_id: Text
    model_id: Text
    previous_units: dict[Text, list[Text]]
    previous_contract_hash: str | None = None
    projection: RefreshProjection
    historical_comparison: HistoricalComparison | None = None

    @property
    def plan(self) -> RefreshPlan:
        return RefreshPlan(
            bank_id=self.bank_id,
            model_id=self.model_id,
            query=self.projection.query,
            documents=self.projection.documents,
            previous_units=self.previous_units,
            previous_contract_hash=self.previous_contract_hash,
            call_plan=self.projection.call_plan,
            limits=self.limits,
            response_schema=self.projection.response_schema,
        )


class RefreshResult(Contract):
    receipt: MemoryRefreshReceipt
    reply: RefreshReply
    review: QuestionReview | None
    issues: list[str]
    completed_at: AwareDatetime


class MemoryRefreshRecord(RefreshClaim):
    receipt: MemoryRefreshReceipt
    reply: RefreshReply | None
    review: QuestionReview | None
    issues: list[str]
    completed_at: AwareDatetime | None


def sync_errors(plan: RefreshPlan, reply: RefreshReply) -> list[str]:
    # A rejected answer can still have a complete, reusable SDK write receipt.
    current = plan.documents.keys()
    previous = plan.previous_units
    if reply.units.keys() != current or any(not ids for ids in reply.units.values()):
        return ["refresh_document_mismatch"]
    if sorted(reply.retired) != sorted(previous.keys() - current):
        return ["refresh_retirement_mismatch"]
    seen = set()
    retired = {u for doc in reply.retired for u in previous[doc]}
    for doc, units in reply.units.items():
        if doc in previous and sorted(previous[doc]) != sorted(units):
            return ["refresh_document_rebound"]
        if (
            len(units) != len(set(units))
            or seen.intersection(units)
            or retired.intersection(units)
        ):
            return ["refresh_unit_conflict"]
        seen.update(units)
    return []
