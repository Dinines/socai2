"""Question-scoped evidence in the native one-question boundary."""
import copy
import json
from uuid import UUID, uuid4

import pytest
import test_socai2_case_followup_boundary as boundary
from app.socai2 import case_followup_input as inputs
from app.socai2 import case_model_boundary, case_output_adapter
from app.socai2.baseline_context import Context
from app.socai2.baseline_contracts import EvidenceRef
from app.socai2.baseline_enrichment import citation_roles
from app.socai2.case_followup_loader import question_projections

configured, sample = boundary.configured, boundary.sample


def query(question, member, fields):
    values = [{"name": name, "value": value, "source_path": "$.raw." + name,
               "transform": "identity", "conflict": False} for name, value in fields]
    body = {"type": "query_projection", "binding_id": "bound", "question_id": question, "state": "completed",
            "reason": None, "alert_ids": [member], "observed_rows_in_bounded_fetch": int(bool(values)),
            "truncated": False, "limitations": [], "receipt_id": str(uuid4()),
            "rows": [{"receipt_row": 0, "semantics": {"fields": values}}] if values else []}
    return {"id": str(uuid4()), "schema_version": inputs.EVIDENCE_SCHEMA, "content_json": body, "sha256": inputs.digest(body)}


def prepare(context, base, prior, question, projections, reused=(), *, returned=None):
    material = {"catalog": {"bindings": {"bound": {"tool_name": "network_connections", "hostname": "host",
                "scope": {"window_start": None, "window_end": None}}}}}
    result = inputs.build("Deep", context, base, {p["id"]: p for p in projections}, previous=prior,
                          prior_id=uuid4(), question_id=question, material=material,
                          projections=projections, reused_projections=reused, returned_projection_id=returned)
    assert result["ready"]
    return result


def test_only_the_actual_deep_continuation_defers_objects_indexed_to_another_question(sample):
    context = Context.model_validate(sample["context"])
    first, second = context.questions[:2]
    member = str(first.scope.alert_ids[0])
    materials = copy.deepcopy(sample["materials"])
    event = {"device": {"hostname": "registered"}, "src_endpoint": {"hostname": "participant"}, "time": 0,
             "unclassified": {"count": 0, "active": False}}
    materials[member].update(ocsf_json=event, raw_json=copy.deepcopy(event))
    declared = EvidenceRef.model_validate(inputs.reference("alert_material", materials[member]["id"], "observation",
                                                          "$.ocsf_json.time"))
    second = second.model_copy(update={"evidence_refs": [declared]})
    context = context.model_copy(update={"questions": [first, second, *context.questions[2:]]})
    base = case_model_boundary.build(context, sample["context_id"], [], [], materials)
    rows = {r["ref"]["source_path"]: r for r in base["input_ledger"]["records"]
            if r["block"] == "material" and r["alert_ids"] == [member]}
    own = rows["$.ocsf_json.src_endpoint.hostname"]["id"]
    sibling = rows["$.ocsf_json.device.hostname"]["id"]
    index = base["case_boundary"]["c3_passages"]
    index["question_sources"] = {first.id: [own], second.id: [sibling, rows["$.ocsf_json.time"]["id"]]}
    current = query(first.id, member, [("dest_ip", "192.0.2.8")])
    earlier = query(first.id, member, [])
    sources = [earlier, current]
    baseline = prepare(context, base, None, first.id, sources)
    def recalc():
        return prepare(context, base, None, first.id, sources, returned=current["id"])
    def paths(view):
        return {s["ref"]["source_path"] for s in view["source_map"].values()
                if s["ref"]["type"] == "alert_material" and s["alert_ids"] == [member]}
    mirrors = {"$.raw_json.device.hostname", "$.ocsf_json.device.hostname"}
    actual = recalc()
    assert mirrors <= paths(baseline) and paths(actual) == paths(baseline) - mirrors
    assert {o["ref"]["source_path"] for o in actual["omissions"]
            if o["reason"] == "object_indexed_to_other_question"} == mirrors
    returned = [f for f in actual["followup_boundary"]["query_facts"] if f.get("returned_this_iteration")]
    assert [f["artifact_id"] for f in returned] == [current["id"]]
    groups = actual["followup_boundary"]["presentation"]["groups"]
    assert actual["source_map"][groups[0][0]]["ref"]["id"] == current["id"]
    assert "本轮新返回" in actual["messages"][1]["content"] and "本轮新返回" not in baseline["messages"][1]["content"]
    assert paths(prepare(context, base, None, first.id, sources, returned=earlier["id"])) == paths(baseline)
    with pytest.raises(inputs.StoreError, match="deep_returned_projection_unavailable"):
        prepare(context, base, None, second.id, sources, returned=current["id"])

    answer = boundary.answer_for(base, context)
    answer["findings"] = [{"id": "F1", "state": "unresolved", "statement": "The object still needs verification.",
                           "alert_ids": [base["case_boundary"]["member_aliases"][member]], "support_ids": [],
                           "counter_ids": [], "alternatives": [], "limitations": ["Attribution is unresolved."]}]
    prior = {"analysis": json.loads(case_output_adapter.restore_current(json.dumps(answer), base["case_boundary"])),
             "source_map": dict(base["source_map"]), "validation": "structure_scope_sources_checked"}
    prior["source_map"]["counter"] = {"ref": rows["$.raw_json.device.hostname"]["ref"], "alert_ids": [member]}
    prior["analysis"]["findings"][0]["counter_ids"] = ["counter"]
    restored = prepare(context, base, prior, first.id, sources, returned=current["id"])
    assert mirrors <= paths(restored)
    field = current["content_json"]["rows"][0]["semantics"]["fields"][0]
    field.update(source_path="$.ocsf_json.device.hostname", name="device_name", value="different")
    current["sha256"] = inputs.digest(current["content_json"])
    assert mirrors <= paths(recalc())
    field["value"] = "registered"
    current["sha256"] = inputs.digest(current["content_json"])
    assert paths(recalc()).isdisjoint(mirrors)
    index.pop("question_sources")
    assert paths(recalc()) == paths(baseline)


