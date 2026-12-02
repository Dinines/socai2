"""Initialize new Compose-owned databases and topics using the selected release."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import tomllib
from configure import DEPLOY, HERE, load, save


def pg_password_literal(value):
    return "E'" + value.replace("\\", "\\\\").replace("'", "''") + "'"


def initialize(site, *, dlq_only=False):
    from site_config import require
    from site_kafka import compose_environment as verified_compose_environment
    from site_kafka import compose_files
    from site_update import (
        POSTGRES_COMPLETE,
        POSTGRES_START,
        postgres_initialization_state,
        require_bundled_initialization,
    )

    site = Path(site).resolve()
    component = "postgres" if dlq_only and any((site / name).exists() for name in (POSTGRES_START, POSTGRES_COMPLETE)) else "all"
    cfg = require_bundled_initialization(site, component=component)
    if dlq_only and component == "postgres":
        require(postgres_initialization_state(site, cfg) == "complete", "initialization.postgres_incomplete")
    # Compose gives the parent environment precedence over --env-file. Bind all
    # interpolation variables to the checked site before creating any receipts.
    compose_environment = {**os.environ, **verified_compose_environment(cfg, site, HERE)}
    selected_compose = compose_files(cfg, HERE)
    maintenance_profile = None
    docker = ["docker"]
    if component == "postgres":
        from initialize_files import native_installer

        maintenance_profile = native_installer().load_profile(site / "database-install.toml")
        require(maintenance_profile["transport"] == "docker_socket", "initialization.pg_profile_transport")
        docker += ["--context", maintenance_profile["psql_argv"][2]]
    roles, database, ueba = cfg["roles"], cfg["database"], cfg["ueba_database"]
    records = site / "receipts"
    if dlq_only:
        records = Path(tempfile.mkdtemp(prefix="fusion-dlq-", dir=records))
    else:
        # An interrupted new installation needs inspection before another attempt.
        with (records / "initialization-start.json").open("x") as stream:
            json.dump({"project": cfg["project"], "database": database}, stream)
    compose = [
        *docker,
        "compose",
        "--env-file",
        site / "compose.env",
        *(arg for path in selected_compose for arg in ("-f", path)),
    ]

    def step(label, command, *, data=None, extra_env=None):
        print(label, flush=True)
        result = subprocess.run(
            command,
            check=False,
            input=data,
            capture_output=True,
            text=True,
            env={**compose_environment, **(extra_env or {})},
        )
        (records / (label + ".out")).write_text(result.stdout)
        (records / (label + ".err")).write_text(result.stderr)
        if result.returncode:
            raise SystemExit(
                f"Stopped at {label} (exit {result.returncode}); see private site receipts"
            )
        return result.stdout.strip()

    def pg(label, db, sql, variables=None):
        args = [arg for k, v in (variables or {}).items() for arg in ("-v", f"{k}={v}")]
        return step(
            label,
            [
                *compose,
                "exec",
                "-T",
                "postgres",
                "psql",
                "-XwAtq",
                "-v",
                "ON_ERROR_STOP=1",
                "-U",
                roles["owner"],
                "-d",
                db,
                *args,
            ],
            data=sql,
        )

    container = step("postgres-container", [*compose, "ps", "-q", "postgres"])
    if (
        not container
        or step(
            "postgres-project",
            [
                *docker,
                "inspect",
                "--format",
                '{{index .Config.Labels "com.docker.compose.project"}}',
                container,
            ],
        )
        != cfg["project"]
    ):
        raise SystemExit("Selected project has no matching PostgreSQL container")
    profile = site / "database-install.toml"
    if component == "postgres":
        require(container == maintenance_profile["psql_argv"][5], "initialization.pg_profile_container")
        origin = step("postgres-site", [*docker, "inspect", "--format",
            '{{index .Config.Labels "org.socai2.site-directory"}}', container])
        require(origin == str(site), "initialization.pg_profile_site")
        sources = step("postgres-compose-source", [*docker, "inspect", "--format",
            '{{index .Config.Labels "com.docker.compose.project.config_files"}}', container])
        require([str(Path(path).resolve()) for path in sources.split(",")]
                == [str(path.resolve()) for path in selected_compose], "initialization.pg_compose_source")

    def ensure_dlq():
        if maintenance_profile is not None:
            install_config = maintenance_profile
        else:
            with profile.open("rb") as stream:
                install_config = tomllib.load(stream)
        writer = install_config["analysis_ingress"]
        if (
            install_config["database"],
            install_config["function_owner"],
            writer["role"],
        ) != (database, roles["owner"], roles["writer"]):
            raise SystemExit(
                "Site and database installation profile name different targets"
            )
        pg(
            "fusion-dead-letter-coordinates",
            database,
            (HERE / "fusion_dead_letter_coordinates.sql").read_text(),
            {
                "expected_database": database,
                "function_owner": roles["owner"],
                "analysis_ingress_role": writer["role"],
                "analysis_ingress_lock_timeout": f"{writer['lock_timeout_seconds']}s",
                "analysis_ingress_statement_timeout": f"{writer['statement_timeout_seconds']}s",
            },
        )

    if dlq_only:
        ensure_dlq()
        print(
            "Fusion dead-letter coordinate types, nullability and insert privileges verified"
        )
        return
    pw = load(site / "db-credentials.json")
    if (
        pg(
            "check-empty-targets",
            "postgres",
            "SELECT count(*) FROM pg_database WHERE datname IN (:'db', :'ueba');",
            {"db": database, "ueba": ueba},
        )
        != "0"
    ):
        raise SystemExit(
            "New database names already exist; stopped before provisioning"
        )
    # Supplied or generated passwords enter psql through stdin as escaped literals.
    create = (
        "BEGIN;\n"
        + "".join(
            f"CREATE ROLE \"{roles[k]}\" LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD {pg_password_literal(pw[k])};\n"
            for k in ("reader", "writer", "ueba_owner", "ueba")
        )
        + "COMMIT;\n"
    )
    create += f'CREATE DATABASE "{database}" OWNER "{roles["owner"]}" TEMPLATE template0 ENCODING \'UTF8\';\n'
    create += f'CREATE DATABASE "{ueba}" OWNER "{roles["ueba_owner"]}" TEMPLATE template0 ENCODING \'UTF8\';\n'
    pg("create-fresh-databases", "postgres", create)
    pg(
        "ueba-grants",
        ueba,
        'REVOKE ALL ON DATABASE :"db" FROM PUBLIC; GRANT CONNECT ON DATABASE :"db" TO :"runtime";\n'
        'GRANT USAGE ON SCHEMA public TO :"runtime";\n'
        'ALTER DEFAULT PRIVILEGES FOR ROLE :"owner" IN SCHEMA public GRANT SELECT,INSERT,UPDATE,DELETE ON TABLES TO :"runtime";\n'
        'ALTER DEFAULT PRIVILEGES FOR ROLE :"owner" IN SCHEMA public GRANT SELECT,USAGE ON SEQUENCES TO :"runtime";\n',
        {"db": ueba, "owner": roles["ueba_owner"], "runtime": roles["ueba"]},
    )
    context = step("docker-context", ["docker", "context", "show"])
    # The existing installer accepts a fixed container ID and explicit Docker context.
    settings = {
        "database": database,
        "admin_role": roles["owner"],
        "function_owner": roles["owner"],
        "reader_role": roles["reader"],
        "timeout_seconds": 180,
        "transport": "docker_socket",
        "psql_argv": [
            "docker",
            "--context",
            context,
            "exec",
            "-i",
            container,
            "psql",
            "-XwAtq",
        ],
    }
    limits = "lock_timeout_seconds = 3\nstatement_timeout_seconds = 60\n"
    profile.write_text(
        "".join(f"{k} = {json.dumps(v)}\n" for k, v in settings.items())
        + "\n[environment]\n\n[cleanup]\n"
        + limits
        + f'\n[analysis]\nwriter_role = "{roles["writer"]}"\n'
        + limits
        + f'\n[analysis_ingress]\nrole = "{roles["writer"]}"\n'
        + limits
    )
    install = [sys.executable, DEPLOY / "database/install_reader.py"]
    step("initialize-current", [*install, "initialize-current", "--profile", profile])
    access = (
        DEPLOY / "aisoc21/streaming-candidate-20261115-01/database-access.sql"
    ).read_text()
    pg(
        "business-identity-and-grants",
        database,
        access,
        {
            "expected_database": database,
            "reader_role": roles["reader"],
            "analysis_writer_role": roles["writer"],
            "tenant_id": cfg["tenant_id"],
            "actor_id": cfg["actor_id"],
            "actor_name": cfg["actor_name"],
            "actor_email": cfg["actor_email"],
            "candidate_id": cfg["project"],
        },
    )
    step("fusion-support", [*install, "fusion-support", "--profile", profile])
    ensure_dlq()
    step("verify-investigation", [*install, "verify", "--profile", profile])
    for name, topic in load(site / "topics.json").items():
        kafka = [
            *compose,
            "exec",
            "-T",
            "kafka",
            "kafka-topics",
            "--bootstrap-server",
            "kafka:9092",
            "--topic",
            topic,
        ]
        step(
            "create-topic-" + name,
            [*kafka, "--create", "--partitions", "1", "--replication-factor", "1"],
        )
        step("describe-topic-" + name, [*kafka, "--describe"])
    db = cfg["lake_database"]
    ch = [
        *compose,
        "exec",
        "-T",
        "clickhouse",
        "sh",
        "-ec",
        'exec clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --multiquery',
    ]
    # Render the selected lake's raw_events DDL from the pinned application's policy loader.
    run_api = [
        *compose,
        "run",
        "--rm",
        "--no-deps",
        "-T",
        "--entrypoint",
        "python",
        "investigation-http",
    ]
    ddl = step(
        "render-lake-schema",
        [
            *run_api,
            "-m",
            "app.scripts.lake_schema",
            "--profile",
            "/app/config/lake-storage.json",
            "--output",
            "/dev/stdout",
        ],
    )
    step("create-lake-schema", ch, data=ddl)
    # The release DDL supplies the two independent auxiliary tables as well.
    native = (HERE / "source/services/api/clickhouse/001_init.sql").read_text()
    start = native.index("CREATE TABLE IF NOT EXISTS aisoc.alert_metrics")
    step("create-lake-auxiliary", ch, data=native[start:].replace("aisoc.", db + "."))
    options = {
        "CLICKHOUSE_USER": roles["lake_admin"],
        "CLICKHOUSE_PASSWORD": pw["lake_admin"],
    }
    step(
        "apply-lake-migrations",
        [
            *compose,
            "run",
            "--rm",
            "--no-deps",
            "-T",
            "-e",
            "CLICKHOUSE_USER",
            "-e",
            "CLICKHOUSE_PASSWORD",
            "--entrypoint",
            "python",
            "investigation-http",
            "-m",
            "app.scripts.lake_schema",
            "--profile",
            "/app/config/lake-storage.json",
            "--apply",
        ],
        extra_env=options,
    )
    sql = ""
    for k, grants in (("lake_reader", "SELECT"), ("lake_writer", "SELECT,INSERT")):
        digest = hashlib.sha256(pw[k].encode()).hexdigest()
        sql += f"CREATE USER {roles[k]} IDENTIFIED WITH sha256_hash BY '{digest}';\nGRANT {grants} ON {db}.* TO {roles[k]};\n"
    step("lake-application-accounts", ch, data=sql)
    count = step(
        "verify-lake-columns",
        ch,
        data=f"SELECT count() FROM system.columns WHERE database='{db}' AND table='raw_events';",
    )
    if count != "62":
        raise SystemExit("Selected lake schema does not match the 62-column release")
    save(
        records / "initialized.json",
        {
            "project": cfg["project"],
            "database": database,
            "lake_columns": int(count),
            "topics": 4,
        },
    )
    print("Fresh databases and topics initialized and verified")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--site", type=Path, required=True)
    p.add_argument(
        "--fusion-dlq-only",
        action="store_true",
        help="upgrade only the rejection coordinates on an installed site",
    )
    args = p.parse_args()
    os.umask(0o077)
    initialize(args.site.resolve(strict=True), dlq_only=args.fusion_dlq_only)
