"""Direct tests of the single-packet model boundary. No model or tokenizer traffic."""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from app.socai2 import investigation_answer_gateway as adapter
from app.socai2.baseline_store import StoreError, digest, encoded
from app.socai2.investigation_answer_contracts import AnswerOutput, MemoryAnalysisRecord
from app.socai2.model_errors import ModelCallError
from app.socai2.runtime_policy import load_policy

POLICY = (
    Path(__file__).resolve().parents[3]
    / "deploy/local-investigation/investigation-policy.toml"
)


@pytest.fixture
def setup(monkeypatch):
    policy = load_policy(POLICY)
    monkeypatch.setattr(adapter, "active_policy", lambda: policy)
    provider = SimpleNamespace(
        model=policy.model.alias,
        provider=policy.model.protocol,
        schema_profile=policy.model.schema_profile,
        config=SimpleNamespace(api_key=uuid4().hex),
        configure=AsyncMock(return_value=True),
        complete=AsyncMock(),
    )
    metric = {}

    async def measure(wire, stage):
        assert stage == "Deep"
        assert wire["max_tokens"] == policy.model.output_tokens[stage]
        assert wire["response_format"]["json_schema"]["strict"]
        return {
            "body_sha256": digest(wire),
            "wire_bytes": len(encoded(wire)),
            "output_tokens": wire["max_tokens"],
            "reserved_total_tokens": wire["max_tokens"] + 100,
            "context_fits": True,
            **metric,
        }

    provider.measure = AsyncMock(side_effect=measure)
    started = datetime.now(UTC)
    messages = [{"role": r, "content": uuid4().hex} for r in ("system", "user")]

    async def prepare(**kwargs):
        return await adapter.prepare_call(
            None,
            uuid4(),
            provider,
            messages,
            AnswerOutput.model_json_schema(),
            started,
            **kwargs,
        )

    return SimpleNamespace(
        client=provider,
        policy=policy,
        metric=metric,
        prepare=prepare,
        started=started,
        messages=messages,
    )


@pytest.fixture
async def prior_answer(setup):
    _, request = await setup.prepare()
    setup.client.measure.reset_mock()
    setup.client.configure.reset_mock()
    # The parent deadline has expired. Its previously unused reservation must
    # not be charged again against the supplement's current policy.
    earlier = setup.started - timedelta(seconds=setup.policy.case.deadline_seconds * 2)
    request["deadline_at"] = (
        earlier + timedelta(seconds=setup.policy.case.deadline_seconds)
    ).isoformat()
    return MemoryAnalysisRecord(
        receipt={
            "analysis_id": uuid4(),
            "execution": "returned",
            "delivery": "none",
            "freshness": "current",
            "candidate_count": 0,
            "rejected_count": 1,
        },
        case_id=uuid4(),
        prepared_artifact_id=uuid4(),
        run_id=uuid4(),
        sequence=1,
        actor_id=uuid4(),
        claimed_at=earlier,
        completed_at=earlier,
        request=request,
        mapping={},
        issues=[],
        questions=[],
        response={
            "execution": "returned",
            "error": None,
            "finish_reason": "stop",
            "usage": {
                "usage_state": "reported",
                "input_tokens": 8,
                "output_tokens": 2,
                "total_tokens": 10,
            },
        },
    )


@pytest.mark.parametrize(
    "calls,spare,reason",
    [
        (2, 0, None),
        (1, 0, "model_call_budget_exhausted"),
        (2, -1, "model_token_budget_insufficient"),
    ],
)
async def test_followup_uses_actual_parent_cost_but_fresh_deadline(
    setup, prior_answer, monkeypatch, calls, spare, reason
):
    before = prior_answer.model_dump(mode="json")
    reservation = prior_answer.request["measurement"]["reserved_total_tokens"]
    used = prior_answer.response["usage"]["total_tokens"]
    case = replace(
        setup.policy.case,
        max_model_calls=calls,
        max_total_tokens=reservation + used + spare,
    )
    monkeypatch.setattr(
        adapter, "active_policy", lambda: replace(setup.policy, case=case)
    )
    if reason:
        with pytest.raises(StoreError, match=reason):
            await setup.prepare(parent=prior_answer)
        if calls == 1:
            setup.client.configure.assert_not_awaited()
            setup.client.measure.assert_not_awaited()
    else:
        _, request = await setup.prepare(parent=prior_answer)
        assert datetime.fromisoformat(
            request["deadline_at"]
        ) == setup.started + timedelta(seconds=case.deadline_seconds)
    assert prior_answer.model_dump(mode="json") == before
    setup.client.complete.assert_not_awaited()