@pytest.mark.parametrize("state", ["failed", "unknown", "skipped"])
def test_deep_returned_projection_requires_a_completed_result_in_scope(sample, state):
    context, base, prior = boundary.fixture(sample)
    question = context.questions[0].id
    projection = query(question, next(iter(context.alerts)), [])
    data = projection["content_json"]
    data.update(state=state, observed_rows_in_bounded_fetch=None)
    projection["sha256"] = inputs.digest(data)
    with pytest.raises(inputs.StoreError, match="deep_returned_projection_unavailable"):
        prepare(context, base, prior, question, [projection], returned=projection["id"])


@pytest.mark.parametrize(("state", "count", "outcome"), [
    ("completed", 0, "empty"), ("failed", None, "failed"),
    ("skipped", None, "not_queried"), ("unknown", None, "unknown"),
])
def test_background_status_follows_its_visible_rows_or_exact_prior_reference(sample, state, count, outcome):
    context = Context.model_validate(sample["context"])
    hit_id, hit, roles = boundary.background_query_example(context)[0]
    selected_id, sibling_id = str(uuid4()), str(uuid4())
    no_rows = {**hit, "state": state, "returned_rows": count, "rows": []}
    enrichment = [(hit_id, hit, roles), (selected_id, no_rows, citation_roles(no_rows)),
                  (sibling_id, copy.deepcopy(no_rows), citation_roles(no_rows))]
    before = copy.deepcopy(enrichment)
    base = case_model_boundary.build(context, sample["context_id"], enrichment, [], sample["materials"])
    answer = boundary.answer_for(base, context)
    receipt_refs = {row["ref"]["id"]: sid for sid, row in base["source_map"].items()
                    if row["ref"]["role"] == "execution_receipt"}
    first, second = context.questions[:2]
    assert first.scope == second.scope
    answer["questions"][0]["evidence_ids"] = [receipt_refs[selected_id]]
    answer["questions"][1]["evidence_ids"] = []
    prior = {"analysis": json.loads(case_output_adapter.restore_current(json.dumps(answer), base["case_boundary"])),
             "source_map": base["source_map"], "validation": "structure_scope_sources_checked"}
    for question, expected in ((first, {hit_id: "data", selected_id: outcome}), (second, {hit_id: "data"})):
        result = prepare(context, base, prior, question.id, [])
        sources = result["source_map"]
        rows = result["followup_boundary"]["records"]
        statuses = result["followup_boundary"]["background_status"]
        selected = {sources[s["source_id"]]["ref"]["id"]: s["outcome"] for s in statuses}
        assert selected == expected and len(statuses) == len(expected)
        for status in statuses:
            sid = status["source_id"]
            ref = sources[sid]["ref"]
            assert ref == base["source_map"][receipt_refs[ref["id"]]]["ref"]
            assert sources[sid]["alert_ids"] == base["source_map"][receipt_refs[ref["id"]]]["alert_ids"]
            assert sum(line.startswith("[" + sid + "] ") for line in result["messages"][1]["content"].splitlines()) == 1
        assert any(r["ref"]["id"] == hit_id and r["ref"]["source_path"] == "$.rows.0" for r in rows)
        omitted = {o["ref"]["id"] for o in result["omissions"] if o["reason"] == "background_receipt_not_used_by_question"}
        assert omitted == {hit_id, selected_id, sibling_id} - expected.keys()
        assert all(s["ref"]["id"] not in omitted for s in sources.values())
    final = inputs.build("C6", context, base, {}, previous=prior, prior_id=uuid4())
    assert final["ready"]
    assert {s["ref"]["id"] for s in final["source_map"].values() if s["ref"]["role"] == "execution_receipt"} >= {
        hit_id, selected_id, sibling_id}
    assert enrichment == before


