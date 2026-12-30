"""One committed preparation opens the goal. Later attempts retain its origin."""

from contextlib import asynccontextmanager
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4, uuid5

import pytest
from app.socai2 import analysis_case_executor as executor
from app.socai2 import investigation_memory_store as memory
from app.socai2 import investigation_opening as opening
from app.socai2.baseline_context import QUESTIONS, AlertInput, IncidentInput
from app.socai2.baseline_contracts import Question, Scope
from app.socai2.baseline_store import BaselineStore, StoreError
from app.socai2.case_opening_goal import SCHEMA, OpeningGoal, OpeningRecord
from app.socai2.investigation_memory import apply_change
from app.socai2.investigation_memory_contracts import CaseMemory, MemoryChange
from pydantic import ValidationError


@pytest.fixture
def goal(monkeypatch):
    cid = uuid4()
    record = OpeningRecord(
        goal_id=uuid5(cid, SCHEMA),
        case_id=cid,
        incident_id=uuid4(),
        actor_id=uuid4(),
        operation_key=uuid4(),
        scope="whole_case",
        source="manual_upgrade",
        opening_goal=OpeningGoal(
            question_key="authorization",
            proposition="本次操作在已批准的变更范围内。",
            next_step="向变更负责人核对审批范围和生效时间。",
        ),
    )
    monkeypatch.setattr(opening, "read_opening", AsyncMock(return_value=record))
    return record


@pytest.fixture
def prepared(goal):
    aid = uuid4()
    scope = Scope(
        kind="whole_case",
        alert_ids=[aid],
        object_keys=[],
        window_start=None,
        window_end=None,
        limitations=[],
    )
    incident = IncidentInput(
        incident={"id": str(goal.incident_id)},
        linked_from_case=True,
        member_ids=[aid],
        case_member_ids=[aid],
        member_links=[],
        diagnosis=None,
        diagnosis_usable=False,
        limitations=[],
    )
    alert = AlertInput(
        alert={"id": str(aid)},
        membership={"alert_id": str(aid)},
        material=None,
        source_refs=[],
        objects=[],
        triage=None,
        feedback=None,
        limitations=[],
    )
    now = datetime.now(UTC)
    context = SimpleNamespace(
        case_id=goal.case_id,
        scope=scope,
        captured_at=now,
        omissions=[],
        alerts={str(aid): alert},
        incidents={str(goal.incident_id): incident},
        questions=[
            Question(
                id=key,
                text=body,
                scope=scope,
                evidence_requirements=[need],
                state="open",
                answer=None,
                evidence_refs=[],
                limitations=[],
            )
            for key, body, need in QUESTIONS
        ],
    )
    store = BaselineStore(None, uuid4())
    store.one = AsyncMock(return_value={"username": "陈思远"})
    store.case = AsyncMock(return_value={"handling_status": "new"})
    store.members = AsyncMock(return_value=set(scope.alert_ids))
    store.receipt = AsyncMock(return_value=None)
    store.now = AsyncMock(return_value=now)
    store.read_context_record = AsyncMock(return_value=(uuid4(), context))
    store.save_input_artifact = AsyncMock()
    store.event = AsyncMock(return_value=uuid4())
    return store


def test_opening_goal_still_requires_next_step(goal):
    fields = goal.opening_goal.model_dump(exclude={"next_step"})
    with pytest.raises(ValidationError):
        OpeningGoal.model_validate(fields)
    with pytest.raises(ValidationError):
        OpeningGoal.model_validate(fields | {"next_step": None})


async def test_first_open_then_reuse_original_receipt(goal, prepared, monkeypatch):
    store, cid, run = prepared, goal.case_id, uuid4()
    state = CaseMemory(case_id=cid)
    monkeypatch.setattr(memory, "read_memory", AsyncMock(return_value=state.model_copy(deep=True)))
    monkeypatch.setattr(memory, "append_event", AsyncMock())
    result = await opening.ensure_opening(store, cid, run)
    query = store.one.await_args.args[0]
    assert set(query.compile().params.values()) == {store.tenant_id, goal.actor_id}
    assert store.event.await_args.args[:2] == (cid, goal.goal_id)
    assert store.event.await_args.args[3] == memory.ACTION
    args = store.save_input_artifact.await_args.args
    assert args[:3] == (cid, None, result.artifact_id)
    apply_change(state, MemoryChange.model_validate(args[3]))
    (question,) = state.questions
    origin = question.origin
    assert origin.actor_id == goal.actor_id
    assert origin.run_id == run
    assert origin.context_artifact_id == store.read_context_record.return_value[0]
    assert origin.question_key == goal.opening_goal.question_key
    assert origin.proposition == goal.opening_goal.proposition
    assert origin.next_step == goal.opening_goal.next_step
    assert result.affected_question_ids == [origin.question_id]

    store.receipt.return_value = store.event.await_args.args[4]
    store.read_context_record.reset_mock()
    monkeypatch.setattr(opening, "read_memory", AsyncMock(return_value=state))
    monkeypatch.setattr(opening, "write_memory", AsyncMock())
    assert await opening.ensure_opening(store, cid, uuid4()) == result
    opening.read_memory.assert_awaited_once_with(store, cid, sequence=result.sequence)
    store.read_context_record.assert_not_awaited()
    opening.write_memory.assert_not_awaited()
    store.save_input_artifact.assert_awaited_once()

    altered = origin.model_copy(update={"context_artifact_id": uuid4()})
    opening.read_memory.return_value = state.model_copy(
        update={"questions": [question.model_copy(update={"origin": altered})]}
    )
    with pytest.raises(StoreError, match="case_opening_binding_invalid"):
        await opening.ensure_opening(store, cid, uuid4())
    opening.read_memory.return_value = state
    store.receipt.return_value["outcome"]["affected_question_ids"] = [str(uuid4())]
    with pytest.raises(StoreError, match="case_opening_binding_invalid"):
        await opening.ensure_opening(store, cid, uuid4())
    opening.write_memory.assert_not_awaited()


