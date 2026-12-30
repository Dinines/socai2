"""One missing-core request in a claimed C6. The first response always remains independently signed."""
from copy import deepcopy

from . import business_verdict
from . import case_c6_delivery as delivery
from .analysis_review import decode
from .baseline_analysis_contract import AnalysisRejected
from .baseline_context import reference
from .baseline_execution_schema import compact_execution_wire
from .baseline_model_view import blocked
from .baseline_store import encoded
from .case_c3_completion_flow import originals_for, request_dispatched
from .case_c3_delivery import merge_review
from .case_followup_input import final_statement_guide
from .case_followup_output import statement_protocol, uses_final_statements
from .case_output_adapter import model_questions
from .citation_quality import new_review
from .runtime_policy import draft_limit

VERSION = "socai2.c6-core-completion.v1"
GUIDE = (
    "本次只回答本轮整案收尾仍缺的核心项。按末条消息列出的成员、原题和字段各答一次。"
    "前次已确认接收的单元属于前序判断，不能作为独立证据，不得替换或重复输出。"
    "成员写本轮观察、依据和限制，原题按命题核对支持、反向依据及缺口。"
    "如需总判断，范围须覆盖冻结全案，证据不足时保留待核，不能虚构已分析。"
    "仅引用本次材料中对应范围的编号，查询回执、既有判断和参考不能证明行为。"
    "不追加补查或建议。只返回本次结构要求的完整 JSON。"
)


def scope_conflict(review):
    """A new call cannot fix a claim already grounded outside this frozen scope."""
    return (any(r["unresolved_ids"] for r in review["references"])
            or any(i["code"] in {"source_member_mismatch", "unseen_member_marked_analyzed",
                    "execution_receipt_not_conclusion_evidence", "delivery_source_not_visible_or_duplicate",
                    "delivery_source_coverage_missing", "member_source_coverage_missing"}
                   for i in review["issues"]))


def targets(prepared, context):
    """A closed, conflicting unit is never reclassified as an absent field."""
    initial = prepared.get("c6_delivery")
    if (not initial or prepared.get("case_group_result") or prepared.get("section_completion")
            or prepared.get("transport_stage_delivery") or prepared.get("received_finish_reason") not in {"stop", "length"}
            or initial["use"]["adoption_eligible"] or initial["invalid_units"] or not initial["retained_units"]
            or "json_incomplete" not in initial["parse"]["reasons"] or scope_conflict(initial["quality"])):
        return None
    fields = initial["retained_output"]["fields"]
    prior = fields.get("analysis", {})
    seen = {m["alert_id"] for m in prior.get("members", [])}
    if any(m["state"] == "not_analyzed" for m in prior.get("members", [])):
        return None
    if "conclusion" in fields:
        scope = fields["conclusion"]["alert_ids"]
        if len(scope) != len(context.alerts) or set(scope) != set(context.alerts) or seen == set(context.alerts):
            return None
    boundary = prepared["case_boundary"]
    questions = {q["id"] for q in prior.get("questions", [])}
    return {"members": [boundary["member_aliases"][a] for a in context.alerts if a not in seen],
            "questions": [q for q in model_questions(context, boundary) if q not in questions],
            "conclusion": "conclusion" not in fields,
            "business_verdict": business_verdict.enabled(prepared) and "business_verdict" not in fields}


def core_format(fmt, missing):
    """Narrow only the target identities. Other uses of AlertId still refer to the entire Case."""
    result = deepcopy(fmt)
    result["json_schema"]["name"] = "CaseMissingCore"
    schema = result["json_schema"]["schema"]
    defs = schema["$defs"]
    analysis = defs["Analysis"]
    selected = {}
    for field, name, identity in (("members", "Member", "alert_id"), ("questions", "Answer", "id")):
        ids = missing[field]
        if not ids:
            continue
        obj = analysis["properties"][field]
        while "$ref" in obj:
            obj = defs[obj["$ref"].split("/")[-1]]
        if "maxItems" in obj and len(ids) > obj["maxItems"]:
            raise AnalysisRejected("c6_supplement_section_exceeds_contract")
        selected[field] = {**obj, "minItems": len(ids), "maxItems": len(ids)}
        for variant in defs[name].get("anyOf", [defs[name]]):
            variant["properties"][identity] = {"type": "string", "enum": ids}
    analysis.update(properties=selected, required=list(selected))
    keep = (["analysis"] if selected else []) + [k for k in ("conclusion", "business_verdict") if missing[k]]
    schema.update(properties={k: schema["properties"][k] for k in keep}, required=keep)
    return result


