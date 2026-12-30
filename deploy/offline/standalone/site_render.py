"""Derive native configuration files from one private standalone site document."""

import copy
import ipaddress
import json
import math
import re
from pathlib import Path
from urllib.parse import quote, urlencode, urlsplit
from uuid import UUID

import tomllib
from site_config import (
    APPLICATION_SECRETS,
    KAFKA_AUTH,
    KAFKA_TRANSPORT,
    ROLES,
    SCHEMA_VERSION,
    SiteImportError,
    env_text,
    read_env,
    read_json,
    read_secret,
    require,
    same,
)

DELETE = object()
ENV_FILES = tuple(
    name + ".env"
    for name in (
        "compose",
        "postgres",
        "redis",
        "clickhouse",
        "http",
        "dispatcher",
        "fusion",
        "ueba",
        "gateway",
    )
) + ("clickhouse-access/lake_reader.env", "clickhouse-access/lake_writer.env")
JSON_FILES = (
    tuple(
        "config/" + name + ".json"
        for name in (
            "analysis-aic-executors",
            "analysis-logging",
            "run-records",
            "analysis-tasks",
            "subject-risk",
            "case-allocation",
            "dispatcher",
            "context",
            "lake-storage",
            "lake-query",
        )
    )
    + tuple("workbench/" + name + ".json" for name in ("service", "upstream", "viewer"))
    + ("db-credentials.json", "topics.json")
)
MEMBERSHIP = "config/membership.json"
POLICY = "config/investigation-policy.toml"
SECRET_FILES = (
    "dispatch-secrets/analysis-database-url",
    "dispatch-secrets/analysis-redis-url",
)
FILES = (*ENV_FILES, *JSON_FILES, POLICY, *SECRET_FILES)
TLS_ENV = ("PGSSLROOTCERT", "PGSSLCERT", "PGSSLKEY", "PGSSLCRL")


def read_file(site, name):
    if name.startswith("clickhouse-access/") and not (site / name).exists():
        return {}
    if name == "dispatch-secrets/identity-graph.json":
        require((site / name).stat().st_mode & 0o077 == 0, "graph.profile_private_file")
    if name in ENV_FILES:
        values = read_env(site, name)
        if name == "compose.env":
            # The same absolute site may be reached through an OS directory alias.
            values["SITE_DIR"] = str(Path(values["SITE_DIR"]).resolve())
        return values
    if name in JSON_FILES or name in (MEMBERSHIP, "config/knowledge-profile.json", "dispatch-secrets/identity-graph.json"):
        return read_json(site, name)
    if name in SECRET_FILES:
        return read_secret(site, name)
    try:
        return tomllib.loads((site / name).read_text())
    except (OSError, ValueError):
        raise SiteImportError("site_config_unreadable: " + name) from None


def _host(host):
    require(
        isinstance(host, str) and bool(host) and not any(c in host for c in "/@?#\r\n"),
        "connections.host",
    )
    return "[" + host + "]" if ":" in host else host


def _port(port):
    require(type(port) is int and 0 < port < 65536, "connections.port")
    return port


def required_hosts(c):
    endpoints = [
        c["connections"]["llm_gateway"]["OPENAI_BASE_URL"],
        c["model"]["api_base"],
        c["model"]["tokenizer_url"],
    ]
    from site_knowledge import selection

    knowledge = selection(c)
    if knowledge is not None and knowledge["enabled"]:
        endpoints.extend(knowledge["profile"][part]["url"] for part in ("embedding", "vector"))
    hosts = []
    for value in endpoints:
        url = urlsplit(value)
        require(
            url.scheme in {"http", "https"}
            and url.hostname
            and not url.username
            and not url.password
            and not url.fragment,
            "model.endpoint",
        )
        hosts.append(url.hostname)
    return list(dict.fromkeys(hosts))


