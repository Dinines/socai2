"""First Case for a single incident. Automatic decisions never call a model."""
from typing import Literal, Protocol
from uuid import UUID, uuid5

from pydantic import AwareDatetime, Field
from sqlalchemy import insert, select, text

from . import case_relations
from .baseline_contracts import Contract
from .baseline_store import ACT, TGT, BaselineStore, StoreError, digest
from .case_allocation import CI, I
from .case_contracts import CaseCreate
from .case_incident_scope import verified_analyzed
from .case_opening_goal import CaseCreateWithGoal, IncidentInvestigationReceipt
from .incident_delivery import IncidentDelivery
from .incident_inputs import validate_selection
from .investigation_opening import opening_status
from .stage_inputs import incident_freshness


class IncidentRiskVersion(Contract):
    tenant_id: UUID
    incident_id: UUID
    revision: int = Field(strict=True, ge=1)
    state: Literal["current", "stale", "unavailable", "unknown", "failed"]
    level: Literal["high", "medium", "low"] | None
    valid_until: AwareDatetime | None = None


class IncidentRiskReader(Protocol):
    """Read the authoritative incident risk in this transaction, after locking I."""

    async def __call__(self, store: BaselineStore, incident_id: UUID) -> IncidentRiskVersion | None: ...


class EscalationDecision(Contract):
    operation_key: UUID
    incident_id: UUID
    incident_version: int
    diagnosis_id: UUID | None
    risk_version: int | None
    risk_level: str | None
    reason: str
    active_case_id: UUID | None
    created: IncidentInvestigationReceipt | None


async def _diagnosis_block(store, row):
    if row["latest_diagnosis_id"] is None:
        return "diagnosis_missing"
    # A failed/unknown or unfinished attempt need not advance the published pointer.
    # A newer attempt may not even have a Run when preparation failed.
    result = await store.one(text("""
        SELECT d.source_run_id,d.business_verdict,d.diagnosis,d.source_fingerprint
        FROM socai2.incident_diagnoses d
        JOIN socai2.runs r ON r.tenant_id=d.tenant_id AND r.incident_id=d.incident_id
          AND r.kind='incident_diagnosis' AND r.id=d.source_run_id AND r.input_artifact_id=d.input_artifact_id
        WHERE d.tenant_id=:t AND d.incident_id=:i AND d.id=:d AND d.state='completed'
          AND d.error IS NULL AND r.state='completed' AND r.delivery_state='complete'
          AND NOT EXISTS (SELECT FROM socai2.runs x WHERE x.tenant_id=:t AND x.incident_id=:i
              AND x.kind=r.kind AND x.id<>r.id AND x.requested_at>=r.requested_at)
          AND r.id=(SELECT CASE WHEN a.outcome='completed' THEN a.run_id END
              FROM socai2.analysis_attempts a WHERE a.tenant_id=:t AND a.subject_id=:i
                AND a.subject_type='incident' AND a.kind=r.kind ORDER BY a.started_at DESC,a.id DESC LIMIT 1)
    """).bindparams(t=store.tenant_id, i=row["id"], d=row["latest_diagnosis_id"]))
    if result is None:
        return "diagnosis_incomplete"
    diagnosis = result["diagnosis"]
    if (not result["business_verdict"] or not isinstance(diagnosis, dict)
            or diagnosis.get("validation_state") != "accepted"
            or not isinstance(diagnosis.get("conclusion"), str) or not diagnosis["conclusion"].strip()):
        return "diagnosis_unverified"
    try:
        delivery = IncidentDelivery.model_validate(diagnosis.get("delivery_assessment"))
        if delivery.state != "complete" or delivery.reasons:
            return "diagnosis_incomplete"
        fresh, source = await incident_freshness(store, row["id"], result["source_run_id"])
        if fresh != "current" or not source or source["sha256"] != result["source_fingerprint"]:
            return "diagnosis_stale" if fresh == "stale" else "diagnosis_unverified"
        body = source["content_json"]
        validate_selection(body, store.tenant_id, row["id"])
        selection = body["input_selection"]
        if verified_analyzed(selection, diagnosis) != set(selection["selected_alert_ids"]):
            return "diagnosis_incomplete"
    except (LookupError, TypeError, ValueError, StoreError):
        return "diagnosis_unverified"
    return None


async def _risk(store, incident_id, reader: IncidentRiskReader | None):
    if reader is None:
        return "risk_unavailable", None
    try:
        async with store.db.begin_nested():
            risk = await reader(store, incident_id)
    except TimeoutError:
        return "risk_timeout", None
    except Exception:  # noqa: BLE001 - isolate the provider at this boundary
        # A provider failure cannot authorize creation or poison the caller's transaction.
        return "risk_failed", None
    if risk is None:
        return "risk_unavailable", None
    if (not isinstance(risk, IncidentRiskVersion) or risk.tenant_id != store.tenant_id
            or risk.incident_id != incident_id):
        return "risk_invalid", None
    if risk.state != "current":
        return f"risk_{risk.state}", risk
    if risk.valid_until is not None and risk.valid_until <= await store.now():
        return "risk_expired", risk
    if risk.level is None:
        return "risk_unknown", risk
    return (None if risk.level == "high" else "risk_not_high"), risk


