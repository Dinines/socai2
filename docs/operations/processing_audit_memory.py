"""Read-only HTML for a verified, ordered Case memory projection."""

from collections import defaultdict
from html import escape

from processing_audit_war_room import STYLE as WAR_ROOM_STYLE
from processing_audit_war_room import render_war_room

STYLE = """
.memory{overflow-wrap:anywhere}.memory h2 a,.memory h3 a{font-weight:400;font-size:14px}
.memory h3{margin:0}.memory p{white-space:pre-wrap}.memory time{font-size:13px;color:#50645d}
.memory .memory-row{padding:9px 13px;margin:7px 0;border:1px solid #d6e2da;border-radius:5px}
.memory-row:target{outline:2px solid #39836f;outline-offset:1px}
.memory-row>summary{display:list-item}.memory .memory-status{display:inline-block;padding:2px 7px;border-radius:4px;
font-size:13px;font-weight:600;background:#edf4f0;color:#205540;margin-inline-end:6px}
.memory .review{background:#fff1d6;color:#764919}
.memory .memory-pair{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin:.45em 0}
.memory-pair>div{background:#f4f6f5;border-left:3px solid #c1d2c9;padding:6px 10px;font-size:14px}
.memory-pair>div+div{background:#f1f8f4;border-color:#6c9c86}
.memory .memory-source,.memory .quiet,.memory details details{font-size:14px}
.memory .memory-source{padding-top:4px;color:#50645d}.memory a{overflow-wrap:anywhere}
.memory p.memory-brief{white-space:nowrap;text-overflow:ellipsis;overflow:hidden}
.memory .memory-owner{font-size:13px;margin:.2em 0}.memory-owner summary{padding:0}
.memory-basis:target{outline:2px solid #39836f;outline-offset:1px}
.memory .memory-list{display:flex;flex-wrap:wrap;gap:3px 14px;font-size:14px}
.memory-now{padding:4px 0}.memory-now .memory-status{font-size:14px}
.memory .answer-origin{padding:9px 12px;margin:6px 0 10px;border-radius:5px;background:#f2f7f5;font-size:14px}
.answer-origin h4{margin:0}.answer-origin ol{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;
margin:6px 0;padding:0;list-style-position:inside}.answer-origin li::marker{color:#39745f;font-weight:600}
.answer-origin li span{display:block}.memory .memory-versions{font-size:13px;color:#50645d}
.memory .analysis-history{border-top:1px solid #d6e2da;padding-top:4px}
.memory .analysis-history>summary{font-weight:600}.memory .analysis-history .memory-row{background:#fafbfa}
.memory .question-heading{display:flex;align-items:baseline;justify-content:space-between;gap:6px 12px;flex-wrap:wrap}
.memory .question-heading a{font-size:13px}.memory .memory-list[aria-label]{margin-top:8px}
@media(max-width:670px){.answer-origin ol{grid-template-columns:1fr;gap:6px}.answer-origin li span{display:inline;margin-left:6px}}
@media(max-width:670px){.memory .memory-pair{grid-template-columns:minmax(0,1fr)}.memory .memory-row{padding:8px}}
""" + WAR_ROOM_STYLE

KINDS = {
    "opened": "新增调查问题",
    "incident_inflow": "新告警",
    "material_revision": "证据换版",
    "answered": "回答",
    "corrected": "证据更正",
    "assigned": "分派",
}
APPLICABILITY = {"unanswered": "尚未回答", "current": "当前回答", "needs_review": "待复核"}
VERDICTS = {"supported": "支持", "refuted": "与证据不符", "unresolved": "尚无定论"}
FINDINGS = {"support": "支持", "counter": "反证", "unrelated": "无关"}
DIRECTIONS = {"support": "支持", "counter": "反证", "context": "背景", "unknown": "无法判断"}
SCOPES = {"whole_case": "全案", "selected_alerts": "指定告警", "explicit_objects": "指定对象"}


def _kind(payload):
    if payload["kind"] == "answered" and payload.get("confirmation"):
        return "人工确认候选"
    if payload["kind"] == "answered" and payload.get("direction_review"):
        return "人工方向复核"
    if payload["kind"] == "answered" and payload["recheck"]:
        return "复核后回答"
    if payload["kind"] == "assigned" and payload["assignee_id"] is None:
        return "取消分派"
    return KINDS[payload["kind"]]


def _line(label, value):
    return f"<p><strong>{label}</strong>　{escape(value)}</p>"


def _change_link(seq, label=""):
    return f'<a href="#memory-change-{seq}">#{seq}{label}</a>'


def _references(label, sequences):
    if not sequences:
        return ""
    return f'<p>{label}　' + "、".join(_change_link(n) for n in sequences) + "</p>"


def _field(ref):
    role = {"observation": "原始观察", "source_label": "来源标签"}.get(ref.get("role"), "字段")
    revision = f' v{ref["revision"]}' if ref.get("revision") else ""
    alert = f'告警 {escape(ref["alert_id"])} · ' if ref.get("alert_id") else ""
    return (f'{role}{revision} <code>{escape(ref["path"])}</code> '
            f'<span class="quiet">{alert}材料 {escape(ref["material_id"])}</span>')


def _checks(members, replacements):
    parts = []
    for item in [*members, *replacements]:
        if "revision_sequence" in item:
            source = f'换版 {_change_link(item["revision_sequence"])} · {_field(item["previous"])} → '
        else:
            source = f'新告警 {_change_link(item["inflow_sequence"])} · '
        parts.append(f'<p>{source}{_field(item["field"])}<br>'
                     f'<strong>{FINDINGS[item["finding"]]}</strong>　{escape(item["reason"])}</p>')
    return "".join(parts)


def _evidence(answer):
    parts = []
    for key, label in (("support", "支持依据"), ("counter", "反证")):
        parts.extend(f"<p>{label}　{_field(ref)}</p>" for ref in answer[key])
    for key, label in (("gaps", "缺口"), ("alternatives", "其他解释"), ("disputed", "分歧"), ("limits", "限制")):
        parts.extend(_line(label, value) for value in answer[key])
    return "".join(parts)


