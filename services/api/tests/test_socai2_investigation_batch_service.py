"""Exercise the batch service with the real planner, metering adapter and row decoder."""

import asyncio
import json
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from app.socai2 import investigation_answer_gateway as adapter
from app.socai2 import investigation_batches as batches
from app.socai2.baseline_contracts import Actor
from app.socai2.baseline_store import StoreError, digest, encoded
from app.socai2.case_service import CaseService
from app.socai2.investigation_answer_contracts import MemoryAnalysisRequest
from app.socai2.investigation_batch_contracts import (
    CLAIM_SCHEMA,
    REQUEST_SCHEMA,
    RESPONSE_SCHEMA,
    RESULT_SCHEMA,
    BatchContinuationRequest,
)
from app.socai2.investigation_batch_projection import plan_batches
from test_socai2_investigation_answer_gateway import setup as setup  # noqa: PLC0414
from test_socai2_investigation_batch_projection import (
    batched as batched,  # noqa: PLC0414
)
from test_socai2_investigation_batch_projection import (
    context as context,  # noqa: PLC0414
)
from test_socai2_investigation_batch_projection import frozen as frozen  # noqa: PLC0414
from test_socai2_investigation_batch_projection import (
    history as history,  # noqa: PLC0414
)
from test_socai2_investigation_batch_projection import (
    profile as profile,  # noqa: PLC0414
)
from test_socai2_investigation_batch_projection import response_for


@pytest.fixture
def job(batched, history, setup, monkeypatch):
    tenant, case, actor = (
        history.tenant,
        batched.case_id,
        Actor(name=uuid4().hex, user_id=batched.actor_id),
    )
    command = MemoryAnalysisRequest(
        operation_key=uuid4(), prepared_artifact_id=batched.artifact_id
    )
    plan = plan_batches(batched)
    rows, log = [], {}
    moment = datetime.now(UTC)

    async def save(
        case_id, run_id, identity, payload, *, kind, schema, captured_at, actor_id, refs
    ):
        assert case_id == case and run_id is None
        assert identity not in [r["id"] for r in rows]
        rows.append(
            {
                "id": identity,
                "tenant_id": tenant,
                "case_id": case,
                "created_by": actor_id,
                "captured_at": captured_at,
                "kind": kind,
                "schema_version": schema,
                "source_refs": refs,
                "content_json": payload,
                "sha256": digest(payload),
                "size_bytes": len(encoded(payload)),
                "material_state": "complete",
            }
        )

    async def receipt(case, key, action):
        return log.get((case, key, action))

    async def event(case, key, actor, action, data, targets):
        log[(case, key, action)] = data

    async def get_claim(statement):
        ids = statement.compile().params.values()
        return next((row for row in rows if row["id"] in ids), None)

    history_query = history.execute

    async def execute(statement, params=None):
        if params is not None or "clock_timestamp" in str(statement):
            return await history_query(statement, params)
        return SimpleNamespace(mappings=lambda: SimpleNamespace(all=lambda: rows))

    monkeypatch.setattr(history, "execute", execute)
    store = SimpleNamespace(
        case=AsyncMock(
            return_value={
                "handling_status": "open",
                "scope_revision": batched.scope_revision,
            }
        ),
        tenant_id=tenant,
        now=AsyncMock(return_value=moment),
        save_input_artifact=save,
        one=get_claim,
        receipt=receipt,
        event=event,
        where=lambda table, *args: args,
        db=history,
        read_context_record=AsyncMock(
            return_value=(batched.context_artifact_id, history.context)
        ),
    )

    @asynccontextmanager
    async def transaction(tenant_id, *, readonly=False):
        assert tenant_id == tenant
        yield store

    service = CaseService(None)
    service.transaction, service.actor = transaction, AsyncMock()
    fresh = AsyncMock(return_value=True)
    monkeypatch.setattr(batches, "_current", fresh)
    monkeypatch.setattr(batches, "read_context", AsyncMock(return_value=batched))
    monkeypatch.setattr(batches, "active_policy", lambda: setup.policy)
    monkeypatch.setattr(adapter, "active_policy", lambda: setup.policy)

    async def run(request=command):
        return await service.analyze_investigation_batches(
            tenant, case, request, actor=actor, gateway=setup.client
        )

    async def read(identity=None):
        return await service.read_investigation_batches(
            tenant, case, identity or rows[0]["id"]
        )

    async def resume(request):
        return await service.continue_investigation_batches(
            tenant, case, request, actor=actor, gateway=setup.client
        )

    actions = {s.number: response_for(plan, s) for s in plan.steps}

    async def complete(wire, timeout):
        assert rows[0]["schema_version"] == CLAIM_SCHEMA
        assert rows[-1]["schema_version"] == REQUEST_SCHEMA
        content = rows[-1]["content_json"]
        assert content["request"]["wire"] == wire
        body = actions[content["step_number"]]
        return {
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {"role": "assistant", "content": json.dumps(body)},
                }
            ],
            "usage": {"prompt_tokens": 10, "completion_tokens": 8, "total_tokens": 18},
        }

    setup.client.complete.side_effect = complete
    return SimpleNamespace(
        run=run,
        resume=resume,
        read=read,
        rows=rows,
        command=command,
        actions=actions,
        fresh=fresh,
        gateway=setup.client,
        plan=plan,
        store=store,
    )


