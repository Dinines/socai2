"""Render one scoped investigation export as a standalone, offline audit page."""
import html
import json
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from processing_audit_assessment import (
    REASONS,
    feedback_signature,
    feedback_versions,
    only,
    recorded_freshness,
    same_case,
    source_run,
)
from processing_audit_delivery import incident_fields, run_delivery
from processing_audit_flow import (
    OVERVIEW_STYLE,
    SOURCES,
    STATES,
    TOOLS,
    case_overview,
    render_flow,
)
from processing_audit_inspector import PANEL
from processing_audit_inspector import SCRIPT as INSPECTOR_SCRIPT
from processing_audit_inspector import STYLE as INSPECTOR_STYLE
from processing_audit_memory import STYLE as MEMORY_STYLE
from processing_audit_memory import render_memory
from processing_audit_memory_data import memory_view
from processing_audit_questions import CaseQuestions, question_anchor
from read_processing_audit_20261106 import encoded

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "services/api"))
from app.socai2.stage_partial_history import (
    VERSION as STAGE_DELIVERY_VERSION,
)
from app.socai2.stage_partial_history import partial_history
from processing_audit_knowledge import knowledge_outputs

BEIJING = timezone(timedelta(hours=8))
MODULES = {
    "alert_basic": "A · 告警分诊",
    "incident_diagnosis": "I · 事件诊断",
    "baseline": "C · Case 调查",
    "ai_question": "Q · AI 问答",
}
ARTIFACT_NAMES = {
    "input_snapshot": "执行输入快照", "source_snapshot": "留存的材料或回执",
    "model_request": "模型请求", "model_response": "模型原答或错误回执",
    "tool_request": "查询请求", "tool_response": "查询返回",
    "domain_analysis": "领域分析", "deep_analysis": "问题深查结果",
    "alert_graph": "告警关系图", "report_json": "结构化报告", "report_markdown": "报告正文",
}
STEP_NAMES = {
    ("A", "stage"): "汇总告警分诊", ("A", "model"): "向模型请求分诊",
    ("I", "stage"): "汇总并保存事件诊断", ("I", "model"): "向模型请求事件诊断",
    ("C1.executor", "stage"): "准备本轮执行计划", ("C2", "stage"): "汇总背景信息",
    ("C4.materials", "stage"): "整理主分析要用的材料", ("C3", "stage"): "汇总初次分析",
    ("C3", "model"): "向模型请求初次分析", ("C4.routing", "stage"): "记录每条补查建议的去向",
    ("C4.deep", "stage"): "深查一个具体问题", ("C4.deep", "model"): "请模型决定如何继续深查",
    ("C5", "graph"): "根据已保存的材料构图", ("C6", "stage"): "整理并保存最终交付",
    ("C6", "model"): "向模型请求最终结论", ("C3.reanalysis", "stage"): "补证后重新分析",
    ("C3.reanalysis", "model"): "向模型请求重新分析",
}
TEST_MATERIALS = (
    ("测试前准备了什么", (
        ("plan", "本案测试计划", "列出测试主体和要调查的时间范围。流程图中的颜色由实际执行记录决定。"),
        ("inputs", "投入测试的告警", "这是测试送进去的原始材料。告警分诊和事件诊断各自实际使用的版本，可以在对应轮次的“输入”中查看。"),
        ("lake_rows", "测试日志及核对结果", "这是为本案准备或核对过的日志。要确认调查实际查过哪些日志，请查看流程中的查询步骤及其输出。"),
    )),
    ("测试怎样启动各轮处理", (
        ("receipts", "作业调用及返回", "这里记录测试程序发起了什么调用、处理程序当时怎样返回。实际模型请求和原始答复保存在各步骤的工件里。"),
    )),
    ("执行后查到了什么", (
        ("page_fields", "从数据库整理出的页面字段", "用来核对哪些字段有值、哪些为空。可与前面的正式结果和当前判断对照。"),
        ("page_reads", "通过页面读取方法查到的值", "这是测试完成后再次查询得到的结果。例如，事件诊断发布的摘要能否在事件页面读到。"),
    )),
)


def esc(value):
    return html.escape(str(value), quote=True)


def raw(label, value, *, record=False):
    body = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)
    attr = ' data-record-json' if record else ''
    return f"<details><summary>{esc(label)}</summary><pre{attr}>{esc(body)}</pre></details>"


def beijing(value):
    if not value:
        return "未记录"
    try:
        stamp = datetime.fromisoformat(value)
        if stamp.utcoffset() is not None:
            return stamp.astimezone(BEIJING).strftime("%Y-%m-%d %H:%M:%S.%f").rstrip("0").rstrip(".")
    except (TypeError, ValueError):
        pass
    return f"{value}（无法换算时区）"


def fields(items):
    pairs = "".join(f"<dt>{esc(label)}</dt><dd>{esc(value) if value is not None else '未记录'}</dd>"
                    for label, value in items)
    return f"<dl>{pairs}</dl>"


def model_excerpt(reply):
    if not isinstance(reply, dict):
        return ""
    choices = reply.get("choices") or []
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        return ""
    message = choices[0].get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, str):
        return ""
    try:
        answer = json.loads(content)
    except ValueError:
        return ""
    if isinstance(answer, dict):
        for field in ("summary", "rationale", "conclusion", "answer", "reason"):
            value = answer.get(field)
            if isinstance(value, str) and value.strip():
                return value[:160] + ("…" if len(value) > 160 else "")
    return ""


def artifact_note(artifact):
    kind = artifact.get("kind")
    body = artifact.get("content_json")
    if not isinstance(body, dict):
        return ""
    if kind == "model_request":
        return "发送给模型的请求" + (f' · {body["model"]}' if body.get("model") else "")
    if kind == "model_response":
        reply = body.get("payload", body)
        if not isinstance(reply, dict):
            return ""
        transport = reply.get("transport_error") or {}
        if isinstance(transport, dict) and transport.get("http_status") is not None:
            return f'调用回执 · HTTP {transport["http_status"]}' + (" · 未收到原答" if reply.get("raw") is None else "")
        if reply.get("raw") is not None:
            reason = reply.get("validation_error")
            state = f"模型原答已保存 · 校验错误 {reason}" if reason else "模型原答已保存"
            excerpt = model_excerpt(reply["raw"])
            return f"{state}。原答摘录　{excerpt}" if excerpt else state
    if kind in {"tool_request", "tool_response"}:
        parts = [body.get("tool_name"), body.get("state")]
        if body.get("returned_rows") is not None:
            parts.append(f'返回 {body["returned_rows"]} 行')
        error = body.get("error")
        parts.append(body.get("reason") or (error.get("code") if isinstance(error, dict) else None))
        return " · ".join(str(part) for part in parts if part)
    if body.get("type") == "delivery_report" and isinstance(body.get("result"), dict):
        return body["result"].get("conclusion") or body["result"].get("title") or ""
    result = body.get("output")
    if isinstance(result, dict) and isinstance(body.get("outcome"), dict):
        return result.get("summary") or result.get("rationale") or ""
    return ""


def artifact_ref(identity, directory, *, inline=False):
    if identity is None:
        return '<span class="quiet">未记录</span>'
    match = directory.get(identity)
    if match is None:
        return f'<span class="missing">{esc(identity)}（此快照缺少工件原件）</span>'
    index, artifact = match
    kind = artifact.get("kind")
    label = f'{esc(ARTIFACT_NAMES.get(kind, kind))} · {esc(identity)}'
    if inline:
        note = artifact_note(artifact)
        preview = f'<span class="quiet">{esc(note)}</span>' if note else ""
        return (preview + f'<details class="step-artifact" data-target="artifact-{index}"><summary>{label}</summary>'
                f'<a href="#artifact-{index}">定位到工件原件</a></details>')
    return f'<a href="#artifact-{index}">{label}</a>'


def refs(items):
    return "<dl>" + "".join(f"<dt>{esc(label)}</dt><dd>{markup}</dd>" for label, markup in items) + "</dl>"


