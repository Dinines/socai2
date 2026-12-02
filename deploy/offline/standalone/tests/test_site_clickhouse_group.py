"""ClickHouse group input/save checks; no Docker or live database connections."""

import contextlib
import io
import secrets
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import configure
import site_check_plan
import site_clickhouse
import site_config
import site_probe
import site_update
import site_wizard
import test_site_config as fixture


class ClickHouseGroupTests(TestCase):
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

    def source(self):
        c = configure.load(self.media / "site.example.json")
        c["credentials"]["database_roles"]["owner"] = secrets.token_urlsafe(24)
        c["credentials"]["database_roles"]["lake_admin"] = secrets.token_urlsafe(24)
        return c

    def assert_connections(self, rows, c):
        self.assertTrue([r["name"] for r in rows] == ["lake-reader", "lake-writer"])
        for role, row in zip(("lake_reader", "lake_writer"), rows):
            env = row["environment"]
            lake = c["connections"]["clickhouse"]
            self.assertTrue(env["CLICKHOUSE_HOST"] == lake["host"])
            self.assertTrue(int(env["CLICKHOUSE_PORT"]) == lake["port"])
            self.assertTrue(env["CLICKHOUSE_DATABASE"] == c["lake_database"])
            self.assertTrue(env["CLICKHOUSE_USER"] == c["roles"][role])
            self.assertTrue(env["CLICKHOUSE_PASSWORD"] == c["credentials"]["database_roles"][role])

    def test_file_and_interactive_group_save_native_and_export_connections(self):
        source = self.source()
        source["connections"]["clickhouse"].update(mode="existing", host="clickhouse.external.invalid", port=19000)
        source["lake_database"] = "fixture_lake"
        source["roles"].update(lake_reader="fixture_lake_reader", lake_writer="fixture_lake_writer")
        password = source["credentials"]["database_roles"]["lake_admin"]
        file_draft = self.site.parent / "lake-file-draft.json"
        interactive_draft = self.site.parent / "lake-interactive-draft.json"
        input_file = self.site.parent / "lake-input.json"
        for path in (file_draft, interactive_draft, input_file):
            configure.save(path, source)
        file_target = self.site.parent / "lake-file-site"
        interactive_target = self.site.parent / "lake-interactive-site"
        prompts = []

        def answer(prompt):
            prompts.append(prompt)
            return password if "密码" in prompt else ""

        with self.environment():
            with patch("builtins.input", side_effect=AssertionError("ClickHouse file input prompted")):
                site_wizard.clickhouse_group(file_target, file_draft, input_file)
            with patch("builtins.input", side_effect=answer):
                site_wizard.clickhouse_group(interactive_target, interactive_draft)
            self.assertTrue(sum("密码" in p for p in prompts) == 1)
            self.assertTrue(not any("PostgreSQL" in p or "Redis" in p or "模型" in p for p in prompts))
            c = configure.load(file_draft)
            other = configure.load(interactive_draft)
            self.assertTrue(site_clickhouse.probe_document(c) == site_clickhouse.probe_document(other))
            self.assertTrue(all(c["credentials"]["database_roles"][r] == password
                                for r in ("lake_admin", "lake_reader", "lake_writer")))
            self.assert_connections(site_clickhouse.probe_document(c), c)
            probe_path = self.site.parent / "lake-probe.json"
            configure.save(probe_path, site_clickhouse.probe_document(c))
            calls = []

            class Client:
                def __init__(self, host, **kwargs):
                    self.kwargs = kwargs
                    self.call = {"host": host, "parameters": kwargs, "queries": [], "closed": False}
                    calls.append(self.call)

                def execute(self, query):
                    self.call["queries"].append(query)
                    return [(self.kwargs["database"], self.kwargs["user"])]

                def disconnect(self):
                    self.call["closed"] = True

            with patch.dict(sys.modules, {"clickhouse_driver": SimpleNamespace(Client=Client)}):
                site_probe.run("clickhouse-group", 5, str(probe_path), "configured")
            self.assertTrue(len(calls) == 2)
            for role, call in zip(("lake_reader", "lake_writer"), calls):
                self.assertTrue(call["host"] == source["connections"]["clickhouse"]["host"])
                self.assertTrue(call["parameters"] == {
                    "port": 19000, "database": "fixture_lake", "user": source["roles"][role],
                    "password": password, "connect_timeout": 5, "send_receive_timeout": 5,
                })
                self.assertTrue(call["queries"] == ["SELECT currentDatabase(), currentUser()"])
                self.assertTrue(call["closed"])
            for target, draft in ((file_target, file_draft), (interactive_target, interactive_draft)):
                with patch("builtins.input", side_effect=AssertionError("file completion prompted")):
                    site_wizard.interact(target, draft=draft, file_mode=True)
                saved = configure.load(target / "site.json")
                self.assertTrue(saved["connections"]["clickhouse"]["mode"] == "existing")
                self.assertTrue(site_config.collect(target, saved) == saved)
                rows = site_clickhouse.probe_document(saved)
                self.assert_connections(rows, saved)
                for role, row in zip(("lake_reader", "lake_writer"), rows):
                    exported = site_config.read_env(target, "clickhouse-access/" + role + ".env")
                    self.assertTrue(all(str(exported[key]) == str(value) for key, value in row["environment"].items()))
                for filename, row in (("http.env", rows[0]), ("dispatcher.env", rows[0]), ("fusion.env", rows[1])):
                    env = site_config.read_env(target, filename)
                    self.assertTrue(all(str(env[key]) == str(value) for key, value in row["environment"].items()))

    def test_existing_same_endpoint_is_not_bundled_initialization(self):
        source = self.source()
        source["connections"]["clickhouse"]["mode"] = "existing"
        target = self.site.parent / "lake-existing-same-endpoint"
        target.mkdir()
        with self.environment():
            site_update.prepare_site(source, target, target)
            for stage in ("configured", "storage", "services"):
                _, rows = site_check_plan.plan(target, stage)
                self.assertTrue(next(row for row in rows if row[0] == "lake-reader")[2] == "-")
                self.assertTrue(next(row for row in rows if row[0] == "lake-writer")[2] == "-")
            with self.assertRaisesRegex(site_config.SiteImportError, "initialization.clickhouse_mode"):
                site_update.require_bundled_initialization(target)
        saved = configure.load(target / "site.json")
        self.assertTrue(saved["connections"]["clickhouse"]["host"] == "clickhouse")
        self.assertTrue(saved["connections"]["clickhouse"]["port"] == 9000)
        source["roles"]["lake_writer"] = source["roles"]["lake_reader"]
        with self.assertRaisesRegex(site_config.SiteImportError, "clickhouse.distinct_role_names"):
            site_clickhouse.prepare_config(source, fresh=True)

    def test_old_site_without_mode_retains_distinct_passwords_and_files(self):
        with self.environment():
            site_config.import_existing(self.site)
            saved = configure.load(self.site / "site.json")
            self.assertTrue("mode" not in saved["connections"]["clickhouse"])
            passwords = saved["credentials"]["database_roles"]
            self.assertTrue(len({passwords[r] for r in ("lake_admin", "lake_reader", "lake_writer")}) > 1)
            before = self.snapshot(self.site)
            draft = self.site.parent / "lake-old-draft.json"
            configure.save(draft, saved)
            prompts = []
            with patch("builtins.input", side_effect=lambda p: (prompts.append(p), "")[1]):
                site_wizard.clickhouse_group(self.site, draft)
            self.assertTrue(not any("密码" in p for p in prompts))
            self.assertTrue(configure.load(draft) == saved)
            self.assert_connections(site_clickhouse.probe_document(saved), saved)
            with patch("builtins.input", side_effect=AssertionError("file completion prompted")):
                site_wizard.interact(self.site, draft=draft, file_mode=True)
            self.assertTrue(self.snapshot(self.site) == before)
