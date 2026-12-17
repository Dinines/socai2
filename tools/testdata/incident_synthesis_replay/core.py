"""Rebuild checked parts in memory. The only generation boundary is Runtime.send."""
import asyncio
from copy import deepcopy
from uuid import UUID, uuid4

from app.socai2 import incident_batch_contract as contract
from app.socai2 import incident_batch_execution as execution
from app.socai2 import incident_batch_plan as planner
from app.socai2 import incident_batch_synthesis as synthesis
from app.socai2 import incident_diagnosis_executor as incident
from app.socai2.baseline_store import StoreError, digest, encoded
from app.socai2.case_incident_receipt import check_index
from app.socai2.runtime_policy import (
    DIRECT_SYNTHESIS,
    active_policy,
    draft_limit,
    execution_policy,
)

from .runtime import ReplayError
from .snapshot import read_frozen, require


async def projection(frozen, gateway, limit):
    """Apply the same single-message admission rules before trying a batch."""
    profile = execution_policy("incident_io").incident_io
    try:
        messages, _, _, prepared = incident.incident_model_boundary.build(
            frozen.source, UUID(frozen.run["input_artifact_id"]), profile,
            execution_time=frozen.started.isoformat())
    except StoreError as exc:
        reason = getattr(exc, "capacity_reason", None)
        if reason not in {"incident_message_too_large", "incident_required_input_view_size"}:
            raise
        return exc.projected[-1], reason, None
    policy = active_policy().model
    body = incident.single_request(gateway, policy, messages, prepared)
    if len(encoded(body)) > draft_limit():
        return prepared, "incident_required_input_view_size", None
    _, prepared, measured = await incident.measure_single(
        gateway, body, messages, prepared, frozen.source, profile, policy, limit)
    require(not measured["context_fits"], "batch_trigger_missing")
    return prepared, "model_context_capacity_exceeded", measured


async def recheck_parts(frozen, prepared, args):
    original = frozen.baseline["plan"]
    # A frozen plan can predate both the prompt revision and its final request.
    plan = await planner.plan_incident(prepared, steps=[], reason=frozen.baseline["single_reason"],
                                       replay_protocol=synthesis.synthesis_protocol(original),
                                       replay_prompt_version=original.get("synthesis_prompt_version"), **args)
    if plan["reason"]:
        raise ReplayError(plan["reason"])
    # Only the synthesis reservation may change. The complete local measurements,
    # including body hashes, member scopes, source positions and relations, must match.
    def fixed(record):
        return {key: value for key, value in record.items() if key != "reserve"}

    require(digest(fixed(plan["receipt"])) == digest(fixed(original)), "partition_mismatch")
    reviewed = []
    for n, item in enumerate(plan["parts"], 1):
        step = frozen.steps[n - 1]
        saved = frozen.request(step, n, "part")
        contract.check_part_wire(item["body"], plan["receipt"], plan["context"], item["prepared"])
        measurement, reason = await planner.recheck_step(
            plan, n, item["body"], steps=frozen.steps[:n - 1], **args)
        if reason:
            raise ReplayError(reason)
        expected = execution._request(args["gateway"], item["body"], item["prepared"],
                                      measurement, frozen.plan_id, n, False)
        require(digest(expected) == digest(saved), "local_request_mismatch")
        _, signed = frozen.signed(step, saved)
        checked = contract.check_part(signed["raw"], item["prepared"], n, plan["context"])
        require(digest(checked) == digest(signed["checked_part"]), "local_acceptance_mismatch")
        reviewed.append(checked)
    return plan, reviewed


def system_text(body):
    messages = body.get("messages") or body["input"]
    require(messages[0]["role"] == "system" and isinstance(messages[0]["content"], str),
            "system_message_missing")
    return messages[0]["content"]


def replace_system(body, text):
    copy = deepcopy(body)
    (copy.get("messages") or copy["input"])[0]["content"] = text
    return copy


def compare_body(old, new, allow_change):
    if digest(old) == digest(new):
        return False
    require(allow_change, "synthesis_request_changed")
    require(digest(replace_system(new, system_text(old))) == digest(old), "non_prompt_change")
    return True


async def compare_baseline(frozen, gateway, plan, projection, item, body, allow_change):
    """Bind the preflight reservation as well as the optional actual final request."""
    old = frozen.baseline["plan"]
    n = len(plan["parts"]) + 1
    baseline = frozen.request(frozen.steps[-1], n, "synthesis") if len(frozen.steps) == n else None
    changed = False
    reserve = old["reserve"]
    if baseline:
        changed = compare_body(baseline["body"], body, allow_change)
        measurement = await gateway.measure(baseline["body"], "I")
        original = execution._request(gateway, baseline["body"], item["prepared"], measurement,
                                      frozen.plan_id, n, True)
        require(measurement["context_fits"] and digest(baseline) == digest(original)
                and measurement["reserved_total_tokens"] <= reserve["synthesis_tokens"],
                "synthesis_baseline_invalid")
    # Runtime-dependent seconds_per_step varies with planning latency. Never reuse
    # that number as a new deadline, nor substitute a new local-call budget.
    previous = dict(reserve)
    current = dict(plan["reserve"])
    for row in (previous, current):
        row.pop("seconds_per_step", None)
    if changed:
        template = contract.prepare_synthesis(projection, plan["context"])
        reserved_body = planner.request_body(gateway, template, synthesis=True)
        reserved_body = replace_system(reserved_body, system_text(baseline["body"]))
        old_meter = await gateway.measure(reserved_body, "I")
        current["synthesis_measurement"] = old_meter
        current["synthesis_tokens"] = old_meter["reserved_total_tokens"] + template["reserve_extra_tokens"]
        current["reserved_tokens"] = current["synthesis_tokens"] + sum(
            part["measurement"]["reserved_total_tokens"] for part in plan["parts"])
    require(digest(previous) == digest(current), "synthesis_reservation_mismatch")
    return baseline, changed


