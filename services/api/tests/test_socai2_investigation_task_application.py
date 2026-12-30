"""Drive the internal application with a local store and a boundary-only model double."""

import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4, uuid5

import pytest
import test_socai2_investigation_answer_gateway as model
import test_socai2_investigation_task_memory as fixtures
from app.db import case_database
from app.socai2 import investigation_answer_gateway as gateway
from app.socai2 import investigation_memory_store as memory
from app.socai2 import investigation_opening as opening
from app.socai2 import investigation_task_memory as tasks
from app.socai2.baseline_context import reference
from app.socai2.baseline_contracts import Actor, Limits
from app.socai2.baseline_store import BaselineStore, StoreError, digest, encoded
from app.socai2.case_execution_input import CaseExecutionPolicy, prepare
from app.socai2.case_opening_goal import SCHEMA as OPENING_SCHEMA
from app.socai2.case_service import CaseService
from app.socai2.investigation_answer_contracts import (
    REQUEST_SCHEMA,
    MemoryAnalysisRequest,
)
from app.socai2.investigation_batch_contracts import CLAIM_SCHEMA, BatchClaim
from app.socai2.investigation_batch_contracts import REQUEST_SCHEMA as BATCH_REQUEST
from app.socai2.investigation_context_contracts import ContextProfile
from app.socai2.investigation_continuations import freeze_pending
from app.socai2.investigation_memory import prepare_inflow
from app.socai2.investigation_memory_contracts import (
    CandidateMemberCheck,
    ConfirmCandidate,
)
from app.socai2.investigation_stage_report import StageReportRequest
from app.socai2.investigation_task_application import InvestigationTaskMemory
from app.socai2.runtime_policy import active_policy
from sqlalchemy.dialects import postgresql
from test_socai2_investigation_answers import candidate
from test_socai2_investigation_batch_projection import response_for

profile, frozen, run = fixtures.profile, fixtures.frozen, fixtures.run
linked, goal, setup = fixtures.linked, fixtures.goal, model.setup


