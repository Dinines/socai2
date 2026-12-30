"""Known ingress administration stays backstage; fixtures are generated locally."""
import copy
import json
from pathlib import Path
from uuid import uuid4

import pytest
from app.socai2 import case_followup_input, case_model_boundary, runtime_policy
from app.socai2.baseline_context import Context, reference
from app.socai2.baseline_store import encoded
from app.socai2.case_c3_input_selection import select_rows
from test_socai2_case_material_mirrors import context, entries, material
from test_socai2_case_material_mirrors import (
    profile as profile,  # noqa: PLC0414 -- expose the shared pytest fixture
)

BACKEND = "$.raw_json.field_metadata.lake_ingress"
METADATA = "$.raw_json.field_metadata"
SOURCE = "$.raw_json.source"


def ingress_material():
    aid, original = material()
    original["raw_json"]["field_metadata"] = {
        "lake_ingress": {"schema_version": "socai2.lake-alert-input.v1", "lake_database": uuid4().hex,
            "lake_ref": {"event_id": str(uuid4()), "source_version": uuid4().hex},
            "source_subject_id": str(uuid4()), "source_event_id": str(uuid4())},
        "business_extension": {"text": uuid4().hex, "count": 0, "enabled": False, "observations": []},
        "lake_ingress_note": uuid4().hex}
    original["raw_json"]["raw_event"]["lake_ingress"] = {"label": uuid4().hex}
    return aid, original


def backend(row):
    path = row["ref"]["source_path"] or ""
    return path == BACKEND or path.startswith(BACKEND + ".")


def select(profile, rows, aid, required=()):
    return select_rows(rows, {"alerts": {aid: {"alert": {}}}}, profile.config,
                       profile.business["render"], [], required_refs=required)


def test_backend_selection_survives_c3_json_storage_and_c6(profile, tmp_path):
    aid, original = ingress_material()
    frozen = context(profile, aid, original)
    before = encoded(original)
    base = case_model_boundary.build(frozen, uuid4(), [], [], {aid: original})
    assert base["ready"]
    saved = tmp_path / "generated-input.json"
    saved.write_bytes(encoded(base))
    base = json.loads(saved.read_bytes())
    final = case_followup_input.build("C6", frozen, base, {})
    assert final["ready"]
    rows = base["input_ledger"]["records"]
    selected = {row["ref"]["source_path"]: row for row in rows if row["ref"]["type"] == "alert_material"}
    assert selected[METADATA + ".business_extension.count"]["value"] == 0
    assert selected[METADATA + ".business_extension.enabled"]["value"] is False
    assert selected[METADATA + ".business_extension.observations"]["value"] == []
    assert METADATA + ".lake_ingress_note" in selected
    assert "$.raw_json.raw_event.lake_ingress.label" in selected
    for view in (base, final):
        assert not any(backend(row) for row in view["source_map"].values())
        prompt = "\n".join(message["content"] for message in view["messages"])
        assert original["raw_json"]["field_metadata"]["lake_ingress"]["lake_database"] not in prompt
        assert original["raw_json"]["field_metadata"]["business_extension"]["text"] in prompt
        assert original["raw_json"]["raw_event"]["lake_ingress"]["label"] in prompt
        assert any(row["reason"] == "platform_material_metadata" and row["material_id"] == original["id"]
                   and row["path"] == BACKEND for row in view["omissions"] if "material_id" in row)
    for row in base["source_map"].values():
        if row["ref"]["type"] == "alert_material":
            assert any(source == row for source in final["source_map"].values())
    assert encoded(original) == before


@pytest.mark.parametrize("shape", ["versioned_partial_envelope", "unaddressable_parent"])
def test_material_provenance_and_dotted_business_keys_preserve_visible_siblings(profile, shape):
    aid, original = ingress_material()
    if shape == "versioned_partial_envelope":
        original["source_version"] = "socai2.fusion-material.v1"
        original["raw_json"].pop("identity_version")
    else:
        original["raw_json"]["field_metadata"]["unknown.business"] = uuid4().hex
    before = encoded(original)
    rows, _ = entries(profile, aid, original)
    selected = select(profile, rows, aid)
    assert not any(backend(row) for row in selected)
    if shape == "versioned_partial_envelope":
        assert any(row["ref"]["source_path"] == METADATA + ".business_extension.text" for row in selected)
    else:
        parent = next(row for row in selected if row["ref"]["source_path"] == METADATA)
        assert parent["original_value"] == original["raw_json"]["field_metadata"]
        assert parent["value"] == {k: v for k, v in parent["original_value"].items() if k != "lake_ingress"}
        assert parent["ref"]["role"] == "source_label"
        assert parent["alert_ids"] == [aid]
    assert encoded(original) == before


