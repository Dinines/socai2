"""Pending work follows its frozen question across Case investigation runs."""

from copy import deepcopy
from uuid import uuid4

import pytest
from app.socai2.baseline_store import StoreError
from app.socai2.investigation_catalog import build_catalog
from app.socai2.investigation_context import pending_request
from app.socai2.investigation_context_contracts import PendingContextRequest
from app.socai2.investigation_context_inputs import select_questions
from app.socai2.investigation_continuations import build_continuations
from app.socai2.investigation_memory import apply_change, prepare_inflow
from app.socai2.investigation_memory_contracts import AssignQuestion, RecheckAnswer
from app.socai2.investigation_report_evidence import expand_report_evidence
from test_socai2_case_material_mirrors import profile as profile  # noqa: PLC0414
from test_socai2_investigation_catalog import frozen as frozen  # noqa: PLC0414
from test_socai2_investigation_context import prepare_pair
from test_socai2_investigation_inflow import batch, member
from test_socai2_investigation_inflow import run as run  # noqa: PLC0414
from test_socai2_investigation_memory import FrozenRun
from test_socai2_investigation_recheck import linked as linked  # noqa: PLC0414
from test_socai2_investigation_replacement import next_round, replacement
from test_socai2_investigation_replacement import pending as pending  # noqa: PLC0414
from test_socai2_investigation_stage_report import draft


@pytest.fixture
def incoming(linked):
    # Keep the same-text question at index zero as a decoy.
    questions = linked.target.context.questions
    questions[1] = questions[1].model_copy(
        update={"id": linked.state.questions[0].question_key}
    )
    return linked


async def freeze(runs):
    context = runs.target.context.model_copy(deep=True)
    context.update_context.pop("question_continuation")
    plan = await build_continuations(runs, runs.state, context)
    assert plan is not None and plan.sequence == runs.state.sequence
    context.update_context["memory_continuations"] = plan.model_dump(mode="json")
    runs.target.context = context
    return plan.entries


def automatic_request(runs):
    target = runs.target
    request = PendingContextRequest(operation_key=uuid4(), run_id=target.run_id)
    return pending_request(request, target.artifact_id, target.context, runs.state)


async def test_explicit_choice_takes_priority_and_completed_work_is_skipped(linked):
    context = linked.target.context
    assert await build_continuations(linked, linked.state, context) is None
    with pytest.raises(StoreError, match="memory_continuation_not_found"):
        automatic_request(linked)
    await linked.submit(linked.request())
    context = context.model_copy(update={"update_context": {}})
    assert await build_continuations(linked, linked.state, context) is None


async def test_arrivals_keep_old_answer_paused_until_explicit_recheck(incoming):
    state = incoming.state
    before = state.model_copy(deep=True)
    (entry,) = await freeze(incoming)
    (original,) = before.questions
    assert entry.blocked_reason is None
    assert (
        entry.question_id == original.question_id
        and entry.question_version == original.version
    )
    assert entry.source_question_id == entry.target_question_id == original.question_key
    assert entry.pending_inflow_sequences == original.pending_inflow_sequences
    assert not entry.pending_revision_sequences and state == before

    await incoming.submit(
        AssignQuestion(
            operation_key=uuid4(),
            question_id=original.question_id,
            expected_assignment_version=0,
            assignee_id=uuid4(),
        )
    )
    request = automatic_request(incoming)
    assert request.expected_sequence == state.sequence and request.question_ids == [
        original.question_id
    ]
    work, (packet,) = await prepare_pair(incoming)
    (question,) = packet.view["questions"]
    assert "answer" not in question and not work.gaps
    assert (
        work.sources[question["ref"]]["previous_answer_sequences"]
        == original.previous_answer_sequences
    )
    assert {
        work.sources[m["ref"]]["inflow_sequence"]
        for m in packet.view["materials"]
        if m.get("new_alert_pending")
    } == set(original.pending_inflow_sequences)
    assert state.questions[0].current_answer is None
    await incoming.submit(incoming.request())
    (fresh,) = state.questions
    assert fresh.origin == original.origin and not fresh.pending_inflow_sequences
    assert (
        fresh.current_answer.previous_sequence == original.previous_answer_sequences[-1]
    )
    assert fresh.current_answer.recheck.run_id == incoming.target.run_id
    with pytest.raises(StoreError, match="memory_recheck_not_needed"):
        automatic_request(incoming)