def render_step(step, attached, directory, step_anchor):
    pointers = [("输入", "input_artifact_id"), ("输出", "output_artifact_id"), ("复用", "reused_artifact_id")]
    links = []
    for label, field in pointers:
        identity = step.get(field)
        markup = artifact_ref(identity, directory, inline=True)
        if identity is None and label in {"输入", "输出"}:
            markup = f'<span class="quiet">未绑定单独的{label}工件</span>'
        if label == "输入" and step.get("actual_args") is not None:
            markup += raw("实际调用参数", step["actual_args"])
        if label == "输出" and step.get("error") is not None:
            markup += raw("错误回执", step["error"])
        links.append((label, markup))
    linked = {step.get(field) for _, field in pointers}
    other = [artifact_ref(f["id"], directory, inline=True) for f in attached if f["id"] not in linked]
    links.append(("其他关联工件", "<br>".join(other) or '<span class="quiet">无记录</span>'))
    code, kind, name = step.get("stage_code"), step.get("kind"), step.get("name")
    action = STEP_NAMES.get((code, kind), name)
    if kind == "tool":
        tool = (step.get("actual_args") or {}).get("tool_name") or name
        action = "查询" + (SOURCES.get(tool) or TOOLS.get(tool) or str(tool))
    elif name == "system_closing":
        action = "保存系统兜底报告"
    title = f'步骤 {step.get("seq")} · {action}'
    state = esc(STATES.get(step.get("state"), (step.get("state") or "未记录",))[0])
    summary = f'<summary>{esc(title)} <code>{state}</code></summary>'
    facts = [("步骤 ID", step.get("id")), ("流程编号 / 类型", f"{code} / {kind}"), ("程序记录名", name),
             ("开始", beijing(step.get("started_at"))), ("结束", beijing(step.get("ended_at")))]
    if step.get("returned_rows") is not None:
        facts.append(("实际返回行数", step["returned_rows"]))
    if isinstance(step.get("error"), dict):
        facts.append(("错误或跳过原因", step["error"].get("code") or step["error"].get("message")))
    usage = raw("用量", step["usage"]) if step.get("usage") is not None else ""
    return (f'<details class="step" id="{esc(step_anchor)}" data-record-kind="step" data-record-id="{esc(step["id"])}"'
            f' data-run-id="{esc(step.get("run_id") or "")}" data-parent-step-id="{esc(step.get("parent_step_id") or "")}">'
            + summary + refs(links) + fields(facts)
            + usage + raw("步骤记录（数据库 run_steps）", step, record=True) + "</details>")


def frozen_input(run, directory):
    identity = run.get("input_artifact_id")
    match = directory.get(identity)
    source = (match[1].get("content_json") if match else None) or {}
    parts = ["<h4>输入</h4>"]
    if match:
        parts.append("<p>这是本轮开始时保存的材料版本。即使事后修改了告警，这里仍显示当时这轮拿到的内容。</p>")
    if isinstance(source, dict):
        parent = source.get("parent")
        if isinstance(parent, dict) and run.get("kind") == "incident_diagnosis":
            parts.append(fields([("开始时的事件", parent.get("title") or parent.get("id"))]))
        members = source.get("members")
        if isinstance(members, list):
            parts.append(f"<p>当时纳入的告警（{len(members)} 条）</p><ul>")
            for member in members:
                alert = member.get("alert") if isinstance(member, dict) else None
                if isinstance(alert, dict):
                    parts.append("<li>" + esc(alert.get("title") or alert.get("id") or "未记录标题")
                                 + (" · " + esc(alert["severity"]) if alert.get("severity") else "") + "</li>")
            parts.append("</ul>")
        scope = source.get("scope")
        if isinstance(scope, dict) and isinstance(scope.get("alert_ids"), list):
            parts.append(fields([("开始时的调查范围", f'{len(scope["alert_ids"])} 条告警'),
                                 ("调查时间窗（北京）", f'{beijing(scope.get("window_start"))} 至 {beijing(scope.get("window_end"))}')]))
    parts.append(refs([("本轮输入原件", artifact_ref(identity, directory, inline=True))]))
    return "".join(parts)


def render_partial_history(run, steps, artifacts, link):
    review = partial_history(run, steps, artifacts, encoded)
    if review is None:
        return ""
    parts = [f'<section data-partial-run="{esc(run["id"])}"><h4>本轮部分分析</h4>']
    if not review["available"]:
        return "".join(parts) + f'<p>无法核实已签收内容（{esc(review["reason"])}）</p></section>'
    parts.append(f'<p>查看交付回执　{link(review["artifact_id"])}</p>')
    body = review["content"]
    if body.get("source_schema_version") != STAGE_DELIVERY_VERSION:
        return "".join(parts) + raw("已保存的部分分析", body) + "</section>"
    for unit in body["retained_units"]:
        start, end = unit["value_span"]
        parts.append(f'<div data-unit-path="{esc(unit["path"])}"><h5>{esc(unit["path"])}</h5>'
                     f'<pre>{esc(json.dumps(unit["value"], ensure_ascii=False, indent=2))}</pre>'
                     f'<p>原答字段 <code>{esc(unit["original_content_path"])}</code> · 字符区间 [{start}, {end})　'
                     f'{link(unit["original_artifact_id"])}</p></div>')
    for key, label in (("missing_units", "缺失"), ("invalid_units", "未通过签收")):
        for gap in body[key]:
            parts.append(f'<p data-gap-path="{esc(gap["path"])}">{label}　<code>{esc(gap["path"])}</code>'
                         f' · {esc(gap["reason_code"])}</p>')
    return "".join(parts) + "</section>"


def stage_outputs(run, run_artifacts, data):
    is_incident = run["kind"] == "incident_diagnosis"
    table = "incident_diagnoses" if is_incident else "alert_assessments"
    noun = "事件诊断" if is_incident else "告警分诊"
    identities = {r["id"] for r in run_delivery(run, data)["results"]}
    rows = [r for r in data.get(table, ()) if r["id"] in identities]
    receipts = {}
    for artifact in run_artifacts:
        body = artifact.get("content_json")
        outcome = body.get("outcome") if isinstance(body, dict) else None
        if isinstance(outcome, dict) and outcome.get("result_id"):
            receipts[outcome["result_id"]] = outcome
    if not rows:
        return f"<p>本轮快照未见{noun}结果。</p>"
    parts = []
    for row in rows:
        receipt = receipts.get(row["id"], {})
        facts = []
        if receipt.get("adopted") is True:
            facts.append(("保存时采用", "本轮保存时已采用"))
        elif receipt.get("adopted") is False:
            facts.append(("保存时采用", "已保存，本轮未采用"))
            facts.append(("原因", receipt.get("reason")))
        if is_incident:
            facts.append(("诊断记录状态", row.get("state")))
            if row.get("summary"):
                facts.append(("事件诊断摘要", row["summary"]))
            elif row.get("state") != "completed":
                facts.append(("事件诊断摘要", "本轮未保存摘要"))
        else:
            facts.extend([("分诊判断", row.get("verdict")), ("置信度", row.get("confidence")),
                          ("分诊理由", row.get("rationale"))])
        if table == "incident_diagnoses":
            facts.extend(incident_fields(row))
        parts.extend((fields(facts), raw(f"{noun}原始记录（数据库 {table}）", row)))
    return "".join(parts)


