"""Read a saved synthesis request and resolve its fields against the original Run."""

import json
from types import SimpleNamespace
from uuid import UUID

from .baseline_store import StoreError, encoded
from .case_data import material_role
from .investigation_answer_review import project_view
from .investigation_batch_contracts import REQUEST_SCHEMA
from .investigation_batch_projection import prepare_batch_input
from .investigation_batch_store import artifact_id, read_batches, reused_reviews
from .investigation_batches import _continuation, _original_packets
from .investigation_catalog import build_catalog
from .investigation_context_history import current_history
from .investigation_context_inputs import read_materials
from .investigation_memory_contracts import BoundField
from .investigation_memory_store import current_materials_match, read_memory
from .investigation_packet_reuse import verified_batch_step, verified_request
from .investigation_revision import checked_leaf
from .investigation_summary_contracts import (
    SummaryBinding,
    SummaryEvidence,
    SummaryRef,
    SynthesisSummary,
)

_UNAVAILABLE = "memory_summary_unavailable"
_INVALID = "memory_summary_invalid"
_MATERIAL = "memory_summary_material"
_MALFORMED = (
    TypeError,
    KeyError,
    ValueError,
    IndexError,
    AttributeError,
    RecursionError,
)


def _require(condition):
    if not condition:
        raise StoreError(_INVALID)


async def _reviews(store, record, context, step):
    claim = record.claim
    local = [
        s
        for s in claim.plan.steps
        if s.phase == "packet" and s.question_id == step.question_id
    ]
    carried = reused_reviews(claim)
    if any(s.number in carried for s in local):
        replay = await _continuation(
            store,
            claim.continuation,
            context,
            claim.plan,
            SimpleNamespace(identity=claim.policy_id),
        )
        _require(replay == claim.continuation)
    reviews = {}
    for packet in local:
        if packet.number in carried:
            reviews[packet.number] = carried[packet.number]
        else:
            proof = verified_batch_step(context, record, packet, {})
            _require(proof is not None)
            reviews[packet.number] = proof[0]
    return reviews


async def _frozen(store, case_id, reference):
    """A durable request can be inspected even if the final answer never arrived."""
    try:
        record = await read_batches(store, case_id, reference.analysis_id)
        claim = record.claim
        n = reference.step_number
        _require(
            claim.case_id == case_id and claim.analysis_id == reference.analysis_id
        )
        attempt = next((a for a in record.attempts if a.step_number == n), None)
        if (
            attempt is None
            or claim.plan.steps[n - 1].phase != "synthesis"
            or "compression" not in attempt.request
        ):
            raise StoreError(_UNAVAILABLE, 404)
        step = claim.plan.steps[n - 1]
        context, _, _ = await _original_packets(store, record, set())
        reviews = await _reviews(store, record, context, step)
        messages, schema, compression = prepare_batch_input(
            context, claim.plan, step, reviews
        )
        request = attempt.request
        _require(
            compression is not None
            and encoded(request.get("compression"))
            == encoded(compression.model_dump(mode="json"))
            and compression.after_bytes == len(encoded(messages))
            and set(compression.refs) == set(step.field_refs)
            and attempt.request_id == artifact_id(claim.analysis_id, REQUEST_SCHEMA, n)
            and verified_request(request, messages, schema)
        )
        bindings = {}
        for ref in step.field_refs:
            info = claim.plan.mapping[ref]
            _require(
                info["question"] == step.question
                and info["packet_number"] in step.packet_numbers
            )
            bindings[ref] = SummaryBinding(
                packet_number=info["packet_number"],
                field=BoundField.model_validate(
                    {k: info[k] for k in BoundField.model_fields}
                ),
            )
        summary = SynthesisSummary(
            reference=reference,
            request_id=attempt.request_id,
            prepared_artifact_id=context.artifact_id,
            run_id=context.run_id,
            question_id=step.question_id,
            version=step.version,
            sequence=context.sequence,
            freshness="unknown",
            compression=compression,
            view=json.loads(messages[-1]["content"]),
            bindings=bindings,
        )
        return summary, context, step, claim.material_digest
    except StoreError as exc:
        if exc.code in {_INVALID, _UNAVAILABLE}:
            raise
        if exc.code == "memory_batch_not_found":
            raise StoreError(_UNAVAILABLE, 404) from None
        raise StoreError(_INVALID) from None
    except _MALFORMED:
        raise StoreError(_INVALID) from None


async def read_summary(store, case_id: UUID, reference: SummaryRef) -> SynthesisSummary:
    summary, context, step, pointers = await _frozen(store, case_id, reference)
    case = await store.case(case_id, lock=False)
    state = await read_memory(store, case_id)
    question = next(
        (q for q in state.questions if q.question_id == step.question_id), None
    )
    origin = context.sources[step.question]
    current = (
        case["handling_status"] != "resolved"
        and case["scope_revision"] == context.scope_revision
        and question is not None
        and question.origin.sequence <= context.sequence <= state.sequence
        and question.version == step.version
        and str(question.origin.run_id) == origin.get("run_id")
        and str(question.origin.context_artifact_id)
        == origin.get("context_artifact_id")
        and question.origin.source_path == origin.get("source_path")
        # A sibling can withdraw a shared leaf without changing this question.
        and state._withdrawn.isdisjoint(
            (binding.field.material_id, binding.field.path)
            for binding in summary.bindings.values()
        )
        and await current_materials_match(store, case_id, pointers, lock=False)
        and await current_history(store, context, step.question)
    )
    return summary.model_copy(update={"freshness": "current" if current else "stale"})


async def expand_summary(
    store, case_id: UUID, reference: SummaryRef
) -> list[SummaryEvidence]:
    """Never resolve an old field via the current alert pointer or a shared value."""
    summary, context, step, _ = await _frozen(store, case_id, reference)
    values = {}
    for number in step.packet_numbers:
        packet = context.packets[number - 1]
        questions, _ = project_view(packet.view, context.sources)
        for material in questions[step.question]["materials"]:
            for leaf in material["fields"]:
                values[leaf["ref"]] = leaf["value"]
    _require(values.keys() == summary.bindings.keys())
    try:
        original_id, original = await store.read_context_record(case_id, summary.run_id)
        _require(original_id == context.context_artifact_id)
        catalog = build_catalog(summary.run_id, original_id, original)
        members = {str(b.field.alert_id) for b in summary.bindings.values()}
        rows = await read_materials(store, catalog, members, original)
        expanded = []
        for ref, binding in summary.bindings.items():
            field = binding.field
            row = rows[str(field.alert_id)]
            value = checked_leaf(row, field.path)
            parts = [
                p.replace("~1", "/").replace("~0", "~")
                for p in field.path.split("/")[1:]
            ]
            if (
                str(row["id"]) != str(field.material_id)
                or type(row["revision"]) is not int
                or row["revision"] != field.revision
                or material_role(parts, value) != field.role
                or encoded(value) != encoded(values[ref])
            ):
                raise StoreError(_MATERIAL)
            expanded.append(
                SummaryEvidence(
                    ref=ref,
                    packet_number=binding.packet_number,
                    field=field,
                    value=value,
                )
            )
        return expanded
    except (StoreError, *_MALFORMED):
        raise StoreError(_MATERIAL) from None