def test_background_row_restored_as_counterevidence_keeps_its_receipt_and_scope(sample):
    context = Context.model_validate(sample["context"])
    member, other = list(context.alerts)[:2]
    first = context.questions[0]
    first = first.model_copy(update={"scope": first.scope.model_copy(update={"alert_ids": [UUID(member)]})})
    context = context.model_copy(update={"questions": [first, *context.questions[1:]]})
    hit_id, hit, roles = boundary.background_query_example(context)[0]
    hit["actual_args"]["scope"]["alert_ids"] = [other]
    hit["actual_args"]["parameters"]["selectors"][0]["alert_ids"] = [other]
    base = case_model_boundary.build(context, sample["context_id"], [(hit_id, hit, roles)], [], sample["materials"])
    answer = boundary.answer_for(base, context)
    answer["findings"] = [{"id": "F1", "state": "unresolved", "statement": "Attribution is unresolved.",
                           "alert_ids": [base["case_boundary"]["member_aliases"][member]],
                           "support_ids": [], "counter_ids": [], "alternatives": [], "limitations": ["Attribution needs review."]}]
    prior = {"analysis": json.loads(case_output_adapter.restore_current(json.dumps(answer), base["case_boundary"])),
             "source_map": base["source_map"], "validation": "structure_scope_sources_checked"}
    field = next(r for r in base["input_ledger"]["records"] if r["ref"]["id"] == hit_id and r["ref"]["source_path"])
    assert field["alert_ids"] == [other]
    unused = prepare(context, base, prior, first.id, [])
    assert not any(s["ref"]["id"] == hit_id for s in unused["source_map"].values())
    prior["analysis"]["findings"][0]["counter_ids"].append(field["id"])
    used = prepare(context, base, prior, first.id, [])
    previous = next(r for r in used["followup_boundary"]["records"] if r["block"] == "C3")
    counter_id = previous["value"]["findings"][0]["counter_ids"][-1]
    assert used["source_map"][counter_id]["ref"] == field["ref"]
    assert used["source_map"][counter_id]["alert_ids"] == [other]
    status, = used["followup_boundary"]["background_status"]
    receipt = used["source_map"][status["source_id"]]
    assert receipt["ref"]["id"] == hit_id and receipt["alert_ids"] == [other]
    assert status["outcome"] == "data"


def test_same_scope_questions_select_their_own_queries_and_keep_exact_counterfield(sample):
    context, base, prior = boundary.fixture(sample)
    first, second = context.questions[:2]
    assert first.scope == second.scope
    member = next(iter(context.alerts))
    hit = query(first.id, member, [("dest_ip", "192.0.2.1"), ("observed_count", 0), ("extensions", [])])
    other = query(second.id, member, [("dest_ip", "192.0.2.2"), ("approval_recorded", False)])
    empty = query(second.id, member, [])
    projections = [other, empty, hit]
    ref = inputs.reference("artifact", other["id"], "observation", "$.rows.0.semantics.fields.1")
    prior["source_map"]["opposing-field"] = {"ref": ref, "alert_ids": [member]}
    prior["analysis"]["findings"][0]["counter_ids"].append("opposing-field")
    one = prepare(context, base, prior, first.id, projections)
    two = prepare(context, base, prior, second.id, projections)
    for prepared, expected in ((one, [hit]), (two, [other, empty])):
        facts = prepared["followup_boundary"]["query_facts"]
        assert [f["artifact_id"] for f in facts] == [p["id"] for p in expected]
        assert all(f["question_relation"] == "direct" for f in facts)
        for fact, projection in zip(facts, expected, strict=True):
            assert prepared["source_map"][fact["receipt_source_id"]]["ref"]["id"] == projection["id"]
            assert fact["observed_rows_in_bounded_fetch"] == len(projection["content_json"]["rows"])
    rows = one["followup_boundary"]["records"]
    linked, = [r for r in rows if r["ref"]["id"] == other["id"]]
    earlier = next(r for r in rows if r["block"] == "C3")
    assert linked["id"] in earlier["value"]["findings"][0]["counter_ids"]
    assert linked["ref"] == ref and linked["value"]["value"] is False and linked["alert_ids"] == [member]
    assert linked["membership_basis"] == "query_binding_only"
    direct = [r["value"] for r in rows if r["block"] == "query"]
    assert [(f["name"], f["value"]) for f in direct] == [("dest_ip", "192.0.2.1"), ("observed_count", 0), ("extensions", [])]
    assert type(direct[1]["value"]) is int
    assert hit["id"] not in {r["ref"]["id"] for r in two["source_map"].values()}
    assert "192.0.2.2" not in one["messages"][1]["content"] and "192.0.2.1" not in two["messages"][1]["content"]


