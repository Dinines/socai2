"""Incident selection and actual coverage must survive the Case model boundary."""
import copy
import json
from uuid import uuid4

import pytest
import test_socai2_case_model_boundary as base
from app.socai2.case_incident_scope import freeze
from socai2_test_incident_scope import attach

configured, sample = base.configured, base.sample


def test_diagnosis_of_one_member_is_not_associated_with_all_three(sample):
    iid, item = next(iter(sample["context"]["incidents"].items()))
    selected = [item["member_ids"][0]]
    attach(item, sample["context"]["alerts"], selected=selected)
    # This is a controlled input variation, never a rewrite of the saved source.
    original = copy.deepcopy(sample)
    context, prepared = base.prepared_sample(sample)
    conclusion = next(row for row in prepared["source_map"].values()
                      if row["ref"]["source_path"] == f"$.incidents.{iid}.diagnosis.diagnosis.conclusion")
    assert len(context.alerts) == 3
    assert conclusion["alert_ids"] == selected
    assert conclusion["original_scope"]["alert_ids"] == selected
    assert sample == original


def test_unresolved_counts_as_covered_but_not_reviewed_does_not(sample):
    iid, item = next(iter(sample["context"]["incidents"].items()))
    selected = item["member_ids"][:2]
    attach(item, sample["context"]["alerts"], selected=selected, covered=selected[:1])
    context, prepared = base.prepared_sample(sample)
    actual = context.incidents[iid].diagnosis_scope["analysis_coverage"]
    assert (actual["analyzed_count"], actual["unresolved_count"], actual["not_analyzed_count"]) == (0, 1, 1)
    conclusion = next(row for row in prepared["source_map"].values()
                      if row["ref"]["source_path"] == f"$.incidents.{iid}.diagnosis.diagnosis.conclusion")
    assert conclusion["alert_ids"] == selected[:1]
    assert conclusion["original_scope"]["alert_ids"] == selected


@pytest.mark.parametrize("missing", ["source", "selection", "coverage", "fingerprint", "overlap"])
def test_unavailable_scope_keeps_case_material_without_inventing_coverage(sample, missing):
    iid, item = next(iter(sample["context"]["incidents"].items()))
    members = sample["context"]["alerts"]
    source = attach(item, members)
    if missing == "source":
        source = None
    elif missing == "selection":
        source["content_json"].pop("input_selection")
        from app.socai2.baseline_store import digest, encoded
        source["sha256"] = item["diagnosis"]["source_fingerprint"] = digest(source["content_json"])
        source["size_bytes"] = len(encoded(source["content_json"]))
    elif missing == "coverage":
        item["diagnosis"]["diagnosis"].pop("delivery_assessment")
    elif missing == "fingerprint":
        item["diagnosis"]["source_fingerprint"] = "wrong"
    else:
        source = attach(item, [], selected=[str(uuid4())])
    item["diagnosis_scope"], reasons = freeze(iid, item["diagnosis"], source, members)
    item["diagnosis_usable"] = bool(item["diagnosis_scope"] and item["diagnosis_scope"]["case_covered_alert_ids"])
    assert reasons
    context, prepared = base.prepared_sample(sample)
    assert len(context.alerts) == 3 and prepared["ready"]
    assert not any(row["ref"]["source_path"].startswith(f"$.incidents.{iid}.diagnosis")
                   for row in prepared["source_map"].values())


