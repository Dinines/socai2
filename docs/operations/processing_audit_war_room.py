"""Read-only War Room from the same committed projection as the Case service."""

from html import escape

STYLE = """
#memory-war-room .war-counts{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:6px}
#memory-war-room .war-counts span{padding:7px 10px;background:#f1f7f4;border-radius:5px;color:#285744}
#memory-war-room .war-counts strong{font-size:19px;margin-right:6px}
#memory-war-room .war-counts .review{background:#fff1d6;color:#764919}
#memory-war-room .war-head{display:flex;align-items:baseline;justify-content:space-between;gap:5px 12px;flex-wrap:wrap}
#memory-war-room .war-head h3{font-size:16px;flex:1 1 18em}
#memory-war-room h3 a{font-size:inherit;font-weight:600}
#memory-war-room .war-head span{font-size:14px}
#memory-war-room [data-war-action=true]{border-left:3px solid #d59a36}
#memory-war-room p{margin:.35em 0;font-size:14px}
#memory-war-room .war-preview{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
#memory-war-room .memory-list{align-items:center;margin:.35em 0;gap:4px 12px}
#memory-war-room details{font-size:14px}
#memory-war-room .war-filters{display:flex;flex-wrap:wrap;gap:6px;margin:12px 0}
#memory-war-room .war-filters label{display:inline-flex;align-items:center;cursor:pointer;gap:5px;border:1px solid #c5d7d0;padding:4px 10px;border-radius:16px;font-size:14px}
#memory-war-room .war-filters input{height:14px;width:14px;margin:0;accent-color:#176459}
#memory-war-room .war-filters label:has(:checked){background:#e4f2ed;border-color:#377b6f;color:#124d43}
#memory-war-room:has([value="action"]:checked) [data-war-action=false],
#memory-war-room:has([value="unassigned"]:checked) [data-war-unassigned=false],
#memory-war-room:has([value="changed"]:checked) [data-war-changed=false]{display:none}
#memory-war-room .war-handover{margin-bottom:12px}
#memory-war-room .war-overview{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
#memory-war-room .war-overview>div{background:#f3f7f5;border-radius:6px;padding:10px 13px}
#memory-war-room .war-overview>div+div{background:#fff8e9}
#memory-war-room .war-handover h3{font-size:15px;display:flex;align-items:baseline;flex-wrap:wrap;gap:4px 10px}
#memory-war-room .war-handover h3 small{font-weight:400;color:#50645d;font-size:13px}
#memory-war-room .war-handover summary{font-size:13px}
#memory-war-room .war-handover details[open]>div{border-top:1px solid #d5dfd9;margin-top:6px;padding:5px 0}
#memory-war-room .war-handover [data-war-step]{font-weight:600}
#memory-war-room .war-handover [data-war-entry]{font-size:14px;margin:.35em 0}
#memory-war-room .war-assignments{display:flex;gap:3px 12px;align-items:baseline;flex-wrap:wrap;padding:6px 2px 0;font-size:14px}
#memory-war-room .war-assignments details[open]{flex-basis:100%}
#memory-war-room .war-topic{font-weight:600}
@media(max-width:670px){#memory-war-room .war-counts{grid-template-columns:repeat(2,minmax(0,1fr))}
#memory-war-room .war-overview{grid-template-columns:minmax(0,1fr)}}
"""

STATUS = {
    "supported": "支持",
    "refuted": "与证据不符",
    "unresolved": "尚无定论",
    "needs_review": "待复核",
    "unanswered": "尚未回答",
}


def _owner(key, owners):
    # Labels are escaped, disambiguated and shared with the full history.
    return f"负责人 {owners[key]}" if key else "未分派"


def _link(seq, label):
    return f'<a href="#memory-change-{seq}">{label} #{seq}</a>'


def _question_links(ids, numbers):
    return "、".join(
        f'<a href="#memory-question-{numbers[key]}">题 {numbers[key]}</a>'
        for key in ids
    )


