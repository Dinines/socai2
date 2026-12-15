"""The product Case read passes one verified memory window to the shared port."""

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from app.socai2.investigation_memory_contracts import CaseMemory
from app.socai2.investigation_war_room import WarRoomProjection
from httpx import ASGITransport, AsyncClient
from investigation_http.adapters.identity import BusinessContext
from investigation_http.contracts import StoreError
from investigation_http.dependencies import case_service
from investigation_http.main import app

PATH = "/api/v1/socai2/cases/{case_id}/war-room"


def test_war_room_contract_matches_platform_handoff():
    root = Path(__file__).resolve().parents[3]
    contract = json.loads(
        (root / "docs/integration/case-war-room.openapi.json").read_text()
    )
    api = app.openapi()
    assert contract["paths"] == {PATH: api["paths"][PATH]}
    assert set(contract["paths"][PATH]) == {"get"}
    schemas = contract["components"]["schemas"]
    assert schemas == {name: api["components"]["schemas"][name] for name in schemas}
    names = {p["name"] for p in contract["paths"][PATH]["get"]["parameters"]}
    assert names == {"case_id", "sequence", "since_sequence"}


@pytest.fixture
def room(monkeypatch):
    case_id = uuid4()
    user = BusinessContext(tenant_id=uuid4(), user_id=uuid4(), email="reader")
    view = WarRoomProjection().finish(CaseMemory(case_id=case_id))
    read = AsyncMock(return_value=view)
    service = SimpleNamespace(read_investigation_war_room=read)
    monkeypatch.setattr(app.state, "business_context", user, raising=False)
    monkeypatch.setitem(app.dependency_overrides, case_service, lambda: service)
    return user, view, read


async def test_case_identity_default_and_explicit_window(room):
    user, view, read = room
    path = PATH.format(case_id=view.case_id)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://isolated.local"
    ) as client:
        result = await client.get(path)
        assert result.status_code == 200
        assert result.json() == view.model_dump(mode="json")
        read.assert_awaited_once_with(
            user.tenant_id, view.case_id, sequence=None, since_sequence=None
        )
        read.reset_mock()
        read.side_effect = StoreError("memory_sequence_not_found", 404)
        result = await client.get(path, params={"sequence": 5, "since_sequence": 0})
        assert result.status_code == 404
        assert result.json()["detail"]["code"] == "memory_sequence_not_found"
        read.assert_awaited_once_with(
            user.tenant_id, view.case_id, sequence=5, since_sequence=0
        )
        read.side_effect = StoreError("memory_history_invalid")
        result = await client.get(path)
        assert result.status_code == 409
        assert result.json()["detail"]["code"] == "memory_history_invalid"


async def test_reject_ambiguous_or_out_of_scope_parameters_before_reading(room):
    _, view, read = room
    path = PATH.format(case_id=view.case_id)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://isolated.local"
    ) as client:
        for query in (
            "sequence=0",
            "since_sequence=-1",
            "sequence=1&sequence=2",
            "tenant_id=" + str(uuid4()),
        ):
            assert (await client.get(path + "?" + query)).status_code == 422
    read.assert_not_awaited()
