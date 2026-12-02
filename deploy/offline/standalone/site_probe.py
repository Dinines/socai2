"""Fixed read-only probes, run by host Compose with the native service environment."""

import asyncio
import json
import os
import sys
import urllib.request
from pathlib import Path
from urllib.parse import unquote, urlsplit

import tomllib


def policy():
    return tomllib.loads(Path(os.environ["SOCAI2_INVESTIGATION_POLICY"]).read_text())


def http_json(url, timeout, *, key=None, payload=None):
    headers = {"Authorization": "Bearer " + key} if key else {}
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode()
    request = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=timeout) as response:
        return json.load(response)


async def postgres(name, timeout, stage):
    import asyncpg

    keys = ("DATABASE_URL", "SOCAI2_CASE_DATABASE_URL") if name == "pg-http" else ("DATABASE_URL", "UEBA_DATABASE_MIGRATION_URL")
    for key in keys:
        dsn = os.environ[key].replace("postgresql+asyncpg://", "postgresql://", 1)
        parsed = urlsplit(dsn)
        connection = await asyncpg.connect(dsn, timeout=timeout, command_timeout=timeout)
        try:
            actual = await connection.fetchrow("SELECT current_database(), current_user")
            assert tuple(actual) == (unquote(parsed.path[1:]), unquote(parsed.username))
            if stage in ("storage", "services") and key == "SOCAI2_CASE_DATABASE_URL":
                columns = await connection.fetch("""SELECT column_name, data_type, is_nullable,
                    has_column_privilege(current_user, 'public.aisoc_dead_letters', column_name, 'INSERT')
                    FROM information_schema.columns WHERE table_schema='public' AND table_name='aisoc_dead_letters'
                    AND column_name IN ('topic_partition','kafka_offset')""")
                assert {tuple(row) for row in columns} == {("topic_partition", "integer", "YES", True), ("kafka_offset", "bigint", "YES", True)}
        finally:
            await connection.close()


async def kafka(timeout, stage):
    from aiokafka.admin import AIOKafkaAdminClient
    from app.core.kafka_security import kafka_client_kwargs

    client = AIOKafkaAdminClient(bootstrap_servers=os.environ["KAFKA_BOOTSTRAP_SERVERS"], request_timeout_ms=int(timeout * 1000), **kafka_client_kwargs())
    try:
        await client.start()
        # Request all metadata, never name absent topics in a metadata request.
        # This avoids broker auto-creation while still checking the four targets.
        metadata = await client.describe_topics()
        actual = {row["topic"] for row in metadata}
        expected = {os.environ[key] for key in ("KAFKA_TOPIC_ALERTS_RAW", "KAFKA_TOPIC_ALERTS_FUSED", "KAFKA_TOPIC_RAW_EVENTS", "KAFKA_TOPIC_UEBA_ANOMALIES")}
        assert expected <= actual
        if stage in ("storage", "services"):
            for row in (row for row in metadata if row["topic"] in expected):
                assert row["error_code"] == 0 and row["partitions"]
                assert all(p["error_code"] == 0 and p["leader"] >= 0 and p["replicas"] and p["isr"] for p in row["partitions"])
    finally:
        await client.close()


def clickhouse(environment, timeout):
    from clickhouse_driver import Client

    client = Client(environment["CLICKHOUSE_HOST"], port=int(environment["CLICKHOUSE_PORT"]),
                    database=environment["CLICKHOUSE_DATABASE"], user=environment["CLICKHOUSE_USER"],
                    password=environment["CLICKHOUSE_PASSWORD"], connect_timeout=timeout, send_receive_timeout=timeout)
    try:
        assert client.execute("SELECT currentDatabase(), currentUser()") == [
            (environment["CLICKHOUSE_DATABASE"], environment["CLICKHOUSE_USER"])]
    finally:
        client.disconnect()


def tokenizer(model):
    selected = model["tokenizer"]
    assert selected["authentication"] == "none"
    body = http_json(selected["endpoint"], selected["timeout_seconds"],
                     payload={"model": selected["served_model"], "prompt": "hello"})
    assert type(body.get("count")) is int and body["count"] > 0
    assert body["max_model_len"] == model["context_tokens"]


async def knowledge(stage):
    from app.socai2.baseline_optional_sources import SourceUnavailable
    from app.socai2.knowledge_config import load
    from app.socai2.knowledge_vectors import Vectors

    profile, _ = load()
    if stage not in ("configured", "knowledge", "services"):
        raise ValueError("knowledge_probe_stage_invalid")
    if profile.vector.api_key_file:
        try:
            key = Path(profile.vector.api_key_file).resolve(strict=True)
            if (not key.is_relative_to(Path("/app/config").resolve())
                    or not key.is_file() or not key.read_text().strip()):
                raise ValueError
        except (OSError, ValueError):
            raise SourceUnavailable("knowledge_vector_credential_unavailable") from None
    if stage == "configured":
        return 0
    vectors = Vectors(profile)
    await vectors.embed(["Knowledge connection check."])
    info = await vectors.request("vector", "GET", vectors.collection, absent=True)
    if info is None:
        print("pending_index")
        return 3
    vectors.check_space(info)
    return 0


