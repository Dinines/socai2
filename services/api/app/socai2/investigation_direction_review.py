"""Check a human direction review against the formal answer, also during replay."""

from uuid import uuid5

from .baseline_store import StoreError
from .investigation_answer_contracts import REVIEW_SCHEMA
from .investigation_answer_store import analysis_id_for, followup_id_for
from .investigation_hindsight_contracts import RESULT_SCHEMA
from .investigation_hindsight_store import refresh_id_for


def evidence_directions(answer):
    return {
        field: direction
        for direction, fields in (
            ("support", answer.support),
            ("counter", answer.counter),
        )
        for field in fields
    }


def validate_basis(state, question, basis):
    """The case sequence may advance on reassignment or an unrelated question."""
    previous = question.current_answer
    sequence = (
        previous.sequence
        if previous
        else (
            question.previous_answer_sequences[-1]
            if question.previous_answer_sequences
            else None
        )
    )
    if (
        basis.question_id != question.question_id
        or basis.version != question.version
        or not basis.prior_answer_sequence <= basis.sequence <= state.sequence
        or basis.prior_answer_sequence != sequence
        or question.pending_inflow_sequences
        or question.pending_revision_sequences
        or question.last_recheck_sequence is not None
    ):
        raise StoreError("memory_dispute_stale")
    if basis.source.kind == "followup":
        parent = analysis_id_for(state.case_id, basis.prepared_artifact_id)
        expected = followup_id_for(state.case_id, parent)
        schema = REVIEW_SCHEMA
    else:
        expected = refresh_id_for(
            state.case_id, basis.prepared_artifact_id, question.question_id
        )
        schema = RESULT_SCHEMA
    old = state._last_directions.get(question.question_id, {})
    if (
        basis.source.source_id != expected
        or basis.result_artifact_id != uuid5(expected, schema)
        or len({item.ref for item in basis.items}) != len(basis.items)
        or len({item.field for item in basis.items}) != len(basis.items)
        or any(
            item.model_direction == item.prior_direction
            or old.get(item.field) != item.prior_direction
            or (item.field.material_id, item.field.path) in state._withdrawn
            for item in basis.items
        )
    ):
        raise StoreError("memory_dispute_invalid")


def validate_review(state, question, answer):
    review = answer.direction_review
    basis = review.basis
    validate_basis(state, question, basis)
    choices = {d.ref: d.direction for d in review.decisions}
    if (
        answer.recheck is not None
        or len(choices) != len(review.decisions)
        or choices.keys() != {item.ref for item in basis.items}
        or ("unknown" in choices.values() and answer.verdict != "unresolved")
    ):
        raise StoreError("memory_dispute_coverage", 422)
    # Only the disputed fields can change direction in this operation.
    expected = {
        field: direction
        for field, direction in state._last_directions[question.question_id].items()
        if (field.material_id, field.path) not in state._withdrawn
    }
    for item in basis.items:
        choice = choices[item.ref]
        if choice in ("support", "counter"):
            expected[item.field] = choice
        else:
            expected.pop(item.field)
    if evidence_directions(answer) != expected:
        raise StoreError("memory_dispute_direction", 422)
