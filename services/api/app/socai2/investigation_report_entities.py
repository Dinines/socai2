"""Entities observed in the fields cited by a saved investigation report."""

from typing import Literal
from uuid import UUID

from pydantic import JsonValue

from .baseline_contracts import Contract, Scope
from .baseline_store import StoreError
from .case_data import OCSF_OBSERVATION_PATHS
from .investigation_memory_contracts import Verdict, Version
from .investigation_report_evidence import (
    CitedField,
    ReportFieldReader,
    report_evidence,
)
from .investigation_stage_report import StageReportDraft

EntityKind = Literal["device", "user", "process", "file", "endpoint"]

_OBJECTS: dict[tuple[str, ...], EntityKind] = {
    ("device",): "device",
    ("user",): "user",
    ("actor", "user"): "user",
    ("process",): "process",
    ("actor", "process"): "process",
    ("process", "parent_process"): "process",
    ("file",): "file",
    ("process", "file"): "file",
    ("src_endpoint",): "endpoint",
    ("dst_endpoint",): "endpoint",
}
_IDENTIFIERS = {
    root + "/" + "/".join(path): _OBJECTS[path[:-1]]
    for root in ("/ocsf_json", "/raw_json/ocsf_event", "/raw_json/raw_event")
    for path in OCSF_OBSERVATION_PATHS
    if path[:-1] in _OBJECTS and path[-1] in {"ip", "hostname", "name", "pid", "path"}
}


class EntityAttribute(CitedField):
    name: str
    value: JsonValue


class UnavailableAttribute(CitedField):
    reason: Literal["report_evidence_source_mismatch"]


class ReportEntity(Contract):
    kind: EntityKind
    alert_id: UUID
    material_id: UUID
    revision: Version
    object_path: str
    attributes: list[EntityAttribute]


class EntityQuestion(Contract):
    question_id: UUID
    version: Version
    answer_sequence: Version
    verdict: Verdict
    run_id: UUID
    context_artifact_id: UUID
    source_question_id: str
    source_question_path: str
    scope: Scope


class ReportEntities(Contract):
    case_id: UUID
    report_id: UUID
    sequence: Version
    entities: list[ReportEntity]
    questions: list[EntityQuestion]
    unavailable: list[UnavailableAttribute]
    needs_review: list[UUID]
    unanswered: list[UUID]


async def report_entities(store, draft: StageReportDraft) -> ReportEntities:
    """Group by original object occurrence, never by matching identifier values."""
    index = report_evidence(draft)
    objects: dict[tuple[UUID, UUID, int, str], ReportEntity] = {}
    materials: dict[UUID, list[tuple[ReportEntity, CitedField, str]]] = {}
    needed: set[UUID] = set()
    for entry in index.observations:
        field = entry.field
        kind = _IDENTIFIERS.get(field.path)
        if kind is None:
            continue
        path, name = field.path.rsplit("/", 1)
        key = field.alert_id, field.material_id, field.revision, path
        if key not in objects:
            objects[key] = ReportEntity(
                kind=kind,
                alert_id=field.alert_id,
                material_id=field.material_id,
                revision=field.revision,
                object_path=path,
                attributes=[],
            )
        materials.setdefault(field.material_id, []).append((objects[key], entry, name))
        needed.update(use.question_id for use in entry.uses)

    # Resolve one material at a time without changing first-citation order.
    reader = ReportFieldReader(store, draft)
    unavailable = []
    for entries in materials.values():
        for entity, entry, name in entries:
            try:
                value = await reader.value(entry)
            except StoreError as exc:
                if exc.code != "report_evidence_source_mismatch":
                    raise
                unavailable.append(
                    UnavailableAttribute(
                        field=entry.field, uses=entry.uses, reason=exc.code
                    )
                )
                continue
            entity.attributes.append(
                EntityAttribute(
                    name=name, value=value, field=entry.field, uses=entry.uses
                )
            )
    return ReportEntities(
        case_id=index.case_id,
        report_id=index.report_id,
        sequence=index.sequence,
        entities=[entity for entity in objects.values() if entity.attributes],
        questions=[
            EntityQuestion.model_validate(j, from_attributes=True)
            for j in index.judgments
            if j.question_id in needed
        ],
        unavailable=unavailable,
        needs_review=index.needs_review,
        unanswered=index.unanswered,
    )
