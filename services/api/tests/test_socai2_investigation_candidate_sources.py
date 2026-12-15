"""Replay synthetic saved artifacts without invoking an analysis when confirming."""

import json
from unittest.mock import AsyncMock
from uuid import uuid4, uuid5

import pytest
import test_socai2_investigation_answer_service as single_service
from app.socai2 import investigation_batches
from app.socai2.baseline_store import StoreError, digest, encoded
from app.socai2.investigation_answer_contracts import REVIEW_SCHEMA
from app.socai2.investigation_answer_gateway import prepare_call
from app.socai2.investigation_answer_review import prepare_questions
from app.socai2.investigation_batch_contracts import RESPONSE_SCHEMA, RESULT_SCHEMA
from app.socai2.investigation_candidate_sources import load_candidate
from app.socai2.investigation_memory_contracts import CandidateSource
from test_socai2_investigation_answer_service import (
    submission as submission,  # noqa: PLC0414
)
from test_socai2_investigation_batch_service import (
    batched as batched,  # noqa: PLC0414
)
from test_socai2_investigation_batch_service import (
    context as context,  # noqa: PLC0414
)
from test_socai2_investigation_batch_service import (
    frozen as frozen,  # noqa: PLC0414
)
from test_socai2_investigation_batch_service import (
    history as history,  # noqa: PLC0414
)
from test_socai2_investigation_batch_service import (
    job as job,  # noqa: PLC0414
)
from test_socai2_investigation_batch_service import (
    next_snapshot as next_snapshot,  # noqa: PLC0414
)
from test_socai2_investigation_batch_service import (
    profile as profile,  # noqa: PLC0414
)
from test_socai2_investigation_batch_service import (
    setup as setup,  # noqa: PLC0414
)

single = single_service.job


@pytest.fixture
async def initial(single, context, submission, setup, monkeypatch):
    messages, _, schema = prepare_questions(context)
    single.prepare.return_value = await prepare_call(
        None, uuid4(), setup.client, messages, schema, setup.started
    )
    single.dispatch.return_value.update(
        content=json.dumps({"answers": submission[1][:1]}),
        usage={
            "usage_state": "reported",
            "input_tokens": 10,
            "output_tokens": 8,
            "total_tokens": 18,
        },
    )
    receipt = await single.run()
    assert receipt.delivery == "partial"
    monkeypatch.setattr(
        investigation_batches, "read_context", AsyncMock(return_value=context)
    )
    source = CandidateSource(kind="single", analysis_id=receipt.analysis_id)
    rows = single.saved()
    return source, rows, await single.read(receipt.analysis_id, rows)


async def test_first_answer_partial_delivery_selects_only_accepted_question(
    single, context, initial
):
    source, rows, record = initial
    eligible, rejected = record.questions
    single.store.one.side_effect = [*rows, rows[0]]
    answer, fields, result, frozen_context = await load_candidate(
        single.store, context.case_id, source, eligible.question_id
    )
    assert answer == eligible and frozen_context == context
    assert fields.keys() == {c.ref for c in eligible.answer.checks}
    assert result == uuid5(source.analysis_id, REVIEW_SCHEMA)
    for identity in (rejected.question_id, uuid4()):
        single.store.one.side_effect = rows
        with pytest.raises(StoreError, match="memory_candidate_unavailable"):
            await load_candidate(single.store, context.case_id, source, identity)
    single.dispatch.assert_awaited_once()


@pytest.mark.parametrize("fault", ["followup", "scope", "response", "usage", "binding"])
async def test_single_candidate_requires_matching_original(
    single, context, initial, fault
):
    source, rows, record = initial
    claim, returned, _ = (r["content_json"] for r in rows)
    error = "memory_candidate_invalid"
    if fault == "followup":
        claim["request"]["followup_targets"] = {}
        error = "memory_candidate_unavailable"
    elif fault == "scope":
        claim["scope_revision"] += 1
    elif fault == "usage":
        returned["response"]["usage"]["input_tokens"] += 1
    elif fault == "binding":
        next(iter(claim["mapping"].values()))["material_id"] = str(uuid4())
    else:
        returned["response"]["content"] = uuid4().hex
    for row in rows:
        row.update(
            sha256=digest(row["content_json"]),
            size_bytes=len(encoded(row["content_json"])),
        )
    single.store.one.side_effect = [*rows, rows[0]]
    with pytest.raises(StoreError, match=error):
        await load_candidate(
            single.store, context.case_id, source, record.questions[0].question_id
        )


