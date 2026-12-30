"""Case periodic producer; one dispatcher owns checks, allocation stays in its use case."""
import logging
from uuid import uuid4, uuid5

from sqlalchemy import and_, exists, select

from . import case_relations
from .analysis_task_store import A, S, T
from .baseline_store import CA, C
from .case_allocation import CI, IA, I, X
from .case_allocation_contracts import FollowIncident
from .investigation_periodic import REGISTERED, registration, scan_key

LOG = logging.getLogger(__name__)


class AutomaticCaseActor:
    user_id = None
    name = "Case update service"

    def snapshot(self):
        return {"type": "service", "user_id": None, "name_snapshot": None,
                "service_name": "socai2.case-updates", "service_version": "v1"}


async def refresh_current(executor, tenant_id, case_id, *, automatic):
    """Check version changes even when no new incident member can be allocated."""
    from .investigation_memory_store import refresh_revisions

    # Release Case and alert locks before follow_current acquires incident locks.
    async with executor.service.transaction(tenant_id) as store:
        await refresh_revisions(store, case_id, AutomaticCaseActor())
    return await follow_current(executor, tenant_id, case_id, automatic=automatic)


async def follow_current(executor, tenant_id, case_id, *, automatic):
    incident_policy = getattr(executor, "incident_policy", None) if automatic else None
    async with executor.service.transaction(tenant_id, readonly=True) as store:
        case = await store.case(case_id, lock=False)
        root = case["continuation_root_case_id"]
        chain = select(C.c.id).where(*store.where(C, C.c.continuation_root_case_id == root))
        owned = exists(select(CA.c.alert_id).where(*store.where(CA,
            CA.c.case_id.in_(chain), CA.c.alert_id == IA.c.alert_id)))
        excluded = exists(select(X.c.alert_id).where(*store.where(X,
            X.c.case_id.in_(chain), X.c.alert_id == IA.c.alert_id)))
        new_members = exists(select(IA.c.alert_id).where(*store.where(IA,
            IA.c.incident_id == I.c.id), ~owned, ~excluded))
        candidates = select(I.c.id).where(*store.where(I, I.c.active_case_id == case_id), new_members)
        # An explicit event link and the receiver pointer are both required.
        # Neither membership nor a capacity continuation depends on model I/O.
        candidates = candidates.where(exists(select(CI.c.incident_id).where(*store.where(CI,
            CI.c.case_id == case_id, CI.c.incident_id == I.c.id))))
        incidents = list((await store.db.execute(candidates.order_by(I.c.id))).scalars())
    receipts = []
    for iid in incidents:
        async with executor.service.transaction(tenant_id) as store:
            receipt = await case_relations.follow(store, case_id, iid,
                FollowIncident(operation_key=uuid4(), incident_id=iid), AutomaticCaseActor(),
                executor.allocation_policy, executor.task_service.policy, automatic=automatic,
                incident_policy=incident_policy)
            if receipt is not None:
                receipts.append(receipt)
    return receipts


async def recovered_input_key(store, case_id, stopped_task_id):
    """Under the Case lock, admit one check after a failure wholly before execution."""
    if stopped_task_id is None:
        return None
    attempts = select(A.c.id).where(*store.where(A, A.c.task_id == stopped_task_id))
    ended_before_execution = and_(
        A.c.local_state == "ended", A.c.local_ended_at.is_not(None), A.c.outcome == "failed",
        A.c.error_stage == "input", A.c.run_id.is_(None), A.c.input_artifact_id.is_(None),
        A.c.input_digest.is_(None))
    stopped = await store.one(select(T.c.id).where(*store.where(T, T.c.id == stopped_task_id,
        T.c.kind == "case_investigation", T.c.subject_type == "case", T.c.subject_id == case_id,
        T.c.state == "failed", T.c.ended_at.is_not(None), T.c.observed_input_digest.is_(None)),
        attempts.exists(), ~attempts.where(ended_before_execution.is_not(True)).exists()))
    if stopped is None:
        return None
    key = uuid5(stopped_task_id, "socai2.case-input-recovery")
    existing = await store.one(select(T.c.id).where(*store.where(T,
        T.c.kind == "case_investigation", T.c.operation_key == key)))
    return key if existing is None else None


async def _register_check(store, case_id, operation_key, observed_input_digest):
    task, created = await store._accept(kind="case_investigation", subject_id=case_id,
        intent="check", source="periodic", operation_key=operation_key,
        observed_input_digest=observed_input_digest)
    if created:
        proof = registration(store.tenant_id, case_id, task["id"], task)
        await store.event(case_id, scan_key(task["id"]), proof.actor, REGISTERED,
            proof.model_dump(mode="json"), [])
    return created


async def check_updates(executor, tenant_id, now):
    from .change_stream import scan_updates

    return await scan_updates(executor, tenant_id, now, "case", executor.scan_batch_size,
                              _check_case, refresh=refresh_current)


async def _check_case(executor, store, case, now):
    cid = case["id"]
    material = await executor.load_in_store(store, cid, automatic=True)
    state = await store.one(select(S).where(*store.where(S,
        S.c.subject_type == "case", S.c.subject_id == cid)))
    if not state["automatic_stop_reason"] and getattr(executor.service, "task_memory", None) is not None:
        from .investigation_question_work import accept_question_work

        if await accept_question_work(store, case, material=material):
            return True, "question_registered"
    operation_key = uuid4()
    stopped = state["automatic_stop_reason"] and not material.capacity_changed
    if stopped and state["stopped_input_digest"] is None:
        operation_key = await recovered_input_key(store, cid, state["stopped_task_id"])
    if getattr(material, "activity", None) is not None:
        from .investigation_activity_trigger_store import scan_activity

        submitted = await scan_activity(store, state, material, now=now, operation_key=operation_key,
                                        case_register=_register_check)
        return submitted, "queued" if submitted else "activity_policy"
    completed = await store.one(select(A.c.input_digest).where(*store.where(A,
        A.c.id == state["last_completed_attempt_id"]))) if state["last_completed_attempt_id"] else None
    if completed and (completed["input_digest"] == material.digest
            or material.unchanged_from_attempt_id == state["last_completed_attempt_id"]) and not material.capacity_changed:
        return False, "no_changes"
    if stopped and (operation_key is None or state["stopped_input_digest"] == material.digest
                    or material.unchanged_from_stopped_task_id is not None
                    and material.unchanged_from_stopped_task_id == state["stopped_task_id"]):
        return False, "automatic_attempts_stopped"
    created = await _register_check(store, cid, operation_key, material.digest)
    return created, "queued" if created else "task_pending"
