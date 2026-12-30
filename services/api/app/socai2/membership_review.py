"""One human review changes one current link and retains both sides of its history."""

import json
from uuid import uuid4, uuid5

from pydantic import ValidationError
from sqlalchemy import delete, func, insert, select, text, update
from sqlalchemy.exc import DBAPIError

from .analysis_task_store import AnalysisTaskStore, S
from .baseline_context import reference
from .baseline_service import BaselineService
from .baseline_store import StoreError
from .case_allocation import IA, I
from .case_allocation_policy import CaseAllocationPolicy
from .case_service import USERS
from .membership_contracts import MembershipIntent, MembershipReceipt, MembershipReview
from .membership_history import history
from .membership_impact import inspect_impact
from .subject_risk_contracts import SubjectRisk
from .subject_risk_management import rule_basis
from .subject_risk_opinions import initialize_for_analysis


def _parse(model, request):
    try:
        return model.model_validate(request)
    except ValidationError:
        raise StoreError("invalid_input", 422) from None


async def _refresh(store, iid, side, policy, now):
    row = await initialize_for_analysis(store, "incident", iid, bump_version=False)
    risk = dict(row["risk_metadata"])
    basis = await rule_basis(store, "incident", iid, policy, now)
    if len(basis["members"]) != side["after_count"]:
        raise StoreError("membership_preview_changed")
    if row["severity_source"] not in ("manual", "manual_override"):
        # A model opinion about the old scope stays in its original receipt.
        # Keep both the creation evidence and any explicit human override.
        level = row["severity_override"] or basis["level"]
        source = "manual_override" if row["severity_override"] else basis["source"]
        risk["current"] = {
            "level": level,
            "source": source,
            "updated_at": now.isoformat(),
            "actor_id": str(row["severity_override_by"])
            if row["severity_override_by"]
            else None,
            "reason_code": "manual_set" if row["severity_override"] else "initial_rule",
            "reason": row["severity_override_reason"]
            or "事件归属纠正后按当前成员重新计算",
            "rule_basis": basis,
        }
    current = risk["current"]
    level = current["level"]
    priority = {
        "value": policy["priority_by_severity"][level],
        "severity": level,
        "computed_at": now.isoformat(),
        "mapping_version": policy["version"],
    }
    risk["system_priority"] = priority
    values = {
        "severity": level,
        "severity_source": current["source"],
        "risk_metadata": SubjectRisk.model_validate(risk).model_dump(mode="json"),
        "latest_diagnosis_id": None,
        "row_version": I.c.row_version + 1,
        "business_updated_at": func.greatest(I.c.business_updated_at, now),
    }
    if not risk.get("priority_override"):
        values.update(
            priority_value=priority["value"],
            priority_state="available",
            priority_source="severity_mapping",
            priority_basis=priority,
        )
    if (
        level != side["after_risk"]
        or float(values.get("priority_value", row["priority_value"]))
        != side["after_priority"]
    ):
        raise StoreError("membership_preview_changed")
    await store.db.execute(
        update(I).where(*store.where(I, I.c.id == iid)).values(**values)
    )


async def _schedule(store, iid, side, now, actor):
    if side["diagnosis"] == "initial":
        task = await store.accept(
            kind="incident_diagnosis",
            subject_id=iid,
            intent="initial",
            source="user",
            operation_key=uuid5(iid, "socai2.incident.initial-analysis.v1"),
            submitted_by=actor.user_id,
        )
        return task["id"]
    empty = side["diagnosis"] == "stop"
    if empty:
        await store.db.execute(
            text("""
            UPDATE socai2.analysis_tasks SET
              state=CASE WHEN started_at IS NULL THEN 'skipped' ELSE 'failed' END,
              reason_code=CASE WHEN started_at IS NULL THEN 'subject_scope_empty' ELSE 'retry_stopped' END,
              ended_at=:now,next_retry_at=NULL,next_attempt_enqueued_at=NULL
            WHERE tenant_id=:t AND kind='incident_diagnosis' AND subject_id=:i
              AND state IN ('accepted','waiting')
        """),
            {"now": now, "t": store.tenant_id, "i": iid},
        )
    await store.register("incident", iid, now)
    await store.db.execute(
        update(S)
        .where(*store.where(S, S.c.subject_type == "incident", S.c.subject_id == iid))
        .values(
            next_check_at=None if empty else now,
            stopped_task_id=None,
            stopped_input_digest=None,
            automatic_stop_reason=None,
        )
    )


