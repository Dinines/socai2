"""Import a generated standalone site's saved settings without reconfiguring it."""

import copy
import json
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit

import tomllib

SCHEMA_VERSION = "socai2.site.v1"
APPLIED = "receipts/applied-site.json"
ROLES = (
    "owner",
    "reader",
    "writer",
    "ueba_owner",
    "ueba",
    "lake_admin",
    "lake_reader",
    "lake_writer",
)
APPLICATION_SECRETS = (
    "AISOC_CREDENTIAL_KEY",
    "SECRET_KEY",
    "JWT_SECRET",
    "METRICS_TOKEN",
    "REALTIME_INTERNAL_TOKEN",
    "AISOC_REALTIME_JWT_SECRET",
)
KAFKA_TRANSPORT = (
    "KAFKA_BOOTSTRAP_SERVERS",
    "KAFKA_SECURITY_PROTOCOL",
    "AISOC_ALLOW_CLEARTEXT_KAFKA",
    "KAFKA_SSL_CAFILE",
    "KAFKA_SSL_CERTFILE",
    "KAFKA_SSL_KEYFILE",
    "KAFKA_SASL_MECHANISM",
)
KAFKA_AUTH = ("KAFKA_SASL_USERNAME", "KAFKA_SASL_PASSWORD")


class SiteImportError(ValueError):
    """A field-only diagnostic: never include connection or credential values."""


def require(condition, field):
    if not condition:
        raise SiteImportError(f"site_import_mismatch: {field}")


def same(field, *values):
    require(bool(values) and all(v == values[0] for v in values), field)
    return values[0]


def read_json(site, name):
    try:
        value = json.loads((site / name).read_bytes())
        require(isinstance(value, dict), name)
        return value
    except (OSError, ValueError):
        raise SiteImportError(f"site_import_unreadable: {name}") from None


def read_env(site, name):
    """Read generated literal env files, retaining Compose semantics for legacy quotes."""
    try:
        lines = (site / name).read_text().splitlines()
    except (OSError, UnicodeError):
        raise SiteImportError(f"site_import_unreadable: {name}") from None
    values = {}
    for line in lines:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        match = re.fullmatch(r"([A-Z][A-Z0-9_]*)=(.*)", line)
        require(match is not None, name + ".env_syntax")
        key, encoded = match.groups()
        require(key not in values and "\x00" not in encoded, name + ".env_syntax")
        if encoded.startswith('"'):
            try:
                value = json.loads(encoded)
            except ValueError:
                raise SiteImportError(
                    "site_import_invalid: " + name + ".env_syntax"
                ) from None
            require(
                isinstance(value, str)
                and "$" not in value.replace("$$", "")
                and encoded == json.dumps(value, ensure_ascii=False),
                name + ".env_syntax",
            )
            values[key] = value.replace("$$", "$")
        else:
            require(encoded.startswith("'"), name + ".env_syntax")
            chars, escaped, closed = [], False, False
            for index, char in enumerate(encoded[1:], 1):
                if char == "'":
                    if escaped:
                        chars.append(char)
                        escaped = False
                    else:
                        require(index == len(encoded) - 1, name + ".env_syntax")
                        closed = True
                        break
                elif char == "\\" and not escaped:
                    escaped = True
                else:
                    if escaped:
                        chars.append("\\")
                        escaped = False
                    chars.append(char)
            require(closed, name + ".env_syntax")
            values[key] = "".join(chars)
        require(
            all(ord(c) >= 32 and ord(c) != 127 for c in values[key]),
            name + ".env_syntax",
        )
    return values


def env_text(values):
    """Double quotes escape slashes; doubled dollars prevent Compose interpolation."""
    lines = []
    for key, value in values.items():
        require(
            isinstance(key, str) and re.fullmatch(r"[A-Z][A-Z0-9_]*", key), "env.key"
        )
        value = str(value)
        # JSON emits Unicode escapes for some controls that Compose does not
        # decode. Refuse them instead of changing the value in the container.
        require(all(ord(c) >= 32 and ord(c) != 127 for c in value), "env.value")
        lines.append(
            key + "=" + json.dumps(value, ensure_ascii=False).replace("$", "$$") + "\n"
        )
    return "".join(lines)