class TaskStore(BaselineStore):
    """Only the rows at the SQL boundary are substituted; artifacts round-trip as JSON."""

    def __init__(self, runs, policy):
        super().__init__(
            SimpleNamespace(execute=self.execute, stream=self.stream), uuid4()
        )
        self.runs, self.policy = runs, policy
        self.actor = Actor(user_id=uuid4(), name=uuid4().hex)
        self.case_id = runs.state.case_id
        self.events, self.artifacts = {}, {}
        self.journal, self.activities = {}, {}
        self.bindings, self.policies = {}, {}
        self.read_context_record = runs.read_context_record
        self.read_material = runs.read_material
        self.current = runs.original

    def task(self, run, *, calls=None, tokens=None):
        self.current = run
        task_id, manifest, policy_id = uuid4(), uuid4(), uuid4()
        start = datetime.now(UTC) - timedelta(seconds=1)
        limits = self.policy.case.limits(start, self.policy.identity).model_dump(
            mode="json"
        )
        if calls is not None:
            limits["max_model_calls"] = calls
        if tokens is not None:
            limits["max_tokens"] = tokens
        self.bound = {
            "task_state": "completed",
            "local_state": "ended",
            "outcome": "completed",
            "run_state": "completed",
            "attempt_id": uuid4(),
            "input_artifact_id": manifest,
            "manifest_id": manifest,
            "policy_artifact_id": policy_id,
            "scope_revision": run.context.case["scope_revision"],
            "source": "case_create" if run is self.runs.original else "periodic",
            "submitted_by": run.actor_id if run is self.runs.original else None,
            "intent": "initial" if run is self.runs.original else "check",
            "request_payload": {},
            "limits": limits,
            "refs": [
                reference("artifact", i, "execution_receipt")
                for i in (run.artifact_id, policy_id)
            ],
        }
        query = CaseExecutionPolicy(1, 1, 1)
        run.context = prepare(run.context, query, Limits.model_validate(limits))
        self.snapshot = {**self.policy.snapshot(), "case_execution": query.snapshot()}
        self.steps, self.inputs = [], {}
        for stage in ("C3", "C4", "C6"):
            key = uuid4()
            body = {"stage": stage}
            data = {
                "payload": {
                    "body": body,
                    "reserved_token_upper_bound": 32,
                    "token_measurement": {
                        "reserved_total_tokens": 32,
                        "body_sha256": digest(body),
                    },
                }
            }
            self.inputs[key] = {"content_json": data, "sha256": digest(data)}
            self.steps.append(
                {
                    "id": uuid4(),
                    "kind": "model",
                    "state": "completed",
                    "stage_code": stage,
                    "input_artifact_id": key,
                    "error": None,
                    "usage": {"usage_state": "reported", "total_tokens": 16},
                }
            )
        self.locator = (self.case_id, task_id, run.run_id)
        self.bindings[self.locator] = self.bound
        self.policies[policy_id] = self.snapshot
        return self.locator

    async def case(self, case_id, *, lock=True):
        assert case_id == self.case_id
        return {
            "handling_status": "open",
            "scope_revision": self.current.context.case["scope_revision"],
        }

    async def members(self, case_id):
        return set(self.current.context.scope.alert_ids)

    async def now(self):
        return datetime.now(UTC)

    async def event(self, case_id, key, actor, action, detail, targets):
        assert (case_id, key, action) not in self.events
        self.events[case_id, key, action] = json.loads(encoded(detail))
        aid = uuid4()
        if action == memory.ACTION:
            self.activities[UUID(detail["outcome"]["artifact_id"])] = {
                "aid": aid, "actor": actor, "operation_id": key, "receipt": detail,
            }
        return aid

    async def receipt(self, case_id, key, action):
        return self.events.get((case_id, key, action))

    async def save_input_artifact(
        self,
        case_id,
        run_id,
        identity,
        payload,
        *,
        kind,
        schema,
        captured_at,
        refs,
        actor_id,
    ):
        assert run_id is None and identity not in self.artifacts
        self.artifacts[identity] = {
            "id": identity,
            "case_id": case_id,
            "tenant_id": self.tenant_id,
            "created_by": actor_id,
            "source_refs": refs,
            "captured_at": captured_at,
            "kind": kind,
            "schema_version": schema,
            "content_json": json.loads(encoded(payload)),
            "material_state": "complete",
            "blob_ref": None,
            "size_bytes": len(encoded(payload)),
            "sha256": digest(payload),
        }

    async def stream(self, query):
        params = query.compile(dialect=postgresql.dialect()).params.values()
        limit = next((x for x in params if type(x) is int), None)

        async def changes():
            for row in self.artifacts.values():
                if row["schema_version"] == memory.SCHEMA and (
                    limit is None or row["content_json"]["payload"]["sequence"] <= limit
                ):
                    event = self.journal[row["id"]]
                    yield {**row, "event": event, "event_time": row["captured_at"],
                           "aid": None, **self.activities.get(row["id"], {}),
                           "version": len(self.journal), "last_sequence": len(self.journal)}

        return SimpleNamespace(mappings=changes)

    async def one(self, query):
        cols = query.selected_columns.keys()
        params = query.compile(dialect=postgresql.dialect()).params.values()
        if "attempt_id" in cols:
            return next(
                row
                for locator, row in self.bindings.items()
                if all(i in params for i in locator)
            )
        if "username" in cols or "users" in str(query):
            return {"id": self.actor.user_id, "username": self.actor.name}
        for key, snapshot in self.policies.items():
            if key not in params:
                continue
            return {
                "content_json": snapshot,
                "sha256": digest(snapshot),
                "size_bytes": len(encoded(snapshot)),
            }
        return next(
            (
                row
                for key, row in (self.inputs | self.artifacts).items()
                if key in params
            ),
            None,
        )

    async def execute(self, query):
        if "INSERT INTO socai2.memory_events" in str(query):
            event = dict(query.compile().params["event"])
            event.pop("recorded_at")
            assert event["sequence"] == len(self.journal) + 1
            self.journal[UUID(event["artifact_id"])] = event
            return SimpleNamespace(scalar_one_or_none=lambda: event["sequence"])
        cols = query.selected_columns.keys()
        params = query.compile(dialect=postgresql.dialect()).params.values()
        if "latest_material_id" in cols:
            rows = [(row["alert_id"], row["id"]) for row in self.current.rows]
        elif "stage_code" in cols:
            rows = self.steps
        elif "content_json" in cols:
            rows = [
                r
                for r in self.artifacts.values()
                if r["content_json"].get("analysis_id") in params
            ]
        else:
            assert cols == ["id", "schema_version"]
            rows = [
                (k, r["schema_version"])
                for k, r in self.artifacts.items()
                if r["schema_version"] in (REQUEST_SCHEMA, CLAIM_SCHEMA)
                and r["content_json"]["run_id"] in params
            ]
        return SimpleNamespace(
            all=lambda: rows, mappings=lambda: SimpleNamespace(all=lambda: rows)
        )

    async def reply(self, wire, timeout):
        row = next(reversed(self.artifacts.values()))
        data = row["content_json"]
        assert data["request"]["wire"] == wire
        assert datetime.fromisoformat(
            data["request"]["deadline_at"]
        ) == datetime.fromisoformat(self.bound["limits"]["deadline_at"])
        if row["schema_version"] == BATCH_REQUEST:
            claim = BatchClaim.model_validate(
                self.artifacts[UUID(data["analysis_id"])]["content_json"]
            )
            payload = response_for(
                claim.plan, claim.plan.steps[data["step_number"] - 1]
            )
        else:
            assert row["schema_version"] == REQUEST_SCHEMA
            mapping = data["mapping"]
            question = next(iter(mapping.values()))["question"]
            from test_socai2_investigation_field_map import wire_rows

            payload = {"answers": wire_rows(wire, [candidate(question, mapping, "refuted")])}
        return {
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {"role": "assistant", "content": json.dumps(payload)},
                }
            ],
            "usage": {"prompt_tokens": 10, "completion_tokens": 8, "total_tokens": 18},
        }


