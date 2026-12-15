"""Frozen-source checks reuse the answer and refresh fixtures. No backend calls."""

import json
from unittest.mock import AsyncMock
from uuid import uuid4, uuid5

import pytest
from app.socai2 import investigation_dispute_sources as sources
from app.socai2.baseline_store import StoreError
from app.socai2.investigation_answer_contracts import REVIEW_SCHEMA
from app.socai2.investigation_answer_store import followup_id_for, make_receipt
from app.socai2.investigation_followup import prepare_followup, review_followup
from app.socai2.investigation_hindsight import _result
from app.socai2.investigation_hindsight_contracts import RESULT_SCHEMA
from app.socai2.investigation_memory_contracts import DirectionSource
from test_socai2_investigation_followup import (
    context as context,  # noqa: PLC0414 -- shared pytest fixture
)
from test_socai2_investigation_followup import (
    frozen as frozen,  # noqa: PLC0414 -- shared pytest fixture
)
from test_socai2_investigation_followup import (
    history as history,  # noqa: PLC0414 -- shared pytest fixture
)
from test_socai2_investigation_followup import (
    parent as parent,  # noqa: PLC0414 -- shared pytest fixture
)
from test_socai2_investigation_followup import (
    patch_for,
)
from test_socai2_investigation_followup import (
    profile as profile,  # noqa: PLC0414 -- shared pytest fixture
)
from test_socai2_investigation_followup import (
    submission as submission,  # noqa: PLC0414 -- shared pytest fixture
)
from test_socai2_investigation_hindsight_service import (
    corrected as corrected,  # noqa: PLC0414 -- shared pytest fixture
)
from test_socai2_investigation_hindsight_service import (
    job as job,  # noqa: PLC0414 -- shared pytest fixture
)


def followup(context, parent, *, missing=False):
    messages, mapping, _, targets = prepare_followup(context, parent)
    patch = patch_for(targets)
    (q,) = targets
    checks = patch["answers"][q]["checks"]
    ref = next(k for k, issue in targets[q].items() if issue == "direction_conflict")
    checks[ref]["direction"] = "support"
    if missing:
        del checks[next(k for k in checks if k != ref)]
    content = json.dumps(patch)
    questions, issues, changes = review_followup(content, context, parent, targets)
    parent_id = parent.receipt.analysis_id
    identity = followup_id_for(context.case_id, parent_id)
    return parent.model_copy(
        update={
            "receipt": make_receipt(identity, "returned", "current", questions, issues),
            "parent_analysis_id": parent_id,
            "mapping": mapping,
            "response": {**parent.response, "content": content},
            "request": {"followup_targets": targets, "wire": {"messages": messages}},
            "questions": questions,
            "issues": issues,
            "changes": changes,
        }
    )


def bind_followup(monkeypatch, context, parent, record):
    monkeypatch.setattr(sources, "read_context", AsyncMock(return_value=context))
    monkeypatch.setattr(
        sources, "read_analysis", AsyncMock(side_effect=[record, parent])
    )
    return DirectionSource(kind="followup", source_id=record.receipt.analysis_id)


@pytest.mark.asyncio
async def test_disputed_followup_binds_exact_replayed_check_and_original(
    context, parent, monkeypatch
):
    record = followup(context, parent)
    source = bind_followup(monkeypatch, context, parent, record)
    target = record.questions[0]
    basis, packet = await sources.load_disputes(
        object(), context.case_id, source, target.question_id
    )
    assert packet is context and basis.source == source
    assert basis.version == target.version and basis.sequence == context.sequence
    assert (
        basis.prior_answer_sequence
        == context.sources[target.question]["answer_sequence"]
    )
    assert basis.result_artifact_id == uuid5(source.source_id, REVIEW_SCHEMA)
    (item,) = basis.items
    change = next(c for c in record.changes if c.status == "disputed")
    assert item.ref == change.ref and item.model_reason == change.after.reason
    assert (
        item.model_direction == change.after.direction
        and item.prior_direction == "counter"
    )
    assert item.field.path == record.mapping[change.ref]["path"]
    assert sources.read_analysis.await_args.args[-1] == parent.receipt.analysis_id


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "fault",
    [
        "missing",
        "changes",
        "other_question",
        "stale",
        "mapping",
        "answer",
        "parent",
        "version",
        "context",
    ],
)
async def test_followup_cannot_use_partial_or_unbound_fields(
    context, parent, monkeypatch, fault
):
    record = followup(context, parent, missing=fault == "missing")
    qid = record.questions[0].question_id
    if fault == "changes":
        record.changes.clear()
    elif fault == "other_question":
        qid = record.questions[-1].question_id
    elif fault == "stale":
        record = record.model_copy(
            update={"receipt": record.receipt.model_copy(update={"freshness": "stale"})}
        )
    elif fault == "mapping":
        record.mapping.clear()
    elif fault == "answer":
        record.response["content"] = json.dumps({})
    elif fault == "parent":
        parent.response["content"] = json.dumps({})
    elif fault == "version":
        record.questions[0] = record.questions[0].model_copy(
            update={"version": record.questions[0].version + 1}
        )
    elif fault == "context":
        context = context.model_copy(update={"case_id": uuid4()})
    source = bind_followup(monkeypatch, context, parent, record)
    with pytest.raises(StoreError):
        await sources.load_disputes(object(), record.case_id, source, qid)


