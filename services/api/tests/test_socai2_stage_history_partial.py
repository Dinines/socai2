"""History must distinguish signed material, missing evidence and published results."""
import hashlib
import json
from uuid import UUID, uuid4, uuid5

import pytest
from app.socai2.baseline_store import digest, encoded
from app.socai2.stage_partial_history import VERSION, partial_history


def identity():
    return str(uuid4())


@pytest.fixture
def history():
    rid, tenant, alert, frozen, stage, model, request, original, receipt = [identity() for _ in range(9)]
    run = {"id": rid, "tenant_id": tenant, "alert_id": alert, "input_artifact_id": frozen,
           "kind": "alert_basic", "state": "failed", "delivery_state": "partial"}
    owner = {"run_id": rid, "tenant_id": tenant, "alert_id": alert}

    def artifact(aid, kind, step, body, schema=None):
        return {**owner, "id": aid, "kind": kind, "step_id": step, "schema_version": schema,
                "material_state": "complete", "blob_ref": None, "content_json": body,
                "sha256": digest(body), "size_bytes": len(encoded(body))}

    steps = [{**owner, "id": stage, "kind": "stage", "stage_code": "A", "output_artifact_id": receipt},
             {**owner, "id": model, "kind": "model", "stage_code": "A", "parent_step_id": stage,
              "input_artifact_id": request}]
    value = "示例理由"
    raw = json.dumps({"rationale": value}, ensure_ascii=False)
    token = json.dumps(value, ensure_ascii=False)
    start = raw.index(token)
    req = artifact(request, "model_request", model, {"body": {}})
    src = artifact(original, "source_snapshot", model, {"artifact_role": "model_original_response",
                   "request_artifact_id": request, "raw": {"choices": [{"message": {"content": raw}}]}})
    unit = {"path": "$.rationale", "kind": "field", "value": value, "original_artifact_id": original,
            "original_content_path": "$.raw.choices[0].message.content", "value_span": [start, start + len(token)],
            "value_sha256": hashlib.sha256(token.encode()).hexdigest(), "structure_state": "valid",
            "declared_scope": None, "resolved_refs": [], "quality_issues": []}
    signed = artifact(receipt, "source_snapshot", stage, {
        "type": "stage_delivery", "schema_version": VERSION, "stage": "A", "step_id": stage,
        "run_id": rid, "input_artifact_id": frozen, "delivery": {"state": "partial"},
        "originals": [{"artifact_id": a["id"], "kind": k, "sha256": a["sha256"]}
                      for a, k in ((req, "request"), (src, "response"))],
        "use": {"material_paths": [unit["path"]]}, "retained_units": [unit],
        "missing_units": [{"path": "$.verdict", "reason_code": "missing"}], "invalid_units": [],
    }, VERSION)
    legacy = artifact(identity(), "model_response", model, {"partial_review": {"retained_analysis": {}}})
    return run, steps, [signed, req, src], legacy


@pytest.mark.parametrize("published", [False, True])
def test_signed_unit_is_readable_with_either_stage_output(history, published):
    run, steps, arts, legacy = history
    if published:
        run["state"] = "completed"
        steps[0]["output_artifact_id"] = str(uuid5(UUID(run["id"]), "publication"))
    view = partial_history(run, steps, [*arts, legacy], encoded)
    assert view["available"] and view["artifact_id"] == arts[0]["id"]
    assert view["content"]["retained_units"] == arts[0]["content_json"]["retained_units"]
    assert view["content"]["missing_units"] == arts[0]["content_json"]["missing_units"]


@pytest.mark.parametrize("mismatch", ["receipt_hash", "original_hash", "original_size", "request_absent",
                                     "tenant", "alert", "run", "stage_output", "model_parent", "span", "frozen"])
def test_unverifiable_receipt_cannot_fall_back_to_other_material(history, mismatch):
    run, steps, arts, legacy = history
    receipt, request, original = arts
    if mismatch == "receipt_hash":
        receipt["sha256"] = "0" * 64
    elif mismatch == "original_hash":
        original["sha256"] = "0" * 64
    elif mismatch == "original_size":
        original["size_bytes"] += 1
    elif mismatch == "request_absent":
        arts.remove(request)
    elif mismatch in ("tenant", "alert", "run"):
        original[mismatch + "_id"] = identity()
    elif mismatch == "stage_output":
        steps[0]["output_artifact_id"] = identity()
    elif mismatch == "model_parent":
        steps[1]["parent_step_id"] = identity()
    else:
        body = receipt["content_json"]
        if mismatch == "span":
            body["retained_units"][0]["value_span"][0] += 1
        else:
            body["input_artifact_id"] = identity()
        receipt.update(sha256=digest(body), size_bytes=len(encoded(body)))
    view = partial_history(run, steps, [*arts, legacy], encoded)
    assert not view["available"] and view["reason"] and view["content"] is None


def test_legacy_review_retains_its_original_contract(history):
    run, steps, _, legacy = history
    assert partial_history(run, steps, [legacy], encoded) == {
        "artifact_id": legacy["id"], "available": True, "reason": None, "content": legacy["content_json"]["partial_review"]}
    legacy["material_state"] = "partial"
    assert partial_history(run, steps, [legacy], encoded)["content"] is None


def test_missing_or_ambiguous_signed_receipt_is_unavailable(history):
    run, steps, arts, legacy = history
    wrapper = {**legacy, "id": identity(), "content_json": {"received_analysis": {}, "partial_review": None}}
    assert partial_history(run, steps, [legacy, wrapper], encoded)["reason"] == "stage_delivery_receipt_missing"
    duplicate = {**arts[0], "id": identity()}
    assert partial_history(run, steps, [*arts, duplicate, legacy], encoded)["reason"] == "stage_delivery_ambiguous"
