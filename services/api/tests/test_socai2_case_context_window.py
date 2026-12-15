"""Local Case window. Real admission paths, controlled counts, no generation."""
import hashlib
import json
from datetime import UTC, datetime
from uuid import uuid4

import httpx
import pytest
import test_socai2_case_followup_boundary as final
import test_socai2_case_model_boundary as initial
import tomllib
from app.socai2 import case_group_plan as plan
from app.socai2 import case_group_synthesis as groups
from app.socai2 import investigation_answer_gateway as answers
from app.socai2.analysis_case_executor import CaseTaskExecutor
from app.socai2.analysis_incident_executor import (
    IncidentTaskExecutor,
    IncidentTaskPolicy,
)
from app.socai2.baseline_analysis import budget_reason
from app.socai2.baseline_capacity import final_reservation, final_wire_reason
from app.socai2.baseline_reasoning import reasoning_body
from app.socai2.baseline_store import StoreError, digest, encoded
from app.socai2.case_execution_input import CaseExecutionPolicy
from app.socai2.case_final_preflight import C6Preflight, preflight_final
from app.socai2.runtime_policy import ModelPolicy, active_policy, load_policy
from app.socai2.token_budget import BackendTokenMeter, context_admission

EXAMPLE = initial.POLICY.with_name("case-context-80k.example.toml")
sample = initial.sample


@pytest.fixture
def configured(tmp_path, monkeypatch):
    text = initial.POLICY.read_text()
    override = tomllib.loads(EXAMPLE.read_text())
    assert override == {"model": {"case_context_tokens": 81920}}
    assert "case_context_tokens" not in tomllib.loads(text)["model"]
    path = tmp_path / "selected.toml"
    path.write_text(text.replace("[model]", EXAMPLE.read_text(), 1))
    monkeypatch.setenv("SOCAI2_INVESTIGATION_POLICY", str(path))
    active_policy.cache_clear()
    try:
        yield active_policy()
    finally:
        active_policy.cache_clear()


def test_frozen_capacity_and_policy_roundtrip(configured, tmp_path):
    old = load_policy(initial.POLICY)
    assert old.model.case_context_tokens is None
    assert old.model.serving_context_tokens == old.model.context_for("C6") == 65536
    assert old.identity != configured.identity
    assert old.snapshot()["toml_text"].encode() == initial.POLICY.read_bytes()
    assert old.case == configured.case
    assert old.model.output_tokens == configured.model.output_tokens
    assert old.model.max_prepared_bytes == configured.model.max_prepared_bytes
    case = CaseTaskExecutor(None, CaseExecutionPolicy(1, 1, 1), None, 1, None,
                            incident_policy=IncidentTaskPolicy(1, 1))
    incident = IncidentTaskExecutor(None, None, case.incident_policy)
    reservation = final_reservation(None, None)
    path = tmp_path / "saved.json"
    path.write_bytes(encoded([old.snapshot(), configured.snapshot(), case.capacity_profile(),
                              incident.capacity_profile(), reservation]))
    old_saved, current, capacity, incident_capacity, minimum = json.loads(path.read_bytes())
    for snapshot, policy in ((old_saved, old), (current, configured)):
        profile = tmp_path / "readback.toml"
        profile.write_text(snapshot["toml_text"])
        assert snapshot["sha256"] == hashlib.sha256(profile.read_bytes()).hexdigest()
        assert load_policy(profile).snapshot() == policy.snapshot()
    assert "case_context_tokens" not in tomllib.loads(old_saved["toml_text"])["model"]
    assert incident_capacity["context_tokens"] == 65536
    assert capacity["context_tokens"] == minimum["context_tokens"] == 81920
    assert (capacity["max_total_tokens"], configured.case.max_model_calls,
            configured.case.deadline_seconds) == (393216, 6, 1500)
    assert (minimum["input_tokens_per_call"], minimum["output_tokens"], minimum["margin_tokens"],
            minimum["model_calls"], minimum["reserved_tokens"], minimum["seconds"]) == (
                48128, 16384, 1024, 2, 131072, 300)


