"""Only ordinary C3/C6 receive the optional comparison; follow-ups keep the old contract."""

from copy import deepcopy
from types import SimpleNamespace
from uuid import uuid4

import pytest
import test_socai2_c3_completion as c3
import test_socai2_c6_core_completion as c6
from app.socai2 import case_history_view as view
from app.socai2.baseline_analysis_contract import AnalysisRejected
from app.socai2.baseline_store import digest, encoded

configured, sample, request_case = c6.configured, c6.sample, c6.request_case


def comparison(prepared):
    aid = next(iter(prepared["case_boundary"]["member_aliases"]))
    item = {
        "scope_revision": 1, "revision": 2, "verdict": "false_positive", "member_count": 3,
        "reason": "操作窗口已有审批记录。", "conclusion": "当时的访问与工单一致。",
        "adopted_at": "2026-01-03T00:00:00Z", "matches": [{
            "member_id": aid, "prior_member_id": str(uuid4()), "object_type": "ip",
            "event_time": "2026-01-01T00:00:00Z", "activity": {"activity_id": 1},
        }],
    }
    return SimpleNamespace(update_context={view.KEY: {"version": view.VERSION, "items": [item], "max_bytes": 4096}})


def offered(stage, prepared, field):
    original = {field: deepcopy(prepared["messages"])}
    prepared = deepcopy(prepared)
    view.prepare_reference(stage, prepared, comparison(prepared))
    body = view.offer(original, prepared, stage)
    assert len(body[field]) == len(original[field]) + 1 and prepared["messages"] == original[field]
    payload = {**prepared, "body": body}
    assert view.completion_messages(payload, body[field], stage) == original[field]
    return payload


def test_c3_uses_the_same_passages_for_completion(sample):
    context, prepared = c3.base.prepared_sample(sample)
    answer = c3.base.answer_for(prepared, context)
    missing = ["followups"]
    retained = {k: v for k, v in answer.items() if k not in missing}
    original = {"body": {"messages": prepared["messages"]}, "case_boundary": prepared["case_boundary"],
                "source_map": prepared["source_map"], "binding_map": {}, "input_artifact_ids": [str(uuid4())]}
    rid = str(uuid4())
    expected = c3.completion.prepare_completion(prepared, original, retained, missing, rid)
    request = offered("C3", {**prepared, **original}, "messages")
    frozen = digest(request)
    actual = c3.completion.prepare_completion(prepared, request, retained, missing, rid)
    assert actual["messages"] == expected["messages"] and actual["source_map"] == expected["source_map"]
    assert digest(request) == frozen and view.KEY not in actual["case_boundary"]
    assert b"historical_reference" not in encoded(actual["messages"])
    for key in ("offered_wire_sha256", "message_index", "original_wire_sha256"):
        bad = deepcopy(request)
        bad["case_boundary"][view.KEY].pop(key)
        with pytest.raises(AnalysisRejected, match="case_history_reference_mismatch"):
            c3.completion.prepare_completion(prepared, bad, retained, missing, rid)


def test_c6_preserves_input_and_rejects_a_different_wire(request_case):
    request, context, _ = request_case
    c6.prefix(request_case)
    missing = c6.core.targets(request, context)
    expected = c6.extra_for(request, missing)
    initial = offered("C6", request, "input")
    frozen = digest(initial)
    plan = {"missing": missing, "initial_response_artifact_id": str(uuid4()),
            "initial_receipt_id": str(uuid4()), "plan_artifact_id": str(uuid4())}
    result = c6.core.prepare(request, initial, plan)
    assert result["messages"] == expected["messages"] and result["source_map"] == expected["source_map"]
    assert digest(initial) == frozen and view.KEY not in result["case_boundary"]
    initial["body"]["input"][-1]["content"] += " "
    with pytest.raises(AnalysisRejected, match="case_history_reference_mismatch"):
        c6.core.prepare(request, initial, plan)


def test_character_limit_cannot_force_grouping_or_modify_old_wire(sample):
    from app._vendor.llm_contract_rules import _MAX_MESSAGE_CHARS

    _, prepared = c3.base.prepared_sample(sample)
    original = {"messages": deepcopy(prepared["messages"])}
    original["messages"][0]["content"] = "甲" * (_MAX_MESSAGE_CHARS - 1)
    frozen = digest(original)
    view.prepare_reference("C3", prepared, comparison(prepared))
    assert view.offer(original, prepared, "C3") is original
    assert prepared["case_boundary"][view.KEY]["items"][0]["reason"] == "wire_budget"
    assert digest(original) == frozen
    prepared["case_group_trigger"] = "case_group_message_too_large"
    view.prepare_reference("C3", prepared, comparison(prepared))
    assert view.offer(original, prepared, "C3") is original
    assert prepared["case_boundary"][view.KEY]["items"][0]["reason"] == "ordinary_request_unavailable"
