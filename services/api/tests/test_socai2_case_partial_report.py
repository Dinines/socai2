"""Read-only partial delivery must stay attributable to the original round."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from app.socai2 import case_partial_report as reports
from app.socai2.baseline_store import BaselineStore, StoreError, digest
from investigation_http.case_investigation_contracts import CasePartialReport


def attempt(stage, state, *, parent=None, error=None, kind="stage"):
    return {
        "id": uuid4(),
        "stage_code": stage,
        "state": state,
        "name": "test",
        "kind": kind,
        "parent_step_id": parent,
        "output_artifact_id": uuid4(),
        "error": error,
    }


def saved(content, schema=reports.final.SCHEMA):
    return {
        "content_json": content,
        "sha256": digest(content),
        "schema_version": schema,
    }


def test_partial_reasons_keep_query_and_validation_gaps_separate():
    skipped = attempt("C2", "skipped", kind="tool", error={"code": "source_not_connected"})
    assert "用户行为分析未接入" in reports._issue({**skipped, "name": "ueba"})["missing_basis"]
    skipped.update(name="history", error={"code": "tool_budget_reserved_for_evidence"})
    assert "历史记录未查询" in reports._issue(skipped)["missing_basis"]
    detail = {"limitations": ["initial_members_not_analyzed"], "stage_delivery": {"invalid_units": [
        {"path": "$.analysis.questions[0]", "reason_code": "c6_statement_needs_one_sentence"},
        {"path": "$.conclusion", "reason_code": "c6_statement_needs_support"},
        {"path": "$.impact", "reason_code": "delivery_source_coverage_missing"},
    ]}}
    result = SimpleNamespace(conclusion=True, case_impact=SimpleNamespace(cannot_generalize=[]))
    gaps = reports._delivery_gaps(detail, result)
    assert any("未分析" in gap for gap in gaps)
    assert any("逐句" in gap for gap in gaps)
    assert any("全案结论" in gap and "原始观察" in gap for gap in gaps)
    assert any("影响范围" in gap and "覆盖" in gap for gap in gaps)


def setup_read(run, steps, *records):
    cursor = Mock()
    cursor.mappings.return_value.all.return_value = steps
    db = SimpleNamespace(execute=AsyncMock(return_value=cursor))
    store = BaselineStore(db, uuid4())
    store.one = AsyncMock(side_effect=[run, *records])
    return store


@pytest.fixture
def run():
    return {
        "id": uuid4(),
        "case_id": uuid4(),
        "state": "unknown",
        "delivery_state": "partial",
    }


async def read(store, run):
    view = await reports.read_partial_report(store, run["case_id"], run["id"])
    return CasePartialReport.model_validate(view)


@pytest.mark.asyncio
async def test_analysis_is_readable_after_timeout_without_calling_it_a_failure(run):
    c3 = attempt("C3", "unknown")
    call = attempt(
        "C3",
        "unknown",
        parent=c3["id"],
        kind="model",
        error={"code": "call_timeout", "message": "private transport body"},
    )
    c6 = attempt("C6", "completed")
    rid, aid = str(run["id"]), str(uuid4())
    scope = {
        "kind": "whole_case",
        "alert_ids": [],
        "object_keys": [],
        "window_start": None,
        "window_end": None,
        "limitations": [],
    }
    core = {
        "conclusion": "已保存研判",
        "closing_note": "保留原记录",
        "findings": [],
        "questions": [
            {
                "id": "q",
                "text": "是否涉及其他对象",
                "state": "unresolved",
                "answer": "待查",
                "evidence_refs": [],
                "scope": scope,
                "evidence_requirements": ["活动记录"],
                "limitations": [],
            }
        ],
        "case_impact": {
            "summary": "范围待核实",
            "supported_changes": [],
            "cannot_generalize": ["缺少关联记录"],
            "affected_scope": scope,
            "next_steps": [],
        },
    }
    publication = dict(
        **core,
        operation_key=str(uuid4()),
        terminal_state=None,
        run_state="unknown",
        delivery_state="partial",
        closing_state="saved",
        closing_delivery_state="partial",
        closing_reason="investigation_execution_uncertain",
        title="留存分析",
        stop_reason="uncertain",
        conclusion_state="uncertain",
        conclusion_origin="model",
        validation_state="accepted",
        recommendations=[],
        change_kind="initial",
        change_summary=None,
        report_artifact_id=aid,
        members=[],
    )
    detail = {
        "type": "delivery_report",
        "run_id": rid,
        "result_id": None,
        "result": publication,
        "limitations": ["member_material_incomplete"],
        "stage_delivery": {"invalid_units": [{"path": "$.analysis.findings[1]"}]},
    }
    receipt = {
        "type": "delivery_receipt",
        "run_id": rid,
        "state": "completed",
        "delivery_state": "partial",
        "report_artifact_id": aid,
        "detail_artifact_id": str(uuid4()),
        "outcome": {"run_id": rid, "result_id": None},
    }
    store = setup_read(run, [c3, call, c6], saved(receipt), saved(detail), saved(core))
    result = await read(store, run)
    assert result.source == "analysis" and result.conclusion == core["conclusion"]
    assert result.run_state == "unknown" and result.completed_stages == ["C6"]
    (issue,) = result.issues
    assert (issue.stage_code, issue.reason_code, issue.state) == (
        "C3",
        "call_timeout",
        "unknown",
    )
    assert (
        "初判答复" in issue.missing_basis and "private" not in result.model_dump_json()
    )
    assert result.questions[0].evidence_requirements == ["活动记录"]
    assert result.gaps == [
        "部分告警的原始材料不完整。",
        "未通过校验 · 调查发现",
        "缺少关联记录",
    ]
    # Even a well-formed, separately checksummed body must agree with the closing.
    other = saved({**core, "conclusion": "不属于本轮"})
    mismatch = await read(
        setup_read(run, [c6], saved(receipt), saved(detail), other), run
    )
    assert (
        mismatch.source == "unavailable" and not mismatch.conclusion and mismatch.gaps
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "record",
    [
        None,
        saved({"run_id": str(uuid4()), "type": "delivery_receipt"}),
        {**saved({"type": "delivery_receipt"}), "sha256": "wrong"},
    ],
)
async def test_missing_or_untrusted_receipt_shows_only_execution_issues(run, record):
    steps = [
        attempt("C2", "failed", kind="tool"),
        attempt("C4", "skipped"),
        attempt("C6", "completed"),
    ]
    store = setup_read(run, steps, record)
    result = await read(store, run)
    assert result.source == "unavailable" and result.gaps and result.conclusion is None
    assert [item.state for item in result.issues] == ["failed", "skipped"]
    assert "不能按查无记录" in result.issues[0].missing_basis
    assert store.one.await_count == 2


@pytest.mark.asyncio
async def test_only_initial_analysis_can_be_verified(run):
    run.update(state="failed", delivery_state="none")
    questions = [
        {
            "id": str(i),
            "state": "unresolved",
            "answer": "待核",
            "evidence_ids": [],
            "limitations": [],
        }
        for i in range(6)
    ]
    summary = {
        "schema_version": reports.initial.EXECUTION_SCHEMA,
        "case_id": str(run["case_id"]),
        "run_id": str(run["id"]),
        "stage": "C3_initial",
        "state": "completed",
        "validation": "structure_scope_checked",
        "analysis": {
            "summary": "初判摘要",
            "questions": questions,
            "findings": [],
            "conflicts": [],
            "followups": [],
            "members": [
                {
                    "alert_id": str(uuid4()),
                    "state": "unresolved",
                    "summary": "待核",
                    "evidence_ids": [],
                    "limitations": [],
                }
            ],
            "domains": [
                {
                    "name": name,
                    "applicability": "undetermined",
                    "reason": "待核",
                    "alert_ids": [],
                    "finding_ids": [],
                    "limitations": [],
                }
                for name in reports.initial.DOMAINS
            ],
        },
    }
    steps = [attempt("C3", "completed"), attempt("C6", "failed")]
    store = setup_read(run, steps, saved(summary, summary["schema_version"]))
    store.read_context = AsyncMock(
        return_value=SimpleNamespace(
            questions=[
                SimpleNamespace(
                    id=str(i), text=f"原始问题{i}", evidence_requirements=["必要材料"]
                )
                for i in range(6)
            ]
        )
    )
    result = await read(store, run)
    assert result.source == "initial" and result.conclusion == "初判摘要"
    assert (
        result.questions[0].text == "原始问题0" and result.questions[0].answer == "待核"
    )
    assert result.gaps and result.issues[0].stage_code == "C6"
    store.read_context.assert_awaited_once_with(run["case_id"], run["id"])


@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["completed", "running", "queued"])
async def test_complete_and_in_flight_rounds_do_not_use_the_partial_reader(run, state):
    run.update(
        state=state, delivery_state="complete" if state == "completed" else "none"
    )
    store = setup_read(run, [])
    with pytest.raises(StoreError) as exc:
        await read(store, run)
    assert exc.value.status == 404
    store.db.execute.assert_not_awaited()
