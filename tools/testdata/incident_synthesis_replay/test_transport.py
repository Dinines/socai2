"""Only the HTTP transport is intercepted. No credential or station is needed."""
import asyncio
import hashlib
import json
from types import SimpleNamespace
from uuid import UUID, uuid4

import httpx
import pytest
from app.socai2.baseline_store import digest
from app.socai2.incident_batch_synthesis import LEGACY_SYNTHESIS, MEMBER_KEYS

from . import transport
from .runtime import Replay, ReplayError, load_profile
from .transport import validate_endpoint


def read(path):
    return json.loads(path.read_bytes())


@pytest.fixture
def replay(tmp_path, monkeypatch):
    secret = tmp_path / "key"
    secret.write_text(uuid4().hex)
    secret.chmod(0o600)
    profile = {
        "batch_id": "one", "tenant_id": str(uuid4()), "run_id": str(uuid4()), "local_source": "simulated",
        "frozen_synthesis_source": "simulated", "snapshot_sha256": "1" * 64, "policy_sha256": "2" * 64,
        "tokenizer_sha256": "3" * 64, "output_directory": tmp_path, "api_key_file": secret,
        "endpoint": "http://127.0.0.1:1/v1/chat/completions",
    }
    policy = SimpleNamespace(
        model=SimpleNamespace(alias="model", protocol="chat_completions", schema_profile="standard",
                              output_tokens={"I": 100}),
        single_model_timeout_seconds=2, incident_diagnosis=SimpleNamespace(max_total_tokens=300),
    )
    members = ["alert_ref", *MEMBER_KEYS]
    schema = {"$defs": {"Member": {"additionalProperties": False, "required": members,
                                  "properties": {name: {} for name in members}}},
              "properties": {"members": {"items": {"$ref": "#/$defs/Member"}}}}
    body = {"model": "model", "temperature": 0, "max_tokens": 100,
            "messages": [{"role": "system", "content": "核对关系"}, {"role": "user", "content": "成员范围"}],
            "response_format": {"type": "json_schema", "json_schema": {
                "name": LEGACY_SYNTHESIS, "strict": True, "schema": schema}}}
    root = tmp_path / "one"
    calls = []

    async def receive(self, request):
        claim = read(root / "live-claim.json")
        saved = read(root / claim["directory"] / "live-request.json")
        assert saved["body"] == json.loads(request.content) == body
        assert digest(body) == claim["body_sha256"] == saved["measurement"]["body_sha256"]
        assert request.method == "POST" and str(request.url) == profile["endpoint"]
        assert request.headers["authorization"] == "Bearer " + secret.read_text()
        if "gateway_timing_directory" not in profile:
            assert "x-litellm-call-id" not in request.headers
        calls.append(request.method)
        for name in result.events:
            await request.extensions["trace"](name, {"request": request, "details": secret.read_text()})
        return result.reply(request)

    def runtime(live=True):
        instance = Replay(profile, live, policy, None)
        instance.last = {"context_fits": True, "reserved_total_tokens": 180, "body_sha256": digest(body)}
        return instance

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", receive)
    result = SimpleNamespace(body=body, calls=calls, root=root, runtime=runtime, secret=secret, events=())
    return result


