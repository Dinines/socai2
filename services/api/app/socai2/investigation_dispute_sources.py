"""Reproduce field disagreements from immutable artifacts, without model access."""

import json
from uuid import UUID, uuid5

from .baseline_store import StoreError
from .investigation_answer_contracts import REVIEW_SCHEMA, QuestionAnswer
from .investigation_answer_review import _invalid_number, _unique
from .investigation_answer_store import read_analysis
from .investigation_context import read_context
from .investigation_context_contracts import PreparedContext
from .investigation_followup import prepare_followup, review_followup
from .investigation_hindsight_contracts import RESULT_SCHEMA
from .investigation_hindsight_projection import _same_question, _unpack, project, review
from .investigation_hindsight_store import read_refresh
from .investigation_memory_contracts import (
    BoundField,
    DirectionBasis,
    DirectionDispute,
    DirectionSource,
)


def _require(condition, error="memory_dispute_invalid"):
    if not condition:
        raise StoreError(error)


def _eligible(condition):
    _require(condition, "memory_dispute_ineligible")


def _items(issues, checks, mapping, history=None):
    """Only an actual rejected check can supply the analyst's comparison."""
    _require(issues, "memory_dispute_empty")
    items = []
    fields = set()
    for issue in issues:
        kind, _, ref = issue.partition(":")
        _eligible(
            kind in {"direction_conflict", "historical_direction_conflict"} and ref
        )
        source = mapping[ref]
        if kind == "historical_direction_conflict":
            _require(history is not None)
            direction = history.directions[ref]
        else:
            directions = set(source["uses"]) & {"support", "counter"}
            _eligible(len(directions) == 1)
            direction = directions.pop()
        check = checks[ref]
        field = BoundField.model_validate(
            {k: source[k] for k in BoundField.model_fields}
        )
        key = (field.material_id, field.path)
        _require(
            key not in fields and check.ref == ref and check.direction != direction
        )
        fields.add(key)
        items.append(
            DirectionDispute(
                ref=ref,
                field=field,
                prior_direction=direction,
                model_direction=check.direction,
                model_reason=check.reason,
            )
        )
    return items


async def _followup(store, context, record, question_id):
    response = record.response or {}
    _eligible(
        record.parent_analysis_id
        and not record.issues
        and response.get("execution") == "returned"
        and response.get("finish_reason") == "stop"
        and response.get("error") is None
        and isinstance(response.get("content"), str)
    )
    parent = await read_analysis(store, context.case_id, record.parent_analysis_id)
    _require(parent.receipt.analysis_id == record.parent_analysis_id)
    _, mapping, _, targets = prepare_followup(context, parent)
    _require(
        record.mapping == mapping and record.request.get("followup_targets") == targets
    )
    questions, issues, changes = review_followup(
        response["content"], context, parent, targets
    )
    _require(not issues and questions == record.questions and changes == record.changes)
    selected = [q for q in questions if q.question_id == question_id]
    _eligible(len(selected) == 1 and selected[0].question in targets)
    question = selected[0]
    checks = {
        c.ref: c.after
        for c in changes
        if c.question == question.question
        and c.status == "disputed"
        and c.after is not None
    }
    return (
        question.question,
        question.version,
        _items(question.issues, checks, mapping),
        None,
    )


async def _refresh(store, context, record, question_id):
    # The refresh helpers also use the memory store to read an earlier sequence.
    from .investigation_hindsight import _previous_units, _result, historical_comparison

    _eligible(
        record.question_id == question_id
        and record.scope_revision == context.scope_revision
        and record.receipt.coverage == "complete"
        and record.reply
        and record.reply.content
        and record.receipt.status in {"candidate", "needs_review"}
    )
    parent = None
    if record.parent_refresh_id:
        parent = await read_refresh(store, context.case_id, record.parent_refresh_id)
        _require(
            parent.question_id == question_id and parent.ordinal + 1 == record.ordinal
        )
    _require(_previous_units(parent) == record.previous_units)
    frozen = record.projection
    expected = project(context, question_id, parent.projection if parent else None)
    # Preserve old wire contracts, but always derive scopes, values and aliases
    # again from the exact prepared packet and its predecessor's document ids.
    _require(
        expected.version == record.version
        and frozen.mapping == expected.mapping
        and frozen.documents == expected.documents
        and _same_question(frozen, expected.subject)
    )
    if frozen.subject is not None:
        _require(
            frozen.query == expected.query
            and frozen.response_schema == expected.response_schema
        )
    saved = _result(record, record.reply, True, record.completed_at)
    _require(
        saved.receipt == record.receipt
        and saved.review == record.review
        and saved.issues == record.issues
    )
    _eligible(saved.review and set(saved.issues) == set(saved.review.issues))
    comparison = await historical_comparison(store, context, frozen)
    if record.historical_comparison is not None:
        _require(comparison == record.historical_comparison)
    # Some older candidates predate historical comparison. Recheck the exact
    # stored answer in memory only. Never overwrite its original review.
    checked = review(frozen, record.reply, historical_comparison=comparison)
    raw = record.reply.structured_output
    if frozen.response_schema is None:
        raw = json.loads(
            record.reply.content,
            object_pairs_hook=_unique,
            parse_constant=_invalid_number,
        )
    elif frozen.subject is not None:
        raw, error = _unpack(raw)
        _eligible(not error)
    answer = QuestionAnswer.model_validate(raw, strict=True)
    checks = {row.ref: row for row in answer.checks}
    items = _items(checked.issues, checks, frozen.mapping, comparison)
    target = frozen.mapping[items[0].ref]["packet_question"]
    return (
        target,
        record.version,
        items,
        comparison.answer_sequence if comparison else None,
    )


async def load_disputes(
    store, case_id: UUID, source: DirectionSource, question_id: UUID
) -> tuple[DirectionBasis, PreparedContext]:
    """Return the frozen basis. Current applicability is checked separately under the case lock."""
    followup = source.kind == "followup"
    read, extract, schema = (
        (read_analysis, _followup, REVIEW_SCHEMA)
        if followup
        else (read_refresh, _refresh, RESULT_SCHEMA)
    )
    record = await read(store, case_id, source.source_id)
    identity = record.receipt.analysis_id if followup else record.receipt.refresh_id
    _require(identity == source.source_id)
    _eligible(
        record.completed_at is not None
        and record.receipt.freshness == "current"
        and record.receipt.execution == "returned"
    )
    context = await read_context(store, case_id, record.prepared_artifact_id)
    _require(
        record.case_id == case_id == context.case_id
        and record.run_id == context.run_id
        and record.prepared_artifact_id == context.artifact_id
        and record.sequence == context.sequence
    )
    try:
        target, version, items, historical = await extract(
            store, context, record, question_id
        )
        origin = context.sources[target]
        _require(
            origin["question_id"] == str(question_id) and origin["version"] == version
        )
        _eligible(
            not origin.get("pending_inflow_sequences")
            and not origin.get("pending_revision_sequences")
        )
        prior = historical or origin.get("answer_sequence")
        _require(type(prior) is int and 0 < prior <= context.sequence)
        return DirectionBasis(
            source=source,
            question_id=question_id,
            version=version,
            sequence=context.sequence,
            prepared_artifact_id=context.artifact_id,
            result_artifact_id=uuid5(source.source_id, schema),
            prior_answer_sequence=prior,
            items=items,
        ), context
    except (TypeError, KeyError, ValueError, IndexError, RecursionError):
        raise StoreError("memory_dispute_invalid") from None
