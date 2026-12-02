"""Mixed-PG file and host-shell checks; all Docker/database calls are substitutes."""

import contextlib
import hashlib
import io
import json
import os
import platform
import runpy
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

STANDALONE = Path(__file__).resolve().parents[1]
REPOSITORY = STANDALONE.parents[2]
sys.path.insert(0, str(STANDALONE))

import configure
import initialize
import initialize_files
import site_check_plan
import site_config
import site_update


def docker_substitute():
    """Run the actual file-only Python helper; substitute only host commands."""
    args = sys.argv[2:]
    assert args[:2] == ["--context", "default"]
    args = args[2:]
    site = Path(os.environ["TEST_PG_SITE"])
    media = Path(os.environ["TEST_PG_MEDIA"])
    container = "a" * 64
    project = configure.load(site / "site.json")["project"]
    if args[0] == "run":
        # The test host is not claimed to be a Linux/container validation.
        # The same file helper is executed locally with its platform simulated.
        if "--entrypoint" in args:
            start = args.index("--entrypoint")
            assert args[start + 1] == "python"
            command = args[start + 3:]
        else:
            command = args[args.index("python") + 1:]
        if command[0] == "-B":
            command = command[1:]
        command = [str(media / "initialization-runtime.env")
                   if value == "/run/initialization-runtime.env" else value
                   for value in command]
        configure.HERE = media
        configure.DEPLOY = REPOSITORY / "deploy"
        configure.LOCAL = configure.DEPLOY / "local-investigation"
        initialize_files.HERE = media
        initialize_files.DEPLOY = configure.DEPLOY
        with patch.object(platform, "system", return_value="Linux"), \
                patch.object(platform, "machine", return_value="x86_64"), \
                patch.object(sys, "argv", command):
            runpy.run_path(command[0], run_name="__main__")
        return 0
    if args[:2] == ["context", "inspect"]:
        print("unix:///fixture/docker.sock")
        return 0
    if args[:2] == ["image", "inspect"]:
        print("linux/amd64")
        return 0
    if args[0] == "version" or args[:2] == ["compose", "version"]:
        return 0
    if args[0] == "ps":
        print(container)
        return 0
    if args[0] in ("volume", "network"):
        assert args[1] == "ls"
        return 0
    if args[0] == "inspect":
        format_text = args[args.index("--format") + 1]
        labels = {
            "com.docker.compose.project": project,
            "com.docker.compose.service": "postgres",
            "com.docker.compose.project.config_files": str(media / "compose.yaml"),
            "org.socai2.site-directory": str(site),
        }
        if format_text.startswith('{"Id":'):
            print(json.dumps({"Id": container, "Config": {"Labels": labels},
                              "Mounts": [], "State": {"Status": "running"}}))
        elif "project.config_files" in format_text:
            print(labels["com.docker.compose.project.config_files"])
        else:
            assert "com.docker.compose.service" in format_text
            print(project + "/postgres")
        return 0
    assert args[0] == "compose"
    command = args[1:]
    while command[0] in ("--env-file", "-f"):
        command = command[2:]
    if command == ["config", "--quiet"]:
        return 0
    if command[:2] == ["ps", "-q"]:
        assert command[2:] == ["postgres"], "non-PG container selected"
        print(container)
        return 0
    assert command[:4] == ["exec", "-T", "postgres", "psql"], "non-PG client selected"
    receipt = max((site / "receipts").glob("initialize-shell.*"), key=lambda p: p.stat().st_mtime_ns)
    stage = (receipt / "current-stage").read_text().strip()
    sql = sys.stdin.buffer.read()
    with Path(os.environ["TEST_PG_COMMANDS"]).open("a") as stream:
        stream.write(json.dumps({"stage": stage, "service": "postgres",
                                 "sql_sha256": hashlib.sha256(sql).hexdigest()}) + "\n")
    if stage == os.environ.get("TEST_PG_FAIL_STAGE"):
        return 7
    print({"check-pg-empty": "0", "verify-pg-databases": "t",
           "verify-investigation": "verified_socai2_v1_2_reader"}.get(stage, ""))
    return 0


