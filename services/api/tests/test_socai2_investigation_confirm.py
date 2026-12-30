"""Confirm only a current, fully checked answer. Source replay has its own tests."""

from contextlib import asynccontextmanager
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4, uuid5

import pytest
from app.socai2 import investigation_candidates as candidates
from app.socai2 import investigation_memory_store as memory
from app.socai2.baseline_store import StoreError
from app.socai2.case_service import CaseService
from app.socai2.investigation_answer_contracts import (
    REVIEW_SCHEMA,
    FieldCheck,
    QuestionAnswer,
    QuestionReview,
)
from app.socai2.investigation_answer_review import project_questions
from app.socai2.investigation_answer_store import analysis_id_for
from app.socai2.investigation_catalog import build_catalog
from app.socai2.investigation_context_contracts import ContextProfile, PreparedContext
from app.socai2.investigation_context_inputs import Selection
from app.socai2.investigation_context_packets import ContextWork
from app.socai2.investigation_memory import apply_change, prepare_inflow
from app.socai2.investigation_memory_contracts import (
    AssignQuestion,
    CandidateMemberCheck,
    CandidateSource,
    ConfirmCandidate,
    MemoryChange,
)
from pydantic import ValidationError
from test_socai2_investigation_inflow import batch, member
from test_socai2_investigation_recheck import (
    frozen as frozen,  # noqa: PLC0414
)
from test_socai2_investigation_recheck import (
    linked as linked,  # noqa: PLC0414
)
from test_socai2_investigation_recheck import (
    profile as profile,  # noqa: PLC0414
)
from test_socai2_investigation_recheck import (
    run as run,  # noqa: PLC0414
)


async def setup_candidate(store, monkeypatch):
    state = store.state
    target = getattr(store, "target", store)
    question = state.questions[0]
    catalog = build_catalog(target.run_id, target.artifact_id, target.context)
    selection = Selection(question, catalog.questions[int(store is not target)])
    settings = ContextProfile(
        max_packet_bytes=65536,
        max_concurrency=1,
        use_history=False,
        observation_paths=[target.field().path],
    )
    rows = {str(row["alert_id"]): row for row in target.rows}
    work = ContextWork(
        None, uuid4(), state, target.context, [selection], rows, settings
    )
    numbers = work.plan(await work.required(), await work.recall())
    for number in numbers:
        work.render(number)
    case = {
        "handling_status": "open",
        "scope_revision": target.context.case.get("scope_revision", 1),
    }
    context = PreparedContext(
        artifact_id=uuid4(),
        case_id=state.case_id,
        run_id=target.run_id,
        context_artifact_id=target.artifact_id,
        sequence=state.sequence,
        scope_revision=case["scope_revision"],
        actor_id=target.actor_id,
        captured_at=target.context.captured_at,
        profile=settings,
        mode="single",
        coverage="complete",
        packets=work.finish(numbers),
        sources=work.sources,
        gaps=work.gaps,
        history=work.history,
    )
    _, mapping = project_questions(context)
    identity = analysis_id_for(state.case_id, context.artifact_id)
    source = CandidateSource(kind="single", analysis_id=identity)
    checks = [
        FieldCheck(
            ref=ref,
            direction="unknown" if store is not target else "support",
            reason=uuid4().hex,
        )
        for ref in mapping
    ]
    response = QuestionAnswer(
        question="q1",
        verdict="unresolved" if store is not target else "supported",
        answer=uuid4().hex,
        change_reason=uuid4().hex,
        gaps=[uuid4().hex],
        next_step=uuid4().hex,
        checks=checks,
    )
    review = QuestionReview(
        question="q1",
        question_id=question.question_id,
        version=question.version,
        status="candidate",
        answer=response,
        issues=[],
    )
    loaded = (review, mapping, uuid5(identity, REVIEW_SCHEMA), context)
    monkeypatch.setattr(candidates, "load_candidate", AsyncMock(return_value=loaded))
    pointer = AsyncMock(return_value=True)
    monkeypatch.setattr(candidates, "current_materials_match", pointer)
    monkeypatch.setattr(memory, "current_materials_match", pointer)
    monkeypatch.setattr(memory, "read_memory", AsyncMock(side_effect=lambda *a,**kw:state.model_copy(deep=True)))
    monkeypatch.setattr(memory, "append_event", AsyncMock())
    store.tenant_id = uuid4()
    monkeypatch.setattr(memory, "find_revisions", AsyncMock(return_value=[]))
    store.case = AsyncMock(return_value=case)
    store.receipt = AsyncMock(return_value=None)
    store.event = AsyncMock(return_value=uuid4())
    store.save_input_artifact = AsyncMock()
    store.now = AsyncMock(return_value=datetime.now(UTC))
    actor = SimpleNamespace(user_id=uuid4(), snapshot=dict)

    @asynccontextmanager
    async def transaction(tenant_id, **kwargs):
        yield store

    service = SimpleNamespace(transaction=transaction, actor=AsyncMock())
    view = await CaseService.read_investigation_candidate(
        service, uuid4(), state.case_id, source, question.question_id
    )
    assert view.answer == response and pointer.await_args.kwargs == {"lock": False}
    decisions = [
        CandidateMemberCheck(
            ref=next(e.ref for e in view.fields if e.field.alert_id == c.alert_id),
            finding=c.finding,
            reason=c.reason,
        )
        for c in getattr(store, "checks", [])
    ]
    request = ConfirmCandidate(
        operation_key=uuid4(),
        question_id=question.question_id,
        expected_version=question.version,
        source=source,
        reason=uuid4().hex,
        checks=decisions,
    )

    async def submit(command=request):
        return await CaseService.write_investigation_memory(
            service, uuid4(), state.case_id, command, actor=actor
        )

    def saved():
        store.save_input_artifact.assert_awaited_once()
        return MemoryChange.model_validate(store.save_input_artifact.await_args.args[3])

    return SimpleNamespace(
        submit=submit,
        saved=saved,
        view=view,
        request=request,
        case=case,
        pointer=pointer,
        review=review,
        context=context,
    )