def test_cross_case_finding_scope_survives_c3_and_followup(sample):
    from app.socai2 import case_followup_input as inputs
    from app.socai2.model_input_view import source_members

    iid, item = next(iter(sample["context"]["incidents"].items()))
    own, outside = item["member_ids"][0], str(uuid4())
    selected = [own, outside]
    item["member_ids"].append(outside)
    item["diagnosis"]["diagnosis"]["findings"][0]["scope"]["alert_ids"] = selected
    attach(item, sample["context"]["alerts"], selected=selected)
    context, prepared = base.prepared_sample(sample)
    levels = prepared["input_ledger"]["presented_program_facts"]["incident_severities"]
    assert any(value.get("outside_case_missing_member_count") == 1 for value in levels.values())
    path = f"$.incidents.{iid}.diagnosis.diagnosis.findings.0"
    row = next(row for row in prepared["input_ledger"]["records"] if row["ref"]["source_path"] == path)
    assert row["alert_ids"] == [own]
    assert row["original_scope"]["alert_ids"] == selected
    assert source_members(context, row["ref"], {}) == [own]
    assert inputs.scope_metadata(row)["original_scope"]["alert_ids"] == selected
    from app.socai2.case_output_adapter import restore_current
    answer = base.answer_for(prepared, context)
    answer["questions"][0]["evidence_ids"] = [row["id"]]
    previous = {"analysis": json.loads(restore_current(json.dumps(answer), prepared["case_boundary"])),
                "source_map": prepared["source_map"], "validation": "structure_scope_sources_checked"}
    for stage in ("Deep", "C6"):
        followup = inputs.build(stage, context, prepared, {}, previous=previous, prior_id=uuid4(),
                                question_id=context.questions[0].id if stage == "Deep" else None)
        assert followup["ready"]
        inherited = next(r for r in followup["followup_boundary"]["records"] if r["ref"] == row["ref"])
        assert inherited["alert_ids"] == [own]
        assert inherited["original_scope"]["alert_ids"] == selected


def test_outside_event_finding_is_reopened_only_for_its_frozen_question(sample):
    from app.socai2 import case_followup_input
    from app.socai2.baseline_context import reference
    from app.socai2.case_output_adapter import restore_current

    iid, incident = next(iter(sample["context"]["incidents"].items()))
    inside, outside = incident["member_ids"][0], str(uuid4())
    incident["member_ids"].append(outside)
    finding = incident["diagnosis"]["diagnosis"]["findings"][0]
    marker = str(uuid4())
    finding["scope"]["alert_ids"] = [outside]
    finding["statement"] = marker
    attach(incident, sample["context"]["alerts"], selected=[inside, outside])
    context, base_view = base.prepared_sample(sample)

    def text(view):
        return "\n".join(m["content"] for m in view["messages"])

    ref = reference("artifact", sample["context_id"], "prior_analysis",
                    f"$.incidents.{iid}.diagnosis.diagnosis.findings.0")
    assert marker not in text(base_view)
    assert ref not in [s["ref"] for s in base_view["source_map"].values()]
    assert any(o.get("ref") == ref and o["reason"] == "incident_analysis_outside_frozen_case"
               for o in base_view["omissions"])
    assert marker not in json.dumps(base_view["omissions"])
    target, neighbor = [q.id for q in context.questions if q.id != "coverage"][:2]
    # A previously accepted answer may still refer to a source offered by an older C3 view.
    answer = base.answer_for(base_view, context)
    next(q for q in answer["questions"] if q["id"] == target)["evidence_ids"] = ["archived"]
    previous = {"analysis": json.loads(restore_current(json.dumps(answer), base_view["case_boundary"])),
                "source_map": {**base_view["source_map"], "archived": {"ref": ref, "alert_ids": []}},
                "validation": "structure_scope_sources_checked"}
    artifacts = {sample["context_id"]: {"schema_version": context.schema_version,
                                        "content_json": context.model_dump(mode="json")}}

    def follow(key, originals):
        view = case_followup_input.build("Deep", context, base_view, originals,
            previous=previous, prior_id=uuid4(), question_id=key)
        assert view["ready"]
        return view

    selected = follow(target, artifacts)
    admitted, = (r for r in selected["source_map"].values() if r["ref"] == ref)
    assert marker in text(selected) and admitted["alert_ids"] == []
    assert admitted["original_scope"] == finding["scope"]
    other = follow(neighbor, artifacts)
    assert marker not in text(other) and all(r["ref"] != ref for r in other["source_map"].values())
    missing = follow(target, {})
    assert marker not in text(missing)
    assert any(d["original_source"]["ref"] == ref and d["visible_id"] is None
               for d in missing["followup_boundary"]["dependencies"] if d["original_source"])

    changed = copy.deepcopy(artifacts)
    revised = changed[sample["context_id"]]["content_json"]["incidents"][iid]["diagnosis"]["diagnosis"]["findings"][0]
    revised["statement"] = str(uuid4())
    drifted = follow(target, changed)
    assert all(r["ref"] != ref for r in drifted["source_map"].values())
    assert marker not in text(drifted) and revised["statement"] not in text(drifted)
    previous["source_map"]["archived"]["ref"] = {**ref, "row_keys": ["another-row"]}
    mismatched = follow(target, artifacts)
    assert marker not in text(mismatched)
    assert any(d["old_id"] == "archived" and d["visible_id"] is None
               for d in mismatched["followup_boundary"]["dependencies"])
    previous["source_map"]["archived"]["ref"] = ref

    # The same scoped finding can also be named by the question itself.
    raw_question = next(q for q in sample["context"]["questions"] if q["id"] == target)
    raw_question["evidence_refs"] = [ref]
    context, base_view = base.prepared_sample(sample)
    assert marker in text(base_view)
    assert marker in text(follow(target, artifacts)) and marker not in text(follow(neighbor, artifacts))
    from app.socai2.case_c3_passages import select_passages

    for target_state in ("unresolved", "answered"):
        prior = {"questions": [{"id": target, "state": target_state}, {"id": neighbor, "state": "unresolved"}]}
        messages, sources = select_passages(base_view, base_view["messages"], prior, ["followups"])
        assert (marker in messages[0]["content"]) == (target_state == "unresolved")
        assert any(r["ref"] == ref for r in sources.values()) == (target_state == "unresolved")
    raw_question["evidence_refs"] = [{**ref, "role": "observation"}]
    context, base_view = base.prepared_sample(sample)
    assert marker not in text(base_view)
    assert any(o.get("question_id") == target and o["reason"] == "question_incident_reference_unavailable"
               for o in base_view["omissions"])


