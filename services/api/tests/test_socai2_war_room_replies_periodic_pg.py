"""Run against a disposable PG tenant and Redis namespace, once per reply target."""

from datetime import timedelta
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from app.models import socai2 as m
from app.socai2 import case_update_scanner
from app.socai2.analysis_dispatch_store import (
    DispatchRepository,
    preparation_skip_reason,
)
from app.socai2.analysis_dispatch_types import Completion, Outcome
from app.socai2.analysis_dispatcher import AnalysisDispatcher, AttemptContext
from app.socai2.baseline_contracts import Impact, MemberDelivery, Publication
from app.socai2.human_task_contracts import TaskCreate, TaskReference
from app.socai2.investigation_memory_contracts import OpenQuestion
from app.socai2.investigation_periodic import read_registration
from app.socai2.investigation_reply_contracts import (
    AssessmentTarget,
    QuestionTarget,
    ReplyBody,
)
from sqlalchemy import select
from test_socai2_case_preparation_pg import material_ids, scan, subject
from test_socai2_human_feedback_source_scope_pg import setup_case
from test_socai2_investigation_memory import answer


async def _baseline(executor, repo, actor):
    """Persist a fixture publication on a real C1. No execution or AI gateway."""
    service, tenant = executor.service, repo.tenant_id
    created, aids, mids = await setup_case(service, tenant, actor)
    allocation = created.allocations[0]
    cid = created.primary_case_id
    task = await repo.task(allocation.initial_task.task_id)
    attempt = await repo.prepare(task, started_at=await repo.now())
    material = await executor.load(task)
    attempt = await repo.begin(task, material, attempt_id=attempt["id"])
    claim = await executor.prepare(AttemptContext(repo, task, attempt))
    catalog = await service.read_investigation_catalog(tenant, cid, claim.run_id)
    source = next(q for q in catalog.questions if q.role == "business")
    await service.write_investigation_memory(
        tenant,
        cid,
        OpenQuestion(
            operation_key=uuid4(),
            run_id=claim.run_id,
            context_artifact_id=catalog.context_artifact_id,
            question_key=source.question_id,
            proposition=uuid4().hex,
            next_step=uuid4().hex,
        ),
        actor=actor,
    )
    (question,) = (await service.read_investigation_memory(tenant, cid)).questions
    await service.write_investigation_memory(
        tenant,
        cid,
        answer(
            question, verdict="unresolved", gaps=[uuid4().hex], next_step=uuid4().hex
        ),
        actor=actor,
    )
    await service.publish(
        tenant,
        cid,
        claim.run_id,
        Publication(
            operation_key=uuid4(),
            terminal_state="completed",
            stop_reason="completed",
            title=uuid4().hex,
            conclusion=uuid4().hex,
            conclusion_state="uncertain",
            conclusion_origin="model",
            validation_state="accepted",
            business_verdict="needs_review",
            closing_note=uuid4().hex,
            findings=[],
            questions=[],
            recommendations=[],
            change_kind="initial",
            change_summary=None,
            delivery_state="complete",
            case_impact=Impact(
                summary=None,
                supported_changes=[],
                cannot_generalize=[],
                affected_scope=catalog.scope,
                next_steps=[],
            ),
            members=[
                MemberDelivery(
                    alert_id=aids[0],
                    read_state="read",
                    assessment_state="unresolved",
                    conclusion_covered=True,
                    assessment=None,
                    limitations=None,
                    evidence_refs=[],
                )
            ],
        ),
    )
    await repo.finish(
        Completion(task, attempt["id"], await repo.now(), Outcome("completed"))
    )
    return cid, claim, attempt["id"], catalog.scope, mids[0]