async def test_confirmation_after_assignment_and_other_question_is_idempotent(
    run, monkeypatch
):
    await run.submit(run.question())
    job = await setup_candidate(run, monkeypatch)
    run.members = AsyncMock(return_value=set(run.state.questions[0].origin.scope.alert_ids))
    await run.submit(
        AssignQuestion(
            operation_key=uuid4(),
            question_id=job.request.question_id,
            expected_assignment_version=0,
            assignee_id=None,
        )
    )
    await run.submit(run.question(1))
    receipt = await job.submit()
    assert job.pointer.await_args.kwargs == {"lock": True}
    change = job.saved()
    apply_change(run.state, change)
    current, other = run.state.questions
    assert (
        current.version == 2 and current.assignment_version == 1 and other.version == 1
    )
    answer = current.current_answer
    assert (
        answer.answer == job.view.answer.answer
        and answer.support
        and not answer.counter
    )
    assert answer.confirmation.reason == job.request.reason
    assert answer.confirmation.sequence == job.view.sequence < receipt.sequence - 1
    assert answer.confirmation.result_artifact_id == job.view.result_artifact_id
    with pytest.raises(StoreError, match="memory_candidate_stale"):
        await job.submit(job.request.model_copy(update={"operation_key": uuid4()}))
    run.receipt.return_value = run.event.await_args.args[4]
    job.case["handling_status"] = "resolved"
    assert await job.submit() == receipt
    with pytest.raises(StoreError, match="operation_key_conflict"):
        await job.submit(job.request.model_copy(update={"reason": uuid4().hex}))
    with pytest.raises(ValidationError):
        ConfirmCandidate.model_validate(
            {**job.request.model_dump(), "answer": uuid4().hex}
        )
    run.save_input_artifact.assert_awaited_once()


@pytest.mark.parametrize(
    "reason,code",
    [
        ("pointer", "memory_material_changed"),
        ("version", "memory_version_conflict"),
        ("arrival", "memory_candidate_stale"),
        ("revision", "memory_revision_pending"),
        ("closed", "resolved_case_memory_read_only"),
        ("frozen", "memory_candidate_stale"),
    ],
)
async def test_confirmation_rechecks_latest_state(run, monkeypatch, reason, code):
    await run.submit(run.question())
    job = await setup_candidate(run, monkeypatch)
    command = job.request
    if reason == "pointer":
        job.pointer.return_value = False
    elif reason == "version":
        command = command.model_copy(update={"expected_version": 2})
    elif reason == "arrival":
        apply_change(run.state, prepare_inflow(run.state, batch(run, member())))
    elif reason == "revision":
        run.state.questions[0].pending_revision_sequences.append(run.state.sequence)
    elif reason == "closed":
        job.case["handling_status"] = "resolved"
    elif reason == "frozen":
        job.context.sources["q1"]["answer_sequence"] = run.state.sequence
    with pytest.raises(StoreError, match=code):
        await job.submit(command)
    run.save_input_artifact.assert_not_awaited()


