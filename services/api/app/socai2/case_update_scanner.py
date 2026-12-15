"""Case periodic producer; one dispatcher owns checks, allocation stays in its use case."""
import logging
from datetime import timedelta
from uuid import uuid4, uuid5

from sqlalchemy import and_, exists, select, update

from . import case_relations
from .analysis_task_store import A, S, T
from .baseline_context import capture
from .baseline_contracts import Start
from .baseline_store import CA, C, StoreError
from .case_allocation import IA, I, X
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
    receive_first = getattr(incident_policy, "activity", None) is not None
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
        if receive_first:
            from .case_allocation import CI

            # Check the explicit link without assembling C1 or reading a diagnosis.
            candidates = candidates.where(exists(select(CI.c.incident_id).where(*store.where(CI,
                CI.c.case_id == case_id, CI.c.incident_id == I.c.id))))
        incidents = list((await store.db.execute(candidates.order_by(I.c.id))).scalars())
        if automatic and incidents and not receive_first:
            context = await capture(store.db, tenant_id, case_id,
                Start(expected_scope_revision=case["scope_revision"], operation_key=uuid4()),
                incident_policy=incident_policy)
            # Gate automatic allocation too: a capacity continuation creates an
            # initial task. Check I's actual scope, independently of its overlap
            # with the old Case, so a full Case can hand over to its successor.
            incidents = [iid for iid in incidents if (item := context.incidents.get(str(iid)))
                and item.linked_from_case and item.analysis_material]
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
    tasks = executor.task_service
    async with tasks.transaction(tenant_id, readonly=True) as store:
        ids = list((await store.db.execute(select(S.c.subject_id).where(*store.where(S,
            S.c.subject_type == "case", S.c.next_check_at <= now))
            .order_by(S.c.next_check_at, S.c.subject_id).limit(executor.scan_batch_size))).scalars())
    counts = {"checked": 0, "submitted": 0, "allocations": 0}
    for cid in ids:
        async with tasks.transaction(tenant_id) as store:
            await store.subject("case", cid, lock=True)
            status = await store.automatic_status("case", cid)
            if status["next_check_at"] is None or status["next_check_at"] > now:
                continue
            await store.db.execute(update(S).where(*store.where(S, S.c.subject_type == "case", S.c.subject_id == cid))
                .values(next_check_at=now + timedelta(seconds=tasks.policy.case_check_interval_seconds)))
            counts["checked"] += 1
            if status["ineligible_reason"] in {"closed", "expired", "not_registered"}:
                continue
        try:
            counts["allocations"] += len(await refresh_current(executor, tenant_id, cid, automatic=True))
            async with tasks.transaction(tenant_id) as store:
                case = await store.subject("case", cid, lock=True)
                status = await store.automatic_status("case", cid)
                if status["ineligible_reason"] in {"closed", "expired", "not_registered"}:
                    continue
                material = await executor.load_in_store(store, cid, automatic=True)
                if status["ineligible_reason"] is None and getattr(executor.service, "task_memory", None) is not None:
                    from .investigation_question_work import accept_question_work

                    if await accept_question_work(store, case, material=material):
                        counts["submitted"] += 1
                        continue
                state = await store.one(select(S).where(*store.where(S,
                    S.c.subject_type == "case", S.c.subject_id == cid)))
                if getattr(material, "activity", None) is not None:
                    from .investigation_activity_trigger_store import scan_activity

                    operation_key = uuid4()
                    if (state["automatic_stop_reason"] and not material.capacity_changed
                            and state["stopped_input_digest"] is None):
                        operation_key = await recovered_input_key(store, cid, state["stopped_task_id"])
                    if await scan_activity(store, state, material, now=now, operation_key=operation_key,
                                           case_register=_register_check):
                        counts["submitted"] += 1
                    continue
                completed = await store.one(select(A.c.input_digest).where(*store.where(A,
                    A.c.id == state["last_completed_attempt_id"]))) if state["last_completed_attempt_id"] else None
                if completed and (completed["input_digest"] == material.digest
                        or material.unchanged_from_attempt_id == state["last_completed_attempt_id"]) and not material.capacity_changed:
                    continue
                operation_key = uuid4()
                if state["automatic_stop_reason"] and not material.capacity_changed:
                    if state["stopped_input_digest"] is None:
                        operation_key = await recovered_input_key(store, cid, state["stopped_task_id"])
                        if operation_key is None:
                            continue
                    elif (state["stopped_input_digest"] == material.digest
                          or material.unchanged_from_stopped_task_id is not None
                          and material.unchanged_from_stopped_task_id == state["stopped_task_id"]):
                        continue
                if await _register_check(store, cid, operation_key, material.digest):
                    counts["submitted"] += 1
        except StoreError as exc:
            # One Case without usable membership must not prevent other checks.
            LOG.warning("case_periodic_check_unavailable", extra={"case_id": str(cid), "code": exc.code})
    return counts
