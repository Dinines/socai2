"""Process only explicit manual submissions. A committed dispatch is never retried."""

import asyncio
import json
import logging
from uuid import uuid4

from sqlalchemy import text

from . import joint_model
from .baseline_service import BaselineService
from .baseline_store import StoreError
from .joint_service import changes


async def finish(store, row, request_id, status, reason, findings, receipt):
    changed = await changes(store, row)
    await store.db.execute(
        text("""
        UPDATE socai2.joint_runs SET status=:status,reason=:reason,findings=CAST(:findings AS jsonb),
        receipt=CAST(:receipt AS jsonb),changed_ids=:changed,finished_at=clock_timestamp()
        WHERE tenant_id=:t AND run_id=:r AND request_id IS NOT DISTINCT FROM :key
            AND status IN ('pending','unknown') AND finished_at IS NULL
    """),
        {
            "t": store.tenant_id,
            "r": row.run_id,
            "key": request_id,
            "status": status,
            "reason": reason,
            "findings": json.dumps(findings),
            "receipt": json.dumps(receipt) if receipt else None,
            "changed": changed,
        },
    )


async def run_one(service, tenant_id, policy=None, gateway=None):
    backend = BaselineService(service.sessions)
    async with backend.transaction(tenant_id) as store:
        row = (
            await store.db.execute(
                text("""
            SELECT * FROM socai2.joint_runs WHERE tenant_id=:t AND status='pending'
            ORDER BY created_at,run_id LIMIT 1
        """),
                {"t": tenant_id},
            )
        ).one_or_none()
        if not row:
            return False
        start = asyncio.get_running_loop().time()
        started_at = await store.now()
        changed = await changes(store, row)
    reason = None
    if changed:
        reason = "joint_changed"
    elif not policy or not policy.enabled:
        reason = "model_disabled"
    else:
        try:
            gateway, request = await joint_model.prepare(
                service,
                tenant_id,
                joint_model.project(row.snapshot, row.anchor_id),
                policy,
                started_at,
                gateway,
            )
        except StoreError as exc:
            reason = exc.code
        except Exception:  # noqa: BLE001 -- preparation never invokes completion
            reason = "model_unavailable"

    params = {"t": tenant_id, "r": row.run_id}
    async with backend.transaction(tenant_id) as store:
        locked = (
            await store.db.execute(
                text("""
            SELECT * FROM socai2.joint_runs WHERE tenant_id=:t AND run_id=:r AND status='pending' FOR UPDATE
        """),
                params,
            )
        ).one_or_none()
        if not locked:
            return False
        if await changes(store, locked):
            reason = "joint_changed"
        if (
            not reason
            and (await store.now() - started_at).total_seconds()
            >= policy.deadline_seconds
        ):
            reason = "deadline_before_dispatch"
        if reason:
            await finish(store, locked, None, "not_sent", reason, [], None)
            return True
        key = uuid4()
        await store.db.execute(
            text("""
            UPDATE socai2.joint_runs SET status='unknown',reason='dispatch_without_receipt',
                request_id=:key,request=CAST(:request AS jsonb),dispatched_at=clock_timestamp()
            WHERE tenant_id=:t AND run_id=:r
        """),
            dict(
                params,
                key=key,
                request=json.dumps(dict(request, policy=policy.model_dump())),
            ),
        )
    remaining = policy.deadline_seconds - (asyncio.get_running_loop().time() - start)
    try:
        receipt = await joint_model.analyze(gateway, request, remaining)
    except Exception:  # noqa: BLE001 -- cannot prove whether the provider executed
        receipt = {"execution": "unknown", "error": "execution_unknown"}
    status, reason, findings = joint_model.validate(receipt, row.snapshot)
    async with backend.transaction(tenant_id) as store:
        locked = (
            await store.db.execute(
                text("""
            SELECT * FROM socai2.joint_runs WHERE tenant_id=:t AND run_id=:r AND request_id=:key FOR UPDATE
        """),
                dict(params, key=key),
            )
        ).one()
        await finish(store, locked, key, status, reason, findings, receipt)
    return True


async def consume(service, tenant_id, policy, interval, stop):
    while not stop.is_set():
        try:
            if await run_one(service, tenant_id, policy):
                continue
        except Exception:  # noqa: BLE001 -- isolate an independent consumer without leaking model data
            logging.getLogger(__name__).warning("joint_worker_unavailable")
        try:
            await asyncio.wait_for(stop.wait(), interval)
        except TimeoutError:
            pass
