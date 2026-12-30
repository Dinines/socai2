"""Prepare a standalone site or import saved settings beside the exported manifest."""

import argparse
import base64
import hashlib
import ipaddress
import json
import os
import re
import secrets
import shutil
import tempfile
from pathlib import Path
from urllib.parse import quote, urlsplit
from uuid import UUID, uuid4

import tomllib

HERE = Path(__file__).resolve().parent
DEPLOY = HERE / "source/deploy"
LOCAL = DEPLOY / "local-investigation"


def load(path):
    return json.loads(path.read_bytes())


def save(path, values):
    path.write_text(json.dumps(values, indent=2, ensure_ascii=False) + "\n")


def env_file(path, values):
    from site_config import env_text

    path.write_text(env_text(values))


def export_clickhouse_access(site):
    """Give other modules a role-specific env file without access to the site keyring."""
    credentials = load(site / "db-credentials.json")
    roles = load(site / "site.json")["roles"]
    keys = {
        "CLICKHOUSE_HOST",
        "CLICKHOUSE_PORT",
        "CLICKHOUSE_DATABASE",
        "CLICKHOUSE_USER",
        "CLICKHOUSE_PASSWORD",
    }
    access = site / "clickhouse-access"
    access.mkdir(mode=0o700, exist_ok=True)
    for role, service_file in (
        ("lake_reader", "http.env"),
        ("lake_writer", "fusion.env"),
    ):
        from site_config import read_env

        source = read_env(site, service_file)
        values = {key: source[key] for key in keys if key in source}
        if (
            values.keys() != keys
            or values["CLICKHOUSE_USER"] != roles[role]
            or values["CLICKHOUSE_PASSWORD"] != credentials[role]
        ):
            raise ValueError(f"{service_file} and the saved {role} credential disagree")
        target = access / (role + ".env")
        if target.exists():
            if read_env(site, "clickhouse-access/" + role + ".env") != values:
                raise ValueError(
                    f"{role} export already exists with different settings"
                )
        else:
            env_file(target, values)
        target.chmod(0o600)


def upgrade_workbench(site, old_media):
    previous = load(old_media / "manifest.json")["images"]
    release = load(HERE.parent / "manifest.json")
    images = release["images"]
    if previous.keys() != images.keys() or any(
        item["config_digest"] != previous[role]["config_digest"]
        for role, item in images.items()
        if role != "workbench"
    ):
        raise ValueError(
            "another component differs; stop before selecting the workbench image"
        )
    if load(site / "site.json").get("schema_version") is not None:
        from site_update import apply_configuration, baseline_and_desired

        baseline, config = baseline_and_desired(site)
        if config != baseline:
            raise ValueError("apply or discard pending site changes before a workbench-only upgrade")
        selected = config["runtime"]["compose.env"]["IMG_WORKBENCH"]
        if selected not in {previous["workbench"]["tag"], images["workbench"]["tag"]}:
            raise ValueError("site workbench does not match the selected release")
        config["runtime"]["compose.env"]["IMG_WORKBENCH"] = images["workbench"]["tag"]
        apply_configuration(site, config)
        return
    path = site / "compose.env"
    original = path.read_text()
    lines = original.splitlines(keepends=True)
    old_line = f"IMG_WORKBENCH='{previous['workbench']['tag']}'\n"
    new_line = f"IMG_WORKBENCH='{images['workbench']['tag']}'\n"
    if lines.count(new_line) == 1:
        return
    if lines.count(old_line) != 1:
        raise ValueError("site does not select the workbench in the previous manifest")
    backup = site / "receipts" / (release["release"] + "-previous-compose.env")
    if backup.exists():
        if backup.read_text() != original:
            raise ValueError("previous site settings differ from saved upgrade receipt")
    else:
        with backup.open("x") as out:
            out.write(original)
    lines[lines.index(old_line)] = new_line
    with tempfile.TemporaryDirectory(dir=site) as temp:
        updated = Path(temp) / "compose.env"
        updated.write_text("".join(lines))
        updated.chmod(0o600)
        updated.replace(path)


