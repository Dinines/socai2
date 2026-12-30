"""Retain Case judgments; diagnose citations without widening execution scope."""
import copy
import json
from uuid import UUID, uuid4

import pytest
import test_socai2_case_model_boundary as base_tests
from app.socai2 import case_followup_input as inputs
from app.socai2 import case_followup_output as outputs
from app.socai2 import case_output_adapter as c3
from app.socai2.baseline_analysis_contract import AnalysisRejected
from app.socai2.baseline_delivery_projection import make_publication
from app.socai2.case_citation_quality import VALIDATION, links
from app.socai2.citation_quality import new_review
from test_socai2_case_followup_boundary import final_answer
from test_socai2_case_model_boundary import answer_for, prepared_sample

configured, sample = base_tests.configured, base_tests.sample


def test_c6_explicit_query_values_are_reviewed_per_sentence_and_scope():
    from app.socai2.case_citation_quality import query_field_labels

    def observation(sid, value, *, name=None, members=("member",), transform=None):
        row = {"id": sid, "ref": {"role": "observation"}, "alert_ids": list(members), "value": value}
        if name:
            row.update(membership_basis="query_binding_only", value={"name": name, "value": value})
            if transform:
                row["value"]["transform"] = transform
        return row

    rows = [observation("M", "original"), observation("X", "elsewhere", members=("other",)),
            observation("Q", 0, name="retries", transform="identity"), observation("F", False, name="ready"),
            observation("H", "service.example", name="peer"), observation("U", "frozen", name="tag"),
            observation("U2", "frozen"), observation("K", "category", name="kind", transform="explicit_class_mapping"),
            observation("D", "derived", name="other", transform="unsupported")]
    boundary = {"records": rows, "query_field_labels": query_field_labels(rows, {
        "presentation": {"labels": {"retries": "重试数", "ready": "就绪"}}})}
    assert set(boundary["query_field_labels"]) == {"Q", "F", "H", "K"}
    prepared = {"source_map": {r["id"]: r for r in rows}, "followup_boundary": boundary, "case_boundary": {}}
    text = "重试数为0，就绪=false，tag=frozen，peer=service.example.net。"

    def statement(text, refs, state="supported", counters=()):
        return {"text": text, "state": state, "support_ids": refs, "counter_ids": list(counters)}

    claim = {"id": "q", "state": "unresolved", "limitations": [], "statements": [
        statement(text, ["M"]), statement(text, ["M", "Q"], counters=["F"]),
        statement(text, ["X"]), statement(text, [], state="unresolved"),
        statement("retries=0.5 and peer=service.example.net", ["M"]),
        statement("另见0与false。", ["M"])]}
    original = copy.deepcopy(claim)
    review = new_review()
    outputs.restore_statement_unit(claim, prepared, "$.analysis.questions[2]", review)
    gaps = [(i["path"], i["candidate_source_id"]) for i in review["issues"] if i["code"] == "c6_uncited_query_field"]
    assert gaps == [("$.analysis.questions[2].statements[0]", "Q"), ("$.analysis.questions[2].statements[0]", "F")]
    assert claim == original
    del boundary["query_field_labels"]
    legacy = new_review()
    outputs.restore_statement_unit(claim, prepared, "$.analysis.questions[2]", legacy)
    assert not any(i["code"] == "c6_uncited_query_field" for i in legacy["issues"])


def faulty_analysis(answer, prepared):
    """Provider substitute deliberately violates citation generation constraints."""
    own = answer["members"][0]["evidence_ids"][0]
    alias = answer["members"][0]["alert_id"]
    label = next(s for s, row in prepared["source_map"].items() if row["ref"]["role"] == "source_label")
    answer["summary"] = "  原主分析摘要：保持原判断。\n"
    answer["members"][0].update(state="analyzed", evidence_ids=[], summary="原成员分析：已分析。")
    answer["members"][1].update(state="analyzed", evidence_ids=[own, own])
    if "statements" in answer["questions"][0]:
        answer["questions"][0].update(state="unresolved", statements=[{"text": "原问题回答仍待核。", "state": "unresolved",
            "support_ids": [], "counter_ids": []}])
    else:
        answer["questions"][0].update(state="answered", answer="原问题回答。", evidence_ids=["missing-reference"])
    answer["findings"] = [{"id": "F1", "state": "inferred", "statement": "  原推断正文。\n",
        "alert_ids": [alias], "support_ids": ["missing-reference", "missing-reference"],
        "counter_ids": [own], "alternatives": ["原替代解释。"], "limitations": ["原限制。"]},
        {"id": "F2", "state": "observed", "alert_ids": [alias], "support_ids": [label],
         "counter_ids": [], "alternatives": [], "limitations": []}]
    answer["domains"][0].update(applicability="applicable", reason="原领域分析。", alert_ids=[alias],
                                finding_ids=["F1", "F1", "missing-finding"])
    answer["conflicts"] = [{"id": "X1", "finding_ids": ["F1", "F1"], "state": "resolved",
                            "explanation": "原矛盾判定。", "evidence_ids": []}]
    return answer


