"""Direct file-only checks of importing generated, controlled site settings."""

import copy
import os
import shutil
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import quote, urlsplit, urlunsplit

STANDALONE = Path(__file__).resolve().parents[1]
REPOSITORY = STANDALONE.parents[2]
sys.path.insert(0, str(STANDALONE))

import configure
import site_config


class SiteImportTests(unittest.TestCase):
    def setUp(self):
        # The native validator and its adjacent profiles come from this fixture's
        # public source tree; individual media tests can override the binding.
        native_source = patch.object(configure, "DEPLOY", REPOSITORY / "deploy")
        native_source.start()
        self.addCleanup(native_source.stop)
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        root = Path(self.scratch.name)
        media = root / "media/deployment"
        media.mkdir(parents=True)
        self.media = media
        shutil.copyfile(STANDALONE / "site.example.json", media / "site.example.json")
        template = configure.load(media / "site.example.json")
        if "public_listener" in template["connections"]["kafka"]:
            template["connections"]["kafka"]["public_listener"]["advertised_host"] = "broker.fixture.invalid"
            configure.save(media / "site.example.json", template)
        for name in ("compose.yaml", "compose.kafka-public.yaml"):
            shutil.copyfile(STANDALONE / name, media / name)
        configure.save(
            media.parent / "manifest.json",
            {
                "platform": "linux/amd64",
                "images": {
                    "http": {
                        "tag": "fixture/http:local",
                        "config_digest": "fixture-http",
                    },
                    "workbench": {
                        "tag": "fixture/workbench:old",
                        "config_digest": "fixture-workbench-old",
                    },
                },
            },
        )
        (media / "openapi.json").write_text("{}\n")
        self.site = root / "site"
        self.site.mkdir(mode=0o700)
        config = configure.load(STANDALONE / "site-42.example.json")
        config.update(project="fixture-import", topic_prefix="fixture-import")
        config["model"].update(
            api_base="http://model.invalid/v1",
            tokenizer_url="http://model.invalid/tokenize",
            served_model="fixture-model",
            upstream_key_file=None,
        )
        with patch.multiple(
            configure,
            HERE=media,
            DEPLOY=REPOSITORY / "deploy",
            LOCAL=REPOSITORY / "deploy/local-investigation",
        ):
            previous_umask = os.umask(0o077)
            try:
                configure.prepare(copy.deepcopy(config), self.site, self.site)
            finally:
                os.umask(previous_umask)
        # Retain a pre-U5 TLS site as the import/update fixture. These files are
        # deliberately saved independently of the new fresh-install defaults.
        for name in ("http.env", "dispatcher.env", "fusion.env", "ueba.env"):
            values = site_config.read_env(self.site, name)
            for key in ("DATABASE_URL", "SOCAI2_CASE_DATABASE_URL", "UEBA_DATABASE_MIGRATION_URL"):
                if key in values:
                    values[key] = values[key].replace("sslmode=disable", "sslmode=require")
            values.pop("AISOC_ALLOW_CLEARTEXT_DB", None)
            if name == "fusion.env":
                values.pop("PGSSLMODE", None)
            else:
                values["PGSSLMODE"] = "require"
            configure.env_file(self.site / name, values)
        dispatch = configure.load(self.site / "config/dispatcher.json")
        dispatch["database_connect_args"]["ssl"] = "require"
        configure.save(self.site / "config/dispatcher.json", dispatch)
        (self.site / "tls").mkdir()
        (self.site / "tls/server.key").write_text("fixture-existing-server-key\n")
        (self.site / "tls/server.crt").write_text("fixture-existing-server-certificate\n")

    def snapshot(self):
        return {
            p.relative_to(self.site).as_posix(): p.read_bytes()
            for p in self.site.rglob("*")
            if p.is_file()
        }

    def update_env(self, name, changes):
        values = site_config.read_env(self.site, name)
        values.update(changes)
        configure.env_file(self.site / name, values)

    def test_import_preserves_actual_credentials_connections_and_repeat(self):
        # Exercise the existing encoder's escaping and URL-encoded identities.
        password = "fixture-'quoted\\password$literal"
        keyring = configure.load(self.site / "db-credentials.json")
        keyring["writer"] = keyring["lake_reader"] = password
        configure.save(self.site / "db-credentials.json", keyring)
        for name in ("http.env", "dispatcher.env", "fusion.env", "ueba.env"):
            values = site_config.read_env(self.site, name)
            for key in (
                "DATABASE_URL",
                "SOCAI2_CASE_DATABASE_URL",
                "UEBA_DATABASE_MIGRATION_URL",
            ):
                if key not in values:
                    continue
                url = urlsplit(values[key])
                encoded = (
                    quote(password, safe="")
                    if url.username == "socai2_writer"
                    else url.password
                )
                values[key] = urlunsplit(
                    url._replace(netloc=f"{url.username}:{encoded}@pg.invalid:25432")
                )
            if name in ("http.env", "dispatcher.env"):
                values["CLICKHOUSE_PASSWORD"] = password
            configure.env_file(self.site / name, values)
        secret = self.site / "dispatch-secrets/analysis-database-url"
        url = urlsplit(secret.read_text())
        secret.write_text(
            urlunsplit(
                url._replace(
                    netloc=f"{url.username}:{quote(password, safe='')}@pg.invalid:25432"
                )
            )
        )
        self.update_env(
            "clickhouse-access/lake_reader.env", {"CLICKHOUSE_PASSWORD": password}
        )
        for name in ("fusion.env", "ueba.env"):
            self.update_env(
                name,
                {
                    "KAFKA_SECURITY_PROTOCOL": "SASL_SSL",
                    "KAFKA_SASL_MECHANISM": "PLAIN",
                    "KAFKA_SSL_CAFILE": "/app/config/test-ca.pem",
                    "KAFKA_SASL_USERNAME": "fixture",
                    "KAFKA_SASL_PASSWORD": password,
                },
            )
        saved = configure.load(self.site / "site.json")
        saved["model"]["upstream_key_file"] = "/not-opened/original-host-only.key"
        configure.save(self.site / "site.json", saved)
        before = self.snapshot()
        self.assertTrue(site_config.import_existing(self.site))
        imported = configure.load(self.site / "site.json")
        # Compare through booleans so test failures never dump a generated keyring.
        self.assertTrue(imported["schema_version"] == site_config.SCHEMA_VERSION)
        self.assertTrue(imported["connections"]["postgres"]["host"] == "pg.invalid")
        self.assertTrue(imported["connections"]["postgres"]["port"] == 25432)
        self.assertTrue(
            imported["connections"]["postgres"]["options"] == {"sslmode": "require"}
        )
        self.assertTrue(imported["credentials"]["database_roles"]["writer"] == password)
        self.assertTrue(
            imported["credentials"]["database_roles"]["lake_reader"] == password
        )
        self.assertTrue(
            imported["credentials"]["kafka"]["KAFKA_SASL_PASSWORD"] == password
        )
        self.assertTrue(
            imported["connections"]["kafka"]["topics"]
            == configure.load(self.site / "topics.json")
        )
        self.assertTrue(
            imported["connections"]["redis"]["databases"]
            == {"fusion": 2, "dispatcher": 3}
        )
        self.assertTrue(
            "topic_prefix" not in imported
            and "upstream_key_file" not in imported["model"]
        )
        self.assertTrue(
            imported["credentials"]["upstream_api_key"]
            == site_config.read_env(self.site, "gateway.env")["OPENAI_API_KEY"]
        )
        after = self.snapshot()
        self.assertTrue(
            all(
                after[name] == value
                for name, value in before.items()
                if name != "site.json"
            )
        )
        backup = "receipts/site-before-unified-config.json"
        self.assertTrue(after[backup] == before["site.json"])
        self.assertTrue(set(after) == set(before) | {backup, site_config.APPLIED})
        self.assertTrue(
            all(
                stat.S_IMODE((self.site / p).stat().st_mode) == 0o600
                for p in ("site.json", backup)
            )
        )
        self.assertFalse(site_config.import_existing(self.site))
        self.assertTrue(self.snapshot() == after)

    def test_conflict_is_field_only_and_stops_before_writing(self):
        self.update_env("fusion.env", {"CLICKHOUSE_PASSWORD": "fixture-conflict"})
        before = self.snapshot()
        with self.assertRaises(site_config.SiteImportError) as raised:
            site_config.import_existing(self.site)
        self.assertTrue(
            str(raised.exception) == "site_import_mismatch: fusion.CLICKHOUSE_PASSWORD"
        )
        self.assertTrue(self.snapshot() == before)

    def test_fresh_generator_refuses_imported_schema_before_generating(self):
        before = self.snapshot()
        with self.assertRaises(ValueError):
            configure.prepare(
                {"schema_version": site_config.SCHEMA_VERSION}, self.site, self.site
            )
        self.assertTrue(self.snapshot() == before)

    def test_active_binding_conflicts_stop_before_writing(self):
        http = site_config.read_env(self.site, "http.env")
        conflicts = (
            (
                "config/dispatcher.json",
                ("database_connect_args", "server_settings", "unsupported_option"),
                "fixture",
                "dispatcher.database_connect_args.server_settings",
            ),
            (
                "config/dispatcher.json",
                ("database_connect_args", "host"),
                "other.invalid",
                "dispatcher.database_connect_args",
            ),
            (
                "http.env",
                ("DATABASE_URL",),
                http["DATABASE_URL"] + "&user=other_role",
                "http.DATABASE_URL.options",
            ),
            (
                "http.env",
                ("SOCAI2_SERVICE_DATABASE_NAME",),
                "other_database",
                "http.SOCAI2_SERVICE_DATABASE_NAME",
            ),
            (
                "http.env",
                ("SOCAI2_HTTP_CONTEXT_FILE",),
                "/app/config/other-context.json",
                "http.SOCAI2_HTTP_CONTEXT_FILE",
            ),
            (
                "config/lake-query.json",
                ("scopes", 0, "tenant_id"),
                "other-tenant",
                "lake-query.scopes.tenant_id",
            ),
            (
                "compose.env",
                ("SITE_DIR",),
                str(self.site.parent / "other-site"),
                "compose.SITE_DIR",
            ),
            ("workbench/service.json", ("port",), 4178, "workbench.port"),
        )
        for name, keys, value, field in conflicts:
            with self.subTest(field=field):
                path = self.site / name
                original = path.read_bytes()
                if name.endswith(".env"):
                    self.update_env(name, {keys[0]: value})
                else:
                    document = configure.load(path)
                    target = document
                    for key in keys[:-1]:
                        target = target[key]
                    target[keys[-1]] = value
                    configure.save(path, document)
                before = self.snapshot()
                with self.assertRaises(site_config.SiteImportError) as raised:
                    site_config.import_existing(self.site)
                self.assertTrue(
                    str(raised.exception) == "site_import_mismatch: " + field
                )
                self.assertTrue(self.snapshot() == before)
                path.write_bytes(original)


if __name__ == "__main__":
    unittest.main()
