"""Human decisions and subsequent changes on one original question."""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4, uuid5

import pytest
from app.socai2 import investigation_dispute_sources as sources
from app.socai2 import investigation_memory_store as store
from app.socai2.baseline_store import StoreError
from app.socai2.investigation_context_inputs import dependencies
from app.socai2.investigation_hindsight_contracts import RESULT_SCHEMA
from app.socai2.investigation_hindsight_store import refresh_id_for
from app.socai2.investigation_memory import active_fields, apply_change, prepare_change
from app.socai2.investigation_memory_contracts import (
    AssignQuestion,
    CorrectField,
    DirectionBasis,
    DirectionDecision,
    DirectionDispute,
    DirectionSource,
    MemoryChange,
    ReviewDirections,
)
from pydantic import ValidationError
from test_socai2_case_material_mirrors import profile as profile  # noqa: PLC0414
from test_socai2_investigation_catalog import frozen as frozen  # noqa: PLC0414
from test_socai2_investigation_memory import answer
from test_socai2_investigation_memory import run as run  # noqa: PLC0414


@pytest.fixture
async def work(run):
    await run.submit(run.question())
    main = run.field()
    other = run.field("/ocsf_json/process/name")
    await run.submit(answer(run.state.questions[0], support=[main], counter=[other]))
    q = run.state.questions[0]
    old = q.current_answer
    assert "direction_review" not in old.model_dump(mode="json")
    prepared = uuid4()
    identity = refresh_id_for(run.state.case_id, prepared, q.question_id)
    src = DirectionSource(kind="refresh", source_id=identity)
    dispute = DirectionDispute(
        ref="q1.m1.1",
        field=old.counter[0],
        prior_direction="counter",
        model_direction="support",
        model_reason=uuid4().hex,
    )
    basis = DirectionBasis(
        source=src,
        question_id=q.question_id,
        version=q.version,
        sequence=run.state.sequence,
        prepared_artifact_id=prepared,
        result_artifact_id=uuid5(identity, RESULT_SCHEMA),
        prior_answer_sequence=old.sequence,
        items=[dispute],
    )

    def command(direction="unknown", **updates):
        choice = DirectionDecision(
            ref=dispute.ref, direction=direction, reason=uuid4().hex
        )
        fields = answer(q, support=[main]).model_dump()
        if direction == "unknown":
            fields.update(
                verdict="unresolved", gaps=[uuid4().hex], next_step=uuid4().hex
            )
        elif direction == "support":
            fields["support"].append(other)
        elif direction == "counter":
            fields["counter"].append(other)
        return ReviewDirections(
            **(fields | {"source": src, "decisions": [choice]} | updates)
        )

    async def prepare(request, source=basis):
        return await prepare_change(
            run,
            run.state,
            request,
            run.actor_id,
            datetime.now(UTC),
            direction_basis=source,
        )

    return SimpleNamespace(
        q=q, main=main, other=other, basis=basis, command=command, prepare=prepare
    )


@pytest.mark.parametrize("direction", ["counter", "support", "context", "unknown"])
async def test_decision_round_trip_retains_dependencies_for_correction(
    run, work, direction
):
    await run.submit(
        AssignQuestion(
            operation_key=uuid4(),
            question_id=work.q.question_id,
            expected_assignment_version=0,
            assignee_id=uuid4(),
        )
    )
    await run.submit(run.question(-1))
    before, untouched = run.state.questions
    cmd = work.command(direction)
    change = await work.prepare(cmd)
    reread = MemoryChange.model_validate_json(change.model_dump_json())
    assert change == reread
    apply_change(run.state, reread)
    current, other = run.state.questions
    assert (
        current.version == before.version + 1
        and current.assignee_id == before.assignee_id
    )
    assert other == untouched and change.affected_question_ids == [current.question_id]
    result = current.current_answer
    assert result.previous_sequence == before.current_answer.sequence
    assert (
        result.direction_review.basis == work.basis
        and result.direction_review.decisions == cmd.decisions
    )
    assert (
        result.verdict == cmd.verdict
        and current.pending_reasons == cmd.gaps
        and current.next_step == cmd.next_step
    )
    field = work.basis.items[0].field
    assert field in set(active_fields(current))
    assert (field in result.support) == (direction == "support")
    assert (field in result.counter) == (direction == "counter")
    uses = dependencies(current)[str(field.alert_id)][field.path]
    assert uses == [
        direction if direction in ("counter", "support") else "reviewed_" + direction
    ]
    await run.submit(
        CorrectField(operation_key=uuid4(), field=work.other, reason=uuid4().hex)
    )
    assert run.state.questions[0].applicability == "needs_review"
    assert run.state.questions[1] == untouched


