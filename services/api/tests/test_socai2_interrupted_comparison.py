"""The predecessor decision and this interrupted Run's change are separate facts."""
from types import SimpleNamespace
from uuid import uuid4

import pytest
from app.socai2.baseline_closing import interrupted_change_summary, interrupted_report
from app.socai2.baseline_contracts import Scope
from app.socai2.baseline_delivery_projection import make_publication, markdown
from app.socai2.case_comparison import report_basis


@pytest.mark.parametrize(("state", "reason", "change", "explanation"), [
    ("initial", None, "initial", "首次调查"),
    ("unavailable", "previous_run_not_completed", "not_comparable", "直接前轮未成功完成"),
    ("unavailable", "previous_scope_not_overlapping", "not_comparable", "未取得可比的前轮结论"),
    ("eligible", None, "not_comparable", "已有可比的前轮结论"),
    (None, None, "not_comparable", "未记录直接前轮"),
])
def test_interrupted_selection_and_current_change(state, reason, change, explanation):
    prior = str(uuid4()) if state in {"unavailable", "eligible"} else None
    result_id = str(uuid4()) if state == "eligible" else None
    frozen = {"previous_run_id": prior, "comparison_result_id": result_id,
              "state": state, "reason_code": reason} if state else None
    context = SimpleNamespace(update_context={"comparison_context": frozen}, omissions=[], questions=[],
        scope=Scope(kind="whole_case", alert_ids=[], object_keys=[], window_start=None, window_end=None, limitations=[]))
    run = {"state": "unknown", "ended_at": None, "delivery_state": "none",
           "comparison_result_id": result_id, "stop_reason": "upstream_calls_unsettled"}
    comparison, saved = report_basis(run, context)
    assert comparison["state"] == (state or "unavailable")
    pub, limits = make_publication(None, context, {}, {"input_artifact_ids": []}, comparison,
        {"graph_artifact_id": None}, uuid4(), "investigation_execution_uncertain")
    pub = pub.model_copy(update={"change_summary": interrupted_change_summary(saved)})
    result = interrupted_report(pub, run, comparison_context=saved)
    assert result["change_kind"] == change and result.get("comparison_context") == frozen
    assert not result["adoption_eligible"] and not result["comparison_eligible"]
    assert result["terminal_state"] is None and result["run_state"] == "unknown"
    text = markdown({"result": result, "comparison": {**comparison, "previous_run_id": prior},
        "source_map": {}, "delivery": None, "limitations": limits,
        "execution": {"model_calls": 0, "tool_calls": 0, "total_tokens": None}}).replace(r"\_", "_")
    assert explanation in text and "变化类型：" + change in text
    assert ("直接前轮：" in text) == bool(prior)
    if prior:
        assert prior in text
    if reason:
        assert reason in text