async def test_unknown_needs_explicit_member_findings_and_preserves_both(
    linked, monkeypatch
):
    job = await setup_candidate(linked, monkeypatch)
    await job.submit()
    change = job.saved()
    info = change.payload.confirmation
    assert {m.model_direction for m in info.members} == {"unknown"}
    assert [m.ref for m in info.members] == [c.ref for c in job.request.checks]
    assert [c.finding for c in change.payload.recheck.checks] == [
        c.finding for c in linked.checks
    ]
    for invalid in (
        {"version": info.version + 1},
        {"members": info.members[1:]},
        {"result_artifact_id": uuid4()},
        {"run_id": uuid4()},
    ):
        bad = change.model_copy(
            update={
                "payload": change.payload.model_copy(
                    update={"confirmation": info.model_copy(update=invalid)}
                )
            }
        )
        with pytest.raises(StoreError, match="memory_history_invalid"):
            apply_change(linked.state, bad)
    apply_change(linked.state, change)
    current = linked.state.questions[0]
    answer = current.current_answer
    assert current.pending_inflow_sequences == [] and current.applicability == "current"
    assert answer.verdict == "unresolved" and answer.gaps == job.view.answer.gaps
    assert answer.next_step == job.view.answer.next_step
    assert len(answer.support) == len(answer.counter) == 1


@pytest.mark.parametrize(
    "fault", ["missing", "extra", "unknown_ref", "background", "conflict", "settled"]
)
async def test_no_implicit_or_conflicting_member_finding(linked, monkeypatch, fault):
    job = await setup_candidate(linked, monkeypatch)
    decisions = list(job.request.checks)
    expected = "memory_candidate_coverage"
    if fault == "missing":
        decisions.pop()
    elif fault == "extra":
        decisions.append(decisions[0])
    elif fault == "unknown_ref":
        decisions[0] = decisions[0].model_copy(update={"ref": uuid4().hex})
    else:
        expected = "memory_candidate_direction"
        answer = job.review.answer
        if fault == "settled":
            answer = answer.model_copy(update={"verdict": "supported"})
        else:
            check = next(c for c in answer.checks if c.ref == decisions[0].ref)
            answer.checks[answer.checks.index(check)] = check.model_copy(
                update={"direction": "counter" if fault == "conflict" else "context"}
            )
        candidates.load_candidate.return_value = (
            job.review.model_copy(update={"answer": answer}),
            *candidates.load_candidate.return_value[1:],
        )
    with pytest.raises(StoreError, match=expected):
        await job.submit(job.request.model_copy(update={"checks": decisions}))
    linked.save_input_artifact.assert_not_awaited()


@pytest.mark.parametrize("fault, reason", [
    ("label", "memory_observation_required"),
    ("opposite", "memory_observation_required"),
    ("counter_missing", "memory_observation_required"),
    ("duplicate_check", "memory_candidate_invalid"),
    ("duplicate_field", "memory_candidate_invalid"),
    ("missing_field", "memory_candidate_invalid"),
    ("missing_gap", "memory_candidate_followup_required"),
    ("missing_action", "memory_candidate_followup_required"),
])
async def test_confirm_requires_unique_directional_observation_or_followup(run, monkeypatch, fault, reason):
    from app.socai2.investigation_confirmation import confirmation_command

    await run.submit(run.question())
    job = await setup_candidate(run, monkeypatch)
    question = run.state.questions[0]
    preview = job.view.model_copy(deep=True)
    answer = preview.answer
    assert answer.verdict == "supported" and preview.fields and answer.checks
    if fault == "label":
        preview.fields[:] = [f.model_copy(update={"field": f.field.model_copy(update={"role": "source_label"})})
                             for f in preview.fields]
    elif fault == "opposite":
        answer.checks[:] = [c.model_copy(update={"direction": "counter"}) for c in answer.checks]
    elif fault == "counter_missing":
        preview = preview.model_copy(update={"answer": answer.model_copy(update={"verdict": "refuted"})})
    elif fault == "duplicate_check":
        answer.checks.append(answer.checks[0])
    elif fault == "duplicate_field":
        preview.fields.append(preview.fields[0])
    elif fault == "missing_field":
        preview.fields.pop()
    else:
        pending = answer.model_copy(update={"verdict": "unresolved",
            "gaps": [] if fault == "missing_gap" else [uuid4().hex],
            "next_step": None if fault == "missing_action" else uuid4().hex})
        preview = preview.model_copy(update={"answer": pending})
    with pytest.raises(StoreError, match=reason):
        confirmation_command(question, job.request, preview)
    run.save_input_artifact.assert_not_awaited()
    # The unchanged, independently bound preview is still usable.
    command, _ = confirmation_command(question, job.request, job.view)
    assert command.verdict == "supported" and command.support
