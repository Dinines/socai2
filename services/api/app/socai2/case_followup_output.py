"""Restore program-owned fields before the unchanged Deep/C6 validators."""
import copy
import json
import re
from typing import Literal

from pydantic import TypeAdapter, ValidationError

from . import baseline_analysis_contract as analysis
from . import baseline_deep_contract as deep
from . import baseline_delivery_contract as delivery
from . import business_verdict
from . import case_program_output as program
from .analysis_review import Review, decode
from .baseline_context import statement_support_binding
from .case_citation_feedback import feedback
from .case_citation_quality import check_statement_query_fields, normalized
from .case_finding_schema import constrain_findings, validate_conflicts
from .case_statement_projection import StatementProjection
from .citation_quality import VERSION as CITATION_VERSION
from .citation_quality import record_references
from .evidence_qualification import is_direct
from .knowledge_config import business_question_scopes
from .knowledge_model_input import recorded_citation_scopes
from .structured_output import response_format

SENTENCE_BREAK = re.compile(
    r"[\r\n]|[。！？]+[”’」』]*\s*[^。！？…\s”’」』]|[.!?][”’\"]*\s+(?=[A-Za-z0-9\u3400-\u9fff])"
)


class FinalStatement(deep.Statement):
    state: Literal["supported", "unresolved"]


def statement_protocol(prepared, owner=None):
    """Match the selected rule to its frozen owner before admitting any units."""
    try:
        binding = statement_support_binding(prepared["case_boundary"])
        if owner is None or binding == statement_support_binding(owner):
            return binding
    except ValueError:
        pass
    raise analysis.AnalysisRejected("c6_statement_support_version_mismatch")


def uses_final_statements(prepared):
    return prepared.get("case_boundary", {}).get("final_answer_format") == "statements_v1"


def final_statement_schema(schema):
    defs = schema["$defs"]

    def array(item):
        while "$ref" in item:
            item = defs[item["$ref"].split("/")[-1]]
        return {**copy.deepcopy(item), "uniqueItems": True}

    def parent_branch(obj, removed, states, items):
        # The provider compiles each branch independently. Keep all original
        # fields, scopes and limits together with the permitted statement types.
        props = {k: v for k, v in obj["properties"].items() if k not in removed and k != "limitations"}
        props["state"] = {**props["state"], "enum": states}
        props["statements"] = {"type": "array", "minItems": 1, "items": items}
        props["limitations"] = obj["properties"]["limitations"]
        return {**obj, "properties": props, "required": list(props)}

    all_sources = array(defs["Answer"]["properties"]["evidence_ids"])
    evidence = array(defs["Conclusion"]["properties"]["support_ids"])
    text = defs["Conclusion"]["properties"]["text"]
    # A query status can explain a pending question. It cannot establish a judgment or count as counterevidence.
    for name, state, support in (("Supported", "supported", {**evidence, "minItems": 1}),
                                 ("PendingQuestion", "unresolved", all_sources),
                                 ("PendingConclusion", "unresolved", evidence)):
        if state == "supported" and evidence.get("maxItems") == 0:
            continue
        props = {"state": {"type": "string", "enum": [state]}, "support_ids": support, "counter_ids": evidence, "text": text}
        defs["C6" + name] = {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}
    for name, removed, pending, parent in (("Answer", ("answer", "evidence_ids"), "PendingQuestion", "unresolved"),
                                           ("Conclusion", ("text", "support_ids"), "PendingConclusion", "uncertain")):
        obj = defs[name]
        unresolved = {"$ref": "#/$defs/C6" + pending}
        if "C6Supported" not in defs:
            defs[name] = parent_branch(obj, removed, [parent], unresolved)
            continue
        supported = {"$ref": "#/$defs/C6Supported"}
        resolved = [state for state in obj["properties"]["state"]["enum"] if state != parent]
        defs[name] = {"anyOf": [
            parent_branch(obj, removed, resolved, supported),
            parent_branch(obj, removed, [parent], {"anyOf": [supported, unresolved]}),
        ]}


