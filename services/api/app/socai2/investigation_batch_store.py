"""Durable generation intents, observed replies and question-level results."""

from collections import defaultdict
from datetime import datetime
from uuid import UUID, uuid5

from sqlalchemy import select

from .baseline_context import reference
from .baseline_store import F, StoreError, digest, encoded
from .investigation_answer_contracts import QuestionReview
from .investigation_answer_store import make_receipt
from .investigation_batch_contracts import (
    CLAIM_SCHEMA,
    REQUEST_SCHEMA,
    RESPONSE_SCHEMA,
    RESULT_SCHEMA,
    BatchAttempt,
    BatchClaim,
    BatchRecord,
    BatchReview,
)
from .investigation_compression import check_compression
from .investigation_periodic import verify_service_analysis

ACTION = "investigation_batches_claimed"
KINDS = {
    CLAIM_SCHEMA: "source_snapshot",
    REQUEST_SCHEMA: "model_request",
    RESPONSE_SCHEMA: "model_response",
    RESULT_SCHEMA: "source_snapshot",
}


def analysis_id_for(case_id, prepared_id):
    return uuid5(case_id, f"{CLAIM_SCHEMA}:{prepared_id}")


def artifact_id(identity, schema, number=None):
    if schema == CLAIM_SCHEMA:
        return identity
    return uuid5(identity, schema if number is None else f"{schema}:{number}")


async def prior_claim(store, case_id, identity, key, intent):
    prior = await store.receipt(case_id, key, ACTION)
    if prior is not None:
        if prior.get("request_hash") != intent or prior.get("analysis_id") != str(
            identity
        ):
            raise StoreError("operation_key_conflict")
        return (await read_batches(store, case_id, identity)).receipt
    if await store.one(
        select(F.c.id).where(
            *store.where(F, F.c.case_id == case_id, F.c.id == identity)
        )
    ):
        raise StoreError("memory_batch_already_claimed")
    return None


async def save_part(store, claim, schema, payload, now, number=None):
    identity = claim.analysis_id
    parent = identity
    if schema == CLAIM_SCHEMA:
        parent = claim.prepared_artifact_id
    elif schema == RESPONSE_SCHEMA:
        parent = artifact_id(identity, REQUEST_SCHEMA, number)
    body = {"analysis_id": str(identity), **payload}
    if number is not None:
        body["step_number"] = number
    parents = [parent]
    if schema == CLAIM_SCHEMA and claim.continuation is not None:
        parents.append(claim.continuation.previous_analysis_id)
        parents.extend(
            d.reuse.source_response_id for d in claim.continuation.decisions if d.reuse
        )
    part = artifact_id(identity, schema, number)
    await store.save_input_artifact(
        claim.case_id,
        None,
        part,
        body,
        kind=KINDS[schema],
        schema=schema,
        captured_at=now,
        refs=[reference("artifact", p, "execution_receipt") for p in parents],
        actor_id=claim.actor_id,
    )
    return part


def reused_reviews(claim):
    """A saved carry-over is not an attempt. Only local findings may be carried."""
    prior = claim.continuation
    if prior is None:
        return {}
    steps = [s for s in claim.plan.steps if s.phase == "packet"]
    _require(
        prior.previous_sequence < claim.sequence
        and prior.previous_analysis_id != claim.analysis_id
        and prior.previous_analysis_id
        == analysis_id_for(claim.case_id, prior.previous_prepared_artifact_id)
        and [d.step_number for d in prior.decisions] == [s.number for s in steps]
    )
    seen = set()
    reviews = {}
    for step, decision in zip(steps, prior.decisions, strict=True):
        reuse = decision.reuse
        _require((decision.reason == "verified") == (reuse is not None))
        if reuse is None:
            continue
        review = reuse.review
        _require(
            reuse.source_analysis_id != claim.analysis_id
            and reuse.source_response_id
            == artifact_id(
                reuse.source_analysis_id, RESPONSE_SCHEMA, reuse.source_step_number
            )
            and reuse.source_response_id not in seen
            and len(reuse.refs) == len(step.field_refs)
            and set(reuse.refs.values()) == set(step.field_refs)
            and len(review.checks) == len(step.field_refs)
            and {check.ref for check in review.checks} == set(step.field_refs)
            and review.finding
            and not review.issues
            and review.answer is None
            and not review.relations
            and not review.reply_checks
        )
        seen.add(reuse.source_response_id)
        reviews[step.number] = review
    return reviews


def summarize(claim, attempts, freshness, issues, completed_at):
    """Count each original question once, even after several packet reviews."""
    groups = defaultdict(list)
    for step in claim.plan.steps:
        groups[step.question].append(step)
    by_number = {a.step_number: a for a in attempts}
    carried = reused_reviews(claim)
    _require(not carried.keys() & by_number.keys())
    questions = []
    execution = "not_sent"
    if attempts:
        execution = attempts[-1].response["execution"]
    for name, steps in groups.items():
        problems, answer, feedback, direct = [], None, [], []
        for step in steps:
            if step.number in carried:
                continue
            attempt = by_number.get(step.number)
            if not attempt:
                problems.append(f"step_not_completed:{step.number}")
            elif not attempt.review:
                problems.append(attempt.response["error"] or "model_result_unavailable")
            elif attempt.review.issues:
                problems.extend(attempt.review.issues)
            elif step.phase != "packet":
                answer = attempt.review.answer
                feedback = attempt.review.feedback_checks
                direct = attempt.review.reply_checks
        final = steps[-1]
        if freshness != "current":
            problems.append("memory_context_changed")
        if not problems and (answer is None or answer.question != name):
            problems.append("final_answer_missing")
        questions.append(
            QuestionReview(
                question=name,
                question_id=final.question_id,
                version=final.version,
                status="rejected" if problems else "candidate",
                issues=list(dict.fromkeys(problems)),
                answer=None if problems else answer,
                feedback_checks=feedback,
                reply_checks=direct,
            )
        )
    return BatchRecord(
        claim=claim,
        attempts=attempts,
        completed_at=completed_at,
        issues=issues,
        receipt=make_receipt(
            claim.analysis_id, execution, freshness, questions, issues
        ),
        questions=questions,
    )


