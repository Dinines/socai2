"""Steps 21–22. Real alert execution and isolated PG, platform and language model doubles."""

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from app.models import socai2 as m
from app.models.asset import Asset, AssetVulnerability
from app.socai2 import asset_context, asset_platform
from app.socai2.baseline_store import digest
from sqlalchemy import insert, select, text, update
from test_socai2_activity_flow_pg import PG_PROFILE, Flow, Gateway, isolated_activity_pg

pytestmark = pytest.mark.skipif(not PG_PROFILE, reason="isolated PG profile required")


class Inventory:
    def __init__(self, flow):
        self.flow = flow
        self.tenant = flow.tenant
        self.asset_ids = [uuid4(), uuid4()]
        self.platform_id = str(self.asset_ids[0])
        self.instance = uuid4().hex
        self.old = flow.event_time - timedelta(hours=1)
        self.port, self.other_port = flow.ports
        self.links = [
            {
                "platform_asset_id": self.platform_id,
                "instance": self.instance,
                "source": "lyc" + uuid4().hex,
                "external_id": uuid4().hex,
                "link_id": str(uuid4()),
                "organization_id": str(uuid4()),
                "version": 1,
                "registration_state": "managed",
                "active": True,
                "valid_from": self.old.isoformat(),
                "valid_to": None,
                "observed_at": self.old.isoformat(),
                "updated_at": self.old.isoformat(),
                "payload_digest": digest(uuid4().hex),
                "identifier_match": True,
            }
            for _ in self.asset_ids
        ]
        self.local_component, self.remote_component, self.stale_component = [
            uuid4().hex for _ in range(3)
        ]
        self.finding_id = uuid4()
        self.wires = []
        self.failed = False
        self.registered_calls = 0
        self.rows = self._snapshots()

    async def seed(self, *, registered=True):
        aid, mid = next(iter(self.flow.members.items()))
        self.alert_id = aid
        async with self.flow.service.transaction(self.tenant) as store:
            await store.db.execute(
                insert(m.AlertObjects).values(
                    tenant_id=self.tenant,
                    id=uuid4(),
                    alert_id=aid,
                    material_id=mid,
                    object_key=uuid4().hex,
                    object_type="ip",
                    object_role="entity",
                    namespace="fusion.v1",
                    raw_value=self.flow.dst,
                    normalized_value=self.flow.dst,
                    source_path="$.dst_endpoint.ip",
                    attributes={
                        "protocol": "tcp",
                        "port": self.port,
                        "role": "destination",
                    },
                )
            )
            if not registered:
                return
            for uid, link in zip(self.asset_ids, self.links, strict=True):
                await store.db.execute(
                    insert(Asset.__table__).values(
                        tenant_id=self.tenant,
                        id=uid,
                        name=uid.hex,
                        ip_addresses=[self.flow.dst],
                        first_seen=self.old,
                        last_seen=self.old,
                        created_at=self.old,
                        updated_at=self.old,
                        metadata={
                            k: link[k]
                            for k in (
                                "source",
                                "external_id",
                                "version",
                                "valid_from",
                                "valid_to",
                            )
                        },
                    )
                )
            await store.db.execute(
                insert(AssetVulnerability.__table__).values(
                    id=self.finding_id,
                    tenant_id=self.tenant,
                    asset_id=self.asset_ids[0],
                    title=uuid4().hex,
                    source="lyc" + uuid4().hex,
                    external_id=uuid4().hex,
                    severity="high",
                    is_exploited=True,
                    first_found=self.old,
                    last_found=self.old,
                    created_at=self.old,
                    metadata={
                        "component": self.local_component,
                        "protocol": "tcp",
                        "port": self.port,
                        "lifecycle": 1,
                        "updated_at": self.old.isoformat(),
                    },
                )
            )

    def policy(self, tenant_id):
        assert tenant_id == str(self.tenant)
        return {
            "instance": self.instance,
            "finding_ttl_seconds": 86400,
            "identity_ttl_seconds": 86400,
            "digest": digest(self.instance),
        }

    async def identity(self, tenant_id, target, as_of):
        assert tenant_id == str(self.tenant)
        return [dict(row) for row in self.links]

    async def registered(self, tenant_id, platform_asset_id, as_of, cursor=None):
        self.registered_calls += 1
        assert tenant_id == str(self.tenant) and platform_asset_id == self.platform_id
        if self.failed:
            raise TimeoutError
        return [dict(row) for row in self.rows], None

    def _snapshots(self):
        link = self.links[0]
        row = {
            k: link[k]
            for k in (
                "platform_asset_id",
                "instance",
                "source",
                "external_id",
                "link_id",
                "observed_at",
                "updated_at",
                "active",
                "payload_digest",
            )
        }
        row.update(
            id=str(uuid4()),
            source_finding_key=uuid4().hex,
            external_id=uuid4().hex,
            component=self.remote_component,
            protocol="tcp",
            port=self.port,
            severity="high",
            status="open",
            lifecycle_sequence=1,
            category="vulnerability",
            machine_observation_status="observed",
        )
        return [
            row,
            dict(row, id=str(uuid4())),
            dict(row, id=str(uuid4()), port=self.other_port),
            dict(
                row,
                id=str(uuid4()),
                source_finding_key=uuid4().hex,
                component=self.stale_component,
                observed_at=(self.old - timedelta(days=5)).isoformat(),
            ),
        ]

    async def basis(self, rid):
        steps = m.RunSteps.__table__
        async with self.flow.read.transaction(self.tenant, readonly=True) as store:
            step_id = (
                await store.db.execute(
                    select(steps.c.id).where(
                        *store.where(
                            steps, steps.c.run_id == rid, steps.c.name == "assets"
                        )
                    )
                )
            ).scalar_one()
            basis = await asset_context.read_basis(store, rid, step_id)
            (query,) = basis["queries"]
            risk = await asset_context.read_risk_inputs(store, query["scope"])
            rows = (
                await store.db.execute(
                    text("""
              SELECT l.local_asset_id,l.platform_asset_id FROM socai2.asset_identity_links l
              JOIN socai2.asset_finding_queries q ON q.id=l.query_id AND q.tenant_id=l.tenant_id
              WHERE q.tenant_id=:t AND q.run_id=:r AND q.step_id=:s AND q.completed_at IS NOT NULL
            """),
                    {"t": self.tenant, "r": rid, "s": step_id},
                )
            ).all()
            return basis, risk, set(rows)

    async def run(self, *, available=True):
        gateway = Gateway(
            self.flow, {"subject_type": "alert", "subject_id": self.alert_id}
        )
        complete = gateway.complete

        async def capture(wire, timeout):
            self.wires.append(wire["messages"][-1]["content"])
            return await complete(wire, timeout)

        gateway.complete = capture
        if not available:
            gateway.configure = AsyncMock(return_value=False)
        service = self.flow.executors["alert_triage"].service
        result = await service.execute_alert(
            self.tenant, self.alert_id, uuid4(), gateway=gateway
        )
        if available:
            assert result["state"] == "completed"
        else:
            assert result["stop_reason"] == "model_not_configured"
        return result["run_id"]


