"""C3 structural projection and restoration; immutable recorded inputs, no network."""
import copy
import json
from datetime import datetime
from pathlib import Path
from uuid import UUID

import pytest
from app.socai2 import baseline_analysis_contract as contract
from app.socai2 import case_model_boundary as boundary
from app.socai2 import case_output_adapter as adapter
from app.socai2 import case_query_snapshot as queries
from app.socai2 import runtime_policy
from app.socai2.baseline_context import Context
from app.socai2.baseline_store import StoreError
from jsonschema import Draft202012Validator
from jsonschema import ValidationError as SchemaError
from socai2_test_incident_scope import attach as attach_incident_scope

from tools.testdata.case_io_eval.fixtures import load

ROOT = Path(__file__).resolve().parents[3]
POLICY = ROOT / "deploy/local-investigation/investigation-policy-case-v1.toml"


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setenv("SOCAI2_INVESTIGATION_POLICY", str(POLICY))
    runtime_policy.active_policy.cache_clear()
    yield runtime_policy.active_policy()
    runtime_policy.active_policy.cache_clear()


@pytest.fixture
def sample(configured):
    config = json.loads((ROOT / "tools/testdata/case_io_eval/config.json").read_text())
    sample = load(ROOT, config)
    raw = sample["context"]
    raw["query_receipts_version"] = queries.VERSION
    raw["case_input_profile"] = configured.case_io.identity
    for aid, item in raw["alerts"].items():
        item["triage_run_state"] = "completed"
        item["queries"] = copy.deepcopy(sample["query_source"]["triage_queries"].get(aid, []))
        for row in item["queries"]:
            row.update(output_artifact_id=row["id"], step_kind="tool",
                       step_state=row["content_json"]["state"], source_run_state="completed")
    for iid, item in raw["incidents"].items():
        if not item["diagnosis_usable"]:
            continue
        diagnosis, base = item["diagnosis"], f"$.incidents.{iid}.diagnosis"
        attach_incident_scope(item, raw["alerts"])
        paths = [base + ".summary"]
        paths += [base + ".diagnosis." + key for key in ("conclusion", "limitations") if key in diagnosis["diagnosis"]]
        paths += [base + f".diagnosis.findings.{i}" for i in range(len(diagnosis["diagnosis"].get("findings", [])))]
        paths += [base + f".open_questions.{i}" for i in range(len(diagnosis.get("open_questions", [])))]
        raw["citation_roles"].update(dict.fromkeys(paths, "prior_analysis"))
    raw["citation_roles"].update(queries.roles(raw))
    return sample


def prepared_sample(sample):
    context = Context.model_validate(sample["context"])
    value = boundary.build(context, sample["context_id"], [], [], sample["materials"],
                           execution_time=sample["run"]["started_at"], run_id=sample["run"]["id"])
    assert value["ready"], value["reason"]
    return context, value


def test_mixed_old_knowledge_hits_remain_traceable_without_entering_c3(sample):
    from uuid import uuid4

    from app.socai2.baseline_enrichment import citation_roles
    from app.socai2.baseline_enrichment_sources import selectors

    context = Context.model_validate(sample["context"])
    key = selectors(context, "knowledge")[0]
    artifact_id = str(uuid4())
    valid = {"record_id": str(uuid4()), "object_key": key["object_key"], "namespace": key["namespace"],
             "match_basis": "english_full_text_current_runbook", "record": {"content": "A bounded guide."},
             "purpose": "investigation_guidance", "content_sha256": "a" * 64}
    missing = [("content_sha256", "purpose"), ("content_sha256",), ("purpose",), ("record_id",)]
    rows = [{k: v for k, v in valid.items() if k not in fields} for fields in missing] + [valid]
    for i, row in enumerate(rows[:-1]):
        row["record"] = {"content": f"Unverified document {i}."}
    receipt = {"tool_name": "knowledge", "state": "completed", "returned_rows": len(rows), "rows": rows,
               "actual_args": {"scope": {"alert_ids": list(context.alerts)}, "parameters": {"selectors": [key]}}}
    original = copy.deepcopy(receipt)
    prepared = boundary.build(context, sample["context_id"], [(artifact_id, receipt, citation_roles(receipt))],
                              [], sample["materials"], execution_time=sample["run"]["started_at"],
                              run_id=sample["run"]["id"])
    assert prepared["ready"] and receipt == original
    omitted = {o["ref"]["source_path"]: o["missing_fields"] for o in prepared["omissions"]
               if o["reason"] == "knowledge_metadata_incomplete"}
    assert omitted == {f"$.rows.{i}": list(fields) for i, fields in enumerate(missing)}
    prompt = next(m["content"] for m in prepared["messages"] if m["role"] == "user")
    assert all(row["record"]["content"] not in prompt for row in rows[:-1])
    assert prompt.count(valid["record"]["content"]) == 1
    selected, = [s for s in prepared["source_map"].values() if s.get("knowledge") and s["ref"]["id"] == artifact_id]
    assert selected["ref"]["source_path"] == "$.rows.4" and selected["query_alert_ids"] == key["alert_ids"]
    origin, = selected["knowledge"]["origins"]
    assert origin["query_alert_ids"] == key["alert_ids"] and origin["source_paths"] == key["source_paths"]


