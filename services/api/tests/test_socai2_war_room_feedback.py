"""The public task reference is a scoped frozen identity, not a model alias."""

from uuid import uuid4

import pytest
from app.socai2.baseline_store import StoreError
from app.socai2.investigation_answer_contracts import FeedbackCheck
from app.socai2.investigation_task_feedback import verify_question_additions
from test_socai2_investigation_answers import context as context  # noqa: PLC0414
from test_socai2_investigation_answers import frozen as frozen  # noqa: PLC0414
from test_socai2_investigation_answers import history as history  # noqa: PLC0414
from test_socai2_investigation_answers import profile as profile  # noqa: PLC0414
from test_socai2_investigation_task_feedback import assessment, selected


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "fault", ["wrong_question", "wrong_revision", "missing", "ref", "duplicate"]
)
async def test_candidate_rebuild_rejects_bad_sources(context, fault):
    c1, prepared = selected(context)
    (source,) = prepared.sources["q1"]["task_feedback"]
    check = FeedbackCheck(**assessment(source["ref"]))
    if fault == "wrong_question":
        task = c1.update_context["question_task_origins"][source["task_id"]]
        task["question_id"] = context.sources["q2"]["question_id"]
    elif fault == "wrong_revision":
        source["revision_id"] = str(uuid4())
    elif fault == "missing":
        prepared.sources["q1"].pop("task_feedback")
    elif fault == "duplicate":
        prepared.sources["q1"]["task_feedback"].append(source)
    else:
        check = FeedbackCheck(**assessment("q2.t1"))
    # Invalid identity must fail before any lookup of a live revision.
    with pytest.raises(StoreError, match="memory_candidate_invalid"):
        await verify_question_additions(
            None,
            c1,
            prepared,
            "q1",
            context.packets[0].view["questions"][0],
            context.sources["q1"],
            [check],
        )
