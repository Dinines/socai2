"""Optional knowledge input/save/readback and host dispatch; no real services."""

import contextlib
import copy
import hashlib
import io
import json
import secrets
import subprocess
import sys
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import configure
import site_check_plan
import site_config
import site_knowledge
import site_render
import site_update
import site_wizard
import test_site_config as fixture


class KnowledgeGroupTests(TestCase):
    setUp = fixture.SiteImportTests.setUp

    def environment(self):
        stack = contextlib.ExitStack()
        stack.enter_context(patch.multiple(configure, HERE=self.media,
                                           DEPLOY=fixture.REPOSITORY / "deploy",
                                           LOCAL=fixture.REPOSITORY / "deploy/local-investigation"))
        stack.enter_context(patch.object(site_wizard, "HERE", self.media))
        stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        return stack

    def profile(self):
        p = site_knowledge.default_profile()
        p["embedding"].update(url="http://embedding.fixture.invalid/v1/embeddings", model="fixture-embedding", dimension=2)
        p["vector"].update(url="http://vector.fixture.invalid:6333", collection="fixture_knowledge")
        return p

    def source(self):
        c = configure.load(self.media / "site.example.json")
        c["credentials"]["database_roles"]["owner"] = secrets.token_urlsafe(24)
        return c

    def snapshot(self, site):
        return {p.relative_to(site): p.read_bytes() for p in site.rglob("*") if p.is_file()}

    def test_both_inputs_save_one_optional_profile_and_host_plan(self):
        with self.environment():
            profile = self.profile()
            self.assertIs(profile["history"]["sync_after_adopted_triage"], False)
            sources = [self.source(), self.source()]
            sources[0]["connections"]["knowledge"] = {"enabled": True, "profile": profile}
            drafts = [self.site.parent / f"knowledge-draft-{i}.json" for i in range(2)]
            targets = [self.site.parent / f"knowledge-site-{i}" for i in range(2)]
            for path, source in zip(drafts, sources):
                configure.save(path, source)
            with patch("builtins.input", side_effect=AssertionError("file input prompted")):
                site_wizard.knowledge_group(targets[0], drafts[0], drafts[0])
            with patch("builtins.input", side_effect=["y", "", profile["embedding"]["url"], profile["embedding"]["model"], "2",
                                                     profile["vector"]["url"], profile["vector"]["collection"], ""]):
                site_wizard.knowledge_group(targets[1], drafts[1])
            self.assertTrue(configure.load(drafts[0])["connections"]["knowledge"]
                            == configure.load(drafts[1])["connections"]["knowledge"])
            for target, draft in zip(targets, drafts):
                with patch("builtins.input", side_effect=AssertionError("file completion prompted")):
                    site_wizard.interact(target, draft=draft, file_mode=True, models_checked=True)
                saved = configure.load(target / "site.json")
                self.assertTrue(site_config.collect(target, saved) == saved)
                self.assertTrue(configure.load(target / site_knowledge.PROFILE) == profile)
                self.assertFalse(site_knowledge.PROFILE in saved["runtime"])
                self.assertFalse(site_knowledge.PROFILE in site_render.FILES)
                http = site_config.read_env(target, "http.env")
                dispatch = site_config.read_env(target, "dispatcher.env")
                self.assertTrue(http["AISOC_AIRGAP_ALLOWLIST"] == dispatch["AISOC_AIRGAP_ALLOWLIST"])
                self.assertTrue(all(host in dispatch["AISOC_AIRGAP_ALLOWLIST"] for host in
                                    ("embedding.fixture.invalid", "vector.fixture.invalid")))
                self.assertTrue(dispatch[site_knowledge.ENV_KEYS[1]] == site_knowledge.CONTAINER_PROFILE)
                self.assertFalse(site_knowledge.ENV_KEYS[1] in http)
                for stage in ("configured", "knowledge", "services"):
                    _, rows = site_check_plan.plan(target, stage)
                    self.assertTrue(next(row for row in rows if row[0] == "knowledge")[1] == "dispatcher")
                receipt = self.site.parent / (target.name + "-probe")
                receipt.mkdir()
                site_knowledge.write_probe(saved, receipt)
                self.assertTrue(configure.load(receipt / "knowledge.json")["environment"]["AISOC_AIRGAP_ALLOWLIST"]
                                == dispatch["AISOC_AIRGAP_ALLOWLIST"])
                self.assertTrue(configure.load(receipt / "knowledge-profile.json") == profile)

    def test_old_unmanaged_and_managed_zero_change_disable_keep_bytes(self):
        with self.environment():
            # Pre-existing profile/env are not adopted just because a file exists.
            old_bytes = json.dumps(self.profile(), ensure_ascii=False, separators=(",", ":")).encode()
            old_path = self.site / site_knowledge.PROFILE
            old_path.write_bytes(old_bytes)
            old_env = site_config.read_env(self.site, "dispatcher.env")
            old_env.update(SOCAI2_KNOWLEDGE_PROFILE="/run/legacy/profile.json", SOCAI2_SOURCE_KNOWLEDGE_ENABLED="true")
            configure.env_file(self.site / "dispatcher.env", old_env)
            site_config.import_existing(self.site)
            old = configure.load(self.site / "site.json")
            self.assertFalse("knowledge" in old["connections"])
            before = self.snapshot(self.site)
            draft = self.site.parent / "legacy-knowledge.json"
            configure.save(draft, old)
            with patch("builtins.input", side_effect=[""]):
                site_wizard.knowledge_group(self.site, draft)
            self.assertTrue(configure.load(draft) == old)
            self.assertFalse(site_update.apply_configuration(self.site, configure.load(draft)))
            self.assertTrue(self.snapshot(self.site) == before)
            desired = copy.deepcopy(old)
            desired["connections"]["knowledge"] = {"enabled": True, "profile": self.profile()}
            site_update.apply_configuration(self.site, desired)
            self.assertTrue(old_path.read_bytes() == old_bytes)
            fingerprint = hashlib.sha256(old_bytes).hexdigest()
            before = self.snapshot(self.site)
            self.assertFalse(site_config.import_existing(self.site))
            self.assertFalse(site_update.apply_configuration(self.site))
            self.assertTrue(self.snapshot(self.site) == before)
            desired = configure.load(self.site / "site.json")
            desired["connections"]["knowledge"] = {"enabled": False, "profile": None}
            site_update.apply_configuration(self.site, desired)
            saved = configure.load(self.site / "site.json")
            self.assertTrue(saved["connections"]["knowledge"]["profile"] == self.profile())
            self.assertTrue(hashlib.sha256(old_path.read_bytes()).hexdigest() == fingerprint)
            self.assertFalse(site_knowledge.ENV_KEYS[1] in site_config.read_env(self.site, "dispatcher.env"))
            self.assertTrue(site_config.collect(self.site, saved) == saved)
            _, rows = site_check_plan.plan(self.site, "knowledge")
            self.assertFalse(any(row[0] == "knowledge" for row in rows))
            wrong = copy.deepcopy(saved)
            wrong["connections"]["knowledge"]["enabled"] = True
            wrong["connections"]["knowledge"]["profile"]["vector"]["api_key_file"] = "/run/legacy/key"
            with self.assertRaisesRegex(site_config.SiteImportError, "knowledge.key_file_requires_app_config_mount"):
                site_update.apply_configuration(self.site, wrong)

    def test_host_group_preserves_pending_and_stops_before_save_on_failure(self):
        # Run the real bounded host segment with a shell command double. No Docker.
        host = (fixture.STANDALONE / "configure-site.sh").read_text()
        segment = host.split("current=knowledge-input\n", 1)[1].split("current=graph-input\n", 1)[0]
        root = self.site.parent / "host-knowledge"
        root.mkdir()
        receipt = root / "receipt"
        receipt.mkdir()
        (receipt / "knowledge-mode").write_text("enabled")
        tool = root / "deployment"
        tool.mkdir()
        (tool / "site_probe.py").write_bytes((fixture.STANDALONE / "site_probe.py").read_bytes())
        script = root / "flow.sh"
        script.write_text('''#!/bin/sh
set -eu
RECEIPT=$1; SITE=$2; TOOL_DIR=$3; DOCKER_CONTEXT=fixture; network=fixture; image=fixture; MODEL_TIMEOUT=10
wizard() { :; }
site_python() { :; }
docker() { printf '%s\\n' "$@" > "$RECEIPT/arguments"; cat > "$RECEIPT/script"; return "$PROBE_CODE"; }
''' + segment + '\nprintf saved > "$RECEIPT/saved"\n')
        import os

        for code in (0, 3, 1):
            saved = receipt / "saved"
            saved.unlink(missing_ok=True)
            result = subprocess.run(["sh", str(script), str(receipt), str(self.site), str(tool)],
                                    env={**os.environ, "PROBE_CODE": str(code)}, capture_output=True, check=False)
            self.assertTrue(result.returncode == (1 if code == 1 else 0))
            self.assertTrue(saved.exists() is (code != 1))
            if code == 3:
                self.assertTrue(b"PENDING knowledge: pending_index" in result.stdout)
                self.assertFalse(b"PASS" in result.stdout)
            arguments = (receipt / "arguments").read_text().splitlines()
            self.assertIn("--interactive", arguments)
            self.assertEqual(arguments[-5], "-")
            self.assertEqual((receipt / "script").read_bytes(), (tool / "site_probe.py").read_bytes())
            self.assertTrue(str(self.site / "config") + ":/app/config:ro" in arguments)
            self.assertTrue(arguments[-1] == "knowledge")