@pytest.fixture
async def empty_inventory(monkeypatch):
    async with isolated_activity_pg(monkeypatch) as args:
        flow = Flow(*args, "legacy")
        flow.tasks.submit = AsyncMock(return_value={"task_id": uuid4()})
        flow.execute = AsyncMock()
        await flow.add(flow.ports[0])
        inv = Inventory(flow)
        monkeypatch.setattr(asset_platform, "policy", inv.policy)
        monkeypatch.setattr(asset_platform, "read_identity", inv.identity)
        monkeypatch.setattr(asset_platform, "read_registered", inv.registered)
        yield inv


@pytest.fixture
async def inventory(empty_inventory):
    await empty_inventory.seed()
    return empty_inventory


async def test_existing_scan_without_registration(empty_inventory, monkeypatch):
    inv = empty_inventory
    await inv.seed(registered=False)
    inv.links.clear()
    policy = dict(
        inv.policy(str(inv.tenant)),
        registration_complete=True,
        scan_enabled=True,
        scan_window_seconds=86400,
    )
    observed = (inv.old + timedelta(minutes=1)).isoformat()
    candidate = str(uuid4())
    row = {
        "run_id": str(uuid4()),
        "task_id": str(uuid4()),
        "run_target_id": str(uuid4()),
        "target_ip": inv.flow.dst,
        "asset_id": None,
        "candidate_id": candidate,
        "observation_candidate_id": candidate,
        "observation_asset_id": None,
        "run_status": "succeeded",
        "target_status": "succeeded",
        "started_at": inv.old.isoformat(),
        "completed_at": (inv.old + timedelta(minutes=2)).isoformat(),
        "coverage_complete": True,
        "finding_count": 1,
        "observation_id": str(uuid4()),
        "ip_address": inv.flow.dst,
        "protocol": "tcp",
        "port": inv.port,
        "service": uuid4().hex,
        "product": inv.remote_component,
        "product_version": None,
        "evidence_hash": digest(uuid4().hex),
        "evidence_summary": uuid4().hex,
        "first_observed_at": observed,
        "last_observed_at": observed,
        "id": str(uuid4()),
        "platform_rule_id": str(uuid4()),
        "severity": inv.rows[0]["severity"],
        "status": "open",
        "active": True,
        "observed_at": observed,
        "updated_at": observed,
        "component": inv.remote_component,
        "payload_digest": digest(uuid4().hex),
        "machine_observation_status": "observed",
        "instance": inv.instance,
        "source": "lyc" + uuid4().hex,
        "organization_id": str(uuid4()),
        "source_id": str(uuid4()),
    }
    scans = AsyncMock(spec=asset_platform.read_scans, return_value=([row.copy()], None))
    # Only the two read operations exist on the platform double.
    platform = SimpleNamespace(
        policy=lambda tenant_id: policy,
        read_identity=AsyncMock(wraps=inv.identity),
        read_scans=scans,
    )
    monkeypatch.setattr(asset_context, "asset_platform", platform)

    async def check_no_assets():
        async with inv.flow.read.transaction(inv.tenant, readonly=True) as store:
            for model in (Asset, AssetVulnerability):
                table = model.__table__
                result = await store.db.execute(
                    select(table.c.id).where(table.c.tenant_id == inv.tenant)
                )
                assert result.first() is None

    await check_no_assets()
    rid = await inv.run()
    basis, risk, links = await inv.basis(rid)
    await check_no_assets()
    scans.assert_awaited_once()
    platform.read_identity.assert_awaited_once()
    tenant, target, _, cursor = scans.await_args.args
    assert tenant == str(inv.tenant) and cursor is None
    assert target["normalized_value"] == inv.flow.dst
    assert target["protocol"] == row["protocol"] and target["port"] == inv.port
    assert not links
    (query,) = basis["queries"]
    assert query["mapping_status"] == "unregistered"
    assert query["sources"]["scans"] == "completed"
    (observation,) = query["scan_coverage"]["observations"]
    assert observation["match_reason"] == "matched"
    assert observation["evidence_hash"] == row["evidence_hash"]
    (ref,) = query["refs"]
    assert ref["applicability"] == "valid"
    (snapshot,) = ref["snapshot"]
    for key in ("run_target_id", "observation_id", "id", "platform_rule_id"):
        assert snapshot[key] == row[key]
    (finding,) = risk["findings"]
    assert finding["mapping_status"] == "unregistered"
    (wire,) = inv.wires
    assert inv.remote_component in wire
    assert "未登记" in wire
    assert row["run_target_id"] not in wire

    from app.socai2.case_preparation_contracts import ProactiveCaseCreate
    from app.socai2.proactive_assets import collect_background
    from test_socai2_proactive_http_pg import proactive_body

    scope = ProactiveCaseCreate.model_validate(proactive_body())
    evidence = {
        "logs": [],
        "alerts": [
            {
                "source_namespace": target["namespace"],
                "observations": {
                    "dst_endpoint.ip": inv.flow.dst,
                    "dst_endpoint.port": inv.port,
                    "connection_info.protocol_name": row["protocol"],
                    "event_time": inv.flow.event_time.isoformat(),
                },
            }
        ],
    }
    items, state = await collect_background(
        inv.flow.service, inv.tenant, scope, evidence
    )
    assert state == "matched" and items[0]["mapping_status"] == "unregistered"
    assert items[0]["findings"][0]["component"] == inv.remote_component
    assert scans.await_args.args[2] == inv.flow.event_time
    await check_no_assets()


