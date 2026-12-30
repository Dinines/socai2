"""Tenant outbox, durable per-target inbox and the two existing periodic checks."""
import logging
from datetime import timedelta

from sqlalchemy import select, text, update
from sqlalchemy.exc import SQLAlchemyError

from .analysis_task_store import SUBJECTS, S
from .baseline_store import StoreError
from .change_work import active_work, link_pending, unresolved_execution

LOG = logging.getLogger(__name__)


async def receive_changes(tasks, tenant_id, consumer, *, limit):
    """Commit all targets before advancing. A page with no targets still consumes its sources."""
    if consumer not in {"case", "incident"} or type(limit) is not int or limit < 1:
        raise StoreError("invalid_input", 422)
    args = {"t": tenant_id, "k": consumer}
    async with tasks.transaction(tenant_id) as store:
        await store.db.execute(text("""
            INSERT INTO socai2.change_offsets VALUES (:t,:k,0) ON CONFLICT DO NOTHING
        """), args)
        start = (await store.db.execute(text("""
            SELECT position FROM socai2.change_offsets WHERE tenant_id=:t AND consumer=:k FOR UPDATE
        """), args)).scalar_one()
        # The tenant head and source rows are committed together. Never cross
        # an absent source, even if a damaged stream has a later position.
        head = (await store.db.execute(text("""
            SELECT position FROM socai2.change_streams WHERE tenant_id=:t
        """), {"t": tenant_id})).scalar_one_or_none() or 0
        stop = min(start + limit, head)
        if stop < start:
            raise StoreError("change_checkpoint_invalid")
        if start == stop:
            return {"position": start, "received": 0}
        args.update(lo=start, hi=stop)
        page = (await store.db.execute(text("""
            WITH page AS MATERIALIZED (
              SELECT tenant_id,change_id FROM socai2.change_events
              WHERE tenant_id=:t AND position>:lo AND position<=:hi
            ), received AS (
              INSERT INTO socai2.change_receipts
                (tenant_id,consumer,change_id,subject_type,subject_id,received_at,reason_code)
              SELECT :t,:k,p.change_id,x.subject_type,x.subject_id,clock_timestamp(),'received'
              FROM page p JOIN socai2.change_targets x USING (tenant_id,change_id)
              WHERE x.subject_type=:k ON CONFLICT DO NOTHING RETURNING change_id
            )
            SELECT (SELECT count(*) FROM page) AS sources,(SELECT count(*) FROM received) AS received
        """), args)).one()
        if page.sources != stop - start:
            raise StoreError("change_position_gap")
        await store.db.execute(text("""
            UPDATE socai2.change_offsets SET position=:hi WHERE tenant_id=:t AND consumer=:k
        """), args)
        return {"position": stop, "received": page.received}


async def _candidates(tasks, tenant, kind, now, size):
    await receive_changes(tasks, tenant, kind, limit=size)
    async with tasks.transaction(tenant, readonly=True) as store:
        # Independent quotas: an always busy notification stream cannot starve
        # ordinary due scans or vice versa. Failed claims rotate behind fresh work.
        due = (await store.db.execute(select(S.c.subject_id).where(*store.where(
            S, S.c.subject_type == kind, S.c.next_check_at <= now
        )).order_by(S.c.next_check_at, S.c.subject_id).limit(size))).scalars().all()
        waiting = (await store.db.execute(text("""
            SELECT subject_id FROM socai2.change_receipts
            WHERE tenant_id=:t AND consumer=:k AND processed_at IS NULL
              AND (retry_at IS NULL OR retry_at<=:now)
            GROUP BY subject_id ORDER BY min(coalesce(retry_at,received_at)),subject_id LIMIT :size
        """), {"t": tenant, "k": kind, "now": now, "size": size})).scalars().all()
    return list(dict.fromkeys([*due, *waiting]))


