"""Read-proxy component evidence uses an explicitly simulated HTTP transport."""
import hashlib
import json
from pathlib import Path
from urllib.parse import parse_qsl, urlencode

import httpx
import pytest
from fastapi.testclient import TestClient
from investigation_test.api import create_app
from investigation_test.config import Config
from investigation_test.proxy import UpstreamConfig

ROOT = Path(__file__).resolve().parents[3]
PREFIX = "/api/v1/socai2"
IDENTITY = "11111111-1111-4111-8111-111111111111"


@pytest.fixture
def config(tmp_path):
    base = Config.load(ROOT / "deploy/investigation-test/read-only.example.json")
    return base.model_copy(update={"environment_label": "streaming-20261115-01",
                                   "ledger_root": str(tmp_path / "absent-ledger")})


@pytest.fixture
def upstream():
    return UpstreamConfig.load(ROOT / "deploy/investigation-test/upstream.example.json").model_copy(
        update={"base_url": "http://candidate.invalid"})


def response(status, body, **headers):
    return httpx.Response(status, headers={"content-type": "application/json", **headers},
                          stream=httpx.ByteStream(body))


def test_no_startup_request_and_exact_runtime_contract(config, upstream):
    calls = []
    def handle(request):
        calls.append(request)
        return response(200, b'{"items":[],"total":0,"next_cursor":null}')
    with TestClient(create_app(config, upstream, transport=httpx.MockTransport(handle))) as client:
        capabilities = client.get("/test-api/v1/capabilities").json()
        assert capabilities["latest_preparation_observed_at"] is None
        meta = capabilities["investigation_http"]
        assert meta["get_operations"] == 55 and meta["runtime_verified"] is False
        assert meta["tenant_id"] == str(upstream.tenant_id)
        assert calls == []
        assert len(client.get("/openapi.json").json()["paths"]) == 8
        result = client.get(PREFIX + "/analysis-runs?limit=1")
        assert result.status_code == 200 and result.json()["items"] == []
    assert len(calls) == 1
    assert not Path(config.ledger_root).exists()


def test_corrupt_ledger_does_not_block_capabilities_or_business_reads(config, upstream):
    pointer = Path(config.ledger_root) / "broken-batch" / "current.json"
    pointer.parent.mkdir(parents=True)
    broken = b'{"directory":'
    pointer.write_bytes(broken)
    payloads = {}
    for collection in ("alerts", "incidents", "cases"):
        detail = {"case" if collection == "cases" else "facts": {
            "id": IDENTITY, "title": "Controlled saved subject"}}
        payloads[f"{PREFIX}/{collection}"] = json.dumps({
            "items": [detail], "total": 1, "next_cursor": None}).encode()
        payloads[f"{PREFIX}/{collection}/{IDENTITY}"] = json.dumps(detail).encode()
    calls = []

    def handle(request):
        assert request.method == "GET"
        calls.append(request.url.path)
        return response(200, payloads[request.url.path])

    with TestClient(create_app(config, upstream, transport=httpx.MockTransport(handle))) as client:
        capabilities = client.get("/test-api/v1/capabilities")
        assert capabilities.status_code == 200
        meta = capabilities.json()
        assert meta["latest_preparation_observed_at"] is None
        assert meta["read_only"] is True
        assert meta["investigation_http"]["environment_label"] == upstream.environment_label
        assert meta["investigation_http"]["contract_sha256"] == upstream.openapi_sha256
        assert calls == []
        for path in ("/test-api/v1/batches", "/test-api/v1/batches/broken-batch"):
            failed = client.get(path)
            assert failed.status_code == 503
            assert failed.json()["detail"]["code"] == "ledger_unavailable"
        for path, original in payloads.items():
            result = client.get(path)
            assert result.status_code == 200
            assert result.content == original
        assert calls == list(payloads)
    assert pointer.read_bytes() == broken
    assert [p for p in Path(config.ledger_root).rglob("*") if p.is_file()] == [pointer]


def test_preserves_pages_queries_errors_and_does_not_forward_caller_identity(config, upstream):
    calls = []
    page1 = b'{"items":[{"id":"synthetic-run"}],"next_cursor":"a+/=","total":2}'
    page2 = b'{"items":[{"id":"synthetic-run-2"}],"next_cursor":null,"total":2}'
    error = b'{"detail":{"code":"not_found","source":"upstream"}}'
    def handle(request):
        calls.append(request)
        assert "authorization" not in request.headers and "cookie" not in request.headers
        assert "x-tenant-id" not in request.headers
        if request.url.path.endswith(IDENTITY):
            return response(404, error)
        return response(200, page2 if request.url.params.get("cursor") == "a+/=" else page1)
    with TestClient(create_app(config, upstream, transport=httpx.MockTransport(handle))) as client:
        first = client.get(PREFIX + "/analysis-runs", params={"limit": 1}, headers={
            "Authorization": "not-forwarded", "Cookie": "not-forwarded", "X-Tenant-ID": "not-forwarded"})
        second = client.get(PREFIX + "/analysis-runs", params={"limit": 1, "cursor": first.json()["next_cursor"]})
        missing = client.get(PREFIX + "/cases/" + IDENTITY)
        assert first.content == page1 and second.content == page2
        assert missing.status_code == 404 and missing.content == error
        assert missing.headers["x-investigation-environment"] == upstream.environment_label
    assert len(calls) == 3 and calls[1].url.params["cursor"] == "a+/="


