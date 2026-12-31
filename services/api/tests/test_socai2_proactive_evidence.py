"""Object identities, log-only evidence and guidance with no alert members."""

import json
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
import test_case_purpose_knowledge as kb
import test_socai2_knowledge_lifecycle_pg as lifecycle
from app.socai2 import knowledge_config, knowledge_source
from app.socai2.baseline_model_view import blocked_message
from app.socai2.baseline_store import StoreError, digest
from app.socai2.case_preparation_contracts import ProactiveObject
from app.socai2.investigation_plan import prepare_next
from app.socai2.model_errors import INPUT_CONTRACT_REJECTED
from app.socai2.proactive_evidence import _observation, match, model_observations
from sqlalchemy import text
from test_socai2_activity_flow_pg import PG_PROFILE
from test_socai2_proactive_http_pg import (
    assert_no_investigation,
    create_proactive,
    proactive_body,
    proactive_http,  # noqa: F401
    saved_plan,
)


def test_model_observations_keep_roles_and_check_content():
    facts = {
        "event_time": "2026-01-01T00:00:00Z",
        "actor.user.name": "analyst",
        "target_user.name": "user",
        "actor.process.file.hashes[1].value": "abc",
        "action": "read",
        "status_id": 0,
    }
    obj = {"type": "account", "role": "actor", "value": "analyst"}
    source = {
        "A1": {**facts, "class_uid": 3002, "category_uid": 3},
        "A2": {"objects": [{**obj, "path": "internal"}]},
    }
    assert blocked_message(json.dumps(source))
    view = model_observations(source)
    assert view == {"A1": facts, "A2": {"objects": [obj]}}
    assert not blocked_message(json.dumps({"observations": view}))
    assert "class_uid" in source["A1"] and "path" in source["A2"]["objects"][0]
    for unsafe in ('password=\'abcdefghijklmnop\'', '{"_raw": "log"}'):
        with pytest.raises(StoreError) as exc:
            model_observations({"A1": {**source["A1"], "action": unsafe}})
        assert exc.value.code == INPUT_CONTRACT_REJECTED


def test_process_observation_preserves_business_fields_without_forwarding_the_envelope():
    row = _observation({
        "activity_id": 0, "class_uid": 1007, "status": False,
        "process": {"cmd_line": "inventory --list", "pid": 0, "hashes": [{"value": "abc"}]},
        "actor": {"process": {"name": "launcher"}}, "extra": {"raw": "private"},
    }, [], "2026-01-01T00:00:00Z")
    view = model_observations({"L1": row})["L1"]
    assert view["process.cmd_line"] == "inventory --list" and view["process.pid"] == 0
    assert view["actor.process.name"] == "launcher" and view["process.hashes[0].value"] == "abc"
    assert view["status"] is False and "extra" not in view
    assert view["source_activity_label"] == {"code": 0, "event_class": 1007}
    with pytest.raises(StoreError) as exc:
        model_observations({"L1": {"process.cmd_line": "password='abcdefghijklmnop'"}})
    assert exc.value.code == INPUT_CONTRACT_REJECTED


def test_typed_observations():
    uid = str(uuid4())
    record = {
        "device": {"uid": uid},
        "actor": {"user": {"domain": "corp", "name": "reader"}},
        "process": {"uid": "p1", "file": {"path": "/srv/task"}},
        "src_endpoint": {"ip": "192.0.2.4", "port": 40000},
        "dst_endpoint": {"ip": "192.0.2.5", "port": 443},
        "connection_info": {"protocol_name": "TCP"},
    }
    for obj in (
        ProactiveObject(kind="account", domain="corp", account="reader"),
        ProactiveObject(kind="process", device_id=uid, instance_id="p1"),
        ProactiveObject(kind="file", device_id=uid, path="/srv/task"),
        ProactiveObject(
            kind="connection",
            src_ip="192.0.2.4",
            dst_ip="192.0.2.5",
            protocol="tcp",
            src_port=40000,
            dst_port=443,
        ),
    ):
        assert match(record, obj)
    assert not match(
        record, ProactiveObject(kind="account", domain="other", account="reader")
    )


