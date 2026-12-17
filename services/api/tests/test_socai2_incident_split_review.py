"""A split cross-batch question retains verifiable process history only."""
from copy import deepcopy

import pytest
from app.socai2.stage_delivery import decoded_unit
from test_socai2_incident_v5 import envelope, example, receive, revised

REASON = "incident_batch_unresolved_gap_missing"


def split(reply):
    question = reply["open_questions"][0]
    parts = [dict(question, source_ids=[sid]) for sid in question["source_ids"]]
    for row, alias in zip(parts, question.get("alert_refs", [])):
        row["alert_refs"] = [alias]
    reply["open_questions"][:1] = parts


@pytest.mark.parametrize("version", [None, 2, 3])
def test_split_never_delivers_and_only_new_receipts_allow_member_history(version):
    packet, reply = example(version=version)
    accepted = receive(packet, reply)
    assert accepted["result"] is not None and "member_review" not in accepted
    split(reply)
    original = deepcopy(reply)
    result = receive(packet, reply)
    assert reply == original and result["rejection"] == REASON
    assert result["delivery"] == {"state": "none", "reasons": [REASON]}
    assert not any(result[k] for k in ("analysis", "retained_units", "result", "validated_members"))
    assert not any(result["use"][k] for k in ("material_paths", "dispatch_paths", "conclusion_available",
                                            "adoption_eligible", "comparison_eligible"))
    if version != 3:
        assert "member_review" not in result
        return
    review = result["member_review"]
    assert review["process_only"] and review["reason_code"] == REASON
    failure, = review["failures"]
    assert failure["path"] == "$.findings[0]" and failure["relations"] == [
        {"check_id": "R1", "alert_refs": ["C", "D"]}]
    assert failure["questions"] == [{"path": f"$.open_questions[{i}]", "alert_refs": [alias]}
                                    for i, alias in enumerate("CD")]
    members = review["members"]
    assert [m["alert_ref"] for m in members] == list("ABCD")
    assert members[0]["path"] == members[1]["path"] == "$.members[2]"
    assert members[0]["support"] != members[1]["support"]
    for item in members:
        value = decoded_unit({"raw": envelope(original)}, item["original_content_path"], item["value_span"],
                             item["value_sha256"])
        assert value["assessment"] == item["assessment"] and value["limitations"] == item["limitations"]
        assert not item["counterevidence"] and item["support"][0]["alert_ids"] == [item["alert_id"]]


def test_splitting_does_not_bypass_revised_evidence_or_mix_directions():
    packet, _ = example(version=3)
    _, reply = revised()
    for item in reply["findings"] + reply["open_questions"]:
        del item["alert_refs"]
    split(reply)
    result = receive(packet, reply)
    member = result["member_review"]["members"][0]
    assert [s["source_id"] for s in member["support"]] == ["A.1", "A.2"]
    assert [s["source_id"] for s in member["counterevidence"]] == ["A.3"]
    reply["findings"][-1]["counterevidence_ids"].clear()
    rejected = receive(packet, reply)
    assert rejected["rejection"] == "incident_batch_revision_finding_missing"
    assert "member_review" not in rejected and not rejected["retained_units"]


@pytest.mark.parametrize("issue", ["lost_endpoint", "other_gap", "missing_claim_source", "source", "version", "length"])
def test_another_failure_cannot_produce_reviewed_members(issue):
    packet, reply = example(version=3)
    split(reply)
    if issue == "lost_endpoint":
        reply["open_questions"].pop()
    elif issue == "other_gap":
        reply["findings"].append(dict(reply["findings"][0], check_ids=[], source_ids=["A.1"]))
    elif issue == "missing_claim_source":
        reply["findings"][0]["source_ids"].pop()
    elif issue == "source":
        reply["members"][0]["source_ids"] = ["A.1"]
    result = receive(packet, reply, finish="length" if issue == "length" else "stop",
                     mutate=(lambda r: r["batch"]["review"].pop("synthesis_prompt_version"))
                     if issue == "version" else None)
    assert result["rejection"] and "member_review" not in result and not result["retained_units"]
