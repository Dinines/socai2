"""Run the Case executor with in-memory persistence and a local gateway double."""

from contextlib import asynccontextmanager
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
import test_socai2_execution_contract as contract
import test_socai2_investigation_task_application as prepared
from app.socai2 import analysis_case_executor as cases
from app.socai2 import baseline_closing, baseline_evidence_tools
from app.socai2 import baseline_executor as baseline
from app.socai2 import case_update_scanner as scanner
from app.socai2.analysis_task_store import AnalysisTaskStore
from app.socai2.analysis_tasks import AnalysisTaskService
from app.socai2.baseline_contracts import Claim, Limits
from app.socai2.baseline_delivery import BaselineDelivery
from app.socai2.baseline_store import StoreError, digest, encoded
from app.socai2.case_allocation_policy import CaseAllocationPolicy
from app.socai2.investigation_periodic import REGISTERED, scan_key
from app.socai2.investigation_stage_report import StageReportRequest
from sqlalchemy.dialects import postgresql

profile, frozen, run = prepared.profile, prepared.frozen, prepared.run
linked, goal, setup = prepared.linked, prepared.goal, prepared.setup
loaded, application = prepared.loaded, prepared.application


@pytest.fixture(autouse=True)
def selected_policy(monkeypatch):
    monkeypatch.setattr(prepared.model, "POLICY", contract.POLICY)
    monkeypatch.setattr(
        CaseAllocationPolicy, "load", lambda: CaseAllocationPolicy(100, 100, 20, 100)
    )


def test_dispatcher_without_memory_profile_keeps_baseline_service(loaded, monkeypatch):
    monkeypatch.delenv("SOCAI2_INVESTIGATION_MEMORY_PROFILE")
    worker = cases.executors(contract.config(), SimpleNamespace(sessions=object()))[
        "case_investigation"
    ]
    assert type(worker.service) is cases.BaselineService


