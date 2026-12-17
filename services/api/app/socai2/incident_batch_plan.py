"""Admit one frozen incident as whole-member parts and one synthesis.

This module prepares and measures requests. It never calls a completion endpoint
or advances a Run. The executor owns the transaction and the actual call ledger.
"""

import asyncio
from collections import defaultdict
from datetime import timedelta

from . import incident_batch_contract as contract
from . import incident_synthesis_v5
from .baseline_analysis import budget_reason
from .baseline_store import StoreError, digest, encoded
from .incident_batch_synthesis import (
    COMPACT_SYNTHESIS,
    KEY_SAVINGS,
    LEGACY_SYNTHESIS,
    PROTOCOL_ERROR,
    SCOPED_SYNTHESIS,
    TEMPLATE_SYNTHESIS,
    check_synthesis_wire,
    synthesis_protocol,
    template_overhead,
)
from .incident_input_text import render
from .incident_model_boundary import message_capacity
from .model_protocol import prepare_request
from .runtime_policy import DIRECT_SYNTHESIS, active_policy, draft_limit
from .token_budget import measure_with_deadline

VERSION = "socai2.incident-batch-plan.v1"
CAPACITY_REASONS = frozenset({
    "incident_message_too_large", "incident_required_input_view_size", "model_context_capacity_exceeded",
})


def _compact(task, roles, aliases, notices, records, visible, context, citable):
    """Coalesce identical typed cells, keeping owner order and every original citation.

    The stored layout maps each displayed row back to the original record ordinals.
    It is a display transform only. Multiple positions never count as validation.
    """
    names = tuple(aliases.values())
    cells, occurrence = {}, defaultdict(int)
    for i, record in enumerate(records):
        scope, role = record["header"]
        # Same display label alone isn't sufficient. Do not conflate roles, typed
        # values or historical rows, or collapse repeated positions per owner.
        key = (record["history"], role, record["field"], encoded(record["value"]), record["rendered_text"])
        occurrence[key, scope] += 1
        bucket = cells.setdefault((key, occurrence[key, scope]), [])
        bucket.append(i)
    sections = {}
    for ids in cells.values():
        first = records[ids[0]]
        role = first["header"][1]
        members = {owner for i in ids for owner in records[i]["header"][0]}
        owners = tuple(a for a in names if a in members)
        heading = ("全组" if owners == names else "、".join(owners)) if owners else "事件背景"
        if first["history"]:
            heading = first["history"] + " 历史参考，适用于 " + heading
        marks = defaultdict(list)
        for i in ids:
            for sid in records[i]["source_ids"]:
                if sid in citable:
                    for aid in visible[sid]["alert_ids"]:
                        marks[aliases[aid]].append(sid)
        label = ""
        if marks:
            if all(len(marks.get(a, ())) == 1 for a in owners):
                label = "[" + ",".join(marks[a][0] for a in owners) + "] "
            else:
                label = " ".join(a + "[" + ",".join(marks[a]) + "]" for a in owners if a in marks) + " "
        sections.setdefault((heading, role), []).append((ids, label + first["rendered_text"]))
    blocks = [task, "本组成员：" + "、".join(names),
              "全组按上述顺序。共用一行时，各成员的可引用编号在方括号内按标题中的成员顺序依次对应。"]
    if notices:
        blocks.append("材料限制")
        blocks.extend("、".join(owners) + "：" + text for text, owners in notices.items())
    layout = []
    for (heading, role), rows in sections.items():
        blocks.append("【" + heading + "｜" + roles[role] + "】")
        blocks.extend(line for _, line in rows)
        layout.extend(indexes for indexes, _ in rows)
    if context:
        blocks.extend(["补充业务背景", *context])
    return "\n".join(blocks), layout