@pytest.fixture
async def application(loaded, monkeypatch, setup, linked, goal):
    store = TaskStore(linked, setup.policy)
    original = linked.original
    opening_goal = goal.model_copy(
        update={
            "case_id": store.case_id,
            "goal_id": uuid5(store.case_id, OPENING_SCHEMA),
            "actor_id": original.actor_id,
            "incident_id": next(iter(original.context.incidents)),
        }
    )
    original.context.questions[0] = original.context.questions[0].model_copy(
        update={"id": goal.opening_goal.question_key}
    )
    monkeypatch.setattr(tasks, "read_opening", AsyncMock(return_value=opening_goal))
    monkeypatch.setattr(opening, "read_opening", AsyncMock(return_value=opening_goal))
    factory = object()
    monkeypatch.setattr(case_database, "get_case_write_sessions", lambda: factory)

    @asynccontextmanager
    async def transaction(service, tenant_id, *, readonly=False):
        assert service.sessions is factory and tenant_id == store.tenant_id
        yield store

    monkeypatch.setattr(CaseService, "transaction", transaction)
    monkeypatch.setattr(gateway, "TenantChatGateway", lambda: setup.client)
    setup.client.complete.side_effect = store.reply
    handler = InvestigationTaskMemory(tenant_id=store.tenant_id, actor=store.actor)
    locator = store.task(original)
    return SimpleNamespace(
        handler=handler,
        store=store,
        gateway=setup.client,
        service=CaseService(factory),
        locator=locator,
    )


@pytest.fixture
async def app(application):
    store = application.store
    await opening.ensure_opening(store, store.case_id, store.current.run_id)
    return application


