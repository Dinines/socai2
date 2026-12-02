"""Model group inputs and native-validator checks; no external services."""

import contextlib
import copy
import importlib.util
import io
import os
import secrets
import sys
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import tomllib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import configure
import site_check_plan
import site_config
import site_models
import site_probe
import site_update
import site_wizard
import test_site_config as fixture


class ModelGroupTests(TestCase):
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
        c["credentials"]["gateway_master_key"] = secrets.token_urlsafe(24)
        return c

    def snapshot(self, site):
        return {path.relative_to(site): path.read_bytes() for path in site.rglob("*") if path.is_file()}

    def test_file_and_interactive_group_save_one_model_and_policy(self):
        c = self.source()
        c["connections"]["llm_gateway"]["OPENAI_MODEL"] = "aisoc-summary"
        c["model"].update(api_base="http://provider.fixture.invalid/v1", served_model="fixture-model",
                          tokenizer_url="http://provider.fixture.invalid/tokenize")
        drafts = [self.site.parent / name for name in ("model-file.json", "model-interactive.json")]
        targets = [self.site.parent / name for name in ("model-file-site", "model-interactive-site")]
        for path in drafts:
            configure.save(path, c)
        prompts = []

        def answer(prompt):
            prompts.append(prompt)
            if prompt.startswith("api_base"):
                return c["model"]["api_base"]
            if prompt.startswith("served_model"):
                return c["model"]["served_model"]
            if prompt.startswith("同模型 tokenizer URL"):
                return c["model"]["tokenizer_url"]
            return ""

        with self.environment():
            with patch("builtins.input", side_effect=AssertionError("file input prompted")):
                site_wizard.model_group(targets[0], drafts[0], drafts[0])
            with patch("builtins.input", side_effect=answer):
                site_wizard.model_group(targets[1], drafts[1])
            self.assertTrue(not any("PostgreSQL" in p or "Redis" in p or "Kafka" in p for p in prompts))
            self.assertTrue(site_models.probe_document(configure.load(drafts[0]))
                            == site_models.probe_document(configure.load(drafts[1])))
            for target, draft in zip(targets, drafts):
                with patch("builtins.input", side_effect=AssertionError("completion prompted")):
                    site_wizard.interact(target, draft=draft, file_mode=True, models_checked=True)
                saved = configure.load(target / "site.json")
                self.assertTrue(site_config.collect(target, saved) == saved)
                self.assertTrue(saved["credentials"]["gateway_master_key"] == c["credentials"]["gateway_master_key"])
                policy = tomllib.loads((target / "config/investigation-policy.toml").read_text())["model"]
                self.assertTrue(policy == site_models.probe_document(saved)["model"])
                self.assertTrue(policy["alias"] == "aisoc-summary")
                gateway = site_config.read_env(target, "gateway.env")
                self.assertTrue(gateway["AISOC_LLM_MODEL_FAST"] == gateway["AISOC_LLM_MODEL_DEEP"]
                                == "openai/fixture-model")
                for caller in ("http.env", "dispatcher.env"):
                    self.assertTrue(site_config.read_env(target, caller)["OPENAI_MODEL"] == "aisoc-summary")

    def test_native_policy_and_read_only_group_probe(self):
        c = self.source()
        native_path = fixture.REPOSITORY / "services/api/app/socai2/runtime_policy.py"
        spec = importlib.util.spec_from_file_location("native_model_policy_for_site_test", native_path)
        native = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {spec.name: native}):
            spec.loader.exec_module(native)
        with self.environment():
            site_models.prepare_config(c, fresh=True)
            bad_alias = copy.deepcopy(c)
            bad_alias["connections"]["llm_gateway"]["OPENAI_MODEL"] = "not-in-release"
            with self.assertRaisesRegex(site_config.SiteImportError, "model.unregistered_bundled_alias"):
                site_models.prepare_config(bad_alias, fresh=False)
            document = site_models.probe_document(c)
            probe = self.site.parent / "model-probe.json"
            configure.save(probe, document)
            calls = []

            def http(url, timeout, *, key=None, payload=None):
                calls.append((url, timeout, payload))
                if payload is not None:
                    return {"count": 1, "max_model_len": c["model"]["context_tokens"]}
                name = (c["model"]["served_model"] if url.startswith(c["model"]["api_base"])
                        else c["connections"]["llm_gateway"]["OPENAI_MODEL"])
                return {"data": [{"id": name}]}

            with patch.dict(sys.modules, {"app.socai2.runtime_policy": native}), \
                    patch.dict(os.environ, {}, clear=True), patch.object(site_probe, "http_json", side_effect=http):
                site_probe.run("model-group", 10, str(probe), "configured")
                self.assertTrue(len(calls) == 3)
                self.assertTrue([row[2] is None for row in calls] == [True, False, True])
                calls.clear()
                site_probe.run("model-group", 10, str(probe), "pending-gateway")
                self.assertTrue(len(calls) == 2)
                calls.clear()
                document["model"]["context_tokens"] = 32768
                configure.save(probe, document)
                with self.assertRaisesRegex(ValueError, "model_policy_final_reservation_invalid"):
                    site_probe.run("model-group", 10, str(probe), "configured")
                self.assertFalse(calls)

    def test_existing_same_endpoint_and_legacy_zero_change(self):
        with self.environment():
            site_config.import_existing(self.site)
            old = configure.load(self.site / "site.json")
            self.assertFalse("mode" in old["connections"]["llm_gateway"])
            old["connections"]["llm_gateway"]["OPENAI_MODEL"] = "legacy-custom-alias"
            site_update.apply_configuration(self.site, old)
            old = configure.load(self.site / "site.json")
            before = self.snapshot(self.site)
            draft = self.site.parent / "old-model-draft.json"
            configure.save(draft, old)
            with patch("builtins.input", return_value=""):
                site_wizard.model_group(self.site, draft)
            self.assertTrue(configure.load(draft) == old)
            self.assertFalse(site_update.apply_configuration(self.site, configure.load(draft)))
            self.assertTrue(self.snapshot(self.site) == before)
            desired = copy.deepcopy(old)
            desired["connections"]["llm_gateway"]["mode"] = "existing"
            desired["connections"]["llm_gateway"]["OPENAI_MODEL"] = "external-alias"
            site_models.prepare_config(desired, fresh=False)
            site_update.apply_configuration(self.site, desired)
            saved = configure.load(self.site / "site.json")
            self.assertTrue(saved["credentials"] == old["credentials"])
            self.assertTrue(site_config.collect(self.site, saved) == saved)
            _, rows = site_check_plan.plan(self.site, "model")
            self.assertTrue(next(row for row in rows if row[0] == "gateway")[2] == "-")
            fresh = self.source()
            fresh["connections"]["llm_gateway"]["mode"] = "existing"
            fresh["credentials"]["gateway_master_key"] = None
            site_models.prepare_config(fresh, fresh=True)
            self.assertTrue(fresh["credentials"]["gateway_master_key"] == "no-upstream-auth")
