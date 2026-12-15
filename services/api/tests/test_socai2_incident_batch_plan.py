"""Only projection, metering and planning. No real model or external connection."""
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from app.socai2 import incident_batch_plan as plan
from app.socai2 import incident_input_text, incident_model_boundary, runtime_policy
from app.socai2.baseline_store import StoreError, digest, encoded

POLICY = Path(__file__).resolve().parents[3] / "deploy/local-investigation/investigation-policy-case-v1.toml"


class Meter:
    provider = "chat_completions"
    schema_profile = "vllm_grammar_v1"

    def __init__(self, model):
        self.model = model
        self.counts = 0
        self.extra = 0

    async def measure(self, body, stage):
        assert stage == "I"
        self.counts += 1
        total = self.extra + body["max_tokens"] + 2000
        return {"body_sha256": digest(body), "context_fits": True,
                "reserved_total_tokens": total, "context_required_tokens": total}


@pytest.fixture
def run(monkeypatch):
    policy = runtime_policy.load_policy(POLICY)
    monkeypatch.setattr(runtime_policy, "active_policy", lambda: policy)
    monkeypatch.setattr(plan, "active_policy", lambda: policy)
    now = datetime.now(UTC)
    return {"now": now, "gateway": Meter(policy.model.alias), "steps": [],
            "limits": policy.incident_diagnosis.limits(now, policy.identity)}


def view(count, length, *, repeated=False):
    data = {"members": [], "items": [], "raw_alert_envelopes": []}
    source_map = {}
    for i in range(count):
        aid = str(uuid4())
        data["members"].append({"alert_id": aid, "stored_material_state": "complete",
                                "triage_freshness": "current", "triage_eligible": True})
        for kind, path, role, value in [
            ("alert_material", "$.ocsf_json.activity_id", "observation", 0 if i + 1 == count else 1),
            ("artifact", f"$.members.{i}.triage", "prior_analysis",
             {"rationale": "归档" * length + ("" if repeated else str(i))}),
        ]:
            sid = f"S{len(source_map) + 1}"
            ref = {"type": kind, "id": str(uuid4()), "role": role, "source_path": path}
            source_map[sid] = {"alert_ids": [aid], "ref": ref, "visible_value_sha256": digest(value)}
            data["items"].append({"id": sid, "alert_ids": [aid], "field": path, "role": role, "value": value})
    prepared = incident_input_text.prepare(data, source_map, plan.active_policy().incident_io.config)
    prepared["boundary"] = {"member_aliases": prepared["member_aliases"]}
    return prepared


@pytest.mark.asyncio
async def test_whole_members_preserve_scopes_and_rare_result(run):
    frozen = view(40, 900)
    before = digest(frozen)
    messages = [{"role": "user", "content": frozen["user"]}]
    reason = plan.message_capacity(messages, frozen["source_map"])
    assert reason == "incident_message_too_large"
    result = await plan.plan_incident(frozen, reason=reason, **run)
    assert result["reason"] is None and len(result["parts"]) >= 2
    assert result["reserve"]["model_calls"] == 1 + len(result["parts"])
    assert result["reserve"]["reserved_tokens"] <= run["limits"].max_tokens
    assert digest(frozen) == before
    scope, citations = [], set()
    for part, receipt in zip(result["parts"], result["receipt"]["parts"], strict=True):
        projection = part["prepared"]
        scope.extend(projection["member_aliases"])
        assert not citations.intersection(projection["source_map"])
        citations.update(projection["source_map"])
        assert plan.message_capacity(part["body"]["messages"], projection["source_map"]) is None
        positions = [index for row in receipt["record_layout"] for index in row]
        assert sorted(positions) == list(range(len(projection["records"])))
        for pos in positions:
            original = frozen["records"][receipt["record_indices"][pos]]
            assert encoded(projection["records"][pos]["value"]) == encoded(original["value"])
            assert receipt["record_sources"][pos] == original["source_ids"]
            assert original["rendered_text"] in projection["user"]
    assert scope == list(frozen["member_aliases"])
    assert citations == set(frozen["source_map"])
    assert result["context"]["fields"][list(frozen["member_aliases"].values())[-1]][0]["value"] == 0
    assert plan.step_seconds(result, 1, 300) <= 300 / result["reserve"]["model_calls"]


