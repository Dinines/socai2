"""Read one complete candidate against the current state, with no model call."""

from uuid import UUID

from .baseline_store import StoreError
from .investigation_answer_contracts import CandidateField, CandidatePreview
from .investigation_candidate_sources import load_candidate
from .investigation_catalog import build_catalog
from .investigation_confirmation import field_pointer
from .investigation_context_contracts import MemoryContextRequest
from .investigation_context_inputs import (
    historical_answers,
    question_view,
    select_questions,
)
from .investigation_memory import _bind_fields, _question
from .investigation_memory_contracts import BoundField, CandidateSource
from .investigation_memory_store import current_materials_match
from .investigation_recheck import material_digest


def _fields(state, question, review, mapping, context):
    pending = set(question.pending_inflow_sequences)
    arrivals = {
        member.alert_id: batch.sequence
        for batch in state.inflows
        if batch.sequence in pending
        for member in batch.added
    }
    entries = []
    for check in review.answer.checks:
        try:
            binding = mapping[check.ref]
            if binding["question"] != review.question:
                raise StoreError("memory_candidate_invalid")
            field = BoundField.model_validate(
                {key: binding[key] for key in BoundField.model_fields}
            )
            arrival = context.sources[binding["material"]]["inflow_sequence"]
            entry = CandidateField(ref=check.ref, field=field, inflow_sequence=arrival)
        except (KeyError, ValueError, TypeError):
            raise StoreError("memory_candidate_invalid") from None
        if arrival != arrivals.get(field.alert_id):
            raise StoreError("memory_candidate_stale")
        entries.append(entry)
    if not arrivals.keys() <= {
        entry.field.alert_id for entry in entries if entry.field.role == "observation"
    }:
        raise StoreError("memory_candidate_coverage")
    return entries


async def current_candidate(
    store,
    case,
    state,
    source: CandidateSource,
    question_id: UUID,
    *,
    lock: bool,
) -> CandidatePreview:
    if case["handling_status"] == "resolved":
        raise StoreError("resolved_case_memory_read_only")
    question = _question(state, question_id)
    if question.pending_revision_sequences:
        raise StoreError("memory_revision_pending")
    review, mapping, result, context = await load_candidate(
        store, state.case_id, source, question_id
    )
    # A reassignment or a write to a different question may advance the case.
    # Compare this question's actual version, dependencies and scope instead.
    if (
        context.case_id != state.case_id
        or context.scope_revision != case["scope_revision"]
        or not question.origin.sequence <= context.sequence <= state.sequence
        or review.version != question.version
        or review.question_id != question_id
    ):
        raise StoreError("memory_candidate_stale")
    from .investigation_context_history import current_history

    if not await current_history(store,context,review.question):
        raise StoreError("memory_candidate_stale")
    original_id, original = await store.read_context_record(
        state.case_id, context.run_id
    )
    if original_id != context.context_artifact_id:
        raise StoreError("memory_context_changed")
    catalog = build_catalog(context.run_id, original_id, original)
    pointers = material_digest((a.alert_id, a.material_id) for a in catalog.alerts)
    if not await current_materials_match(store, state.case_id, pointers, lock=lock):
        raise StoreError("memory_material_changed")
    request = MemoryContextRequest(
        operation_key=source.analysis_id,
        run_id=context.run_id,
        context_artifact_id=original_id,
        expected_sequence=state.sequence,
        question_ids=[question_id],
    )
    (selection,) = await select_questions(store, state, request, original, catalog)
    proof = None
    if ((context.run_id != question.origin.run_id or question.origin.source_kind != "catalog")
            and not question.pending_inflow_sequences and not question.last_recheck_sequence):
        from .investigation_first_check import candidate_proof

        proof = await candidate_proof(
            store, state, question, original, catalog, pointers, source, review, context
        )
    if "historical_answer_sequence" in context.sources.get(review.question, {}):
        (selection,) = await historical_answers(store, state, [selection])
    view, origin = question_view(review.question, selection)
    from .investigation_task_feedback import verify_question_additions

    feedback_sources, reply_sources = await verify_question_additions(
        store, original, context, review.question, view, origin,
        feedback_checks=review.feedback_checks, reply_checks=review.reply_checks,
    )
    if (
        (context.run_id != question.origin.run_id)
        != bool((proof and proof.source_run_id) or question.pending_inflow_sequences or question.last_recheck_sequence)
    ):
        raise StoreError("memory_candidate_stale")
    entries = _fields(state, question, review, mapping, context)
    bound = await _bind_fields(
        store,
        state,
        (original, catalog, selection.target),
        [field_pointer(entry.field) for entry in entries],
    )
    if any(
        bound[field.material_id, field.path] != field
        for field in (e.field for e in entries)
    ):
        raise StoreError("memory_candidate_invalid")
    return CandidatePreview(
        source=source,
        question_id=question_id,
        version=review.version,
        sequence=context.sequence,
        prepared_artifact_id=context.artifact_id,
        result_artifact_id=result,
        run_id=context.run_id,
        context_artifact_id=original_id,
        target_question_id=selection.target.question_id,
        first_check=proof,
        answer=review.answer,
        knowledge_refs=review.knowledge_refs,
        feedback_checks=review.feedback_checks,
        feedback_sources=feedback_sources,
        reply_checks=review.reply_checks,
        reply_sources=reply_sources,
        fields=entries,
    )
