"""Only grouped synthesis may share exact sets of source identifiers."""

from copy import deepcopy
from types import SimpleNamespace
from uuid import uuid4

import pytest
import test_socai2_case_followup_boundary as case_io
from app.socai2.baseline_store import encoded
from app.socai2.case_group_contract import synthesis_format
from app.socai2.model_protocol import prepare_request
from jsonschema import Draft202012Validator

configured, sample = case_io.configured, case_io.sample
PARTS = [["A"], ["B"]]


def compact(fmt, *, relation=False):
    edges = [{"id": "R1", "left": "A", "right": "B"}] if relation else []
    return synthesis_format(fmt, {"members": {"A": {}, "B": {}}, "relations": edges}, PARTS)


def wire(fmt, provider, profile):
    gateway = SimpleNamespace(provider=provider, schema_profile=profile)
    body = prepare_request(gateway, {"response_format": fmt, "messages": [], "model": "offline",
                                     "max_tokens": 1, "temperature": 0})
    return (body["text"]["format"] if "text" in body else body["response_format"]["json_schema"])["schema"]


def locations(schema):
    defs = schema["$defs"]
    yield defs["SourceId"]
    yield defs["Conflict"]["properties"]["evidence_ids"]["items"]
    observed = next(v for v in defs["Finding"]["anyOf"] if v["properties"]["state"]["enum"] == ["observed"])
    yield observed["properties"]["support_ids"]["items"]
    if "EvidenceSourceId" in defs:
        yield defs["EvidenceSourceId"]
        yield schema["properties"]["severity_opinion"]["properties"]["source_refs"]["items"]


@pytest.mark.parametrize("stage", ["C3", "C6"])
@pytest.mark.parametrize("relation", [True, False])
def test_grouped_schema_preserves_exact_roles_after_provider_conversion(sample, stage, relation):
    context, base, prior = case_io.fixture(sample)
    if stage == "C3":
        fmt = case_io.case_output_adapter.output_format(base, context, {})
    else:
        comparison = {"state": "initial", "result_id": None}
        prepared = case_io.inputs.build("C6", context, base, {}, previous=prior, prior_id=uuid4(),
                                        extra={"comparison": comparison})
        fmt = case_io.outputs.final_format(prepared, context, comparison)
    original = deepcopy(fmt)
    grouped = compact(fmt, relation=relation)
    assert original == fmt
    assert ("group_checks" in grouped["json_schema"]["schema"]["properties"]) == relation
    for provider, profile in (("chat_completions", "standard"), ("chat_completions", "vllm_grammar_v1"),
                              ("deepseek_responses", "standard")):
        before, after = wire(original, provider, profile), wire(grouped, provider, profile)
        Draft202012Validator.check_schema(after)
        assert "DirectObservationId" in after["$defs"]
        field = "analysis" if stage == "C6" else "questions"
        assert before["properties"][field] == after["properties"][field]
        assert after["$defs"]["Answer"] == before["$defs"]["Answer"]
        if stage == "C6":
            assert after["$defs"]["Conclusion"] == before["$defs"]["Conclusion"]
        for key, value in before["$defs"]["Conflict"]["properties"]["evidence_ids"].items():
            if key != "items":
                assert after["$defs"]["Conflict"]["properties"]["evidence_ids"][key] == value
        if not relation and provider == "chat_completions":
            assert len(encoded(after)) < len(encoded(before))
        validator = Draft202012Validator(after)
        ids = before["$defs"]["SourceId"]["enum"]
        for previous, current in zip(locations(before), locations(after), strict=True):
            validate = validator.evolve(schema=current).is_valid
            assert {s for s in ids if validate(s)} == set(previous["enum"])
            assert not any(validate(s) for s in ("", ids[0] + " ", False, 0, None))


def plain(values):
    return {"type": "string", "enum": values}


def standalone(defs):
    return {"json_schema": {"schema": {"$defs": defs, "properties": {}, "required": []}}}


def test_reuse_disjoint_difference_as_literal_values_and_equal_sets_without_an_empty_branch():
    values = [f"named.{i}/~key" for i in range(32)]
    for additions in ([], ['quoted"source', "extra", "name[0]"]):
        fmt = standalone({"SourceId": plain(values + additions), "EvidenceSourceId": plain(values)})
        schema = compact(fmt)["json_schema"]["schema"]
        node = schema["$defs"]["SourceId"]
        if additions:
            assert node["anyOf"][1] == plain(additions)
        else:
            assert node == {"$ref": "#/$defs/EvidenceSourceId"}
        validate = Draft202012Validator(schema).evolve(schema=node).is_valid
        assert all(validate(s) for s in values + additions)
        assert not validate("named.32/~key")


@pytest.mark.parametrize("child", [
    plain([]), plain(["unrelated"]), plain([False]), plain(["K1", "K1"]),
    {"type": "string", "enum": ["K1"], "minLength": 4}, {"$ref": "#/$defs/Unknown"},
])
def test_non_literal_or_unrelated_definitions_are_preserved(child):
    fmt = standalone({"SourceId": plain([f"K{i}" for i in range(32)]), "EvidenceSourceId": child})
    assert compact(fmt) == fmt