def test_empty_management_container_uses_existing_optional_selection(profile):
    aid, original = ingress_material()
    original["raw_json"]["field_metadata"] = {}
    rows, omissions = entries(profile, aid, original)
    assert not any(row["ref"]["source_path"] == METADATA for row in rows)
    assert any(row.get("path") == METADATA and row["reason"] == "configured_material_wrapper" for row in omissions)
    assert original["raw_json"]["field_metadata"] == {}


@pytest.mark.parametrize(("path", "dependency"), [
    (BACKEND + ".lake_database", "required"), (BACKEND + ".lake_ref", "human"),
    (None, "prior"), (BACKEND + ".lake_database.child", "required")])
def test_backend_dependencies_cannot_restore_platform_fields(profile, path, dependency):
    aid, original = ingress_material()
    rows, _ = entries(profile, aid, original)
    ref = reference("alert_material", original["id"], "source_label", path)
    required = [ref] if dependency == "required" else []
    if dependency != "required":
        value = {"source_refs": [ref]}
        rows.append({"id": "prior", "ref": reference("artifact", str(uuid4()), "prior_analysis"),
            "alert_ids": [aid], "value": copy.deepcopy(value), "original_value": value,
            "block": "triage" if dependency == "prior" else "background",
            **({"context_kind": "human_feedback"} if dependency == "human" else {})})
    selected = select(profile, rows, aid, required)
    assert not any(backend(row) for row in selected)
    assert any(row["ref"]["source_path"] == METADATA + ".business_extension.text" and row["alert_ids"] == [aid]
               for row in selected)
    assert not any(row["ref"]["source_path"] == SOURCE for row in selected)


def test_exact_reference_to_platform_source_is_unavailable(profile):
    aid, original = ingress_material()
    rows, _ = entries(profile, aid, original)
    ref = reference("alert_material", original["id"], "source_label", SOURCE)
    selected = select(profile, rows, aid, [ref])
    assert not any(row["ref"] == ref for row in selected)
    assert not any(backend(row) for row in selected)


def test_human_statement_survives_c3_and_c6_without_restoring_hidden_reference(profile, tmp_path):
    aid, original = ingress_material()
    before = encoded(original)
    raw = context(profile, aid, original).model_dump(mode="json")
    task_id = str(uuid4())
    ref = reference("alert_material", original["id"], "source_label", BACKEND + ".lake_database")
    raw["tasks"][task_id] = {"task_id": task_id, "usable_feedback": True, "limitations": [],
        "revision": {"result_text": uuid4().hex, "result_scope": copy.deepcopy(raw["scope"]),
            "result_source_refs": [ref]}}
    raw["citation_roles"][f"$.tasks.{task_id}.revision"] = "human_statement"
    frozen = Context.model_validate(raw)
    base = case_model_boundary.build(frozen, uuid4(), [], [], {aid: original})
    assert base["ready"]
    saved = tmp_path / "generated-human-input.json"
    saved.write_bytes(encoded(base))
    base = json.loads(saved.read_bytes())
    final = case_followup_input.build("C6", frozen, base, {})
    assert final["ready"]
    for view in (base, final):
        assert not any(row["ref"] == ref for row in view["source_map"].values())
        prompt = "\n".join(message["content"] for message in view["messages"])
        assert original["raw_json"]["field_metadata"]["lake_ingress"]["lake_database"] not in prompt
        assert raw["tasks"][task_id]["revision"]["result_text"] in prompt
        assert any(row["ref"]["role"] == "human_statement" and row["alert_ids"] == [aid]
                   for row in view["source_map"].values())
    assert encoded(original) == before


@pytest.mark.parametrize(("key", "paths"), [
    ("material_backend_paths", ["$.raw_json.field_metadata.*"]),
    ("material_backend_reference_paths", ["$.raw_json.field_metadata"])])