def case_outputs(run, run_artifacts, directory, data, run_ids):
    identities = {r["id"] for r in run_delivery(run, data)["results"]}
    results = [r for r in data.get("results", ()) if r["id"] in identities]
    parts = [f"<p>本轮正式 Result（{len(results)}）</p>"]
    for result in results:
        parts.extend((fields([("结论来源", result.get("conclusion_origin")), ("结论", result.get("conclusion")),
                              ("结果校验", result.get("validation_state")), ("结果交付", result.get("delivery_state"))]),
                      raw("正式结果原始记录（数据库 results）", result)))
    for artifact in run_artifacts:
        body = artifact.get("content_json")
        if isinstance(body, dict) and body.get("type") == "delivery_report":
            parts.append(refs([("本轮交付报告", artifact_ref(artifact["id"], directory, inline=True))]))
            result, comparison = body.get("result"), body.get("comparison")
            if (not isinstance(result, dict) or result.get("closing_state") != "saved"
                    or not isinstance(comparison, dict) or "previous_run_id" not in comparison):
                continue
            summary = result.get("change_summary") or ("首次调查。" if result.get("change_kind") == "initial" else None)
            if summary:
                parts.append("<p>前轮比较　" + esc(summary) + "</p>")
            previous = comparison["previous_run_id"]
            if previous:
                prior = next((r for r in data.get("runs", ()) if r["id"] == previous
                              and r.get("case_id") == run.get("case_id") and r.get("tenant_id") == run.get("tenant_id")
                              and r.get("kind") == "baseline"), None)
                if prior:
                    state = prior.get("state") or "未记录"
                    parts.append(f'<p><a href="#{esc(run_ids[previous])}">打开直接前轮（{esc(STATES.get(state, (state,))[0])}）</a></p>')
                else:
                    parts.append("<p>直接前轮　" + esc(previous) + "（本快照未收录）</p>")
    artifacts = {a["id"] for a in run_artifacts}
    result_ids = {r["id"] for r in results}
    sources = [s for s in data.get("case_assessment_sources", ()) if s.get("case_id") == run.get("case_id")
               and (s.get("result_id") in result_ids or s.get("artifact_id") in artifacts)]
    current_ids = {c.get("current_assessment_id") for c in data.get("cases", ()) if c["id"] == run.get("case_id")}
    linked_ids = current_ids.intersection(s.get("assessment_id") for s in sources)
    for current in data.get("case_assessments", ()):
        if current["id"] in linked_ids and current.get("case_id") == run.get("case_id"):
            parts.extend((fields([("引用本轮的当前判断", current.get("conclusion")), ("判断来源", current.get("origin"))]),
                          raw("当前判断来源记录", [s for s in sources if s.get("assessment_id") == current["id"]])))
    return "".join(parts)


def render_run(run, steps, by_step, run_artifacts, directory, titles, run_ids, step_ids, data):
    rid = run["id"]
    run_anchor = run_ids[rid]
    subject = titles.get(run.get("alert_id")) or titles.get(run.get("incident_id")) or titles.get(run.get("case_id"))
    name = run.get("title") or subject or rid
    state = run.get("state") or "未记录"
    delivery = run.get("delivery_state") or "未记录"
    parts = [(f'<details class="run" id="{esc(run_anchor)}" data-record-kind="run" data-record-id="{esc(rid)}"'
              f' data-run-id="{esc(rid)}"><summary>{esc(name)} <code>{esc(state)} / {esc(delivery)}</code></summary>'),
             fields([("Run ID", rid), ("关联主体", subject),
                     ("实际开始", beijing(run.get("started_at"))), ("实际结束", beijing(run.get("ended_at"))),
                     ("请求时间", beijing(run.get("requested_at"))), ("执行状态", state), ("交付状态", delivery),
                     ("停止原因", run.get("stop_reason"))]),
             frozen_input(run, directory), "<h4>输出</h4>"]
    if run.get("kind") in ("alert_basic", "incident_diagnosis"):
        parts.append(stage_outputs(run, run_artifacts, data))
        parts.append(render_partial_history(run, steps, run_artifacts, lambda identity: artifact_ref(identity, directory)))
    elif run.get("kind") == "baseline":
        parts.append(case_outputs(run, run_artifacts, directory, data, run_ids))
    else:
        parts.append("<p>已记录的输出见本轮步骤和关联工件。</p>")
    parts.append(raw("执行记录（数据库 runs）", run, record=True))
    if run.get("kind") == "baseline":
        recorded = {str(s.get("stage_code") or "").split(".")[0] for s in steps}
        absent = [f"C{i}" for i in range(1, 7) if f"C{i}" not in recorded]
        if absent:
            parts.append('<p class="quiet">未见步骤行的阶段　' + "、".join(absent) + "</p>")
    parts.append(f"<h4>步骤（{len(steps)}）</h4>")
    for step in sorted(steps, key=lambda s: (s.get("seq") is None, s.get("seq"), s["id"])):
        parts.append(render_step(step, by_step.get(step["id"], ()), directory, step_ids[step["id"]]))
    if not steps:
        parts.append('<p class="quiet">未记录步骤。</p>')
    other = [artifact_ref(f["id"], directory, inline=True) for f in run_artifacts if f.get("step_id") is None]
    parts.append(refs([("仅绑定 Run 的工件", "<br>".join(other) or '<span class="quiet">无记录</span>')]))
    parts.append('<a href="#flow-map">返回流程图</a>')
    return "".join(parts) + "</details>"


def assessment_original(anchor, label, row, field):
    text = row.get(field)
    body = (f'<p class="original-text" data-original-field="{field}">{esc(text)}</p>' if text is not None
            else '<p class="quiet">此版未记录正文。</p>')
    return (f'<details id="{anchor}" class="record" data-record-id="{esc(row["id"])}">'
            f'<summary>{esc(label)}</summary>{body}{raw("查看完整原始记录", row, record=True)}</details>')


def assessment_prompt(data, case, current, sources, records, index):
    run = source_run(data, case, current, sources)
    state, reasons = recorded_freshness(records, run)
    labels = {"current": "本轮调查依据未变化", "stale": "调查依据已更新", "unverified": "未核对"}
    explanation = "、".join(REASONS.get(reason, reason) for reason in reasons)
    if state == "unverified" and not explanation:
        explanation = "快照缺少该轮可核对的时效记录"
    originals = [assessment_original(f"adoption-{index}", "当时采用的判断原文", current, "conclusion")]
    parts = [(f'<div class="assessment-basis" data-freshness="{state}"><p>导出时的调查依据　'
              f'<strong>{labels[state]}</strong></p>')]
    if explanation:
        parts.append(f'<p>{esc(explanation)}</p>')
    parts.append(f'<p><a href="#adoption-{index}">查看当时采用的判断</a></p>')
    changed = state == "stale" and "human_feedback_changed" in reasons
    if state == "current" or changed:
        pairs, missing = feedback_versions(data, case, run, changed=changed)
        links = []
        for i, (old, latest) in enumerate(pairs):
            task = latest or old
            title = task.get("title") or (old or {}).get("title") or task["task_id"]
            versions = []
            for name, caption, row in (("frozen", "调查时", old), ("current", "导出时", latest)):
                if row is None:
                    continue
                version = f'第 {row["revision"]} 版' if row.get("revision") is not None else "版次未记录"
                anchor = f"feedback-{name}-{index}-{i}"
                versions.append(f'<a href="#{anchor}">{caption} · {esc(version)}</a>')
                originals.append(assessment_original(anchor, f"{title} · {caption} · {version}", row, "result_text"))
            detail = ""
            if changed and feedback_signature(old) is None:
                detail = "（新增完成反馈）"
            elif changed and feedback_signature(latest) is None:
                detail = "（导出时已无完成反馈）"
            links.append(f'<li><strong>{esc(title)}</strong>{detail}　{" → ".join(versions)}</li>')
        if links:
            listing = "<ul>" + "".join(links) + "</ul>"
            parts.append(listing if changed else "<details><summary>查看本轮冻结的人工反馈</summary>" + listing + "</details>")
        if changed and (missing or not pairs):
            parts.append('<p class="missing">快照中有反馈版本无法逐项定位。</p>')
    return "".join(parts) + "</div>", "".join(originals)


