"""Exercise the retained I unit path, including C3 ledgers saved before coverage filtering."""
import copy
import json
from uuid import uuid4

import pytest
import test_socai2_case_model_boundary as base
from app.socai2 import baseline_model_view, case_followup_input
from app.socai2.baseline_context import Context, reference
from app.socai2.case_output_adapter import restore_current
from app.socai2.case_update_inputs import business_view, unchanged
from app.socai2.model_input_view import source_members
from socai2_test_incident_scope import attach

configured, sample = base.configured, base.sample


def retained(sample, *, outside=False):
    raw = sample["context"]
    iid, item = next(iter(raw["incidents"].items()))
    local, unread = item["member_ids"][:2]
    reviewed = str(uuid4()) if outside else local
    if outside:
        item["member_ids"].append(reviewed)
    selected = [reviewed, unread]
    source = attach(item, raw["alerts"], selected=selected, covered=[reviewed], unresolved=[reviewed])
    diagnosis = item["diagnosis"]
    item["diagnosis_freshness"] = "current"
    item["analysis_material"] = {
        "incident_id": iid, "input_selection": source["content_json"]["input_selection"],
        "source_run_id": source["source_run_id"],
        "input": {"id": source["input_artifact_id"], "sha256": source["sha256"]},
        "receipt": {"delivery": {"state": "partial"}, "use": {"conclusion_available": True}},
        "units": [
            {"path": "$.members[1]", "kind": "finding", "scope": {"alert_ids": [unread]},
             "value": {"state": "not_reviewed"}, "source_refs": []},
            {"path": "$.diagnosis.conclusion", "kind": "incident", "scope": {"alert_ids": selected},
             "value": diagnosis["diagnosis"]["conclusion"], "source_refs": []},
            {"path": "$.findings[0]", "kind": "finding", "scope": {"alert_ids": selected},
             "value": {"statement": diagnosis["diagnosis"]["findings"][0]["statement"]}, "source_refs": []},
        ],
    }
    paths = [f"$.incidents.{iid}.analysis_material.units.{index}.value" for index in range(3)]
    # The original C1 role table alone is not proof of eligibility.
    raw["citation_roles"].update(dict.fromkeys(paths, "prior_analysis"))
    return item, paths, selected


def by_path(prepared):
    return {row["ref"]["source_path"]: row for row in prepared["input_ledger"]["records"]}


def test_partial_retained_aggregate_uses_reviewed_intersection_through_followup(sample):
    item, paths, selected = retained(sample)
    original = copy.deepcopy(item)
    context, prepared = base.prepared_sample(sample)
    records = by_path(prepared)
    assert paths[0] not in records
    judgment = records[paths[1]]
    assert judgment["alert_ids"] == [selected[0]]
    assert judgment["original_scope"]["alert_ids"] == selected
    assert judgment["analyzed_alert_ids"] == [selected[0]]
    assert prepared["source_map"][judgment["id"]]["alert_ids"] == [selected[0]]
    assert source_members(context, judgment["ref"], {}) == [selected[0]]
    assert source_members(context, {**judgment["ref"], "role": "observation"}, {}) == []
    assert records[paths[2]]["alert_ids"] == sorted(selected)
    assert item == original
    assert any("本案关联=" in m["content"] for m in prepared["messages"])
    answer = base.answer_for(prepared, context)
    answer["questions"][0]["evidence_ids"] = [judgment["id"]]
    prior = {"analysis": json.loads(restore_current(json.dumps(answer), prepared["case_boundary"])),
             "source_map": prepared["source_map"], "validation": "structure_scope_sources_checked"}
    # Older C3 ledgers may still carry selected IDs as owners.
    judgment["alert_ids"] = selected
    judgment.pop("analyzed_alert_ids")
    for stage in ("Deep", "C6"):
        later = case_followup_input.build(stage, context, prepared, {}, previous=prior,
            prior_id=uuid4(), question_id=context.questions[0].id if stage == "Deep" else None)
        assert later["ready"]
        row = next(r for r in later["followup_boundary"]["records"] if r["ref"] == judgment["ref"])
        assert row["alert_ids"] == [selected[0]]
        assert row["analyzed_alert_ids"] == [selected[0]]
        assert row["original_scope"]["alert_ids"] == selected
        assert any("本案关联=" in m["content"] for m in later["messages"])
        assert judgment["alert_ids"] == selected


