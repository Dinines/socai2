"""A V5 retain unit is the model's own text, attached to one signed local observation."""
from copy import deepcopy

import pytest
from app.socai2 import incident_batch_contract as batch
from app.socai2.baseline_store import encoded
from app.socai2.case_incident_receipt import check_index
from app.socai2.incident_member_scopes import (
    ScopeError,
    pick_retain_aliases,
    resolve_member_scopes,
)
from test_socai2_incident_member_scopes_receipt import signed_reply
from test_socai2_incident_template_receipt import request_for
from test_socai2_incident_v5 import envelope, example, inputs, receive, wire


def ordinary(*, version=3, preflight=False, human=False):
    prepared, context, signed = inputs(observations={
        "A": {"file.size": 1, "job.result": 0}, "B": {"file.size": 2, "job.result": 1},
    })
    if version is not None:
        context["synthesis_prompt_version"] = version
    if human:
        sid = signed[0]["members"][0]["support"]
        prepared["source_map"][sid]["ref"]["role"] = "human_statement"
        context.update(batch.batch_context(prepared))
    for n, part in enumerate(signed, 1):
        row = dict(part["members"][0])
        if row["alert_ref"] == "A":
            row.update(state="unresolved", assessment="unknown", gap="context")
        owners = {aid: a for aid, a in context["member_aliases"].items() if a == row["alert_ref"]}
        local = batch.prepare_part({**prepared, "member_aliases": owners}, n, context)["prepared"]
        signed[n - 1] = batch.check_part(envelope({"members": [row]}), local, n, context)
    return batch.prepare_synthesis(prepared, context, None if preflight else signed)


def answer(packet):
    rows = packet["prepared"]["batch_review"]["rows"]
    ids = [rows[a]["support"] for a in ("B", "A")]
    return {"members": [
        {"kind": "retain", "alert_ref": "B", "assessment": "有结果记录。", "limitations": []},
        {"kind": "retain", "alert_ref": "A", "assessment": "需核对“结果”语境。", "limitations": ["用途未知。"]},
    ], "business_verdict": "needs_review",
        "diagnosis": {"summary": "两条记录。", "conclusion": "用途待核。", "source_ids": ids, "limitations": []},
        "severity_opinion": {"level": "low", "reason": "仅见局部影响。", "source_refs": ids, "limitations": [],
                             "impact_basis": {"confirmed": [], "potential": []}},
        "findings": [], "open_questions": []}


def resolve(packet, reply):
    prepared = packet["prepared"]
    return resolve_member_scopes(reply, prepared["batch_review"], prepared["source_map"])


def test_short_rows_stay_raw_while_each_projection_recovers_its_own_signed_source():
    packet = ordinary()
    review = packet["prepared"]["batch_review"]
    reply = answer(packet)
    raw = encoded(reply)
    request = request_for(packet)
    request["body"] = wire(packet)
    req, receipt, response, _ = signed_reply(data=(packet, request, reply))
    index = check_index(receipt, req, receipt["analysis"], response=response)
    units = [u for u in receipt["retained_units"] if u["kind"] == "members"]
    assert [u["value"] for u in units] == reply["members"]
    assert encoded(reply) == raw
    assert [m["state"] for m in receipt["validated_members"]] == ["unresolved", "summarized"]
    for i, alias in enumerate(("B", "A")):
        aid = next(a for a, name in review["member_aliases"].items() if name == alias)
        member = next(m for m in receipt["validated_members"] if m["alert_id"] == aid)
        assert member["assessment"] == reply["members"][i]["assessment"]
        assert member["limitations"] == reply["members"][i]["limitations"]
        assert member["source_ids"] == [review["rows"][alias]["support"]]
        assert index[aid][0] == f"$.members[{i}]"
        assert [r["source_id"] for r in index[aid][1]] == member["source_ids"]
    damaged = deepcopy(req)
    damaged["batch"]["review"]["rows"]["A"]["support"] = review["rows"]["B"]["support"]
    with pytest.raises(ValueError):
        check_index(receipt, damaged, receipt["analysis"], response=response)


def test_schema_reserves_all_before_local_answers_and_only_offers_ordinary_observations():
    for packet in (ordinary(preflight=True), ordinary()):
        branch = packet["schema"]["$defs"]["Member"]["anyOf"][0]
        assert branch["properties"]["kind"]["enum"] == ["retain"]
        assert branch["properties"]["alert_ref"]["enum"] == ["A", "B"]
        assert not branch["additionalProperties"]
        assert set(branch["properties"]) == set(branch["required"]) == {"kind", "alert_ref", "assessment", "limitations"}
        assert "kind=retain" in packet["messages"][0]["content"]
    prepared, context, signed = inputs()
    context["synthesis_prompt_version"] = 3
    packet = batch.prepare_synthesis(prepared, context, signed)
    assert packet["prepared"]["batch_review"]["retain_aliases"] == []
    assert "kind=retain" not in packet["messages"][0]["content"]
    assert all("retain" not in branch["properties"]["kind"]["enum"]
               for branch in packet["schema"]["$defs"]["Member"]["anyOf"])


def test_human_statement_cannot_be_inherited_even_if_another_observation_exists():
    packet = ordinary(human=True)
    review = packet["prepared"]["batch_review"]
    labels = {line.split()[0]: line.split()[-1] for line in packet["messages"][-1]["content"].splitlines()[-2:]}
    assert labels == {"A": "H", "B": "U"}
    assert review["retain_aliases"] == ["B"]
    assert packet["schema"]["$defs"]["Member"]["anyOf"][0]["properties"]["alert_ref"]["enum"] == ["B"]
    with pytest.raises(ScopeError, match="retain_ineligible"):
        resolve(packet, answer(packet))


