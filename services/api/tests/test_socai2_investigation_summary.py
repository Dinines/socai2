"""Saved synthesis input replay. The deterministic gateway runs only at setup."""

import asyncio
import json
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from app.socai2 import investigation_summary as summaries
from app.socai2.baseline_store import StoreError, digest, encoded
from app.socai2.investigation_answer_gateway import prepare_answer_wire
from app.socai2.investigation_batch_projection import prepare_batch_input, review_batch
from app.socai2.investigation_summary_contracts import SummaryRef
from test_socai2_investigation_batch_projection import split_context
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
from test_socai2_investigation_compression import repeated
from test_socai2_investigation_memory import FrozenRun


@pytest.fixture
def batched(context, request):
    packets = split_context(context)
    return repeated(packets) if getattr(request, "param", True) else packets


@pytest.fixture
def source(job, batched, history, monkeypatch):
    step = job.plan.steps[2]
    origin = batched.sources[step.question]
    state = SimpleNamespace(
        sequence=batched.sequence,
        _withdrawn=set(),
        questions=[
            SimpleNamespace(
                question_id=step.question_id,
                version=step.version,
                origin=SimpleNamespace(
                    sequence=1,
                    run_id=UUID(origin["run_id"]),
                    context_artifact_id=UUID(origin["context_artifact_id"]),
                    source_path=origin["source_path"],
                ),
            )
        ],
    )
    current = AsyncMock(return_value=True)
    monkeypatch.setattr(summaries, "read_memory", AsyncMock(return_value=state))
    monkeypatch.setattr(summaries, "current_materials_match", current)
    rows = {row["id"]: row for row in FrozenRun(history.context).rows}
    for packet in batched.packets[:2]:
        material = packet.view["materials"][0]
        entry = rows[UUID(batched.sources[material["ref"]]["material_id"])]
        field = material["fields"][0]
        entry["ocsf_json"]["process"][field["path"].split("/")[-1]] = field["value"]

    async def material(case_id, run_id, material_id):
        assert case_id == batched.case_id and run_id == batched.run_id
        if material_id not in rows:
            raise StoreError("frozen_material_not_found")
        return rows[material_id]

    job.store.read_material = AsyncMock(side_effect=material)
    return SimpleNamespace(
        case_id=batched.case_id, state=state, current=current, rows=rows
    )


@pytest.mark.parametrize("incremental", [False, True])
async def test_summary_replays_only_real_compressed_input(
    job, source, next_snapshot, incremental
):
    receipt = await job.run()
    if incremental:
        receipt = await job.resume(next_snapshot(await job.read()))
        source.state.questions[0].version += 1
        source.state.sequence += 1
    record = await job.read(receipt.analysis_id)
    request = next(a for a in record.attempts if a.step_number == 3)
    if incremental:
        assert record.claim.continuation.decisions[0].reuse
    reference = SummaryRef(analysis_id=receipt.analysis_id, step_number=3)
    calls = job.gateway.complete.await_count
    summary = await summaries.read_summary(job.store, source.case_id, reference)
    assert summary.freshness == "current" and summary.request_id == request.request_id
    assert summary.view == json.loads(request.request["wire"]["messages"][1]["content"])
    assert summary.compression.model_dump(mode="json") == request.request["compression"]
    assert summary.compression.after_bytes < summary.compression.before_bytes
    assert set(summary.compression.refs) == summary.bindings.keys()
    values = await summaries.expand_summary(job.store, source.case_id, reference)
    assert {v.ref for v in values} == summary.bindings.keys()
    assert len({v.field.alert_id for v in values}) == 2
    assert {v.packet_number for v in values} == {1, 2}
    assert len({encoded(v.value) for v in values}) == 1
    assert job.gateway.complete.await_count == calls
    job.store.case.assert_awaited_with(source.case_id, lock=False)
    source.current.assert_awaited_once_with(
        job.store, source.case_id, record.claim.material_digest, lock=False
    )


@pytest.mark.parametrize("change", ["scope", "version", "pointer"])
async def test_stale_still_expands_frozen_versions(job, source, change):
    job.actions[3] = {}
    receipt = await job.run()
    assert receipt.delivery == "partial"
    reference = SummaryRef(analysis_id=receipt.analysis_id, step_number=3)
    if change == "scope":
        job.store.case.return_value["scope_revision"] += 1
    elif change == "version":
        source.state.questions[0].version += 1
    else:
        source.current.return_value = False
    summary = await summaries.read_summary(job.store, source.case_id, reference)
    assert summary.freshness == "stale"
    assert (
        len(await summaries.expand_summary(job.store, source.case_id, reference)) == 2
    )


async def test_packet_or_skipped_synthesis_has_no_summary(job, source):
    job.actions[1] = {}
    receipt = await job.run()
    for step in (1, 3):
        ref = SummaryRef(analysis_id=receipt.analysis_id, step_number=step)
        with pytest.raises(StoreError, match="memory_summary_unavailable"):
            await summaries.read_summary(job.store, source.case_id, ref)


