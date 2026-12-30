"""An empty tenant has no recommendations, and opening the view creates none."""

import pytest
from test_socai2_proactive_http_pg import (
    proactive_http as proactive_http,  # noqa: PLC0414
)
from test_socai2_proactive_http_pg import pytestmark as pytestmark  # noqa: PLC0414

ROOT = "/api/v1/socai2/experiences"


@pytest.mark.asyncio
async def test_empty_review_queue(proactive_http):
    flow, client = proactive_http
    before = await flow.task_ids()
    response = await client.get(ROOT + "/recommendations")
    assert response.status_code == 200
    assert response.json() == {"items": []}
    assert (await client.get(ROOT + "/publications")).json() == {"items": []}
    assert await flow.task_ids() == before