@pytest.mark.parametrize(("count", "stage", "outcome"), [
    (1, "connecting", "error"),
    (4, "waiting_headers", "timeout"),
    (6, "receiving_body", "timeout"),
    (7, "body_received", "completed"),
])
def test_only_observed_milestones_survive_readback(replay, monkeypatch, count, stage, outcome):
    events = (
        ("connection.connect_tcp.started", "connect_started_ms"),
        ("connection.connect_tcp.complete", "connected_ms"),
        ("http11.send_request_body.complete", "request_sent_ms"),
        ("http11.receive_response_headers.started", "headers_wait_started_ms"),
        ("http11.receive_response_headers.complete", "headers_received_ms"),
        ("http11.receive_response_body.started", "body_started_ms"),
        ("http11.receive_response_body.complete", "body_received_ms"),
    )
    clock = iter(range(0, 10_000_000, 1_000_000))
    monkeypatch.setattr(transport, "monotonic_ns", lambda: next(clock))
    replay.events = [name for name, _ in events[:count]] + ["unrecognized.private.event"]

    def reply(request):
        if outcome == "error":
            raise httpx.ConnectError("private-detail")
        if outcome == "timeout":
            raise httpx.ReadTimeout("private-detail")
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}]})

    replay.reply = reply
    rt = replay.runtime()
    if outcome == "completed":
        asyncio.run(rt.send(replay.body, 1))
    else:
        code = "gateway_timeout" if outcome == "timeout" else "gateway_result_unknown"
        with pytest.raises(ReplayError, match=code):
            asyncio.run(rt.send(replay.body, 1))
    receipt = read(rt.directory / "transport.json")
    expected = {field: i if i <= count else None for i, (_, field) in enumerate(events, 1)}
    assert receipt["timing"] == {**expected, "last_stage": stage, "outcome": outcome, "elapsed_ms": count + 1}
    assert receipt["request_dispatched"] is (True if outcome == "completed" else None)
    assert "private" not in json.dumps(receipt) and replay.secret.read_text() not in json.dumps(receipt)
    with pytest.raises(ReplayError, match="already_claimed"):
        asyncio.run(replay.runtime().send(replay.body, 1))
    assert replay.calls == ["POST"]


@pytest.mark.parametrize("finish", ["stop", "length"])
def test_one_visible_reply_before_duplicate_refusal(replay, finish):
    message = {"role": "assistant", "content": "{}", "reasoning_content": "not-for-receipts",
               "tool_calls": [], "function_call": None, "refusal": None}
    replay.reply = lambda req: httpx.Response(200, json={
        "choices": [{"message": message, "finish_reason": finish}],
        "usage": {"prompt_tokens": 13, "completion_tokens": 4, "total_tokens": 17},
    })
    with pytest.raises(ReplayError, match="offline"):
        asyncio.run(replay.runtime(False).send(replay.body, 1))
    assert not replay.calls and not (replay.root / "live-claim.json").exists()
    rt = replay.runtime()
    raw, usage = asyncio.run(rt.send(replay.body, 1))
    assert raw["choices"][0]["finish_reason"] == finish
    assert usage["total_tokens"] == 17
    assert read(rt.directory / "live-response.json") == {"raw": raw, "usage": usage}
    assert read(rt.directory / "transport.json")["request_dispatched"] is True
    assert "call_sha256" not in read(rt.directory / "transport.json")
    assert "gateway_at_end" not in read(rt.directory / "transport.json")
    assert not list(replay.root.rglob("expected-call.json"))
    with pytest.raises(ReplayError, match="already_claimed"):
        asyncio.run(replay.runtime().send(replay.body, 1))
    assert replay.calls == ["POST"]
    for artifact in replay.root.rglob("*.json"):
        assert artifact.stat().st_mode & 0o077 == 0
        assert "not-for-receipts" not in artifact.read_text()
        assert replay.secret.read_text() not in artifact.read_text()


@pytest.mark.parametrize("failure", ["deadline", "cancelled", "redirect", "unavailable"])
def test_unknown_never_retries(replay, failure):
    def reply(request):
        if failure == "deadline":
            raise httpx.ReadTimeout("deadline")
        if failure == "cancelled":
            raise asyncio.CancelledError
        return httpx.Response(307 if failure == "redirect" else 503, headers={"location": "/elsewhere"})

    replay.reply = reply
    rt = replay.runtime()
    with pytest.raises(asyncio.CancelledError if failure == "cancelled" else ReplayError):
        asyncio.run(rt.send(replay.body, 1))
    receipt = read(rt.directory / "transport.json")
    assert receipt["state"] == "unknown" and receipt["usage"] is None
    assert receipt["request_dispatched"] is None
    timing = receipt["timing"]
    assert timing["last_stage"] == "unknown" and timing["elapsed_ms"] >= 0
    assert all(v is None for k, v in timing.items() if k.endswith("_ms") and k != "elapsed_ms")
    assert timing["outcome"] == {"deadline": "timeout", "cancelled": "cancelled"}.get(failure, "completed")
    with pytest.raises(ReplayError, match="already_claimed"):
        asyncio.run(replay.runtime().send(replay.body, 1))
    assert replay.calls == ["POST"]


