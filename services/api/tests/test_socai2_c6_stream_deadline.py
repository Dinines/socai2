"""Exercise both the absolute C6 wait and HTTP timeout without a model or network."""
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from app.socai2 import baseline_analysis_model as model
from app.socai2 import runtime_policy
from app.socai2.analysis_dispatch_types import ExecutionFailure, classify_failure
from app.socai2.case_chat_stream import CaseChatStream
from app.socai2.model_errors import DEADLINE_BEFORE_DISPATCH

TEMPLATE = Path(__file__).resolve().parents[3] / "deploy/local-investigation/investigation-policy-case-v1.toml"
SETTING = "c6_stream_timeout_seconds = 600\n"


def policy(tmp_path, setting=SETTING):
    path = tmp_path / "profile.toml"
    text = TEMPLATE.read_text()
    assert text.count(SETTING) == 1
    path.write_text(text.replace(SETTING, setting))
    return runtime_policy.load_policy(path)


@pytest.mark.parametrize("invalid", ["0", "-1", "true", "1.5", '"600"', "1501"])
def test_c6_stream_rejects_invalid_policy(tmp_path, invalid):
    with pytest.raises(ValueError, match="investigation_policy_c6_stream_timeout_invalid"):
        policy(tmp_path, f"c6_stream_timeout_seconds = {invalid}\n")


def test_policy_snapshot_and_legacy_reservation(tmp_path):
    old, current = policy(tmp_path, ""), policy(tmp_path)
    assert old.c6_stream_timeout_seconds == old.single_model_timeout_seconds == 300
    assert "c6_stream_timeout_seconds" not in old.snapshot()["toml_text"]
    assert old.sha256 != current.sha256 and current.snapshot()["toml_text"] == TEMPLATE.read_text()
    assert old.case == current.case and old.final_reserve_seconds == current.final_reserve_seconds
    assert old.alert_basic == current.alert_basic and old.incident_diagnosis == current.incident_diagnosis
    assert policy(tmp_path, "c6_stream_timeout_seconds = 1500\n").c6_stream_timeout_seconds == 1500


def setup(monkeypatch, settings, dispatch):
    gateway = model.TenantChatGateway()
    gateway.config = SimpleNamespace(base_url="https://case.invalid", api_key="unused")
    monkeypatch.setattr(runtime_policy, "active_policy", lambda: settings)
    monkeypatch.setattr(model, "enforce_airgap_for_url", lambda url: None)
    send = model.safe_chat_completions_request

    async def local_http(**kwargs):
        async with httpx.AsyncClient(transport=httpx.MockTransport(dispatch)) as client:
            return await send(client=client, **kwargs)

    monkeypatch.setattr(model, "safe_chat_completions_request", local_http)
    body = {"model": "local", "messages": [{"role": "user", "content": "Review the case."}],
            "max_tokens": 32, "response_format": {}, "stream": True, "stream_options": {"include_usage": True}}
    return gateway, body


def event(finish=None):
    chunk = {"choices": [{"index": 0, "delta": {"content": "a"}, "finish_reason": finish}]}
    return ("data: " + json.dumps(chunk) + "\n\n").encode()


@pytest.mark.asyncio
@pytest.mark.parametrize("setting,remaining,expected", [
    (SETTING, 1200, 600), (SETTING, 17, 17), ("", 1200, 300),
    ("c6_stream_timeout_seconds = 40\n", 1200, 40),
])
async def test_stream_and_http_share_minimum_without_changing_other_calls(
        tmp_path, monkeypatch, setting, remaining, expected):
    waits, http = [], []

    def wait(seconds):
        waits.append(seconds)
        return asyncio.timeout(seconds)

    def dispatch(request):
        http.append(set(request.extensions["timeout"].values()))
        if len(http) == 2:
            return httpx.Response(200, json={"choices": []})
        usage = b'data: {"choices":[],"usage":{"prompt_tokens":2,"completion_tokens":1,"total_tokens":3}}\n\n'
        return httpx.Response(200, headers={"content-type": "text/event-stream"},
                              content=event("stop") + usage + b"data: [DONE]\n\n")

    gateway, body = setup(monkeypatch, policy(tmp_path, setting), dispatch)
    monkeypatch.setattr(model, "asyncio", SimpleNamespace(timeout=wait))
    result = await gateway.complete_c6_stream(body, remaining, CaseChatStream())
    assert model.usage(result)["total_tokens"] == 3
    assert result["choices"][0]["finish_reason"] == "stop"
    await gateway.complete(body, 1200)
    assert waits == [expected] and http == [{expected}, {300}]


@pytest.mark.asyncio
async def test_exhausted_case_deadline_does_not_dispatch(tmp_path, monkeypatch):
    def dispatch(request):
        pytest.fail("No remaining Case time")

    gateway, body = setup(monkeypatch, policy(tmp_path), dispatch)
    with pytest.raises(ExecutionFailure) as failure:
        await gateway.complete_c6_stream(body, 0, CaseChatStream())
    assert failure.value.not_executed and failure.value.code == DEADLINE_BEFORE_DISPATCH


