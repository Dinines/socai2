"""Verify I model receipts and measured preflight refusals before Case uses them."""
from uuid import UUID, uuid5

from .incident_inputs import MEASURED_CAPACITY_ERRORS
from .model_errors import (
    DEADLINE_BEFORE_DISPATCH,
    INPUT_CONTRACT_REJECTED,
    RESPONSE_ENVELOPE_INVALID,
    ModelCallError,
)
from .runtime_policy import DIRECT_SYNTHESIS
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
    member_index = check_index(receipt, prepared, body["received_analysis"], response=body)
    if member_index is not None and available and "received_analysis_bytes" not in body["scope_metrics"]:
        raise ValueError("incident_synthesis_metrics_invalid")
    return body["received_analysis"], prepared["source_map"], member_index


def _check_unit_sources(unit, names, source_ids, aliases, sources):
    """Match the exact signed reference order, including any opposing sources."""
    if not names or len(set(names)) != len(names) or unit["declared_scope"] != {"alert_refs": names}:
        raise ValueError("incident_synthesis_binding_invalid")
    refs, owners = [], set()
    for sid in source_ids:
        source = sources[sid]
        if len(source["alert_ids"]) != 1:
            raise ValueError("incident_synthesis_source_invalid")
        owners.update(source["alert_ids"])
        refs.append({"source_id": sid, "alert_ids": source["alert_ids"], "ref": source["ref"]})
    if (len(set(source_ids)) != len(source_ids) or owners != {aliases[a] for a in names}
            or unit["resolved_refs"] != refs):
        raise ValueError("incident_synthesis_source_invalid")


def _material_paths(units, sources, *, expanded=None):
    """Recheck excluded risk opinions against the bound aliases before replay."""
    from . import severity_opinion

    paths = []
    for unit in units:
        if unit["kind"] == "member_texts":
            continue
        if unit["path"] == severity_opinion.PATH:
            value = (expanded or {}).get(unit["path"], unit["value"])
            if severity_opinion.raise_rejection(unit, sources=sources, chosen=value["source_refs"]):
                continue
        paths.append(unit["path"])
    return paths


def _template_index(receipt, review, aliases, sources, *, scoped):
    """Text is traceable, but only its signed member can supply evidence."""
    from .ai_stage_delivery import template_members

    units, use = receipt["retained_units"], receipt["use"]
    material = _material_paths(units, sources)
    if use["material_paths"] != material or use["dispatch_paths"]:
        raise ValueError("incident_synthesis_material_invalid")
    if not units and not use["conclusion_available"]:
        return {}  # A rejected synthesis has no member index.
    if set(review["rows"]) != set(aliases):
        raise ValueError("incident_synthesis_binding_invalid")
    expanded = template_members(units, review)
    for unit in units:
        if unit["kind"] == "member_texts":
            if unit["resolved_refs"] or unit["declared_scope"] is not None:
                raise ValueError("incident_synthesis_material_invalid")
        elif unit["kind"] == "members":
            member = expanded[unit["path"]]
            _check_unit_sources(unit, [member["alert_ref"]], member["source_ids"], aliases, sources)
        elif scoped and unit["kind"] != "empty_array" and unit["path"].startswith(("$.findings[", "$.open_questions[")):
            key = unit["path"][2:].split("[", 1)[0]
            if unit["kind"] != key:
                raise ValueError("incident_synthesis_binding_invalid")
            item = unit["value"]
            if not item["source_ids"]:
                raise ValueError("incident_synthesis_source_invalid")
            opposing = item["counterevidence_ids"] if key == "findings" else []
            _check_unit_sources(unit, item["alert_refs"], item["source_ids"] + opposing, aliases, sources)
    return expanded


def _rescan_direct(payload, units):
    """A matching digest alone does not prove a path points to that actual occurrence."""
    from hashlib import sha256

    from .ai_stage_delivery import selection
    from .closed_json_units import read_units
    from .stage_delivery_source import response_choices, response_content_path

    choices = response_choices(payload)
    if not isinstance(choices, list) or len(choices) != 1 or choices[0]["finish_reason"] != "stop":
        raise ValueError("incident_synthesis_original_invalid")
    content = choices[0]["message"]["content"]
    path = response_content_path(payload)
    selected = selection("I")
    selected["fields"] = (*selected["fields"], ("severity_opinion",), ("business_verdict",))
    scanned = read_units(content, **selected)
    if (scanned["parse_state"] != "complete_json" or scanned["invalid_units"] or scanned["missing_units"]
            or len(scanned["units"]) != len(units)):
        raise ValueError("incident_synthesis_original_invalid")
    for actual, unit in zip(scanned["units"], units, strict=True):
        start, end = actual["value_span"]
        if (unit["original_content_path"] != path or any(unit[key] != value for key, value in actual.items())
                or unit["value_sha256"] != sha256(content[start:end].encode()).hexdigest()):
            raise ValueError("incident_synthesis_original_invalid")
    return content