async def _reserve(tasks, tenant, kind, identity, now, deadline):
    """Reserve one check before Case following (which locks other subjects separately)."""
    async with tasks.transaction(tenant) as store:
        table = SUBJECTS[kind]
        # A human operation can hold its subject lock across several writes.
        # Rotate a contested subject instead of blocking the dispatch tick.
        if not await store.one(select(table.c.id).where(*store.where(
                table, table.c.id == identity)).with_for_update(skip_locked=True)):
            raise StoreError("subject_busy")
        claim = (await store.db.execute(text("""
            UPDATE socai2.change_receipts r SET tried_at=:now,tries=tries+1,retry_at=:deadline,
              reason_code='checking'
            FROM socai2.change_targets x WHERE r.tenant_id=:t AND r.consumer=:k AND r.subject_id=:sid
              AND r.processed_at IS NULL
              AND (r.retry_at IS NULL OR r.retry_at<=:now OR r.reason_code='activity_wait')
              AND (r.tenant_id,r.change_id,r.subject_type,r.subject_id)=
                  (x.tenant_id,x.change_id,x.subject_type,x.subject_id)
            RETURNING r.change_id,x.impact
        """), {"t": tenant, "k": kind, "sid": identity, "now": now, "deadline": deadline})).all()
        due = (await store.db.execute(update(S).where(*store.where(S,
            S.c.subject_type == kind, S.c.subject_id == identity, S.c.next_check_at <= now
        )).values(next_check_at=deadline).returning(S.c.subject_id))).scalar_one_or_none()
        return due is not None, {row.change_id: row.impact for row in claim}


async def _mark(store, kind, identity, ids, reason, *, retry=False):
    if ids:
        await store.db.execute(text("""
            UPDATE socai2.change_receipts SET reason_code=:reason,
               processed_at=CASE WHEN :retry THEN NULL ELSE clock_timestamp() END,
               retry_at=CASE WHEN :retry THEN retry_at END
            WHERE tenant_id=:t AND consumer=:k AND subject_id=:sid AND processed_at IS NULL
              AND change_id=ANY(CAST(:ids AS uuid[]))
        """), {"t": store.tenant_id, "k": kind, "sid": identity, "ids": list(ids), "reason": reason, "retry": retry})


async def _blocked(store, kind, identity, ids, now, *, before_refresh=False):
    status = await store.automatic_status(kind, identity, observed_at=now)
    reason = status["ineligible_reason"]
    # Unknown execution blocks scheduling. Eligible membership and invalidation
    # are deterministic writes and must still run before reconciling the task.
    if not before_refresh and await unresolved_execution(store, kind, identity, reconcile=True):
        await _mark(store, kind, identity, ids, "execution_unknown", retry=True)
        return True
    if reason in {"closed", "expired", "not_registered", "subject_scope_empty"}:
        await _mark(store, kind, identity, ids, reason)
        return True
    return False


async def _process(executor, tenant, kind, identity, due, claim, now, counts, check, refresh):
    tasks = executor.task_service
    notices = {key for key, impact in claim.items() if impact in {"record_only", "reference_changed"}}
    ids = claim.keys() - notices
    async with tasks.transaction(tenant) as store:
        subject = await store.subject(kind, identity, lock=True)
        for notice in ("record_only", "reference_changed"):
            await _mark(store, kind, identity, [key for key in notices if claim[key] == notice], notice)
        if not due and not ids:
            return
        if await _blocked(store, kind, identity, ids, now, before_refresh=refresh is not None):
            return
        if refresh is None:
            await _decide(store, executor, subject, kind, identity, ids, now, counts, check)
            return
    # Preserve existing lock ordering. Allocation has its own durable receipt.
    counts["allocations"] += len(await refresh(executor, tenant, identity, automatic=True))
    async with tasks.transaction(tenant) as store:
        subject = await store.subject(kind, identity, lock=True)
        if not await _blocked(store, kind, identity, ids, now):
            await _decide(store, executor, subject, kind, identity, ids, now, counts, check)


