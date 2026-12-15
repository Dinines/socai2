"""Locate the visible model response and verify a signed JSON unit inside it."""
import hashlib
import json
import re

VERSION = "socai2.stage-delivery.v1"


def response_choices(payload):
    """Parser view only; never replace/mutate the raw response artifact."""
    if payload.get("object") != "response":
        return payload.get("choices")
    output = payload.get("output")
    if not isinstance(output, list) or any(not isinstance(item, dict) for item in output):
        return []
    if any(item.get("type") not in ("message", "reasoning") for item in output):
        return []  # No provider-side tools or hidden source retrieval are authorized.
    messages = [item for item in output if item.get("type") == "message"]
    if len(messages) != 1 or messages[0].get("role") != "assistant":
        return []
    message = messages[0]
    content = message.get("content")
    if not isinstance(content, list) or len(content) != 1 or not isinstance(content[0], dict):
        return []
    part = content[0]
    if part.get("type") != "output_text" or not isinstance(part.get("text"), str):
        return []
    complete = payload.get("status") == "completed" and message.get("status") == "completed"
    return [{"finish_reason": "stop" if complete else "incomplete",
        "message": {"content": part["text"], "refusal": payload.get("error")}}]


def response_content_path(payload):
    """Original location of the already validated single text message."""
    if payload.get("object") == "response":
        index = next(i for i, item in enumerate(payload["output"]) if item.get("type") == "message")
        return f"$.raw.output[{index}].content[0].text"
    return "$.raw.choices[0].message.content"


def original_value(value, path):
    if not re.fullmatch(r"\$(?:\.[^.[\]]+|\[\d+\])+", path):
        raise ValueError("stage_delivery_content_path_invalid")
    for name, index in re.findall(r"\.([^.[\]]+)|\[(\d+)\]", path[1:]):
        value = value[name] if name else value[int(index)]
    if not isinstance(value, str):
        raise TypeError("stage_delivery_original_content_not_string")
    return value


def decoded_unit(original, path, span, expected_hash):
    text = original_value(original, path)
    start, end = span
    if type(start) is not int or type(end) is not int or not 0 <= start < end:
        raise ValueError("stage_delivery_invalid_span")
    part = text[start:end]
    if end > len(text) or hashlib.sha256(part.encode()).hexdigest() != expected_hash:
        raise ValueError("stage_delivery_unit_hash_mismatch")
    return json.loads(part)
