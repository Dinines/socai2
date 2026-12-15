"""Share repeated, verified values only in a single question's synthesis input."""

import json
from collections import Counter, defaultdict

from .baseline_store import StoreError, encoded
from .investigation_summary_contracts import SharedValue, SynthesisCompression

SHARED_INPUTS = ("shared_values", "value_ref")
_SHARED = (
    "\n字段有 value_ref 时，按该键从 shared_values 读取原值。"
    "共享文字不代表同一次行为或独立证明。仍按各成员的时间、理由和字段 ref 核查，关系只引用原字段 ref。"
)


def _groups(materials):
    # A member split across packets can have different conditions or exceptions
    # elsewhere. Never infer equivalence from just the visible fragment.
    counts = Counter(m["alert"] for m in materials)
    matches = defaultdict(list)
    for item in materials:
        fields = item["fields"]
        if (
            counts[item["alert"]] != 1
            or item.get("new_alert_pending")
            or not fields
            or any(
                f["role"] != "observation"
                or f["direction"] != "support"
                or "value" not in f
                or set(f["uses"]) - {"support", "checked_support"}
                for f in fields
            )
        ):
            continue
        # Time, local rationale and all source refs remain on each member.
        # Compare the entire selected vector, with JSON types (false != 0).
        signature = encoded(
            [{k: v for k, v in f.items() if k not in {"ref", "reason"}} for f in fields]
        )
        matches[signature].append(fields)
    for members in matches.values():
        if len(members) > 1:
            yield from zip(*members, strict=True)


def share_observations(messages, user):
    """Mutate only the disposable projected view. Never touch a frozen packet."""
    materials = [m for packet in user["packets"] for m in packet["materials"]]
    values, groups = {}, []
    for fields in _groups(materials):
        key = f"v{len(groups) + 1}"
        value = fields[0]["value"]
        # Skip short columns even if another column could subsidize them.
        saved = len(encoded({"value": value})) - len(encoded({"value_ref": key}))
        if saved * len(fields) <= len(encoded({key: value})):
            continue
        values[key] = value
        groups.append(SharedValue(key=key, refs=[f["ref"] for f in fields]))
        for field in fields:
            del field["value"]
            field["value_ref"] = key
    if not groups:
        return messages, None
    user["shared_values"] = values
    compact = [
        {"role": "system", "content": messages[0]["content"] + _SHARED},
        {"role": "user", "content": encoded(user).decode()},
    ]
    before, after = len(encoded(messages)), len(encoded(compact))
    if after >= before:
        return messages, None
    direct, locators = [], []
    for item in materials:
        for field in item["fields"]:
            if "value_ref" not in field:
                (direct if "value" in field else locators).append(field["ref"])
    return compact, SynthesisCompression(
        before_bytes=before,
        after_bytes=after,
        groups=groups,
        direct_refs=direct,
        locator_refs=locators,
    )


def check_compression(request, step):
    """Verify the request's partition and measurements in DB and offline reads."""
    declared = "compression" in request
    enabled = step.phase == "synthesis" and "shared_values" in step.inputs
    if not enabled:
        if declared:
            raise StoreError("memory_batch_invalid")
        return
    wire = request["wire"]
    messages = wire.get("messages", wire.get("input"))
    if not declared and (not messages or not messages[0]["content"].endswith(_SHARED)):
        return
    if not declared or not messages[0]["content"].endswith(_SHARED):
        raise StoreError("memory_batch_invalid")
    summary = SynthesisCompression.model_validate(request["compression"])
    user = json.loads(messages[1]["content"])
    values = user.pop("shared_values")
    refs = []
    for packet in user["packets"]:
        for item in packet["materials"]:
            for field in item["fields"]:
                refs.append(field["ref"])
                if "value_ref" in field:
                    field["value"] = values[field.pop("value_ref")]
    original = [
        {"role": "system", "content": messages[0]["content"].removesuffix(_SHARED)},
        {"role": "user", "content": encoded(user).decode()},
    ]
    expected, metadata = share_observations(original, user)
    if (
        refs != step.field_refs
        or summary != metadata
        or encoded(expected) != encoded(messages)
    ):
        raise StoreError("memory_batch_invalid")
