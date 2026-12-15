"""Capacity admission for one frozen Case stage. Planning never generates an answer."""
import asyncio
from datetime import timedelta

from app._vendor.llm_contract_rules import _MAX_MESSAGE_CHARS
from app.services.llm_safety import classify_message

from .baseline_capacity import remaining_seconds
from .baseline_model_view import blocked, blocked_message
from .baseline_store import StoreError, digest, encoded
from .runtime_policy import active_policy, draft_limit
from .token_budget import measure_with_deadline

LEGACY_VERSION = "socai2.case-group-plan.v1"
V2_VERSION = "socai2.case-group-plan.v2"
VERSION = "socai2.case-group-plan.v3"
CONTEXT_STOPS = {"model_context_capacity_exceeded", "final_context_capacity_exceeded"}


def capacity_only(messages, stage):
    """Classify length separately, checking the parts a size-first guard cannot scan."""
    if not messages:
        return None
    oversized = len(encoded(messages)) > draft_limit()
    for message in messages:
        value = message["content"]
        for text in (value, encoded(value).decode()) if stage == "C3" else (value,):
            if len(text) > _MAX_MESSAGE_CHARS:
                oversized = True
            elif classify_message(text):
                return None
            if any(classify_message(text[i:i + 4000]) for i in range(0, len(text), 3500)):
                return None
    if oversized:
        return ("case_input_exceeds_prepared_limit" if len(encoded(messages)) > draft_limit()
                else "case_group_message_too_large")
    return None


def check_wire(body, stage, *, extra=0):
    """Check exact provider messages and the original preparation budget."""
    messages = body.get("messages", body.get("input"))
    guard = blocked if stage == "C3" else blocked_message
    if any(guard(m["content"]) for m in messages):
        if not capacity_only(messages, stage):
            raise StoreError("case_group_message_guard", 422)
        return False
    return (len(encoded(body)) + extra <= draft_limit()
            and all(len(encoded(m["content"]).decode() if stage == "C3" else m["content"]) + extra
                    <= _MAX_MESSAGE_CHARS for m in messages))


def _partition_order(context):
    """Keep larger comparable outcomes together before a possible tail split."""
    comparison = context.get("result_comparison") or {}
    if comparison.get("missing"):
        return {}
    members = context["members"]
    order = {}
    for scope in comparison.get("scopes", ()):
        parts = scope["partitions"]
        if len(parts) < 2 or not all(p.get("representative") for p in parts):
            continue
        # comparison() verified each member's activity, version and result
        # role. Keep this scope at its first partition; break ties as before.
        sizes = {members[p["members"][0]]["partition"]: len(p["members"]) for p in parts}
        first = min(sizes)
        order.update({key: (first, -size, key) for key, size in sizes.items()})
    return order


def _ordered(context):
    from .incident_batch_plan import _components
    members = context["members"]
    order = _partition_order(context)

    def key(alias):
        member = members[alias]
        partition = member["partition"] or ""
        return (order.get(partition, (partition, 0, partition)), member["object_key"] or "",
                member["event_time"] or "", alias)

    aliases = sorted(members, key=key)
    groups = _components(aliases, context["relations"])
    pending = [a for group in groups for a in group]
    return pending, {g[0] for g in groups}


def call_seconds(remaining, calls):
    if remaining < calls:
        raise StoreError("case_group_time_insufficient", 422)
    return min(active_policy().single_model_timeout_seconds, remaining / calls)


def valid_measurement(measured, body):
    return (measured.get("body_sha256") == digest(body)
            and type(measured.get("reserved_total_tokens")) is int
            and measured["reserved_total_tokens"] > 0
            and type(measured.get("context_fits")) is bool)


def _balanced_pair(pending, starts):
    """Choose the nearest complete component boundary without changing order."""
    boundaries = (i for i, alias in enumerate(pending) if i and alias in starts)
    cut = min(boundaries, key=lambda i: abs(len(pending) - 2 * i), default=None)
    return [pending[:cut], pending[cut:]] if cut else []