def answer_for(prepared, context):
    aliases = {aid: alias for aid, alias in prepared["case_boundary"]["member_aliases"].items() if aid in context.alerts}
    own = {aid: next(sid for sid, item in prepared["source_map"].items()
                    if item["alert_ids"] == [aid] and item["ref"]["role"] == "observation") for aid in aliases}
    return {"summary": "Synthetic unresolved analysis.",
        "members": [{"alert_id": alias, "state": "unresolved", "summary": "Synthetic observation needs context.",
                     "evidence_ids": [own[aid]], "limitations": ["Synthetic only."]} for aid, alias in aliases.items()],
        "questions": [{"id": q.id, "state": "unresolved", "answer": "Needs evidence.",
                       "evidence_ids": [], "limitations": ["Synthetic only."]} for q in context.questions
                      if not (prepared["case_boundary"].get("program_output")
                              and "coverage_facts" in prepared["case_boundary"] and q.id == "coverage")],
        "findings": [], "domains": [{"name": name, "applicability": "undetermined", "reason": "Needs evidence.",
                                     "alert_ids": [], "finding_ids": [], "limitations": ["Synthetic only."]}
                                    for name in contract.DOMAINS], "conflicts": [], "followups": []}


def test_c1_copy_references_resolve_exact_roles_without_mutating_sources(sample):
    original = copy.deepcopy(sample)
    context, prepared = prepared_sample(sample)
    assert sample == original
    copied = [r for r in prepared["input_ledger"]["records"] if "original_reference" in r]
    assert len({r["original_reference"]["id"] for r in copied}) == 9
    for row in copied:
        ref = row["ref"]
        assert ref["id"] == sample["context_id"]
        value = sample["context"]
        for part in ref["source_path"][2:].split("."):
            value = value[int(part)] if isinstance(value, list) else value[part]
        if ref["source_path"].endswith(".content_json"):
            assert all(value[k] == row["original_value"][k] for k in ("tool_name", "state", "returned_rows"))
        else:
            assert value == row["original_value"]
        assert context.citation_roles[ref["source_path"]] == ref["role"]
    assert prepared["input_ledger"]["record_counts"]["finding"] == 8
    assert prepared["input_ledger"]["record_counts"]["question"] == 2
    assert prepared["input_ledger"]["query_supplement_was_in_original_c1"] is True
    for item in sample["context"]["incidents"].values():
        if not item["diagnosis_usable"]:
            continue
        refs = item["diagnosis"]["diagnosis"].get("source_refs", [])
        conclusion = item["diagnosis"]["diagnosis"].get("conclusion")
        prior = next(r for r in prepared["input_ledger"]["records"]
                     if r["block"] == "incident" and r["original_value"] == (conclusion or item["diagnosis"]["summary"]))
        if conclusion:
            assert not any(r["ref"]["source_path"].endswith(".diagnosis.summary")
                           for r in prepared["input_ledger"]["records"] if r["block"] == "incident")
        assert prior["incident_source_refs"] == refs
        resolved = prior["prior_reference_resolution"]
        assert len(resolved["visible"]) + len(resolved["not_visible"]) == len(refs)


@pytest.mark.parametrize("field,value", [("output_artifact_id", "wrong"), ("source_run_state", "failed"),
    ("step_kind", "model"), ("step_state", "running"), ("run_id", "wrong"), ("sha256", "wrong")])
def test_query_receipt_identity_step_and_digest_are_required(sample, field, value):
    row = next(a for a in sample["context"]["alerts"].values() if a["queries"])["queries"][0]
    row[field] = value
    with pytest.raises(StoreError):
        queries.source(sample["context"])


def test_old_snapshot_does_not_fetch_or_invent_receipts(sample):
    raw = sample["context"]
    raw.pop("query_receipts_version")
    with pytest.raises(StoreError, match="case_queries_without_version"):
        queries.source(raw)
    for row in raw["alerts"].values():
        row.pop("queries")
    assert queries.source(raw) == {}
    raw["query_receipts_version"] = "future-version"
    with pytest.raises(StoreError, match="case_query_version_unsupported"):
        queries.source(raw)


