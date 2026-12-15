"""Verify I model receipts and measured preflight refusals before Case uses them."""
from uuid import UUID, uuid5

from .incident_inputs import MEASURED_CAPACITY_ERRORS
from .model_errors import (
    DEADLINE_BEFORE_DISPATCH,
    INPUT_CONTRACT_REJECTED,
    RESPONSE_ENVELOPE_INVALID,
    ModelCallError,
)
from .stage_delivery_source import VERSION as DELIVERY_VERSION
from .stage_inputs import VERSION as INPUT_VERSION


def checked_delivery(candidate, receipt):
    """Return the saved analysis and source map, or None for a verified gap."""
    from .baseline_context import reference

    run, parent, model = (candidate[k] for k in ("run", "stage_step", "model_step"))
    delivery, response = candidate["receipt"], candidate["response"]
    execution = receipt["execution"]
    version = run["executor_version"]
    program = execution["kind"] == "program"
    steps = [(parent, "stage")] if program else [(parent, "stage"), (model, "model")]
    for step, kind in steps:
        if (step["kind"] != kind or step["stage_code"] != "I" or step["implementation_version"] != version
                or step["tenant_id"] != run["tenant_id"] or step["run_id"] != run["id"]):
            raise ValueError("incident_step_identity_invalid")
    # Publication takes the parent output slot only on a successful finish.
    output = uuid5(UUID(receipt["run_id"]), "publication") if run["state"] == "completed" else delivery["id"]
    if (execution["kind"] not in {"model", "program"} or execution["retry_allowed"]
            or candidate["input"]["kind"] != "input_snapshot" or candidate["input"]["schema_version"] != INPUT_VERSION
            or delivery["kind"] != "source_snapshot" or delivery["schema_version"] != DELIVERY_VERSION
            or str(parent["id"]) != receipt["step_id"] or delivery["step_id"] != parent["id"]
            or parent["parent_step_id"] is not None or parent["state"] != run["state"]
            or str(parent["output_artifact_id"]) != str(output)):
        raise ValueError("incident_delivery_link_invalid")

    rows = {str(row["id"]): row for row in candidate["originals"]}
    ids = {item["kind"]: item["artifact_id"] for item in receipt["originals"]}
    required = {"request"} if program else {"request", "response"}
    if (len(receipt["originals"]) != len(required) or len(candidate["originals"]) != len(required)
            or set(ids) != required or set(rows) != set(ids.values())):
        raise ValueError("incident_original_pair_invalid")
    request = rows[ids["request"]]
    owner = parent if program else model
    for row in rows.values() if program else (*rows.values(), response):
        if (row["step_id"] != owner["id"] or row["schema_version"] != version
                or row["content_json"]["schema_version"] != version):
            raise ValueError("incident_model_artifact_invalid")
    prepared = request["content_json"]
    input_ref = reference("artifact", run["input_artifact_id"], "execution_receipt")
    if (request["kind"] != "model_request" or request["id"] != owner["input_artifact_id"]
            or request["source_refs"] != [input_ref] or prepared["incident_boundary"]["full_source"] != input_ref):
        raise ValueError("incident_request_link_invalid")
    if program:
        check_capacity_rejection(candidate, receipt, prepared)
        return None
    if (model["parent_step_id"] != parent["id"] or model["output_artifact_id"] != response["id"]
            or response["kind"] != "model_response" or prepared["preflight_passed"] is not True
            or prepared["preflight_error"] is not None):
        raise ValueError("incident_model_link_invalid")
    original = rows[ids["response"]]
    if execution["call_state"] != "completed":
        check_local_failure(candidate, receipt, original)
        return None

    body, raw = response["content_json"], original["content_json"]
    review = body["citation_review"]
    available = receipt["use"]["conclusion_available"]
    if (execution["request_dispatched"] is not True or execution["error"] is not None
            or receipt["parse"]["state"] == "no_response" or not model["ended_at"]
            or model["state"] != ("completed" if available else "failed")
            or (body["validation_error"] is None) != available
            or (receipt["delivery"]["state"] == "none" and available)
            or (receipt["delivery"]["state"] == "complete" and not available)
            or receipt["use"]["adoption_eligible"] or receipt["use"]["comparison_eligible"]
            or original["kind"] != "source_snapshot" or raw["artifact_role"] != "model_original_response"
            or raw["request_artifact_id"] != ids["request"] or review["request_artifact_id"] != ids["request"]
            or review["original_response_artifact_id"] != ids["response"] or body["raw"] != raw["raw"]
            or not isinstance(body["received_analysis"], dict)
            or not isinstance(prepared["source_map"], dict)):
        raise ValueError("incident_parsed_response_invalid")
    check_index(receipt, prepared, body["received_analysis"], response=body)
    return body["received_analysis"], prepared["source_map"]


