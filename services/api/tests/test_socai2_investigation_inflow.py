"""Follow-up members change question freshness without rewriting the frozen Run."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from app.socai2.baseline_store import StoreError
from app.socai2.investigation_memory import apply_change, prepare_inflow
from app.socai2.investigation_memory_contracts import (
    AssignQuestion,
    IncidentInflow,
    IncomingMember,
    MemoryChange,
)
from pydantic import ValidationError
from test_socai2_case_material_mirrors import (
    profile as profile,  # noqa: PLC0414 -- shared synthetic fixture
)
from test_socai2_investigation_catalog import (
    frozen as frozen,  # noqa: PLC0414 -- shared synthetic fixture
)
from test_socai2_investigation_memory import FrozenRun, answer


@pytest.fixture
def run(frozen):
    source = frozen.questions[0]
    selected = source.scope.model_copy(update={"kind": "selected_alerts"})
    objects = frozen.scope.model_copy(
        update={"kind": "explicit_objects", "object_keys": [uuid4().hex]}
    )
    frozen.questions[:] = [
        source.model_copy(update={"id": uuid4().hex, "scope": scope})
        for scope in (frozen.scope, selected, objects)
    ]
    return FrozenRun(frozen)


def batch(run, *members, **overrides):
    fields = {
        "sequence": run.state.sequence + 1,
        "actor_id": run.actor_id,
        "recorded_at": datetime.now(UTC),
        "operation_key": uuid4(),
        "incident_id": next(iter(run.context.incidents)),
        "scope_revision": len(run.state.inflows) + 2,
        "added": list(members),
    }
    return IncidentInflow(**(fields | overrides))


def member():
    return IncomingMember(alert_id=uuid4(), material_id=uuid4(), revision=1)


async def test_multiple_inflows_preserve_scope_history_and_assignment(run):
    for index in range(3):
        await run.submit(run.question(index))
    whole, selected, _ = run.state.questions
    owner = uuid4()
    await run.submit(
        AssignQuestion(
            operation_key=uuid4(),
            question_id=whole.question_id,
            expected_assignment_version=0,
            assignee_id=owner,
        )
    )
    gap, step = uuid4().hex, uuid4().hex
    await run.submit(answer(whole, support=[run.field()], gaps=[gap], next_step=step))
    await run.submit(answer(selected, support=[run.field()]))
    before = run.state.model_copy(deep=True)

    missing = IncomingMember(alert_id=uuid4(), material_id=None, revision=None)
    first = batch(run, member(), missing)
    second_actor = {
        "actor_id": None,
        "service_name": uuid4().hex,
        "service_version": uuid4().hex,
    }
    for count in (1, 2):
        item = first if count == 1 else batch(run, member(), **second_actor)
        change = prepare_inflow(run.state, item)
        apply_change(
            run.state, MemoryChange.model_validate_json(change.model_dump_json())
        )
        current, untouched, uncertain = run.state.questions
        assert set(change.affected_question_ids) == {
            whole.question_id,
            uncertain.question_id,
        }
        assert untouched == before.questions[1]
        assert run.state.inflows[-1] == item
        for index in (0, 2):
            q = run.state.questions[index]
            assert q.version == before.questions[index].version + count
            assert q.pending_inflow_sequences == [
                entry.sequence for entry in run.state.inflows
            ]
            assert q.applicability == "needs_review" and q.current_answer is None
        assert current.previous_answer_sequences == [
            before.questions[0].current_answer.sequence
        ]
        assert not uncertain.previous_answer_sequences
        assert current.assignee_id == owner and current.assignment_version == 1
        assert current.next_step == step and gap in current.pending_reasons
        assert current.origin == before.questions[0].origin

    assert run.state.inflows[0] == first
    with pytest.raises(StoreError, match="memory_version_conflict"):
        await run.submit(answer(before.questions[0], support=[run.field()]))
    with pytest.raises(StoreError, match="memory_inflow_pending"):
        await run.submit(answer(current, support=[run.field()]))
    await run.submit(answer(untouched, support=[run.field()]))
    assert run.state.questions[1].applicability == "current"


async def test_selected_member_overlap_and_late_opening_use_frozen_scope(run):
    await run.submit(run.question(1))
    selected = run.state.questions[0]
    existing = IncomingMember(
        alert_id=selected.origin.scope.alert_ids[0],
        material_id=run.rows[0]["id"],
        revision=run.rows[0]["revision"],
    )
    matching = batch(run, existing)
    apply_change(run.state, prepare_inflow(run.state, matching))
    unrelated = batch(run, member())
    apply_change(run.state, prepare_inflow(run.state, unrelated))
    await run.submit(run.question(0))
    earlier, late = run.state.questions
    assert earlier.pending_inflow_sequences == [matching.sequence]
    assert late.pending_inflow_sequences == [unrelated.sequence]
    assert late.applicability == "needs_review" and late.current_answer is None
    with pytest.raises(StoreError, match="memory_inflow_pending"):
        await run.submit(answer(late, support=[run.field()]))


async def test_replay_rejects_false_impact_and_repeated_batch_before_mutation(run):
    await run.submit(run.question())
    item = batch(run, member())
    change = prepare_inflow(run.state, item)
    before = run.state.model_copy(deep=True)
    invalid = change.model_copy(update={"affected_question_ids": []})
    with pytest.raises(StoreError, match="memory_history_invalid"):
        apply_change(run.state, invalid)
    assert run.state == before
    apply_change(run.state, change)
    committed = run.state.model_copy(deep=True)
    duplicate = change.model_copy(
        update={"payload": item.model_copy(update={"sequence": item.sequence + 1})}
    )
    with pytest.raises(StoreError, match="memory_history_invalid"):
        apply_change(run.state, duplicate)
    assert run.state == committed


def test_inflow_requires_unique_members_unambiguous_actor_and_material_pair(run):
    duplicate = member()
    with pytest.raises(ValidationError):
        batch(run, duplicate, duplicate)
    with pytest.raises(ValidationError):
        batch(run)
    with pytest.raises(ValidationError):
        batch(run, member(), actor_id=None)
    with pytest.raises(ValidationError):
        batch(run, member(), actor_id=None, service_name=uuid4().hex)
    with pytest.raises(ValidationError):
        batch(run, member(), service_name=uuid4().hex, service_version=uuid4().hex)
    with pytest.raises(ValidationError):
        IncomingMember(alert_id=uuid4(), material_id=uuid4(), revision=None)
    with pytest.raises(ValidationError):
        IncomingMember(alert_id=uuid4(), material_id=None, revision=1)


async def test_correcting_membership_pauses_only_real_references(run):
    from app.socai2.investigation_memory import prepare_membership_correction
    from app.socai2.investigation_memory_contracts import MembershipCorrection

    await run.submit(run.question(0))
    await run.submit(run.question(1))
    whole, other = run.state.questions
    await run.submit(answer(whole, support=[run.field()]))
    prior = run.state.questions[0]
    item = MembershipCorrection(
        sequence=run.state.sequence + 1, actor_id=run.actor_id, recorded_at=datetime.now(UTC),
        decision_id=uuid4(), alert_id=run.rows[0]["alert_id"], incident_id=uuid4(),
        target_incident_id=uuid4(), reason="事件归属已变",
    )
    change = prepare_membership_correction(run.state, item)
    assert change.affected_question_ids == [whole.question_id]
    apply_change(run.state, MemoryChange.model_validate_json(change.model_dump_json()))
    current, still = run.state.questions
    assert still == other
    assert current.applicability == "needs_review" and current.current_answer is None
    assert current.previous_answer_sequences == [prior.current_answer.sequence]
    assert current.paused_fields == prior.current_answer.support
    assert not run.state.corrections and not run.state.material_revisions and not run.state.inflows