@pytest.fixture
def worker(application, monkeypatch):
    store = application.store
    # This substitute has no SQL input directory. The PG boundary and
    # withdrawal/replay outcomes are exercised in test_socai2_baseline_basis_pg.
    monkeypatch.setattr(store, "write_freshness", AsyncMock(return_value={"state": "current", "reasons": []}))
    # This worker replaces C3, C4 tools, graph creation and the entire C6
    # loader. Give its single-call stand-in a matching read-only estimate.
    from app.socai2 import case_final_preflight, investigation_task_budget

    async def ordinary(service, tenant, decision, gateway):
        assert not store.in_transaction and store.order[-1] == "C4.routing"
        return case_final_preflight._receipt(
            digest(str(decision.binding.run_id)), "single",
            bodies=[digest({})], charges=[store.policy.model.output_tokens["C6"]],
            seconds=store.policy.final_reserve_seconds,
        )

    async def binding(owner, case_id, run_id):
        return digest(str(run_id))

    monkeypatch.setattr(case_final_preflight, "before_questions", ordinary)
    monkeypatch.setattr(investigation_task_budget, "source_binding", binding)
    executor = cases.executors(
        contract.config(), SimpleNamespace(sessions=application.service.sessions)
    )["case_investigation"]
    assert executor.service.task_memory is not None
    executor.gateway_factory = lambda claim: application.gateway
    executor.lake_factory = lambda claim: object()
    monkeypatch.setattr(
        cases,
        "select_previous",
        AsyncMock(return_value={"comparison_result_id": None, "previous_run_id": None}),
    )
    monkeypatch.setattr(cases, "uuid4", lambda: store.current.run_id)
    monkeypatch.setattr(
        baseline_evidence_tools,
        "catalog",
        lambda *_: {"bindings": {}, "unsupported": []},
    )
    monkeypatch.setattr(baseline, "offered_bindings", lambda *_: (None, {}, []))
    monkeypatch.setattr(baseline.BaselineExecutor, "idle", AsyncMock())
    monkeypatch.setattr(
        baseline.BaselineExecutor,
        "locked",
        AsyncMock(side_effect=lambda *_: store.active),
    )

    @asynccontextmanager
    async def transaction(tenant_id, *, readonly=False):
        assert tenant_id == store.tenant_id and not store.in_transaction
        store.in_transaction = True
        try:
            yield store
        finally:
            store.in_transaction = False

    async def claim(case_id, run_id, request, **options):
        assert options["attempt_id"] == store.bound["attempt_id"]
        assert options["actor"].user_id == store.bound["submitted_by"]
        assert options["question_selection"] is None
        current = store.current
        current.context = current.context.model_copy(
            update={
                "case_input_profile": store.policy.case_io.identity,
                "update_context": {"business_view": {}},
            }
        )
        if options["continue_pending"]:
            current.context = await prepared.freeze_pending(
                store, case_id, current.context
            )
        store.order.append("C1")
        return Claim(
            case_id=case_id,
            run_id=run_id,
            newly_claimed=True,
            state="running",
            scope_revision=store.bound["scope_revision"],
            started_at=await store.now(),
            input_artifact_id=store.bound["manifest_id"],
        )

    async def execute(query):
        if "INSERT INTO socai2.memory_events" in str(query):
            return await store.execute(query)
        if query.is_insert or query.is_update:
            return None
        cols = query.selected_columns.keys()
        if cols == ["username"]:
            return SimpleNamespace(scalar_one_or_none=lambda: store.actor.name)
        if cols == ["id"]:
            return SimpleNamespace(scalar_one=lambda: store.bound["policy_artifact_id"])
        if cols == ["stage_code", "state"]:
            return SimpleNamespace(
                all=lambda: [
                    (s["stage_code"], s["state"])
                    for s in store.steps
                    if s["stage_code"] in ("C4.routing", "C6")
                ]
            )
        return await store.execute(query)

    one = store.one

    async def select(query):
        cols = query.selected_columns.keys()
        if query.get_final_froms()[0] is cases.T:
            return store.scan_task
        if "attempt_id" not in cols and "executor_version" in cols:
            return store.active
        if query.get_final_froms()[0] is baseline.S:
            return None if cols == ["id"] else {"output_artifact_id": uuid4()}
        return await one(query)

    async def record(owner, db, active, code, payload, refs):
        assert db.in_transaction
        key = uuid4()
        db.inputs[key] = {"content_json": payload, "sha256": digest(payload)}
        db.steps.append(
            {
                "stage_code": code,
                "kind": "stage",
                "state": "completed",
                "output_artifact_id": key,
            }
        )
        db.order.append(code)
        return key

    async def before_final(*args, **kwargs):
        assert not store.in_transaction
        store.order.append("C6")
        store.at_final = await application.handler.read(*store.locator)
        delivery = BaselineDelivery(executor.service)
        reason, reserve, limits, _ = await delivery._admission(
            store, store.active, "C6", {}
        )
        assert reason == "token_measurement_missing"
        assert limits == Limits.model_validate(store.bound["limits"])
        calls = store.at_final.calls
        earlier = [s for s in store.steps if s["kind"] == "model"]
        if store.at_final.decision:
            error = (
                "operation_key_conflict"
                if store.at_final.decision.service_origin
                else "analysis_run_outcome_mismatch"
            )
            with pytest.raises(StoreError, match=error):
                await application.handler.run(*store.locator)
        if store.at_final.decision and store.at_final.decision.final_reservation:
            decision = store.at_final.decision
            assert decision.limits == limits
            minimum = {
                k: reserve[k] for k in ("model_calls", "reserved_tokens", "seconds")
            }
            estimate = decision.final_preflight
            assert decision.final_reservation == (
                estimate.protect(minimum) if estimate and not estimate.reason else minimum
            )
            assert [s.step_id for s in decision.baseline] == [s["id"] for s in earlier]
        remaining = (
            limits.max_tokens - 16 * len(earlier) - sum(c.total_tokens for c in calls)
        )
        meter = {"context_fits": True, "reserved_total_tokens": remaining}
        assert (await delivery._admission(store, store.active, "C6", {}, meter))[
            0
        ] is None
        meter["reserved_total_tokens"] += 1
        assert (await delivery._admission(store, store.active, "C6", {}, meter))[
            0
        ] == "model_token_budget_insufficient"
        store.steps.append(store.final)
        usage = await delivery.model_usage(
            store, *args[1:], [s for s in store.steps if s["kind"] == "model"]
        )
        assert usage == {
            "model_calls": len(earlier) + 1 + len(calls),
            "total_tokens": 16 * (len(earlier) + 1) + 18 * len(calls),
            "usage_state": "reported",
        }
        store.active["state"] = "completed"

    store.claim = claim
    store.one = select
    store.db.execute = execute
    store.in_transaction = False
    monkeypatch.setattr(baseline.BaselineExecutor, "record", record)
    monkeypatch.setattr(
        baseline,
        "dispatch_followups",
        AsyncMock(
            side_effect=lambda *_args, **_kwargs: store.order.append("followups") or []
        ),
    )
    service = executor.service
    service.transaction = transaction
    service.enrich = AsyncMock()
    service.prepare_evidence = AsyncMock()
    service.analyze = AsyncMock(return_value={"state": "completed"})
    service.build_graph = AsyncMock(
        return_value={"artifact_id": uuid4(), "graph_artifact_id": str(uuid4())}
    )
    service.finalize = before_final
    return executor


