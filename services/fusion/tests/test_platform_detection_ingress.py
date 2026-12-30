"""Isolated PG receiver transactions with the worker's Kafka producer replaced."""

import json
import os
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from app.core.config import settings
from app.models.alert import RawAlert
from app.services.delivery_recovery import DeliveryHold
from app.services.fusion_engine import FusionEngine
from app.workers.consumer import FusionWorker

from . import test_membership_ingress as membership
from . import test_process_delivery as delivery
from .test_platform_detection import detection

pytestmark = pytest.mark.asyncio
site = membership.site
reset_worker = delivery.reset_worker


async def setup_receiver(site, count):
    tenant, sink, conn = site
    message = detection(count)
    message["tenant_id"] = str(tenant)
    await conn.execute(
        """INSERT INTO public.connectors
           (id,tenant_id,name,connector_type,category,is_enabled,auth_config,connector_config,
            health_status,events_ingested,events_dropped,error_count,oauth_provisioned,
            oauth_refresh_failures,tags,created_at,updated_at)
           VALUES ($1,$2,$3,$3,$3,true,'{}','{}',$3,0,0,0,false,0,'[]',now(),now())""",
        UUID(message["connector_id"]), tenant, message["connector_type"],
    )
    worker = FusionWorker(FusionEngine(None, None), sink=sink)
    worker._producer = SimpleNamespace(send_and_wait=AsyncMock())
    return message, worker


def redeliver(message):
    new = deepcopy(message)
    new["field_metadata"]["platform_detection"]["delivery_id"] = str(uuid4())
    return new


async def find_receipt(conn, message):
    return await conn.fetchrow(
        "SELECT * FROM socai2.platform_detection_receipts WHERE delivery_id=$1",
        UUID(message["field_metadata"]["platform_detection"]["delivery_id"]),
    )


async def test_first_delivery_ordered_sources_and_duplicate_receipts(site):
    tenant, sink, conn = site
    message, worker = await setup_receiver(site, 203)
    await worker._process_message(message, settings.kafka_topic_alerts_raw)
    first = await find_receipt(conn, message)
    raw = RawAlert.model_validate(message)
    frozen = await membership.receipt(sink, raw)
    assert first["tenant_id"] == tenant and first["alert_id"] == raw.deterministic_id()
    assert first["connector_id"] == raw.connector_id and first["connector_type"] == raw.connector_type
    assert first["source_alert_id"] == raw.source_alert_id and first["source"] == raw.source
    assert first["alert_version"] == raw.raw_event["alert_version"]
    before = await membership.state(conn, tenant)
    assert before["alerts"] == before["alert_materials"] == before["membership_decisions"] == 1
    assert before["analysis_tasks"] == 2
    assert await worker.process_alert(raw) == frozen
    retry = redeliver(message)
    assert await worker.process_alert(RawAlert.model_validate(retry)) == frozen
    again = await find_receipt(conn, retry)
    assert first["delivery_id"] != again["delivery_id"]
    assert dict(again) == {**first, "delivery_id": again["delivery_id"]}
    assert await membership.state(conn, tenant) == before
    assert await conn.fetchval("SELECT count(*) FROM socai2.ingress_versions WHERE tenant_id=$1", tenant) == 1
    assert await conn.fetchval("SELECT count(*) FROM socai2.platform_detection_receipts") == 2
    material = await conn.fetchrow(
        "SELECT raw_json,source_scope FROM socai2.alert_materials WHERE tenant_id=$1", tenant
    )
    scope = json.loads(material["source_scope"])
    assert scope["complete"] and not scope["truncated"]
    sources = await conn.fetch("SELECT * FROM socai2.platform_detection_sources ORDER BY source_index")
    assert len(sources) == scope["retained_count"] == scope["received_count"] == 203
    expected = raw.raw_event["detection_sources"]
    assert json.loads(material["raw_json"])["raw_event"]["detection_sources"] == expected
    for index, (saved, original) in enumerate(zip(sources, expected, strict=True)):
        assert saved["source_index"] == index and saved["receipt_id"] == first["receipt_id"]
        assert saved["occurred_at"] == datetime.fromisoformat(original["occurred_at"])
        assert all(str(saved[key]) == value for key, value in original.items() if key != "occurred_at")


