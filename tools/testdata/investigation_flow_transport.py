"""One freshly identified observation. Run in a separate interpreter for Fusion's app."""

from __future__ import annotations

import json
import sys
from contextlib import AsyncExitStack
from datetime import datetime, timezone
from ipaddress import IPv4Address
from pathlib import Path
from uuid import UUID, uuid4

from alert_kafka import send_records, source_wire
from alert_scenarios import json_bytes, sha256
from fusion_probe import IsolatedRedis, configure_process, consume_exact, coordinate
from investigation_flow_site import DEPLOY, ROOT, save


def restrict(site):
    """Deny application network access beyond this run's private loopback forwards."""
    host = site["cfg"]["host"]
    ports = set(site["ports"].values())
    assert host == site["pg"]["host"] == "127.0.0.1"
    assert len(ports) == 3 and site["pg"]["port"] == site["ports"]["postgres"]

    def guard(event, args):
        if event == "socket.connect":
            addr = args[1]
            if not (isinstance(addr, tuple) and addr[0] == host and addr[1] in ports):
                raise PermissionError("non-fixture destination")
        if event == "socket.getaddrinfo" and args[0] not in {host, b"127.0.0.1", None}:
            raise PermissionError("unexpected DNS lookup")

    sys.addaudithook(guard)


def imports(output, stage):
    paths = set()
    for name, module in list(sys.modules.items()):
        file = getattr(module, "__file__", None)
        if not file:
            continue
        path = Path(file).resolve()
        if "site-packages" in path.parts:
            continue
        if path.is_relative_to(ROOT):
            paths.add(str(path.relative_to(ROOT)))
        elif name.split(".", 1)[0] in {
            "app",
            "investigation_http",
            "agents",
            "services",
        }:
            raise RuntimeError("project import outside the candidate")
    save(output / f"imports-{stage}.json", sorted(paths))


def observation(tenant):
    source = "lyc" + tenant.hex[:10]
    now = datetime.now(timezone.utc).isoformat()
    sender = str(IPv4Address("192.0.2.1") + tenant.int % 250)
    receiver = str(IPv4Address("198.51.100.1") + uuid4().int % 250)
    activity = {
        "class_uid": 4001,
        "activity_id": 1,
        "status_id": 2,
        "src_endpoint": {"ip": sender},
        "dst_endpoint": {"ip": receiver, "port": 443},
        "connection_info": {"protocol_name": "tcp"},
    }
    payload = {
        "id": str(uuid4()),
        "tenant_id": str(tenant),
        "source": source,
        "connector_type": source,
        "title": "网络连接",
        "event_time": now,
        "created_at": now,
        "src_ip": sender,
        "dst_ip": receiver,
        "ocsf_class_uid": activity["class_uid"],
        "raw_event": {"ocsf_event": activity},
        "source_event_ids": [str(uuid4())],
    }
    wire, canonical = source_wire(payload, str(tenant))
    assert {k for k, v in wire.items() if "lyc" in str(v)} == {
        "source",
        "connector_type",
    }
    return wire, canonical


class NoScoringModel:
    async def score(self, fused):
        return fused