def _owner_labels(changes):
    """Keep short identifiers distinct even for owners with matching prefixes and suffixes."""
    groups = defaultdict(list)
    for change in changes:
        owner = change["payload"].get("assignee_id")
        if owner:
            short = owner[:6] + "…" + owner[-4:]
            if owner not in groups[short]:
                groups[short].append(owner)
    return {owner: escape(short) + (f"（本页 {i}）" if len(group) > 1 else "")
            for short, group in groups.items() for i, owner in enumerate(group, 1)}


def _brief(p, owners):
    kind = p["kind"]
    if kind == "answered" and p.get("confirmation"):
        return escape(p["confirmation"]["reason"])
    if kind == "incident_inflow":
        return f'新增 {len(p["added"])} 条告警，调查范围第 {p["scope_revision"]} 版。'
    if kind == "material_revision":
        unavailable = sum(field["reason"] == "unavailable" for field in p["changes"])
        return f'{len(p["changes"]) - unavailable} 个引用字段发生变化，{unavailable} 个无法核对。'
    if kind == "assigned":
        return f'分派给处理人 {owners[p["assignee_id"]]}' if p["assignee_id"] else "已取消分派"
    field = {"opened": "proposition", "answered": "change_reason", "corrected": "reason"}[kind]
    return escape(p[field])


def _state(question, owners):
    if question is None:
        return '<p class="quiet">此前未记录这个问题</p>'
    answer = question["current_answer"]
    status = question["applicability"]
    review = status == "needs_review" or (answer and answer["verdict"] == "unresolved")
    label = APPLICABILITY[status] + (f' · {VERDICTS[answer["verdict"]]}' if answer else "")
    owner = question["assignee_id"]
    assignment = (f'<details class="memory-owner"><summary>处理人 {owners[owner]}</summary>'
                  f'<code>{escape(owner)}</code></details>' if owner else
                  '<span class="quiet">未分派</span>')
    parts = [
        (f'<p><span class="memory-status{" review" if review else ""}">{label}</span>'
         f'<span class="quiet">问题版本 v{question["version"]} · 分派版本 {question["assignment_version"]}</span></p>'),
        assignment,
    ]
    if answer:
        seq = answer["sequence"]
        parts.append(f'<p>{escape(answer["answer"])}　<a href="#memory-basis-{seq}">#{seq} 依据</a></p>')
    elif status == "needs_review":
        history = question["previous_answer_sequences"]
        previous = (f'　<a href="#memory-change-{history[-1]}">查看上次回答 #{history[-1]}</a>'
                    if history else "")
        parts.append(f'<p class="missing">当前无有效回答{previous}</p>')
    parts.append(_references("新告警待核", question["pending_inflow_sequences"]))
    parts.append(_references("换版待核", question["pending_revision_sequences"]))
    if question["pending_reasons"]:
        parts.append(_line("待核事项", "、".join(question["pending_reasons"])))
    if question["next_step"]:
        parts.append(_line("下一步", question["next_step"]))
    return "".join(parts)


def _confirmed_batch(answer, items):
    """Join a confirmed answer to its own frozen candidate, never by order or topic."""
    info = answer["confirmation"]
    if info["source"]["kind"] != "batch":
        return None
    matches = [(index, item) for index, item in enumerate(items, 1)
               if item["plan_id"] == info["source"]["analysis_id"]]
    if len(matches) != 1:
        return None
    index, item = matches[0]
    final = item["final"]
    if (item["prepared_id"] != info["prepared_artifact_id"]
            or item["result_id"] != info["result_artifact_id"]
            or item.get("run_id") != info["run_id"] or item.get("sequence") != info["sequence"]
            or item["version"] != info["version"] or item["freshness"] != "current"
            or not final or final["question_id"] != answer["question_id"] or final["version"] != info["version"]
            or final["status"] != "candidate" or final["issues"] or not final["answer"]
            or any(final["answer"][k] != answer[k] for k in ("verdict", "answer", "change_reason", "gaps", "next_step"))):
        return None
    last = item["steps"][-1]
    if last["execution"] != "returned" or last["phase"] not in ("whole", "synthesis"):
        return None
    return index, last["phase"]


def _answer_origin(question, number, change, batches):
    answer = question["current_answer"]
    if question["applicability"] != "current" or not answer:
        return ""
    seq, qid = answer["sequence"], question["question_id"]
    if not change or change["payload"] != answer or answer["question_id"] != qid:
        return '<p class="missing">未能核对本题的回答来源。</p>'
    after = next((q for q in change["after"] if q["question_id"] == qid), None)
    if not after or after["current_answer"] != answer:
        return '<p class="missing">未能核对本题的回答来源。</p>'
    info = answer.get("confirmation")
    if not info:
        return f'<p class="memory-source">回答记录　{_change_link(seq, " " + _kind(answer))}</p>'
    candidate = "单包核查形成候选"
    if info["source"]["kind"] == "batch":
        source = _confirmed_batch(answer, batches)
        if source:
            index, phase = source
            label = "分批核查后汇总为候选" if phase == "synthesis" else "单批核查形成候选"
            candidate = f'<a href="#memory-batch-{number}-{index}">{label}</a>'
        else:
            candidate = "未能核对对应的分批核查记录"
    note = ("人工确认了本题的回答，仍有待核事项，尚无定论。" if answer["verdict"] == "unresolved"
            else "人工确认只更新本题的回答。")
    return (
        '<div class="answer-origin"><h4>这个回答怎么来的</h4><ol>'
        f'<li><strong>取材</strong><span>问题版本 v{info["version"]} · 全案记录 {_change_link(info["sequence"])}</span></li>'
        f'<li><strong>生成候选</strong><span>{candidate}</span></li>'
        f'<li><strong>人工确认</strong><span>问题版本 v{after["version"]} · 全案记录 {_change_link(seq)}</span></li>'
        f'</ol><p>{note}</p></div>'
    )


