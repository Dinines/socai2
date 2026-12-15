"""Question and answer changes against generated, run-scoped C1 sources."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from app.socai2.baseline_store import StoreError
from app.socai2.investigation_memory import apply_change, prepare_change
from app.socai2.investigation_memory_contracts import (
    AssignQuestion,
    CaseMemory,
    CorrectField,
    FieldRef,
    MemoryChange,
    OpenQuestion,
    WriteAnswer,
)
from pydantic import ValidationError
from test_socai2_case_material_mirrors import (
    profile as profile,  # noqa: PLC0414 -- shared synthetic fixture
)
from test_socai2_investigation_catalog import (
    frozen as frozen,  # noqa: PLC0414 -- shared synthetic fixture
)


class FrozenRun:
    def __init__(self, context):
        self.context = context
        self.run_id, self.artifact_id, self.actor_id = uuid4(), uuid4(), uuid4()
        self.state = CaseMemory(case_id=context.case_id)
        self.rows = [
            {
                "alert_id": UUID(aid),
                "id": UUID(item.material["id"]),
                "revision": item.material["revision"],
                "material_state": "complete",
                "ocsf_json": {"process": {"pid": 0, "name": uuid4().hex}},
                "raw_json": {"flags": [{"a/b~c": False}], "empty": None},
            }
            for aid, item in context.alerts.items()
        ]

    async def read_context_record(self, case_id, run_id):
        assert (case_id, run_id) == (self.context.case_id, self.run_id)
        return self.artifact_id, self.context

    async def read_material(self, case_id, run_id, material_id):
        assert (case_id, run_id) == (self.context.case_id, self.run_id)
        return next(row for row in self.rows if row["id"] == material_id)

    def question(self, index=0, **overrides):
        params = {
            "context_artifact_id": self.artifact_id,
            "question_key": self.context.questions[index].id,
            "proposition": uuid4().hex,
            "next_step": uuid4().hex,
        }
        return OpenQuestion(
            operation_key=uuid4(), run_id=self.run_id, **(params | overrides)
        )

    def field(self, path="/ocsf_json/process/pid", row=0):
        return FieldRef(material_id=self.rows[row]["id"], path=path)

    async def submit(self, request):
        change = await prepare_change(
            self, self.state, request, self.actor_id, datetime.now(UTC)
        )
        apply_change(self.state, change)
        return change


@pytest.fixture
def run(frozen):
    # Different source keys can have identical titles and scopes.
    first = frozen.questions[0]
    frozen.questions.extend(
        first.model_copy(update={"id": uuid4().hex}) for _ in range(2)
    )
    return FrozenRun(frozen)


def answer(question, **overrides):
    params = {
        "expected_version": question.version,
        "verdict": "supported",
        "answer": uuid4().hex,
        "support": [],
        "counter": [],
        "change_reason": uuid4().hex,
        "gaps": [],
        "next_step": None,
    }
    return WriteAnswer(
        operation_key=uuid4(), question_id=question.question_id, **(params | overrides)
    )


async def test_only_unique_business_origin_with_explicit_proposition_can_open(run):
    with pytest.raises(ValidationError):
        run.question(proposition="  ")
    with pytest.raises(StoreError, match="memory_business_question_not_found"):
        await run.submit(run.question(1))  # program coverage
    with pytest.raises(StoreError, match="case_question_source_mismatch"):
        await run.submit(run.question(context_artifact_id=uuid4()))
    request = run.question()
    await run.submit(request)
    with pytest.raises(StoreError, match="memory_question_exists"):
        await run.submit(run.question())
    assert run.state.sequence == 1
    (q,) = run.state.questions
    source = run.context.questions[0]
    assert q.question_key == source.id and q.origin.source_path == "$.questions[0]"
    assert q.origin.text == source.text and q.origin.scope == source.scope
    assert q.origin.evidence_requirements == source.evidence_requirements
    assert (
        q.origin.proposition == request.proposition and q.next_step == request.next_step
    )
    assert (q.version, q.assignment_version, q.applicability) == (1, 0, "unanswered")


async def test_withdrawal_follows_both_directions_but_not_other_fields(run):
    history = [await run.submit(run.question(index)) for index in (0, 2, 3)]
    first, second, third = run.state.questions
    shared, other = run.field(), run.field("/ocsf_json/process/name")
    for request in (
        answer(first, support=[shared]),
        answer(second, verdict="refuted", counter=[shared]),
        answer(third, support=[other]),
    ):
        history.append(await run.submit(request))

    before = run.state.model_copy(deep=True)
    change = await run.submit(
        CorrectField(operation_key=uuid4(), field=shared, reason=uuid4().hex)
    )
    assert set(change.affected_question_ids) == {first.question_id, second.question_id}
    assert run.state.corrections == [change.payload]
    assert change.payload.actor_id == run.actor_id and change.payload.field == shared
    assert run.state.questions[2] == before.questions[2]
    for index in (0, 1):
        q, old = run.state.questions[index], before.questions[index]
        assert q.version == old.version + 1 and q.applicability == "needs_review"
        assert q.current_answer is None and change.payload.reason in q.pending_reasons
        assert q.correction_sequences == [change.payload.sequence]
        assert q.previous_answer_sequences == [old.current_answer.sequence]
    replay = CaseMemory(case_id=run.context.case_id)
    for prior in history:
        apply_change(replay, prior)
    assert replay == before
    assert (
        replay.questions[0].current_answer.support
        and replay.questions[1].current_answer.counter
    )
    with pytest.raises(StoreError, match="memory_version_conflict"):
        await run.submit(answer(before.questions[0], support=[other]))
    with pytest.raises(StoreError, match="memory_field_withdrawn"):
        await run.submit(answer(run.state.questions[0], support=[shared]))
    assert run.state.sequence == len(history) + 1
    await run.submit(answer(run.state.questions[0], support=[other]))
    resolved = run.state.questions[0]
    assert resolved.applicability == "current" and not resolved.pending_reasons
    assert (
        resolved.current_answer.previous_sequence
        == before.questions[0].current_answer.sequence
    )


async def test_replay_requires_same_case_and_contiguous_sequence(run):
    opened = await run.submit(run.question())
    answered = await run.submit(answer(run.state.questions[0], support=[run.field()]))
    with pytest.raises(StoreError, match="memory_history_invalid"):
        apply_change(CaseMemory(case_id=uuid4()), opened)
    empty = CaseMemory(case_id=run.context.case_id)
    with pytest.raises(StoreError, match="memory_history_invalid"):
        apply_change(empty, answered)
    assert not empty.questions and empty.sequence == 0


@pytest.mark.parametrize("fault", ["omitted_question", "wrong_previous_answer"])
async def test_inconsistent_replay_is_rejected_before_state_changes(run, fault):
    for index in (0, 2):
        await run.submit(run.question(index))
    shared = run.field()
    first, second = run.state.questions
    await run.submit(answer(first, support=[shared]))
    await run.submit(answer(second, verdict="refuted", counter=[shared]))
    before = run.state.model_copy(deep=True)
    if fault == "omitted_question":
        change = await run.submit(
            CorrectField(operation_key=uuid4(), field=shared, reason=uuid4().hex)
        )
        raw = change.model_dump(mode="json")
        raw["affected_question_ids"].pop()
    else:
        change = await run.submit(answer(before.questions[0], support=[shared]))
        raw = change.model_dump(mode="json")
        raw["payload"]["previous_sequence"] = before.questions[
            1
        ].current_answer.sequence

    invalid = MemoryChange.model_validate(raw)
    replay = before.model_copy(deep=True)
    with pytest.raises(StoreError, match="memory_history_invalid"):
        apply_change(replay, invalid)
    assert replay == before
    apply_change(replay, change)
    assert replay == run.state


async def test_retiring_history_only_field_keeps_replacement_answer(run):
    await run.submit(run.question())
    await run.submit(answer(run.state.questions[0], support=[run.field()]))
    await run.submit(
        answer(run.state.questions[0], support=[run.field("/ocsf_json/process/name")])
    )
    current = run.state.questions[0].model_copy(deep=True)
    assert current.previous_answer_sequences == [2]
    change = await run.submit(
        CorrectField(operation_key=uuid4(), field=run.field(), reason=uuid4().hex)
    )
    assert not change.affected_question_ids
    assert run.state.questions[0] == current


async def test_unresolved_answer_and_reassignment_keep_separate_versions(run):
    await run.submit(run.question())
    (q,) = run.state.questions
    with pytest.raises(ValidationError):
        answer(q, verdict="unresolved", gaps=[uuid4().hex])
    with pytest.raises(ValidationError):
        answer(q, verdict="unresolved", next_step=uuid4().hex)
    request = answer(q, verdict="unresolved", gaps=[uuid4().hex], next_step=uuid4().hex)
    await run.submit(request)
    original = run.state.questions[0].model_copy(deep=True)
    assert original.next_step == request.next_step
    assert original.pending_reasons == request.gaps
    assert original.current_answer.answer == request.answer

    def assign(version, user):
        return AssignQuestion(
            operation_key=uuid4(),
            question_id=q.question_id,
            expected_assignment_version=version,
            assignee_id=user,
        )

    user_id = uuid4()
    await run.submit(assign(0, user_id))
    assert run.state.questions[0].assignee_id == user_id
    with pytest.raises(StoreError, match="memory_assignment_conflict"):
        await run.submit(assign(0, None))
    await run.submit(assign(1, None))
    (after,) = run.state.questions
    assert (after.assignment_version, after.assignee_id) == (2, None)
    assert (after.version, after.current_answer) == (
        original.version,
        original.current_answer,
    )


@pytest.mark.parametrize(
    ("path", "error"),
    [
        ("$.ocsf_json.process.pid", ValidationError),
        ("/raw_json/flags/0/a~1b~2c", ValidationError),
        ("/ocsf_json/process", StoreError),
        ("/ocsf_json/process/missing", StoreError),
        ("/raw_json/empty", StoreError),
        ("/raw_json/flags/00/a~1b~0c", StoreError),
    ],
    ids=[
        "dot_syntax",
        "invalid_escape",
        "container",
        "missing",
        "null",
        "noncanonical_offset",
    ],
)
async def test_bad_pointer_is_rejected_even_with_valid_observation(run, path, error):
    await run.submit(run.question())
    with pytest.raises(error):
        await run.submit(
            answer(run.state.questions[0], support=[run.field(), run.field(path)])
        )
    assert run.state.sequence == 1


async def test_zero_is_observed_false_is_addressable_but_cannot_prove_behavior_alone(
    run,
):
    await run.submit(run.question())
    (q,) = run.state.questions
    label = run.field("/raw_json/flags/0/a~1b~0c")
    with pytest.raises(StoreError, match="memory_observation_required"):
        await run.submit(answer(q, support=[label]))
    await run.submit(answer(q, support=[run.field(), label]))
    bound = run.state.questions[0].current_answer.support
    assert {f.path: f.role for f in bound} == {
        run.field().path: "observation",
        label.path: "source_label",
    }
    assert all(
        f.alert_id == run.rows[0]["alert_id"] and f.revision == run.rows[0]["revision"]
        for f in bound
    )


@pytest.mark.parametrize(
    ("fault", "code"),
    [
        ("scope", "memory_field_outside_question"),
        ("revision", "memory_field_version_mismatch"),
        ("opposite", "memory_duplicate_field"),
        ("duplicate", "memory_duplicate_field"),
        ("direction", "memory_observation_required"),
    ],
)
async def test_invalid_basis_cannot_advance_question_version(run, fault, code):
    await run.submit(run.question())
    (q,) = run.state.questions
    if fault == "revision":
        run.rows[0]["revision"] += 1
    field = run.field(row=1 if fault == "scope" else 0)
    with pytest.raises(StoreError, match=code):
        await run.submit(
            answer(
                q,
                support=[field] * (2 if fault == "duplicate" else 1),
                counter=[field] if fault == "opposite" else [],
                verdict="refuted" if fault == "direction" else "supported",
            )
        )
    assert run.state.sequence == run.state.questions[0].version == 1