@pytest.mark.parametrize(
    "fault",
    ["missing", "extra", "reversed", "dropped", "source", "stale", "prior", "version"],
)
async def test_wrong_coverage_or_source_rejected_before_write(run, work, fault):
    cmd = work.command()
    basis = work.basis
    if fault == "missing":
        cmd = work.command(
            decisions=[cmd.decisions[0].model_copy(update={"ref": "q1.m1.2"})]
        )
    if fault == "extra":
        cmd = work.command(
            decisions=[
                *cmd.decisions,
                cmd.decisions[0].model_copy(update={"ref": "q1.m1.2"}),
            ]
        )
    if fault == "reversed":
        cmd = work.command("support", support=[work.main], counter=[work.other])
    if fault == "dropped":
        cmd = work.command(support=[])
    if fault == "source":
        basis = basis.model_copy(update={"result_artifact_id": uuid4()})
    if fault == "stale":
        basis = basis.model_copy(update={"version": basis.version + 1})
    if fault == "prior":
        basis = basis.model_copy(update={"prior_answer_sequence": 1})
    if fault == "version":
        cmd = work.command(expected_version=1)
    with pytest.raises(StoreError, match="memory_dispute|memory_version_conflict"):
        await work.prepare(cmd, basis)
    assert run.state.sequence == work.basis.sequence


async def test_choices_must_be_unique_and_unknown_explicitly_unresolved(work):
    focus = work.command().decisions[0]
    with pytest.raises(ValidationError):
        work.command(decisions=[focus, focus])
    with pytest.raises(ValidationError):
        work.command(verdict="supported")
    with pytest.raises(ValidationError):
        work.command(gaps=[])


async def test_replay_cannot_rebind_review(run, work):
    change = await work.prepare(work.command())
    raw = change.model_dump(mode="json")
    raw["payload"]["direction_review"]["decisions"][0]["direction"] = "support"
    with pytest.raises(StoreError, match="memory_history_invalid"):
        apply_change(run.state, MemoryChange.model_validate(raw))
    assert run.state.sequence == work.basis.sequence


async def test_commit_rechecks_materials_and_scope_even_when_disputes_were_read(
    run, work, monkeypatch
):
    packet = SimpleNamespace(
        case_id=run.state.case_id,
        sequence=work.basis.sequence,
        artifact_id=work.basis.prepared_artifact_id,
        run_id=run.run_id,
        context_artifact_id=run.artifact_id,
        scope_revision=1,
    )
    monkeypatch.setattr(
        sources, "load_disputes", AsyncMock(return_value=(work.basis, packet))
    )
    pointers = AsyncMock(side_effect=[True, False])
    monkeypatch.setattr(store, "current_materials_match", pointers)
    case = {"scope_revision": 1, "handling_status": "open"}
    args = (run, case, run.state, work.basis.source, work.q.question_id)
    assert await store.current_disputes(*args, lock=False) == work.basis
    with pytest.raises(StoreError, match="memory_material_changed"):
        await store.current_disputes(*args, lock=True)
    assert [c.kwargs["lock"] for c in pointers.await_args_list] == [False, True]
    case["scope_revision"] += 1
    with pytest.raises(StoreError, match="memory_dispute_stale"):
        await store.current_disputes(*args, lock=True)