def _candidate_confirmation(answer, artifact, position):
    if not answer or not answer.get("confirmation"):
        return ""
    confirmation = answer["confirmation"]
    kind = confirmation["source"]["kind"]
    origin = {"single": "单包", "batch": "分批"}[kind]
    verdict = answer["verdict"]
    status = "已确认，仍未决" if verdict == "unresolved" else f"已确认 · {VERDICTS[verdict]}"
    parts = [
        (f'<details data-candidate-confirmation="{kind}" data-confirm-position="{position}" '
         f'data-confirm-verdict="{verdict}"><summary>人工确认候选 · {origin} · {status}</summary>'),
        '<p class="quiet">生成时仅为候选，未自动采用。人工确认只更新本题答复。</p>',
        (f'<p class="memory-source">取材时的问题版本 v{confirmation["version"]} · '
         f'全案记录 {_change_link(confirmation["sequence"])} · '
         f'{artifact(confirmation["result_artifact_id"], "候选原件")} · '
         f'{artifact(confirmation["prepared_artifact_id"], "取材原件")}</p>'),
        _line("人工确认理由", confirmation["reason"]),
    ]
    if answer["previous_sequence"]:
        parts.append(_references("此前正式回答", [answer["previous_sequence"]]))
    if verdict == "unresolved":
        parts.extend(_line("未决缺口", gap) for gap in answer["gaps"])
        parts.append(_line("下一步", answer["next_step"]))
    checks = (answer["recheck"] or {}).get("checks", [])
    humans = {check["alert_id"]: check for check in checks}
    members = confirmation["members"]
    if (len(humans) != len(checks) or len(humans) != len(members)
            or humans.keys() != {m["alert_id"] for m in members}):
        parts.append('<p class="missing">新增告警的确认记录无法逐项核对。</p>')
        return "".join(parts) + "</details>"
    for member in members:
        check = humans[member["alert_id"]]
        direction, finding = member["model_direction"], check["finding"]
        parts.append(
            f'<div data-confirm-ref="{escape(member["ref"])}" data-model-direction="{direction}" '
            f'data-human-finding="{finding}"><p>新增告警 {_change_link(check["inflow_sequence"])} · '
            f'<code>{escape(member["ref"])}</code> · {_field(check["field"])}</p>'
            f'<div class="memory-pair"><div><strong>模型原判断 · {DIRECTIONS[direction]}</strong>'
            f'<p>{escape(member["model_reason"])}</p></div>'
            f'<div><strong>人工独立核查 · {FINDINGS[finding]}</strong>'
            f'<p>{escape(check["reason"])}</p></div></div></div>'
        )
    return "".join(parts) + "</details>"


def _direction_review(answer, answers, artifact, position):
    if not answer or not answer.get("direction_review"):
        return ""
    review = answer["direction_review"]
    basis = review["basis"]
    decisions = {item["ref"]: item for item in review["decisions"]}
    if (basis["question_id"] != answer["question_id"]
            or len(decisions) != len(review["decisions"])
            or len(decisions) != len(basis["items"])
            or decisions.keys() != {item["ref"] for item in basis["items"]}):
        return '<p class="missing">人工方向复核记录无法逐项核对。</p>'
    kind = basis["source"]["kind"]
    origin = {"followup": "模型补核", "refresh": "Hindsight 刷新"}[kind]
    parts = [
        (f'<details data-direction-review="{kind}" data-review-position="{position}">'
         f'<summary>人工方向复核 · {origin} · {len(decisions)} 项</summary>'),
        (f'<p class="memory-source">复核来源　{origin} · 题版 v{basis["version"]} · '
         f'{artifact(basis["result_artifact_id"], "查看来源原件")}</p>'),
    ]
    seq = basis["prior_answer_sequence"]
    prior = answers.get(seq)
    if prior and prior["question_id"] == basis["question_id"]:
        parts.append(f'<p><strong>此前正式回答</strong>　{_change_link(seq)}　{escape(prior["answer"])}</p>')
    else:
        parts.append('<p class="missing">此前正式回答未核对。</p>')
    for item in basis["items"]:
        ref = item["ref"]
        human = decisions[ref]
        old, model, decision = item["prior_direction"], item["model_direction"], human["direction"]
        parts.append(
            f'<div data-direction-ref="{escape(ref)}" data-prior-direction="{old}" '
            f'data-model-direction="{model}" data-human-direction="{decision}">'
            f'<p><code>{escape(ref)}</code> · 此前方向　{DIRECTIONS[old]} · {_field(item["field"])}</p>'
            f'<div class="memory-pair"><div><strong>模型判断 · {DIRECTIONS[model]}</strong>'
            f'<p>{escape(item["model_reason"])}</p></div>'
            f'<div><strong>人工判断 · {DIRECTIONS[decision]}</strong>'
            f'<p>{escape(human["reason"])}</p></div></div></div>'
        )
    if answer["verdict"] == "unresolved" and answer["next_step"]:
        parts.append(_line("未决下一步", answer["next_step"]))
    return "".join(parts) + "</details>"


def _change_body(p, source):
    kind = p["kind"]
    if kind == "opened":
        return _line("待核判断", p["proposition"]) + source(p, "source_path")
    if kind == "assigned":
        return _line("分派给", p["assignee_id"]) if p["assignee_id"] else "<p>已取消分派</p>"
    if kind == "corrected":
        return _line("更正原因", p["reason"]) + f'<p>更正字段　{_field(p["field"])}</p>'
    if kind == "incident_inflow":
        parts = [f'<p>事件 {escape(p["incident_id"])} · 调查范围第 {p["scope_revision"]} 版 · 新增 {len(p["added"])} 条告警</p>']
        for member in p["added"]:
            material = (f'材料 v{member["revision"]} · {escape(member["material_id"])}'
                        if member["material_id"] else "材料版本未记录")
            parts.append(f'<p>告警 {escape(member["alert_id"])} · {material}</p>')
        return "".join(parts)
    if kind == "material_revision":
        parts = []
        for change in p["changes"]:
            target = (f'材料 v{change["revision"]} · {escape(change["material_id"])}'
                      if change["material_id"] else "未记录替代版本")
            reason = "字段变化" if change["reason"] == "changed" else "字段无法核对"
            parts.append(f'<p>{reason}　{_field(change["previous"])} → {target}</p>')
        return "".join(parts)
    parts = [_line("回答理由", p["change_reason"])]
    recheck = p["recheck"]
    if recheck:
        parts.append(_checks(recheck["checks"], recheck["replacements"]))
        parts.append(source(recheck, "target_question_path"))
    parts.append(_evidence(p))
    return "".join(parts)