async def test_failed_packet_does_not_block_other_whole_answer(job, batched):
    job.actions[1] = {}
    receipt = await job.run()
    source = CandidateSource(kind="batch", analysis_id=receipt.analysis_id)
    rejected, whole = (await job.read()).questions
    answer, fields, result, ctx = await load_candidate(
        job.store, batched.case_id, source, whole.question_id
    )
    assert (
        answer == whole
        and ctx == batched
        and result == uuid5(source.analysis_id, RESULT_SCHEMA)
    )
    assert fields.keys() == {check.ref for check in answer.answer.checks}
    with pytest.raises(StoreError, match="memory_candidate_unavailable"):
        await load_candidate(job.store, batched.case_id, source, rejected.question_id)


@pytest.mark.parametrize(
    "continued,phase", [(False, "packet"), (True, "packet"), (True, "synthesis")]
)
async def test_replay_all_selected_inputs_and_only_original_generations(
    job, batched, next_snapshot, continued, phase
):
    await job.run()
    prior = record = await job.read()
    if continued:
        receipt = await job.resume(next_snapshot(prior))
        record = await job.read(receipt.analysis_id)
        assert record.claim.continuation.decisions[0].reuse
    source = CandidateSource(kind="batch", analysis_id=record.claim.analysis_id)
    eligible = record.questions[0]
    before = job.gateway.complete.await_count
    question, fields, _, snapshot = await load_candidate(
        job.store, batched.case_id, source, eligible.question_id
    )
    assert question == eligible and snapshot.sequence == record.claim.sequence
    assert {f["packet_number"] for f in fields.values()} == {1, 2}
    # A matching saved review and fresh artifact hash cannot replace a real reply.
    original = prior if phase == "packet" else record
    step = next(s for s in original.claim.plan.steps if s.phase == phase)
    artifact = next(
        r
        for r in job.rows
        if r["schema_version"] == RESPONSE_SCHEMA
        and r["content_json"]["analysis_id"] == str(original.claim.analysis_id)
        and r["content_json"]["step_number"] == step.number
    )
    body = artifact["content_json"]
    body["response"]["content"] = uuid4().hex
    artifact.update(sha256=digest(body), size_bytes=len(encoded(body)))
    with pytest.raises(StoreError, match="memory_candidate_invalid"):
        await load_candidate(job.store, batched.case_id, source, eligible.question_id)
    assert job.gateway.complete.await_count == before


async def test_unavailable_last_call_does_not_hide_an_earlier_synthesis(job, batched):
    complete = job.gateway.complete.side_effect

    async def fail_last(wire, timeout):
        if job.gateway.complete.await_count == len(job.plan.steps):
            raise TimeoutError
        return await complete(wire, timeout)

    job.gateway.complete.side_effect = fail_last
    receipt = await job.run()
    assert receipt.execution != "returned" and receipt.delivery == "partial"
    first = (await job.read()).questions[0]
    source = CandidateSource(kind="batch", analysis_id=receipt.analysis_id)
    question, _, _, _ = await load_candidate(
        job.store, batched.case_id, source, first.question_id
    )
    assert question == first


async def test_stale_batch_cannot_supply_a_candidate(job, batched):
    job.fresh.side_effect = [True] * (len(job.plan.steps) + 1) + [False]
    receipt = await job.run()
    assert receipt.freshness == "stale"
    source = CandidateSource(kind="batch", analysis_id=receipt.analysis_id)
    with pytest.raises(StoreError, match="memory_candidate_unavailable"):
        await load_candidate(
            job.store, batched.case_id, source, job.plan.steps[0].question_id
        )