async def test_registered_identity_at_observation(inventory):
    inv = inventory
    rid = await inv.run()
    basis, risk, links = await inv.basis(rid)
    assert links == {(uid, inv.platform_id) for uid in inv.asset_ids}
    (query,) = basis["queries"]
    assert query["mapping_status"] == "matched"
    assert sorted(item["applicability"] for item in query["refs"]) == [
        "service_mismatch",
        "stale",
        "valid",
        "valid",
    ]
    assert sorted(len(item["evidence_refs"]) for item in query["refs"]) == [1, 1, 1, 2]
    assert len(risk["findings"]) == 2
    assert len({item["finding_key"] for item in risk["findings"]}) == 2
    assert len(inv.wires) == 1
    wire = inv.wires[0]
    assert inv.local_component in wire
    assert wire.count(inv.remote_component) == 1
    assert inv.stale_component not in wire
    assert "is_exploited" not in wire
    assert all(link["external_id"] not in wire for link in inv.links)
    async with inv.flow.service.transaction(inv.tenant) as store:
        table = AssetVulnerability.__table__
        await store.db.execute(
            update(table)
            .where(*store.where(table, table.c.id == inv.finding_id))
            .values(remediated_at=await store.now())
        )
    second = await inv.run()
    later, risk2, links2 = await inv.basis(second)
    assert links2 == links
    assert sorted(item["applicability"] for item in later["queries"][0]["refs"]) == [
        "remediated",
        "service_mismatch",
        "stale",
        "valid",
    ]
    assert len(risk2["findings"]) == 1
    assert {item["finding_key"] for item in risk2["findings"]} < {
        item["finding_key"] for item in risk["findings"]
    }
    assert inv.local_component not in inv.wires[1]
    assert inv.remote_component in inv.wires[1]
    assert later != basis
    original, _, original_links = await inv.basis(rid)
    assert original == basis and original_links == links
    assert inv.registered_calls == 2


