"""The C1-frozen C6 rule applies to each positive statement before aggregation."""

import json
from copy import deepcopy
from uuid import uuid4

import pytest
import test_socai2_c6_core_completion as completion
import test_socai2_c6_statement_generation as generation
from app.socai2 import baseline_context as c1
from app.socai2 import case_c6_completion as core
from app.socai2 import case_c6_delivery as delivery
from app.socai2 import case_followup_input as inputs
from app.socai2 import case_followup_output as output
from app.socai2.baseline_analysis_contract import AnalysisRejected
from app.socai2.baseline_store import StoreError, encoded
from app.socai2.citation_quality import new_review
from pydantic import ValidationError

configured, sample = generation.configured, generation.sample
KEY, VERSION = c1.STATEMENT_SUPPORT_KEY, c1.STATEMENT_SUPPORT_VERSION


def build(sample, *, current=True):
    if current:
        sample["context"][KEY] = VERSION
    context, base, prior = generation.followup.fixture(sample)
    comparison = {"state": "initial", "result_id": None}
    request = inputs.build("C6", context, base, {}, previous=prior, prior_id=uuid4(), extra={"comparison": comparison})
    assert request["ready"]
    return request, context, comparison


def source_pair(request):
    sources = request["source_map"]
    direct = generation.supported(request)["support_ids"][0]
    label = next(sid for sid, row in sources.items() if row["ref"]["role"] == "source_label" and not row.get("knowledge"))
    return direct, label


def test_version_frozen_absence_null_and_mixed_replay(sample):
    old, previous, _ = build(deepcopy(sample), current=False)
    request, context, comparison = build(sample)
    prior = previous.model_dump(mode="json")
    assert KEY not in prior and KEY not in old["case_boundary"]
    assert encoded(c1.Context.model_validate(prior).model_dump(mode="json")) == encoded(prior)
    assert request["case_boundary"][KEY] == context.model_dump(mode="json")[KEY] == VERSION
    assert inputs.final_statement_guide(old["case_boundary"]) == inputs.FINAL_STATEMENT_GUIDE
    guide = inputs.final_statement_guide(request["case_boundary"])
    assert guide != inputs.FINAL_STATEMENT_GUIDE and request["messages"][0]["content"].count(guide) == 1
    for bad in (None, "unknown"):
        with pytest.raises(ValidationError):
            c1.Context.model_validate({**prior, KEY: bad})
        broken = deepcopy(request)
        broken["case_boundary"][KEY] = bad
        with pytest.raises(AnalysisRejected, match="c6_statement_support_version_mismatch"):
            delivery.receive("", broken, context, comparison, uuid4())
        with pytest.raises(StoreError, match="case_input_profile_changed"):
            inputs.build("C6", context, broken, {})
    for mixed, owner in ((old, context), (request, previous)):
        with pytest.raises(AnalysisRejected, match="c6_statement_support_version_mismatch"):
            delivery.receive("", mixed, owner, comparison, uuid4())
        with pytest.raises(AnalysisRejected, match="c6_statement_support_version_mismatch"):
            output.final_format(mixed, owner, comparison)


@pytest.mark.parametrize("duplicate", [False, True])
def test_only_positive_sources_of_this_sentence_count(sample, duplicate):
    args = build(sample)
    request, context, _ = args
    answer = generation.followup.final_answer(*args)
    direct, label = source_pair(request)
    only_label = {**generation.supported(request), "support_ids": [label] * (2 if duplicate else 1)}
    q = answer["analysis"]["questions"][0]
    q.update(state="answered", statements=[generation.supported(request), deepcopy(only_label)])
    conclusion = answer["conclusion"]
    conclusion.update(statements=[{**only_label, "counter_ids": [direct]}])
    raw = json.dumps(answer)
    out = delivery.receive(raw, *args, uuid4())
    assert {(unit["path"], unit["reason_code"]) for unit in out["invalid_units"]} == {
        ("$.analysis.questions[0]", "c6_statement_needs_support"), ("$.conclusion", "c6_statement_needs_support")}
    assert not out["use"]["adoption_eligible"] and not out["full_delivery"]
    assert any(u["path"] == "$.analysis.questions[1]" for u in out["retained_units"])
    assert delivery.admitted_value(out, request).conclusion is None
    assert core.targets({**request, "c6_delivery": out, "received_finish_reason": "stop"}, context) is None
    with pytest.raises(AnalysisRejected, match="c6_statement_needs_support"):
        output.parse_final(raw, *args, citation_review=new_review())
    out.pop(KEY)
    with pytest.raises(AnalysisRejected, match="c6_statement_support_version_mismatch"):
        delivery.admitted_value(out, request)