def read_secret(site, name):
    try:
        return (site / name).read_text().strip()
    except (OSError, UnicodeError):
        raise SiteImportError(f"site_import_unreadable: {name}") from None


def connection(url, field, schemes):
    try:
        parsed = urlsplit(url)
        require(parsed.scheme in schemes, field + ".scheme")
        require(bool(parsed.hostname) and parsed.port is not None, field + ".endpoint")
        require(not parsed.fragment, field + ".fragment")
        options = parse_qsl(parsed.query, keep_blank_values=True, strict_parsing=True)
        require(len(dict(options)) == len(options), field + ".options")
        return parsed, dict(options)
    except SiteImportError:
        raise
    except (ValueError, TypeError, AttributeError):
        raise SiteImportError(f"site_import_invalid: {field}") from None


def postgres_connection(url, sslmode, role, database, site_config, passwords, field):
    parsed, options = connection(url, field, {"postgresql", "postgresql+asyncpg"})
    # The installed generator emits sslmode only. A query can otherwise replace
    # authority credentials/target in the driver, so do not infer its precedence.
    require(options.keys() <= {"sslmode"}, field + ".options")
    same(
        field + ".username", unquote(parsed.username or ""), site_config["roles"][role]
    )
    same(field + ".password", unquote(parsed.password or ""), passwords[role])
    same(field + ".database", unquote(parsed.path.removeprefix("/")), database)
    if "sslmode" in options and sslmode is not None:
        same(field + ".sslmode", options["sslmode"], sslmode)
    options.setdefault("sslmode", sslmode)
    require(
        isinstance(options["sslmode"], str) and bool(options["sslmode"]),
        field + ".sslmode",
    )
    return {"host": parsed.hostname, "port": parsed.port, "options": options}


def redis_connection(url, passwords, field):
    parsed, options = connection(url, field, {"redis", "rediss"})
    # These query keys override URL identity in redis-py. Do not mis-import them.
    require(
        not {"host", "port", "username", "password", "db"} & options.keys(),
        field + ".options",
    )
    same(field + ".password", unquote(parsed.password or ""), passwords["redis"])
    db = parsed.path.removeprefix("/")
    require(db.isdecimal(), field + ".database")
    return {
        "scheme": parsed.scheme,
        "host": parsed.hostname,
        "port": parsed.port,
        "username": unquote(parsed.username or ""),
        "options": options,
    }, int(db)


