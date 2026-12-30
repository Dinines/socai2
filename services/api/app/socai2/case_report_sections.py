"""Nine report sections projected only from the supplied frozen result and its chain."""

from .case_attack_chain import ChainVersion, instant

_TITLES = {
    "overview": "事件概述和风险等级",
    "anomalies": "已确认的异常行为",
    "entities": "关键实体和 IOC",
    "timeline": "攻击活动时间线",
    "paths": "可能的攻击入口及传播路径",
    "attack": "ATT&CK 战术和技术映射",
    "impact": "受影响资产和潜在影响范围",
    "evidence": "关键证据及其来源",
    "recommendations": "后续调查及处置建议",
}


def _add(section, text, *refs):
    section["items"].append(text)
    section["refs"].extend(refs)


def _sources(section, item, label):
    if item.last_review:
        _add(
            section,
            f"{label} 人工复核 · {item.last_review.decision} · {item.last_review.reason}",
            item.id,
        )
    if not item.evidence:
        _add(section, f"{label} 人工补充，缺少原始证据", item.id)
    for ref in item.evidence:
        source = f"{ref.artifact_id}#{ref.path}"
        refs = [item.id, source]
        parts = [label, ref.role, source]
        if ref.material_id:
            material = f"{ref.material_id}@{ref.revision or '版本待核'}"
            parts.append(f"材料 {material}")
            refs.extend(f"{material}#{path}" for path in ref.material_paths or [""])
        if ref.receipt_id:
            parts.append(
                f"回执 {ref.receipt_id} 行 {ref.row if ref.row is not None else '待核'}"
            )
        _add(section, " · ".join(parts), *refs)


def _paths(sections, process, labels):
    paths = sections["paths"]
    nodes = {n.id: n for n in process.activities}
    entries = False
    groups = {"已确认传播": [], "推测传播": [], "待核": [], "其他关系": []}
    for node in nodes.values():
        if (
            node.review in {"excluded", "needs_evidence"}
            or node.conflicts
            or node.kind == "signal"
        ):
            continue
        if "possible_entry" in node.marks:
            entries = True
            _add(paths, f"人工标注可能入口 {labels[node.id]}", node.id)
    for h in process.hypotheses:
        node = nodes.get(h.node_id)
        if (
            not node
            or node.review in {"excluded", "needs_evidence", "corrected"}
            or node.conflicts
            or node.kind == "signal"
        ):
            continue
        entries |= h.entry
        parts = ["推测", labels[node.id], h.stage or "阶段待核"]
        if h.entry:
            parts.append("可能入口")
        if h.key_activity:
            parts.append("关键活动")
        parts.append(h.reason)
        if h.counter:
            parts.append(f"反证 {h.counter}")
        _add(paths, " · ".join(parts), node.id)
    if not entries:
        _add(paths, "未确定可能入口")
    for i, edge in enumerate(process.relations, 1):
        name = f"关系{i}"
        _sources(sections["evidence"], edge, name)
        ends = [nodes.get(edge.left), nodes.get(edge.right)]
        invalid = (
            edge.review in {"excluded", "needs_evidence"}
            or edge.conflicts
            or any(
                not n
                or n.review in {"excluded", "needs_evidence"}
                or n.conflicts
                or n.kind == "signal"
                for n in ends
            )
        )
        if invalid or not edge.directed:
            category = "待核"
        elif edge.kind != "propagation":
            category = "其他关系"
        elif edge.review == "confirmed" and (
            edge.evidence or (edge.manual and edge.last_review)
        ):
            category = "已确认传播"
        elif edge.inferred and edge.review == "pending":
            category = "推测传播"
        else:
            category = "待核"
        separator = " → " if edge.directed and not invalid else " 与 "
        pair = separator.join(
            labels.get(k, "活动缺失") for k in [edge.left, edge.right]
        )
        parts = [name, pair, edge.kind, edge.review, edge.reason]
        if invalid:
            parts.append("断链，需重核")
        if not edge.directed:
            parts.append("缺少方向")
        if edge.annotation:
            parts.append(edge.annotation)
        if edge.counter:
            parts.append(f"反证 {edge.counter}")
        groups[category].append((" · ".join(parts), edge.id, edge.left, edge.right))
    for category, rows in groups.items():
        for text, *refs in rows:
            _add(paths, f"{category} · {text}", *refs)
    if not groups["已确认传播"]:
        _add(paths, "缺少已确认的传播路径")
    else:
        _add(paths, "仅列已核传播片段，完整路径待核")