async def graph(stage):
    from app.db.neo4j import _identity_read_config, get_identity_read_session

    _identity_read_config()
    if stage == "configured":
        return 0
    if stage not in ("graph", "services"):
        raise ValueError("graph_probe_stage_invalid")
    async with get_identity_read_session() as session:
        result = await session.run("RETURN 1 AS ok")
        rows = await result.data()
        if rows != [{"ok": 1}] or type(rows[0]["ok"]) is not int:
            raise ValueError("graph_probe_response_invalid")
    return 0


def run(name, timeout, endpoint, stage):
    e = os.environ
    if name == "policy":
        from app.socai2.runtime_policy import load_policy
        load_policy(e["SOCAI2_INVESTIGATION_POLICY"])
        model = policy()["model"]
        assert (model["alias"], model["protocol"], model["schema_profile"]) == (e["OPENAI_MODEL"], e["SOCAI2_MODEL_PROTOCOL"], e["SOCAI2_MODEL_SCHEMA_PROFILE"])
    elif name == "pg-group":
        rows = json.loads(Path(endpoint).read_text())
        for row in rows:
            for key in ("PGSSLMODE", "PGSSLROOTCERT", "PGSSLCERT", "PGSSLKEY", "PGSSLCRL"):
                os.environ.pop(key, None)
            os.environ.update(row["environment"])
            asyncio.run(postgres(row["name"], timeout, "configured"))
    elif name.startswith("pg-"):
        asyncio.run(postgres(name, timeout, stage))
    elif name == "redis-group":
        from redis import Redis

        for row in json.loads(Path(endpoint).read_text()):
            with Redis.from_url(row["url"], socket_connect_timeout=timeout, socket_timeout=timeout) as client:
                assert client.ping() is True
    elif name.startswith("redis-"):
        from redis import Redis
        url = e["REDIS_URL"] if name == "redis-fusion" else Path("/run/secrets/analysis-redis-url").read_text().strip()
        with Redis.from_url(url, socket_connect_timeout=timeout, socket_timeout=timeout) as client:
            assert client.ping() is True
    elif name == "clickhouse-group":
        for row in json.loads(Path(endpoint).read_text()):
            clickhouse(row["environment"], timeout)
    elif name.startswith("lake-"):
        clickhouse(e, timeout)
    elif name == "kafka-group":
        for key in ("KAFKA_BOOTSTRAP_SERVERS", "KAFKA_SECURITY_PROTOCOL", "AISOC_ALLOW_CLEARTEXT_KAFKA",
                    "KAFKA_SSL_CAFILE", "KAFKA_SSL_CERTFILE", "KAFKA_SSL_KEYFILE", "KAFKA_SASL_MECHANISM",
                    "KAFKA_SASL_USERNAME", "KAFKA_SASL_PASSWORD"):
            e.pop(key, None)
        e.update(json.loads(Path(endpoint).read_text()))
        asyncio.run(asyncio.wait_for(kafka(timeout, "storage"), timeout=timeout))
    elif name == "kafka":
        asyncio.run(asyncio.wait_for(kafka(timeout, stage), timeout=timeout))
    elif name == "model-group":
        from app.socai2.runtime_policy import ModelPolicy

        document = json.loads(Path(endpoint).read_text())
        ModelPolicy.parse(document["model"])
        selected_timeout = min(timeout, document["request_timeout_seconds"])
        e.update(document["provider_environment"])
        run("provider", selected_timeout, "-", "configured")
        tokenizer(document["model"])
        if stage != "pending-gateway":
            e.update(document["gateway_environment"])
            run("gateway", selected_timeout, "-", "configured")
    elif name in ("knowledge-group", "knowledge"):
        if name == "knowledge-group":
            document = json.loads(Path(endpoint).read_text())
            environment = document["environment"]
            if (set(environment) != {"AISOC_AIRGAPPED", "AISOC_AIRGAP_ALLOWLIST"}
                    or not all(isinstance(value, str) for value in environment.values())):
                raise ValueError("knowledge_probe_environment_invalid")
            e.update(environment)
            e["SOCAI2_KNOWLEDGE_PROFILE"] = document["profile_path"]
        # Embedding and vector requests each use the explicit knowledge profile
        # timeout, independently of generation-model and query probe budgets.
        return asyncio.run(knowledge(stage))
    elif name in ("graph-group", "graph"):
        if name == "graph-group":
            document = json.loads(Path(endpoint).read_text())
            e["AISOC_IDENTITY_GRAPH_CONFIG_FILE"] = document["profile_path"]
        return asyncio.run(asyncio.wait_for(graph(stage), timeout=timeout))
    elif name == "provider":
        body = http_json(e["AISOC_LLM_API_BASE"].rstrip("/") + "/models", timeout, key=e.get("OPENAI_API_KEY"))
        assert e["AISOC_LLM_MODEL_DEEP"].removeprefix("openai/") in {row["id"] for row in body["data"]}
    elif name == "gateway":
        body = http_json(e["OPENAI_BASE_URL"].rstrip("/") + "/models", timeout, key=e["OPENAI_API_KEY"])
        assert e["OPENAI_MODEL"] in {row["id"] for row in body["data"]}
    elif name == "tokenizer":
        tokenizer(policy()["model"])
    elif name in ("http", "workbench"):
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(endpoint, timeout=timeout) as response:
            assert response.status == 200
    else:
        raise ValueError("unsupported_probe")


def main():
    raise SystemExit(run(sys.argv[1], float(sys.argv[2]), sys.argv[3], sys.argv[4]) or 0)


if __name__ == "__main__":
    main()