def single_sentence_stream_format(output_format):
    """Narrow only C6 statement text. The original response parser remains authoritative."""
    result = copy.deepcopy(output_format)
    definitions = result["json_schema"]["schema"].get("$defs", {})
    for key in ("C6Supported", "C6PendingQuestion", "C6PendingConclusion"):
        if key not in definitions:
            continue
        props = definitions[key]["properties"]
        text = props["text"]
        if "$ref" in text:
            text = definitions[text["$ref"].removeprefix("#/$defs/")]
        # The shared CompactString also covers paragraphs. Keep periods in
        # addresses, numbers and DNS names. English sentence breaks stay local.
        props["text"] = {**text, "pattern": r"^[^。！？\r\n]+[。！？… ”’」』]*$"}
    return result


def _check_support(item, sources):
    # Reverse citations and valid siblings can never establish this sentence.
    if item.state == "supported" and not any(is_direct(sources[sid]) for sid in item.support_ids):
        raise analysis.AnalysisRejected("c6_statement_needs_support")


def _check_statement_scope(raw, prepared, statements, review, conclusion, repeated):
    """Both directions keep their frozen owners even when only support is projected."""
    boundary = prepared["case_boundary"]
    if repeated and (not uses_final_statements(prepared) or boundary.get("stage") != "C6"
            or not isinstance(review, dict) or review.get("policy") != CITATION_VERSION
            or review.get("state") not in ("not_checked", "checked", "issues_recorded")
            or not all(isinstance(review.get(k), list) for k in ("issues", "processing", "references"))):
        raise analysis.AnalysisRejected("c6_statement_duplicate_source")
    aliases = boundary["member_aliases"]
    members = set(boundary.get("question_members", {}).get(raw.get("id"), aliases))
    if conclusion:
        declared = raw.get("alert_ids")
        if not isinstance(declared, list):
            raise analysis.AnalysisRejected("c6_statement_scope_invalid")
        members = {aid for aid, alias in aliases.items() if alias in declared}
        if len(members) != len(declared):
            raise analysis.AnalysisRejected("c6_statement_scope_invalid")
    sources = prepared["source_map"]
    for item in statements:
        for sid in item.support_ids + item.counter_ids:
            source = sources[sid]
            original = set((source.get("original_scope") or {}).get("alert_ids", ()))
            if not set(source["alert_ids"]) <= members or not original <= members:
                raise analysis.AnalysisRejected("c6_statement_scope_invalid")
        _check_support(item, sources)