def check_index(receipt, request, analysis, *, response=None):
    """Restore only explicitly bound wire keys and original member identities."""
    members = request["incident_boundary"]["member_aliases"]
    if not isinstance(members, dict) or len(set(members.values())) != len(members):
        raise ValueError("incident_member_aliases_invalid")
    batch = request.get("batch") or {}
    review = batch.get("review") or {}
    compact = "synthesis_protocol" in review or "synthesis_protocol" in (response or {})
    if compact:
        from .baseline_store import StoreError
        from .incident_batch_synthesis import (
            MEMBER_KEYS,
            check_synthesis_wire,
            expand_member,
        )

        if (batch.get("phase") != "synthesis" or batch.get("member_aliases") != members
                or review.get("member_keys") != MEMBER_KEYS):
            raise ValueError("incident_synthesis_binding_invalid")
        try:
            check_synthesis_wire(request["body"], review, response)
        except StoreError as exc:
            raise ValueError("incident_synthesis_binding_invalid") from exc
    aliases = {alias: aid for aid, alias in members.items()}
    expected = {}
    for unit in receipt["retained_units"]:
        key = unit["path"][2:].split("[", 1)[0]
        value = unit["value"]
        if key.startswith("diagnosis."):
            expected.setdefault("diagnosis", {})[key.split(".", 1)[1]] = value
        elif key in {"members", "findings", "open_questions"}:
            items = expected.setdefault(key, [])
            if unit["kind"] == "empty_array":
                continue
            item = dict(value)
            if key == "members":
                if compact:
                    try:
                        item = expand_member(value)
                    except StoreError as exc:
                        raise ValueError("incident_synthesis_binding_invalid") from exc
                item["alert_id"] = aliases[item.pop("alert_ref")]
            else:
                item["alert_ids"] = [aliases[a] for a in item.pop("alert_refs")]
            items.append(item)
        else:
            expected[key] = value
    if analysis != expected:
        raise ValueError("incident_analysis_index_invalid")


def check_gap(candidate, receipt, state):
    run, parent, diagnosis = (candidate[k] for k in ("run", "stage_step", "diagnosis"))
    execution, use = receipt["execution"], receipt["use"]
    code = execution["error"]["code"]
    if (state not in {"failed", "unknown"} or state != run["state"]
            or any((step["ended_at"] is None) != (state == "unknown") for step in (run, parent))
            or diagnosis["source_run_id"] != run["id"] or diagnosis["tenant_id"] != run["tenant_id"]
            or diagnosis["incident_id"] != run["incident_id"] or diagnosis["state"] != state
            or diagnosis["input_artifact_id"] != run["input_artifact_id"]
            or diagnosis["source_fingerprint"] != candidate["input"]["sha256"]
            or not code or run["stop_reason"] != code or diagnosis["error"]["code"] != code
            or parent["error"]["code"] != code):
        raise ValueError("incident_failure_state_invalid")
    if (execution["finish_reason"] is not None
            or run["delivery_state"] != "none" or receipt["delivery"]["state"] != "none"
            or receipt["retained_units"] or use["material_paths"] or use["dispatch_paths"]
            or receipt["parse"]["truncated"] or receipt["invalid_units"] or use["reasons"] != [code]
            or receipt["missing_units"] != [{"path": "$", "reason_code": code}]
            or receipt["parse"]["reasons"] != [code] or receipt["delivery"]["reasons"] != [code]
            or use["conclusion_available"] or use["adoption_eligible"] or use["comparison_eligible"]):
        raise ValueError("incident_failure_source_invalid")
    return code