def test_profile_rejects_ambiguous_paths_and_unconfigured_reference_protection(profile, monkeypatch, key, paths):
    config = profile.config
    config["c3_input_selection"][key] = paths
    path = Path(runtime_policy.__file__).with_name("case-input-v1.json")
    read = Path.read_bytes
    monkeypatch.setattr(Path, "read_bytes", lambda file: encoded(config) if file == path else read(file))
    with pytest.raises(ValueError, match="case_material_backend_paths_invalid"):
        runtime_policy.load_case_profile({"profile": path.name})


@pytest.mark.parametrize(("business", "coverage"), [(False, False), (False, True), (True, True)])
def test_scope_routing_is_not_evidence_even_via_frozen_material(profile, business, coverage):
    from app.socai2.baseline_contracts import Question
    from app.socai2.baseline_store import digest

    aid, original = material()
    original["raw_json"] = None
    original["ocsf_json"] = {"activity": {"source": uuid4().hex}}
    routing = {key: uuid4().hex for key in (
        "source", "source_namespace", "source_identity_key", "tenant_id", "connector_type", "connector_id")}
    routing.update(source="lyc_" + routing["source"], connector_type="lyc_" + routing["connector_type"])
    extension = {"extension": {"source": uuid4().hex, "count": 0, "enabled": False, "items": []}} if business else {}
    # The second projection removes coverage metadata even for explicitly referenced parents.
    original["source_scope"] = {**routing, **extension}
    if coverage:
        original["source_scope"].update(kind="original", complete=True)
    before = encoded(original)
    raw = context(profile, aid, original).model_dump(mode="json")
    task_id, statement = str(uuid4()), uuid4().hex
    refs = [reference("alert_material", original["id"], "source_label", path)
            for path in ("$.source_scope", "$.source_scope.source")]
    raw["tasks"][task_id] = {"task_id": task_id, "usable_feedback": True, "limitations": [],
        "revision": {"result_text": statement, "result_scope": raw["scope"], "result_source_refs": refs}}
    raw["citation_roles"][f"$.tasks.{task_id}.revision"] = "human_statement"
    frozen = Context.model_validate(raw)
    question = Question(id="detection_facts", text="核对已有观察。", scope=frozen.scope,
                        evidence_requirements=[], state="open", answer=None, evidence_refs=[], limitations=[])
    frozen = frozen.model_copy(update={"questions": [question]})
    base = json.loads(encoded(case_model_boundary.build(frozen, uuid4(), [], [], {aid: original})))
    deep = case_followup_input.build("Deep", frozen, base, {}, question_id=question.id)
    final = case_followup_input.build("C6", frozen, base, {})
    for view in (base, deep, final):
        assert view["ready"]
        prompt = "\n".join(m["content"] for m in view["messages"])
        assert all(value not in prompt for value in routing.values())
        if view is not deep:
            assert statement in prompt
        assert original["ocsf_json"]["activity"]["source"] in prompt
        if business:
            assert extension["extension"]["source"] in prompt
        refs = [s for s in view["source_map"].values() if s["ref"]["source_path"] == "$.source_scope"]
        assert len(refs) == int(business)
        assert all(s["alert_ids"] == [aid] and s["ref"]["role"] == "source_label" for s in refs)
        hidden = {o["path"]: o["value_sha256"] for o in view["omissions"]
                  if o.get("material_id") == original["id"] and o["reason"] == "platform_material_metadata"}
        assert all(hidden["$.source_scope." + key] == digest(value) for key, value in routing.items())
    if business:
        row, = [r for r in base["input_ledger"]["records"] if r["ref"]["source_path"] == "$.source_scope"]
        assert encoded(row["value"]) == encoded(extension)
        assert row["original_value"] == original["source_scope"]
    identity = str(uuid4())
    fields = [{"source_path": path, "value": value, "transform": "identity", "conflict": False}
              for path, value in [("$.source_scope", original["source_scope"]),
                                  ("$.source_scope.source", routing["source"]),
                                  ("$.ocsf_json.activity.source", original["ocsf_json"]["activity"]["source"])]]
    payload = {"type": "materials", "members": {aid: {"material_id": original["id"], "fields": fields}}}
    registry = case_followup_input.Sources(frozen, base,
        {identity: {"content_json": payload, "schema_version": case_followup_input.EVIDENCE_SCHEMA}}, {})
    for i in range(3):
        ref = reference("artifact", identity, "observation", f"$.members.{aid}.fields.{i}")
        assert (registry.resolve({"ref": ref, "alert_ids": [aid]}) is None) == (i < 2)
    assert encoded(original) == before