def _answer_comparison(change):
    answer = change.get("answer_change")
    if not answer:
        return ""
    verdict = STATUS[answer["verdict"]]
    if answer["comparison"] == "first":
        return f"首次答复 · {verdict}"
    previous = _link(answer["previous_answer_sequence"], "上次答复")
    if answer["comparison"] == "same_verdict":
        return f"与{previous}方向相同 · {verdict}"
    return f"方向改变 · {previous} {STATUS[answer['previous_verdict']]} → {verdict}"


def _more(label, items):
    if not items:
        return ""
    return (
        f"<details><summary>{label} · {len(items)}</summary>{''.join(items)}</details>"
    )


def _entry(change, link, affected, owner, stamp):
    seq = change["sequence"]
    if len(change["affected_question_ids"]) > 3:
        affected = (
            f"<details><summary>涉及 {len(change['affected_question_ids'])} 题</summary>"
            f"{affected}</details>"
        )
    comparison = _answer_comparison(change)
    note = f"<p>{comparison}</p>" if comparison else ""
    if change["reason"]:
        note += f'<p class="war-preview quiet">{escape(change["reason"])}</p>'
    return (
        f'<div data-war-entry="{seq}">{link} · {affected}{owner}　{stamp}{note}</div>'
    )


def _topic(question, number):
    return (
        f'<a class="war-preview war-topic" href="#memory-question-{number}">'
        f"题 {number} · {escape(question['text'])}</a>"
    )


def _formal_answer(now):
    if now["answer"] is None:
        return ""
    return f"{_link(now['answer_sequence'], '正式回答')}　{escape(now['answer'])}"


def _followup(question, number, owners):
    now = question["current"]
    status = STATUS[now["status"]]
    parts = [
        f'<div data-war-followup="{number}">',
        _topic(question, number),
        f'<div class="memory-list"><span>{status}</span><span>{_owner(now["assignee_id"], owners)}</span>',
    ]
    if now["answer_sequence"] is not None:
        parts.append(
            f'<a href="#memory-basis-{now["answer_sequence"]}">依据与反证（{len(question["counter"])} 条反证）</a>'
        )
    parts.append("</div>")
    if answer := _formal_answer(now):
        parts.append(f'<p class="war-preview" data-war-current>{answer}</p>')
    for key, label in (("pending_reasons", "待核"), ("disputed", "分歧")):
        if question[key]:
            parts.append(
                f'<p class="war-preview quiet">{label}　{escape("、".join(question[key]))}</p>'
            )
    if question["next_step"]:
        parts.append(
            f'<p class="war-preview" data-war-step>下一步　{escape(question["next_step"])}</p>'
        )
    else:
        parts.append('<p class="quiet" data-war-step>未记录下一步</p>')
    return "".join(parts) + "</div>"


def _handover(room, numbers, owners, entries):
    """Read only the service's ordered references into this snapshot."""
    index = room.get("handover")
    if not index:
        return ""
    questions = {q["question_id"]: q for q in room["questions"]}
    progress = [entries[seq] for seq in index["progress_sequences"]]
    assignments = [entries[seq] for seq in index["assignment_sequences"]]
    affected = [
        _topic(questions[qid], numbers[qid]) for qid in index["affected_question_ids"]
    ]
    todo = [
        _followup(questions[qid], numbers[qid], owners)
        for qid in index["followup_question_ids"]
    ]
    parts = [
        '<div class="war-handover" data-war-handover>',
        '<div class="war-overview"><div data-war-progress>',
        f"<h3>本段变化 <small>{len(progress)} 条进展</small></h3>",
        progress[-1] if progress else '<p class="quiet">本段无新增调查进展</p>',
        affected[0] if len(affected) == 1 else _more("本段涉及的问题", affected),
        _more("较早的进展", progress[:-1]),
        "</div><div data-war-next-list>",
        f"<h3>下一步 <small>{len(todo)} 题待跟进</small></h3>",
        todo[0] if todo else '<p class="quiet">当前没有待跟进的题目</p>',
        _more("其余待跟进问题", todo[1:]),
        "</div></div>",
        '<div class="war-assignments" data-war-assignments><strong>分工变化</strong>',
        assignments[-1] if assignments else '<span class="quiet">本段无分派变化</span>',
        _more("较早的分派", assignments[:-1]),
        "</div></div>",
    ]
    return "".join(parts)


