"""Versioned analyst scope changes and explicit selection of one observed alert."""

from pydantic import ValidationError
from sqlalchemy import insert, select, update

from .baseline_store import CA, A, C, StoreError
from .case_allocation import Allocator, X, editable, lock_chains
from .case_opening_goal import read_opening
from .case_preparation import PREPARATIONS, read
from .case_preparation_contracts import (
    CasePreparation,
    CaseSelectedAlert,
    ProactiveCaseCreate,
)
from .case_relations import record, replay
from .investigation_plan import read as read_plan


async def checked_plan(store, cid, request):
    plan = await read_plan(store, cid)
    if (plan.scope_version, plan.plan_version) != (
        request.scope_version,
        request.plan_version,
    ):
        raise StoreError("case_scope_revision_conflict")
    return plan


async def change_scope(store, cid, request, actor):
    case = await store.case(cid)
    action = "case_scope_changed"
    previous = await replay(store, cid, request, actor, action, CasePreparation)
    if previous:
        return previous
    editable(case)
    plan = await checked_plan(store, cid, request)
    prep = await read(store, cid)
    scope = prep.scope
    if scope:
        values = scope.model_dump()
    else:
        opening = await read_opening(store, cid)
        goal = opening.opening_goal.proposition if opening else request.goal
        values = {
            "title": case["title"],
            "goal": goal,
            "operation_key": request.operation_key,
        }
    if request.goal is not None and request.goal != values["goal"]:
        raise StoreError("case_opening_goal_conflict")
    if request.accept_suggestion:
        if (
            request.object
            or not scope
            or not plan.suggestion
            or plan.suggestion in [scope.object, *scope.additional_objects]
        ):
            raise StoreError("case_scope_suggestion_unavailable")
        values["additional_objects"] = [*scope.additional_objects, plan.suggestion]
    values.update(
        request.model_dump(
            include={"object", "time_from", "time_to"}, exclude_none=True
        )
    )
    try:
        revised = ProactiveCaseCreate.model_validate(values)
    except ValidationError:
        raise StoreError("invalid_input", 422) from None
    if revised == scope or revised.object in revised.additional_objects:
        raise StoreError("invalid_input", 422)
    authorized = (
        prep.origin != "proactive"
        or prep.status == "started"
        or prep.increment_authorized
    )
    receipt = CasePreparation(
        case_id=cid,
        origin=prep.origin,
        scope_version=prep.scope_version + 1,
        status="pending",
        scope=revised,
        increment_authorized=authorized,
        reason=request.reason,
    )
    await store.db.execute(
        insert(PREPARATIONS).values(
            tenant_id=store.tenant_id,
            case_id=cid,
            scope_version=receipt.scope_version,
            scope=revised.model_dump(mode="json", exclude_none=True),
            actor_id=actor.user_id,
            origin=prep.origin,
            increment_authorized=authorized,
            reason=request.reason,
        )
    )
    await store.db.execute(
        update(C)
        .where(*store.where(C, C.c.id == cid))
        .values(row_version=C.c.row_version + 1, business_updated_at=await store.now())
    )
    return await record(store, cid, request, actor, action, receipt)


async def select_alert(store, cid, request, actor, policy, task_policy):
    root = (await lock_chains(store, [cid]))[cid]
    case = await store.case(cid)
    action = "case_alert_selected"
    previous = await replay(store, cid, request, actor, action, CaseSelectedAlert)
    if previous:
        return previous
    editable(case)
    if (await store.case(root))["receiving_case_id"] != cid:
        raise StoreError("case_receiver_changed")
    plan = await checked_plan(store, cid, request)
    aid = request.alert_id
    if not any(
        item.alert_id == str(aid) and item.material_id == str(request.material_id)
        for item in plan.alerts
    ):
        raise StoreError("case_alert_not_candidate")
    alert = await store.one(
        select(A.c.latest_material_id)
        .where(*store.where(A, A.c.id == aid))
        .with_for_update()
    )
    if not alert or alert["latest_material_id"] != request.material_id:
        raise StoreError("case_alert_material_changed")
    chain = select(C.c.id).where(*store.where(C, C.c.continuation_root_case_id == root))
    for table, code in ((X, "case_alert_excluded"), (CA, "case_alert_already_member")):
        if await store.one(
            select(table.c.alert_id)
            .where(
                *store.where(table, table.c.case_id.in_(chain), table.c.alert_id == aid)
            )
            .limit(1)
        ):
            raise StoreError(code)
    members = await store.members(cid)
    if len(members) >= policy.max_alerts:
        raise StoreError("case_receiver_full")
    allocator = Allocator(
        store, policy, task_policy, actor, request.operation_key, root
    )
    prep = await read(store, cid)
    receiver = await allocator.allocate(
        cid, {aid}, {}, bind_source=prep.origin == "proactive" and not members
    )
    if receiver != cid:
        raise StoreError("case_receiver_changed")
    # No successor is permitted here. Record the membership change in investigation memory.
    await allocator.receipt(cid, cid, receiver)
    receipt = CaseSelectedAlert(
        case_id=cid, **request.model_dump(exclude={"operation_key"})
    )
    return await record(store, cid, request, actor, action, receipt)
