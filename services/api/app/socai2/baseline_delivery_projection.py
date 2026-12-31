"""Resolve aliases once and render the same C6 publication into a report."""
import html
import re

from .baseline_closing import statement
from .baseline_contracts import Publication
from .case_citation_quality import links

# Keep the original omission ledger. Only the transforms below are known not
# to remove a requested business fact. New/unknown reasons fail closed.
_PRESENTATION_ONLY = frozenset({
    # The frozen comparison policy retains the old judgment and open business
    # questions. Historical action plans and references are not new evidence.
    "context_field_not_needed_for_model_task", "empty_context_optional",
    "historical_reference_or_action_kept_in_original", "comparison_needs_open_business_questions",
    "configured_backend_field", "configured_nested_backend_field", "configured_c3_backend_field",
    "configured_object_provenance_backend", "platform_material_metadata", "configured_material_wrapper",
    "configured_empty_optional", "configured_c3_empty_optional", "empty_optional", "empty_after_c3_selection",
    "tool_catalog_metadata_kept_in_backend", "tool_choice_rule_already_in_stage_instruction",
    "tool_execution_inputs_kept_in_backend", "tool_execution_limits_kept_in_backend",
    "only_available_tools_offered", "structured_knowledge_backend_field", "recommendation_role_already_labelled",
    "query_backend_field_not_business_result", "query_calculation_marker_role_already_labelled",
    "original_incident_members_already_preserved", "followup_execution_field_kept_in_backend",
    "query_field_mapping_kept_in_backend",
    "administrative_source_not_case_behavior", "already_in_task_semantics",
    "known_session_envelope_has_no_business_value", "backend_artifact_pointer_not_observation",
    "derived_graph_execution_limits_kept_in_backend", "normal_scope_statistic_kept_in_ledger",
    "normal_scope_state_kept_in_ledger", "object_index_already_in_directory",
    "unambiguous_object_namespace", "graph_object_directory_not_business_relation",
    "same_fact_already_visible", "same_alert_time_already_visible", "same_alert_title_already_visible",
    "same_material_serialized_mirror", "no_additional_member_fact", "derived_state_already_visible",
    "incident_no_business_limitations", "incident_program_markers_not_business_limits",
    "query_identity_kept_in_backend", "shared_exact_value", "c6_prior_context_dependency_only",
    "c6_reassesses_from_facts_and_findings",
    # C3 filters catalog wrappers without business values and references exact
    # repeats of prior prose at the original location. Both keep their ledger.
    "history_catalog_only", "same_prose_not_independent_evidence",
})
_OPTIONAL_CONTEXT = {("case", "description_not_provided"), ("tasks", "no_current_completed_feedback")}


def _background_complete(states):
    from .baseline_enrichment_sources import SOURCES

    return (isinstance(states, list) and len(states) == len(SOURCES)
            and all(isinstance(s, dict) and s.get("truncated") is False
                    and s.get("query_scope_complete", True) is True
                    and (s.get("outcome") in ("data", "empty") or
                         (s.get("outcome") == "not_applicable" and s.get("reason") == "no_supported_frozen_objects"))
                    for s in states)
            and {s.get("source") for s in states} == set(SOURCES))


def _local_graph_complete(graph, ids):
    from .baseline_graph_projection import LIMITATIONS, SCHEMA

    # The graph step always reports partial because it makes no external
    # topology claim. Only accept the known local projection and its limits.
    return (graph.get("schema_version") == SCHEMA and graph.get("type") == "graph_snapshot"
            and graph.get("state") == "completed" and graph.get("delivery_state") == "partial"
            and graph.get("omissions") == {} and graph.get("limitations") == [*LIMITATIONS,
                "query_binding_does_not_prove_alert_membership", "empty_query_does_not_disprove_relationship",
                "missing_or_omitted_edge_does_not_disprove_relationship"]
            and isinstance(graph.get("coverage"), dict) and set(graph["coverage"]) == set(map(str, ids))
            and all(isinstance(item, dict) and item.get("anchor_retained") is True
                    and item.get("material_state") == "available"
                    for item in graph["coverage"].values()))