def outcome(data, directory, records=None):
    parts = ['<section id="case-results"><h2>正式结果与当前判断</h2>']
    cases = data.get("cases", [])
    if not cases:
        parts.append('<p class="quiet">本次导出未见已建 Case。</p>')
    results = data.get("results", [])
    for index, case in enumerate(cases):
        assessment_id = case.get("current_assessment_id")
        current = only(a for a in data.get("case_assessments", ()) if a.get("id") == assessment_id and same_case(a, case))
        parts.append(fields([("Case ID", case["id"]), ("案件状态", case.get("handling_status")),
                             ("分类", case.get("classification")), ("当前判断 ID", assessment_id)]))
        if current is not None:
            parts.append(fields([("判断来源", current.get("origin")), ("当前结论", current.get("conclusion")),
                                 ("采用时间", beijing(current.get("adopted_at")))]))
            sources = [s for s in data.get("case_assessment_sources", ())
                       if s.get("assessment_id") == assessment_id and same_case(s, case)]
            prompt, originals = assessment_prompt(data, case, current, sources, records, index)
            parts.extend((prompt, originals))
            parts.append(raw(f"本次判断的来源记录（{len(sources)}）", sources))
            result_ids = {s["result_id"] for s in sources if s.get("result_id")}
            for i, result in enumerate(results):
                if result["id"] in result_ids and same_case(result, case):
                    parts.append(f'<p><a href="#result-{i}">查看采用来源的调查结果</a></p>')
            for source in sources:
                artifact_id = source.get("artifact_id")
                if artifact_id:
                    artifact = directory.get(artifact_id)
                    if artifact and same_case(artifact[1], case):
                        parts.append(refs([("判断来源工件", artifact_ref(artifact_id, directory))]))
                    else:
                        parts.append('<p class="missing">快照缺少本案判断来源工件。</p>')
        elif assessment_id is not None:
            parts.append('<p class="missing" data-freshness="unverified"><strong>未核对</strong> · 此快照缺少当前判断原件。</p>')
        else:
            parts.append('<p class="quiet">未记录当前判断。</p>')
        parts.append(refs([("当前证据目录", artifact_ref(case.get("current_evidence_artifact_id"), directory))]))
    parts.append(f"<h3>正式 Result（{len(results)}）</h3>")
    for i, result in enumerate(results):
        parts.append(f'<div id="result-{i}" data-record-id="{esc(result["id"])}">')
        parts.append(fields([("Result ID", result["id"]), ("对应 Run", result.get("source_run_id")),
                             ("结论来源", result.get("conclusion_origin")), ("交付状态", result.get("delivery_state")),
                             ("校验状态", result.get("validation_state")), ("结论", result.get("conclusion"))]))
        parts.append(refs([(label, artifact_ref(result.get(field), directory))
                           for label, field in (("结果输入", "input_artifact_id"), ("结果报告", "report_artifact_id"),
                                                ("结果图谱", "graph_artifact_id"))]))
        parts.append("</div>")
    if not results:
        parts.append('<p class="quiet">未保存正式 Result。</p>')
    return "".join(parts) + "</section>"


def test_materials(extras):
    parts = ['<section id="test-materials"><h2>测试准备、调用与事后核对</h2>',
             ('<p>这里保存测试人员或测试程序在流程外留下的记录。查某一步实际用了什么、产生了什么，请看'
              '<a href="#execution-records">执行记录</a>；核对发布结果，请看<a href="#case-results">正式结果与当前判断</a>。</p>')]
    known = set()
    for heading, entries in TEST_MATERIALS:
        available = [(key, title, note) for key, title, note in entries if key in extras]
        if available:
            parts.append(f"<h3>{esc(heading)}</h3>")
        for key, title, note in available:
            known.add(key)
            parts.append(f'<p class="source-note"><strong>{esc(title)}</strong> · {esc(note)}</p>')
            parts.append(raw("查看原文 · " + title, extras[key]))
    parts.extend(raw(key, value) for key, value in extras.items() if key not in known)
    return "".join(parts) + "</section>"


def flow_map(modules, by_run, steps_by_run, directory, run_ids, step_ids, titles):
    kinds = list(dict.fromkeys(["alert_basic", "incident_diagnosis", "baseline", *modules]))
    buttons, choices, panels = [], [], []
    default_kind = next((k for k in ["baseline", "incident_diagnosis", "alert_basic", *kinds] if modules.get(k)), "baseline")
    for group, kind in enumerate(kinds):
        runs = sorted(modules.get(kind, []), key=lambda r: (r.get("requested_at") or "", r["id"]))
        active = kind == default_kind
        group_label = MODULES.get(kind, kind)
        buttons.append(f'<button type="button" data-group="{group}" aria-pressed="{str(active).lower()}">'
                       f'{esc(group_label)}</button>')
        default_run = runs[-1] if runs else None
        options = []
        for i, run in enumerate(runs or [{"id": None, "kind": kind}]):
            rid = run["id"]
            selected = run == default_run or not runs
            panel = f"map-{group}-{i}"
            title = next((titles.get(run.get(field)) for field in ("alert_id", "incident_id", "case_id")
                          if titles.get(run.get(field))), None)
            state = STATES.get(run.get("state"), (run.get("state") or "未记录",))[0]
            when = beijing(run.get("started_at") or run.get("requested_at"))
            label = f'第 {i+1} 轮 · {title or run.get("title") or group_label} · {state} · {when}' if runs else "未记录执行"
            options.append(f'<option value="{panel}"{" selected" if selected else ""}>{esc(label)}</option>')
            contents = render_flow(run, steps_by_run.get(rid, []), by_run.get(rid, []), directory, step_ids, run_ids.get(rid))
            panels.append(f'<div class="flow-panel" id="{panel}" data-run-id="{esc(rid or "")}"'
                          f' data-path-target="{run_ids.get(rid, "")}"'
                          f'{"" if active and selected else " hidden"}>{contents}</div>')
        choices.append(f'<label class="flow-choice" data-choice="{group}"{"" if active else " hidden"}>'
                       f'查看执行 <select aria-label="{esc(group_label)}的轮次">{"".join(options)}</select></label>')
    return ('<section id="flow-map" aria-labelledby="flow-title"><h2 id="flow-title">调查流程图</h2>'
            '<p class="quiet">选择一轮执行，点击节点查看提示词、输入、输出和失败原因。</p>'
            '<div class="flow-workspace"><div class="flow-navigation">'
            '<div class="flow-modules" aria-label="模块">' + "".join(buttons) + '</div>' + "".join(choices)
            + '<div class="flow-legend"><span class="is-success">成功</span><span class="is-failed">失败</span>'
            '<span class="is-unknown">待确认 / 进行中</span><span class="is-idle">未记录 / 计划 / 跳过 / 取消</span></div>'
            + "".join(panels) + '</div>' + PANEL + '</div></section>')


ASSESSMENT_STYLE = """
.assessment-basis{border-left:3px solid #609280;background:#f0f6f3;padding:5px 12px;margin:.6em 0}
.assessment-basis[data-freshness=stale]{border-color:#ad641d;background:#fff5e7}
.assessment-basis[data-freshness=unverified]{border-color:#7f8885;background:#f3f4f3}
.assessment-basis ul{margin:.3em 0;padding-left:1.4em}.original-text{white-space:pre-wrap}
"""

