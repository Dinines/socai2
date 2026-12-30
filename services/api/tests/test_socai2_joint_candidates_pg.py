"""Cross-incident candidate refresh on a fresh isolated tenant and separate reader."""

from uuid import uuid4

import pytest
import pytest_asyncio
from app.models import socai2 as m
from app.socai2.joint_candidates import JointPolicy, JointService, run_one
from app.socai2.membership_review import MembershipReviewService
from httpx import ASGITransport, AsyncClient
from investigation_http.dependencies import joint_service
from investigation_http.external_routes import joint
from sqlalchemy import select, text
from test_socai2_activity_flow_pg import PG_PROFILE, PROFILE, Flow, isolated_activity_pg
from test_socai2_alert_list_filters_pg import http_app
from test_socai2_risk_projection_pg import get

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(not PG_PROFILE, reason="isolated activity PG required"),
]


async def business_state(flow):
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        state = {}
        for model, columns in (
            (
                m.IncidentAlerts,
                (m.IncidentAlerts.alert_id, m.IncidentAlerts.incident_id),
            ),
            (
                m.Incidents,
                (
                    m.Incidents.id,
                    m.Incidents.latest_diagnosis_id,
                    m.Incidents.row_version,
                ),
            ),
            (m.AnalysisTasks, (m.AnalysisTasks.id,)),
            (m.AnalysisAttempts, (m.AnalysisAttempts.id,)),
            (m.Artifacts, (m.Artifacts.id,)),
            (m.Cases, (m.Cases.id,)),
            (m.IncidentDiagnoses, (m.IncidentDiagnoses.id,)),
        ):
            rows = await store.db.execute(
                select(*columns).where(model.tenant_id == flow.tenant)
            )
            state[model] = set(rows)
        return state


async def refresh(flow):
    policy = JointPolicy(window_seconds=3600)
    for _ in range(12):
        if not await run_one(flow.service.sessions, flow.tenant, policy):
            return
    pytest.fail("joint work did not drain")


@pytest_asyncio.fixture
async def joint_pair(monkeypatch):
    monkeypatch.setenv(
        "SOCAI2_MEMBERSHIP_CONFIG_FILE", str(PROFILE / "membership.example.json")
    )
    async with isolated_activity_pg(monkeypatch) as args:
        anchor, peer, weak = (Flow(*args, "legacy") for _ in range(3))
        uid, name = uuid4().hex, uuid4().hex
        source = "lyc" + uuid4().hex[:8]
        await anchor.add(
            anchor.ports[0], device_uid=uid, device_name=name, source=source
        )
        await peer.add(peer.ports[0], device_uid=uid, source=source)
        await weak.add(weak.ports[0], device_name=name, source=source)
        before = await business_state(anchor)
        await refresh(anchor)
        assert await business_state(anchor) == before
        yield anchor, peer, weak


async def candidates(flow):
    app = http_app(flow.tenant, flow.actor, flow.read.sessions)
    app.include_router(joint.router, prefix="/api/v1")
    app.dependency_overrides[joint_service] = lambda: JointService(flow.read.sessions)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await get(
            client, f"/api/v1/socai2/incidents/{flow.iid}/joint-candidates"
        )


async def revisions(anchor, peer):
    async with anchor.read.transaction(anchor.tenant, readonly=True) as store:
        left, right = sorted((anchor.iid, peer.iid))
        return (
            await store.db.execute(
                text("""SELECT revision, is_current, status FROM socai2.joint_candidates
                    WHERE tenant_id=:tenant AND left_id=:left AND right_id=:right ORDER BY revision"""),
                {"tenant": anchor.tenant, "left": left, "right": right},
            )
        ).all()


async def test_pair_refresh_and_remove(joint_pair):
    anchor, peer, weak = joint_pair
    before = await business_state(anchor)
    left, right = await candidates(anchor), await candidates(peer)
    assert left["available"] and right["available"]
    items = {item["incident_id"]: item for item in left["items"]}
    assert set(items) == {str(peer.iid), str(weak.iid)}
    forward, hint = items[str(peer.iid)], items[str(weak.iid)]
    [reverse] = [
        item for item in right["items"] if item["incident_id"] == str(anchor.iid)
    ]
    assert (
        forward["version"] == right["version"] and reverse["version"] == left["version"]
    )
    assert forward["status"] == reverse["status"] == "candidate"
    assert forward["scope_token"] and forward["scope_token"] == reverse["scope_token"]
    assert forward["support"] and forward["paths"]
    assert hint["status"] == "weak" and not hint["scope_token"] and hint["exclusions"]
    assert await candidates(anchor) == left
    assert await business_state(anchor) == before
    revision = forward["revision"]
    assert await revisions(anchor, peer) == [(revision, True, "candidate")]

    service = MembershipReviewService(peer.service.sessions)
    [aid] = peer.members
    intent = {"target_incident_id": weak.iid}
    preview = await service.preview(peer.tenant, aid, intent)
    await service.review(
        peer.tenant,
        aid,
        dict(
            **intent,
            preview_id=preview["preview_id"],
            expected=preview["expected"],
            operation_key=uuid4().hex,
            reason="调整成员归属",
            basis="核对活动范围",
        ),
        actor=peer.actor,
    )
    moved = await business_state(anchor)
    assert (aid, weak.iid) in moved[m.IncidentAlerts]
    await refresh(anchor)
    assert await business_state(anchor) == moved
    after = await candidates(anchor)
    assert not any(
        i["incident_id"] == str(peer.iid) and i["scope_token"] for i in after["items"]
    )
    history = await revisions(anchor, peer)
    assert (revision, False, "candidate") in history
    assert [(rev, status) for rev, current, status in history if current] == [
        (revision + 1, "excluded")
    ]