@pytest.mark.parametrize("gap", ["outside", "missing", "origin", "coverage", "not_available"])
def test_unverified_aggregate_cannot_become_shared_or_restored(sample, gap):
    item, paths, selected = retained(sample, outside=gap == "outside")
    if gap == "missing":
        item["diagnosis_scope"] = None
    elif gap == "origin":
        item["diagnosis_scope"]["source_run_id"] = str(uuid4())
    elif gap == "coverage":
        item["diagnosis"]["diagnosis"]["delivery_assessment"]["member_coverage"]["missing_ids"] = selected
    elif gap == "not_available":
        item["analysis_material"]["receipt"]["use"]["conclusion_available"] = False
    context, prepared = base.prepared_sample(sample)
    ref = reference("artifact", sample["context_id"], "prior_analysis", paths[1])
    assert source_members(context, ref, {}) == []
    assert not any(r["ref"] == ref for r in baseline_model_view.candidates(context, sample["context_id"], []))
    assert paths[1] not in by_path(prepared)
    assert not any(r["ref"] == ref for r in prepared["source_map"].values())
    finding = by_path(prepared)[paths[2]]
    assert finding["original_scope"]["alert_ids"] == selected
    assert finding["alert_ids"] == sorted(set(selected) & set(context.alerts))
    artifacts = {sample["context_id"]: {"schema_version": "socai2.baseline-context.v1",
                                       "content_json": context.model_dump(mode="json")}}
    registry = case_followup_input.Sources(context, prepared, artifacts, [])
    assert registry.resolve({"ref": ref, "alert_ids": selected}) is None
    assert Context.model_validate_json(context.model_dump_json()) == context


def test_only_reviewed_member_receives_overall_opinions_without_changing_update_signal(sample):
    item, paths, selected = retained(sample)
    material = item["analysis_material"]
    material["units"].extend({**material["units"][1], "path": "$." + key, "value": {key: None}}
                             for key in ("severity_opinion", "business_verdict"))
    iid = material["incident_id"]
    material["business_view"] = {"member_ids": selected, "content": [], "conclusion_available": True}
    context = Context.model_validate(sample["context"])
    old = context.model_copy(deep=True)
    for index in (3, 4):
        path = paths[1].replace(".units.1.", f".units.{index}.")
        ref = reference("artifact", sample["context_id"], "prior_analysis", path)
        context.citation_roles[path] = "prior_analysis"
        assert source_members(context, ref, {}) == [selected[0]]
    context.alerts.pop(selected[0])
    context.incidents[iid] = context.incidents[iid].model_copy(update={
        "diagnosis_usable": False, "diagnosis_scope": {**item["diagnosis_scope"], "case_covered_alert_ids": []}})
    assert source_members(context, ref, {}) == []
    assert unchanged(old, business_view(context), incident_ids={iid})


