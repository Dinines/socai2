"""One bounded, non-streaming answer request within the applicable deadline."""

import asyncio
import json
from datetime import timedelta
from math import isfinite

from app.core.airgap import AirgapViolation

from .analysis_dispatch_types import (
    ExecutionFailure,
    classify_failure,
    model_dispatch_fact,
)
from .baseline_analysis import budget_reason
from .baseline_analysis_model import TenantChatGateway, usage
from .baseline_capacity import remaining_seconds
from .baseline_model_view import blocked_message
from .baseline_store import StoreError, digest, encoded
from .investigation_answer_contracts import MemoryAnalysisRecord
from .model_errors import DEADLINE_BEFORE_DISPATCH, INPUT_CONTRACT_REJECTED
from .model_protocol import prepare_request, response_choices
from .runtime_policy import active_policy
from .token_budget import measure_with_deadline


def _credential_in(gateway, text):
    key = getattr(getattr(gateway, "config", None), "api_key", None)
    if not isinstance(key, str) or not key:
        return False
    if key in text:
        return True
    if "\\" not in text:
        return False
    # Check the same decoded text that can enter a review, including keys
    # and repeated members. Never re-serialize the provider envelope.
    try:
        pending = [json.loads(text, object_pairs_hook=list)]
    except (ValueError, RecursionError):
        return False
    while pending:
        value = pending.pop()
        if isinstance(value, (list, tuple)):
            pending.extend(value)
        elif isinstance(value, str) and key in value:
            return True
    return False


def _check_measurement(measurement, wire, size, policy):
    if not isinstance(measurement, dict):
        raise StoreError("token_measurement_missing", 422)
    reserved = measurement.get("reserved_total_tokens")
    output = measurement.get("output_tokens")
    window = policy.context_for("Deep")
    reported_window = measurement.get("context_tokens", window if policy.case_context_tokens is None else None)
    if (
        measurement.get("body_sha256") != digest(wire)
        or measurement.get("wire_bytes") != size
        or measurement.get("model", policy.alias) != policy.alias
        or type(reported_window) is not int
        or reported_window != window
        or type(measurement.get("context_fits")) is not bool
        or type(output) is not int
        or output != wire["max_tokens"]
        or type(reserved) is not int
        or reserved < output
        or measurement.get("reserved_input_tokens", reserved - output)
        != reserved - output
    ):
        raise StoreError("token_measurement_invalid", 422)


def _prior_steps(parent: MemoryAnalysisRecord | None):
    """Count the original generation once, without charging its unused reservation."""
    if parent is None:
        return []
    reported = (parent.response or {}).get("usage")
    if not isinstance(reported, dict) or reported.get("usage_state") != "reported":
        raise StoreError("prior_model_usage_unknown", 422)
    inputs, outputs, total = (
        reported.get(field)
        for field in ("input_tokens", "output_tokens", "total_tokens")
    )
    if (
        any(type(n) is not int or n < 0 for n in (inputs, outputs, total))
        or inputs + outputs != total
    ):
        raise StoreError("prior_model_usage_invalid", 422)
    return [{"kind": "model", "state": "completed", "usage": reported}]


def prepare_answer_wire(gateway, messages, schema, output_tokens, *, schema_name="investigation_answers"):
    """Use the exact same protocol for a new request and verification of a saved one."""
    return prepare_request(
        gateway,
        {
            "model": gateway.model,
            "messages": messages,
            "temperature": 0,
            "max_tokens": output_tokens,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": schema_name,
                    "strict": True,
                    "schema": schema,
                },
            },
        },
    )


