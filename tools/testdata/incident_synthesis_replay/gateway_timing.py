"""Optional LiteLLM callback for a single request in an isolated gateway process.

Load as gateway_timing.callback in the gateway, never in the replay client.
The only shared files are the expected digest and the append-only timing log.
"""

import hashlib
import json
import os
import time
from contextvars import ContextVar
from pathlib import Path
from uuid import UUID

import aiohttp
import httpx
import litellm
from litellm.integrations.custom_logger import CustomLogger
from litellm.llms.openai.common_utils import BaseOpenAILLM

_active = ContextVar("gateway_timing", default=None)


def _digest(data):
    raw = data.get("litellm_call_id") if isinstance(data, dict) else None
    if isinstance(raw, str) and len(raw) == 36:
        try:
            if str(UUID(raw, version=4)) == raw:
                return hashlib.sha256(raw.encode("ascii")).hexdigest()
        except ValueError:
            pass
    return None


class _Timing:
    def __init__(self, directory, digest):
        self.digest = digest
        self.seen = set()
        self.start = time.monotonic_ns()
        self.fd = os.open(directory / "timings.jsonl", os.O_WRONLY | os.O_EXCL | os.O_CREAT | os.O_APPEND, 0o600)
        self.mark("gateway_pre")

    def mark(self, stage):
        if self.fd is None or stage in self.seen:
            return
        self.seen.add(stage)
        elapsed = (time.monotonic_ns() - self.start) // 1_000_000
        line = json.dumps({"call_sha256": self.digest, "stage": stage, "elapsed_ms": elapsed}) + "\n"
        try:
            os.write(self.fd, line.encode("ascii"))
        except OSError:
            self.close()

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


class _Writer:
    """aiohttp calls write_eof only on its successful request-body path."""

    def __init__(self, writer, timing):
        self.writer = writer
        self.timing = timing

    def __getattr__(self, name):
        return getattr(self.writer, name)

    async def write_eof(self, *args, **kwargs):
        result = await self.writer.write_eof(*args, **kwargs)
        self.timing.mark("upstream_body_written")
        return result


class _Request(aiohttp.ClientRequest):
    async def write_bytes(self, writer, *args, **kwargs):
        timing = _active.get()
        if timing is not None:
            writer = _Writer(writer, timing)
        return await super().write_bytes(writer, *args, **kwargs)


class _ResponseStream(httpx.AsyncByteStream):
    def __init__(self, stream, timing):
        self.stream = stream
        self.timing = timing

    async def __aiter__(self):
        async for chunk in self.stream:
            if chunk:
                self.timing.mark("upstream_first_body_chunk")
            yield chunk
        self.timing.mark("upstream_body_completed")

    async def aclose(self):
        await self.stream.aclose()


async def _upstream_request(request):
    if timing := _active.get():
        timing.mark("upstream_request_started")


async def _upstream_response(response):
    if timing := _active.get():
        timing.mark("upstream_headers_received")
        response.stream = _ResponseStream(response.stream, timing)


class _Callback(CustomLogger):
    def __init__(self):
        super().__init__()
        self.timing = None

    async def async_pre_call_hook(self, user_api_key_dict, cache, data, call_type, **kwargs):
        name = os.getenv("SOCAI_GATEWAY_TIMING_DIR")
        digest = _digest(data)
        if not name or not digest or self.timing is not None or litellm.aclient_session is not None:
            return
        directory = Path(name)
        expected = directory / "expected-call.json"
        try:
            if (not directory.is_absolute() or directory.is_symlink() or directory.stat().st_mode & 0o077
                    or expected.is_symlink() or not expected.is_file() or expected.stat().st_size > 128
                    or expected.stat().st_mode & 0o077 or json.loads(expected.read_bytes()) != {"call_sha256": digest}):
                return
            self.timing = _Timing(directory, digest)
        except (ValueError, OSError):
            return
        self.session = aiohttp.ClientSession(request_class=_Request, cookie_jar=aiohttp.DummyCookieJar())
        self.client = BaseOpenAILLM.get_async_http_client(shared_session=self.session)
        self.client.event_hooks["request"].append(_upstream_request)
        self.client.event_hooks["response"].append(_upstream_response)
        litellm.aclient_session = self.client
        _active.set(self.timing)

    async def _finish(self, data, stage):
        timing = self.timing
        if timing is None or timing.fd is None or _digest(data) != timing.digest:
            return
        timing.mark(stage)
        timing.close()
        _active.set(None)
        if litellm.aclient_session is self.client:
            litellm.aclient_session = None
        await self.client.aclose()
        await self.session.close()

    async def async_post_call_success_hook(self, data, user_api_key_dict, response, **kwargs):
        await self._finish(data, "gateway_success")

    async def async_post_call_failure_hook(self, request_data, original_exception, user_api_key_dict, **kwargs):
        await self._finish(request_data, "gateway_failure")


callback = _Callback()
