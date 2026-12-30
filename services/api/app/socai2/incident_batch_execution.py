"""Run a preflighted incident plan. Only the synthesis owns the diagnosis."""
import asyncio
from uuid import UUID, uuid5

from sqlalchemy import null, select, update

from .baseline_analysis_model import usage
from .baseline_contracts import Limits
from .baseline_enrichment import S, error
from .baseline_store import StoreError, digest, encoded
from .incident_batch_contract import LocalMember, check_part_wire, part_protocol
from .incident_batch_synthesis import (
    check_synthesis,
    check_synthesis_budget,
    check_synthesis_wire,
    mapped_local_row,
    synthesis_protocol,
)
from .incident_diagnosis_executor import VERSION, save_plan
from .incident_inputs import BATCH_STAGE, PLAN_SCHEMA
from .incident_output_adapter import decode
from .incident_synthesis_v5 import PROMPT_VERSION
from .model_protocol import response_choices
from .runtime_policy import DIRECT_SYNTHESIS
from .stage_results import F, R


async def _budget(executor, tenant, rid):
    async with executor.service.transaction(tenant) as store:
        run, _ = await executor.locked(store, rid)
        steps = (await store.db.execute(select(S).where(*store.where(S, S.c.run_id == rid)))).mappings().all()
        return {"gateway": executor.gateway, "limits": Limits.model_validate(run["limits"]),
                "steps": steps, "now": await store.now()}


def _request(gateway, body, prepared, measurement, plan_id, index, synthesis):
    request = {
        "schema_version": VERSION, "provider": gateway.provider, "model": gateway.model,
        "schema_profile": getattr(gateway, "schema_profile", "standard"),
        "body": body, "source_map": prepared["source_map"],
        "reserved_token_upper_bound": measurement["reserved_total_tokens"],
        "token_measurement": measurement, "correction": None,
        "preflight_error": None, "preflight_passed": True,
        "batch": {"plan_id": str(plan_id), "index": index,
                  "phase": "synthesis" if synthesis else "part",
                  "purpose": prepared["purpose"], "member_aliases": prepared["member_aliases"]},
    }
    if synthesis:
        request["batch"]["review"] = prepared["batch_review"]
        if prepared.get("knowledge_map"):
            request["knowledge_map"] = prepared["knowledge_map"]
        data = prepared["data"]
        request.update(incident_boundary=prepared["boundary"],
            business_verdict_version=prepared["business_verdict_version"],
            severity_opinion_version=prepared["severity_opinion_version"],
            member_coverage=data["members"], input_omissions=data["omissions"],
            input_omission_details=data["omission_details"],
            input_omission_detail_count=data["omission_detail_count"],
            input_omission_details_truncated=data["omission_details_truncated"],
            view_limitations=data["view_limitations"])
    else:
        request["batch"]["part_protocol"] = prepared["part_protocol"]
    return request


async def _finish_part(executor, tenant, rid, step, reply, request, prepared, context):
    """Persist validation even on rejection. A part has no stage delivery or risk candidate."""
    from .incident_batch_contract import check_part

    payload, recorded, original_id = reply
    reason, checked = None, None
    if recorded["usage_state"] != "reported":
        reason = "model_usage_unknown_or_inconsistent"
    elif recorded["total_tokens"] > request["reserved_token_upper_bound"]:
        reason = "provider_usage_exceeds_reservation"
    else:
        try:
            check_part_wire(request["body"], request["batch"], prepared, context)
            checked = check_part(payload, prepared, request["batch"]["index"], context)
        except StoreError as exc:
            reason = exc.code
    async with executor.service.transaction(tenant) as store:
        run, _ = await executor.locked(store, rid)
        response = await executor.save(store, run, step, "model_response", {
            "schema_version": VERSION, "original_response_artifact_id": str(original_id),
            "raw": payload, "usage": recorded, "validation_error": reason, "checked_part": checked})
        now = await store.now()
        await store.db.execute(update(S).where(*store.where(S, S.c.id == step, S.c.run_id == rid)).values(
            state="failed" if reason else "completed", ended_at=now, output_artifact_id=response,
            usage=recorded, error=error(reason, now) if reason else null()))
    if reason:
        raise StoreError(reason, 422)
    return checked