def prepare(prepared, request, plan):
    """Use the exact business messages actually sent, including any previous capacity exclusions."""
    statement_protocol(prepared, request.get("case_boundary") or {})
    body = request["body"]
    messages = body.get("messages", body.get("input"))
    if (not messages or messages[0].get("role") != "system" or not messages[1:]
            or request["source_map"] != prepared["source_map"]):
        raise AnalysisRejected("c6_supplement_frozen_input_unavailable")
    from .case_history_view import completion_messages
    messages = completion_messages(request, messages, "C6")
    prior = [u["value"] for u in prepared["c6_delivery"]["retained_units"]
             if u["path"].startswith(("$.analysis.members[", "$.analysis.questions[")) or u["path"] == "$.conclusion"]
    if "business_verdict" in prepared["c6_delivery"]["retained_output"]["fields"]:
        prior.append({"business_verdict": prepared["c6_delivery"]["retained_output"]["fields"]["business_verdict"]})
    guide = GUIDE
    if uses_final_statements(prepared):
        guide += "\n" + final_statement_guide(prepared["case_boundary"])
    if plan["missing"]["business_verdict"]:
        guide += "\n" + business_verdict.CASE_RULE
    prompt = [{"role": "system", "content": guide}, *deepcopy(messages[1:]), {"role": "user", "content":
        encoded({"prior_analysis": prior, "requested": plan["missing"]}).decode()}]
    if len(encoded(prompt)) > draft_limit() or any(blocked(m["content"]) for m in prompt):
        raise AnalysisRejected("c6_supplement_input_contract_or_size")
    fields = ("source_map", "binding_map", "omissions", "case_boundary", "followup_boundary", "tool_presentation",
              "input_view_id", "unoffered_bindings")
    extra = {k: deepcopy(request[k]) for k in fields if k in request}
    extra.update(ready=True, messages=prompt, coverage=prepared["coverage"], citation_review=new_review(),
        section_completion=dict(plan), input_artifact_ids=[*request["input_artifact_ids"],
        plan["initial_response_artifact_id"], plan["initial_receipt_id"], plan["plan_artifact_id"]])
    extra["case_boundary"].pop("case_history", None)
    # The optional predecessor was already selected or dropped on first admission.
    # It must not be cut out of the frozen business messages during a second count.
    if "predecessor_reference" in extra["case_boundary"]:
        extra["section_completion"]["frozen_predecessor_reference"] = extra["case_boundary"].pop("predecessor_reference")
    if business_verdict.enabled(prepared):
        extra["business_verdict_version"] = business_verdict.VERSION
    return extra


def combine(first, supplement, missing, context, sources):
    """Only validated units are joined. Neither response text is re-encoded or concatenated."""
    result = deepcopy(first)
    fields = result["retained_output"]["fields"]
    addition = supplement["retained_output"]["fields"]
    for key in ("members", "questions"):
        if missing[key]:
            fields.setdefault("analysis", {}).setdefault(key, []).extend(addition["analysis"][key])
    for key in ("conclusion", "business_verdict"):
        if missing[key]:
            fields[key] = addition[key]
    if (not delivery.core_qualified(fields, context)
            or len(fields["conclusion"]["alert_ids"]) != len(context.alerts)):
        raise AnalysisRejected("c6_supplement_incomplete_scope")
    if not delivery.verdict_qualified(fields, sources):
        raise AnalysisRejected("business_verdict_needs_observation")
    # Different originals can use the same array index. Keep their immutable value spans separate.
    for unit in deepcopy(supplement["retained_units"]):
        unit["path"] = "$.supplement" + unit["path"][1:]
        for issue in unit["quality_issues"]:
            issue["path"] = "$.supplement" + issue["path"][1:]
        result["retained_units"].append(unit)
    review = deepcopy(supplement["quality"])
    for key in ("issues", "references", "processing"):
        for entry in review[key]:
            entry["path"] = "$.supplement" + entry["path"][1:]
    merge_review(result["quality"], review)
    filled = {"$.analysis." + key if key in {"members", "questions"} else "$." + key
              for key, needed in missing.items() if needed}
    result["missing_units"] = [gap for gap in result["missing_units"]
        if gap["path"] not in filled or gap["reason_code"] == "json_incomplete"]
    result["delivery"] = {"state": "partial", "reasons": ["initial_response_incomplete_core_supplemented"]}
    result["use"].update(material_paths=[u["path"] for u in result["retained_units"]], conclusion_available=True,
        adoption_eligible=True, comparison_eligible=True,
        reasons=["qualification_only_existing_adoption_and_comparison_guards_still_apply"])
    return result


