"""Verify one frozen candidate from original analysis artifacts, without dispatch."""

from types import SimpleNamespace
from uuid import UUID

from . import investigation_answer_store as singles
from . import investigation_batch_store as batches
from .baseline_store import StoreError, encoded
from .investigation_answer_contracts import (
    REQUEST_SCHEMA,
    REVIEW_SCHEMA,
    QuestionReview,
)
from .investigation_answer_review import prepare_questions, review_answers
from .investigation_batch_contracts import RESULT_SCHEMA
from .investigation_batches import _continuation, _frozen_inputs, _original_packets
from .investigation_context_contracts import PreparedContext
from .investigation_memory_contracts import CandidateSource
from .investigation_packet_reuse import verified_batch_step, verified_exchange


def _require(condition):
    if not condition:
        raise StoreError("memory_candidate_invalid")


def _eligible(condition):
    if not condition:
        raise StoreError("memory_candidate_unavailable")


def _select(record, question_id):
    _eligible(record.completed_at is not None and record.receipt.freshness == "current")
    choices = [q for q in record.questions if q.question_id == question_id]
    _eligible(len(choices) == 1)
    question = choices[0]
    _eligible(
        question.status == "candidate" and question.answer and not question.issues
    )
    _require(question.answer.question == question.question)
    return question


async def _single(store, case_id, identity, question_id):
    record = await singles.read_analysis(store, case_id, identity)
    _eligible(
        record.parent_analysis_id is None
        and not record.changes
        and "followup_targets" not in record.request
        and record.receipt.execution == "returned"
    )
    question = _select(record, question_id)
    context, catalog, pointers = await _frozen_inputs(
        store, case_id, record.prepared_artifact_id
    )
    # The single read model does not expose these two original claim bindings.
    row = await singles._part(store, case_id, identity, REQUEST_SCHEMA)
    claim = row["content_json"]
    _require(
        record.receipt.analysis_id == identity
        and record.case_id == case_id == context.case_id
        and context.artifact_id == record.prepared_artifact_id
        and record.run_id == context.run_id
        and record.service_origin == context.service_origin
        and record.sequence == context.sequence
        and claim["scope_revision"] == context.scope_revision
        and claim["material_digest"] == pointers
    )
    messages, mapping, schema = prepare_questions(
        context, cite_history=record.request.get("cite_history", False)
    )
    _require(encoded(mapping) == encoded(record.mapping))
    _require(verified_exchange(record.request, record.response, messages, schema))
    questions, issues = review_answers(record.response["content"], context, mapping)
    _require(questions == record.questions and issues == record.issues)
    available = {
        str(a.alert_id): (str(a.material_id), a.revision)
        for a in catalog.alerts
        if a.available
    }
    _require(
        all(
            available.get(m["alert_id"]) == (m["material_id"], m["revision"])
            for m in mapping.values()
            if m["question"] == question.question
        )
    )
    return question, mapping, singles.artifact_id(identity, REVIEW_SCHEMA), context


async def _batch(store, case_id, identity, question_id):
    record = await batches.read_batches(store, case_id, identity)
    question = _select(record, question_id)
    claim = record.claim
    _require(
        claim.case_id == case_id
        and claim.analysis_id == record.receipt.analysis_id == identity
    )
    context, _, _ = await _original_packets(store, record, set())
    steps = [s for s in claim.plan.steps if s.question_id == question_id]
    _require(steps and steps[-1].phase in {"whole", "synthesis"})
    carried = batches.reused_reviews(claim)
    if any(s.number in carried for s in steps):
        # Recompute from the actual generation, never from the carried text alone.
        prior = claim.continuation
        replay = await _continuation(
            store, prior, context, claim.plan, SimpleNamespace(identity=claim.policy_id)
        )
        _require(replay == prior)
    reviews = {}
    for step in steps:
        _require(
            step.question == question.question and step.version == question.version
        )
        if step.number in carried:
            reviews[step.number] = carried[step.number]
        else:
            verified = verified_batch_step(context, record, step, reviews)
            _require(verified is not None)
            reviews[step.number] = verified[0]
    last = reviews[steps[-1].number]
    _require(
        last.answer == question.answer
        and last.feedback_checks == question.feedback_checks
        and last.reply_checks == question.reply_checks
    )
    return (
        question,
        claim.plan.mapping,
        batches.artifact_id(identity, RESULT_SCHEMA),
        context,
    )


async def load_candidate(
    store, case_id: UUID, source: CandidateSource, question_id: UUID
) -> tuple[QuestionReview, dict, UUID, PreparedContext]:
    """Current applicability and material binding are checked under the case lock."""
    try:
        _require(source.kind in {"single", "batch"})
        load = _single if source.kind == "single" else _batch
        question, mapping, result, context = await load(
            store, case_id, source.analysis_id, question_id
        )
        origin = context.sources[question.question]
        fields = {
            ref: field
            for ref, field in mapping.items()
            if field["question"] == question.question
        }
        _require(
            origin["question_id"] == str(question_id)
            and origin["version"] == question.version
            and fields
            and {c.ref for c in question.answer.checks} == fields.keys()
        )
        return question, fields, result, context
    except StoreError as exc:
        if exc.code in {"memory_candidate_unavailable", "memory_candidate_invalid"}:
            raise
        raise StoreError("memory_candidate_invalid") from None
    except (
        TypeError,
        KeyError,
        ValueError,
        IndexError,
        AttributeError,
        RecursionError,
    ):
        raise StoreError("memory_candidate_invalid") from None