@pytest.mark.asyncio
async def test_incomplete_stream_keeps_prefix_and_unknown_usage_without_resend(tmp_path, monkeypatch):
    posts = []

    class Incomplete(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield event()
            await asyncio.Event().wait()

    def dispatch(request):
        posts.append(request.method)
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=Incomplete())

    gateway, body = setup(monkeypatch, policy(tmp_path), dispatch)
    stream = CaseChatStream()
    async with asyncio.timeout(2):
        with pytest.raises(TimeoutError) as failure:
            await gateway.complete_c6_stream(body, 0.1, stream)
    outcome = classify_failure(failure.value, stage="execute")
    assert outcome.error_code == "call_timeout" and outcome.outcome == "unknown" and not outcome.retryable
    assert posts == ["POST"] and stream.response_received and stream.text == "a"
    assert stream.finish is None and stream.usage is None and model.usage(stream.result())["total_tokens"] is None


@pytest.mark.asyncio
async def test_standard_case_layout_stall_is_unknown_and_preserves_observations(tmp_path, monkeypatch):
    import json
    import tomllib

    from app.socai2.baseline_reasoning import reasoning_body

    values = tomllib.loads(TEMPLATE.read_text())["model"]
    values.pop("incident_max_structure_whitespace", None)
    values["schema_profile"] = "standard"
    options = tomllib.loads((TEMPLATE.parent / "case-siliconflow.example.toml").read_text())["model"]
    configured = runtime_policy.ModelPolicy.parse({**values, **options})
    posts = []
    prefix = '{"items":[' + " " * (configured.case_stream_max_structure_whitespace + 1)

    def dispatch(request):
        posts.append(json.loads(request.content))
        data = {"choices": [{"index": 0, "delta": {"content": prefix}}], "usage": {"total_tokens": 19}}
        return httpx.Response(200, headers={"content-type": "text/event-stream"},
                              text="data: " + json.dumps(data) + "\n\n")

    settings = SimpleNamespace(model=configured, c6_stream_timeout_seconds=600)
    gateway, sample = setup(monkeypatch, settings, dispatch)

    def prepare(stage):
        return reasoning_body(gateway, stage, sample["messages"], {"json_schema": {"schema": {}}}, stream=stage == "C6")

    assert prepare("Deep")["temperature"] == 0
    assert prepare("C3")["temperature"] == configured.case_json_temperature
    assert "frequency_penalty" not in prepare("C3")
    assert "frequency_penalty" not in prepare("Deep")
    assert "frequency_penalty" not in reasoning_body(gateway, "C6", sample["messages"], {})
    body = prepare("C6")
    assert body["frequency_penalty"] == configured.c6_stream_frequency_penalty
    stream = CaseChatStream(configured.case_stream_max_structure_whitespace)
    with pytest.raises(model.ModelCallError) as failure:
        await gateway.complete_c6_stream(body, 60, stream)
    outcome = classify_failure(failure.value, stage="execute")
    assert outcome.outcome == "unknown" and not outcome.retryable
    assert failure.value.details["exception_type"] == "CaseStreamLayoutStall"
    assert posts == [body] and posts[0]["temperature"] == configured.case_json_temperature
    assert stream.text == prefix and stream.usage["total_tokens"] == 19
    settings.model = runtime_policy.ModelPolicy.parse(values)
    assert "frequency_penalty" not in prepare("C6")
    assert prepare("C6")["temperature"] == 0 and settings.model.case_stream_max_structure_whitespace is None


@pytest.mark.parametrize("key,value", [
    ("case_json_temperature", True), ("case_json_temperature", -0.1),
    ("case_json_temperature", float("nan")), ("case_json_temperature", 1.2),
    ("case_stream_max_structure_whitespace", 0), ("case_stream_max_structure_whitespace", 1.5),
    ("case_stream_max_structure_whitespace", False),
    ("c6_stream_single_sentence", 1), ("c6_stream_single_sentence", "false"),
    ("c6_stream_frequency_penalty", True), ("c6_stream_frequency_penalty", 0),
    ("c6_stream_frequency_penalty", 2.1), ("c6_stream_frequency_penalty", float("nan")),
])
def test_invalid_case_sampling_is_rejected(key, value):
    import tomllib

    data = tomllib.loads(TEMPLATE.read_text())["model"]
    with pytest.raises(ValueError, match="case_sampling_requires_standard"):
        runtime_policy.ModelPolicy.parse({**data, key: value})
    data.pop("incident_max_structure_whitespace", None)
    with pytest.raises(ValueError, match="model_policy_(case_|c6_stream_penalty|c6_stream_sentence)"):
        runtime_policy.ModelPolicy.parse({**data, "schema_profile": "standard", key: value})