def collect(site, original, *, expected_site=None):
    """Only read saved files. No environment fallback, network, or password generation."""
    config = copy.deepcopy(original)
    require(config.get("schema_version") in (None, SCHEMA_VERSION), "schema_version")
    passwords = read_json(site, "db-credentials.json")
    require(set(config["roles"]) == set(ROLES), "roles")
    require(set(passwords) == {*ROLES, "redis"}, "db-credentials.json.keys")
    require(
        all(isinstance(v, str) and v for v in passwords.values()),
        "db-credentials.json.values",
    )
    env = {
        name: read_env(site, name + ".env")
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
    }
    dispatch = read_json(site, "config/dispatcher.json")
    if "response_advice_policy_file" in dispatch:
        same("http.SOCAI2_RESPONSE_ADVICE_POLICY_FILE",
             env["http"].get("SOCAI2_RESPONSE_ADVICE_POLICY_FILE"),
             dispatch["response_advice_policy_file"])
    require(
        isinstance(dispatch["database_connect_args"], dict),
        "dispatcher.database_connect_args",
    )
    require(
        dispatch["database_connect_args"].keys()
        <= {"ssl", "timeout", "server_settings"},
        "dispatcher.database_connect_args",
    )
    server_settings = dispatch["database_connect_args"].get("server_settings", {})
    require(
        isinstance(server_settings, dict)
        and server_settings.keys() <= {"statement_timeout", "lock_timeout"}
        and all(isinstance(value, str) for value in server_settings.values()),
        "dispatcher.database_connect_args.server_settings",
    )
    for service in ("http", "dispatcher"):
        same(
            service + ".SOCAI2_SERVICE_DATABASE_NAME",
            env[service]["SOCAI2_SERVICE_DATABASE_NAME"],
            config["database"],
        )
        for variable, path in (
            ("SOCAI2_HTTP_CONTEXT_FILE", "/app/config/context.json"),
            ("SOCAI2_INVESTIGATION_POLICY", "/app/config/investigation-policy.toml"),
            ("SOCAI2_LAKE_QUERY_PROFILE_FILE", "/app/config/lake-query.json"),
            ("AISOC_LAKE_STORAGE_POLICY_FILE", "/app/config/lake-storage.json"),
        ):
            same(service + "." + variable, env[service][variable], path)
        same(
            service + ".SOCAI2_LAKE_DATABASE",
            env[service]["SOCAI2_LAKE_DATABASE"],
            config["lake_database"],
        )
    query = read_json(site, "config/lake-query.json")
    same("lake-query.database", query["database"], config["lake_database"])
    require(len(query["scopes"]) == 1, "lake-query.scopes")
    for key in ("tenant_id", "source_namespace"):
        same("lake-query.scopes." + key, query["scopes"][0][key], config[key])
    same(
        "lake-storage.database",
        read_json(site, "config/lake-storage.json")["database"],
        config["lake_database"],
    )
    same(
        "postgres.owner.username",
        env["postgres"]["POSTGRES_USER"],
        config["roles"]["owner"],
    )
    same(
        "postgres.owner.password",
        env["postgres"]["POSTGRES_PASSWORD"],
        passwords["owner"],
    )
    pg = []
    for service, key, role, db in (
        ("http", "DATABASE_URL", "reader", "database"),
        ("http", "SOCAI2_CASE_DATABASE_URL", "writer", "database"),
        ("dispatcher", "DATABASE_URL", "writer", "database"),
        ("fusion", "DATABASE_URL", "writer", "database"),
        ("ueba", "DATABASE_URL", "ueba", "ueba_database"),
        ("ueba", "UEBA_DATABASE_MIGRATION_URL", "ueba_owner", "ueba_database"),
    ):
        pg.append(
            postgres_connection(
                env[service][key],
                env[service].get("PGSSLMODE"),
                role,
                config[db],
                config,
                passwords,
                service + "." + key,
            )
        )
    same(
        "dispatcher.database_url_file",
        dispatch["database_url_file"],
        "/run/secrets/analysis-database-url",
    )
    pg.append(
        postgres_connection(
            read_secret(site, "dispatch-secrets/analysis-database-url"),
            dispatch["database_connect_args"]["ssl"],
            "writer",
            config["database"],
            config,
            passwords,
            "dispatcher.database_url_file",
        )
    )
    postgres = same("postgres.connection", *pg)
    if "sslmode_environment" in original.get("connections", {}).get("postgres", {}):
        postgres["sslmode_environment"] = [
            service for service in ("http", "dispatcher", "fusion", "ueba")
            if "PGSSLMODE" in env[service]
        ]
    # Retain per-service libpq certificate paths if configured; they are not secrets.
    postgres["tls_environment"] = {
        service: {
            k: v
            for k, v in env[service].items()
            if k
            in (
                "PGSSLROOTCERT",
                "PGSSLCERT",
                "PGSSLKEY",
                "PGSSLCRL",
            )
        }
        for service in ("http", "dispatcher", "fusion", "ueba")
    }
    same("redis.password", env["redis"]["REDISCLI_AUTH"], passwords["redis"])
    same(
        "dispatcher.redis_url_file",
        dispatch["redis_url_file"],
        "/run/secrets/analysis-redis-url",
    )
    fusion_redis, fusion_db = redis_connection(
        env["fusion"]["REDIS_URL"], passwords, "fusion.redis"
    )
    dispatch_redis, dispatch_db = redis_connection(
        read_secret(site, "dispatch-secrets/analysis-redis-url"),
        passwords,
        "dispatcher.redis",
    )
    redis = same("redis.connection", fusion_redis, dispatch_redis)
    redis["databases"] = {"fusion": fusion_db, "dispatcher": dispatch_db}
    require(fusion_db != dispatch_db, "redis.databases")

    lake = []
    for service, role in (
        ("http", "lake_reader"),
        ("dispatcher", "lake_reader"),
        ("fusion", "lake_writer"),
    ):
        values = env[service]
        same(
            service + ".CLICKHOUSE_USER",
            values["CLICKHOUSE_USER"],
            config["roles"][role],
        )
        same(
            service + ".CLICKHOUSE_PASSWORD",
            values["CLICKHOUSE_PASSWORD"],
            passwords[role],
        )
        same(
            service + ".CLICKHOUSE_DATABASE",
            values["CLICKHOUSE_DATABASE"],
            config["lake_database"],
        )
        lake.append(
            {"host": values["CLICKHOUSE_HOST"], "port": int(values["CLICKHOUSE_PORT"])}
        )
    for key, expected in (
        ("CLICKHOUSE_DB", config["lake_database"]),
        ("CLICKHOUSE_USER", config["roles"]["lake_admin"]),
        ("CLICKHOUSE_PASSWORD", passwords["lake_admin"]),
    ):
        same("clickhouse." + key, env["clickhouse"][key], expected)
    for role, service in (("lake_reader", "http"), ("lake_writer", "fusion")):
        path = "clickhouse-access/" + role + ".env"
        if (site / path).exists():
            exported = read_env(site, path)
            keys = (
                "CLICKHOUSE_HOST",
                "CLICKHOUSE_PORT",
                "CLICKHOUSE_DATABASE",
                "CLICKHOUSE_USER",
                "CLICKHOUSE_PASSWORD",
            )
            same(path, exported, {k: env[service][k] for k in keys})

    transport = same(
        "kafka.transport",
        *(
            {k: env[s][k] for k in KAFKA_TRANSPORT if k in env[s]}
            for s in ("fusion", "ueba")
        ),
    )
    require(
        {"KAFKA_BOOTSTRAP_SERVERS", "KAFKA_SECURITY_PROTOCOL"} <= transport.keys(),
        "kafka.transport",
    )
    kafka_auth = same(
        "kafka.credentials",
        *(
            {k: env[s][k] for k in KAFKA_AUTH if k in env[s]}
            for s in ("fusion", "ueba")
        ),
    )
    topics = read_json(site, "topics.json")
    for topic, variable in (
        ("alerts.raw", "KAFKA_TOPIC_ALERTS_RAW"),
        ("alerts.fused", "KAFKA_TOPIC_ALERTS_FUSED"),
        ("raw_events", "KAFKA_TOPIC_RAW_EVENTS"),
        ("ueba.anomalies", "KAFKA_TOPIC_UEBA_ANOMALIES"),
    ):
        same("fusion." + variable, env["fusion"][variable], topics[topic])
    same(
        "ueba.KAFKA_INPUT_TOPIC", env["ueba"]["KAFKA_INPUT_TOPIC"], topics["raw_events"]
    )
    same(
        "ueba.KAFKA_OUTPUT_TOPIC",
        env["ueba"]["KAFKA_OUTPUT_TOPIC"],
        topics["ueba.anomalies"],
    )
    config.pop("topic_prefix", None)
    config["model"].pop("upstream_key_file", None)
    gateway = env["gateway"]
    same("model.api_base", config["model"]["api_base"], gateway["AISOC_LLM_API_BASE"])
    same(
        "model.served_model",
        "openai/" + config["model"]["served_model"],
        gateway["AISOC_LLM_MODEL_FAST"],
        gateway["AISOC_LLM_MODEL_DEEP"],
    )
    try:
        policy = tomllib.loads((site / "config/investigation-policy.toml").read_text())
    except (OSError, ValueError):
        raise SiteImportError(
            "site_import_unreadable: config/investigation-policy.toml"
        ) from None
    same(
        "model.context_tokens",
        config["model"]["context_tokens"],
        policy["model"]["context_tokens"],
    )
    same(
        "model.tokenizer_url",
        config["model"]["tokenizer_url"],
        policy["model"]["tokenizer"]["endpoint"],
    )
    same(
        "model.tokenizer.served_model",
        config["model"]["served_model"],
        policy["model"]["tokenizer"]["served_model"],
    )
    gateway_key = same(
        "llm_gateway.credential",
        gateway["LITELLM_MASTER_KEY"],
        env["http"]["OPENAI_API_KEY"],
        env["dispatcher"]["OPENAI_API_KEY"],
    )
    llm = same(
        "llm_gateway.connection",
        *(
            {
                k: env[s][k]
                for k in (
                    "OPENAI_BASE_URL",
                    "OPENAI_MODEL",
                    "SOCAI2_MODEL_PROTOCOL",
                    "SOCAI2_MODEL_SCHEMA_PROFILE",
                )
            }
            for s in ("http", "dispatcher")
        ),
    )
    llm["request_timeout_seconds"] = int(gateway["AISOC_LITELLM_REQUEST_TIMEOUT"])
    original_gateway = config.get("connections", {}).get("llm_gateway", {})
    if "mode" in original_gateway:
        llm["mode"] = original_gateway["mode"]
    for key, variable in (
        ("alias", "OPENAI_MODEL"),
        ("protocol", "SOCAI2_MODEL_PROTOCOL"),
        ("schema_profile", "SOCAI2_MODEL_SCHEMA_PROFILE"),
    ):
        same("model." + key, policy["model"][key], llm[variable])
    application = same(
        "application.credentials",
        *({k: env[s][k] for k in APPLICATION_SECRETS} for s in ("http", "dispatcher")),
    )
    for key, variable in (
        ("project", "COMPOSE_PROJECT_NAME"),
        ("bind_address", "BIND_ADDRESS"),
        ("http_port", "HTTP_PORT"),
        ("workbench_port", "WORKBENCH_PORT"),
    ):
        same("compose." + variable, str(config[key]), env["compose"][variable])
    configured_site = Path(env["compose"]["SITE_DIR"])
    require(
        configured_site.is_absolute()
        and configured_site.resolve() == (expected_site or site).resolve(),
        "compose.SITE_DIR",
    )
    for key in ("namespace", "max_running_tasks"):
        same(
            "dispatcher.dispatch." + key,
            dispatch["dispatch"][key],
            config["dispatch_namespace" if key == "namespace" else key],
        )
    context = read_json(site, "config/context.json")
    for key in ("tenant_id", "actor_id", "actor_name"):
        same("context." + key, context[key], config[key])
    same("dispatcher.tenant_id", dispatch["tenant_id"], config["tenant_id"])
    bench = read_json(site, "workbench/service.json")
    upstream = read_json(site, "workbench/upstream.json")
    # These are the targets in this generated Compose layout, not host ports.
    same("workbench.host", bench["host"], "0.0.0.0")
    same("workbench.port", bench["port"], 4177)
    same(
        "workbench.environment_label",
        bench["environment_label"],
        upstream["environment_label"],
        config["project"],
    )
    same("workbench.tenant_id", upstream["tenant_id"], config["tenant_id"])
    if "mode" in original.get("connections", {}).get("postgres", {}):
        postgres["mode"] = original["connections"]["postgres"]["mode"]
    if "mode" in original.get("connections", {}).get("redis", {}):
        redis["mode"] = original["connections"]["redis"]["mode"]
    clickhouse = same("clickhouse.connection", *lake)
    if "mode" in original.get("connections", {}).get("clickhouse", {}):
        clickhouse["mode"] = original["connections"]["clickhouse"]["mode"]
    kafka = {
        "transport": transport, "topics": topics,
        "groups": {s: env[s]["KAFKA_CONSUMER_GROUP"] for s in ("fusion", "ueba")},
    }
    for key in ("mode", "public_listener"):
        if key in original.get("connections", {}).get("kafka", {}):
            kafka[key] = original["connections"]["kafka"][key]
    config.update(
        schema_version=SCHEMA_VERSION,
        connections={
            "postgres": postgres,
            "redis": redis,
            "clickhouse": clickhouse,
            "kafka": kafka,
            "llm_gateway": llm,
            "investigation_http": {"base_url": upstream["base_url"]},
            "workbench": {"host": bench["host"], "port": bench["port"]},
        },
        credentials={
            "database_roles": {role: passwords[role] for role in ROLES},
            "redis_password": passwords["redis"],
            "kafka": kafka_auth,
            "gateway_master_key": gateway_key,
            "upstream_api_key": gateway["OPENAI_API_KEY"],
            "application": application,
        },
    )
    from site_knowledge import collect_group

    knowledge = collect_group(site, original, env["dispatcher"])
    if knowledge is not None:
        config["connections"]["knowledge"] = knowledge
    from site_graph import collect_group as collect_graph

    graph = collect_graph(site, original, env["dispatcher"])
    if graph is not None:
        config["connections"]["graph"] = graph
    from site_kafka import PUBLIC_ENV, public_environment

    same("kafka.public_compose_values", {key: env["compose"][key] for key in PUBLIC_ENV if key in env["compose"]},
         public_environment(config))
    return config