async def test_plan_is_durable_before_generation_and_one_answer_per_question(job):
    receipt = await job.run()
    record = await job.read()
    assert receipt == record.receipt and receipt.delivery == "complete"
    assert receipt.candidate_count == 2 and receipt.rejected_count == 0
    assert record.claim.plan == job.plan and len(record.attempts) == 4
    assert record.attempts[2].review.relations
    assert not record.attempts[0].review.answer
    assert record.questions[0].answer == record.attempts[2].review.answer
    assert await job.run() == receipt
    with pytest.raises(StoreError, match="memory_batch_already_claimed"):
        await job.run(job.command.model_copy(update={"operation_key": uuid4()}))
    assert job.gateway.complete.await_count == 4
    assert job.rows[-1]["schema_version"] == RESULT_SCHEMA
    job.rows.pop(2)
    with pytest.raises(StoreError, match="memory_batch_invalid"):
        await job.read()


async def test_failed_local_check_blocks_only_its_synthesis(job):
    job.actions[1] = {}
    receipt = await job.run()
    record = await job.read()
    assert [a.step_number for a in record.attempts] == [1, 2, 4]
    assert receipt.delivery == "partial" and receipt.candidate_count == 1
    assert record.questions[0].answer is None
    assert "unexpected_question" in record.questions[0].issues
    assert record.questions[1].status == "candidate"


async def test_unknown_execution_cannot_resend_or_become_an_answer(job):
    job.gateway.complete.side_effect = asyncio.CancelledError
    with pytest.raises(asyncio.CancelledError):
        await job.run()
    receipt = await job.run()
    record = await job.read()
    assert receipt == record.receipt and receipt.execution == "unknown"
    assert len(record.attempts) == 1 and record.attempts[0].response is None
    assert (
        not record.questions
        and receipt.delivery == "none"
        and job.gateway.complete.await_count == 1
    )


async def test_late_material_change_keeps_reviews_only_as_history(job):
    job.fresh.side_effect = [True] * 5 + [False]
    receipt = await job.run()
    record = await job.read()
    assert receipt.freshness == "stale" and receipt.candidate_count == 0
    assert record.attempts[2].review.answer and not record.questions[0].answer
    assert receipt == record.receipt


async def test_changed_context_blocks_dispatch_during_batch(job):
    job.fresh.side_effect = [True, True, False, False]
    receipt = await job.run()
    record = await job.read()
    assert receipt.freshness == "stale" and receipt.delivery == "none"
    assert len(record.attempts) == 1 and record.issues == ["memory_context_changed:2"]