async def _execute(executor, tenant, rid, stage, prepared, plan, plan_id):
    from .incident_batch_contract import check_synthesis, prepare_synthesis
    from .incident_batch_plan import recheck_step, request_body, step_seconds

    parts, checked = plan["parts"], []
    for index in range(1, len(parts) + 2):
        synthesis = index > len(parts)
        if synthesis:
            plans = prepared.get("knowledge_plans", ())
            if prepared.get("knowledge_map"):
                from . import incident_model_boundary, knowledge_context

                async with executor.service.transaction(tenant) as store:
                    run, _ = await executor.locked(store, rid)
                    if await executor.refresh_knowledge(store, run, stage, plans):
                        incident_model_boundary.bind_knowledge(prepared, [
                            item for entry in plans for item in knowledge_context.selected(entry)])
            item = prepare_synthesis(prepared, plan["context"], checked)
            body = request_body(executor.gateway, item, synthesis=True)
            review = item["prepared"]["batch_review"]
            check_synthesis_budget(plan["receipt"], review)
            check_synthesis_wire(body, plan["receipt"], plan["context"], review)
        else:
            item = parts[index - 1]
            if item["part_no"] != index:
                raise StoreError("incident_batch_order_invalid", 422)
            body = item["body"]
            check_part_wire(body, plan["receipt"], plan["context"], item["prepared"])
        budget = await _budget(executor, tenant, rid)
        measurement, reason = await recheck_step(plan, index, body, **budget)
        if reason:
            async with executor.service.transaction(tenant) as store:
                run, _ = await executor.locked(store, rid)
                await executor.save(store, run, stage, "source_snapshot", {
                    "schema_version": VERSION, "artifact_role": "incident_batch_step_rejected",
                    "plan_id": str(plan_id), "index": index, "measurement": measurement,
                    "reason": reason, "request_dispatched": False})
            raise StoreError(reason, 422)
        request = _request(executor.gateway, body, item["prepared"], measurement, plan_id, index, synthesis)
        async with executor.service.transaction(tenant) as store:
            run, _ = await executor.locked(store, rid)
            remaining = (budget["limits"].deadline_at - await store.now()).total_seconds()
            if remaining <= 0 or (seconds := step_seconds(plan, index, remaining)) <= 0:
                raise StoreError("deadline_reached", 422)
            deadline = asyncio.get_running_loop().time() + seconds
            name = "incident_batch_synthesis" if synthesis else "incident_batch_part"
            step = await executor.step(store, run, "model", stage, name=name)
            request_id = await executor.save(store, run, step, "model_request", request)
            mapping = request.get("knowledge_map", {})
            if mapping:
                from .knowledge_ledger import record_use
                for alias in mapping:
                    await record_use(store, run, stage, request_id, alias, "selected")
            await store.db.execute(update(S).where(*store.where(S, S.c.id == step, S.c.run_id == rid)).values(
                input_artifact_id=request_id, provider=executor.gateway.provider))
        # Commit the original request first. Metering and the gateway never run under a subject lock.
        reply = await executor.call(tenant, rid, stage, step, request_id, body, index, deadline, mapping)
        if reply is None:
            return
        if not synthesis:
            checked.append(await _finish_part(executor, tenant, rid, step, reply, request, item["prepared"], plan["context"]))
            continue
        payload, recorded, original_id = reply
        received = check_synthesis(payload, item["prepared"], original_id, recorded, request)
        if received["result"] and synthesis_protocol(review) != DIRECT_SYNTHESIS:
            # The common validator temporarily joins supporting and opposing
            # IDs. The signed index must reflect the original split exactly,
            # apart from the already verified member alias substitution.
            findings = (u["value"] for u in received["retained_units"] if u["kind"] == "findings")
            for saved, raw in zip(received["analysis"]["findings"], findings, strict=True):
                for key in ("source_ids", "counterevidence_ids", "check_ids", "determination"):
                    saved[key] = raw[key]
        await executor.publish(tenant, rid, stage, step, request_id, item["prepared"], index, reply, received, batch=True)


