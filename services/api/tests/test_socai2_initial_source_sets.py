"""The ordinary first C3 may shorten its wire but cannot change legal citations."""

from copy import deepcopy
from types import SimpleNamespace

import pytest
import test_socai2_case_followup_boundary as case_io
from app.socai2.baseline_execution_schema import (
    compact_execution_wire,
    initial_source_wire,
)
from app.socai2.baseline_reasoning import reasoning_body, request_body
from app.socai2.baseline_store import encoded
from app.socai2.runtime_policy import active_policy
from jsonschema import Draft202012Validator

configured, sample = case_io.configured, case_io.sample


def expanded(wire):
    """Compare every position after provider adaptation and definition aliasing."""
    schema = (wire["text"]["format"] if "text" in wire else wire["response_format"]["json_schema"])["schema"]
    Draft202012Validator.check_schema(schema)
    definitions = schema.get("$defs", {})

    def resolve(node):
        if isinstance(node, list):
            return [resolve(child) for child in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            value = resolve(definitions[node["$ref"].removeprefix("#/$defs/")])
            rest = {k: v for k, v in node.items() if k != "$ref"}
            return {"allOf": [value, resolve(rest)]} if rest else value
        result = {k: resolve(v) for k, v in node.items() if k != "$defs"}
        if result.keys() == {"anyOf"} and all(
            v.keys() == {"type", "enum"} and v["type"] == "string" for v in result["anyOf"]
        ):
            result = {"type": "string", "enum": [s for v in result["anyOf"] for s in v["enum"]]}
        if result.keys() == {"type", "enum"} and result["type"] == "string":
            values = result["enum"]
            assert values and len(set(values)) == len(values)
            result["enum"] = sorted(values)
        return result

    return resolve(schema)


@pytest.mark.parametrize("provider,profile", [
    ("chat_completions", "standard"), ("chat_completions", "vllm_grammar_v1"),
    ("deepseek_responses", "standard"),
])
def test_initial_wire_preserves_roles_and_scope(sample, provider, profile):
    context, base, _ = case_io.fixture(sample)
    fmt = case_io.case_output_adapter.output_format(base, context, {})
    frozen = deepcopy(fmt)
    gateway = SimpleNamespace(model=active_policy().model.alias, provider=provider, schema_profile=profile)
    old = reasoning_body(gateway, "C3", base["messages"], fmt, wire_transform=compact_execution_wire)
    stage, new = request_body(gateway, "C3", base, fmt, wire_transform=compact_execution_wire)
    assert stage == "C3" and frozen == fmt
    assert expanded(old) == expanded(new)
    assert len(encoded(new)) <= len(encoded(old))
    if provider == "chat_completions":
        assert len(encoded(new)) < len(encoded(old))
    field = "text" if provider == "deepseek_responses" else "response_format"
    assert all(new[key] == old[key] for key in old.keys() - {field})


def test_only_first_c3_uses_the_candidate(sample):
    context, base, _ = case_io.fixture(sample)
    fmt = case_io.case_output_adapter.output_format(base, context, {})
    gateway = SimpleNamespace(model=active_policy().model.alias)
    for code, meter, extra in [
        ("C3", "C3", {"case_group": {"purpose": "local_analysis"}}),
        ("C3", "C3", {"case_group": {"purpose": "cross_group_synthesis"}}),
        ("C3", "C3", {"correction": {}}), ("C3", "C3", {"section_completion": {}}),
        ("C3.reanalysis", "C3", {}), ("C6", "C6", {}), ("C4.deep", "Deep", {}),
    ]:
        canonical = reasoning_body(gateway, meter, base["messages"], fmt, wire_transform=compact_execution_wire)
        stage, result = request_body(gateway, code, {**base, **extra}, fmt, wire_transform=compact_execution_wire)
        assert stage == meter and encoded(result) == encoded(canonical)


def test_no_change_or_incompatible_schema_keeps_original():
    original = {"messages": []}

    def must_not_need_a_second_format(_):
        pytest.fail("No smaller eligible schema")

    for schema in [
        {}, {"$defs": None}, {"$defs": {"SourceId": {"type": "integer", "enum": [1]}}},
        {"$defs": {k: {"type": "string", "enum": ["one"]} for k in ("SourceId", "EvidenceSourceId")}},
    ]:
        fmt = {"json_schema": {"schema": schema}}
        assert initial_source_wire(original, fmt, must_not_need_a_second_format) is original
    shared = {"type": "string", "enum": [str(i) for i in range(96)]}
    fmt = {"json_schema": {"schema": {"$defs": {"SourceId": shared, "EvidenceSourceId": shared}}}}
    frozen = deepcopy(fmt)

    def incompatible(_):
        raise ValueError("provider_does_not_support_union")

    assert initial_source_wire(original, fmt, incompatible) is original
    assert initial_source_wire(original, fmt, lambda f: {"response_format": f}) is original
    assert frozen == fmt
