"""Read one business analysis without submitting work or manufacturing a verdict."""
from sqlalchemy import select

from app.models import socai2 as m

from .analysis_task_store import A, R, T
from .baseline_store import StoreError
from .case_assessment_sources import SOURCES, adopted_result_id
from .stage_delivery import VERSION as DELIVERY_VERSION

# Page chat and knowledge synchronisation do not perform subject analysis.
_KINDS = {
    "alert": ("alert_triage", "alert_basic", "告警分诊"),
    "incident": ("incident_diagnosis", "incident_diagnosis", "事件诊断"),
    "case": ("case_investigation", "baseline", "案件调查"),
}


async def _current(store, kind, subject):
    if kind == "alert":
        return subject["latest_triage_id"], subject["latest_feedback_id"]
    if kind == "incident":
        return subject["latest_diagnosis_id"], None
    assessment_id = subject["current_assessment_id"]
    if not assessment_id:
        return None, None
    table = m.CaseAssessments.__table__
    assessment = await store.one(select(table.c.origin, table.c.validity).where(
        *store.where(table, table.c.id == assessment_id, table.c.case_id == subject["id"])))
    if not assessment or assessment["validity"] != "accepted":
        return None, None
    if assessment["origin"] == "human":
        return None, assessment_id
    refs = (await store.db.execute(select(SOURCES.c.result_id).where(
        *store.where(SOURCES, SOURCES.c.assessment_id == assessment_id,
                     SOURCES.c.case_id == subject["id"])).limit(2))).mappings().all()
    return adopted_result_id(assessment, refs), None


async def _execution(store, kind, sid, run_id):
    task_kind, run_kind, _ = _KINDS[kind]
    tasks = select(T.c.id, T.c.state, T.c.reason_code, T.c.submitted_at, T.c.merged_into_task_id).where(
        *store.where(T, T.c.subject_id == sid, T.c.subject_type == kind, T.c.kind == task_kind))
    attempts = select(A.c.id, A.c.task_id, A.c.run_id, A.c.outcome, A.c.local_state, A.c.started_at,
                      A.c.error_stage, A.c.error_code).where(
        *store.where(A, A.c.subject_id == sid, A.c.subject_type == kind, A.c.kind == task_kind))
    runs = select(R.c.id, R.c.state, R.c.ended_at, R.c.stop_reason, R.c.delivery_state).where(
        *store.where(R, R.c[kind + "_id"] == sid, R.c.kind == run_kind))
    if run_id:
        run = await store.one(runs.where(R.c.id == run_id))
        if not run:
            raise StoreError("run_not_found", 404)
        attempt = await store.one(attempts.where(A.c.run_id == run_id))
        task = await store.one(tasks.where(T.c.id == attempt["task_id"])) if attempt else None
        return task, attempt, run

    # The newest request may have no Run, even if an earlier try on that very
    # task did. A direct (non-dispatcher) Run still counts when it is newer.
    task = await store.one(tasks.order_by(T.c.submitted_at.desc(), T.c.id.desc()).limit(1))
    attempt = None
    if task:
        submitted_at = task["submitted_at"]
        if task["merged_into_task_id"]:
            task = await store.one(tasks.where(T.c.id == task["merged_into_task_id"]))
            if not task or task["state"] == "merged":
                raise StoreError("service_unavailable", 503)
        attempt = await store.one(attempts.where(A.c.task_id == task["id"]).order_by(A.c.attempt_no.desc()).limit(1))
        since = max(submitted_at, attempt["started_at"]) if attempt else submitted_at
        direct = runs.where(R.c.requested_at > since, R.c.state != "pending_update",
                            ~attempts.where(A.c.run_id == R.c.id).exists())
    else:
        direct = runs
    latest = await store.one(direct.order_by(R.c.requested_at.desc(), R.c.id.desc()).limit(1))
    if latest:
        return None, None, latest
    run = None
    if attempt and attempt["run_id"]:
        run = await store.one(runs.where(R.c.id == attempt["run_id"]))
        if not run:
            raise StoreError("service_unavailable", 503)
    return task, attempt, run


async def _result(store, kind, sid, run):
    # A failed diagnosis row is a receipt. Likewise a system-only Case result,
    # even when it includes a closing note, cannot stand in for a model answer.
    if kind == "alert":
        table = m.AlertAssessments.__table__
        query = select(table.c.id, table.c.verdict).where(table.c.kind == "triage")
    elif kind == "incident":
        table = m.IncidentDiagnoses.__table__
        query = select(table.c.id, table.c.business_verdict.label("verdict")).where(
            table.c.state == "completed", table.c.diagnosis["validation_state"].astext == "accepted")
    else:
        table = m.Results.__table__
        # Rejected C6 publications can keep individual findings. Only the
        # stage delivery's retained material paths may reference those parts.
        query = select(table.c.id, table.c.business_verdict.label("verdict")).where(
            table.c.kind == "baseline", table.c.supersedes_result_id.is_(None), table.c.conclusion_origin == "model",
            table.c.validation_state == "accepted", table.c.conclusion_state.in_(("supported", "uncertain")))
    return await store.one(query.where(*store.where(
        table, table.c[kind + "_id"] == sid, table.c.source_run_id == run["id"])))