def project_part(prepared, aliases, *, task, citable=None):
    """Project a subset without rebuilding aliases, re-selecting fields or splitting a quote."""
    selected = set(aliases)
    owners = {k: v for k, v in prepared["member_aliases"].items() if v in selected}
    if not owners or len(owners) != len(aliases):
        raise StoreError("incident_batch_scope_invalid", 422)
    visible = {}
    for sid, source in prepared["source_map"].items():
        scope = set(source["alert_ids"])
        if scope and scope.isdisjoint(owners):
            continue
        if not scope.issubset(owners):
            raise StoreError("incident_batch_joint_source_split", 422)
        visible[sid] = source

    # A shared history row can have multiple citations with different owners.
    # Keep each alias tied to its own receipt. Render the full recorded text
    # if the identical prior analysis was displayed in a different part.
    records, indices = [], []
    for ordinal, record in enumerate(prepared["records"]):
        pairs = [(sid, path) for sid, path in zip(record["source_ids"], record["source_paths"], strict=True)
                 if sid in visible]
        if not pairs:
            continue
        names, role = record["header"]
        local = {**record, "source_ids": [p[0] for p in pairs], "source_paths": [p[1] for p in pairs],
                 "header": (tuple(a for a in names if a in selected), role)}
        if local.get("shared_analysis") and not selected.issuperset(local["shared_analysis"]):
            local["rendered_text"] = local["unshared_text"]
            local["shared_analysis"] = None
        records.append(local)
        indices.append(ordinal)
    if set(visible) != {s for r in records for s in r["source_ids"]}:
        raise StoreError("incident_batch_mapping_invalid", 422)
    notices = {k: [a for a in names if a in selected] for k, names in prepared["material_notices"].items()
               if not selected.isdisjoint(names)}
    lines = [(owner, text) for owner, text in zip(prepared["program_context_owners"],
             prepared["program_context"], strict=True) if owner is None or owner in selected]
    context = [text for _, text in lines]
    data = prepared["data"]
    facts = prepared["program_facts"]
    scoped_facts = {**facts, "members": [f for f in facts.get("members", []) if f["alert"]["id"] in owners]}
    scoped_data = {**data, "members": [r for r in data["members"] if r["alert_id"] in owners],
                   "items": [r for r in data["items"] if r["id"] in visible], "program_facts": scoped_facts,
                   "raw_alert_envelopes": [aid for aid in data["raw_alert_envelopes"] if aid in owners]}
    if citable is None:
        user, layout = render(task, prepared["role_labels"], owners, notices, records, visible, context), []
    else:
        user, layout = _compact(task, prepared["role_labels"], owners, notices, records, visible, context, citable)
    return {
        "user": user, "record_layout": layout, "record_indices": indices,
        "data": scoped_data, "source_map": visible, "member_aliases": owners, "records": records,
        "boundary": {**prepared["boundary"], "member_aliases": owners},
        "material_notices": notices, "program_context": context, "program_facts": scoped_facts,
    }


def request_body(gateway, payload, *, synthesis=False):
    policy = active_policy().model
    name = (synthesis_protocol(payload["prepared"]["batch_review"]) if synthesis
            else contract.part_protocol(payload["prepared"]))
    body = {"model": gateway.model, "messages": payload["messages"], "temperature": 0,
            "max_tokens": policy.output_tokens["I"],
            "response_format": {"type": "json_schema", "json_schema": {
                "name": name, "strict": True, "schema": payload["schema"],
            }}}
    return prepare_request(gateway, body, max_structure_whitespace=policy.incident_max_structure_whitespace)


def _components(aliases, relations):
    """Keep scoped strong identities together when possible. Weak hints never join groups."""
    adjacent = {a: set() for a in aliases}
    for relation in relations:
        if relation["strength"] == "strong":
            a, b = relation["left"], relation["right"]
            adjacent[a].add(b)
            adjacent[b].add(a)
    seen, groups = set(), []
    for alias in aliases:
        if alias in seen:
            continue
        group, pending = set(), [alias]
        while pending:
            a = pending.pop()
            if a not in group:
                group.add(a)
                pending.extend(adjacent[a] - group)
        seen.update(group)
        groups.append([a for a in aliases if a in group])
    return groups


def _admit(payload, body):
    reason = message_capacity(payload["messages"], payload["prepared"]["source_map"])
    if reason:
        return reason
    if len(encoded(body)) + payload.get("variable_bytes", 0) > draft_limit():
        return "incident_required_input_view_size"
    return None


def _part(prepared, aliases, part_no, context, gateway):
    citable = {f["source_id"] for alias in aliases for f in context["fields"][alias]}
    projection = project_part(prepared, aliases, task=contract.PART_TASK, citable=citable)
    payload = contract.prepare_part(projection, part_no, context)
    body = request_body(gateway, payload)
    if _admit(payload, body) or payload["max_output_bytes"] > active_policy().model.output_tokens["I"]:
        return None
    return {"part_no": part_no, "prepared": payload["prepared"], "body": body,
            "max_output_bytes": payload["max_output_bytes"]}