STYLE = """
*{box-sizing:border-box}html{color-scheme:light}body{margin:0;color:#17372e;background:white;
font:15px/1.6 system-ui,"Microsoft YaHei",sans-serif}main{max-width:1000px;margin:auto;padding:24px clamp(12px,3vw,32px)}
h1{line-height:1.25;font-size:clamp(22px,4vw,32px);margin:.2em 0}h2{font-size:20px;margin:0 0 10px}
h3{font-size:16px;margin:16px 0 4px}h4{margin:.7em 0 .2em}section{border-top:1px solid #d9e5dd;margin-top:22px;padding-top:16px}
p{margin:.4em 0}.quiet,dt{color:#50645d}.missing{color:#8a5423}a{color:#0a6652;text-underline-offset:3px}
summary{cursor:pointer;padding:.25em 0;color:#184e3f}details{margin:.28em 0;overflow-wrap:anywhere}
details[open]>summary{font-weight:650}details.run,details.step{border:1px solid #d6e2da;padding:7px 12px;border-radius:5px}
details.run{margin:8px 0}details.step{margin:6px 0;background:#fcfdfc}code{font-size:.85em;color:#315c4e}
dl{display:grid;grid-template-columns:minmax(6em,10em) minmax(0,1fr);gap:2px 10px;margin:.4em 0 1em}
dd{margin:0;overflow-wrap:anywhere;white-space:pre-wrap}pre{background:#f2f6f3;border-radius:4px;padding:10px;
white-space:pre-wrap;overflow-wrap:anywhere;max-height:32em;overflow:auto;font:12px/1.55 Consolas,monospace}
.record:target{outline:2px solid #439079;outline-offset:1px}.record{padding:2px 6px}
.files-head,.subject-links,.recent-line{display:flex;align-items:baseline;flex-wrap:wrap;gap:5px 14px}
.files-head{justify-content:space-between}.files-head h2{margin:0}.recent-line{padding:4px 0}
.recent-line time,.subject-links{font-size:13px;color:#50645d}
.recent-line time{font-variant-numeric:tabular-nums}.recent-line a,.subject-links a{overflow-wrap:anywhere}
details.run:target,details.step:target{outline:2px solid #39836f;outline-offset:2px}
.source-note{margin-top:.85em}.flow-modules{display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin:12px 0}
.flow-modules button,.flow-choice select{font:inherit;color:#23473d;background:white;border:1px solid #a4b8ad;border-radius:5px;padding:5px 9px}
.flow-modules button{cursor:pointer}.flow-modules button[aria-pressed=true]{background:#234f42;color:white;border-color:#234f42}
.flow-choice{color:#425a51;font-size:13px}.flow-choice select{max-width:100%;font-size:13px;padding:3px}
.flow-legend{display:flex;gap:6px 13px;flex-wrap:wrap;color:#43564f;font-size:12px;margin:10px 0}
.flow-legend span::before{content:"";display:inline-block;width:.72em;height:.72em;background:var(--fill);border:1px solid var(--stroke);border-radius:2px;margin-right:4px}
.is-success{--fill:#def3e7;--stroke:#77b492;--ink:#17472e}
.is-failed{--fill:#fbe1df;--stroke:#cf8986;--ink:#792b29}
.is-unknown,.is-active{--fill:#fff1d6;--stroke:#c7a563;--ink:#674911}
.is-idle{--fill:#fff;--stroke:#c8d2ce;--ink:#55635b}
.flow-lanes{list-style:none;margin:0;padding:0;--spine:#afc6ba}
.flow-lane{position:relative;display:grid;grid-template-columns:minmax(135px,36%) minmax(0,1fr);align-items:center;padding:5px 0;gap:16px}
.flow-lane:not(:last-child)::after{content:"";position:absolute;left:18%;width:2px;top:50%;bottom:-50%;background:var(--spine);pointer-events:none}
.flow-main,.flow-branches{z-index:1;display:flex;flex-wrap:wrap;gap:4px}.flow-main{flex-direction:column}
.flow-branches{position:relative;padding:3px 0 3px 9px;border-left:1px solid var(--spine)}
.flow-deep-actions{display:flex;flex:1 1 100%;flex-wrap:wrap;gap:4px}
.flow-branches::before{content:"";position:absolute;left:-17px;top:50%;width:16px;height:1px;background:var(--spine)}
.flow-node{display:inline-block;max-width:100%;padding:4px 8px;border:1px solid var(--stroke);border-radius:5px;background:var(--fill);color:var(--ink);font-size:13px;line-height:1.5;overflow-wrap:anywhere;text-decoration:none}
.flow-main .flow-node{padding:6px 8px}.flow-node:is(.is-failed,.is-success,.is-active,.is-unknown){font-weight:650}
a.flow-node:hover,a.flow-node:focus-visible{text-decoration:underline;outline:2px solid var(--ink);outline-offset:1px}
[hidden]{display:none!important}.flow-panel{margin:8px 0 0}.flow-panel:focus-visible{outline:2px solid #396e60}
@media(max-width:520px){.flow-lane{grid-template-columns:minmax(95px,37%) minmax(0,1fr);gap:10px}.flow-node{font-size:12px;padding:3px 5px}.flow-branches{padding-left:6px}.flow-branches::before{left:-11px;width:10px}}
@media(max-width:440px){main{padding:13px 9px}dl{grid-template-columns:5.5em minmax(0,1fr)}details.run,details.step{padding:5px 7px}}
"""


def recent_files(logs):
    if not logs:
        return ""
    parts = ['<section id="log-files"><div class="files-head"><h2>最近步骤日志</h2>',
             f'<a target="_blank" rel="noopener" href="../{esc(logs["index"])}">全部轮次与文件 ↗</a></div>']
    for item in logs["recent"]:
        state = STATES.get(item.get("state"), (item.get("state") or "未记录",))[0]
        parts.append(f'<div class="recent-line"><time>{esc(beijing(item.get("updated_at")))}</time>'
                     f'<a target="_blank" rel="noopener" href="../{esc(item["path"])}">{esc(item["label"])}</a>'
                     f'<span>{esc(state)}</span></div>')
    if not logs["recent"]:
        parts.append("<p>当前快照还没有 Case 步骤记录。</p>")
    return "".join(parts) + "</section>"


def question_scope(scope):
    if not isinstance(scope, dict):
        return '<p class="missing">原范围未保存</p>'
    members = "、".join(map(str, scope.get("alert_ids") or [])) or "未列出"
    objects = "、".join(map(str, scope.get("object_keys") or [])) or "未列出"
    window = "未记录"
    if "window_start" in scope and "window_end" in scope:
        window = (f'{beijing(scope.get("window_start"))} 至 {beijing(scope.get("window_end"))}'
                  if scope.get("window_start") or scope.get("window_end") else "未限定")
    return fields([("成员", members), ("对象", objects), ("时间窗", window),
                   *[("范围限制", value) for value in scope.get("limitations", [])]])


def question_evidence(entry, source_link, *, grouped=False):
    direction, role = entry["direction"], entry.get("role")
    label = {"observation": "原始观察", "prior_analysis": "已有分析", "human_statement": "人工陈述",
             "source_label": "来源标签", "execution_receipt": "执行回执"}.get(role, role or "未记录角色")
    location = entry.get("path") or "整条记录"
    if not entry["available"]:
        return (f'<li class="missing">{esc(direction)} · {esc(label)} · 来源不可核验 '
                f'{esc(entry.get("id") or entry.get("alias") or "")} <code>{esc(location)}</code></li>')
    field = entry.get("query_row", {}).get("field_path", location) if grouped else location
    parts = [f'<li><details><summary>{esc(direction)} · {esc(label)} · <code>{esc(field)}</code></summary>',
             source_link(entry["type"], entry["id"]), f' <code>{esc(location)}</code>']
    if entry.get("scope") is not None or entry.get("alert_ids") is not None:
        parts.append(question_scope(entry.get("scope") or {"alert_ids": entry["alert_ids"]}))
    if entry.get("row_keys"):
        parts.append(fields([("原引用行键", "、".join(entry["row_keys"]))]))
    if "original_field_value" in entry:
        parts.append(raw("查看原始返回中的字段值", entry["original_field_value"]))
        if entry["value"].get("transform") == "explicit_class_mapping":
            parts.append(raw("查看判断时使用的分类名称", entry["value"]["value"]))
    elif "value" in entry:
        parts.append(raw("查看引用字段的原值", entry["value"]))
    if entry.get("equivalent_material_path"):
        parts.append(f'<p class="equivalent-material-field">同一版材料的同值原路径 <code>{esc(entry["equivalent_material_path"])}</code></p>')
    if "query_row" in entry and not grouped:
        row = entry["query_row"]
        kind = "cited_query_row" if row.get("relation") == "cited_field" else "query_row"
        parts.append(f'<p>{source_link(kind, (row["receipt"], row["index"]))} · '
                     f'行内字段 <code>{esc(row["field_path"])}</code></p>')
    if entry.get("query_gap"):
        parts.append(f'<p class="missing">{esc(entry["query_gap"])}</p>')
    material = entry.get("material_version")
    if material:
        latest = material["current_id"]
        status = ("快照未记录当前版本" if not latest else "仍是当前版本" if latest == entry["id"] else "已有其他版本")
        parts.append(fields([("引用的材料版本", material["revision"]), ("截至导出时", status)]))
    human = entry.get("human")
    if human:
        for title, revision in (("当时引用的人工修订", human["cited"]), ("本次导出时的人工修订", human["current"])):
            if revision:
                parts.append(f'<p><strong>{title}</strong> · {source_link("task_revision", revision["id"])}</p>')
                parts.append(fields([("版本", revision["revision"]), ("状态", revision["state"]),
                                     ("修订时间", beijing(revision["changed_at"])), ("人工结果", revision["result_text"])]))
                if revision["result_scope"]:
                    parts.append(question_scope(revision["result_scope"]))
            else:
                parts.append(f'<p class="missing">{title}不可读</p>')
        if human["current"]:
            parts.append("<p>该任务已有新修订。</p>" if human["current"]["id"] != human["cited"]["id"]
                         else "<p>引用版本与快照当前版本一致。</p>")
    if "finding_evidence" in entry:
        parts.extend(["<h5>被引用发现的原范围与依据</h5>", question_scope(entry["finding_scope"]), "<ul>",
                      *(question_evidence(e, source_link) for e in entry["finding_evidence"]), "</ul>"])
    return "".join([*parts, "</details></li>"])


