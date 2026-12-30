"""Native source fixtures for the isolated advice PostgreSQL checks only."""

from uuid import uuid4

from sqlalchemy import insert, select, update

from app.models import socai2 as m
from app.models.tenant import User
from app.socai2.baseline_contracts import Actor
from app.socai2.baseline_service import BaselineService
from app.socai2.baseline_store import C, R, digest
from app.socai2.response_advice import AdviceSource
from app.socai2.response_advice_sources import resolve_source
from app.socai2.stage_results import AS, A, D, I, artifact, source_input

_SOURCE = "lyc_advice"
_PRODUCER = "advice_source_fixture"
_SERVICE = {
    "type": "service",
    "service_name": _PRODUCER,
    "service_version": "1",
    "user_id": None,
    "name_snapshot": None,
}


async def _add(store, table, **fields):
    await store.db.execute(insert(table).values(tenant_id=store.tenant_id, **fields))


async def _stage(store, kind):
    alert_id, material_id = uuid4(), uuid4()
    await _add(
        store,
        A,
        id=alert_id,
        source_namespace=_SOURCE,
        connector_type=_SOURCE,
        source_identity_key=str(alert_id),
        title="Observation",
        latest_material_id=material_id,
    )
    await _add(
        store,
        m.AlertMaterials.__table__,
        id=material_id,
        alert_id=alert_id,
        revision=1,
        detection={},
        source_scope={"source": _SOURCE},
        material_state="complete",
        retention={},
    )
    if kind == "alert":
        subject_id, stage, parent, key = alert_id, "alert_basic", A, "alert_id"
    else:
        subject_id, stage, parent, key = uuid4(), "incident_diagnosis", I, "incident_id"
        await _add(
            store,
            I,
            id=subject_id,
            source_namespace=_SOURCE,
            source_incident_id=str(subject_id),
            title="Incident",
        )
        await _add(
            store,
            m.IncidentAlerts.__table__,
            id=uuid4(),
            incident_id=subject_id,
            alert_id=alert_id,
            membership_source="manual",
            correlation_basis={},
            basis_version="1",
            source_operation_id=uuid4(),
        )

    # The production freshness query compares the complete native input snapshot.
    snapshot = await source_input(store, stage, subject_id)
    now = await store.now()
    run_id, input_id, result_id = uuid4(), uuid4(), uuid4()
    run = {"id": run_id, "kind": stage, key: subject_id}
    await artifact(store, run, input_id, "input_snapshot", snapshot, now, [])
    await _add(
        store,
        R,
        **run,
        title="Analysis",
        purpose="Source selection",
        trigger="manual",
        state="completed",
        operation_key=str(uuid4()),
        request_hash=digest(snapshot),
        input_artifact_id=input_id,
        executor_version=_PRODUCER,
        requested_at=now,
        started_at=now,
        ended_at=now,
        delivery_state="complete",
    )
    if kind == "alert":
        await _add(
            store,
            AS,
            id=result_id,
            alert_id=subject_id,
            kind="triage",
            input_material_id=material_id,
            source_run_id=run_id,
            verdict="true_positive",
            producer=_PRODUCER,
            actor=_SERVICE,
            assessed_at=now,
            operation_key=str(run_id),
        )
        pointer = "latest_triage_id"
    else:
        await _add(
            store,
            D,
            id=result_id,
            incident_id=subject_id,
            source_run_id=run_id,
            revision=1,
            state="completed",
            diagnosis={"validation_state": "accepted"},
            business_verdict="malicious",
            input_artifact_id=input_id,
            source_fingerprint=digest(snapshot),
            producer=_PRODUCER,
            requested_at=now,
            generated_at=now,
        )
        pointer = "latest_diagnosis_id"
    await store.db.execute(
        update(parent)
        .where(*store.where(parent, parent.c.id == subject_id))
        .values({pointer: result_id})
    )
    return subject_id


async def _case(store, case_id):
    table = m.CaseAssessments.__table__
    now = await store.now()
    if case_id is None:
        case_id, prior, revision = uuid4(), uuid4(), 1
        await _add(
            store, C, id=case_id, title="Investigation", current_assessment_id=prior
        )
        # A structured human judgment must supersede an existing judgment.
        await _add(
            store,
            table,
            id=prior,
            case_id=case_id,
            revision=revision,
            scope_revision=0,
            origin="system",
            validity="system_only",
            conclusion="Review pending",
            formed_at=now,
            adopted_at=now,
            actor=_SERVICE,
            operation_key=str(uuid4()),
        )
    else:
        case = await store.case(case_id)
        prior = case["current_assessment_id"]
        row = await store.one(
            select(table.c.revision, table.c.operation_key).where(
                *store.where(table, table.c.case_id == case_id, table.c.id == prior)
            )
        )
        if not row or row["operation_key"] != f"{_PRODUCER}:{prior}":
            raise ValueError("expected a case previously created by this fixture")
        revision = row["revision"]
    current = uuid4()
    actor = Actor(user_id=uuid4(), name="Analyst")
    # The migration binds adopted_by to public.users. This fixture identity cannot log in.
    await _add(
        store,
        User.__table__,
        id=actor.user_id,
        email=f"{actor.user_id}@example.invalid",
        username=actor.name,
        hashed_password="!",
        is_active=False,
    )
    await _add(
        store,
        table,
        id=current,
        case_id=case_id,
        revision=revision + 1,
        previous_assessment_id=prior,
        scope_revision=0,
        origin="human",
        validity="accepted",
        conclusion="Reviewed",
        reason="Manual confirmation",
        human_verdict="malicious",
        formed_at=now,
        adopted_at=now,
        adopted_by=actor.user_id,
        actor=actor.snapshot(),
        operation_key=f"{_PRODUCER}:{current}",
    )
    await store.db.execute(
        update(C)
        .where(*store.where(C, C.c.id == case_id))
        .values(current_assessment_id=current, row_version=C.c.row_version + 1)
    )
    return case_id


async def seed(sessions, tenant_id, kind, subject_id=None) -> AdviceSource:
    service = BaselineService(sessions)
    async with service.transaction(tenant_id) as store:
        if kind == "case":
            subject_id = await _case(store, subject_id)
        elif subject_id is None and kind in ("alert", "incident"):
            subject_id = await _stage(store, kind)
        else:
            raise ValueError("invalid fixture request")
    async with service.transaction(tenant_id, readonly=True) as store:
        selected = await resolve_source(store, kind, subject_id)
        assert selected.state == "current" and selected.source is not None
        return selected.source
