"""Ordinary first C3 only. No provider or database connection."""
import asyncio
import hashlib
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from app.services.llm_safety import LLMInputContract
from app.socai2 import baseline_analysis_model as model
from app.socai2 import baseline_reasoning as reasoning
from app.socai2 import runtime_policy
from app.socai2.analysis_dispatch_types import ExecutionFailure
from app.socai2.model_errors import DEADLINE_BEFORE_DISPATCH
from test_socai2_model_input_guard import gateway, setup
from test_socai2_model_local_end import assert_case_budget, case_call, saved_local

__all__ = ["setup"]
TEMPLATE = Path(__file__).resolve().parents[3] / "deploy/local-investigation/investigation-policy-case-v1.toml"
SETTING = "c3_read_timeout_seconds = 600\n"


def policy(tmp_path, setting=SETTING):
    path = tmp_path / "profile.toml"
    text = TEMPLATE.read_text()
    assert text.count(SETTING) == 1
    path.write_text(text.replace(SETTING, setting))
    return runtime_policy.load_policy(path)


@pytest.mark.parametrize("invalid", ["0", "-1", "true", "1.5", '"600"', "1501"])
def test_read_timeout_rejects_invalid_policy(tmp_path, invalid):
    with pytest.raises(ValueError, match="investigation_policy_c3_read_timeout_invalid"):
        policy(tmp_path, f"c3_read_timeout_seconds = {invalid}\n")


def test_read_timeout_legacy_policy_and_snapshot(tmp_path):
    before, current = policy(tmp_path, ""), policy(tmp_path)
    assert before.c3_read_timeout_seconds == before.single_model_timeout_seconds == 300
    assert current.c3_read_timeout_seconds == 600
    assert policy(tmp_path, "c3_read_timeout_seconds = 1500\n").c3_read_timeout_seconds == 1500
    assert before.snapshot()["toml_text"] == TEMPLATE.read_text().replace(SETTING, "")
    assert current.snapshot()["toml_text"] == TEMPLATE.read_text()
    for value in (before, current):
        assert value.sha256 == hashlib.sha256(value.snapshot()["toml_text"].encode()).hexdigest()
    assert before.case == current.case and before.final_reserve_seconds == current.final_reserve_seconds
    assert before.c6_stream_timeout_seconds == current.c6_stream_timeout_seconds == 600


@pytest.mark.asyncio
@pytest.mark.parametrize("setting,remaining,read,common", [
    (SETTING, 1190, 600, 300), (SETTING, 451, 451, 300), (SETTING, 12, 12, 12),
    ("", 1190, 300, 300), ("c3_read_timeout_seconds = 60\n", 900, 60, 300),
])
async def test_initial_c3_http_read_only(tmp_path, monkeypatch, setting, remaining, read, common):
    configured = policy(tmp_path, setting)
    monkeypatch.setattr(runtime_policy, "active_policy", lambda: configured)
    monkeypatch.setattr(model, "enforce_airgap_for_url", lambda _: None)
    seen = []

    def dispatch(request):
        seen.append((request.extensions["timeout"], request.content))
        return httpx.Response(200, json={"choices": []})

    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: client(transport=httpx.MockTransport(dispatch), **kw))
    transport = model.TenantChatGateway()
    transport.config = SimpleNamespace(base_url="https://case.invalid", api_key="unused")
    body = {"model": "local", "messages": [{"role": "user", "content": "Review the case."}],
            "max_tokens": 32, "response_format": {}}
    assert await transport.complete_c3_initial(body, remaining) == {"choices": []}
    assert await transport.complete(body, remaining) == {"choices": []}
    assert len(seen) == 2 and seen[0][1] == seen[1][1]
    assert seen[0][0] == {"connect": common, "write": common, "pool": common, "read": read}
    assert seen[1][0] == dict.fromkeys(("connect", "write", "pool", "read"), common)
    with pytest.raises(ExecutionFailure) as failure:
        await transport.complete_c3_initial(body, 0)
    assert failure.value.code == DEADLINE_BEFORE_DISPATCH and failure.value.not_executed
    assert len(seen) == 2


@pytest.mark.parametrize("stage,extra", [
    ("C3", {"case_group": {"operation": "local"}}),
    ("C3", {"case_group": {"operation": "cross_group_synthesis"}}),
    ("C3", {"section_completion": {"attempt": 1}}),
    ("C3", {"correction": {"attempt": 1}}),
    ("C3.reanalysis", {}), ("C4.deep", {}), ("C6", {}), ("investigation_answer_review", {}),
])
def test_other_calls_keep_their_policy(stage, extra):
    assert not reasoning._uses_initial_read_timeout(stage, extra, model.TenantChatGateway())


def test_custom_transport_keeps_complete_method():
    class CustomGateway(model.TenantChatGateway):
        async def complete(self, body, timeout):
            return {}

    assert not reasoning._uses_initial_read_timeout("C3", {}, CustomGateway())
    assert not reasoning._uses_initial_read_timeout("C3", {}, SimpleNamespace(complete=AsyncMock()))
    value = model.TenantChatGateway()
    value.complete = AsyncMock()
    assert not reasoning._uses_initial_read_timeout("C3", {}, value)


@pytest.mark.asyncio
@pytest.mark.parametrize("short", [False, True])
async def test_actual_step_reserves_final_time_and_preserves_unknown(setup, monkeypatch, short):
    config = setup[0]
    config.single_model_timeout_seconds = 300
    config.c3_read_timeout_seconds = 600
    ledger, call = case_call(monkeypatch)
    duration = 301.1 if short else 1500
    ledger.run["limits"]["deadline_at"] = (ledger.clock + timedelta(seconds=duration)).isoformat()
    monkeypatch.setattr(reasoning, "reservation_for", AsyncMock(return_value={"seconds": 300, "reserved_tokens": 128}))
    monkeypatch.setattr(LLMInputContract, "validate", lambda messages: messages)
    sent = []

    async def fail(client, *args, **kwargs):
        sent.append(client.timeout.as_dict())
        if short:
            await asyncio.Event().wait()
        raise httpx.ReadTimeout("unavailable")

    monkeypatch.setattr(httpx.AsyncClient, "post", fail)
    async with asyncio.timeout(3):
        result = await call(gateway())
    assert result[:2] == (None, "call_timeout")
    assert len(sent) == 1
    if short:
        assert all(0 < seconds <= 1.1 for seconds in sent[0].values())
    else:
        assert sent[0] == {"read": 600, "connect": 300, "write": 300, "pool": 300}
    await saved_local(ledger, "unknown", None, "call_timeout")
    await assert_case_budget(ledger, not_executed=False)


@pytest.mark.asyncio
async def test_no_c3_dispatch_inside_the_final_reservation(setup, monkeypatch):
    setup[0].c3_read_timeout_seconds = 600
    ledger, call = case_call(monkeypatch)
    ledger.run["limits"]["deadline_at"] = (ledger.clock + timedelta(seconds=300)).isoformat()
    monkeypatch.setattr(reasoning, "reservation_for", AsyncMock(return_value={"seconds": 300, "reserved_tokens": 128}))
    transport = gateway()
    transport.measure = AsyncMock(side_effect=AssertionError("unexpected measurement"))
    assert await call(transport) == (None, "final_model_time_reserved", None, None)
    transport.measure.assert_not_awaited()
    setup[1].assert_not_awaited()