async def test_revision_selects_changed_fields_and_requires_replacement(pending):
    (entry,) = await freeze(pending)
    (prior,) = pending.state.questions
    assert entry.blocked_reason is None and not entry.pending_inflow_sequences
    assert entry.pending_revision_sequences == prior.pending_revision_sequences
    work, (packet,) = await prepare_pair(pending)
    assert not work.gaps and "answer" not in packet.view["questions"][0]
    assert {
        f["path"]
        for m in packet.view["materials"]
        for f in m["fields"]
        if "replacement_pending" in f["uses"]
    } == {p.previous.path for p in prior.pending_revision_fields}
    request = replacement(pending)
    ordinary = RecheckAnswer.model_validate(
        request.model_dump(exclude={"replacements"})
    )
    await pending.reject(ordinary, "memory_revision_pending")
    await pending.submit(request)
    (fresh,) = pending.state.questions
    assert fresh.origin == prior.origin and not fresh.pending_revision_sequences
    assert fresh.current_answer.previous_sequence == prior.previous_answer_sequences[-1]
    assert fresh.current_answer.recheck.replacements == fresh.checked_replacements


async def test_mixed_pending_work_must_be_reviewed_together(incoming):
    await freeze(incoming)
    await incoming.submit(incoming.request())
    check = next(c for c in incoming.checks if c.finding == "unrelated")
    prior = next(
        c
        for c in incoming.state.questions[0].checked_members
        if c.alert_id == check.alert_id
    )
    runs = await next_round(incoming.original, incoming.target, prior.field)
    (entry,) = await freeze(runs)
    assert (
        entry.pending_inflow_sequences == [check.inflow_sequence]
        and entry.pending_revision_sequences
    )
    request = replacement(runs, target_question_id=entry.target_question_id)
    await runs.reject(request, "memory_recheck_coverage")
    revised = check.model_copy(
        update={"field": request.replacements[0].field, "finding": "support"}
    )
    await runs.submit(request.model_copy(update={"checks": [revised]}))
    (fresh,) = runs.state.questions
    assert not fresh.pending_inflow_sequences and not fresh.pending_revision_sequences


async def test_newer_inflow_invalidates_frozen_selection_even_with_current_version(
    incoming,
):
    await freeze(incoming)
    state = incoming.state
    apply_change(state, prepare_inflow(state, batch(incoming.original, member())))
    with pytest.raises(StoreError, match="memory_context_changed"):
        await prepare_pair(incoming)
    await incoming.reject(incoming.request(), "memory_context_changed")
    context = incoming.target.context.model_copy(update={"update_context": {}})
    rebuilt = await build_continuations(incoming, state, context)
    assert rebuilt.entries[0].blocked_reason == "memory_recheck_scope"


@pytest.mark.parametrize(
    "fault", ["key", "text", "evidence_requirements", "scope", "artifact"]
)
async def test_mismatched_question_stays_pending(incoming, fault):
    context = incoming.target.context
    if fault == "key":
        context.questions.pop(1)
    elif fault == "scope":
        context.questions[1].scope.alert_ids.pop()
    elif fault == "artifact":
        incoming.original.artifact_id = uuid4()
    else:
        value = [uuid4().hex] if fault == "evidence_requirements" else uuid4().hex
        context.questions[1] = context.questions[1].model_copy(update={fault: value})
    before = incoming.state.model_copy(deep=True)
    (entry,) = await freeze(incoming)
    assert entry.blocked_reason and entry.target_question_path is None
    with pytest.raises(StoreError, match="memory_continuation_blocked"):
        automatic_request(incoming)
    with pytest.raises(StoreError, match="memory_recheck_link"):
        await prepare_pair(incoming)
    assert incoming.state == before