def _comparison(q, owners):
    before, now = q["before"], q["current"]
    parts = []
    if not before:
        parts.append("<span>本段新增</span>")
    elif q["change_sequences"]:
        parts.append(
            f"<span>起点 {STATUS[before['status']]} v{before['version']} →</span>"
        )
    else:
        parts.append("<span>本段未变</span>")
    parts.append(f"<strong>当前 {STATUS[now['status']]} v{now['version']}</strong>")
    if before and before["assignee_id"] != now["assignee_id"]:
        parts.append(f"<span>起点时{_owner(before['assignee_id'], owners)}</span>")
    if q["previous_answer_sequence"]:
        parts.append(
            "<span data-war-previous>"
            + _link(q["previous_answer_sequence"], "上次回答")
            + "</span>"
        )
    return "".join(parts)


def _evidence(q):
    support, counter = q["support"], q["counter"]
    notes = (
        ("pending_reasons", "待核"),
        ("disputed", "分歧"),
        ("alternatives", "其他解释"),
        ("limits", "限制"),
    )
    summary, parts = [], []
    if q["current"]["answer_sequence"] is not None:
        summary.extend(
            [
                f"支持依据 {len(support)}",
                f'<span data-war-counter="{len(counter)}">反证 {len(counter)}</span>',
            ]
        )
    before = q["before"]
    if (
        q["current"]["answer_sequence"] is not None
        and before
        and before["answer"]
        and before["answer_sequence"] != q["current"]["answer_sequence"]
    ):
        parts.append(f"<p><strong>起点回答</strong>　{escape(before['answer'])}</p>")
    if q["change_reason"]:
        parts.append(f"<p><strong>变化理由</strong>　{escape(q['change_reason'])}</p>")
    for key, label in notes:
        if q[key]:
            summary.append(f"{label} {len(q[key])}")
            parts.extend(
                f"<p><strong>{label}</strong>　{escape(value)}</p>" for value in q[key]
            )
    for label, fields in (("反证", counter), ("支持依据", support)):
        for field in fields:
            role = "原始观察" if field["role"] == "observation" else "来源标签"
            parts.append(
                f"<p>{label} · {role} v{field['revision']} · <code>{escape(field['path'])}</code></p>"
            )
    if not parts:
        return ""
    meta = " · ".join(summary)
    return f"<details><summary>{meta}</summary>{''.join(parts)}</details>"


def _question(q, number, owners, changes):
    now, pending = q["current"], q["action_required"]
    parts = [
        (
            f'<article class="memory-row" data-war-question="{number}" data-war-status="{now["status"]}"'
            f' data-war-action="{str(pending).lower()}" data-war-changed="{str(bool(q["change_sequences"])).lower()}"'
            f' data-war-unassigned="{str(now["assignee_id"] is None).lower()}"><div class="war-head">'
        ),
        f'<h3><a href="#memory-question-{number}">题 {number} · {escape(q["text"])}</a></h3>',
    ]
    if pending:
        parts.append('<span class="memory-status review">待跟进</span>')
    parts.extend(
        [
            f"<span data-war-owner>{_owner(now['assignee_id'], owners)}</span></div>",
            '<div class="memory-list quiet">' + _comparison(q, owners) + "</div>",
        ]
    )
    if answer := _formal_answer(now):
        parts.append(f'<p class="war-preview" data-war-answer>{answer}</p>')
    if q["next_step"]:
        parts.append(
            f"<p data-war-next><strong>下一步</strong>　{escape(q['next_step'])}</p>"
        )
    labels = {seq: changes[seq] for seq in q["change_sequences"]}
    for key, label in (
        ("pending_inflow_sequences", "新告警待核"),
        ("pending_revision_sequences", "换版待核"),
    ):
        labels.update(dict.fromkeys(q[key], label))
    if labels:
        links = "".join(_link(seq, labels[seq]) for seq in sorted(labels))
        parts.append(f'<div class="memory-list">{links}</div>')
    parts.append(_evidence(q))
    return "".join(parts) + "</article>"