def test_only_the_linked_question_recovers_an_outside_retained_finding(sample):
    item, paths, selected = retained(sample, outside=True)
    unit = item["analysis_material"]["units"][2]
    unit["scope"] = {"alert_ids": [selected[0]]}
    unit["value"]["statement"] = str(uuid4())
    context, prepared = base.prepared_sample(sample)
    ref = reference("artifact", sample["context_id"], "prior_analysis", paths[2])
    assert paths[2] not in by_path(prepared)
    assert any(r.get("ref") == ref and r["reason"] == "incident_analysis_outside_frozen_case"
               for r in prepared["omissions"])
    target, other = [q.id for q in context.questions if q.id != "coverage"][:2]
    answer = base.answer_for(prepared, context)
    next(q for q in answer["questions"] if q["id"] == target)["evidence_ids"] = ["archived"]
    prior = {"analysis": json.loads(restore_current(json.dumps(answer), prepared["case_boundary"])),
             "source_map": {**prepared["source_map"], "archived": {"ref": ref, "alert_ids": []}},
             "validation": "structure_scope_sources_checked"}
    artifacts = {sample["context_id"]: {"schema_version": context.schema_version,
                                       "content_json": context.model_dump(mode="json")}}
    for qid in (target, other):
        later = case_followup_input.build("Deep", context, prepared, artifacts, previous=prior,
                                         prior_id=uuid4(), question_id=qid)
        assert later["ready"]
        rows = [row for row in later["source_map"].values() if row["ref"] == ref]
        assert len(rows) == int(qid == target)
        if rows:
            assert rows[0]["alert_ids"] == []
            assert rows[0]["original_scope"] == unit["scope"]
        assert any(unit["value"]["statement"] in m["content"] for m in later["messages"]) == (qid == target)


def test_old_diagnosis_and_saved_ledger_cannot_restore_conflicting_coverage(sample):
    from app.socai2.case_followup_selection import rebind_incidents

    iid, item = next(iter(sample["context"]["incidents"].items()))
    raw = sample["context"]
    attach(item, raw["alerts"])
    _, old = base.prepared_sample(sample)
    path = f"$.incidents.{iid}.diagnosis.diagnosis.conclusion"
    ref = by_path(old)[path]["ref"]
    original = copy.deepcopy(old)
    directory = item["diagnosis"]["diagnosis"]["delivery_assessment"]["member_coverage"]
    directory["not_reviewed_ids"] = directory["analyzed_ids"][:1]
    context, new = base.prepared_sample(sample)
    assert source_members(context, ref, {}) == []
    assert path not in by_path(new)
    rebound = rebind_incidents(old, context)
    assert path not in by_path(rebound)
    assert original == old
    artifacts = {sample["context_id"]: {"schema_version": context.schema_version,
                                       "content_json": context.model_dump(mode="json")}}
    registry = case_followup_input.Sources(context, rebound, artifacts, [])
    assert registry.resolve({"ref": ref, "alert_ids": directory["expected_ids"]}) is None


def test_legacy_member_placeholder_is_a_gap_even_if_its_state_says_unresolved(sample):
    iid, item = next(iter(sample["context"]["incidents"].items()))
    reviewed, unread = item["member_ids"][:2]
    attach(item, sample["context"]["alerts"], covered=[reviewed])
    findings = item["diagnosis"]["diagnosis"]["findings"]
    unseen = findings[0]
    unseen.update(id="member:" + unread, state="unresolved", limitations=["member_coverage:not_reviewed"])
    unseen["scope"]["alert_ids"] = [unread]
    context, prepared = base.prepared_sample(sample)
    path = f"$.incidents.{iid}.diagnosis.diagnosis.findings.0"
    ref = reference("artifact", sample["context_id"], "prior_analysis", path)
    assert path not in by_path(prepared)
    assert source_members(context, ref, {}) == []
    assert by_path(prepared)[f"$.incidents.{iid}.diagnosis.diagnosis.conclusion"]["alert_ids"] == [reviewed]


def test_old_ledger_with_ineligible_retained_judgment_cannot_reintroduce_it(sample):
    from app.socai2.case_followup_selection import rebind_incidents

    item, paths, selected = retained(sample)
    _, old = base.prepared_sample(sample)
    saved = by_path(old)[paths[1]]
    saved["alert_ids"] = selected
    item["diagnosis_scope"] = None
    context = Context.model_validate(sample["context"])
    assert paths[1] not in by_path(rebind_incidents(old, context))
    assert saved["alert_ids"] == selected