async def _decide(store, executor, subject, kind, identity, ids, now, counts, check):
    """One subject lock protects the existing decision, task registration and processing receipt."""
    task = await active_work(store, kind, identity)
    reason = "task_pending"
    # An accepted first check owns only its selected questions. Register a
    # later question separately. Dispatch still serializes work on this Case.
    if (kind == "case" and task and task["intent"] == "check"
            and getattr(executor.service, "task_memory", None) is not None):
        from .investigation_question_work import accept_question_work, read_work

        if await read_work(store, identity, task):
            state = await store.one(select(S).where(*store.where(S,
                S.c.subject_type == kind, S.c.subject_id == identity)))
            if not state["automatic_stop_reason"]:
                material = await executor.load_in_store(store, identity, automatic=True)
                if await accept_question_work(store, subject, material=material):
                    counts["submitted"] += 1
    activity_policy = executor.policy if kind == "incident" else getattr(executor, "incident_policy", None)
    if task is not None and getattr(activity_policy, "activity", None) is not None:
        # The activity history still needs its real "task_pending" decision.
        from uuid import uuid4

        from .investigation_activity_trigger_store import scan_activity

        options = {"automatic": True} if kind == "case" else {}
        material = await executor.load_in_store(store, identity, **options)
        state = await store.one(select(S).where(*store.where(
            S, S.c.subject_type == kind, S.c.subject_id == identity)))
        await scan_activity(store, state, material, now=now, operation_key=uuid4())
    if task is None:
        submitted, reason = await check(executor, store, subject, now)
        if submitted:
            task = await active_work(store, kind, identity)
            counts["submitted"] += 1
    if task:
        if task["state"] == "running":
            # A later bind will use the actual immutable input, never today's queue.
            await _mark(store, kind, identity, ids, "work_in_progress", retry=True)
            return
        await link_pending(store, task)
    await _mark(store, kind, identity, ids, reason)


async def scan_updates(executor, tenant, now, kind, size, check, *, refresh=None):
    tasks = executor.task_service
    counts = {"checked": 0, "submitted": 0}
    if refresh is not None:
        counts["allocations"] = 0
    interval = (tasks.policy.incident_check_interval_seconds if kind == "incident"
                else tasks.policy.case_check_interval_seconds)
    deadline = now + timedelta(seconds=interval)
    for identity in await _candidates(tasks, tenant, kind, now, size):
        claim = {}
        try:
            due, claim = await _reserve(tasks, tenant, kind, identity, now, deadline)
            if not due and not claim:
                continue
            counts["checked"] += 1
            result = counts.copy()
            await _process(executor, tenant, kind, identity, due, claim, now, result, check, refresh)
            counts.update(result)
        except (StoreError, SQLAlchemyError, RuntimeError, ValueError, LookupError, OSError, TypeError) as exc:
            # Cancellation is not caught. Each failed transaction has ended.
            # Even a failure before the claim must rotate this subject.
            code = exc.code if isinstance(exc, StoreError) else "check_failed"
            LOG.warning("periodic_subject_unavailable", extra={"subject_type": kind, "code": code})
            async with tasks.transaction(tenant) as store:
                if claim:
                    await _mark(store, kind, identity, claim, code, retry=True)
                else:
                    available = select(S.c.subject_id).where(*store.where(S, S.c.subject_type == kind,
                        S.c.subject_id == identity, S.c.next_check_at <= now)).with_for_update(skip_locked=True)
                    await store.db.execute(update(S).where(*store.where(S, S.c.subject_type == kind,
                        S.c.subject_id.in_(available))).values(next_check_at=deadline))
                    await store.db.execute(text("""
                        UPDATE socai2.change_receipts SET reason_code=:code,tried_at=:now,
                          tries=tries+1,retry_at=:deadline
                        WHERE tenant_id=:t AND consumer=:k AND subject_id=:sid AND processed_at IS NULL
                          AND (retry_at IS NULL OR retry_at<=:now)
                    """), {"t": tenant, "k": kind, "sid": identity, "code": code, "now": now, "deadline": deadline})
    return counts