def pg_dsn(c, role, db, *, ssl_query=True):
    pg = c["connections"]["postgres"]
    options = pg["options"]
    require(
        options.keys() == {"sslmode"} and isinstance(options["sslmode"], str),
        "postgres.options",
    )
    user = quote(c["roles"][role], safe="")
    password = quote(c["credentials"]["database_roles"][role], safe="")
    result = f"postgresql+asyncpg://{user}:{password}@{_host(pg['host'])}:{_port(pg['port'])}/{quote(db, safe='')}"
    return result + ("?" + urlencode(options) if ssl_query else "")


def redis_url(c, consumer):
    redis = c["connections"]["redis"]
    require(redis["scheme"] in {"redis", "rediss"}, "redis.scheme")
    require(
        not {"host", "port", "username", "password", "db"} & redis["options"].keys(),
        "redis.options",
    )
    db = redis["databases"][consumer]
    require(type(db) is int and db >= 0, "redis.databases")
    user = quote(redis["username"], safe="")
    password = quote(c["credentials"]["redis_password"], safe="")
    suffix = "?" + urlencode(redis["options"]) if redis["options"] else ""
    return f"{redis['scheme']}://{user}:{password}@{_host(redis['host'])}:{_port(redis['port'])}/{db}{suffix}"


def lake_environment(c, role):
    lake = c["connections"]["clickhouse"]
    return {
        "CLICKHOUSE_HOST": lake["host"],
        "CLICKHOUSE_PORT": _port(lake["port"]),
        "CLICKHOUSE_DATABASE": c["lake_database"],
        "CLICKHOUSE_USER": c["roles"][role],
        "CLICKHOUSE_PASSWORD": c["credentials"]["database_roles"][role],
    }


