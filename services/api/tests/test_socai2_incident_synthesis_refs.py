"""Revision 3 recovers ordered member scopes without rewriting signed source units."""
from copy import deepcopy

import pytest
from app.socai2 import incident_batch_synthesis as batch
from app.socai2 import incident_synthesis_v5 as direct
from app.socai2.baseline_store import StoreError, digest, encoded
from app.socai2.case_incident_receipt import check_index
from app.socai2.incident_synthesis_refs import expand_references
from app.socai2.subject_risk_opinions import _opinion
from test_socai2_incident_member_scopes_receipt import signed_reply
from test_socai2_incident_template_receipt import request_for
from test_socai2_incident_v5 import example, receive, wire


def test_ordered_references_preserve_short_values_and_exact_originals():
    packet, answer = example(version=3)
    request = request_for(packet)
    request["body"] = wire(packet)
    finding, = answer["findings"]
    question, = answer["open_questions"]
    question["source_ids"].reverse()
    answer["diagnosis"]["source_ids"] = list(question["source_ids"])
    answer["severity_opinion"]["source_refs"] = "diagnosis"
    request, receipt, response, _ = signed_reply(data=(packet, request, answer))
    analysis = receipt["analysis"]
    assert len(check_index(receipt, request, analysis, response=response)) == 4
    units = {u["path"]: u for u in receipt["retained_units"]}
    content = response["raw"]["choices"][0]["message"]["content"]
    for key, original in (("$.findings[0]", finding), ("$.open_questions[0]", question),
                          ("$.severity_opinion", answer["severity_opinion"])):
        unit = units[key]
        start, end = unit["value_span"]
        assert encoded(original).decode() == content[start:end]
        assert unit["value"] == original
    assert units["$.findings[0]"]["declared_scope"] == {"alert_refs": ["C", "D"]}
    assert units["$.open_questions[0]"]["declared_scope"] == {"alert_refs": ["D", "C"]}
    opinion = units["$.severity_opinion"]
    assert _opinion(opinion, request, content, "incident_diagnosis").source_refs == question["source_ids"]
    assert analysis["severity_opinion"]["source_refs"] == question["source_ids"]
    assert [r["source_id"] for r in opinion["resolved_refs"]] == question["source_ids"]
    assert opinion["value"]["source_refs"] == "diagnosis"
    with pytest.raises(StoreError, match="request_invalid"):
        _opinion(opinion, request, content, "baseline")
    opinion["value"]["source_refs"] = list(question["source_ids"])
    with pytest.raises(ValueError, match="original_invalid"):
        check_index(receipt, request, analysis, response=response)


def test_support_before_opposition_and_no_duplicate_member():
    packet, answer = example(version=3)
    target = packet["prepared"]
    review = target["batch_review"]
    ids = {a: row["support"] for a, row in review["rows"].items()}
    sources = deepcopy(target["source_map"])
    sources["extra"] = sources[ids["C"]]
    answer["findings"][0].update(source_ids=[ids["C"], "extra"], counterevidence_ids=[ids["B"], ids["A"]])
    original = deepcopy(answer)
    expanded = expand_references(answer, review, sources)
    assert expanded["findings"][0]["alert_refs"] == ["C", "B", "A"]
    assert answer == original
    for owner_list in ([], list(review["member_aliases"]), ["unknown"]):
        sources["extra"] = {**sources["extra"], "alert_ids": owner_list}
        with pytest.raises(StoreError, match="source_scope_invalid"):
            expand_references(answer, review, sources)


@pytest.mark.parametrize("fault", ["scope", "question_scope", "duplicate", "unknown", "marker", "missing"])
def test_ambiguous_or_unknown_shortcuts_fail_closed(fault):
    packet, answer = example(version=3)
    finding = answer["findings"][0]
    if fault == "scope":
        finding["alert_refs"] = ["C", "D"]
    elif fault == "question_scope":
        answer["open_questions"][0]["alert_refs"] = ["C", "D"]
    elif fault == "duplicate":
        finding["counterevidence_ids"] = finding["source_ids"][:1]
    elif fault == "unknown":
        finding["source_ids"] = ["unknown"]
    elif fault == "marker":
        answer["severity_opinion"]["source_refs"] = "other"
    else:
        answer["severity_opinion"]["source_refs"] = "diagnosis"
        answer["diagnosis"]["source_ids"] = []
    refused = receive(packet, answer)
    assert refused["rejection"] in {"incident_batch_source_invalid", "incident_batch_source_scope_invalid"}
    assert not refused["validated_members"] and not refused.get("member_review")


def test_revision_binds_plan_review_and_shape():
    current, short = example(version=3)
    old, full = example(version=2)
    short["severity_opinion"]["source_refs"] = "diagnosis"
    for own, other, answer, version in ((current, old, full, 3), (old, current, short, 2)):
        review = own["prepared"]["batch_review"]
        assert receive(own, answer)["rejection"]
        with pytest.raises(StoreError, match=batch.PROTOCOL_ERROR):
            batch.check_synthesis_wire(wire(other), review)
        mismatch = {**review, "synthesis_prompt_version": 5 - version}
        mismatch.pop("rows")
        with pytest.raises(StoreError, match=batch.PROTOCOL_ERROR):
            batch.synthesis_protocol(review, mismatch)
    # At read time a response carries the protocol name but not a copy of
    # the plan. Stripping both revision fields cannot downgrade the schema.
    unmarked = deepcopy(current["prepared"]["batch_review"])
    for key in ("synthesis_prompt_version", "retain_aliases", "review_digest"):
        del unmarked[key]
    unmarked["review_digest"] = digest(unmarked)
    with pytest.raises(StoreError, match=batch.PROTOCOL_ERROR):
        batch.check_synthesis_wire(wire(current), unmarked)


def test_preflight_keeps_full_single_reserve_but_only_projects_scope_fields():
    packet, _ = example(version=3)
    review = packet["prepared"]["batch_review"]
    # One forced pending relation with exactly two endpoint observations.
    review["checks"][0]["identity_conflict"] = True
    pool = {a: [row["support"]] for a, row in review["rows"].items()}
    observations = {a: set(ids) for a, ids in pool.items()}
    previous = {k: v for k, v in review.items() if k not in ("synthesis_prompt_version", "retain_aliases")}

    def minimum(record, key):
        low, high = 0, record[key]
        while high > low + 1:
            mid = (low + high) // 2
            try:
                direct.check_capacity({**record, key: mid}, pool, observations)
            except StoreError as exc:
                assert exc.code in {"incident_batch_synthesis_output_too_large", "incident_batch_projection_too_large"}
                low = mid
            else:
                high = mid
        return high

    wire_min = minimum(review, "max_answer_bytes")
    projection_min = minimum(review, "max_projection_bytes")
    assert minimum(previous, "max_answer_bytes") - wire_min == 2 * (len(encoded({"alert_refs": ["C", "D"]})) - 1)
    assert minimum(previous, "max_projection_bytes") == projection_min
    direct.check_capacity({**review, "max_answer_bytes": wire_min, "max_projection_bytes": projection_min},
                          pool, observations)