async def _steps(store, run_id):
    step, artifact = m.RunSteps.__table__, m.Artifacts.__table__
    # Select only receipt flags, never raw replies, error messages or tool input.
    retained = select(artifact.c.id).where(*store.where(
        artifact, artifact.c.run_id == run_id, artifact.c.step_id == step.c.id,
        artifact.c.kind == "source_snapshot", artifact.c.schema_version == DELIVERY_VERSION,
        artifact.c.content_json["type"].astext == "stage_delivery",
        artifact.c.content_json[("use", "material_paths", "0")].astext.is_not(None))).exists()
    query = select(
        step.c.id, step.c.kind, step.c.state, step.c.stage_code, step.c.returned_rows,
        step.c.output_artifact_id.is_not(None).label("saved"),
        step.c.error["code"].astext.label("code"),
        step.c.error["request_dispatched"].astext.label("sent"),
        retained.label("retained"),
    ).where(*store.where(step, step.c.run_id == run_id)).order_by(step.c.seq)
    return (await store.db.execute(query)).mappings().all()


async def _member_scope_rejected(store, run):
    """Check the signed stage receipt, never the provider's response text."""
    if not run or run["stop_reason"] != "stage_core_conclusion_unavailable":
        return False
    artifact = m.Artifacts.__table__
    rejected = select(artifact.c.id).where(*store.where(
        artifact, artifact.c.run_id == run["id"], artifact.c.kind == "source_snapshot",
        artifact.c.schema_version == DELIVERY_VERSION, artifact.c.material_state == "complete",
        artifact.c.content_json["type"].astext == "stage_delivery",
        artifact.c.content_json["invalid_units"].contains([{"reason_code": "source_scope_mismatch"}]),
    )).exists()
    return await store.db.scalar(select(rejected))


_REVIEW = {
    "alert": "按原始告警核实时间、对象和活动是否获授权，核实前保留待复核。",
    "incident": "逐条核对成员告警、时间线和各自的证据，未证实的关联保留待复核。",
}


async def _review_action(store, kind, run, status, explanation, next_step):
    if kind not in _REVIEW or status not in {"unknown", "failed", "no_judgment", "partial"}:
        return explanation, next_step
    if kind == "incident" and await _member_scope_rejected(store, run):
        explanation = "事件诊断已收到答复，部分引用超出对应成员的证据范围，未形成有效的全事件判断。"
    if status == "unknown":
        return explanation, "先核实本轮执行回执，结果未确认前不要重复派发。" + _REVIEW[kind]
    return explanation, _REVIEW[kind]


async def missing_source_review(store, kind, subject_id):
    """A missing pointer alone doesn't tell us whether a new task has even started."""
    task, attempt, run = await _execution(store, kind, subject_id, None)
    if task and task["state"] in {"accepted", "waiting", "running"}:
        return None
    if (attempt and attempt["local_state"] == "running") or (
        run and run["state"] not in {"unknown", "failed"}
    ):
        return None
    if not run and (not task or task["state"] != "failed"):
        return None
    steps = await _steps(store, run["id"]) if run else []
    status, _, why, _, action = _describe(_KINDS[kind][2], task, attempt, run, steps, None, False)
    if status not in {"unknown", "failed", "no_judgment", "partial"}:
        return None
    why, action = await _review_action(store, kind, run, status, why, action)
    return why + action


_STAGES = {
    "A": "告警分诊", "I": "事件诊断", "C1": "调查取材", "C2": "背景查询",
    "C3": "调查初判", "C3.reanalysis": "补证复核", "C4": "调查取证",
    "C5": "关联核查", "C6": "综合研判",
}
_SKIPS = {
    "no_changes": "材料没有变化",
    "automatic_attempts_stopped": "已暂停自动分析",
    "membership_changed": "成员范围已变更",
    "closed_before_start": "对象已办结",
    "subject_scope_empty": "没有可分析的成员",
    "expired": "已超过自动分析期限",
    "not_registered": "没有自动分析登记",
}
_INVALID = {
    "model_response_envelope_invalid", "model_choices_invalid", "model_content_or_tool_protocol_invalid",
    "model_response_not_complete", "model_usage_unknown_or_inconsistent", "provider_usage_exceeds_reservation",
    "model_response_invalid", "invalid_model_output", "model_output_invalid",
}
_NO_CORE = {"stage_core_conclusion_unavailable", "final_core_not_qualified",
            "partial_analysis_saved_conclusion_rejected"}