def test_only_an_executed_reuse_offers_another_questions_whole_result(sample):
    context, base, prior = boundary.fixture(sample)
    origin, target = [q.id for q in context.questions[:2]]
    projection = query(origin, next(iter(context.alerts)), [("dest_ip", "192.0.2.3")])
    run, step_id, plan_id = uuid4(), uuid4(), uuid4()
    data = projection["content_json"]
    data["run_id"] = str(run)
    projection.update(sha256=inputs.digest(data), kind="source_snapshot", step_id=step_id)
    raw_id, pid = data["receipt_id"], projection["id"]
    args = {"parameters": {"binding_id": "bound", "alert_ids": data["alert_ids"]}}
    raw = {"kind": "tool_response", "step_id": step_id, "schema_version": inputs.EVIDENCE_SCHEMA,
           "content_json": {"state": "completed", "actual_args": args}}
    step = {"id": step_id, "kind": "tool", "stage_code": "C4.query", "state": "completed",
            "question_id": origin, "name": "bound", "actual_args": args, "output_artifact_id": raw_id}
    item = {"question_id": target, "mode": "query", "priority": "supporting", "binding_id": "B1"}
    frozen = {"analysis": {"followups": [item]}, "basis": {"binding_map": {"B1": {"binding_id": "bound"}}}}
    route = {**item, "followup_index": 0, "reused": True, "state": "completed", "resolved_binding_id": "bound",
             "query_artifact_id": raw_id, "projection_id": pid}
    artifacts = {pid: projection, raw_id: raw}
    def verified(routes, records=artifacts, steps=(step,)):
        return question_projections(run, target, frozen, plan_id, routes, steps, records, [records[pid]])[1]

    direct, other_reuses = question_projections(run, origin, frozen, plan_id, (), [step], artifacts, [projection])
    assert direct == [projection] and not other_reuses
    with pytest.raises(inputs.StoreError, match="followup_query_source_mismatch"):
        question_projections(run, origin, frozen, plan_id, (), [{**step, "question_id": target}], artifacts, [projection])
    assert not verified([])  # An offered or planned binding alone is insufficient.
    for change in ({"question_id": origin}, {"followup_index": 1}, {"reused": False}, {"state": "skipped"},
                   {"query_artifact_id": str(uuid4())}, {"resolved_binding_id": "other"}):
        assert not verified([{**route, **change}])
    mismatched = copy.deepcopy(artifacts)
    mismatched[pid]["step_id"] = uuid4()
    assert not verified([route], mismatched)
    reused = verified([route, route])
    assert reused == {pid}
    dispatch_id = str(uuid4())
    saved = {**artifacts, dispatch_id: {"content_json": {"type": "followup_dispatch", "run_id": str(run),
        "initial_analysis_artifact_id": str(plan_id), "routes": [route]}}}
    routing = {"kind": "stage", "stage_code": "C4.routing", "state": "completed", "output_artifact_id": dispatch_id}
    assert verified([], saved, [step, routing]) == reused
    saved[dispatch_id]["content_json"]["initial_analysis_artifact_id"] = str(uuid4())
    assert not verified([], saved, [step, routing])
    result = prepare(context, base, prior, target, [projection], reused)
    fact, = result["followup_boundary"]["query_facts"]
    assert (fact["artifact_id"], fact["question_id"], fact["question_relation"]) == (pid, origin, "explicit_reuse")
    assert "补查发起问题=" + origin + "｜本题明确复用" in result["messages"][1]["content"]
    assert [r["ref"]["source_path"] for r in result["followup_boundary"]["records"] if r["block"] == "query"] == [
        "$.rows.0.semantics.fields.0"]