@pytest.mark.parametrize("flag", ["tool_calls", "function_call", "refusal", "invalid_json"])
def test_response_received_but_not_a_usable_reply(replay, flag):
    def reply(request):
        if flag == "invalid_json":
            return httpx.Response(200, content=b"{")
        return httpx.Response(200, json={
            "choices": [{"message": {"content": "{}", flag: "do-not-retain"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 8, "completion_tokens": 1, "total_tokens": 9},
        })

    replay.reply = reply
    rt = replay.runtime()
    code = "model_response_envelope_invalid" if flag == "invalid_json" else "model_content_or_tool_protocol_invalid"
    with pytest.raises(ReplayError, match=code):
        asyncio.run(rt.send(replay.body, 1))
    receipt = read(rt.directory / "transport.json")
    assert receipt["state"] == "returned" and receipt["request_dispatched"] is True
    assert receipt["http_status"] == 200 and receipt["rejection"] == code
    assert receipt["timing"]["outcome"] == "completed"
    if flag == "invalid_json":
        assert receipt["usage"] is None
    else:
        assert receipt["usage"]["total_tokens"] == 9
        assert receipt["blocked_fields"] == [flag]
    with pytest.raises(ReplayError, match="already_claimed"):
        asyncio.run(replay.runtime().send(replay.body, 1))
    assert replay.calls == ["POST"]
    assert not any("do-not-retain" in f.read_text() for f in replay.root.rglob("*.json"))


@pytest.mark.parametrize("invalid", ["capacity", "budget", "different", "timeout", "part"])
def test_refusal_before_claim(replay, invalid):
    rt, body = replay.runtime(), replay.body
    if invalid == "capacity":
        rt.last["context_fits"] = False
    if invalid == "budget":
        rt.last["reserved_total_tokens"] = 301
    if invalid == "different":
        body["messages"][0]["content"] = "改动"
    if invalid == "part":
        body["response_format"]["json_schema"]["name"] = "incident_part"
        rt.last["body_sha256"] = digest(body)
    with pytest.raises(ReplayError):
        asyncio.run(rt.send(body, 3 if invalid == "timeout" else 1))
    assert not replay.calls and not (replay.root / "live-claim.json").exists()


def test_route_requires_explicit_loopback_without_inline_credentials():
    for url in ("https://provider.invalid/v1/chat/completions", "http://user@127.0.0.1:80/chat/completions",
                "http://127.0.0.1:80/chat/completions?key=value", "http://127.0.0.1:80/status"):
        with pytest.raises(ReplayError, match="local_gateway_required"):
            validate_endpoint(url)


def test_timing_profile_requires_separate_fresh_private_directory(tmp_path, replay):
    profile = dict(replay.runtime(False).profile)
    for part in ("snapshot", "policy", "tokenizer"):
        (tmp_path / part).write_bytes(b"{}")
        profile[part + "_file"] = part
        profile[part + "_sha256"] = hashlib.sha256(b"{}").hexdigest()
    path = tmp_path / "profile.json"
    shared = tmp_path / "timing"
    shared.mkdir(mode=0o700)
    profile.update(output_directory="results", gateway_timing_directory="timing")
    path.write_text(json.dumps(profile, default=str))
    path.chmod(0o600)
    assert load_profile(path, live=True)["gateway_timing_directory"] == shared
    assert not list(shared.iterdir())
    shared.chmod(0o755)
    with pytest.raises(ReplayError, match="fresh_gateway_timing_directory_required"):
        load_profile(path, live=True)
    shared.chmod(0o700)
    (shared / "old").touch()
    with pytest.raises(ReplayError, match="fresh_gateway_timing_directory_required"):
        load_profile(path)
    profile["gateway_timing_directory"] = "results"
    (tmp_path / "results").mkdir(mode=0o700)
    path.write_text(json.dumps(profile, default=str))
    with pytest.raises(ReplayError, match="fresh_gateway_timing_directory_required"):
        load_profile(path, live=True)
    assert not replay.calls


@pytest.mark.parametrize("timeout", [True, False])
def test_gateway_readback_is_correlated_and_never_overwrites_client(replay, tmp_path, timeout):
    rt = replay.runtime()
    shared = tmp_path / "timing"
    shared.mkdir(mode=0o700)
    rt.profile["gateway_timing_directory"] = shared
    receipt = rt.directory / "transport.json"
    expected = shared / "expected-call.json"
    header = []

    def reply(request):
        call_id = request.headers["x-litellm-call-id"]
        assert str(UUID(call_id)) == call_id and UUID(call_id).version == 4
        header.append(call_id)
        assert read(expected) == {"call_sha256": hashlib.sha256(call_id.encode("ascii")).hexdigest()}
        assert expected.stat().st_mode & 0o777 == 0o600
        if timeout:
            raise httpx.ReadTimeout("deadline")
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}]})

    replay.reply = reply
    if timeout:
        replay.events = ("http11.receive_response_headers.started",)
        with pytest.raises(ReplayError, match="gateway_timeout"):
            asyncio.run(rt.send(replay.body, 1))
        assert read(receipt)["timing"]["last_stage"] == "waiting_headers"
    else:
        asyncio.run(rt.send(replay.body, 1))
    before = receipt.read_bytes()
    assert read(receipt)["call_sha256"] == read(expected)["call_sha256"]
    assert read(receipt)["request_dispatched"] is (None if timeout else True)
    assert all(ms is None for ms in read(receipt)["gateway_at_end"].values())
    assert list(shared.iterdir()) == [expected]
    assert all(header[0] not in path.read_text() for path in tmp_path.rglob("*.json"))
    assert all(t is None for t in transport.read_gateway_timing(receipt, shared).values())
    log = shared / "timings.jsonl"
    lines = [{"stage": "gateway_pre", "elapsed_ms": 0}, {"stage": "upstream_headers_received", "elapsed_ms": 5.5}]
    log.write_text("".join(json.dumps({**read(expected), **row}) + "\n" for row in lines))
    times = transport.read_gateway_timing(receipt, shared)
    assert {k: v for k, v in times.items() if v is not None} == {"gateway_pre": 0, "upstream_headers_received": 5.5}
    assert times["upstream_first_body_chunk"] is None and times["gateway_success"] is None
    assert receipt.read_bytes() == before
    with pytest.raises(ReplayError, match="already_claimed"):
        asyncio.run(replay.runtime().send(replay.body, 1))
    rt.profile["batch_id"] = "two"
    with pytest.raises(ReplayError, match="fresh_gateway_timing_directory_required"):
        asyncio.run(replay.runtime().send(replay.body, 1))
    assert replay.calls == ["POST"]