@pytest.mark.parametrize("invalid", [None, True, -1, 0, 81920.0, "81920", 65535])
def test_invalid_case_window(invalid):
    model = tomllib.loads(initial.POLICY.read_text())["model"]
    with pytest.raises(ValueError, match="model_policy_(capacity|final_reservation)_invalid"):
        ModelPolicy.parse({**model, "case_context_tokens": invalid})


def test_stage_output_and_service_max():
    model = tomllib.loads(initial.POLICY.read_text())["model"]
    policy = ModelPolicy.parse({**model, "context_tokens": 98304, "case_context_tokens": 81920})
    assert policy.serving_context_tokens == 98304 and policy.context_for("Deep") == 81920
    model["output_tokens"]["Deep"] = 81920 - model["tokenizer"]["safety_tokens"]
    with pytest.raises(ValueError, match="model_policy_outputs_invalid"):
        ModelPolicy.parse({**model, "context_tokens": 98304, "case_context_tokens": 81920})


class Meter:
    """Only the two tokenization counts are controlled. Charge the complete envelope."""

    def __init__(self, *required):
        policy = active_policy().model
        self.provider, self.schema_profile = policy.protocol, policy.schema_profile
        self.model = policy.alias
        self.required, self.measurements = iter(required), []

    async def configure(self, *_):
        return True

    async def measure(self, wire, stage):
        model = active_policy().model
        base = context_admission(model, wire, stage, 0, 1)["context_required_tokens"]
        counts = iter((next(self.required) - base, 1))

        def count(request):
            assert json.loads(request.content)["model"] == model.tokenizer["served_model"]
            return httpx.Response(200, json={"count": next(counts), "max_model_len": 81920})

        result = await BackendTokenMeter(model, transport=httpx.MockTransport(count)).measure(wire, stage)
        self.measurements.append(result)
        return result


def _body(gateway, stage):
    schema = {"type": "json_schema", "json_schema": {"name": "answer", "strict": True,
                                                      "schema": {"type": "object"}}}
    return reasoning_body(gateway, stage, [{"role": "user", "content": "?"}], schema)


@pytest.mark.parametrize("required", [65536, 65537, 81920, 81921])
@pytest.mark.parametrize("stage", ["A", "I", "C3", "Deep", "C6"])
async def test_stage_windows(configured, stage, required):
    gateway = Meter(required)
    body = _body(gateway, stage)
    measured = await gateway.measure(body, stage)
    window = 65536 if stage in {"A", "I"} else 81920
    assert measured["context_tokens"] == window
    assert measured["context_required_tokens"] == required
    assert measured["context_fits"] is (required <= window)
    assert measured["reserved_total_tokens"] == required + 1
    assert measured["body_sha256"] == digest(body)


@pytest.mark.parametrize("bad", [None, True, 81920.0, 65536, 81921])
@pytest.mark.parametrize("which", [0, 1])
async def test_each_physical_response_must_match(configured, bad, which):
    caps = [81920, 81920]
    caps[which] = bad

    def count(_):
        capacity = caps.pop(0)
        return httpx.Response(200, json={"count": 1, **({} if capacity is None else {"max_model_len": capacity})})

    meter = BackendTokenMeter(configured.model, transport=httpx.MockTransport(count))
    with pytest.raises(StoreError, match="token_meter_capacity_or_response_mismatch"):
        await meter.measure(_body(Meter(), "I"), "I")
    assert len(caps) == 1 - which


async def test_question_and_wire_protections(configured):
    now = datetime.now(UTC)
    messages = [{"role": "system", "content": "?"}, {"role": "user", "content": "?"}]
    args = (messages, {"type": "object"}, now)
    _, request = await answers.prepare_call(None, None, Meter(81920), *args)
    m = request["measurement"]
    assert m["context_tokens"] == m["context_required_tokens"] == 81920
    for invalid in (None, 81920.0, 65536):
        stale = {**m, "context_tokens": invalid}
        if invalid is None:
            del stale["context_tokens"]
        with pytest.raises(StoreError, match="token_measurement_invalid"):
            answers._check_measurement(stale, request["wire"], m["wire_bytes"], configured.model)
    with pytest.raises(StoreError, match="model_context_capacity_exceeded"):
        await answers.prepare_call(None, None, Meter(81921), *args)
    with pytest.raises(StoreError, match="model_token_budget_insufficient"):
        limits = configured.case.limits(now, configured.identity).model_copy(update={"max_tokens": 81920})
        await answers.prepare_call(None, None, Meter(81920), *args, limits=limits)
    messages[-1]["content"] = "a" * (plan._MAX_MESSAGE_CHARS + 1)
    assert not plan.check_wire({"messages": messages}, "C6")
    assert not plan.check_wire({"messages": messages[:1]}, "C3", extra=configured.model.max_prepared_bytes)