async def execute(application, worker, *, slots=1, task=None):
    store = application.store
    store.order = []
    store.final = store.steps.pop()
    if slots == 3:
        # This packet plan fits only when C4 didn't need a model follow-up.
        store.steps.pop()
    policy = store.policy
    bound = store.bound
    if store.current is store.runs.target:
        bound.update(source="user", intent="check")
    if task:
        bound.update(
            source=task["source"],
            intent=task["intent"],
            request_payload=task["request_payload"],
            operation_key=task["operation_key"],
            request_hash=task["request_hash"],
            attempt_no=1,
            trigger="refresh",
        )
    who = task["submitted_by"] if task else store.actor.user_id
    bound.update(
        submitted_by=who,
        requested_by=who,
        executor_version=cases.FULL_EXECUTOR_VERSION,
        task_state="running",
        local_state="running",
        outcome=None,
        run_state="running",
    )
    bound["limits"]["max_model_calls"] = (
        len(store.steps) + slots + policy.model.final_reserved_calls
    )
    if slots == 1:
        bound["limits"]["deadline_at"] = (
            (await store.now()) + timedelta(seconds=policy.final_reserve_seconds + 20)
        ).isoformat()
    store.active = {
        "id": store.current.run_id,
        "state": "running",
        "case_id": store.case_id,
        **{
            k: bound[k]
            for k in ("input_artifact_id", "executor_version", "limits", "requested_by")
        },
    }
    task = task or {
        "id": store.locator[1],
        "subject_id": store.case_id,
        "tenant_id": store.tenant_id,
        **{
            k: bound[k] for k in ("source", "intent", "submitted_by", "request_payload")
        },
    }

    async def bind(db, run_id, **frozen):
        assert db.in_transaction and run_id == store.locator[-1]
        bound["input_digest"] = frozen["input_digest"]

    context = SimpleNamespace(
        task=task,
        attempt={"attempt_no": 1, "id": bound["attempt_id"]},
        operation_key=uuid4(),
        bind_in_transaction=AsyncMock(side_effect=bind),
    )
    before = application.gateway.complete.await_count
    outcome = await worker.execute(context, None)
    assert outcome.outcome == "completed"
    assert store.order == ["C1", "C1.executor", "followups", "C4.routing", "C6"]
    context.bind_in_transaction.assert_awaited_once()
    bound.update(
        task_state="completed",
        local_state="ended",
        outcome="completed",
        run_state="completed",
    )
    result = await application.handler.read(*store.locator)
    assert result == store.at_final
    assert application.gateway.complete.await_count == before + len(result.calls)
    if result.calls and slots == 1:
        assert 0 < application.gateway.complete.await_args.args[1] <= 20
    return result


