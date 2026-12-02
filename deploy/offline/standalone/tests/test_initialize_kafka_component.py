"""Kafka component initialization contracts; no real Docker, broker or message calls."""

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


def description(topic, partitions, replicas):
    # Only the original topic header is covered. This is not partition health.
    return f"Topic: {topic}\tPartitionCount: {partitions}\tReplicationFactor: {replicas}\tConfigs:\n"


def docker_substitute():
    args = sys.argv[2:]
    assert args[:2] == ["--context", "default"]
    args = args[2:]
    if args[0] in {"run", "version", "context", "image", "volume", "network"} or args[:2] == ["compose", "version"]:
        return pg_fixture.docker_substitute()
    site = Path(os.environ["TEST_PG_SITE"])
    media = Path(os.environ["TEST_PG_MEDIA"])
    config = configure.load(site / "site.json")
    project = config["project"]
    container = "c" * 64
    sources = [str(media / "compose.yaml"), str(media / "compose.kafka-public.yaml")]
    if args[0] == "ps":
        print(container)
        return 0
    if args[0] == "inspect":
        template = args[args.index("--format") + 1]
        labels = {"com.docker.compose.project": project,
                  "com.docker.compose.service": "kafka",
                  "com.docker.compose.project.config_files": ",".join(sources),
                  "org.socai2.site-directory": str(site)}
        if template.startswith('{"Id":'):
            print(json.dumps({"Id": container, "Config": {"Labels": labels},
                              "Mounts": [], "State": {"Status": "running"}}))
        elif "project.config_files" in template:
            print(labels["com.docker.compose.project.config_files"])
        else:
            assert "com.docker.compose.service" in template
            print(project + "/kafka")
        return 0
    assert args[0] == "compose"
    command = args[1:]
    selected = []
    while command[0] in ("--env-file", "-f"):
        if command[0] == "-f":
            selected.append(command[1])
        command = command[2:]
    assert selected == sources, "Compose files must retain their selected order"
    if command == ["config", "--quiet"]:
        return 0
    if command[:2] == ["ps", "-q"]:
        assert command[2:] == ["kafka"], "non-Kafka container selected"
        print(container)
        return 0
    assert command[:4] == ["exec", "-T", "kafka", "kafka-topics"], "non-topic command selected"
    assert command[4:6] == ["--bootstrap-server", "kafka:9092"]
    arguments = command[6:]
    receipt = max((site / "receipts").glob("initialize-shell.*"), key=lambda p: p.stat().st_mtime_ns)
    stage = (receipt / "current-stage").read_text().strip()
    expected = configure.load(receipt / "expected.json")
    topics = expected["target"]["topics"]
    if arguments == ["--list"]:
        operation, topic = "list", None
        if os.environ.get("TEST_KAFKA_EXISTING") == "yes":
            print(topics["alerts.raw"])
    else:
        assert arguments[:1] == ["--topic"]
        topic = arguments[1]
        assert topic in topics.values()
        if arguments[2:] == ["--describe"]:
            operation = "describe"
            print(description(topic, expected["partitions"], expected["replicas"]), end="")
        else:
            operation = "create"
            assert arguments[2:] == ["--create", "--partitions", str(expected["partitions"]),
                                     "--replication-factor", str(expected["replicas"])]
            assert sys.stdin.buffer.read() == b"", "topic creation inherited input"
    with Path(os.environ["TEST_PG_COMMANDS"]).open("a") as stream:
        stream.write(json.dumps({"stage": stage, "operation": operation, "topic": topic}) + "\n")
    return 0