def test_profile_drift_does_not_silently_rebuild_frozen_input(sample):
    sample["context"]["case_input_profile"]["sha256"] = "changed"
    with pytest.raises(StoreError, match="case_input_profile_changed"):
        prepared_sample(sample)


def test_database_material_types_have_same_business_view(sample):
    _, expected = prepared_sample(sample)
    for material in sample["materials"].values():
        for key in ("id", "tenant_id", "alert_id"):
            material[key] = UUID(material[key])
        material["received_at"] = datetime.fromisoformat(material["received_at"])
    _, actual = prepared_sample(sample)
    assert actual["messages"] == expected["messages"]
    assert actual["source_map"] == expected["source_map"]


def test_aliases_restore_only_structural_fields_and_partial_review_is_retained(sample):
    context, prepared = prepared_sample(sample)
    answer = answer_for(prepared, context)
    answer["summary"] = "Original text A1 stays as authored."
    fmt = adapter.output_format(prepared, context, {})
    Draft202012Validator(fmt["json_schema"]["schema"]).validate(answer)
    parsed = adapter.parse(json.dumps(answer), prepared, context, {})
    assert {str(m.alert_id) for m in parsed.members} == set(context.alerts)
    assert parsed.summary == answer["summary"]
    answer["members"][0]["evidence_ids"] = ["nonexistent-source"]
    with pytest.raises(contract.AnalysisRejected, match="source_not_in_model_input"):
        adapter.parse(json.dumps(answer), prepared, context, {})
    review = adapter.CaseReview(prepared, context, {})
    partial = review.partial(json.dumps(answer))
    assert partial.members[0].state == "not_analyzed"
    assert all(m.state == "unresolved" for m in partial.members[1:])
    assert len(review.details["diagnostics"]) == 1


def test_correction_feedback_and_conditional_tool_schema_use_same_short_namespace(sample):
    context, prepared = prepared_sample(sample)
    messages, sources = boundary.messages(prepared, context, [])
    assert messages[-1]["content"].startswith("[可用调查工具｜程序提供]")
    assert messages[-1]["content"].endswith("本轮无可用查询候选。")
    assert all(not c["available"] for c in prepared["tool_presentation"]["original_catalog"]["capabilities"])
    assert sources == prepared["source_map"]
    assert prepared["tool_presentation"]["text"] == messages[-1]["content"]
    answer = answer_for(prepared, context)
    answer["members"][0].update(state="analyzed", evidence_ids=[])
    feedback = adapter.CaseReview(prepared, context, {}).feedback(json.dumps(answer))
    assert feedback["errors"][0]["subject_id"] == "A1"
    assert all(a.startswith("A") for s in feedback["allowed_sources"] for a in s["alert_ids"])
    bindings = sample["request"]["binding_map"]
    assert bindings
    key, binding = next(iter(bindings.items()))
    aliases = prepared["case_boundary"]["member_aliases"]
    answer["followups"] = [{"question_id": context.questions[0].id,
        "alert_ids": [aliases[a] for a in binding["alert_ids"]], "mode": "query", "binding_id": key,
        "priority": "decision_critical", "objective": "Synthetic check.", "required_evidence": "Synthetic evidence.",
        "source_ids": [], "object_keys": []}]
    validator = Draft202012Validator(adapter.output_format(prepared, context, bindings)["json_schema"]["schema"])
    validator.validate(answer)
    answer["followups"][0]["binding_id"] = None
    with pytest.raises(SchemaError):
        validator.validate(answer)


