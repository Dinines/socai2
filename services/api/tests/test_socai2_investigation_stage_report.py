"""Project only registered questions and formal answers from synthetic case memory."""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from app.socai2 import investigation_stage_report_store as reports
from app.socai2.baseline_contracts import Actor
from app.socai2.baseline_store import StoreError, digest, encoded
from app.socai2.investigation_catalog import build_catalog
from app.socai2.investigation_memory import apply_change, prepare_inflow
from app.socai2.investigation_memory_contracts import CorrectField, IncomingMember
from app.socai2.investigation_stage_report import StageReportRequest, assemble_report
from test_socai2_investigation_inflow import (
    batch,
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


def draft(run, catalog=None):
    return assemble_report(
        run.state,
        catalog or build_catalog(run.run_id, run.artifact_id, run.context),
        report_id=uuid4(),
        scope_revision=run.state.inflows[-1].scope_revision if run.state.inflows else 1,
        actor_id=run.actor_id,
        captured_at=datetime.now(UTC),
    )


async def test_requires_registered_questions_and_whole_catalog_covering_them(run):
    catalog = build_catalog(run.run_id, run.artifact_id, run.context)
    selected = catalog.model_copy(
        update={"scope": catalog.scope.model_copy(update={"kind": "selected_alerts"})}
    )
    with pytest.raises(StoreError, match="stage_report_no_questions") as error:
        draft(run, selected)
    assert error.value.status == 422
    opened = await run.submit(run.question(1))
    remaining = [
        a for a in catalog.alerts if a.alert_id not in opened.payload.scope.alert_ids
    ]
    missing = catalog.model_copy(
        update={
            "alerts": remaining,
            "scope": catalog.scope.model_copy(
                update={"alert_ids": [a.alert_id for a in remaining]}
            ),
        }
    )
    for incomplete in (selected, missing):
        with pytest.raises(StoreError, match="stage_report_scope_mismatch"):
            draft(run, incomplete)


async def test_open_and_unresolved_are_distinct_and_neither_implies_member_coverage(
    run,
):
    opened = [await run.submit(run.question(i)) for i in (1, 0)]
    reply = await run.submit(
        answer(
            run.state.questions[1],
            verdict="unresolved",
            gaps=[uuid4().hex],
            next_step=uuid4().hex,
        )
    )
    report = draft(run)
    assert report.publication == "draft"
    pending, formal = report.questions
    assert [q.origin for q in report.questions] == [c.payload for c in opened]
    assert pending.status == "unanswered" and pending.answer is None
    assert pending.next_step == pending.origin.next_step
    assert formal.status == "unresolved" and formal.answer == reply.payload
    assert (
        formal.pending_reasons == reply.payload.gaps
        and formal.next_step == reply.payload.next_step
    )
    assert {m.alert_id for m in report.members} == set(run.context.scope.alert_ids)
    assert not any(
        m.support_for or m.counter_for or m.pending_for or m.checked_for
        for m in report.members
    )


async def test_breakdown_keeps_opposite_directions_once_per_question_then_withdraws_both(
    run,
):
    for index in (0, 1):
        await run.submit(run.question(index))
    first, second = run.state.questions
    shared = [run.field(), run.field("/ocsf_json/process/name")]
    positive = await run.submit(answer(first, support=shared))
    negative = await run.submit(answer(second, verdict="refuted", counter=shared))
    before = draft(run)
    original = before.model_dump_json()
    assert [q.status for q in before.questions] == ["supported", "refuted"]
    assert [q.answer for q in before.questions] == [positive.payload, negative.payload]
    member = next(m for m in before.members if m.material_id == shared[0].material_id)
    assert member.support_for == [first.question_id] and member.counter_for == [
        second.question_id
    ]
    assert not member.checked_for and not member.pending_for

    correction = await run.submit(
        CorrectField(operation_key=uuid4(), field=shared[0], reason=uuid4().hex)
    )
    after = draft(run)
    for q, prior in zip(after.questions, before.questions, strict=True):
        assert q.status == "needs_review" and q.answer is None
        assert q.previous_answer_sequence == prior.answer.sequence
        assert q.correction_sequences == [correction.payload.sequence]
        assert correction.payload.reason in q.pending_reasons
    for m in after.members:
        assert not m.support_for and not m.counter_for and not m.checked_for
        expected = (
            [first.question_id, second.question_id]
            if m.alert_id == member.alert_id
            else []
        )
        assert len(m.pending_for) == len(expected) and set(m.pending_for) == set(
            expected
        )
    assert before.model_dump_json() == original


async def test_pending_members_are_intersected_with_selected_question_scope(run):
    opened = await run.submit(run.question(1))
    arrivals = [
        IncomingMember(
            alert_id=row["alert_id"], material_id=row["id"], revision=row["revision"]
        )
        for row in run.rows
    ]
    item = batch(run, *arrivals)
    apply_change(run.state, prepare_inflow(run.state, item))
    report = draft(run)
    (q,) = report.questions
    assert q.status == "needs_review" and q.pending_inflow_sequences == [item.sequence]
    assert q.origin.scope == opened.payload.scope
    assert len(q.origin.scope.alert_ids) < len(report.members) == len(arrivals)
    for m in report.members:
        assert m.pending_for == (
            [q.question_id] if m.alert_id in q.origin.scope.alert_ids else []
        )
        assert not m.checked_for


@pytest.mark.parametrize("fresh_catalog", [False, True])
async def test_changed_material_blocks_draft_before_review_is_recorded(
    run, monkeypatch, fresh_catalog
):
    await run.submit(run.question())
    await run.submit(answer(run.state.questions[0], support=[run.field()]))
    # The memory still cites the earlier material. Cover both a stale C1 and
    # a new C1 where the referenced field has changed but no review ran yet.
    first = run.rows[0]
    new = {
        **first,
        "id": uuid4(),
        "revision": first["revision"] + 1,
        "ocsf_json": {"process": {"pid": 1}},
    }
    run.context.case["scope_revision"] = 1
    if fresh_catalog:
        item = run.context.alerts[str(first["alert_id"])]
        item.alert["latest_material_id"] = str(new["id"])
        item.material.update(id=str(new["id"]), revision=new["revision"])
    current = [(r["alert_id"], r["id"]) for r in [new, *run.rows[1:]]]
    pointers = SimpleNamespace(all=lambda: current)
    revisions = SimpleNamespace(
        mappings=lambda: SimpleNamespace(all=lambda: [first, new])
    )
    store = SimpleNamespace(
        case=AsyncMock(return_value={"scope_revision": 1, "handling_status": "open"}),
        receipt=AsyncMock(return_value=None),
        read_context_record=run.read_context_record,
        where=lambda table, *args: args,
        db=SimpleNamespace(
            execute=AsyncMock(side_effect=[pointers, pointers, revisions])
        ),
        save_input_artifact=AsyncMock(),
        event=AsyncMock(),
    )
    monkeypatch.setattr(reports, "read_memory", AsyncMock(return_value=run.state))
    request = StageReportRequest(
        operation_key=uuid4(),
        run_id=run.run_id,
        context_artifact_id=run.artifact_id,
        expected_sequence=run.state.sequence,
    )
    actor = Actor(user_id=run.actor_id, name=uuid4().hex)
    with pytest.raises(StoreError, match="stage_report_basis_changed"):
        await reports.prepare_stage_report(store, run.state.case_id, request, actor)
    assert store.db.execute.await_count == (3 if fresh_catalog else 1)
    store.save_input_artifact.assert_not_awaited()
    store.event.assert_not_awaited()


async def test_historical_read_checks_its_index_against_the_exact_memory_prefix(
    run, monkeypatch
):
    run.context.case["scope_revision"] = 1
    await run.submit(run.question())
    report = draft(run)
    content = report.index().model_dump(mode="json")

    async def row(_query):
        return {
            "content_json": content,
            "material_state": "complete",
            "blob_ref": None,
            "size_bytes": len(encoded(content)),
            "sha256": digest(content),
            "created_by": report.actor_id,
            "captured_at": report.captured_at,
        }

    store = SimpleNamespace(
        where=lambda table, *args: args,
        one=row,
        read_context_record=run.read_context_record,
    )
    read = AsyncMock(return_value=run.state)
    monkeypatch.setattr(reports, "read_memory", read)
    assert (
        await reports.read_stage_report(store, report.case_id, report.report_id)
        == report
    )
    read.assert_awaited_once_with(store, report.case_id, report.sequence)
    # A well-formed artifact with the wrong question version is not this draft.
    content["questions"][0]["version"] += 1
    with pytest.raises(StoreError, match="stage_report_invalid"):
        await reports.read_stage_report(store, report.case_id, report.report_id)
