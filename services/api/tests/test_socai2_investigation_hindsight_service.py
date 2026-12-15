"""Case-level refresh claims, readback, source bounds and non-adoption."""

import asyncio
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from app.socai2 import investigation_hindsight as hs
from app.socai2.baseline_analysis import budget_reason
from app.socai2.baseline_contracts import Actor
from app.socai2.baseline_store import StoreError, digest, encoded
from app.socai2.case_service import CaseService
from app.socai2.investigation_hindsight_budget import RefreshBlocked, RefreshMeter
from app.socai2.investigation_hindsight_contracts import (
    MemoryRefreshRequest,
    RefreshReply,
    RefreshUsage,
)
from app.socai2.investigation_memory_contracts import BoundField
from app.socai2.runtime_policy import load_policy
from test_socai2_case_material_mirrors import profile as profile  # noqa: PLC0414
from test_socai2_investigation_answers import candidate
from test_socai2_investigation_answers import context as context  # noqa: PLC0414
from test_socai2_investigation_catalog import frozen as frozen  # noqa: PLC0414
from test_socai2_investigation_context_history import (
    history as history,  # noqa: PLC0414
)
from test_socai2_investigation_hindsight_projection import keyed, question_id


@pytest.fixture
def job(context, history, monkeypatch):
    service = CaseService(None)
    service.actor = AsyncMock()
    tenant = uuid4()
    actor = Actor(name=uuid4().hex, user_id=context.actor_id)
    qid = question_id(context)
    command = MemoryRefreshRequest(
        operation_key=uuid4(), prepared_artifact_id=context.artifact_id, question_id=qid
    )
    projection = hs.project(context, qid)
    memory = SimpleNamespace(sequence=context.sequence, questions=[projection])
    store = SimpleNamespace(
        tenant_id=tenant,
        now=AsyncMock(return_value=datetime.now(UTC)),
        one=AsyncMock(return_value=None),
        event=AsyncMock(),
        receipt=AsyncMock(return_value=None),
        save_input_artifact=AsyncMock(),
        where=lambda table, *args: args,
        case=AsyncMock(
            return_value={
                "scope_revision": context.scope_revision,
                "handling_status": "open",
            }
        ),
        read_context_record=AsyncMock(
            return_value=(context.context_artifact_id, history.context)
        ),
    )
    active = False

    @asynccontextmanager
    async def transaction(current, *, readonly=False):
        nonlocal active
        assert not active and tenant == current
        active = True
        try:
            yield store
        finally:
            active = False

    service.transaction = transaction
    fresh = AsyncMock(return_value=True)
    policy = load_policy(
        Path(__file__).resolve().parents[3]
        / "deploy/local-investigation/investigation-policy.toml"
    )
    monkeypatch.setattr(hs, "active_policy", lambda: policy)
    monkeypatch.setattr(hs, "read_context", AsyncMock(return_value=context))
    monkeypatch.setattr(hs, "read_memory", AsyncMock(return_value=memory))
    monkeypatch.setattr(hs, "current_materials_match", fresh)
    answer = candidate("q1", projection.mapping, "supported")
    units = {doc: [uuid4().hex] for doc in projection.documents}
    response = RefreshReply(
        execution="returned",
        content=" ".join(projection.mapping),
        structured_output=keyed(answer),
        units=units,
        facts=[ids[0] for ids in units.values()],
        usage=RefreshUsage(
            stages=["embed", "document", "extract"],
            model_calls=2,
            embedding_calls=1,
            input_tokens=24,
            output_tokens=5,
        ),
    )

    async def generate(plan):
        assert not active and store.save_input_artifact.await_count == 1
        assert plan.documents == projection.documents and plan.previous_units == {}
        persisted = store.save_input_artifact.await_args.args[3]["projection"]
        assert persisted["call_plan"] == [
            step.model_dump(mode="json") for step in plan.call_plan
        ]
        assert persisted["subject"] == projection.subject
        assert all(
            step.inputs and step.outputs and step.question and step.purpose
            for step in plan.call_plan
        )
        assert {step.stage for step in plan.call_plan} == {
            "embed",
            "search",
            "recall",
            "select",
            "document",
            "synthesis",
            "extract",
        }
        return response

    gateway = SimpleNamespace(refresh=AsyncMock(side_effect=generate))

    async def start(request=command, provider=gateway):
        return await service.refresh_investigation_question(
            tenant, context.case_id, request, actor=actor, gateway=provider
        )

    def rows():
        saved = []
        for call in store.save_input_artifact.await_args_list:
            case_id, run_id, identity, data = call.args
            assert case_id == context.case_id and run_id is None
            saved.append(
                {
                    "id": identity,
                    "case_id": case_id,
                    "tenant_id": tenant,
                    "kind": call.kwargs["kind"],
                    "schema_version": call.kwargs["schema"],
                    "content_json": data,
                    "material_state": "complete",
                    "blob_ref": None,
                    "size_bytes": len(encoded(data)),
                    "sha256": digest(data),
                    "created_by": call.kwargs["actor_id"],
                    "captured_at": call.kwargs["captured_at"],
                }
            )
        return saved

    async def read(identity, artifacts):
        store.one.side_effect = artifacts
        return await service.read_investigation_refresh(
            tenant, context.case_id, identity
        )

    return SimpleNamespace(
        command=command,
        start=start,
        read=read,
        store=store,
        rows=rows,
        response=response,
        gateway=gateway,
        projection=projection,
        fresh=fresh,
    )


