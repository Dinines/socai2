"""Durable scanner provenance, separate from the user who reviews a candidate."""

from typing import Literal
from uuid import UUID, uuid5

from pydantic import model_serializer, model_validator
from sqlalchemy import select

from .baseline_contracts import Contract
from .baseline_store import StoreError, digest

REGISTERED = "case_periodic_registered"


class ScanRegistration(Contract):
    schema_version: Literal["socai2.case-periodic.v1"]
    tenant_id: UUID
    case_id: UUID
    task_id: UUID
    operation_key: UUID
    request_hash: str
    source: Literal["periodic"]
    intent: Literal["check"]
    actor: dict[str, str | None]


class ServiceOrigin(Contract):
    registration: ScanRegistration
    attempt_id: UUID
    run_id: UUID


class MemoryOwner(Contract):
    actor_id: UUID | None
    service_origin: ServiceOrigin | None = None

    @model_validator(mode="after")
    def one_owner(self):
        if (self.actor_id is None) == (self.service_origin is None):
            raise ValueError("Expected one memory owner")
        return self

    @model_serializer(mode="wrap")
    def serialize_owner(self, handler):
        # Preserve the original user payload, including hashes of nested claims.
        body = handler(self)
        if self.service_origin is None:
            body.pop("service_origin", None)
        return body


def scan_key(task_id):
    return uuid5(task_id, "socai2.case-periodic.v1")


def registration(tenant_id, case_id, task_id, row):
    from .analysis_task_store import request_fingerprint
    from .case_update_scanner import AutomaticCaseActor

    expected = request_fingerprint(
        "case_investigation", "case", case_id, "check", "periodic", None, {}
    )
    if (
        row["source"] != "periodic"
        or row["intent"] != "check"
        or row["submitted_by"] is not None
        or row["request_payload"] != {}
        or row["request_hash"] != expected
    ):
        raise StoreError("analysis_attempt_subject_mismatch")
    return ScanRegistration(
        schema_version="socai2.case-periodic.v1",
        tenant_id=tenant_id,
        case_id=case_id,
        task_id=task_id,
        operation_key=row["operation_key"],
        request_hash=expected,
        source=row["source"],
        intent=row["intent"],
        actor=AutomaticCaseActor().snapshot(),
    )


async def read_registration(store, case_id, task_id, *, row=None):
    from .analysis_task_store import T

    saved = await store.receipt(case_id, scan_key(task_id), REGISTERED)
    if saved is None:
        return None
    if row is None:
        row = await store.one(
            select(T).where(
                *store.where(
                    T,
                    T.c.id == task_id,
                    T.c.subject_id == case_id,
                    T.c.subject_type == "case",
                    T.c.kind == "case_investigation",
                )
            )
        )
    if row is None:
        raise StoreError("analysis_attempt_subject_mismatch")
    proof = registration(store.tenant_id, case_id, task_id, row)
    if saved != proof.model_dump(mode="json"):
        raise StoreError("analysis_attempt_subject_mismatch")
    return proof


def request_intent(case_id, actor_id, command, origin, **extra):
    data = {
        "case_id": str(case_id),
        "actor_id": str(actor_id) if actor_id is not None else None,
        "request": command.model_dump(mode="json"),
        **extra,
    }
    if origin is not None:
        data["service_origin"] = origin.model_dump(mode="json")
    return digest(data)


async def verify_service_analysis(
    store, owner, analysis_id, key, scope_revision, mode, action
):
    """Check durable ownership even for a candidate read directly by analysis ID."""
    from .investigation_answer_contracts import MemoryAnalysisRequest
    from .investigation_context import read_context
    from .investigation_memory_run import analysis_key

    context = await read_context(store, owner.case_id, owner.prepared_artifact_id)
    operation = analysis_key(context.artifact_id)
    command = MemoryAnalysisRequest(
        operation_key=operation, prepared_artifact_id=context.artifact_id
    )
    receipt = await store.receipt(owner.case_id, operation, action)
    if (
        owner.service_origin != context.service_origin
        or owner.run_id != context.run_id
        or owner.sequence != context.sequence
        or scope_revision != context.scope_revision
        or mode != context.mode
        or context.coverage != "complete"
        or str(operation) != key
        or receipt
        != {
            "request_hash": request_intent(
                owner.case_id, None, command, owner.service_origin
            ),
            "analysis_id": str(analysis_id),
        }
    ):
        raise StoreError("memory_run_mismatch")