@pytest.mark.parametrize(
    "scenario",
    [
        "unproven",
        "conflict",
        "wrong_tenant",
        "failed",
        "expired",
        "reassigned",
        "empty",
    ],
)
async def test_unproven_or_conflicting_mapping(inventory, monkeypatch, scenario):
    inv = inventory
    if scenario == "unproven":
        for link in inv.links:
            link["external_id"] = uuid4().hex
    elif scenario == "conflict":
        inv.links[1]["platform_asset_id"] = str(uuid4())
    elif scenario == "expired":
        for link in inv.links:
            link["valid_to"] = inv.flow.event_time.isoformat()
    elif scenario == "reassigned":
        for link in inv.links:
            link["valid_from"] = (
                inv.flow.event_time + timedelta(microseconds=1)
            ).isoformat()
    elif scenario == "empty":
        inv.rows.clear()
        table = AssetVulnerability.__table__
        async with inv.flow.service.transaction(inv.tenant) as store:
            await store.db.execute(
                update(table)
                .where(*store.where(table, table.c.id == inv.finding_id))
                .values(remediated_at=await store.now())
            )
    elif scenario == "wrong_tenant":
        monkeypatch.setattr(asset_platform, "policy", _denied)
    else:
        inv.failed = True
    rid = await inv.run(available=False)
    basis, risk, links = await inv.basis(rid)
    assert inv.wires == []
    (query,) = basis["queries"]
    if scenario == "empty":
        assert links and inv.registered_calls == 1
        assert not risk["findings"]
        assert query["sources"]["platform"] == "empty"
    elif scenario == "failed":
        assert links and inv.registered_calls == 1
        assert len(risk["findings"]) == 1 and risk["gaps"]
        assert query["sources"]["platform"] not in {"completed", "empty"}
    else:
        assert not links and inv.registered_calls == 0
        assert not risk["findings"] and risk["gaps"]
        assert (
            query["mapping_status"]
            in {
                "unproven": {"unproven", "platform_only"},
                "conflict": {"conflict"},
                "expired": {"unproven"},
                "reassigned": {"unproven"},
                "wrong_tenant": {"unavailable"},
            }[scenario]
        )


