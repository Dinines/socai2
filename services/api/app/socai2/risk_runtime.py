"""Consume a local-only projection under the transaction's row lock."""

import asyncio
from uuid import uuid5

from sqlalchemy import text

from .risk_projection import alert_basis, incident_basis, publish, read_incident_risk
from .risk_rules import grade_alert, grade_incident


async def evaluate_trigger(service, work):
    key = uuid5(work.tenant_id, f"incident-escalation:{work.subject_id}:{work.source}")
    return await service.evaluate_incident_escalation(
        work.tenant_id, work.subject_id, key, risk_reader=read_incident_risk
    )


async def run_one(service, tenant, policy):
    async with service.transaction(tenant) as store:
        work = (
            await store.db.execute(
                text("""
            SELECT * FROM socai2.risk_work WHERE tenant_id=:tenant AND (action='grade' OR (:can_escalate AND kind='incident' AND action='escalate'))
             AND finished_at IS NULL AND due_at<=clock_timestamp()
             ORDER BY (action='escalate'), (kind='incident'),due_at,id LIMIT 1 FOR UPDATE SKIP LOCKED"""),
                {
                    "tenant": tenant,
                    "can_escalate": callable(
                        getattr(service, "evaluate_incident_escalation", None)
                    ),
                },
            )
        ).one_or_none()
        if not work:
            return False
        params = {"tenant": tenant, "id": work.id}
        trigger = work.action == "escalate"
        if trigger:
            # Release all queue locks before entering the Case service. Reclaim only with the same key.
            await store.db.execute(
                text("""
              UPDATE socai2.risk_work SET due_at=clock_timestamp()+make_interval(secs=>:delay)
              WHERE tenant_id=:tenant AND id=:id"""),
                dict(params, delay=policy.get("retry_seconds", policy["ttl_seconds"])),
            )
        else:
            try:
                async with store.db.begin_nested():
                    project, grade = (
                        (alert_basis, grade_alert)
                        if work.kind == "alert"
                        else (incident_basis, grade_incident)
                    )
                    basis = await project(store, work.subject_id, await store.now())
                    await publish(store, basis, grade(basis, policy), work, policy)
            except Exception as exc:  # noqa: BLE001 - preserve a retryable queue receipt
                await finish(store, params, policy, exc)
            else:
                await finish(store, params, policy)
            return True
    try:
        await evaluate_trigger(service, work)
    except Exception as exc:  # noqa: BLE001 - preserve a retryable queue receipt
        async with service.transaction(tenant) as store:
            await finish(store, params, policy, exc)
    else:
        async with service.transaction(tenant) as store:
            await finish(store, params, policy)
    return True


async def finish(store, params, policy, error=None):
    if error is not None:
        if "max_attempts" not in policy:
            raise error
        await store.db.execute(
            text("""
             UPDATE socai2.risk_work SET attempts=attempts+1,error=:error,
               due_at=clock_timestamp()+make_interval(secs=>:delay),
               finished_at=CASE WHEN attempts+1>=:maximum THEN clock_timestamp() END
             WHERE tenant_id=:tenant AND id=:id AND finished_at IS NULL"""),
            dict(
                params,
                error=type(error).__name__,
                delay=policy["retry_seconds"],
                maximum=policy["max_attempts"],
            ),
        )
    else:
        await store.db.execute(
            text("""UPDATE socai2.risk_work SET finished_at=clock_timestamp(),error=NULL
              WHERE tenant_id=:tenant AND id=:id AND finished_at IS NULL"""),
            params,
        )


async def consume(service, tenant, policy, stop):
    while not stop.is_set():
        if not await run_one(service, tenant, policy):
            try:
                await asyncio.wait_for(stop.wait(), policy["poll_seconds"])
            except TimeoutError:
                pass


def validate_policy(policy):
    if (
        not isinstance(policy, dict)
        or set(policy) - {
            "version", "enabled", "require_impact", "sequence_seconds", "ttl_seconds",
            "max_attempts", "retry_seconds", "poll_seconds", "high_impact", "high_intel",
        }
        or any(type(policy.get(k)) is not bool for k in ("enabled", "require_impact"))
        or (
            "sequence_seconds" in policy
            and (
                type(policy["sequence_seconds"]) is not int
                or policy["sequence_seconds"] < 1
            )
        )
        or not isinstance(policy.get("version"), str)
        or not policy["version"].strip()
        or any(
            type(policy.get(k)) is not int or policy[k] < 1
            for k in ("ttl_seconds", "max_attempts", "retry_seconds", "poll_seconds")
        )
        or any(
            not isinstance(policy.get(k), list)
            or not all(isinstance(v, str) and v.strip() for v in policy[k])
            for k in ("high_impact", "high_intel")
        )
    ):
        raise ValueError("invalid risk policy")