def render_uncited_query_fields(fields, source_link):
    records = {}
    for field in fields:
        row = field.get("row")
        key = (row["receipt"], row["index"]) if row else None
        records.setdefault(key, []).append(field)
    parts = [f'<details class="citation-review"><summary>核对漏引的查询字段（{len(fields)} 处）</summary>']
    for key, candidates in records.items():
        if key is not None:
            parts.append(source_link("review_query_row", key))
        parts.append("<ul>")
        for field in candidates:
            parts.append(f'<li data-review-field="{esc(field["name"])}"><code>{esc(field["name"])}</code> · ')
            if "row" in field:
                parts.extend([f'<code>{esc(field["row"]["field_path"])}</code>', raw("查看待核原值", field["value"])])
                if "projected_value" in field:
                    parts.append(raw("查看模型所见的分类名称", field["projected_value"]))
            else:
                parts.append('<span class="missing">查询原字段无法核验</span>')
            parts.append("</li>")
        parts.append("</ul>")
    return "".join([*parts, "</details>"])


def render_answer_statement(statement, source_link):
    groups = {}
    for index, entry in enumerate(statement["refs"]):
        row = entry.get("query_row")
        if row:
            origin = ("cited_query_row" if row.get("relation") == "cited_field" else "query_row",
                      (row["receipt"], row["index"]))
        elif entry.get("available") and entry.get("type") == "alert_material":
            origin = ("alert_material", entry["id"])
        else:
            origin = ("single", index)
        scope = json.dumps([entry.get("scope"), entry.get("alert_ids")], sort_keys=True)
        key = (*origin, entry["direction"], entry.get("role"), scope)
        groups.setdefault(key, []).append(entry)
    anchor = esc(statement["anchor"]) if statement.get("anchor") else ""
    element_id = f' id="{anchor}"' if anchor else ""
    parts = [f'<div class="answer-statement"{element_id}><p>{esc(statement["text"])}</p>']
    if "state" in statement:
        state = "待核" if statement["state"] == "unresolved" else "有依据的判断"
        support = sum(e["direction"] == "支持" for e in statement["refs"])
        counter = sum(e["direction"] == "反证" for e in statement["refs"])
        if statement.get("uncited_query_fields"):
            state = "模型判断有依据，引用待核"
        permalink = f' · <a href="#{anchor}">本句链接</a>' if anchor else ""
        parts.append(f'<p class="quiet">{state} · 支持 {support} 项 · 反证 {counter} 项{permalink}</p>')
        if statement.get("uncited_query_fields"):
            parts.append(render_uncited_query_fields(statement["uncited_query_fields"], source_link))
    if groups:
        parts.append("<ul>")
        for (kind, identity, direction, _, _scope), entries in groups.items():
            if len(entries) == 1:
                parts.append(question_evidence(entries[0], source_link))
                continue
            label = "同一份告警材料" if kind == "alert_material" else "同一条查询记录"
            parts.append(f'<li><details class="statement-source-group"><summary>{esc(direction)} · {label} · '
                         f'{len(entries)} 个字段</summary>{source_link(kind, identity)}<ul>')
            parts.extend(question_evidence(e, source_link, grouped=True) for e in entries)
            parts.append("</ul></details></li>")
        parts.append("</ul>")
    else:
        parts.append('<p class="quiet">本句未引用来源。</p>')
    return "".join([*parts, "</div>"])


def render_question_query(query, directory, *, brief=False):
    labels = {"data": "查到记录", "empty": "成功查空", "failed": "查询失败", "not_queried": "未查询",
              "unknown": "结果未知", "unverified": "回执待核"}
    outcome = query["outcome"]
    name = query.get("tool")
    title = " · ".join([TOOLS.get(name, name or "直接查询"), labels[outcome]])
    if query.get("reused"):
        title += " · 复用已有回执"
    if query.get("count") is not None:
        title += f' · 已返回 {query["count"]} 行'
    if query.get("truncated"):
        title += " · 结果已截断"
    parts = [f'<div data-query-outcome="{esc(outcome)}"><p><strong>{esc(title)}</strong>']
    if query.get("request_id"):
        parts.append(" · 查询请求 " + artifact_ref(query["request_id"], directory))
    if query.get("receipt_id"):
        parts.append(" · 原始返回 " + artifact_ref(query["receipt_id"], directory))
    parts.append("</p>")
    if query.get("gap"):
        parts.append(f'<p class="missing">{esc(query["gap"])}</p>')
    if not brief:
        if query.get("handoff_id"):
            reason = query.get("handoff_reason")
            explanation = {"no_remaining_query_for_question": "本题已无可执行查询",
                           "final_model_call_reserved": "剩余模型调用已留给整案收尾"}.get(reason, reason)
            label = "本题待人工核实" + (" · " + explanation if explanation else "")
            parts.append('<p data-query-handoff>' + esc(label) + ' · 深查交接记录 '
                         + artifact_ref(query["handoff_id"], directory) + '</p>')
        if query.get("step_state") and query["step_state"] != query.get("state"):
            parts.append(fields([("查询步骤状态", STATES.get(query["step_state"], query["step_state"]))]))
        if query.get("route_id"):
            parts.append(f'<p>派发记录 {artifact_ref(query["route_id"], directory)} '
                         f'<code>{esc(query["route_path"])}</code></p>')
        if query.get("reason"):
            parts.append(fields([("执行原因", query["reason"])]))
        if query.get("members"):
            parts.append(fields([("查询绑定的成员", "、".join(query["members"]))]))
        if query.get("first_row"):
            parts.append(raw("首条返回记录的业务字段", query["first_row"]))
    return "".join([*parts, "</div>"])


def final_answer_gap(gap, directory):
    states = {"unknown": "执行结果未知", "failed": "调用失败", "skipped": "未调用", "completed": "调用完成"}
    status = states.get(gap["state"], "执行状态未记录")
    reason = f' · {esc(gap["reason"])}' if gap.get("reason") else ""
    return (f'<p class="missing" data-final-answer-gap>收尾阶段未签收本题回答。{status}{reason} · '
            f'签收回执 {artifact_ref(gap["receipt"], directory)}</p>')


