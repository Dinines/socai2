"""Resolve an analyst's explicit original question against its own frozen C1."""
from uuid import UUID

from pydantic import Field

from .baseline_contracts import Contract
from .baseline_store import StoreError


class QuestionSelection(Contract):
    source_run_id: UUID = Field(description="原问题所属的 Case 调查轮次。")
    source_context_artifact_id: UUID = Field(description="该轮输入清单引用的 C1 原题工件。")
    source_question_id: str = Field(min_length=1, description="原题在该工件中的问题键。")
    target_question_id: str = Field(min_length=1, description="新轮次中明确接续原题的问题键。")


def question_at(questions, key):
    matches = [(f"$.questions[{index}]", q) for index, q in enumerate(questions) if q.id == key]
    if len(matches) != 1:
        raise StoreError("case_question_not_found" if not matches else "case_question_ambiguous",
                         404 if not matches else 409)
    return matches[0]


async def resolve_source(store, case_id, selection):
    artifact_id, context = await store.read_context_record(case_id, selection.source_run_id)
    if artifact_id != selection.source_context_artifact_id or context.case_id != case_id:
        raise StoreError("case_question_source_mismatch", 409)
    path, question = question_at(context.questions, selection.source_question_id)
    return {"version": "socai2.case-question-continuation.v1", **selection.model_dump(mode="json"),
            "source_question_path": path, "source_text": question.text,
            "source_scope": question.scope.model_dump(mode="json")}