def test_c3_task_selection_keeps_judgments_and_explicit_dependencies(configured):
    from app.socai2.baseline_context import reference
    from app.socai2.case_c3_input_selection import select_rows

    def row(sid, path, value, block="incident", **extra):
        return {"id": sid, "ref": reference("artifact", "frozen-context", "prior_analysis", path),
                "value": copy.deepcopy(value), "original_value": copy.deepcopy(value), "block": block,
                "alert_ids": ["member"], **extra}

    overview = row("overview", "$.incidents.i.diagnosis.summary", "Original overview.")
    conclusion = row("conclusion", "$.incidents.i.diagnosis.diagnosis.conclusion", "Needs business authorization.")
    fallback = row("fallback", "$.incidents.other.diagnosis.summary", "Only available prior explanation.")
    unavailable = row("unavailable", "$.prior_results.old", {"conclusion_state": "unavailable"},
                      "background", context_kind="prior_result")
    cited = {**copy.deepcopy(unavailable), "id": "cited", "ref": reference("artifact", "frozen-context", "prior_analysis", "$.prior_results.cited")}
    finding = row("finding", "$.incidents.i.diagnosis.diagnosis.findings.0",
                  {"statement": "Original opposing judgment.", "counterevidence": [cited["ref"]]}, "finding")
    limits = row("limits", "$.incidents.i.diagnosis.diagnosis.limitations",
                 ["Original business limitation.", "structure_scope_sources_checked_not_truth_proven",
                  "triage_not_used:member:unavailable", "Unknown limitation remains."])
    empty = row("empty", "$.incidents.empty.diagnosis.diagnosis.limitations", [])
    program_only = row("program_only", "$.incidents.program.diagnosis.diagnosis.limitations", ["member_coverage:unresolved"])
    required_empty = row("required_empty", "$.incidents.required.diagnosis.diagnosis.limitations", [])
    finding["original_value"]["counterevidence"].append(required_empty["ref"])
    scope = {"alert_ids": ["member", "outside"], "object_keys": ["business-object"], "window_start": "2026-11-13T00:00:00Z",
             "limitations": ["frozen_incident_members_only", "Original business scope."]}
    finding["value"]["declared_scope"] = copy.deepcopy(scope)
    finding["original_scope"] = copy.deepcopy(scope)
    finding["value"]["limitations"] = ["member_coverage:unresolved", "member_coverage:unknown_future_state",
                                        "原文包含 member_coverage:unresolved，不改写这句话。"]
    business_empty = row("business_empty", "$.raw_json.business", {"items": [], "count": 0, "enabled": False}, "material")
    rows = [overview, conclusion, fallback, unavailable, cited, finding, limits, empty, program_only, required_empty, business_empty]
    before = copy.deepcopy(rows)
    context = {"alerts": {"member": {"alert": {}, "triage_freshness": "unavailable"}}}
    selected = select_rows(rows, context, configured.case_io.config, configured.case_io.business["render"], [])
    assert {r["id"] for r in selected} == {"conclusion", "fallback", "cited", "finding", "limits", "required_empty", "business_empty"}
    assert next(r for r in selected if r["id"] == "limits")["value"] == ["Original business limitation.", "Unknown limitation remains."]
    kept_finding = next(r for r in selected if r["id"] == "finding")
    assert kept_finding["value"]["declared_scope"] == {**scope, "limitations": ["Original business scope."]}
    assert kept_finding["original_scope"] == scope
    assert kept_finding["value"]["limitations"] == ["member_coverage:unknown_future_state",
                                                  "原文包含 member_coverage:unresolved，不改写这句话。"]
    assert next(r for r in selected if r["id"] == "business_empty")["value"] == business_empty["value"]
    assert all(r["original_value"] == next(o for o in before if o["id"] == r["id"])["original_value"] for r in selected)
    # An explicit retained H attachment overrides the optional overview omission.
    kept = select_rows(copy.deepcopy(before), context, configured.case_io.config,
                       configured.case_io.business["render"], [], required_refs=[overview["ref"], program_only["ref"]])
    assert any(r["id"] == "overview" for r in kept)
    assert next(r for r in kept if r["id"] == "program_only")["value"] == []


