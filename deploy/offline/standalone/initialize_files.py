"""Render fresh-install SQL and check files; never invoke a client or subprocess."""

import argparse
import hashlib
import importlib.util
import json
import os
import platform
import re
import shlex
import sys
from pathlib import Path

from configure import DEPLOY, HERE, load, save
from initialize import pg_password_literal
from site_config import read_env, require
from site_update import (
    CLICKHOUSE_COMPLETE,
    CLICKHOUSE_START,
    KAFKA_COMPLETE,
    KAFKA_START,
    POSTGRES_COMPLETE,
    POSTGRES_START,
    clickhouse_initialization_state,
    clickhouse_initialization_target,
    kafka_initialization_state,
    kafka_initialization_target,
    postgres_initialization_state,
    postgres_initialization_target,
    require_bundled_initialization,
)

RUNTIME_KEYS = {
    "PYTHON_IMAGE",
    "PYTHON_VERSION",
    "DOCKER_CONTEXT",
    "INSTALL_TIMEOUT_SECONDS",
    "LOCK_TIMEOUT_SECONDS",
    "STATEMENT_TIMEOUT_SECONDS",
    "KAFKA_PARTITIONS",
    "KAFKA_REPLICATION_FACTOR",
}
COMPANION_RUNTIME_KEYS = {
    "PG_CHECK_TIMEOUT_SECONDS",
    "PG_CHECK_NETWORK",
    "REDIS_CHECK_TIMEOUT_SECONDS",
    "REDIS_CHECK_NETWORK",
    "CLICKHOUSE_CHECK_TIMEOUT_SECONDS",
    "CLICKHOUSE_CHECK_NETWORK",
    "KAFKA_CHECK_TIMEOUT_SECONDS",
    "KAFKA_CHECK_NETWORK",
    "MODEL_CHECK_TIMEOUT_SECONDS",
    "MODEL_CHECK_NETWORK",
}
TOPIC_KEYS = ("alerts.raw", "alerts.fused", "raw_events", "ueba.anomalies")


def runtime_config(path):
    result = {}
    for line in path.read_text().splitlines():
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        require(
            sep and key in RUNTIME_KEYS | COMPANION_RUNTIME_KEYS and key not in result and value,
            "initialization.runtime",
        )
        require(not any(c.isspace() for c in value), "initialization.runtime")
        result[key] = value
    require(RUNTIME_KEYS <= result.keys(), "initialization.runtime.keys")
    require(
        result["PYTHON_VERSION"] == platform.python_version(),
        "initialization.python.version",
    )
    require(
        platform.system() == "Linux" and platform.machine() == "x86_64",
        "initialization.python.platform",
    )
    for key in RUNTIME_KEYS - {"PYTHON_IMAGE", "PYTHON_VERSION", "DOCKER_CONTEXT"}:
        require(
            result[key].isdigit() and int(result[key]) > 0,
            "initialization.runtime." + key,
        )
    # Shared-file probe settings retain their own consumers and validation rules.
    return {key: value for key, value in result.items() if key in RUNTIME_KEYS}