async def test_conflicts_never_acknowledged_and_shared_evidence_independent(site):
    tenant, sink, conn = site
    message, worker = await setup_receiver(site, 1)
    await worker._process_message(message, settings.kafka_topic_alerts_raw)
    first = await find_receipt(conn, message)
    before = await membership.state(conn, tenant)
    frozen = await membership.receipt(sink, RawAlert.model_validate(message))
    for index in range(2):
        conflict = redeliver(message)
        conflict["title"] = str(uuid4())
        conflict["raw_event"]["alert_version"] += index
        await worker._process_message(conflict, settings.kafka_topic_alerts_raw)
        assert await find_receipt(conn, conflict) is None
        assert await membership.state(conn, tenant) == {**before, "membership_conflicts": index + 1}
        assert await find_receipt(conn, message) == first
        assert await membership.receipt(sink, RawAlert.model_validate(message)) == frozen
        assert await conn.fetchval(
            """SELECT count(*) FROM socai2.membership_conflicts
               WHERE tenant_id=$1 AND source_reference->>'delivery_id'=$2
               AND (source_reference->>'alert_version')::int=$3""",
            tenant, conflict["field_metadata"]["platform_detection"]["delivery_id"],
            conflict["raw_event"]["alert_version"],
        ) == 1
    async with delivery.client_for(worker, tenant) as client:
        assert (await client.post("/process", json=conflict)).status_code == 409
    assert worker._producer.send_and_wait.await_count == 1
    second = redeliver(message)
    second["rule_id"], second["source_alert_id"] = str(uuid4()), str(uuid4())
    second["raw_event"]["match_id"] = str(uuid4())
    await worker._process_message(second, settings.kafka_topic_alerts_raw)
    other = await find_receipt(conn, second)
    assert first["alert_id"] != other["alert_id"] and first["receipt_id"] != other["receipt_id"]
    assert await conn.fetchval(
        """SELECT count(DISTINCT alert_id) FROM socai2.platform_detection_sources WHERE event_id=$1""",
        UUID(message["source_event_ids"][0]),
    ) == 2
    assert (await membership.state(conn, tenant))["alerts"] == 2


async def test_failed_binding_rolls_back_first_assignment_and_wrong_tenant_hidden(site):
    profile = os.getenv("SOCAI2_PREVIEW_TEST_PROFILE")
    if not profile:
        pytest.skip("explicit disposable reader profile required")
    tenant, _, conn = site
    message, worker = await setup_receiver(site, 1)
    await worker._process_message(message, settings.kafka_topic_alerts_raw)
    before = await membership.state(conn, tenant)
    collision = {**message, "source_alert_id": str(uuid4())}
    with pytest.raises(DeliveryHold):
        await worker._process_message(collision, settings.kafka_topic_alerts_raw)
    assert await membership.state(conn, tenant) == before
    wrong_tenant = uuid4()
    with pytest.raises(DeliveryHold):
        await worker._process_message({**redeliver(message), "tenant_id": str(wrong_tenant)},
                                      settings.kafka_topic_alerts_raw)
    assert worker._producer.send_and_wait.await_count == 1
    async with conn.transaction(readonly=True):
        await conn.fetchval("SELECT set_config('role',$1,true)", json.loads(Path(profile).read_text())["reader"])
        await conn.fetchval("SELECT set_config('app.current_tenant_id',$1,true)", str(tenant))
        assert (await find_receipt(conn, message))["source_alert_id"] == UUID(message["source_alert_id"])
        assert await conn.fetchval("SELECT count(*) FROM socai2.platform_detection_sources") == 1
        assert await conn.fetchval("SELECT count(*) FROM socai2.ingress_versions") == 1
        await conn.fetchval("SELECT set_config('app.current_tenant_id',$1,true)", str(wrong_tenant))
        assert await find_receipt(conn, message) is None
        assert not await conn.fetchval("SELECT count(*) FROM socai2.platform_detection_sources")
        assert not await conn.fetchval("SELECT count(*) FROM socai2.ingress_versions")
        assert not await conn.fetchval("SELECT count(*) FROM socai2.platform_detection_deliveries")


async def test_external_direct_alert_keeps_vendor_evidence_without_platform_receipt(site):
    tenant, sink, conn = site
    direct, worker = await setup_receiver(site, 1)
    direct["raw_event"]["platform_detection"] = direct.pop("field_metadata")["platform_detection"]
    await worker._process_message(direct, settings.kafka_topic_alerts_raw)
    raw = RawAlert.model_validate(direct)
    assert (await membership.receipt(sink, raw)).alert.raw_event == direct["raw_event"]
    assert (await membership.state(conn, tenant))["alerts"] == 1
    assert not await conn.fetchval("SELECT count(*) FROM socai2.platform_detection_receipts")
    assert not await conn.fetchval("SELECT count(*) FROM socai2.platform_detection_sources")