def _closed_groups(group):
    if not isinstance(group, dict) or group.get("state") != "accepted" or not group.get("response_id"):
        return False
    parts = group.get("part_response_ids") or []
    if (not parts or not all(parts) or group.get("checked_parts") != len(parts)
            or len(set(parts)) != len(parts) or group.get("unreviewed_members") != []):
        return False
    if group.get("relation_protocol"):
        return (group.get("unreviewed_relations") == [] and isinstance(group.get("checked_relation_ids"), list)
                and isinstance(group.get("relation_response_ids"), list)
                and bool(group["checked_relation_ids"]) == bool(group["relation_response_ids"]))
    return not group.get("unreviewed_relations")


def _route_delivered(route, graph_id):
    mode = route.get("mode")
    if mode == "human":
        return route.get("state") == "handoff"
    if route.get("state") != "completed":
        return False
    if mode == "graph":
        return (route.get("reason") == "C5_retained_evidence_graph_only"
                and graph_id and route.get("graph_artifact_id") == graph_id)
    queries = (route.get("activity") or {}).get("queries")
    if not isinstance(queries, list) or any(
            q.get("state") != "completed" or q.get("outcome") not in ("data", "empty")
            or q.get("truncated") is not False for q in queries):
        return False
    if mode == "deep":
        return route.get("answer_available") is True
    return (mode == "query" and len(queries) == 1 and route.get("projection_id") is not None
            and queries[0].get("projection_id") == route["projection_id"])


def execution_gaps(initial, prepared, graph, steps):
    """Check signed work, independently of whether an answer is decisive."""
    initial = initial or {}
    basis = initial.get("basis") or {}
    if initial.get("state") != "completed" or not initial.get("analysis"):
        yield "initial_analysis_incomplete"
    elif any(m.get("state") == "not_analyzed" for m in initial["analysis"].get("members", ())):
        yield "initial_members_not_analyzed"
    for stage, source in (("C3", basis), ("C6", prepared)):
        receipt = source.get("stage_delivery") or {}
        if ((receipt.get("delivery") or {}).get("state") != "complete"
                or receipt.get("missing_units") != [] or receipt.get("invalid_units") != []
                or receipt.get("missing_sections", [])):
            yield f"{stage}_delivery_incomplete"
        if "case_group_result" in source and not _closed_groups(source["case_group_result"]):
            yield f"{stage}_group_delivery_incomplete"
    dispatch = prepared.get("followup_dispatch")
    expected = (initial.get("analysis") or {}).get("followups", [])
    if dispatch is None and expected:
        yield "followup_execution_incomplete"
    elif dispatch is not None:
        routes = dispatch.get("routes")
        if (dispatch.get("initial_state") != "completed" or not isinstance(routes, list)
                or len(routes) != len(expected)
                or {r.get("followup_index") for r in routes} != set(range(len(expected)))
                or any(r.get("mode") != expected[r["followup_index"]]["mode"]
                       or not _route_delivered(r, graph.get("graph_artifact_id")) for r in routes)):
            yield "followup_execution_incomplete"
    if any(step["state"] in {"failed", "unknown", "cancelled"} for step in steps):
        yield "investigation_step_incomplete"