def step_seconds(plan, index, remaining):
    """One deadline. Each unsent call keeps a share, including the synthesis."""
    left = len(plan["parts"]) + 2 - index
    if not 1 <= index or left <= 0 or remaining < left:
        return 0
    return min(active_policy().single_model_timeout_seconds, remaining / left)


def _used_calls(steps):
    return sum(s["kind"] == "model" and s["state"] not in {"planned", "skipped"} for s in steps)


def _check(reason):
    if reason:
        raise StoreError(reason, 422)


def _clock(now):
    loop = asyncio.get_running_loop()
    start = loop.time()
    return lambda: now + timedelta(seconds=loop.time() - start)


async def _measure(gateway, body, limits, current):
    remaining = (limits.deadline_at - current()).total_seconds()
    measurement = await measure_with_deadline(gateway, body, "I", remaining)
    if (measurement.get("body_sha256") != digest(body)
            or type(measurement.get("reserved_total_tokens")) is not int
            or measurement["reserved_total_tokens"] <= 0
            or type(measurement.get("context_fits")) is not bool):
        raise StoreError("incident_batch_meter_invalid", 422)
    return measurement


async def _partition(plan, prepared, gateway, limits, steps, current):
    context, parts = plan["context"], plan["parts"]
    groups = _components(list(prepared["member_aliases"].values()), context["relations"])
    pending = [a for group in groups for a in group]
    starts = {group[0] for group in groups}
    if len(pending) < 2:
        raise StoreError("incident_batch_member_too_large", 422)
    calls = limits.max_model_calls - _used_calls(steps)
    while pending:
        part_no = len(parts) + 1
        if part_no >= calls:
            raise StoreError("incident_batch_call_budget_insufficient", 422)
        # Candidate packets are built from indivisible members. No generation
        # takes place during either the character or the token checks.
        low, high = 1, len(pending) - int(not parts)
        chosen, width = None, 0
        while low <= high:
            mid = (low + high) // 2
            item = _part(prepared, pending[:mid], part_no, context, gateway)
            if not item:
                high = mid - 1
                continue
            chosen, width = item, mid
            low = mid + 1
        if not chosen:
            raise StoreError("incident_batch_member_too_large", 422)
        if width < len(pending) and pending[width] not in starts:
            boundary = max((i for i, alias in enumerate(pending[:width]) if alias in starts), default=0)
            if boundary:
                width = boundary
                chosen = _part(prepared, pending[:width], part_no, context, gateway)
        while chosen:
            measurement = await _measure(gateway, chosen["body"], limits, current)
            if measurement["context_fits"]:
                break
            if width == 1:
                raise StoreError("incident_batch_member_too_large", 422)
            width //= 2
            chosen = _part(prepared, pending[:width], part_no, context, gateway)
        if not chosen:
            raise StoreError("incident_batch_member_too_large", 422)
        chosen["measurement"] = measurement
        parts.append(chosen)
        del pending[:width]
    context["parts"] = [list(p["prepared"]["member_aliases"].values()) for p in parts]
    if len(parts) < 2 or sum(map(len, context["parts"])) != len(prepared["member_aliases"]):
        raise StoreError("incident_batch_partition_invalid", 422)


def _budget(limits, steps, current, charges):
    count = len(charges)
    if limits.max_model_calls - _used_calls(steps) < count:
        return "incident_batch_call_budget_insufficient"
    now = current()
    if (limits.deadline_at - now).total_seconds() < count:
        return "deadline_reached"
    # budget_reason accounts for prior reported usage or outstanding reservations.
    return budget_reason(steps, limits, 0, now, reserve_calls=count - 1, measurement={
        "context_fits": True, "reserved_total_tokens": sum(charges),
    })