@pytest.mark.parametrize(
    "change,code",
    [
        ({"usage_state": "unavailable"}, "prior_model_usage_unknown"),
        ({"total_tokens": 1}, "prior_model_usage_invalid"),
    ],
)
async def test_followup_never_treats_unverified_usage_as_zero(
    setup, prior_answer, change, code
):
    prior_answer.response["usage"].update(change)
    with pytest.raises(StoreError, match=code):
        await setup.prepare(parent=prior_answer)
    setup.client.measure.assert_not_awaited()
    setup.client.complete.assert_not_awaited()


async def test_measures_same_wire_and_returns_only_visible_content(setup):
    gateway, request = await setup.prepare()
    assert request["measurement"]["body_sha256"] == digest(request["wire"])
    deadline = setup.started + timedelta(seconds=setup.policy.case.deadline_seconds)
    assert request["deadline_at"] == deadline.isoformat()
    assert request["policy_id"] == setup.policy.identity
    assert request["timeout_seconds"] == setup.policy.single_model_timeout_seconds
    assert request == json.loads(encoded(request))
    msg = {
        "role": "assistant",
        "content": uuid4().hex,
        "reasoning_content": uuid4().hex,
    }
    gateway.complete.return_value = {
        "choices": [{"finish_reason": "stop", "message": msg}],
        "usage": {"prompt_tokens": 8, "completion_tokens": 2, "total_tokens": 10},
        "id": gateway.config.api_key,
    }
    result = await adapter.execute_call(gateway, request, 0.5)
    gateway.complete.assert_awaited_once_with(request["wire"], 0.5)
    assert result["execution"] == "returned" and result["error"] is None
    assert result["content"] == msg["content"] and result["finish_reason"] == "stop"
    assert result["usage"]["total_tokens"] == 10 and result["usage"]["cost"] is None
    for secret in (msg["reasoning_content"], gateway.config.api_key):
        assert secret.encode() not in encoded([request, result])


@pytest.mark.parametrize(
    "fault,code",
    [
        ("unconfigured", "model_not_configured"),
        ("alias", "token_meter_model_profile_mismatch"),
        ("input", "model_input_contract_rejected"),
        ("bytes", "analysis_input_contract_or_size"),
        ("calls", "model_call_budget_exhausted"),
        ("digest", "token_measurement_invalid"),
        ("context", "model_context_capacity_exceeded"),
        ("tokens", "model_token_budget_insufficient"),
    ],
)
async def test_preflight_rejects_without_generation(setup, monkeypatch, fault, code):
    p = setup.policy
    if fault == "unconfigured":
        setup.client.configure.return_value = False
    elif fault == "alias":
        setup.client.model = uuid4().hex
    elif fault == "input":
        setup.messages[-1]["content"] = setup.client.config.api_key
    elif fault == "bytes":
        p = replace(p, model=replace(p.model, max_prepared_bytes=1))
    elif fault == "calls":
        p = replace(p, case=replace(p.case, max_model_calls=0))
    elif fault == "digest":
        setup.metric["body_sha256"] = uuid4().hex
    elif fault == "context":
        setup.metric["context_fits"] = False
    elif fault == "tokens":
        setup.metric["reserved_total_tokens"] = p.case.max_total_tokens + 1
    monkeypatch.setattr(adapter, "active_policy", lambda: p)
    with pytest.raises(StoreError, match=code):
        await setup.prepare()
    setup.client.complete.assert_not_awaited()


@pytest.mark.parametrize(
    "fault",
    [
        "length",
        "refusal",
        "tool",
        "missing_usage",
        "bad_sum",
        "bad_total",
        "exceeded",
        "provider_error",
        "choice_error",
        "message_error",
    ],
)
async def test_visible_answer_retained_but_invalid_response_is_ineligible(setup, fault):
    gateway, request = await setup.prepare()
    msg = {"role": "assistant", "content": uuid4().hex}
    choice = {"finish_reason": "stop", "message": msg}
    usage = {"prompt_tokens": 8, "completion_tokens": 2, "total_tokens": 10}
    if fault == "length":
        choice["finish_reason"] = "length"
    elif fault == "refusal":
        msg["refusal"] = uuid4().hex
    elif fault == "tool":
        msg["tool_calls"] = [uuid4().hex]
    elif fault == "missing_usage":
        usage = None
    elif fault == "bad_sum":
        usage["total_tokens"] += 1
    elif fault == "bad_total":
        usage["total_tokens"] = False
    elif fault == "exceeded":
        usage["prompt_tokens"] = request["measurement"]["reserved_total_tokens"]
        usage["total_tokens"] = usage["prompt_tokens"] + usage["completion_tokens"]
    payload = {"choices": [choice], "usage": usage}
    error_target = {
        "provider_error": payload,
        "choice_error": choice,
        "message_error": msg,
    }
    private_error = uuid4().hex
    if fault in error_target:
        error_target[fault]["error"] = {"message": private_error}
    gateway.complete.return_value = payload
    response = await adapter.execute_call(gateway, request, 3600)
    assert response["execution"] == "returned" and response["error"]
    if fault in error_target:
        assert response["error"] == "model_response_error"
        assert private_error.encode() not in encoded(response)
    assert response["content"] == msg["content"]
    gateway.complete.assert_awaited_once_with(
        request["wire"], request["timeout_seconds"]
    )


