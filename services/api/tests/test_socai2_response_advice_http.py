"""External response advice reads through the real router and a read-only port double."""

from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from test_socai2_response_advice import NOW, answer, choice, context

from app.socai2.response_advice import assemble
from investigation_http.adapters import services
from investigation_http.adapters.identity import BusinessContext
from investigation_http.contracts import AdviceView, CaseAdviceView, StoreError
from investigation_http.dependencies import response_advice_service
from investigation_http.main import app


@pytest.fixture
async def client(monkeypatch):
    user = BusinessContext(tenant_id=uuid4(), user_id=uuid4(), email="advice-reader")
    monkeypatch.setattr(app.state, "business_context", user, raising=False)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as http:
        yield http, user.tenant_id


@pytest.fixture
def read(monkeypatch):
    service = SimpleNamespace(read=AsyncMock())
    monkeypatch.setitem(
        app.dependency_overrides, response_advice_service, lambda: service
    )
    return service.read


@pytest.mark.parametrize("kind", ["alert", "incident", "case"])
@pytest.mark.parametrize("historical", [False, True])
async def test_read_advice_preserves_subject_version_and_delivery(
    client, read, kind, historical
):
    http, tenant = client
    ctx = context(kind)
    source = ctx.source
    view = (CaseAdviceView if kind == "case" else AdviceView)(
        subject_type=kind,
        subject_id=source.subject_id,
        source_state="historical" if historical else "current",
        source=source,
        task_id=uuid4(),
        state="completed",
        attempt=1,
        error_code=None,
        advice=assemble(ctx, answer(choice()), NOW),
    )
    read.return_value = view
    version = {"run_id": source.run_id, "result_id": source.result_id}
    if kind == "case":
        version["assessment_id"] = source.assessment_id
    params = {key: str(value) for key, value in version.items()} if historical else {}
    result = await http.get(
        f"/api/v1/socai2/{kind}s/{source.subject_id}/response-advice", params=params
    )
    assert result.status_code == 200
    assert result.json() == view.model_dump(mode="json")
    assert ("chain_reviews" in result.json()) is (kind == "case")
    read.assert_awaited_once_with(
        tenant,
        kind,
        source.subject_id,
        **(version if historical else dict.fromkeys(version)),
    )


async def test_human_assessment_without_model_run_or_delivery(client, read):
    http, tenant = client
    source = context("case").source.model_copy(
        update={"run_id": None, "result_id": None}
    )
    read.return_value = CaseAdviceView(
        subject_type="case",
        subject_id=source.subject_id,
        source_state="historical",
        source=source,
        task_id=None,
        state="not_generated",
        attempt=0,
        error_code=None,
        advice=None,
    )
    result = await http.get(
        f"/api/v1/socai2/cases/{source.subject_id}/response-advice",
        params={"assessment_id": str(source.assessment_id)},
    )
    assert result.status_code == 200
    assert result.json() == read.return_value.model_dump(mode="json")
    read.assert_awaited_once_with(
        tenant,
        "case",
        source.subject_id,
        assessment_id=source.assessment_id,
        run_id=None,
        result_id=None,
    )


@pytest.mark.parametrize("kind", ["alert", "incident", "case"])
async def test_reject_ambiguous_or_inapplicable_version_before_read(client, read, kind):
    http, _ = client
    path = f"/api/v1/socai2/{kind}s/{uuid4()}/response-advice"
    run, result, assessment = str(uuid4()), str(uuid4()), str(uuid4())
    invalid = [
        {"run_id": run},
        {"result_id": result},
        {"run_id": [run, run], "result_id": result},
        {"subject_type": kind},
        {"tenant_id": str(uuid4())},
    ]
    if kind == "case":
        invalid.extend(
            [
                {"run_id": run, "result_id": result},
                {"assessment_id": assessment, "run_id": run},
            ]
        )
    else:
        invalid.append({"assessment_id": assessment})
    for params in invalid:
        response = await http.get(path, params=params)
        assert (
            response.status_code == 422
            and response.json()["detail"]["code"] == "invalid_input"
        )
    assert (await http.get(path, params={"run_id": "invalid"})).status_code == 422
    assert (await http.post(path)).status_code == 405
    read.assert_not_awaited()


@pytest.mark.parametrize(
    ("code", "status"),
    [
        ("subject_not_found", 404),
        ("advice_source_not_found", 404),
        ("service_unavailable", 503),
    ],
)
async def test_missing_or_unavailable_source_is_not_an_empty_success(
    client, read, code, status
):
    http, _ = client
    read.side_effect = StoreError(code, status)
    result = await http.get(
        f"/api/v1/socai2/incidents/{uuid4()}/response-advice",
        params={"run_id": str(uuid4()), "result_id": str(uuid4())},
    )
    assert result.status_code == status
    assert result.json()["detail"]["code"] == code
    read.assert_awaited_once()


async def test_analysis_reads_disabled(client, monkeypatch):
    http, _ = client
    monkeypatch.setattr(services.settings, "SOCAI2_ANALYSIS_READ_ENABLED", False)
    result = await http.get(f"/api/v1/socai2/alerts/{uuid4()}/response-advice")
    assert result.status_code == 503
    assert result.json()["detail"]["code"] == "service_unavailable"