def _receipt(plan, prepared, trigger):
    homes = {a: p["part_no"] for p in plan["parts"] for a in p["prepared"]["member_aliases"].values()}
    protocol = synthesis_protocol(plan["context"])
    return {
        "schema_version": VERSION, "part_protocol": contract.PART_PROTOCOL,
        **({"synthesis_protocol": protocol} if protocol != LEGACY_SYNTHESIS else {}),
        **({"synthesis_prompt_version": plan["context"]["synthesis_prompt_version"]}
           if "synthesis_prompt_version" in plan["context"] else {}),
        **({key: plan["context"][key] for key in ("selected_aliases", "unselected_count")}
           if "selected_aliases" in plan["context"] else {}),
        "mode": "not_sent" if plan["reason"] else "batched",
        "trigger": trigger, "reason": plan["reason"], "source_binding": digest(prepared["source_map"]),
        "member_aliases": prepared["member_aliases"],
        "relations": [{**r, "left_part": homes.get(r["left"]), "right_part": homes.get(r["right"])}
                      for r in plan["context"].get("relations", [])],
        "parts": [{"part_no": item["part_no"], "member_aliases": item["prepared"]["member_aliases"],
                   "record_indices": item["prepared"]["record_indices"],
                   "record_sources": [r["source_ids"] for r in item["prepared"]["records"]],
                   "record_layout": item["prepared"]["record_layout"],
                   "max_output_bytes": item["max_output_bytes"],
                   "measurement": item["measurement"], "reserved_total_tokens": item["measurement"]["reserved_total_tokens"]}
                  for item in plan["parts"]],
        "reserve": plan["reserve"],
    }


def _bind_selection(context, prepared):
    """Use only the frozen selection array; neither JSON key order nor batch order is authoritative."""
    selection = prepared.get("input_selection")
    ids = selection.get("selected_alert_ids") if isinstance(selection, dict) else None
    aliases = prepared["member_aliases"]
    if (not isinstance(ids, list) or not all(isinstance(a, str) for a in ids)
            or len(ids) != len(aliases) or set(ids) != aliases.keys()
            or any(not isinstance(a, str) or not a for a in aliases.values())
            or len(set(aliases.values())) != len(ids)):
        raise StoreError("incident_batch_selection_invalid", 422)
    selected = selection.get("selected_count", len(ids))
    omitted, total = selection.get("omitted_count"), selection.get("total_member_count")
    if (type(selected) is not int or selected != len(ids)
            or (omitted is not None and (type(omitted) is not int or omitted < 0))
            or (total is not None and (type(total) is not int or total < selected))
            or (total is not None and omitted is not None and total != selected + omitted)):
        raise StoreError("incident_batch_selection_invalid", 422)
    if total is not None:
        omitted = total - selected
    context.update(selected_aliases=[aliases[aid] for aid in ids], unselected_count=omitted)


def _prepare_final(plan, prepared, policy, replay_protocol, replay_prompt_version):
    context = plan["context"]
    direct = policy.incident_synthesis
    if replay_protocol == DIRECT_SYNTHESIS and direct is None:
        raise StoreError(PROTOCOL_ERROR, 422)
    if direct is not None and replay_protocol in (None, DIRECT_SYNTHESIS):
        context.update(synthesis_protocol=direct.protocol, max_answer_bytes=direct.max_answer_bytes,
                       max_projection_bytes=direct.max_projection_bytes)
        if replay_protocol is None:
            context["synthesis_prompt_version"] = incident_synthesis_v5.PROMPT_VERSION
        elif replay_prompt_version is not None:
            context["synthesis_prompt_version"] = replay_prompt_version
        plan["reserve"].update(max_output_bytes=direct.max_answer_bytes,
                               max_projection_bytes=direct.max_projection_bytes)
        _bind_selection(context, prepared)
    return contract.prepare_synthesis(prepared, context)


