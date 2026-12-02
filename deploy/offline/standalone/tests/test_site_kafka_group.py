"""Kafka input/save and host selection checks; no Docker or live broker."""

import contextlib
import io
import os
import re
import secrets
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import configure
import site_check_plan
import site_config
import site_kafka
import site_probe
import site_update
import site_wizard
import test_site_config as fixture


class KafkaGroupTests(TestCase):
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

    def source(self):
        c = configure.load(self.media / "site.example.json")
        c["credentials"]["database_roles"]["owner"] = secrets.token_urlsafe(24)
        return c

    def snapshot(self, site):
        return {p.relative_to(site): p.read_bytes() for p in site.rglob("*") if p.is_file()}

    def test_file_and_interactive_group_save_metadata_and_consumer_connections(self):
        source = self.source()
        kafka = source["connections"]["kafka"]
        kafka["mode"] = "existing"
        kafka.pop("public_listener", None)
        kafka["transport"].update(KAFKA_BOOTSTRAP_SERVERS="broker.fixture.invalid:19092",
                                  KAFKA_SECURITY_PROTOCOL="PLAINTEXT")
        source["credentials"]["kafka"] = {}
        file_draft = self.site.parent / "kafka-file-draft.json"
        interactive_draft = self.site.parent / "kafka-interactive-draft.json"
        input_file = self.site.parent / "kafka-input.json"
        for path in (file_draft, interactive_draft, input_file):
            configure.save(path, source)
        file_target = self.site.parent / "kafka-file-site"
        interactive_target = self.site.parent / "kafka-interactive-site"
        prompts = []

        def answer(prompt):
            prompts.append(prompt)
            return ""

        with self.environment():
            with patch("builtins.input", side_effect=AssertionError("Kafka file input prompted")):
                site_wizard.kafka_group(file_target, file_draft, input_file)
            with patch("builtins.input", side_effect=answer):
                site_wizard.kafka_group(interactive_target, interactive_draft)
            self.assertTrue(not any("PostgreSQL" in p or "Redis" in p or "ClickHouse" in p or "模型" in p for p in prompts))
            self.assertTrue(not any("SASL" in p or "PASSWORD" in p or "证书" in p for p in prompts))
            c = configure.load(file_draft)
            expected = site_kafka.probe_document(c)
            self.assertTrue(site_kafka.probe_document(configure.load(interactive_draft)) == expected)
            self.assertTrue("KAFKA_SASL_PASSWORD" not in expected)
            for target, draft in ((file_target, file_draft), (interactive_target, interactive_draft)):
                with patch("builtins.input", side_effect=AssertionError("file completion prompted")):
                    site_wizard.interact(target, draft=draft, file_mode=True)
                saved = configure.load(target / "site.json")
                self.assertTrue(saved["connections"]["kafka"]["mode"] == "existing")
                self.assertTrue(site_config.collect(target, saved) == saved)
                fusion = site_config.read_env(target, "fusion.env")
                ueba = site_config.read_env(target, "ueba.env")
                self.assertTrue(all(fusion[key] == value for key, value in expected.items()))
                self.assertTrue(all(ueba[key] == value for key, value in expected.items()
                                    if key not in site_kafka.TOPICS.values()))
                self.assertTrue(ueba["KAFKA_INPUT_TOPIC"] == expected["KAFKA_TOPIC_RAW_EVENTS"])
                self.assertTrue(ueba["KAFKA_OUTPUT_TOPIC"] == expected["KAFKA_TOPIC_UEBA_ANOMALIES"])
                self.assertTrue(fusion["KAFKA_CONSUMER_GROUP"] == kafka["groups"]["fusion"])
                self.assertTrue(ueba["KAFKA_CONSUMER_GROUP"] == kafka["groups"]["ueba"])
            probe_path = self.site.parent / "kafka-probe.json"
            configure.save(probe_path, expected)
            calls = []
            metadata = [{"topic": expected[key], "error_code": 0, "partitions": [
                {"error_code": 0, "leader": 1, "replicas": [1], "isr": [1]},
            ]} for key in site_kafka.TOPICS.values()]

            class Admin:
                def __init__(self, **kwargs):
                    self.call = {"parameters": kwargs, "started": False, "closed": False, "metadata": []}
                    calls.append(self.call)

                async def start(self):
                    self.call["started"] = True

                async def describe_topics(self, *args, **kwargs):
                    self.call["metadata"].append((args, kwargs))
                    return metadata

                async def close(self):
                    self.call["closed"] = True

            def security():
                return {"security_protocol": os.environ["KAFKA_SECURITY_PROTOCOL"]}

            with patch.dict(sys.modules, {"aiokafka.admin": SimpleNamespace(AIOKafkaAdminClient=Admin),
                                          "app.core.kafka_security": SimpleNamespace(kafka_client_kwargs=security)}), patch.dict(os.environ):
                site_probe.run("kafka-group", 5, str(probe_path), "configured")
                metadata[-1]["partitions"] = []
                with self.assertRaises(AssertionError):
                    site_probe.run("kafka-group", 5, str(probe_path), "configured")
            self.assertTrue(len(calls) == 2)
            for call in calls:
                self.assertTrue(call["started"] and call["closed"])
                self.assertTrue(call["metadata"] == [((), {})])
                self.assertTrue(call["parameters"]["bootstrap_servers"] == expected["KAFKA_BOOTSTRAP_SERVERS"])
                self.assertTrue(call["parameters"]["request_timeout_ms"] == 5000)
                self.assertTrue(call["parameters"]["security_protocol"] == "PLAINTEXT")
                self.assertTrue("sasl_plain_password" not in call["parameters"])

    def test_public_listener_compose_selection_and_existing_same_endpoint(self):
        source = self.source()
        listener = source["connections"]["kafka"]["public_listener"]
        self.assertTrue(listener == {"bind_address": "0.0.0.0", "port": 9092, "advertised_host": "broker.fixture.invalid"})
        site_kafka.prepare_config(source, fresh=True)
        self.assertTrue(site_kafka.public_listener(source) == listener)
        files = site_kafka.compose_files(source, self.media)
        self.assertTrue([p.name for p in files] == ["compose.yaml", "compose.kafka-public.yaml"])
        target = self.site.parent / "kafka-bundled"
        target.mkdir()
        with self.environment():
            site_update.prepare_site(source, target, target)
        saved = configure.load(target / "site.json")
        self.assertTrue(site_config.collect(target, saved) == saved)
        env = site_config.read_env(target, "compose.env")
        self.assertTrue({key: env[key] for key in site_kafka.PUBLIC_ENV} == {
            "KAFKA_PUBLIC_BIND_ADDRESS": "0.0.0.0", "KAFKA_PUBLIC_PORT": "9092",
            "KAFKA_PUBLIC_ADVERTISED_HOST": "broker.fixture.invalid",
        })
        keys = set().union(*(set(re.findall(r"\$\{([A-Z][A-Z0-9_]*)", p.read_text())) for p in files))
        # The shared fixture carries only two service images; fill the remaining
        # manifest slots in this command-selection fixture, without loading images.
        for key in keys - env.keys():
            env[key] = "fixture-image:local"
        configure.env_file(target / "compose.env", env)
        with patch.dict(os.environ, {key: "wrong-host-override" for key in keys}):
            actual = site_kafka.compose_environment(saved, target, self.media)
        self.assertTrue(all(actual[key] == env[key] for key in keys))
        self.assertTrue(actual["SOCAI2_KAFKA_COMPOSE_OVERRIDE"] == str(files[1]))
        bad = self.source()
        bad["connections"]["kafka"]["public_listener"]["advertised_host"] = None
        with self.assertRaisesRegex(site_config.SiteImportError, "kafka.advertised_host_required"):
            site_kafka.prepare_config(bad, fresh=True)
        bad = self.source()
        bad["connections"]["kafka"].pop("mode")
        with self.assertRaisesRegex(site_config.SiteImportError, "kafka.public_listener_requires_bundled"):
            site_kafka.compose_files(bad, self.media)

        source["connections"]["kafka"]["mode"] = "existing"
        source["connections"]["kafka"].pop("public_listener")
        target = self.site.parent / "kafka-existing-same-endpoint"
        target.mkdir()
        with self.environment():
            site_update.prepare_site(source, target, target)
            for stage in ("configured", "storage", "services"):
                _, rows = site_check_plan.plan(target, stage)
                self.assertTrue(next(row for row in rows if row[0] == "kafka")[2] == "-")
            with self.assertRaisesRegex(site_config.SiteImportError, "initialization.kafka_mode"):
                site_update.require_bundled_initialization(target)
        self.assertTrue(site_kafka.compose_files(source, self.media) == [self.media.resolve() / "compose.yaml"])

    def test_old_internal_site_without_mode_or_listener_retains_files(self):
        legacy_sasl = self.site.parent / "kafka-legacy-sasl"
        legacy_sasl.mkdir()
        with self.environment():
            configure.prepare(configure.load(self.site / "site.json"), legacy_sasl, legacy_sasl)
            site_config.import_existing(self.site)
            saved = configure.load(self.site / "site.json")
            self.assertTrue("mode" not in saved["connections"]["kafka"])
            self.assertTrue("public_listener" not in saved["connections"]["kafka"])
            self.assertTrue(site_kafka.public_listener(saved) is None)
            before = self.snapshot(self.site)
            draft = self.site.parent / "kafka-old-draft.json"
            configure.save(draft, saved)
            with patch("builtins.input", return_value=""):
                site_wizard.kafka_group(self.site, draft)
            self.assertTrue(configure.load(draft) == saved)
            with patch("builtins.input", side_effect=AssertionError("file completion prompted")):
                site_wizard.interact(self.site, draft=draft, file_mode=True)
            self.assertTrue(self.snapshot(self.site) == before)
            password = secrets.token_urlsafe(24)
            for filename in ("fusion.env", "ueba.env"):
                native = site_config.read_env(legacy_sasl, filename)
                native.update(KAFKA_SECURITY_PROTOCOL="SASL_PLAINTEXT", KAFKA_SASL_MECHANISM="PLAIN",
                              KAFKA_SASL_USERNAME="legacy-fixture", KAFKA_SASL_PASSWORD=password)
                configure.env_file(legacy_sasl / filename, native)
            site_config.import_existing(legacy_sasl)
            legacy_saved = configure.load(legacy_sasl / "site.json")
            self.assertTrue("mode" not in legacy_saved["connections"]["kafka"])
            self.assertTrue("public_listener" not in legacy_saved["connections"]["kafka"])
            self.assertTrue(legacy_saved["connections"]["kafka"]["transport"]["KAFKA_BOOTSTRAP_SERVERS"] == "kafka:9092")
            before_sasl = self.snapshot(legacy_sasl)
            legacy_draft = self.site.parent / "kafka-legacy-sasl-draft.json"
            configure.save(legacy_draft, legacy_saved)
            with patch("builtins.input", return_value=""):
                site_wizard.kafka_group(legacy_sasl, legacy_draft)
            self.assertTrue(configure.load(legacy_draft) == legacy_saved)
            with patch("builtins.input", side_effect=AssertionError("file completion prompted")):
                site_wizard.interact(legacy_sasl, draft=legacy_draft, file_mode=True)
            self.assertTrue(self.snapshot(legacy_sasl) == before_sasl)
            self.assertTrue(site_kafka.probe_document(legacy_saved)["KAFKA_SASL_PASSWORD"] == password)
            for filename in ("fusion.env", "ueba.env"):
                self.assertTrue(site_config.read_env(legacy_sasl, filename)["KAFKA_SASL_PASSWORD"] == password)
            self.assertTrue(site_kafka.compose_files(saved, self.media) == [self.media.resolve() / "compose.yaml"])
            # A legacy external profile may explicitly persist null. Accepting
            # its inferred mode must not turn that null into a removed field.
            saved["connections"]["kafka"]["transport"]["KAFKA_BOOTSTRAP_SERVERS"] = "legacy-broker.fixture.invalid:9092"
            saved["connections"]["kafka"]["public_listener"] = None
            site_update.apply_configuration(self.site, saved)
            saved = configure.load(self.site / "site.json")
            before = self.snapshot(self.site)
            configure.save(draft, saved)
            with patch("builtins.input", return_value=""):
                site_wizard.kafka_group(self.site, draft)
            self.assertTrue(configure.load(draft) == saved)
            self.assertTrue("public_listener" in configure.load(draft)["connections"]["kafka"])
            with patch("builtins.input", side_effect=AssertionError("file completion prompted")):
                site_wizard.interact(self.site, draft=draft, file_mode=True)
            self.assertTrue(self.snapshot(self.site) == before)
