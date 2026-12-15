"""Read a saved A/I partial delivery, in the API or an offline database snapshot."""
import hashlib
from uuid import UUID, uuid5

from .stage_delivery_source import VERSION, decoded_unit


def storage_error(row, encode):
    if row.get("material_state") != "complete" or row.get("blob_ref") is not None or row.get("content_json") is None:
        return "external_or_incomplete_content"
    data = encode(row["content_json"])
    if len(data) != row.get("size_bytes") or hashlib.sha256(data).hexdigest() != row.get("sha256"):
        return "content_integrity_mismatch"
    return None


def partial_view(artifact, content=None, reason=None):
    return {"artifact_id": artifact["id"], "available": reason is None, "reason": reason, "content": content}


def signed_content(run, stage, receipt, steps, originals, encode):
    body = receipt["content_json"]
    stage_step = steps[str(receipt["step_id"])]
    output = str(stage_step["output_artifact_id"])
    published = run["state"] == "completed" and output == str(uuid5(UUID(str(run["id"])), "publication"))
    if (body["type"] != "stage_delivery" or body["schema_version"] != VERSION or body["stage"] != stage
            or body["run_id"] != str(run["id"]) or body["input_artifact_id"] != str(run["input_artifact_id"])
            or body["step_id"] != str(stage_step["id"]) or stage_step["kind"] != "stage"
            or stage_step["stage_code"] != stage or (output != str(receipt["id"]) and not published)):
        raise ValueError("stage_delivery_identity_mismatch")
    if body["delivery"]["state"] in ("complete", "none"):
        return None
    if body["delivery"]["state"] != "partial":
        raise ValueError("stage_delivery_state_invalid")
    sources, requests = {}, set()
    for item in body["originals"]:
        aid = item["artifact_id"]
        row = originals[aid]
        model = steps[str(row["step_id"])]
        if (aid in sources or str(model["parent_step_id"]) != body["step_id"]
                or model["kind"] != "model" or model["stage_code"] != stage
                or storage_error(row, encode) or row["sha256"] != item["sha256"]):
            raise ValueError("stage_delivery_source_invalid")
        if item["kind"] == "request" and row["kind"] == "model_request" and str(model["input_artifact_id"]) == aid:
            requests.add(aid)
        elif (item["kind"] != "response" or row["kind"] != "source_snapshot"
              or row["content_json"].get("artifact_role") != "model_original_response"
              or row["content_json"].get("request_artifact_id") != str(model["input_artifact_id"])):
            raise ValueError("stage_delivery_original_kind_invalid")
        sources[aid] = row["content_json"]
    if not requests or any(sources[aid]["request_artifact_id"] not in requests for aid in sources.keys() - requests):
        raise ValueError("stage_delivery_request_missing")
    paths = set(body["use"]["material_paths"])
    seen, units = set(), []
    for unit in body["retained_units"]:
        path, aid = unit["path"], unit["original_artifact_id"]
        if path in seen or aid in requests or unit["structure_state"] != "valid":
            raise ValueError("stage_delivery_unit_invalid")
        value = decoded_unit(sources[aid], unit["original_content_path"], unit["value_span"], unit["value_sha256"])
        if encode(value) != encode(unit["value"]):
            raise ValueError("stage_delivery_unit_value_mismatch")
        seen.add(path)
        if path in paths:
            units.append(unit)
    if not paths <= seen:
        raise ValueError("stage_delivery_material_path_missing")
    for key in ("missing_units", "invalid_units"):
        if not isinstance(body[key], list) or any(not isinstance(gap["path"], str)
                or not isinstance(gap["reason_code"], str) for gap in body[key]):
            raise ValueError("stage_delivery_gap_invalid")
    return {"source_schema_version": VERSION, "input_artifact_id": body["input_artifact_id"], "retained_units": units,
            "missing_units": body["missing_units"], "invalid_units": body["invalid_units"]}


def partial_history(run, steps, artifacts, encode):
    """Prefer the signed receipt. Legacy reviews have their own original shape."""
    if not run.get("tenant_id"):
        return None
    stage, owner = ("A", "alert_id") if run["kind"] == "alert_basic" else ("I", "incident_id")
    owned = [row for row in artifacts if run.get(owner) is not None and row.get(owner) == run[owner]
             and row.get("tenant_id") == run["tenant_id"] and row.get("run_id") == run["id"]]
    receipts = [row for row in owned if row.get("schema_version") == VERSION and row["kind"] == "source_snapshot"]
    if receipts:
        receipt = receipts[0]
        if len(receipts) != 1:
            return partial_view(receipt, reason="stage_delivery_ambiguous")
        reason = storage_error(receipt, encode)
        if reason:
            return partial_view(receipt, reason=reason)
        try:
            by_step = {str(s["id"]): s for s in steps if s.get("tenant_id") == run["tenant_id"]
                       and s.get("run_id") == run["id"]}
            content = signed_content(run, stage, receipt, by_step, {str(a["id"]): a for a in owned}, encode)
        except (LookupError, ValueError, TypeError, AttributeError):
            return partial_view(receipt, reason="stage_delivery_source_unverifiable")
        return partial_view(receipt, content) if content is not None else None
    reviews = [row for row in owned if row["kind"] == "model_response" and isinstance(row.get("content_json"), dict)]
    reviews.sort(key=lambda row: (str(row.get("captured_at") or ""), str(row["id"])), reverse=True)
    if run.get("delivery_state") == "partial":
        current = next((row for row in reviews if "received_analysis" in row["content_json"]), None)
        if current is not None:
            return partial_view(current, reason="stage_delivery_receipt_missing")
    for row in reviews:
        body = row["content_json"]
        if isinstance(body.get("partial_review"), dict):
            reason = storage_error(row, encode)
            return partial_view(row, None if reason else body["partial_review"], reason)
    return None