def test_mixed_support_and_pending_label_keep_their_roles(sample):
    args = build(sample)
    request = args[0]
    answer = generation.followup.final_answer(*args)
    direct, label = source_pair(request)
    question = answer["analysis"]["questions"][0]
    mixed = {**generation.supported(request), "support_ids": [label, direct]}
    pending = {**generation.pending(), "support_ids": [label]}
    question.update(state="unresolved", statements=[mixed, pending])
    answer["conclusion"]["statements"].append(pending)
    out = delivery.receive(json.dumps(answer), *args, uuid4())
    assert not out["invalid_units"] and out["full_delivery"]
    assert delivery.admitted_value(out, request).conclusion
    assert request["source_map"][label]["ref"]["role"] == "source_label"


def test_existing_core_supplement_reuses_same_rule_and_rejects_mixed_source(sample):
    args = build(sample)
    request, context, comparison = args
    _, rest, _ = completion.prefix(args)
    missing = core.targets(request, context)
    extra = completion.extra_for(request, missing)
    assert extra["messages"][0]["content"].count(inputs.final_statement_guide(request["case_boundary"])) == 1
    _, label = source_pair(request)
    rest["conclusion"]["statements"] = [{**generation.supported(request), "support_ids": [label]}]
    with pytest.raises(AnalysisRejected, match="c6_supplement_invalid_unit"):
        core.parser(extra, request["c6_delivery"], context, comparison)(json.dumps(rest))
    with pytest.raises(AnalysisRejected, match="c6_statement_support_version_mismatch"):
        core.prepare(request, {"case_boundary": {}}, {"missing": missing})


def test_prefix_cannot_borrow_eligibility_or_change_source_roles(sample):
    args = build(sample)
    request, context, _ = args
    answer = generation.followup.final_answer(*args)
    direct, label = source_pair(request)
    supported = {**generation.supported(request), "support_ids": [direct, label]}
    answer["analysis"]["questions"][0].update(state="answered", statements=[supported])
    original, wire = uuid4(), uuid4()
    raw = json.dumps(answer)
    prefix = raw[:raw.index('"conclusion"')]
    out = delivery.receive(prefix, *args, original, finish_reason=None, original_content_path="$.payload.received_text")
    assert not out["invalid_units"] and not out["use"]["adoption_eligible"]
    assert any(u["path"] == "$.analysis.questions[0]" for u in out["retained_units"])
    receipt = {**out, "input_artifact_id": str(wire), "originals": [{"artifact_id": str(wire), "kind": "request"}]}
    originals = {str(wire): {"payload": request}, str(original): {"direction": "response"}}
    report = {"retained_output": None, "delivery": None, "source_map": request["source_map"]}
    delivery.verify_signed_statements(receipt, originals, context, report)
    receipt["use"]["adoption_eligible"] = True
    with pytest.raises(AnalysisRejected, match="c6_statement_reference_mismatch"):
        delivery.verify_signed_statements(receipt, originals, context, report)
    receipt["use"]["adoption_eligible"] = False
    request["source_map"][direct]["ref"]["role"] = "source_label"
    with pytest.raises(AnalysisRejected, match="c6_statement_needs_support"):
        delivery.verify_signed_statements(receipt, originals, context, report)


@pytest.mark.parametrize("direction", ["support_ids", "counter_ids"])
@pytest.mark.parametrize("owner", ["other", "shared"])
@pytest.mark.parametrize("conclusion", [False, True])
def test_single_occurrence_keeps_scope_on_both_sides(sample, direction, owner, conclusion):
    request, context, _ = build(sample)
    first, other = list(context.alerts)[:2]
    aliases = request["case_boundary"]["member_aliases"]
    qid = context.questions[0].id
    request["case_boundary"]["question_members"][qid] = [first]
    sources = request["source_map"]
    direct = next(s for s, r in sources.items() if r["alert_ids"] == [first] and r["ref"]["role"] == "observation")
    external = uuid4().hex
    sources[external] = {"ref": {**sources[direct]["ref"], "role": "human_statement"},
                         "alert_ids": [other] if owner == "other" else [first],
                         "original_scope": {"alert_ids": [other] if owner == "other" else [first, other]}}
    statement = dict(generation.supported(request), support_ids=[direct], counter_ids=[])
    statement[direction].append(external)
    raw = {"state": "supported" if conclusion else "answered", "statements": [statement],
           "limitations": [], **({"alert_ids": [aliases[first]]} if conclusion else {"id": qid})}
    with pytest.raises(AnalysisRejected, match="c6_statement_scope_invalid"):
        output.restore_statement_unit(raw, request, "$.conclusion" if conclusion else "$.analysis.questions[0]",
                                      new_review(), conclusion=conclusion)
