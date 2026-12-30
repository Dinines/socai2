"""Keep unknown attempts and late answers queryable without adopting or resending."""

import asyncio
import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from app.socai2 import investigation_alert_reference as references
from app.socai2 import investigation_answers as analysis
from app.socai2.baseline_contracts import Actor
from app.socai2.baseline_store import StoreError, digest, encoded
from app.socai2.case_service import CaseService
from app.socai2.investigation_answer_contracts import (
    MemoryAnalysisRequest,
    MemoryFollowupRequest,
)
from test_socai2_case_material_mirrors import profile as profile  # noqa: PLC0414
from test_socai2_investigation_answers import context as context  # noqa: PLC0414
from test_socai2_investigation_answers import submission as submission  # noqa: PLC0414
from test_socai2_investigation_catalog import frozen as frozen  # noqa: PLC0414
from test_socai2_investigation_context_history import (
    history as history,  # noqa: PLC0414
)
from test_socai2_investigation_followup import parent as parent  # noqa: PLC0414
from test_socai2_investigation_followup import patch_for


async def test_history_must_remain_bound_per_question(context, history, monkeypatch):
    store = SimpleNamespace(tenant_id=history.tenant, db=history)
    first, second = context.packets[0].view["history"]
    assert first["question"] != second["question"]
    assert await analysis.current_history(store, context)
    changed = context.model_copy(deep=True)
    changed.sources[first["ref"]]["bound_question_id"] = str(uuid4())
    assert not await analysis.current_history(store, changed, first["question"])
    assert await analysis.current_history(store, changed, second["question"])
    assert not await analysis.current_history(store, context.model_copy(update={"case_id": uuid4()}))
    assert not await analysis.current_history(SimpleNamespace(tenant_id=uuid4()), context)
    history.document["available"] = False
    assert not await analysis.current_history(store, context)
    history.document["available"] = True
    monkeypatch.delenv(references.PROFILE)
    assert not await analysis.current_history(store, context)


@pytest.fixture
def job(context, history, submission, monkeypatch):
    tenant = history.tenant
    actor = Actor(name=uuid4().hex, user_id=context.actor_id)
    command = MemoryAnalysisRequest(
        operation_key=uuid4(), prepared_artifact_id=context.artifact_id
    )
    now = datetime.now(UTC)
    store = SimpleNamespace(
        tenant_id=tenant, db=history,
        case=AsyncMock(
            return_value={
                "scope_revision": context.scope_revision,
                "handling_status": "open",
            }
        ),
        now=AsyncMock(return_value=now),
        receipt=AsyncMock(return_value=None),
        event=AsyncMock(),
        one=AsyncMock(return_value=None),
        where=lambda table, *args: args,
        read_context_record=AsyncMock(
            return_value=(context.context_artifact_id, history.context)
        ),
        save_input_artifact=AsyncMock(),
    )
    service = CaseService(None)
    service.actor = AsyncMock()

    @asynccontextmanager
    async def transaction(tenant_id, *, readonly=False):
        assert tenant_id == tenant
        yield store

    service.transaction = transaction
    wire = {"model": uuid4().hex}
    request = {
        "deadline_at": (now + timedelta(minutes=1)).isoformat(),
        "wire": wire,
        "measurement": {"body_sha256": digest(wire)},
    }
    prepare = AsyncMock(return_value=(None, request))
    dispatch = AsyncMock(
        return_value={
            "execution": "returned",
            "error": None,
            "finish_reason": "stop",
            "content": json.dumps({"answers": submission[1]}),
        }
    )
    fresh = AsyncMock(return_value=True)
    for name, value in {
        "read_context": AsyncMock(return_value=context),
        "read_memory": AsyncMock(return_value=context),
        "current_materials_match": fresh,
        "prepare_call": prepare,
        "execute_call": dispatch,
    }.items():
        monkeypatch.setattr(analysis, name, value)

    async def run():
        return await service.analyze_investigation_context(
            tenant, context.case_id, command, actor=actor
        )

    async def supplement(parent_id):
        return await service.supplement_investigation_analysis(
            tenant,
            context.case_id,
            MemoryFollowupRequest(operation_key=uuid4(), analysis_id=parent_id),
            actor=actor,
        )

    def saved():
        rows = []
        for call in store.save_input_artifact.await_args_list:
            case_id, run_id, _, payload = call.args
            assert case_id == context.case_id and run_id is None
            rows.append(
                {
                    "material_state": "complete",
                    "blob_ref": None,
                    "content_json": payload,
                    "size_bytes": len(encoded(payload)),
                    "sha256": digest(payload),
                    "captured_at": call.kwargs["captured_at"],
                    "created_by": call.kwargs["actor_id"],
                }
            )
        return rows

    async def read(identity, rows):
        store.one.side_effect = rows
        return await service.read_investigation_analysis(
            tenant, context.case_id, identity
        )

    return SimpleNamespace(
        run=run,
        supplement=supplement,
        store=store,
        dispatch=dispatch,
        prepare=prepare,
        fresh=fresh,
        saved=saved,
        read=read,
    )


