"""Resolve advice against the published judgment in the caller's transaction."""

from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from sqlalchemy import select, text

from app.models import socai2 as m

from .baseline_store import RES, C, R, StoreError
from .case_assessment_sources import SOURCES, adopted_result_id
from .case_reader import CaseReader
from .response_advice import AdviceSource
from .response_advice_catalog import Subject
from .stage_inputs import freshness_sql, incident_freshness
from .stage_reader import StageReader

_MATERIAL = m.AlertMaterials.__table__
_ASSESSMENT = m.CaseAssessments.__table__


@dataclass(frozen=True)
class ResolvedSource:
    source: AdviceSource | None
    verdict: str | None
    state: Literal["current", "historical", "missing", "stale", "unavailable"]


_MISSING = ResolvedSource(None, None, "missing")
_STALE = ResolvedSource(None, None, "stale")
_UNAVAILABLE = ResolvedSource(None, None, "unavailable")


def _invalid_source(historical: bool) -> ResolvedSource:
    if historical:
        raise StoreError("advice_source_not_found", 404)
    return _UNAVAILABLE


async def resolve_source(
    store,
    kind: Subject,
    subject_id: UUID,
    *,
    run_id: UUID | None = None,
    result_id: UUID | None = None,
    assessment_id: UUID | None = None,
) -> ResolvedSource:
    """Only an unqualified lookup may select the current pointer. Never choose by time."""
    if (
        kind not in ("alert", "incident", "case")
        or not isinstance(subject_id, UUID)
        or any(
            k is not None and not isinstance(k, UUID)
            for k in (run_id, result_id, assessment_id)
        )
        or (run_id is None) != (result_id is None)
        or (kind == "case" and assessment_id is None and run_id is not None)
        or (kind != "case" and assessment_id is not None)
    ):
        raise StoreError("invalid_input", 422)
    if kind == "case":
        return await _case(store, subject_id, assessment_id, run_id, result_id)
    return await _stage(store, kind, subject_id, run_id, result_id)


async def _incident_members_current(store, incident_id, run_id):
    # Operations also bind the original membership links, including direct Runs.
    return (
        await store.db.execute(
            text("""
                SELECT count(*) > 0 AND bool_and(
                    link.id IS NOT NULL AND link.id::text IS NOT DISTINCT FROM member #>> '{membership,id}'
                    AND a.id IS NOT NULL
                    AND a.latest_material_id::text IS NOT DISTINCT FROM member #>> '{material,id}'
                    AND mat.revision::text IS NOT DISTINCT FROM member #>> '{material,revision}'
                )
                FROM socai2.runs r
                JOIN socai2.artifacts f ON f.tenant_id=r.tenant_id AND f.id=r.input_artifact_id
                    AND f.run_id=r.id AND f.incident_id=r.incident_id
                CROSS JOIN LATERAL jsonb_array_elements(
                    CASE WHEN f.kind='input_snapshot' AND jsonb_typeof(f.content_json->'members')='array'
                        THEN f.content_json->'members' END
                ) AS selected(member)
                LEFT JOIN socai2.incident_alerts link ON link.tenant_id=r.tenant_id
                    AND link.incident_id=r.incident_id AND link.alert_id::text=member #>> '{alert,id}'
                LEFT JOIN socai2.alerts a ON a.tenant_id=r.tenant_id AND a.id=link.alert_id
                LEFT JOIN socai2.alert_materials mat ON mat.tenant_id=r.tenant_id
                    AND mat.alert_id=a.id AND mat.id=a.latest_material_id
                WHERE r.tenant_id=:tenant AND r.incident_id=:incident AND r.id=:run
            """),
            {"tenant": store.tenant_id, "incident": incident_id, "run": run_id},
        )
    ).scalar_one()