@pytest.mark.parametrize("invalid", ["\x00", "\ud800"])
async def test_invalid_database_characters_are_reversible_but_never_eligible(
    setup, invalid
):
    gateway, request = await setup.prepare()
    text = uuid4().hex + invalid
    gateway.complete.return_value = {
        "choices": [
            {"finish_reason": "stop", "message": {"role": "assistant", "content": text}}
        ]
    }
    reply = await adapter.execute_call(gateway, request, 3)
    assert reply["error"] == "model_content_encoding_invalid"
    assert reply["content_encoding"] == "json_string_ascii"
    assert json.loads(json.loads(encoded(reply))["content"]) == text


async def test_unsent_and_unknown_do_not_invent_usage_or_retry(setup):
    gateway, request = await setup.prepare()
    expired = await adapter.execute_call(gateway, request, 0)
    assert expired["execution"] == "not_sent"
    gateway.complete.assert_not_awaited()
    gateway.complete.side_effect = TimeoutError(gateway.config.api_key)
    unknown = await adapter.execute_call(gateway, request, 1)
    assert unknown["execution"] == "unknown" and unknown["error"] == "call_timeout"
    assert unknown.get("request_dispatched") is None
    assert unknown["content"] is None and unknown["usage"]["total_tokens"] is None
    assert gateway.config.api_key.encode() not in encoded(unknown)
    gateway.complete.assert_awaited_once()


async def test_explicit_provider_rejection_has_no_invented_answer(setup):
    gateway, request = await setup.prepare()
    gateway.complete.side_effect = ModelCallError(
        {
            "http_status": 422,
            "fields": {"code": "invalid_schema", "message": gateway.config.api_key},
        }
    )
    result = await adapter.execute_call(gateway, request, 1)
    assert (
        result["execution"] == "failed" and result["error"] == "model_schema_rejected"
    )
    assert result["request_dispatched"] is True
    assert result["content"] is None and gateway.config.api_key.encode() not in encoded(
        result
    )


async def test_default_adapter_and_post_measurement_tampering(setup, monkeypatch):
    monkeypatch.setattr(adapter, "TenantChatGateway", lambda: setup.client)
    gateway, request = await adapter.prepare_call(
        None,
        uuid4(),
        None,
        setup.messages,
        AnswerOutput.model_json_schema(),
        setup.started,
    )
    assert gateway is setup.client
    request["wire"]["messages"][-1]["content"] = uuid4().hex
    result = await adapter.execute_call(gateway, request, 1)
    assert (
        result["execution"] == "not_sent"
        and result["error"] == "token_measurement_invalid"
    )
    gateway.complete.assert_not_awaited()


@pytest.mark.parametrize("escaped", [False, True])
async def test_visible_credential_echo_is_never_saved(setup, escaped):
    gateway, request = await setup.prepare()
    secret = gateway.config.api_key
    content = secret
    if escaped:
        content = json.dumps({"answers": [{"answer": secret}]}).replace(
            secret, "".join(f"\\u{ord(ch):04x}" for ch in secret)
        )
        assert (
            secret not in content
            and json.loads(content)["answers"][0]["answer"] == secret
        )
    gateway.complete.return_value = {
        "choices": [
            {
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": content},
            }
        ]
    }
    result = await adapter.execute_call(gateway, request, 1)
    assert result["error"] == "model_content_credential_rejected"
    assert result["content"] is None and secret.encode() not in encoded(result)


@pytest.mark.parametrize("role", ["reasoning", "tool", "system", None])
async def test_non_assistant_text_never_enters_receipt(setup, role):
    gateway, request = await setup.prepare()
    value = uuid4().hex
    message = {"role": role, "content": value + ("\x00" if role == "tool" else "")}
    gateway.complete.return_value = {
        "choices": [{"finish_reason": "stop", "message": message}]
    }
    result = await adapter.execute_call(gateway, request, 1)
    assert result["error"] == "model_content_or_tool_protocol_invalid"
    assert result["content"] is None and value not in json.dumps(result)