def check_answer(payload, prepared, original_id, usage, request):
    """Mirror the executor's signed index and verify that it round-trips."""
    require(incident.usage(payload) == usage and usage["usage_state"] == "reported"
            and usage["total_tokens"] <= request["reserved_token_upper_bound"], "usage_mismatch")
    received = contract.check_synthesis(payload, prepared, original_id, usage, request)
    if received["rejection"] or received["result"] is None:
        raise ReplayError(received["rejection"] or "synthesis_rejected")
    review = prepared["batch_review"]
    marker = {k: review[k] for k in ("synthesis_protocol",) if k in review}
    response = marker
    if marker.get("synthesis_protocol") == DIRECT_SYNTHESIS:
        response = {**marker, "raw": payload, "scope_metrics": received["scope_metrics"],
                    "validated_members": received["validated_members"]}
    else:
        findings = (u["value"] for u in received["retained_units"] if u["kind"] == "findings")
        for saved, raw in zip(received["analysis"]["findings"], findings, strict=True):
            for key in ("source_ids", "counterevidence_ids", "check_ids", "determination"):
                saved[key] = raw[key]
    check_index(received, request, received["analysis"], response=response)
    members = [member["alert_id"] for member in received["analysis"]["members"]]
    require(sorted(members) == sorted(prepared["member_aliases"])
            and len(received["validated_members"]) == len(members), "incomplete_member_coverage")
    # check_synthesis already checks both endpoints, sign, weak links, exceptions and gaps.
    seen = [key for finding in received["analysis"]["findings"] for key in finding["check_ids"]]
    require(sorted(seen) == sorted(row["id"] for row in review["checks"]), "relation_coverage_invalid")
    return {"analysis": received["analysis"], "checked_members": len(members),
            "checked_relations": len(seen), "delivery": received["delivery"]["state"], **marker}


async def replay(profile, rt, *, live=False, allow_change=False):
    frozen = read_frozen(profile)
    limits = incident.Limits.model_validate(frozen.run["limits"])
    # A replay uses the original duration under a fresh monotonic clock. The
    # expired production timestamp is never altered, and no task is rescheduled.
    started = asyncio.get_running_loop().time()
    duration = (limits.deadline_at - frozen.started).total_seconds()
    require(duration > 0, "deadline_reached")
    args = {"gateway": rt.gateway, "limits": limits, "now": frozen.started}
    prepared, trigger, single = await projection(frozen, rt.gateway, duration)
    require(trigger == frozen.baseline["single_reason"]
            and digest(single) == digest(frozen.baseline["single_measurement"]), "single_request_mismatch")
    plan, checked = await recheck_parts(frozen, prepared, args)
    item = contract.prepare_synthesis(prepared, plan["context"], checked)
    body = planner.request_body(rt.gateway, item, synthesis=True)
    target = item["prepared"]
    review = target["batch_review"]
    synthesis.check_synthesis_budget(plan["receipt"], review)
    synthesis.check_synthesis_wire(body, plan["receipt"], plan["context"], review)
    baseline, changed = await compare_baseline(frozen, rt.gateway, plan, prepared, item, body, allow_change)
    n = len(checked) + 1
    measurement, reason = await planner.recheck_step(plan, n, body, steps=frozen.steps[:n - 1], **args)
    if reason:
        raise ReplayError(reason)
    request = execution._request(rt.gateway, body, target, measurement, frozen.plan_id, n, True)
    if baseline and not changed:
        require(digest(request) == digest(baseline), "synthesis_request_changed")
    summary = {
        "mode": "live" if live else "offline",
        "status": "prepared",
        "local_source": profile["local_source"],
        "synthesis_source": "none",
        "baseline": "missing" if not baseline else "prompt_changed" if changed else "matched",
        "groups": [len(row["members"]) for row in checked],
        "members": len(target["member_aliases"]),
        "cross_checks": len(review["checks"]),
        "checked_members": None,
        "checked_relations": None,
        "baseline_sha256": digest(baseline["body"]) if baseline else None,
        "current_sha256": digest(body),
    }
    rt.save("request.json", request)
    rt.save("evidence.json", {"plan": plan["receipt"], "signed_parts": checked, "single": single})
    if baseline:
        rt.save("baseline.json", baseline)
    if live:
        remaining = duration - (asyncio.get_running_loop().time() - started)
        seconds = planner.step_seconds(plan, n, remaining)
        require(seconds > 0, "deadline_reached")
        rt.synthesis_review = review
        payload, usage = await rt.send(body, seconds)
        source, original_id = "real", uuid4()
    elif not baseline or changed or not frozen.steps[-1]["output_artifact_id"]:
        return summary
    else:
        original_id, signed = frozen.signed(frozen.steps[-1], baseline)
        payload, usage = signed["raw"], signed["usage"]
        source = profile.get("frozen_synthesis_source", "unknown")
    result = check_answer(payload, target, original_id, usage, request)
    if not live:
        require(digest(result["analysis"]) == digest(signed["received_analysis"]), "saved_analysis_mismatch")
    rt.save("review.json", result)
    summary.update(status="verified", synthesis_source=source, checked_members=result["checked_members"],
                   checked_relations=result["checked_relations"], delivery=result["delivery"])
    return summary
