"""Append-only artifacts for one analysis. The original baseline Run stays frozen."""

from uuid import uuid5

from pydantic import ValidationError
from sqlalchemy import select

from .baseline_context import reference
from .baseline_store import F, StoreError, digest, encoded
from .investigation_answer_contracts import (
    REQUEST_SCHEMA,
    RESPONSE_SCHEMA,
    REVIEW_SCHEMA,
    MemoryAnalysisReceipt,
    MemoryAnalysisRecord,
    QuestionReview,
)
from .investigation_periodic import verify_service_analysis

ACTION = "investigation_analysis_claimed"
KINDS = {
    REQUEST_SCHEMA: "model_request",
    RESPONSE_SCHEMA: "model_response",
    REVIEW_SCHEMA: "source_snapshot",
}


def analysis_id_for(case_id, prepared_id):
    # A second operation key cannot send the same generation after e.g. a timeout.
    return uuid5(case_id, f"{REQUEST_SCHEMA}:{prepared_id}")


def followup_id_for(case_id, parent_id):
    return uuid5(case_id, f"{REQUEST_SCHEMA}:followup:{parent_id}")


def artifact_id(analysis_id, schema):
    return analysis_id if schema == REQUEST_SCHEMA else uuid5(analysis_id, schema)


async def save_part(store, case_id, actor_id, analysis_id, schema, data, parent, now):
    await store.save_input_artifact(
        case_id,
        None,
        artifact_id(analysis_id, schema),
        {"analysis_id": str(analysis_id), **data},
        kind=KINDS[schema],
        schema=schema,
        captured_at=now,
        refs=[reference("artifact", parent, "execution_receipt")],
        actor_id=actor_id,
    )


async def _part(store, case_id, analysis_id, schema):
    identity = artifact_id(analysis_id, schema)
    row = await store.one(
        select(F).where(
            *store.where(
                F,
                F.c.case_id == case_id,
                F.c.id == identity,
                F.c.run_id.is_(None),
                F.c.step_id.is_(None),
                F.c.kind == KINDS[schema],
                F.c.schema_version == schema,
            )
        )
    )
    if row is None:
        return None
    body = row["content_json"]
    if (
        row["material_state"] != "complete"
        or row["blob_ref"] is not None
        or not isinstance(body, dict)
        or body.get("analysis_id") != str(analysis_id)
        or row["size_bytes"] != len(encoded(body))
        or row["sha256"] != digest(body)
    ):
        raise StoreError("memory_analysis_invalid")
    return row


def make_receipt(analysis_id, execution, freshness, questions, issues):
    count = sum(q.status == "candidate" for q in questions)
    delivery = "none"
    if count:
        delivery = "complete" if count == len(questions) and not issues else "partial"
    return MemoryAnalysisReceipt(
        analysis_id=analysis_id,
        execution=execution,
        freshness=freshness,
        delivery=delivery,
        candidate_count=count,
        rejected_count=len(questions) - count,
    )


async def read_analysis(store, case_id, analysis_id, *, expected_scope_revision=None):
    claim = await _part(store, case_id, analysis_id, REQUEST_SCHEMA)
    if claim is None:
        raise StoreError("memory_analysis_not_found", 404)
    returned = await _part(store, case_id, analysis_id, RESPONSE_SCHEMA)
    result = await _part(store, case_id, analysis_id, REVIEW_SCHEMA)
    actor_id = claim["created_by"]
    if (result is not None and returned is None) or any(
        r["created_by"] != actor_id for r in (returned, result) if r is not None
    ):
        raise StoreError("memory_analysis_invalid")
    data = claim["content_json"]
    if expected_scope_revision is not None and (
        type(data.get("scope_revision")) is not int
        or data["scope_revision"] != expected_scope_revision
    ):
        raise StoreError("memory_run_mismatch")
    try:
        response = (
            returned["content_json"]["response"] if returned is not None else None
        )
        if result is None:
            # A committed intent is not proof that the backend did or did not run.
            issues = [
                "result_not_recorded" if response is None else "review_not_recorded"
            ]
            questions, freshness = [], "unknown"
        else:
            review = result["content_json"]
            issues, freshness = review["issues"], review["freshness"]
            questions = [QuestionReview.model_validate(q) for q in review["questions"]]
        receipt = make_receipt(
            analysis_id,
            response["execution"] if response else "unknown",
            freshness,
            questions,
            issues,
        )
        record = MemoryAnalysisRecord(
            receipt=receipt,
            case_id=case_id,
            prepared_artifact_id=data["prepared_artifact_id"],
            run_id=data["run_id"],
            sequence=data["sequence"],
            actor_id=actor_id,
            service_origin=data.get("service_origin"),
            claimed_at=claim["captured_at"],
            completed_at=result["captured_at"] if result is not None else None,
            request=data["request"],
            mapping=data["mapping"],
            response=response,
            questions=questions,
            issues=issues,
            parent_analysis_id=data.get("parent_analysis_id"),
            changes=review.get("changes", []) if result is not None else [],
        )
        original_id = analysis_id_for(case_id, record.prepared_artifact_id)
        if record.parent_analysis_id is not None:
            if record.parent_analysis_id != original_id:
                raise StoreError("memory_analysis_invalid")
            expected = followup_id_for(case_id, original_id)
        else:
            expected = original_id
        if (
            expected != analysis_id
            or digest(record.request["wire"])
            != record.request["measurement"]["body_sha256"]
        ):
            raise StoreError("memory_analysis_invalid")
    except (KeyError, TypeError, ValidationError):
        raise StoreError("memory_analysis_invalid") from None
    if record.service_origin is not None:
        if record.parent_analysis_id is not None:
            raise StoreError("memory_analysis_invalid")
        await verify_service_analysis(
            store,
            record,
            analysis_id,
            data.get("operation_key"),
            data.get("scope_revision"),
            "single",
            ACTION,
        )
    return record


async def prior_claim(store, case_id, analysis_id, operation_key, intent):
    prior = await store.receipt(case_id, operation_key, ACTION)
    if prior is not None:
        if prior.get("request_hash") != intent or prior.get("analysis_id") != str(
            analysis_id
        ):
            raise StoreError("operation_key_conflict")
        return (await read_analysis(store, case_id, analysis_id)).receipt
    if await store.one(
        select(F.c.id).where(
            *store.where(F, F.c.case_id == case_id, F.c.id == analysis_id)
        )
    ):
        raise StoreError("memory_analysis_already_claimed")
    return None
