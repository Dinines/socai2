"""Only a coherent, frozen member directory can establish Case coverage."""
from uuid import uuid4

import pytest
from app.socai2.case_incident_scope import freeze
from app.socai2.incident_delivery import assess
from socai2_test_incident_scope import attach


@pytest.fixture
def frozen():
    iid, reviewed, unread, missing = (str(uuid4()) for _ in range(4))
    diagnosis = {"incident_id": iid, "source_run_id": str(uuid4()),
                 "input_artifact_id": str(uuid4()), "diagnosis": {}}
    item = {"diagnosis": diagnosis, "member_ids": [reviewed, unread, missing], "limitations": []}
    source = attach(item, item["member_ids"])
    delivery = assess(source["content_json"], output={}, members=[
        {"alert_id": reviewed, "state": "unresolved"},
        {"alert_id": unread, "state": "not_reviewed"},
    ])
    diagnosis["diagnosis"]["delivery_assessment"] = delivery
    return iid, diagnosis, source, item["member_ids"]


def test_valid_partial_coverage_distinguishes_unresolved_and_no_overlap(frozen):
    iid, diagnosis, source, members = frozen
    scope, reasons = freeze(*frozen)
    assert not reasons
    assert scope["case_covered_alert_ids"] == members[:1]
    assert scope["analysis_coverage"]["unresolved_count"] == 1
    scope, reasons = freeze(iid, diagnosis, source, members[1:])
    assert scope["case_covered_alert_ids"] == []
    assert "diagnosis_no_analyzed_member_overlap" in reasons


@pytest.mark.parametrize("field", [
    "expected_ids", "analyzed_ids", "not_reviewed_ids", "missing_ids", "unresolved_member_ids",
])
def test_incomplete_or_duplicate_directory_is_unknown(frozen, field):
    delivery = frozen[1]["diagnosis"]["delivery_assessment"]
    section = delivery["review_items" if field == "unresolved_member_ids" else "member_coverage"]
    original = section.pop(field)
    expected = (None, ["diagnosis_analysis_coverage_unavailable"])
    assert freeze(*frozen) == expected
    section[field] = original + original[:1]
    assert freeze(*frozen) == expected
    section[field] = {key: True for key in original}
    assert freeze(*frozen) == expected


@pytest.mark.parametrize(("field", "index"), [
    ("not_reviewed_ids", 0), ("missing_ids", 0), ("missing_ids", 1),
    ("unresolved_member_ids", 1),
])
def test_conflicting_classifications_are_unknown(frozen, field, index):
    delivery = frozen[1]["diagnosis"]["delivery_assessment"]
    section = delivery["review_items" if field == "unresolved_member_ids" else "member_coverage"]
    section[field].append(frozen[3][index])
    assert freeze(*frozen) == (None, ["diagnosis_analysis_coverage_unavailable"])


def test_union_must_equal_the_actual_selection(frozen):
    directory = frozen[1]["diagnosis"]["delivery_assessment"]["member_coverage"]
    directory["missing_ids"] = []
    assert freeze(*frozen) == (None, ["diagnosis_analysis_coverage_unavailable"])
    directory["missing_ids"] = [str(uuid4())]
    assert freeze(*frozen) == (None, ["diagnosis_analysis_coverage_unavailable"])