def restore_statement_unit(raw, prepared, path, review, *, conclusion=False):
    """Verify sentence selections before projecting the existing Result fields. Never edit the signed unit."""
    if not conclusion and isinstance(raw, dict) and raw.get("id") == "coverage" and program.enabled(prepared["case_boundary"]):
        raise analysis.AnalysisRejected("coverage_question_is_program_owned")
    text_key = "text" if conclusion else "answer"
    refs_key = "support_ids" if conclusion else "evidence_ids"
    if (not isinstance(raw, dict) or text_key in raw or refs_key in raw
            or not isinstance(raw.get("statements"), list) or not raw["statements"]):
        raise analysis.AnalysisRejected("c6_statement_format_required")
    try:
        statements = TypeAdapter(list[FinalStatement]).validate_python(raw["statements"])
    except ValidationError as exc:
        raise analysis.AnalysisRejected("c6_statement_shape_invalid") from exc
    sources = prepared["source_map"]
    references, pending = [], []
    support, counter = set(), set()
    repeated = False
    for item in statements:
        if not item.text.strip() or SENTENCE_BREAK.search(item.text.strip()):
            raise analysis.AnalysisRejected("c6_statement_needs_one_sentence")
        supported = item.state == "supported"
        if supported and not item.support_ids:
            raise analysis.AnalysisRejected("c6_statement_needs_support")
        support.update(item.support_ids)
        counter.update(item.counter_ids)
        if support & counter:
            raise analysis.AnalysisRejected("c6_statement_conflicting_directions")
        for direction, chosen in (("support_ids", item.support_ids), ("counter_ids", item.counter_ids)):
            repeated |= len(chosen) != len(set(chosen))
            if any(sid not in sources for sid in chosen):
                raise analysis.AnalysisRejected("c6_statement_source_not_visible")
            if (supported or conclusion or direction == "counter_ids") and any(
                    sources[sid]["ref"]["role"] == "execution_receipt" for sid in chosen):
                raise analysis.AnalysisRejected("c6_statement_receipt_is_not_evidence")
        if not supported:
            pending.append(item.text)
    if pending and raw.get("state") != ("uncertain" if conclusion else "unresolved"):
        raise analysis.AnalysisRejected("c6_pending_statement_requires_pending_parent")
    strict_support = statement_protocol(prepared)
    if repeated or strict_support:
        _check_statement_scope(raw, prepared, statements, review, conclusion, repeated)
    for index, item in enumerate(statements):
        at = f"{path}.statements[{index}]"
        supported = item.state == "supported"
        for direction, chosen in (("support_ids", item.support_ids), ("counter_ids", item.counter_ids)):
            record_references(review, chosen, sources, f"{at}.{direction}",
                              required=supported and direction == "support_ids")
            if len(chosen) != len(set(chosen)):
                chosen = normalized({direction: chosen}, review, at)[direction]
            if not conclusion or direction == "support_ids":
                references.extend(chosen)
        if supported:
            check_statement_query_fields(review, prepared, at, item.text, set(item.support_ids) | set(item.counter_ids))
    derived = {k: v for k, v in raw.items() if k != "statements"}
    if pending and derived.get("limitations") == []:
        derived["limitations"] = list(dict.fromkeys(pending))
    return {**derived, text_key: "\n".join(s.text for s in statements), refs_key: list(dict.fromkeys(references))}


def statement_question(raw, prepared, path, review):
    projection = StatementProjection()
    checked = projection.restore(raw, prepared, path, review)
    return analysis.Answer.model_validate(checked, context=projection)


def deep_format(prepared):
    # Query status stays visible in the input; it cannot substantiate a Deep
    # answer. Match deep.parse's existing role check at generation time too.
    evidence = {sid: source for sid, source in prepared["source_map"].items()
                if source["ref"]["role"] != "execution_receipt"}
    statements = deep.uses_statements(prepared)
    fmt = response_format(deep.StatementDecision if statements else deep.Decision, evidence, bindings=prepared["binding_map"])
    schema = fmt["json_schema"]["schema"]
    schema["properties"].pop("question_id")
    schema["required"].remove("question_id")
    # Mirror the receiver's cross-field contract. A handoff still carries an
    # unresolved answer describing the gap; null is reserved for a query.
    def expanded(node):
        while "$ref" in node:
            node = schema["$defs"][node["$ref"].removeprefix("#/$defs/")]
        return copy.deepcopy(node)

    def answer_variant(state):
        value = copy.deepcopy(schema["$defs"]["StatementAnswer" if statements else "Answer"])
        value["properties"]["state"] = {"type": "string", "enum": [state]}
        props = value["properties"]
        if statements and state == "supported":
            items = expanded(props["statements"])
            statement = expanded(items["items"])
            items["items"] = statement
            props["statements"] = items
            props = statement["properties"]
        key = "limitations" if state == "unresolved" else "support_ids"
        props[key] = {**expanded(props[key]), "minItems": 1}
        return value

    def variant(action, answer, binding):
        # The configured provider compiles branches separately. Include every
        # required field/limit in each branch, not just discriminating fields.
        props = copy.deepcopy(schema["properties"])
        props.update(action={"type": "string", "enum": [action]}, answer=answer, binding_id=binding)
        return {"type": "object", "properties": props, "required": list(schema["required"]), "additionalProperties": False}

    unresolved = answer_variant("unresolved")
    answers = [unresolved, answer_variant("supported")] if evidence else [unresolved]
    variants = [variant("answer", {"anyOf": answers}, {"type": "null"}),
                variant("handoff", unresolved, {"type": "null"})]
    if prepared["binding_map"]:
        variants.append(variant("query", {"type": "null"}, {"$ref": "#/$defs/BindingId"}))
    schema["anyOf"] = variants
    return fmt


