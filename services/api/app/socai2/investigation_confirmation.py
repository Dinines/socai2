"""Bind an explicit, question-scoped human decision to the original candidate."""

from uuid import uuid5

from .baseline_store import StoreError
from .investigation_answer_contracts import REVIEW_SCHEMA, CandidatePreview
from .investigation_answer_store import analysis_id_for as single_id
from .investigation_batch_contracts import RESULT_SCHEMA
from .investigation_batch_store import analysis_id_for as batch_id
from .investigation_memory_contracts import (
    CandidateConfirmation,
    ConfirmCandidate,
    ConfirmedMember,
    FieldRef,
    MemberCheck,
    RecheckAnswer,
    WriteAnswer,
)


def _compatible(direction, finding, verdict):
    if direction == "unknown":
        # An explicit human assessment can fill this gap, never settle the verdict.
        return verdict == "unresolved"
    if direction == "context":
        return finding == "unrelated"
    return direction == finding


def field_pointer(field):
    return FieldRef(material_id=field.material_id, path=field.path)


def confirmation_command(
    question, request: ConfirmCandidate, preview: CandidatePreview
):
    if request.expected_version != question.version:
        raise StoreError("memory_version_conflict")
    if (
        request.source != preview.source
        or question.question_id != request.question_id
        or preview.question_id != question.question_id
        or preview.version != question.version
    ):
        raise StoreError("memory_candidate_stale")
    answer = preview.answer
    model = {check.ref: check for check in answer.checks}
    fields = {entry.ref: entry for entry in preview.fields}
    if (len(model) != len(answer.checks) or len(fields) != len(preview.fields)
            or model.keys() != fields.keys()):
        raise StoreError("memory_candidate_invalid", 422)
    directions = {ref: check.direction for ref, check in model.items()}
    required = {
        (entry.inflow_sequence, entry.field.alert_id)
        for entry in preview.fields
        if entry.inflow_sequence is not None
    }
    members, checks = [], []
    for decision in request.checks:
        entry = fields.get(decision.ref)
        if (
            not entry
            or entry.field.role != "observation"
            or (entry.inflow_sequence, entry.field.alert_id) not in required
        ):
            raise StoreError("memory_candidate_coverage", 422)
        required.remove((entry.inflow_sequence, entry.field.alert_id))
        check = model[decision.ref]
        if not _compatible(check.direction, decision.finding, answer.verdict):
            raise StoreError("memory_candidate_direction", 422)
        directions[decision.ref] = decision.finding
        members.append(
            ConfirmedMember(
                alert_id=entry.field.alert_id,
                ref=decision.ref,
                model_direction=check.direction,
                model_reason=check.reason,
            )
        )
        checks.append(
            MemberCheck(
                inflow_sequence=entry.inflow_sequence,
                alert_id=entry.field.alert_id,
                field=field_pointer(entry.field),
                finding=decision.finding,
                reason=decision.reason,
            )
        )
    if required:
        raise StoreError("memory_candidate_coverage", 422)

    needed = {"supported": "support", "refuted": "counter"}.get(answer.verdict)
    if needed and not any(fields[ref].field.role == "observation" and direction == needed
                          for ref, direction in directions.items()):
        raise StoreError("memory_observation_required", 422)
    if not needed and (not answer.gaps or not answer.next_step):
        raise StoreError("memory_candidate_followup_required", 422)
    details = CandidateConfirmation(
        source=request.source,
        first_check=preview.first_check,
        prepared_artifact_id=preview.prepared_artifact_id,
        result_artifact_id=preview.result_artifact_id,
        run_id=preview.run_id,
        sequence=preview.sequence,
        version=preview.version,
        reason=request.reason,
        members=members,
    )
    data = {
        **request.model_dump(
            include={"operation_key", "question_id", "expected_version"}
        ),
        **answer.model_dump(exclude={"question", "checks"}),
        **{
            direction: [
                field_pointer(fields[ref].field)
                for ref, value in directions.items()
                if value == direction
            ]
            for direction in ("support", "counter")
        },
    }
    if question.pending_inflow_sequences or question.last_recheck_sequence is not None:
        return RecheckAnswer(
            **data,
            run_id=preview.run_id,
            context_artifact_id=preview.context_artifact_id,
            target_question_id=preview.target_question_id,
            checks=checks,
        ), details
    return WriteAnswer(**data), details


def validate_confirmation(state, question, answer):
    """Validate the retained lineage on replay, independently of today's pointers."""
    info = answer.confirmation
    if info.source.kind == "batch":
        identity, schema = (
            batch_id(state.case_id, info.prepared_artifact_id),
            RESULT_SCHEMA,
        )
    else:
        identity, schema = (
            single_id(state.case_id, info.prepared_artifact_id),
            REVIEW_SCHEMA,
        )
    review = answer.recheck
    expected_run = review.run_id if review else question.origin.run_id
    if info.first_check is not None:
        proof = info.first_check
        manual = question.origin.source_kind != "catalog"
        if (
            review or question.current_answer or question.previous_answer_sequences
            or question.version != 1 or question.pending_inflow_sequences
            or proof.case_id != state.case_id or proof.question_id != question.question_id
            or proof.source_run_id != (None if manual else question.origin.run_id)
            or proof.source_context_artifact_id != (None if manual else question.origin.context_artifact_id)
            or (manual and (proof.run_id != question.origin.run_id
                            or proof.context_artifact_id != question.origin.context_artifact_id))
            or proof.run_id == proof.source_run_id
            or proof.context_artifact_id == proof.source_context_artifact_id
        ):
            raise StoreError("memory_candidate_invalid")
        expected_run = proof.run_id
    checks = {c.alert_id: c for c in review.checks} if review else {}
    lower_bound = max(
        question.origin.sequence,
        answer.previous_sequence or 0,
        *question.correction_sequences,
        *question.pending_inflow_sequences,
    )
    if (
        info.source.analysis_id != identity
        or info.result_artifact_id != uuid5(identity, schema)
        or info.run_id != expected_run
        or info.version != question.version
        or not lower_bound <= info.sequence <= state.sequence
        or answer.direction_review is not None
        or question.pending_revision_sequences
        or (review and review.replacements)
        or len({member.ref for member in info.members}) != len(info.members)
        or len(info.members) != len(checks)
        or {member.alert_id for member in info.members} != checks.keys()
        or any(
            not _compatible(
                member.model_direction, checks[member.alert_id].finding, answer.verdict
            )
            for member in info.members
        )
    ):
        raise StoreError("memory_candidate_invalid")