def managed(c, site):
    """Field paths owned by the common configuration. All other fields stay in runtime."""
    from site_clickhouse import mode as clickhouse_mode
    from site_kafka import PUBLIC_ENV, public_environment
    from site_kafka import prepare_config as prepare_kafka
    from site_postgres import mode
    from site_redis import mode as redis_mode

    mode(c)
    redis_mode(c)
    clickhouse_mode(c)
    prepare_kafka(c, fresh=False)
    same("schema_version", c["schema_version"], SCHEMA_VERSION)
    ipaddress.ip_address(c["bind_address"])
    require(c["http_port"] != c["workbench_port"], "listener_ports")
    require(set(c["roles"]) == set(ROLES), "roles")
    require(
        all(
            isinstance(v, str) and re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", v)
            for v in (
                c["database"],
                c["ueba_database"],
                c["lake_database"],
                *c["roles"].values(),
            )
        ),
        "database_and_role_identifiers",
    )
    require(bool(re.fullmatch(r"[a-z0-9][a-z0-9_-]*", c["project"])), "project")
    for key in ("tenant_id", "actor_id"):
        UUID(c[key])
    credentials = c["credentials"]
    require(
        all(
            isinstance(credentials["database_roles"][role], str)
            and credentials["database_roles"][role]
            for role in ROLES
        ),
        "credentials.database_roles",
    )
    require(
        type(c["max_running_tasks"]) is int and c["max_running_tasks"] > 0,
        "max_running_tasks",
    )
    require(
        type(c["model"]["context_tokens"]) is int and c["model"]["context_tokens"] > 0,
        "model.context_tokens",
    )
    result = {name: {} for name in (*ENV_FILES, *JSON_FILES, POLICY)}

    def fields(name, values):
        result[name].update({(key,): value for key, value in values.items()})

    fields(
        "compose.env",
        {
            "COMPOSE_PROJECT_NAME": c["project"],
            "SITE_DIR": str(site.resolve()),
            "BIND_ADDRESS": c["bind_address"],
            "HTTP_PORT": _port(c["http_port"]),
            "WORKBENCH_PORT": _port(c["workbench_port"]),
        },
    )
    public = public_environment(c)
    fields("compose.env", {key: public.get(key, DELETE) for key in PUBLIC_ENV})
    fields(
        "db-credentials.json",
        {**credentials["database_roles"], "redis": credentials["redis_password"]},
    )
    fields(
        "postgres.env",
        {
            "POSTGRES_USER": c["roles"]["owner"],
            "POSTGRES_PASSWORD": credentials["database_roles"]["owner"],
        },
    )
    fields("redis.env", {"REDISCLI_AUTH": credentials["redis_password"]})
    fields(
        "clickhouse.env",
        {
            "CLICKHOUSE_DB": c["lake_database"],
            "CLICKHOUSE_USER": c["roles"]["lake_admin"],
            "CLICKHOUSE_PASSWORD": credentials["database_roles"]["lake_admin"],
        },
    )
    for name, role in (
        ("http.env", "lake_reader"),
        ("dispatcher.env", "lake_reader"),
        ("fusion.env", "lake_writer"),
        ("clickhouse-access/lake_reader.env", "lake_reader"),
        ("clickhouse-access/lake_writer.env", "lake_writer"),
    ):
        fields(name, lake_environment(c, role))
    fields(
        "http.env",
        {
            "DATABASE_URL": pg_dsn(c, "reader", c["database"]),
            "SOCAI2_CASE_DATABASE_URL": pg_dsn(c, "writer", c["database"]),
        },
    )
    for name in ("dispatcher.env", "fusion.env"):
        fields(name, {"DATABASE_URL": pg_dsn(c, "writer", c["database"])})
    fields(
        "ueba.env",
        {
            "DATABASE_URL": pg_dsn(c, "ueba", c["ueba_database"], ssl_query=False),
            "UEBA_DATABASE_MIGRATION_URL": pg_dsn(
                c, "ueba_owner", c["ueba_database"], ssl_query=False
            ),
        },
    )
    for service in ("http", "dispatcher", "fusion", "ueba"):
        explicit = c["connections"]["postgres"]["sslmode_environment"]
        fields(
            service + ".env",
            {
                "PGSSLMODE": c["connections"]["postgres"]["options"]["sslmode"]
                if service in explicit
                else DELETE
            },
        )
        tls = c["connections"]["postgres"]["tls_environment"][service]
        fields(service + ".env", {key: tls.get(key, DELETE) for key in TLS_ENV})
    fields("fusion.env", {"REDIS_URL": redis_url(c, "fusion")})
    result[SECRET_FILES[0]] = pg_dsn(c, "writer", c["database"], ssl_query=False)
    result[SECRET_FILES[1]] = redis_url(c, "dispatcher")
    kafka = c["connections"]["kafka"]
    require(set(kafka["transport"]) <= set(KAFKA_TRANSPORT), "kafka.transport")
    require(set(credentials["kafka"]) <= set(KAFKA_AUTH), "kafka.credentials")
    for service in ("fusion", "ueba"):
        fields(
            service + ".env",
            {
                **{k: kafka["transport"].get(k, DELETE) for k in KAFKA_TRANSPORT},
                **{k: credentials["kafka"].get(k, DELETE) for k in KAFKA_AUTH},
                "KAFKA_CONSUMER_GROUP": kafka["groups"][service],
            },
        )
    topics = kafka["topics"]
    require(
        set(topics) == {"alerts.raw", "alerts.fused", "raw_events", "ueba.anomalies"},
        "kafka.topics",
    )
    fields("topics.json", topics)
    fields(
        "fusion.env",
        {
            "KAFKA_TOPIC_ALERTS_RAW": topics["alerts.raw"],
            "KAFKA_TOPIC_ALERTS_FUSED": topics["alerts.fused"],
            "KAFKA_TOPIC_RAW_EVENTS": topics["raw_events"],
            "KAFKA_TOPIC_UEBA_ANOMALIES": topics["ueba.anomalies"],
        },
    )
    fields(
        "ueba.env",
        {
            "KAFKA_INPUT_TOPIC": topics["raw_events"],
            "KAFKA_OUTPUT_TOPIC": topics["ueba.anomalies"],
        },
    )
    llm = c["connections"]["llm_gateway"]
    from site_models import prepare_config as prepare_models

    prepare_models(c, fresh=False)
    fields(
        "gateway.env",
        {
            "LITELLM_MASTER_KEY": credentials["gateway_master_key"],
            "OPENAI_API_KEY": credentials["upstream_api_key"],
            "AISOC_LLM_API_BASE": c["model"]["api_base"],
            "AISOC_LLM_MODEL_FAST": "openai/" + c["model"]["served_model"],
            "AISOC_LLM_MODEL_DEEP": "openai/" + c["model"]["served_model"],
            "AISOC_LITELLM_REQUEST_TIMEOUT": llm["request_timeout_seconds"],
        },
    )
    allowlist = ",".join(
        dict.fromkeys([*required_hosts(c), *c["model"].get("extra_allowed_hosts", [])])
    )
    for name in ("http.env", "dispatcher.env"):
        fields(
            name,
            {
                **{
                    k: llm[k]
                    for k in (
                        "OPENAI_BASE_URL",
                        "OPENAI_MODEL",
                        "SOCAI2_MODEL_PROTOCOL",
                        "SOCAI2_MODEL_SCHEMA_PROFILE",
                    )
                },
                **{k: credentials["application"][k] for k in APPLICATION_SECRETS},
                "OPENAI_API_KEY": credentials["gateway_master_key"],
                "AISOC_AIRGAP_ALLOWLIST": allowlist,
                "SOCAI2_SERVICE_DATABASE_NAME": c["database"],
                "SOCAI2_LAKE_DATABASE": c["lake_database"],
            },
        )
    from site_knowledge import CONTAINER_PROFILE, ENV_KEYS, selection

    knowledge = selection(c)
    if knowledge is not None:
        fields("dispatcher.env", {
            ENV_KEYS[0]: str(knowledge["enabled"]).lower(),
            ENV_KEYS[1]: CONTAINER_PROFILE if knowledge["enabled"] else DELETE,
        })
    from site_graph import CONTAINER_PROFILE as GRAPH_PATH
    from site_graph import ENV_KEYS as GRAPH_ENV
    from site_graph import selection as graph_selection

    graph = graph_selection(c)
    if graph is not None:
        fields("dispatcher.env", {
            GRAPH_ENV[0]: str(graph["enabled"]).lower(),
            GRAPH_ENV[1]: GRAPH_PATH if graph["enabled"] else DELETE,
        })
    fields(
        "config/context.json",
        {k: c[k] for k in ("tenant_id", "actor_id", "actor_name")},
    )
    fields("config/dispatcher.json", {"tenant_id": c["tenant_id"]})
    result["config/dispatcher.json"].update(
        {
            ("dispatch", "namespace"): c["dispatch_namespace"],
            ("dispatch", "max_running_tasks"): c["max_running_tasks"],
            ("database_connect_args", "ssl"): c["connections"]["postgres"]["options"][
                "sslmode"
            ],
        }
    )
    fields("config/lake-storage.json", {"database": c["lake_database"]})
    fields("config/lake-query.json", {"database": c["lake_database"]})
    result["config/lake-query.json"].update(
        {
            ("scopes", 0, "tenant_id"): c["tenant_id"],
            ("scopes", 0, "source_namespace"): c["source_namespace"],
        }
    )
    result[POLICY].update(
        {
            ("model", "context_tokens"): c["model"]["context_tokens"],
            ("model", "tokenizer", "endpoint"): c["model"]["tokenizer_url"],
            ("model", "tokenizer", "served_model"): c["model"]["served_model"],
        }
    )
    fields(
        "workbench/service.json",
        {"environment_label": c["project"], **c["connections"]["workbench"]},
    )
    fields(
        "workbench/upstream.json",
        {
            "environment_label": c["project"],
            "tenant_id": c["tenant_id"],
            "base_url": c["connections"]["investigation_http"]["base_url"],
        },
    )
    return result


