"""Reuse verified packet findings only. Preserve every line of the original prose."""

import json
import re
from types import SimpleNamespace
from typing import NamedTuple

from .baseline_store import StoreError, digest, encoded
from .investigation_answer_gateway import prepare_answer_wire
from .investigation_batch_contracts import (
    REQUEST_SCHEMA,
    RESPONSE_SCHEMA,
    BatchPlan,
    BatchRecord,
    PacketDecision,
    PacketReuse,
)
from .investigation_batch_projection import (
    plan_batches,
    prepare_batch,
    prepare_batch_input,
    review_batch,
)
from .investigation_batch_store import artifact_id
from .investigation_context_contracts import PreparedContext
from .model_protocol import DEEPSEEK_PROTOCOL

_ALIAS = re.compile(r"(?<![a-zA-Z0-9_])(?:q\d+\.m\d+\.\d+|[qamh]\d+)(?![a-zA-Z0-9_])")
_INVALID = (ValueError, TypeError, KeyError, IndexError, AttributeError, StoreError)


def _key(plan, step):
    return step.question_id, frozenset(
        (plan.mapping[ref]["alert_id"], plan.mapping[ref]["path"])
        for ref in step.field_refs
    )


def verified_request(request, messages, schema) -> bool:
    """Recreate the exact provider request independently of any later response."""
    wire, measurement = request["wire"], request["measurement"]
    provider = SimpleNamespace(
        provider=request["provider"],
        schema_profile=request["schema_profile"],
        model=wire["model"],
    )
    output = measurement["output_tokens"]
    expected = prepare_answer_wire(provider, messages, schema, output)
    reserved = measurement["reserved_total_tokens"]
    return not (
        provider.provider not in ("chat_completions", DEEPSEEK_PROTOCOL)
        or encoded(wire) != encoded(expected)
        or measurement["body_sha256"] != digest(wire)
        or measurement["wire_bytes"] != len(encoded(wire))
        or measurement.get("model", wire["model"]) != wire["model"]
        or measurement["context_fits"] is not True
        or type(output) is not int
        or type(reserved) is not int
        or not 0 < output <= reserved
        or measurement.get("reserved_input_tokens", reserved - output)
        != reserved - output
    )


def verified_exchange(request, response, messages, schema) -> bool:
    """Verify the frozen wire and reported usage without configuring a live model."""
    if (
        not response
        or response["execution"] != "returned"
        or response["finish_reason"] != "stop"
        or response["error"] is not None
        or not isinstance(response["content"], str)
    ):
        return False
    if not verified_request(request, messages, schema):
        return False
    usage = response["usage"]
    output = request["measurement"]["output_tokens"]
    reserved = request["measurement"]["reserved_total_tokens"]
    counts = [usage[k] for k in ("input_tokens", "output_tokens", "total_tokens")]
    return not (
        usage["usage_state"] != "reported"
        or any(type(n) is not int or n < 0 for n in counts)
        or counts[0] + counts[1] != counts[2]
        or counts[2] > reserved
        or counts[1] > output
    )


def verified_batch_step(context, record, step, reviews):
    """Reconstruct the frozen wire and re-evaluate the raw reply, not just its status."""
    claim = record.claim
    (attempt,) = (a for a in record.attempts if a.step_number == step.number)
    if (
        attempt.request_id
        != artifact_id(claim.analysis_id, REQUEST_SCHEMA, step.number)
        or attempt.response_id
        != artifact_id(claim.analysis_id, RESPONSE_SCHEMA, step.number)
        or attempt.request["policy_id"] != claim.policy_id
        or not attempt.review
        or attempt.review.issues
    ):
        return None
    messages, schema, compression = prepare_batch_input(
        context, claim.plan, step, reviews
    )
    expected = compression.model_dump(mode="json") if compression else None
    if attempt.request.get("compression") != expected:
        return None
    if not verified_exchange(attempt.request, attempt.response, messages, schema):
        return None
    checked = review_batch(attempt.response["content"], claim.plan, step, reviews)
    if checked == attempt.review and not checked.issues:
        return checked, attempt.response_id


class _Packet(NamedTuple):
    leaves: dict
    goal: bytes
    members: set
    whole: bool
    conditions: dict
    aliases: dict