def _current_evidence(q, source, render_scope):
    origin = q["origin"]
    parts = [
        _line("待核判断", origin["proposition"]),
        source(origin, "source_path"),
    ]
    if scope := origin["scope"]:
        parts.extend((_line("原题范围", SCOPES[scope["kind"]]), render_scope(scope)))
    parts.extend(_line("证据要求", text) for text in origin["evidence_requirements"])
    answer = q["current_answer"]
    if answer:
        parts.extend([_line("回答理由", answer["change_reason"]), _evidence(answer)])
        if answer["recheck"]:
            scope = answer["recheck"]["scope"]
            parts.append(_line("复核范围", SCOPES[scope["kind"]]) + render_scope(scope))
    for item in q["pending_revision_fields"]:
        parts.append(f'<p>待核原字段　{_change_link(item["revision_sequence"])} · {_field(item["previous"])}</p>')
    parts.extend(f'<p>暂停使用　{_field(field)}</p>' for field in q["paused_fields"])
    if q["checked_members"] or q["checked_replacements"]:
        parts.append("<h4>已核新告警与替代版</h4>" + _checks(q["checked_members"], q["checked_replacements"]))
    parts.append(_references("更正记录", q["correction_sequences"]))
    parts.append(_references("历次回答", q["previous_answer_sequences"]))
    return "".join(parts)


def _followups(items, artifact):
    directions = {"support": "支持", "counter": "反证", "context": "背景", "unknown": "不明"}
    statuses = {"checked": "本项已核", "disputed": "与案内方向不一致，异议未解决", "missing": "补核缺项", "invalid": "补核无效"}

    def side(label, check):
        if not check:
            return f'<div><strong>{label}</strong><p class="quiet">未记录</p></div>'
        return (f'<div><strong>{label} · {directions[check["direction"]]}</strong>'
                f'<p>{escape(check["reason"])}</p></div>')

    parts = []
    for item in items:
        question_status = "题级核验通过" if item["status"] == "candidate" else "题级核验未通过"
        freshness = item.get("freshness")
        when = ("返回时仍适用" if freshness == "current" else
                "返回时已过期，仅留历史" if freshness == "stale" else "返回时适用性未知")
        parts.append(
            f'<h4>模型补核 · 当时题版 v{item["version"]} · {question_status} · {when} · 未自动采用</h4>'
            f'<p class="memory-source">{artifact(item["original"], "查看初答核验原件")} · '
            f'{artifact(item["review"], "查看补核核验原件")}</p>'
        )
        for change in item["changes"]:
            status = change["status"]
            reason = "初答漏核" if change["issue"] == "missing_check" else "初答方向冲突"
            prior = "、".join(directions[d] for d in change["prior"]) or "未记录"
            parts.append(
                f'<div data-followup-status="{status}"><span class="memory-status'
                f'{" review" if status != "checked" else ""}">{statuses[status]}</span>'
                f' {reason} · 案内既有方向　{prior}'
                f'<p class="memory-source"><code>{escape(change["ref"])}</code> · '
                f'<code>{escape(change["path"])}</code></p>'
                f'<div class="memory-pair">{side("补核前", change["before"])}'
                f'{side("补核后", change["after"])}</div></div>'
            )
    return "".join(parts)


def _refresh_plan(item):
    if not item.get("call_plan"):
        return ""
    titles = {
        "embed": "向量化", "search": "找线索", "recall": "查字段", "select": "选择动作",
        "document": "文档生成", "synthesis": "文档合成", "extract": "结构化提取",
    }
    actual = item["stages"]
    if actual is None:
        sequence = "未记录"
    elif not actual:
        sequence = "回执中没有请求"
    else:
        sequence = " → ".join(
            f'<span data-request-stage="{escape(stage)}">{escape(titles.get(stage, stage))}</span>'
            for stage in actual
        )
    parts = [
        '<details data-refresh-plan><summary>本轮调用计划</summary>',
    ]
    subject = item.get("subject")
    if subject:
        for key, label in (("text", "固定调查题"), ("proposition", "待核判断")):
            if isinstance(subject.get(key), str):
                parts.append(_line(label, subject[key]))
        requirements = subject.get("evidence_requirements")
        if isinstance(requirements, list):
            parts.extend(_line("证据要求", text) for text in requirements if isinstance(text, str))
    parts.extend([
        _line("本轮必查字段", "、".join(item["fields"])),
        f'<p><strong>实际请求顺序</strong>　{sequence}</p>',
        '<p class="quiet">以下为计划中的可用步骤。实际调用可跳过或重复。</p><ul>',
    ])
    for step in item["call_plan"]:
        stage = step["stage"]
        parts.append(
            f'<li data-plan-stage="{escape(stage)}"><strong>{escape(titles.get(stage, stage))}</strong>'
            f'　目的　{escape(step["purpose"])}'
            f'<br>回答的问题　{escape(step["question"])}'
            f'<br>输入字段　{escape("、".join(step["inputs"]))}'
            f'<br>输出字段　{escape("、".join(step["outputs"]))}</li>'
        )
    return "".join(parts) + "</ul></details>"


