"""Direct configuration/readback checks; no daemon, database or model calls."""

import contextlib
import io
import json
import shutil
import sys
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import tomllib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import configure
import site_check_plan
import site_config
import site_ownership
import site_update
import site_wizard
import test_site_config as fixture


class WizardTests(TestCase):
    setUp = fixture.SiteImportTests.setUp

    def run_interaction(self, target, answers):
        shutil.copyfile(fixture.STANDALONE / "site.example.json", self.media / "site.example.json")
        supplied = iter(answers)
        def answer(prompt):
            return "" if prompt.startswith(("启用调查知识查询", "启用调查身份图查询")) else next(supplied)
        with (
            patch.multiple(configure, HERE=self.media, DEPLOY=fixture.REPOSITORY / "deploy", LOCAL=fixture.REPOSITORY / "deploy/local-investigation"),
            patch.object(site_wizard, "HERE", self.media),
            patch("builtins.input", side_effect=answer),
            contextlib.redirect_stdout(io.StringIO()) as console,
        ):
            site_wizard.interact(target)
        return console.getvalue()

    def test_fresh_alias_update_and_existing_password_preservation(self):
        target = self.site.parent / "wizard-site"
        # PG password, default CH, explicit Kafka host, then default gateway mode.
        self.run_interaction(target, ["", "n", "fixture-pg-password", "", "", "",
                                      "broker.fixture.invalid", "n", "n", ""] + [
            "http://model.invalid/v1", "fixture-model", "n", "y", "", "aisoc-summary", "", "", "",
            "http://model.invalid/tokenize", "", "n", "n",
        ])
        saved = configure.load(target / "site.json")
        policy = tomllib.loads((target / "config/investigation-policy.toml").read_text())
        self.assertTrue(policy["model"]["alias"] == "aisoc-summary")
        self.assertTrue(site_config.read_env(target, "dispatcher.env")["OPENAI_MODEL"] == "aisoc-summary")
        self.assertTrue(site_config.collect(target, saved) == saved)
        snapshot = {p.relative_to(target): p.read_bytes() for p in target.rglob("*") if p.is_file()}
        console = self.run_interaction(target, ["n", "", "", "", "n", "n", "",
                                                "", "", "n", "", "", "n", "n"])
        self.assertTrue(snapshot == {p.relative_to(target): p.read_bytes() for p in target.rglob("*") if p.is_file()})
        self.assertTrue(all(password not in console for password in saved["credentials"]["database_roles"].values()))
        self.run_interaction(target, ["n", "", "", "", "n", "n", ""] + [
            "", "", "y", "", "aisoc-report", "", "", "", "", "", "n", "n",
        ])
        updated = configure.load(target / "site.json")
        self.assertTrue(updated["credentials"] == saved["credentials"])
        policy = tomllib.loads((target / "config/investigation-policy.toml").read_text())
        self.assertTrue(policy["model"]["alias"] == "aisoc-report")
        with patch.multiple(configure, HERE=self.media, DEPLOY=fixture.REPOSITORY / "deploy"):
            _, rows = site_check_plan.plan(target, "configured")
        self.assertTrue(next(row for row in rows if row[0] == "pg-http")[2:4] == ("postgres", "yes"))
        self.assertTrue(next(row for row in rows if row[0] == "provider")[2] == "-")

    def test_required_password_float_and_registered_alias_boundary(self):
        prompts = []
        answers = iter(("", "fixture-required-secret"))
        with patch("builtins.input", side_effect=lambda text: (prompts.append(text), next(answers))[1]), contextlib.redirect_stdout(io.StringIO()):
            value = site_wizard.ask("外部 PG writer 密码", required=True, secret=True)
        self.assertTrue(value == "fixture-required-secret")
        self.assertTrue(all("必填" in prompt and "自动生成" not in prompt for prompt in prompts))
        with patch("builtins.input", return_value="1.5"):
            self.assertTrue(site_wizard.ask("timeout", 2.5) == 1.5)
        c = configure.load(fixture.STANDALONE / "site.example.json")
        c["connections"]["llm_gateway"]["OPENAI_MODEL"] = "not-registered"
        with (
            patch.object(site_wizard, "HERE", fixture.STANDALONE),
            patch.object(configure, "DEPLOY", fixture.REPOSITORY / "deploy"),
            patch("builtins.input", side_effect=["", "", "", "n", "", ""]),
            contextlib.redirect_stdout(io.StringIO()),
            self.assertRaises(site_config.SiteImportError),
        ):
            site_wizard.models(c, existing=True)

    def test_mixed_storage_keeps_full_install_and_incomplete_boundaries(self):
        target = self.site.parent / "mixed-site"
        self.run_interaction(target, ["", "n", "fixture-pg-password", "", "", "",
                                      "broker.fixture.invalid", "n", "n", "",
                                      "http://model.invalid/v1", "fixture-model", "n", "n",
                                      "http://model.invalid/tokenize", "", "n", "n"])
        with patch.multiple(configure, HERE=self.media, DEPLOY=fixture.REPOSITORY / "deploy"):
            for stage in ("configured", "storage", "services"):
                _, rows = site_check_plan.plan(target, stage)
                self.assertEqual(next(row for row in rows if row[0] == "kafka")[2:4], ("kafka", "yes"))
            c = configure.load(target / "site.json")
            c["connections"]["postgres"]["host"] = "postgres.external.invalid"
            c["connections"]["postgres"]["mode"] = "existing"
            site_update.apply_configuration(target, c)
            for stage, required in (("configured", "yes"), ("storage", "no"), ("services", "no")):
                _, rows = site_check_plan.plan(target, stage)
                self.assertEqual(next(row for row in rows if row[0] == "pg-http")[2], "-")
                self.assertEqual(next(row for row in rows if row[0] == "kafka")[2:4], ("kafka", required))
            marker = target / "receipts/initialization-start.json"
            marker.write_text('{"project":"fixture"}\n')
            snapshot = {p.relative_to(target): p.read_bytes() for p in target.rglob("*") if p.is_file()}
            for stage in ("configured", "storage", "services"):
                with self.assertRaisesRegex(site_config.SiteImportError, "check.initialization_incomplete"):
                    site_check_plan.plan(target, stage)
            self.assertEqual(snapshot, {p.relative_to(target): p.read_bytes() for p in target.rglob("*") if p.is_file()})
            _, rows = site_check_plan.plan(target, "model")
            self.assertFalse(any(row[0] == "kafka" for row in rows))

    def test_project_collision_and_saved_site_origin(self):
        receipt = self.site.parent / "origin"
        receipt.mkdir()
        project = configure.load(self.site / "site.json")["project"]
        (receipt / "containers.jsonl").write_text("")
        (receipt / "networks.jsonl").write_text("")
        (receipt / "volumes.jsonl").write_text(json.dumps({"Name": project + "_other_pg-data", "Labels": "com.docker.compose.project=" + project + "_other"}) + "\n")
        site_ownership.verify(self.site, self.site, receipt, fresh=True)
        (receipt / "volumes.jsonl").write_text(json.dumps({"Name": project + "_pg-data", "Labels": ""}) + "\n")
        with self.assertRaises(site_config.SiteImportError):
            site_ownership.verify(self.site, self.site, receipt, fresh=True)
        with self.assertRaises(site_config.SiteImportError):
            site_ownership.verify(self.site, self.site, receipt, fresh=False)
        marker = self.site / "receipts/site-ownership.json"
        marker.write_text(json.dumps({"project": project, "site": str(self.site)}))
        site_ownership.verify(self.site, self.site, receipt, fresh=False)
        (receipt / "containers.jsonl").write_text(json.dumps({
            "Id": "a" * 64,
            "Config": {"Labels": {"com.docker.compose.project": project, "org.socai2.site-directory": "/another-site"}},
            "Mounts": [],
        }) + "\n")
        with self.assertRaises(site_config.SiteImportError):
            site_ownership.verify(self.site, self.site, receipt, fresh=False)
