"""Shared PG/ClickHouse CLI readback only; temporary passwords stay local."""

import os
import secrets
import shutil
import subprocess
import sys
from pathlib import Path
from unittest import TestCase
from urllib.parse import unquote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import configure
import site_config
import test_site_config as fixture

PG_ROLES = ("owner", "reader", "writer", "ueba_owner", "ueba")
CH_ROLES = ("lake_admin", "lake_reader", "lake_writer")


class SharedPostgresTests(TestCase):
    def setUp(self):
        fixture.SiteImportTests.setUp(self)
        for source in fixture.STANDALONE.glob("*.py"):
            shutil.copyfile(source, self.media / source.name)
        for name in ("site.example.json", "site-42.example.json"):
            shutil.copyfile(fixture.STANDALONE / name, self.media / name)
            template = configure.load(self.media / name)
            if "public_listener" in template["connections"].get("kafka", {}):
                template["connections"]["kafka"]["public_listener"]["advertised_host"] = "broker.fixture.invalid"
                configure.save(self.media / name, template)
        (self.media / "source").mkdir()
        (self.media / "source/deploy").symlink_to(
            fixture.REPOSITORY / "deploy", target_is_directory=True
        )

    def cli(self, script, *args, answers=None):
        result = subprocess.run(
            [sys.executable, str(self.media / script), *map(str, args)],
            input="\n".join(answers) + "\n" if answers is not None else None,
            text=True, capture_output=True, check=False,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            timeout=30,
        )
        # Do not include stdout/stderr or generated credentials in failure text.
        self.assertTrue(result.returncode == 0, "configuration CLI failed")
        return result.stdout + result.stderr

    def assert_shared_readback(self, target, password, lake_password=None):
        saved = configure.load(target / "site.json")
        self.assertTrue(site_config.collect(target, saved) == saved)
        keyring = configure.load(target / "db-credentials.json")
        self.assertTrue(all(keyring[role] == password for role in PG_ROLES))
        self.assertTrue(all(
            saved["credentials"]["database_roles"][role] == password
            for role in PG_ROLES
        ))
        self.assertTrue(
            site_config.read_env(target, "postgres.env")["POSTGRES_PASSWORD"] == password
        )
        for name, keys in (
            ("http.env", ("DATABASE_URL", "SOCAI2_CASE_DATABASE_URL")),
            ("dispatcher.env", ("DATABASE_URL",)),
            ("fusion.env", ("DATABASE_URL",)),
            ("ueba.env", ("DATABASE_URL", "UEBA_DATABASE_MIGRATION_URL")),
        ):
            values = site_config.read_env(target, name)
            self.assertTrue(all(
                unquote(urlsplit(values[key]).password) == password for key in keys
            ))
        dispatch_dsn = (target / "dispatch-secrets/analysis-database-url").read_text()
        self.assertTrue(unquote(urlsplit(dispatch_dsn).password) == password)
        if lake_password is None:
            lake_password = keyring["lake_admin"]
            self.assertTrue(lake_password.startswith("Ch") and len(lake_password) == 45)
        self.assertTrue(all(keyring[role] == lake_password for role in CH_ROLES))
        self.assertTrue(all(
            saved["credentials"]["database_roles"][role] == lake_password
            for role in CH_ROLES
        ))
        for name, role in (
            ("clickhouse.env", "lake_admin"), ("http.env", "lake_reader"),
            ("dispatcher.env", "lake_reader"), ("fusion.env", "lake_writer"),
            ("clickhouse-access/lake_reader.env", "lake_reader"),
            ("clickhouse-access/lake_writer.env", "lake_writer"),
        ):
            values = site_config.read_env(target, name)
            self.assertTrue(values["CLICKHOUSE_PASSWORD"] == lake_password)
            self.assertTrue(values["CLICKHOUSE_USER"] == saved["roles"][role])

    def test_file_and_interactive_entries_share_each_database_password(self):
        password = secrets.token_urlsafe(24)
        lake_password = secrets.token_urlsafe(24)
        for template in ("site.example.json", "site-42.example.json"):
            source = configure.load(self.media / template)
            source["credentials"]["database_roles"]["owner"] = password
            supplied_lake = lake_password if template == "site.example.json" else None
            source["credentials"]["database_roles"]["lake_admin"] = supplied_lake
            request = self.site.parent / ("input-" + template)
            configure.save(request, source)
            request.chmod(0o600)
            target = self.site.parent / ("file-" + template)
            console = self.cli("configure.py", "--config", request, "--site", target)
            self.assert_shared_readback(target, password, supplied_lake)
            self.assertTrue(password not in console and lake_password not in console)

        target = self.site.parent / "interactive"
        # Keep existing connection defaults. Each database asks once in its group.
        console = self.cli("site_wizard.py", "--site", target, answers=[
            "", "y", "n", "n", password, "n", "", lake_password,
            "", "", "n", "n", "n",
            "", "http://model.invalid/v1", "fixture-model", "n", "n",
            "http://model.invalid/tokenize", "", "n", "n",
        ])
        self.assert_shared_readback(target, password, lake_password)
        self.assertTrue(console.count("PostgreSQL 共用密码（") == 1)
        self.assertTrue(console.index("PostgreSQL 共用密码（") < console.index("\nRedis\n"))
        self.assertTrue(console.count("ClickHouse 共用密码（") == 1)
        self.assertTrue(console.index("ClickHouse 共用密码（") < console.index("\nKafka\n"))
        self.assertTrue(password not in console and lake_password not in console)

    def test_existing_different_passwords_remain_unchanged(self):
        original = configure.load(self.site / "db-credentials.json")
        self.assertTrue(len({original[role] for role in PG_ROLES}) == len(PG_ROLES))
        self.assertTrue(len({original[role] for role in CH_ROLES}) == len(CH_ROLES))
        self.cli("configure.py", "--import-existing", "--site", self.site)
        before = {p.relative_to(self.site): p.read_bytes()
                  for p in self.site.rglob("*") if p.is_file()}
        self.cli("configure.py", "--apply", "--site", self.site)
        console = self.cli("site_wizard.py", "--site", self.site,
                           answers=["n", "", "", "n", "", "", "", "n", "", "", "n", "n"])
        after = {p.relative_to(self.site): p.read_bytes()
                 for p in self.site.rglob("*") if p.is_file()}
        self.assertTrue(before == after)
        self.assertTrue("PostgreSQL 共用密码（" not in console)
        self.assertTrue("ClickHouse 共用密码（" not in console)