def _direction_comparison(item, statuses):
    parts = []
    offline = item.get("offline")
    if offline:
        status = offline["status"]
        parts.append(
            f'<p data-offline-status="{status}"><strong>离线复核　{statuses[status]}</strong>'
            '　沿用原答，未再次调用模型。原记录保留。</p>'
        )
    prior = item.get("prior")
    if not prior:
        return "".join(parts)
    issues = (offline or item)["issues"]
    parts.append(
        f'<p>对照此前正式回答 {_change_link(prior["answer_sequence"])} '
        f'中仍在本轮的 {len(prior["directions"])} 项依据</p>'
    )
    for ref, direction in prior["directions"].items():
        if f"historical_direction_conflict:{ref}" not in issues:
            continue
        actual = item.get("directions", {}).get(ref)
        parts.append(_line("方向分歧", f"{ref}　此前标注为{DIRECTIONS[direction]}，本轮判为{DIRECTIONS.get(actual, '未核实')}"))
    return "".join(parts)


def _refreshes(items, artifact):
    if not items:
        return ""
    statuses = {"candidate": "候选", "needs_review": "待复核", "history": "仅留历史", "unavailable": "无可用候选"}
    execution = {"returned": "已返回", "not_sent": "未发送", "failed": "执行失败", "unknown": "执行未知"}
    coverage = {"complete": "来源完整", "partial": "来源不完整", "unknown": "来源覆盖未知"}
    verification = {"candidate": "核验通过", "rejected": "核验未通过", None: "未核验"}
    freshness = {"current": "返回时通过时效核对", "stale": "返回时已过期", "unknown": "返回时效未知"}
    reasons = {
        "historical_direction_conflict": "与此前正式回答的标注有分歧",
        "refresh_plan_unconfirmed": "实际请求与当轮计划未能核对", "unplanned_stage": "调用步骤未列入计划",
        "direction_conflict": "与案内证据方向不一致", "missing_check": "缺少字段判断",
        "missing_source": "未引用该字段", "partial_source": "仅引用部分字段内容",
        "unknown_fact": "引用未知事实", "duplicate_fact": "重复引用事实",
        "unexpected_question": "题号不符", "unknown_field_reference": "引用的字段编号不在本题材料中",
        "duplicate_check": "重复核查同一字段", "other_question_reference": "引用其他题的字段",
        "missing_structured_output": "缺少结构化题答", "missing_document_ref": "原文中未找到字段编号",
        "structured_output_failed": "结构化提取失败",
        "model_call_limit": "已达生成次数上限，后续请求被拦截",
        "model_token_limit": "剩余 token 预算不足，后续请求被拦截",
        "sdk_error": "Hindsight 调用异常", "refresh_timeout": "刷新超时",
        "invalid_output": "答复格式无法解析", "invalid_answer": "答复结构不符合要求",
        "result_not_recorded": "未记录完成回执", "refresh_budget_exceeded": "超出预算",
        "refresh_usage_unconfirmed": "用量未核实", "followup_required": "缺少待核事项或下一步",
        "observation_required": "缺少对应方向的直接观察",
    }
    parts = ["<h4>Hindsight 刷新记录</h4><p class=\"quiet\">仅供核查，不改正式题答。按刷新当时的状态显示。</p>"]
    for item in items:
        status, counts = item["status"], item["counts"]
        parts.append(
            f'<div class="memory-row" data-refresh-status="{status}">'
            f'<strong>第 {item["ordinal"]} 次 · 题版 v{item["version"]}</strong>　'
            f'<span class="memory-status{" review" if status != "candidate" else ""}">{statuses[status]}</span>'
            f'{execution[item["execution"]]} · {coverage[item["coverage"]]} · '
            f'{verification[item["verification"]]} · {freshness[item["freshness"]]}'
        )
        calls, limit, embeddings = item["calls"], item["limit"], item["embeddings"]
        if calls is None:
            generation = "插件生成次数未知"
            if limit is not None:
                generation += f"（当时上限 {limit} 次）"
        elif limit is None:
            generation = f"插件生成 {calls} 次"
        else:
            generation = f"插件生成 {calls}/{limit} 次（原限额）"
        metrics = [generation, "嵌入次数未知" if embeddings is None else f"嵌入 {embeddings} 次"]
        if limit is None:
            metrics.append("不计入主调查调用次数")
        if item["structured"]:
            metrics.append("已收到结构化题答" if item["has_output"] else "未收到结构化题答")
        parts.append('<p class="quiet">' + " · ".join(metrics) + '</p>')
        parts.append(_direction_comparison(item, statuses))
        parts.append(_refresh_plan(item))
        if counts is not None:
            parts.append(f'<p>字段文档　沿用 {counts["reused"]} · 新增 {counts["added"]} · 撤回 {counts["retired"]}</p>')
        else:
            parts.append('<p class="quiet">字段文档变动未核实。</p>')
        issues = []
        for issue in item["issues"]:
            code, _, ref = issue.partition(":")
            issues.append(reasons.get(code, code) + (f"（{ref}）" if ref else ""))
        if issues:
            parts.append(_line("待核原因", "、".join(issues)))
        if item["content"] is not None:
            parts.append('<details><summary>查看答复原文</summary>'
                         f'<p>{escape(item["content"])}</p></details>')
        else:
            parts.append('<p class="quiet">未记录答复原文。</p>')
        response = (artifact(item["result_id"], "答复原件") if item["result_id"] else "答复原件未记录")
        parts.append(f'<p class="memory-source">{artifact(item["refresh_id"], "请求原件")} · {response}</p></div>')
    return "".join(parts)


