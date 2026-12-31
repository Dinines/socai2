"""Read the retained, non-authoritative parts of one baseline investigation."""

from uuid import UUID

from sqlalchemy import select

from app.models.socai2 import RunSteps

from . import baseline_analysis_contract as initial
from . import baseline_delivery_contract as final
from .baseline_closing import InterruptedReport
from .baseline_contracts import Publication
from .baseline_store import RES, F, R, StoreError, digest
from .case_citation_quality import accepted

S = RunSteps.__table__

# Translate only documented coverage flags. Execution messages may contain private
# transport data and are never a source of evidence or diagnostic copy.
_GAPS = {
    "initial_members_not_analyzed": "调查初判中有告警未分析，需结合综合研判核对覆盖范围。",
    "C3_delivery_incomplete": "初判答复存在未交付的内容。",
    "C6_delivery_incomplete": "综合研判未交付全部内容。",
    "member_coverage_incomplete": "分析未覆盖本轮范围内的所有告警。",
    "member_material_incomplete": "部分告警的原始材料不完整。",
    "members_not_read": "部分告警材料尚未完整读取。",
    "members_not_analyzed": "部分告警尚未完成分析。",
    "question_coverage_incomplete": "部分调查问题没有对应的分析。",
    "source_graph_unavailable": "缺少本轮来源关系图，无法据此核对关联。",
    "source_graph_incomplete": "来源关系图不完整，部分关联仍待核实。",
    "background_source_coverage_incomplete": "背景资料未覆盖全部待查来源。",
    "frozen_input_loss_or_unknown_omission": "调查开始时留存的材料存在缺项。",
    "final_input_loss_or_unknown_omission": "综合研判收到的材料存在缺项。",
    "final_output_missing_or_invalid_units": "综合研判的部分内容缺失或未通过校验。",
    "unresolved_conflicts": "已有证据之间仍存在未解决的冲突。",
    "no_accepted_final_model_conclusion": "未取得通过校验的综合研判结论。",
    "invalid_final_claims_excluded_valid_analysis_retained": "最终结论未通过校验，仅保留可核对的分析。",
}
_BACKGROUND = {
    "assets": "资产", "history": "历史记录", "knowledge": "知识库",
    "threat_intel": "威胁情报", "ueba": "用户行为分析", "graph": "关系图谱",
}
_QUERY_GAPS = {
    "source_not_connected": "未接入，本轮无查询结果。",
    "tool_budget_reserved_for_evidence": "未查询，本轮剩余额度已预留给后续取证。",
    "tool_budget_exhausted": "未查询，本轮查询额度已用完。",
    "no_supported_frozen_objects": "没有可用于查询的调查对象。",
}
_INVALID = {
    "c6_statement_needs_one_sentence": "单条陈述没有按一句一条提交，无法逐句核对依据。",
    "c6_statement_needs_support": "陈述缺少直接支持它的原始观察，请核对该项的材料与引用。",
    "delivery_source_coverage_missing": "引用的依据没有覆盖全部声明的告警。",
}
_MISSING = {
    "C1": "缺少完整的本轮调查范围或初始材料。",
    "C2": "缺少该次背景核查的有效返回。",
    "C3": "缺少可核实的初判答复，无法据此确认初始判断及其依据。",
    "C3.reanalysis": "未取得补证后的有效分析，新增依据对原判断的影响待核实。",
    "C4": "缺少该次取证结果，不能据此排除相关行为。",
    "C5": "缺少该次关系核查结果，关联仍待确认。",
    "C6": "未取得该次综合研判的完整有效答复。",
}
_UNITS = {
    "conclusion": "全案结论",
    "impact": "影响范围",
    "comparison": "与前次判断的对照",
    "analysis": "调查分析",
    "findings": "调查发现",
    "members": "告警分析",
    "questions": "调查问题的答复",
    "recommendations": "处置建议",
    "closing_note": "收尾说明",
    "business_verdict": "业务判定",
    "domains": "分项研判",
}


def _issue(step):
    code = (step["error"] or {}).get("code")
    state = step["state"]
    stage = step["stage_code"]
    missing = _MISSING.get(stage) or _MISSING.get(
        (stage or "").split(".")[0], "缺少该步骤的有效返回。"
    )
    if step["kind"] == "tool":
        missing = "没有取得本次查询的有效结果，不能按查无记录处理。"
        source = _BACKGROUND.get(step.get("name")) if stage == "C2" else None
        if source:
            missing = source + _QUERY_GAPS.get(code, "查询未取得有效结果，不能按查无记录处理。")
    if state == "timeout" or code == "call_timeout":
        reason = "call_timeout"
    elif state == "skipped" or (step["error"] or {}).get("request_dispatched") is False:
        reason = "not_dispatched"
    else:
        reason = state
    return {
        "stage_code": stage or "other",
        "kind": step["kind"],
        "state": state,
        "reason_code": reason,
        "missing_basis": missing,
    }


