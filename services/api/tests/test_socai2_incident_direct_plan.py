"""V5 requires an explicit policy and an ordered, immutable incident selection."""
import json
from copy import deepcopy

import pytest
import test_socai2_incident_batch_plan as planning
from app.socai2 import incident_batch_plan as plan
from app.socai2 import incident_synthesis_v5, runtime_policy
from app.socai2.baseline_store import StoreError, digest

EXAMPLE = planning.POLICY.with_name("incident-synthesis-v5.example.toml")
TRIGGER = "model_context_capacity_exceeded"
run = planning.run


def configure(tmp_path, monkeypatch, replace=None):
    target = tmp_path / "policy.toml"
    fragment = EXAMPLE.read_text()
    if replace:
        before, after = replace
        assert before in fragment
        fragment = fragment.replace(before, after)
    target.write_text(planning.POLICY.read_text() + "\n" + fragment)
    policy = runtime_policy.load_policy(target)
    monkeypatch.setattr(runtime_policy, "active_policy", lambda: policy)
    monkeypatch.setattr(plan, "active_policy", lambda: policy)
    return policy


def selected(n):
    source = planning.view(n, 90)
    source["input_selection"] = {"selected_alert_ids": list(reversed(source["member_aliases"])),
                                 "selected_count": n, "total_member_count": n + 2, "omitted_count": 2}
    return source


@pytest.mark.parametrize("replace", [
    (runtime_policy.DIRECT_SYNTHESIS, "other"), ("32768", "true"), ("32768", "0"),
    ("131072", "1.5"), ("131072", "-1"), ("max_projection_bytes", "unexpected"),
    ("max_answer_bytes = 32768", ""), ("131072", "131072\nextra = 3"),
])
def test_policy_is_explicit_and_closed(tmp_path, monkeypatch, replace):
    with pytest.raises(ValueError, match="investigation_policy_incident_synthesis_invalid"):
        configure(tmp_path, monkeypatch, replace)


def test_local_package_contains_code_without_activating_the_example():
    fragment = EXAMPLE.with_name("analysis-incident-release-fragment.json")
    patches = json.loads(fragment.read_bytes())["patches"]
    for name in ("incident_synthesis_v5.py", "incident_member_scopes.py", "incident_synthesis_refs.py",
                 "stage_partial_history.py"):
        destination = f"app/socai2/{name}"
        assert patches["services/api/" + destination] == destination
    assert not any(key.endswith(EXAMPLE.name) for key in patches)


@pytest.mark.asyncio
@pytest.mark.parametrize("size", [3, 56])
async def test_new_plan_and_original_protocol_replay(tmp_path, monkeypatch, run, size):
    source = selected(size)
    assert plan.active_policy().incident_synthesis is None
    prior = await plan.plan_incident(source, reason=TRIGGER, **run)
    assert prior["reason"] is None
    before = digest(source)
    policy = configure(tmp_path, monkeypatch)
    assert policy.snapshot()["sha256"] == policy.sha256 != runtime_policy.load_policy(planning.POLICY).sha256
    run["limits"] = policy.incident_diagnosis.limits(run["now"], policy.identity)
    current = await plan.plan_incident(source, reason=TRIGGER, **run)
    assert current["reason"] is None and digest(source) == before
    reserve = current["receipt"]["reserve"]
    assert "expanded_output_bytes" not in reserve
    assert reserve["max_output_bytes"] == 32768 > policy.model.output_tokens["I"]
    assert reserve["max_projection_bytes"] == 131072
    assert reserve["model_calls"] == len(current["parts"]) + 1
    assert reserve["synthesis_tokens"] == (reserve["synthesis_measurement"]["reserved_total_tokens"]
                                            + reserve["synthesis_extra_tokens"])
    for record in (current["context"], current["receipt"]):
        assert record["synthesis_protocol"] == runtime_policy.DIRECT_SYNTHESIS
        assert record["synthesis_prompt_version"] == 3
        assert record["selected_aliases"] == list(reversed(source["member_aliases"].values()))
        assert record["unselected_count"] == 2
    previous = plan.synthesis_protocol(prior["receipt"])
    assert previous != runtime_policy.DIRECT_SYNTHESIS
    replay = await plan.plan_incident(source, reason=TRIGGER, replay_protocol=previous, **run)
    assert replay["reason"] is None
    for original in (prior, replay):
        assert "synthesis_prompt_version" not in original["receipt"]
        original["receipt"]["reserve"].pop("seconds_per_step")
    assert replay["receipt"] == prior["receipt"]
    assert [p["body"] for p in replay["parts"]] == [p["body"] for p in prior["parts"]]