class PostgresComponentTests(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.root = Path(self.scratch.name).resolve()
        self.media = self.root / "media/deployment"
        self.media.mkdir(parents=True)
        for name in ("initialize.sh", "initialize_files.py", "site-tools.sh", "site_ownership.py",
                     "compose.yaml", "compose.kafka-public.yaml", "site.example.json"):
            shutil.copyfile(STANDALONE / name, self.media / name)
        shutil.copyfile(REPOSITORY / "deploy/database/fusion_dead_letter_coordinates.sql",
                        self.media / "fusion_dead_letter_coordinates.sql")
        for relative in ("deploy/database/install_reader.py", "services/api/app/db/lake_schema.py",
                         "services/api/app/db/lake_columns_v1.json", "services/api/app/db/lake_migrations.py",
                         "services/api/clickhouse/001_init.sql"):
            dest = self.media / "source" / relative
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(REPOSITORY / relative, dest)
        (self.media / "openapi.json").write_text("{}\n")
        configure.save(self.media.parent / "manifest.json", {
            "platform": "linux/amd64", "images": {
                role: {"tag": f"fixture/{role}:local", "config_digest": "fixture-" + role}
                for role in ("zookeeper", "kafka", "postgres", "redis", "clickhouse", "litellm",
                             "investigation-http", "dispatcher", "ueba", "fusion", "workbench")},
        })
        self.runtime = dict(line.split("=", 1) for line in
                            (STANDALONE / "initialization-runtime.env").read_text().splitlines()
                            if line and not line.startswith("#"))
        # Keep every delivered default; only the command-substitute image and
        # this test interpreter differ from the offline Linux Python image.
        self.runtime.update(PYTHON_IMAGE="fixture/python:local", PYTHON_VERSION=platform.python_version())
        (self.media / "initialization-runtime.env").write_text(
            "".join(f"{key}={value}\n" for key, value in self.runtime.items()))
        (self.media.parent / "SHA256SUMS").write_text("".join(
            f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.relative_to(self.media.parent)}\n"
            for path in sorted(self.media.rglob("*")) if path.is_file()))
        environment = contextlib.ExitStack()
        environment.enter_context(patch.multiple(
            configure, HERE=self.media, DEPLOY=REPOSITORY / "deploy",
            LOCAL=REPOSITORY / "deploy/local-investigation"))
        environment.enter_context(patch.multiple(
            initialize_files, HERE=self.media, DEPLOY=REPOSITORY / "deploy"))
        environment.enter_context(patch.object(initialize, "HERE", self.media))
        self.addCleanup(environment.close)
        previous = os.umask(0o077)
        self.addCleanup(os.umask, previous)

    def fresh_site(self, name, *, mixed=True):
        source = configure.load(STANDALONE / "site.example.json")
        source["project"] = "fixture-pg-component"
        source["tenant_id"] = "00000000-0000-4000-8000-000000000001"
        source["actor_id"] = "00000000-0000-4000-8000-000000000002"
        source["credentials"]["database_roles"].update(owner="fixture-pg-password", lake_admin="fixture-lake-password")
        if mixed:
            source["connections"]["kafka"].pop("public_listener")
            source["connections"]["clickhouse"].update(mode="existing", host="lake.fixture.invalid")
            source["connections"]["kafka"]["mode"] = "existing"
            source["connections"]["kafka"]["transport"]["KAFKA_BOOTSTRAP_SERVERS"] = "kafka.fixture.invalid:9092"
        else:
            source["connections"]["kafka"]["public_listener"]["advertised_host"] = "broker.fixture.invalid"
        site = self.root / name
        site.mkdir(mode=0o700)
        site_update.prepare_site(source, site, site)
        return site

    def receipt(self, site, name="file-check"):
        path = site / "receipts" / name
        path.mkdir(mode=0o700)
        return path

    @staticmethod
    def result(receipt, name, output):
        (receipt / (name + ".status")).write_text("0\n")
        (receipt / (name + ".out")).write_text(output + "\n")

    def helper(self, action, site, receipt):
        args = ["initialize_files.py", action, "--site", str(site), "--receipt", str(receipt),
                "--runtime-config", str(self.media / "initialization-runtime.env"), "--component", "postgres"]
        with patch.object(sys, "argv", args), patch.object(platform, "system", return_value="Linux"), \
                patch.object(platform, "machine", return_value="x86_64"):
            initialize_files.main()

    def test_input_renders_same_pg_sql_and_original_profile(self):
        mixed = self.fresh_site("mixed")
        bundled = self.fresh_site("all", mixed=False)
        pg_receipt, all_receipt = self.receipt(mixed), self.receipt(bundled)
        initialize_files.prepare(mixed, pg_receipt, self.runtime, component="postgres")
        initialize_files.prepare(bundled, all_receipt, self.runtime)
        pg_sql = {p.name: p.read_bytes() for p in (pg_receipt / "sql").glob("*.sql")}
        self.assertEqual(len(pg_sql), 9)
        self.assertTrue(all(body == (all_receipt / "sql" / name).read_bytes() for name, body in pg_sql.items()))
        installer = initialize_files.native_installer()
        for filename, entry in (("initialize-current.sql", "initialize-current"),
                                ("fusion-support.sql", "fusion-support"),
                                ("fusion-dead-letter-coordinates.sql", "fusion-dlq-coordinates"),
                                ("verify-investigation.sql", "verify")):
            self.assertTrue(pg_sql[filename].decode().endswith(installer.render(installer.ENTRIES[entry])))
        config = configure.load(mixed / "site.json")
        self.assertTrue(site_config.collect(mixed, config) == config)
        self.result(pg_receipt, "postgres-container", "a" * 64)
        self.result(pg_receipt, "postgres-identity", config["project"] + "/postgres")
        initialize_files.save_install_profile(mixed, pg_receipt, self.runtime, component="postgres")
        original = installer.load_profile(mixed / "database-install.toml")
        self.assertEqual(original["database"], config["database"])
        self.assertEqual(original["analysis_ingress"]["role"], config["roles"]["writer"])
        self.assertEqual(original["psql_argv"], ["docker", "--context", "default", "exec", "-i", "a" * 64, "psql", "-XwAtq"])
        self.assertEqual((mixed / "database-install.toml").stat().st_mode & 0o777, 0o600)
        self.assertFalse((mixed / site_update.POSTGRES_COMPLETE).exists())

    def test_marker_target_partial_stop_and_pg_only_plan_release(self):
        site = self.fresh_site("markers")
        config, before_rows = site_check_plan.plan(site, "configured")
        before = {row[0]: row for row in before_rows}
        self.assertEqual(before["pg-http"][2:4], ("postgres", "yes"))
        receipt = self.receipt(site)
        self.helper("prepare", site, receipt)
        self.result(receipt, "check-pg-empty", "0")
        self.result(receipt, "postgres-container", "a" * 64)
        self.result(receipt, "postgres-identity", config["project"] + "/postgres")
        self.helper("begin", site, receipt)
        self.assertEqual(site_update.postgres_initialization_state(site, config), "started")
        with self.assertRaisesRegex(site_config.SiteImportError, "check.postgres_initialization_incomplete"):
            site_check_plan.plan(site, "storage")
        with self.assertRaises(site_config.SiteImportError):
            self.helper("prepare", site, self.receipt(site, "retry"))
        with self.assertRaisesRegex(site_config.SiteImportError, "initialization.postgres_component_exists"):
            site_update.require_bundled_initialization(site)
        with patch.object(initialize.subprocess, "run", side_effect=AssertionError("partial PG maintenance called Docker")), \
                self.assertRaisesRegex(site_config.SiteImportError, "initialization.postgres_incomplete"):
            initialize.initialize(site, dlq_only=True)
        self.result(receipt, "verify-pg-databases", "t")
        self.result(receipt, "verify-investigation", "verified_socai2_v1_2_reader")
        target = configure.load(site / site_update.POSTGRES_START)
        wrong = dict(target, database="other_fixture_database")
        configure.save(site / site_update.POSTGRES_START, wrong)
        with self.assertRaisesRegex(site_config.SiteImportError, "initialization.postgres_target_changed"):
            self.helper("finish", site, receipt)
        self.assertFalse((site / site_update.POSTGRES_COMPLETE).exists())
        configure.save(site / site_update.POSTGRES_START, target)
        self.helper("finish", site, receipt)
        self.assertEqual(configure.load(site / site_update.POSTGRES_COMPLETE), target)
        self.assertEqual(site_update.postgres_initialization_state(site, config), "complete")
        _, after_rows = site_check_plan.plan(site, "configured")
        after = {row[0]: row for row in after_rows}
        for name, before_row in before.items():
            if name in ("pg-http", "pg-ueba"):
                self.assertEqual(after[name][2:4], ("postgres", "no"))
            else:
                self.assertEqual(before_row, after[name])
        self.assertFalse((site / "receipts/initialized.json").exists())
        self.assertFalse((site / "receipts/initialization-start.json").exists())
        commands = []

        def maintenance(command, **kwargs):
            commands.append((command, kwargs.get("input")))
            self.assertEqual(command[:3], ["docker", "--context", self.runtime["DOCKER_CONTEXT"]])
            if "inspect" in command:
                template = command[command.index("--format") + 1]
                if "project.config_files" in template:
                    output = str(self.media / "compose.yaml")
                elif "site-directory" in template:
                    output = str(site)
                else:
                    output = config["project"]
            elif "ps" in command:
                output = "a" * 64
            else:
                self.assertEqual(command[command.index("exec") + 1:][:3], ["-T", "postgres", "psql"])
                output = ""
            return subprocess.CompletedProcess(command, 0, output, "")

        with patch.object(initialize.subprocess, "run", side_effect=maintenance), \
                contextlib.redirect_stdout(io.StringIO()):
            initialize.initialize(site, dlq_only=True)
        sql_calls = [body for _, body in commands if body is not None]
        self.assertEqual(sql_calls, [(self.media / "fusion_dead_letter_coordinates.sql").read_text()])

    def run_shell(self, site, fail_stage=""):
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
                       "TEST_PG_COMMANDS": str(commands), "TEST_PG_FAIL_STAGE": fail_stage}
        result = subprocess.run(["/bin/sh", str(self.media / "initialize.sh"), "--site", str(site),
                                 "--component", "postgres"], check=False, capture_output=True, text=True, env=environment)
        receipt = next((site / "receipts").glob("initialize-shell.*"))
        rows = [json.loads(line) for line in commands.read_text().splitlines()] if commands.exists() else []
        return result, receipt, rows

    def test_shell_runs_only_pg_and_saves_component_completion(self):
        site = self.fresh_site("shell-success")
        result, receipt, rows = self.run_shell(site)
        self.assertEqual(result.returncode, 0, (receipt / "status").read_text())
        self.assertTrue(all(row["service"] == "postgres" for row in rows))
        self.assertEqual([row["stage"] for row in rows], [
            "check-pg-empty", "create-fresh-databases", "ueba-grants", "initialize-current",
            "business-identity-and-grants", "fusion-support", "fusion-dead-letter-coordinates",
            "verify-investigation", "verify-pg-databases"])
        self.assertTrue((site / site_update.POSTGRES_COMPLETE).is_file())
        self.assertTrue((site / "database-install.toml").is_file())
        config = configure.load(site / "site.json")
        profile = initialize_files.native_installer().load_profile(site / "database-install.toml")
        self.assertEqual(profile["database"], config["database"])
        self.assertEqual(profile["psql_argv"][2], self.runtime["DOCKER_CONTEXT"])
        self.assertEqual(configure.load(site / site_update.POSTGRES_COMPLETE), {
            "project": config["project"], "site": str(site), "database": config["database"],
            "ueba_database": config["ueba_database"]})
        self.assertFalse((site / "receipts/initialized.json").exists())
        self.assertFalse(any("lake" in p.name or "topic" in p.name for p in receipt.iterdir()))

    def test_shell_failure_stops_before_later_sql_and_completion(self):
        site = self.fresh_site("shell-failure")
        result, receipt, rows = self.run_shell(site, "fusion-support")
        self.assertEqual(result.returncode, 7, (receipt / "status").read_text())
        self.assertEqual(rows[-1]["stage"], "fusion-support")
        self.assertEqual((receipt / "status").read_text(), "stage=fusion-support\nexit_code=7\n")
        self.assertTrue((site / site_update.POSTGRES_START).is_file())
        self.assertTrue((site / "database-install.toml").is_file())
        self.assertFalse((site / site_update.POSTGRES_COMPLETE).exists())
        self.assertFalse((site / "receipts/initialized.json").exists())
        self.assertFalse((receipt / "verify-investigation.status").exists())


if __name__ == "__main__":
    if sys.argv[1:2] == ["--docker-substitute"]:
        raise SystemExit(docker_substitute())
    unittest.main()
