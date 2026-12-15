"""The shared view is derived solely from the ordered case memory changes."""

from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from app.socai2.baseline_store import StoreError, digest, encoded
from app.socai2.case_service import CaseService
from app.socai2.investigation_memory import (
    apply_change,
    prepare_inflow,
    prepare_revision,
)
from app.socai2.investigation_memory_contracts import (
    AssignQuestion,
    CaseMemory,
    CorrectField,
)
from app.socai2.investigation_war_room import WarRoomProjection
from test_socai2_investigation_inflow import (
    batch,
    member,
)
from test_socai2_investigation_inflow import (
    frozen as frozen,  # noqa: PLC0414
)
from test_socai2_investigation_inflow import (
    profile as profile,  # noqa: PLC0414
)
from test_socai2_investigation_inflow import (
    run as run,  # noqa: PLC0414
)
from test_socai2_investigation_memory import answer
from test_socai2_investigation_revision import changed, revision


def project(run, changes, since=None):
    state = CaseMemory(case_id=run.state.case_id)
    projection = WarRoomProjection(since_sequence=since)
    for change in changes:
        apply_change(state, change)
        projection.observe(state, change)
    result = projection.finish(state)
    assert result.case_id == state.case_id and result.sequence == len(changes)
    return result


async def test_empty_first_view_and_nonexistent_intervals(run):
    room = project(run, [])
    assert room.since_sequence == 0 and not room.questions and not room.changes
    assert not any(room.counts.model_dump().values())
    first = await run.submit(run.question())
    room = project(run, [first])
    assert room == project(run, [first], 0)
    (question,) = room.questions
    assert question.before is None and question.current.status == "unanswered"
    assert question.current.answer is None and question.origin_sequence == 1
    assert (
        question.text == first.payload.text
        and question.proposition == first.payload.proposition
    )
    assert question.next_step == first.payload.next_step and question.action_required
    assert room.counts.total == room.counts.unanswered == room.counts.unassigned == 1
    for start in (-1, False, True, 2):
        with pytest.raises(
            StoreError, match="invalid_war_room_since_sequence"
        ) as error:
            project(run, [first], start)
        assert error.value.status == 422


def test_inflow_before_any_question_still_appears_once(run):
    item = batch(run, member(), member())
    room = project(run, [prepare_inflow(run.state, item)])
    assert not room.questions and room.counts.total == 0
    (entry,) = room.changes
    assert entry.added_count == room.counts.added_alerts == 2
    assert entry.incident_id == item.incident_id and not entry.affected_question_ids


async def test_assignments_keep_the_prior_answer_and_latest_business_change_visible(
    run,
):
    changes = [await run.submit(run.question())]
    shared = run.field()
    initial = await run.submit(
        answer(
            run.state.questions[0],
            verdict="refuted",
            counter=[shared],
            alternatives=[uuid4().hex],
            limits=[uuid4().hex],
        )
    )
    changes.append(initial)
    assert project(run, changes).counts.action_required == 0
    changes.append(await run.submit(run.question(1)))
    changes.append(
        await run.submit(
            answer(
                run.state.questions[1],
                verdict="refuted",
                counter=[shared],
                disputed=[uuid4().hex],
            )
        )
    )
    updated = await run.submit(
        answer(
            run.state.questions[0],
            support=[run.field("/ocsf_json/process/name")],
            counter=[shared],
            gaps=[uuid4().hex],
            alternatives=[uuid4().hex],
            limits=[uuid4().hex],
        )
    )
    changes.append(updated)
    owner = uuid4()
    for version, user in enumerate((owner, None)):
        changes.append(
            await run.submit(
                AssignQuestion(
                    operation_key=uuid4(),
                    question_id=updated.payload.question_id,
                    expected_assignment_version=version,
                    assignee_id=user,
                )
            )
        )
    room = project(run, changes)
    assert room.since_sequence == 4
    assert [c.kind for c in room.changes] == ["answered", "assigned", "assigned"]
    assert room.changes[0].reason == updated.payload.change_reason
    assert room.changes[1].assignee_id == owner and room.changes[2].assignee_id is None
    assert room.counts.supported == room.counts.refuted == 1
    assert room.counts.action_required == room.counts.unassigned == 2
    first, second = room.questions
    assert (
        first.before.answer == initial.payload.answer
        and first.before.status == "refuted"
    )
    assert (
        first.current.answer == updated.payload.answer
        and first.current.status == "supported"
    )
    assert first.previous_answer_sequence == initial.payload.sequence
    assert first.change_sequences == [5, 6, 7]
    assert (
        first.current.version == first.before.version + 1
        and first.current.assignment_version == 2
    )
    assert (
        first.change_reason == updated.payload.change_reason
        and first.pending_reasons == updated.payload.gaps
    )
    assert (
        first.alternatives == updated.payload.alternatives
        and first.limits == updated.payload.limits
    )
    assert (
        first.support == updated.payload.support
        and first.counter == updated.payload.counter
    )
    assert first.action_required and second.action_required
    assert second.disputed == changes[3].payload.disputed
    assert second.before == second.current and not second.change_sequences
    final = project(run, changes, 6)
    assert [c.sequence for c in final.changes] == [7]
    assert final.questions[0].before.assignee_id == owner
    assert final.questions[0].current.assignee_id is None
    assert not project(run, changes, 7).changes