_UNSENT = {"model_input_contract_rejected", "model_deadline_before_dispatch",
           "capacity_exceeded", "model_context_capacity_exceeded", "model_token_budget_insufficient"}


def _step_label(step, label):
    if not step:
        return label
    code = step["stage_code"]
    if step["kind"] == "tool" and code == "A":
        return "告警背景查询"
    return _STAGES.get(code) or _STAGES.get(code.partition(".")[0], label)


def _issue(steps, unknown, terminal_reason):
    # Wrappers often repeat their child's error. Prefer the actual call, and
    # the final judgment over a preceding optional lookup.
    states = {"unknown", "timeout"} if unknown else {"failed", "timeout", "cancelled"}
    problems = [s for s in reversed(steps) if s["state"] in states]
    matching = [s for s in problems if s["code"] == terminal_reason]
    if matching and terminal_reason:
        problems = matching
    return next((s for s in problems if s["kind"] == "model"), problems[0] if problems else None)


def _evidence(steps):
    return [s["id"] for s in steps if s["retained"] or (s["state"] == "completed" and s["saved"] and (
        (s["kind"] == "tool" and (s["returned_rows"] or 0) > 0)
        or (s["kind"] == "stage" and s["stage_code"] in {"C3", "C3.reanalysis", "C4.deep"})
        or s["kind"] == "graph"))]


def _queries(steps, missing):
    tools = [s for s in steps if s["kind"] == "tool"]
    notes = []
    if any(s["state"] == "completed" and s["returned_rows"] == 0 for s in tools):
        notes.append("有查询未命中记录")
    if any(s["state"] == "failed" for s in tools):
        notes.append("有查询失败")
        missing.append("失败查询的有效结果")
    if any(s["state"] in {"unknown", "timeout"} for s in tools):
        notes.append("有查询结果待核实")
        missing.append("未确认的查询回执")
    if any(s["state"] == "skipped" for s in tools):
        notes.append("有查询未执行")
    return "，".join(notes) + "。" if notes else ""