def _steps(steps):
    problems = [
        s
        for s in steps
        if s["state"] in {"unknown", "failed", "timeout", "cancelled", "skipped"}
    ]
    # The wrapper and its call can both report the same interruption.
    parents = {(s["parent_step_id"], s["state"]) for s in problems}
    issues = [_issue(s) for s in problems if (s["id"], s["state"]) not in parents]
    completed = list(
        dict.fromkeys(
            s["stage_code"]
            for s in steps
            if s["state"] == "completed"
            and s["kind"] == "stage"
            and s["name"] != "system_closing"
            and s["stage_code"]
        )
    )
    return completed, issues


def _delivery_gaps(detail, result):
    gaps = [
        _GAPS[key]
        for key in detail.get("limitations") or []
        if isinstance(key, str) and key in _GAPS
    ]
    stage = detail.get("stage_delivery")
    if isinstance(stage, dict):
        for key, label in (("missing_units", "缺少"), ("invalid_units", "未通过校验")):
            for unit in stage.get(key) or []:
                path = unit.get("path") if isinstance(unit, dict) else None
                if not isinstance(path, str):
                    continue
                parts = [piece.partition("[")[0] for piece in path.split(".")]
                field = next((_UNITS[k] for k in reversed(parts) if k in _UNITS), None)
                if field:
                    detail_text = _INVALID.get(unit.get("reason_code")) if key == "invalid_units" else None
                    gaps.append(f"{field}未通过校验，{detail_text}" if detail_text else f"{label} · {field}")
    if not result.conclusion:
        gaps.append("未保存可供核对的全案结论。")
    gaps.extend(result.case_impact.cannot_generalize)
    return list(dict.fromkeys(gaps))


def _question(question, answer=None):
    # Preserve the frozen prompt and evidence needs. Only a saved answer for
    # that question can supply its text/state, never a later round's answer.
    answer = answer or question
    limits = {
        "source_analysis_question_not_applicable": "本轮分析认为该问题不适用。",
        "final_synthesis_not_accepted_prior_question_answers_remain_in_artifacts": "未取得通过校验的最终答复，前序回答仅保留在原记录中。",
    }
    return {
        "text": question.text,
        "state": "answered" if answer.state == "not_applicable" else answer.state,
        "answer": answer.answer,
        "evidence_requirements": question.evidence_requirements,
        "limitations": [limits.get(item, item) for item in answer.limitations],
    }


async def _artifact(store, run, step, identity, kind, schemas):
    row = await store.one(
        select(F.c.content_json, F.c.sha256, F.c.schema_version).where(
            *store.where(
                F,
                F.c.id == UUID(str(identity)),
                F.c.case_id == run["case_id"],
                F.c.run_id == run["id"],
                F.c.step_id == step["id"],
                F.c.kind == kind,
                F.c.schema_version.in_(schemas),
                F.c.material_state == "complete",
                F.c.blob_ref.is_(None),
            )
        )
    )
    if (
        not row
        or not isinstance(row["content_json"], dict)
        or digest(row["content_json"]) != row["sha256"]
    ):
        raise ValueError("unavailable_artifact")
    if (
        row["content_json"].get("schema_version", row["schema_version"])
        != row["schema_version"]
    ):
        raise ValueError("schema_mismatch")
    return row["content_json"]


async def _delivery(store, run, step):
    rid = str(run["id"])
    receipt = await _artifact(
        store,
        run,
        step,
        step["output_artifact_id"],
        "source_snapshot",
        final.READ_SCHEMAS,
    )
    if (
        receipt["type"] != "delivery_receipt"
        or receipt["run_id"] != rid
        or receipt["state"] != step["state"]
        or receipt["outcome"]["run_id"] != rid
    ):
        raise ValueError("receipt_mismatch")
    detail = await _artifact(
        store,
        run,
        step,
        receipt["detail_artifact_id"],
        "source_snapshot",
        final.READ_SCHEMAS,
    )
    core = await _artifact(
        store,
        run,
        step,
        receipt["report_artifact_id"],
        "report_json",
        final.READ_SCHEMAS,
    )
    raw = detail["result"]
    if (
        detail["type"] != "delivery_report"
        or detail["run_id"] != rid
        or detail["result_id"] != receipt["outcome"]["result_id"]
        or raw["report_artifact_id"] != receipt["report_artifact_id"]
        or raw["delivery_state"] != receipt["delivery_state"]
        or any(
            raw[key] != core[key]
            for key in (
                "conclusion",
                "closing_note",
                "case_impact",
                "findings",
                "questions",
            )
        )
    ):
        raise ValueError("report_mismatch")
    if run["state"] == "unknown":
        if detail["result_id"] is not None or core.get("result_id") is not None:
            raise ValueError("unexpected_result")
        publication = InterruptedReport.model_validate(raw)
    else:
        if (
            raw["terminal_state"] != run["state"]
            or core["result_id"] != detail["result_id"]
        ):
            raise ValueError("result_mismatch")
        saved = await store.one(
            select(RES.c.id).where(
                *store.where(
                    RES,
                    RES.c.id == UUID(detail["result_id"]),
                    RES.c.source_run_id == run["id"],
                    RES.c.case_id == run["case_id"],
                    RES.c.report_artifact_id == UUID(receipt["report_artifact_id"]),
                )
            )
        )
        if not saved:
            raise ValueError("unbound_result")
        publication = Publication.model_validate(raw)
    return {
        "source": "analysis" if publication.conclusion_origin == "model" else "closing",
        "conclusion": publication.conclusion,
        "closing_note": publication.closing_note,
        "impact": publication.case_impact.summary,
        "findings": [
            {
                "statement": f.statement,
                "state": f.state,
                "limitations": f.limitations,
                "support_count": len(f.support),
                "counter_count": len(f.counterevidence),
            }
            for f in publication.findings
        ],
        "questions": [_question(q) for q in publication.questions],
        "gaps": _delivery_gaps(detail, publication),
    }


