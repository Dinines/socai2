"""Read-only directory of one frozen investigation input, without source bodies."""

from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, StrictBool, StrictInt

from .baseline_context import AlertInput, Context, IncidentInput, Omission
from .baseline_contracts import Contract, Scope
from .baseline_store import StoreError
from .case_incident_material import bindings
from .case_question_continuation import question_at


class CatalogQuestion(Contract):
    question_id: str
    text: str
    scope: Scope
    evidence_requirements: list[str]
    source_path: str
    role: Literal["business", "program_coverage"]


class CatalogAlert(Contract):
    alert_id: UUID
    material_id: UUID | None
    revision: StrictInt | None
    material_state: str | None
    has_raw: StrictBool | None
    available: bool
    source_path: str | None
    limitations: list[str]


class CatalogUnit(Contract):
    kind: Literal["incident", "finding", "question"]
    source_path: str
    role: Literal["prior_analysis"]
    original_alert_ids: list[UUID]
    alert_ids: list[UUID]
    analyzed_alert_ids: list[UUID] | None


class CatalogIncident(Contract):
    incident_id: UUID
    linked_from_case: bool
    member_ids: list[UUID]
    case_member_ids: list[UUID]
    source_run_id: UUID | None
    units: list[CatalogUnit]
    limitations: list[str]


class InvestigationCatalog(Contract):
    case_id: UUID
    run_id: UUID
    context_artifact_id: UUID
    captured_at: AwareDatetime
    scope: Scope
    questions: list[CatalogQuestion]
    alerts: list[CatalogAlert]
    incidents: list[CatalogIncident]
    omissions: list[Omission]


def _alert(aid: str, item: AlertInput, context: Context) -> CatalogAlert:
    if ("id" in item.alert and item.alert["id"] != aid) or (
        "alert_id" in item.membership and item.membership["alert_id"] != aid
    ):
        raise StoreError("frozen_c1_context_invalid")
    material = item.material or {}
    path = f"$.alerts.{aid}.material" if item.material is not None else None
    mid = material.get("id")
    revision = material.get("revision")
    state = material.get("material_state")
    has_raw = material.get("has_raw")
    gaps = []
    if item.material is None:
        gaps.append("source_material_not_available")
    else:
        if not mid or type(revision) is not int or revision < 1:
            gaps.append("source_material_version_unavailable")
        if mid != item.alert.get("latest_material_id"):
            gaps.append("source_material_version_mismatch")
        if state != "complete":
            gaps.append("source_material_" + (state or "unavailable"))
        if has_raw is not True:
            gaps.append(
                "source_material_no_raw"
                if has_raw is False
                else "source_material_raw_unverified"
            )
        if context.citation_roles.get(path) != "source_label":
            gaps.append("source_material_role_unavailable")
    return CatalogAlert(
        alert_id=aid,
        material_id=mid,
        revision=revision,
        material_state=state,
        has_raw=has_raw,
        available=not gaps,
        source_path=path,
        limitations=list(dict.fromkeys([*item.limitations, *gaps])),
    )


def _incident(iid: str, item: IncidentInput, context: Context) -> CatalogIncident:
    source = item.analysis_material or item.diagnosis_scope or {}
    if (
        ("id" in item.incident and item.incident["id"] != iid)
        or ("incident_id" in source and source["incident_id"] != iid)
        or set(item.case_member_ids)
        != set(item.member_ids).intersection(context.scope.alert_ids)
    ):
        raise StoreError("frozen_c1_context_invalid")
    limitations = list(item.limitations)
    units = []
    for path, binding in bindings(iid, item, context.alerts).items():
        if binding.reason:
            limitations.append(binding.reason)
        elif not binding.alert_ids:
            limitations.append("incident_unit_outside_case")
        elif context.citation_roles.get(path) != "prior_analysis":
            limitations.append("incident_unit_role_unavailable")
        else:
            units.append(
                CatalogUnit(
                    kind=binding.unit["kind"],
                    source_path=path,
                    role="prior_analysis",
                    original_alert_ids=binding.unit["scope"]["alert_ids"],
                    alert_ids=binding.alert_ids,
                    analyzed_alert_ids=binding.analyzed_alert_ids,
                )
            )
    return CatalogIncident(
        incident_id=iid,
        linked_from_case=item.linked_from_case,
        member_ids=item.member_ids,
        case_member_ids=item.case_member_ids,
        source_run_id=source.get("source_run_id"),
        units=units,
        limitations=list(dict.fromkeys(limitations)),
    )


def manual_questions(context) -> dict[str, CatalogQuestion]:
    """Only the memory path sees human targets. The baseline directory stays unchanged."""
    update = getattr(context, "update_context", None) or {}
    result = {}
    for branch, field in (("first_check", "questions"), ("memory_continuations", "entries")):
        plan = update.get(branch)
        if not plan or not isinstance(plan, dict):
            continue
        for index, item in enumerate(plan.get(field, [])):
            if not isinstance(item, dict) or not item.get("manual_text") or item.get("blocked_reason"):
                continue
            key = item.get("target_question_id")
            path = f"$.update_context.{branch}.{field}[{index}]"
            if (not isinstance(key, str) or key != item.get("question_id") or key in result
                    or item.get("target_question_path") != path):
                raise StoreError("memory_recheck_link")
            result[key] = CatalogQuestion(
                question_id=key, text=item["manual_text"], scope=context.scope,
                evidence_requirements=[], source_path=path, role="business",
            )
    return result


def build_catalog(
    run_id: UUID, context_artifact_id: UUID, context: Context
) -> InvestigationCatalog:
    """Project the original questions and references without consulting current pointers."""
    members = set(map(str, context.scope.alert_ids))
    if members != set(context.alerts):
        raise StoreError("frozen_c1_context_invalid")
    questions = []
    for question in context.questions:
        path, _ = question_at(context.questions, question.id)
        questions.append(
            CatalogQuestion(
                question_id=question.id,
                text=question.text,
                scope=question.scope,
                evidence_requirements=question.evidence_requirements,
                source_path=path,
                role="program_coverage" if question.id == "coverage" else "business",
            )
        )
    try:
        return InvestigationCatalog(
            case_id=context.case_id,
            run_id=run_id,
            context_artifact_id=context_artifact_id,
            captured_at=context.captured_at,
            scope=context.scope,
            questions=questions,
            alerts=[
                _alert(aid, context.alerts[aid], context) for aid in sorted(members)
            ],
            incidents=[
                _incident(iid, item, context)
                for iid, item in sorted(context.incidents.items())
            ],
            omissions=context.omissions,
        )
    except (AttributeError, KeyError, TypeError, ValueError):
        raise StoreError("frozen_c1_context_invalid") from None
