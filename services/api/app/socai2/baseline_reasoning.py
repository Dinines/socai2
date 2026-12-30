"""Shared model-step recording for Deep and post-evidence synthesis only."""
import asyncio
import copy
import json
import logging
from uuid import UUID, uuid4

import httpx
from sqlalchemy import insert, null, select, update

from app.core.operational_logging import log_context, log_exception

from . import baseline_analysis_contract as analysis
from .analysis_dispatch_types import ExecutionFailure
from .baseline_analysis import budget_reason, reserved_calls
from .baseline_analysis_model import usage
from .baseline_capacity import (
    CAPACITY_FAILURES,
    final_wire_reason,
    remaining_seconds,
    reservation_for,
)
from .baseline_context import reference
from .baseline_contracts import Limits
from .baseline_enrichment import S, error
from .baseline_evidence import BaselineEvidence
from .baseline_execution_schema import compact_execution_wire, initial_source_wire
from .baseline_final_evidence import update_query_visibility
from .baseline_model_view import SYSTEM, blocked, draft_limit, field_limit
from .baseline_store import StoreError, digest, encoded
from .model_errors import ModelCallError
from .model_input_view import LIMITATIONS, compact, items, size, source_prefix
from .model_protocol import prepare_request, response_choices


def bounded_input(data, candidates, instruction):
    """Candidates carry the exact value the model will see, not a whole artifact."""
    data = {**data, "items": [], "omission_counts": {}, "view_limitations": LIMITATIONS}
    def messages_for(value):
        return [{"role": "system", "content": SYSTEM + "\n" + instruction},
                {"role": "user", "content": encoded(compact(value)).decode("utf-8")}]
    source_map, omitted = {}, []
    prefix = source_prefix([data, [c["original"] for c in candidates]])
    required_failed = False
    # Preserve each tier's order, but never let optional background crowd out
    # later mandatory feedback, paired judgments or received observations.
    for candidate in sorted(candidates, key=lambda c: not c.get("required", False)):
        why = "source_guard_blocked" if blocked(candidate["original"]) else None
        entry = {**candidate["entry"], "id": prefix + candidate["entry"]["id"]}
        if why is None and len(encoded(entry["value"])) > field_limit():
            why = "whole_field_exceeds_budget"
        if why is None:
            data["items"].append(entry)
            if size(data) > draft_limit() - 256 or len(encoded(messages_for(data))) > draft_limit() - 256:
                data["items"].pop()
                why = "model_view_budget_exhausted"
        if why:
            required_failed = required_failed or candidate.get("required", False)
            omitted.append({"ref": candidate["source"]["ref"], "reason": why})
            data["omission_counts"][why] = data["omission_counts"].get(why, 0) + 1
        else:
            source_map[entry["id"]] = {**candidate["source"], "visible_value_sha256": digest(entry["value"]),
                "required": candidate.get("required", False)}
    if "members" in data:
        for aid, member in data["members"].items():
            member["included"] = sum(aid in s["alert_ids"] for s in source_map.values())
    update_query_visibility(data, source_map)
    messages = messages_for(data)
    reason = "required_model_input_unavailable" if required_failed else "mandatory_scope_exceeds_model_budget" if size(data) > draft_limit() else None
    if reason is None and len(encoded(messages)) > draft_limit():
        reason = "mandatory_message_exceeds_budget"
    if reason is None and any(blocked(m["content"]) for m in messages):
        reason = "projected_message_guard_blocked"
    return {"ready": reason is None, "reason": reason, "messages": messages if reason is None else [],
        "source_map": source_map if reason is None else {}, "omissions": omitted,
        "coverage": data.get("members", {}), "bytes": size(data)}


def evidence_candidates(view, *, prefix="E"):
    data = json.loads(view["messages"][1]["content"])
    result = []
    for i, item in enumerate(data["items"], 1):
        source = view["source_map"][item["id"]]
        related = source["related_alert_ids"]
        # Only frozen material establishes direct member ownership. A host/time
        # lake row remains a related observation, not an attributed alert fact.
        basis = "frozen_material" if ".members." in source["ref"]["source_path"] else "query_binding_only"
        value = {k: v for k, v in item.items() if k not in {"id", "role", "related_alert_ids"}}
        result.append({"original": value, "entry": {"id": f"{prefix}{i}", "role": source["ref"]["role"],
            "alert_ids": related, "membership_basis": basis, "value": value},
            "source": {**source, "alert_ids": related, "membership_basis": basis}})
    return data, result


