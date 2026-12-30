"""Case management and collaboration across committed transactions."""

from uuid import uuid4

import pytest
from app.socai2.baseline_contracts import Scope
from app.socai2.baseline_store import StoreError
from app.socai2.case_attack_chain import ChainReviewRequest
from app.socai2.case_comment_contracts import CaseCommentCreate
from app.socai2.case_comments import CaseCommentService
from app.socai2.case_management import manage_case, read_management
from app.socai2.case_management_contracts import CaseCloseRequest
from app.socai2.human_task_contracts import TaskCreate, TaskEdit
from app.socai2.human_task_service import HumanTaskService
from test_socai2_manual_questions_pg import manual_case as manual_case  # noqa: PLC0414
from test_socai2_manual_questions_pg import pytestmark as pytestmark  # noqa: PLC0414


async def test_management_while_waiting_for_receipt(manual_case, monkeypatch):
    flow, _, initial = manual_case
    finish = flow.repo.finish

    async def before_finish(completion):
        pending = await read_management(flow.read, flow.tenant, flow.cid)
        assert not pending.blocking_runs and not pending.can_close
        await finish(completion)

    monkeypatch.setattr(flow.repo, "finish", before_finish)
    rid = await flow.execute(initial)
    ready = await read_management(flow.read, flow.tenant, flow.cid)
    assert ready.can_close
    request = ChainReviewRequest(
        operation_key=uuid4(),
        assessment_id=ready.case.current_assessment_id,
        run_id=rid,
        version_id=uuid4(),
        item_id=uuid4().hex * 2,
        decision="confirm",
        evidence=[0],
        reason="核对来源",
    )
    outsider = flow.actor.model_copy(update={"user_id": uuid4()})
    with pytest.raises(StoreError, match="case_actor_not_in_tenant") as error:
        await flow.service.review_attack_chain(
            flow.tenant, flow.cid, request, actor=outsider
        )
    assert error.value.status == 403


async def test_close_after_collaboration_then_finish_existing_task(manual_case):
    flow, _, initial = manual_case
    await flow.execute(initial)
    tenant, cid, actor = flow.tenant, flow.cid, flow.actor
    tasks = HumanTaskService(flow.service.sessions)
    comments = CaseCommentService(flow.service.sessions)
    case = (await read_management(flow.read, tenant, cid)).case
    create = TaskCreate(
        operation_key=uuid4(),
        expected_scope_revision=case.scope_revision,
        title="核对范围",
    )
    task = (await tasks.write(tenant, cid, create, actor=actor)).task
    note = CaseCommentCreate(operation_key=uuid4(), body="已分工")
    saved = await comments.create(tenant, cid, note, actor=actor)
    pending = await read_management(flow.read, tenant, cid)
    assert pending.requires_open_task_confirmation
    assert pending.case.business_updated_at > case.business_updated_at
    close = CaseCloseRequest(
        operation_key=uuid4(),
        expected_row_version=case.row_version,
        acknowledge_open_tasks=True,
        reason="确认后续补充核对结果",
    )
    closed = await manage_case(
        flow.service, tenant, cid, close, actor, action="case_closed"
    )
    assert closed.case.row_version == case.row_version + 1
    assert await comments.create(tenant, cid, note, actor=actor) == saved
    with pytest.raises(StoreError, match="case_reopen_required"):
        await comments.create(
            tenant, cid, note.model_copy(update={"operation_key": uuid4()}), actor=actor
        )
    with pytest.raises(StoreError, match="case_reopen_required"):
        await tasks.write(
            tenant,
            cid,
            create.model_copy(update={"operation_key": uuid4()}),
            actor=actor,
        )

    complete = TaskEdit(
        operation_key=uuid4(),
        title=create.title,
        expected_scope_revision=case.scope_revision,
        expected_row_version=task.row_version,
        state="completed",
        result_text="核对完成",
        result_scope=Scope(
            kind="whole_case",
            alert_ids=list(flow.members),
            object_keys=[],
            window_start=None,
            window_end=None,
            limitations=[],
        ),
    )
    await tasks.write(tenant, cid, complete, actor=actor, task_id=task.id)
    result = await HumanTaskService(flow.read.sessions).read(tenant, cid, task.id)
    assert (
        result.current.result_text == complete.result_text
        and result.current.state == "completed"
    )
    reopen = TaskEdit(
        operation_key=uuid4(),
        title=create.title,
        expected_scope_revision=case.scope_revision,
        expected_row_version=result.row_version,
        state="in_progress",
    )
    with pytest.raises(StoreError, match="case_reopen_required"):
        await tasks.write(tenant, cid, reopen, actor=actor, task_id=task.id)
    final = await read_management(flow.read, tenant, cid)
    assert final.can_reopen and final.open_task_count == 0
    assert final.case.business_updated_at == closed.case.business_updated_at
    assert final.case.row_version == closed.case.row_version