def verify_sources():
    media = HERE.parent
    checked = set()
    for line in (media / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ", 1)
        if not name.startswith("deployment/"):
            continue
        relative = Path(name)
        require(
            not relative.is_absolute() and ".." not in relative.parts,
            "initialization.source.path",
        )
        with (media / relative).open("rb") as stream:
            require(
                hashlib.file_digest(stream, "sha256").hexdigest() == digest,
                "initialization.source.digest",
            )
        checked.add(name)
    needed = {
        "deployment/initialize.sh",
        "deployment/initialize_files.py",
        "deployment/site-tools.sh",
        "deployment/site_ownership.py",
        "deployment/compose.yaml",
        "deployment/source/deploy/database/install_reader.py",
        "deployment/source/services/api/app/db/lake_schema.py",
        "deployment/source/services/api/app/db/lake_columns_v1.json",
        "deployment/source/services/api/app/db/lake_migrations.py",
    }
    require(needed <= checked, "initialization.source.incomplete")


def native_installer():
    spec = importlib.util.spec_from_file_location(
        "native_installer", DEPLOY / "database/install_reader.py"
    )
    installer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(installer)
    return installer


def native_modules():
    installer = native_installer()
    sys.path.insert(0, str(HERE / "source/services/api"))
    from app.db import lake_migrations, lake_schema

    return installer, lake_schema, lake_migrations


def pg_script(sql, variables):
    # Values stay in SQL stdin, never shell-evaluated or exposed as command arguments.
    prefix = (
        "\\set ON_ERROR_STOP on\nSELECT "
        + ", ".join(
            f"{pg_password_literal(str(value))} AS {key}"
            for key, value in variables.items()
            if key != "ON_ERROR_STOP"
        )
        + " \\gset\n"
    )
    return prefix + sql


def prepare(site, receipt, runtime, *, component="all"):
    verify_sources()
    require(
        not (site / "receipts/initialization-start.json").exists(),
        "initialization.already_started",
    )
    require(
        not (site / "receipts/initialized.json").exists(),
        "initialization.already_completed",
    )
    if component in ("all", "postgres"):
        require(
            not (site / "database-install.toml").exists(), "initialization.profile_exists"
        )
    c = require_bundled_initialization(site, component=component)
    if component == "clickhouse":
        require(clickhouse_initialization_state(site, c) == "absent", "initialization.clickhouse_already_started")
    elif component == "kafka":
        require(kafka_initialization_state(site, c) == "absent", "initialization.kafka_already_started")
    else:
        require(postgres_initialization_state(site, c) == "absent", "initialization.postgres_already_started")
    env = read_env(site, "compose.env")
    require(env["SITE_DIR"] == str(site), "initialization.site_path")
    require(env["COMPOSE_PROJECT_NAME"] == c["project"], "initialization.project")
    require(env["IMAGE_PLATFORM"] == "linux/amd64", "initialization.platform")
    manifest = load(HERE.parent / "manifest.json")
    for key, row in manifest["images"].items():
        require(
            env["IMG_" + key.upper().replace("-", "_")] == row["tag"],
            "initialization.image_selection",
        )
    roles, db, ueba = c["roles"], c["database"], c["ueba_database"]
    topics = load(site / "topics.json") if component in ("all", "kafka") else {}
    if component in ("all", "kafka"):
        require(
            topics.keys() == set(TOPIC_KEYS)
            and len(set(topics.values())) == len(TOPIC_KEYS),
            "initialization.topics",
        )
        for value in topics.values():
            require(
                re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", value) is not None,
                "initialization.topic_name",
            )
        require(
            c["connections"]["kafka"]["transport"]["KAFKA_SECURITY_PROTOCOL"] == "PLAINTEXT",
            "initialization.kafka_security",
        )
    # Only inputs from the selected Compose files may override the host.
    from site_kafka import compose_environment

    values = {
        **compose_environment(c, site, HERE),
        "INIT_PROJECT": c["project"],
    }
    if component in ("all", "postgres"):
        values.update({"INIT_DATABASE": db, "INIT_UEBA": ueba, "INIT_OWNER": roles["owner"]})
    if component in ("all", "kafka"):
        values.update({
            "INIT_BROKER": c["connections"]["kafka"]["transport"]["KAFKA_BOOTSTRAP_SERVERS"],
            "INIT_PARTITIONS": runtime["KAFKA_PARTITIONS"],
            "INIT_REPLICAS": runtime["KAFKA_REPLICATION_FACTOR"],
        })
        for index, key in enumerate(TOPIC_KEYS):
            values[f"INIT_TOPIC_{index}"] = topics[key]
    (receipt / "environment.sh").write_text(
        "".join(
            f"export {key}={shlex.quote(str(value))}\n" for key, value in values.items()
        )
    )
    if component == "kafka":
        save(receipt / "expected.json", {
            "target": kafka_initialization_target(site, c),
            "partitions": int(runtime["KAFKA_PARTITIONS"]),
            "replicas": int(runtime["KAFKA_REPLICATION_FACTOR"]),
        })
        return
    sql_dir = receipt / "sql"
    sql_dir.mkdir(mode=0o700)

    if component != "clickhouse":
        render_postgres(site, receipt, runtime, c)
    if component == "postgres":
        save(receipt / "expected.json", postgres_initialization_target(site, c))
        return
    lake_expected = render_lake(site, receipt, c)
    if component == "clickhouse":
        save(receipt / "expected.json", {"target": clickhouse_initialization_target(site, c), **lake_expected})
        return
    save(receipt / "expected.json", {
        "project": c["project"], "database": db, "topics": topics,
        "partitions": int(runtime["KAFKA_PARTITIONS"]),
        "replicas": int(runtime["KAFKA_REPLICATION_FACTOR"]),
        **lake_expected,
    })


def render_postgres(site, receipt, runtime, c):
    roles, db, ueba = c["roles"], c["database"], c["ueba_database"]
    sql_dir = receipt / "sql"

    def sql(name, text):
        (sql_dir / (name + ".sql")).write_text(text)

    passwords = load(site / "db-credentials.json")
    sql(
        "check-pg-empty",
        "SELECT (SELECT count(*) FROM pg_database WHERE datname IN ("
        + ",".join(map(pg_password_literal, (db, ueba)))
        + ")) + (SELECT count(*) FROM pg_roles WHERE rolname IN ("
        + ",".join(
            pg_password_literal(roles[k])
            for k in ("reader", "writer", "ueba_owner", "ueba")
        )
        + "));\n",
    )
    sql(
        "create-fresh-databases",
        "BEGIN;\n"
        + "".join(
            f'CREATE ROLE "{roles[k]}" LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD {pg_password_literal(passwords[k])};\n'
            for k in ("reader", "writer", "ueba_owner", "ueba")
        )
        + "COMMIT;\n"
        + f'CREATE DATABASE "{db}" OWNER "{roles["owner"]}" TEMPLATE template0 ENCODING \'UTF8\';\n'
        + f'CREATE DATABASE "{ueba}" OWNER "{roles["ueba_owner"]}" TEMPLATE template0 ENCODING \'UTF8\';\n',
    )
    sql(
        "ueba-grants",
        pg_script(
            'REVOKE ALL ON DATABASE :"db" FROM PUBLIC; GRANT CONNECT ON DATABASE :"db" TO :"runtime";\n'
            'GRANT USAGE ON SCHEMA public TO :"runtime";\n'
            'ALTER DEFAULT PRIVILEGES FOR ROLE :"owner" IN SCHEMA public GRANT SELECT,INSERT,UPDATE,DELETE ON TABLES TO :"runtime";\n'
            'ALTER DEFAULT PRIVILEGES FOR ROLE :"owner" IN SCHEMA public GRANT SELECT,USAGE ON SEQUENCES TO :"runtime";\n',
            {"db": ueba, "owner": roles["ueba_owner"], "runtime": roles["ueba"]},
        ),
    )
    installer = native_installer()
    limits = {
        "lock_timeout_seconds": int(runtime["LOCK_TIMEOUT_SECONDS"]),
        "statement_timeout_seconds": int(runtime["STATEMENT_TIMEOUT_SECONDS"]),
    }
    cfg = {
        "database": db,
        "reader_role": roles["reader"],
        "function_owner": roles["owner"],
        "cleanup": limits,
        "analysis": {"writer_role": roles["writer"], **limits},
        "analysis_ingress": {"role": roles["writer"], **limits},
    }
    for name, mode in (
        ("initialize-current", "initialize-current"),
        ("fusion-support", "fusion-support"),
        ("fusion-dead-letter-coordinates", "fusion-dlq-coordinates"),
        ("verify-investigation", "verify"),
    ):
        sql(
            name,
            pg_script(
                installer.render(installer.ENTRIES[mode]),
                installer.sql_variables(cfg, mode),
            ),
        )
    sql(
        "business-identity-and-grants",
        pg_script(
            (
                DEPLOY / "aisoc21/streaming-candidate-20261115-01/database-access.sql"
            ).read_text(),
            {
                "expected_database": db,
                "reader_role": roles["reader"],
                "analysis_writer_role": roles["writer"],
                "tenant_id": c["tenant_id"],
                "actor_id": c["actor_id"],
                "actor_name": c["actor_name"],
                "actor_email": c["actor_email"],
                "candidate_id": c["project"],
            },
        ),
    )
    sql(
        "verify-pg-databases",
        "SELECT count(*) = 2 FROM pg_database WHERE datname IN ("
        + ",".join(map(pg_password_literal, (db, ueba)))
        + ");\n",
    )


def render_lake(site, receipt, c):
    roles = c["roles"]
    passwords = load(site / "db-credentials.json")
    _, lake, migrations = native_modules()

    def sql(name, text):
        (receipt / "sql" / (name + ".sql")).write_text(text)

    policy = lake.load_policy(
        site / "config/lake-storage.json", database=c["lake_database"]
    )
    db_lit = lake.sql_string(policy.database)
    sql(
        "check-lake-empty",
        f"SELECT count() FROM system.tables WHERE database = {db_lit};\n"
        + "SELECT count() FROM system.users WHERE name IN ("
        + ",".join(lake.sql_string(roles[k]) for k in ("lake_reader", "lake_writer"))
        + ");\n",
    )
    sql(
        "create-lake-schema",
        f"CREATE DATABASE IF NOT EXISTS {policy.database};\n"
        + lake.create_table_sql(policy),
    )
    native = (HERE / "source/services/api/clickhouse/001_init.sql").read_text()
    auxiliary = native[native.index("CREATE TABLE IF NOT EXISTS aisoc.alert_metrics") :]
    sql("create-lake-auxiliary", auxiliary.replace("aisoc.", policy.database + "."))
    sql(
        "apply-lake-migrations",
        migrations._LEDGER_DDL.format(database=policy.database)
        + ";\n"
        + ";\n".join(lake.migration_statements(policy))
        + ";\n",
    )
    sql(
        "record-lake-migrations",
        "".join(
            f"INSERT INTO {policy.database}._migrations (migration_id, description, statements) SELECT "
            f"{lake.sql_string(m.id)}, {lake.sql_string(m.description)}, toUInt32({len(lake.migration_statements(policy)) if m.id == '005_lake_ingress_v1' else 0});\n"
            for m in migrations.MIGRATIONS
        ),
    )
    sql(
        "lake-application-accounts",
        "".join(
            f"CREATE USER {roles[k]} IDENTIFIED WITH sha256_hash BY '{hashlib.sha256(passwords[k].encode()).hexdigest()}';\n"
            f"GRANT {grants} ON {policy.database}.* TO {roles[k]};\n"
            for k, grants in (
                ("lake_reader", "SELECT"),
                ("lake_writer", "SELECT,INSERT"),
            )
        ),
    )
    sql(
        "verify-lake-columns",
        f"SELECT name, type, default_kind, default_expression FROM system.columns WHERE database={db_lit} AND table='raw_events' ORDER BY position FORMAT JSONEachRow;\n",
    )
    sql(
        "verify-lake-layout",
        f"SELECT engine_full, partition_key, sorting_key, create_table_query FROM system.tables WHERE database={db_lit} AND name='raw_events' FORMAT JSONEachRow;\n",
    )
    sql(
        "verify-lake-tables",
        f"SELECT name FROM system.tables WHERE database={db_lit} ORDER BY name FORMAT JSONEachRow;\n",
    )
    sql(
        "verify-lake-migrations",
        f"SELECT migration_id, statements FROM {policy.database}._migrations ORDER BY migration_id FORMAT JSONEachRow;\n",
    )
    sql(
        "verify-lake-users",
        "SELECT name FROM system.users WHERE name IN ("
        + ",".join(lake.sql_string(roles[k]) for k in ("lake_reader", "lake_writer"))
        + ") ORDER BY name FORMAT JSONEachRow;\n",
    )
    return {
        "lake_users": sorted(roles[k] for k in ("lake_reader", "lake_writer")),
        "lake_tables": sorted({
            "raw_events", "_migrations",
            *re.findall(r"CREATE TABLE IF NOT EXISTS aisoc\.(\w+)", auxiliary),
        }),
    }


def read_result(receipt, name):
    require(
        (receipt / (name + ".status")).read_text().strip() == "0",
        "initialization.step." + name,
    )
    return (receipt / (name + ".out")).read_text().strip()


def check_empty(receipt, *, component="all"):
    if component in ("all", "postgres"):
        require(
            read_result(receipt, "check-pg-empty") == "0", "initialization.pg_not_empty"
        )
    if component == "postgres":
        return
    if component in ("all", "clickhouse"):
        require(
            read_result(receipt, "check-lake-empty").splitlines() == ["0", "0"],
            "initialization.lake_not_empty",
        )
    if component == "clickhouse":
        return
    expected = load(receipt / "expected.json")
    topics = expected["target"]["topics"] if component == "kafka" else expected["topics"]
    existing = set(read_result(receipt, "check-topics-empty").splitlines())
    require(
        not existing.intersection(topics.values()),
        "initialization.topic_exists",
    )


def save_install_profile(site, receipt, runtime, *, component="all"):
    """Preserve the original post-install maintenance contract without a client call."""
    c = require_bundled_initialization(site, component=component)
    roles = c["roles"]
    container = read_result(receipt, "postgres-container")
    require(
        re.fullmatch(r"[0-9a-f]{12,64}", container) is not None,
        "initialization.pg_container",
    )
    require(
        read_result(receipt, "postgres-identity") == c["project"] + "/postgres",
        "initialization.pg_identity",
    )
    settings = {
        "database": c["database"],
        "admin_role": roles["owner"],
        "function_owner": roles["owner"],
        "reader_role": roles["reader"],
        "timeout_seconds": int(runtime["INSTALL_TIMEOUT_SECONDS"]),
        "transport": "docker_socket",
        "psql_argv": [
            "docker",
            "--context",
            runtime["DOCKER_CONTEXT"],
            "exec",
            "-i",
            container,
            "psql",
            "-XwAtq",
        ],
    }
    limits = (
        f"lock_timeout_seconds = {int(runtime['LOCK_TIMEOUT_SECONDS'])}\n"
        f"statement_timeout_seconds = {int(runtime['STATEMENT_TIMEOUT_SECONDS'])}\n"
    )
    text = "".join(f"{key} = {json.dumps(value)}\n" for key, value in settings.items())
    text += "\n[environment]\n\n[cleanup]\n" + limits
    text += f"\n[analysis]\nwriter_role = {json.dumps(roles['writer'])}\n" + limits
    text += f"\n[analysis_ingress]\nrole = {json.dumps(roles['writer'])}\n" + limits
    profile = site / "database-install.toml"
    with profile.open("x") as stream:
        stream.write(text)
    installer = native_installer() if component == "postgres" else native_modules()[0]
    parsed = installer.load_profile(profile)
    require(
        parsed["psql_argv"] == settings["psql_argv"], "initialization.profile_readback"
    )


def check_component_origin(site, receipt, component):
    from site_kafka import compose_files

    require(component in ("postgres", "clickhouse", "kafka"), "initialization.component")
    c = require_bundled_initialization(site, component=component)
    reason = "pg" if component == "postgres" else component
    require(read_result(receipt, component + "-identity") == c["project"] + "/" + component,
            "initialization." + reason + "_identity")
    actual = read_result(receipt, component + "-compose-source").split(",")
    require(all(actual), "initialization." + reason + "_compose_source")
    require([str(Path(path).resolve()) for path in actual]
            == [str(path.resolve()) for path in compose_files(c, HERE)],
            "initialization." + reason + "_compose_source")


def lake_expressions(site, row, lake):
    # Match the native verifier's extraction; SQL formatting is not equivalence.
    create = row["create_table_query"]
    existing = dict(
        re.findall(
            r"CONSTRAINT\s+(\w+)\s+CHECK\s+(.+?)(?=,\s*(?:CONSTRAINT|INDEX)|\)\s*ENGINE)",
            create,
            re.DOTALL,
        )
    )
    expressions = {}
    for name, expression in lake.CONSTRAINTS.items():
        require(name in existing, "initialization.lake_constraint")
        expressions[name] = (existing[name], expression)
    ttl = re.search(r"\bTTL\s+(.+?)(?:\s+SETTINGS\b|$)", create, re.DOTALL)
    require(ttl is not None, "initialization.lake_ttl")
    policy = lake.load_policy(site / "config/lake-storage.json")
    expressions["ttl"] = (ttl[1], policy.ttl)
    return expressions


def check_lake(site, receipt, *, render_ast=False):
    _, lake, migrations = native_modules()
    actual = [
        json.loads(line)
        for line in read_result(receipt, "verify-lake-columns").splitlines()
    ]
    require(len(actual) == len(lake.COLUMNS), "initialization.lake_columns")
    for row, (name, kind, default, _codec) in zip(actual, lake.COLUMNS):
        require(row["name"] == name, "initialization.lake_column_name")
        require(
            tuple(
                map(
                    migrations._compact,
                    (row["type"], row["default_kind"], row["default_expression"]),
                )
            )
            == tuple(
                map(migrations._compact, (kind, "DEFAULT" if default else "", default))
            ),
            "initialization.lake_column_type",
        )
    layout = [
        json.loads(line)
        for line in read_result(receipt, "verify-lake-layout").splitlines()
    ]
    require(len(layout) == 1, "initialization.lake_layout")
    row = layout[0]
    compact = migrations._compact
    require(
        compact(row["engine_full"].split(" PARTITION BY", 1)[0])
        == "replacingmergetree(ingest_time)",
        "initialization.lake_engine",
    )
    require(
        compact(row["partition_key"])
        in {
            "(toyyyymm(event_time),tenant_id)",
            "tuple(toyyyymm(event_time),tenant_id)",
        },
        "initialization.lake_partition",
    )
    require(
        compact(row["sorting_key"]) == "tenant_id,event_time,class_uid,event_id",
        "initialization.lake_order",
    )
    for name, pair in lake_expressions(site, row, lake).items():
        ast = []
        for side, expression in zip(("actual", "expected"), pair):
            label = f"lake-ast-{name}-{side}"
            if render_ast:
                (receipt / "sql" / (label + ".sql")).write_text(
                    f"EXPLAIN AST SELECT {expression};\n"
                )
            else:
                records = [
                    json.loads(line)
                    for line in read_result(receipt, label).splitlines()
                ]
                require(
                    bool(records)
                    and all(
                        len(item) == 1 and isinstance(next(iter(item.values())), str)
                        for item in records
                    ),
                    "initialization.lake_ast_format",
                )
                ast.append(
                    compact("\n".join(next(iter(item.values())) for item in records))
                )
        if not render_ast:
            require(ast[0] == ast[1], "initialization.lake_ast." + name)


def verify_lake_completion(site, receipt, expected):
    check_lake(site, receipt)
    _, lake, migrations = native_modules()
    tables = {
        json.loads(line)["name"]
        for line in read_result(receipt, "verify-lake-tables").splitlines()
    }
    require(tables == set(expected["lake_tables"]), "initialization.lake_tables")
    ledger = [
        json.loads(line)
        for line in read_result(receipt, "verify-lake-migrations").splitlines()
    ]
    policy = lake.load_policy(site / "config/lake-storage.json")
    require(
        ledger
        == [
            {
                "migration_id": m.id,
                "statements": len(lake.migration_statements(policy))
                if m.id == "005_lake_ingress_v1"
                else 0,
            }
            for m in migrations.MIGRATIONS
        ],
        "initialization.lake_migrations",
    )
    users = [
        json.loads(line)["name"]
        for line in read_result(receipt, "verify-lake-users").splitlines()
    ]
    require(users == expected["lake_users"], "initialization.lake_users")
    return len(lake.COLUMNS)


def verify_topics(receipt, topics, partitions, replicas):
    for index, key in enumerate(TOPIC_KEYS):
        read_result(receipt, f"create-topic-{index}")
        body = read_result(receipt, f"describe-topic-{index}")
        require(
            re.search(r"Topic:\s*" + re.escape(topics[key]) + r"\s", body)
            is not None,
            "initialization.topic_name",
        )
        require(
            re.search(r"PartitionCount:\s*" + str(partitions) + r"\s", body)
            is not None,
            "initialization.topic_partitions",
        )
        require(
            re.search(
                r"ReplicationFactor:\s*" + str(replicas) + r"\s", body
            )
            is not None,
            "initialization.topic_replicas",
        )


def finish(site, receipt, *, component="all"):
    expected = load(receipt / "expected.json")
    if component == "kafka":
        c = require_bundled_initialization(site, component="kafka")
        require(kafka_initialization_state(site, c) == "started", "initialization.kafka_not_started")
        target = kafka_initialization_target(site, c)
        require(expected["target"] == target, "initialization.kafka_target_changed")
        verify_topics(receipt, target["topics"], expected["partitions"], expected["replicas"])
        with (site / KAFKA_COMPLETE).open("x") as stream:
            json.dump(target, stream)
        return
    if component != "clickhouse":
        require(
            read_result(receipt, "verify-pg-databases") == "t",
            "initialization.pg_databases",
        )
        require(
            "verified_socai2_v1_2_reader" in read_result(receipt, "verify-investigation"),
            "initialization.pg_schema",
        )
    if component == "postgres":
        c = require_bundled_initialization(site, component="postgres")
        require(postgres_initialization_state(site, c) == "started", "initialization.postgres_not_started")
        target = postgres_initialization_target(site, c)
        require(expected == target, "initialization.postgres_target_changed")
        with (site / POSTGRES_COMPLETE).open("x") as stream:
            json.dump(target, stream)
        return
    lake_columns = verify_lake_completion(site, receipt, expected)
    if component == "clickhouse":
        c = require_bundled_initialization(site, component="clickhouse")
        require(clickhouse_initialization_state(site, c) == "started", "initialization.clickhouse_not_started")
        target = clickhouse_initialization_target(site, c)
        require(expected["target"] == target, "initialization.clickhouse_target_changed")
        with (site / CLICKHOUSE_COMPLETE).open("x") as stream:
            json.dump(target, stream)
        return
    verify_topics(receipt, expected["topics"], expected["partitions"], expected["replicas"])
    with (site / "receipts/initialized.json").open("x") as stream:
        json.dump(
            {
                "project": expected["project"],
                "database": expected["database"],
                "lake_columns": lake_columns,
                "topics": len(TOPIC_KEYS),
            },
            stream,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=(
            "prepare",
            "check-empty",
            "check-origin",
            "begin",
            "render-lake-ast",
            "check-lake",
            "finish",
        ),
    )
    parser.add_argument("--site", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--runtime-config", type=Path, required=True)
    parser.add_argument("--component", choices=("all", "postgres", "clickhouse", "kafka"), default="all")
    args = parser.parse_args()
    os.umask(0o077)
    site, receipt = args.site.resolve(strict=True), args.receipt.resolve(strict=True)
    require(receipt.parent == site / "receipts", "initialization.receipt_path")
    runtime = runtime_config(args.runtime_config)
    if args.action == "prepare":
        prepare(site, receipt, runtime, component=args.component)
    elif args.action == "check-empty":
        check_empty(receipt, component=args.component)
    elif args.action == "check-origin":
        check_component_origin(site, receipt, args.component)
    elif args.action == "begin":
        check_empty(receipt, component=args.component)
        expected = load(receipt / "expected.json")
        if args.component == "kafka":
            marker, value = KAFKA_START, expected["target"]
        elif args.component == "clickhouse":
            marker, value = CLICKHOUSE_START, expected["target"]
        elif args.component == "postgres":
            marker, value = POSTGRES_START, expected
        else:
            marker = "receipts/initialization-start.json"
            value = {"project": expected["project"], "database": expected["database"]}
        with (site / marker).open("x") as stream:
            json.dump(value, stream)
        if args.component in ("all", "postgres"):
            save_install_profile(site, receipt, runtime, component=args.component)
    elif args.action == "render-lake-ast":
        check_lake(site, receipt, render_ast=True)
    elif args.action == "check-lake":
        check_lake(site, receipt)
    else:
        finish(site, receipt, component=args.component)


if __name__ == "__main__":
    main()
