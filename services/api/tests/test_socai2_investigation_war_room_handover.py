"""Handover indexes follow the viewed interval and the current question states."""

from uuid import uuid4

from app.socai2.investigation_memory import prepare_inflow
from app.socai2.investigation_memory_contracts import AssignQuestion, CorrectField
from test_socai2_investigation_war_room import (
    answer,
    batch,
    member,
    project,
)
from test_socai2_investigation_war_room import (
    frozen as frozen,  # noqa: PLC0414
)
from test_socai2_investigation_war_room import (
    profile as profile,  # noqa: PLC0414
)
from test_socai2_investigation_war_room import (
    run as run,  # noqa: PLC0414
)


async def test_handover_distinguishes_progress_assignment_and_current_followups(run):
    run.context.questions.extend(
        run.context.questions[0].model_copy(update={"id": uuid4().hex})
        for _ in range(2)
    )
    changes = [await run.submit(run.question(i)) for i in range(5)]
    gap, unresolved, open_q, left, right = run.state.questions
    shared = run.field()
    for command in (
        answer(
            unresolved, verdict="unresolved", gaps=[uuid4().hex], next_step=uuid4().hex
        ),
        answer(right, verdict="refuted", counter=[shared]),
        answer(gap, support=[run.field("/ocsf_json/process/name")], gaps=[uuid4().hex]),
        answer(left, support=[shared]),
        CorrectField(operation_key=uuid4(), field=shared, reason=uuid4().hex),
    ):
        changes.append(await run.submit(command))
    for q in (open_q, gap):
        changes.append(
            await run.submit(
                AssignQuestion(
                    operation_key=uuid4(),
                    question_id=q.question_id,
                    expected_assignment_version=0,
                    assignee_id=uuid4(),
                )
            )
        )
    room = project(run, changes, 5)
    handover = room.handover
    assert handover.progress_sequences == [6, 7, 8, 9, 10]
    assert handover.assignment_sequences == [11, 12]
    assert handover.affected_question_ids == [
        q.question_id for q in (gap, unresolved, left, right)
    ]
    assert handover.followup_question_ids == [
        q.question_id for q in (left, right, unresolved, open_q, gap)
    ]
    assert all(c.answer_change is None for c in room.changes[-3:])
    assert project(run, changes).handover.progress_sequences == [10]

    only_assignments = project(run, changes, 10)
    assert not only_assignments.handover.progress_sequences
    assert not only_assignments.handover.affected_question_ids
    assert only_assignments.handover.assignment_sequences == [11, 12]
    assert only_assignments.questions[2].change_sequences == [11]
    empty = project(run, changes, 12)
    assert not empty.changes
    for view in (only_assignments, empty):
        assert view.handover.followup_question_ids == handover.followup_question_ids


async def test_each_answer_compares_with_the_same_question_across_a_pause_and_cutoff(
    run,
):
    changes = [await run.submit(run.question(i)) for i in (0, 1)]
    first, second = run.state.questions
    retired, live = run.field(), run.field("/ocsf_json/process/name")
    changes.append(await run.submit(answer(first, support=[retired])))
    changes.append(await run.submit(answer(second, verdict="refuted", counter=[live])))
    changes.append(
        await run.submit(
            CorrectField(operation_key=uuid4(), field=retired, reason=uuid4().hex)
        )
    )
    for verdict in ("supported", "refuted", "refuted"):
        uses = {"support": [live]} if verdict == "supported" else {"counter": [live]}
        changes.append(
            await run.submit(answer(run.state.questions[0], verdict=verdict, **uses))
        )
    for change in project(run, changes, 0).changes[2:4]:
        comparison = change.answer_change
        assert comparison.comparison == "first"
        assert (
            comparison.previous_answer_sequence is comparison.previous_verdict is None
        )
    room = project(run, changes, 5)
    assert room.questions[0].before.answer is None
    assert not room.handover.followup_question_ids
    assert room.handover.affected_question_ids == [first.question_id]
    reviews = [c.answer_change for c in room.changes]
    assert [
        (r.previous_answer_sequence, r.previous_verdict, r.verdict, r.comparison)
        for r in reviews
    ] == [
        (3, "supported", "supported", "same_verdict"),
        (6, "supported", "refuted", "changed_verdict"),
        (7, "refuted", "refuted", "same_verdict"),
    ]
    assert changes[-1].payload.answer != changes[-2].payload.answer
    assert project(run, changes).changes == room.changes[-1:]


async def test_unrelated_arrival_is_progress_without_affected_questions(run):
    opened = await run.submit(run.question(1))
    arrival = prepare_inflow(run.state, batch(run, member()))
    room = project(run, [opened, arrival], 1)
    assert room.handover.progress_sequences == [arrival.payload.sequence]
    assert not room.handover.affected_question_ids
    assert room.handover.followup_question_ids == [opened.payload.question_id]
    assert room.changes[0].answer_change is None
