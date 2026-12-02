"""Send one normalized behavior event and check both standalone consumers."""

import argparse
import json
import os
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4


def behavior_event(tenant, source):
    if not source.startswith("lyc"):
        raise ValueError("use a lyc test source")
    event_id = str(uuid4())
    return {
        "schema_version": "v1",
        "tenant_id": str(UUID(tenant)),
        "event_id": event_id,
        "source": source,
        "connector_type": source,
        "ocsf_event": {
            "metadata": {"uid": event_id},
            "class_uid": 3002,
            "activity_id": 1,
            "activity_name": "Logon",
            "status": "Success",
            "severity_id": 1,
            "time": datetime.now(timezone.utc).isoformat(),
            "user": {"name": "operator-" + event_id},
        },
    }


FUSION_VALIDATE = """
import json, os, sys
from app.services.event_schema import validate_event
from app.services.lake_writer import event_to_row
event = json.load(sys.stdin)
topic = os.environ["KAFKA_TOPIC_RAW_EVENTS"]
assert validate_event(topic, event, raw_events_topic=topic, alerts_raw_topic=os.environ["KAFKA_TOPIC_ALERTS_RAW"]).ok
assert event_to_row(event)["event_id"] == event["event_id"]
"""

UEBA_VALIDATE = """
import json, sys
from app.services.feature_extraction import extract
event = json.load(sys.stdin)
result = extract(event)
assert result and result.source_event_id == event["event_id"] and result.features
assert result.entity_id == event["ocsf_event"]["user"]["name"]
"""

SEND = """
import asyncio, json, os, sys
from aiokafka import AIOKafkaProducer
from app.core.kafka_security import kafka_client_kwargs
async def publish():
    producer = AIOKafkaProducer(bootstrap_servers=os.environ["KAFKA_BOOTSTRAP_SERVERS"],
                                enable_idempotence=True, acks="all", **kafka_client_kwargs())
    await producer.start()
    try:
        ack = await asyncio.wait_for(producer.send_and_wait(os.environ["KAFKA_TOPIC_RAW_EVENTS"],
                                                           value=sys.stdin.buffer.read()), 30)
        print(json.dumps({"topic": ack.topic, "partition": ack.partition, "offset": ack.offset}))
    finally:
        await producer.stop()
asyncio.run(publish())
"""

LAKE_READ = """
import json, os, sys
from clickhouse_driver import Client
event = json.load(sys.stdin)
env = os.environ
client = Client(env["CLICKHOUSE_HOST"], port=int(env["CLICKHOUSE_PORT"]), database=env["CLICKHOUSE_DATABASE"],
                user=env["CLICKHOUSE_USER"], password=env["CLICKHOUSE_PASSWORD"])
keys = {name: event[name] for name in ("tenant_id", "event_id")}
count, = client.execute("SELECT count() FROM raw_events WHERE tenant_id=%(tenant_id)s AND event_id=%(event_id)s", keys)[0]
print(count)
"""


def run(site, receipts, wait_seconds):
    from site_config import collect
    from site_kafka import compose_environment, compose_files

    config = json.loads((site / "site.json").read_bytes())
    composition_config = config if config.get("schema_version") else collect(site, config)
    here = Path(__file__).resolve().parent
    selected_compose = compose_files(composition_config, here)
    environment = {**os.environ, **compose_environment(composition_config, site, here)}
    topic = json.loads((site / "topics.json").read_bytes())["raw_events"]
    event = behavior_event(config["tenant_id"], config["source_namespace"])
    wire = json.dumps(event).encode()
    receipts.mkdir(mode=0o700)
    (receipts / "behavior.json").write_bytes(wire)
    dc = [
        "docker",
        "compose",
        "--env-file",
        site / "compose.env",
        *(arg for path in selected_compose for arg in ("-f", path)),
        "exec",
        "-T",
    ]

    def execute(label, args, data=wire):
        result = subprocess.run(
            [*dc, *args], input=data, capture_output=True, check=False, env=environment
        )
        (receipts / (label + ".err")).write_bytes(result.stderr)
        (receipts / (label + ".out")).write_bytes(result.stdout)
        if result.returncode:
            raise SystemExit(f"Stopped at {label}; see the private receipt directory")
        return result.stdout.strip()

    execute("fusion-validate", ["fusion", "python", "-c", FUSION_VALIDATE])
    execute("ueba-validate", ["ueba", "python", "-c", UEBA_VALIDATE])
    # This standalone profile creates a single partition per topic.
    for svc in ("fusion", "ueba"):
        route = json.loads(
            execute(
                svc + "-kafka-route",
                [
                    svc,
                    "python",
                    "-c",
                    "import json,os; print(json.dumps([os.environ['KAFKA_BOOTSTRAP_SERVERS'], os.environ['KAFKA_CONSUMER_GROUP']]))",
                ],
                b"",
            )
        )
        members = execute(
            svc + "-members",
            [
                "kafka",
                "kafka-consumer-groups",
                "--bootstrap-server",
                route[0],
                "--describe",
                "--group",
                route[1],
                "--members",
                "--verbose",
            ],
            b"",
        )
        if (topic + "(0)").encode() not in members:
            raise SystemExit(f"{svc} has no assigned behavior partition")
    (receipts / "send-started").touch(exist_ok=False)
    ack = json.loads(execute("kafka-ack", ["fusion", "python", "-c", SEND]))
    if ack["topic"] != topic or ack["partition"] != 0 or ack["offset"] < 0:
        raise SystemExit("Missing Kafka acknowledgement")
    deadline = time.monotonic() + wait_seconds
    while True:
        lake = execute("lake", ["investigation-http", "python", "-c", LAKE_READ])
        baseline = execute(
            "ueba-baseline",
            [
                "postgres",
                "psql",
                "-XwAtq",
                "-v",
                "ON_ERROR_STOP=1",
                "-U",
                config["roles"]["owner"],
                "-d",
                config["ueba_database"],
                "-v",
                "tenant=" + event["tenant_id"],
                "-v",
                "entity=" + event["ocsf_event"]["user"]["name"],
            ],
            b"SELECT count(*) FROM public.ueba_entity_baselines WHERE tenant_id=:'tenant'::uuid AND entity_type='user' AND entity_id=:'entity';",
        )
        if lake == b"1" and baseline == b"1":
            print(
                "Kafka acknowledged the event; Fusion lake row and UEBA entity baseline verified"
            )
            return
        if time.monotonic() >= deadline:
            raise SystemExit(
                "Consumer readback incomplete; preserve the ACK and receipts"
            )
        time.sleep(2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", required=True, type=Path)
    parser.add_argument(
        "--receipts",
        required=True,
        type=Path,
        help="new private directory for this single send",
    )
    parser.add_argument("--wait-seconds", type=int, default=60)
    args = parser.parse_args()
    os.umask(0o077)
    run(args.site.resolve(strict=True), args.receipts, args.wait_seconds)
