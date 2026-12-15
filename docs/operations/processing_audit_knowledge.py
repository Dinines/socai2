"""Read visible knowledge citations and their signed fields from frozen Case artifacts."""
import json
from collections import defaultdict

from app.socai2.stage_delivery_source import (
    VERSION,
    decoded_unit,
    response_choices,
    response_content_path,
)
from app.socai2.stage_partial_history import storage_error
from processing_audit_questions import MISSING, at
from read_processing_audit_20261106 import encoded

CITATION_FIELDS = {"source_ids", "evidence_ids", "support_ids", "counter_ids"}


def citation_fields(value, aliases, path="$"):
    if isinstance(value, list):
        for index, item in enumerate(value):
            yield from citation_fields(item, aliases, f"{path}[{index}]")
    elif isinstance(value, dict):
        for key, child in value.items():
            field = f"{path}.{key}"
            if key in CITATION_FIELDS and isinstance(child, list):
                for alias in dict.fromkeys(v for v in child if isinstance(v, str) and v in aliases):
                    yield alias, field
            else:
                yield from citation_fields(child, aliases, field)


def owner(row):
    return row.get("tenant_id"), row.get("case_id"), row.get("run_id")


def payload_of(artifact):
    body = artifact.get("content_json")
    return body.get("payload", body) if isinstance(body, dict) else None


def unique_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON key")
    return obj


def invalid_number(value):
    raise ValueError(value)


def original_for(request, step, response, originals):
    """Prefer the independently saved original. Older steps can own a single response."""
    if (step.get("kind") != "model" or step.get("input_artifact_id") != request["id"]
            or any(step.get(key) != request.get(key) for key in ("run_id", "tenant_id"))):
        return None, "unverified"
    if request.get("sha256") and storage_error(request, encoded):
        return None, "unverified"
    if response and (response["kind"] != "model_response" or response.get("step_id") != step["id"]
                     or owner(response) != owner(request)):
        return None, "unverified"
    payload = payload_of(response or {})
    review = payload.get("citation_review", {}) if isinstance(payload, dict) else {}
    if review is None:
        review = {}
    if not isinstance(review, dict) or review.get("step_id", step["id"]) != step["id"]:
        return None, "unverified"
    expected = review.get("original_response_artifact_id")
    matched = [a for a in originals if owner(a) == owner(request) and a.get("step_id") == step["id"]
               and a["content_json"].get("request_artifact_id") == request["id"]]
    if (len(matched) > 1 or (originals and not matched)
            or (expected and not any(a["id"] == expected for a in matched))
            or review.get("request_artifact_id", request["id"]) != request["id"]):
        return None, "unverified"
    if matched and isinstance(payload, dict) and "raw" in payload and payload["raw"] != matched[0]["content_json"].get("raw"):
        return None, "unverified"
    original = matched[0] if matched else response
    if original and original.get("sha256") and storage_error(original, encoded):
        return None, "unverified"
    return original, "missing"


def read_answer(original):
    body = original.get("content_json") or {}
    if not isinstance(body, dict) or ("payload" in body and not isinstance(body["payload"], dict)):
        return {"state": "unreadable", "original_id": original["id"]}, None
    envelope = body.get("payload", body)
    raw = envelope.get("raw", envelope if "choices" in envelope or envelope.get("object") == "response" else None)
    if raw is None:
        return {"state": "missing", "original_id": original["id"]}, None
    report = {"state": "unreadable", "original_id": original["id"]}
    choices = response_choices(raw) if isinstance(raw, dict) else None
    if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
        return report, None
    message = choices[0].get("message")
    if (not isinstance(message, dict) or message.get("role") not in (None, "assistant")
            or message.get("tool_calls") or message.get("function_call") or message.get("refusal")
            or not isinstance(message.get("content"), str)):
        return report, None
    prefix = "$.payload" if envelope is not body else "$"
    raw_path = prefix + (".raw" if "raw" in envelope else "")
    report["content_path"] = raw_path + response_content_path(raw).removeprefix("$.raw")
    try:
        value = json.loads(message["content"], object_pairs_hook=unique_object, parse_constant=invalid_number)
    except (ValueError, RecursionError):
        return report, None
    if not isinstance(value, dict):
        return report, None
    report["state"] = "parsed"
    return report, value