async def ingress(site):
    from aiokafka import AIOKafkaConsumer, AIOKafkaProducer
    from aiokafka.admin import AIOKafkaAdminClient, NewTopic
    from aiokafka.structs import TopicPartition
    from redis.asyncio import Redis
    from sqlalchemy import URL

    restrict(site)
    out, tenant = Path(site["output"]), UUID(site["tenant"])
    cfg, ports, run = site["cfg"], site["ports"], site["run"]
    host = cfg["host"]
    raw, fused = [f"socai2.testdata.{run}.{topic}" for topic in ("raw", "fused")]
    prefix = f"socai2:testdata:{run}:"
    transport = {
        "bootstrap_servers": f"{host}:{ports['kafka']}",
        "security_protocol": "PLAINTEXT",
    }
    settings = {
        "DATABASE_URL": URL.create("postgresql+asyncpg", **site["pg"]).render_as_string(
            hide_password=False
        ),
        "REDIS_URL": f"redis://{host}:{ports['redis']}/0",
        "KAFKA_BOOTSTRAP_SERVERS": transport["bootstrap_servers"],
        "KAFKA_SECURITY_PROTOCOL": transport["security_protocol"],
        "KAFKA_TOPIC_ALERTS_RAW": raw,
        "KAFKA_TOPIC_ALERTS_FUSED": fused,
        "SOCAI_TESTDATA_REDIS_PREFIX": prefix,
        "AISOC_ALERT_STORE_SCHEMA": "socai2",
        **{
            k: str(DEPLOY / cfg["analysis"][k])
            for k in (
                "SOCAI2_ANALYSIS_TASKS_CONFIG_FILE",
                "SOCAI2_SUBJECT_RISK_CONFIG_FILE",
            )
        },
    }
    configure_process(settings, run)
    from app.core.config import settings as active
    from app.models.alert import RawAlert
    from app.services.correlator import Correlator
    from app.services.deduplicator import Deduplicator
    from app.services.delivery_recovery import restore_snapshot
    from app.services.fusion_engine import FusionEngine
    from app.services.socai2_sink import Socai2AlertSink
    from app.workers.consumer import FusionWorker

    assert active.alert_sink_enabled and active.alert_store_schema == "socai2"
    assert (
        active.database_url == settings["DATABASE_URL"]
        and active.redis_url == settings["REDIS_URL"]
    )
    assert (active.kafka_topic_alerts_raw, active.kafka_topic_alerts_fused) == (
        raw,
        fused,
    )
    assert not any(
        [
            active.event_promotion_enabled,
            active.lake_writer_enabled,
            active.rba_enabled,
            active.detection_engine_enabled,
            active.ueba_fusion_enabled,
            active.windowed_detection_enabled,
        ]
    )
    payload, canonical = observation(tenant)
    wire = json_bytes(payload)
    save(out / "wire.json", payload)
    alert = RawAlert.model_validate(payload)
    alert.id = alert.deterministic_id()
    assert str(alert.id) == canonical
    async with AsyncExitStack() as close:
        redis = Redis.from_url(
            active.redis_url, socket_connect_timeout=5, socket_timeout=5
        )
        close.push_async_callback(redis.aclose)
        assert await redis.ping() and not await redis.dbsize()
        wrapped = IsolatedRedis(redis, prefix)
        engine = FusionEngine(
            Deduplicator(wrapped), Correlator(wrapped), ml_scorer=NoScoringModel()
        )
        sink = Socai2AlertSink(active.database_url)
        await sink.start()
        close.push_async_callback(sink.stop)
        worker = FusionWorker(engine, sink=sink)
        admin = AIOKafkaAdminClient(**transport)
        close.push_async_callback(admin.close)
        await admin.start()
        assert not [t for t in await admin.list_topics() if not t.startswith("__")]
        await admin.create_topics([NewTopic(t, 1, 1) for t in (raw, fused)])
        readers = []
        for topic in (raw, fused):
            consumer = AIOKafkaConsumer(
                **transport, group_id=None, enable_auto_commit=False
            )
            close.push_async_callback(consumer.stop)
            await consumer.start()
            part = TopicPartition(topic, 0)
            consumer.assign([part])
            assert (await consumer.end_offsets([part]))[part] == 0
            consumer.seek(part, 0)
            readers.append(consumer)
        producer = AIOKafkaProducer(
            **transport,
            acks="all",
            enable_idempotence=True,
            value_serializer=lambda x: json.dumps(x).encode(),
        )
        close.push_async_callback(producer.stop)
        await producer.start()
        worker._producer = producer
        sent = await send_records(
            records=[
                {
                    "alert_id": payload["id"],
                    "predicted_canonical_alert_id": canonical,
                    "wire_sha256": sha256(wire),
                }
            ],
            values=[wire],
            tenant=str(tenant),
            topic=raw,
            receipt=out / "send.json",
            config=transport,
            timeout=cfg["transport_seconds"],
            request_timeout_ms=1000 * cfg["transport_seconds"],
            identity={"run_id": run},
        )
        assert (
            sent["status"] == "accepted_only"
            and sent["accepted"] == 1
            and not sent["cleanup_errors"]
        )
        (message,) = await consume_exact(readers[0], 1)
        assert message.value == wire and message.key == str(tenant).encode()
        assert coordinate(message) == sent["records"][0]["message"]
        await worker._process_message(json.loads(message.value), **coordinate(message))
        (event,) = await consume_exact(readers[1], 1)
        receipt = await sink.lookup_delivery(alert)
        assert (
            receipt.exists
            and receipt.alert_id == canonical
            and receipt.snapshot is not None
        )
        restored = restore_snapshot(receipt.snapshot, alert)
        assert json.loads(event.value) == {
            **restored.model_dump(mode="json"),
            "alert_row_id": canonical,
            "persist_outcome": "inserted",
        }
        assert event.offset == message.offset == 0 and await redis.dbsize() > 0
        save(
            out / "fusion.json",
            {
                "raw": coordinate(message),
                "fused": coordinate(event),
                "canonical": canonical,
                "message": json.loads(event.value),
                "cache_keys": len(wrapped.keys),
            },
        )
    imports(out, "fusion")
