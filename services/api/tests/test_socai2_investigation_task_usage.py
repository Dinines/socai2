"""Check the three Case usage projections against the same saved attempts."""

from collections import Counter
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
import test_socai2_investigation_task_execution as execution
from app.socai2 import case_investigations as history
from app.socai2 import case_reader as detail
from app.socai2 import investigation_task_run
from app.socai2.baseline_delivery import BaselineDelivery
from investigation_http.case_investigation_contracts import CaseInvestigationUsage
from sqlalchemy import literal, select

prepared = execution.prepared
profile, frozen, run = execution.profile, execution.frozen, execution.run
linked, goal, setup = execution.linked, execution.goal, execution.setup
loaded, application = execution.loaded, execution.application
selected_policy, worker = execution.selected_policy, execution.worker


async def read_usage(app):
    """Only supply directory rows. The task decision and receipts use the original store."""
    store = app.store
    tenant, case, run_id = store.tenant_id, store.case_id, store.current.run_id
    now = await store.now()
    row = {
        "id": run_id,
        "case_id": case,
        "kind": "baseline",
        "started_at": now,
        "ended_at": now,
        "requested_at": now,
        "scope_updated_at": now,
        "input_member_count": None,
    }
    steps = [
        *store.steps,
        {"kind": "tool", "state": "completed"},
        {"kind": "tool", "state": "planned"},
        {"kind": "model", "state": "skipped"},
        {"kind": "model", "state": "planned"},
    ]
    counts = [
        {"kind": k, "state": s, "n": n, "last_recorded_at": now}
        for (k, s), n in Counter(
            (step["kind"], step["state"]) for step in steps
        ).items()
    ]
    models = [dict(s, run_id=run_id) for s in store.steps if s["kind"] == "model"]
    runs = select(
        detail.R, literal(None).label("input_ids"), literal(False).label("overlap")
    ).cte()
    ref = {
        "subject_type": "case",
        "subject_id": case,
        "run_id": run_id,
        "run_kind": "baseline",
        "result_refs": [],
    }
    scope = SimpleNamespace(
        store=store,
        case_id=case,
        runs=runs,
        investigation_count=AsyncMock(return_value=1),
        investigation_refs=AsyncMock(return_value={run_id: ref}),
        limitations=AsyncMock(return_value=[]),
    )

    @asynccontextmanager
    async def snapshot(tenant_id, *, readonly):
        assert readonly and tenant_id == tenant
        yield store

    @asynccontextmanager
    async def directory(tenant_id, case_id):
        assert (tenant_id, case_id) == (tenant, case)
        yield scope

    execute, one = store.db.execute, store.one

    async def rows(query):
        source = query.get_final_froms()[0]
        if source is detail.RES:
            return SimpleNamespace(scalars=list)
        if source is runs:
            return SimpleNamespace(mappings=lambda: SimpleNamespace(all=lambda: [row]))
        if source is history.S:
            if "usage" in query.selected_columns:
                return SimpleNamespace(mappings=lambda: models)
            return SimpleNamespace(
                tuples=lambda: SimpleNamespace(all=lambda: [(run_id, 2)])
            )
        return await execute(query)

    async def lookup(query):
        if query.get_final_froms()[0] in (runs, detail.R):
            return row
        return await one(query)

    cards = history.CaseInvestigationService(app.service.sessions)
    before = (len(store.events), len(store.artifacts), app.gateway.complete.await_count)
    assert app.service.task_memory is None
    with pytest.MonkeyPatch.context() as patch:
        patch.delenv("SOCAI2_INVESTIGATION_MEMORY_PROFILE", raising=False)
        patch.setattr(app.service, "transaction", snapshot)
        patch.setattr(cards, "scope", directory)
        patch.setattr(store.db, "execute", rows)
        patch.setattr(store, "one", lookup)
        patch.setattr(detail.CaseReader, "count", AsyncMock(return_value=0))
        patch.setattr(
            detail.CaseReader,
            "rows",
            AsyncMock(side_effect=[[], steps, counts, [], [], []]),
        )
        patch.setattr(detail.CaseReader, "eligibility", AsyncMock(return_value=None))
        patch.setattr(
            detail.CaseReader, "execution_summary", AsyncMock(return_value=None)
        )
        patch.setattr(detail, "project_comparison", AsyncMock(return_value=None))
        patch.setattr(history, "saved_previews", AsyncMock(return_value={}))
        result = await app.service.read_run(tenant, case, run_id)
        page = await cards.read(tenant, case, limit=1, cursor=None)
        fixed = await cards.lookup(tenant, case, run_id)
    assert (
        len(store.events),
        len(store.artifacts),
        app.gateway.complete.await_count,
    ) == before
    assert result["steps"] == steps and not result["steps_truncated"]
    assert len(result["steps"]) == len(store.steps) + 4
    assert result["tool_calls"] == 1
    (card,) = page["items"]
    assert fixed["item"] == card and card["tool_record_count"] == 2
    usage = result["usage"]
    assert CaseInvestigationUsage.model_validate(card["usage"]).model_dump() == {
        key: usage[key] for key in history.USAGE_FIELDS
    }
    return usage


