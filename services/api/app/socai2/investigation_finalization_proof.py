"""Read-only exception for a signed first check followed by an interrupted C6."""

from sqlalchemy import select

from app.models.socai2 import RunSteps

from . import investigation_answer_store as single
from . import investigation_batch_store as batch
from .baseline_delivery_contract import SCHEMA
from .baseline_failure import locally_ended
from .baseline_store import RES, F, StoreError, digest, encoded
from .investigation_task_memory import _frozen_policy, task_row
from .stage_delivery import VERSION as DELIVERY_SCHEMA


def _require(condition):
    if not condition:
        raise StoreError("memory_candidate_unavailable")


def _chronology(steps):
    """Routing precedes the question service. No other unfinished work may remain."""
    route = [s for s in steps if s["stage_code"] == "C4.routing"]
    closing = [s for s in steps if s["stage_code"] == "C6" and s["kind"] == "stage"]
    unknown = [s for s in steps if s["state"] not in {"completed", "skipped"}]
    _require(len(route) == len(closing) == len(unknown) == 1)
    route, closing, model = route[0], closing[0], unknown[0]
    _require(
        {"C1.executor", "C2", "C3"}
        <= {
            s["stage_code"]
            for s in steps
            if s["kind"] == "stage" and s["state"] == "completed"
        }
    )
    _require(
        route["kind"] == "stage"
        and route["state"] == closing["state"] == "completed"
        and route["ended_at"] is not None
        and closing["started_at"] is not None
        and closing["ended_at"] is not None
        and model["kind"] == "model"
        and model["stage_code"] == "C6"
        and model["state"] == "unknown"
        and model["parent_step_id"] == closing["id"]
        and model["started_at"] is not None
        and closing["started_at"] <= model["started_at"] <= closing["ended_at"]
        and route["seq"] < closing["seq"] < model["seq"] == steps[-1]["seq"]
        and all(s["stage_code"] == "C6" for s in steps if s["seq"] > route["seq"])
        and all(s["seq"] > route["seq"] for s in steps if s["stage_code"] == "C6")
    )
    return route, closing, model


async def _signed_before_close(store, saved, route, closing):
    """Verify ordering of the same artifacts independently replayed by load_candidate."""
    source = saved.candidate_source
    analysis = source.analysis_id
    if source.kind == "single":
        pairs = [(analysis, single.artifact_id(analysis, single.RESPONSE_SCHEMA))]
        result = single.artifact_id(analysis, single.REVIEW_SCHEMA)
    else:
        pairs = [
            (
                batch.artifact_id(analysis, batch.REQUEST_SCHEMA, call.step_number),
                batch.artifact_id(analysis, batch.RESPONSE_SCHEMA, call.step_number),
            )
            for call in saved.calls
        ]
        result = batch.artifact_id(analysis, batch.RESULT_SCHEMA)
    parts = {
        saved.context.artifact_id,
        analysis,
        result,
        *(part for pair in pairs for part in pair),
    }
    rows = await store.db.execute(
        select(F.c.id, F.c.captured_at).where(
            *store.where(
                F,
                F.c.case_id == saved.decision.case_id,
                F.c.id.in_(parts),
                F.c.run_id.is_(None),
                F.c.step_id.is_(None),
                F.c.material_state == "complete",
            )
        )
    )
    dates = dict(rows.all())
    _require(len(dates) == len(parts))
    # A response and its review may share a transaction timestamp. Parallel
    # batches need only fall within their own claim and the final review.
    start, review = dates[analysis], dates[result]
    _require(
        route["ended_at"]
        <= dates[saved.context.artifact_id]
        <= start
        <= review
        < closing["started_at"]
        and all(start <= dates[req] <= dates[res] <= review for req, res in pairs)
    )


async def _closed_without_result(store, case_id, run_id, stage, model):
    # locally_ended verified the unique model receipt against both originals.
    # The final stage must refer to that very receipt.
    local = await store.one(
        select(F.c.id).where(
            *store.where(
                F,
                F.c.case_id == case_id,
                F.c.run_id == run_id,
                F.c.step_id == model["id"],
                F.c.kind == "source_snapshot",
                F.c.schema_version == DELIVERY_SCHEMA,
                F.c.material_state == "complete",
            )
        )
    )
    receipt = await store.one(
        select(F.c.content_json, F.c.sha256, F.c.size_bytes).where(
            *store.where(
                F,
                F.c.id == stage["output_artifact_id"],
                F.c.case_id == case_id,
                F.c.run_id == run_id,
                F.c.step_id == stage["id"],
                F.c.kind == "source_snapshot",
                F.c.schema_version == SCHEMA,
                F.c.material_state == "complete",
            )
        )
    )
    body = receipt["content_json"] if receipt else None
    _require(
        isinstance(body, dict)
        and digest(body) == receipt["sha256"]
        and len(encoded(body)) == receipt["size_bytes"]
        and body.get("type") == "delivery_receipt"
        and body.get("run_id") == str(run_id)
        and body.get("state") == "completed"
        and body.get("run_state") == "unknown"
        and body.get("local_execution_state") == "ended"
        and body.get("closing_state") == "saved"
        and local is not None
        and isinstance(body.get("stage_delivery"), dict)
        and body["stage_delivery"].get("artifact_id") == str(local["id"])
        and body.get("adoption_eligible") is False
        and body.get("comparison_eligible") is False
        and isinstance(body.get("outcome"), dict)
        and body["outcome"].get("run_id") == str(run_id)
        and body["outcome"].get("result_id", False) is None
    )
    result = await store.one(
        select(RES.c.id)
        .where(
            *store.where(RES, RES.c.case_id == case_id, RES.c.source_run_id == run_id)
        )
        .limit(1)
    )
    _require(result is None)


async def interrupted_candidate(store, case_id, task_id, run_id, saved):
    """Only the first-check read/confirm path may use this proof; never resume work."""
    row = await task_row(store, case_id, task_id, run_id)
    _require(
        (row["task_state"], row["local_state"], row["outcome"], row["run_state"])
        == ("failed", "ended", "unknown", "unknown")
        and saved.state == "returned"
        and saved.decision
        and saved.decision.final_reservation
        and saved.context
        and saved.context.coverage == "complete"
        and saved.analysis
        and saved.analysis.delivery == "complete"
        and saved.analysis.freshness == "current"
        and saved.candidate_source
        and saved.calls
        and all(call.execution == "returned" for call in saved.calls)
        and not saved.issues
    )
    await _frozen_policy(store, case_id, run_id, row)
    table = RunSteps.__table__
    steps = await store.db.execute(
        select(table)
        .where(*store.where(table, table.c.run_id == run_id))
        .order_by(table.c.seq)
    )
    route, closing, model = _chronology(steps.mappings().all())
    await _signed_before_close(store, saved, route, closing)
    _require(await locally_ended(store, run_id, model))
    await _closed_without_result(store, case_id, run_id, closing, model)
    return row