def _batch_issues(label, issues):
    reasons = {
        "missing_check": "漏核字段", "direction_conflict": "方向与既有依据不符",
        "duplicate_check": "重复核查字段", "unknown_field_reference": "引用未知字段",
        "other_question_reference": "引用其他题的字段", "invalid_output": "答复格式无法解析",
        "invalid_answer": "答复结构不符", "followup_required": "缺少缺口或下一步",
        "observation_required": "缺少同向直接观察", "result_not_recorded": "未记录整轮回执",
        "step_not_completed": "步骤未完成", "memory_context_changed": "取材已过期",
        "invalid_checks": "逐项核查格式不符", "invalid_relations": "跨批关系未通过核验",
        "invalid_finding": "局部发现缺失", "unexpected_question": "题号不符",
        "model_call_budget_exhausted": "模型调用次数不足", "model_result_unavailable": "模型结果不可用",
        "deadline_reached": "已到截止时间", "final_answer_missing": "未收到整题答案",
        "memory_batch_inputs_unavailable": "局部核查未通过，未发起综合",
        "final_model_time_reserved": "剩余时间已留给综合",
        "final_model_tokens_reserved": "剩余 token 已留给综合",
        "final_model_call_reserved": "剩余调用次数已留给综合",
        "model_context_capacity_exceeded": "本步超过模型上下文",
        "model_token_budget_insufficient": "整轮 token 预算不足",
        "model_usage_unknown_or_inconsistent": "用量未知或不一致，停止后续调用",
        "memory_batch_policy_changed": "本轮调查策略已变更",
    }
    labels = []
    for issue in issues:
        code, _, ref = issue.partition(":")
        labels.append(reasons.get(code, code) + (f"（{ref}）" if ref else ""))
    return _line(label, "、".join(labels)) if labels else ""


def _batch_decision(step, artifact):
    reason = step.get("decision")
    if not reason:
        return ""
    reasons = {
        "verified": "本批材料和核查条件一致，原核查已通过",
        "new_or_changed": "本批材料新增或发生变化",
        "context_changed": "题目或核查条件已变更",
        "prior_unverified": "此前核查未获验证",
        "reference_changed": "旧引用无法完整对应本轮字段",
        "policy_changed": "调查策略已变更",
    }
    reuse = step.get("reuse")
    if not reuse:
        return _line("需重查", reasons[reason])
    mapping = "、".join(f"{old} → {new}" for old, new in reuse["refs"].items())
    return (
        f'<p><strong>沿用原因</strong>　{reasons[reason]}。本轮未再次调用模型。</p>'
        f'<p class="memory-source" data-batch-reuse-source>原核查步骤 {reuse["source_step_number"]} · '
        f'{artifact(reuse["source_analysis_id"], "原分析计划")} · '
        f'{artifact(reuse["source_response_id"], "原核查答复")}</p>'
        f'<p data-batch-ref-map>原短号 → 本轮短号　{escape(mapping)}</p>'
    )


def _batch_compression(saved, fields, artifact):
    if not saved:
        return '<p class="missing" data-compression-invalid>综合压缩记录无法核对</p>'
    before, after = saved["before_bytes"], saved["after_bytes"]
    parts = [
        (f'<details data-batch-compression data-before-bytes="{before}" data-after-bytes="{after}">'
         f'<summary>综合消息压缩 · {before} → {after} 字节 · 减少 {(before-after)/before:.1%} · 共享 {len(saved["groups"])} 组</summary>'),
        '<p class="quiet">按整组消息的 UTF-8 字节计。共享正文的字段仍各自保留来源。</p>',
    ]

    def rows(refs, mode):
        for ref in refs:
            direction = saved["directions"].get(ref)
            label = DIRECTIONS.get(direction, "未核对")
            parts.append(
                f'<div data-compression-ref="{escape(ref)}" data-compression-mode="{mode}" '
                f'data-compression-direction="{escape(direction or "")}">'
                f'第 {fields[ref]["packet"]} 批 · 本批判断为{label} · <code>{escape(ref)}</code> · '
                f'{_field(saved["bindings"][ref])} · {artifact(saved["prepared_id"], "当轮取材原件")}</div>'
            )

    for group in saved["groups"]:
        key = escape(group["key"])
        parts.append(f'<div data-compression-group="{key}"><strong>共享正文 · {key}</strong>')
        rows(group["refs"], "shared")
        parts.append('</div>')
    if saved["direct_refs"]:
        parts.append('<strong>单独带入原值</strong>')
        rows(saved["direct_refs"], "direct")
    if saved["locator_refs"]:
        parts.append('<strong>仅带入定位和理由</strong>')
        rows(saved["locator_refs"], "locator")
    return "".join(parts) + "</details>"


def _batch_step(step, fields, artifact):
    phases = {"packet": "局部核查", "whole": "单批整题核查", "synthesis": "跨批综合"}
    execution = {"returned": "已返回", "failed": "执行失败", "not_sent": "未发送",
                 "unknown": "执行未知", "not_recorded": "无请求记录", "reused": "沿用原核查"}
    relations = {"consistent": "一致", "conflicting": "冲突", "unrelated": "无关", "unknown": "无法判断"}
    phase, state, review = step["phase"], step["execution"], step["review"]
    packets = "、".join(map(str, step["packet_numbers"]))
    checked = ("核验未通过" if review["issues"] else "核验通过") if review else "未核验"
    decision = f' data-batch-decision="{step["decision"]}"' if "decision" in step else ""
    plan = "本步核查范围" if state == "reused" else "本步调用计划"
    phase_label = "本轮重查" if decision and state != "reused" else phases[phase]
    parts = [
        (f'<details data-batch-phase="{phase}" data-batch-execution="{state}"{decision}>'
         f'<summary>步骤 {step["number"]} · 第 {packets} 批 · {phase_label} · {execution[state]} · {checked}</summary>'),
        _batch_decision(step, artifact),
        f'<details data-batch-plan><summary>{plan}</summary>',
        _line("目的", step["purpose"]), _line("回答的问题", step["prompt_question"]),
        _line("本题字段", "、".join(step["field_refs"])),
        _line("输入字段", "、".join(step["inputs"])), _line("输出字段", "、".join(step["outputs"])),
        '</details>',
    ]
    if "compression" in step:
        parts.append(_batch_compression(step["compression"], fields, artifact))
    if review:
        if review["finding"]:
            parts.append(_line("局部发现", review["finding"]))
        if phase != "synthesis":
            checks = defaultdict(list)
            for check in review["checks"]:
                checks[check["ref"]].append(check)
            for ref in step["field_refs"]:
                field = fields[ref]
                prior = "、".join(DIRECTIONS[d] for d in field["prior"]) or "未标注"
                parts.append(
                    f'<div data-batch-ref="{escape(ref)}"><code>{escape(ref)}</code> · '
                    f'<code>{escape(field["path"])}</code> · 此前方向　{prior}'
                )
                if f"direction_conflict:{ref}" in review["issues"]:
                    parts.append('<span class="memory-status review" data-batch-conflict>方向有分歧</span>')
                for check in checks[ref]:
                    parts.append(_line("本批判断 · " + DIRECTIONS[check["direction"]], check["reason"]))
                if not checks[ref]:
                    parts.append('<span class="missing">　无本项核查记录</span>')
                parts.append('</div>')
        for relation in review["relations"]:
            finding = relation["finding"]
            refs = "、".join(
                f'第 {fields[ref]["packet"]} 批 {ref}' if ref in fields else f'未核对 {ref}'
                for ref in relation["refs"]
            )
            parts.append(
                f'<div data-batch-relation="{finding}"><strong>跨批关系 · {relations[finding]}</strong>'
                f'　{escape(refs)}<p>{escape(relation["reason"])}</p></div>'
            )
        parts.extend(_line("本步缺口", gap) for gap in review["gaps"])
        parts.append(_batch_issues("本步待核", review["issues"]))
    links = [artifact(step[key], label) for key, label in
             (("request_id", "请求原件"), ("response_id", "答复原件")) if step[key]]
    if links:
        parts.append('<p class="memory-source">' + " · ".join(links) + "</p>")
    return "".join(parts) + "</details>"