def test_export_query_follows_get_serialization_and_preserves_order(config, upstream, tmp_path):
    path = "/api/v1/socai2/export"
    array = {"type": "array", "items": {"type": "string"}}
    scalar = {"type": "string"}

    def query(name, schema, **serialization):
        return {"in": "query", "name": name, "schema": schema, **serialization}

    contract = {"paths": {path: {
        "parameters": [query("selected", scalar), query("view", array), query("group", array)],
        "get": {"parameters": [
            query("selected", {"anyOf": [array, {"type": "null"}]}, style="form", explode=True),
            query("view", scalar),
            query("compact", array, explode=False),
            query("separated", array, style="pipeDelimited", explode=True),
            query("mixed", {"anyOf": [array, scalar]}),
        ]},
    }}}
    data = json.dumps(contract).encode()
    contract_file = tmp_path / "openapi.json"
    contract_file.write_bytes(data)
    upstream = upstream.model_copy(update={
        "openapi_file": str(contract_file), "openapi_sha256": hashlib.sha256(data).hexdigest(),
    })
    seen = []
    body = b"column\r\none\r\ntwo\r\n"
    disposition = 'attachment; filename="export.csv"'

    def download(request):
        seen.append(parse_qsl(request.url.query.decode(), keep_blank_values=True))
        return httpx.Response(200, headers={"Content-Type": "text/csv", "Content-Disposition": disposition},
                              stream=httpx.ByteStream(body))

    ordered = [("selected", "a + b"), ("group", "one"), ("view", "brief"), ("selected", "c&d"), ("group", "two")]
    with TestClient(create_app(config, upstream, transport=httpx.MockTransport(download))) as client:
        with client.stream("GET", path + "?" + urlencode(ordered)) as result:
            assert result.status_code == 200
            assert result.headers["content-type"] == "text/csv"
            assert result.headers["content-disposition"] == disposition
            assert b"".join(result.iter_bytes()) == body
        for name in ("view", "compact", "separated", "mixed", "unknown"):
            assert client.get(path, params=[(name, "first"), (name, "second")]).status_code == 422
    assert seen == [ordered]


def test_large_original_stream_is_complete_and_response_closed(config, upstream):
    original = b'large-original\x00' * 160000
    digest = hashlib.sha256(original).hexdigest()
    class Tracked(httpx.AsyncByteStream):
        closed = False
        async def __aiter__(self):
            for offset in range(0, len(original), 32768):
                yield original[offset:offset + 32768]
        async def aclose(self):
            self.closed = True
    stream = Tracked()
    def handle(request):
        return httpx.Response(200, stream=stream, headers={"content-type": "application/octet-stream",
            "content-length": str(len(original)), "x-content-sha256": digest,
            "content-disposition": 'attachment; filename="original.bin"', "etag": '"frozen"'})
    with TestClient(create_app(config, upstream, transport=httpx.MockTransport(handle))) as client:
        result = client.get(f"{PREFIX}/cases/{IDENTITY}/artifacts/{IDENTITY}")
        assert len(result.content) > config.max_document_bytes // 2
        assert result.content == original and result.headers["x-content-sha256"] == digest
        assert result.headers["content-length"] == str(len(original)) and result.headers["etag"] == '"frozen"'
    assert stream.closed


def test_rejects_non_get_unknown_paths_and_caller_targets_without_upstream_calls(config, upstream):
    calls = []
    def handle(request):
        calls.append(request)
        return response(200, b'{}')
    with TestClient(create_app(config, upstream, transport=httpx.MockTransport(handle))) as client:
        for method in ("post", "put", "patch", "delete"):
            assert getattr(client, method)(PREFIX + "/cases").status_code == 405
        assert client.get(PREFIX + "/not-a-read-path").status_code == 404
        assert client.get(PREFIX + "/alerts?upstream=http://different.invalid").status_code == 422
        assert client.get(PREFIX + "/alerts?limit=1&limit=2").status_code == 422
    assert calls == []


@pytest.mark.parametrize("kind,status,code", [
    ("connect", 502, "upstream_unavailable"), ("timeout", 504, "upstream_timeout"),
    ("redirect", 502, "upstream_redirect_rejected")])
def test_errors_are_not_empty_success_and_never_retry(config, upstream, kind, status, code):
    calls = []
    def handle(request):
        calls.append(request)
        if kind == "connect":
            raise httpx.ConnectError("controlled component failure", request=request)
        if kind == "timeout":
            raise httpx.ReadTimeout("controlled component timeout", request=request)
        return response(302, b"", location="http://different.invalid")
    with TestClient(create_app(config, upstream, transport=httpx.MockTransport(handle))) as client:
        result = client.get(PREFIX + "/alerts")
        assert result.status_code == status and result.json()["detail"]["code"] == code
    assert len(calls) == 1


def test_explicit_environment_and_contract_no_fallback(config, upstream):
    with pytest.raises(ValueError, match="environments differ"):
        create_app(config, upstream.model_copy(update={"environment_label": "other"}))
    with pytest.raises(ValueError, match="digest mismatch"):
        create_app(config, upstream.model_copy(update={"openapi_sha256": "0" * 64}))
    data = json.loads((ROOT / "deploy/investigation-test/upstream.example.json").read_text())
    for url in ("http://user:secret@candidate.invalid", "http://candidate.invalid/api", "file:///tmp/data"):
        with pytest.raises(ValueError):
            UpstreamConfig.model_validate_json(json.dumps({**data, "base_url": url}))