async def _initial(store, run, step):
    data = await _artifact(
        store,
        run,
        step,
        step["output_artifact_id"],
        "source_snapshot",
        initial.READ_SCHEMAS,
    )
    if (
        data["run_id"] != str(run["id"])
        or data["case_id"] != str(run["case_id"])
        or data["stage"] != "C3_initial"
        or data["state"] != "completed"
        or not accepted(data)
    ):
        raise ValueError("initial_mismatch")
    schema = (
        initial.ExecutionAnalysis
        if data["schema_version"] == initial.EXECUTION_SCHEMA
        else initial.Analysis
    )
    analysis = schema.model_validate(data["analysis"])
    questions = []
    gaps = []
    try:
        context = await store.read_context(run["case_id"], run["id"])
    except StoreError as exc:
        if exc.status != 422 and exc.code not in {
            "frozen_c1_context_not_available",
            "frozen_c1_context_invalid",
        }:
            raise
        gaps.append("原始调查问题无法核实，未展示初判中的问题答复。")
    else:
        prompts = {q.id: q for q in context.questions}
        for answer in analysis.questions:
            if answer.id in prompts:
                questions.append(_question(prompts[answer.id], answer))
        if len(questions) != len(analysis.questions):
            gaps.append("部分初判答复未能对应到本轮调查问题。")
    return {
        "source": "initial",
        "conclusion": analysis.summary,
        "questions": questions,
        "gaps": gaps,
        "findings": [
            {
                "statement": f.statement,
                "state": f.state,
                "limitations": f.limitations,
                "support_count": len(f.support_ids),
                "counter_count": len(f.counter_ids),
            }
            for f in analysis.findings
        ],
    }


async def read_partial_report(store, case_id, run_id):
    run = await store.one(
        select(R).where(
            *store.where(
                R, R.c.case_id == case_id, R.c.id == run_id, R.c.kind == "baseline"
            )
        )
    )
    if not run or not (
        run["state"] in {"unknown", "failed", "cancelled"}
        or (run["state"] == "completed" and run["delivery_state"] == "partial")
    ):
        raise StoreError("partial_report_not_found", 404)
    steps = (
        (
            await store.db.execute(
                select(
                    S.c.id,
                    S.c.parent_step_id,
                    S.c.stage_code,
                    S.c.kind,
                    S.c.name,
                    S.c.state,
                    S.c.output_artifact_id,
                    S.c.error,
                )
                .where(*store.where(S, S.c.run_id == run_id))
                .order_by(S.c.seq)
            )
        )
        .mappings()
        .all()
    )
    completed, issues = _steps(steps)
    report = {
        "case_id": case_id,
        "run_id": run_id,
        "run_state": run["state"],
        "delivery_state": run["delivery_state"],
        "source": "unavailable",
        "conclusion": None,
        "closing_note": None,
        "impact": None,
        "findings": [],
        "questions": [],
        "issues": issues,
        "completed_stages": completed,
        "gaps": [],
    }
    # Only follow explicit stage outputs. Never search for a plausible-looking
    # model response or use the Case's current result as a substitute.
    for stage, read in (("C6", _delivery), ("C3", _initial)):
        candidates = [
            s
            for s in steps
            if s["stage_code"] == stage
            and s["kind"] == "stage"
            and s["state"] == "completed"
            and s["output_artifact_id"]
        ]
        if len(candidates) != 1:
            if stage == "C6":
                report["gaps"].append("没有可唯一定位的本轮综合研判记录。")
            continue
        try:
            part = await read(store, run, candidates[0])
        except (KeyError, TypeError, ValueError):
            report["gaps"].append(
                "无法核实本轮综合研判原件。"
                if stage == "C6"
                else "无法核实本轮初判原件。"
            )
            continue
        report["gaps"].extend(part.pop("gaps"))
        report.update(part)
        if report["source"] != "closing":
            break
    return report
