"""Index only formal evidence and expand one immutable field at a time."""

from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from app.socai2.baseline_store import StoreError
from app.socai2.investigation_catalog import build_catalog
from app.socai2.investigation_memory_contracts import CorrectField
from app.socai2.investigation_report_evidence import (
    expand_report_evidence,
    report_evidence,
)
from test_socai2_investigation_memory import answer
from test_socai2_investigation_recheck import linked as linked  # noqa: PLC0414
from test_socai2_investigation_stage_report import (
    draft,
)
from test_socai2_investigation_stage_report import (
    frozen as frozen,  # noqa: PLC0414
)
from test_socai2_investigation_stage_report import (
    profile as profile,  # noqa: PLC0414
)
from test_socai2_investigation_stage_report import (
    run as run,  # noqa: PLC0414
)


@pytest.fixture
async def report(run):
    for i in range(3):
        await run.submit(run.question(i))
    first, second, _ = run.state.questions
    # Register and answer in different orders. One field has opposite uses.
    await run.submit(
        answer(
            second,
            verdict="unresolved",
            counter=[run.field()],
            gaps=[uuid4().hex],
            next_step=uuid4().hex,
        )
    )
    label = run.field("/raw_json/flags/0/a~1b~0c")
    await run.submit(answer(first, support=[run.field(), run.field(row=1), label]))
    return draft(run)


@pytest.fixture
def reader(run):
    return SimpleNamespace(
        read_context_record=AsyncMock(wraps=run.read_context_record),
        read_material=AsyncMock(wraps=run.read_material),
    )


def test_index_keeps_original_question_order_and_distinct_source_roles(run, report):
    index = report_evidence(report)
    assert (index.case_id, index.report_id, index.sequence) == (
        report.case_id,
        report.report_id,
        report.sequence,
    )
    assert (
        index.unanswered == [report.questions[-1].question_id]
        and not index.needs_review
    )
    first, second = report.questions[:2]
    for judgment, q in zip(index.judgments, (first, second), strict=True):
        assert judgment.question_id == q.question_id and judgment.version == q.version
        assert (
            judgment.method == "manual"
            and judgment.answer_sequence == q.answer.sequence
        )
        assert (
            judgment.answer == q.answer.answer and judgment.verdict == q.answer.verdict
        )
        assert (
            judgment.run_id == q.origin.run_id
            and judgment.context_artifact_id == q.origin.context_artifact_id
            and judgment.source_question_id == q.origin.question_key
            and judgment.source_question_path == q.origin.source_path
        )
        assert judgment.actor_id == q.answer.actor_id
        assert judgment.recorded_at == q.answer.recorded_at
        assert judgment.scope == q.origin.scope
        assert (
            judgment.gaps == q.answer.gaps and judgment.next_step == q.answer.next_step
        )
    assert index.judgments[1].verdict == "unresolved"
    assert len(index.observations) == 2
    by_material = {item.field.material_id: item for item in index.observations}
    assert set(by_material) == {run.field().material_id, run.field(row=1).material_id}
    shared = by_material[run.field().material_id]
    assert shared.field.role == "observation"
    assert [
        (u.question_id, u.version, u.answer_sequence, u.direction) for u in shared.uses
    ] == [
        (first.question_id, first.version, first.answer.sequence, "support"),
        (second.question_id, second.version, second.answer.sequence, "counter"),
    ]
    (label,) = index.source_labels
    assert label.field.role == "source_label" and label.uses == shared.uses[:1]


async def test_expand_once_per_source_preserves_zero_and_escaped_boolean(
    run, report, reader
):
    result = await expand_report_evidence(reader, report, run.field())
    assert type(result.value) is int and result.value == 0
    assert result.field == report.questions[1].answer.counter[0]
    assert [use.direction for use in result.uses] == ["support", "counter"]
    reader.read_context_record.assert_awaited_once_with(report.case_id, run.run_id)
    reader.read_material.assert_awaited_once_with(
        report.case_id, run.run_id, result.field.material_id
    )
    other = await expand_report_evidence(reader, report, run.field(row=1))
    assert (
        other.value == result.value
        and other.field.material_id != result.field.material_id
    )
    label = await expand_report_evidence(
        reader, report, run.field("/raw_json/flags/0/a~1b~0c")
    )
    assert label.value is False and label.field.role == "source_label"


