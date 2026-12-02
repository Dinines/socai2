"""PG group input/save checks only; no Docker, sockets or private site data."""

import contextlib
import io
import json
import os
import secrets
import shutil
import subprocess
import sys
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import unquote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import configure
import site_check_plan
import site_config
import site_postgres
import site_update
import site_wizard
import test_site_config as fixture


class PostgresGroupTests(TestCase):
    setUp = fixture.SiteImportTests.setUp

    def environment(self):
        stack = contextlib.ExitStack()
        stack.enter_context(patch.multiple(
            configure, HERE=self.media, DEPLOY=fixture.REPOSITORY / "deploy",
            LOCAL=fixture.REPOSITORY / "deploy/local-investigation",
        ))
        stack.enter_context(patch.object(site_wizard, "HERE", self.media))
        stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        return stack

    def snapshot(self, site):
        return {p.relative_to(site): p.read_bytes() for p in site.rglob("*") if p.is_file()}

    def assert_passwords(self, rows, c, password):
        expected = (
            ("reader", "database", "DATABASE_URL"),
            ("writer", "database", "SOCAI2_CASE_DATABASE_URL"),
            ("ueba", "ueba_database", "DATABASE_URL"),
            ("ueba_owner", "ueba_database", "UEBA_DATABASE_MIGRATION_URL"),
        )
        identities = []
        for row in rows:
            identities.extend(urlsplit(value) for key, value in row["environment"].items()
                              if key in ("DATABASE_URL", "SOCAI2_CASE_DATABASE_URL", "UEBA_DATABASE_MIGRATION_URL"))
        self.assertTrue(len(identities) == 4)
        for parsed, (role, database, _) in zip(identities, expected):
            self.assertTrue(unquote(parsed.username) == c["roles"][role])
            self.assertTrue(unquote(parsed.path[1:]) == c[database])
            self.assertTrue(unquote(parsed.password) == password)

    def test_file_and_interactive_group_share_identity_and_readback(self):
        password = secrets.token_urlsafe(24)
        source = configure.load(self.media / "site.example.json")
        source["connections"]["postgres"]["mode"] = "existing"
        source["credentials"]["database_roles"]["owner"] = password
        input_file = self.site.parent / "input.json"
        configure.save(input_file, source)
        file_target = self.site.parent / "file-site"
        interactive_target = self.site.parent / "interactive-site"
        file_draft = self.site.parent / "file-draft.json"
        interactive_draft = self.site.parent / "interactive-draft.json"
        prompts = []
        answers = iter(["", "existing", *([""] * 9), password])

        def answer(prompt):
            prompts.append(prompt)
            return next(answers)

        with self.environment():
            with patch("builtins.input", side_effect=AssertionError("file input prompted")):
                site_wizard.postgres_group(file_target, file_draft, input_file)
            with patch("builtins.input", side_effect=answer):
                site_wizard.postgres_group(interactive_target, interactive_draft)
            self.assertTrue(not any("Redis" in p or "模型" in p for p in prompts))
            self.assertTrue(sum("PostgreSQL 共用密码" in p for p in prompts) == 1)
            file_config = configure.load(file_draft)
            interactive_config = configure.load(interactive_draft)
            file_rows = site_postgres.probe_document(file_config, fresh=True)
            self.assertTrue(file_rows == site_postgres.probe_document(interactive_config, fresh=True))
            self.assert_passwords(file_rows, file_config, password)
            self.assertFalse(file_target.exists())
            self.assertFalse(interactive_target.exists())
            with patch("builtins.input", side_effect=AssertionError("remaining file input prompted")):
                site_wizard.interact(file_target, draft=file_draft, file_mode=True)
            with patch("builtins.input", side_effect=[
                "n", "", "http://model.invalid/v1", "fixture-model", "n", "n",
                "http://model.invalid/tokenize", "", "n", "n",
            ]):
                site_wizard.interact(interactive_target, draft=interactive_draft)
            for target in (file_target, interactive_target):
                saved = configure.load(target / "site.json")
                self.assertTrue(saved["connections"]["postgres"]["mode"] == "existing")
                self.assertTrue(site_config.collect(target, saved) == saved)
                self.assertTrue(site_update.apply_configuration(target) == [])
                self.assert_passwords(site_postgres.probe_document(saved, fresh=False), saved, password)

    def test_explicit_existing_same_endpoint_does_not_initialize(self):
        source = configure.load(self.media / "site.example.json")
        source["connections"]["postgres"]["mode"] = "existing"
        source["credentials"]["database_roles"]["owner"] = secrets.token_urlsafe(24)
        target = self.site.parent / "explicit-existing"
        target.mkdir()
        with self.environment():
            site_update.prepare_site(source, target, target)
            for stage in ("configured", "storage", "services"):
                _, rows = site_check_plan.plan(target, stage)
                self.assertTrue(next(row for row in rows if row[0] == "pg-http")[2] == "-")
            with self.assertRaisesRegex(site_config.SiteImportError, "initialization.postgres_mode"):
                site_update.require_bundled_initialization(target)
        saved = configure.load(target / "site.json")
        self.assertTrue(saved["connections"]["postgres"]["host"] == "postgres")
        self.assertTrue(saved["connections"]["postgres"]["port"] == 5432)

    def test_old_site_without_mode_retains_distinct_passwords_and_files(self):
        with self.environment():
            site_config.import_existing(self.site)
            saved = configure.load(self.site / "site.json")
            self.assertTrue("mode" not in saved["connections"]["postgres"])
            passwords = saved["credentials"]["database_roles"]
            self.assertTrue(len({passwords[r] for r in ("reader", "writer", "ueba", "ueba_owner")}) > 1)
            before = self.snapshot(self.site)
            draft = self.site.parent / "old-draft.json"
            with patch("builtins.input", return_value=""):
                site_wizard.postgres_group(self.site, draft)
            self.assertTrue(configure.load(draft) == saved)
            with patch("builtins.input", side_effect=AssertionError("file input prompted")):
                site_wizard.interact(self.site, draft=draft, file_mode=True)
            self.assertTrue(self.snapshot(self.site) == before)

    def test_host_shell_pg_gate_and_external_file_mount(self):
        # Only the host ordering is under test here. Docker and the later complete
        # site check are command boundaries, not simulated business services.
        root = self.site.parent / "shell-gate"
        media = root / "media/deployment"
        media.mkdir(parents=True)
        for name in ("configure-site.sh", "site-tools.sh", "initialization-runtime.env", "site_probe.py"):
            shutil.copyfile(fixture.STANDALONE / name, media / name)
        (media / "check-site.sh").write_text("#!/bin/sh\nprintf 'complete-check\\n' >> \"$PG_TEST_EVENTS\"\n")
        inputs = root / "separate-inputs"
        inputs.mkdir()
        supplied = inputs / "site-input.json"
        supplied.write_text("{}\n")
        binary = root / "bin"
        binary.mkdir()
        uname = binary / "uname"
        uname.write_text("#!/bin/sh\ncase \"$1\" in -s) echo Linux;; -m) echo x86_64;; esac\n")
        uname.chmod(0o700)
        docker = binary / "docker"
        docker.write_text(f"#!{sys.executable}\n" + r'''
import json, os, sys
from pathlib import Path

a = sys.argv[1:]
with open(os.environ["PG_TEST_COMMANDS"], "a") as out:
    out.write(json.dumps(a) + "\n")
if a[:1] == ["--context"]:
    a = a[2:]

def event(name):
    with open(os.environ["PG_TEST_EVENTS"], "a") as out:
        out.write(name + "\n")

def one_line():
    value = b""
    while not value.endswith(b"\n"):
        part = os.read(0, 1)
        if not part:
            break
        value += part
    return value.decode().strip()

if a[:2] == ["context", "inspect"]:
    print("unix:///fixture/docker.sock")
elif a[:2] == ["image", "inspect"]:
    print("linux/amd64")
elif a[:2] == ["ps", "-q"]:
    print("fixture-running-postgres")
elif a[:1] == ["run"]:
    command = a[a.index("--entrypoint") + 3:]
    if command[0] == "-c":
        if 'project' in command[1]:
            print("fixture-project")
        elif 'images' in command[1]:
            print("fixture/http:local")
    elif command[0].endswith("site_wizard.py"):
        phase = command[command.index("--phase") + 1]
        if phase not in ("knowledge", "graph"):
            event(phase + ":" + one_line())
        draft = Path(command[command.index("--draft") + 1])
        draft.write_text('{"project":"fixture-project"}')
        if phase == "remaining" and "--candidate" in command:
            Path(command[command.index("--candidate") + 1]).mkdir()
    elif command[0].endswith("site_postgres.py"):
        receipt = Path(command[command.index("--receipt") + 1])
        (receipt / "mode").write_text(os.environ["PG_TEST_MODE"])
        (receipt / "postgres.json").write_text("[]")
    elif command[0].endswith("site_redis.py"):
        receipt = Path(command[command.index("--receipt") + 1])
        (receipt / "redis-mode").write_text(os.environ["REDIS_TEST_MODE"])
        (receipt / "redis.json").write_text("[]")
    elif command[0].endswith("site_clickhouse.py"):
        receipt = Path(command[command.index("--receipt") + 1])
        (receipt / "clickhouse-mode").write_text(os.environ["CH_TEST_MODE"])
        (receipt / "clickhouse.json").write_text("[]")
    elif command[0].endswith("site_kafka.py"):
        if "--receipt" in command:
            receipt = Path(command[command.index("--receipt") + 1])
            (receipt / "kafka-mode").write_text(os.environ["KAFKA_TEST_MODE"])
            (receipt / "kafka.json").write_text("{}")
    elif command[0].endswith("site_models.py"):
        receipt = Path(command[command.index("--receipt") + 1])
        (receipt / "model-mode").write_text(os.environ["MODEL_TEST_MODE"])
        (receipt / "model.json").write_text("{}")
    elif command[0].endswith(("site_knowledge.py", "site_graph.py")):
        receipt = Path(command[command.index("--receipt") + 1])
        name = "knowledge" if command[0].endswith("site_knowledge.py") else "graph"
        (receipt / (name + "-mode")).write_text("disabled")
    elif command[0] == "-":
        group = command[1]
        assert "--interactive" in a
        expected = Path(os.environ["PG_TEST_PROBE_SOURCE"]).read_bytes()
        event(group + "-script:" + str(sys.stdin.buffer.read() == expected))
        key = {"pg-group": "PG_TEST_PROBE_EXIT", "redis-group": "REDIS_TEST_PROBE_EXIT", "clickhouse-group": "CH_TEST_PROBE_EXIT", "kafka-group": "KAFKA_TEST_PROBE_EXIT", "model-group": "MODEL_TEST_PROBE_EXIT"}[group]
        if group == "model-group":
            event("model-stage:" + command[-1])
        sys.exit(int(os.environ[key]))
    elif command[0].endswith("site_ownership.py"):
        if "--project-only" in command:
            print("fixture-project")
        elif "--place" in command:
            source = Path(command[command.index("--source") + 1])
            target = Path(command[command.index("--site") + 1])
            source.rename(target)
''')
        docker.chmod(0o700)

        for label, mode, pg_code, redis_mode, redis_code, ch_mode, ch_code, kafka_mode, kafka_code, model_mode, model_code in (
            ("passed", "existing", 0, "existing", 0, "existing", 0, "existing", 0, "existing", 0),
            ("failed", "existing", 7, "existing", 0, "existing", 0, "existing", 0, "existing", 0),
            ("pending", "bundled", 0, "bundled", 0, "bundled", 0, "bundled", 0, "bundled", 0),
            ("uninitialized", "bundled", 0, "existing", 0, "existing", 0, "existing", 0, "existing", 0),
            ("redis-failed", "existing", 0, "existing", 9, "existing", 0, "existing", 0, "existing", 0),
            ("clickhouse-failed", "existing", 0, "existing", 0, "existing", 11, "existing", 0, "existing", 0),
            ("kafka-failed", "existing", 0, "existing", 0, "existing", 0, "existing", 13, "existing", 0),
            ("model-failed", "existing", 0, "existing", 0, "existing", 0, "existing", 0, "existing", 17),
        ):
            with self.subTest(label=label):
                parent = root / label
                parent.mkdir()
                if label == "uninitialized":
                    (parent / "site").mkdir()
                events = parent / "events"
                commands = parent / "commands.jsonl"
                result = subprocess.run(
                    ["sh", str(media / "configure-site.sh"), "--site", str(parent / "site"), "--config", str(supplied)],
                    input="pg-answer\nredis-answer\nclickhouse-answer\nkafka-answer\nmodel-answer\nremaining-answer\n", text=True, capture_output=True, check=False,
                    timeout=15, env={**os.environ, "PATH": str(binary) + os.pathsep + os.environ["PATH"],
                                     "PG_TEST_EVENTS": str(events), "PG_TEST_COMMANDS": str(commands),
                                     "PG_TEST_PROBE_SOURCE": str(media / "site_probe.py"),
                                     "PG_TEST_MODE": mode, "PG_TEST_PROBE_EXIT": str(pg_code),
                                     "REDIS_TEST_MODE": redis_mode, "REDIS_TEST_PROBE_EXIT": str(redis_code),
                                     "CH_TEST_MODE": ch_mode, "CH_TEST_PROBE_EXIT": str(ch_code),
                                     "KAFKA_TEST_MODE": kafka_mode, "KAFKA_TEST_PROBE_EXIT": str(kafka_code),
                                     "MODEL_TEST_MODE": model_mode, "MODEL_TEST_PROBE_EXIT": str(model_code)},
                )
                code = pg_code or redis_code or ch_code or kafka_code or model_code
                self.assertTrue(result.returncode == code, "host storage gate exit differs")
                if label == "uninitialized":
                    self.assertTrue("PENDING PostgreSQL: not_initialized" in result.stdout)
                actual = events.read_text().splitlines()
                expected = ["postgres:pg-answer"]
                if mode == "existing":
                    expected.append("pg-group-script:True")
                if pg_code == 0:
                    expected.append("redis:redis-answer")
                    if redis_mode == "existing":
                        expected.append("redis-group-script:True")
                if pg_code == 0 and redis_code == 0:
                    expected.append("clickhouse:clickhouse-answer")
                    if ch_mode == "existing":
                        expected.append("clickhouse-group-script:True")
                if pg_code == 0 and redis_code == 0 and ch_code == 0:
                    expected.append("kafka:kafka-answer")
                    if kafka_mode == "existing":
                        expected.append("kafka-group-script:True")
                if pg_code == 0 and redis_code == 0 and ch_code == 0 and kafka_code == 0:
                    expected.extend(("model:model-answer", "model-group-script:True",
                                     "model-stage:pending-gateway" if model_mode == "bundled" else "model-stage:configured"))
                if code == 0:
                    expected.extend(("remaining:remaining-answer", "complete-check"))
                self.assertTrue(actual == expected, "host PG phase order or stdin differs")
                calls = [json.loads(line) for line in commands.read_text().splitlines()]
                wizard_calls = [call for call in calls if any(arg.endswith("site_wizard.py") for arg in call)]
                for call in wizard_calls:
                    self.assertTrue("type=bind,src=" + str(supplied) + ",dst=/configuration-input.json,readonly" in call)
                    self.assertTrue("--config" in call and "/configuration-input.json" in call)
                    self.assertTrue("-v" not in call or str(inputs) + ":" + str(inputs) + ":rw" not in call)
                receipts = list(parent.glob(".site-pg-check-*"))
                self.assertTrue(len(receipts) == 1)
                self.assertFalse((receipts[0] / "draft.json").exists())
                self.assertFalse((receipts[0] / "postgres.json").exists())
                self.assertFalse((receipts[0] / "redis.json").exists())
                self.assertFalse((receipts[0] / "clickhouse.json").exists())
                self.assertFalse((receipts[0] / "kafka.json").exists())
                self.assertFalse((receipts[0] / "model.json").exists())