async def run_checks(executor, tenant, actor, reader, queues, policy, target_kind):
    """The caller supplies a new tenant with two principals and local-only policies."""
    service, tasks = executor.service, executor.task_service
    repo = DispatchRepository(tasks, tenant)
    cid, claim, attempt_id, scope, mid = await _baseline(executor, repo, actor)
    assert reader.user_id != actor.user_id

    async def snapshot():
        async with tasks.transaction(tenant, readonly=True) as store:
            state = await subject(store, cid)
            assert state["last_completed_attempt_id"] == attempt_id
            assert (await store.automatic_status("case", cid))["eligible"]
            case = await store.case(cid, lock=False)
            rows = await material_ids(store)
            for table in (
                m.AnalysisTasks,
                m.AnalysisAttempts,
                m.Tasks,
                m.TaskRevisions,
            ):
                rows[table] = set(
                    await store.db.scalars(
                        select(table.id).where(table.tenant_id == tenant)
                    )
                )
            material = await executor.load_in_store(store, cid, automatic=True)
            assert material.unchanged_from_attempt_id == attempt_id
            assert await preparation_skip_reason(store, state, material) == "no_changes"
        return (
            state["next_check_at"],
            case["current_assessment_id"],
            rows,
            material.digest,
            await service.read_assessment_history(tenant, cid),
            await service.read_investigation_memory(tenant, cid),
            await service.read_investigation_war_room(tenant, cid),
        )

    before = await snapshot()
    due, assessment_id, _, original_digest, history, memory, room = before
    async with tasks.transaction(tenant, readonly=True) as store:
        assert (await store.automatic_status("case", cid, observed_at=due))["eligible"]
    (original,) = history.items
    (question,) = memory.questions
    assert original.id == assessment_id and question.applicability == "current"
    assert (
        question.current_answer
        and room.questions[0].current.answer == question.current_answer.answer
    )
    target = {
        "assessment": AssessmentTarget(kind="assessment", assessment_id=assessment_id),
        "question": QuestionTarget(
            kind="question", question_id=question.question_id, version=question.version
        ),
    }[target_kind]
    body = ReplyBody(operation_key=uuid4(), target=target, body=uuid4().hex)
    dispatch = AnalysisDispatcher(
        repo, queues, policy, {"case_investigation": executor}, clock=lambda: due
    )
    await dispatch.start()
    saved = await service.reply_to_war_room(tenant, cid, body, actor=actor)
    assert saved.author_id == actor.user_id and saved.author_name_snapshot == actor.name
    assert saved.body == body.body
    assert saved.target.model_dump(exclude={"revision"}) == target.model_dump()
    if target_kind == "assessment":
        assert saved.target.revision == original.revision
    assert await snapshot() == before

    async def read_back():
        for viewer in (actor, reader):
            page = await service.read_war_room_replies(tenant, cid, actor=viewer)
            (item,) = page.items
            assert page.total == 1 and item.is_current
            assert item.model_dump(exclude={"is_current"}) == saved.model_dump()

    await read_back()
    # A scan error must not masquerade as a successful empty tick.
    guard = AsyncMock(side_effect=AssertionError("unexpected execution"))
    with (
        patch.object(executor, "execute", guard),
        patch.object(executor, "load_in_store", wraps=executor.load_in_store) as load,
        patch.object(case_update_scanner.LOG, "warning") as unavailable,
    ):
        result = await dispatch.tick()
        assert result["periodic_checks"] == {
            "checked": 1,
            "submitted": 0,
            "allocations": 0,
        }
        assert not result.get("dependency_unavailable") and not result["running"]
        assert not dispatch.receipts and not await repo.pending_tasks(
            1, all_waiting=True
        )
        load.assert_awaited_once()
        unavailable.assert_not_called()
        guard.assert_not_called()
    after = await snapshot()
    assert after[0] == due + timedelta(seconds=tasks.policy.case_check_interval_seconds)
    assert after[1:] == before[1:]
    await read_back()

    # Only a separate, completed task with applicable source material should
    # change the work set. Stop after admission, before any execution.
    feedback = await service.write(
        tenant,
        cid,
        TaskCreate(
            operation_key=uuid4(),
            expected_scope_revision=claim.scope_revision,
            title=uuid4().hex,
            state="completed",
            result_text=uuid4().hex,
            result_scope=scope,
            source_refs=[TaskReference(type="alert_material", id=mid)],
        ),
        actor=actor,
    )
    assert not await repo.pending_tasks(1, all_waiting=True)
    await scan(executor, tenant, cid, submitted=True)
    (task,) = await repo.pending_tasks(2, all_waiting=True)
    assert (task["subject_id"], task["source"], task["intent"]) == (
        cid,
        "periodic",
        "check",
    )
    assert await repo.eligibility(task["id"]) == "ready"
    async with tasks.transaction(tenant, readonly=True) as store:
        assert await read_registration(store, cid, task["id"])
        current = await executor.load_in_store(store, cid, automatic=True)
        assert current.digest == task["observed_input_digest"] != original_digest
        assert set(current.value["human_feedback"]) == {str(feedback.task.id)}
        assert (
            await preparation_skip_reason(store, await subject(store, cid), current)
            is None
        )