@pytest.mark.parametrize(
    "kind,issue,count",
    [
        ("calls", "model_call_budget_exhausted", 0),
        ("tokens", "final_model_tokens_reserved:1", 0),
        ("cumulative", "final_model_tokens_reserved:2", 1),
        ("time", "final_model_time_reserved:1", 0),
    ],
)
async def test_each_actual_call_consumes_shared_allowance(
    job, setup, kind, issue, count
):
    model = setup.policy.model
    reserve = (
        model.final_reserved_input_tokens
        + model.output_tokens["Deep"]
        + model.tokenizer["safety_tokens"]
    )
    params = {
        "calls": {"max_model_calls": 3},
        "tokens": {"max_total_tokens": reserve},
        "cumulative": {"max_total_tokens": reserve + model.output_tokens["Deep"] + 100},
        "time": {"deadline_seconds": setup.policy.final_reserve_seconds},
    }
    setup.policy = replace(
        setup.policy, case=replace(setup.policy.case, **params[kind])
    )
    receipt = await job.run()
    record = await job.read()
    assert receipt == record.receipt and record.issues == [issue]
    assert len(record.attempts) == count == job.gateway.complete.await_count
    assert receipt.candidate_count == 0


async def test_unknown_usage_stops_before_later_steps(job):
    job.gateway.complete.side_effect = None
    job.gateway.complete.return_value = {
        "choices": [
            {
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": json.dumps(job.actions[1])},
            }
        ]
    }
    receipt = await job.run()
    record = await job.read()
    assert receipt.execution == "returned" and receipt.delivery == "none"
    assert job.rows[-2]["schema_version"] == RESPONSE_SCHEMA
    assert len(record.attempts) == 1 and record.attempts[0].review is None
    assert record.issues == ["model_usage_unknown_or_inconsistent:1"]


async def test_freeze_with_different_material_binding_is_rejected_before_metering(
    job, monkeypatch
):
    original = batches.build_catalog

    def replaced(*args):
        catalog = original(*args)
        return catalog.model_copy(
            update={
                "alerts": [
                    member.model_copy(update={"material_id": uuid4()})
                    for member in catalog.alerts
                ]
            }
        )

    monkeypatch.setattr(batches, "build_catalog", replaced)
    with pytest.raises(StoreError, match="memory_field_version_mismatch"):
        await job.run()
    assert not job.rows
    job.gateway.measure.assert_not_awaited()
    job.gateway.complete.assert_not_awaited()


@pytest.fixture
def next_snapshot(job, batched, monkeypatch):
    """Keep the frozen rows distinct, as a real post-inflow preparation does."""
    contexts = {batched.artifact_id: batched}

    async def read_context(_store, _case, prepared):
        return contexts[prepared]

    monkeypatch.setattr(batches, "read_context", read_context)

    def freeze(previous, *, advance=True):
        current = contexts[previous.claim.prepared_artifact_id].model_copy(
            deep=True,
            update={
                "artifact_id": uuid4(),
                "sequence": previous.claim.sequence + 1,
                "captured_at": job.store.now.return_value,
            },
        )
        if advance:
            alias = job.plan.steps[0].question
            current.sources[alias]["version"] += 1
            for source in current.sources.values():
                if source.get("question") == alias and "history_index" in source:
                    source["bound_question_version"] = current.sources[alias]["version"]
        contexts[current.artifact_id] = current
        return BatchContinuationRequest(
            operation_key=uuid4(),
            prepared_artifact_id=current.artifact_id,
            previous_analysis_id=previous.claim.analysis_id,
        )

    return freeze