async def pending_case(application, worker):
    store = application.store
    subject = (store.tenant_id, store.case_id)
    service = application.service
    first = await execute(application, worker)
    assert first.state == "returned", first.reason
    assert first.decision.binding.selection == "opening"
    assert first.candidate_source.kind == "single"
    assert await application.handler.run(*store.locator) == first
    assert application.gateway.complete.await_count == 1
    (question,) = (await service.read_investigation_memory(*subject)).questions
    assert question.current_answer is None
    recorded = await prepared.confirm(application, first)
    old = await service.read_investigation_memory(*subject, sequence=recorded.sequence)
    target = store.runs.target
    store.task(target)
    target.context.questions[1] = target.context.questions[1].model_copy(
        update={"id": question.question_key}
    )
    for item in store.runs.state.inflows:
        state = await service.read_investigation_memory(*subject)
        await prepared.save_inflow(store, state, item)
    pending = await service.read_investigation_memory(*subject)
    return first, old, pending


async def test_initial_and_ordinary_check_confirm_only_after_candidate(
    application, worker
):
    first, old, pending = await pending_case(application, worker)
    store, service = application.store, application.service
    subject = (store.tenant_id, store.case_id)
    target = store.runs.target
    question = old.questions[0]
    recorded = question.current_answer
    second = await execute(application, worker)
    assert second.state == "returned", second.reason
    assert second.decision.binding.selection == "pending"
    assert second.questions[0].question_id == question.question_id
    assert first.candidate_source != second.candidate_source
    assert await service.read_investigation_memory(*subject) == pending
    context = await service.read_investigation_context(
        *subject, second.context.artifact_id
    )
    view = context.packets[0].view
    assert view["questions"][0]["answer"]["role"] == "historical_judgment"
    assert (
        view["questions"][0]["answer"]["answer"]
        == old.questions[0].current_answer.answer
    )
    assert any(m.get("new_alert_pending") for m in view["materials"])
    revised = await prepared.confirm(application, second)
    current = await service.read_investigation_memory(
        *subject, sequence=revised.sequence
    )
    assert current.questions[0].current_answer.previous_sequence == recorded.sequence
    assert not current.questions[0].pending_inflow_sequences
    assert (
        await service.read_investigation_memory(*subject, sequence=recorded.sequence)
        == old
    )
    report = await service.prepare_investigation_stage_report(
        *subject,
        StageReportRequest(
            operation_key=uuid4(),
            run_id=target.run_id,
            context_artifact_id=target.artifact_id,
            expected_sequence=revised.sequence,
        ),
        actor=store.actor,
    )
    draft = await service.read_investigation_stage_report(*subject, report.report_id)
    assert draft.publication == "draft"
    assert draft.questions[0].answer == current.questions[0].current_answer
    assert application.gateway.complete.await_count == 2


@pytest.mark.parametrize("slots", [0, 2, 3])
async def test_c6_allowance_is_separate_from_packet_and_synthesis_calls(
    application, worker, slots
):
    if slots:
        for row in application.store.current.rows:
            row["ocsf_json"]["process"]["name"] = uuid4().hex * 75
    result = await execute(application, worker, slots=slots)
    if slots < 3:
        assert result.reason == "final_model_call_reserved"
        assert not result.calls
        application.gateway.complete.assert_not_awaited()
    else:
        assert result.state == "returned", result.reason
        assert len(result.calls) == 3
        assert result.candidate_source.kind == "batch"