async def prepare_call(
    service,
    tenant_id,
    gateway,
    messages,
    schema,
    started_at,
    *,
    parent=None,
    limits=None,
    used=(),
    reservation=None,
    schema_name="investigation_answers",
):
    """A task analysis inherits the original limits and all already charged steps."""
    policy = active_policy()
    if limits is None:
        limits = policy.case.limits(started_at, policy.identity)
    elif limits.policy_version != policy.identity:
        raise StoreError("memory_task_policy_mismatch")
    elif parent is not None:
        cap = started_at + timedelta(seconds=policy.case.deadline_seconds)
        limits = limits.model_copy(update={"deadline_at": min(cap, limits.deadline_at)})
    # Use elapsed time since the caller obtained the database timestamp. The
    # caller checks that same absolute deadline again when locking the claim.
    loop = asyncio.get_running_loop()
    start = loop.time()
    gateway = TenantChatGateway() if gateway is None else gateway
    attempts = [*used, *_prior_steps(parent)]
    reserved = reservation["model_calls"] if reservation else 0
    reason = budget_reason(
        attempts, limits, 0, started_at, reserve_calls=reserved, reservation=reservation
    )
    if reason != "token_measurement_missing":
        raise StoreError(reason, 422)
    window = remaining_seconds(limits, started_at, reservation)
    try:
        async with asyncio.timeout(window):
            configured = await gateway.configure(service, tenant_id)
        if not configured:
            raise StoreError("model_not_configured", 503)
        model = policy.model
        if gateway.model != model.alias:
            raise StoreError("token_meter_model_profile_mismatch", 422)
        if (gateway.provider, gateway.schema_profile) != (
            model.protocol,
            model.schema_profile,
        ):
            raise StoreError("token_meter_protocol_profile_mismatch", 422)
        if (
            not isinstance(messages, list)
            or not all(isinstance(m, dict) for m in messages)
            or [m.get("role") for m in messages] != ["system", "user"]
            or any(
                set(m) != {"role", "content"}
                or blocked_message(m["content"])
                or _credential_in(gateway, m["content"])
                or "\x00" in m["content"]
                for m in messages
            )
        ):
            raise StoreError(INPUT_CONTRACT_REJECTED, 422)
        wire = prepare_answer_wire(
            gateway, messages, schema, model.output_tokens["Deep"], schema_name=schema_name
        )
        size = len(encoded(wire))
        if size > model.max_prepared_bytes:
            raise StoreError("analysis_input_contract_or_size", 422)
        seconds = window - (loop.time() - start)
        measurement = await measure_with_deadline(gateway, wire, "Deep", seconds)
        _check_measurement(measurement, wire, size, model)
        now = started_at + timedelta(seconds=loop.time() - start)
        reason = budget_reason(
            attempts,
            limits,
            size,
            now,
            measurement=measurement,
            reserve_calls=reserved,
            reservation=reservation,
        )
        if reason:
            raise StoreError(reason, 422)
        request = {
            "wire": wire,
            "measurement": measurement,
            "policy_id": policy.identity,
            "provider": gateway.provider,
            "schema_profile": gateway.schema_profile,
            "deadline_at": limits.deadline_at.isoformat(),
            "timeout_seconds": policy.single_model_timeout_seconds,
        }
        if "knowledge_refs" in schema.get("$defs", {}).get("QuestionAnswer", {}).get("properties", {}):
            request["cite_history"] = True
        if _credential_in(gateway, encoded(request).decode("utf-8")):
            raise StoreError(INPUT_CONTRACT_REJECTED, 422)
        return gateway, request
    except StoreError:
        raise
    except TimeoutError:
        raise StoreError("deadline_reached", 422) from None
    except Exception:  # noqa: BLE001 -- adapter boundary must not leak exception text
        # Configuration, client and tokenizer exceptions may include credentials.
        raise StoreError("investigation_model_preparation_failed", 503) from None


def _usage(payload):
    result = usage(payload)
    # Only numeric usage and the accounting state belong in the receipt.
    result.pop("request_id", None)
    raw = payload.get("usage") if isinstance(payload, dict) else None
    if isinstance(raw, dict) and "total_tokens" in raw:
        total = raw["total_tokens"]
        # usage() computes a missing total. An explicitly invalid one is
        # different: retain the partial counts, never certify the sum.
        if type(total) is not int or total < 0:
            result.update(usage_state="partial", total_tokens=None)
    return result