def test_c3_rejects_illegal_proof_without_losing_independent_originals(sample):
    from app.socai2 import case_c3_delivery

    context, base = prepared_sample(sample)
    raw = faulty_analysis(answer_for(base, context), base)
    before, review = copy.deepcopy(raw), new_review()
    content = json.dumps(raw)
    # R2a: enabling diagnostics must not admit an unsupported analysis.
    with pytest.raises(AnalysisRejected, match="member_source_coverage_missing"):
        c3.parse(content, base, context, {}, citation_review=review)
    with pytest.raises(AnalysisRejected):
        c3.parse(content, base, context, {})
    received = case_c3_delivery.receive(content, base, context, {}, uuid4())
    assert raw == before == json.loads(content)
    assert received["analysis"]["summary"] == raw["summary"]
    assert received["delivery"]["state"] == "partial"
    assert not received["analysis"].get("findings")
    assert not received["analysis"].get("conflicts")
    assert {"member_source_coverage_missing", "source_member_mismatch", "source_not_in_model_input",
            "non_observation_promoted_to_observed"} <= {u["reason_code"] for u in received["invalid_units"]}
    assert all(u["path"] not in received["use"]["material_paths"] for u in received["invalid_units"])
    assert review["prose_quality"] == "not_checked"


def test_deep_and_c6_require_real_support_and_keep_qualified_units(sample):
    from app.socai2 import case_c6_delivery, case_deep_delivery

    context, base = prepared_sample(sample)
    value = c3.parse(json.dumps(answer_for(base, context)), base, context, {})
    previous = {"analysis": value.model_dump(mode="json"), "source_map": base["source_map"],
                "validation": VALIDATION, "basis": {"citation_review": new_review()}}
    qid = context.questions[0].id
    deep = inputs.build("Deep", context, base, {}, previous=previous, prior_id=uuid4(), question_id=qid)
    assert deep["ready"], deep["reason"]
    raw_deep = {"action": "answer", "binding_id": None, "reason": "原 Deep 完成理由。",
        "answer": {"state": "supported", "statements": [{"text": "  原 Deep 回答。\n", "support_ids": ["missing-reference"] * 2,
                   "counter_ids": []}], "alternatives": ["原替代解释。"], "limitations": []}}
    wire = json.dumps(raw_deep)
    with pytest.raises(AnalysisRejected):
        outputs.parse_deep(wire, deep, citation_review=new_review())
    rejected = case_deep_delivery.receive(wire, deep, uuid4())
    assert rejected["decision"] is None and rejected["answer"] is None
    assert "$.answer" not in rejected["use"]["material_paths"]
    assert next(u for u in rejected["retained_units"] if u["path"] == "$.answer")["value"] == raw_deep["answer"]
    direct = next(s for s, row in deep["source_map"].items()
                  if row["ref"]["role"] == "observation" and row["alert_ids"])
    raw_deep["answer"]["statements"][0]["support_ids"] = [direct]
    deep_review = new_review()
    decision = outputs.parse_deep(json.dumps(raw_deep), deep, citation_review=deep_review)
    assert decision.answer.text == raw_deep["answer"]["statements"][0]["text"]
    deep_payload = {"type": "deep_summary", "question_id": qid, "answer": decision.answer.model_dump(mode="json"),
                    "source_map": deep["source_map"], "citation_review": deep_review}
    comparison = {"state": "initial", "result_id": None}
    final = inputs.build("C6", context, base, {str(uuid4()): {"content_json": deep_payload}},
        previous=previous, prior_id=uuid4(), extra={"comparison": comparison})
    assert final["ready"], final["reason"]
    raw = final_answer(final, context, comparison)
    value = outputs.parse_final(json.dumps(raw), final, context, comparison, citation_review=new_review())
    pub, _ = make_publication(value, context, {UUID(a): {"read_state": "read"} for a in context.alerts},
                              final, comparison, {"delivery_state": "complete", "graph_artifact_id": uuid4()}, uuid4(), None)
    assert pub.validation_state == "accepted" and pub.conclusion == value.conclusion.text
    assert all(m.conclusion_covered for m in pub.members)
    assert all(m.evidence_refs and m.assessment_state == item.state
               for m, item in zip(pub.members, value.analysis.members, strict=True))

    final["case_boundary"].pop("final_answer_format", None)
    raw = final_answer(final, context, comparison)
    before = copy.deepcopy(raw)
    raw["conclusion"].update(state="supported", support_ids=[])
    raw["impact"].update(alert_ids=raw["conclusion"]["alert_ids"], supported_changes=[uuid4().hex], support_ids=[])
    wire = json.dumps(raw)
    with pytest.raises(AnalysisRejected, match="delivery_source_coverage_missing"):
        outputs.parse_final(wire, final, context, comparison, citation_review=new_review())
    partial = case_c6_delivery.receive(wire, final, context, comparison, uuid4())
    assert not partial["use"]["adoption_eligible"] and not partial["full_delivery"]
    assert {"$.conclusion", "$.impact"} <= {u["path"] for u in partial["invalid_units"]}
    assert "$.analysis.members[0]" in partial["use"]["material_paths"]
    assert json.loads(wire) == raw
    raw = before
    raw["analysis"]["members"][0]["state"] = "not_analyzed"
    with pytest.raises(AnalysisRejected, match="unanalysed_member_in_conclusion"):
        outputs.parse_final(json.dumps(raw), final, context, comparison, citation_review=new_review())