@pytest.fixture
def loaded(profile, monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    path = tmp_path / "context.json"
    profile = ContextProfile(
        observation_paths=["/ocsf_json/process/name"],
        max_packet_bytes=4096,
        max_concurrency=2,
        use_history=False,
    )
    path.write_text(profile.model_dump_json())
    monkeypatch.setenv("SOCAI2_INVESTIGATION_MEMORY_PROFILE", str(path))
    monkeypatch.setenv("SOCAI2_INVESTIGATION_POLICY", str(model.POLICY))
    active_policy.cache_clear()
    yield
    active_policy.cache_clear()


async def test_opening_and_pending_use_one_task_entry_and_read_frozen_results(app):
    store, handler = app.store, app.handler
    assert (await handler.read(*app.locator)).state == "not_started"
    first = await handler.run(*app.locator)
    assert first.decision.limits.policy_version == active_policy().identity
    assert active_policy().case.allows(first.decision.limits, await store.now())
    assert first.state == "returned", first.reason
    assert first.decision.binding.selection == "opening"
    assert first.context.history_status == "not_queried"
    assert first.candidate_source.kind == "single"
    assert first.analysis.analysis_id == first.candidate_source.analysis_id
    assert [s.stage_code for s in first.decision.baseline] == ["C3", "C4", "C6"]
    assert first.calls[0].total_tokens == 18
    assert first == await handler.read(*app.locator)
    assert app.gateway.complete.await_count == 1

    subject = (store.tenant_id, store.case_id)
    service = app.service
    initial = await service.read_investigation_memory(*subject)
    (question,) = initial.questions
    assert question.current_answer is None
    recorded = await confirm(app, first)
    old = await service.read_investigation_memory(*subject, sequence=recorded.sequence)
    assert old.questions[0].current_answer.confirmation.source == first.candidate_source
    target = store.runs.target
    new_locator = store.task(target)
    # The completed target Run contains the normal frozen continuation plan.
    target.context.questions[1] = target.context.questions[1].model_copy(
        update={"id": question.question_key}
    )
    for item in store.runs.state.inflows:
        state = await service.read_investigation_memory(*subject)
        await save_inflow(store, state, item)
    target.context = await freeze_pending(
        store, store.case_id, target.context.model_copy(update={"update_context": {}})
    )
    pending = await service.read_investigation_memory(*subject)
    second = await handler.run(*new_locator)
    assert second.state == "returned", second.reason
    assert second.decision.binding.selection == "pending"
    assert second.decision.binding.questions[0].question_id == question.question_id
    assert (
        second.decision.binding.context_artifact_id
        != first.decision.binding.context_artifact_id
    )
    assert (
        second.decision.binding.questions[0].pending_inflow_sequences
        == pending.questions[0].pending_inflow_sequences
    )
    assert second.candidate_source.kind == "single"
    assert app.gateway.complete.await_count == 2
    assert await service.read_investigation_memory(*subject) == pending
    frozen_input = await service.read_investigation_context(
        *subject, second.context.artifact_id
    )
    view = frozen_input.packets[0].view
    assert view["questions"][0]["answer"]["role"] == "historical_judgment"
    assert frozen_input.sources["q1"]["historical_answer_sequence"] == recorded.sequence
    assert frozen_input.sources["q1"]["answer_sequence"] is None
    assert any(
        "paused_counter" in f["uses"] for m in view["materials"] for f in m["fields"]
    )
    assert (
        view["questions"][0]["answer"]["answer"]
        == old.questions[0].current_answer.answer
    )
    assert view["questions"][0]["applicability"] == "needs_review"
    assert any(m.get("new_alert_pending") for m in view["materials"])
    assert first == await handler.read(*app.locator)
    assert second == await handler.read(*new_locator)

    revised = await confirm(app, second)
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
            run_id=second.decision.binding.run_id,
            context_artifact_id=second.decision.binding.context_artifact_id,
            expected_sequence=revised.sequence,
        ),
        actor=store.actor,
    )
    draft = await service.read_investigation_stage_report(*subject, report.report_id)
    assert draft.publication == "draft"
    assert draft.questions[0].answer == current.questions[0].current_answer
    assert await handler.run(*app.locator) == first
    assert app.gateway.complete.await_count == 2


async def confirm(app, result, *, finding="counter"):
    subject = (app.store.tenant_id, app.store.case_id)
    (review,) = result.questions
    preview = await app.service.read_investigation_candidate(
        *subject, result.candidate_source, review.question_id
    )
    assert preview.answer == review.answer
    checks = [
        CandidateMemberCheck(ref=f.ref, finding=finding, reason=uuid4().hex)
        for f in preview.fields
        if f.inflow_sequence
    ]
    return await app.service.write_investigation_memory(
        *subject,
        ConfirmCandidate(
            operation_key=uuid4(),
            question_id=preview.question_id,
            expected_version=preview.version,
            source=preview.source,
            reason=uuid4().hex,
            checks=checks,
        ),
        actor=app.store.actor,
    )