def fit_final_request(body, prepared, byte_limit):
    """Fit optional final input to the remaining reservation, never raise it.

    The caller's existing candidate order decides priority. Scope, questions,
    members and source states are mandatory. Removed values remain in their
    immutable artifacts and receive explicit request-level omission entries.
    """
    wire_messages = body["input"] if "input" in body else body["messages"]
    wire_schema = body["text"]["format"]["schema"] if "text" in body else body["response_format"]["json_schema"]["schema"]
    data = json.loads(wire_messages[1]["content"])
    grouped = "source_groups" in data
    data["items"] = items(data)
    data.pop("source_groups", None)
    while len(encoded(body)) > byte_limit and len(data["items"]) > 1:
        index = next((i for i in reversed(range(len(data["items"])))
            if not prepared["source_map"][data["items"][i]["id"]].get("required", False)), None)
        if index is None:
            break
        item = data["items"].pop(index)
        source = prepared["source_map"].pop(item["id"])
        prepared["omissions"].append({"ref": source["ref"], "reason": "remaining_final_token_budget"})
        counts = data.setdefault("omission_counts", {})
        counts["remaining_final_token_budget"] = counts.get("remaining_final_token_budget", 0) + 1
        for aid, member in data.get("members", {}).items():
            member["included"] = sum(aid in src["alert_ids"] for src in prepared["source_map"].values())
        update_query_visibility(data, prepared["source_map"])
        wire_messages[1]["content"] = encoded(compact(data) if grouped else data).decode()
        wire_schema["$defs"]["SourceId"]["enum"] = sorted(prepared["source_map"])
    prepared["coverage"] = data.get("members", {})


def stream_final(gateway, prepared):
    return (prepared.get("stream_c6_chat") and gateway.provider == "chat_completions"
            and getattr(gateway, "schema_profile", "standard") == "standard"
            and getattr(gateway, "supports_c6_stream", False))


def reasoning_body(gateway, stage, messages, output_format, *, stream=False, wire_transform=None):
    """Use the identical provider envelope to reserve a group and to send it."""
    from .runtime_policy import active_policy
    policy = active_policy().model
    temperature = getattr(policy, "case_json_temperature", 0) if stage in {"C3", "C6"} else 0
    if stream and stage == "C6" and getattr(policy, "c6_stream_single_sentence", False):
        from .case_followup_output import single_sentence_stream_format
        output_format = single_sentence_stream_format(output_format)
    body = prepare_request(gateway, {"model": gateway.model, "messages": messages,
        "max_tokens": policy.output_tokens[stage], "temperature": temperature,
        "response_format": output_format})
    if stream:
        body.update(stream=True, stream_options={"include_usage": True})
        penalty = getattr(policy, "c6_stream_frequency_penalty", None)
        if stage == "C6" and penalty is not None:
            body["frequency_penalty"] = penalty
    return wire_transform(body) if wire_transform else body


def _ordinary_c3(stage_code, prepared):
    return stage_code == "C3" and prepared.keys().isdisjoint(("case_group", "correction", "section_completion"))


def _uses_initial_read_timeout(stage_code, prepared, gateway):
    return _ordinary_c3(stage_code, prepared) and getattr(gateway, "supports_c3_initial", False) is True


def request_body(gateway, stage_code, prepared, output_format, *, stream=False, wire_transform=None):
    """Keep the canonical format for supplements and grouped planning."""
    stage = "C3" if stage_code in {"C3", "C3.reanalysis"} else "C6" if stage_code == "C6" else "Deep"

    def assemble(fmt):
        return reasoning_body(gateway, stage, prepared["messages"], fmt,
                              stream=stream, wire_transform=wire_transform)

    body = assemble(output_format)
    if wire_transform is compact_execution_wire and _ordinary_c3(stage_code, prepared):
        body = initial_source_wire(body, output_format, assemble)
    return stage, body