def _direct_index(receipt, review, aliases, sources, response, analysis):
    """Return the verified original and positive references for each individual projection."""
    from .baseline_store import encoded
    from .incident_member_scopes import decode_answer, resolve_member_scopes
    from .incident_synthesis_refs import reference_units

    units, use = receipt["retained_units"], receipt["use"]
    if use["dispatch_paths"] or (not use["conclusion_available"] and use["material_paths"]):
        raise ValueError("incident_synthesis_material_invalid")
    if not use["conclusion_available"]:
        if units or analysis or response.get("validated_members"):
            raise ValueError("incident_synthesis_material_invalid")
        return {}  # Never rebuild usable material from a rejected original.
    if (not units or receipt["delivery"]["state"] != "complete"
            or review["member_aliases"] != {aid: a for a, aid in aliases.items()}):
        raise ValueError("incident_synthesis_binding_invalid")
    body = decode_answer(_rescan_direct(response["raw"], units))
    scopes = resolve_member_scopes(body, review, sources)
    body = scopes.expanded
    referenced = reference_units(body) if "synthesis_prompt_version" in review else {}
    if use["material_paths"] != _material_paths(units, sources, expanded=referenced):
        raise ValueError("incident_synthesis_material_invalid")
    metrics = response["scope_metrics"]
    if (metrics["answer_bytes"] != scopes.answer_bytes or metrics["projection_bytes"] != scopes.projection_bytes
            or metrics["max_answer_bytes"] != review["max_answer_bytes"]
            or metrics["max_projection_bytes"] != review["max_projection_bytes"]
            or ("received_analysis_bytes" in metrics and metrics["received_analysis_bytes"] != len(encoded(analysis)))):
        raise ValueError("incident_synthesis_metrics_invalid")
    index = {}
    for unit in units:
        path, raw = unit["path"], unit["value"]
        raw = referenced.get(path, raw)
        if path in scopes.bindings:
            members = scopes.bindings[path]
            names = [m["alert_ref"] for m in members]
            ids = [sid for m in members for sid in m["source_ids"]] + raw.get("counterevidence_ids", [])
            _check_unit_sources(unit, names, ids, aliases, sources)
            resolved = {r["source_id"]: r for r in unit["resolved_refs"]}
            for member in members:
                aid = aliases[member["alert_ref"]]
                index[aid] = (path, [resolved[sid] for sid in member["source_ids"]])
        elif unit["kind"] in {"findings", "open_questions"}:
            if not raw["source_ids"]:
                raise ValueError("incident_synthesis_source_invalid")
            ids = raw["source_ids"] + raw.get("counterevidence_ids", [])
            _check_unit_sources(unit, raw["alert_refs"], ids, aliases, sources)
        else:
            ids = (raw if path == "$.diagnosis.source_ids" else
                   raw["source_refs"] if path == "$.severity_opinion" else [])
            refs = [{"source_id": sid, "alert_ids": sources[sid]["alert_ids"], "ref": sources[sid]["ref"]}
                    for sid in ids]
            if unit["declared_scope"] is not None or unit["resolved_refs"] != refs:
                raise ValueError("incident_synthesis_source_invalid")
    if "$.severity_opinion" not in use["material_paths"]:
        body.pop("severity_opinion", None)
    body["members"] = [dict(m) for m in scopes.members]
    for member in body["members"]:
        member["alert_id"] = aliases[member.pop("alert_ref")]
    for key in ("findings", "open_questions"):
        for item in body[key]:
            item["alert_ids"] = [aliases[name] for name in item.pop("alert_refs")]
    if body != analysis or response["validated_members"] != body["members"] or set(index) != set(aliases.values()):
        raise ValueError("incident_analysis_index_invalid")
    return index


def check_index(receipt, request, analysis, *, response=None):
    """Restore only explicitly bound wire keys and original member identities."""
    members = request["incident_boundary"]["member_aliases"]
    if not isinstance(members, dict) or len(set(members.values())) != len(members):
        raise ValueError("incident_member_aliases_invalid")
    batch = request.get("batch") or {}
    review = batch.get("review") or {}
    aliases = {alias: aid for aid, alias in members.items()}
    compact = "synthesis_protocol" in review or "synthesis_protocol" in (response or {})
    expanded = None
    if compact:
        from .baseline_store import StoreError
        from .incident_batch_synthesis import (
            MEMBER_KEYS,
            SCOPED_SYNTHESIS,
            TEMPLATE_KEYS,
            TEMPLATE_PROTOCOLS,
            check_synthesis_wire,
            expand_member,
            synthesis_protocol,
        )

        if batch.get("phase") != "synthesis" or batch.get("member_aliases") != members:
            raise ValueError("incident_synthesis_binding_invalid")
        try:
            check_synthesis_wire(request["body"], review, response)
            protocol = synthesis_protocol(review)
            if protocol == DIRECT_SYNTHESIS:
                return _direct_index(receipt, review, aliases, request["source_map"], response, analysis)
            template = protocol in TEMPLATE_PROTOCOLS
            if review.get("member_keys") != (TEMPLATE_KEYS if template else MEMBER_KEYS):
                raise ValueError("incident_synthesis_binding_invalid")
            if template:
                expanded = _template_index(receipt, review, aliases, request["source_map"],
                                           scoped=protocol == SCOPED_SYNTHESIS)
        except (StoreError, KeyError, TypeError) as exc:
            raise ValueError("incident_synthesis_binding_invalid") from exc
    expected = {}
    # A structurally signed unit can still have a rejected citation. Rebuild
    # only the admitted analysis, matching the material projection below.
    allowed = set(receipt["use"]["material_paths"])
    for unit in receipt["retained_units"]:
        if unit["path"] not in allowed:
            continue
        key = unit["path"][2:].split("[", 1)[0]
        value = unit["value"]
        if key == "member_texts":
            if expanded is None:
                raise ValueError("incident_synthesis_binding_invalid")
            continue
        if key.startswith("diagnosis."):
            expected.setdefault("diagnosis", {})[key.split(".", 1)[1]] = value
        elif key in {"members", "findings", "open_questions"}:
            items = expected.setdefault(key, [])
            if unit["kind"] == "empty_array":
                continue
            item = dict(value)
            if key == "members":
                if expanded is not None:
                    item = expanded[unit["path"]]
                elif compact:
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
