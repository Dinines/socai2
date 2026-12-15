"""Run a Case stage once, or dispatch complete groups after an unsent capacity stop."""
from copy import deepcopy
from uuid import UUID

from sqlalchemy import select

from .baseline_analysis import budget_reason, reserved_calls
from .baseline_analysis_contract import AnalysisRejected
from .baseline_context import reference
from .baseline_enrichment import S
from .baseline_failure import locally_ended
from .baseline_reasoning import reasoning_body
from .baseline_store import F, StoreError, digest
from .case_group_plan import (
    CONTEXT_STOPS,
    VERSION,
    check_wire,
    plan_stage,
    valid_measurement,
)


async def _closed_timeout(owner, tenant, run_id, stage_id, stage, model_id, response, group):
    """Permit only a different packet after a verifiable, fully charged local end."""
    if not model_id or not response:
        return False
    async with owner.service.transaction(tenant, readonly=True) as store:
        step = await store.one(select(S).where(*store.where(S, S.c.run_id == run_id,
            S.c.parent_step_id == stage_id, S.c.stage_code == stage, S.c.id == model_id,
            S.c.kind == "model", S.c.state == "unknown", S.c.output_artifact_id == response)))
        if (not step or (step["error"] or {}).get("code") != "call_timeout"
                or not await locally_ended(store, run_id, step)):
            return False
        request = await store.one(select(F).where(*store.where(F, F.c.run_id == run_id,
            F.c.step_id == model_id, F.c.id == step["input_artifact_id"], F.c.kind == "model_request")))
        if not request or digest(request["content_json"]) != request["sha256"]:
            return False
        payload = request["content_json"]["payload"]
        meter = payload.get("token_measurement") or {}
        bound = payload.get("reserved_token_upper_bound")
        return (payload.get("case_group") == group and type(bound) is int
                and valid_measurement(meter, payload.get("body")) and meter["context_fits"]
                and meter["body_sha256"] == group["body_sha256"]
                and meter["reserved_total_tokens"] == bound <= group["reserved_tokens"])


def _local_parser(part, context, receipt, plan_id, body):
    from .case_group_synthesis import check_part

    def parse(content):
        if part["received_finish_reason"] != "stop":
            raise AnalysisRejected("case_group_part_incomplete")
        try:
            return check_part(content, context, plan=receipt, plan_id=plan_id, request={**part, "body": body})
        except StoreError as exc:
            raise AnalysisRejected(exc.code) from None
    return parse


def _relation_parser(prepared, edges):
    from .case_group_relations import check_packet

    def parse(content):
        if prepared.get("received_finish_reason") != "stop":
            raise AnalysisRejected("case_group_relation_incomplete")
        try:
            return check_packet(content, edges)
        except StoreError as exc:
            raise AnalysisRejected(exc.code) from None
    return parse


def _synthesis_parser(prepared, stage, parser, context, checked, *, relation_checks=None):
    from .case_group_synthesis import check_synthesis

    def parse(content):
        if prepared["received_finish_reason"] != "stop":
            raise AnalysisRejected("case_group_synthesis_incomplete")
        try:
            visible = check_synthesis(content, context, checked, relation_checks=relation_checks)
        except StoreError as exc:
            raise AnalysisRejected(exc.code) from None
        review = prepared["citation_review"]
        original = deepcopy(review)
        try:
            result = parser(visible)
            complete = (prepared["unit_delivery"]["delivery"]["state"] == "complete"
                        if stage == "C3" else prepared["c6_delivery"]["full_delivery"] is not None)
            if not complete:
                raise AnalysisRejected("case_group_synthesis_incomplete")
            return result
        except AnalysisRejected:
            # A retained section is not an admitted answer to this whole Case.
            # Keep the provider original and diagnostics without publishing it.
            delivery = prepared.pop("unit_delivery" if stage == "C3" else "c6_delivery", {})
            prepared["case_group_invalid"] = {key: delivery.get(key)
                for key in ("delivery", "missing_units", "invalid_units")}
            prepared.pop("validation_review", None)
            prepared.pop("output_adapter", None)
            review.clear()
            review.update(original)
            raise
    return parse


def align_passages(stage, data, prepared):
    if stage == "C6" and data["messages"][1]["content"] != prepared["messages"][1]["content"]:
        # Ordinary admission removed the optional predecessor section.
        prefix = "\n".join(text for part, text in data["passages"][:-1] if text or part["kind"] != "common")
        footer = prepared["messages"][1]["content"][len(prefix):].removeprefix("\n")
        data["passages"][-1] = ({"kind": "common"}, footer)
    data["messages"] = prepared["messages"]


