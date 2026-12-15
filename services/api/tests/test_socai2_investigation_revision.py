"""A material replacement invalidates live field uses, not a frozen history."""

from copy import deepcopy
from datetime import UTC, datetime
from types import MappingProxyType
from uuid import uuid4

import pytest
from app.socai2.baseline_store import StoreError
from app.socai2.investigation_memory import (
    apply_change,
    prepare_change,
    prepare_inflow,
    prepare_revision,
)
from app.socai2.investigation_memory_contracts import (
    AssignQuestion,
    BoundField,
    CaseMemory,
    MaterialRevision,
    MemoryChange,
    RevisionField,
)
from app.socai2.investigation_revision import compare_versions
from test_socai2_case_material_mirrors import (
    profile as profile,  # noqa: PLC0414 -- shared synthetic fixture
)
from test_socai2_investigation_catalog import (
    frozen as frozen,  # noqa: PLC0414 -- shared synthetic fixture
)
from test_socai2_investigation_inflow import batch, member
from test_socai2_investigation_inflow import (
    run as run,  # noqa: PLC0414 -- shared synthetic fixture
)
from test_socai2_investigation_memory import FrozenRun, answer
from test_socai2_investigation_recheck import (
    linked as linked,  # noqa: PLC0414 -- shared synthetic fixture
)


def revision(state, *changes):
    return MaterialRevision(
        sequence=state.sequence + 1,
        recorded_at=datetime.now(UTC),
        actor_id=None,
        service_name="socai2.case-updates",
        service_version="v1",
        changes=list(changes),
    )


def changed(ref, replacement):
    return RevisionField(
        previous=ref,
        material_id=replacement,
        revision=ref.revision + 1,
        reason="changed",
    )


@pytest.fixture
def versions():
    ref = BoundField(
        alert_id=uuid4(),
        material_id=uuid4(),
        revision=1,
        path="/ocsf_json/process/pid",
        role="observation",
    )
    original = {
        "id": ref.material_id,
        "alert_id": ref.alert_id,
        "revision": ref.revision,
        "material_state": "complete",
        "ocsf_json": {"process": {"pid": 0, "name": uuid4().hex}},
        "raw_json": None,
    }
    rows = [original] + [
        dict(deepcopy(original), id=uuid4(), revision=n) for n in (2, 3)
    ]
    return ref, rows


def test_database_mapping_preserves_unchanged_fields(versions):
    ref, rows = versions
    mappings = [MappingProxyType(row) for row in rows]
    assert compare_versions(ref, mappings, rows[-1]["id"]) is None


@pytest.mark.parametrize("value", [1, False, 0.0, "0"])
def test_first_change_is_retained_even_if_the_latest_value_matches(versions, value):
    ref, rows = versions
    rows[1]["ocsf_json"]["process"]["name"] = uuid4().hex
    assert compare_versions(ref, rows, rows[-1]["id"]) is None
    rows[1]["ocsf_json"]["process"]["pid"] = value
    result = compare_versions(ref, rows, rows[-1]["id"])
    assert result == changed(ref, rows[1]["id"])


@pytest.mark.parametrize(
    "fault",
    ["gap", "missing_original", "partial", "missing_field", "wrong_role", "no_pointer"],
)
def test_unverifiable_chain_requires_review(versions, fault):
    ref, rows = versions
    latest = rows[-1]["id"]
    if fault == "gap":
        rows.pop(1)
    elif fault == "missing_original":
        rows.pop(0)
    elif fault == "partial":
        rows[1]["material_state"] = "partial"
    elif fault == "missing_field":
        rows[1]["ocsf_json"]["process"].pop("pid")
    elif fault == "wrong_role":
        ref = ref.model_copy(update={"role": "source_label"})
    else:
        latest = None
    result = compare_versions(ref, rows, latest)
    assert result.previous == ref and result.reason == "unavailable"


async def test_shared_field_invalidates_both_directions_but_not_sibling(frozen):
    template = frozen.questions[0]
    frozen.questions[:] = [
        template.model_copy(update={"id": uuid4().hex}) for _ in range(3)
    ]
    case = FrozenRun(frozen)
    history = [await case.submit(case.question(i)) for i in range(3)]
    first, second, third = case.state.questions
    step, gap, owner = uuid4().hex, uuid4().hex, uuid4()
    for command in (
        answer(first, support=[case.field()], next_step=step, gaps=[gap]),
        answer(second, verdict="refuted", counter=[case.field()]),
        answer(third, support=[case.field("/ocsf_json/process/name")]),
        AssignQuestion(
            operation_key=uuid4(),
            question_id=first.question_id,
            expected_assignment_version=0,
            assignee_id=owner,
        ),
    ):
        history.append(await case.submit(command))
    before = case.state.model_copy(deep=True)
    field = before.questions[0].current_answer.support[0]
    item = revision(case.state, changed(field, uuid4()))
    change = prepare_revision(case.state, item)
    assert change.affected_question_ids == [first.question_id, second.question_id]
    apply_change(case.state, MemoryChange.model_validate_json(change.model_dump_json()))
    assert case.state.material_revisions == [item] and not case.state.corrections
    assert case.state.questions[2] == before.questions[2]
    for q, prior in zip(case.state.questions[:2], before.questions[:2], strict=True):
        assert q.applicability == "needs_review" and q.current_answer is None
        assert q.pending_revision_sequences == [item.sequence]
        assert q.version == prior.version + 1
        assert q.previous_answer_sequences == [prior.current_answer.sequence]
        assert not q.correction_sequences and not q.pending_inflow_sequences
    current = case.state.questions[0]
    assert current.assignee_id == owner and current.next_step == step
    assert gap in current.pending_reasons
    with pytest.raises(StoreError, match="memory_version_conflict"):
        await case.submit(answer(before.questions[0], support=[case.field()]))
    with pytest.raises(StoreError, match="memory_revision_pending"):
        await case.submit(answer(current, support=[case.field()]))
    replay = CaseMemory(case_id=case.state.case_id)
    for entry in history:
        apply_change(replay, entry)
    assert replay == before
    apply_change(replay, change)
    assert replay == case.state