async def test_envelope_and_origin_still_checked(configured):
    meter = Meter(81920, 81921)
    body = {**_body(meter, "C6"), "stream": True, "stream_options": {"include_usage": True}}
    for required in (81920, 81921):
        measured = await meter.measure(body, "C6")
        assert measured["context_required_tokens"] == measured["reserved_total_tokens"] == required
        assert measured["context_fits"] is (required == 81920)
    with pytest.raises(StoreError, match="token_meter_model_profile_mismatch"):
        await BackendTokenMeter(configured.model).measure({**body, "model": None}, "C6")
    with pytest.raises(StoreError, match="token_meter_output_profile_mismatch"):
        await BackendTokenMeter(configured.model).measure({**body, "max_tokens": body["max_tokens"] + 1}, "C6")
    meter.schema_profile = "standard"
    with pytest.raises(StoreError, match="token_meter_protocol_profile_mismatch"):
        await answers.prepare_call(None, None, meter, [], {}, datetime.now(UTC))


def _prepared(sample, stage):
    context, base, prior = final.fixture(sample)
    ledger = base["input_ledger"]
    aliases = base["case_boundary"]["member_aliases"]
    activity = ledger["activity_projection"] = {"fingerprint": digest(aliases), "members": {
        aid: {"partition": None, "object_key": None, "event_time": None,
              "material_id": (member.get("material") or {}).get("id"),
              "revision": (member.get("material") or {}).get("revision") or 1}
        for aid, member in sample["context"]["alerts"].items()}}
    comparison = {"state": "initial", "result_id": None}
    if stage == "C3":
        messages, _ = initial.boundary.messages(base, context, [])
        base["case_group_data"] = {"records": ledger["records"], "messages": messages, "activity": activity}
        prepared = base
    else:
        prepared = final.inputs.build("C6", context, base, {}, previous=prior, prior_id=uuid4(),
                                      extra={"comparison": comparison})
    prepared["input_artifact_ids"] = []

    def output(sources):
        data = {**prepared, "source_map": sources}
        if stage == "C3":
            return initial.adapter.output_format(data, context, {})
        return final.outputs.final_format(data, context, comparison)

    return prepared, output


async def test_single_preflight_and_formal_recheck(configured, sample):
    prepared, output = _prepared(sample, "C6")
    now = datetime.now(UTC)
    limits = configured.case.limits(now, configured.identity)
    minimum = final_reservation(None, None)
    meter = Meter(81920, 81921)
    estimate = await preflight_final(prepared, meter, output, limits, now, [], minimum, digest("C6"))
    assert estimate.mode == "single" and estimate.calls == 1
    assert estimate.protect(minimum) == {"model_calls": 2, "reserved_tokens": 131072, "seconds": 300}
    body = reasoning_body(meter, "C6", prepared["messages"], output(prepared["source_map"]))
    actual = await meter.measure(body, "C6")
    assert estimate.body_sha256 == [actual["body_sha256"]]
    assert final_wire_reason(body, minimum, actual) == "final_context_capacity_exceeded"
    assert budget_reason([], limits, 0, now, measurement=actual) == "model_context_capacity_exceeded"