def _chain(sections, chain, timeline):
    process = chain.process
    labels = {n.id: f"活动{i}" for i, n in enumerate(process.activities, 1)}
    _add(sections["evidence"], f"攻击链第 {chain.revision} 版", str(chain.version_id))
    for n in process.activities:
        name = labels[n.id]
        _sources(sections["evidence"], n, name)
        if n.review == "excluded":
            _add(sections["evidence"], f"{name} 已排除 · {n.action}", n.id)
            continue
        parts = [name, "检测标签" if n.kind == "signal" else n.kind, n.action, n.review]
        objects = " · ".join(
            f"{key} {value}"
            for key, value in [
                ("主体", n.actor),
                ("来源", n.origin),
                ("目标", n.target),
                ("设备", n.device),
            ]
            if value
        )
        if objects:
            _add(sections["entities"], f"{name} · {objects}", n.id)
        parts.extend(
            x for x in (objects, n.outcome, n.stage, *n.marks, n.annotation) if x
        )
        if n.conflicts:
            parts.append("字段冲突 " + ", ".join(n.conflicts))
        if n.until:
            parts.append(f"结束 {n.until.isoformat()}")
        timeline.append((n.at, " · ".join(parts), n.id))
        if n.kind != "signal" and n.review == "confirmed" and not n.conflicts:
            _add(
                sections["anomalies"],
                f"人工确认活动（异常性另核） · {name} · {n.action}",
                n.id,
            )
        for m in n.mappings:
            tactic = " ".join(filter(None, [m.tactic_id, m.tactic_name])) or "战术待核"
            technique = (
                " ".join(filter(None, [m.technique_id, m.technique_name])) or "技术待核"
            )
            _add(
                sections["attack"],
                f"{name} · {m.origin} · {m.catalog_version} · {tactic} · {technique}",
                n.id,
                f"{m.source_id}#{m.source_path}",
                f"{m.material_id}@{m.revision}",
            )
        if not n.mappings:
            _add(sections["attack"], f"{name} 缺少映射", n.id)
    if not any(
        n.kind != "signal" and n.review != "excluded" for n in process.activities
    ):
        _add(sections["timeline"], "本轮缺少可用的活动记录")
    _paths(sections, process, labels)
    for gap in process.gaps:
        _add(sections["paths"], f"链路缺口 · {gap}")


def _observations(sections, report, artifact, timeline):
    cited = set(report.get("refs", []))
    observations = report.get("observations", {})
    for key, row in observations.items():
        ref = f"{artifact}#$.observations.{key}"
        role = "已引用" if key in cited else "未引用"
        objects = " · ".join(
            f"{k} {v}"
            for k, v in row.items()
            if k
            not in {
                "event_time",
                "class_uid",
                "status",
                "status_id",
                "activity.action",
                "activity_name",
                "action",
            }
        )
        if objects:
            _add(sections["entities"], f"{key} {role} · {objects}", ref)
        action = (
            row.get("activity.action")
            or row.get("activity_name")
            or row.get("action")
            or "动作待核"
        )
        timeline.append(
            (
                instant(row.get("event_time")),
                f"观察 {key} {role} · {action} · {objects}",
                ref,
            )
        )
        if key in cited:
            _add(sections["evidence"], f"主动调查观察 {key} · {ref}", ref)
    for key in sorted(cited - observations.keys()):
        _add(sections["evidence"], f"缺少引用的观察 {key}")