async def plan_stage(prepared, stage, trigger, gateway, *, wire, output, calls, limits, now, reservation, prior=()):
    """Group complete members, preflight all local requests and the synthesis upper bound."""
    from . import case_group_synthesis as contract
    start = asyncio.get_running_loop().time()

    def remaining():
        current = now + timedelta(seconds=asyncio.get_running_loop().time() - start)
        return remaining_seconds(limits, current, reservation, stage)

    async def measure(body):
        result = await measure_with_deadline(gateway, body, stage, remaining())
        if not valid_measurement(result, body):
            raise StoreError("case_group_meter_invalid", 422)
        return result

    receipt = {"version": VERSION, "type": "case_group_plan", "stage": stage, "trigger": trigger,
               "members": prepared["case_boundary"]["member_aliases"],
               "input_artifact_ids": prepared["input_artifact_ids"], "available_calls": calls,
               "final_reservation": reservation, "parts": [], "state": "not_sent"}
    plan = {"receipt": receipt, "requests": [], "parts": []}
    try:
        context = plan["context"] = contract.group_context(stage, prepared)
        from .case_group_results import comparison
        if contrast := comparison(context, prepared["case_group_data"]):
            context["result_comparison"] = receipt["result_comparison"] = contrast
            context["source_binding"] = digest([context["source_binding"], contrast])
        receipt["source_binding"] = context["source_binding"]
        pending, starts = _ordered(context)
        if len(pending) < 2:
            raise StoreError("case_group_member_too_large", 422)
        if calls < 3:
            raise StoreError("case_group_calls_insufficient", 422)
        policy = active_policy().model

        def candidate(number, aliases):
            packet = contract.prepare_part(context, number, aliases, version=receipt["version"])
            body = wire(packet["messages"], packet["output_format"], False)
            if packet["max_output_bytes"] > policy.output_tokens[stage] or not check_wire(body, stage):
                return None
            return packet, body

        from .baseline_analysis import budget_reason
        from .case_group_relations import VERSION as relation_version
        from .case_group_relations import binding, partition, relation_input

        def local_plan(proposal, mode):
            return {**plan, "parts": [p[0] for p in proposal],
                    "requests": [{**packet, "body": body} for _, packet, body, _ in proposal],
                    "receipt": {**receipt, "partition": mode, "parts": [
                        {"part_no": n, "aliases": aliases, "source_ids": list(packet["source_map"]),
                         "measurement": measured, "max_output_bytes": packet["max_output_bytes"]}
                        for n, (aliases, packet, _, measured) in enumerate(proposal, 1)]}}

        def charge_reason(charges):
            return budget_reason(prior, limits, 0, now + timedelta(seconds=asyncio.get_running_loop().time() - start),
                reserve_calls=len(charges) - 1, reservation=reservation if stage != "C6" else None,
                measurement={"context_fits": True, "reserved_total_tokens": sum(charges)})

        async def reserve_packet(packet, schema, *, synthesis):
            body = wire(packet["messages"], schema, synthesis)
            extra = packet["extra_bytes"]
            if not check_wire(body, stage, extra=extra):
                return None
            measured = await measure(body)
            total = measured["reserved_total_tokens"] + extra
            return {"measurement": measured, "extra_bytes": extra, "reserved_tokens": total,
                    "source_reservation": "passage_union_v1", "source_ids": list(packet["source_map"])}

        def fits(item):
            if not item:
                return False
            m = item["measurement"]
            return (m["context_fits"] and m.get("context_required_tokens", m["reserved_total_tokens"])
                    + item["extra_bytes"] <= policy.context_for(stage))

        async def finish(option, segments=()):
            summary, parts = option["receipt"], option["parts"]
            charges = [p["measurement"]["reserved_total_tokens"] for p in summary["parts"]]
            if segments:
                summary.update(relation_protocol=relation_version, relation_packets=[])
                if len(parts) + len(segments) + 1 > calls:
                    summary["reason"] = "case_group_calls_insufficient"
                    return
                for ids in segments:
                    packet = relation_input(context, parts, ids)
                    if packet["structure_bytes"] > policy.output_tokens[stage]:
                        summary["reason"] = "case_group_relation_output_too_large"
                        return
                    item = await reserve_packet(packet, packet["output_format"], synthesis=False)
                    if item:
                        summary["relation_packets"].append({
                            **item, "ids": ids, "source_binding": binding(context, packet),
                            "source_envelope": packet["source_envelope"], "structure_bytes": packet["structure_bytes"]})
                    if not fits(item):
                        summary["reason"] = "case_group_relation_too_large"
                        return
                    charges.append(item["reserved_tokens"])
            packet = contract.synthesis_input(context, parts, segmented=bool(segments))
            summary["relations"] = packet["relations"]
            schema = contract.synthesis_format(output(packet["source_map"]), context, parts,
                                               segmented=bool(segments))
            final = await reserve_packet(packet, schema, synthesis=True)
            if final:
                summary["synthesis"] = final
            if not fits(final):
                summary["reason"] = "case_group_synthesis_too_large"
                return
            charges.append(final["reserved_tokens"])
            summary["reserve"] = {"calls": len(charges), "tokens": sum(charges), "charges": charges,
                                  "seconds_per_step": call_seconds(remaining(), len(charges))}
            if reason := charge_reason(charges):
                summary["reason"] = reason
            else:
                summary["state"] = "measured"

        async def capacity_parts():
            rest = pending
            chosen_parts = []
            while rest:
                number = len(chosen_parts) + 1
                if number >= calls:
                    raise StoreError("case_group_calls_insufficient", 422)
                # Original maximum-prefix search. Never split an identity if
                # a complete component boundary fits the same request.
                low, high = 1, len(rest) - int(number == 1)
                width, chosen = 0, None
                while low <= high:
                    mid = (low + high) // 2
                    item = candidate(number, rest[:mid])
                    if item:
                        width, chosen, low = mid, item, mid + 1
                    else:
                        high = mid - 1
                if width < len(rest) and rest[width] not in starts:
                    boundary = max((i for i, a in enumerate(rest[:width]) if a in starts), default=0)
                    if boundary:
                        width, chosen = boundary, candidate(number, rest[:boundary])
                while chosen:
                    packet, body = chosen
                    measured = await measure(body)
                    if measured["context_fits"]:
                        break
                    width //= 2
                    if width and rest[width] not in starts:
                        width = max((i for i, a in enumerate(rest[:width]) if a in starts), default=0) or width
                    chosen = candidate(number, rest[:width]) if width else None
                if not chosen:
                    raise StoreError("case_group_member_too_large", 422)
                aliases, rest = rest[:width], rest[width:]
                chosen_parts.append((aliases, packet, body, measured))
            return chosen_parts

        # Only a complete, fitting pair supersedes the old capacity path.
        # No dispatch or model step exists during either candidate measurement.
        pair, attempts = [], []
        for number, aliases in enumerate(_balanced_pair(pending, starts), 1):
            item = candidate(number, aliases)
            if not item:
                break
            packet, body = item
            measured = await measure(body)
            if not measured["context_fits"]:
                break
            pair.append((aliases, packet, body, measured))
        if len(pair) == 2:
            balanced = local_plan(pair, "balanced")
            await finish(balanced)
            if not balanced["receipt"].get("reason"):
                return balanced
            attempts.append(balanced)

        # A different complete prefix can avoid a dense cross-group boundary.
        # If there are exactly two components and each fits, the cut is identical.
        if not attempts or len(starts) != 2:
            try:
                original = local_plan(await capacity_parts(), "capacity")
            except StoreError as exc:
                if not attempts or exc.code not in {"case_group_calls_insufficient", "case_group_member_too_large"}:
                    raise
            else:
                if not attempts or original["parts"] != attempts[0]["parts"]:
                    await finish(original)
                    if not original["receipt"].get("reason"):
                        return original
                    attempts.append(original)

        # Split only a genuinely oversized synthesis. An aggregate budget
        # failure alone never licenses two extra calls.
        for option in attempts:
            failed = option["receipt"]
            if failed["reason"] != "case_group_synthesis_too_large":
                continue
            segments = partition(failed["relations"])
            if not segments:
                continue
            observed = {k: v for k, v in failed.items() if k not in {"reason", "synthesis"}}
            observed["single_stop"] = failed["reason"]
            split = {**option, "receipt": observed}
            await finish(split, segments)
            if not observed.get("reason"):
                return split
            if "relation_protocol" not in receipt:
                plan = split
                receipt = observed
        if "relation_protocol" not in receipt:
            return attempts[0]
    except StoreError as exc:
        receipt["reason"] = exc.code
    return plan