def test_c3_history_selection_keeps_cited_catalog_and_opposing_feedback(configured):
    from app.socai2.baseline_context import reference
    from app.socai2.case_c3_input_selection import select_rows

    def row(sid, path, value, role="source_label", version="v1"):
        return {"id": sid, "ref": reference("artifact", "history-receipt", role, path),
                "value": copy.deepcopy(value), "original_value": copy.deepcopy(value), "block": "query",
                "alert_ids": [], "query_alert_ids": ["member"], "record_alert_ids": ["external"],
                "membership_basis": "history_record_outside_case", "query_record_identity": [sid, version, ""]}

    receipt = row("receipt", None, {"tool_name": "history"}, "execution_receipt")
    catalog = {"record": {"title": "Catalog only", "severity": "medium"}, "match_basis": "internal"}
    rows = [receipt, row("drop", "$.rows.0", catalog), row("support", "$.rows.1", catalog),
            row("counter", "$.rows.2", catalog),
            row("human", "$.rows.3.record.feedback", {"actor": {"user_id": "internal", "name_snapshot": "值班分析员"},
                "rationale": "This was not authorized.", "approved": False, "attempts": 0, "exceptions": []}, "human_statement"),
            row("business", "$.rows.4", {"record": {"title": "Extension", "approved": False, "attempts": 0, "exceptions": []}})]
    finding = row("finding", "$.finding", {"support": [rows[2]["ref"]], "counterevidence": [rows[3]["ref"]]}, "prior_analysis")
    finding["block"] = "finding"
    rows.append(finding)
    # The overall I conclusion may cite a catalog independently of findings/questions.
    overall_catalog = row("overall", "$.rows.5", catalog)
    overall = row("incident", "$.incident.summary", "Original overall conclusion.", "prior_analysis")
    overall.update(block="incident", incident_source_refs=[overall_catalog["ref"]])
    rows.extend([overall_catalog, overall])
    # Same record identity, different full version must not retain a catalog-only version.
    rows[1]["query_record_identity"][:2] = ["same-alert", "catalog-version"]
    rows[4]["query_record_identity"][:2] = ["same-alert", "feedback-version"]
    # A cited, separately visible judgment must not retain its catalog wrapper.
    parent = row("parent", "$.rows.6", catalog)
    child = row("child", "$.rows.6.record.triage", {"verdict": "needs_review", "rationale": "Original historical judgment."},
                "prior_analysis")
    child["query_record_identity"] = ["parent", "v1", "record.triage"]
    finding["original_value"]["support"].append(child["ref"])
    # Without a separately visible child, keep the parent that carries the dependency.
    unresolved_parent = row("parent_fallback", "$.rows.7", catalog)
    finding["original_value"]["support"].append(reference("artifact", "history-receipt", "source_label", "$.rows.7.record.title"))
    rows.extend([parent, child, unresolved_parent])
    original = copy.deepcopy(rows)
    omissions = []
    selected = select_rows(rows, {"alerts": {}}, configured.case_io.config,
                           configured.case_io.business["render"], omissions)
    assert {r["id"] for r in selected} == {"receipt", "support", "counter", "human", "business", "finding", "overall", "incident",
                                         "child", "parent_fallback"}
    human = next(r for r in selected if r["id"] == "human")
    assert human["value"] == {"actor": {"name_snapshot": "值班分析员"}, "rationale": "This was not authorized.",
                              "approved": False, "attempts": 0, "exceptions": []}
    for current in selected:
        old = next(r for r in original if r["id"] == current["id"])
        assert all(current[k] == old[k] for k in ("ref", "original_value", "alert_ids", "query_alert_ids", "record_alert_ids"))
    assert [o["source_id"] for o in omissions if o["reason"] == "history_catalog_only"] == ["drop", "parent"]
    from app.socai2.case_c3_input_selection import describe
    assert "案件外历史参考" in describe(child, lambda _: "X1")


def test_c3_knowledge_and_material_projection_keeps_business_values(configured):
    from app.socai2.baseline_context import reference
    from app.socai2.case_c3_input_selection import select_rows

    content = "Compare parent process and command output; a start event alone is insufficient."
    card = {"record": {"id": "internal", "title": "Technical guidance", "content": content,
                       "tags": ["index-tag"], "chunk_index": 0, "chunk_total": 1},
            "applicability": {"state": "applicable", "matched": ["process"], "query_facets": {"internal": True},
                              "conditions": {"process": ["shell"], "enabled": False}},
            "purposes": [{"purpose": "technical_explanation", "purpose_label": "技术解释", "use": "internal instruction"}],
            "match_basis": "cosine", "limitations": ["internal"], "extensions": {"count": 0, "enabled": False, "items": []}}

    def row(sid, value, path, role="source_label", material=False):
        return {"id": sid, "ref": reference("alert_material" if material else "artifact", "material" if material else "query", role, path),
                "value": copy.deepcopy(value), "original_value": copy.deepcopy(value), "alert_ids": ["member"],
                "block": "material" if material else "background_query", **({} if material else {"knowledge": {"part": "card"}})}

    rows = [row("knowledge", card, "$.rows.0"), row("fact", "shell", "$.ocsf_json.process.name", "observation", True),
            row("text", '{"process":{"name":"shell"},"count":0,"enabled":false,"items":[]}', "$.raw_text", "observation", True)]
    original = copy.deepcopy(rows)
    selected = select_rows(rows, {"alerts": {}}, configured.case_io.config, configured.case_io.business["render"], [])
    assert selected[0]["value"] == {"record": {"title": "Technical guidance", "content": content},
        "applicability": {"conditions": {"process": ["shell"], "enabled": False}},
        "purposes": [{"purpose_label": "技术解释"}], "extensions": {"count": 0, "enabled": False, "items": []}}
    assert selected[2]["value"] == {"count": 0, "enabled": False, "items": []}
    assert [r["original_value"] for r in selected] == [r["original_value"] for r in original]