def test_shared_record_only_displays_this_parts_references(run):
    prepared = view(3, 5, repeated=True)
    aliases = list(prepared["member_aliases"].values())
    # An exact historical row has a distinct receipt ID for each owner.
    first, second = prepared["records"][0], prepared["records"][2]
    first["history"] = "H1"
    first["header"] = (tuple(aliases[:2]), first["header"][1])
    first["source_ids"] += second["source_ids"]
    first["source_paths"] += second["source_paths"]
    prepared["records"].remove(second)
    part = plan.project_part(prepared, aliases[1:], task="核查成员", citable={"S3", "S5"})
    assert "S1" not in part["source_map"] and "S1" not in part["user"]
    assert "S3" in part["source_map"] and "[S3]" in part["user"]


def test_only_capacity_allows_partition(monkeypatch, run):
    with pytest.raises(StoreError, match="incident_model_view_unavailable"):
        plan.message_capacity([{"role": "user", "content": "原件"}], {})
    monkeypatch.setattr(incident_model_boundary, "classify_message", lambda text: "blocked" if "末条" in text else None)
    with pytest.raises(StoreError, match="incident_model_view_unavailable"):
        plan.message_capacity([{"role": "user", "content": "材料" * 40000 + "末条"}], {"S1": {}})
    monkeypatch.setattr(incident_model_boundary, "draft_limit", lambda: 1)
    assert plan.message_capacity([{"role": "user", "content": "原件"}], {"S1": {}}) == "incident_required_input_view_size"


@pytest.mark.asyncio
async def test_admission_includes_synthesis_prior_usage_and_deadline(run):
    src = view(3, 5)
    assert plan.message_capacity([{"role": "user", "content": src["user"]}], src["source_map"]) is None
    assert (await plan.plan_incident(src, reason=None, **run))["reason"] == "incident_batch_capacity_reason_required"
    old = run["limits"]
    for update, expected in [
        ({"max_model_calls": 2}, "incident_batch_call_budget_insufficient"),
        ({"deadline_at": run["now"] + timedelta(seconds=1)}, "deadline_reached"),
        ({"max_tokens": 32000}, "model_token_budget_insufficient"),
    ]:
        run["limits"] = old.model_copy(update=update)
        refused = await plan.plan_incident(src, reason="model_context_capacity_exceeded", **run)
        assert refused["reason"] == expected and refused["receipt"]["mode"] == "not_sent"
    run["limits"] = old
    run["steps"] = [{"kind": "model", "state": "completed", "usage": {}, "error": None}]
    unavailable = await plan.plan_incident(src, reason="model_context_capacity_exceeded", **run)
    assert unavailable["reason"] == "prior_model_usage_unknown"
    run["steps"][0]["reserved_tokens"] = 100000
    result = await plan.plan_incident(src, reason="model_context_capacity_exceeded", **run)
    assert result["reason"] == "model_token_budget_insufficient"


@pytest.mark.asyncio
async def test_measurement_rechecked_before_issuing_call(run):
    result = await plan.plan_incident(view(3, 6), reason="model_context_capacity_exceeded", **run)
    assert result["reason"] is None
    wire = result["parts"][0]["body"]
    _, reason = await plan.recheck_step(result, 1, wire, **run)
    assert reason is None
    _, reason = await plan.recheck_step(result, 1, {**wire, "temperature": 1}, **run)
    assert reason == "incident_batch_request_changed"
    run["gateway"].extra = 1
    _, reason = await plan.recheck_step(result, 1, wire, **run)
    assert reason == "incident_batch_reservation_exceeded"
    result = await plan.plan_incident(view(2, 35000), reason="incident_message_too_large", **run)
    assert result["reason"] == "incident_batch_member_too_large"
