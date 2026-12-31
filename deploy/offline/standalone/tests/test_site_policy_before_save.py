"""Final candidate policy checks before saving; no services or real model calls."""

import ast
import contextlib
import copy
import io
import json
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import configure
import package_images
import site_config
import site_render
import site_update
import site_wizard
import test_site_config as fixture


class PolicyBeforeSaveTests(TestCase):
    setUp = fixture.SiteImportTests.setUp

    def environment(self):
        stack = contextlib.ExitStack()
        stack.enter_context(patch.multiple(configure, HERE=self.media,
                                           DEPLOY=fixture.REPOSITORY / "deploy",
                                           LOCAL=fixture.REPOSITORY / "deploy/local-investigation"))
        stack.enter_context(patch.object(site_wizard, "HERE", self.media))
        stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        return stack

    def snapshot(self, site):
        return {p.relative_to(site).as_posix(): p.read_bytes() for p in site.rglob("*") if p.is_file()}

    def answer(self, timeout):
        def respond(prompt):
            if prompt.startswith("调整原调查策略"):
                return "y"
            if prompt.startswith("single_model_timeout_seconds"):
                return str(timeout)
            return ""
        return respond

    def test_valid_remaining_budget_saves_and_reads_back(self):
        with self.environment():
            site_config.import_existing(self.site)
            saved = configure.load(self.site / "site.json")
            previous = saved["runtime"][site_render.POLICY]["single_model_timeout_seconds"]
            expected = max(1, previous - 1)
            self.assertTrue(expected != previous)
            draft = self.site.parent / "valid-final-input.json"
            configure.save(draft, saved)
            with patch("builtins.input", side_effect=self.answer(expected)):
                site_wizard.interact(self.site, draft=draft, models_checked=True)
            applied = configure.load(self.site / site_config.APPLIED)
            self.assertTrue(applied["runtime"][site_render.POLICY]["single_model_timeout_seconds"] == expected)
            self.assertTrue(site_config.collect(self.site, applied) == applied)
            self.assertTrue(applied["credentials"] == saved["credentials"])
            self.assertFalse(site_update.apply_configuration(self.site))

    def test_ascend_new_site_renders_service_window_and_distinct_budgets(self):
        source = configure.load(fixture.STANDALONE / "site-ascend.example.json")
        source["credentials"]["database_roles"]["owner"] = "fixture-only"
        source["connections"]["kafka"]["public_listener"]["advertised_host"] = "broker.fixture.invalid"
        source["model"].update(api_base="http://model.fixture.invalid/v1",
                               tokenizer_url="http://model.fixture.invalid/tokenize")
        target, stage = self.site.parent / "ascend-site", self.site.parent / "ascend-stage"
        stage.mkdir(mode=0o700)
        with self.environment():
            site_update.prepare_site(source, target, stage)
            stage.rename(target)
            saved = configure.load(target / "site.json")
            self.assertEqual(saved["model"]["served_model"], "qwen3.5-35b-a3b")
            self.assertEqual(saved["max_running_tasks"], 1)
            actual = tomllib.loads((target / site_render.POLICY).read_text())
            self.assertEqual(actual["model"]["context_tokens"], 262144)
            self.assertEqual(actual["model"]["tokenizer"]["served_model"], saved["model"]["served_model"])
            self.assertEqual(actual["model"]["output_tokens"]["C6"], 16384)
            self.assertEqual(actual["model"]["final_reserved_input_tokens"], 48128)
            self.assertEqual(actual["case"]["max_tool_calls"], 6)
            self.assertEqual(actual["alert_basic"]["max_total_tokens"], 131072)
            self.assertTrue(site_config.collect(target, saved) == saved)
            self.assertFalse(site_update.apply_configuration(target))

    def test_ascend_window_upgrade_keeps_existing_output_limits(self):
        template = configure.load(fixture.STANDALONE / "site-ascend.example.json")
        window = template["model"]["context_tokens"]
        self.assertEqual(window, 262144)
        with self.environment():
            site_config.import_existing(self.site)
            for capacity in (32768, window):
                config = configure.load(self.site / "site.json")
                model = config["runtime"][site_render.POLICY]["model"]
                if capacity == 32768:
                    model["final_reserved_input_tokens"] = 16384
                    model["output_tokens"]["C6"] = 15360
                    model["tokenizer"]["safety_tokens"] = 1024
                config["model"]["context_tokens"] = capacity
                changed = site_update.apply_configuration(self.site, desired=config)
                self.assertIn(site_render.POLICY, changed)
                policy = tomllib.loads((self.site / site_render.POLICY).read_text())
                self.assertEqual(policy["model"]["context_tokens"], capacity)
                self.assertEqual(policy["model"]["final_reserved_input_tokens"], 16384)
                self.assertEqual(policy["model"]["output_tokens"]["C6"], 15360)
                applied = configure.load(self.site / site_config.APPLIED)
                self.assertTrue(site_config.collect(self.site, applied) == applied)
                self.assertFalse(site_update.apply_configuration(self.site))

    def test_invalid_remaining_and_file_candidates_do_not_install(self):
        with self.environment():
            site_config.import_existing(self.site)
            saved = configure.load(self.site / "site.json")
            before = self.snapshot(self.site)
            draft = self.site.parent / "invalid-final-input.json"
            configure.save(draft, saved)
            with patch("builtins.input", side_effect=self.answer(0)), \
                    self.assertRaisesRegex(site_config.SiteImportError, "policy.native_validation_failed"):
                site_wizard.interact(self.site, draft=draft, models_checked=True)
            self.assertTrue(self.snapshot(self.site) == before)
            invalid = copy.deepcopy(saved)
            invalid["runtime"][site_render.POLICY]["single_model_timeout_seconds"] = 0
            configure.save(draft, invalid)
            with patch("builtins.input", side_effect=AssertionError("file mode prompted")), \
                    self.assertRaisesRegex(site_config.SiteImportError, "policy.native_validation_failed"):
                site_wizard.interact(self.site, draft=draft, file_mode=True, models_checked=True)
            self.assertTrue(self.snapshot(self.site) == before)
            fresh = configure.load(self.media / "site.example.json")
            fresh["credentials"]["database_roles"]["owner"] = saved["credentials"]["database_roles"]["owner"]
            configure.save(draft, fresh)
            target = self.site.parent / "new-policy-site"
            with patch("builtins.input", side_effect=self.answer(0)), \
                    self.assertRaisesRegex(site_config.SiteImportError, "policy.native_validation_failed"):
                site_wizard.interact(target, draft=draft, models_checked=True)
            self.assertFalse(target.exists())
            # --apply reads an operator-edited master. Only generated files/APPLIED
            # can remain unchanged; the tool did not make the preceding master edit.
            configure.save(self.site / "site.json", invalid)
            edited = self.snapshot(self.site)
            with self.assertRaisesRegex(site_config.SiteImportError, "policy.native_validation_failed"):
                site_update.apply_configuration(self.site)
            self.assertTrue(self.snapshot(self.site) == edited)
            self.assertTrue(all(edited[name] == content for name, content in before.items() if name != "site.json"))

    def test_fixed_revision_packages_and_loads_native_validator_without_fallback(self):
        # A temporary local Git fixture exercises the real archive call. Only the
        # Docker/OpenAPI boundary is replaced; no daemon or image build is involved.
        root = self.site.parent / "policy-package"
        repository, stage, workspace = (root / name for name in ("source", "media", "work"))
        for directory in (repository, stage, workspace):
            directory.mkdir(parents=True)
        tree = ast.parse(Path(package_images.__file__).read_text())
        function = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "add_installation")
        assignment = next(node for node in function.body if isinstance(node, ast.Assign)
                          and any(isinstance(target, ast.Name) and target.id == "sources" for target in node.targets))
        sources = ast.literal_eval(assignment.value)
        native_names = ("runtime_policy.py", "alert-input-v1.json", "incident-input-v1.json", "case-input-v1.json")
        native_dir = Path("services/api/app/socai2")
        self.assertTrue(all(str(native_dir / name) in sources for name in native_names))
        for entry in sources:
            for source in fixture.REPOSITORY.glob(entry.removeprefix(":(glob)")):
                if source.is_file():
                    target = repository / source.relative_to(fixture.REPOSITORY)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source, target)
        real_run = subprocess.run
        for args in (("init", "-q"), ("add", "."),
                     ("-c", "user.name=Local fixture", "-c", "user.email=fixture@example.invalid", "-c", "commit.gpgsign=false", "commit", "-qm", "fixture")):
            real_run(["git", "-C", str(repository), *args], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        revision = real_run(["git", "-C", str(repository), "rev-parse", "HEAD"], check=True,
                            capture_output=True, text=True).stdout.strip()
        originals = {name: (repository / native_dir / name).read_bytes() for name in native_names}
        (repository / native_dir / "runtime_policy.py").write_text("raise RuntimeError('uncommitted fixture')\n")
        archive_calls = []

        def run(command, **kwargs):
            if command[0] == "docker":
                kwargs["stdout"].write(json.dumps({"paths": {"/api/v1/socai2/cases": {}}}).encode())
                return subprocess.CompletedProcess(command, 0)
            archive_calls.append(command)
            return real_run(command, **kwargs)

        with patch.object(package_images.subprocess, "run", side_effect=run):
            package_images.add_installation(stage, str(repository), revision, "linux/amd64", "fixture/http:local", workspace)
        self.assertTrue(len(archive_calls) == 1 and revision in archive_calls[0])
        installed = stage / "deployment/source" / native_dir
        self.assertTrue(all((installed / name).read_bytes() == content for name, content in originals.items()))
        manifest_paths = package_images.install_files(stage)
        self.assertTrue(all(str(Path("deployment/source") / native_dir / name) in manifest_paths for name in native_names))
        with self.environment():
            site_config.import_existing(self.site)
            with patch.object(configure, "DEPLOY", stage / "deployment/source/deploy"):
                site_update.validate_candidate_policy(self.site)
                (installed / "case-input-v1.json").unlink()
                with self.assertRaisesRegex(site_config.SiteImportError, "policy.native_source_unavailable"):
                    site_update.validate_candidate_policy(self.site)
