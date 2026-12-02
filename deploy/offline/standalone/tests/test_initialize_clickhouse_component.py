"""Mixed-CH initialization checks using public fixture rows and host command substitutes."""

import hashlib
import json
import os
import platform
import shlex
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import configure
import initialize
import initialize_files
import site_check_plan
import site_config
import site_update
import test_initialize_postgres_component as pg_fixture


def lake_fixture_output(site, receipt, stage, *, bad_ast=False):
    """Controlled client rows, not results from a real ClickHouse or AST parser."""
    _, lake, migrations = initialize_files.native_modules()
    policy = lake.load_policy(site / "config/lake-storage.json")
    expected = configure.load(receipt / "expected.json")
    if stage == "check-lake-empty":
        return "0\n0"
    if stage == "verify-lake-columns":
        return "\n".join(json.dumps({"name": name, "type": kind,
                                    "default_kind": "DEFAULT" if default else "",
                                    "default_expression": default})
                         for name, kind, default, _ in lake.COLUMNS)
    if stage == "verify-lake-layout":
        create = (lake.create_table_sql(policy)
                  .replace("isNull(is_alert) OR is_alert IN (0, 1)",
                           "isNull(is_alert) OR (is_alert IN (0, 1))")
                  .replace(policy.ttl, "(" + policy.ttl + ")"))
        return json.dumps({"engine_full": "ReplacingMergeTree(ingest_time)",
                           "partition_key": "(toYYYYMM(event_time), tenant_id)",
                           "sorting_key": "tenant_id, event_time, class_uid, event_id",
                           "create_table_query": create.rstrip(";\n")})
    if stage.startswith("lake-ast-"):
        name, side = stage.removeprefix("lake-ast-").rsplit("-", 1)
        assert name in {*lake.CONSTRAINTS, "ttl"} and side in ("actual", "expected")
        value = "fixture-identical-AST-" + name
        if bad_ast and (name, side) == ("ttl", "actual"):
            value = "fixture-different-AST-ttl"
        return json.dumps({"explain": value})
    if stage == "verify-lake-tables":
        return "\n".join(json.dumps({"name": name}) for name in expected["lake_tables"])
    if stage == "verify-lake-migrations":
        return "\n".join(json.dumps({"migration_id": migration.id,
                                    "statements": len(lake.migration_statements(policy))
                                    if migration.id == "005_lake_ingress_v1" else 0})
                         for migration in migrations.MIGRATIONS)
    if stage == "verify-lake-users":
        return "\n".join(json.dumps({"name": name}) for name in expected["lake_users"])
    assert stage in {"create-lake-schema", "create-lake-auxiliary", "apply-lake-migrations",
                     "record-lake-migrations", "lake-application-accounts"}
    return ""