def import_existing(site):
    site = Path(site)
    path = site / "site.json"
    try:
        previous = path.read_bytes()
        original = json.loads(previous)
        require(isinstance(original, dict), "site.json")
    except (OSError, ValueError):
        raise SiteImportError("site_import_unreadable: site.json") from None
    try:
        config = collect(site, original)
        if original.get("schema_version") is not None and "runtime" not in original:
            same("site.json.saved_configuration", original, config)
        from site_render import capture_runtime

        config["runtime"] = capture_runtime(site, config)
        if "runtime" in original:
            same("site.json.saved_configuration", original, config)
    except SiteImportError:
        raise
    except (KeyError, TypeError, ValueError):
        # Exception text may contain a value. Do not relay it to the operator/logs.
        raise SiteImportError(
            "site_import_invalid: saved_configuration_structure"
        ) from None
    require(path.read_bytes() == previous, "site.json.changed_during_import")
    applied = site / APPLIED
    if applied.exists():
        same("site.json.applied_configuration", read_json(site, APPLIED), config)
    if original == config and applied.exists():
        path.chmod(0o600)
        return False
    backup = site / "receipts/site-before-unified-config.json"
    legacy = original.get("schema_version") is None
    if legacy:
        require(
            not backup.exists() or backup.read_bytes() == previous,
            "receipts.site_before_unified_config",
        )
    # All comparisons happen before the first write. Existing service files stay intact.
    with tempfile.TemporaryDirectory(dir=site) as scratch:
        updated = Path(scratch) / "site.json"
        updated.write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n")
        updated.chmod(0o600)
        if legacy and not backup.exists():
            saved_original = Path(scratch) / "previous.json"
            saved_original.write_bytes(previous)
            saved_original.chmod(0o600)
            os.link(saved_original, backup)
        elif backup.exists():
            backup.chmod(0o600)
        require(path.read_bytes() == previous, "site.json.changed_during_import")
        if not applied.exists():
            frozen = Path(scratch) / "applied.json"
            frozen.write_bytes(updated.read_bytes())
            frozen.chmod(0o600)
            os.link(frozen, applied)
        updated.replace(path)
    return True
