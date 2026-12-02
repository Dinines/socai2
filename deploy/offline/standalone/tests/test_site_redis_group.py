"""Redis group input and file readback; no Docker or live Redis connections."""

import contextlib
import io
import secrets
import sys
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import unquote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import configure
import site_config
import site_redis
import site_wizard
import test_site_config as fixture


class RedisGroupTests(TestCase):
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
        return c

    def assert_connections(self, rows, c):
        self.assertTrue([r["name"] for r in rows] == ["redis-fusion", "redis-dispatcher"])
        for consumer, row in zip(("fusion", "dispatcher"), rows):
            parsed = urlsplit(row["url"])
            redis = c["connections"]["redis"]
            self.assertTrue(parsed.scheme == redis["scheme"])
            self.assertTrue(parsed.hostname == redis["host"] and parsed.port == redis["port"])
            self.assertTrue(unquote(parsed.username or "") == redis["username"])
            self.assertTrue(unquote(parsed.password or "") == c["credentials"]["redis_password"])
            self.assertTrue(parsed.path == "/" + str(redis["databases"][consumer]))

    def test_file_and_interactive_acl_group_save_same_native_connections(self):
        source = self.source()
        password = secrets.token_urlsafe(24)
        source["credentials"]["redis_password"] = password
        source["connections"]["redis"].update(
            mode="existing", host="redis.external.invalid", port=16379,
            username="fixture-client", databases={"fusion": 5, "dispatcher": 6},
        )
        file_draft = self.site.parent / "redis-file-draft.json"
        interactive_draft = self.site.parent / "redis-interactive-draft.json"
        input_file = self.site.parent / "redis-input.json"
        for path in (file_draft, interactive_draft, input_file):
            configure.save(path, source)
        file_target = self.site.parent / "redis-file-site"
        interactive_target = self.site.parent / "redis-interactive-site"
        prompts = []

        def answer(prompt):
            prompts.append(prompt)
            return password if "密码" in prompt else ""

        with self.environment():
            with patch("builtins.input", side_effect=AssertionError("Redis file input prompted")):
                site_wizard.redis_group(file_target, file_draft, input_file)
            with patch("builtins.input", side_effect=answer):
                site_wizard.redis_group(interactive_target, interactive_draft)
            self.assertTrue(sum("密码" in p for p in prompts) == 1)
            self.assertTrue(not any("PostgreSQL" in p or "模型" in p for p in prompts))
            c = configure.load(file_draft)
            other = configure.load(interactive_draft)
            self.assertTrue(site_redis.probe_document(c) == site_redis.probe_document(other))
            self.assert_connections(site_redis.probe_document(c), source)
            for target, draft in ((file_target, file_draft), (interactive_target, interactive_draft)):
                with patch("builtins.input", side_effect=AssertionError("file completion prompted")):
                    site_wizard.interact(target, draft=draft, file_mode=True)
                saved = configure.load(target / "site.json")
                self.assertTrue(saved["connections"]["redis"]["mode"] == "existing")
                self.assertTrue(site_config.collect(target, saved) == saved)
                rows = site_redis.probe_document(saved)
                self.assert_connections(rows, source)
                self.assertTrue(site_config.read_env(target, "fusion.env")["REDIS_URL"] == rows[0]["url"])
                self.assertTrue((target / "dispatch-secrets/analysis-redis-url").read_text().strip() == rows[1]["url"])

    def test_bundled_password_generated_once_and_external_requires_password(self):
        c = self.source()
        c["connections"]["redis"]["mode"] = "bundled"
        c["credentials"]["redis_password"] = None
        site_redis.prepare_config(c, fresh=True)
        password = c["credentials"]["redis_password"]
        self.assertTrue(isinstance(password, str) and bool(password))
        site_redis.prepare_config(c, fresh=True)
        self.assertTrue(c["credentials"]["redis_password"] == password)
        self.assert_connections(site_redis.probe_document(c), c)
        c["connections"]["redis"]["mode"] = "existing"
        c["credentials"]["redis_password"] = None
        with self.assertRaises(site_config.SiteImportError):
            site_redis.prepare_config(c, fresh=True)
        c["credentials"]["redis_password"] = password
        c["connections"]["redis"]["databases"]["dispatcher"] = c["connections"]["redis"]["databases"]["fusion"]
        with self.assertRaisesRegex(site_config.SiteImportError, "redis.separate_databases"):
            site_redis.probe_document(c)

    def test_old_site_without_mode_retains_password_and_all_files(self):
        with self.environment():
            site_config.import_existing(self.site)
            saved = configure.load(self.site / "site.json")
            self.assertTrue("mode" not in saved["connections"]["redis"])
            before = self.snapshot(self.site)
            draft = self.site.parent / "redis-old-draft.json"
            configure.save(draft, saved)
            prompts = []
            with patch("builtins.input", side_effect=lambda p: (prompts.append(p), "")[1]):
                site_wizard.redis_group(self.site, draft)
            self.assertTrue(not any("密码" in p for p in prompts))
            self.assertTrue(configure.load(draft) == saved)
            self.assert_connections(site_redis.probe_document(saved), saved)
            with patch("builtins.input", side_effect=AssertionError("file completion prompted")):
                site_wizard.interact(self.site, draft=draft, file_mode=True)
            self.assertTrue(self.snapshot(self.site) == before)