async def test_correction_hides_both_old_answers_without_exposing_unreferenced_fields(
    run, report, reader
):
    await run.submit(
        CorrectField(operation_key=uuid4(), field=run.field(), reason=uuid4().hex)
    )
    current = draft(run)
    index = report_evidence(current)
    assert index.needs_review == [q.question_id for q in report.questions[:2]]
    assert not index.judgments and not index.observations and not index.source_labels
    for source, field in (
        (current, run.field()),
        (report, run.field("/ocsf_json/process/name")),
    ):
        with pytest.raises(StoreError, match="report_evidence_not_found") as error:
            await expand_report_evidence(reader, source, field)
        assert error.value.status == 404
    reader.read_context_record.assert_not_awaited()
    reader.read_material.assert_not_awaited()
    old = await expand_report_evidence(reader, report, run.field())
    assert old.sequence == report.sequence and old.report_id == report.report_id
    assert len(old.uses) == 2


async def test_mismatched_frozen_pointer_does_not_open_another_material(
    run, report, reader
):
    source = run.context.alerts[str(run.rows[0]["alert_id"])]
    other_id = str(run.rows[1]["id"])
    source.material["id"] = source.alert["latest_material_id"] = other_id
    with pytest.raises(StoreError, match="report_evidence_source_mismatch"):
        await expand_report_evidence(reader, report, run.field())
    reader.read_material.assert_not_awaited()
    other = await expand_report_evidence(reader, report, run.field(row=1))
    assert other.field.material_id == run.rows[1]["id"]


@pytest.fixture
async def two_runs(linked):
    # One saved field is cited by a whole-Case recheck on the new Run and
    # independently by a selected-alert question on the older source Run.
    shared = linked.original.field()
    await linked.submit(linked.request(support=[linked.checks[0].field, shared]))
    await linked.submit(linked.original.question(1))
    await linked.submit(
        answer(linked.state.questions[1], verdict="refuted", counter=[shared])
    )
    target = linked.target
    catalog = build_catalog(target.run_id, target.artifact_id, target.context)
    return draft(linked.original, catalog)


async def test_same_field_resolves_each_question_in_its_own_run(linked, two_runs):
    index = report_evidence(two_runs)
    first, second = index.judgments
    assert first.run_id == linked.target.run_id
    assert first.method == "recheck" and first.scope == linked.target.context.scope
    assert first.source_question_id == linked.target.context.questions[1].id
    assert second.run_id == linked.original.run_id and second.method == "manual"
    assert second.scope.kind == "selected_alerts"
    reader = SimpleNamespace(
        read_context_record=AsyncMock(wraps=linked.read_context_record),
        read_material=AsyncMock(wraps=linked.read_material),
    )
    result = await expand_report_evidence(reader, two_runs, linked.original.field())
    assert [u.direction for u in result.uses] == ["support", "counter"]
    assert [u.question_id for u in result.uses] == [
        first.question_id,
        second.question_id,
    ]
    assert reader.read_context_record.await_count == 2
    assert [c.args[1] for c in reader.read_material.await_args_list] == [
        first.run_id,
        second.run_id,
    ]
    # A check recorded as unrelated is still a check, never a citation.
    with pytest.raises(StoreError, match="report_evidence_not_found"):
        await expand_report_evidence(reader, two_runs, linked.checks[2].field)
    assert reader.read_material.await_count == 2


@pytest.mark.parametrize("fault", ["continuation", "revision", "role", "other_run"])
async def test_one_invalid_use_never_borrows_the_other_runs_value(
    linked, two_runs, fault
):
    original, target = linked.original, linked.target
    if fault == "continuation":
        target.context.update_context["question_continuation"]["source_question_id"] = (
            uuid4().hex
        )
    elif fault == "revision":
        original.rows[0]["revision"] += 1
    elif fault == "role":
        original.rows[0]["ocsf_json"]["process"]["pid"] = False
    else:
        original.rows[0]["ocsf_json"]["process"]["pid"] += 1
    with pytest.raises(StoreError, match="report_evidence_source_mismatch"):
        await expand_report_evidence(linked, two_runs, original.field())