def signed_fields(request, step, original, report, answer, aliases, receipts):
    """Require this request, original, field and resolved source in the same receipt."""
    matching = []
    parents = {step["id"]}
    if step.get("stage_code") == "C3" and step.get("parent_step_id"):
        parents.add(step["parent_step_id"])
    for row in receipts:
        body = row["content_json"]
        if (owner(row) == owner(request) and row.get("step_id") in parents and row.get("step_id") == body.get("step_id")
                and body.get("run_id") == request["run_id"] and body.get("stage") == step.get("stage_code")
                and (row["step_id"] != step["id"] or body.get("input_artifact_id") == request["id"])):
            matching.append(row)
    if len(matching) != 1 or not report.get("content_path"):
        return None, {}, False
    row, = matching
    body = row["content_json"]
    links = body["originals"]
    originals = {(o.get("kind"), o.get("artifact_id")): o.get("sha256") for o in links if isinstance(o, dict)}
    if (any(storage_error(a, encoded) for a in (request, original, row))
            or len(links) != len(originals)
            or originals.get(("request", request["id"])) != request["sha256"]
            or originals.get(("response", original["id"])) != original["sha256"]):
        return None, {}, False
    states, intact = {}, True
    use, units = body.get("use"), body.get("retained_units")
    allowed = use.get("material_paths") if isinstance(use, dict) else None
    if not isinstance(allowed, list) or not isinstance(units, list):
        return row["id"], {}, False
    for unit in units:
        if not isinstance(unit, dict):
            intact = False
            continue
        if unit.get("original_artifact_id") != original["id"] or unit.get("path") not in allowed:
            continue
        path = unit["path"]
        try:
            if (unit.get("structure_state") != "valid" or not isinstance(path, str)
                    or unit["original_content_path"] != report["content_path"]):
                raise ValueError
            if payload_of(request).get("section_completion") and path.startswith("$.supplement."):
                path = "$" + path.removeprefix("$.supplement")
            value = decoded_unit(original["content_json"], unit["original_content_path"],
                                 unit["value_span"], unit["value_sha256"])
            if encoded(value) != encoded(unit["value"]):
                raise ValueError
            if answer is not None:
                field_value = at(answer, path)
                if field_value is MISSING or encoded(field_value) != encoded(value):
                    raise ValueError
            refs = unit["resolved_refs"]
            if not isinstance(refs, list):
                raise TypeError
            resolved = {ref["source_id"]: ref for ref in refs}
            if len(refs) != len(resolved):
                raise ValueError
        except (KeyError, TypeError, IndexError, ValueError):
            intact = False
            continue
        for alias, field in citation_fields(value, aliases, path):
            ref = resolved.get(alias)
            state = "not_retained"
            if ref is not None:
                matches = (ref.get("ref") == aliases[alias]["ref"]
                           and ref.get("alert_ids") == aliases[alias].get("alert_ids", []))
                state = "retained" if matches else "unverified"
            states[alias, field] = state
    return row["id"], states, intact


def knowledge_outputs(artifacts, steps):
    by_id = {a["id"]: a for a in artifacts}
    by_step = {s["id"]: s for s in steps}
    originals, receipts = defaultdict(list), defaultdict(list)
    knowledge_ids = set()
    for row in artifacts:
        body = row.get("content_json") or {}
        if not isinstance(body, dict):
            continue
        if row["kind"] == "tool_response" and body.get("tool_name") == "knowledge":
            knowledge_ids.add(row["id"])
        if row["kind"] != "source_snapshot":
            continue
        if body.get("type") == "model_original_response":
            originals[row.get("step_id")].append(row)
        if row.get("schema_version") == body.get("schema_version") == VERSION and body.get("type") == "stage_delivery":
            links = body.get("originals")
            for link in links if isinstance(links, list) else []:
                if isinstance(link, dict) and link.get("kind") == "request" and isinstance(link.get("artifact_id"), str):
                    receipts[link.get("artifact_id")].append(row)
    reports = {}
    for request in artifacts:
        if request["kind"] != "model_request":
            continue
        payload = payload_of(request)
        source_map = payload.get("source_map") if isinstance(payload, dict) else None
        if not isinstance(source_map, dict):
            continue
        aliases = {}
        for sid, source in source_map.items():
            ref = source.get("ref") if isinstance(source, dict) else None
            if (isinstance(ref, dict) and isinstance(ref.get("id"), str) and ref["id"] in knowledge_ids
                    and owner(by_id[ref["id"]]) == owner(request)
                    and isinstance(ref.get("source_path"), str) and ref["source_path"].startswith("$.rows.")):
                aliases[sid] = source
        if not aliases:
            continue
        step = by_step.get(request.get("step_id"), {})
        original, state = original_for(request, step, by_id.get(step.get("output_artifact_id")), originals.get(step.get("id"), []))
        if original is None:
            reports[request["id"]] = {"state": state}
            continue
        report, answer = read_answer(original)
        receipt, signed, intact = signed_fields(request, step, original, report, answer, aliases, receipts[request["id"]])
        if receipt:
            report["receipt_id"] = receipt
        citations = defaultdict(list)
        for key in (citation_fields(answer, aliases) if answer is not None else signed):
            alias, path = key
            citations[alias].append({"path": path, "admission": signed.get(key, "not_retained" if intact else "unverified")})
        if answer is None and citations:
            report["state"] = "partial"
        report["citations"] = dict(citations)
        reports[request["id"]] = report
    return reports