@pytest.mark.parametrize("fault", ["unknown_member", "duplicate_definition", "missing_question", "unknown_binding"])
def test_structural_and_execution_guards_remain_strict(sample, fault):
    context, base = prepared_sample(sample)
    raw = faulty_analysis(answer_for(base, context), base)
    if fault == "unknown_member":
        raw["members"][0]["alert_id"] = "foreign-member"
    elif fault == "duplicate_definition":
        raw["findings"][1]["id"] = "F1"
    elif fault == "missing_question":
        raw["questions"].pop()
    else:
        raw["followups"] = [{"question_id": context.questions[0].id, "alert_ids": [raw["members"][0]["alert_id"]],
            "mode": "query", "objective": "原查询理由。", "required_evidence": "原待查证据。", "source_ids": [],
            "object_keys": [], "binding_id": "unoffered", "priority": "decision_critical"}]
    with pytest.raises(AnalysisRejected):
        c3.parse(json.dumps(raw), base, context, {}, citation_review=new_review())


def test_deep_missing_sources_and_receipt_role_cannot_authorize_supported_state():
    from app.socai2.baseline_deep_contract import parse
    source = {"ref": {"type": "artifact", "id": str(uuid4()), "role": "execution_receipt"}, "alert_ids": []}
    for ids in ([], ["receipt"], ["unknown"]):
        raw = {"question_id": "q", "action": "answer", "binding_id": None, "reason": "原理由。",
            "answer": {"state": "supported", "text": "原回答。", "support_ids": ids, "counter_ids": [],
                       "alternatives": [], "limitations": []}}
        review = new_review()
        content = json.dumps(raw)
        with pytest.raises(AnalysisRejected):
            parse(content, {"receipt": source}, {}, "q", citation_review=review)
        assert json.loads(content) == raw
        assert review["state"] == "issues_recorded" and links(ids, {"receipt": source}, evidence_only=True) == []
    raw["action"], raw["binding_id"], raw["answer"] = "query", "unoffered", None
    with pytest.raises(AnalysisRejected, match="unoffered_query"):
        parse(json.dumps(raw), {}, {}, "q", citation_review=new_review())