def _counts(counts, interval):
    counts_html = ['<div class="war-counts">']
    for key, label in (
        ("action_required", "题待跟进"),
        ("total", "题合计"),
        ("unassigned", "题未分派"),
        ("added_alerts", "条新增告警"),
    ):
        mark = ' class="review"' if key == "action_required" and counts[key] else ""
        counts_html.append(
            f'<span{mark}><strong data-war-count="{key}">{counts[key]}</strong>{label}</span>'
        )
    counts_html.append('</div><div class="memory-list quiet">')
    counts_html.extend(
        f'<span>{label} <b data-war-count="{key}">{counts[key]}</b></span>'
        for key, label in STATUS.items()
    )
    counts_html.append(interval + "</div>")
    return "".join(counts_html)


def render_war_room(room, *, numbers, owners, kinds, time_label):
    if not room:
        return ""
    counts, start, end = room["counts"], room["since_sequence"], room["sequence"]
    latest = "最新一条记录" if room.get("handover") else "本次变化"
    parts = [
        (
            f'<section class="memory" id="memory-war-room" data-since-sequence="{start}" data-sequence="{end}">'
            f'<h2>调查协作 · War Room　<a href="#memory-changes">{latest} ↓</a></h2>'
        ),
    ]
    origin = _link(start, "比较起点") if start else "从头查看"
    current = _link(end, "截至记忆") if end else "尚无记忆"
    interval = f"<span>{origin} → {current}</span>"
    if room.get("handover"):
        parts.append(
            f'<div class="memory-list quiet">{interval}'
            '<a href="#case-path">本案流程</a><a href="#case-results">整案判断与来源</a></div>'
        )
        interval = ""

    changes, entries, log = {}, {}, []
    for change in room["changes"]:
        seq, kind = change["sequence"], change["kind"]
        label = kinds[kind]
        if kind == "incident_inflow":
            label = f"新增 {change['added_count']} 条告警"
        elif kind == "assigned" and not change["assignee_id"]:
            label = "取消分派"
        changes[seq] = label
        affected = (
            _question_links(change["affected_question_ids"], numbers)
            or "未影响已登记问题"
        )
        owner = (
            f" · {_owner(change['assignee_id'], owners)}"
            if kind == "assigned" and change["assignee_id"]
            else ""
        )
        stamp = f"<time>{escape(time_label(change['recorded_at']))}</time>"
        link = _link(seq, label)
        line = f"{link} · {affected}{owner}"
        log.append(
            f'<p data-war-change="{seq}" data-war-kind="{kind}">{line}　{stamp}</p>'
        )
        if room.get("handover"):
            entries[seq] = _entry(change, link, affected, owner, stamp)
    parts.append(_handover(room, numbers, owners, entries))
    parts.append(_counts(counts, interval))
    if len(room["questions"]) > 1:
        parts.append(
            '<div class="war-filters" role="radiogroup" aria-label="筛选调查问题">'
        )
        for value, label, available in (
            ("all", "全部问题", True),
            ("action", "待跟进", counts["action_required"]),
            ("unassigned", "未分派", counts["unassigned"]),
            (
                "changed",
                "本段有变化",
                any(q["change_sequences"] for q in room["questions"]),
            ),
        ):
            if available:
                selected = " checked" if value == "all" else ""
                parts.append(
                    f'<label><input type="radio" name="war-filter" value="{value}"{selected}>{label}</label>'
                )
        parts.append("</div>")
    for q in room["questions"]:
        parts.append(_question(q, numbers[q["question_id"]], owners, changes))
    if not room["questions"]:
        parts.append('<p class="quiet">未记录调查问题。</p>')
    if log:
        parts.append(
            f"<details><summary>这段时间的全部变化 · {len(log)} 条</summary>{''.join(log)}</details>"
        )
    return "".join(parts) + "</section>"