@pytest.fixture
def corrected(job, context):
    """Keep one formal counter on the same field after another field is withdrawn."""
    ref, field = next(
        (ref, field)
        for ref, field in job.projection.mapping.items()
        if "counter" in field["uses"]
    )
    target = field["packet_question"]
    source = context.sources[target]
    previous = source["answer_sequence"]
    context = context.model_copy(update={"sequence": context.sequence + 1})
    hs.read_context.return_value = context
    source.update(
        answer_sequence=None,
        previous_answer_sequences=[previous],
        correction_sequences=[context.sequence],
    )
    question = next(
        q for q in context.packets[0].view["questions"] if q["ref"] == target
    )
    question.update(applicability="needs_review")
    question.pop("answer", None)
    for material in context.packets[0].view["materials"]:
        if material["question"] == target:
            for item in material["fields"]:
                item["uses"] = []
    field["uses"] = []
    original = BoundField.model_validate({k: field[k] for k in BoundField.model_fields})
    answer = SimpleNamespace(sequence=previous, support=[], counter=[original])
    prior = SimpleNamespace(question_id=job.command.question_id, current_answer=answer)
    state = hs.read_memory.return_value
    state.sequence = context.sequence

    async def memory(store, case_id, sequence=None):
        assert case_id == context.case_id
        if sequence is None:
            return state
        assert sequence == previous
        return SimpleNamespace(questions=[prior])

    hs.read_memory.side_effect = memory
    return SimpleNamespace(
        context=context,
        ref=ref,
        field=field,
        prior=prior,
        source=source,
        sequence=previous,
    )


async def test_paused_counter_is_frozen_for_review_only(job, corrected):
    checks = job.response.structured_output["q1"]["checks"]
    checks[corrected.ref]["direction"] = "context"
    receipt = await job.start()
    assert receipt.status == "needs_review" and receipt.coverage == "complete"
    record = await job.read(receipt.refresh_id, job.rows())
    comparison = record.historical_comparison
    assert comparison.answer_sequence == corrected.sequence
    assert comparison.directions == {corrected.ref: "counter"}
    assert record.issues == [f"historical_direction_conflict:{corrected.ref}"]
    assert record.review.answer is None and record.reply == job.response
    assert record.plan == job.gateway.refresh.await_args.args[0]
    assert "historical_comparison" not in record.plan.model_dump()
    assert hs.review(record.projection, record.reply).status == "candidate"
    job.gateway.refresh.assert_awaited_once()


async def test_agreement_with_paused_field_does_not_create_conflict(job, corrected):
    receipt = await job.start()
    assert receipt.status == "candidate"
    record = await job.read(receipt.refresh_id, job.rows())
    assert not record.issues and record.historical_comparison is not None


@pytest.mark.parametrize(
    "change",
    ["alert_id", "material_id", "revision", "path", "role", "uses", "withdrawn"],
)
async def test_previous_direction_requires_same_field_and_no_current_label(
    job, corrected, change
):
    field = corrected.field
    if change == "withdrawn":
        del job.projection.mapping[corrected.ref]
    else:
        field[change] = {
            "alert_id": str(uuid4()),
            "material_id": str(uuid4()),
            "revision": field["revision"] + 1,
            "path": field["path"] + "/next",
            "role": "source_label" if field["role"] == "observation" else "observation",
            "uses": ["checked_unrelated"],
        }[change]
    assert (
        await hs.historical_comparison(job.store, corrected.context, job.projection)
        is None
    )