def _batches(items, artifact, number):
    if not items:
        return ""
    freshness = {"current": "结果返回时通过时效核对", "stale": "返回时已过期，仅留历史", "unknown": "返回时效未知"}
    delivery = {"complete": "整轮交付完整", "partial": "整轮部分交付", "none": "整轮未交付"}
    parts = ['<h4>分批核查</h4><p class="quiet">局部发现仅供综合，候选不会自动成为正式回答。时效只反映结果返回时的核对情况。</p>']
    for index, item in enumerate(items, 1):
        steps, final = item["steps"], item["final"]
        packets = {n for step in steps for n in step["packet_numbers"]}
        requests = sum(bool(s["request_id"]) for s in steps)
        returned = sum(s["execution"] == "returned" for s in steps)
        previous = item.get("continuation")
        continuation = " data-batch-continuation" if previous else ""
        counts = f"请求原件 {requests} 份 · 已返回 {returned} 步"
        if previous:
            reused = sum(s["execution"] == "reused" for s in steps)
            counts = f"沿用 {reused} 批 · 需重查 {len(packets) - reused} 批 · 本轮{counts}"
        final_step = next((s for s in steps if s["phase"] != "packet"), None)
        whole = final_step and final_step["phase"] == "whole"
        status = final["status"] if final else "incomplete"
        answer = final["answer"] if status == "candidate" else None
        progress = delivery[item["delivery"]] if item["result_id"] else "整轮交付未知"
        if answer:
            title = "单批整题候选" if whole else "分批核查已汇总为候选"
        elif not final_step or final_step["execution"] != "returned":
            title = "整题核查未完成" if whole else "综合未完成"
        else:
            title = "整题待核" if whole else "综合待核"
        parts.append(
            f'<div id="memory-batch-{number}-{index}" class="memory-row" data-batch-status="{status}" '
            f'data-batch-freshness="{item["freshness"]}"{continuation}>'
            f'<strong>{title}</strong>　<a href="#memory-question-{number}">返回本题 ↑</a>'
            f'<p class="quiet">取材时的问题版本 v{item["version"]} · {freshness[item["freshness"]]}</p>'
            f'<p>本题 {len(packets)} 批 · 计划 {len(steps)} 步 · {counts}'
            f' · {progress}</p>'
        )
        if previous:
            parts.append(
                f'<p class="memory-source">接续记忆 {_change_link(previous["previous_sequence"])} · '
                f'{artifact(previous["previous_analysis_id"], "上次分析计划")} · '
                f'{artifact(previous["previous_prepared_artifact_id"], "上次取材原件")}</p>'
            )
        if answer:
            parts.append(_line("候选判断 · " + VERDICTS[answer["verdict"]], answer["answer"]))
            parts.append(_line("判断理由", answer["change_reason"]))
            parts.extend(_line("缺口", gap) for gap in answer["gaps"])
            if answer["next_step"]:
                parts.append(_line("下一步", answer["next_step"]))
        if final:
            parts.append(_batch_issues("本题待核", final["issues"]))
        parts.append(_batch_issues("整轮事项", item["issues"]))
        parts.extend(_batch_step(s, item["fields"], artifact) for s in steps)
        links = [artifact(item["prepared_id"], "取材原件"), artifact(item["plan_id"], "计划原件")]
        links.append(artifact(item["result_id"], "整轮回执") if item["result_id"] else "整轮回执未记录")
        parts.append('<p class="memory-source">' + " · ".join(links) + "</p></div>")
    return "".join(parts)