async def execute_batch(executor, tenant, claim, stage, prepared, capacity, measurement):
    """A refused plan has no model steps. An interrupted plan retains all completed steps."""
    from .incident_batch_plan import plan_incident

    rid = claim["run_id"]
    plan = None
    try:
        plan = await plan_incident(prepared, reason=capacity, **await _budget(executor, tenant, rid))
        reason = plan["reason"]
        if not reason and len(plan["parts"]) < 2:
            reason = "incident_batch_partition_invalid"
    except StoreError as exc:
        reason = exc.code
    async with executor.service.transaction(tenant) as store:
        run, _ = await executor.locked(store, rid)
        plan_id = await save_plan(store, run, stage, capacity, measurement, reason, plan)
    if not reason:
        try:
            await _execute(executor, tenant, rid, stage, prepared, plan, plan_id)
        except StoreError as exc:
            reason = exc.code
    if reason:
        await executor.stop(tenant, rid, "failed", reason)
    return await executor.outcome(tenant, claim)


def _verify_member_review(plan, parts, request, response, original_id):
    """Recheck the exact rejected answer and the local judgments it refers to, without dispatch."""
    review = request["batch"]["review"]
    invalid = StoreError("incident_member_review_invalid", 422)
    if (not original_id or plan.get("synthesis_prompt_version") != PROMPT_VERSION
            or response["validation_error"] != "incident_batch_unresolved_gap_missing"
            or response["validated_members"] or response["received_analysis"]
            or response["usage"] != usage(response["raw"])
            or request["incident_boundary"]["member_aliases"] != review["member_aliases"]
            or review["original_source_binding"] != plan["source_binding"]):
        raise invalid
    checked, sources, rows = [], {}, {}
    mapping = review["source_mapping"]
    for index, part in enumerate(parts, 1):
        saved = part["response"]
        if (part["state"] != "completed" or not part["original_response_artifact_id"]
                or saved["validation_error"] or saved["usage"] != usage(saved["raw"])):
            raise invalid
        choices = response_choices(saved["raw"])
        local = saved["checked_part"]
        if (local["part_no"] != index or local["source_binding"] != plan["source_binding"]
                or len(choices) != 1 or choices[0]["finish_reason"] != "stop"
                or decode(choices[0]["message"]["content"]) != {"members": local["members"]}):
            raise invalid
        owners = part["request"]["batch"]["member_aliases"]
        if {m["alert_ref"] for m in local["members"]} != set(owners.values()):
            raise invalid
        for item in local["members"]:
            member = LocalMember.model_validate(item, strict=True)
            if member.alert_ref in rows:
                raise invalid
            rows[member.alert_ref] = mapped_local_row(member, mapping).model_dump(mode="json")
        checked.append(digest(local))
        sources.update(part["request"]["source_map"])
    if (review["part_digests"] != checked or rows != review["rows"]
            or any(sources[old] != request["source_map"][new] for old, new in mapping.items())):
        raise invalid
    prepared = {"knowledge_map": request.get("knowledge_map"), "batch_review": review, "member_aliases": request["batch"]["member_aliases"],
        "source_map": request["source_map"], "business_verdict_version": request["business_verdict_version"],
        "severity_opinion_version": request["severity_opinion_version"],
        "data": {"members": request["member_coverage"], "omissions": request["input_omissions"]}}
    replay = check_synthesis(response["raw"], prepared, original_id, response["usage"], request)
    if (replay["rejection"] != response["validation_error"] or replay["result"] is not None
            or replay["invalid_units"] != response["validation_diagnostics"]
            or not replay.get("member_review") or digest(replay["member_review"]) != digest(response["member_review"])):
        raise invalid