def parse_deep(content, prepared, *, citation_review=None):
    value = decode(content)
    if set(value) != {"action", "binding_id", "reason", "answer"}:
        raise analysis.AnalysisRejected("deep_boundary_shape_invalid")
    qid = prepared["case_boundary"]["question_id"]
    return deep.parse(json.dumps({"question_id": qid, **value}, ensure_ascii=False),
        prepared["source_map"], prepared["binding_map"], qid, citation_review=citation_review,
        statements=deep.uses_statements(prepared),
        members=set(prepared["case_boundary"].get("question_members", {}).get(
            prepared["case_boundary"]["question_id"], ())))


def fixed_comparison(comparison):
    return comparison["state"] == "initial" and comparison["result_id"] is None


def restored_comparison(prepared, comparison):
    frozen = prepared["case_boundary"].get("fixed_comparison")
    initial = fixed_comparison(comparison)
    if frozen is None:
        # Preserve the contract of previously frozen requests.
        return {"kind": "initial", "summary": None, "support_ids": []} if initial else None
    value = frozen.get("value", {})
    if (frozen.get("version") != "socai2.case-fixed-comparison.v1"
            or frozen.get("selection") != {key: comparison[key] for key in ("state", "result_id")}
            or delivery.comparable_source_ids(prepared["source_map"], comparison)
            or set(value) != {"kind", "summary", "support_ids"}
            or value["kind"] != ("initial" if initial else "not_comparable") or value["support_ids"] != []
            or (value["summary"] is not None if initial else
                not isinstance(value["summary"], str) or not value["summary"].strip())):
        raise analysis.AnalysisRejected("fixed_comparison_boundary_invalid")
    return copy.deepcopy(value)


def final_format(prepared, context, comparison):
    statement_protocol(prepared, context)
    boundary = prepared["case_boundary"]
    fmt = response_format(delivery.Delivery, prepared["source_map"],
        members=[boundary["member_aliases"][aid] for aid in context.alerts],
        questions=[q.id for q in context.questions], objects=[boundary["object_aliases"][key] for key in context.scope.object_keys])
    schema = fmt["json_schema"]["schema"]
    # Only these final-delivery slots reject receipts. Analysis can still cite
    # query coverage. Copy a compacted array instead of changing its shared def.
    evidence = [sid for sid, source in prepared["source_map"].items()
                if source["ref"]["role"] != "execution_receipt"]
    if evidence:
        schema["$defs"]["EvidenceSourceId"] = {"type": "string", "enum": sorted(evidence)}
    for name, field in (("Conclusion", "support_ids"), ("Comparison", "support_ids"),
                        ("Impact", "support_ids"), ("Recommendation", "source_ids")):
        props = schema["$defs"][name]["properties"]
        array = props[field]
        while "$ref" in array:
            array = schema["$defs"][array["$ref"].removeprefix("#/$defs/")]
        array = copy.deepcopy(array)
        if evidence:
            array["items"] = {"$ref": "#/$defs/EvidenceSourceId"}
        else:
            array["maxItems"] = 0
        props[field] = array
    recommendation = schema["$defs"]["Recommendation"]
    recommendation["properties"].pop("id")
    recommendation["required"].remove("id")
    if restored_comparison(prepared, comparison) is not None:
        schema["properties"].pop("comparison")
        schema["required"].remove("comparison")
    elif not delivery.comparable_source_ids(prepared["source_map"], comparison):
        props = schema["$defs"]["Comparison"]["properties"]
        props["kind"] = {"type": "string", "enum": ["not_comparable"]}
        props["summary"] = copy.deepcopy(next(item for item in props["summary"]["anyOf"]
                                             if item.get("type") != "null"))
    if program.enabled(boundary):
        schema["$defs"]["Answer"]["properties"]["id"] = {"type": "string", "enum": [q.id for q in context.questions if q.id != "coverage"]}
        questions = schema["$defs"]["Analysis"]["properties"]["questions"]
        while "$ref" in questions:
            questions = schema["$defs"][questions["$ref"].removeprefix("#/$defs/")]
        schema["$defs"]["Analysis"]["properties"]["questions"] = {**copy.deepcopy(questions),
            "minItems": len(context.questions) - 1, "maxItems": len(context.questions) - 1}
    from .severity_opinion import extend_schema
    if uses_final_statements(prepared):
        final_statement_schema(schema)
    extend_schema(schema, prepared)
    business_verdict.extend_schema(schema, prepared)
    fmt["json_schema"]["name"] += "_statements_v1" if uses_final_statements(prepared) else "_verdict_v1"
    return constrain_findings(delivery.constrain_recommendations(fmt), prepared["source_map"], context.alerts,
                              program_owned=program.enabled(boundary))


