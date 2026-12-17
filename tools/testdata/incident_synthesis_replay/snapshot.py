"""Resolve only the artifacts bound to the selected incident run and its steps."""
import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid5

from app.socai2.baseline_store import digest, encoded
from app.socai2.incident_diagnosis_executor import VERSION, usage
from app.socai2.incident_inputs import BATCH_STAGE, PLAN_SCHEMA
from app.socai2.runtime_policy import active_policy

from .runtime import ReplayError


def require(condition, code):
    if not condition:
        raise ReplayError(code)


def unique(rows, code):
    index = {row["id"]: row for row in rows}
    require(len(index) == len(rows), code)
    return index


@dataclass
class Frozen:
    run: dict
    source: dict
    started: datetime
    plan_id: str
    baseline: dict
    steps: list
    artifacts: dict

    def document(self, key, kind, *, step=None, version=None):
        row = self.artifacts.get(key)
        require(row and row["run_id"] == self.run["id"] and row["incident_id"] == self.run["incident_id"]
                and row["tenant_id"] == self.run["tenant_id"] and row["kind"] == kind
                and row["step_id"] == step and row["material_state"] == "complete",
                "artifact_binding_invalid")
        value = row["content_json"]
        require(isinstance(value, dict) and row["sha256"] == digest(value)
                and row["size_bytes"] == len(encoded(value)), "artifact_digest_invalid")
        if version:
            require(row["schema_version"] == value["schema_version"] == version, "artifact_version_mismatch")
        return value

    def request(self, step, index, phase):
        request = self.document(step["input_artifact_id"], "model_request", step=step["id"], version=VERSION)
        batch = request["batch"]
        require(batch["plan_id"] == self.plan_id and batch["index"] == index and batch["phase"] == phase
                and step["provider"] == request["provider"] and step["name"] == "incident_batch_" + phase,
                "request_order_mismatch")
        require(request["token_measurement"]["body_sha256"] == digest(request["body"])
                and request["preflight_passed"] is True and not request["preflight_error"],
                "request_not_admitted")
        return request

    def signed(self, step, request):
        """Never treat a saved raw provider response as a locally validated answer."""
        require(step["state"] == "completed" and step["ended_at"] and step["error"] is None,
                "step_not_completed")
        signed = self.document(step["output_artifact_id"], "model_response", step=step["id"], version=VERSION)
        reference = signed if request["batch"]["phase"] == "part" else signed["citation_review"]
        original_id = reference["original_response_artifact_id"]
        original = self.document(original_id, "source_snapshot", step=step["id"], version=VERSION)
        require(original["artifact_role"] == "model_original_response"
                and original["request_artifact_id"] == step["input_artifact_id"]
                and original["attempt"] == request["batch"]["index"]
                and digest(original["raw"]) == digest(signed["raw"])
                and not signed["validation_error"], "response_binding_invalid")
        recorded = original["usage"]
        require(recorded == signed["usage"] == step["usage"] == usage(original["raw"])
                and recorded["usage_state"] == "reported"
                and recorded["total_tokens"] <= request["reserved_token_upper_bound"], "usage_mismatch")
        return UUID(original_id), signed


def verify_materials(source, data, run):
    members = source["members"]
    ids = [m["alert"]["id"] for m in members]
    selection = source["input_selection"]
    require(len(set(ids)) == len(ids) == selection["selected_count"]
            and sorted(ids) == sorted(selection["selected_alert_ids"]), "selection_mismatch")
    materials = unique(data["AlertMaterials"], "duplicate_material")
    memberships = unique(data["IncidentAlerts"], "duplicate_membership")
    for member in members:
        alert, link, material = member["alert"], member["membership"], member["material"]
        require(material and link["incident_id"] == run["incident_id"]
                and link["tenant_id"] == alert["tenant_id"] == material["tenant_id"] == run["tenant_id"]
                and link["alert_id"] == material["alert_id"] == alert["id"], "member_scope_mismatch")
        # The DB export and the JSONB snapshot serialize timestamps differently.
        for record, rows, clock in ((material, materials, "received_at"), (link, memberships, "linked_at")):
            row = rows.get(record["id"])
            require(row and record.keys() == row.keys()
                    and datetime.fromisoformat(row[clock]) == datetime.fromisoformat(record[clock])
                    and all(digest(row[k]) == digest(v) for k, v in record.items() if k != clock),
                    "material_version_mismatch")


def read_frozen(profile):
    raw = profile["snapshot_file"].read_bytes()
    require(hashlib.sha256(raw).hexdigest() == profile["snapshot_sha256"], "snapshot_digest_mismatch")
    data = json.loads(raw)
    selected = [r for r in data["Runs"] if r["id"] == profile["run_id"]]
    require(len(selected) == 1, "run_not_unique")
    run = selected[0]
    require(run["tenant_id"] == profile["tenant_id"] and run["kind"] == "incident_diagnosis"
            and run["incident_id"] and run["executor_version"] == VERSION, "run_scope_invalid")
    rid = UUID(run["id"])
    steps = sorted((s for s in data["RunSteps"] if s["run_id"] == str(rid)), key=lambda s: s["seq"])
    unique(steps, "duplicate_step")
    plan_id = str(uuid5(rid, PLAN_SCHEMA))
    require(steps and steps[0]["name"] == BATCH_STAGE and steps[0]["kind"] == "stage"
            and steps[0]["input_artifact_id"] == plan_id, "plan_binding_invalid")
    for seq, step in enumerate(steps, 1):
        require(step["tenant_id"] == run["tenant_id"] and step["seq"] == seq
                and step["stage_code"] == "I" and step["implementation_version"] == VERSION
                and (seq == 1 or step["kind"] == "model" and step["parent_step_id"] == steps[0]["id"]),
                "step_binding_invalid")
    artifacts = unique([a for a in data["Artifacts"] if a["run_id"] == str(rid)], "duplicate_artifact")
    frozen = Frozen(run, {}, datetime.fromisoformat(run["started_at"]), plan_id, {}, steps[1:], artifacts)
    policy = active_policy()
    saved_policy = frozen.document(str(uuid5(rid, "runtime-policy")), "source_snapshot")
    limits = policy.incident_diagnosis.limits(frozen.started, policy.identity)
    require(digest(saved_policy) == digest(policy.snapshot())
            and run["limits"] == limits.model_dump(mode="json"), "policy_mismatch")
    frozen.source = frozen.document(run["input_artifact_id"], "input_snapshot")
    parent = frozen.source["parent"]
    require(frozen.source["kind"] == run["kind"] and parent["id"] == run["incident_id"]
            and parent["tenant_id"] == run["tenant_id"], "input_binding_invalid")
    verify_materials(frozen.source, data, run)
    saved = frozen.document(plan_id, "source_snapshot", step=steps[0]["id"], version=PLAN_SCHEMA)
    require(saved["run_id"] == run["id"] and saved["input_artifact_id"] == run["input_artifact_id"]
            and saved["mode"] == "batched" and not saved["reason"] and saved["plan"], "plan_not_accepted")
    count = len(saved["plan"]["parts"])
    require(count >= 2 and len(frozen.steps) in {count, count + 1}, "incomplete_steps")
    requests = {a["id"] for a in artifacts.values() if a["kind"] == "model_request"}
    require(requests == {s["input_artifact_id"] for s in frozen.steps}, "unbound_request")
    frozen.baseline = saved
    return frozen
