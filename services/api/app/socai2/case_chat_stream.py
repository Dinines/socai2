"""Collect one final Case assistant message, preserving its visible text verbatim."""
import json

import httpx


class CaseStreamLayoutStall(httpx.RemoteProtocolError):
    """The stream is still delivering bytes but has stopped advancing the JSON."""


class CaseChatStream:
    def __init__(self, max_structure_whitespace: int | None = None):
        self._layout_limit = max_structure_whitespace
        self._layout_run = 0
        self._in_string = False
        self._escaped = False
        self.parts = []
        self.valid = True
        self.response_received = False
        self.finish = None
        self.usage = None
        self.request_id = None

    def invalidate(self):
        self.valid = False
        raise httpx.RemoteProtocolError("invalid_case_chat_stream")

    @property
    def text(self):
        return "".join(self.parts)

    def _check_progress(self, content: str):
        # JSON strings (including escaped quotes) can span arbitrary SSE chunks.
        # This is only a liveness check. Preserve the exact text for normal parsing.
        for char in content:
            if self._in_string:
                if self._escaped:
                    self._escaped = False
                elif char == "\\":
                    self._escaped = True
                elif char == '"':
                    self._in_string = False
            elif char in " \t\r\n":
                self._layout_run += 1
                if self._layout_run > self._layout_limit:
                    raise CaseStreamLayoutStall("case_stream_layout_stalled")
            else:
                self._layout_run = 0
                self._in_string = char == '"'

    def add(self, chunk):
        if not isinstance(chunk, dict) or chunk.get("error"):
            self.invalidate()
        identity = chunk.get("id")
        if identity is not None:
            if not isinstance(identity, str) or self.request_id not in (None, identity):
                self.invalidate()
            self.request_id = identity
        if isinstance(chunk.get("usage"), dict):
            self.usage = chunk["usage"]
        choices = chunk.get("choices")
        if choices == [] and isinstance(chunk.get("usage"), dict):
            return
        if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
            self.invalidate()
        choice = choices[0]
        delta = choice.get("delta")
        if self.finish is not None:
            # LiteLLM can carry the final usage with one empty choice.
            empty_delta = delta is None or (isinstance(delta, dict) and not any(delta.values()))
            if (choice.get("index") == 0 and choice.get("finish_reason") is None and empty_delta
                    and isinstance(chunk.get("usage"), dict)):
                return
            self.invalidate()
        if (choice.get("index") != 0 or not isinstance(delta, dict)
                or delta.get("role") not in (None, "assistant")
                or any(delta.get(k) for k in ("tool_calls", "function_call", "refusal"))):
            self.invalidate()
        content = delta.get("content")
        if content is not None:
            if not isinstance(content, str):
                self.invalidate()
            self.parts.append(content)
            if self._layout_limit is not None:
                self._check_progress(content)
        self.finish = choice.get("finish_reason")
        if self.finish not in (None, "stop", "length"):
            self.invalidate()

    def result(self):
        return {"object": "chat.completion", "id": self.request_id,
                "choices": [{"index": 0, "finish_reason": self.finish,
                             "message": {"role": "assistant", "content": self.text}}],
                "usage": self.usage}

    async def read(self, response):
        self.response_received = True
        # Some chat gateways return a normal JSON response even for stream=true.
        media_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
        if media_type == "application/json":
            await response.aread()
            try:
                payload = response.json()
            except (ValueError, RecursionError):
                self.invalidate()
            if not isinstance(payload, dict):
                self.invalidate()
            choices = payload.get("choices")
            if not isinstance(choices, list):
                self.invalidate()
            for choice in choices:
                message = choice.get("message") if isinstance(choice, dict) else None
                if isinstance(message, dict):
                    for key in ("reasoning", "reasoning_content", "reasoning_details"):
                        message.pop(key, None)
            return payload
        if media_type != "text/event-stream":
            self.invalidate()
        async for line in response.aiter_lines():
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                chunk = json.loads(data)
            except (ValueError, RecursionError):
                self.invalidate()
            self.add(chunk)
        if self.finish is not None:
            return self.result()
        raise httpx.RemoteProtocolError("case_chat_stream_ended_before_completion")