async def test_multiple_fields_advance_once_and_replay_rejects_fake_impact(run):
    await run.submit(run.question())
    await run.submit(
        answer(
            run.state.questions[0],
            support=[run.field(), run.field("/ocsf_json/process/name")],
        )
    )
    before = run.state.model_copy(deep=True)
    q = before.questions[0]
    mid = uuid4()
    item = revision(run.state, *(changed(ref, mid) for ref in q.current_answer.support))
    event = prepare_revision(run.state, item)
    assert event.affected_question_ids == [q.question_id]
    with pytest.raises(StoreError, match="memory_history_invalid"):
        apply_change(run.state, event.model_copy(update={"affected_question_ids": []}))
    assert run.state == before
    apply_change(run.state, event)
    assert run.state.questions[0].version == q.version + 1
    committed = run.state.model_copy(deep=True)
    duplicate = item.model_copy(update={"sequence": item.sequence + 1})
    with pytest.raises(StoreError, match="memory_history_invalid"):
        apply_change(run.state, event.model_copy(update={"payload": duplicate}))
    assert run.state == committed


async def test_reference_used_only_by_a_historical_answer_is_not_live(run):
    await run.submit(run.question())
    await run.submit(answer(run.state.questions[0], support=[run.field()]))
    prior = run.state.questions[0].current_answer.support[0]
    await run.submit(
        answer(run.state.questions[0], support=[run.field("/ocsf_json/process/name")])
    )
    before = run.state.model_copy(deep=True)
    with pytest.raises(StoreError, match="memory_history_invalid"):
        prepare_revision(run.state, revision(run.state, changed(prior, uuid4())))
    assert run.state == before


async def test_replay_cannot_reinstate_a_late_answer_using_an_unchanged_field(run):
    await run.submit(run.question())
    await run.submit(answer(run.state.questions[0], support=[run.field()]))
    q = run.state.questions[0]
    late = await prepare_change(
        run,
        run.state,
        answer(q, support=[run.field("/ocsf_json/process/name")]),
        run.actor_id,
        datetime.now(UTC),
    )
    item = revision(run.state, changed(q.current_answer.support[0], uuid4()))
    apply_change(run.state, prepare_revision(run.state, item))
    before = run.state.model_copy(deep=True)
    raw = late.model_dump(mode="json")
    raw["payload"]["sequence"] = run.state.sequence + 1
    with pytest.raises(StoreError, match="memory_history_invalid"):
        apply_change(run.state, MemoryChange.model_validate(raw))
    assert run.state == before


@pytest.mark.parametrize("another_batch", [False, True])
async def test_changed_unrelated_check_reopens_only_its_batch(linked, another_batch):
    await linked.submit(linked.request())
    reviewed = linked.state.questions[0]
    checked = next(c for c in reviewed.checked_members if c.finding == "unrelated")
    pending = [checked.inflow_sequence]
    if another_batch:
        incoming = batch(linked.original, member())
        apply_change(linked.state, prepare_inflow(linked.state, incoming))
        pending.append(incoming.sequence)
    item = revision(linked.state, changed(checked.field, uuid4()))
    apply_change(linked.state, prepare_revision(linked.state, item))
    q = linked.state.questions[0]
    assert q.pending_inflow_sequences == pending
    assert q.pending_revision_sequences == [item.sequence]
    assert q.previous_answer_sequences.count(reviewed.current_answer.sequence) == 1
    assert q.current_answer is None and q.applicability == "needs_review"
    assert q.checked_members == [
        c
        for c in reviewed.checked_members
        if c.inflow_sequence != checked.inflow_sequence
    ]
    await linked.reject(linked.request(), "memory_revision_pending")


@pytest.mark.parametrize("legacy", [True, False])
async def test_replay_preserves_which_dependencies_were_watched_at_pause(run, legacy):
    """Before the policy change a second revision reached only active answers."""
    other = run.context.questions[0].model_copy(update={"id": uuid4().hex})
    run.context.questions.append(other)
    shared = run.field("/ocsf_json/process/name")
    for index, fields in ((0, [run.field(), shared]), (3, [shared])):
        await run.submit(run.question(index))
        await run.submit(answer(run.state.questions[-1], support=fields))
    original = run.state.model_copy(deep=True)
    first, second = original.questions
    x, y = first.current_answer.support
    updates = []
    for ref in (x, y):
        item = revision(run.state, changed(ref, uuid4()))
        record = prepare_revision(run.state, item).model_dump(mode="json")
        if legacy:
            record.pop("dependency_policy")
        change = MemoryChange.model_validate(record)
        apply_change(run.state, change)
        updates.append(change)
    assert updates[1].affected_question_ids == (
        [second.question_id] if legacy else [first.question_id, second.question_id]
    )
    replay = original.model_copy(deep=True)
    for change in updates:
        apply_change(replay, change)
    assert replay == run.state
    assert len(replay.questions[0].pending_revision_fields) == (1 if legacy else 2)