async def run_stage(owner, tenant, case_id, run_id, stage_id, stage, prepared, gateway, parser, *,
                    output_format, output_for, wire_transform=None, receive_prefix=None):
    """Only an unsent, capacity-only stop on an activity-enabled view may branch."""
    args = (tenant, case_id, run_id, stage_id, stage)
    data = prepared.pop("case_group_data", None)
    trigger = prepared.pop("case_group_trigger", None)
    if not trigger:
        original = await owner.call(*args, prepared, gateway, parser, output_format=output_format,
            wire_transform=wire_transform, allow_correction=False, receive_prefix=receive_prefix)
        if not data or original[2] is not None or original[1] not in CONTEXT_STOPS:
            return original
        trigger = original[1]
        align_passages(stage, data, prepared)
    elif not data or not await gateway.configure(owner.service, tenant):
        return None, "model_not_configured" if data else "case_group_source_invalid", None, None

    from . import case_group_synthesis as contract

    def wire(messages, schema, synthesis):
        return reasoning_body(gateway, stage, messages, schema,
                              wire_transform=wire_transform if synthesis else None)

    async def save(payload, inputs):
        async with owner.service.transaction(tenant) as store:
            run = await owner.locked(store, case_id, run_id)
            if run["state"] != "running":
                raise StoreError("baseline_not_running")
            refs = [reference("artifact", UUID(i), "execution_receipt") for i in inputs]
            return str(await owner.save(store, run, stage_id, {"schema_version": owner.schema, **payload},
                                        "source_snapshot", refs))

    from .case_group_results import frozen_results

    async with owner.service.transaction(tenant) as store:
        run = await owner.locked(store, case_id, run_id)
        data["frozen_results"] = await frozen_results(store, case_id, run_id, data["activity"])
        steps, reserve, limits, now, unknown = await owner.budget_state(store, run, stage)
    protected = reserved_calls(run, stage)
    prior = sum(s["kind"] == "model" and s["state"] not in {"planned", "skipped"} for s in steps)
    calls = (limits.max_model_calls or 0) - protected - prior
    plan = await plan_stage({**prepared, "case_group_data": data}, stage, trigger, gateway,
        wire=wire, output=output_for, calls=calls, limits=limits, now=now, reservation=reserve, prior=steps)
    receipt = plan["receipt"]
    if not receipt.get("reason"):
        charges = receipt["reserve"]["charges"]
        reason = "prior_model_execution_unknown" if unknown else budget_reason(
            steps, limits, 0, now, reserve_calls=protected + len(charges) - 1,
            reservation=reserve if stage != "C6" else None,
            measurement={"context_fits": True, "reserved_total_tokens": sum(charges)})
        receipt.update(reason=reason, state="not_sent" if reason else "ready")
    plan_id = await save(receipt, prepared["input_artifact_ids"])
    group_result = prepared["case_group_result"] = {"version": VERSION, "stage": stage,
        "plan_artifact_id": plan_id, "part_response_ids": [], "checked_parts": 0,
        "state": "not_sent", "reason": receipt.get("reason"),
        "unreviewed_members": list(receipt["members"].values())}
    if receipt.get("relation_protocol"):
        group_result.update(relation_protocol=receipt["relation_protocol"], relation_response_ids=[],
                            checked_relation_ids=[], unreviewed_relations=[e["id"] for e in receipt["relations"]])
    if receipt.get("reason"):
        return None, receipt["reason"], None, None

    context, parts, checked = plan["context"], plan["parts"], []

    def step_meta(index, purpose, body_sha):
        return {"version": receipt["version"], "stage": stage, "plan_artifact_id": plan_id, "purpose": purpose,
                "source_binding": context["source_binding"], "index": index + 1,
                "reserved_tokens": charges[index], "remaining_charges": charges[index + 1:],
                "body_sha256": body_sha}

    checked_indices, timed_out_indices = [], []
    for i, (aliases, packet) in enumerate(zip(parts, plan["requests"], strict=True)):
        sha = receipt["parts"][i]["measurement"]["body_sha256"]
        local = {"ready": True, "messages": packet["messages"], "source_map": packet["source_map"],
                 "omissions": prepared["omissions"], "input_artifact_ids": [*prepared["input_artifact_ids"], plan_id],
                 "case_group": {**step_meta(i, "local_analysis", sha), "aliases": aliases}}
        parsed, reason, model_id, response = await owner.call(*args, local, gateway,
            _local_parser(local, context, receipt, plan_id, packet["body"]), output_format=packet["output_format"],
            allow_correction=False)
        if response:
            group_result["part_response_ids"].append(str(response))
        if reason or not parsed:
            group_result.update(state="local_incomplete",
                reason=group_result["reason"] or reason or "case_group_part_incomplete",
                checked_part_indices=checked_indices, timed_out_part_indices=timed_out_indices)
            if reason == "call_timeout" and await _closed_timeout(
                    owner, tenant, run_id, stage_id, stage, model_id, response, local["case_group"]):
                timed_out_indices.append(i + 1)
                continue
            group_result.update(stopped_part_index=i + 1, stop_reason=reason or "case_group_part_incomplete")
            return None, group_result["reason"], None, None
        checked.append(parsed)
        checked_indices.append(i + 1)
        pending = group_result["unreviewed_members"]
        group_result.update(checked_parts=len(checked), unreviewed_members=[a for a in pending if a not in aliases])

    # No relation review, synthesis, or publication may depend on incomplete coverage.
    if len(checked) != len(parts):
        return None, group_result["reason"], None, None

    from . import case_group_relations as relations

    inputs = prepared["input_artifact_ids"]
    grouped_inputs = [*inputs, plan_id, *group_result["part_response_ids"]]
    reviews = receipt.get("relation_packets", [])
    checks = [] if reviews else None
    if reviews and (receipt.get("relation_protocol") != relations.VERSION
                    or [r["ids"] for r in reviews] != relations.partition(receipt["relations"])):
        group_result.update(state="relation_incomplete", reason="case_group_relation_binding_invalid")
        return None, group_result["reason"], None, None
    for index, section in enumerate(reviews, len(parts)):
        try:
            packet = relations.relation_input(context, parts, section["ids"], checked)
            body = wire(packet["messages"], packet["output_format"], False)
            if (relations.binding(context, packet) != section["source_binding"]
                    or not packet["source_map"].keys() <= set(section["source_envelope"])):
                raise StoreError("case_group_relation_binding_invalid", 422)
            if not check_wire(body, stage):
                raise StoreError("case_group_relation_too_large", 422)
        except StoreError as exc:
            group_result.update(state="relation_incomplete", reason=exc.code)
            return None, exc.code, None, None
        review = {"ready": True, "messages": packet["messages"], "source_map": packet["source_map"],
                  "omissions": prepared["omissions"], "input_artifact_ids": grouped_inputs,
                  "case_group": {**step_meta(index, "relation_review", digest(body)),
                      "relation_protocol": relations.VERSION, "relation_binding": section["source_binding"],
                      "part_response_ids": group_result["part_response_ids"], "relations": packet["relations"]}}
        parsed, reason, _, response = await owner.call(*args, review, gateway,
            _relation_parser(review, packet["relations"]), output_format=packet["output_format"],
            allow_correction=False)
        if response:
            group_result["relation_response_ids"].append(str(response))
        if reason or not parsed or not response:
            group_result.update(state="relation_incomplete", reason=reason or "case_group_relation_incomplete")
            return None, group_result["reason"], None, None
        checks.extend(parsed)
        group_result["checked_relation_ids"].extend(section["ids"])
        group_result["unreviewed_relations"] = [i for i in group_result["unreviewed_relations"]
                                               if i not in section["ids"]]

    try:
        packet = contract.synthesis_input(context, parts, checked, segmented=bool(reviews), relation_checks=checks)
        schema = contract.synthesis_format(output_for(packet["source_map"]), context, parts, segmented=bool(reviews))
        body = wire(packet["messages"], schema, True)
        if not check_wire(body, stage):
            raise StoreError("case_group_synthesis_too_large", 422)
    except StoreError as exc:
        group_result.update(state="synthesis_not_sent", reason=exc.code)
        return None, exc.code, None, None
    prepared.update(ready=True, reason=None, messages=packet["messages"], source_map=packet["source_map"],
        case_group={**step_meta(len(parts) + len(reviews), "cross_group_synthesis", digest(body)),
                    "relations": packet["relations"],
                    "part_response_ids": group_result["part_response_ids"]})
    if reviews:
        prepared["case_group"].update(relation_protocol=relations.VERSION,
                                       relation_response_ids=group_result["relation_response_ids"])
    prepared["input_artifact_ids"] = [*grouped_inputs, *group_result.get("relation_response_ids", ())]
    outcome = await owner.call(*args, prepared, gateway,
        _synthesis_parser(prepared, stage, parser, context, checked, relation_checks=checks), output_format=schema,
        wire_transform=wire_transform, allow_correction=False)
    prepared["input_artifact_ids"] = inputs
    group_result.update(state="accepted" if outcome[0] is not None else "synthesis_incomplete",
                        reason=outcome[1], response_id=str(outcome[3]) if outcome[3] else None)
    return outcome