def make_publication(value, context, members, prepared, comparison, graph, operation_key, reason, *, gaps=()):
    source_map = prepared.get("source_map", {})
    def refs(ids, **options):
        return links(ids, source_map, **options)

    def scope(ids):
        result = context.scope.model_dump(mode="json")
        # This output contract claims member scope, not every object occurring
        # anywhere in the Case. Object-specific targets belong to recommendations.
        result.update(kind="selected_alerts", alert_ids=list(map(str, ids)), object_keys=[])
        return result

    limitations = list(gaps)
    incomplete = bool(limitations)

    def note(code, *, gap=False):
        nonlocal incomplete
        limitations.append(code)
        if gap:
            incomplete = True

    omissions = prepared.get("omissions", [])
    if omissions or not isinstance(omissions, list):
        lost = not isinstance(omissions, list) or any(
            not isinstance(item, dict) or not isinstance(item.get("reason"), str)
            or item["reason"] not in _PRESENTATION_ONLY for item in omissions)
        note("final_model_input_omitted_fields")
        if lost:
            note("final_input_loss_or_unknown_omission", gap=True)
    if context.omissions:
        note("frozen_context_has_omissions")
        if any((o.section, o.reason) not in _OPTIONAL_CONTEXT for o in context.omissions):
            note("frozen_input_loss_or_unknown_omission", gap=True)
    if not graph.get("graph_artifact_id"):
        note("source_graph_unavailable", gap=True)
    elif graph.get("delivery_state") != "complete":
        note("source_graph_partial_external_topology_not_queried")
        if not _local_graph_complete(graph, context.scope.alert_ids):
            note("source_graph_incomplete", gap=True)
    elif graph.get("state", "completed") != "completed" or graph.get("omissions"):
        note("source_graph_incomplete", gap=True)
    if not _background_complete(prepared.get("source_states", [])):
        note("background_source_coverage_incomplete", gap=True)
    findings, questions, deliveries, recommendations = [], [], [], []
    from .baseline_analysis_contract import Analysis
    retained = (prepared.get("validation_review") or {}).get("retained_analysis")
    analysis = value.analysis if value else Analysis.model_validate(retained) if retained else None
    partial = value is None and analysis is not None
    received = prepared.get("c6_delivery")
    recovered = received is not None and received["full_delivery"] is None
    conclusion = value.conclusion if value else None
    verdict = None
    if conclusion is not None and received is not None and received["use"]["adoption_eligible"]:
        verdict = received["retained_output"]["fields"].get("business_verdict")
    final_impact = value.impact if value else None
    final_comparison = value.comparison if value else None
    if recovered:
        note("final_output_missing_or_invalid_units", gap=True)
    if partial:
        limitations.append("invalid_final_claims_excluded_valid_analysis_retained")
    if analysis:
        ids = set(context.scope.alert_ids)
        if (not ids or set(members) != ids or {m.alert_id for m in analysis.members} != ids
                or (conclusion and set(conclusion.alert_ids) != ids)):
            note("member_coverage_incomplete", gap=True)
        if any(a.material is None or a.material.get("material_state") != "complete"
               for a in context.alerts.values()):
            note("member_material_incomplete", gap=True)
        if any(row["read_state"] != "read" for row in members.values()):
            note("members_not_read", gap=True)
        if {q.id for q in analysis.questions} != {q.id for q in context.questions}:
            note("question_coverage_incomplete", gap=True)
        if any(m.state == "not_analyzed" for m in analysis.members):
            note("members_not_analyzed", gap=True)
        if any(m.state != "analyzed" for m in analysis.members):
            limitations.append("members_unresolved_or_not_analyzed")
        if any(q.state == "unresolved" for q in analysis.questions) or analysis.followups:
            limitations.append("open_questions_or_followups")
        if any(d.applicability == "undetermined" for d in analysis.domains):
            limitations.append("domain_applicability_undetermined")
        if any(c.state == "unresolved" for c in analysis.conflicts):
            limitations.append("unresolved_conflicts")
        for item in analysis.findings:
            findings.append({"id": item.id, "state": item.state, "statement": item.statement,
                "scope": scope(item.alert_ids), "support": refs(item.support_ids, observed=item.state == "observed"), "counterevidence": refs(item.counter_ids),
                "limitations": item.limitations + ["替代解释：" + a for a in item.alternatives]})
        question_map = {q.id: q for q in context.questions}
        for item in analysis.questions:
            q = question_map[item.id].model_dump(mode="json")
            q.update(state="answered" if item.state in {"answered", "not_applicable"} else "unresolved",
                answer=item.answer, evidence_refs=refs(item.evidence_ids), limitations=item.limitations + (
                    ["source_analysis_question_not_applicable"] if item.state == "not_applicable" else []))
            questions.append(q)
        covered = set(conclusion.alert_ids) if conclusion else set()
        for item in analysis.members:
            deliveries.append({"alert_id": item.alert_id, "read_state": members[item.alert_id]["read_state"],
                "assessment_state": item.state, "conclusion_covered": item.alert_id in covered and item.state != "not_analyzed",
                "assessment": item.summary, "limitations": "；".join(item.limitations + limitations) or None,
                "evidence_refs": refs(item.evidence_ids)})
    else:
        limitations.append("no_accepted_final_model_conclusion")
        for aid, row in sorted(members.items(), key=lambda pair: str(pair[0])):
            deliveries.append({"alert_id": aid, "read_state": row["read_state"],
                "assessment_state": "not_analyzed" if recovered else row["analysis_state"], "conclusion_covered": False, "assessment": None,
                "limitations": "没有有效最终结论；既有步骤及中间分析保留。", "evidence_refs": []})
        questions = [q.model_copy(update={"state": "not_attempted", "limitations": [
            "final_synthesis_not_accepted_prior_question_answers_remain_in_artifacts"]}).model_dump(mode="json") for q in context.questions]
    if recovered:
        delivered = {item["alert_id"] for item in deliveries}
        for aid, row in sorted(members.items(), key=lambda pair: str(pair[0])):
            if aid not in delivered:
                deliveries.append({"alert_id": aid, "read_state": row["read_state"], "assessment_state": "not_analyzed",
                    "conclusion_covered": False, "assessment": None,
                    "limitations": "本次最终答复未提供有效成员分析；前序内容保留在原工件。", "evidence_refs": []})
    for item in value.recommendations if value else []:
        recommendations.append({"id": item.id, "action_type": item.action_type,
            "targets": [{"object_key": k, "display_name": k} for k in item.object_keys], "reason": item.reason,
            "approval_requirement": "unknown", "source_refs": refs(item.source_ids, evidence_only=True),
            "limitations": item.limitations + ["recommendation_only_no_approval_or_execution"]})
    impact = {"summary": final_impact.summary, "supported_changes": final_impact.supported_changes,
        "cannot_generalize": final_impact.cannot_generalize, "affected_scope": scope(final_impact.alert_ids),
        "next_steps": final_impact.next_steps} if final_impact else {
            "summary": None, "supported_changes": [], "cannot_generalize": ["本次最终答复未提供有效影响分析"],
            "affected_scope": scope([]), "next_steps": ["继续核查告警所涉行为及影响范围"]}
    result = Publication.model_validate({"operation_key": operation_key,
        "terminal_state": "completed" if value or partial else "failed",
        "stop_reason": "final_delivery_saved" if value else "partial_analysis_saved_conclusion_rejected" if partial else reason,
        "stop_detail": None, "title": "基础调查部分分析" if partial else "基础调查结果" if value else "基础调查系统交接",
        "conclusion": conclusion.text if conclusion else None if partial or recovered else statement(len(members)),
        "conclusion_state": conclusion.state if conclusion else "unavailable" if partial or recovered else "uncertain",
        "conclusion_origin": "model" if value or partial else "system",
        "validation_state": "accepted" if value else "rejected" if partial else "system_only",
        "business_verdict": verdict,
        "closing_note": value.closing_note if value and value.closing_note else "已保存通过校验的分析片段；最终结论未通过校验，未采用。" if partial else statement(len(members)),
        "findings": findings, "questions": questions, "recommendations": recommendations,
        "change_kind": final_comparison.kind if final_comparison else "initial" if comparison["state"] == "initial" else "not_comparable",
        "change_summary": final_comparison.summary if final_comparison else None if comparison["state"] == "initial" else "未收到有效比较内容，本轮判断不可比较。",
        "case_impact": impact, "graph_artifact_id": graph["graph_artifact_id"], "report_artifact_id": None,
        "delivery_state": "partial" if incomplete or not value else "complete", "members": deliveries,
        **({"terminal_state": "completed" if received["use"]["adoption_eligible"] else "failed",
            "stop_reason": "partial_final_saved" if received["use"]["adoption_eligible"] else "final_core_not_qualified",
            "title": "基础调查部分结果" if received["retained_units"] else "基础调查系统交接",
            "conclusion_origin": "model" if received["retained_units"] else "system",
            "validation_state": "accepted" if received["use"]["adoption_eligible"] else "rejected" if received["retained_units"] else "system_only",
            "closing_note": value.closing_note if value and value.closing_note else
                "系统交付说明：最终答复不完整，已保存有效单元；具体缺项及原答见交付回执。",
            "delivery_state": received["delivery"]["state"]} if recovered else {})})
    return result, limitations


