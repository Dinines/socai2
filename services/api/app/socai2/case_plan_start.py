"""Bind one approved object scope to one durable Case task under the Case lock."""

import json
from uuid import uuid4

from sqlalchemy import text, update

from .analysis_task_store import AnalysisTaskStore
from .baseline_store import StoreError
from .case_allocation import editable
from .case_preparation import PREPARATIONS, current
from .case_preparation_contracts import CasePlanStart, ProactiveCaseCreate
from .case_scope import checked_plan
from .investigation_plan import read as read_plan


async def for_task(store, task_id):
    return await store.one(
        text("""
        SELECT * FROM socai2.case_plan_starts WHERE tenant_id=:tenant AND task_id=:task
    """).bindparams(tenant=store.tenant_id, task=task_id)
    )


async def lookup(store, cid, scope):
    return await store.one(
        text("""
        SELECT s.*,t.state FROM socai2.case_plan_starts s
        JOIN socai2.analysis_tasks t ON t.tenant_id=s.tenant_id AND t.id=s.task_id
        WHERE s.tenant_id=:tenant AND s.case_id=:cid AND s.scope_version=:scope
    """).bindparams(tenant=store.tenant_id, cid=cid, scope=scope)
    )


def receipt(row):
    return CasePlanStart(
        case_id=row["case_id"],
        scope_version=row["scope_version"],
        plan_version=row["plan_version"],
        task_id=row["task_id"],
        state=row["state"],
        report=row["report"],
        questions=[q["question"] for q in row["questions"]],
    )


async def read(store, cid):
    plan = await read_plan(store, cid)
    row = await lookup(store, cid, plan.scope_version)
    if row:
        return receipt(row)
    return CasePlanStart(
        case_id=cid,
        scope_version=plan.scope_version,
        plan_version=plan.plan_version,
        task_id=None,
        state="not_started",
        questions=[],
        report=None,
    )


async def confirm(store, cid, request, actor, policy):
    case = await store.case(cid)
    questions = [{"question": q} for q in request.questions]
    prior = await lookup(store, cid, request.scope_version)
    if prior and prior["operation_key"] == request.operation_key:
        if (
            prior["actor_id"] != actor.user_id
            or prior["questions"] != questions
            or prior["plan_version"] != request.plan_version
        ):
            raise StoreError("operation_key_conflict")
        return receipt(prior)
    editable(case)
    plan = await checked_plan(store, cid, request)
    if prior:
        if prior["actor_id"] == actor.user_id and prior["questions"] == questions:
            return receipt(prior)
        raise StoreError("case_scope_revision_conflict")
    prep = await current(store, cid)
    if (
        not prep
        or prep["origin"] != "proactive"
        or prep["status"] != "awaiting_confirmation"
    ):
        raise StoreError("case_scope_revision_conflict")
    return await register(
        store, plan, actor.user_id, policy, request.operation_key, questions
    )


async def register(store, plan, actor_id, policy, operation_key=None, questions=None):
    """Caller holds Case lock. A scope change already authorizes its own increment."""
    increment = operation_key is None
    if increment and questions is None:
        # Carry only explicit questions when the new scope contains the old one.
        # Do not revive a model proposal or infer answer identity from its wording.
        prior = await store.one(
            text("""
            SELECT s.questions,p.scope FROM socai2.case_plan_starts s
            JOIN socai2.case_preparations p USING (tenant_id,case_id,scope_version)
            WHERE s.tenant_id=:tenant AND s.case_id=:cid AND s.scope_version<:version
            ORDER BY s.scope_version DESC LIMIT 1
        """).bindparams(
                tenant=store.tenant_id, cid=plan.case_id, version=plan.scope_version
            )
        )
        if prior and prior["questions"]:
            old = ProactiveCaseCreate.model_validate(prior["scope"])
            new = ProactiveCaseCreate.model_validate(
                (await current(store, plan.case_id))["scope"]
            )
            if (
                old.goal == new.goal
                and old.object == new.object
                and all(obj in new.additional_objects for obj in old.additional_objects)
                and new.time_from <= old.time_from
                and old.time_to <= new.time_to
            ):
                questions = prior["questions"]
    key = operation_key or uuid4()
    tasks = AnalysisTaskStore(store.db, store.tenant_id, policy)
    task, created = await tasks._accept(
        kind="case_investigation",
        subject_id=plan.case_id,
        intent="rerun" if increment else "initial",
        source="user",
        operation_key=key,
        submitted_by=actor_id,
        approved_scope=plan.scope_version,
    )
    if not created:
        raise StoreError("operation_key_conflict")
    await store.db.execute(
        text("""
        INSERT INTO socai2.case_plan_starts
        (tenant_id,case_id,scope_version,plan_version,task_id,actor_id,operation_key,questions)
        VALUES (:tenant,:cid,:scope,:version,:task,:actor,:key,CAST(:questions AS jsonb))
    """),
        {
            "tenant": store.tenant_id,
            "cid": plan.case_id,
            "scope": plan.scope_version,
            "version": plan.plan_version,
            "task": task["id"],
            "actor": actor_id,
            "key": key,
            "questions": json.dumps(questions or []),
        },
    )
    p = PREPARATIONS
    await store.db.execute(
        update(p)
        .where(
            *store.where(
                p, p.c.case_id == plan.case_id, p.c.scope_version == plan.scope_version
            )
        )
        .values(status="started")
    )
    return receipt(await lookup(store, plan.case_id, plan.scope_version))
