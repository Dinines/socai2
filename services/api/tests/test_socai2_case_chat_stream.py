import json

import httpx
import pytest
from app.socai2.case_chat_stream import CaseChatStream


def event(delta, finish=None):
    return {"id": "one-request", "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}


def response(events):
    body = "".join("data: " + (e if isinstance(e, str) else json.dumps(e)) + "\n\n" for e in events)
    return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=body)


@pytest.mark.asyncio
async def test_completed_stream_uses_exact_text_and_reported_usage():
    stream = CaseChatStream()
    usage = {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7}
    result = await stream.read(response([event({"role": "assistant", "content": "a\n"}),
        event({"content": "乙", "reasoning_content": "private channel"}), event({}, "stop"),
        {"id": "one-request", "choices": [], "usage": usage}, "[DONE]"]))
    assert result["choices"] == [{"index": 0, "finish_reason": "stop",
                                  "message": {"role": "assistant", "content": "a\n乙"}}]
    assert result["usage"] == usage and result["id"] == "one-request"


@pytest.mark.asyncio
@pytest.mark.parametrize("events,prefix,valid", [
    ([], "", True), ([event({"content": "left"}), event({"content": " right"})], "left right", True),
    ([event({"content": "left"}), event({"refusal": "declined"})], "left", False),
    ([event({"content": "left"}), event({"tool_calls": [{}]})], "left", False),
    ([event({"content": "left"}), "not-json"], "left", False),
    ([event({"content": "left"}), {**event({"content": "other"}), "id": "other-request"}], "left", False),
])
async def test_interrupted_stream_keeps_received_text_and_its_admissibility(events, prefix, valid):
    stream = CaseChatStream()
    with pytest.raises(httpx.RemoteProtocolError):
        await stream.read(response(events))
    assert stream.response_received and stream.text == prefix and stream.valid is valid and stream.usage is None


@pytest.mark.asyncio
async def test_timeout_after_complete_question_preserves_received_text():
    from app.services.llm_safety import safe_chat_completions_request

    prefix = '{"analysis":{"questions":[{"id":"question","answer":"first"}],'

    class Interrupted(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield ("data: " + json.dumps(event({"content": prefix})) + "\n\n").encode()
            raise httpx.ReadTimeout("test deadline")

    def dispatch(request):
        body = json.loads(request.content)
        assert body["stream"] is True and body["stream_options"] == {"include_usage": True}
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=Interrupted())

    collector = CaseChatStream()
    async with httpx.AsyncClient(transport=httpx.MockTransport(dispatch)) as client:
        with pytest.raises(httpx.ReadTimeout):
            await safe_chat_completions_request(api_key="test", url="https://case.invalid/chat", model="test",
                messages=[{"role": "user", "content": "Review the case."}], client=client,
                stream=True, stream_options={"include_usage": True}, stream_decoder=collector.read)
    assert collector.text == prefix and collector.finish is None and collector.usage is None


@pytest.mark.asyncio
async def test_terminal_event_without_usage_and_buffered_json_fallback():
    result = await CaseChatStream().read(response([event({"content": "received"}, "stop")]))
    assert result["choices"][0]["finish_reason"] == "stop" and result["usage"] is None
    original = {"choices": [{"finish_reason": "length", "message": {"content": "visible", "reasoning_content": "hidden"}}]}
    result = await CaseChatStream().read(httpx.Response(200, json=original))
    assert result == {"choices": [{"finish_reason": "length", "message": {"content": "visible"}}]}


@pytest.mark.asyncio
async def test_gateway_empty_choice_after_stop_can_report_usage_only():
    tail = {**event({}), "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7}}
    result = await CaseChatStream().read(response([event({"content": "received"}, "stop"), tail, "[DONE]"]))
    assert result["choices"][0]["message"]["content"] == "received" and result["usage"] == tail["usage"]
    with pytest.raises(httpx.RemoteProtocolError):
        await CaseChatStream().read(response([event({"content": "first"}, "stop"),
            {**event({"content": "second"}), "usage": tail["usage"]}]))


@pytest.mark.asyncio
async def test_structure_whitespace_skips_strings_and_tracks_escapes_across_chunks():
    value = json.dumps({"a": 'x\\"' + " " * 180 + '\\', "b": 1}, separators=(",\r\n  ", ":"))
    # One character per delta puts every escape and quote across a chunk boundary.
    chunks = [event({"content": c}) for c in value] + [event({}, "stop")]
    for limit in (None, 4):
        parsed = await CaseChatStream(limit).read(response(chunks))
        assert parsed["choices"][0]["message"]["content"] == value


@pytest.mark.asyncio
async def test_layout_limit_does_not_reset_on_usage_or_empty_delta():
    from app.socai2.case_chat_stream import CaseStreamLayoutStall

    stream = CaseChatStream(4)
    chunks = [event({"content": '[1, \n'}), {"choices": [], "usage": {"total_tokens": 15}},
              event({"content": ""}), event({"content": "\t  "}), event({"content": "2]"}, "stop")]
    with pytest.raises(CaseStreamLayoutStall):
        await stream.read(response(chunks))
    assert stream.text == "[1, \n\t  " and stream.finish is None
    assert stream.usage == {"total_tokens": 15} and stream.response_received
    assert (await CaseChatStream().read(response(chunks)))["choices"][0]["finish_reason"] == "stop"