def render_memory(view, *, invalid, directory, question_links, time_label, render_scope):
    """Link current questions and each historical comparison using only local numeric anchors."""
    if not view:
        message = "调查记忆无法核对" if invalid else "此快照未记录调查记忆"
        return (f'<section id="memory-changes" class="memory"><h2>调查记忆</h2>'
                f'<p class="{"missing" if invalid else "quiet"}">{message}。可继续查阅逐轮步骤和原件。</p></section>')

    def artifact(fid, label):
        if fid not in directory:
            return f'<span class="missing">{label}未记录</span>'
        return f'<a href="#artifact-{directory[fid][0]}">{label}</a>'

    def source(row, path):
        if path == "source_path" and row.get("source_kind") == "manual":
            return '<p class="memory-source">人工自由提问 · 登记时未关联调查轮次</p>'
        if path == "source_path" and row.get("source_kind") == "followup":
            parent = numbers[row["parent_question_id"]]
            return (f'<p class="memory-source">人工追问 · <a href="#memory-question-{parent}">原题 {parent}</a>'
                    f' · 发起时题版 v{row["parent_version"]}</p>')
        rid, fid = row["run_id"], row["context_artifact_id"]
        key = row["question_key"] if path == "source_path" else row["target_question_id"]
        anchor = question_links.get((rid, fid, row[path], key))
        if not anchor:
            return (f'<p class="missing">来源未核对 · 轮次 {escape(rid)} · 工件 {escape(fid)}'
                    f' · <code>{escape(row[path])}</code></p>')
        return (f'<p class="memory-source"><a href="#{anchor}">查看该轮原题</a> · {artifact(fid, "冻结原件")}'
                f' · <code>{escape(row[path])}</code></p>')

    questions = view["questions"]
    owners = _owner_labels(view["changes"])
    answer_changes = {c["sequence"]: c for c in view["changes"] if c["kind"] == "answered"}
    answers = {seq: change["payload"] for seq, change in answer_changes.items()}
    numbers = {q["question_id"]: i for i, q in enumerate(questions, 1)}
    timeline = defaultdict(list)

    def change_row(change, *, latest=False):
        seq = change["sequence"]
        p = change["payload"]
        kind = _kind(p)
        ids = change["affected_question_ids"]
        before = {q["question_id"]: q for q in change["before"]}
        after = {q["question_id"]: q for q in change["after"]}
        affected = (f"影响 {len(ids)} 题" if len(ids) > 3 else
                    "、".join(f"题 {numbers[qid]}" for qid in ids) or "案级记录")
        actor = (f'记录人 {escape(p["actor_id"])}' if p["actor_id"]
                 else f'{escape(p["service_name"])} · {escape(p["service_version"])}')
        parts = [
            (f'<details id="memory-change-{seq}" class="memory-row" data-memory-kind="{p["kind"]}"'
             f'{" open" if latest else ""}><summary>#{seq} · {kind} · {affected}　'
             f'<time>{escape(time_label(change["recorded_at"]))}</time></summary>'),
            f'<p class="memory-brief">{_brief(p, owners)}</p>',
        ]
        if not ids:
            parts.append('<p class="quiet">本次没有记录受影响的问题。</p>')
        for qid in ids:
            number = numbers[qid]
            timeline[qid].append(_change_link(seq, " " + kind))
            parts.append(
                f'<h4><a href="#memory-question-{number}">题 {number} · {escape(after[qid]["origin"]["text"])}</a></h4>'
                f'<div class="memory-pair"><div><strong>变化前</strong>{_state(before.get(qid), owners)}</div>'
                f'<div><strong>变化后</strong>{_state(after[qid], owners)}</div></div>'
            )
        parts.extend([
            _candidate_confirmation(p, artifact, "change"),
            _direction_review(p, answers, artifact, "change"),
            (f'<div class="memory-list">{artifact(change["artifact_id"], "变化原件")}'
             '<a href="#memory-current">当前记忆</a></div>'),
            f'<details class="memory-basis" id="memory-basis-{seq}"><summary>核查依据与来源</summary>',
            _change_body(p, source),
            f'<p class="memory-source">{actor} · 工件 {escape(change["artifact_id"])}</p></details>',
        ])
        return "".join(parts) + "</details>"

    changes = view["changes"]
    earlier = [change_row(change) for change in changes[:-1]]
    parts = [
        render_war_room(view.get("war_room"), numbers=numbers, owners=owners, kinds=KINDS, time_label=time_label),
        '<section class="memory" id="memory-changes"><h2>本次变化　<a href="#memory-current">看当前记忆 ↓</a></h2>',
        '<p class="quiet">按本案记忆序号显示最后一条变化。选择执行轮次不会改变这里的快照。</p>',
        change_row(changes[-1], latest=True),
        '</section><section class="memory" id="memory-current">',
        f'<h2>当前记忆 · {len(questions)} 题　<a href="#memory-history">全部变化 ↓</a></h2>',
        f'<p class="quiet">截至 #{view["sequence"]}。题目回答与<a href="#case-results">案件采用的判断</a>分开记录。</p>',
    ]
    for number, question in enumerate(questions, 1):
        qid = question["question_id"]
        label = escape(qid)
        if question["question_key"] != qid:
            label += " · " + escape(question["question_key"])
        answer = question["current_answer"]
        batches = view.get("batches", {}).get(qid, [])
        history = (_batches(batches, artifact, number)
                   + _followups(view.get("followups", {}).get(qid, []), artifact)
                   + _refreshes(view.get("refreshes", {}).get(qid, []), artifact))
        back = '<a href="#memory-war-room">返回 War Room ↑</a>' if view.get("war_room") else ""
        parts.extend([
            f'<article id="memory-question-{number}" class="memory-row">',
            f'<div class="question-heading"><h3>题 {number} · {escape(question["origin"]["text"])}</h3>{back}</div>',
            '<div class="memory-now">' + _state(question, owners) + '</div>',
            _answer_origin(question, number, answer_changes.get(answer["sequence"]) if answer else None, batches),
            '<p class="memory-versions"># 是全案记录序号。改派会新增记录，分派版本递增，问题版本和回答保持不变。</p>',
            _candidate_confirmation(answer, artifact, "current"),
            _direction_review(answer, answers, artifact, "current"),
            '<details><summary>原题、依据与复核记录</summary>',
            _current_evidence(question, source, render_scope),
            f'<p class="quiet">问题标识　{label}</p></details>',
            ('<details class="analysis-history"><summary>历史分析与执行细节</summary>'
             + history + '</details>') if history else "",
            '<nav class="memory-list" aria-label="本题历次变化">' + "".join(timeline[qid]) + '</nav></article>',
        ])
    if not questions:
        parts.append('<p class="quiet">未记录调查问题。</p>')
    parts.append(f'</section><section class="memory" id="memory-history"><h2>全部变化 · {len(changes)} 条</h2>')
    parts.extend(earlier)
    parts.append(_change_link(view["sequence"], " " + _kind(changes[-1]["payload"]) + " · 返回本次变化 ↑"))
    return "".join(parts) + "</section>"