def _snapshot(context, plan, step):
    """Use typed canonical values and immutable owners, not positions or SDK ids."""
    messages, _ = prepare_batch(context, plan, step, {})
    view = json.loads(messages[-1]["content"])
    question = view["question"]
    source = context.sources[question.pop("ref")]
    scope = dict(source["scope"])
    members = set(scope.pop("alert_ids"))
    origin = [
        source[k]
        for k in ("run_id", "context_artifact_id", "source_path", "answer_sequence")
    ]
    if question.get("human_statements"):
        origin.append([
            row["reply_id"] for row in source["human_replies"]
            if step.packet_numbers[0] in row["packets"]
        ])
    if source.get("task_feedback"):
        origin.append([
            (row["task_id"], row["revision_id"], row["statement_sha256"])
            for row in source["task_feedback"] if step.packet_numbers[0] in row["packets"]
        ])
    aliases = {("question", step.question_id): step.question}
    leaves, conditions, owners = {}, {}, {}
    for material in view["materials"]:
        fields = material.pop("fields")
        alias = material.pop("alert")
        binding = plan.mapping[fields[0]["ref"]]
        aid, m = binding["alert_id"], binding["material"]
        owners[alias] = aid
        aliases["alert", aid] = alias
        aliases["material", aid, tuple(sorted(f["path"] for f in fields))] = m
        inflow = context.sources[m]["inflow_sequence"]
        for field in fields:
            key = (aid, field["path"])
            aliases["field", key] = field.pop("ref")
            conditions[key] = encoded([material, field.pop("uses"), inflow])
            leaves[key] = encoded([binding["material_id"], binding["revision"], field])
    for card in view["history"]:
        h = card.pop("ref")
        history = context.history["items"][context.sources[h]["history_index"]]
        identity = [
            history["reference"][key]
            for key in ("document_id", "content_sha256", "source")
        ]
        identity.extend([history["reference"].get("binding"),
                         *(context.history.get(k) for k in ("tenant_id","case_id","source_mode",
                                                           "profile_sha256","manifest_sha256"))])
        card["alerts"] = sorted(owners[ref] for ref in card["alerts"])
        key = ("history", digest([identity, card]))
        if key in aliases:
            raise ValueError("ambiguous_history_alias")
        aliases[key] = h
    return _Packet(
        leaves,
        encoded([origin, question, scope]),
        members,
        scope["kind"] == "whole_case",
        conditions,
        aliases,
    )


def _match(context, plan, step, old, record, prior):
    left = _snapshot(old, record.claim.plan, prior)
    right = _snapshot(context, plan, step)
    if left.leaves != right.leaves:
        return "new_or_changed", None
    if (
        left.goal != right.goal
        or left.conditions != right.conditions
        or left.aliases.keys() != right.aliases.keys()
        or not left.members <= right.members
        or (not left.whole and left.members != right.members)
    ):
        return "context_changed", None
    proof = verified_batch_step(old, record, prior, {})
    if not proof:
        return "prior_unverified", None
    checked, response_id = proof
    rename = {old_ref: right.aliases[k] for k, old_ref in left.aliases.items()}
    refs = {ref: rename[ref] for ref in prior.field_refs}
    if set(refs.values()) != set(step.field_refs) or len(rename) != len(right.aliases):
        return "reference_changed", None
    prose = [
        checked.finding,
        *checked.gaps,
        *(check.reason for check in checked.checks),
    ]
    if any(rename.get(ref) != ref for text in prose for ref in _ALIAS.findall(text)):
        return "reference_changed", None
    checks = [c.model_copy(update={"ref": refs[c.ref]}) for c in checked.checks]
    return "verified", PacketReuse(
        source_analysis_id=record.claim.analysis_id,
        source_step_number=prior.number,
        source_response_id=response_id,
        refs=refs,
        review=checked.model_copy(update={"checks": checks}),
    )


def decide_packets(
    context: PreparedContext,
    plan: BatchPlan,
    sources: list[tuple[PreparedContext, BatchRecord, set[int]]],
) -> list[PacketDecision]:
    candidates = {}
    for old, record, allowed in sources:
        claim = record.claim
        try:
            valid = (
                context.case_id == old.case_id == claim.case_id
                and claim.run_id == old.run_id
                and claim.prepared_artifact_id == old.artifact_id
                and claim.sequence == old.sequence
                and record.completed_at
                and record.receipt.freshness == "current"
                and plan_batches(old, recorded=claim.plan) == claim.plan
            )
            for prior in claim.plan.steps:
                if prior.phase == "packet" and prior.number in allowed:
                    key = _key(claim.plan, prior)
                    candidates[key] = (
                        (old, record, prior)
                        if valid and key not in candidates
                        else None
                    )
        except _INVALID:
            continue
    decisions = []
    for step in plan.steps:
        if step.phase != "packet":
            continue
        key = _key(plan, step)
        reason = "prior_unverified" if key in candidates else "new_or_changed"
        reuse = None
        if candidate := candidates.get(key):
            try:
                reason, reuse = _match(context, plan, step, *candidate)
            except _INVALID:
                reason = "prior_unverified"
        decisions.append(
            PacketDecision(step_number=step.number, reason=reason, reuse=reuse)
        )
    return decisions