class KafkaComponentTests(unittest.TestCase):
    setUp = pg_fixture.PostgresComponentTests.setUp
    receipt = pg_fixture.PostgresComponentTests.receipt
    result = staticmethod(pg_fixture.PostgresComponentTests.result)

    def fresh_site(self, name, *, kafka_mode="bundled"):
        source = configure.load(pg_fixture.STANDALONE / "site.example.json")
        source["project"] = "fixture-kafka-component"
        source["tenant_id"] = "00000000-0000-4000-8000-000000000001"
        source["actor_id"] = "00000000-0000-4000-8000-000000000002"
        source["credentials"]["database_roles"].update(owner="fixture-pg-password", lake_admin="fixture-lake-password")
        source["connections"]["postgres"].update(mode="existing", host="postgres.fixture.invalid")
        source["connections"]["clickhouse"].update(mode="existing", host="lake.fixture.invalid")
        kafka = source["connections"]["kafka"]
        if kafka_mode is None:
            kafka.pop("mode")
        else:
            kafka["mode"] = kafka_mode
        if kafka_mode == "bundled":
            kafka["public_listener"]["advertised_host"] = "broker.fixture.invalid"
        else:
            kafka.pop("public_listener")
        site = self.root / name
        site.mkdir(mode=0o700)
        site_update.prepare_site(source, site, site)
        return site

    def helper(self, action, site, receipt):
        args = ["initialize_files.py", action, "--site", str(site), "--receipt", str(receipt),
                "--runtime-config", str(self.media / "initialization-runtime.env"), "--component", "kafka"]
        with patch.object(sys, "argv", args), patch.object(platform, "system", return_value="Linux"), \
                patch.object(platform, "machine", return_value="x86_64"):
            initialize_files.main()

    def topic_readback(self, receipt):
        expected = configure.load(receipt / "expected.json")
        for index, key in enumerate(initialize_files.TOPIC_KEYS):
            self.result(receipt, f"create-topic-{index}", "")
            self.result(receipt, f"describe-topic-{index}", description(
                expected["target"]["topics"][key], expected["partitions"], expected["replicas"]))

    def test_configured_topics_runtime_defaults_and_explicit_counts_read_back(self):
        site = self.fresh_site("input")
        config = configure.load(site / "site.json")
        self.assertTrue(site_config.collect(site, config) == config)
        default_receipt = self.receipt(site, "default")
        self.helper("prepare", site, default_receipt)
        expected = configure.load(default_receipt / "expected.json")
        self.assertEqual(expected, {
            "target": {"project": config["project"], "site": str(site), "broker": "kafka:9092",
                       "topics": config["connections"]["kafka"]["topics"]},
            "partitions": 1, "replicas": 1})
        environment = dict(shlex.split(line)[1].split("=", 1) for line in
                           (default_receipt / "environment.sh").read_text().splitlines())
        self.assertEqual(environment["INIT_PARTITIONS"], "1")
        self.assertEqual(environment["INIT_REPLICAS"], "1")
        self.assertEqual(environment["SOCAI2_KAFKA_COMPOSE_OVERRIDE"], str(self.media / "compose.kafka-public.yaml"))
        for index, key in enumerate(initialize_files.TOPIC_KEYS):
            self.assertEqual(environment[f"INIT_TOPIC_{index}"], config["connections"]["kafka"]["topics"][key])
        self.assertNotIn("INIT_DATABASE", environment)
        self.assertNotIn("INIT_OWNER", environment)
        custom = dict(self.runtime, KAFKA_PARTITIONS="3", KAFKA_REPLICATION_FACTOR="2")
        runtime_file = self.root / "custom-runtime.env"
        runtime_file.write_text("".join(f"{key}={value}\n" for key, value in custom.items()))
        with patch.object(platform, "system", return_value="Linux"), \
                patch.object(platform, "machine", return_value="x86_64"):
            parsed = initialize_files.runtime_config(runtime_file)
        overridden = self.receipt(site, "overridden")
        initialize_files.prepare(site, overridden, parsed, component="kafka")
        saved = configure.load(overridden / "expected.json")
        self.assertEqual(saved, {**expected, "partitions": 3, "replicas": 2})
        for receipt in (default_receipt, overridden):
            self.assertFalse(list((receipt / "sql").glob("*.sql")))
        self.assertFalse((site / "database-install.toml").exists())
        self.assertFalse((site / "receipts/initialized.json").exists())

    def test_component_markers_and_topic_headers_guard_completion_and_pending(self):
        for label, mode in (("missing-mode", None), ("existing-same-broker", "existing")):
            invalid = self.fresh_site(label, kafka_mode=mode)
            self.assertEqual(configure.load(invalid / "site.json")["connections"]["kafka"]["transport"]["KAFKA_BOOTSTRAP_SERVERS"], "kafka:9092")
            with self.assertRaises(site_config.SiteImportError):
                site_update.require_bundled_initialization(invalid, component="kafka")
        site = self.fresh_site("markers")
        config, before_rows = site_check_plan.plan(site, "configured")
        before = {row[0]: row for row in before_rows}
        self.assertEqual(before["kafka"][2:4], ("kafka", "yes"))
        receipt = self.receipt(site)
        self.helper("prepare", site, receipt)
        self.result(receipt, "check-topics-empty", "")
        self.helper("begin", site, receipt)
        self.assertEqual(site_update.kafka_initialization_state(site, config), "started")
        with self.assertRaisesRegex(site_config.SiteImportError, "check.kafka_initialization_incomplete"):
            site_check_plan.plan(site, "storage")
        with self.assertRaises(site_config.SiteImportError):
            self.helper("prepare", site, self.receipt(site, "retry"))
        for component in ("all", "postgres", "clickhouse"):
            with self.assertRaisesRegex(site_config.SiteImportError, "initialization.kafka_component_exists"):
                site_update.require_bundled_initialization(site, component=component)
        with patch.object(initialize.subprocess, "run", side_effect=AssertionError("Kafka partial called Docker")):
            for dlq_only in (False, True):
                with self.assertRaises(site_config.SiteImportError):
                    initialize.initialize(site, dlq_only=dlq_only)
        self.topic_readback(receipt)
        (receipt / "create-topic-0.status").write_text("1\n")
        with self.assertRaisesRegex(site_config.SiteImportError, "initialization.step.create-topic-0"):
            self.helper("finish", site, receipt)
        self.result(receipt, "create-topic-0", "")
        topic = config["connections"]["kafka"]["topics"]["alerts.raw"]
        self.result(receipt, "describe-topic-0", description(topic, 2, 1))
        with self.assertRaisesRegex(site_config.SiteImportError, "initialization.topic_partitions"):
            self.helper("finish", site, receipt)
        self.assertFalse((site / site_update.KAFKA_COMPLETE).exists())
        self.topic_readback(receipt)
        target = configure.load(site / site_update.KAFKA_START)
        wrong = {**target, "topics": {**target["topics"], "alerts.raw": "fixture.changed.topic"}}
        configure.save(site / site_update.KAFKA_START, wrong)
        with self.assertRaisesRegex(site_config.SiteImportError, "initialization.kafka_target_changed"):
            self.helper("finish", site, receipt)
        configure.save(site / site_update.KAFKA_START, target)
        self.helper("finish", site, receipt)
        self.assertEqual(configure.load(site / site_update.KAFKA_COMPLETE), target)
        self.assertEqual(site_update.kafka_initialization_state(site, config), "complete")
        _, after_rows = site_check_plan.plan(site, "configured")
        after = {row[0]: row for row in after_rows}
        for name, before_row in before.items():
            if name == "kafka":
                self.assertEqual(after[name][2:4], ("kafka", "no"))
            else:
                self.assertEqual(before_row, after[name])
        self.assertFalse((site / "database-install.toml").exists())
        for marker in ("receipts/initialization-start.json", "receipts/initialized.json",
                       site_update.POSTGRES_START, site_update.POSTGRES_COMPLETE,
                       site_update.CLICKHOUSE_START, site_update.CLICKHOUSE_COMPLETE):
            self.assertFalse((site / marker).exists())

    def run_shell(self, site, *, existing=False):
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
                       "TEST_PG_COMMANDS": str(commands), "TEST_KAFKA_EXISTING": "yes" if existing else "no"}
        result = subprocess.run(["/bin/sh", str(self.media / "initialize.sh"), "--site", str(site),
                                 "--component", "kafka"], check=False, capture_output=True, text=True, env=environment)
        receipt = next((site / "receipts").glob("initialize-shell.*"))
        rows = [json.loads(line) for line in commands.read_text().splitlines()] if commands.exists() else []
        return result, receipt, rows

    def test_shell_four_topics_and_existing_topic_stop_before_creation(self):
        site = self.fresh_site("shell-success")
        result, receipt, rows = self.run_shell(site)
        self.assertEqual(result.returncode, 0, (receipt / "status").read_text())
        self.assertEqual([row["operation"] for row in rows], ["list", "create", "describe", "create", "describe", "create", "describe", "create", "describe"])
        config = configure.load(site / "site.json")
        topics = config["connections"]["kafka"]["topics"]
        self.assertEqual([row["topic"] for row in rows if row["operation"] == "create"],
                         [topics[key] for key in initialize_files.TOPIC_KEYS])
        self.assertEqual(configure.load(site / site_update.KAFKA_COMPLETE), {
            "project": config["project"], "site": str(site), "broker": "kafka:9092", "topics": topics})
        self.assertFalse((site / "database-install.toml").exists())
        self.assertFalse((site / "receipts/initialized.json").exists())
        self.assertFalse(list((receipt / "sql").glob("*.sql")))
        failed = self.fresh_site("shell-existing-topic")
        result, receipt, rows = self.run_shell(failed, existing=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual((receipt / "status").read_text(), "stage=check-empty\nexit_code=1\n")
        self.assertEqual([row["operation"] for row in rows], ["list"])
        self.assertFalse((failed / site_update.KAFKA_START).exists())
        self.assertFalse((failed / site_update.KAFKA_COMPLETE).exists())
        self.assertFalse((failed / "database-install.toml").exists())
        self.assertFalse((failed / "receipts/initialized.json").exists())


if __name__ == "__main__":
    if sys.argv[1:2] == ["--docker-substitute"]:
        raise SystemExit(docker_substitute())
    unittest.main()