async def _move(store, impact, request, actor):
    before = impact.preview
    src, aid = impact.link["incident_id"], impact.alert["id"]
    dst, decision, link = request.target_incident_id or uuid4(), uuid4(), uuid4()
    now = await store.now()
    if request.split:
        await store.db.execute(
            insert(I).values(
                id=dst,
                tenant_id=store.tenant_id,
                source_namespace=impact.alert["source_namespace"],
                source_incident_id=str(dst),
                title="关联事件 · " + impact.alert["title"],
            )
        )
    source_change = request.expected.source_member_version + 1
    target_change = (request.expected.target_member_version or 0) + 1
    params = {
        "t": store.tenant_id,
        "a": aid,
        "src": src,
        "dst": dst,
        "old": impact.link["id"],
        "link": link,
        "now": now,
        "source": source_change,
        "target": target_change,
    }
    prior = (
        (
            await store.db.execute(
                text("""
        UPDATE socai2.membership_history SET unlinked_at=:now WHERE tenant_id=:t AND alert_id=:a
        AND unlinked_at IS NULL RETURNING membership_id,incident_id
    """),
                params,
            )
        )
        .mappings()
        .one_or_none()
    )
    if prior and (
        prior["membership_id"] != impact.link["id"] or prior["incident_id"] != src
    ):
        raise StoreError("membership_history_conflict")
    await store.db.execute(
        delete(IA).where(*store.where(IA, IA.c.id == impact.link["id"]))
    )
    await store.db.execute(
        insert(IA).values(
            id=link,
            tenant_id=store.tenant_id,
            alert_id=aid,
            incident_id=dst,
            linked_at=now,
            membership_source="manual",
            basis_version=before["rule_version"],
            source_operation_id=decision,
            correlation_basis={
                "method": "manual",
                "rule_id": None,
                "object_keys": [],
                "window_start": None,
                "window_end": None,
                "reason": request.reason,
                "relation_strength": "manual",
                "source_refs": [
                    reference(
                        "alert_material", request.expected.material_id, "observation"
                    )
                ],
            },
        )
    )
    await store.db.execute(
        text("""
        INSERT INTO socai2.membership_changes
        (tenant_id,incident_id,alert_id,member_version,change_kind,changed_at,outcome_changed)
        VALUES (:t,:src,:a,:source,'removed',:now,false), (:t,:dst,:a,:target,'added',:now,false)
    """),
        params,
    )
    await store.db.execute(
        text("""
        INSERT INTO socai2.membership_history(tenant_id,incident_id,member_version,alert_id,membership_id,linked_at)
        VALUES (:t,:dst,:target,:a,:link,:now)
    """),
        params,
    )
    tasks = AnalysisTaskStore(store.db, store.tenant_id, impact.tasks)
    await _refresh(store, src, before["source"], impact.risk, now)
    await _refresh(store, dst, before["target"], impact.risk, now)
    await _schedule(tasks, src, before["source"], now, actor)
    initial = await _schedule(tasks, dst, before["target"], now, actor)
    allocation = await impact.cases.apply(
        store, aid, src, dst, decision, actor, impact.allocation, impact.tasks
    )
    case_task = (
        next(
            (
                p["initial_task"]["task_id"]
                for p in allocation["allocations"]
                if p["initial_task"]
            ),
            None,
        )
        if allocation
        else None
    )
    receipt = MembershipReceipt(
        **{**before, "target": {**before["target"], "incident_id": dst}},
        decision_id=decision,
        source_incident_id=src,
        target_incident_id=dst,
        source_change=source_change,
        target_change=target_change,
        membership_id=link,
        incident_task_id=initial,
        receiving_case_id=allocation["receiving_case_id"] if allocation else None,
        case_task_id=case_task,
        decided_at=now,
    )
    await store.db.execute(
        text("""
        INSERT INTO socai2.membership_reviews
        (tenant_id,decision_id,operation_key,actor_id,alert_id,material_id,source_incident_id,source_change,
         target_incident_id,target_change,previous_link,request,receipt,decided_at)
        VALUES (:t,:d,:key,:actor,:a,:m,:src,:source,:dst,:target,CAST(:previous AS jsonb),
                CAST(:request AS jsonb),CAST(:receipt AS jsonb),:now)
    """),
        dict(
            **params,
            d=decision,
            key=request.operation_key,
            actor=actor.user_id,
            m=request.expected.material_id,
            previous=json.dumps(impact.link, default=str),
            request=request.model_dump_json(),
            receipt=receipt.model_dump_json(),
        ),
    )
    return receipt.model_dump(mode="json")


class MembershipReviewService(BaselineService):
    async def history(self, tenant_id, alert_id, *, cursor=None, limit=None):
        size = CaseAllocationPolicy.load().page_size(limit)
        async with self.transaction(tenant_id, readonly=True) as store:
            return await history(store, alert_id, size, cursor)

    async def preview(self, tenant_id, alert_id, request):
        intent = _parse(MembershipIntent, request)
        async with self.transaction(tenant_id, readonly=True) as store:
            return (await inspect_impact(store, alert_id, intent)).preview

    async def review(self, tenant_id, alert_id, request, *, actor):
        command = _parse(MembershipReview, request)
        try:
            async with self.transaction(tenant_id) as store:
                if not await store.one(
                    text("""SELECT 1 WHERE current_setting('transaction_isolation')='read committed'
                       AND public.current_tenant_id()=:t""").bindparams(t=tenant_id)
                ):
                    raise StoreError("membership_transaction_scope_invalid", 503)
                await store.db.execute(
                    text("""
                    SELECT pg_advisory_xact_lock(hashtext('socai2.membership'),hashtext(:tenant))
                """),
                    {"tenant": str(tenant_id)},
                )
                prior = await store.one(
                    text("""
                    SELECT actor_id,alert_id,request,receipt FROM socai2.membership_reviews
                    WHERE tenant_id=:t AND operation_key=:key
                """).bindparams(t=tenant_id, key=command.operation_key)
                )
                if prior:
                    if (
                        prior["actor_id"] != actor.user_id
                        or prior["alert_id"] != alert_id
                        or prior["request"] != command.model_dump(mode="json")
                    ):
                        raise StoreError("operation_key_conflict")
                    return prior["receipt"]
                if not await store.one(
                    select(USERS.c.id).where(
                        USERS.c.tenant_id == tenant_id, USERS.c.id == actor.user_id
                    )
                ):
                    raise StoreError("case_actor_not_in_tenant", 403)
                impact = await inspect_impact(store, alert_id, command, lock=True)
                if (
                    command.preview_id != impact.preview["preview_id"]
                    or command.expected.model_dump(mode="json")
                    != impact.preview["expected"]
                ):
                    raise StoreError("membership_preview_changed")
                return await _move(store, impact, command, actor)
        except DBAPIError as exc:
            if getattr(exc.orig, "sqlstate", None) in {"55P03", "40P01", "40001"}:
                raise StoreError("membership_preview_changed") from exc
            raise