def build_sections(
    result: dict, chain: ChainVersion | None, *, report: dict, risk: dict
) -> list[dict]:
    """Use the selected version only. Its caller verifies the immutable artifact binding."""
    if any(
        str(report[k]) != str(result[field])
        for k, field in (
            ("result_id", "id"),
            ("run_id", "source_run_id"),
            ("case_id", "case_id"),
        )
        if k in report
    ):
        raise ValueError("report_result_mismatch")
    if chain and (str(chain.case_id), str(chain.run_id), str(chain.result_id)) != tuple(
        str(result[k]) for k in ("case_id", "source_run_id", "id")
    ):
        raise ValueError("report_chain_mismatch")
    binding = report.get("attack_chain")
    if (
        chain
        and binding
        and any(
            str(binding[k]) != str(expected)
            for k, expected in [
                ("run_id", chain.run_id),
                ("result_id", chain.result_id),
                ("version_id", chain.original_id),
            ]
            if k in binding
        )
    ):
        raise ValueError("report_chain_mismatch")
    sections = {
        key: {"key": key, "title": title, "items": [], "refs": []}
        for key, title in _TITLES.items()
    }
    overview = sections["overview"]
    _add(overview, result.get("title") or "缺少标题", str(result["id"]))
    _add(overview, result.get("conclusion") or "缺少结论")
    _add(overview, f"出稿时案件等级 {risk.get('level') or '待核'}")
    _add(
        overview,
        f"本轮风险意见 {risk.get('opinion_level') or '待核'} · {risk.get('reason') or '缺少依据'}",
    )
    for gap in report.get("gaps", []):
        _add(overview, f"原报告缺口 · {gap}")
    timeline = []
    if chain:
        _chain(sections, chain, timeline)
    if report.get("observations") or report.get("refs"):
        _observations(sections, report, result["report_artifact_id"], timeline)
    for stamp, text, ref in sorted(timeline, key=lambda r: (r[0] is None, r[0])):
        _add(
            sections["timeline"],
            f"{stamp.isoformat() if stamp else '时间待核'} · {text}",
            ref,
        )
    if not sections["entities"]["items"]:
        _add(sections["entities"], "缺少可定位实体")
    _add(sections["entities"], "缺少独立 IOC 判定")
    for finding in result.get("findings", []):
        refs = []
        for field, label in [("support", "支持"), ("counterevidence", "反证")]:
            for src in finding.get(field, []):
                ref = f"{src['id']}#{src.get('source_path') or ''}"
                refs.append(ref)
                _add(
                    sections["evidence"],
                    f"{finding['id']} {label} · {src['type']} · {src['role']} · {ref}",
                    ref,
                )
        _add(
            sections["anomalies"],
            f"原报告发现 {finding['id']} · {finding['state']} · {finding['statement']}",
            *refs,
        )
    _add(sections["anomalies"], "活动和原报告发现未独立标注异常性，待核")
    impact = result.get("case_impact") or {}
    summary = impact.get("summary") or report.get("impact")
    if summary:
        _add(sections["impact"], f"本轮影响分析 · {summary}", str(result["id"]))
    for limit in impact.get("cannot_generalize", []):
        _add(sections["impact"], f"原报告范围限制 · {limit}", str(result["id"]))
    for key, label in [
        ("confirmed", "已确认影响"),
        ("potential", "潜在影响"),
        ("limitations", "范围限制"),
        ("residual_risks", "剩余风险"),
    ]:
        values = risk.get(key) or []
        if not values and key in {"confirmed", "potential"}:
            _add(sections["impact"], f"{label}待核")
        for value in values:
            _add(sections["impact"], f"{label} · {value}", str(result["id"]))
    for rec in result.get("recommendations", []):
        targets = "、".join(t["display_name"] for t in rec["targets"]) or "对象待核"
        _add(
            sections["recommendations"],
            " · ".join(
                [
                    rec["action_type"],
                    targets,
                    rec["reason"],
                    *rec.get("limitations", []),
                ]
            ),
            *(f"{r['id']}#{r.get('source_path') or ''}" for r in rec["source_refs"]),
        )
    for step in impact.get("next_steps", []):
        _add(sections["recommendations"], step, str(result["id"]))
    for section in sections.values():
        if not section["items"]:
            _add(section, f"本轮缺少{section['title']}，待核")
        section["refs"] = list(dict.fromkeys(section["refs"]))
    return list(sections.values())