async def read_incident_plan(store, incident_id, run_id):
    """Read the actual frozen plan, model attempts and outcome without reconstructing legacy history."""
    run = await store.one(select(R).where(*store.where(R, R.c.id == run_id,
        R.c.kind == "incident_diagnosis", R.c.incident_id == incident_id)))
    if not run:
        raise StoreError("stage_run_not_found", 404)
    records = (await store.db.execute(select(F).where(*store.where(F, F.c.run_id == run_id,
        F.c.incident_id == incident_id, F.c.kind.in_(("source_snapshot", "model_request", "model_response")))))).mappings()
    by_id = {row["id"]: row for row in records}

    def verified(identity, *, step=None):
        row = by_id.get(identity)
        if (not row or row["material_state"] != "complete" or (step and row["step_id"] != step)
                or digest(row["content_json"]) != row["sha256"]
                or len(encoded(row["content_json"])) != row["size_bytes"]):
            raise StoreError("incident_plan_artifact_invalid", 422)
        return row["content_json"]

    plan_id = uuid5(run_id, PLAN_SCHEMA)
    if plan_id not in by_id:
        return None
    steps = (await store.db.execute(select(S).where(*store.where(S, S.c.run_id == run_id,
        S.c.stage_code == "I")).order_by(S.c.seq))).mappings().all()
    if not steps or steps[0]["name"] != BATCH_STAGE or steps[0]["input_artifact_id"] != plan_id:
        raise StoreError("incident_plan_binding_invalid", 422)
    stage = steps[0]["id"]
    frozen = verified(plan_id, step=stage)
    if (frozen["schema_version"] != PLAN_SCHEMA or UUID(frozen["run_id"]) != run_id
            or UUID(frozen["input_artifact_id"]) != run["input_artifact_id"]):
        raise StoreError("incident_plan_binding_invalid", 422)
    if frozen.get("plan") is not None:
        part_protocol(frozen["plan"])
        synthesis_protocol(frozen["plan"])
    attempts = []
    for step in steps[1:]:
        request = verified(step["input_artifact_id"], step=step["id"])
        if (step["parent_step_id"] != stage or step["kind"] != "model"
                or request["batch"]["plan_id"] != str(plan_id) or request["batch"]["index"] != len(attempts) + 1):
            raise StoreError("incident_plan_step_invalid", 422)
        response = verified(step["output_artifact_id"], step=step["id"]) if step["output_artifact_id"] else None
        original_id = None
        if response:
            original_id = (response.get("original_response_artifact_id") or
                           response.get("citation_review", {}).get("original_response_artifact_id"))
            if original_id:
                original = verified(UUID(original_id), step=step["id"])
                if (original["request_artifact_id"] != str(step["input_artifact_id"])
                        or original["raw"] != response["raw"] or original["usage"] != response["usage"]):
                    raise StoreError("incident_plan_original_invalid", 422)
        if request["batch"]["phase"] == "part":
            # The layout lives once on the immutable plan. Its source IDs are
            # resolved against the original request, never today's material.
            checked = response.get("checked_part") if response else None
            if step["state"] == "completed" and not isinstance(checked, dict):
                raise StoreError("incident_plan_step_invalid", 422)
            records = [frozen["plan"], request["batch"]]
            if checked is not None:
                records.append(checked)
            check_part_wire(request["body"], *records)
            part = frozen["plan"]["parts"][len(attempts)]
            positions = [i for row in part["record_layout"] for i in row]
            if (part["member_aliases"] != request["batch"]["member_aliases"]
                    or len(part["record_indices"]) != len(part["record_sources"])
                    or sorted(positions) != list(range(len(part["record_indices"])))
                    or {s for row in part["record_sources"] for s in row} != set(request["source_map"])):
                raise StoreError("incident_plan_layout_invalid", 422)
        elif request["batch"]["phase"] != "synthesis" or len(attempts) != len(frozen["plan"]["parts"]):
            raise StoreError("incident_plan_step_invalid", 422)
        else:
            review = request["batch"].get("review", {})
            check_synthesis_budget(frozen["plan"], review)
            records = [frozen["plan"], review]
            if response and (step["state"] == "completed" or "synthesis_protocol" in response):
                records.append(response)
            check_synthesis_wire(request["body"], *records)
            if response and "member_review" in response:
                if (not original_id or original.get("artifact_role") != "model_original_response"
                        or response.get("citation_review", {}).get("request_artifact_id") != str(step["input_artifact_id"])
                        or step["state"] != "failed" or run["state"] != "failed" or run["delivery_state"] != "none"
                        or run["stop_reason"] != response["validation_error"] or uuid5(run_id, "publication") in by_id):
                    raise StoreError("incident_member_review_invalid", 422)
                try:
                    _verify_member_review(frozen["plan"], attempts, request, response, original_id)
                except (LookupError, ValueError, TypeError, AttributeError, StoreError) as exc:
                    raise StoreError("incident_member_review_invalid", 422) from exc
        attempts.append({"step_id": str(step["id"]), "state": step["state"], "request": request,
                         "original_response_artifact_id": original_id, "response": response,
                         "usage": step["usage"], "error": step["error"]})
    publication = uuid5(run_id, "publication")
    return {"plan": frozen, "attempts": attempts, "state": run["state"],
            "stop_reason": run["stop_reason"], "delivery": run["delivery_state"],
            "publication": verified(publication) if publication in by_id else None}