def _describe(label, task, attempt, run, steps, verdict, has_result):
    """Decide from persisted execution facts before considering delivery or verdict."""
    if not run and not task:
        return "not_submitted", label, f"尚未提交{label}。", ["分析任务"], "先核对已有材料和办理状态。"
    if not run and task["state"] == "skipped":
        why = _SKIPS.get(task["reason_code"], "不满足执行条件")
        return "skipped", label, f"{why}，本次跳过{label}。", [], "核对当前范围和已有判断。"
    if run and run["state"] == "pending_update":
        return "queued", label, f"{label}等待启动。", ["执行回执"], "稍后查看本轮进度。"
    if not run and not attempt and task["state"] in {"accepted", "waiting"}:
        return "queued", label, f"{label}任务已受理，等待执行。", ["执行回执"], "稍后查看任务进度。"

    state = run["state"] if run else None
    outcome = attempt["outcome"] if attempt else None
    # A real terminal Run can arrive after a worker has already recorded an
    # unknown local outcome. Do not reinterpret a timeout from its name alone.
    settled = run and state in {"completed", "failed"} and run["ended_at"] is not None
    unknown = state == "unknown" or (not settled and outcome == "unknown")
    issue = _issue(steps, unknown, run and run["stop_reason"])
    stage = _step_label(issue, label) if run else label + "准备"
    code = ((issue and issue["code"]) or (run and run["stop_reason"])
            or (attempt and attempt["error_code"]) or (task and task["reason_code"]))
    if unknown:
        why = "等待超时" if code == "call_timeout" or (issue and issue["state"] == "timeout") else "执行回执不完整"
        return "unknown", stage, f"{stage}{why}，执行结果未知。", ["最终执行回执"], "先核实本次执行进度。"
    if state == "cancelled":
        return "skipped", stage, f"本轮{stage}已取消。", ["本轮完整判断"], "查看取消记录和已有材料。"
    if not settled and (state == "running" or
                        (attempt and attempt["local_state"] == "running")):
        active = next((s for s in reversed(steps) if s["state"] == "running"), None)
        stage = _step_label(active, stage)
        return "running", stage, f"正在进行{stage}。", ["最终执行回执"], "稍后查看本轮进度。"

    failed = state == "failed" or (not settled and (outcome == "failed" or (task and task["state"] == "failed")))
    partial = run and run["delivery_state"] == "partial" and (has_result or any(s["retained"] for s in steps))
    if failed and not run:
        return "failed", stage, f"{stage}未完成，尚未建立分析轮次。", ["本轮分析输入或执行回执"], "核对任务和输入材料。"
    if failed and (code == "service_unavailable" or code == "model_not_configured"):
        sent = "，请求未发出" if code == "model_not_configured" or (issue and issue["sent"] == "false") else ""
        return "failed", stage, f"{stage}服务不可用{sent}。", ["模型答复"], "核对模型服务和任务状态。"
    if failed and (code in _UNSENT or (issue and issue["sent"] == "false")):
        return "failed", stage, f"{stage}未能发出模型请求。", ["有效输入和模型答复"], "核对输入范围和执行限制。"
    if failed and code in _INVALID:
        return "no_judgment", stage, f"{stage}返回异常，未取得有效判断。", ["通过校验的模型答复"], "核对返回格式和原始依据。"
    if failed and code not in _NO_CORE and not partial:
        return "failed", stage, f"{stage}未完成，本次未取得有效判断。", ["有效执行结果"], "核对失败步骤和已有材料。"

    # C6 may form a new judgment from the original evidence after a C3
    # interruption. Preserve both facts, even when the final delivery is valid.
    if verdict and any(s["stage_code"] == "C3" and s["kind"] in {"stage", "model"}
                       and s["state"] in {"failed", "timeout", "skipped", "cancelled"} for s in steps):
        note = "待复核判断" if verdict == "needs_review" else "判断"
        if partial:
            return ("partial", "调查初判", f"调查初判有步骤未成功，综合研判已给出{note}。",
                    ["未覆盖部分的依据"], "查看综合研判的依据，核对初判缺项。")
        return ("needs_review" if verdict == "needs_review" else "completed", "综合研判",
                f"调查初判有步骤未成功，综合研判已给出{note}。", [], "核对综合研判的依据和初判记录。")
    if partial:
        if not verdict:
            return "partial", label, f"{label}仅保留部分成果，未取得有效判断。", ["本轮有效判断及其依据"], "查看保留的片段并人工核实缺项。"
        note = "，判断为待复核" if verdict == "needs_review" else "，已有本轮判断"
        return "partial", label, f"{label}部分完成{note}。", ["未覆盖部分的依据"], "核对本轮判断的适用范围和缺项。"
    if not verdict:
        return "no_judgment", stage, f"{stage}未取得有效判断。", ["明确的业务判定及其依据"], "核对原始依据，必要时人工研判。"
    if verdict == "needs_review":
        return "needs_review", label, f"{label}已给出待复核判断。", ["足以确定性质的依据"], "查看待核事项，补充依据后人工确认。"
    return "completed", label, f"{label}已有本轮判断。", [], "查看本轮判断和依据。"


async def read_status(store, kind, subject_id, *, run_id=None):
    subject = await store.subject(kind, subject_id)
    current, human = await _current(store, kind, subject)
    task, attempt, run = await _execution(store, kind, subject_id, run_id)
    result = await _result(store, kind, subject_id, run) if run else None
    steps = await _steps(store, run["id"]) if run else []
    verdict = result["verdict"] if result and run["state"] == "completed" else None
    result_id = result["id"] if result else None
    status, stage, explanation, missing, next_step = _describe(
        _KINDS[kind][2], task, attempt, run, steps, verdict, bool(result))
    if (run_id is None and kind in _REVIEW and task and task["state"] == "waiting"
            and task["reason_code"] == "retry_scheduled"):
        status, stage = "queued", _KINDS[kind][2]
        explanation = f"{stage}上次尝试失败，已安排自动重试。"
        missing, next_step = ["重试结果"], "等待自动重试，稍后查看任务进度。"
    if not result:
        explanation, next_step = await _review_action(store, kind, run, status, explanation, next_step)
    evidence = _evidence(steps)
    explanation += _queries(steps, missing)
    if evidence and not result:
        explanation += "本轮保留了可查材料。"
    if current and current != result_id:
        explanation += "当前结果来自其他轮次。"
    if human:
        explanation += "另有人工判断。"
    return {
        "subject_type": kind, "subject_id": subject_id,
        "task_id": task["id"] if task else None, "task_state": task["state"] if task else None,
        "attempt_id": attempt["id"] if attempt else None,
        "run_id": run["id"] if run else None, "run_state": run["state"] if run else None,
        "delivery_state": run["delivery_state"] if run else None, "verdict": verdict,
        "result_id": result_id, "evidence_step_ids": evidence,
        "current_result_id": current, "human_assessment_id": human,
        "status": status, "stage": stage, "explanation": explanation,
        "missing": missing, "next_step": next_step,
    }
