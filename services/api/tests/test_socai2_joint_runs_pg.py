"""Manual joint analysis through HTTP, separate PostgreSQL connections and a model double."""

import json
from uuid import uuid4

import pytest
import test_socai2_joint_candidates_pg as fixtures
from app.socai2.baseline_store import digest, encoded
from app.socai2.joint_model import ModelPolicy
from app.socai2.joint_service import JointService
from app.socai2.joint_worker import run_one
from app.socai2.runtime_policy import active_policy
from httpx import ASGITransport, AsyncClient
from investigation_http.dependencies import joint_service
from investigation_http.external_routes import joint
from sqlalchemy import text
from test_socai2_activity_flow_pg import PG_PROFILE
from test_socai2_alert_list_filters_pg import http_app
from test_socai2_joint_candidates_pg import business_state, candidates
from test_socai2_risk_projection_pg import get

joint_pair = fixtures.joint_pair
pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(not PG_PROFILE, reason="isolated activity PG required"),
]
ROOT = "/api/v1/socai2"


class Gateway:
    def __init__(self, mode, flow):
        model = active_policy().model
        self.provider, self.model, self.schema_profile = (
            model.protocol,
            model.alias,
            model.schema_profile,
        )
        self.calls = []
        self.mode = mode
        self.flow = flow
        self.recorded = False

    async def configure(self, *_):
        return self.mode != "unavailable"

    async def measure(self, wire, stage):
        output = wire["max_tokens"]
        return {
            "body_sha256": digest(wire),
            "wire_bytes": len(encoded(wire)),
            "context_tokens": active_policy().model.context_for(stage),
            "output_tokens": output,
            "reserved_total_tokens": output + 100,
            "context_fits": True,
        }

    async def complete(self, wire, timeout):
        self.calls.append(wire)
        # A different connection must see the dispatch marker before the call returns.
        async with self.flow.read.transaction(self.flow.tenant, readonly=True) as store:
            self.recorded = await store.db.scalar(
                text("""
                    SELECT request_id IS NOT NULL AND request IS NOT NULL
                        AND dispatched_at IS NOT NULL AND finished_at IS NULL
                    FROM socai2.joint_runs WHERE tenant_id=:tenant
                """),
                {"tenant": self.flow.tenant},
            )
        if self.mode == "timeout":
            raise TimeoutError
        if self.mode == "malformed":
            return {"choices": []}
        finding = {
            "conclusion": "related",
            "explanation": "两项观察存在共同来源，建议人工复核。",
            "support": ["R1", "R2"],
            "counter": [],
            "gaps": [],
            "incidents": ["I1", "I2"],
        }
        content = json.dumps({"findings": [finding] if self.mode == "ok" else []})
        return {
            "usage": {
                "prompt_tokens": 80,
                "completion_tokens": 120,
                "total_tokens": 200,
            },
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {"role": "assistant", "content": content},
                }
            ],
        }


def client(flow):
    app = http_app(flow.tenant, flow.actor, flow.read.sessions)
    app.include_router(joint.router, prefix="/api/v1")
    app.dependency_overrides[joint_service] = lambda: JointService(flow.read.sessions)
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def history(flow):
    return f"{ROOT}/incidents/{flow.iid}/joint-runs"


async def selection(anchor, peer):
    page = await candidates(anchor)
    choice = next(
        item for item in page["items"] if item["incident_id"] == str(peer.iid)
    )
    return {
        "operation_key": uuid4().hex,
        "members": [
            {
                "incident_id": str(anchor.iid),
                "version": page["version"],
                "scope_token": None,
            },
            {key: choice[key] for key in ("incident_id", "version", "scope_token")},
        ],
    }


async def submit(flow, body):
    async with client(flow) as api:
        response = await api.post(history(flow), json=body)
        assert response.status_code == 200
        return response.json()["run_id"]


async def process(flow, mode):
    gateway = Gateway(mode, flow)
    policy = ModelPolicy(enabled=True, max_total_tokens=100000, deadline_seconds=60)
    assert await run_one(flow.service, flow.tenant, policy=policy, gateway=gateway)
    assert not await run_one(flow.service, flow.tenant, policy=policy, gateway=gateway)
    assert len(gateway.calls) == (0 if mode == "unavailable" else 1)
    if gateway.calls:
        assert gateway.recorded
        wire = gateway.calls[0]
        assert not wire.get("tools")
        assert str(flow.iid) not in wire["messages"][-1]["content"]


async def test_click_replay_and_scope(joint_pair):
    anchor, peer, weak = joint_pair
    before = await business_state(anchor)
    body = await selection(anchor, peer)
    async with client(anchor) as api:
        assert not (await get(api, history(anchor)))["items"]
    rid = await submit(anchor, body)
    assert await submit(anchor, body) == rid
    path = f"{ROOT}/joint-runs/{rid}"
    async with client(anchor) as api:
        assert (await get(api, path))["status"] == "pending"
    await process(anchor, "ok")
    assert await submit(anchor, body) == rid
    async with client(anchor) as api:
        view = await get(api, path)
        assert view["status"] == "succeeded" and not view["stale"]
        assert view["facts"] and view["paths"]
        (finding,) = view["findings"]
        assert finding["conclusion"] == "related" and finding["support"]
        assert set(finding["support"]) <= set(view["paths"])
        for incident in (anchor, peer):
            assert any(
                path.startswith(f"incidents/{incident.iid}/alerts/")
                for path in finding["support"]
            )
        assert set(finding["incident_ids"]) == {str(anchor.iid), str(peer.iid)}
        assert {m["incident_id"]: m for m in view["members"]} == {
            m["incident_id"]: m for m in body["members"]
        }
        for flow in (anchor, peer):
            assert (await get(api, history(flow)))["items"] == [view]
        assert not (await get(api, history(weak)))["items"]
    async with anchor.read.transaction(anchor.tenant, readonly=True) as store:
        rows = await store.db.execute(
            text("""
            SELECT r.run_id, r.status, r.request_id IS NOT NULL, r.receipt IS NOT NULL,
                   m.incident_id, m.version, m.scope_token
            FROM socai2.joint_runs r LEFT JOIN socai2.joint_members m USING (tenant_id,run_id)
            WHERE r.tenant_id=:tenant
        """),
            {"tenant": anchor.tenant},
        )
        assert {
            (str(run), status, requested, returned, str(iid), version, token)
            for run, status, requested, returned, iid, version, token in rows
        } == {
            (
                rid,
                "succeeded",
                True,
                True,
                m["incident_id"],
                m["version"],
                m["scope_token"],
            )
            for m in body["members"]
        }
    assert await business_state(anchor) == before


@pytest.mark.parametrize(
    ("mode", "status"),
    [
        ("empty", "failed"),
        ("malformed", "failed"),
        ("timeout", "unknown"),
        ("unavailable", "not_sent"),
    ],
)
async def test_joint_fallback(joint_pair, mode, status):
    anchor, peer, _ = joint_pair
    before = await business_state(anchor)
    rid = await submit(anchor, await selection(anchor, peer))
    await process(anchor, mode)
    async with client(anchor) as api:
        view = await get(api, f"{ROOT}/joint-runs/{rid}")
        assert view["status"] == status and view["reason"]
        assert view["facts"] and view["gaps"] and not view["findings"]
        assert (await get(api, history(peer)))["items"] == [view]
    assert await business_state(anchor) == before