async def test_older_correction_or_current_answer_does_not_trigger_history(
    job, corrected
):
    corrected.source["answer_sequence"] = corrected.sequence
    assert (
        await hs.historical_comparison(job.store, corrected.context, job.projection)
        is None
    )
    corrected.source.update(
        answer_sequence=None, correction_sequences=[corrected.sequence - 1]
    )
    assert (
        await hs.historical_comparison(job.store, corrected.context, job.projection)
        is None
    )
    hs.read_memory.assert_not_awaited()


async def test_another_questions_answer_cannot_supply_old_evidence(job, corrected):
    corrected.prior.question_id = uuid4()
    with pytest.raises(StoreError, match="memory_history_invalid"):
        await hs.historical_comparison(job.store, corrected.context, job.projection)


async def test_durable_claim_replay_and_candidate_readback(job):
    receipt = await job.start()
    assert (receipt.coverage, receipt.status, receipt.freshness) == (
        "complete",
        "candidate",
        "current",
    )
    record = await job.read(receipt.refresh_id, job.rows())
    assert record.receipt == receipt and record.reply == job.response
    assert record.review.answer is not None and record.parent_refresh_id is None
    assert record.reply.structured_output == keyed(record.review.answer.model_dump())
    assert record.plan.response_schema == record.projection.response_schema
    assert record.plan.response_schema is not None
    job.store.receipt.return_value = job.store.event.await_args.args[4]
    job.store.one.side_effect = job.rows()
    assert await job.start(provider=None) == receipt
    assert (
        job.store.save_input_artifact.await_count == 2
        and job.store.event.await_count == 1
    )
    job.gateway.refresh.assert_awaited_once()
    rows = job.rows()
    rows[1]["content_json"]["reply"]["content"] = uuid4().hex
    with pytest.raises(StoreError, match="memory_refresh_invalid"):
        await job.read(receipt.refresh_id, rows)


async def test_plugin_calls_are_metered_separately_from_run_and_survive_readback(job):
    policy = hs.active_policy()
    main_cap = policy.case.max_model_calls

    async def generate(plan):
        assert plan.limits.max_model_calls is None
        meter = RefreshMeter(max_tokens=plan.limits.max_output_tokens)
        meter.begin(plan.limits, call_plan=plan.call_plan)
        meter.generating = True
        meter.reserve(stage="embed")
        for stage in ["recall"] * (main_cap - 1) + ["document", "extract"]:
            meter.reserve(stage=stage, context=32, output=4)
            meter.record(24, 3, context=32, output=4)
        return job.response.model_copy(update={"usage": meter.finish()})

    receipt = await job.start(provider=SimpleNamespace(refresh=generate))
    record = await job.read(receipt.refresh_id, job.rows())
    assert receipt.status == "candidate"
    assert record.limits.max_model_calls is None
    assert record.reply.usage.model_calls == main_cap + 1
    assert record.reply.usage.embedding_calls == 1
    assert record.reply.usage.input_tokens == (main_cap + 1) * 24
    assert record.reply.usage.output_tokens == (main_cap + 1) * 3
    assert not hs._usage_errors(record.limits, record.reply.usage)
    historical = record.limits.model_copy(update={"max_model_calls": main_cap})
    assert hs._usage_errors(historical, record.reply.usage) == [
        "refresh_budget_exceeded"
    ]
    now = datetime.now(UTC)
    main = policy.case.limits(now, policy.version)
    assert main.max_model_calls == main_cap
    steps = [{"kind": "model", "state": "succeeded"} for _ in range(main_cap)]
    assert budget_reason(steps, main, 1, now) == "model_call_budget_exhausted"


def test_plugin_budget_still_enforces_tokens_before_sending(job):
    limits = hs._limits(hs.active_policy()).model_copy(update={"max_total_tokens": 63})
    assert limits.max_model_calls is None
    meter = RefreshMeter(max_tokens=limits.max_output_tokens)
    meter.begin(limits, call_plan=job.projection.call_plan)
    meter.generating = True
    meter.reserve(stage="document", context=32, output=4)
    meter.record(12, 3, context=32, output=4)
    with pytest.raises(RefreshBlocked, match="model_token_limit"):
        meter.reserve(stage="document", context=32, output=4)
    assert meter.finish().model_calls == 1