def parent_at(document, path):
    parent = document
    for key in path[:-1]:
        parent = parent[key]
    return parent


def capture_runtime(site, c):
    c["connections"]["postgres"]["sslmode_environment"] = [
        service
        for service in ("http", "dispatcher", "fusion", "ueba")
        if "PGSSLMODE" in read_env(site, service + ".env")
    ]
    hosts = required_hosts(c)
    allow = same(
        "application.allowlist",
        *(
            read_env(site, name)["AISOC_AIRGAP_ALLOWLIST"]
            for name in ("http.env", "dispatcher.env")
        ),
    )
    c["model"]["extra_allowed_hosts"] = [
        h for h in allow.split(",") if h and h not in hosts
    ]
    runtime = {}
    for name, paths in managed(c, site).items():
        if name in SECRET_FILES:
            continue
        contents = read_file(site, name)
        for path in paths:
            parent = parent_at(contents, path)
            parent.pop(path[-1], None)
        runtime[name] = contents
    if "SOCAI2_MEMBERSHIP_CONFIG_FILE" in runtime["fusion.env"]:
        runtime[MEMBERSHIP] = read_file(site, MEMBERSHIP)
    return runtime


def render(c, site):
    runtime = c["runtime"]
    expected = set(FILES) - set(SECRET_FILES)
    output = {}
    # Keep older sites importable without silently selecting a trust policy.
    if "SOCAI2_MEMBERSHIP_CONFIG_FILE" in runtime.get("fusion.env", {}):
        expected.add(MEMBERSHIP)
    require(set(runtime) == expected, "runtime.files")
    if MEMBERSHIP in runtime:
        output[MEMBERSHIP] = copy.deepcopy(runtime[MEMBERSHIP])
    for name, paths in managed(c, site).items():
        if name in SECRET_FILES:
            output[name] = paths
            continue
        contents = copy.deepcopy(runtime[name])
        for path, value in paths.items():
            parent = parent_at(contents, path)
            require(path[-1] not in parent, "runtime.duplicate_common_field: " + name)
            if value is not DELETE:
                parent[path[-1]] = str(value) if name in ENV_FILES else value
        output[name] = contents
    from site_knowledge import PROFILE, selection

    knowledge = selection(c)
    if knowledge is not None and knowledge["profile"] is not None:
        output[PROFILE] = copy.deepcopy(knowledge["profile"])
    from site_graph import PROFILE as GRAPH_PROFILE
    from site_graph import selection as graph_selection

    graph = graph_selection(c)
    if graph is not None and graph["profile"] is not None:
        output[GRAPH_PROFILE] = copy.deepcopy(graph["profile"])
    return output