@pytest.mark.parametrize("stage", ["C3", "C6"])
@pytest.mark.parametrize("excess", [0, 1])
async def test_group_local_and_worst_case_synthesis(configured, sample, stage, excess):
    prepared, output = _prepared(sample, stage)
    context = groups.group_context(stage, prepared)
    aliases, _ = plan._ordered(context)
    extra = groups.synthesis_input(context, [aliases[:-1], aliases[-1:]])["extra_bytes"]
    assert extra > 0
    now = datetime.now(UTC)
    limits = configured.case.limits(now, configured.identity)
    minimum = final_reservation(None, None)
    required = [65537, 65537, 81920 - extra + excess]
    # Three independent members. The fallback cut is 2+1 instead of 1+2.
    # Count both unsent proposals on a capacity stop, but charge only one.
    trials = required * (2 if excess else 1)
    meter = Meter(*trials)

    def wire(messages, schema, synthesis):
        return reasoning_body(meter, stage, messages, schema)

    result = await plan.plan_stage(prepared, stage, "model_context_capacity_exceeded", meter, wire=wire,
                                   output=output, calls=3, limits=limits, now=now, reservation=minimum)
    receipt = result["receipt"]
    assert len(receipt["parts"]) == 2
    assert len(meter.measurements) == len(trials)
    assert all(m["context_fits"] and m["context_tokens"] == 81920 for m in meter.measurements)
    assert receipt["synthesis"]["extra_bytes"] == extra
    assert receipt.get("reason") == ("case_group_synthesis_too_large" if excess else None)
    if stage == "C6":
        estimate = await preflight_final(prepared, Meter(81921, *trials), output, limits, now, [],
                                         minimum, digest("C6"))
        assert C6Preflight.model_validate_json(estimate.model_dump_json()) == estimate
        assert estimate.reason == receipt.get("reason")
        assert estimate.body_sha256 == [m["body_sha256"] for m in meter.measurements[:3]]
        assert estimate.mode == ("blocked" if excess else "grouped")
        if not excess:
            assert estimate.charges == receipt["reserve"]["charges"]
            protected = estimate.protect(minimum)
            assert protected["model_calls"] == 3
            assert protected["reserved_tokens"] == estimate.reserved_tokens > minimum["reserved_tokens"]
            assert protected["seconds"] == estimate.seconds > minimum["seconds"]
            prior = [{"kind": "model", "state": "completed",
                      "usage": {"usage_state": "reported", "total_tokens": 81920}}] * 3
            stopped = await preflight_final(prepared, Meter(81921, *required, *required), output, limits, now, prior,
                                            minimum, digest("C6"))
            assert stopped.reason == "model_token_budget_insufficient"


@pytest.mark.parametrize("stage", ["C3", "C6"])
async def test_original_cut_can_finalize_without_extra_generation(configured, sample, stage):
    prepared, output = _prepared(sample, stage)
    context = groups.group_context(stage, prepared)
    aliases, starts = plan._ordered(context)
    balanced = plan._balanced_pair(aliases, starts)
    original = [aliases[:-1], aliases[-1:]]
    assert original != balanced
    costs = [groups.synthesis_input(context, parts)["extra_bytes"] for parts in (balanced, original)]
    meter = Meter(65537, 65537, 81921 - costs[0], 65537, 65537, 81920 - costs[1])
    now = datetime.now(UTC)
    result = await plan.plan_stage(prepared, stage, "model_context_capacity_exceeded", meter,
        wire=lambda messages, schema, _: reasoning_body(meter, stage, messages, schema),
        output=output, calls=3, limits=configured.case.limits(now, configured.identity), now=now,
        reservation=final_reservation(None, None))
    receipt = result["receipt"]
    assert receipt["state"] == "measured" and result["parts"] == original
    assert "relation_packets" not in receipt and receipt["reserve"]["calls"] == 3
    assert len(meter.measurements) == 6
    assert meter.measurements[2]["context_required_tokens"] + costs[0] == 81921
    assert meter.measurements[5]["context_required_tokens"] + costs[1] == 81920
    charges = [m["reserved_total_tokens"] for m in meter.measurements[-3:]]
    charges[-1] += costs[1]
    assert receipt["reserve"]["charges"] == charges
    chosen = [*receipt["parts"], receipt["synthesis"]]
    assert [part["measurement"] for part in chosen] == meter.measurements[-3:]