def model_policy(model):
    changes = {
        ("model", "context_tokens"): model["context_tokens"],
        ("model.tokenizer", "endpoint"): model["tokenizer_url"],
        ("model.tokenizer", "served_model"): model["served_model"],
    }
    lines = []
    section = ""
    for line in (LOCAL / "investigation-policy-case-v1.toml").read_text().splitlines():
        if line.startswith("["):
            section = line.strip().strip("[]")
        key = line.split("=", 1)[0].strip()
        if (section, key) in changes:
            line = (
                f"{key} = {json.dumps(changes.pop((section, key)), ensure_ascii=False)}"
            )
        lines.append(line)
    if changes:
        raise ValueError("selected release is missing a model policy key")
    text = "\n".join(lines) + "\n"
    tomllib.loads(text)
    return text


def prepare(c, site, temp, *, credentials=None, topics=None):
    if "schema_version" in c:
        raise ValueError(
            "unified site import is read-only; this fresh-site generator cannot apply it"
        )
    project, roles, model = c["project"], c["roles"], c["model"]
    # This seed provisions the bundled PostgreSQL. Explicit external connections
    # are applied by prepare_site's unified renderer afterwards.
    pg_sslmode = c.get("connections", {}).get("postgres", {}).get("options", {}).get(
        "sslmode", "disable"
    )
    if pg_sslmode != "disable":
        raise ValueError("bundled PostgreSQL fresh installation requires sslmode=disable")
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", project):
        raise ValueError("invalid Compose project name")
    identifiers = [
        c["database"],
        c["ueba_database"],
        c["lake_database"],
        *roles.values(),
    ]
    if not all(re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", name) for name in identifiers):
        raise ValueError("invalid database or role identifier")
    if c["database"] == c["ueba_database"] or {c["database"], c["ueba_database"]} & {
        "postgres",
        "template0",
        "template1",
        "aisoc",
    }:
        raise ValueError("choose distinct, new investigation and UEBA databases")
    if len(set(roles.values())) != len(roles) or (
        topics is None and not re.fullmatch(r"[a-zA-Z0-9._-]+", c["topic_prefix"])
    ):
        raise ValueError("choose distinct role names and a Kafka topic prefix")
    ipaddress.ip_address(c["bind_address"])
    ports = [c["http_port"], c["workbench_port"]]
    if len(set(ports)) != 2 or not all(
        isinstance(p, int) and 0 < p < 65536 for p in ports
    ):
        raise ValueError("invalid site ports")
    for endpoint in (model["api_base"], model["tokenizer_url"]):
        url = urlsplit(endpoint)
        if (
            url.scheme not in {"http", "https"}
            or not url.hostname
            or url.username
            or url.password
            or url.fragment
        ):
            raise ValueError(
                "use an explicit HTTP(S) model endpoint without credentials in the URL"
            )
    if not model["served_model"].strip() or not model["api_base"].rstrip("/").endswith(
        "/v1"
    ):
        raise ValueError("model name and upstream /v1 API base required")
    if c["max_running_tasks"] < 1 or model["context_tokens"] < 1:
        raise ValueError("concurrency and context length must be positive")
    for key in ("tenant_id", "actor_id"):
        c[key] = str(UUID(c[key])) if c[key] is not None else str(uuid4())
    for name in (
        "config",
        "dispatch-secrets",
        "state",
        "logs",
        "workbench",
        "ledger",
        "receipts",
    ):
        (temp / name).mkdir()
    cfg = temp / "config"
    manifest = load(HERE.parent / "manifest.json")
    images = {
        "IMG_" + k.upper().replace("-", "_"): v["tag"]
        for k, v in manifest["images"].items()
    }
    env_file(
        temp / "compose.env",
        {
            **images,
            "IMAGE_PLATFORM": manifest["platform"],
            "COMPOSE_PROJECT_NAME": project,
            "SITE_DIR": site,
            "APP_UID": os.getuid(),
            "APP_GID": os.getgid(),
            "BIND_ADDRESS": c["bind_address"],
            "HTTP_PORT": c["http_port"],
            "WORKBENCH_PORT": c["workbench_port"],
        },
    )
    credentials = credentials or {}

    def existing_or_new(value, factory):
        if value is None:
            return factory()
        if not isinstance(value, str) or not value:
            raise ValueError("invalid supplied credential")
        return value

    passwords = {}
    for key in (*roles, "redis"):
        saved = (
            credentials.get("redis_password")
            if key == "redis"
            else credentials.get("database_roles", {}).get(key)
        )
        prefix = "Ch" if key in {"lake_admin", "lake_reader", "lake_writer"} else ""
        passwords[key] = existing_or_new(
            saved, lambda prefix=prefix: prefix + secrets.token_urlsafe(32)
        )
    save(temp / "db-credentials.json", passwords)
    save(temp / "site.json", c)

    def dsn(role, database):
        return f"postgresql+asyncpg://{quote(roles[role], safe='')}:{quote(passwords[role], safe='')}@postgres:5432/{database}"

    reader, writer = dsn("reader", c["database"]), dsn("writer", c["database"])
    redis = f"redis://:{quote(passwords['redis'], safe='')}@redis:6379"
    env_file(
        temp / "postgres.env",
        {
            "POSTGRES_USER": roles["owner"],
            "POSTGRES_PASSWORD": passwords["owner"],
            "POSTGRES_DB": "postgres",
        },
    )
    env_file(temp / "redis.env", {"REDISCLI_AUTH": passwords["redis"]})
    lake = {
        "CLICKHOUSE_HOST": "clickhouse",
        "CLICKHOUSE_PORT": 9000,
        "CLICKHOUSE_DATABASE": c["lake_database"],
    }
    env_file(
        temp / "clickhouse.env",
        {
            "CLICKHOUSE_DB": c["lake_database"],
            "CLICKHOUSE_USER": roles["lake_admin"],
            "CLICKHOUSE_PASSWORD": passwords["lake_admin"],
            "CLICKHOUSE_DEFAULT_ACCESS_MANAGEMENT": 1,
        },
    )
    gateway_key = existing_or_new(
        credentials.get("gateway_master_key"), lambda: "sk-" + secrets.token_urlsafe(32)
    )
    key_path = model["upstream_key_file"]
    upstream_key = (
        Path(key_path).read_text().strip()
        if key_path is not None
        else "no-upstream-auth"
    )
    upstream_key = existing_or_new(
        credentials.get("upstream_api_key"), lambda: upstream_key
    )
    if not upstream_key:
        raise ValueError("upstream key file is empty")
    env_file(
        temp / "gateway.env",
        {
            "LITELLM_MASTER_KEY": gateway_key,
            "OPENAI_API_KEY": upstream_key,
            "AISOC_LLM_API_BASE": model["api_base"],
            "AISOC_LLM_MODEL_FAST": "openai/" + model["served_model"],
            "AISOC_LLM_MODEL_DEEP": "openai/" + model["served_model"],
            "AISOC_LITELLM_REQUEST_TIMEOUT": 300,
        },
    )
    shared = {
        "ENVIRONMENT": "production",
        "ENV": "production",
        "DEBUG": "false",
        "PGSSLMODE": pg_sslmode,
        "AISOC_ALLOW_CLEARTEXT_DB": "true",
        "AISOC_AIRGAPPED": "true",
        "AISOC_AIRGAP_ALLOWLIST": ",".join(
            dict.fromkeys(
                [
                    "litellm",
                    urlsplit(model["api_base"]).hostname,
                    urlsplit(model["tokenizer_url"]).hostname,
                ]
            )
        ),
        "OPENAI_BASE_URL": "http://litellm:4000/v1",
        "OPENAI_MODEL": "aisoc-investigation",
        "OPENAI_API_KEY": gateway_key,
        "SOCAI2_MODEL_PROTOCOL": "chat_completions",
        "SOCAI2_MODEL_SCHEMA_PROFILE": "vllm_grammar_v1",
        "SOCAI2_SERVICE_DATABASE_NAME": c["database"],
        "SOCAI2_HTTP_CONTEXT_FILE": "/app/config/context.json",
        "SOCAI2_INVESTIGATION_POLICY": "/app/config/investigation-policy.toml",
        "SOCAI2_ANALYSIS_TASKS_CONFIG_FILE": "/app/config/analysis-tasks.json",
        "SOCAI2_CASE_ALLOCATION_CONFIG_FILE": "/app/config/case-allocation.json",
        "SOCAI2_RUN_RECORDS_CONFIG_FILE": "/app/config/run-records.json",
        "SOCAI2_SUBJECT_RISK_CONFIG_FILE": "/app/config/subject-risk.json",
        "SOCAI2_LAKE_QUERY_PROFILE_FILE": "/app/config/lake-query.json",
        "SOCAI2_LAKE_DATABASE": c["lake_database"],
        "AISOC_LAKE_STORAGE_POLICY_FILE": "/app/config/lake-storage.json",
        "SOCAI2_SOURCE_UEBA_ENABLED": "false",
        "SOCAI2_SOURCE_KNOWLEDGE_ENABLED": "false",
        "SOCAI2_SOURCE_GRAPH_ENABLED": "false",
        "PLUGIN_TRUST_MODE": "strict",
        "AISOC_CREDENTIAL_KEY": existing_or_new(
            credentials.get("application", {}).get("AISOC_CREDENTIAL_KEY"),
            lambda: base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(),
        ),
        **{
            k: existing_or_new(
                credentials.get("application", {}).get(k),
                lambda: secrets.token_urlsafe(40),
            )
            for k in (
                "SECRET_KEY",
                "JWT_SECRET",
                "METRICS_TOKEN",
                "REALTIME_INTERNAL_TOKEN",
                "AISOC_REALTIME_JWT_SECRET",
            )
        },
        **lake,
        "CLICKHOUSE_USER": roles["lake_reader"],
        "CLICKHOUSE_PASSWORD": passwords["lake_reader"],
    }
    dispatch = load(LOCAL / "analysis-aic-dispatch.example.json")
    env_file(
        temp / "http.env",
        {
            **shared,
            "SOCAI2_MEMBERSHIP_CONFIG_FILE": "/app/config/membership.json",
            "DATABASE_URL": reader + "?sslmode=" + pg_sslmode,
            "SOCAI2_CASE_DATABASE_URL": writer + "?sslmode=" + pg_sslmode,
            "SOCAI2_PAGE_READ_ENABLED": "true",
            "SOCAI2_ANALYSIS_READ_ENABLED": "true",
            "SOCAI2_CASE_API_ENABLED": "true",
            "SOCAI2_RESPONSE_ADVICE_POLICY_FILE": dispatch["response_advice_policy_file"],
        },
    )
    env_file(
        temp / "dispatcher.env", {**shared, "DATABASE_URL": writer + "?sslmode=" + pg_sslmode}
    )
    topics = (
        topics
        if topics is not None
        else {
            k: c["topic_prefix"] + "." + k
            for k in ("alerts.raw", "alerts.fused", "raw_events", "ueba.anomalies")
        }
    )
    save(temp / "topics.json", topics)
    kafka = {
        "KAFKA_BOOTSTRAP_SERVERS": "kafka:9092",
        "KAFKA_SECURITY_PROTOCOL": "PLAINTEXT",
        "AISOC_ALLOW_CLEARTEXT_KAFKA": "true",
    }
    env_file(
        temp / "fusion.env",
        {
            **kafka,
            **lake,
            "ENVIRONMENT": "production",
            "DATABASE_URL": writer + "?sslmode=" + pg_sslmode,
            "PGSSLMODE": pg_sslmode,
            "REDIS_URL": redis + "/2",
            "CLICKHOUSE_USER": roles["lake_writer"],
            "CLICKHOUSE_PASSWORD": passwords["lake_writer"],
            "KAFKA_CONSUMER_GROUP": project + "-fusion",
            "KAFKA_TOPIC_ALERTS_RAW": topics["alerts.raw"],
            "KAFKA_TOPIC_ALERTS_FUSED": topics["alerts.fused"],
            "KAFKA_TOPIC_RAW_EVENTS": topics["raw_events"],
            "KAFKA_TOPIC_UEBA_ANOMALIES": topics["ueba.anomalies"],
            "AISOC_ALERT_STORE_SCHEMA": "socai2",
            "SOCAI2_MEMBERSHIP_CONFIG_FILE": "/app/config/membership.json",
            "AISOC_ALERT_SINK_ENABLED": "true",
            "AISOC_LAKE_WRITER_ENABLED": "true",
            "AISOC_UEBA_FUSION_ENABLED": "true",
            "AISOC_EVENT_PROMOTION_ENABLED": "false",
            "AISOC_DETECTION_ENGINE_ENABLED": "false",
            "AISOC_WINDOWED_DETECTION_ENABLED": "false",
            "AISOC_FUSION_MEMORY_NUDGE": "false",
            "AISOC_FUSE_ENRICHMENT": "false",
            "AISOC_TENANT_IOC_MATCH": "false",
            "SOCAI2_ANALYSIS_TASKS_CONFIG_FILE": shared[
                "SOCAI2_ANALYSIS_TASKS_CONFIG_FILE"
            ],
            "SOCAI2_SUBJECT_RISK_CONFIG_FILE": shared[
                "SOCAI2_SUBJECT_RISK_CONFIG_FILE"
            ],
        },
    )
    env_file(
        temp / "ueba.env",
        {
            **kafka,
            "ENVIRONMENT": "production",
            "PGSSLMODE": pg_sslmode,
            "DATABASE_URL": dsn("ueba", c["ueba_database"]),
            "UEBA_DATABASE_MIGRATION_URL": dsn("ueba_owner", c["ueba_database"]),
            "KAFKA_INPUT_TOPIC": topics["raw_events"],
            "KAFKA_OUTPUT_TOPIC": topics["ueba.anomalies"],
            "KAFKA_CONSUMER_GROUP": project + "-ueba",
        },
    )
    (temp / "dispatch-secrets/analysis-database-url").write_text(writer)
    (temp / "dispatch-secrets/analysis-redis-url").write_text(redis + "/3")
    for src, dest in [
        (LOCAL / "analysis-aic-executors.example.json", "analysis-aic-executors.json"),
        (LOCAL / "response-advice.example.toml", "response-advice.toml"),
        (LOCAL / "membership.example.json", "membership.json"),
        (LOCAL / "operational-logging.example.json", "analysis-logging.json"),
        (DEPLOY / "http-service/run-records.json", "run-records.json"),
        *(
            (LOCAL / n, n)
            for n in (
                "analysis-tasks.json",
                "subject-risk.json",
                "case-allocation.json",
            )
        ),
    ]:
        shutil.copyfile(src, cfg / dest)
    dispatch.update(enabled=True, tenant_id=c["tenant_id"])
    dispatch["database_connect_args"]["ssl"] = pg_sslmode
    dispatch["dispatch"].update(
        namespace=c["dispatch_namespace"], max_running_tasks=c["max_running_tasks"]
    )
    save(cfg / "dispatcher.json", dispatch)
    (cfg / "investigation-policy.toml").write_text(model_policy(model))
    save(
        cfg / "context.json", {k: c[k] for k in ("tenant_id", "actor_id", "actor_name")}
    )
    storage = load(DEPLOY / "aisoc21/lake-storage-3b/storage.example.json")
    storage["database"] = c["lake_database"]
    save(cfg / "lake-storage.json", storage)
    query = load(DEPLOY / "aisoc21/lake-query-3f/query.example.json")
    query["database"] = c["lake_database"]
    query["scopes"][0].update(
        tenant_id=c["tenant_id"], source_namespace=c["source_namespace"]
    )
    save(cfg / "lake-query.json", query)
    bench = temp / "workbench"
    service = load(DEPLOY / "investigation-test/read-only.example.json")
    service.update(
        ledger_root="/ledger", environment_label=project, host="0.0.0.0", port=4177
    )
    save(bench / "service.json", service)
    contract = (HERE / "openapi.json").read_bytes()
    (bench / "openapi.json").write_bytes(contract)
    upstream = load(DEPLOY / "investigation-test/upstream.example.json")
    upstream.update(
        environment_label=project,
        tenant_id=c["tenant_id"],
        base_url="http://investigation-http:8000",
        openapi_file="openapi.json",
        openapi_sha256=hashlib.sha256(contract).hexdigest(),
    )
    save(bench / "upstream.json", upstream)
    shutil.copyfile(
        DEPLOY / "investigation-test/viewer.example.json", bench / "viewer.json"
    )
    export_clickhouse_access(temp)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--config", type=Path)
    action.add_argument(
        "--import-existing",
        action="store_true",
        help="import saved connections and credentials into the private site.json only",
    )
    action.add_argument(
        "--apply",
        action="store_true",
        help="derive caller files from the private site.json without restarting services",
    )
    action.add_argument(
        "--export-clickhouse-access",
        action="store_true",
        help="export saved reader/writer settings on an installed site",
    )
    action.add_argument(
        "--upgrade-workbench-from",
        metavar="OLD_MEDIA",
        type=Path,
        help="select this workbench on an installed site",
    )
    parser.add_argument("--site", required=True, type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    target = args.site.resolve()
    if args.apply:
        from site_config import SiteImportError
        from site_update import apply_configuration

        try:
            changed = apply_configuration(target)
        except SiteImportError as error:
            parser.exit(2, str(error) + "\n")
        except OSError:
            parser.exit(
                2,
                "site_config_io_error: inspect private site receipts before continuing\n",
            )
        print(
            "Updated configuration files: " + ", ".join(changed)
            if changed
            else "Configuration is unchanged"
        )
        raise SystemExit(0)
    if args.import_existing:
        from site_config import SiteImportError, import_existing

        try:
            changed = import_existing(target)
        except SiteImportError as error:
            parser.exit(2, str(error) + "\n")
        except OSError:
            parser.exit(2, "site_import_io_error: check site file access\n")
        print(
            "Imported saved site configuration"
            if changed
            else "Saved site configuration is unchanged"
        )
        raise SystemExit(0)
    if args.export_clickhouse_access:
        export_clickhouse_access(target)
        print(
            f"Saved role-specific ClickHouse settings in {target / 'clickhouse-access'}"
        )
        raise SystemExit(0)
    if args.upgrade_workbench_from:
        upgrade_workbench(target, args.upgrade_workbench_from)
        print("Selected the new workbench image in the site configuration")
        raise SystemExit(0)
    if target.exists() or target.is_relative_to(HERE.parent):
        parser.error("provide a new site directory outside the verified media")
    with tempfile.TemporaryDirectory(dir=target.parent) as scratch:
        from site_config import SiteImportError
        from site_update import prepare_site

        stage = Path(scratch) / "site"
        stage.mkdir()
        try:
            prepare_site(load(args.config), target, stage)
        except SiteImportError as error:
            parser.exit(2, str(error) + "\n")
        except (KeyError, TypeError, ValueError, OSError):
            parser.exit(
                2, "site_config_invalid: check source structure and local file access\n"
            )
        stage.rename(target)
    print(f"Prepared site configuration in {target}")
