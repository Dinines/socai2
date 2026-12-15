"""The original is identified inside the selected immutable Run, independently of scope."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.socai2.baseline_contracts import Question, Scope
from app.socai2.baseline_context import PROJECTION
from app.socai2.baseline_store import BaselineStore, StoreError, digest
from app.socai2.case_question_continuation import QuestionSelection, resolve_source


def original():
    scope = Scope(kind="whole_case", alert_ids=[uuid4()], object_keys=[], window_start=None,
                  window_end=None, limitations=[])
    questions = [Question(id=key, text=key, scope=scope, evidence_requirements=[], state="open",
                          answer=None, evidence_refs=[], limitations=[]) for key in ("impact", "coverage")]
    case_id, artifact_id = uuid4(), uuid4()
    selection = QuestionSelection(source_run_id=uuid4(), source_context_artifact_id=artifact_id,
                                  source_question_id=questions[1].id, target_question_id=questions[0].id)
    context = SimpleNamespace(case_id=case_id, questions=questions)
    store = SimpleNamespace(read_context_record=AsyncMock(return_value=(artifact_id, context)))
    return store, case_id, selection, context


def test_origin_is_the_selected_question_at_its_actual_path():
    store, case_id, selection, context = original()
    link = asyncio.run(resolve_source(store, case_id, selection))
    store.read_context_record.assert_awaited_once_with(case_id, selection.source_run_id)
    assert link["source_question_path"] == "$.questions[1]"
    assert link["source_scope"] == context.questions[1].scope.model_dump(mode="json")
    assert link["source_text"] == context.questions[1].text
    assert link["target_question_id"] == context.questions[0].id


@pytest.mark.parametrize(("scenario", "code"), [
    ("case", "case_question_source_mismatch"), ("artifact", "case_question_source_mismatch"),
    ("missing", "case_question_not_found"), ("duplicate", "case_question_ambiguous"),
])
def test_unverifiable_original_is_rejected(scenario, code):
    store, case_id, selection, context = original()
    if scenario == "case":
        context.case_id = uuid4()
    elif scenario == "artifact":
        selection = selection.model_copy(update={"source_context_artifact_id": uuid4()})
    elif scenario == "missing":
        context.questions.pop()
    else:
        context.questions.append(context.questions[1])
    with pytest.raises(StoreError) as exc:
        asyncio.run(resolve_source(store, case_id, selection))
    assert exc.value.code == code


@pytest.mark.parametrize("fault", ["checksum", "invalid_reference"])
def test_invalid_manifest_cannot_supply_a_question(fault):
    store = BaselineStore(AsyncMock(), uuid4())
    body = {"projection_version": PROJECTION, "source_materials": [{"type": "artifact", "id": "invalid"}]}
    manifest = {"content_json": body, "sha256": digest(body) if fault == "invalid_reference" else "0" * 64}
    store.case = AsyncMock()
    store.one = AsyncMock(side_effect=[{"input_artifact_id": uuid4()}, manifest])
    with pytest.raises(StoreError) as exc:
        asyncio.run(store.read_context_record(uuid4(), uuid4()))
    assert exc.value.code == ("frozen_c1_context_invalid" if fault == "invalid_reference" else "frozen_c1_context_not_available")
    store.db.execute.assert_not_called()