async def test_skip_verified_local_calls_only_and_resolve_the_real_source(
    job, next_snapshot, setup
):
    await job.run()
    base = await job.read()
    # Four steps are in the plan, only the synthesis and another whole question
    # require actual generation on this pass.
    setup.policy = replace(
        setup.policy, case=replace(setup.policy.case, max_model_calls=2)
    )
    previous = base
    for run in range(2):
        command = next_snapshot(previous)
        receipt = await job.resume(command)
        record = await job.read(receipt.analysis_id)
        assert receipt == record.receipt and receipt.delivery == "complete"
        transition = record.claim.continuation
        assert transition.previous_analysis_id == previous.claim.analysis_id
        assert transition.previous_sequence == previous.claim.sequence
        assert [a.step_number for a in record.attempts] == [3, 4]
        assert [d.reason for d in transition.decisions] == ["verified", "verified"]
        for d, old in zip(transition.decisions, base.attempts[:2], strict=True):
            assert d.reuse.source_analysis_id == base.claim.analysis_id
            assert d.reuse.source_response_id == old.response_id
            assert d.reuse.review == old.review
        assert await job.resume(command) == receipt
        assert (
            job.gateway.complete.await_count
            == job.gateway.measure.await_count
            == 4 + 2 * (run + 1)
        )
        assert len(record.questions[0].answer.checks) == len(
            base.questions[0].answer.checks
        )
        assert await job.read() == base
        previous = record


async def test_recheck_a_rejected_packet_and_keep_other_local_findings(
    job, next_snapshot
):
    valid = job.actions[2]
    job.actions[2] = {}
    await job.run()
    prior = await job.read()
    job.actions[2] = valid
    command = next_snapshot(prior)
    receipt = await job.resume(command)
    record = await job.read(receipt.analysis_id)
    assert record.receipt.delivery == "complete"
    unchanged, retry = record.claim.continuation.decisions
    assert unchanged.reason == "verified" and retry.reason == "prior_unverified"
    assert [a.step_number for a in record.attempts] == [2, 3, 4]
    assert (await job.read()).receipt.delivery == "partial"
    with pytest.raises(StoreError, match="operation_key_conflict"):
        await job.resume(command.model_copy(update={"previous_analysis_id": uuid4()}))


async def test_only_new_question_version_can_be_continued(job, next_snapshot):
    await job.run()
    previous = await job.read()
    command = next_snapshot(previous, advance=False)
    with pytest.raises(StoreError, match="memory_batch_continuation_scope"):
        await job.resume(command)
    with pytest.raises(StoreError, match="memory_batch_not_found"):
        await job.resume(command.model_copy(update={"previous_analysis_id": uuid4()}))
    assert job.gateway.complete.await_count == 4
    assert len(job.rows) == 10


async def test_no_new_candidate_without_fresh_synthesis(job, next_snapshot):
    await job.run()
    cmd = next_snapshot(await job.read())
    job.actions[3] = {}
    receipt = await job.resume(cmd)
    record = await job.read(receipt.analysis_id)
    assert receipt.delivery == "partial" and len(record.attempts) == 2
    assert (
        record.questions[0].answer is None and record.questions[1].status == "candidate"
    )
    assert (await job.read()).questions[0].answer is not None


async def test_late_previous_analysis_requires_all_packets_again(job, next_snapshot):
    job.fresh.side_effect = [True] * 5 + [False]
    await job.run()
    base = await job.read()
    job.fresh.side_effect = None
    receipt = await job.resume(next_snapshot(base))
    record = await job.read(receipt.analysis_id)
    assert len(record.attempts) == 4
    assert all(
        d.reason == "prior_unverified" and d.reuse is None
        for d in record.claim.continuation.decisions
    )


async def test_damaged_reuse_binding_is_rejected_on_read(job, next_snapshot):
    await job.run()
    receipt = await job.resume(next_snapshot(await job.read()))
    row = next(r for r in job.rows if r["id"] == receipt.analysis_id)
    content = row["content_json"]
    content["continuation"]["decisions"][0]["reuse"]["source_response_id"] = str(
        uuid4()
    )
    row.update(sha256=digest(content), size_bytes=len(encoded(content)))
    with pytest.raises(StoreError, match="memory_batch_invalid"):
        await job.read(receipt.analysis_id)