def render_questions(data, directory, run_ids, snapshot_at, *, question_links=None):
    cases = data.get("cases", [])
    if len(cases) != 1:
        return ""
    case = cases[0]
    snapshot = CaseQuestions(data, case)
    records = {}
    query_rows = {}

    def source_link(kind, identity):
        if kind == "artifact":
            return artifact_ref(identity, directory)
        if kind in {"query_row", "cited_query_row", "review_query_row"}:
            receipt, index = identity
            anchor = "query-row-" + question_anchor(snapshot.tenant, case["id"], receipt, index).removeprefix("question-")
            query_rows[anchor] = (receipt, index)
            label = {"query_row": "打开本题查询的原始返回行", "cited_query_row": "打开前序引用字段的原始返回行",
                     "review_query_row": "打开待核字段的原始返回行"}[kind]
            return f'<a href="#{esc(anchor)}">{label} <code>$.rows[{index}]</code></a>'
        table = {"result": "results", "task_revision": "task_revisions", "alert_material": "alert_materials"}[kind]
        row = snapshot.tables[table].get(identity)
        if not row or row.get("case_id", case["id"]) != case["id"]:
            return '<span class="missing">此快照缺少原件</span>'
        anchor = "source-" + question_anchor(snapshot.tenant, case["id"], table, identity).removeprefix("question-")
        records[anchor] = row
        return f'<a href="#{anchor}">{esc(identity)}</a>'

    runs = sorted(data.get("runs", []), key=lambda r: (r.get("started_at") or r.get("requested_at") or "", r["id"]), reverse=True)
    views = snapshot.runs(runs)
    if not views:
        return ""
    parts = ['<section id="case-questions"><h2>按原题查阅各轮记录</h2>']
    if snapshot_at:
        parts.append(f'<p>资料截至 {esc(beijing(snapshot_at))}（北京时间）。</p>')
    for view in views:
        rid = view["run"]
        parts.append(f'<h3>调查轮次 <a href="#{run_ids[rid]}">{esc(rid)}</a></h3>')
        delta = view.get("membership")
        if delta is not None:
            if delta["added"] or delta["removed"]:
                parts.append(fields([("该轮至导出时的案件新增成员", "、".join(delta["added"]) or "无"),
                                     ("该轮至导出时的案件移出成员", "、".join(delta["removed"]) or "无")]))
            else:
                parts.append('<p class="quiet">该轮至导出时，案件成员相同。</p>')
        for gap in view["gaps"]:
            parts.append(f'<p class="missing">{esc(gap)} · 本轮输入 {artifact_ref(view["manifest"], directory)}</p>')
        if conclusion := view.get("conclusion"):
            anchor = esc(conclusion["anchor"])
            parts.append(f'<details class="record" id="{anchor}"><summary>整案结论及逐句依据</summary>')
            for item in conclusion["answers"]:
                parts.append(f'<p><a href="#{anchor}">结论链接</a> · 签收回执 {source_link("artifact", item["receipt"])} · '
                             f'原答 {source_link("artifact", item["source"]["id"])} <code>$.conclusion</code></p>')
                parts.extend(render_answer_statement(s, source_link) for s in item["statements"])
                parts.append(fields([("结论待核或限制", v) for v in item["fields"].get("limitations", [])]))
            parts.extend(f'<p class="missing">{esc(gap)}</p>' for gap in conclusion["gaps"])
            parts.append("</details>")
        for q in view["questions"]:
            if question_links is not None:
                source = q["source"]
                question_links[rid, source["id"], source["path"], q["key"]] = q["anchor"]
            parts += [(f'<details class="record" id="{q["anchor"]}" data-guide-question="{esc(q["key"])}"'
                       f' data-run-id="{esc(rid)}"><summary>{esc(q["text"] or q["key"])}</summary>'),
                      (f'<p><a href="#{q["anchor"]}">本题链接</a> · 冻结原题 {artifact_ref(q["source"]["id"], directory)} '
                       f'<code>{esc(q["source"]["path"])}</code></p>'),
                      fields([("原问题键", q["key"]), ("冻结时状态", q["state"])]), question_scope(q["scope"]),
                      fields([("取证要求", v) for v in q["requirements"]] + [("原题限制", v) for v in q["limitations"]])]
            relations = [("接续的原问题", q["origin"])] if "origin" in q else []
            relations.extend(("接续本题的后轮问题", other) for other in q.get("continued_by", []))
            for label, other in relations:
                parts.append(f'<p>{label} · <a href="#{esc(other["anchor"])}">{esc(other["text"])}'
                             f'（轮次 {esc(other["run"])}）</a></p>')
                if other.get("queries"):
                    parts.append("<h4>该后轮的直接查询</h4>")
                    parts.extend(render_question_query(query, directory, brief=True) for query in other["queries"])
                if "final_answer_gap" in other:
                    parts.append(final_answer_gap(other["final_answer_gap"], directory))
            parts.append("<h4>本题在该轮的直接查询</h4>")
            if q["queries"]:
                parts.extend(render_question_query(query, directory) for query in q["queries"])
            else:
                parts.append('<p class="quiet">此快照未见本题可核对的直接查询记录。</p>')
            if q.get("deep_queries"):
                parts.append("<h4>本题深查发起的查询</h4>")
                parts.extend(render_question_query(query, directory) for query in q["deep_queries"])
            for title, items in (("已保存回答", q["answers"]), ("本题补查建议", q["followups"])):
                parts.append(f'<h4>{title}</h4>')
                if items is q["answers"] and "final_answer_gap" in q:
                    parts.append(final_answer_gap(q["final_answer_gap"], directory))
                if not items:
                    parts.append('<p class="quiet">该题未查到关联记录。</p>')
                for item in items:
                    loc = item["source"]
                    kind = "result" if item.get("result_id") else "artifact"
                    parts.append(f'<p><strong>{esc(item["stage"])}</strong> · {source_link(kind, loc["id"])} '
                                 f'<code>{esc(loc["path"])}</code></p>')
                    labels = {"state": "状态", "answer": "回答", "text": "回答", "objective": "补查目标",
                              "mode": "建议方式", "required_evidence": "待核材料", "limitations": "限制及待核事项",
                              "alternatives": "其他可能解释"}
                    parts.append(fields([(labels[k], "、".join(v) if isinstance(v, list) else v)
                                         for k, v in item["fields"].items() if v is not None and v != []
                                         and not (k == "text" and "statements" in item)]))
                    if "scope" in item:
                        parts.append(question_scope(item["scope"]))
                    if item.get("receipt"):
                        parts.append(f'<p>签收回执 {source_link("artifact", item["receipt"])} · 原答 '
                                     f'<code>{esc(item["original_path"])}</code> 字符区间 {esc(item["span"])}</p>')
                    if item.get("gap"):
                        parts.append(f'<p class="quiet">{esc(item["gap"])}</p>')
                    if "statements" in item:
                        parts.extend(render_answer_statement(statement, source_link) for statement in item["statements"])
                    elif item["refs"]:
                        parts.append("<ul>" + "".join(question_evidence(e, source_link) for e in item["refs"]) + "</ul>")
                    else:
                        parts.append('<p class="quiet">该项未保存可对应的依据。</p>')
            parts.extend(f'<p class="missing">{esc(gap)}</p>' for gap in q["gaps"])
            parts.append("</details>")
    if query_rows:
        parts.append("<h3>可回查的查询原始行</h3>")
        for anchor, (receipt, index) in query_rows.items():
            record = snapshot.artifact(receipt)["rows"][index]
            parts.append(f'<details class="record" id="{esc(anchor)}"><summary>查询原始行 '
                         f'<code>$.rows[{index}]</code> · {esc(receipt)}</summary>'
                         f'<p>完整查询回执 {artifact_ref(receipt, directory)}</p>'
                         f'<pre>{esc(json.dumps(record, ensure_ascii=False, indent=2))}</pre></details>')
    if records:
        parts.append("<h3>本页引用的原记录</h3>")
        for anchor, row in records.items():
            parts.append(f'<details class="record" id="{anchor}"><summary>{esc(row["id"])}</summary>'
                         f'<pre>{esc(json.dumps(row, ensure_ascii=False, indent=2))}</pre></details>')
    return "".join([*parts, "</section>"])