async def test_stale_reply_can_only_be_read_as_history(job):
    job.fresh.side_effect = [True, False]
    receipt = await job.start()
    record = await job.read(receipt.refresh_id, job.rows())
    assert receipt.freshness == "stale" and receipt.status == "history"
    assert record.reply == job.response


@pytest.mark.parametrize(
    "fault,reason",
    [
        ("missing", "missing_source:"),
        ("budget", "refresh_budget_exceeded"),
        ("unconfirmed", "refresh_usage_unconfirmed"),
        ("prose", "missing_structured_output"),
        ("missing_trace", "refresh_plan_unconfirmed"),
    ],
)
async def test_unapproved_reply_remains_visible(job, fault, reason):
    reply = job.response
    if fault == "missing":
        reply = reply.model_copy(update={"facts": reply.facts[:-1]})
    elif fault == "budget":
        reply = reply.model_copy(
            update={
                "usage": reply.usage.model_copy(
                    update={
                        "input_tokens": hs.active_policy().case.max_total_tokens + 1
                    }
                )
            }
        )
    elif fault == "missing_trace":
        reply = reply.model_copy(
            update={"usage": reply.usage.model_copy(update={"stages": None})}
        )
    elif fault == "unconfirmed":
        reply = reply.model_copy(update={"usage": RefreshUsage(model_calls=1)})
    else:
        reply = reply.model_copy(
            update={"content": uuid4().hex, "structured_output": None}
        )
    receipt = await job.start(
        provider=SimpleNamespace(refresh=AsyncMock(return_value=reply))
    )
    record = await job.read(receipt.refresh_id, job.rows())
    assert (
        record.reply.content == reply.content
        and record.receipt.status == "needs_review"
    )
    assert (record.receipt.coverage == "partial") == (fault == "missing")
    assert any(issue.startswith(reason) for issue in record.issues)


async def test_unknown_execution_keeps_claim_and_blocks_next_refresh(job):
    job.gateway.refresh.side_effect = asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        await job.start()
    identity = job.store.event.await_args.args[4]["refresh_id"]
    record = await job.read(UUID(identity), [*job.rows(), None])
    assert record.receipt.execution == "unknown" and record.reply is None
    with pytest.raises(StoreError, match="memory_refresh_previous_unconfirmed"):
        hs._previous_units(record)
    job.gateway.refresh.assert_awaited_once()


async def test_missing_gateway_and_changed_context_do_not_dispatch(job):
    with pytest.raises(StoreError, match="memory_refresh_gateway_required"):
        await job.start(provider=None)
    job.fresh.return_value = False
    with pytest.raises(StoreError, match="memory_context_changed"):
        await job.start()
    job.store.save_input_artifact.assert_not_awaited()
    job.gateway.refresh.assert_not_awaited()


async def test_already_claimed_does_not_send_under_new_key(job):
    job.store.one.return_value = {"id": uuid4()}
    with pytest.raises(StoreError, match="memory_refresh_already_claimed"):
        await job.start()
    job.gateway.refresh.assert_not_awaited()


async def test_failed_sdk_extraction_reuses_confirmed_units_but_no_answer(job):
    reply = job.response.model_copy(
        update={
            "execution": "failed",
            "error": "structured_output_failed",
            "content": None,
            "structured_output": None,
            "facts": [],
        }
    )
    receipt = await job.start(
        provider=SimpleNamespace(refresh=AsyncMock(return_value=reply))
    )
    record = await job.read(receipt.refresh_id, job.rows())
    assert receipt.status == "unavailable" and record.review is None
    assert hs._previous_units(record) == reply.units
    record.reply.units.clear()
    with pytest.raises(StoreError, match="memory_refresh_previous_unconfirmed"):
        hs._previous_units(record)


async def test_rebound_unit_receipt_cannot_become_next_baseline(job):
    receipt = await job.start()
    record = await job.read(receipt.refresh_id, job.rows())
    doc = next(iter(record.reply.units))
    record.previous_units[doc] = [uuid4().hex]
    assert hs.sync_errors(record.plan, record.reply) == ["refresh_document_rebound"]
    with pytest.raises(StoreError, match="memory_refresh_previous_unconfirmed"):
        hs._previous_units(record)