@pytest.mark.parametrize("log_state", ["partial", "damaged", "foreign"])
def test_gateway_snapshot_freezes_only_the_matching_stages_seen_at_timeout(replay, tmp_path, log_state):
    rt = replay.runtime()
    shared = tmp_path / "timing"
    shared.mkdir(mode=0o700)
    rt.profile["gateway_timing_directory"] = shared
    receipt = rt.directory / "transport.json"
    log = shared / "timings.jsonl"
    replay.events = ("http11.receive_response_headers.started",)
    stages = ("gateway_pre", "upstream_request_started", "upstream_body_written", "upstream_headers_received",
              "upstream_first_body_chunk", "upstream_body_completed", "gateway_success")

    def reply(request):
        expected = read(shared / "expected-call.json")
        if log_state == "foreign":
            expected = {"call_sha256": "e" * 64}
        lines = [json.dumps({**expected, "stage": name, "elapsed_ms": i}) + "\n" for i, name in enumerate(stages[:5])]
        log.write_text("".join(lines) + ("{" if log_state == "damaged" else ""))
        raise httpx.ReadTimeout("deadline")

    replay.reply = reply
    with pytest.raises(ReplayError, match="gateway_timeout"):
        asyncio.run(rt.send(replay.body, 1))
    before = receipt.read_bytes()
    client = read(receipt)
    assert client["timing"]["last_stage"] == "waiting_headers" and client["timing"]["outcome"] == "timeout"
    assert client["request_dispatched"] is None and client["usage"] is None
    at_end = client["gateway_at_end"]
    assert len(at_end) == 8
    if log_state == "partial":
        assert {k: v for k, v in at_end.items() if v is not None} == {name: i for i, name in enumerate(stages[:5])}
        with log.open("a") as stream:
            for i, name in enumerate(stages[5:], 5):
                stream.write(json.dumps({"call_sha256": client["call_sha256"], "stage": name, "elapsed_ms": i}) + "\n")
        current = transport.read_gateway_timing(receipt, shared)
        assert current["gateway_success"] == 6 and at_end["gateway_success"] is None
    else:
        assert all(ms is None for ms in at_end.values())
    assert receipt.read_bytes() == before and replay.calls == ["POST"]