async def test_a_missing_sibling_does_not_block_the_matching_question(incoming):
    await incoming.submit(incoming.original.question(2))
    ready, missing = incoming.state.questions
    entries = await freeze(incoming)
    assert {e.question_id for e in entries if e.blocked_reason} == {missing.question_id}
    assert automatic_request(incoming).question_ids == [ready.question_id]
    await incoming.submit(incoming.request())
    assert incoming.state.questions[1] == missing and missing.pending_inflow_sequences


async def test_same_key_from_two_runs_retains_both_origins_and_skips_unaffected_question(
    incoming,
):
    other = FrozenRun(incoming.original.context.model_copy(deep=True))
    other.rows = deepcopy(incoming.original.rows)
    incoming.runs[other.run_id] = other
    await incoming.submit(other.question())
    await incoming.submit(incoming.original.question(1))
    first, second, untouched = incoming.state.questions
    entries = await freeze(incoming)
    assert (
        first.question_key == second.question_key
        and first.question_id != second.question_id
    )
    assert {
        e.question_id: (e.source_run_id, e.source_context_artifact_id) for e in entries
    } == {
        q.question_id: (q.origin.run_id, q.origin.context_artifact_id)
        for q in (first, second)
    }
    target = incoming.target
    request = automatic_request(incoming)
    catalog = build_catalog(target.run_id, target.artifact_id, target.context)
    selected = await select_questions(
        incoming, incoming.state, request, target.context, catalog
    )
    assert [s.memory for s in selected] == [first, second]
    await incoming.submit(incoming.request())
    assert incoming.state.questions[1:] == [second, untouched]
    remaining = automatic_request(incoming)
    assert remaining.question_ids == [second.question_id]
    (selection,) = await select_questions(
        incoming, incoming.state, remaining, target.context, catalog
    )
    assert selection.memory == second
    await incoming.submit(
        incoming.request(
            question_id=second.question_id, expected_version=second.version
        )
    )
    assert all(q.current_answer for q in incoming.state.questions[:2])


async def test_shared_member_revision_only_continues_the_question_with_evidence(
    incoming,
):
    original = incoming.original
    sibling_key = incoming.target.context.questions[0].id
    source = original.context.questions[0]
    original.context.questions.append(source.model_copy(update={"id": sibling_key}))
    await incoming.submit(original.question(-1))
    (changed,) = incoming.state.questions[0].paused_fields
    runs = await next_round(original, incoming.target, changed)
    first, second = runs.state.questions
    assert first.pending_inflow_sequences
    assert first.pending_inflow_sequences == second.pending_inflow_sequences
    assert first.pending_revision_fields and not second.pending_revision_fields
    entries = await freeze(runs)
    selected = automatic_request(runs)
    work, (packet,) = await prepare_pair(runs)
    assert not work.gaps and len(packet.view["questions"]) == 1
    request = replacement(
        runs,
        target_question_id=first.question_key,
        checks=incoming.checks,
        counter=[incoming.checks[1].field],
    )
    request.support.append(incoming.checks[0].field)
    await runs.submit(request)
    fresh, blocked = runs.state.questions
    assert fresh.current_answer and not fresh.pending_inflow_sequences
    assert not fresh.pending_revision_sequences and blocked == second
    assert {e.question_id: e.blocked_reason for e in entries} == {
        first.question_id: None,
        second.question_id: "memory_recheck_material",
    }
    assert selected.question_ids == [first.question_id]


async def test_old_report_expands_only_the_frozen_recheck_source(incoming):
    await freeze(incoming)
    await incoming.submit(incoming.request())
    target = incoming.target
    report = draft(
        incoming.original,
        build_catalog(target.run_id, target.artifact_id, target.context),
    )
    state = incoming.state
    apply_change(state, prepare_inflow(state, batch(incoming.original, member())))
    assert state.questions[0].current_answer is None
    ref = incoming.checks[0].field
    evidence = await expand_report_evidence(incoming, report, ref)
    assert evidence.uses[0].answer_sequence == report.questions[0].answer.sequence
    assert evidence.field.material_id == ref.material_id
    target.context.update_context["memory_continuations"]["entries"][0][
        "source_run_id"
    ] = str(uuid4())
    with pytest.raises(StoreError, match="report_evidence_source_mismatch"):
        await expand_report_evidence(incoming, report, ref)