def docker_substitute():
    args = sys.argv[2:]
    assert args[:2] == ["--context", "default"]
    args = args[2:]
    # Reuse the proven file-only Python/runtime handling, without another framework.
    if args[0] in {"run", "version", "context", "image", "volume", "network"} or args[:2] == ["compose", "version"]:
        return pg_fixture.docker_substitute()
    site = Path(os.environ["TEST_PG_SITE"])
    media = Path(os.environ["TEST_PG_MEDIA"])
    initialize_files.HERE = media
    initialize_files.DEPLOY = pg_fixture.REPOSITORY / "deploy"
    project = configure.load(site / "site.json")["project"]
    container = "b" * 64
    if args[0] == "ps":
        print(container)
        return 0
    if args[0] == "inspect":
        template = args[args.index("--format") + 1]
        labels = {"com.docker.compose.project": project,
                  "com.docker.compose.service": "clickhouse",
                  "com.docker.compose.project.config_files": str(media / "compose.yaml"),
                  "org.socai2.site-directory": str(site)}
        if template.startswith('{"Id":'):
            print(json.dumps({"Id": container, "Config": {"Labels": labels},
                              "Mounts": [], "State": {"Status": "running"}}))
        elif "project.config_files" in template:
            print(labels["com.docker.compose.project.config_files"])
        else:
            assert "com.docker.compose.service" in template
            print(project + "/clickhouse")
        return 0
    assert args[0] == "compose"
    command = args[1:]
    while command[0] in ("--env-file", "-f"):
        command = command[2:]
    if command == ["config", "--quiet"]:
        return 0
    if command[:2] == ["ps", "-q"]:
        assert command[2:] == ["clickhouse"], "non-CH container selected"
        print(container)
        return 0
    assert command[:4] == ["exec", "-T", "clickhouse", "sh"], "non-CH client selected"
    receipt = max((site / "receipts").glob("initialize-shell.*"), key=lambda p: p.stat().st_mtime_ns)
    stage = (receipt / "current-stage").read_text().strip()
    sql = sys.stdin.buffer.read()
    if stage.startswith("lake-ast-"):
        assert sql.startswith(b"EXPLAIN AST SELECT ")
    with Path(os.environ["TEST_PG_COMMANDS"]).open("a") as stream:
        stream.write(json.dumps({"stage": stage, "service": "clickhouse",
                                 "sql_sha256": hashlib.sha256(sql).hexdigest()}) + "\n")
    print(lake_fixture_output(site, receipt, stage, bad_ast=os.environ.get("TEST_CH_BAD_AST") == "yes"))
    return 0