@pytest.mark.parametrize("replace", [False, True])
async def test_retiring_one_shared_counter_invalidates_both_answers_only(run, replace):
    changes = [await run.submit(run.question(i)) for i in range(3)]
    first, second, _ = run.state.questions
    shared = run.field()
    for q in (first, second):
        changes.append(await run.submit(answer(q, verdict="refuted", counter=[shared])))
    if replace:
        old = changes[-1].payload.counter[0]
        item = revision(run.state, changed(old, uuid4()))
        changes.append(prepare_revision(run.state, item))
    else:
        changes.append(
            await run.submit(
                CorrectField(operation_key=uuid4(), field=shared, reason=uuid4().hex)
            )
        )
    room = project(run, changes)
    assert room.since_sequence == 5 and room.counts.needs_review == 2
    assert room.counts.unanswered == 1 and room.counts.refuted == 0
    (event,) = room.changes
    assert event.affected_question_ids == [first.question_id, second.question_id]
    assert event.kind == changes[-1].payload.kind
    if replace:
        assert event.service_name == item.service_name and event.actor_id is None
    else:
        assert (
            event.reason == changes[-1].payload.reason
            and event.actor_id == run.actor_id
        )
    for question, prior in zip(room.questions[:2], changes[3:5], strict=True):
        assert question.before.answer == prior.payload.answer
        assert question.current.status == "needs_review" and question.action_required
        assert (
            question.current.answer is None and question.current.answer_sequence is None
        )
        assert question.previous_answer_sequence == prior.payload.sequence
        assert not question.support and not question.counter
        assert question.pending_revision_sequences == ([6] if replace else [])
    assert not room.questions[-1].change_sequences


async def test_new_alerts_count_members_once_and_keep_independent_judgment(run):
    changes = [await run.submit(run.question(i)) for i in range(3)]
    whole, selected, uncertain = run.state.questions
    changes.append(await run.submit(answer(whole, support=[run.field()])))
    unresolved = await run.submit(
        answer(
            selected, verdict="unresolved", gaps=[uuid4().hex], next_step=uuid4().hex
        )
    )
    changes.append(unresolved)
    item = batch(
        run,
        member(),
        member(),
        actor_id=None,
        service_name=uuid4().hex,
        service_version=uuid4().hex,
    )
    changes.append(prepare_inflow(run.state, item))
    room = project(run, changes, 5)
    assert room.counts.added_alerts == 2 and room.counts.total == 3
    assert room.counts.needs_review == 2 and room.counts.unresolved == 1
    (event,) = room.changes
    assert event.affected_question_ids == [whole.question_id, uncertain.question_id]
    assert (
        event.incident_id == item.incident_id
        and event.service_name == item.service_name
    )
    for q in (room.questions[0], room.questions[2]):
        assert (
            q.pending_inflow_sequences == [item.sequence]
            and q.current.status == "needs_review"
        )
    unchanged = room.questions[1]
    assert (
        unchanged.current == unchanged.before
        and unchanged.current.status == "unresolved"
    )
    assert (
        unchanged.action_required
        and unchanged.next_step == unresolved.payload.next_step
    )
    assert project(run, changes, 6).counts.added_alerts == 0


async def test_service_stream_is_read_only_and_cannot_show_a_corrupt_prefix(run):
    change = await run.submit(run.question())
    content = change.model_dump(mode="json")
    row = {
        "content_json": content,
        "material_state": "complete",
        "size_bytes": len(encoded(content)),
        "sha256": digest(content),
        "captured_at": change.payload.recorded_at,
        "created_by": change.payload.actor_id,
    }
    tenant = uuid4()

    async def stream():
        yield row

    store = SimpleNamespace(
        where=lambda table, *args: args,
        case=AsyncMock(),
        db=SimpleNamespace(
            stream=AsyncMock(return_value=SimpleNamespace(mappings=stream))
        ),
    )

    @asynccontextmanager
    async def transaction(tenant_id, *, readonly):
        assert tenant_id == tenant and readonly is True
        yield store

    service = CaseService(None)
    service.transaction = transaction
    read = service.read_investigation_war_room
    result = await read(tenant, run.state.case_id, since_sequence=0)
    assert result == project(run, [change], 0)
    store.case.assert_awaited_once_with(run.state.case_id, lock=False)
    store.db.stream.assert_awaited_once()
    with pytest.raises(StoreError, match="invalid_memory_sequence"):
        await read(tenant, run.state.case_id, sequence=False)
    with pytest.raises(StoreError, match="memory_sequence_not_found"):
        await read(tenant, run.state.case_id, sequence=2)
    row["sha256"] = digest({})
    with pytest.raises(StoreError, match="memory_history_invalid"):
        await read(tenant, run.state.case_id)
