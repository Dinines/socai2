"""A/I retention policy: source quality never rewrites a business judgment."""
import copy
import json

import pytest
from app.socai2 import alert_basic_contract as alert
from app.socai2 import incident_diagnosis_contract as incident
from app.socai2.baseline_store import StoreError, digest
from app.socai2.citation_quality import new_review, seal
from test_socai2_stage_partial_review import packet


@pytest.mark.parametrize("verdict,ids", [
    ("true_positive", ["missing"]), ("benign", []),
    ("false_positive", ["N1_S1", "N1_S1"]), ("needs_review", []),
])
def test_rejected_alert_keeps_unmodified_original_and_diagnostics(verdict, ids):
    sources, data, raw, _ = packet()
    kinds = {"true_positive": "malicious_behavior", "benign": "authorized_or_expected_behavior",
             "false_positive": "refuted_detection"}
    raw.update(verdict=verdict, evidence_ids=ids, rationale="  原判定与原说明。\n",
        decision_basis=None if verdict == "needs_review" else {
            "kind": kinds[verdict], "claim": "原主张。", "source_ids": ids})
    sources["N1_S1"]["ref"]["role"] = "source_label"
    content = json.dumps(raw, ensure_ascii=False)
    diagnostics, review = [], new_review()
    # A quality ledger cannot authorize a missing, unbound or label-only basis.
    with pytest.raises(StoreError):
        alert.parse(content, sources, data, diagnostics=diagnostics, citation_review=review)
    assert json.loads(content) == raw and review["state"] == "issues_recorded"
    assert any(d["severity"] == "error" for d in diagnostics)
    seal(review, content, None)
    assert review["original_sha256"] == digest(content) and review["conclusion_modified"] is None
    if len(ids) == 2:
        assert review["processing"][0] == {"path": "$.evidence_ids", "action": "deduplicate_source_list",
                                           "before": ids, "after": ["N1_S1"]}


def test_incident_scope_mismatch_remains_fatal_with_review():
    sources, data, _, raw = packet()
    raw["summary"] = "  原事件摘要。\n"
    raw["members"][1]["assessment"] = "  原成员分析。\n"
    raw["evidence_ids"] = ["not-an-alias"]
    raw["members"][1]["source_ids"] = ["N1_S1", "N1_S1"]
    raw["findings"][0]["source_ids"] = []
    raw["open_questions"][0]["source_ids"] = ["N9_S9"]
    before = copy.deepcopy(raw)
    review = new_review()
    content = json.dumps(raw)
    with pytest.raises(StoreError):
        incident.parse(content, sources, data, citation_review=review)
    assert json.loads(content) == before and raw == before
    assert {"incident_source_wrong_member", "incident_answer_source_invalid",
            "incident_answer_source_missing"} <= {i["code"] for i in review["issues"]}
    detail = next(r for r in review["references"] if r["path"] == "$.members.1.source_ids")
    assert detail["declared_members"] == [raw["members"][1]["alert_id"]]
    assert detail["resolved"][0]["alert_ids"] == [raw["members"][0]["alert_id"]]


def test_combined_references_cover_multiple_members_without_false_scope_issue():
    sources, data, _, raw = packet()
    raw["findings"][0].update(alert_ids=[m["alert_id"] for m in raw["members"]], source_ids=list(sources))
    review = new_review()
    incident.parse(json.dumps(raw), sources, data, citation_review=review)
    assert review["state"] == "checked" and not review["issues"]


@pytest.mark.parametrize("failure", ["malformed", "unknown_member", "duplicate_member", "duplicate_finding"])
def test_structural_identity_errors_still_reject(failure):
    sources, data, _, raw = packet()
    if failure == "unknown_member":
        raw["members"][0]["alert_id"] = "00000000-0000-0000-0000-000000000099"
    elif failure == "duplicate_member":
        raw["members"][1]["alert_id"] = raw["members"][0]["alert_id"]
    elif failure == "duplicate_finding":
        raw["findings"].append(copy.deepcopy(raw["findings"][0]))
    review = new_review()
    with pytest.raises(StoreError):
        incident.parse("{broken" if failure == "malformed" else json.dumps(raw), sources, data, citation_review=review)
    if failure == "malformed":
        assert review["state"] == "not_checked"


def test_qualified_citations_preserve_both_judgments_and_their_prose():
    sources, data, raw, diagnosis = packet()
    raw["recommendations"] = raw["recommendations"][:1]
    result = alert.parse(json.dumps(raw), sources, data, citation_review=new_review())
    assert (result.verdict, result.rationale, result.confidence, result.explanation) == (
        raw["verdict"], raw["rationale"], raw["confidence"], raw["explanation"])
    assert result.recommendations[0].reason == raw["recommendations"][0]["reason"]
    assert result.recommendations[0].source_refs
    result, members = incident.parse(json.dumps(diagnosis), sources, data, citation_review=new_review())
    assert (result.summary, result.conclusion) == (diagnosis["summary"], diagnosis["conclusion"])
    assert [m["state"] for m in members] == [m["state"] for m in diagnosis["members"]]
    assert result.findings[1].statement == diagnosis["members"][1]["assessment"]
    assert str(result.findings[1].scope.alert_ids[0]) == diagnosis["members"][1]["alert_id"]
    assert result.findings[2].statement == diagnosis["findings"][0]["statement"]
    assert result.open_questions[0].text == diagnosis["open_questions"][0]["text"]
    assert result.source_refs and result.open_questions[0].evidence_refs