def markdown(report):
    """No second model write. Escaping prevents source text becoming HTML/links."""
    def esc(value):
        return re.sub(r"([\\`*{}\[\]()!#_>|])", r"\\\1", html.escape(str(value), quote=False)).replace("\r", "")

    data = report["result"]
    frozen = data.get("comparison_context") or {}
    lines = ["# " + esc(data["title"]), "", "结论来源：" + esc(data["conclusion_origin"]),
        "执行状态：" + esc(data.get("run_state") or data.get("terminal_state") or report["execution"].get("run_state", "未记录")),
        "交付状态：" + esc(data["delivery_state"]), "", "## 本轮保留结论", "",
        esc(data["conclusion"] or "未形成有效模型结论"), "", esc(data["closing_note"]),
        "", "## 比较与案件影响", "", "变化类型：" + esc(data["change_kind"]),
        esc(data["change_summary"] or ("首次调查。" if frozen.get("state") == "initial" else "无指定比较基线。")),
        esc(data["case_impact"]["summary"] or "案件影响未确认。")]
    if frozen.get("previous_run_id"):
        lines.append("直接前轮：" + esc(frozen["previous_run_id"]))
    if frozen.get("reason_code"):
        lines.append("前轮不可比原因：" + esc(frozen["reason_code"]))
    if data.get("closing_state") == "saved":
        lines += ["", ("本地执行已结束，远端调用结果仍未知；保留内容不可采用或用于结论比较。"
            if data.get("local_execution_state") == "ended" else
            "系统交接已保存；原调用仍未结算，不代表调查执行已结束。")]
    lines += ["", "不能推广："] + ["- " + esc(s) for s in data["case_impact"]["cannot_generalize"]]
    lines += ["", "有依据的影响："] + ["- " + esc(s) for s in data["case_impact"]["supported_changes"]]
    lines += ["", "后续工作："] + ["- " + esc(s) for s in data["case_impact"]["next_steps"]]
    if data.get("closing_state") == "saved" and "previous_run_id" in report["comparison"]:
        lines += ["", "本轮中断，未比较成员范围。"]
    else:
        lines += ["", "比较范围变化：", "新增成员：" + esc(", ".join(report["comparison"]["added_alert_ids"]) or "无"),
            "移出成员：" + esc(", ".join(report["comparison"]["removed_alert_ids"]) or "无")]
    if chain := report.get("attack_chain"):
        lines += ["", "## 攻击链路", "",
                  f"原版记录 {chain['observations']} 项活动、{chain['signals']} 条告警线索。"]
        kinds = {"authentication": "认证", "network": "网络", "process": "进程", "activity": "其他"}
        sources = {"alert_material": "告警材料", "query_row": "调查查询记录"}
        for row in chain.get("highlights", []):
            basis = "、".join(sources[key] for key in row["sources"])
            lines.append(f"- 第 {row['ordinal']} 项 · {esc(row['at'])} · {kinds[row['kind']]}活动"
                         f"（{basis}，{row['evidence_count']} 条依据）")
        if chain.get("undated_or_conflicting"):
            lines.append(f"另有 {chain['undated_or_conflicting']} 项时间不明或字段冲突，未列入时间摘要。")
        counts = chain.get("relation_counts", {})
        connections = "、".join(f"{title} {counts[key]} 项" for key, title in
                               (("same_session", "同一会话"), ("parent_process", "父子进程")) if counts.get(key))
        if chain["candidates"]:
            lines.append("待核实的联系有" + (connections or f"{chain['candidates']} 项") + "。")
        else:
            lines.append("本轮缺少可核实的跨记录联系。")
        lines += ["仅凭这些记录无法确认攻击入口、传播路径和影响范围。", "链路原版 " + esc(chain["version_id"])]
    lines += ["", "## 成员覆盖", ""]
    for member in data["members"]:
        lines += ["- " + esc(member["alert_id"]) + "：" + esc(member["assessment_state"]) +
            "；纳入结论=" + str(member["conclusion_covered"]), "  " + esc(member["assessment"] or "无最终逐成员判断"),
            "  " + esc(member["limitations"] or "未记录限制说明")]
    for label, key, text_key in [("发现", "findings", "statement"), ("问题", "questions", "answer"),
            ("建议（未执行）", "recommendations", "reason")]:
        lines += ["", "## " + label, ""]
        for item in data[key]:
            lines += ["- " + esc(item["id"]) + "：" + esc(item[text_key] or "未记录")]
            for role in ("support", "counterevidence", "evidence_refs", "source_refs"):
                if item.get(role):
                    lines += ["  " + role + "：" + esc("; ".join(r["id"] + (r["source_path"] or "") for r in item[role]))]
            lines += ["  " + esc(s) for s in item["limitations"]]
    visible = report["delivery"] or (report.get("retained_output") or {}).get("fields")
    if visible:
        lines += ["", "结论限制："] + ["- " + esc(s) for s in (visible.get("conclusion") or {}).get("limitations", [])]
        lines += ["", "## 领域与矛盾", ""]
        for domain in visible.get("analysis", {}).get("domains", []):
            lines += ["- " + esc(domain["name"] + ": " + domain["applicability"] + "；" + domain["reason"])]
        for conflict in visible.get("analysis", {}).get("conflicts", []):
            lines += ["- " + esc(conflict["id"] + ": " + conflict["state"] + "；" + conflict["explanation"])]
    if report.get("validation_review"):
        lines += ["", "## 引用校验", "", "无效主张已排除，原答保留在模型响应工件中。"]
        for item in report["validation_review"]["diagnostics"]:
            lines += ["- " + esc(".".join(map(str, item["path"])) + "：" + item["code"])]
    if report.get("citation_review"):
        has_explanation_gaps = any(item.get("category") == "explanation_completeness"
                                  for item in report["citation_review"]["issues"])
        title = "分析与引用质量记录" if has_explanation_gaps else "引用质量记录"
        note = ("原结论与原判定保留；限制说明缺失及引用等问题单独记录，采用不代表质量通过。"
                if has_explanation_gaps else "原结论与原判定保留；引用诊断不证明正文正确，采用不代表质量通过。")
        lines += ["", "## " + title, "", note]
        lines += ["- " + esc(item["path"] + "：" + item["code"]) for item in report["citation_review"]["issues"]]
    lines += ["", "## 执行用量", "", "模型调用：" + str(report["execution"]["model_calls"]),
        "Tool调用：" + str(report["execution"]["tool_calls"]), "Token总量：" + (
            str(report["execution"]["total_tokens"]) if report["execution"]["total_tokens"] is not None else "未知")]
    lines += ["", "## 来源与限制", "", "图工件：" + esc(data["graph_artifact_id"] or "未生成"),
        "比较结果：" + esc(report["comparison"]["result_id"] or "无"),
        "来源别名对应本次模型实际可见字段；派生图与旧分析不作为独立证据。"]
    for sid, source in report["source_map"].items():
        ref = source["ref"]
        lines += ["- " + esc(sid) + "：" + esc(ref["type"] + "/" + ref["id"]) + " " +
            esc(ref["source_path"] or "") + "（" + esc(ref["role"]) + "）"]
    lines += ["- " + esc(item) for item in report["limitations"]]
    return "\n".join(lines) + "\n"