@pytest.mark.parametrize("when", ["before_meter", "before_claim"])
async def test_superseded_snapshot_cannot_be_sent(job, when):
    job.fresh.side_effect = [False] if when == "before_meter" else [True, False]
    with pytest.raises(StoreError, match="memory_context_changed"):
        await job.run()
    job.dispatch.assert_not_awaited()
    job.store.save_input_artifact.assert_not_awaited()
    job.store.event.assert_not_awaited()


async def test_late_reply_keeps_review_and_response_as_history(job):
    job.fresh.side_effect = [True, True, False]
    receipt = await job.run()
    assert (receipt.execution, receipt.delivery, receipt.freshness) == (
        "returned",
        "complete",
        "stale",
    )
    record = await job.read(receipt.analysis_id, job.saved())
    assert record.receipt == receipt and record.response == job.dispatch.return_value
    assert len(record.questions) == receipt.candidate_count == 2
    assert job.store.event.await_count == 1
    rows = job.saved()
    rows[1]["content_json"]["response"]["content"] = ""
    with pytest.raises(StoreError, match="memory_analysis_invalid"):
        await job.read(receipt.analysis_id, rows)


async def test_interrupted_call_leaves_claim_and_replay_is_read_only(job):
    job.dispatch.side_effect = asyncio.CancelledError
    with pytest.raises(asyncio.CancelledError):
        await job.run()
    assert len(job.saved()) == 1
    job.store.receipt.return_value = job.store.event.await_args.args[4]
    job.store.one.side_effect = job.saved() + [None, None]
    receipt = await job.run()
    assert receipt.execution == "unknown" and receipt.delivery == "none"
    job.prepare.assert_awaited_once()
    job.dispatch.assert_awaited_once()
    job.store.save_input_artifact.assert_awaited_once()


async def test_one_immutable_packet_cannot_be_dispatched_under_new_key(job):
    job.store.one.return_value = {"id": uuid4()}
    with pytest.raises(StoreError, match="memory_analysis_already_claimed"):
        await job.run()
    job.prepare.assert_not_awaited()
    job.dispatch.assert_not_awaited()


@pytest.mark.parametrize(
    "mode,coverage",
    [("batched", "complete"), ("single", "partial"), ("blocked", "partial")],
)
async def test_only_complete_single_packet_is_eligible(job, context, mode, coverage):
    analysis.read_context.return_value = context.model_copy(
        update={"mode": mode, "coverage": coverage}
    )
    with pytest.raises(StoreError, match="memory_analysis_complete_packet_required"):
        await job.run()
    job.prepare.assert_not_awaited()
    job.dispatch.assert_not_awaited()


async def test_supplement_arriving_after_change_stays_separate(
    job, context, parent, monkeypatch
):
    monkeypatch.setattr(analysis, "read_analysis", AsyncMock(return_value=parent))
    *_, targets = analysis.prepare_followup(context, parent)
    job.dispatch.return_value["content"] = json.dumps(patch_for(targets))
    job.fresh.side_effect = [True, True, False]
    parent_id = parent.receipt.analysis_id
    receipt = await job.supplement(parent_id)
    job.dispatch.assert_awaited_once()
    assert job.prepare.await_args.kwargs["parent"] == parent
    assert receipt.freshness == "stale" and receipt.analysis_id != parent_id
    record = await job.read(receipt.analysis_id, job.saved())
    assert record.parent_analysis_id == parent_id
    assert record.request["followup_targets"] == targets
    assert record.questions[1] == parent.questions[1]
    assert record.questions[0].status == "candidate"
    assert parent.questions[0].status == "rejected"
    assert len(record.changes) == 2
    assert all(change.status == "checked" for change in record.changes)


async def test_failed_supplement_does_not_replace_or_seed_an_answer(
    job, parent, monkeypatch
):
    monkeypatch.setattr(analysis, "read_analysis", AsyncMock(return_value=parent))
    job.dispatch.return_value["error"] = "model_response_error"
    receipt = await job.supplement(parent.receipt.analysis_id)
    record = await job.read(receipt.analysis_id, job.saved())
    assert record.questions == parent.questions and not record.changes
    assert record.issues == ["model_response_error"]
    assert record.receipt.delivery == "partial"
    assert record.parent_analysis_id == parent.receipt.analysis_id
