"""Question-level decisions; no SQL, filter arguments, or Case verdict."""
import json
from typing import Literal

from pydantic import Field, ValidationError

from .baseline_analysis_contract import AnalysisRejected, Refs, Text
from .baseline_contracts import Contract
from .case_citation_quality import normalized, reject_or_record
from .citation_quality import issue, record_references
from .evidence_qualification import is_direct

SCHEMA = "socai2.baseline-deep.v2"
READ_SCHEMAS = {"socai2.baseline-deep.v1", SCHEMA}
STATEMENT_FORMAT = "statements_v1"


class Answer(Contract):
    state: Literal["supported", "unresolved"]
    text: Text
    support_ids: Refs
    counter_ids: Refs
    alternatives: list[Text] = Field(max_length=8)
    limitations: list[Text] = Field(max_length=12)


class Decision(Contract):
    question_id: Text
    action: Literal["query", "answer", "handoff"]
    binding_id: Text | None
    reason: Text
    answer: Answer | None


class Statement(Contract):
    support_ids: Refs
    counter_ids: Refs
    text: Text


class StatementAnswer(Contract):
    state: Literal["supported", "unresolved"]
    statements: list[Statement] = Field(min_length=1)
    alternatives: list[Text] = Field(max_length=8)
    limitations: list[Text] = Field(max_length=12)


class StatementDecision(Decision):
    answer: StatementAnswer | None


def uses_statements(prepared):
    return prepared.get("case_boundary", {}).get("deep_answer_format") == STATEMENT_FORMAT


def validate_evidence(item, source_map, path, supported, citation_review, members=None):
    def reject(code, location):
        if citation_review is not None:
            issue(citation_review, code, location, action="exclude_dependent_claim" if supported else "review_unresolved")
            if not supported:
                return
        raise AnalysisRejected(code)

    for field, ids in (("support_ids", item.support_ids), ("counter_ids", item.counter_ids)):
        location = path + "." + field
        record_references(citation_review, ids, source_map, location, required=field == "support_ids" and supported)
        if len(ids) != len(set(ids)) or not set(ids) <= set(source_map):
            reject("source_not_in_model_input_or_duplicate", location)
        if members:
            for sid in ids:
                if sid not in source_map:
                    continue
                source = source_map[sid]
                original = set((source.get("original_scope") or {}).get("alert_ids", ()))
                if not set(source["alert_ids"]) <= members or not original <= members:
                    reject("source_member_mismatch", location)
        if any(source_map[s]["ref"]["role"] == "execution_receipt" for s in ids if s in source_map):
            reject("execution_receipt_is_not_evidence", location)
    if set(item.support_ids) & set(item.counter_ids):
        reject("same_source_as_support_and_counterevidence", path)
    if supported and not item.support_ids:
        reject("supported_answer_needs_sources", path)
    if supported and not any(is_direct(source_map[sid]) for sid in item.support_ids):
        reject("supported_answer_needs_observation", path)


def validate_answer(answer, source_map, *, citation_review=None, members=None):
    """An answer can be retained independently of an incomplete control decision."""
    validate_evidence(answer, source_map, "$.answer", answer.state == "supported", citation_review, members)
    if answer.state == "unresolved" and not answer.limitations:
        reject_or_record(citation_review, "unresolved_answer_needs_limitations", "$.answer")


def assemble_statements(raw, source_map, review, *, members=None):
    answer = StatementAnswer.model_validate(raw)
    for index, statement in enumerate(answer.statements):
        validate_evidence(statement, source_map, f"$.answer.statements[{index}]", answer.state == "supported", review, members)
    if answer.state == "unresolved" and not answer.limitations:
        reject_or_record(review, "unresolved_answer_needs_limitations", "$.answer")
    return Answer(state=answer.state, text="\n".join(s.text for s in answer.statements),
                  support_ids=list(dict.fromkeys(sid for s in answer.statements for sid in s.support_ids)),
                  counter_ids=list(dict.fromkeys(sid for s in answer.statements for sid in s.counter_ids)),
                  alternatives=answer.alternatives, limitations=answer.limitations)


def validate_control(value, bindings, question_id):
    if value.question_id != question_id:
        raise AnalysisRejected("question_outside_frozen_scope")
    if value.action == "query":
        if value.binding_id not in bindings or value.answer is not None:
            raise AnalysisRejected("unoffered_query_or_premature_answer")
    elif value.binding_id is not None or value.answer is None:
        raise AnalysisRejected("answer_contract_invalid")
    elif value.action == "handoff" and value.answer.state != "unresolved":
        raise AnalysisRejected("handoff_must_remain_unresolved")
    return value


def parse(content, source_map, bindings, question_id, *, citation_review=None, statements=False, members=None):
    def pairs(items):
        result = {}
        for k, v in items:
            if k in result:
                raise AnalysisRejected("duplicate_json_key")
            result[k] = v
        return result

    def invalid_number(_):
        raise AnalysisRejected("invalid_json_number")

    try:
        raw = normalized(json.loads(content, object_pairs_hook=pairs, parse_constant=invalid_number), citation_review)
        if statements and isinstance(raw, dict) and raw.get("answer") is not None:
            raw["answer"] = assemble_statements(raw["answer"], source_map, citation_review, members=members)
        value = Decision.model_validate(raw)
    except (ValueError, TypeError, ValidationError) as exc:
        if isinstance(exc, AnalysisRejected):
            raise
        raise AnalysisRejected("deep_shape_invalid") from None
    validate_control(value, bindings, question_id)
    if value.answer is not None and not statements:
        validate_answer(value.answer, source_map, citation_review=citation_review, members=members)
    return value


def citation_roles(payload):
    if payload.get("type") == "deep_summary" and payload.get("answer"):
        return {"$.answer": "prior_analysis"}
    if payload.get("domain") == "question_deep":
        return {"$.questions": "prior_analysis"}
    return {}


PROMPT = """只处理输入的一个案件问题，不给全案结论，不结案。依据本次可见E来源回答，或选择目录中的一个B查询后等待实际结果。
查询只能填binding_id；不能填SQL/参数、扩主机或窗口。曾执行/跳过的查询不再提供，不能换理由重试。
related_alert_ids仅表示为何查此主机，不证明每行属于这些告警；相同记录的多个字段不算独立证据。父进程/共同会话/时间接近不能直接推出因果。
查空、未接通、未提供授权不构成反证或不存在。字段/行被省略不代表原文没有。prior_analysis只是待核旧判断。
够用选answer；需要目录以外来源/人工确认选handoff，明确缺口；不要为了完成问题消耗所有查询。回答只能引用本次E编号。
按Schema返回短JSON；query时answer=null，answer/handoff时binding_id=null且填写answer，handoff必须unresolved。source_groups的角色与成员适用于组内各项。"""
