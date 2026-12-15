"""Save a draft index with its receipt; replay only its exact historical inputs."""

from uuid import UUID, uuid5

from pydantic import ValidationError
from sqlalchemy import select

from .baseline_context import reference
from .baseline_contracts import Actor
from .baseline_store import F, StoreError, digest, encoded
from .investigation_catalog import build_catalog
from .investigation_memory import active_fields
from .investigation_memory_store import current_materials_match, read_memory
from .investigation_recheck import material_digest
from .investigation_revision import find_revisions
from .investigation_stage_report import (
    ACTION,
    SCHEMA,
    StageReportDraft,
    StageReportIndex,
    StageReportPage,
    StageReportReceipt,
    StageReportRequest,
    assemble_report,
    report_summary,
    report_view,
)

_CHANGED = "stage_report_basis_changed"
_INVALID = "stage_report_invalid"


async def _catalog(store, case_id, source, revision, error):
    context_id, context = await store.read_context_record(case_id, source.run_id)
    frozen_revision = context.case.get("scope_revision")
    if (
        context_id != source.context_artifact_id
        or context.case_id != case_id
        or type(frozen_revision) is not int
        or frozen_revision != revision
    ):
        raise StoreError(error)
    return build_catalog(source.run_id, context_id, context)


async def prepare_stage_report(
    store, case_id: UUID, request: StageReportRequest, actor: Actor
) -> StageReportReceipt:
    case = await store.case(case_id)
    intent = digest(
        {
            "case_id": str(case_id),
            "actor_id": str(actor.user_id),
            "request": request.model_dump(mode="json"),
        }
    )
    prior = await store.receipt(case_id, request.operation_key, ACTION)
    if prior is not None:
        if prior["request_hash"] != intent:
            raise StoreError("operation_key_conflict")
        return StageReportReceipt.model_validate(prior["outcome"])
    if case["handling_status"] == "resolved":
        raise StoreError("resolved_case_memory_read_only")

    state = await read_memory(store, case_id)
    if state.sequence != request.expected_sequence:
        raise StoreError(_CHANGED)
    catalog = await _catalog(store, case_id, request, case["scope_revision"], _CHANGED)
    # The Case lock protects membership. Check all latest pointers under lock,
    # then check dependencies still citing fields from earlier material versions.
    pointers = material_digest((a.alert_id, a.material_id) for a in catalog.alerts)
    if not await current_materials_match(
        store, case_id, pointers
    ) or await find_revisions(
        store, (ref for q in state.questions for ref in active_fields(q))
    ):
        raise StoreError(_CHANGED)

    draft = assemble_report(
        state,
        catalog,
        report_id=uuid5(case_id, f"{SCHEMA}:{request.operation_key}"),
        scope_revision=case["scope_revision"],
        actor_id=actor.user_id,
        captured_at=await store.now(),
    )
    contexts = {draft.context_artifact_id}
    for q in draft.questions:
        if q.origin.context_artifact_id is not None:
            contexts.add(q.origin.context_artifact_id)
        if q.answer and q.answer.recheck:
            contexts.add(q.answer.recheck.context_artifact_id)
    await store.save_input_artifact(
        case_id,
        None,
        draft.report_id,
        draft.index().model_dump(mode="json"),
        kind="source_snapshot",
        schema=SCHEMA,
        captured_at=draft.captured_at,
        refs=[reference("artifact", c, "execution_receipt") for c in sorted(contexts)],
        actor_id=actor.user_id,
    )
    receipt = draft.receipt()
    await store.event(
        case_id,
        request.operation_key,
        actor.snapshot(),
        ACTION,
        {"request_hash": intent, "outcome": receipt.model_dump(mode="json")},
        [],
    )
    return receipt


def _indexes(store, case_id: UUID):
    return select(F).where(
        *store.where(
            F,
            F.c.case_id == case_id,
            F.c.run_id.is_(None),
            F.c.step_id.is_(None),
            F.c.kind == "source_snapshot",
            F.c.schema_version == SCHEMA,
        )
    )


def _decode(row, case_id: UUID, report_id: UUID) -> StageReportIndex:
    content = row["content_json"]
    if (
        row["material_state"] != "complete"
        or row["blob_ref"] is not None
        or not isinstance(content, dict)
        or row["size_bytes"] != len(encoded(content))
        or row["sha256"] != digest(content)
    ):
        raise StoreError(_INVALID)
    try:
        index = StageReportIndex.model_validate(content)
    except ValidationError:
        raise StoreError(_INVALID) from None
    if (
        index.report_id != report_id
        or index.case_id != case_id
        or index.actor_id != row["created_by"]
        or index.captured_at != row["captured_at"]
    ):
        raise StoreError(_INVALID)
    return index


async def read_stage_report(store, case_id: UUID, report_id: UUID) -> StageReportDraft:
    row = await store.one(_indexes(store, case_id).where(F.c.id == report_id))
    if row is None:
        raise StoreError("stage_report_not_found", 404)
    return await _restore(store, _decode(row, case_id, report_id))


async def _restore(store, index: StageReportIndex) -> StageReportDraft:
    case_id = index.case_id
    catalog = await _catalog(store, case_id, index, index.scope_revision, _INVALID)
    state = await read_memory(store, case_id, index.sequence)
    draft = assemble_report(
        state,
        catalog,
        report_id=index.report_id,
        scope_revision=index.scope_revision,
        actor_id=index.actor_id,
        captured_at=index.captured_at,
    )
    if draft.index() != index:
        raise StoreError(_INVALID)
    return draft


async def read_stage_reports(
    store, case_id: UUID, *, report_id: UUID | None = None
) -> StageReportPage:
    """Validate the Case directory, replay only the selected immutable prefix."""
    await store.case(case_id, lock=False)
    rows = (await store.db.execute(_indexes(store, case_id))).mappings()
    indexes = [_decode(row, case_id, row["id"]) for row in rows]
    indexes.sort(key=lambda i: (i.captured_at, i.sequence, i.report_id), reverse=True)
    selected = next(
        (i for i in indexes if report_id is None or i.report_id == report_id), None
    )
    if report_id is not None and selected is None:
        raise StoreError("stage_report_not_found", 404)
    try:
        return StageReportPage(
            case_id=case_id,
            reports=[report_summary(index) for index in indexes],
            report=report_view(await _restore(store, selected)) if selected else None,
        )
    except ValidationError:
        raise StoreError(_INVALID) from None
