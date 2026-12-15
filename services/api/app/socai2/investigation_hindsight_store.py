"""Append-only request and result for each question refresh. No SDK access on read."""

from datetime import datetime
from uuid import UUID, uuid5

from sqlalchemy import select

from .baseline_context import reference
from .baseline_store import F, StoreError, digest, encoded
from .investigation_hindsight_contracts import (
    CLAIM_SCHEMA,
    RESULT_SCHEMA,
    MemoryRefreshReceipt,
    MemoryRefreshRecord,
    RefreshClaim,
    RefreshResult,
)

ACTION = "investigation_refresh_claimed"


def refresh_id_for(case_id, prepared_id, question_id):
    return uuid5(case_id, f"{CLAIM_SCHEMA}:{prepared_id}:{question_id}")


def bank_for(tenant_id, case_id, question_id):
    key = uuid5(tenant_id, f"{CLAIM_SCHEMA}:{case_id}:{question_id}").hex
    return f"socai2-{key}", f"mm-{key}"


def _scope(store, case_id, schema):
    return store.where(
        F,
        F.c.case_id == case_id,
        F.c.run_id.is_(None),
        F.c.step_id.is_(None),
        F.c.kind == ("model_request" if schema == CLAIM_SCHEMA else "model_response"),
        F.c.schema_version == schema,
    )


def _part(row, tenant_id, case_id, identity, schema, contract):
    try:
        body = row["content_json"]
        if (
            str(row["id"]) != str(identity)
            or str(row["case_id"]) != str(case_id)
            or str(row["tenant_id"]) != str(tenant_id)
            or row["schema_version"] != schema
            or row["kind"]
            != ("model_request" if schema == CLAIM_SCHEMA else "model_response")
            or any(
                row.get(k) is not None
                for k in ("run_id", "step_id", "alert_id", "incident_id", "blob_ref")
            )
            or row["material_state"] != "complete"
            or row["size_bytes"] != len(encoded(body))
            or row["sha256"] != digest(body)
        ):
            raise StoreError("memory_refresh_invalid")
        created = row["captured_at"]
        if isinstance(created, str):
            created = datetime.fromisoformat(created)
        return contract.model_validate(body), UUID(str(row["created_by"])), created
    except (ValueError, TypeError, KeyError, OverflowError):
        raise StoreError("memory_refresh_invalid") from None


async def read_refresh(store, case_id, refresh_id):
    async def row(schema, identity):
        return await store.one(
            select(F).where(*_scope(store, case_id, schema), F.c.id == identity)
        )

    claim_row = await row(CLAIM_SCHEMA, refresh_id)
    if claim_row is None:
        raise StoreError("memory_refresh_not_found", 404)
    result_row = await row(RESULT_SCHEMA, uuid5(refresh_id, RESULT_SCHEMA))
    return decode_refresh(store.tenant_id, case_id, refresh_id, claim_row, result_row)


def decode_refresh(tenant_id, case_id, refresh_id, claim_row, result_row):
    """Use the same integrity and identity checks for live rows and frozen exports."""
    claim, actor, created = _part(
        claim_row, tenant_id, case_id, refresh_id, CLAIM_SCHEMA, RefreshClaim
    )
    if (
        claim.case_id != case_id
        or claim.refresh_id != refresh_id
        or claim.actor_id != actor
        or claim.claimed_at != created
        or claim.projection.question_id != claim.question_id
        or claim.projection.version != claim.version
        or refresh_id_for(case_id, claim.prepared_artifact_id, claim.question_id)
        != refresh_id
        or bank_for(tenant_id, case_id, claim.question_id)
        != (claim.bank_id, claim.model_id)
        or (claim.ordinal == 1) != (claim.parent_refresh_id is None)
    ):
        raise StoreError("memory_refresh_invalid")
    if result_row is None:
        return MemoryRefreshRecord(
            **claim.model_dump(),
            receipt=MemoryRefreshReceipt(
                refresh_id=refresh_id,
                execution="unknown",
                freshness="unknown",
                status="unavailable",
                coverage="unknown",
            ),
            reply=None,
            review=None,
            completed_at=None,
            issues=["result_not_recorded"],
        )
    result, author, saved = _part(
        result_row,
        tenant_id,
        case_id,
        uuid5(refresh_id, RESULT_SCHEMA),
        RESULT_SCHEMA,
        RefreshResult,
    )
    if (
        author != actor
        or result.completed_at != saved
        or result.receipt.refresh_id != refresh_id
        or result.receipt.execution != result.reply.execution
        or (
            result.review is not None
            and (
                result.review.question_id != claim.question_id
                or result.review.version != claim.version
            )
        )
    ):
        raise StoreError("memory_refresh_invalid")
    return MemoryRefreshRecord(**claim.model_dump(), **result.model_dump())


async def latest_refresh(store, case_id, question_id):
    # The caller holds the case row lock. JSONB numeric order survives equal clocks.
    row = await store.one(
        select(F.c.id)
        .where(
            *_scope(store, case_id, CLAIM_SCHEMA),
            F.c.content_json["question_id"].as_string() == str(question_id),
        )
        .order_by(F.c.content_json["ordinal"].desc())
        .limit(1)
    )
    return await read_refresh(store, case_id, row["id"]) if row else None


async def prior_refresh(store, case_id, command, refresh_id, intent):
    prior = await store.receipt(case_id, command.operation_key, ACTION)
    if prior is not None:
        if prior.get("request_hash") != intent or prior.get("refresh_id") != str(
            refresh_id
        ):
            raise StoreError("operation_key_conflict")
        return (await read_refresh(store, case_id, refresh_id)).receipt
    if await store.one(
        select(F.c.id).where(
            *store.where(F, F.c.case_id == case_id, F.c.id == refresh_id)
        )
    ):
        raise StoreError("memory_refresh_already_claimed")
    return None


async def save_claim(store, claim, actor, intent):
    await store.save_input_artifact(
        claim.case_id,
        None,
        claim.refresh_id,
        claim.model_dump(mode="json"),
        kind="model_request",
        schema=CLAIM_SCHEMA,
        captured_at=claim.claimed_at,
        refs=[reference("artifact", claim.prepared_artifact_id, "execution_receipt")],
        actor_id=claim.actor_id,
    )
    await store.event(
        claim.case_id,
        claim.operation_key,
        actor.snapshot(),
        ACTION,
        {"request_hash": intent, "refresh_id": str(claim.refresh_id)},
        [],
    )


async def save_result(store, claim, result):
    await store.save_input_artifact(
        claim.case_id,
        None,
        uuid5(claim.refresh_id, RESULT_SCHEMA),
        result.model_dump(mode="json"),
        kind="model_response",
        schema=RESULT_SCHEMA,
        captured_at=result.completed_at,
        refs=[reference("artifact", claim.refresh_id, "execution_receipt")],
        actor_id=claim.actor_id,
    )