def log_lake(tenant, body, *, matched=True):
    source = {
        "source_namespace": "lyc" + uuid4().hex,
        "mapping_version": "spirithub-ocsf-lake-v1",
    }

    event_id = str(uuid4())

    async def evidence(tenant_id, query):
        assert (
            tenant_id == tenant and query.source_namespace == source["source_namespace"]
        )
        if not matched:
            return []
        return [
            {
                **source,
                "event_id": event_id,
                "source_version": "1",
                "class_uid": 3002,
                "event_time": query.start.isoformat(),
                "ocsf_json": json.dumps(
                    {"device": {"uid": body["object"]["device_id"]}, "status_id": 1}
                ),
            }
        ]

    return SimpleNamespace(
        profile=SimpleNamespace(
            scopes=[{**source, "tenant_id": str(tenant)}], default_page_size=5
        ),
        evidence=evidence,
    )


@pytest.mark.asyncio
@pytest.mark.skipif(not PG_PROFILE, reason="isolated PG profile required")
async def test_log_only_scope_and_knowledge(proactive_http, monkeypatch):  # noqa: F811
    flow, client = proactive_http
    body = proactive_body()
    receipt = await create_proactive(client, body)
    flow.cid = UUID(receipt["case_id"])
    tenant, ident, vectors = flow.tenant, uuid4(), lifecycle.Index([])
    profile = kb.profile()
    purpose = profile.purposes["investigation_guidance"]
    fingerprint = digest(profile.model_dump(mode="json"))
    monkeypatch.setattr(knowledge_config, "configured", lambda: True)
    for module in (knowledge_config, knowledge_source):
        monkeypatch.setattr(module, "load", lambda: (profile, fingerprint))
    monkeypatch.setattr(knowledge_source, "Vectors", lambda _: vectors)
    doc = kb.document()
    async with flow.service.transaction(tenant) as store:
        await store.db.execute(
            text("""
            INSERT INTO public.aisoc_kb_documents
              (id,tenant_id,title,content,doc_kind,tags,chunk_index,chunk_total,created_at,updated_at)
            VALUES (:id,:tenant,:title,:content,:doc_kind,:tags,0,1,clock_timestamp(),clock_timestamp())
            """),
            {
                **doc,
                "tenant": tenant,
                "id": ident,
                "doc_kind": purpose.doc_kinds[0],
                "tags": [
                    purpose.tag,
                    profile.applicability.tag_prefix + "ocsf.class_uid=3002",
                ],
            },
        )
        await knowledge_source.index(store.db, tenant, [ident], vectors=vectors)

    lake = log_lake(tenant, body)

    async def planner(view):
        assert view["knowledge"] and list(view["observations"]) == ["L1"]
        assert not blocked_message(json.dumps(view, ensure_ascii=False))
        return {
            "questions": [
                {
                    "question": body["goal"],
                    "refs": ["L1"],
                    "next_step": "复核身份记录",
                    "evidence_needed": "会话记录",
                }
            ]
        }

    await prepare_next(flow.service, tenant, planner=planner, lake=lake)
    plan = await saved_plan(flow, client)
    assert plan["sources"] == {
        "logs": "matched",
        "alerts": "empty",
        "knowledge": "matched",
        "asset_background": "not_queried",
    }
    assert plan["model_status"] == "generated"
    assert "class_uid" in plan["observations"]["L1"]
    assert plan["logs"] == ["L1"] and plan["knowledge"] == ["K1"] and not plan["alerts"]
    await assert_no_investigation(flow)


@pytest.mark.asyncio
@pytest.mark.skipif(not PG_PROFILE, reason="isolated PG profile required")
async def test_two_targets_one_hit(proactive_http, monkeypatch):  # noqa: F811
    flow, client = proactive_http
    body = proactive_body()
    name = uuid4().hex
    await flow.add(
        flow.ports[0], device_uid=body["object"]["device_id"], device_name=name
    )
    body.update(
        time_from=flow.event_time.isoformat(),
        time_to=(flow.event_time + timedelta(minutes=1)).isoformat(),
        additional_objects=[{"kind": "asset", "address": name}],
    )
    receipt = await create_proactive(client, body)
    flow.cid = UUID(receipt["case_id"])
    monkeypatch.setattr(knowledge_config, "configured", lambda: False)
    await prepare_next(
        flow.service,
        flow.tenant,
        lake=SimpleNamespace(profile=SimpleNamespace(scopes=[])),
    )
    plan = await saved_plan(flow, client)
    (alert,) = plan["alerts"]
    assert set(alert["paths"]) == {"$.ocsf_json.device.uid", "$.ocsf_json.device.name"}
    await assert_no_investigation(flow, case_only=True)