def _receipt(execution, error):
    return {
        "execution": execution,
        "error": error,
        "content": None,
        "finish_reason": None,
        "usage": _usage(None),
    }


def _returned(gateway, payload, request):
    result = _receipt("returned", "model_choices_invalid")
    if not isinstance(payload, dict):
        return result
    recorded = _usage(payload)
    result["usage"] = recorded
    choices = response_choices(payload)
    if (
        not isinstance(choices, list)
        or len(choices) != 1
        or not isinstance(choices[0], dict)
    ):
        return result
    choice = choices[0]
    finish = choice.get("finish_reason")
    if finish in (
        "stop",
        "length",
        "content_filter",
        "tool_calls",
        "function_call",
        "incomplete",
    ):
        result["finish_reason"] = finish
    message = choice.get("message")
    # response_choices already verifies the role for a Responses envelope.
    # Reject tool or reasoning messages before touching even their encoded text.
    if not isinstance(message, dict) or (
        payload.get("object") != "response" and message.get("role") != "assistant"
    ):
        result["error"] = "model_content_or_tool_protocol_invalid"
        return result
    content = message.get("content")
    if isinstance(content, str):
        if _credential_in(gateway, content):
            result["error"] = "model_content_credential_rejected"
            return result
        try:
            content.encode("utf-8")
            valid = "\x00" not in content
        except UnicodeEncodeError:
            valid = False
        if not valid:
            # PostgreSQL JSONB rejects NUL and unpaired surrogates. An encoded
            # JSON string is lossless and must never enter candidate review.
            result.update(
                content=json.dumps(content, ensure_ascii=True),
                content_encoding="json_string_ascii",
                error="model_content_encoding_invalid",
            )
            return result
        result["content"] = content
    if (
        message.get("tool_calls")
        or message.get("function_call")
        or message.get("refusal")
        or not isinstance(content, str)
        or not content.strip()
    ):
        result["error"] = "model_content_or_tool_protocol_invalid"
    elif payload.get("error") or choice.get("error") or message.get("error"):
        result["error"] = "model_response_error"
    elif finish != "stop":
        result["error"] = "model_response_not_complete"
    elif recorded["usage_state"] != "reported":
        result["error"] = "model_usage_unknown_or_inconsistent"
    elif (
        recorded["total_tokens"] > request["measurement"]["reserved_total_tokens"]
        or recorded["output_tokens"] > request["wire"].get("max_tokens", request["wire"].get("max_output_tokens"))
    ):
        result["error"] = "provider_usage_exceeds_reservation"
    else:
        result["error"] = None
    return result


async def execute_call(gateway, request, remaining_seconds):
    """Invoke at most once. Never return the provider envelope or exception text."""
    if not isfinite(remaining_seconds) or remaining_seconds <= 0:
        return _receipt("not_sent", DEADLINE_BEFORE_DISPATCH)
    if digest(request["wire"]) != request["measurement"]["body_sha256"]:
        return _receipt("not_sent", "token_measurement_invalid")
    timeout = min(remaining_seconds, request["timeout_seconds"])
    try:
        async with asyncio.timeout(timeout):
            payload = await gateway.complete(request["wire"], timeout)
    except AirgapViolation:
        return _receipt("not_sent", "model_endpoint_disallowed")
    except Exception as exc:  # noqa: BLE001 -- an unclassified transport error means unknown
        failure = classify_failure(exc, stage="execute")
        execution = "not_sent" if model_dispatch_fact(exc) is False else failure.outcome
        if isinstance(exc, ExecutionFailure) and failure.error_code not in (
            DEADLINE_BEFORE_DISPATCH,
            INPUT_CONTRACT_REJECTED,
        ):
            return _receipt(execution, "model_execution_error")
        receipt = _receipt(execution, failure.error_code)
        if model_dispatch_fact(exc) is True:
            receipt["request_dispatched"] = True
        return receipt
    return _returned(gateway, payload, request)