def render_case_detail(*, key: str, title: str, batch: str, data: dict, extras: dict, logs=None, subjects=(), snapshot_at=None) -> str:
    """Use only the supplied snapshot. Links reference local, generated numeric anchors."""
    artifacts = data.get("artifacts", [])
    directory = {f["id"]: (i, f) for i, f in enumerate(artifacts)}
    by_step, by_run, steps_by_run, modules = (defaultdict(list) for _ in range(4))
    for f in artifacts:
        by_step[f.get("step_id")].append(f)
        by_run[f.get("run_id")].append(f)
    for step in data.get("run_steps", []):
        steps_by_run[step.get("run_id")].append(step)
    for run in data.get("runs", []):
        modules[run.get("kind") or "未标注模块"].append(run)
    run_ids = {r["id"]: f"run-{i}" for i, r in enumerate(data.get("runs", []))}
    step_ids = {s["id"]: f"step-{i}" for i, s in enumerate(data.get("run_steps", []))}
    titles = {r["id"]: r.get("title") for table in ("alerts", "incidents", "cases") for r in data.get(table, [])}
    question_links = {}
    questions_html = render_questions(data, directory, run_ids, snapshot_at, question_links=question_links)
    memory, memory_html = None, ""
    if len(data.get("cases", ())) == 1:
        invalid = False
        try:
            receipts = extras.get("receipts")
            reviews = receipts.get("hindsight-review") if isinstance(receipts, dict) else None
            memory = memory_view(data, offline_reviews=reviews)
        except ValueError:
            invalid = True
        memory_html = render_memory(
            memory, invalid=invalid, directory=directory,
            question_links=question_links, time_label=beijing, render_scope=question_scope,
        )
    memory_nav = ""
    if memory:
        if memory.get("war_room"):
            memory_nav += '<a href="#memory-war-room">War Room</a>'
        memory_nav += '<a href="#memory-changes">本次变化</a><a href="#memory-current">当前记忆</a>'
    view = ['<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width,initial-scale=1">',
            (f'<title>{esc(title)} · 调查执行明细</title><style>{STYLE}{INSPECTOR_STYLE}{ASSESSMENT_STYLE}'
             f'{OVERVIEW_STYLE}{MEMORY_STYLE}</style>'
             '</head><body><main class="workbench-detail">'),
            f'<header><p class="quiet">{esc(batch)} · {esc(key)}</p><h1>{esc(title)}</h1>',
            "".join(f'<p class="quiet">Case ID <code>{esc(row["id"])}</code></p>' for row in data.get("cases", ())),
            '<p class="quiet">执行时间为北京时间（UTC+8）。</p>',
            '<div class="subject-links">' + memory_nav + ('<a href="#case-results">当前判断</a>' if data.get("cases") else "") +
            '<a href="#flow-map">逐轮步骤</a><a href="#execution-records">输入输出</a><a href="#artifacts">工件原件</a>'
            '</div></header>',
            case_overview(data, modules, steps_by_run, run_ids, memory=memory),
            memory_html,
            '<details class="subject-list"><summary>关联告警与事件</summary><div class="subject-links">' + "".join(
                f'<a href="../{esc(s["detail"])}" target="_blank" rel="noopener">'
                f'{"告警" if s["kind"] == "alert" else "事件"} · {esc(s["title"])}</a>' for s in subjects
            ) + '</div></details>' if subjects else '',
            recent_files(logs),
            questions_html,
            flow_map(modules, by_run, steps_by_run, directory, run_ids, step_ids, titles),
            '<section id="execution-records"><h2>各轮执行的输入与输出</h2>',
            '<p class="quiet">一轮执行对应一次分诊、诊断或调查；一轮里面可以有多个步骤。</p>']
    for kind in dict.fromkeys(["baseline", *MODULES, *modules]):
        if not modules[kind] and kind not in ("alert_basic", "incident_diagnosis", "baseline"):
            continue
        view.append(f"<h3>{esc(MODULES.get(kind, kind))}（{len(modules[kind])} 轮）</h3>")
        if not modules[kind]:
            view.append('<p class="quiet">未记录此类 Run。</p>')
        for run in sorted(modules[kind], key=lambda r: (r.get("requested_at") or "", r["id"])):
            view.append(render_run(run, steps_by_run[run["id"]], by_step, by_run[run["id"]], directory, titles,
                                   run_ids, step_ids, data))
    view.extend(["</section>", outcome(data, directory, extras.get("input_freshness")), f'<section id="artifacts"><h2>工件原件（{len(artifacts)}）</h2>',
                 ('<p>工件是处理时实际保存的一份材料，例如发给模型的请求、模型原答或错误回执。'
                  '上面步骤中展开的输入或输出与这里同 ID 的原件是同一份。</p>')])
    for i, f in enumerate(artifacts):
        label = f'{f.get("kind")} · {f["id"]}'
        body = esc(json.dumps(f, ensure_ascii=False, indent=2, allow_nan=False))
        view.append(f'<details id="artifact-{i}" class="record" data-record-kind="artifact" data-record-id="{esc(f["id"])}"'
                    f' data-run-id="{esc(f.get("run_id") or "")}" data-step-id="{esc(f.get("step_id") or "")}"'
                    f' data-schema-version="{esc(f.get("schema_version") or "")}">'
                    f'<summary>{esc(label)}</summary><pre data-record-json>{body}</pre></details>')
    if not artifacts:
        view.append('<p class="quiet">未记录工件。</p>')
    view.append('</section><section id="database-rows"><h2>数据库里的业务记录</h2>'
                '<p>按表核对告警、事件、已发布的诊断和案件判断。每轮及每步的状态行可在上方的执行记录里查看。</p>')
    for table, rows in data.items():
        if table not in {"runs", "run_steps", "artifacts"}:
            section = raw(f"{table}（{len(rows)}）", rows)
            view.append(f'<div id="knowledge-material-records">{section}</div>' if table == "alert_materials" else section)
    orphan_steps = [s for s in data.get("run_steps", []) if s.get("run_id") not in run_ids]
    if orphan_steps:
        view.append(raw("未找到所属 Run 的步骤", orphan_steps))
    view.append("</section>")
    materials = {k: v for k, v in extras.items() if k != "input_freshness"}
    if materials:
        view.append(test_materials(materials))
    config = json.loads(Path(__file__).with_name("processing_audit_view.json").read_text())
    if not isinstance(config.get("preview_characters"), int) or config["preview_characters"] <= 0:
        raise ValueError("preview_characters must be a positive integer")
    payload = {"config": config, "runs": {r["id"]: run_delivery(r, data) for r in data.get("runs", [])},
               "knowledge_outputs": knowledge_outputs(artifacts, data.get("run_steps", []))}
    view.append('<script type="application/json" id="inspector-data">' +
                json.dumps(payload, ensure_ascii=False, allow_nan=False).replace("<", "\\u003c") + '</script>')
    # Native anchors retain a working target even in a script-disabled iframe.
    view.append("""</main><script>
document.addEventListener("toggle", event => {
    const panel = event.target;
    if (!panel.matches("details.step-artifact") || !panel.open || panel.querySelector("pre")) return;
    const source = document.getElementById(panel.dataset.target).querySelector(":scope > pre[data-record-json]");
    panel.querySelector("summary").after(source.cloneNode(true));
}, true);
const flow = document.getElementById("flow-map");
function choose(group) {
    resetInspector();
    let panelId;
    for (const button of flow.querySelectorAll("[data-group]")) {
        button.setAttribute("aria-pressed", String(button.dataset.group === group));
    }
    for (const choice of flow.querySelectorAll("[data-choice]")) {
        choice.hidden = choice.dataset.choice !== group;
        if (!choice.hidden) panelId = choice.querySelector("select").value;
    }
    for (const panel of flow.querySelectorAll(".flow-panel")) panel.hidden = panel.id !== panelId;
}
flow.addEventListener("click", event => {
    const button = event.target.closest("[data-group]");
    if (button) choose(button.dataset.group);
});
flow.addEventListener("change", event => {
    const choice = event.target.closest("[data-choice]");
    if (choice) choose(choice.dataset.choice);
});
document.getElementById("case-path")?.addEventListener("click", event => {
    const link = event.target.closest("a[data-path-run]");
    if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    const panel = [...flow.querySelectorAll("[data-path-target]")].find(p => p.dataset.pathTarget === link.hash.slice(1));
    if (!panel) return;
    const select = flow.querySelector('option[value="' + panel.id + '"]').parentElement;
    select.value = panel.id;
    choose(select.closest("[data-choice]").dataset.choice);
    event.preventDefault();
    location.hash = "flow-map";
    flow.scrollIntoView({block: "start"});
});
function showRecord() {
    const id = location.hash.slice(1);
    if (!/^(?:(?:artifact|step|run|result|adoption|memory-basis|memory-change|memory-question)-[0-9]+|(?:memory-batch|feedback-frozen|feedback-current)-[0-9]+-[0-9]+|(?:question|conclusion|statement|source|query-row)-[a-f0-9]{64}|knowledge-[0-9a-f-]{36}-[0-9]+)$/.test(id)) return;
    const record = document.getElementById(id) || knowledgeTextTarget(id);
    if (!record) return;
    for (let el = record; el; el = el.parentElement) {
        if (el.tagName === "DETAILS") el.open = true;
    }
    record.scrollIntoView({block: "start"});
}
window.addEventListener("hashchange", showRecord);
document.addEventListener("click", event => {
    const link = event.target.closest("a[href^='#']");
    if (link && !event.defaultPrevented && link.hash === location.hash) showRecord();
});
""" + INSPECTOR_SCRIPT + "\nshowRecord();</script></body></html>")
    return "".join(view)
