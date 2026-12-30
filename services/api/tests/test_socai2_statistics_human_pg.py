"""Saved manual decisions and assignment histories in isolated PostgreSQL."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
import test_socai2_experience_recommendations_pg as reviews
from app.models.tenant import User
from app.socai2 import statistics_human as human
from app.socai2.case_adoption_contracts import HumanAssessmentRequest
from app.socai2.human_task_contracts import TaskCreate, TaskEdit
from app.socai2.human_task_service import HumanTaskService
from app.socai2.statistics_contracts import StatisticsQuery
from app.socai2.statistics_core import aggregate
from sqlalchemy import insert, text

flow = reviews.flow


async def _read(service, tenant, **kwargs):
    async with service.transaction(tenant, readonly=True) as store:
        await store.db.execute(text("SET LOCAL ROLE socai2_reader"))
        query = StatisticsQuery(**kwargs)
        at = query.as_of or await store.now()
        return aggregate("human", human, await human.load(store, query, at), query, at)


@reviews.changes.reviews
@pytest.mark.asyncio
async def test_batch_and_saved_directions(flow):
    f = flow
    for aid in (f.moving, f.other):
        await reviews.material(f, aid)
    async with reviews.client(f) as api:
        await reviews.feedback(api, f.moving, f.other)
        first = await _read(
            f.cases, f.tenant, dimension="action", group="alert_feedback_recorded"
        )
        assert first.summary["operations"].value == 1
        assert first.summary["intervened_objects"].value == 2
        await reviews.feedback(api, f.moving, disposition="true_positive")
        await reviews.feedback(api, f.other, disposition="benign")
    page = await _read(f.cases, f.tenant)
    assert page.summary["feedback"].value == 4
    assert page.summary["overturns"].value == 1
    assert page.summary["overturn_rate"].value == 0.5
    assert page.summary["recommendations"].value == len(await reviews.read(f))
    assert (await _read(f.cases, f.tenant, as_of=first.as_of)).summary[
        "feedback"
    ].value == 2

    cid = await f.create(incident_ids=[f.old])
    for verdict in ("benign", "false_positive", "malicious"):
        async with f.cases.transaction(f.tenant, readonly=True) as store:
            case = await store.case(cid, lock=False)
        request = HumanAssessmentRequest(
            operation_key=uuid4(),
            expected_assessment_id=case["current_assessment_id"],
            expected_scope_revision=case["scope_revision"],
            human_verdict=verdict,
            reason=uuid4().hex,
            conclusion=uuid4().hex,
        )
        await f.cases.create_human_assessment(f.tenant, cid, request, actor=f.actor)
    decisions = await _read(f.cases, f.tenant, dimension="subject", group="case")
    assert decisions.summary["feedback"].value == 3
    assert decisions.summary["overturn_rate"].value == 0.5


@reviews.changes.reviews
@pytest.mark.asyncio
async def test_delegations_as_of_revision(flow):
    f = flow
    cid = await f.create(incident_ids=[f.old])
    tasks = HumanTaskService(f.cases.sessions)
    other = uuid4()
    async with tasks.transaction(f.tenant) as store:
        case = await store.case(cid, lock=False)
        members = await store.members(cid)
        await store.db.execute(
            insert(User.__table__).values(
                id=other,
                tenant_id=f.tenant,
                username=other.hex,
                email=f"{other.hex}@example.invalid",
                hashed_password=uuid4().hex,
                is_active=True,
            )
        )
    core = {
        "expected_scope_revision": case["scope_revision"],
        "title": uuid4().hex,
        "due_at": datetime.now(UTC) - timedelta(hours=1),
    }

    async def create(person):
        body = TaskCreate(**core, operation_key=uuid4(), assignee_id=person)
        return (await tasks.write(f.tenant, cid, body, actor=f.actor)).task

    async def edit(task, **updates):
        body = TaskEdit(
            **core,
            operation_key=uuid4(),
            assignee_id=f.actor.user_id,
            expected_row_version=task.row_version,
            **updates,
        )
        return (
            await tasks.write(f.tenant, cid, body, actor=f.actor, task_id=task.id)
        ).task

    one = await create(other)
    two = await create(f.actor.user_id)
    before = await _read(f.cases, f.tenant)
    changed = await edit(one)
    await edit(
        changed,
        state="completed",
        result_text=uuid4().hex,
        result_scope={
            "kind": "selected_alerts",
            "alert_ids": list(members),
            "object_keys": [],
            "window_start": None,
            "window_end": None,
            "limitations": [],
        },
    )
    await edit(two, state="cancelled")
    old = await _read(f.cases, f.tenant, as_of=before.as_of)
    assert old.summary["overdue"].value == old.summary["outstanding"].value == 2
    assert old.summary["reassignments"].value == 0
    current = (await _read(f.cases, f.tenant)).summary
    assert current["delegations"].value == 2
    assert (
        current["reassignments"].value
        == current["completed"].value
        == current["cancelled"].value
        == 1
    )
    assert (
        current["completion_rate"].value == current["completion_rate"].denominator == 1
    )
    assert current["completion_seconds"].valid == 1
    assert current["overdue"].value == current["outstanding"].value == 0