async def plan_incident(prepared, *, gateway, limits, steps, now, reason, replay_protocol=None,
                        replay_prompt_version=None):
    """Plan all local calls and prove that one bounded synthesis can still run."""
    current = _clock(now)
    plan = {"reason": None, "parts": [], "context": {}, "reserve": {}}
    try:
        if replay_prompt_version is not None:
            incident_synthesis_v5.check_prompt_version(replay_protocol, replay_prompt_version)
        if reason not in CAPACITY_REASONS:
            raise StoreError("incident_batch_capacity_reason_required", 422)
        if limits.max_model_calls is None or limits.max_tokens is None or limits.deadline_at is None:
            raise StoreError("model_limits_not_defined", 422)
        if limits.max_model_calls - _used_calls(steps) < 3:
            raise StoreError("incident_batch_call_budget_insufficient", 422)
        if limits.deadline_at <= now:
            raise StoreError("deadline_reached", 422)
        plan["context"] = contract.batch_context(prepared)
        await _partition(plan, prepared, gateway, limits, steps, current)
        policy = active_policy()
        synthesis = _prepare_final(plan, prepared, policy, replay_protocol, replay_prompt_version)
        direct = synthesis_protocol(plan["context"]) == DIRECT_SYNTHESIS
        original = synthesis["max_output_bytes"]
        limit = policy.model.output_tokens["I"]
        count = len(prepared["member_aliases"])
        compact = original - KEY_SAVINGS * count
        if direct:
            # These are storage and projection limits, not token reservations.
            if (original != plan["reserve"]["max_output_bytes"]
                    or synthesis["max_projection_bytes"] != plan["reserve"]["max_projection_bytes"]):
                raise StoreError(PROTOCOL_ERROR, 422)
        elif compact <= limit < original:
            # Bind the version before measuring. A frozen replay must never
            # inherit a later schema, even when its output would fit.
            template = compact + template_overhead(count) <= limit and replay_protocol != COMPACT_SYNTHESIS
            version = TEMPLATE_SYNTHESIS if replay_protocol == TEMPLATE_SYNTHESIS else SCOPED_SYNTHESIS
            plan["context"]["synthesis_protocol"] = version if template else COMPACT_SYNTHESIS
            synthesis = contract.prepare_synthesis(prepared, plan["context"])
        if replay_protocol is not None and synthesis_protocol(plan["context"]) != replay_protocol:
            raise StoreError(PROTOCOL_ERROR, 422)
        body = request_body(gateway, synthesis, synthesis=True)
        check_synthesis_wire(body, plan["context"], synthesis["prepared"]["batch_review"])
        _check(_admit(synthesis, body))
        if not direct and synthesis["max_output_bytes"] > limit:
            raise StoreError("incident_batch_synthesis_output_too_large", 422)
        measured = await _measure(gateway, body, limits, current)
        extra = synthesis["reserve_extra_tokens"]
        total = measured["reserved_total_tokens"] + extra
        context = measured.get("context_required_tokens", measured["reserved_total_tokens"])
        charges = [p["measurement"]["reserved_total_tokens"] for p in plan["parts"]] + [total]
        plan["reserve"] = {**plan["reserve"], "model_calls": len(charges), "reserved_tokens": sum(charges),
                           "synthesis_tokens": total, "synthesis_measurement": measured,
                           "synthesis_extra_tokens": extra, "max_output_bytes": synthesis["max_output_bytes"],
                           "deadline_at": limits.deadline_at.isoformat(),
                           "seconds_per_step": step_seconds(plan, 1, (limits.deadline_at - current()).total_seconds())}
        if not direct and original > limit:
            plan["reserve"]["expanded_output_bytes"] = original
        if not measured["context_fits"] or context + extra > policy.model.context_for("I"):
            raise StoreError("incident_batch_synthesis_context_exceeded", 422)
        _check(_budget(limits, steps, current, charges))
    except StoreError as exc:
        plan["reason"] = exc.code
    plan["receipt"] = _receipt(plan, prepared, reason)
    return plan


async def recheck_step(plan, index, body, *, gateway, limits, steps, now):
    """Check the actual wire body and keep every future reservation intact."""
    current, parts = _clock(now), plan["parts"]
    if plan["reason"] or not 1 <= index <= len(parts) + 1:
        return None, plan["reason"] or "incident_batch_step_invalid"
    if index <= len(parts) and digest(body) != parts[index - 1]["measurement"]["body_sha256"]:
        return None, "incident_batch_request_changed"
    messages = body.get("messages", body.get("input"))
    reason = message_capacity(messages, plan["context"]["fields"])
    if reason or len(encoded(body)) > draft_limit():
        return None, reason or "incident_required_input_view_size"
    measured = await _measure(gateway, body, limits, current)
    if not measured["context_fits"]:
        return measured, "model_context_capacity_exceeded"
    amount = measured["reserved_total_tokens"]
    charges = [p["measurement"]["reserved_total_tokens"] for p in parts] + [plan["reserve"]["synthesis_tokens"]]
    if amount > charges[index - 1]:
        return measured, "incident_batch_reservation_exceeded"
    return measured, _budget(limits, steps, current, [amount, *charges[index:]])