@pytest.mark.asyncio
@pytest.mark.skipif(not PG_PROFILE, reason="isolated PG profile required")
async def test_address_background_without_observations(proactive_http, monkeypatch):  # noqa: F811
    from app.socai2 import asset_platform
    from test_asset_context import Inventory

    flow, client = proactive_http
    await flow.add(flow.ports[0])
    inv = Inventory(flow)
    await inv.seed()
    monkeypatch.setattr(asset_platform, "policy", inv.policy)
    monkeypatch.setattr(asset_platform, "read_identity", inv.identity)
    monkeypatch.setattr(asset_platform, "read_registered", inv.registered)
    monkeypatch.setattr(knowledge_config, "configured", lambda: False)
    body = proactive_body()
    body["object"] = {"kind": "asset", "address": flow.dst}
    body["time_from"] = (flow.event_time - timedelta(minutes=5)).isoformat()
    body["time_to"] = flow.event_time.isoformat()
    receipt = await create_proactive(client, body)
    flow.cid = UUID(receipt["case_id"])
    views = []

    async def planner(view):
        views.append(view)
        return {
            "questions": [
                {
                    "question": body["goal"],
                    "evidence_needed": "核实活动",
                    "next_step": "取得记录",
                    "refs": [],
                }
            ]
        }

    await prepare_next(
        flow.service,
        flow.tenant,
        planner=planner,
        lake=log_lake(flow.tenant, body, matched=False),
    )
    inv.links.clear()
    plan = await saved_plan(flow, client)
    assert plan["model_status"] == "generated" and not plan["observations"]
    (background,) = plan["asset_background"]
    assert background["mapping_status"] == "matched" and background["gaps"]
    assert background["target"] == flow.dst
    assert {f["component"] for f in background["findings"]} == {
        inv.local_component,
        inv.remote_component,
    }
    assert any(f["title"] for f in background["findings"])
    model = json.dumps(views[0]["asset_background"])
    assert inv.local_component in model and inv.remote_component in model
    assert all(
        key not in model
        for key in ("ref_id", "source", "snapshot", "asset_id", "payload_digest")
    )
    async with flow.read.transaction(flow.tenant, readonly=True) as store:
        basis = await store.db.scalar(
            text("""
            SELECT evidence->'asset_basis' FROM socai2.case_investigation_plans
             WHERE tenant_id=:tenant AND case_id=:cid AND plan_version=1
        """),
            {"tenant": flow.tenant, "cid": flow.cid},
        )
        assert {f["ref_id"] for f in background["findings"]} <= {
            r["ref_id"] for r in basis[0]["refs"]
        }


@pytest.mark.asyncio
@pytest.mark.skipif(not PG_PROFILE, reason="isolated PG profile required")
async def test_background_unavailable_allows_confirmation(proactive_http, monkeypatch):  # noqa: F811
    from app.socai2 import asset_platform
    from test_socai2_proactive_http_pg import CASES, prepare_scope

    flow, client = proactive_http
    body = proactive_body()
    body["object"] = {"kind": "asset", "address": flow.dst}
    receipt = await create_proactive(client, body)
    flow.cid = UUID(receipt["case_id"])

    def unavailable(tenant):
        raise NotImplementedError

    monkeypatch.setattr(asset_platform, "policy", unavailable)
    await prepare_scope(
        flow, monkeypatch, lake=log_lake(flow.tenant, body, matched=False)
    )
    plan = await saved_plan(flow, client)
    assert plan["sources"]["asset_background"] == "unavailable"
    (item,) = plan["asset_background"]
    assert item["gaps"] and not item["findings"] and not plan["observations"]
    response = await client.post(
        f"{CASES}/{flow.cid}/plan-start",
        json={
            "operation_key": str(uuid4()),
            "scope_version": plan["scope_version"],
            "plan_version": plan["plan_version"],
            "questions": ["核实原始活动记录"],
        },
    )
    assert response.status_code == 200 and response.json()["state"] == "accepted"