def _denied(tenant_id):
    raise PermissionError("asset_platform_tenant_mismatch")


@pytest.mark.parametrize(
    "failure", ["disabled", "timeout", "other_namespace", "expired"]
)
async def test_independent_local(inventory, monkeypatch, failure):
    from pathlib import Path

    from app.socai2.case_preparation_contracts import ProactiveCaseCreate
    from app.socai2.proactive_assets import collect_background
    from test_socai2_proactive_http_pg import proactive_body

    inv = inventory
    monkeypatch.setenv(
        "SOCAI2_ASSET_LOCAL_PROFILE",
        str(
            Path(__file__).resolve().parents[3]
            / "deploy/local-investigation/asset-local-policy.json"
        ),
    )
    if failure != "timeout":
        monkeypatch.setattr(asset_platform, "policy", lambda tenant: _disabled())
    identity = AsyncMock(side_effect=TimeoutError)
    monkeypatch.setattr(asset_platform, "read_identity", identity)
    namespace = "fusion.v1"
    async with inv.flow.service.transaction(inv.tenant) as store:
        await store.db.execute(
            text("""
            UPDATE public.assets SET ip_addresses='{}'
            WHERE tenant_id=:tenant AND id=:other
        """),
            {"tenant": inv.tenant, "other": inv.asset_ids[1]},
        )
        await store.db.execute(
            text("""
            UPDATE public.assets SET metadata=metadata || jsonb_build_object('source_namespace', CAST(:ns AS text))
            WHERE tenant_id=:tenant AND id=:aid
        """),
            {
                "tenant": inv.tenant,
                "aid": inv.asset_ids[0],
                "ns": namespace if failure != "other_namespace" else uuid4().hex,
            },
        )
        if failure == "expired":
            await store.db.execute(
                text("""
                UPDATE public.assets SET metadata=metadata || jsonb_build_object('valid_to', CAST(:until AS text))
                WHERE tenant_id=:tenant AND id=:aid
            """),
                {
                    "tenant": inv.tenant,
                    "aid": inv.asset_ids[0],
                    "until": inv.flow.event_time.isoformat(),
                },
            )
    rid = await inv.run(available=False)
    basis, risk, links = await inv.basis(rid)
    (query,) = basis["queries"]
    assert not links and risk["gaps"] and inv.registered_calls == 0
    assert query["sources"]["platform"] == "not_queried"
    assert query["sources"]["identity"] == (
        "unknown" if failure == "timeout" else "disabled"
    )
    if failure in {"other_namespace", "expired"}:
        assert not risk["findings"] and not basis["model_items"]
        return
    assert query["sources"]["local"] == "completed"
    assert query["local_identity"]["source_namespace"] == namespace
    assert len(risk["findings"]) == len(basis["model_items"]) == 1
    assert basis["model_items"][0]["component"] == inv.local_component
    scope = ProactiveCaseCreate.model_validate(proactive_body())
    evidence = {
        "logs": [],
        "alerts": [
            {
                "source_namespace": namespace,
                "observations": {
                    "dst_endpoint.ip": inv.flow.dst,
                    "dst_endpoint.port": inv.port,
                    "connection_info.protocol_name": "tcp",
                    "event_time": inv.flow.event_time.isoformat(),
                },
            }
        ],
    }
    items, state = await collect_background(
        inv.flow.service, inv.tenant, scope, evidence
    )
    assert state == "partial" and items[0]["gaps"]
    assert items[0]["findings"][0]["component"] == inv.local_component
    assert items[0]["sources"]["platform"] == "not_queried"


def _disabled():
    raise NotImplementedError
