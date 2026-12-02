"""Check fresh PostgreSQL defaults and saved TLS sites without connecting to a DB."""

import asyncio
import importlib.util
import os
import secrets
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import asyncpg
import yaml
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import configure
import site_config
import site_update
import test_site_config as fixture


class SitePostgresTests(TestCase):
    setUp = fixture.SiteImportTests.setUp
    snapshot = fixture.SiteImportTests.snapshot

    def generate(self, source, name):
        source.setdefault("credentials", {}).setdefault("database_roles", {})["owner"] = secrets.token_urlsafe(24)
        target = self.site.parent / name
        target.mkdir(mode=0o700)
        with (
            patch.multiple(
                configure,
                HERE=self.media,
                DEPLOY=fixture.REPOSITORY / "deploy",
                LOCAL=fixture.REPOSITORY / "deploy/local-investigation",
            ),
            patch(
                "subprocess.run",
                side_effect=AssertionError("no external command in generation"),
            ),
        ):
            site_update.prepare_site(source, target, target)
        return target

    def assert_driver_disables_tls(self, values, url, connect_args=None, native=False):
        if native:
            args, kwargs = (
                (),
                {"dsn": url.replace("postgresql+asyncpg:", "postgresql:", 1)},
            )
        else:
            engine = create_async_engine(url)
            args, kwargs = engine.sync_engine.dialect.create_connect_args(make_url(url))
            kwargs.update(connect_args or {})

        class ParsedWithoutConnecting(Exception):
            pass

        async def capture(*args, **kwargs):
            self.assertTrue(kwargs["params"].ssl is False)
            raise ParsedWithoutConnecting

        # Run the real driver parser, then stop before it opens any socket.
        with (
            patch.dict(os.environ, values, clear=True),
            patch("asyncpg.connect_utils._connect_addr", side_effect=capture),
            self.assertRaises(ParsedWithoutConnecting),
        ):
            asyncio.run(asyncpg.connect(*args, **kwargs))

    def test_both_fresh_templates_disable_tls_at_all_callers(self):
        for template in ("site.example.json", "site-42.example.json"):
            with self.subTest(template=template):
                target = self.generate(
                    configure.load(fixture.STANDALONE / template), template
                )
                saved = configure.load(target / "site.json")
                self.assertTrue(
                    saved["connections"]["postgres"]["options"]
                    == {"sslmode": "disable"}
                )
                self.assertFalse((target / "tls").exists())
                self.assertTrue(all(saved["credentials"]["database_roles"].values()))
                self.assertTrue(site_config.collect(target, saved) == saved)
                self.assertTrue(site_update.apply_configuration(target) == [])
                callers = {
                    name: site_config.read_env(target, name + ".env")
                    for name in ("http", "dispatcher", "fusion", "ueba")
                }
                for env in callers.values():
                    self.assertTrue(env["PGSSLMODE"] == "disable")
                    self.assertFalse(
                        {"PGSSLROOTCERT", "PGSSLCERT", "PGSSLKEY", "PGSSLCRL"}
                        & env.keys()
                    )

                # Load the real HTTP URL adapter with fixture settings. Engine
                # construction is lazy; no application startup or DB connection.
                config_module = ModuleType("app.core.config")
                config_module.settings = SimpleNamespace(
                    DATABASE_URL=callers["http"]["DATABASE_URL"],
                    DATABASE_POOL_SIZE=1,
                    DATABASE_MAX_OVERFLOW=0,
                    DATABASE_POOL_RECYCLE_SECONDS=60,
                    DEBUG=False,
                )
                spec = importlib.util.spec_from_file_location(
                    "offline_http_database",
                    fixture.REPOSITORY / "services/api/app/db/database.py",
                )
                database = importlib.util.module_from_spec(spec)
                with patch.dict(sys.modules, {"app.core.config": config_module}):
                    spec.loader.exec_module(database)
                for key in ("DATABASE_URL", "SOCAI2_CASE_DATABASE_URL"):
                    url, args = database._normalize_async_pg_url(callers["http"][key])
                    self.assert_driver_disables_tls(callers["http"], url, args)
                self.assertTrue(callers["http"]["AISOC_ALLOW_CLEARTEXT_DB"] == "true")
                self.assertTrue(
                    callers["dispatcher"]["AISOC_ALLOW_CLEARTEXT_DB"] == "true"
                )

                dispatch = configure.load(target / "config/dispatcher.json")
                self.assert_driver_disables_tls(
                    callers["dispatcher"],
                    (target / "dispatch-secrets/analysis-database-url").read_text(),
                    dispatch["database_connect_args"],
                )
                self.assert_driver_disables_tls(
                    callers["fusion"], callers["fusion"]["DATABASE_URL"], native=True
                )
                for key in ("DATABASE_URL", "UEBA_DATABASE_MIGRATION_URL"):
                    self.assert_driver_disables_tls(
                        callers["ueba"], callers["ueba"][key]
                    )

        postgres = yaml.safe_load((fixture.STANDALONE / "compose.yaml").read_text())[
            "services"
        ]["postgres"]
        self.assertTrue(postgres["command"] == ["postgres", "-c", "ssl=off"])
        self.assertTrue(postgres["volumes"] == ["pg-data:/var/lib/postgresql/data"])
        self.assertNotIn("entrypoint", postgres)

    def test_existing_tls_import_and_no_change_preserve_files(self):
        self.update_tls_fixture()
        before = self.snapshot()
        site_config.import_existing(self.site)
        imported = configure.load(self.site / "site.json")
        self.assertTrue(
            imported["connections"]["postgres"]["options"] == {"sslmode": "require"}
        )
        self.assertTrue(
            imported["connections"]["postgres"]["tls_environment"]["http"][
                "PGSSLROOTCERT"
            ]
            == "/app/config/existing-ca.pem"
        )
        self.assertTrue(
            all(
                (self.site / name).read_bytes() == content
                for name, content in before.items()
                if name != "site.json"
            )
        )
        after = self.snapshot()
        self.assertTrue(site_update.apply_configuration(self.site) == [])
        self.assertTrue(self.snapshot() == after)

    def update_tls_fixture(self):
        values = site_config.read_env(self.site, "http.env")
        values["PGSSLROOTCERT"] = "/app/config/existing-ca.pem"
        configure.env_file(self.site / "http.env", values)
        (self.site / "config/existing-ca.pem").write_text("fixture-existing-ca\n")

    def test_external_tls_is_preserved_and_bundled_tls_mismatch_is_rejected(self):
        source = configure.load(fixture.STANDALONE / "site.example.json")
        postgres = source["connections"]["postgres"]
        postgres["host"] = "pg.external.invalid"
        postgres["mode"] = "existing"
        postgres["options"]["sslmode"] = "require"
        target = self.generate(source, "external-tls")
        saved = configure.load(target / "site.json")
        self.assertTrue(saved["connections"]["postgres"] == postgres)
        self.assertFalse((target / "tls").exists())
        self.assertTrue(
            site_config.read_env(target, "http.env")["AISOC_ALLOW_CLEARTEXT_DB"]
            == "false"
        )
        self.assertTrue(site_config.collect(target, saved) == saved)
        postgres["host"] = "postgres"
        postgres["mode"] = "bundled"
        invalid = self.site.parent / "bundled-tls-mismatch"
        with self.assertRaises(site_config.SiteImportError):
            self.generate(source, invalid.name)
        self.assertTrue(list(invalid.iterdir()) == [])