@pytest.mark.parametrize("role", ["group", "endpoint"])
def test_split_group_or_relation_endpoint_cannot_take_a_shortcut(role):
    packet, reply = example(version=3)
    review = packet["prepared"]["batch_review"]
    alias = (review["candidate_groups"][0]["alert_refs"][0] if role == "group"
             else review["checks"][0]["left"])
    reply["members"].insert(0, {"kind": "retain", "alert_ref": alias, "assessment": "待核对。",
                                "limitations": ["缺少进一步材料。"]})
    with pytest.raises(ScopeError, match="retain_ineligible"):
        resolve(packet, reply)


@pytest.mark.parametrize("version", [None, 2])
def test_frozen_v5_never_accepts_short_rows(version):
    packet = ordinary(version=version)
    assert "retain_aliases" not in packet["prepared"]["batch_review"]
    with pytest.raises(ScopeError, match="retain_ineligible"):
        resolve(packet, answer(packet))


@pytest.mark.parametrize("field,value", [
    ("assessment", "conflict"), ("counterevidence", ["new"]), ("exception", True), ("cross_check", "ownership"),
])
def test_signed_flags_override_a_misleading_ordinary_label(field, value):
    review = ordinary(version=None)["prepared"]["batch_review"]
    observations = {a: {r["support"]} for a, r in review["rows"].items()}
    review["rows"]["A"][field] = value
    assert pick_retain_aliases(review, observations) == ["B"]
    observations["B"].clear()
    assert not pick_retain_aliases(review, observations)


@pytest.mark.parametrize("change", ["wrong_owner", "duplicate", "added_support", "state", "extra_reason",
                                     "missing_judgment", "blank_judgment", "missing_gap", "forged_eligibility"])
def test_short_rows_never_silently_fill_or_ignore_fields(change):
    packet = ordinary()
    reply = answer(packet)
    row = reply["members"][1]
    if change == "forged_eligibility":
        packet["prepared"]["batch_review"]["retain_aliases"] = ["A"]
    elif change == "missing_judgment":
        del row["assessment"]
    else:
        row.update({"wrong_owner": {"alert_ref": "absent"}, "duplicate": {"alert_ref": "B"},
                    "added_support": {"source_ids": ["A.1"]}, "state": {"state": "summarized"},
                    "extra_reason": {"reason": "revised"}, "blank_judgment": {"assessment": "  "},
                    "missing_gap": {"limitations": []}}[change])
    with pytest.raises(ScopeError):
        resolve(packet, reply)


def test_new_opposition_belongs_to_its_owner_and_needs_a_complete_revision():
    packet = ordinary()
    reply = answer(packet)
    review = packet["prepared"]["batch_review"]
    positive = review["rows"]["B"]["support"]
    reply["findings"] = [{"source_ids": ["A.2", positive], "counterevidence_ids": ["B.2"],
                          "state": "unresolved", "determination": "unresolved", "statement": "尚不能排除差异。",
                          "limitations": ["结果不一致。"], "check_ids": []}]
    reply["open_questions"] = [{"source_ids": ["A.2", positive], "text": "如何核对两者？",
                                 "evidence_requirements": ["核对结果。"]}]
    with pytest.raises(ScopeError, match="member_revision_required") as exc:
        resolve(packet, reply)
    assert exc.value.path == "$.members[0]"
    reply["members"][0].update(kind="single", reason="revised", state="unresolved", source_ids=[positive],
                               limitations=["结果不一致。"], counterevidence_ids=["B.2"])
    assert receive(packet, reply)["rejection"] is None
    reply["members"][0]["counterevidence_ids"] = []
    with pytest.raises(ScopeError, match="member_revision_required"):
        resolve(packet, reply)


def test_projection_and_answer_limits_are_independent_and_full_single_remains_available():
    packet = ordinary()
    reply = answer(packet)
    reply["severity_opinion"]["source_refs"] = "diagnosis"
    reply["open_questions"] = [{"source_ids": ["A.2"], "text": "用途是否明确？",
                                "evidence_requirements": ["补充背景材料。"]}]
    review = packet["prepared"]["batch_review"]
    result = resolve(packet, reply)
    assert result.answer_bytes == len(encoded(reply))
    assert result.projection_bytes == len(encoded({**result.expanded, "members": result.members}))
    assert result.expanded["open_questions"][0]["alert_refs"] == ["A"]
    assert result.expanded["severity_opinion"]["source_refs"] == reply["diagnosis"]["source_ids"]
    assert result.projection_bytes > len(encoded({**reply, "members": result.members}))
    full = deepcopy(reply)
    full["members"][0].update(kind="single", reason="required", state="summarized",
                              source_ids=[review["rows"]["B"]["support"]], counterevidence_ids=[])
    assert resolve(packet, full).members == result.members
    assert receive(packet, full)["rejection"] is None
    review.update(max_projection_bytes=result.projection_bytes, max_answer_bytes=result.answer_bytes,
                  output_limit=result.answer_bytes)
    assert resolve(packet, reply).members == result.members
    with pytest.raises(ScopeError, match="output_too_large"):
        resolve(packet, full)
    review["max_projection_bytes"] -= 1
    with pytest.raises(ScopeError, match="projection_too_large"):
        resolve(packet, reply)