class ClickhouseComponentTests(unittest.TestCase):
    setUp = pg_fixture.PostgresComponentTests.setUp
    receipt = pg_fixture.PostgresComponentTests.receipt
    result = staticmethod(pg_fixture.PostgresComponentTests.result)

    def fresh_site(self, name, *, mixed=True, clickhouse_mode="bundled"):
        source = configure.load(pg_fixture.STANDALONE / "site.example.json")
        source["project"] = "fixture-ch-component"
        source["tenant_id"] = "00000000-0000-4000-8000-000000000001"
        source["actor_id"] = "00000000-0000-4000-8000-000000000002"
        source["credentials"]["database_roles"].update(owner="fixture-pg-password", lake_admin="fixture-lake-password")
        if clickhouse_mode is None:
            source["connections"]["clickhouse"].pop("mode")
        else:
            source["connections"]["clickhouse"]["mode"] = clickhouse_mode
        if mixed:
            source["connections"]["postgres"].update(mode="existing", host="postgres.fixture.invalid")
            source["connections"]["kafka"].pop("public_listener")
            source["connections"]["kafka"]["mode"] = "existing"
            source["connections"]["kafka"]["transport"]["KAFKA_BOOTSTRAP_SERVERS"] = "kafka.fixture.invalid:9092"
        else:
            source["connections"]["kafka"]["public_listener"]["advertised_host"] = "broker.fixture.invalid"
        site = self.root / name
        site.mkdir(mode=0o700)
        site_update.prepare_site(source, site, site)
        return site

    def helper(self, action, site, receipt):
        args = ["initialize_files.py", action, "--site", str(site), "--receipt", str(receipt),
                "--runtime-config", str(self.media / "initialization-runtime.env"), "--component", "clickhouse"]
        with patch.object(sys, "argv", args), patch.object(platform, "system", return_value="Linux"), \
                patch.object(platform, "machine", return_value="x86_64"):
            initialize_files.main()

    def native_readback(self, site, receipt):
        for name in ("verify-lake-columns", "verify-lake-layout"):
            self.result(receipt, name, lake_fixture_output(site, receipt, name))
        self.helper("render-lake-ast", site, receipt)
        _, lake, _ = initialize_files.native_modules()
        layout = json.loads(lake_fixture_output(site, receipt, "verify-lake-layout"))
        for name, pair in initialize_files.lake_expressions(site, layout, lake).items():
            for side, expression in zip(("actual", "expected"), pair):
                stage = f"lake-ast-{name}-{side}"
                self.assertEqual((receipt / "sql" / (stage + ".sql")).read_text(),
                                 f"EXPLAIN AST SELECT {expression};\n")
                self.result(receipt, stage, lake_fixture_output(site, receipt, stage))
        for name in ("verify-lake-tables", "verify-lake-migrations", "verify-lake-users"):
            self.result(receipt, name, lake_fixture_output(site, receipt, name))

    def test_input_lake_sql_matches_all_and_native_policy_reads_back(self):
        site, bundled = self.fresh_site("mixed"), self.fresh_site("all", mixed=False)
        receipt, all_receipt = self.receipt(site), self.receipt(bundled)
        initialize_files.prepare(site, receipt, self.runtime, component="clickhouse")
        initialize_files.prepare(bundled, all_receipt, self.runtime)
        files = {path.name: path.read_bytes() for path in (receipt / "sql").glob("*.sql")}
        self.assertEqual(set(files), {name + ".sql" for name in (
            "check-lake-empty", "create-lake-schema", "create-lake-auxiliary", "apply-lake-migrations",
            "record-lake-migrations", "lake-application-accounts", "verify-lake-columns",
            "verify-lake-layout", "verify-lake-tables", "verify-lake-migrations", "verify-lake-users")})
        self.assertTrue(all(body == (all_receipt / "sql" / name).read_bytes() for name, body in files.items()))
        config = configure.load(site / "site.json")
        self.assertTrue(site_config.collect(site, config) == config)
        _, lake, _ = initialize_files.native_modules()
        policy = lake.load_policy(site / "config/lake-storage.json", database=config["lake_database"])
        self.assertTrue(files["create-lake-schema.sql"].decode().endswith(lake.create_table_sql(policy)))
        expected = configure.load(receipt / "expected.json")
        self.assertEqual(expected["target"], site_update.clickhouse_initialization_target(site, config))
        self.native_readback(site, receipt)
        initialize_files.check_lake(site, receipt)
        self.assertFalse((site / "database-install.toml").exists())
        self.assertFalse((site / "receipts/initialized.json").exists())

    def test_component_markers_stop_partial_and_release_only_lake_plan(self):
        for label, mode in (("missing-mode", None), ("existing-same-host", "existing")):
            invalid = self.fresh_site(label, clickhouse_mode=mode)
            connection = configure.load(invalid / "site.json")["connections"]["clickhouse"]
            self.assertEqual((connection["host"], connection["port"]), ("clickhouse", 9000))
            with self.assertRaises(site_config.SiteImportError):
                site_update.require_bundled_initialization(invalid, component="clickhouse")
        site = self.fresh_site("markers")
        config, before_rows = site_check_plan.plan(site, "configured")
        before = {row[0]: row for row in before_rows}
        self.assertEqual(before["lake-reader"][2:4], ("clickhouse", "yes"))
        receipt = self.receipt(site)
        self.helper("prepare", site, receipt)
        self.result(receipt, "check-lake-empty", "0\n0")
        self.helper("begin", site, receipt)
        self.assertEqual(site_update.clickhouse_initialization_state(site, config), "started")
        with self.assertRaisesRegex(site_config.SiteImportError, "check.clickhouse_initialization_incomplete"):
            site_check_plan.plan(site, "storage")
        with self.assertRaises(site_config.SiteImportError):
            self.helper("prepare", site, self.receipt(site, "retry"))
        with self.assertRaisesRegex(site_config.SiteImportError, "initialization.clickhouse_component_exists"):
            site_update.require_bundled_initialization(site)
        with patch.object(initialize.subprocess, "run", side_effect=AssertionError("CH partial called Docker")):
            for dlq_only in (False, True):
                with self.assertRaises(site_config.SiteImportError):
                    initialize.initialize(site, dlq_only=dlq_only)
        self.native_readback(site, receipt)
        target = configure.load(site / site_update.CLICKHOUSE_START)
        configure.save(site / site_update.CLICKHOUSE_START, dict(target, lake_database="other_fixture_lake"))
        with self.assertRaisesRegex(site_config.SiteImportError, "initialization.clickhouse_target_changed"):
            self.helper("finish", site, receipt)
        self.assertFalse((site / site_update.CLICKHOUSE_COMPLETE).exists())
        configure.save(site / site_update.CLICKHOUSE_START, target)
        self.helper("finish", site, receipt)
        self.assertEqual(configure.load(site / site_update.CLICKHOUSE_COMPLETE), target)
        self.assertEqual(site_update.clickhouse_initialization_state(site, config), "complete")
        _, after_rows = site_check_plan.plan(site, "configured")
        after = {row[0]: row for row in after_rows}
        for name, before_row in before.items():
            if name in ("lake-reader", "lake-writer"):
                self.assertEqual(after[name][2:4], ("clickhouse", "no"))
            else:
                self.assertEqual(before_row, after[name])
        self.assertFalse((site / "database-install.toml").exists())
        for marker in ("receipts/initialization-start.json", "receipts/initialized.json",
                       site_update.POSTGRES_START, site_update.POSTGRES_COMPLETE):
            self.assertFalse((site / marker).exists())

    def run_shell(self, site, *, bad_ast=False):
        binaries = self.root / (site.name + "-bin")
        binaries.mkdir()
        docker = binaries / "docker"
        docker.write_text("#!/bin/sh\nexec " + shlex.join([sys.executable, str(Path(__file__).resolve()), "--docker-substitute"]) + ' "$@"\n')
        docker.chmod(0o700)
        uname = binaries / "uname"
        uname.write_text('#!/bin/sh\ncase "$1" in -s) echo Linux ;; -m) echo x86_64 ;; *) exit 2 ;; esac\n')
        uname.chmod(0o700)
        commands = self.root / (site.name + "-commands.jsonl")
        environment = {**os.environ, "PATH": str(binaries) + os.pathsep + os.environ["PATH"],
                       "TEST_PG_SITE": str(site), "TEST_PG_MEDIA": str(self.media),
                       "TEST_PG_COMMANDS": str(commands), "TEST_CH_BAD_AST": "yes" if bad_ast else "no"}
        result = subprocess.run(["/bin/sh", str(self.media / "initialize.sh"), "--site", str(site),
                                 "--component", "clickhouse"], check=False, capture_output=True, text=True, env=environment)
        receipt = next((site / "receipts").glob("initialize-shell.*"))
        rows = [json.loads(line) for line in commands.read_text().splitlines()] if commands.exists() else []
        return result, receipt, rows

    def test_shell_only_lake_success_and_ast_failure_stop(self):
        site = self.fresh_site("shell-success")
        result, receipt, rows = self.run_shell(site)
        self.assertEqual(result.returncode, 0, (receipt / "status").read_text())
        self.assertTrue(rows and all(row["service"] == "clickhouse" for row in rows))
        self.assertEqual(rows[-1]["stage"], "verify-lake-users")
        self.assertTrue((site / site_update.CLICKHOUSE_COMPLETE).is_file())
        self.assertFalse((site / "database-install.toml").exists())
        self.assertFalse((site / "receipts/initialized.json").exists())
        self.assertFalse(any("pg-" in path.name or "topic" in path.name for path in receipt.iterdir()))
        failed = self.fresh_site("shell-bad-ast")
        result, receipt, rows = self.run_shell(failed, bad_ast=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual((receipt / "status").read_text(), "stage=check-lake-schema\nexit_code=1\n")
        self.assertTrue((failed / site_update.CLICKHOUSE_START).is_file())
        self.assertFalse((failed / site_update.CLICKHOUSE_COMPLETE).exists())
        self.assertFalse((failed / "database-install.toml").exists())
        self.assertFalse((failed / "receipts/initialized.json").exists())
        stages = {row["stage"] for row in rows}
        self.assertNotIn("record-lake-migrations", stages)
        self.assertNotIn("lake-application-accounts", stages)
        self.assertFalse((receipt / "finish-readback.status").exists())


if __name__ == "__main__":
    if sys.argv[1:2] == ["--docker-substitute"]:
        raise SystemExit(docker_substitute())
    unittest.main()