class ModelSteps(BaselineEvidence):
    def __init__(self, service, schema):
        super().__init__(service)
        self.schema = schema

    async def save(self, store, run, step, payload, kind, refs=()):
        identity = uuid4()
        await store.save_input_artifact(run["case_id"], run["id"], identity, payload, kind=kind,
            schema=self.schema, captured_at=await store.now(), refs=list(refs), actor_id=run["requested_by"], step_id=step)
        return identity

    async def idle(self, store, run_id, owner=None):
        from .baseline_failure import require_idle
        await require_idle(store, run_id, owner=owner)

    async def question_charges(self, store, case_id, run_id):
        if getattr(self.service, "task_memory", None) is None:
            return []
        from .investigation_task_run import task_charges
        return await task_charges(store, case_id, run_id)

    async def budget_state(self, store, run, stage_code):
        from .baseline_failure import accounted_steps
        run_id = run["id"]
        rows = await store.db.execute(select(S).where(*store.where(S, S.c.run_id == run_id)))
        steps = await accounted_steps(store, run_id, rows.mappings().all())
        reservation = await reservation_for(store, run, steps)
        questions = await self.question_charges(store, run["case_id"], run_id) if stage_code == "C6" else []
        limits, now = Limits.model_validate(run["limits"]), await store.now()
        return steps + questions, reservation, limits, now, any(call["state"] == "unknown" for call in questions)

    async def _admission(self, store, run, stage_code, body, measurement=None, *, group=None):
        steps, reservation, limits, now, unknown = await self.budget_state(store, run, stage_code)
        if unknown:
            reason = "prior_model_execution_unknown"
        else:
            future = group["remaining_charges"] if group else []
            if group and measurement is not None:
                from .case_group_plan import valid_measurement
                if (not valid_measurement(measurement, body) or digest(body) != group["body_sha256"]
                        or measurement["reserved_total_tokens"] > group["reserved_tokens"]):
                    return "case_group_reservation_exceeded", reservation, limits, now
                measurement = {**measurement, "reserved_total_tokens": measurement["reserved_total_tokens"] + sum(future)}
            reason = budget_reason(steps, limits, len(encoded(body)), now,
                reserve_calls=reserved_calls(run, stage_code) + len(future), reservation=reservation if stage_code != "C6" else None,
                measurement=measurement)
            if group and remaining_seconds(limits, now, reservation, stage_code) < 1 + len(future):
                reason = "case_group_time_insufficient"
        return reason, reservation, limits, now

    async def uncertain(self, tenant_id, case_id, run_id, stage_id, exc=None):
        from .baseline_failure import settle_unsent
        async with self.service.transaction(tenant_id) as store:
            run = await self.locked(store, case_id, run_id)
            if await settle_unsent(store, run, exc):
                return
            await store.db.execute(update(S).where(*store.where(S, S.c.run_id == run_id,
                (S.c.id == stage_id) | (S.c.parent_step_id == stage_id), S.c.state.in_(["running", "planned"]))
            ).values(state="unknown", error=error("reasoning_dispatch_or_commit_uncertain", await store.now())))
            await store.mark_unknown(case_id, run_id)

    async def call(self, tenant_id, case_id, run_id, stage_id, stage_code, prepared, gateway, parser, *, output_format,
                   response_adapter=None, wire_transform=None, review=None, allow_correction=True, receive_prefix=None):
        if not prepared["ready"]:
            return None, prepared["reason"], None, None
        if not await gateway.configure(self.service, tenant_id):
            return None, "model_not_configured", None, None
        group = prepared.get("case_group")
        initial_c3 = _uses_initial_read_timeout(stage_code, prepared, gateway)
        stream = None
        if stage_code == "C6" and receive_prefix is not None and stream_final(gateway, prepared):
            from .case_chat_stream import CaseChatStream
            from .runtime_policy import active_policy
            stream = CaseChatStream(getattr(active_policy().model, "case_stream_max_structure_whitespace", None))
        meter_stage, body = request_body(gateway, stage_code, prepared, output_format,
                                         stream=stream is not None, wire_transform=wire_transform)
        predecessor = {} if group else prepared.get("case_boundary", {}).get("predecessor_reference", {})
        if predecessor.get("length") and len(encoded(body)) > draft_limit():
            from .case_successor_view import drop_wire_reference
            drop_wire_reference(body, prepared, "wire_budget")
        from . import case_history_view
        original = body
        body = case_history_view.offer(original, prepared, stage_code)
        # Count requests consume the same wall-clock allowance. In particular,
        # pre-final counting cannot eat into the final 300 seconds.
        async with self.service.transaction(tenant_id) as store:
            run = await self.locked(store, case_id, run_id)
            if run["state"] != "running":
                raise StoreError("baseline_not_running")
            reason, reservation, limits, now = await self._admission(store, run, stage_code, body, group=group)
            if reason != "token_measurement_missing":
                return None, reason, None, None
            meter_seconds = remaining_seconds(limits, now, reservation, stage_code)
            if group:
                from .case_group_plan import call_seconds
                meter_seconds = call_seconds(meter_seconds, 1 + len(group["remaining_charges"]))
        try:
            from .token_budget import measure_with_deadline
            measurement = await measure_with_deadline(gateway, body, meter_stage, meter_seconds)
        except StoreError as exc:
            return None, exc.code, None, None
        if predecessor.get("length") or body is not original:
            # No model step exists yet. Only known capacity pressure may remove
            # this whole optional section. Recount the exact new wire, once.
            async with self.service.transaction(tenant_id) as store:
                run = await self.locked(store, case_id, run_id)
                if run["state"] != "running":
                    raise StoreError("baseline_not_running")
                why, reserve, limits, now = await self._admission(store, run, stage_code, body, measurement)
                if why is None and stage_code == "C6":
                    why = final_wire_reason(body, reserve, measurement)
                seconds = remaining_seconds(limits, now, reserve, stage_code)
            if why in case_history_view.CAPACITY:
                if body is not original:
                    case_history_view.omit(prepared, why, measurement)
                    body = original
                else:
                    from .case_successor_view import drop_wire_reference
                    drop_wire_reference(body, prepared, why, measurement)
                try:
                    measurement = await measure_with_deadline(gateway, body, meter_stage, seconds)
                except StoreError as exc:
                    return None, exc.code, None, None
        async with self.service.transaction(tenant_id) as store:
            run = await self.locked(store, case_id, run_id)
            if run["state"] != "running":
                raise StoreError("baseline_not_running")
            await self.idle(store, run_id, stage_id)
            owner = await store.one(select(S).where(*store.where(S, S.c.id == stage_id,
                S.c.run_id == run_id, S.c.kind == "stage", S.c.state == "running")))
            if not owner or owner["stage_code"] != stage_code:
                raise StoreError("reasoning_owner_invalid")
            reason, reservation, limits, now = await self._admission(store, run, stage_code, body, measurement, group=group)
            # Include request persistence in the original absolute deadline.
            admitted_at = asyncio.get_running_loop().time() if initial_c3 or stage_code == "C6" else None
            if reason is None and stage_code == "C6":
                reason = final_wire_reason(body, reservation, measurement)
            if reason:
                if reason in CAPACITY_FAILURES:
                    # This is a prepared, unsent request, not a model call or a
                    # fabricated response. Keep the actual wire and count result.
                    await self.save(store, run, stage_id, {"schema_version": self.schema,
                        "type": "capacity_preflight", "stage": stage_code, "dispatch_state": "not_sent",
                        "reason": reason, "body": body, "token_measurement": measurement,
                        "source_map": prepared["source_map"], "binding_map": prepared.get("binding_map", {}),
                        "input_artifact_ids": prepared["input_artifact_ids"], "limits": run["limits"],
                        "final_reservation": reservation,
                        **({key: prepared["case_boundary"][key] for key in ("predecessor_reference", "case_history")
                            if key in prepared.get("case_boundary", {})})}, "source_snapshot",
                        [reference("artifact", UUID(i), "execution_receipt") for i in prepared["input_artifact_ids"]])
                return None, reason, None, None
            model_id = uuid4()
            await store.db.execute(insert(S).values(id=model_id, tenant_id=tenant_id, run_id=run_id,
                seq=await self.seq(store, run_id), kind="model", stage_code=stage_code, parent_step_id=stage_id,
                question_id=owner["question_id"], state="running", name="bounded_reasoning_step",
                provider=gateway.provider, implementation_version=self.schema, started_at=now))
            request = {"schema_version": self.schema, "provider": gateway.provider, "model": gateway.model,
                "schema_profile": getattr(gateway, "schema_profile", "standard"),
                "direction": "request", "payload": {"body": body, "source_map": prepared["source_map"],
                    "binding_map": prepared.get("binding_map", {}), "input_artifact_ids": prepared["input_artifact_ids"],
                    "input_sha256": digest(prepared), "omissions": prepared["omissions"],
                    "reserved_token_upper_bound": measurement["reserved_total_tokens"], "token_measurement": measurement,
                    "final_reservation": reservation, "correction": prepared.get("correction"),
                    "input_view_id": prepared.get("input_view_id"),
                    "unoffered_bindings": prepared.get("unoffered_bindings", [])},
                "captured_at": now.isoformat(), "request_id": None, "usage": None}
            if "case_boundary" in prepared:
                request["payload"]["case_boundary"] = prepared["case_boundary"]
                request["payload"]["tool_presentation"] = prepared.get("tool_presentation")
            if "followup_boundary" in prepared:
                request["payload"]["followup_boundary"] = prepared["followup_boundary"]
            if "section_completion" in prepared:
                request["payload"]["section_completion"] = prepared["section_completion"]
            if group:
                request["payload"]["case_group"] = group
            refs = [reference("artifact", UUID(i), "execution_receipt") for i in prepared["input_artifact_ids"]]
            request_id = await self.save(store, run, model_id, request, "model_request", refs)
            from .case_knowledge_ledger import record_selection, record_response
            selected_knowledge = await record_selection(store, run, stage_id, stage_code, request_id,
                                                         prepared, owner["question_id"])
            await store.db.execute(update(S).where(*store.where(S, S.c.id == model_id)).values(input_artifact_id=request_id))
            seconds = remaining_seconds(limits, now, reservation, stage_code)
            if group:
                seconds = call_seconds(seconds, 1 + len(group["remaining_charges"]))
            deadline = (admitted_at if admitted_at is not None else asyncio.get_running_loop().time()) + seconds
        try:
            with log_context(run_id=run_id, step_id=model_id, stage=stage_code, operation="model_complete"):
                async with asyncio.timeout_at(deadline):
                    remaining = max(0, deadline - asyncio.get_running_loop().time())
                    if initial_c3:
                        payload = await gateway.complete_c3_initial(body, remaining)
                    elif stream is None:
                        payload = await gateway.complete(body, remaining)
                    else:
                        payload = await gateway.complete_c6_stream(body, remaining, stream)
        except (Exception, asyncio.CancelledError) as exc:
            from .analysis_dispatch_types import classify_failure, model_dispatch_fact
            from .baseline_failure import local_receipt
            outcome = classify_failure(exc, stage="execute")
            log_exception(logging.getLogger(__name__), "model_step_failed", extra={
                "run_id": run_id, "step_id": model_id, "stage": stage_code,
                "operation": "model_complete", "dependency": "model_http",
                "error_code": outcome.error_code, "outcome": outcome.outcome})
            dispatched = model_dispatch_fact(exc)
            receipt = exc.payload() if isinstance(exc, ModelCallError) else {
                "raw": None, "validation_error": outcome.error_code, "transport_error": outcome.error_detail}
            observed_stream = stream if stream is not None and stream.response_received else None
            prefix = observed_stream.text if observed_stream is not None and outcome.outcome == "unknown" else ""
            if observed_stream is not None:
                dispatched = True
            if prefix:
                receipt["received_text"] = prefix
                receipt["received_finish_reason"] = stream.finish
                receipt["received_stream_valid"] = stream.valid
            observed_usage = usage({"id": observed_stream.request_id, "usage": observed_stream.usage}
                                   if observed_stream is not None and observed_stream.valid else None)
            async with self.service.transaction(tenant_id) as store:
                run = await self.locked(store, case_id, run_id)
                if run["state"] != "running":
                    raise StoreError("baseline_not_running")
                now = await store.now()
                response = {"schema_version": self.schema, "provider": gateway.provider, "model": gateway.model,
                    "direction": "response", "payload": receipt, "captured_at": now.isoformat(),
                    "request_id": observed_usage["request_id"], "usage": observed_usage}
                response_id = await self.save(store, run, model_id, response, "model_response",
                    [reference("artifact", request_id, "execution_receipt")])
                await record_response(store, request_id, selected_knowledge, response_id, None, dispatched)
                failure = {**error(outcome.error_code, now), "request_dispatched": dispatched}
                if (stage_code == "C6" and dispatched is False and outcome.outcome == "failed" and outcome.retryable
                        and outcome.error_code == "service_unavailable"):
                    failure["retryable"] = True
                    if outcome.retry_after is not None:
                        failure["retry_after"] = outcome.retry_after.isoformat()
                if isinstance(exc, ModelCallError) and exc.rejection_code:
                    # The HTTP request was sent, but the provider explicitly
                    # rejected the schema without running the model.
                    failure["not_executed"] = True
                await store.db.execute(update(S).where(*store.where(S, S.c.id == model_id)).values(
                    state=outcome.outcome, ended_at=now if outcome.outcome == "failed" else None,
                    output_artifact_id=response_id, usage=observed_usage, error=failure))
                model = await store.one(select(S).where(*store.where(S, S.c.id == model_id)))
                prepared["transport_stage_delivery"] = await local_receipt(store, run, model,
                    (request_id, request), (response_id, response), code=outcome.error_code,
                    dispatched=dispatched, state=outcome.outcome,
                    received=receive_prefix(prefix, response_id) if prefix and stream.valid else None,
                    parse_state="unusable" if ((observed_stream is not None and not observed_stream.valid)
                                               or (isinstance(exc, ModelCallError) and exc.envelope_code)) else "no_response")
            if isinstance(exc, asyncio.CancelledError) or not isinstance(exc,
                    (ModelCallError, ExecutionFailure, httpx.TransportError, TimeoutError)):
                raise
            return None, outcome.error_code, model_id, response_id
        recorded, parsed, reason, adaptation, content = usage(payload), None, None, None, None
        citation_review = prepared.get("citation_review")
        if citation_review is not None:
            # Commit the received original before any adapter/parser can fail.
            async with self.service.transaction(tenant_id) as store:
                run = await self.locked(store, case_id, run_id)
                original_id = await self.save(store, run, model_id,
                    {"schema_version": self.schema, "type": "model_original_response", "stage": stage_code,
                     "request_artifact_id": str(request_id), "raw": payload, "usage": recorded}, "source_snapshot",
                    [reference("artifact", request_id, "execution_receipt")])
            citation_review.update(original_response_artifact_id=str(original_id),
                request_artifact_id=str(request_id), step_id=str(model_id), stage=stage_code,
                path_basis="restored_frozen_identities")
        original_content = None
        usage_issue = ("model_usage_unknown_or_inconsistent" if recorded["usage_state"] != "reported" else
            "provider_usage_exceeds_reservation" if recorded["total_tokens"] > measurement["reserved_total_tokens"] else None)
        numbers = [recorded[k] for k in ("input_tokens", "output_tokens", "total_tokens")]
        if all(type(n) is int for n in numbers) and numbers[0] + numbers[1] != numbers[2]:
            usage_issue = "provider_usage_inconsistent"
        try:
            choices = response_choices(payload)
            if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
                raise analysis.AnalysisRejected("model_choices_invalid")
            msg = choices[0].get("message")
            finish_reason = choices[0].get("finish_reason")
            prepared["received_finish_reason"] = finish_reason
            if finish_reason not in ({"stop", "length"} if stage_code in {"C3", "C4.deep", "C6"} else {"stop"}):
                raise analysis.AnalysisRejected("model_response_not_complete")
            if (not isinstance(msg, dict) or msg.get("tool_calls") or msg.get("function_call") or msg.get("refusal")
                    or not isinstance(msg.get("content"), str)):
                raise analysis.AnalysisRejected("model_content_or_tool_protocol_invalid")
            content = msg["content"]
            original_content = content
            if stage_code in {"C3", "C4.deep", "C6"}:
                from .model_protocol import response_content_path
                prepared["original_content_path"] = response_content_path(payload)
            if response_adapter is not None:
                content, adaptation = response_adapter(content)
            parsed = parser(content)
            if stage_code == "C6":
                adaptation = prepared.get("output_adapter")
        except analysis.AnalysisRejected as exc:
            reason = str(exc)
        feedback = None
        if reason and content is not None and review is not None and allow_correction:
            try:
                feedback = review.feedback(content)
            except analysis.AnalysisRejected:
                pass
        if reason and content is not None and review is not None and not feedback:
            try:
                parsed = review.partial(content)
                prepared["validation_review"] = review.details
            except analysis.AnalysisRejected:
                pass
        async with self.service.transaction(tenant_id) as store:
            run = await self.locked(store, case_id, run_id)
            if run["state"] != "running":
                raise StoreError("baseline_not_running")
            now = await store.now()
            response = {"schema_version": self.schema, "provider": gateway.provider, "model": gateway.model,
                "direction": "response", "payload": {"raw": payload, "validation_error": reason,
                    "usage_issue": usage_issue},
                "captured_at": now.isoformat(), "request_id": recorded["request_id"], "usage": recorded}
            if group and group["purpose"] == "local_analysis":
                response["payload"]["checked_part"] = parsed
            if group and group["purpose"] == "relation_review":
                response["payload"]["checked_relations"] = parsed
            if prepared.get("case_group_invalid"):
                response["payload"]["case_group_invalid"] = prepared["case_group_invalid"]
            if citation_review is not None:
                from .citation_quality import seal
                derived = parsed.model_dump(mode="json") if parsed else None
                response["payload"].update(citation_review=seal(citation_review, original_content, derived), derived=derived)
            if adaptation is not None:
                response["payload"]["output_adapter"] = adaptation
            if review and review.details:
                response["payload"]["validation_review"] = review.details
            if feedback:
                response["payload"]["correction_feedback"] = feedback
            response_id = await self.save(store, run, model_id, response, "model_response",
                [reference("artifact", request_id, "execution_receipt")])
            await record_response(store, request_id, selected_knowledge, response_id, parsed)
            await store.db.execute(update(S).where(*store.where(S, S.c.id == model_id)).values(
                state="completed" if parsed else "failed", ended_at=now, output_artifact_id=response_id,
                usage=recorded, error={**error(reason or usage_issue, now), "usage_issue": usage_issue}
                if reason or usage_issue else null()))
        if feedback:
            corrected = copy.deepcopy(prepared)
            corrected["correction"] = {**feedback, "original_response_artifact_id": str(response_id)}
            corrected["input_artifact_ids"] = [*prepared["input_artifact_ids"], str(response_id)]
            corrected["messages"] += [{"role": "assistant", "content": content},
                {"role": "user", "content": encoded(feedback).decode()}]
            result = await self.call(tenant_id, case_id, run_id, stage_id, stage_code, corrected, gateway, parser,
                output_format=output_format, response_adapter=response_adapter, wire_transform=wire_transform,
                review=review, allow_correction=False)
            prepared["correction_result"] = {"original_response_artifact_id": str(response_id),
                "correction_response_artifact_id": str(result[3]) if result[3] else None,
                "reason": result[1], "dispatched": result[2] is not None}
            if corrected.get("validation_review"):
                prepared["validation_review"] = corrected["validation_review"]
            if result[0] is not None or corrected.get("validation_review"):
                return result
            # A skipped correction has no new model answer. Preserve useful
            # parts of the first reply, and record the concrete skip reason.
            try:
                parsed = review.partial(content)
                review.details["retained_response_artifact_id"] = str(response_id)
                prepared["validation_review"] = review.details
            except analysis.AnalysisRejected:
                pass
            if result[2] is not None:
                return parsed, result[1], model_id, response_id
        return parsed, reason, model_id, response_id
