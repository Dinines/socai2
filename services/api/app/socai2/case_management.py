"""Case-locked management writes; no execution, migration or legacy writes."""
from sqlalchemy import func, select, update

from app.models.socai2 import TaskRevisions, Tasks

from . import subject_risk_management as risk_management
from .analysis_task_store import active_case_work
from .baseline_store import C, StoreError, digest, is_case_closed, require_open_case
from .case_management_contracts import CaseManagementReceipt, CaseManagementView
from .case_relationship_reader import case_view
from .case_service import USERS

T, V = Tasks.__table__, TaskRevisions.__table__


async def conditions(store, case_id):
    attempts, runs = await active_case_work(store, case_id)
    # A running attempt can still await a receipt after its Run has finished.
    active = [run for run in runs if run["state"] in {"running", "unknown"}]
    count = (await store.db.execute(select(func.count()).select_from(T.join(V,
        (V.c.tenant_id == T.c.tenant_id) & (V.c.case_id == T.c.case_id)
        & (V.c.task_id == T.c.id) & (V.c.id == T.c.current_revision_id)))
        .where(*store.where(T, T.c.case_id == case_id),
               V.c.state.in_(["not_started", "in_progress"])))).scalar_one()
    return active, count, bool(attempts)


async def read_management(service, tenant_id, case_id):
    async with service.transaction(tenant_id, readonly=True) as store:
        case = await store.case(case_id, lock=False)
        active, count, preparing = await conditions(store, case_id)
        closed = is_case_closed(case)
        return CaseManagementView(case=await case_view(store, case), open_task_count=count,
            blocking_runs=active, can_close=not closed and not (active or preparing), can_reopen=closed,
            requires_open_task_confirmation=not closed and count > 0)


async def manage_case(service, tenant_id, case_id, request, actor, *, action):
    intent = digest({"actor": str(actor.user_id), "request": request.model_dump(mode="json", exclude_unset=True)})
    async with service.transaction(tenant_id) as store:
        await service.actor(store, actor)
        case = await store.case(case_id)
        prior = await store.receipt(case_id, request.operation_key, action)
        if prior:
            if prior["request_hash"] != intent:
                raise StoreError("operation_key_conflict")
            return CaseManagementReceipt.model_validate(prior["outcome"])
        if case["row_version"] != request.expected_row_version:
            raise StoreError("case_row_version_conflict")
        now = await store.now()
        count = None
        if action == "case_management_updated":
            require_open_case(case)
            values = request.model_dump(exclude_unset=True, exclude={"operation_key", "expected_row_version",
                "severity", "severity_reason"} | risk_management.PRIORITY_FIELDS)
            if "owner_id" in values:
                owner = values["owner_id"]
                if owner is not None and not await store.one(select(USERS.c.id).where(
                    USERS.c.tenant_id == tenant_id, USERS.c.id == owner)):
                    raise StoreError("case_owner_not_in_tenant", 422)
                values.update(assignment_state="assigned" if owner else "unassigned", owner_source_value=None)
                values["assigned_at"] = (case["assigned_at"] if owner == case["owner_id"] else now) if owner else None
            values.update(await risk_management.values(store, "case", case, request, actor))
        elif action == "case_closed":
            if is_case_closed(case):
                raise StoreError("case_already_resolved")
            active, count, preparing = await conditions(store, case_id)
            if active or preparing:
                raise StoreError("case_active_run_prevents_close")
            if count and not (request.acknowledge_open_tasks and request.reason):
                raise StoreError("case_open_tasks_confirmation_required")
            values = {"handling_status": "resolved", "resolved_at": now,
                      "resolved_by": actor.user_id, "resolution_note": request.reason}
        elif action == "case_reopened":
            if not is_case_closed(case):
                raise StoreError("case_not_resolved")
            values = {"handling_status": "in_progress", "reopened_at": now,
                      "resolved_at": None, "resolved_by": None, "resolution_note": None}
        else:
            raise ValueError("unsupported Case management action")
        changed = any(case[k] != value for k, value in values.items())
        before = await case_view(store, case)
        if changed:
            await store.db.execute(update(C).where(*store.where(C, C.c.id == case_id)).values(
                **values, row_version=C.c.row_version + 1, business_updated_at=now))
        after = await case_view(store, await store.case(case_id, lock=False))
        out = CaseManagementReceipt(case=after, changed=changed)
        reasons = risk_management.reasons(request)
        await store.event(case_id, request.operation_key, actor.snapshot(), action,
            {"request_hash": intent, "outcome": out.model_dump(mode="json"),
             "reason": getattr(request, "reason", None), "open_task_count": count,
             "risk_reasons": reasons,
             "acknowledge_open_tasks": getattr(request, "acknowledge_open_tasks", None)},
            [("case_id", case_id, before.model_dump(mode="json"), after.model_dump(mode="json"))],
            activity_reason=next(iter(reasons.values()), None), activity_notes=[
                f"{field}: {reason}" for field, reason in reasons.items()],
            expected_version=request.expected_row_version, actual_version=after.row_version)
        return out