@pytest.mark.asyncio
async def test_v5_replay_selects_frozen_prompt_before_any_local_result(tmp_path, monkeypatch, run):
    configure(tmp_path, monkeypatch)
    source = selected(3)
    fresh = await plan.plan_incident(source, reason=TRIGGER, **run)
    replay = {"replay_protocol": runtime_policy.DIRECT_SYNTHESIS}
    original = await plan.plan_incident(source, reason=TRIGGER, **replay, **run)
    revised = await plan.plan_incident(source, reason=TRIGGER, replay_prompt_version=2, **replay, **run)
    reuse = await plan.plan_incident(source, reason=TRIGGER, replay_prompt_version=3, **replay, **run)
    for result in (fresh, revised, original, reuse):
        assert result["reason"] is None
        payload = plan.contract.prepare_synthesis(source, result["context"])
        wire = plan.request_body(run["gateway"], payload, synthesis=True)
        plan.check_synthesis_wire(wire, result["receipt"], result["context"], payload["prepared"]["batch_review"])
        assert digest(wire) == result["reserve"]["synthesis_measurement"]["body_sha256"]
        if result is original:
            assert payload["messages"][0]["content"] == incident_synthesis_v5.SYSTEM
            assert "synthesis_prompt_version" not in result["context"]
            assert "synthesis_prompt_version" not in result["receipt"]
        else:
            version = 2 if result is revised else 3
            assert result["receipt"]["synthesis_prompt_version"] == result["context"]["synthesis_prompt_version"] == version
            review = payload["prepared"]["batch_review"]
            assert review.get("synthesis_prompt_version") == (3 if version == 3 else None)
            assert "kind=group" in payload["messages"][0]["content"]
            assert payload["messages"][0]["content"] != incident_synthesis_v5.SYSTEM
    assert fresh["reserve"]["synthesis_measurement"] == reuse["reserve"]["synthesis_measurement"]
    assert fresh["reserve"]["synthesis_measurement"] != revised["reserve"]["synthesis_measurement"]
    assert original["reserve"]["synthesis_measurement"] != revised["reserve"]["synthesis_measurement"]


@pytest.mark.asyncio
async def test_prompt_version_is_strict_and_only_available_on_v5(tmp_path, monkeypatch, run):
    configure(tmp_path, monkeypatch)
    source = selected(3)
    direct = runtime_policy.DIRECT_SYNTHESIS
    for protocol, value in ((direct, True), (direct, 2.0), (direct, "2"), (direct, 1), (direct, 4),
                            (plan.LEGACY_SYNTHESIS, 2), (plan.SCOPED_SYNTHESIS, 2), (None, 2)):
        refused = await plan.plan_incident(source, reason=TRIGGER, replay_protocol=protocol,
                                           replay_prompt_version=value, **run)
        assert refused["receipt"]["mode"] == "not_sent" and refused["reason"] == plan.PROTOCOL_ERROR
    assert run["gateway"].counts == 0
    for record in ({"synthesis_protocol": direct, "synthesis_prompt_version": None},
                   {"synthesis_prompt_version": 2}, {"synthesis_protocol": direct, "synthesis_prompt_version": True}):
        with pytest.raises(StoreError, match=plan.PROTOCOL_ERROR):
            plan.synthesis_protocol(record)


@pytest.mark.asyncio
async def test_unbound_or_inconsistent_selection_cannot_enter_model(tmp_path, monkeypatch, run):
    configure(tmp_path, monkeypatch)
    template = selected(3)
    ids = template["input_selection"]["selected_alert_ids"]
    for mutation in (None, {"selected_alert_ids": ids[:-1]}, {"selected_alert_ids": [*ids[:-1], ids[0]]},
                     {"selected_alert_ids": [*ids[:-1], "other"]}, {"selected_count": True},
                     {"total_member_count": 3}, {"omitted_count": False}):
        source = deepcopy(template)
        if mutation is None:
            source.pop("input_selection")
        else:
            source["input_selection"].update(mutation)
        result = await plan.plan_incident(source, reason=TRIGGER, **run)
        assert result["reason"] == "incident_batch_selection_invalid"
        assert result["receipt"]["mode"] == "not_sent"


@pytest.mark.asyncio
@pytest.mark.parametrize("replace,reason", [
    (("32768", "1"), "incident_batch_synthesis_output_too_large"),
    (("131072", "1"), "incident_batch_projection_too_large"),
])
async def test_storage_limits_fail_before_first_part(tmp_path, monkeypatch, run, replace, reason):
    configure(tmp_path, monkeypatch, replace)
    result = await plan.plan_incident(selected(3), reason=TRIGGER, **run)
    assert result["reason"] == reason and result["receipt"]["mode"] == "not_sent"
    assert result["receipt"]["synthesis_protocol"] == runtime_policy.DIRECT_SYNTHESIS


@pytest.mark.asyncio
async def test_plan_keeps_the_whole_budget_and_actual_request_bound(tmp_path, monkeypatch, run):
    configure(tmp_path, monkeypatch)
    source = selected(3)
    original = await plan.plan_incident(source, reason=TRIGGER, **run)
    assert original["reason"] is None
    reserve = original["reserve"]
    maximum = reserve["reserved_tokens"]
    run["limits"] = run["limits"].model_copy(update={"max_tokens": maximum})
    accepted = await plan.plan_incident(source, reason=TRIGGER, **run)
    assert accepted["reason"] is None
    run["limits"] = run["limits"].model_copy(update={"max_tokens": maximum - 1})
    refused = await plan.plan_incident(source, reason=TRIGGER, **run)
    assert refused["reason"] == "model_token_budget_insufficient"
    assert refused["receipt"]["mode"] == "not_sent"
    payload = plan.contract.prepare_synthesis(source, original["context"])
    body = plan.request_body(run["gateway"], payload, synthesis=True)
    run["gateway"].extra = reserve["synthesis_extra_tokens"] + 1
    measurement, reason = await plan.recheck_step(original, len(original["parts"]) + 1, body, **run)
    assert measurement["reserved_total_tokens"] == reserve["synthesis_tokens"] + 1
    assert reason == "incident_batch_reservation_exceeded"
