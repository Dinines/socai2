"""Identity graph group configuration and host flow, without a graph service."""

import contextlib
import copy
import io
import json
import os
import secrets
import stat
import subprocess
import sys
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import configure
import site_check_plan
import site_config
import site_graph
import site_render
import site_update
import site_wizard
import test_site_config as fixture


class GraphGroupTests(TestCase):
    setUp = fixture.SiteImportTests.setUp

    def environment(self):
        stack = contextlib.ExitStack()
        stack.enter_context(patch.multiple(configure, HERE=self.media,
                                           DEPLOY=fixture.REPOSITORY / "deploy",
                                           LOCAL=fixture.REPOSITORY / "deploy/local-investigation"))
        stack.enter_context(patch.object(site_wizard, "HERE", self.media))
        stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        return stack

    def source(self):
        c = configure.load(self.media / "site.example.json")
        c["credentials"]["database_roles"]["owner"] = secrets.token_urlsafe(24)
        return c

    def profile(self):
        return {"uri": "bolt://graph.fixture.invalid:7687", "username": "neo4j",
                "password": secrets.token_urlsafe(24), "database": "neo4j"}

    def snapshot(self, site):
        return {p.relative_to(site): p.read_bytes() for p in site.rglob("*") if p.is_file()}

    def test_file_and_interactive_group_save_private_profile_and_plan(self):
        with self.environment():
            profile = self.profile()
            sources = [self.source(), self.source()]
            sources[0]["connections"]["graph"] = {"enabled": True, "profile": profile}
            drafts = [self.site.parent / f"graph-draft-{i}.json" for i in range(2)]
            targets = [self.site.parent / f"graph-site-{i}" for i in range(2)]
            for path, source in zip(drafts, sources):
                configure.save(path, source)
            with patch("builtins.input", side_effect=AssertionError("file input prompted")):
                site_wizard.graph_group(targets[0], drafts[0], drafts[0])
            with patch("builtins.input", side_effect=["y", profile["uri"], "", "", profile["password"]]):
                site_wizard.graph_group(targets[1], drafts[1])
            self.assertTrue(configure.load(drafts[0])["connections"]["graph"]
                            == configure.load(drafts[1])["connections"]["graph"])
            for target, draft in zip(targets, drafts):
                with patch("builtins.input", side_effect=AssertionError("completion prompted")):
                    site_wizard.interact(target, draft=draft, file_mode=True, models_checked=True)
                saved = configure.load(target / "site.json")
                self.assertTrue(site_config.collect(target, saved) == saved)
                self.assertTrue(configure.load(target / site_graph.PROFILE) == profile)
                self.assertTrue(stat.S_IMODE((target / site_graph.PROFILE).stat().st_mode) == 0o600)
                self.assertFalse(site_graph.PROFILE in saved["runtime"] or site_graph.PROFILE in site_render.FILES)
                http = site_config.read_env(target, "http.env")
                self.assertEqual(http["SOCAI2_RESPONSE_ADVICE_POLICY_FILE"],
                                 configure.load(target / "config/dispatcher.json")["response_advice_policy_file"])
                self.assertTrue((target / "config/response-advice.toml").is_file())
                dispatch = site_config.read_env(target, "dispatcher.env")
                self.assertTrue(dispatch[site_graph.ENV_KEYS[0]] == "true")
                self.assertTrue(dispatch[site_graph.ENV_KEYS[1]] == site_graph.CONTAINER_PROFILE)
                self.assertFalse(site_graph.ENV_KEYS[1] in http)
                self.assertTrue(http["AISOC_AIRGAP_ALLOWLIST"] == dispatch["AISOC_AIRGAP_ALLOWLIST"])
                self.assertFalse("graph.fixture.invalid" in dispatch["AISOC_AIRGAP_ALLOWLIST"])
                for stage in ("configured", "graph", "services"):
                    _, rows = site_check_plan.plan(target, stage)
                    self.assertTrue(next(row for row in rows if row[0] == "graph")[1] == "dispatcher")
                receipt = self.site.parent / (target.name + "-probe")
                receipt.mkdir()
                site_graph.write_probe(saved, receipt)
                self.assertTrue(configure.load(receipt / "graph.json") == {"profile_path": "/probe/identity-graph.json"})
                self.assertTrue(configure.load(receipt / "identity-graph.json") == profile)
                self.assertTrue(stat.S_IMODE((receipt / "identity-graph.json").stat().st_mode) == 0o600)
                self.assertTrue(float((receipt / "graph-timeout").read_text())
                                == saved["runtime"][site_render.POLICY]["query_transport"]["query_timeout_seconds"])

    def test_old_unmanaged_zero_change_and_disable_keep_password_and_bytes(self):
        with self.environment():
            profile = self.profile()
            raw = json.dumps(profile, separators=(",", ":")).encode()
            path = self.site / site_graph.PROFILE
            site_update.private_write(path, raw)
            old_env = site_config.read_env(self.site, "dispatcher.env")
            old_env.update(SOCAI2_SOURCE_GRAPH_ENABLED="true", AISOC_IDENTITY_GRAPH_CONFIG_FILE="/run/legacy/graph.json")
            configure.env_file(self.site / "dispatcher.env", old_env)
            site_config.import_existing(self.site)
            old = configure.load(self.site / "site.json")
            self.assertFalse("graph" in old["connections"])
            before = self.snapshot(self.site)
            draft = self.site.parent / "old-graph-draft.json"
            configure.save(draft, old)
            with patch("builtins.input", side_effect=[""]):
                site_wizard.graph_group(self.site, draft)
            self.assertTrue(configure.load(draft) == old)
            self.assertFalse(site_update.apply_configuration(self.site, configure.load(draft)))
            self.assertTrue(self.snapshot(self.site) == before)
            desired = copy.deepcopy(old)
            desired["connections"]["graph"] = {"enabled": True, "profile": profile}
            site_update.apply_configuration(self.site, desired)
            self.assertTrue(path.read_bytes() == raw)
            managed = configure.load(self.site / "site.json")
            configure.save(draft, managed)
            prompts = []
            with patch("builtins.input", side_effect=lambda prompt: (prompts.append(prompt), "")[1]):
                site_wizard.graph_group(self.site, draft)
            self.assertTrue(configure.load(draft) == managed)
            self.assertFalse(any(profile["password"] in prompt for prompt in prompts))
            before = self.snapshot(self.site)
            self.assertFalse(site_config.import_existing(self.site))
            self.assertFalse(site_update.apply_configuration(self.site, configure.load(draft)))
            self.assertTrue(self.snapshot(self.site) == before)
            desired = copy.deepcopy(managed)
            desired["connections"]["graph"] = {"enabled": False, "profile": None}
            site_update.apply_configuration(self.site, desired)
            saved = configure.load(self.site / "site.json")
            self.assertTrue(saved["connections"]["graph"]["profile"] == profile)
            self.assertTrue(path.read_bytes() == raw)
            self.assertTrue(stat.S_IMODE(path.stat().st_mode) == 0o600)
            self.assertFalse(site_graph.ENV_KEYS[1] in site_config.read_env(self.site, "dispatcher.env"))
            self.assertTrue(site_config.collect(self.site, saved) == saved)
            _, rows = site_check_plan.plan(self.site, "graph")
            self.assertFalse(any(row[0] == "graph" for row in rows))

    def test_host_failure_stops_before_save_and_cleans_temporary_secret(self):
        host = (fixture.STANDALONE / "configure-site.sh").read_text()
        self.assertTrue(host.index("current=knowledge-input") < host.index("current=graph-input")
                        < host.index("current=remaining-configuration"))
        segment = host.split("current=graph-input\n", 1)[1].split("current=remaining-configuration\n", 1)[0]
        finish = "finish() {" + host.split("finish() {", 1)[1].split("trap finish EXIT", 1)[0]
        root = self.site.parent / "host-graph"
        root.mkdir()
        receipt = root / "receipt"
        receipt.mkdir()
        (receipt / "graph-mode").write_text("enabled")
        (receipt / "graph-timeout").write_text("7.5")
        tool = root / "deployment"
        tool.mkdir()
        (tool / "site_probe.py").write_bytes((fixture.STANDALONE / "site_probe.py").read_bytes())
        script = root / "flow.sh"
        script.write_text('''#!/bin/sh
set -eu
RECEIPT=$1; SITE=$2; TOOL_DIR=$3; DOCKER_CONTEXT=fixture; network=fixture; image=fixture; current=graph-input
wizard() { :; }
site_python() { :; }
docker() { printf '%s\\n' "$@" > "$RECEIPT/arguments"; cat > "$RECEIPT/script"; return "$PROBE_CODE"; }
''' + finish + '\ntrap finish EXIT\n' + segment + '\nprintf saved > "$RECEIPT/saved"\n')
        for code in (0, 1):
            (receipt / "identity-graph.json").write_text("temporary secret")
            (receipt / "graph.json").write_text("temporary descriptor")
            saved = receipt / "saved"
            saved.unlink(missing_ok=True)
            result = subprocess.run(["sh", str(script), str(receipt), str(self.site), str(tool)],
                                    env={**os.environ, "PROBE_CODE": str(code)}, capture_output=True, check=False)
            self.assertTrue(result.returncode == code)
            self.assertTrue(saved.exists() is (code == 0))
            self.assertFalse((receipt / "identity-graph.json").exists() or (receipt / "graph.json").exists())
            self.assertFalse(b"temporary secret" in result.stdout + result.stderr)
            arguments = (receipt / "arguments").read_text().splitlines()
            self.assertIn("--interactive", arguments)
            self.assertEqual(arguments[-5], "-")
            self.assertEqual((receipt / "script").read_bytes(), (tool / "site_probe.py").read_bytes())
            self.assertTrue(str(receipt) + ":/probe:ro" in arguments)
            self.assertTrue(arguments[-4:] == ["graph-group", "7.5", "/probe/graph.json", "graph"])