async def frozen_refresh(job, corrected):
    job.response.structured_output["q1"]["checks"][corrected.ref]["direction"] = (
        "context"
    )
    receipt = await job.start()
    return await job.read(receipt.refresh_id, job.rows())


def bind_refresh(monkeypatch, corrected, record):
    monkeypatch.setattr(
        sources, "read_context", AsyncMock(return_value=corrected.context)
    )
    monkeypatch.setattr(sources, "read_refresh", AsyncMock(return_value=record))
    return DirectionSource(kind="refresh", source_id=record.refresh_id)


@pytest.mark.asyncio
@pytest.mark.parametrize("legacy", [False, True])
async def test_recheck_paused_evidence_preserves_frozen_refresh(
    job, corrected, monkeypatch, legacy
):
    record = await frozen_refresh(job, corrected)
    if legacy:
        record = record.model_copy(update={"historical_comparison": None})
        saved = _result(record, record.reply, True, record.completed_at)
        record = record.model_copy(
            update={k: getattr(saved, k) for k in ("receipt", "review", "issues")}
        )
        assert record.receipt.status == "candidate"
    original = record.model_dump_json()
    source = bind_refresh(monkeypatch, corrected, record)
    basis, packet = await sources.load_disputes(
        job.store, record.case_id, source, record.question_id
    )
    assert record.model_dump_json() == original and packet is corrected.context
    assert basis.result_artifact_id == uuid5(record.refresh_id, RESULT_SCHEMA)
    assert basis.prior_answer_sequence == corrected.sequence
    (item,) = basis.items
    assert (
        item.ref == corrected.ref
        and item.prior_direction == "counter"
        and item.model_direction == "context"
    )
    assert (
        item.model_reason
        == record.reply.structured_output["q1"]["checks"][item.ref]["reason"]
    )
    assert item.field == corrected.prior.current_answer.counter[0]
    job.gateway.refresh.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "fault",
    [
        "other_question",
        "missing",
        "revision",
        "projection",
        "expired",
        "unconfirmed",
        "answer",
        "history",
    ],
)
async def test_refresh_rejects_foreign_or_non_reproducible_disputes(
    job, corrected, monkeypatch, fault
):
    record = await frozen_refresh(job, corrected)
    qid = record.question_id
    if fault == "other_question":
        qid = uuid4()
    elif fault == "missing":
        record.reply.facts.clear()
    elif fault == "revision":
        record.projection.mapping[corrected.ref]["revision"] += 1
    elif fault == "projection":
        record.projection.documents.clear()
    elif fault == "expired":
        record = record.model_copy(
            update={"receipt": record.receipt.model_copy(update={"freshness": "stale"})}
        )
    elif fault == "unconfirmed":
        record = record.model_copy(update={"completed_at": None})
    elif fault == "answer":
        del record.reply.structured_output["q1"]["checks"][corrected.ref]
    elif fault == "history":
        record.historical_comparison.directions[corrected.ref] = "support"
    source = bind_refresh(monkeypatch, corrected, record)
    with pytest.raises(StoreError):
        await sources.load_disputes(job.store, record.case_id, source, qid)
    job.gateway.refresh.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("fault", ["disputed", "no_conflict", "other_output_error"])
async def test_current_refresh_needs_only_reproducible_direction_disagreements(
    job, context, monkeypatch, fault
):
    ref = next(
        ref for ref, info in job.projection.mapping.items() if "counter" in info["uses"]
    )
    response = job.response.structured_output["q1"]
    if fault != "no_conflict":
        response["checks"][ref]["direction"] = "unknown"
    if fault == "other_output_error":
        response.update(verdict="unresolved", gaps=[], next_step=None)
    receipt = await job.start()
    record = await job.read(receipt.refresh_id, job.rows())
    monkeypatch.setattr(sources, "read_context", AsyncMock(return_value=context))
    monkeypatch.setattr(sources, "read_refresh", AsyncMock(return_value=record))
    source = DirectionSource(kind="refresh", source_id=record.refresh_id)
    if fault == "disputed":
        basis, _ = await sources.load_disputes(
            job.store, record.case_id, source, record.question_id
        )
        (item,) = basis.items
        assert (
            item.ref == ref
            and item.prior_direction == "counter"
            and item.model_direction == "unknown"
        )
    else:
        reason = (
            "memory_dispute_empty"
            if fault == "no_conflict"
            else "memory_dispute_ineligible"
        )
        with pytest.raises(StoreError, match=reason):
            await sources.load_disputes(
                job.store, record.case_id, source, record.question_id
            )
    job.gateway.refresh.assert_awaited_once()