def test_gateway_readback_rejects_foreign_or_damaged_evidence(tmp_path):
    receipt = tmp_path / "transport.json"
    expected = tmp_path / "expected-call.json"
    log = tmp_path / "timings.jsonl"
    sha = {"call_sha256": "a" * 64}
    other = {"call_sha256": "b" * 64}
    row = {**sha, "stage": "gateway_pre", "elapsed_ms": 0}

    def unknown():
        times = transport.read_gateway_timing(receipt, tmp_path)
        assert len(times) == 8 and all(value is None for value in times.values())

    receipt.write_text("{}")
    expected.write_text(json.dumps(sha))
    unknown()
    log.write_text(json.dumps(row) + "\n")
    unknown()
    receipt.write_text(json.dumps(other))
    unknown()
    receipt.write_text(json.dumps(sha))
    expected.write_text(json.dumps(other))
    unknown()
    expected.write_text(json.dumps(sha))
    for invalid in [other, {"stage": "not_a_stage"}, {"extra": "untrusted"},
                    {"stage": "gateway_pre"}, {"elapsed_ms": True}, {"elapsed_ms": -1}]:
        line = {**row, "stage": "gateway_success", **invalid}
        log.write_text(json.dumps(row) + "\n" + json.dumps(line) + "\n")
        unknown()
    log.write_text(json.dumps(row) + "\n{")
    unknown()


def test_only_gateway_registration_has_no_recoverable_result(tmp_path):
    (tmp_path / "expected-call.json").write_text(json.dumps({"call_sha256": "a" * 64}))
    times = transport.read_gateway_timing(tmp_path / "transport.json", tmp_path)
    assert all(value is None for value in times.values())
    assert not (tmp_path / "transport.json").exists()


@pytest.mark.parametrize(("stages", "valid"), [
    (("upstream_body_completed", "upstream_headers_received"), False),
    (("upstream_request_started", "gateway_pre", "upstream_headers_received"), False),
    (("upstream_body_written", "upstream_request_started"), False),
    (("gateway_failure", "upstream_headers_received"), False),
    (("gateway_pre", "upstream_headers_received", "upstream_body_written", "gateway_success"), True),
    (("upstream_body_written", "upstream_body_completed", "gateway_failure"), True),
])
def test_gateway_timing_respects_partial_order_not_full_coverage(tmp_path, stages, valid):
    sha = {"call_sha256": "f" * 64}
    receipt = tmp_path / "transport.json"
    receipt.write_text(json.dumps(sha))
    (tmp_path / "expected-call.json").write_text(json.dumps(sha))
    (tmp_path / "timings.jsonl").write_text("".join(
        json.dumps({**sha, "stage": name, "elapsed_ms": i}) + "\n" for i, name in enumerate(stages)
    ))
    times = transport.read_gateway_timing(receipt, tmp_path)
    expected = {name: i for i, name in enumerate(stages)} if valid else {}
    assert {name: ms for name, ms in times.items() if ms is not None} == expected


def test_gateway_expected_record_is_exclusive_and_failure_never_sends(replay, tmp_path, monkeypatch):
    rt = replay.runtime()
    shared = tmp_path / "timing"
    shared.mkdir(mode=0o700)
    rt.profile["gateway_timing_directory"] = shared
    write_once = transport.write_once

    def race(path, value):
        if path.name == "expected-call.json":
            path.write_bytes(b"{}")
        write_once(path, value)

    monkeypatch.setattr(transport, "write_once", race)
    with pytest.raises(ReplayError, match="gateway_timing_registration_failed"):
        asyncio.run(rt.send(replay.body, 1))
    assert (shared / "expected-call.json").read_bytes() == b"{}"
    assert read(rt.directory / "transport.json")["request_dispatched"] is False
    with pytest.raises(ReplayError, match="already_claimed"):
        asyncio.run(replay.runtime().send(replay.body, 1))
    assert not replay.calls