async def test_no_goal_is_quiet(monkeypatch):
    monkeypatch.setattr(opening, "read_opening", AsyncMock(return_value=None))
    assert await opening.ensure_opening(object(), uuid4(), uuid4()) is None


@pytest.mark.parametrize("fault", ["actor", "case", "incident", "scope", "question"])
async def test_wrong_source_cannot_open(goal, prepared, fault, monkeypatch):
    context = prepared.read_context_record.return_value[1]
    if fault == "actor":
        prepared.one.return_value = None
    elif fault == "case":
        context.case_id = uuid4()
    elif fault == "incident":
        context.incidents.clear()
    elif fault == "scope":
        context.scope = context.scope.model_copy(update={"kind": "selected_alerts"})
    else:
        context.questions = []
    monkeypatch.setattr(opening, "write_memory", AsyncMock())
    with pytest.raises(StoreError):
        await opening.ensure_opening(prepared, goal.case_id, uuid4())
    opening.write_memory.assert_not_awaited()


@pytest.mark.parametrize("mode", ["rerun", "skip", "bind_failure"])
async def test_prepare_opens_inside_transaction_only_after_bind(mode, monkeypatch):
    cid, tenant = uuid4(), uuid4()
    steps = []
    db = SimpleNamespace(
        execute=AsyncMock(
            return_value=Mock(
                scalar_one=Mock(return_value=uuid4()),
                scalar_one_or_none=Mock(return_value="林澄"),
            )
        ),
        begin_nested=AsyncMock(return_value=AsyncMock()),
    )
    store = BaselineStore(db, tenant)
    store.case = AsyncMock(return_value={"scope_revision": 1})
    store.now = AsyncMock(return_value=datetime.now(UTC))
    store.members = AsyncMock(return_value={uuid4()})
    store.claim = AsyncMock()
    store.read_context = AsyncMock(
        return_value=SimpleNamespace(update_context={"business_view": {}})
    )

    @asynccontextmanager
    async def transaction(identity):
        assert identity == tenant
        steps.append("enter")
        try:
            yield store
        finally:
            steps.append("exit")

    async def bind(current, run, **kwargs):
        assert current is store
        steps.append(("bind", run))
        if mode == "bind_failure":
            raise StoreError("analysis_attempt_subject_mismatch")

    async def ensure(current, target, run):
        assert current is store and target == cid
        steps.append(("open", run))

    monkeypatch.setattr(
        executor,
        "select_previous",
        AsyncMock(return_value={"comparison_result_id": None, "previous_run_id": None}),
    )
    monkeypatch.setattr(executor, "active_policy", Mock(return_value=Mock()))
    monkeypatch.setattr(executor, "ensure_opening", ensure)
    worker = executor.CaseTaskExecutor(
        SimpleNamespace(transaction=transaction),
        None,
        SimpleNamespace(policy=None),
        1,
        None,
        incident_policy=None,
    )
    worker.capacity_profile = Mock(return_value={})
    selection = executor.QuestionSelection(
        source_run_id=uuid4(),
        source_context_artifact_id=uuid4(),
        source_question_id="impact",
        target_question_id="impact",
    )
    task = {
        "id": uuid4(),
        "subject_id": cid,
        "tenant_id": tenant,
        "submitted_by": uuid4(),
        "intent": "rerun",
        "source": "user",
        "request_payload": {"question_continuation": selection.model_dump(mode="json")},
    }
    attempt = SimpleNamespace(
        task=task,
        attempt={"attempt_no": 1, "id": uuid4()},
        operation_key=uuid4(),
        bind_in_transaction=bind,
    )
    if mode == "skip":
        task.update(
            intent="check", source="periodic", submitted_by=None, request_payload={}
        )
        worker.compare_context = AsyncMock(
            return_value=(SimpleNamespace(activity=None), None)
        )
        monkeypatch.setattr(
            executor, "preparation_skip_reason", AsyncMock(return_value="no_changes")
        )
        monkeypatch.setattr(executor.AnalysisTaskStore, "skip_preparation", AsyncMock())
        assert isinstance(await worker.prepare(attempt), executor.PreparationSkipped)
        assert steps == ["enter", "exit"]
        assert store.claim.await_args.kwargs["continue_pending"] is True
        db.begin_nested.return_value.rollback.assert_awaited_once()
    elif mode == "bind_failure":
        with pytest.raises(StoreError, match="analysis_attempt_subject_mismatch"):
            await worker.prepare(attempt)
        assert steps == ["enter", ("bind", store.claim.await_args.args[1]), "exit"]
    else:
        assert await worker.prepare(attempt) is store.claim.return_value
        run = store.claim.await_args.args[1]
        assert store.claim.await_args.kwargs["question_selection"] == selection
        assert store.claim.await_args.kwargs["continue_pending"] is False
        assert steps == ["enter", ("bind", run), ("open", run), "exit"]