@pytest.mark.parametrize("via", ["counterevidence", "human_statement"])
def test_frozen_question_can_cite_an_intermediate_source_for_an_outside_finding(sample, via):
    from app.socai2 import case_followup_input
    from app.socai2.baseline_context import reference

    raw = sample["context"]
    iid, incident = next(iter(raw["incidents"].items()))
    inside, outside = incident["member_ids"][0], str(uuid4())
    incident["member_ids"].append(outside)
    findings = incident["diagnosis"]["diagnosis"]["findings"]
    findings[0].update(scope={**findings[0]["scope"], "alert_ids": [outside]}, statement=str(uuid4()))
    path = f"$.incidents.{iid}.diagnosis.diagnosis.findings"
    outside_ref = reference("artifact", sample["context_id"], "prior_analysis", path + ".0")
    if via == "counterevidence":
        related = {**copy.deepcopy(findings[0]), "id": "related-finding", "statement": str(uuid4()),
                   "scope": {**findings[0]["scope"], "alert_ids": [inside]}, "counterevidence": [outside_ref]}
        intermediate = reference("artifact", sample["context_id"], "prior_analysis", f"{path}.{len(findings)}")
        findings.append(related)
    else:
        task_id = str(uuid4())
        revision = {"id": str(uuid4()), "task_id": task_id, "revision": 1, "state": "completed",
                    "result_text": str(uuid4()), "result_scope": {**raw["scope"], "alert_ids": [inside]},
                    "result_source_refs": [outside_ref]}
        raw["tasks"][task_id] = {"task_id": task_id, "revision": revision, "usable_feedback": True, "limitations": []}
        intermediate = reference("artifact", sample["context_id"], "human_statement", f"$.tasks.{task_id}.revision")
    attach(incident, raw["alerts"], selected=[inside, outside])
    raw["citation_roles"][intermediate["source_path"]] = intermediate["role"]
    owner, neighbor = [q for q in raw["questions"] if q["id"] != "coverage"][:2]
    owner["evidence_refs"] = [intermediate]
    context, prepared = base.prepared_sample(sample)
    assert prepared["ready"]
    assert findings[0]["statement"] in prepared["messages"][1]["content"]
    for q in (owner, neighbor):
        view = case_followup_input.build("Deep", context, prepared, {}, question_id=q["id"])
        present = q["id"] == owner["id"]
        assert view["ready"] and (findings[0]["statement"] in view["messages"][1]["content"]) == present
        outside_sources = [r for r in view["source_map"].values() if r["ref"] == outside_ref]
        assert len(outside_sources) == int(present)
        if present:
            assert outside_sources[0]["alert_ids"] == [] and outside_sources[0]["original_scope"]["alert_ids"] == [outside]
