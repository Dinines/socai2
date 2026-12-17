"""Exactly one compatible, non-streaming POST to the selected local gateway."""

import asyncio
import hashlib
import ipaddress
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic_ns
from urllib.parse import urlsplit
from uuid import uuid4

import httpx

from .runtime import ReplayError, _unique, timing_directory, write_once

# This client uses HTTP/1.1, with no proxy, redirects or retries. Record only
# local milestones. Trace details may contain request data, headers or errors.
_MILESTONES = {
    "connection.connect_tcp.started": ("connecting", "connect_started_ms"),
    "connection.connect_tcp.complete": ("connected", "connected_ms"),
    "connection.start_tls.started": ("tls_handshake", None),
    "http11.send_request_headers.started": ("sending_request", None),
    "http11.send_request_body.started": ("sending_request", None),
    "http11.send_request_body.complete": ("request_sent", "request_sent_ms"),
    "http11.receive_response_headers.started": ("waiting_headers", "headers_wait_started_ms"),
    "http11.receive_response_headers.complete": ("headers_received", "headers_received_ms"),
    "http11.receive_response_body.started": ("receiving_body", "body_started_ms"),
    "http11.receive_response_body.complete": ("body_received", "body_received_ms"),
}

_GATEWAY_STAGES = (
    "gateway_pre", "upstream_request_started", "upstream_body_written", "upstream_headers_received",
    "upstream_first_body_chunk", "upstream_body_completed", "gateway_success", "gateway_failure",
)


def read_gateway_timing(transport_path, gateway_timing_directory):
    """Read current gateway observations without changing the original end-of-call snapshot."""
    return _gateway_timing(Path(transport_path), Path(gateway_timing_directory))


def _gateway_timing(receipt, directory):
    """Use the pending or persisted client receipt. Never wait for later stages."""
    missing = dict.fromkeys(_GATEWAY_STAGES)

    def load(path):
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 16384:
            raise ValueError
        return path.read_bytes()

    try:
        if isinstance(receipt, Path):
            receipt = json.loads(load(receipt), object_pairs_hook=_unique)
        sha = receipt["call_sha256"]
        expected = json.loads(load(directory / "expected-call.json"), object_pairs_hook=_unique)
        if not re.fullmatch("[0-9a-f]{64}", sha) or expected != {"call_sha256": sha}:
            return missing
        observed = {}
        previous = -1
        for line in load(directory / "timings.jsonl").splitlines():
            item = json.loads(line, object_pairs_hook=_unique)
            stage, elapsed = item["stage"], item["elapsed_ms"]
            if (set(item) != {"call_sha256", "stage", "elapsed_ms"} or item["call_sha256"] != sha
                    or stage not in missing or stage in observed or type(elapsed) not in (int, float)
                    or not math.isfinite(elapsed) or elapsed < 0 or elapsed < previous
                    or "gateway_success" in observed or "gateway_failure" in observed):
                return missing
            # A server may respond before the request finishes writing. All
            # other observed stages must respect their relative order.
            later = _GATEWAY_STAGES[_GATEWAY_STAGES.index(stage) + 1:]
            if stage != "upstream_body_written" and observed.keys() & later:
                return missing
            observed[stage] = previous = elapsed
        return missing | observed
    except (ReplayError, KeyError, TypeError, ValueError, OverflowError, OSError, RecursionError):
        return missing


def validate_endpoint(url):
    try:
        end = urlsplit(url)
        if (url == end.geturl() and end.scheme in {"https", "http"}
                and end.port and ipaddress.ip_address(end.hostname).is_loopback
                and end.path.endswith("/chat/completions") and not end.query
                and not end.fragment and end.username is None and end.password is None):
            return
    except (TypeError, ValueError):
        pass
    raise ReplayError("local_gateway_required")


def _check_wire(rt, body, timeout):
    from app.services.llm_safety import (
        LLMContractViolation,
        LLMInputContract,
        is_contract_enforced,
    )
    from app.socai2.baseline_store import StoreError, digest
    from app.socai2.incident_batch_synthesis import check_synthesis_wire

    if not rt.live:
        raise ReplayError("offline")
    if (type(timeout) not in (int, float) or not math.isfinite(timeout)
            or not 0 < timeout <= rt.policy.single_model_timeout_seconds):
        raise ReplayError("invalid_timeout")
    measurement = rt.last
    if (not measurement or not measurement["context_fits"]
            or measurement["body_sha256"] != digest(body)
            or measurement["reserved_total_tokens"] > rt.policy.incident_diagnosis.max_total_tokens
            or body["model"] != rt.model or body["max_tokens"] != rt.policy.model.output_tokens["I"]):
        raise ReplayError("synthesis_not_admitted")
    if (set(body) != {"messages", "model", "max_tokens", "response_format", "temperature"}
            or [m["role"] for m in body["messages"]] != ["system", "user"] or body["temperature"] != 0):
        raise ReplayError("synthesis_only")
    try:
        check_synthesis_wire(body, rt.synthesis_review)
        if not is_contract_enforced() or LLMInputContract.validate(body["messages"]) != body["messages"]:
            raise ValueError
    except (LLMContractViolation, StoreError, ValueError, KeyError, AttributeError, TypeError):
        raise ReplayError("synthesis_wire_invalid") from None