@pytest.mark.parametrize("enough", [True, False])
async def test_batch_plan_counts_the_original_calls_before_dispatch(app, enough):
    store = app.store
    for row in store.current.rows:
        row["ocsf_json"]["process"]["name"] = uuid4().hex * 75
    store.bound["limits"]["max_model_calls"] = len(store.steps) + (3 if enough else 2)
    result = await app.handler.run(*app.locator)
    assert result.context.mode == "batched"
    assert result == await app.handler.read(*app.locator)
    if not enough:
        assert result.reason == "model_call_budget_exhausted"
        assert result.analysis is None
        app.gateway.configure.assert_not_awaited()
        app.gateway.complete.assert_not_awaited()
        return
    assert result.state == "returned", result.reason
    assert result.candidate_source.kind == "batch"
    assert len(result.calls) == app.gateway.complete.await_count == 3
    assert all(c.total_tokens == 18 for c in result.calls)
    record = await app.service.read_investigation_batches(
        store.tenant_id, store.case_id, result.analysis.analysis_id
    )
    assert [s.phase for s in record.claim.plan.steps] == [
        "packet",
        "packet",
        "synthesis",
    ]
    assert record.claim.deadline_at == result.decision.limits.deadline_at
    await confirm(app, result)


async def test_single_counts_verified_reservations_and_persists_the_preclaim_stop(app):
    store = app.store
    store.steps[0]["usage"] = None
    # Two reported steps and one verified upper bound leave one token too few.
    store.bound["limits"]["max_tokens"] = (
        active_policy().model.output_tokens["Deep"] + 100 + 16 * 2 + 32 - 1
    )
    result = await app.handler.run(*app.locator)
    assert result.reason == "model_token_budget_insufficient"
    assert result.state == "blocked"
    assert result.decision.baseline[0].reported_tokens is None
    assert result.decision.baseline[0].reserved_tokens == 32
    assert result.context.mode == "single" and result.analysis is None
    assert result == await app.handler.read(*app.locator)
    app.gateway.measure.assert_awaited_once()
    app.gateway.complete.assert_not_awaited()


@pytest.mark.parametrize(
    "reason",
    [
        "memory_task_policy_mismatch",
        "deadline_reached",
        "prior_model_execution_unknown",
    ],
)
async def test_original_run_must_be_eligible_before_preparation(app, reason):
    store = app.store
    if reason == "memory_task_policy_mismatch":
        store.snapshot["sha256"] = uuid4().hex
    elif reason == "deadline_reached":
        store.bound["limits"]["deadline_at"] = (await store.now()).isoformat()
    else:
        store.steps[0]["state"] = "unknown"
    result = await app.handler.run(*app.locator)
    assert result.state == "blocked" and result.reason == reason
    assert result.context is None and result.analysis is None
    assert result == await app.handler.read(*app.locator)
    app.gateway.configure.assert_not_awaited()


async def test_unknown_cannot_restart_through_a_second_preparation(app):
    store = app.store
    app.gateway.complete.side_effect = TimeoutError
    result = await app.handler.run(*app.locator)
    assert result.state == "unknown" and result.candidate_source is None
    assert await app.handler.run(*app.locator) == result
    assert await app.handler.read(*app.locator) == result
    key = uuid4()
    duplicate = result.decision.request().model_copy(update={"operation_key": key})
    prepared = await app.service.prepare_investigation_context(
        store.tenant_id,
        store.case_id,
        duplicate,
        actor=store.actor,
        profile_path=app.handler._service.task_memory.profile,
        workflow=app.handler._service.task_memory.workflow,
    )
    assert prepared.artifact_id != result.context.artifact_id
    with pytest.raises(StoreError, match="memory_analysis_already_claimed"):
        await app.service.analyze_investigation_context(
            store.tenant_id,
            store.case_id,
            MemoryAnalysisRequest(
                operation_key=uuid4(), prepared_artifact_id=prepared.artifact_id
            ),
            actor=store.actor,
        )
    app.gateway.complete.assert_awaited_once()


async def save_inflow(store, state, item):
    from app.socai2.investigation_memory_events import source_identity

    await memory._save_change(store, state, source_identity(state.case_id, item), prepare_inflow(state, item))