def restore_statement_sections(value, prepared, review, *, projection=None):
    if uses_final_statements(prepared):
        restore = projection.restore if projection is not None else restore_statement_unit
        root = value["analysis"]
        root["questions"] = [restore(row, prepared, f"$.analysis.questions[{i}]", review)
                             for i, row in enumerate(root["questions"])]
        value["conclusion"] = restore(value["conclusion"], prepared, "$.conclusion", review, conclusion=True)


def restore_final(content, prepared, comparison, *, citation_review=None, projection=None):
    value = decode(content)
    if projection is None and uses_final_statements(prepared):
        projection = StatementProjection()
    from .severity_opinion import enabled
    if enabled(prepared):
        # Admitted independently; the historical analysis validator is unchanged.
        value.pop("severity_opinion", None)
    if business_verdict.enabled(prepared):
        value.pop(business_verdict.FIELD, None)
    boundary = prepared["case_boundary"]
    members = {v: k for k, v in boundary["member_aliases"].items()}
    objects = {v: k for k, v in boundary["object_aliases"].items()}
    try:
        # Validate the original arrays before any general citation deduplication.
        restore_statement_sections(value, prepared, citation_review, projection=projection)
        value = normalized(value, citation_review)
        root = value["analysis"]
        program.restore_observed(root, boundary, citation_review=citation_review, path="$.analysis")
        program.restore_coverage(root, boundary)
        for row in root["members"]:
            row["alert_id"] = members[row["alert_id"]]
        for key in ("findings", "domains", "followups"):
            for row in root[key]:
                row["alert_ids"] = [members[aid] for aid in row["alert_ids"]]
                if key == "followups":
                    row["object_keys"] = [objects[key] for key in row["object_keys"]]
        for key in ("conclusion", "impact"):
            value[key]["alert_ids"] = [members[aid] for aid in value[key]["alert_ids"]]
        for i, row in enumerate(value["recommendations"], 1):
            if "id" in row:
                raise KeyError("model_must_not_supply_recommendation_id")
            row["id"] = "R" + str(i)
            row["object_keys"] = [objects[key] for key in row["object_keys"]]
        comparison_value = restored_comparison(prepared, comparison)
        if comparison_value is not None:
            if "comparison" in value:
                raise KeyError("model_must_not_supply_fixed_comparison")
            value["comparison"] = comparison_value
        delivery.Delivery.model_validate(value, context=projection)
    except (KeyError, TypeError, ValidationError) as exc:
        raise analysis.AnalysisRejected("final_boundary_shape_or_alias_invalid") from exc
    return json.dumps(value, ensure_ascii=False)