def _visible(response, key, state):
    from app.socai2.baseline_analysis_model import usage
    from app.socai2.model_errors import decode_response

    state.update(request_dispatched=True, state="returned", http_status=response.status_code)
    raw = decode_response(response, key)
    if key in json.dumps(raw, ensure_ascii=False):
        raise ReplayError("credential_echo")
    state["usage"] = usage(raw)
    # Keep the unmodified visible text and reported usage, never reasoning or logs.
    visible = {k: raw[k] for k in ("model", "id", "object", "created") if isinstance(raw.get(k), (str, int))}
    visible["choices"] = []
    for choice in raw.get("choices") or []:
        message = choice.get("message") or {}
        # Same refusal boundary as ai_delivery_store.receive_payload. Dropping a
        # tool call here would turn a rejected reply into an apparently valid one.
        blocked = [name for name in ("tool_calls", "function_call", "refusal") if message.get(name)]
        if blocked:
            state["blocked_fields"] = blocked
            raise ReplayError("model_content_or_tool_protocol_invalid")
        item = {k: choice[k] for k in ("index", "finish_reason") if k in choice}
        content = message.get("content")
        if content is not None and (not isinstance(content, str) or "<think>" in content.lower()):
            raise ReplayError("unexpected_content")
        item["message"] = {k: message[k] for k in ("role", "content") if k in message}
        visible["choices"].append(item)
    usage = raw.get("usage")
    if isinstance(usage, dict):
        numeric = {}
        for k, v in usage.items():
            if k.endswith("_tokens") and type(v) is int:
                numeric[k] = v
            if k.endswith("_tokens_details") and isinstance(v, dict):
                numeric[k] = {n: x for n, x in v.items() if n.endswith("_tokens") and type(x) is int}
        visible["usage"] = numeric
    return visible


async def send_once(rt, body, timeout):
    from app.core.airgap import enforce_airgap_for_url
    from app.services.llm_safety import safe_chat_completions_request
    from app.socai2.baseline_analysis_model import usage
    from app.socai2.model_errors import ModelCallError

    _check_wire(rt, body, timeout)
    url, secret = rt.profile["endpoint"], rt.profile["api_key_file"]
    validate_endpoint(url)
    enforce_airgap_for_url(url)
    if secret.is_symlink() or not secret.is_file() or secret.stat().st_mode & 0o077:
        raise ReplayError("private_key_file_required")
    key = secret.read_text().strip()
    if (not key or not key.isascii() or not key.isprintable() or " " in key
            or key in json.dumps(body, ensure_ascii=False)):
        raise ReplayError("invalid_gateway_key")
    claim = rt.directory.parent / "live-claim.json"
    if claim.exists():
        raise ReplayError("already_claimed")
    directory = timing_directory(rt.profile)
    rt.save("live-request.json", {"body": body, "measurement": rt.last, "timeout_seconds": timeout})
    start = datetime.now(timezone.utc).isoformat()
    try:
        write_once(claim, {"directory": rt.directory.name, "started_at": start,
                           "body_sha256": rt.last["body_sha256"]})
    except FileExistsError:
        raise ReplayError("already_claimed") from None

    # Crashes, cancellations and interrupted evidence writes never remove this claim.
    state = {"request_dispatched": None, "state": "unknown", "usage": None, "started_at": start}
    headers = {}
    if directory is not None:
        call_id = str(uuid4())
        sha = hashlib.sha256(call_id.encode("ascii")).hexdigest()
        try:
            write_once(directory / "expected-call.json", {"call_sha256": sha})
        except (ReplayError, OSError):
            rt.save("transport.json", {**state, "request_dispatched": False, "state": "not_sent",
                                       "rejection": "gateway_timing_registration_failed"})
            raise ReplayError("gateway_timing_registration_failed") from None
        headers = {"extra_headers": {"x-litellm-call-id": call_id}}
        state["call_sha256"] = sha
    timing = {field: None for _, field in _MILESTONES.values() if field}
    timing.update(last_stage="unknown", outcome="error")
    origin = monotonic_ns()

    async def trace(event, _details):
        point = _MILESTONES.get(event)
        if point:
            timing["last_stage"], field = point
            if field:
                timing[field] = (monotonic_ns() - origin) / 1_000_000

    async def observe(request):
        request.extensions["trace"] = trace

    try:
        async with asyncio.timeout(timeout), httpx.AsyncClient(
            transport=httpx.AsyncHTTPTransport(retries=0, trust_env=False),
            follow_redirects=False, trust_env=False, event_hooks={"request": [observe]},
        ) as client:
            raw = await safe_chat_completions_request(
                api_key=key, url=url, timeout=timeout, client=client,
                response_decoder=lambda response: _visible(response, key, state), **headers, **body,
            )
        recorded = usage(raw)
        if recorded != state["usage"]:
            raise ReplayError("usage_mismatch")
        rt.save("live-response.json", {"raw": raw, "usage": recorded})
        return raw, recorded
    except ReplayError as exc:
        state["rejection"] = exc.code
        raise
    except ModelCallError:
        state["rejection"] = "model_response_envelope_invalid"
        raise ReplayError("model_response_envelope_invalid") from None
    except httpx.HTTPStatusError as exc:
        state["http_status"] = exc.response.status_code
        raise ReplayError("gateway_http_error") from None
    except (TimeoutError, httpx.TimeoutException):
        timing["outcome"] = "timeout"
        raise ReplayError("gateway_timeout") from None
    except asyncio.CancelledError:
        timing["outcome"] = "cancelled"
        raise
    except (httpx.HTTPError, KeyError, ValueError, AttributeError, TypeError):
        raise ReplayError("gateway_result_unknown") from None
    finally:
        # A completed, buffered HTTP exchange can still fail later checks.
        if "http_status" in state and timing["outcome"] == "error":
            timing["outcome"] = "completed"
        timing["elapsed_ms"] = (monotonic_ns() - origin) / 1_000_000
        state["timing"] = timing
        state["ended_at"] = datetime.now(timezone.utc).isoformat()
        if directory is not None:
            state["gateway_at_end"] = _gateway_timing(state, directory)
        rt.save("transport.json", state)
