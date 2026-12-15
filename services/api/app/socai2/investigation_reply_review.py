"""Review direct question replies without turning them into observed evidence."""

import re

from .baseline_store import StoreError
from .investigation_answer_contracts import CandidateReplySource, ReplyCheck

MENTION = re.compile(r"(?<![a-zA-Z0-9_.])q[0-9]+\.r[0-9]+(?![a-zA-Z0-9_])")

RULE = """
本题 human_statements 中带 ref 的是分析员针对本题当前版本的独立回应。
仅核对这些回应。逐条与本题观察对照，在 reply_checks 中各填一次原 ref。
decision 选 adopted（采用）、partial（部分采用）、pending（仍待核）或 not_adopted（不采纳）。
reason 说明回应与观察相符或冲突之处及尚缺信息，impact 说明对本题答复、适用范围或下一步
的影响。请在 answer 或 change_reason 中自然说明实际影响或保留疑点的原因。不得假定人工说法
为事实，不能把回应填入 checks 或 feedback_checks。旧版回应没有 ref，只作背景。
本题没有带 ref 的独立回应时，reply_checks 填空数组。"""


def reply_refs(question):
    return [s["ref"] for s in question.get("human_statements", []) if "ref" in s]


def reply_schema(refs):
    item = ReplyCheck.model_json_schema()
    item["properties"]["ref"]["enum"] = list(refs)
    return {"type": "array", "items": item}


def review_replies(row, refs, field_refs, feedback):
    """Use actual model output only. Missing or cross-role checks invalidate the answer."""
    from .investigation_answer_review import FIELD_MENTION
    from .investigation_task_feedback import MENTION as TASK_MENTION

    raw = row.pop("reply_checks")
    if type(raw) is not list:
        raise ValueError("invalid reply checks")
    checks = [ReplyCheck.model_validate(item, strict=True) for item in raw]
    if len(checks) != len(refs) or {item.ref for item in checks} != set(refs):
        raise ValueError("missing, repeated or out-of-scope reply")
    task_refs = {item.ref for item in feedback}
    texts = [row.get(name) for name in ("answer", "change_reason", "next_step")]
    if isinstance(row.get("gaps"), list):
        texts.extend(row["gaps"])
    for item in feedback:
        texts.extend([item.reason, item.impact])
    for item in checks:
        for text in (item.reason, item.impact):
            if not set(FIELD_MENTION.findall(text)) <= set(field_refs):
                raise ValueError("unknown observation in reply review")
            if not set(TASK_MENTION.findall(text)) <= task_refs:
                raise ValueError("unknown task in reply review")
            texts.append(text)
    if any(
        not set(MENTION.findall(text)) <= set(refs)
        for text in texts
        if isinstance(text, str)
    ):
        raise ValueError("unknown reply in review")
    return checks


def reply_sources(source, checks):
    """Called only on a source ledger re-created under the original frozen budget."""
    bound = {}
    for row in source.get("human_replies", []):
        if "ref" not in row:
            continue
        if (
            not row["packets"]
            or row["target_kind"] != "question"
            or row["reason"] != "question"
            or row["version_status"] != "current"
            or row["question_id"] != source["question_id"]
            or row["version"] != source["version"]
            or row["ref"] in bound
        ):
            raise StoreError("memory_candidate_invalid")
        bound[row["ref"]] = CandidateReplySource.model_validate(
            {key: row[key] for key in CandidateReplySource.model_fields}
        )
    if len(checks) != len(bound) or {item.ref for item in checks} != bound.keys():
        raise StoreError("memory_candidate_invalid")
    return bound