@pytest.mark.parametrize("condition,reason", [
    ("capacity", "case_group_synthesis_too_large"),
    ("changed", "memory_context_changed"),
    ("tokens", "final_model_tokens_reserved"),
    ("time", "final_model_time_reserved"),
    ("grouped", "final_model_call_reserved"),
])
async def test_preflight_stops_before_first_question(application, worker, monkeypatch, condition, reason):
    from app.socai2 import case_final_preflight as final
    from app.socai2.investigation_task_budget import TaskDecision

    async def measure(service, tenant, decision, gateway):
        key = digest(str(decision.binding.run_id))
        if condition == "capacity":
            return final._receipt(key, "blocked", reason=reason)
        if condition == "changed":
            key = digest(str(uuid4()))
        grouped = condition == "grouped"
        count = 3 if grouped else 1
        held = decision.final_reservation
        tokens = (decision.limits.max_tokens - sum(charge.reported_tokens for charge in decision.baseline) - 1
                  if condition == "tokens" else held["reserved_tokens"] // count)
        seconds = held["seconds"] + (20 if condition == "time" else 0)
        return final._receipt(
            key, "grouped" if grouped else "single", charges=[tokens] * count, seconds=seconds,
            version="socai2.case-group-plan.v2" if grouped else None, bodies=[digest(i) for i in range(count)],
        )

    monkeypatch.setattr(final, "before_questions", measure)
    if condition == "grouped":
        for row in application.store.current.rows:
            row["ocsf_json"]["process"]["name"] = uuid4().hex * 75
    result = await execute(application, worker, slots=3 if condition == "grouped" else 1)
    assert result.reason == reason and not result.calls and result.decision.binding.questions
    application.gateway.complete.assert_not_awaited()
    legacy = result.decision.model_dump(mode="json")
    del legacy["final_preflight"]
    assert TaskDecision.model_validate(legacy).model_dump(mode="json", exclude_unset=True) == legacy


async def test_no_opening_preserves_whole_case_execution(
    application, worker, monkeypatch
):
    for module in (prepared.tasks, prepared.opening):
        monkeypatch.setattr(module, "read_opening", AsyncMock(return_value=None))
    from app.socai2 import case_final_preflight

    dry_run = AsyncMock()
    monkeypatch.setattr(case_final_preflight, "before_questions", dry_run)
    result = await execute(application, worker)
    dry_run.assert_not_awaited()
    assert result.decision.final_preflight is None
    assert result.reason == "memory_continuation_not_found"
    assert result.context is None
    application.gateway.complete.assert_not_awaited()


async def test_unknown_execution_stops_before_meter_while_unknown_usage_is_reserved(application):
    from app.socai2.investigation_task_budget import _charges

    store = application.store
    step = store.steps[0]
    args = (store, store.current.run_id, Limits.model_validate(store.bound["limits"]),
            store.snapshot, store.current.context)
    step["usage"] = None
    charges, reason, _ = await _charges(*args)
    assert not reason and charges[0].reported_tokens is None
    request = store.inputs[step["input_artifact_id"]]["content_json"]["payload"]
    assert charges[0].reserved_tokens == request["reserved_token_upper_bound"] > 0
    step["state"] = "unknown"
    charges, reason, _ = await _charges(*args)
    assert not charges and reason == "prior_model_execution_unknown"
    application.gateway.measure.assert_not_awaited()
    application.gateway.complete.assert_not_awaited()


async def test_whole_plan_protects_second_packet_before_first_send(application, worker):
    from app.socai2.baseline_capacity import final_reservation

    store = application.store
    for row in store.current.rows:
        row["ocsf_json"]["process"]["name"] = uuid4().hex * 75
    # This gateway reports Deep output plus 100 input tokens. The first and
    # second packet fit alone, but the full plan misses the budget by one.
    model = store.policy.model
    deep = model.output_tokens["Deep"]
    synthesis = model.final_reserved_input_tokens + deep + model.tokenizer["safety_tokens"]
    prior = store.steps[0]["usage"]["total_tokens"]
    held = final_reservation(None, store.current.context)["reserved_tokens"]
    store.bound["limits"]["max_tokens"] = prior + held + synthesis + 2 * (deep + 100) - 1
    result = await execute(application, worker, slots=3)
    assert result.state == "not_sent" and not result.calls
    assert result.reason.startswith("final_model_tokens_reserved")
    assert result.questions and not result.candidate_source
    application.gateway.complete.assert_not_awaited()


async def scan(application, worker, monkeypatch, *, generic=False, unchanged=False):
    """Use the scanner and INSERT conflict handling with a local SQL double."""
    store = application.store
    now, operation_key = await store.now(), uuid4()
    before = application.gateway.complete.await_count
    store.scan_task = None
    material = cases.Material(digest({}), {})
    state = {"last_completed_attempt_id": uuid4(), "automatic_stop_reason": None}
    policy = SimpleNamespace(
        case_check_interval_seconds=60, retry_limit=0, retry_delay_seconds=1
    )
    worker.task_service = tasks = AnalysisTaskService(object(), policy)

    async def database(query):
        if query.is_select:
            if query.selected_columns.keys() == ["operation_id", "actor", "receipt"]:
                # This scenario has material changes but no registered War Room first check.
                return SimpleNamespace(mappings=list)
            assert query.selected_columns.keys() == ["subject_id"]
            return SimpleNamespace(scalars=lambda: [store.case_id])
        assert query.table is cases.S

    async def one(query):
        if query.is_insert:
            assert (
                store.in_transaction and query.table is cases.T and not store.scan_task
            )
            store.scan_task = query.compile(dialect=postgresql.dialect()).params
            return store.scan_task
        table = query.get_final_froms()[0]
        if table is cases.T:
            return store.scan_task
        if table is cases.S:
            return state
        if table is cases.A:
            return {"input_digest": material.digest if unchanged else digest(None)}
        assert query.selected_columns.keys() == ["alert_id"]
        return {"alert_id": next(iter(await store.members(store.case_id)))}

    async def register(case_id, key, actor, action, detail, targets):
        assert store.in_transaction and action == REGISTERED
        assert key == scan_key(store.scan_task["id"])
        assert actor == cases.AutomaticCaseActor().snapshot()
        await store.event(case_id, key, actor, action, detail, targets)

    @asynccontextmanager
    async def transaction(tenant_id, *, readonly=False):
        async with worker.service.transaction(tenant_id, readonly=readonly):
            db = AnalysisTaskStore(SimpleNamespace(execute=database), tenant_id, policy)
            db.now, db.one, db.event = store.now, one, register
            db.subject = AsyncMock(return_value={"id": store.case_id, "handling_status": "open"})
            db.automatic_status = AsyncMock(
                return_value={"next_check_at": now, "ineligible_reason": None}
            )
            yield db

    # This double owns registration only. The real inbox, claims and
    # execution recovery are exercised against PG in test_socai2_changes_pg.
    from app.socai2 import change_stream

    monkeypatch.setattr(change_stream, "_candidates", AsyncMock(return_value=[store.case_id]))
    monkeypatch.setattr(change_stream, "_reserve", AsyncMock(return_value=(True, {})))
    monkeypatch.setattr(change_stream, "unresolved_execution", AsyncMock(return_value=False))
    monkeypatch.setattr(change_stream, "link_pending", AsyncMock())
    tasks.transaction = transaction
    monkeypatch.setattr(scanner, "refresh_current", AsyncMock(return_value=[]))
    monkeypatch.setattr(scanner, "uuid4", lambda: operation_key)
    worker.load_in_store = AsyncMock(return_value=material)
    if generic:
        await tasks.submit(
            store.tenant_id,
            subject_id=store.case_id,
            kind="case_investigation",
            operation_key=operation_key,
            intent="check",
            source="periodic",
        )
    counts = await worker.check_updates(store.tenant_id, now)
    assert counts["checked"] == 1 and counts["submitted"] == int(
        not generic and not unchanged
    )
    assert application.gateway.complete.await_count == before
    if unchanged:
        assert store.scan_task is None
        return
    task = store.scan_task
    marker = await store.receipt(store.case_id, scan_key(task["id"]), REGISTERED)
    assert (marker is None) == generic
    bound = store.bindings.pop(store.locator)
    store.locator = (store.case_id, task["id"], store.current.run_id)
    store.bindings[store.locator] = bound
    store.db.begin_nested = AsyncMock(return_value=SimpleNamespace(commit=AsyncMock()))
    worker.compare_context = AsyncMock(return_value=(material, None))
    return task


async def test_generic_periodic_submission_cannot_acquire_scanner_proof(
    application, worker, monkeypatch
):
    await pending_case(application, worker)
    task = await scan(application, worker, monkeypatch, generic=True)
    result = await execute(application, worker, task=task)
    assert result.state == "not_started"
    assert application.gateway.complete.await_count == 1


async def test_unchanged_scan_creates_no_task(application, worker, monkeypatch):
    await scan(application, worker, monkeypatch, unchanged=True)
    application.gateway.complete.assert_not_awaited()


async def test_periodic_proof_rechecked_at_routing_commit(
    application, worker, monkeypatch
):
    await pending_case(application, worker)
    task = await scan(application, worker, monkeypatch)
    store = application.store

    async def replace_key(*args):
        store.bound["operation_key"] = uuid4()
        return {"artifact_id": uuid4(), "graph_artifact_id": str(uuid4())}

    worker.service.build_graph.side_effect = replace_key
    monkeypatch.setattr(baseline_closing, "interrupted", AsyncMock())
    with pytest.raises(StoreError, match="analysis_attempt_subject_mismatch"):
        await execute(application, worker, task=task)
    assert store.order[-1] == "C4.routing"
    assert (await application.handler.read(*store.locator)).state == "not_started"
    assert application.gateway.complete.await_count == 1


async def test_periodic_without_pending_never_selects_opening(
    application, worker, monkeypatch
):
    store = application.store
    await prepared.opening.ensure_opening(store, store.case_id, store.current.run_id)
    subject = (store.tenant_id, store.case_id)
    before = await application.service.read_investigation_memory(*subject)
    task = await scan(application, worker, monkeypatch)
    result = await execute(application, worker, task=task)
    assert result.decision.binding.selection == "none"
    assert result.reason == "memory_continuation_not_found"
    assert result.context is None and not result.calls
    assert await application.service.read_investigation_memory(*subject) == before
    application.gateway.complete.assert_not_awaited()


@pytest.mark.parametrize("slots", [0, 1, 3])
async def test_periodic_rechecks_only_pending_then_waits_for_user(
    application, worker, monkeypatch, slots
):
    first, old, pending = await pending_case(application, worker)
    store, service = application.store, application.service
    subject = (store.tenant_id, store.case_id)
    assert "service_origin" not in first.decision.model_dump(mode="json")
    assert (
        "service_origin"
        not in store.artifacts[first.context.artifact_id]["content_json"]
    )
    if slots == 3:
        # Split only the arriving materials. Earlier evidence stays frozen.
        for row in store.current.rows[len(store.runs.original.rows) :]:
            row["ocsf_json"]["process"]["name"] = uuid4().hex * 42
    task = await scan(application, worker, monkeypatch)

    async def gateway(wire, timeout):
        assert not store.in_transaction and store.order[-1] == "C4.routing"
        body = encoded(wire)
        assert b"service_origin" not in body and str(task["id"]).encode() not in body
        return await store.reply(wire, timeout)

    application.gateway.complete.side_effect = gateway
    result = await execute(application, worker, task=task, slots=slots)
    bound, origin = result.decision.binding, result.decision.service_origin
    assert origin.registration.actor == cases.AutomaticCaseActor().snapshot()
    assert origin.registration.task_id == task["id"] == bound.task_id
    assert origin.attempt_id == bound.attempt_id and origin.run_id == bound.run_id
    assert result.decision.actor_id is result.decision.submitted_by is None
    assert bound.selection == "pending" and bound.questions[0].pending_inflow_sequences
    assert bound.questions[0].question_id == old.questions[0].question_id
    assert await service.read_investigation_memory(*subject) == pending
    paused = await service.read_investigation_war_room(*subject)
    question = paused.questions[0]
    assert question.before.answer == old.questions[0].current_answer.answer
    assert question.previous_answer_sequence == old.sequence
    assert question.current.status == "needs_review" and question.current.answer is None
    if not slots:
        assert result.reason == "final_model_call_reserved" and not result.calls
        assert result.context is None and result.candidate_source is None
        return
    assert result.state == "returned", result.reason
    assert result.context.mode == ("batched" if slots == 3 else "single")
    assert len(result.calls) == slots, result.issues
    source = result.candidate_source
    assert source.kind == ("batch" if slots == 3 else "single")
    context = await service.read_investigation_context(
        *subject, result.context.artifact_id
    )
    assert context.service_origin == origin and context.actor_id is None
    assert (
        context.packets[0].view["questions"][0]["answer"]["role"]
        == "historical_judgment"
    )
    for key in (context.artifact_id, source.analysis_id):
        artifact = store.artifacts[key]
        assert artifact["created_by"] is None
        assert artifact["content_json"]["service_origin"] == origin.model_dump(
            mode="json"
        )
    with pytest.raises(StoreError, match="operation_key_conflict"):
        await application.handler.run(*store.locator)
    with pytest.raises(StoreError, match="case_actor_not_in_tenant"):
        await worker.service.run_investigation_task_memory(
            store.tenant_id, *store.locator, actor=cases.AutomaticCaseActor()
        )
    runtime = worker.service.task_memory
    with pytest.raises(StoreError, match="case_actor_not_in_tenant"):
        await service.prepare_investigation_context(
            *subject,
            result.decision.request(),
            actor=cases.AutomaticCaseActor(),
            profile_path=runtime.profile,
            workflow=runtime.workflow,
        )
    with pytest.raises(StoreError, match="case_actor_not_in_tenant"):
        await service.write_investigation_memory(
            *subject,
            prepared.ConfirmCandidate(
                operation_key=uuid4(),
                question_id=question.question_id,
                source=source,
                expected_version=question.current.version,
                reason=uuid4().hex,
            ),
            actor=cases.AutomaticCaseActor(),
        )
    # A service claim carrying a user creator cannot be used by either reviewer.
    with monkeypatch.context() as changed:
        changed.setitem(
            store.artifacts[source.analysis_id], "created_by", store.actor.user_id
        )
        with pytest.raises(StoreError, match="memory_candidate_invalid"):
            await service.read_investigation_candidate(
                *subject, source, question.question_id
            )
    revised = await prepared.confirm(
        application,
        result,
        finding="unrelated" if source.kind == "batch" else "counter",
    )
    room = await service.read_investigation_war_room(*subject)
    assert room.questions[0].current.answer_sequence == revised.sequence
    assert room.questions[0].previous_answer_sequence == old.sequence
    assert room.changes[-1].actor_id == store.actor.user_id
    assert (
        await service.read_investigation_war_room(*subject, sequence=pending.sequence)
        == paused
    )
    assert (
        await service.read_investigation_memory(*subject, sequence=old.sequence) == old
    )
    assert await application.handler.read(*store.locator) == result
    assert application.gateway.complete.await_count == 1 + slots

    # Removing the scanner receipt must also invalidate direct candidate reads.
    store.events.pop((store.case_id, scan_key(task["id"]), REGISTERED))
    with pytest.raises(StoreError, match="analysis_attempt_subject_mismatch"):
        await application.handler.read(*store.locator)
    with pytest.raises(StoreError, match="memory_candidate_invalid"):
        await service.read_investigation_candidate(
            *subject, source, question.question_id
        )