def sync_model_policy(c):
    """Keep the existing policy representation aligned with its configured caller."""
    gateway = c["connections"]["llm_gateway"]
    policy = c["runtime"][POLICY]["model"]
    for key, variable in (
        ("alias", "OPENAI_MODEL"),
        ("protocol", "SOCAI2_MODEL_PROTOCOL"),
        ("schema_profile", "SOCAI2_MODEL_SCHEMA_PROFILE"),
    ):
        policy[key] = gateway[variable]


def _toml_value(value):
    if isinstance(value, str) or type(value) in (bool, int):
        return json.dumps(value, ensure_ascii=False)
    if type(value) is float and math.isfinite(value):
        return repr(value)
    if isinstance(value, list):
        return "[" + ", ".join(_toml_value(v) for v in value) + "]"
    if isinstance(value, dict):
        return (
            "{ "
            + ", ".join(
                json.dumps(k) + " = " + _toml_value(v) for k, v in value.items()
            )
            + " }"
        )
    raise SiteImportError("site_config_invalid: policy.value_type")


def encode(name, value):
    if name in SECRET_FILES:
        return value.encode()
    if name in ENV_FILES:
        for item in value.values():
            require(
                isinstance(item, str) and not any(c in item for c in "\x00\r\n"),
                "env.value: " + name,
            )
        return env_text(value).encode()
    if name in JSON_FILES or name in (MEMBERSHIP, "config/knowledge-profile.json", "dispatch-secrets/identity-graph.json"):
        return (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode()
    # Inline tables are native TOML and keep the complete parsed policy structure.
    text = (
        "\n".join(json.dumps(k) + " = " + _toml_value(v) for k, v in value.items())
        + "\n"
    )
    require(tomllib.loads(text) == value, "policy.roundtrip")
    return text.encode()