def question_citation_check(prepared, context):
    scopes = recorded_citation_scopes(prepared)
    if not scopes:
        return None
    questions = business_question_scopes(context.questions)

    def check(item):
        if isinstance(item, analysis.Answer):
            qid, refs, targets = item.id, item.evidence_ids, None
        elif isinstance(item, analysis.Followup):
            qid, refs, targets = item.question_id, item.source_ids, set(map(str, item.alert_ids))
        else:
            return
        for sid in refs:
            if sid not in scopes:
                continue
            matches = [scope for scope in scopes[sid] if scope["question_id"] == qid]
            if not matches:
                raise analysis.AnalysisRejected("c6_knowledge_question_outside_scope")
            members = {aid for scope in matches for aid in scope["alert_ids"]}.intersection(questions.get(qid, ()))
            if not members or (targets is not None and not targets <= members):
                raise analysis.AnalysisRejected("c6_knowledge_member_outside_scope")

    return check


def parse_final(content, prepared, context, comparison, *, citation_review=None):
    statement_protocol(prepared, context)
    projection = StatementProjection() if uses_final_statements(prepared) else None
    value = delivery.parse(restore_final(content, prepared, comparison, citation_review=citation_review,
                                         projection=projection),
                           prepared["source_map"], context, prepared["coverage"], comparison, citation_review=citation_review,
                           pending_statements=uses_final_statements(prepared), statement_projection=projection)
    check_item = question_citation_check(prepared, context)
    if check_item is not None:
        for item in (*value.analysis.questions, *value.analysis.followups):
            check_item(item)
    validate_conflicts(value.analysis.model_dump(mode="json"), prepared["source_map"], citation_review=citation_review, path="$.analysis")
    program.validate_program(value.analysis.model_dump(mode="json"), prepared["case_boundary"], citation_review=citation_review, path="$.analysis")
    return value


class FinalReview(Review):
    def __init__(self, prepared, context, comparison):
        super().__init__("C6", prepared["source_map"], context, prepared["coverage"],
                         validator=lambda value: (validate_conflicts(value, prepared["source_map"]),
                                                  program.validate_program(value, prepared["case_boundary"])))
        self.prepared, self.comparison = prepared, comparison

    def feedback(self, content):
        restore_final(content, self.prepared, self.comparison)
        sources = copy.deepcopy(self.sources)
        for row in sources.values():
            for key in ("alert_ids", "query_alert_ids", "record_alert_ids"):
                if key in row:
                    row[key] = [self.prepared["case_boundary"]["member_aliases"].get(a, "案件外成员") for a in row[key]]
        aliases = self.prepared["case_boundary"]["member_aliases"]
        owned = program.enabled(self.prepared["case_boundary"])
        wire = decode(content)
        restore_statement_sections(wire, self.prepared, None)
        result = feedback(json.dumps(wire, ensure_ascii=False), "C6", sources, [aliases[a] for a in self.context.alerts],
            [q.id for q in self.context.questions if not owned or q.id != "coverage"],
            comparison=self.comparison, extra_errors=program.program_errors(wire["analysis"], self.prepared["case_boundary"]),
            pending_statements=uses_final_statements(self.prepared))
        if result and uses_final_statements(self.prepared):
            signed = decode(content)
            for error in result["errors"]:
                path = error["path"]
                if path == ["conclusion", "support_ids"]:
                    unit = signed["conclusion"]
                elif path[:2] == ["analysis", "questions"] and path[-1] == "evidence_ids":
                    unit = signed["analysis"]["questions"][path[2]]
                else:
                    continue
                path[-1] = "statements"
                slots = [(i, direction) for i, statement in enumerate(unit["statements"])
                         for direction in ("support_ids", "counter_ids") if error.get("source_id") in statement[direction]]
                if len(slots) == 1:
                    path.extend(slots[0])
        return result

    def partial(self, content):
        result = super().partial(restore_final(content, self.prepared, self.comparison))
        if program.enabled(self.prepared["case_boundary"]):
            retained = self.details["retained_analysis"]
            retained["questions"] = [row for row in retained["questions"] if row["id"] != "coverage"]
            retained["questions"].append(program.coverage_question(retained, self.prepared["case_boundary"]))
            analysis.parse(json.dumps(retained), self.sources, self.context, self.coverage)
        return result
