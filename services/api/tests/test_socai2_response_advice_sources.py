"""Source selection tests with projected native rows and no advice task tables."""

from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest

from app.socai2.baseline_store import BaselineStore, StoreError
from app.socai2.case_reader import CaseReader
from app.socai2.response_advice_sources import ResolvedSource, resolve_source


@pytest.fixture
def model_case(monkeypatch):
    case_id, assessment_id, run_id, result_id = (uuid4() for _ in range(4))
    case = {"current_assessment_id": assessment_id, "scope_revision": 0}
    judgment = {
        "origin": "model",
        "validity": "accepted",
        "scope_revision": 0,
        "revision": 1,
    }
    result = {
        "id": result_id,
        "source_run_id": run_id,
        "input_artifact_id": uuid4(),
        "conclusion": "test",
        "business_verdict": "needs_review",
    }
    refs = Mock()
    refs.mappings.return_value.all.return_value = [{"result_id": result_id}]
    store = BaselineStore(Mock(execute=AsyncMock(return_value=refs)), uuid4())
    store.one = AsyncMock(side_effect=[case, judgment, result, {"id": run_id}])
    store.input_freshness = AsyncMock(return_value={"state": "current"})
    monkeypatch.setattr(CaseReader, "signed_conclusion", AsyncMock(return_value=True))
    return (
        store,
        case_id,
        {"assessment_id": assessment_id, "run_id": run_id, "result_id": result_id},
    )


async def test_current_case_uses_the_adopted_result(model_case):
    store, case_id, expected = model_case
    resolved = await resolve_source(store, "case", case_id)
    assert resolved.state == "current" and resolved.verdict == "needs_review"
    assert resolved.source.model_dump(include=set(expected)) == expected
    assert (
        resolved.source.scope_revision == 0 and resolved.source.assessment_revision == 1
    )
    CaseReader.signed_conclusion.assert_awaited_once()
    store.input_freshness.assert_awaited_once_with(expected["run_id"])


@pytest.mark.parametrize(
    "fresh,signed,state",
    [
        ("stale", True, "stale"),
        ("unverified", True, "unavailable"),
        ("current", False, "unavailable"),
    ],
)
async def test_model_case_cannot_reuse_unverified_or_outdated_advice(
    model_case, fresh, signed, state
):
    store, case_id, _ = model_case
    store.input_freshness.return_value = {"state": fresh}
    CaseReader.signed_conclusion.return_value = signed
    assert await resolve_source(store, "case", case_id) == ResolvedSource(
        None, None, state
    )


async def test_fixed_assessment_checks_signature_without_applying_current_freshness(
    model_case,
):
    store, case_id, expected = model_case
    store.input_freshness.return_value = {"state": "stale"}
    resolved = await resolve_source(
        store, "case", case_id, assessment_id=expected["assessment_id"]
    )
    assert resolved.state == "historical"
    assert resolved.source.model_dump(include=set(expected)) == expected
    CaseReader.signed_conclusion.assert_awaited_once()
    store.input_freshness.assert_not_awaited()


@pytest.mark.parametrize("key", ["run_id", "result_id"])
async def test_fixed_assessment_rejects_mixed_identities(model_case, key):
    store, case_id, expected = model_case
    with pytest.raises(StoreError) as exc:
        await resolve_source(store, "case", case_id, **{**expected, key: uuid4()})
    assert (exc.value.code, exc.value.status) == ("advice_source_not_found", 404)


async def test_human_judgment_never_follows_an_earlier_model_run():
    store = BaselineStore(Mock(), uuid4())
    assessment_id = uuid4()
    store.one = AsyncMock(
        side_effect=[
            {"current_assessment_id": assessment_id, "scope_revision": 1},
            {
                "origin": "human",
                "validity": "accepted",
                "revision": 2,
                "scope_revision": 1,
                "human_verdict": "false_positive",
            },
        ]
    )
    resolved = await resolve_source(store, "case", uuid4())
    assert resolved.verdict == "false_positive"
    assert resolved.source.assessment_id == assessment_id
    assert resolved.source.run_id is resolved.source.result_id is None
    store.db.execute.assert_not_called()


async def test_changed_alert_material_and_incident_input_clear_current_source():
    store = BaselineStore(Mock(), uuid4())
    store.one = AsyncMock(
        side_effect=[
            {"latest_triage_id": uuid4(), "latest_material_id": uuid4()},
            {"source_run_id": uuid4(), "input_material_id": uuid4()},
            {"latest_diagnosis_id": uuid4()},
            {"source_run_id": uuid4()},
            {"freshness": "stale", "material_state": "complete", "blob_ref": None, "content_json": {}},
        ]
    )
    for subject in ("alert", "incident"):
        assert await resolve_source(store, subject, uuid4()) == ResolvedSource(
            None, None, "stale"
        )
    assert store.one.await_count == 5