async def _stage(store, kind, subject_id, run_id, result_id):
    alert = kind == "alert"
    reader = StageReader(
        store, "alert_basic" if alert else "incident_diagnosis", subject_id
    )
    table, result, key = reader.table, reader.result_table, reader.key
    subject = await store.one(
        select(
            table.c[reader.pointer], *([table.c.latest_material_id] if alert else [])
        ).where(*store.where(table, table.c.id == subject_id))
    )
    if subject is None:
        raise StoreError("subject_not_found", 404)
    historical = result_id is not None
    selected = result_id if historical else subject[reader.pointer]
    if selected is None:
        return _MISSING

    # Select only identity and validation fields. The stage entry reader would
    # also load explanation, partial delivery and member projection documents.
    joined = result.join(
        R,
        (R.c.tenant_id == result.c.tenant_id)
        & (R.c[key] == result.c[key])
        & (R.c.id == result.c.source_run_id),
    )
    if alert:
        joined = joined.join(
            _MATERIAL,
            (_MATERIAL.c.tenant_id == result.c.tenant_id)
            & (_MATERIAL.c.alert_id == result.c.alert_id)
            & (_MATERIAL.c.id == result.c.input_material_id),
        )
        fields = (result.c.verdict, result.c.input_material_id, _MATERIAL.c.revision)
        valid = result.c.kind == "triage"
    else:
        fields = (result.c.business_verdict.label("verdict"), result.c.revision)
        valid = (
            (result.c.state == "completed")
            & (result.c.diagnosis["validation_state"].astext == "accepted")
            & (result.c.input_artifact_id == R.c.input_artifact_id)
        )
    row = await store.one(
        select(result.c.source_run_id, *fields)
        .select_from(joined)
        .where(
            *store.where(result, result.c[key] == subject_id, result.c.id == selected),
            R.c.kind == reader.kind,
            R.c.state == "completed",
            valid,
        )
    )
    if row is None or (historical and row["source_run_id"] != run_id):
        return _invalid_source(historical)
    if not historical:
        if alert and row["input_material_id"] != subject["latest_material_id"]:
            return _STALE
        if alert:
            fresh = (await store.db.execute(
                text("SELECT " + freshness_sql(reader.kind, ":subject", ":run")),
                {"tenant": store.tenant_id, "subject": subject_id, "run": row["source_run_id"]},
            )).scalar_one()
        else:
            fresh, _ = await incident_freshness(store, subject_id, row["source_run_id"])
        if fresh != "current":
            return _STALE if fresh == "stale" else _UNAVAILABLE
        if not alert and not await _incident_members_current(
            store, subject_id, row["source_run_id"]
        ):
            return _STALE
    source = AdviceSource(
        subject_type=kind,
        subject_id=subject_id,
        run_id=row["source_run_id"],
        result_id=selected,
        material_revision=row["revision"] if alert else None,
        diagnosis_revision=None if alert else row["revision"],
        scope_revision=None,
        assessment_id=None,
        assessment_revision=None,
    )
    return ResolvedSource(
        source, row["verdict"], "historical" if historical else "current"
    )


async def _case(store, case_id, assessment_id, run_id, result_id):
    case = await store.one(
        select(C.c.current_assessment_id, C.c.scope_revision).where(
            *store.where(C, C.c.id == case_id)
        )
    )
    if case is None:
        raise StoreError("subject_not_found", 404)
    historical = assessment_id is not None
    selected = assessment_id if historical else case["current_assessment_id"]
    if selected is None:
        return _MISSING

    a = _ASSESSMENT.c
    assessment = await store.one(
        select(
            a.revision, a.scope_revision, a.origin, a.validity, a.human_verdict
        ).where(*store.where(_ASSESSMENT, a.case_id == case_id, a.id == selected))
    )
    if assessment is None or assessment["validity"] != "accepted":
        return _invalid_source(historical)
    if not historical and assessment["scope_revision"] != case["scope_revision"]:
        return _STALE

    if assessment["origin"] == "human":
        # A human judgment is a distinct version even when it cites an earlier model result.
        if run_id is not None:
            return _invalid_source(historical)
        verdict = assessment["human_verdict"]
    else:
        refs = (
            (
                await store.db.execute(
                    select(
                        SOURCES.c.result_id,
                        SOURCES.c.task_revision_id,
                        SOURCES.c.artifact_id,
                    )
                    .where(
                        *store.where(
                            SOURCES,
                            SOURCES.c.case_id == case_id,
                            SOURCES.c.assessment_id == selected,
                        )
                    )
                    .limit(2)
                )
            )
            .mappings()
            .all()
        )
        adopted = adopted_result_id(assessment, refs)
        if adopted is None or (result_id is not None and result_id != adopted):
            return _invalid_source(historical)
        result = await store.one(
            select(RES).where(
                *store.where(
                    RES,
                    RES.c.case_id == case_id,
                    RES.c.id == adopted,
                    RES.c.kind == "baseline",
                    RES.c.conclusion_origin == "model",
                    RES.c.validation_state == "accepted",
                    RES.c.conclusion_state != "unavailable",
                )
            )
        )
        if (
            result is None
            or not (result["conclusion"] or "").strip()
            or (run_id is not None and run_id != result["source_run_id"])
        ):
            return _invalid_source(historical)
        run_id, result_id = result["source_run_id"], adopted
        run = await store.one(
            select(R).where(
                *store.where(
                    R,
                    R.c.case_id == case_id,
                    R.c.id == run_id,
                    R.c.kind == "baseline",
                    R.c.state == "completed",
                    R.c.scope_kind == "whole_case",
                    R.c.scope_revision == assessment["scope_revision"],
                    R.c.input_artifact_id == result["input_artifact_id"],
                )
            )
        )
        if run is None:
            return _invalid_source(historical)
        if not await CaseReader(store).signed_conclusion(run, result):
            return _UNAVAILABLE
        if not historical:
            fresh = (await store.input_freshness(run_id))["state"]
            if fresh != "current":
                return _STALE if fresh == "stale" else _UNAVAILABLE
        verdict = result["business_verdict"]
    source = AdviceSource(
        subject_type="case",
        subject_id=case_id,
        run_id=run_id,
        result_id=result_id,
        material_revision=None,
        diagnosis_revision=None,
        scope_revision=assessment["scope_revision"],
        assessment_id=selected,
        assessment_revision=assessment["revision"],
    )
    return ResolvedSource(source, verdict, "historical" if historical else "current")