async def _blocked(store, row):
    if row["handling_status"] == "resolved":
        return "subject_closed"
    if row["active_case_id"] is not None or await store.one(
        select(CI.c.id).where(*store.where(CI, CI.c.incident_id == row["id"])).limit(1)
    ):
        # Follow-up and exclusions belong to the existing chain, including a closed
        # or displaced receiver. Never move its pointer by creating a second chain.
        return "incident_already_linked"
    return None


async def _create(store, row, command, actor, policy, tasks):
    allocation = await case_relations.create(store, command, actor, policy, tasks)
    return IncidentInvestigationReceipt(
        incident_id=row["id"], allocation=allocation,
        opening=await opening_status(store, allocation.primary_case_id),
    )


async def _automatic(store, row, key, actor, policy, tasks, reader):
    reason = await _blocked(store, row) if policy.automatic_incident_escalation else "automatic_disabled"
    risk = created = None
    if reason is None:
        reason = await _diagnosis_block(store, row)
    if reason is None:
        reason, risk = await _risk(store, row["id"], reader)
    if reason is None and len(row["title"]) > 200:
        reason = "incident_title_too_long"
    if reason is None:
        command = CaseCreate(operation_key=key, title=row["title"], incident_ids=[row["id"]])
        try:
            async with store.db.begin_nested():
                created = await _create(store, row, command, actor, policy, tasks)
        except StoreError as exc:
            if exc.code not in {"case_incident_members_unavailable", "case_source_namespace_mismatch",
                                "member_alert_not_found"}:
                raise
            reason = exc.code
    return EscalationDecision(
        operation_key=key, incident_id=row["id"], incident_version=row["row_version"],
        diagnosis_id=row["latest_diagnosis_id"], risk_version=risk.revision if risk else None,
        risk_level=risk.level if risk else None, reason=reason or "current_diagnosis_high_risk",
        active_case_id=created.allocation.receiving_case_id if created else row["active_case_id"],
        created=created,
    )


async def escalate(store, incident_id, key, actor, policy, tasks, *, request=None, risk_reader=None):
    """Serialize the key across subjects, then manual/automatic writers for this incident."""
    action = "incident_manual_escalation" if request else "incident_automatic_escalation"
    intent = digest({"action": action, "incident": str(incident_id), "actor": str(actor.user_id),
                     "request": request.model_dump(mode="json") if request else None})
    aid = uuid5(store.tenant_id, "socai2.incident.escalation:" + str(key))
    target = uuid5(aid, "receipt")
    await store.db.execute(text("SELECT pg_advisory_xact_lock(:key)"),
                           {"key": int.from_bytes(aid.bytes[:8], "big", signed=True)})
    prior = await store.one(select(TGT.c.after_value).where(*store.where(TGT, TGT.c.id == target)))
    if prior:
        receipt = prior["after_value"]["operation_receipt"]
        if receipt["request_hash"] != intent:
            raise StoreError("operation_key_conflict")
        model = IncidentInvestigationReceipt if request else EscalationDecision
        return model.model_validate(receipt["outcome"])

    row = await store.one(select(I).where(*store.where(I, I.c.id == incident_id)).with_for_update())
    if row is None:
        raise StoreError("subject_not_found", 404)
    if request:
        if request.expected_row_version != row["row_version"]:
            raise StoreError("subject_row_version_conflict")
        if reason := await _blocked(store, row):
            raise StoreError(reason)
        model = CaseCreateWithGoal if request.opening_goal else CaseCreate
        command = model(incident_ids=[incident_id], **request.model_dump(
            exclude={"expected_row_version"}, exclude_none=True))
        result = await _create(store, row, command, actor, policy, tasks)
        reason = "manual_goal" if request.opening_goal else "manual_unspecified"
    else:
        result = await _automatic(store, row, key, actor, policy, tasks, risk_reader)
        reason = result.reason
    await store.db.execute(insert(ACT).values(
        id=aid, tenant_id=store.tenant_id, operation_id=key, actor=actor.snapshot(),
        action=action, subject_incident_id=incident_id, occurred_at=await store.now(), summary=action,
        detail={"schema_version": "activity.v1", "reason": reason, "request_key": str(key),
                "source": action, "expected_version": request.expected_row_version if request else None,
                "actual_version": row["row_version"], "notes": []}))
    await store.db.execute(insert(TGT).values(
        id=target, tenant_id=store.tenant_id, activity_id=aid, incident_id=incident_id,
        after_value={"operation_receipt": {"request_hash": intent, "outcome": result.model_dump(mode="json")}},
        result_state="succeeded" if request or result.created else "skipped", reason=reason))
    return result