def summary_payload(record):
    return record.model_dump(mode="json", exclude={"claim", "attempts"})


def _require(condition):
    if not condition:
        raise StoreError("memory_batch_invalid")


def _timestamp(value):
    return datetime.fromisoformat(value) if isinstance(value, str) else value


def _part(row, tenant_id, claim, schema, number=None):
    body = row["content_json"]
    _require(
        UUID(str(row["id"])) == artifact_id(claim.analysis_id, schema, number)
        and UUID(str(row["tenant_id"])) == tenant_id
        and UUID(str(row["case_id"])) == claim.case_id
        and (UUID(str(row["created_by"])) if row["created_by"] is not None else None)
        == claim.actor_id
        and row["kind"] == KINDS[schema]
        and row["schema_version"] == schema
        and all(
            row.get(k) is None
            for k in ("run_id", "step_id", "blob_ref", "incident_id", "alert_id")
        )
        and row["material_state"] == "complete"
        and row["size_bytes"] == len(encoded(body))
        and row["sha256"] == digest(body)
        and body["analysis_id"] == str(claim.analysis_id)
        and body.get("step_number") == number
    )
    return body


def _decode(tenant_id, case_id, claim_row, artifacts):
    claim = BatchClaim.model_validate(claim_row["content_json"])
    identity = claim.analysis_id
    _part(claim_row, tenant_id, claim, CLAIM_SCHEMA)
    _require(
        claim.case_id == case_id
        and claim.started_at == _timestamp(claim_row["captured_at"])
        and identity == analysis_id_for(case_id, claim.prepared_artifact_id)
        and claim.deadline_at > claim.started_at
    )
    parts = {}
    for row in artifacts:
        schema, body = row.get("schema_version"), row.get("content_json")
        if (
            schema not in KINDS
            or schema == CLAIM_SCHEMA
            or not isinstance(body, dict)
            or body.get("analysis_id") != str(identity)
        ):
            continue
        key = (schema, body.get("step_number"))
        _require(key not in parts)
        parts[key] = row
    attempts = []
    carried = reused_reviews(claim)
    for n, step in enumerate(claim.plan.steps, 1):
        _require(step.number == n)
        row = parts.pop((REQUEST_SCHEMA, n), None)
        if row is None:
            continue
        _require(
            n not in carried and (not attempts or attempts[-1].response is not None)
        )
        request = _part(row, tenant_id, claim, REQUEST_SCHEMA, n)["request"]
        _require(
            request["measurement"]["body_sha256"] == digest(request["wire"])
            and request["policy_id"] == claim.policy_id
            and _timestamp(request["deadline_at"]) == claim.deadline_at
        )
        check_compression(request, step)
        reply = parts.pop((RESPONSE_SCHEMA, n), None)
        response, review = None, None
        if reply is not None:
            data = _part(reply, tenant_id, claim, RESPONSE_SCHEMA, n)
            response = data["response"]
            if data["review"] is not None:
                review = BatchReview.model_validate(data["review"])
            _require(
                (response["execution"] == "returned" and response["error"] is None)
                == (review is not None)
            )
        attempts.append(
            BatchAttempt(
                step_number=n,
                request_id=row["id"],
                response_id=reply["id"] if reply is not None else None,
                request=request,
                response=response,
                review=review,
            )
        )
    result = parts.pop((RESULT_SCHEMA, None), None)
    _require(not parts)
    if result is None:
        issues = ["result_not_recorded"]
        return BatchRecord(
            claim=claim,
            attempts=attempts,
            questions=[],
            issues=issues,
            completed_at=None,
            receipt=make_receipt(identity, "unknown", "unknown", [], issues),
        )
    data = _part(result, tenant_id, claim, RESULT_SCHEMA)
    _require(all(a.response is not None for a in attempts))
    record = summarize(
        claim,
        attempts,
        data["receipt"]["freshness"],
        data["issues"],
        _timestamp(result["captured_at"]),
    )
    _require(data == {"analysis_id": str(identity), **summary_payload(record)})
    return record


def decode_batches(tenant_id: UUID, case_id: UUID, claim_row, artifacts) -> BatchRecord:
    """Verify the same frozen rows in the service and the offline audit view."""
    try:
        return _decode(tenant_id, case_id, claim_row, artifacts)
    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        IndexError,
        RecursionError,
    ):
        raise StoreError("memory_batch_invalid") from None


async def read_batches(store, case_id, analysis_id):
    rows = (
        (
            await store.db.execute(
                select(F).where(
                    *store.where(
                        F,
                        F.c.case_id == case_id,
                        F.c.run_id.is_(None),
                        F.c.schema_version.in_(list(KINDS)),
                        F.c.content_json["analysis_id"].as_string() == str(analysis_id),
                    )
                )
            )
        )
        .mappings()
        .all()
    )
    claim = next((r for r in rows if r["id"] == analysis_id), None)
    if claim is None:
        raise StoreError("memory_batch_not_found", 404)
    record = decode_batches(store.tenant_id, case_id, claim, rows)
    owner = record.claim
    if owner.service_origin is not None:
        _require(owner.continuation is None)
        await verify_service_analysis(
            store,
            owner,
            analysis_id,
            str(owner.operation_key),
            owner.scope_revision,
            "batched",
            ACTION,
        )
    return record