async def test_withdrawal_without_version_change_keeps_only_a_historical_view(
    job, source
):
    receipt = await job.run()
    ref = SummaryRef(analysis_id=receipt.analysis_id, step_number=3)
    # Reassignment alone can advance the case sequence.
    source.state.sequence += 1
    original = await summaries.read_summary(job.store, source.case_id, ref)
    assert original.freshness == "current"
    field = next(iter(original.bindings.values())).field
    source.state.sequence += 1
    source.state._withdrawn.add((field.material_id, field.path))
    stale = await summaries.read_summary(job.store, source.case_id, ref)
    assert stale.freshness == "stale" and stale.view == original.view
    assert field in [
        entry.field
        for entry in await summaries.expand_summary(job.store, source.case_id, ref)
    ]


@pytest.mark.parametrize("batched", [False], indirect=True)
async def test_no_summary_for_an_actual_uncompressed_request(job, batched):
    receipt = await job.run()
    ref = SummaryRef(analysis_id=receipt.analysis_id, step_number=3)
    assert "compression" not in (await job.read()).attempts[2].request
    with pytest.raises(StoreError, match="memory_summary_unavailable"):
        await summaries.read_summary(job.store, batched.case_id, ref)


async def test_interrupted_synthesis_preserves_the_original_input(job, source):
    complete = job.gateway.complete.side_effect

    async def interrupt(wire, timeout):
        if job.gateway.complete.await_count == 3:
            raise asyncio.CancelledError
        return await complete(wire, timeout)

    job.gateway.complete.side_effect = interrupt
    with pytest.raises(asyncio.CancelledError):
        await job.run()
    record = await job.read()
    assert record.attempts[-1].response is None
    ref = SummaryRef(analysis_id=record.claim.analysis_id, step_number=3)
    summary = await summaries.read_summary(job.store, source.case_id, ref)
    assert summary.request_id == record.attempts[-1].request_id
    assert job.gateway.complete.await_count == 3


@pytest.mark.parametrize("spare", [0, -1])
async def test_actual_compact_wire_respects_exact_gateway_byte_limit(
    job, batched, setup, spare
):
    model = setup.policy.model
    reviews, sizes = {}, []
    for step in job.plan.steps[:3]:
        messages, schema, compression = prepare_batch_input(
            batched, job.plan, step, reviews
        )
        wire = prepare_answer_wire(
            job.gateway, messages, schema, model.output_tokens["Deep"]
        )
        sizes.append(len(encoded(wire)))
        if step.phase == "packet":
            reviews[step.number] = review_batch(
                json.dumps(job.actions[step.number]), job.plan, step, reviews
            )
    assert compression and max(sizes[:2]) < sizes[2]
    old = job.plan.model_copy(deep=True)
    del old.steps[2].inputs[-2:]
    before, schema, metadata = prepare_batch_input(batched, old, old.steps[2], reviews)
    legacy_wire = prepare_answer_wire(
        job.gateway, before, schema, model.output_tokens["Deep"]
    )
    assert metadata is None and len(encoded(legacy_wire)) > sizes[2]
    setup.policy = replace(
        setup.policy, model=replace(model, max_prepared_bytes=sizes[2] + spare)
    )
    receipt = await job.run()
    record = await job.read()
    if spare == 0:
        assert record.questions[0].status == "candidate"
        actual = record.attempts[2].request
        assert actual["wire"] == wire
        assert actual["measurement"]["wire_bytes"] == sizes[2]
        assert actual["compression"] == compression.model_dump(mode="json")
        return
    assert record.receipt == receipt and not receipt.candidate_count
    assert record.issues == ["analysis_input_contract_or_size:3"]
    assert job.gateway.complete.await_count == len(record.attempts) == 2
    assert {a.step_number: a.review for a in record.attempts} == reviews
    ref = SummaryRef(analysis_id=receipt.analysis_id, step_number=3)
    with pytest.raises(StoreError, match="memory_summary_unavailable"):
        await summaries.read_summary(job.store, batched.case_id, ref)


@pytest.mark.parametrize(
    "fault", ["index", "wire", "old_reply", "missing", "revision", "value"]
)
async def test_no_partial_expansion_on_source_damage(job, source, fault):
    receipt = await job.run()
    ref = SummaryRef(analysis_id=receipt.analysis_id, step_number=3)
    record = await job.read()
    if fault in {"missing", "revision", "value"}:
        identity, row = next(iter(source.rows.items()))
        if fault == "missing":
            del source.rows[identity]
        elif fault == "revision":
            row["revision"] += 1
        else:
            row["ocsf_json"]["process"]["pid"] = False
        with pytest.raises(StoreError, match="memory_summary_material"):
            await summaries.expand_summary(job.store, source.case_id, ref)
        return
    identity = (
        record.attempts[0].response_id
        if fault == "old_reply"
        else record.attempts[2].request_id
    )
    saved = next(r for r in job.rows if r["id"] == identity)
    body = saved["content_json"]
    if fault == "index":
        body["request"]["compression"]["groups"][0]["refs"].pop()
    elif fault == "wire":
        req = body["request"]
        req["wire"]["response_format"]["json_schema"]["schema"] = {}
        req["measurement"].update(
            body_sha256=digest(req["wire"]), wire_bytes=len(encoded(req["wire"]))
        )
    else:
        body["response"]["content"] = "{}"
    saved.update(sha256=digest(body), size_bytes=len(encoded(body)))
    with pytest.raises(StoreError, match="memory_summary_invalid"):
        await summaries.expand_summary(job.store, source.case_id, ref)
