"""Direct, file-only checks for unified generation and existing-site updates."""

import copy
import json
import os
import shlex
import stat
import subprocess
import sys
from pathlib import Path
from unittest import TestCase, main
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import configure
import initialize
import site_config
import site_render
import site_update
import test_site_config as fixture
import yaml


class SiteUpdateTests(TestCase):
    setUp = fixture.SiteImportTests.setUp
    snapshot = fixture.SiteImportTests.snapshot
    update_env = fixture.SiteImportTests.update_env

    def test_update_connects_each_caller_and_keeps_unmodified_settings(self):
        self.update_env("fusion.env", {"PGSSLMODE": "require"})
        self.update_env("http.env", {"SOCAI2_SOURCE_UEBA_ENABLED": "true"})
        dispatch = configure.load(self.site / "config/dispatcher.json")
        dispatch["dispatch"]["poll_interval_seconds"] = 17
        configure.save(self.site / "config/dispatcher.json", dispatch)
        site_config.import_existing(self.site)
        before = self.snapshot()
        desired = configure.load(self.site / "site.json")
        saved_credentials = copy.deepcopy(desired["credentials"])
        desired["connections"]["postgres"].update(host="pg.updated.invalid", port=25432)
        desired["connections"]["postgres"]["options"]["sslmode"] = "prefer"
        desired["connections"]["redis"].update(host="redis.updated.invalid", port=26379)
        desired["connections"]["redis"]["databases"].update(fusion=5, dispatcher=6)
        desired["connections"]["clickhouse"].update(
            host="lake.updated.invalid", port=29000
        )
        desired["connections"]["kafka"]["transport"]["KAFKA_BOOTSTRAP_SERVERS"] = (
            "kafka.updated.invalid:29092"
        )
        desired.update(http_port=28024, workbench_port=24177, max_running_tasks=3)
        desired["model"].update(
            api_base="http://model.updated.invalid/v1",
            tokenizer_url="http://model.updated.invalid/tokenize",
            served_model="fixture-updated",
            context_tokens=131072,
        )
        configure.save(self.site / "site.json", desired)
        changed = site_update.apply_configuration(self.site)
        saved = configure.load(self.site / "site.json")
        readback = site_config.collect(self.site, saved)
        self.assertTrue(readback == saved)
        self.assertTrue(saved["credentials"] == saved_credentials)
        self.assertTrue(saved["max_running_tasks"] == 3)
        self.assertTrue(
            site_config.read_env(self.site, "fusion.env")["PGSSLMODE"] == "prefer"
        )
        self.assertTrue(
            saved["connections"]["postgres"]["host"] == "pg.updated.invalid"
        )
        self.assertTrue(
            site_config.read_env(self.site, "http.env")["SOCAI2_SOURCE_UEBA_ENABLED"]
            == "true"
        )
        self.assertTrue(
            configure.load(self.site / "config/dispatcher.json")["dispatch"][
                "poll_interval_seconds"
            ]
            == 17
        )
        after = self.snapshot()
        self.assertTrue(
            all(
                after[name] == data
                for name, data in before.items()
                if name not in changed and name != "site.json"
            )
        )
        self.assertTrue(after["db-credentials.json"] == before["db-credentials.json"])
        self.assertTrue(after["tls/server.key"] == before["tls/server.key"])
        self.assertTrue(after["tls/server.crt"] == before["tls/server.crt"])
        self.assertTrue(
            stat.S_IMODE((self.site / site_update.APPLIED).stat().st_mode) == 0o600
        )
        self.assertTrue(site_update.apply_configuration(self.site) == [])
        self.assertTrue(self.snapshot() == after)
        # External targets cannot enter the Compose-owned database initializer.
        with (
            patch.object(
                initialize.subprocess,
                "run",
                side_effect=AssertionError("must not execute"),
            ),
            self.assertRaises(site_config.SiteImportError),
        ):
            initialize.initialize(self.site)
        self.assertTrue(self.snapshot() == after)

    def test_fresh_unified_site_preserves_supplied_secrets(self):
        source = configure.load(fixture.STANDALONE / "site.example.json")
        supplied = "fixture-'quoted\\password$literal\\"
        source["credentials"]["database_roles"]["writer"] = supplied
        source["credentials"]["database_roles"]["lake_reader"] = supplied
        source["credentials"]["upstream_api_key"] = supplied
        source["credentials"]["redis_password"] = supplied
        target = self.site.parent / "new-site"
        stage = self.site.parent / "new-stage"
        stage.mkdir(mode=0o700)
        with patch.multiple(
            configure,
            HERE=self.media,
            DEPLOY=fixture.REPOSITORY / "deploy",
            LOCAL=fixture.REPOSITORY / "deploy/local-investigation",
        ):
            site_update.prepare_site(source, target, stage)
        stage.rename(target)
        saved = configure.load(target / "site.json")
        self.assertTrue(saved["credentials"]["database_roles"]["writer"] == supplied)
        self.assertTrue(
            saved["credentials"]["database_roles"]["lake_reader"] == supplied
        )
        self.assertTrue(saved["credentials"]["upstream_api_key"] == supplied)
        self.assertTrue(all(saved["credentials"]["database_roles"].values()))
        self.assertTrue(
            set(saved["runtime"])
            == set(site_render.FILES) - set(site_render.SECRET_FILES)
        )
        self.assertTrue(site_config.collect(target, saved) == saved)
        self.assertTrue(site_update.apply_configuration(target) == [])
        self.assertTrue(stat.S_IMODE((target / "site.json").stat().st_mode) == 0o600)
        # Exercise the actual Compose startup quoting without starting Redis.
        compose = yaml.safe_load((fixture.STANDALONE / "compose.yaml").read_text())
        redis_config = target / "redis-config-check.conf"
        startup = compose["services"]["redis"]["command"][0].split("chown redis", 1)[0]
        startup = startup.replace("$$", "$").replace(
            "/tmp/socai2-redis.conf", shlex.quote(str(redis_config))
        )
        subprocess.run(
            ["/bin/sh", "-ec", startup],
            env={**os.environ, "REDISCLI_AUTH": supplied},
            capture_output=True,
            check=True,
        )
        directive = redis_config.read_text().splitlines()[-1]
        self.assertTrue(shlex.split(directive) == ["requirepass", supplied])
        # Compose config parses env files locally; it neither pulls nor starts images.
        legacy_env = target / "legacy-check.env"
        legacy_env.write_text("VALUE='legacy\\\\path'\n")
        compose_probe = target / "compose-check.json"
        configure.save(
            compose_probe,
            {
                "services": {
                    "probe": {
                        "image": "fixture/not-started:local",
                        "env_file": [str(legacy_env), str(target / "gateway.env")],
                    }
                }
            },
        )
        parsed = subprocess.run(
            [
                "docker",
                "compose",
                "-f",
                str(compose_probe),
                "config",
                "--format",
                "json",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertTrue(parsed.returncode == 0, "native Compose config parser failed")
        environment = json.loads(parsed.stdout)["services"]["probe"]["environment"]
        # Compose re-escapes literal dollars when serializing `config` output
        # (cmd/compose/config.go: escapeDollarSign); env parsing has already run.
        self.assertTrue(environment["OPENAI_API_KEY"] == supplied.replace("$", "$$"))
        self.assertTrue(
            environment["VALUE"]
            == site_config.read_env(target, "legacy-check.env")["VALUE"]
        )

    def test_conflicts_do_not_overwrite_existing_files(self):
        site_config.import_existing(self.site)
        site_update.apply_configuration(self.site)
        master = configure.load(self.site / "site.json")
        for conflict in ("credential", "duplicate", "drift", "control_character"):
            with self.subTest(conflict=conflict):
                desired = copy.deepcopy(master)
                http_original = (self.site / "http.env").read_bytes()
                if conflict == "credential":
                    desired["credentials"]["redis_password"] = "replacement-not-allowed"
                elif conflict == "duplicate":
                    desired["runtime"]["http.env"]["DATABASE_URL"] = (
                        "duplicate-common-field"
                    )
                elif conflict == "drift":
                    self.update_env("http.env", {"SOCAI2_PAGE_READ_ENABLED": "false"})
                else:
                    desired["runtime"]["http.env"]["FIXTURE_VALUE"] = "before\x01after"
                configure.save(self.site / "site.json", desired)
                before = self.snapshot()
                with self.assertRaises(site_config.SiteImportError):
                    site_update.apply_configuration(self.site)
                self.assertTrue(self.snapshot() == before)
                (self.site / "http.env").write_bytes(http_original)
                configure.save(self.site / "site.json", master)

    def test_earlier_u1_bootstrap_refuses_coherent_derived_drift(self):
        legacy = configure.load(self.site / "site.json")
        configure.save(self.site / "receipts/site-before-unified-config.json", legacy)
        original_u1 = site_config.collect(self.site, legacy)
        configure.save(self.site / "site.json", original_u1)
        before = self.snapshot()
        for name in (
            "http.env",
            "dispatcher.env",
            "fusion.env",
            "clickhouse-access/lake_reader.env",
            "clickhouse-access/lake_writer.env",
        ):
            self.update_env(name, {"CLICKHOUSE_HOST": "later-manual-target.invalid"})
        drifted = self.snapshot()
        with self.assertRaises(site_config.SiteImportError):
            site_update.apply_configuration(self.site)
        self.assertTrue(self.snapshot() == drifted)
        for name, contents in before.items():
            (self.site / name).write_bytes(contents)
        site_update.apply_configuration(self.site)
        self.assertTrue(site_update.apply_configuration(self.site) == [])

    def test_single_component_commands_refuse_unapplied_changes(self):
        site_config.import_existing(self.site)
        master = configure.load(self.site / "site.json")
        master["max_running_tasks"] += 1
        configure.save(self.site / "site.json", master)
        old_media = self.site.parent / "old-media"
        old_media.mkdir()
        manifest = configure.load(self.media.parent / "manifest.json")
        configure.save(old_media / "manifest.json", manifest)
        manifest["images"]["workbench"].update(
            tag="fixture/workbench:new", config_digest="fixture-workbench-new"
        )
        configure.save(self.media.parent / "manifest.json", manifest)
        before = self.snapshot()
        with patch.object(configure, "HERE", self.media), self.assertRaises(ValueError):
            configure.upgrade_workbench(self.site, old_media)
        with (
            patch.object(
                initialize.subprocess,
                "run",
                side_effect=AssertionError("must not execute"),
            ),
            self.assertRaises(site_config.SiteImportError),
        ):
            initialize.initialize(self.site)
        self.assertTrue(self.snapshot() == before)

    def test_initializer_binds_compose_to_checked_site(self):
        site_config.import_existing(self.site)
        expected = site_config.read_env(self.site, "compose.env")

        class StopBeforeExecution(Exception):
            pass

        def inspect_call(command, **kwargs):
            self.assertTrue(command[:2] == ["docker", "compose"])
            self.assertTrue(
                all(kwargs["env"][key] == value for key, value in expected.items())
            )
            raise StopBeforeExecution()

        with (
            patch.dict(
                os.environ,
                {
                    "SITE_DIR": "/unrelated-site",
                    "COMPOSE_PROJECT_NAME": "unrelated-project",
                    "IMG_INVESTIGATION_HTTP": "unrelated-image",
                },
            ),
            patch.object(initialize.subprocess, "run", side_effect=inspect_call),
            self.assertRaises(StopBeforeExecution),
        ):
            initialize.initialize(self.site)


if __name__ == "__main__":
    main()