async def check_delivery(app, worker, result):
    store = app.store
    baseline = [s for s in store.steps if s["kind"] == "model"]
    delivery = await BaselineDelivery(worker.service).model_usage(
        store, store.case_id, store.current.run_id, baseline
    )
    usage = await read_usage(app)
    assert (
        usage["model_calls"]
        == delivery["model_calls"]
        == len(baseline) + len(result.calls)
    )
    assert (
        usage["total_tokens"] == usage["known_total_tokens"] == delivery["total_tokens"]
    )
    assert usage["unknown_token_calls"] == 0
    assert usage["unpriced_model_calls"] == usage["model_calls"]


async def test_readers_count_each_opening_and_check_attempt_once(application, worker):
    store = application.store
    first = await execution.execute(application, worker)
    assert first.candidate_source.kind == "single"
    await check_delivery(application, worker, first)
    await prepared.confirm(application, first)
    target = store.runs.target
    store.task(target)
    target.context.questions[1] = target.context.questions[1].model_copy(
        update={"id": store.runs.original.context.questions[0].id}
    )
    for item in store.runs.state.inflows:
        state = await application.service.read_investigation_memory(
            store.tenant_id, store.case_id
        )
        await prepared.memory._save_change(
            store, uuid4(), prepared.prepare_inflow(state, item)
        )
    second = await execution.execute(application, worker)
    assert second.decision.binding.selection == "pending" and second.calls
    await check_delivery(application, worker, second)


async def test_readers_count_periodic_candidate_once(application, worker, monkeypatch):
    await execution.pending_case(application, worker)
    task = await execution.scan(application, worker, monkeypatch)
    result = await execution.execute(application, worker, task=task)
    assert result.decision.service_origin and result.candidate_source
    await check_delivery(application, worker, result)


async def test_readers_count_each_batch_request_once(application, worker):
    for row in application.store.current.rows:
        row["ocsf_json"]["process"]["name"] = uuid4().hex * 75
    result = await execution.execute(application, worker, slots=3)
    assert len(result.calls) == 3
    await check_delivery(application, worker, result)


async def test_history_charges_only_the_owning_baseline_in_a_mixed_page(
    application, monkeypatch
):
    store = application.store
    scope = SimpleNamespace(store=store, case_id=store.case_id)
    run_id = store.current.run_id
    refs = {
        run_id: {
            "subject_type": "case",
            "subject_id": scope.case_id,
            "run_kind": "baseline",
        }
    }
    for subject, kind in (("alert", "alert_basic"), ("incident", "incident_diagnosis")):
        refs[uuid4()] = {
            "subject_type": subject,
            "subject_id": uuid4(),
            "run_kind": kind,
        }
    row = {
        "kind": "model",
        "state": "completed",
        "usage": {"usage_state": "reported", "total_tokens": 1},
    }
    models = [{**row, "run_id": key} for key in refs]
    monkeypatch.setattr(
        store.db,
        "execute",
        AsyncMock(
            side_effect=[
                SimpleNamespace(tuples=lambda: SimpleNamespace(all=list)),
                SimpleNamespace(mappings=lambda: models),
            ]
        ),
    )
    charges = AsyncMock(return_value=[row])
    monkeypatch.setattr(investigation_task_run, "task_charges", charges)
    _, usage = await history.measurements(scope, refs)
    charges.assert_awaited_once_with(store, scope.case_id, run_id)
    for key in refs:
        assert usage[key]["model_calls"] == (2 if key == run_id else 1)


async def test_unbound_and_independent_post_completion_calls_stay_outside_run(
    application,
):
    store = application.store
    expected = detail.usage_totals(store.steps, len(store.steps))
    assert await read_usage(application) == expected
    await prepared.opening.ensure_opening(store, store.case_id, store.current.run_id)
    explicit = await application.handler.run(*store.locator)
    assert explicit.calls and explicit.decision.final_reservation is None
    assert await read_usage(application) == expected


async def test_unknown_usage_keeps_subtotal_and_no_assumed_price(
    application, monkeypatch
):
    store = application.store
    known = detail.usage_totals(store.steps, len(store.steps))
    monkeypatch.setattr(
        investigation_task_run,
        "task_charges",
        AsyncMock(
            return_value=[
                {
                    "kind": "model",
                    "state": "unknown",
                    "usage": None,
                    "reserved_tokens": 999,
                }
            ]
        ),
    )
    usage = await read_usage(application)
    assert usage["model_calls"] == known["model_calls"] + 1
    assert usage["total_tokens"] is None and usage["unknown_token_calls"] == 1
    assert usage["known_total_tokens"] == known["known_total_tokens"]
    assert usage["unpriced_model_calls"] == known["unpriced_model_calls"] + 1
    assert (
        usage["costs_by_currency_and_price_version"]
        == known["costs_by_currency_and_price_version"]
    )
