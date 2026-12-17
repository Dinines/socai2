"""Direct I member bindings and byte limits. No provider or database required."""
from uuid import uuid4

import pytest
from app.socai2.baseline_store import StoreError, digest, encoded
from app.socai2.incident_member_scopes import (
    DIRECT_SYNTHESIS,
    decode_answer,
    resolve_member_scopes,
)


def example():
    names = ["A", "B", "C", "D"]
    owners = {name: str(uuid4()) for name in names}
    sources = {name + n: {"alert_ids": [aid], "ref": {"role": "observation", "type": "alert_material"}}
               for name, aid in owners.items() for n in ("1", "2")}
    rows = {name: {"alert_ref": name, "assessment": "unknown", "state": "unresolved",
                   "exception": False, "gap": "context", "cross_check": "none",
                   "support": name + "1", "counterevidence": []} for name in names}
    review = {"synthesis_protocol": DIRECT_SYNTHESIS, "selected_aliases": names, "rows": rows,
              "source_binding": digest(sources), "source_mapping": {k: k for k in sources},
              "member_aliases": {aid: name for name, aid in reversed(owners.items())},
              "candidate_groups": [{"group_ref": "G", "alert_refs": ["A", "C"]}],
              "required_singles": [{"alert_ref": n, "reasons": ["endpoint"]} for n in ("B", "D")],
              "checks": [{"left": "B", "right": "D"}], "max_answer_bytes": 4096,
              "max_projection_bytes": 4096, "output_limit": 4096}
    singles = [{"kind": "single", "alert_ref": n, "reason": "required", "assessment": "依据不足",
                "limitations": ["缺口"], "state": "unresolved", "counterevidence_ids": [], "source_ids": [n + "1"]}
               for n in ("D", "B")]
    body = {"diagnosis": {}, "findings": [], "open_questions": [], "business_verdict": "needs_review",
            "severity_opinion": {}, "members": [*singles, {"kind": "group", "group_ref": "G",
              "applies_to": ["C", "A"], "assessment": '范围"未明"\n', "limitations": ["缺口"]}]}
    return body, review, sources


def test_interleaving_and_exact_bytes():
    body, review, sources = example()
    raw = encoded(body)
    result = resolve_member_scopes(body, review, sources)
    assert [m["alert_ref"] for m in result.members] == review["selected_aliases"]
    assert [m["source_ids"] for m in result.bindings["$.members[2]"]] == [["A1"], ["C1"]]
    assert encoded(body) == raw
    projected = encoded({**body, "members": result.members})
    review.update(output_limit=len(raw), max_answer_bytes=len(raw), max_projection_bytes=len(projected))
    exact = resolve_member_scopes(body, review, sources)
    assert (exact.answer_bytes, exact.projection_bytes) == (len(raw), len(projected))
    review["max_projection_bytes"] -= 1
    with pytest.raises(StoreError, match="incident_batch_projection_too_large"):
        resolve_member_scopes(body, review, sources)
    review.update(output_limit=len(raw) - 1, max_answer_bytes=len(raw) - 1)
    with pytest.raises(StoreError, match="incident_batch_output_too_large"):
        resolve_member_scopes(body, review, sources)


def test_all_and_singles():
    body, review, sources = example()
    group = body["members"][-1]
    group["applies_to"] = "all"
    initial = resolve_member_scopes(body, review, sources)
    body["members"].pop()
    for value in initial.bindings["$.members[2]"]:
        body["members"].append({**value, "kind": "single", "reason": "distinct", "counterevidence_ids": []})
    assert resolve_member_scopes(body, review, sources).members == initial.members


@pytest.mark.parametrize(("target", "change", "error"), [
    (2, {"group_ref": "unknown"}, "member_group_unknown"),
    (2, {"applies_to": ["C", "C", "A"]}, "member_duplicate"),
    (2, {"applies_to": ["C", "B"]}, "mandatory_member_grouped"),
    (2, {"applies_to": ["C"]}, "member_group_invalid"),
    (0, {"source_ids": ["D1", "A2"]}, "member_source_invalid"),
    (0, {"counterevidence_ids": ["D1"]}, "member_source_invalid"),
    (0, {"counterevidence_ids": ["D2"]}, "member_revision_required"),
    (0, {"state": "summarized"}, "member_revision_required"),
    (0, {"limitations": []}, "member_gap_missing"),
    (0, {"reason": "distinct"}, "member_revision_required"),
    (0, {"alert_ref": "B"}, "member_duplicate"),
])
def test_invalid_scopes(target, change, error):
    body, review, sources = example()
    body["members"][target].update(change)
    with pytest.raises(StoreError, match=error):
        resolve_member_scopes(body, review, sources)


def test_no_implicit_coverage_or_old_wire():
    body, review, sources = example()
    body["members"].pop(0)
    with pytest.raises(StoreError, match="member_missing"):
        resolve_member_scopes(body, review, sources)
    with pytest.raises(StoreError, match="synthesis_incomplete"):
        resolve_member_scopes({**body, "member_texts": []}, review, sources)
    with pytest.raises(StoreError, match="duplicate_key"):
        decode_answer('{"members":[],"members":[]}')


def test_counterevidence_stays_out_of_support():
    body, review, sources = example()
    single = body["members"][0]
    single.update(reason="revised", counterevidence_ids=["D2"])
    assert resolve_member_scopes(body, review, sources).members[-1]["source_ids"] == ["D1"]
    review["rows"]["D"]["counterevidence"] = ["D2"]
    single.update(reason="required", counterevidence_ids=[])
    with pytest.raises(StoreError, match="counterevidence_missing"):
        resolve_member_scopes(body, review, sources)