def check_capacity_rejection(candidate, receipt, request):
    from .baseline_store import digest, encoded

    code = check_gap(candidate, receipt, "failed")
    execution = receipt["execution"]
    if (candidate["has_call"] is not False or candidate["model_step"] is not None or candidate["response"] is not None
            or execution["call_state"] != "skipped" or execution["request_dispatched"] is not False
            or receipt["parse"]["state"] != "no_response" or code not in MEASURED_CAPACITY_ERRORS
            or request["preflight_error"] != code or request["preflight_passed"] is not False):
        raise ValueError("incident_capacity_receipt_invalid")
    measurement, body = request["token_measurement"], request["body"]
    required, total = measurement["context_required_tokens"], measurement["reserved_total_tokens"]
    limit = candidate["run"]["limits"]["max_tokens"]
    if (measurement["schema_version"] != "socai2.token-measurement.v1"
            or measurement["body_sha256"] != digest(body) or measurement["wire_bytes"] != len(encoded(body))
            or any(type(n) is not int or n < 0 for n in (limit, required, total, measurement["context_tokens"],
                measurement["output_tokens"], measurement["context_input_tokens"], measurement["reserved_input_tokens"]))
            or measurement["output_tokens"] != body["max_tokens"]
            or required != measurement["context_input_tokens"] + body["max_tokens"]
            or total != measurement["reserved_input_tokens"] + body["max_tokens"]
            or measurement["context_fits"] is not (required <= measurement["context_tokens"])
            or total != request["reserved_token_upper_bound"]):
        raise ValueError("incident_capacity_measurement_invalid")
    # I measures exactly once before any model step. The context check runs first.
    if (code == "model_context_capacity_exceeded") != (not measurement["context_fits"]) or (
            measurement["context_fits"] and total <= limit):
        raise ValueError("incident_capacity_reason_invalid")


def check_local_failure(candidate, receipt, original):
    from .baseline_context import reference

    model, response = candidate["model_step"], candidate["response"]
    execution, body = receipt["execution"], response["content_json"]
    state, sent = execution["call_state"], execution["request_dispatched"]
    code = check_gap(candidate, receipt, state)
    if (model["state"] != state or (model["ended_at"] is None) != (state == "unknown")
            or model["error"]["code"] != code or model["error"]["request_dispatched"] is not sent
            or original != response or body["raw"] is not None or "received_analysis" in body or "citation_review" in body
            or response["source_refs"] != [reference("artifact", model["input_artifact_id"], "execution_receipt")]
            or body["validation_error"] != code or body["request_dispatched"] is not sent):
        raise ValueError("incident_failure_source_invalid")
    check_failure_reason(receipt, body, code, sent, state)


def check_failure_reason(receipt, body, code, sent, state):
    details = body.get("transport_error")
    if code == INPUT_CONTRACT_REJECTED:
        if "transport_error" in body:
            raise ValueError("incident_guard_transport_invalid")
        details = {}
    elif not isinstance(details, dict) or not details:
        raise ValueError("incident_transport_error_invalid")
    envelope = ModelCallError(details).envelope_code
    status = details.get("http_status")
    exception = details.get("exception_type")
    # An adapter's ExecutionFailure may carry a status for a local rejection.
    if exception != "ExecutionFailure" and type(status) is int and 100 <= status < 600:
        if sent is not True:
            raise ValueError("incident_http_dispatch_invalid")
    elif exception in {"ConnectTimeout", "PoolTimeout", "ConnectionRefusedError"} and sent is not False:
        raise ValueError("incident_connection_dispatch_invalid")
    if (receipt["parse"]["state"] != ("unusable" if envelope else "no_response")
            or (code == RESPONSE_ENVELOPE_INVALID) != bool(envelope)
            or (envelope and (sent is not True or state != "failed"))
            or (code in {INPUT_CONTRACT_REJECTED, DEADLINE_BEFORE_DISPATCH} and (sent is not False or state != "failed"))):
        raise ValueError("incident_failure_parse_invalid")