def parser(extra, first, context, comparison):
    def parse(content):
        if extra["received_finish_reason"] != "stop":
            raise AnalysisRejected("c6_supplement_not_complete")
        missing = extra["section_completion"]["missing"]
        raw = decode(content)
        root = {k for k in ("conclusion", "business_verdict") if missing[k]}
        sections = {k for k in ("members", "questions") if missing[k]}
        if sections:
            root.add("analysis")
        analysis = raw.get("analysis", {})
        if set(raw) != root or not isinstance(analysis, dict) or set(analysis) != sections:
            raise AnalysisRejected("c6_supplement_unrequested_or_missing_field")
        for key in sections:
            field = "alert_id" if key == "members" else "id"
            rows = analysis[key]
            if (not isinstance(rows, list) or len(rows) != len(missing[key])
                    or not all(isinstance(r, dict) and isinstance(r.get(field), str) for r in rows)
                    or {r[field] for r in rows} != set(missing[key])):
                raise AnalysisRejected("c6_supplement_identity_mismatch")
        review = extra["citation_review"]
        delta = delivery.receive(content, extra, context, comparison, review["original_response_artifact_id"],
            original_content_path=extra["original_content_path"], core_only=True)
        merge_review(review, delta["quality"])
        if delta["parse"]["state"] != "complete_json" or delta["invalid_units"] or scope_conflict(review):
            raise AnalysisRejected("c6_supplement_invalid_unit")
        extra["c6_delivery"] = combine(first, delta, missing, context, extra["source_map"])
        # This response's derived hash and citation history must cover only its own units.
        return delivery.admitted_value(delta, extra)
    return parse


def metered(step):
    return (step and step["state"] == "completed" and (step.get("usage") or {}).get("usage_state") == "reported"
            and not (step.get("error") or {}).get("usage_issue"))


async def complete_core(owner, tenant, case_id, run_id, stage_id, prepared, context, comparison, gateway,
                        fmt, initial, model_id, response_id):
    missing = targets(prepared, context)
    if not missing:
        return initial
    args = (tenant, case_id, run_id)
    first, originals, request = await originals_for(owner.service, owner, *args, model_id, response_id)
    plan = {"version": VERSION, "purpose": "complete_missing_case_core", "attempt": 1, "missing": missing,
            "initial_response_artifact_id": str(response_id),
            "initial_receipt_id": prepared["stage_delivery"]["artifact_id"]}
    record = prepared["c6_core_completion"] = {**plan, "state": "not_sent", "request_dispatched": False}
    async with owner.service.transaction(tenant) as store:
        run = await owner.locked(store, case_id, run_id)
        steps, _, _, _, unknown = await owner.budget_state(store, run, "C6")
        if (unknown or not metered(first) or any(s["state"] == "unknown" for s in steps)
                or any(s["kind"] == "model" and s["state"] not in {"planned", "skipped"} and not s.get("not_executed")
                       and (s.get("usage") or {}).get("usage_state") != "reported" for s in steps)
                or sum(s["kind"] == "model" and s.get("stage_code") == "C6" for s in steps) != 1):
            record["reason"] = "c6_supplement_unverified_initial_execution"
            return initial
        plan_id = await owner.save(store, run, stage_id, {"schema_version": owner.schema,
            "type": "c6_core_completion_plan", **plan}, "source_snapshot", [
            reference("artifact", identity, "execution_receipt") for identity in (response_id, plan["initial_receipt_id"])])
    record["plan_artifact_id"] = plan["plan_artifact_id"] = str(plan_id)
    original = originals[str(first["input_artifact_id"])]

    def wire(body):
        if (gateway.provider != original["provider"] or gateway.model != original["model"]
                or getattr(gateway, "schema_profile", "standard") != original["schema_profile"]):
            raise AnalysisRejected("c6_supplement_route_changed")
        return compact_execution_wire(body, reachable_only=True)

    try:
        extra = prepare(prepared, request, plan)
        value, reason, second_id, response = await owner.call(*args, stage_id, "C6", extra, gateway,
            parser(extra, prepared["c6_delivery"], context, comparison),
            output_format=core_format(fmt, missing), wire_transform=wire, allow_correction=False)
    except AnalysisRejected as exc:
        record["reason"] = str(exc)
        return initial
    if not second_id:
        record["reason"] = reason
        return initial
    second, more, _ = await originals_for(owner.service, owner, *args, second_id, response)
    accepted = bool(value and not reason and metered(second))
    if not accepted:
        extra.pop("c6_delivery", None)
        reason = reason or "c6_supplement_usage_unknown_or_invalid"
    receipt = await delivery.save_receipt(owner, *args, extra, context, comparison, second_id,
        response, reason, initial_receipt=plan["initial_receipt_id"] if accepted else None)
    state = "unknown" if second["state"] == "unknown" else "rejected"
    record.update(state="accepted" if accepted else state, reason=reason, request_dispatched=request_dispatched(second, more),
        response_artifact_id=str(response), receipt_id=receipt["artifact_id"])
    if not accepted:
        return initial
    received = extra["c6_delivery"]
    prepared.update(c6_delivery=received, stage_delivery=receipt)
    # First and second response digests belong to the signed calls, not to the joined view.
    prepared["citation_review"] = {**received["quality"], "stage_delivery_artifact_id": receipt["artifact_id"]}
    return delivery.admitted_value(received, prepared)
