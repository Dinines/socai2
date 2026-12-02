"""Two bundled components use existing file helpers without touching external stores."""

import platform
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import configure
import initialize_files
import site_check_plan
import site_config
import site_update
import test_initialize_kafka_component as kafka_fixture
import test_initialize_postgres_component as pg_fixture


class MixedComponentTests(unittest.TestCase):
    receipt = pg_fixture.PostgresComponentTests.receipt
    result = staticmethod(pg_fixture.PostgresComponentTests.result)
    topic_readback = kafka_fixture.KafkaComponentTests.topic_readback

    def setUp(self):
        pg_fixture.PostgresComponentTests.setUp(self)
        guard = patch("subprocess.run", side_effect=AssertionError("file-only test called a client"))
        guard.start()
        self.addCleanup(guard.stop)

    def fresh_site(self, name, bundled, *, external_host=False):
        source = configure.load(pg_fixture.STANDALONE / "site.example.json")
        source["project"] = "fixture-mixed-components"
        source["tenant_id"] = "00000000-0000-4000-8000-000000000001"
        source["actor_id"] = "00000000-0000-4000-8000-000000000002"
        source["credentials"]["database_roles"].update(owner="fixture-pg-password", lake_admin="fixture-lake-password")
        for name_of_component in ("postgres", "clickhouse", "kafka"):
            source["connections"][name_of_component]["mode"] = "bundled" if name_of_component in bundled else "existing"
        kafka = source["connections"]["kafka"]
        if "kafka" in bundled:
            kafka["public_listener"]["advertised_host"] = "broker.fixture.invalid"
        else:
            kafka.pop("public_listener")
        if external_host:
            source["connections"]["clickhouse"]["host"] = "external-lake.fixture.invalid"
        site = self.root / name
        site.mkdir(mode=0o700)
        site_update.prepare_site(source, site, site)
        return site

    def helper(self, component, action, site, receipt):
        args = ["initialize_files.py", action, "--site", str(site), "--receipt", str(receipt),
                "--runtime-config", str(self.media / "initialization-runtime.env"), "--component", component]
        with patch.object(sys, "argv", args), patch.object(platform, "system", return_value="Linux"), \
                patch.object(platform, "machine", return_value="x86_64"):
            initialize_files.main()

    @staticmethod
    def snapshot(site):
        return {path.relative_to(site): path.read_bytes() for path in site.rglob("*") if path.is_file()}

    def assert_preserved(self, site, before):
        self.assertTrue(all((site / name).is_file() and (site / name).read_bytes() == body
                            for name, body in before.items()))

    def test_postgres_then_kafka_reads_back_and_preserves_prior_files(self):
        site = self.fresh_site("sequential", {"postgres", "kafka"}, external_host=True)
        original = self.snapshot(site)
        config, initial_rows = site_check_plan.plan(site, "configured")
        initial = {row[0]: row for row in initial_rows}
        self.assertEqual(initial["pg-http"][2:4], ("postgres", "yes"))
        self.assertEqual(initial["kafka"][2:4], ("kafka", "yes"))
        pg_receipt = self.receipt(site, "postgres-check")
        self.helper("postgres", "prepare", site, pg_receipt)
        self.result(pg_receipt, "check-pg-empty", "0")
        self.result(pg_receipt, "postgres-container", "a" * 64)
        self.result(pg_receipt, "postgres-identity", config["project"] + "/postgres")
        self.helper("postgres", "begin", site, pg_receipt)
        self.result(pg_receipt, "verify-pg-databases", "t")
        self.result(pg_receipt, "verify-investigation", "verified_socai2_v1_2_reader")
        self.helper("postgres", "finish", site, pg_receipt)
        self.assertEqual(site_update.postgres_initialization_state(site, config), "complete")
        self.assertEqual(initialize_files.native_installer().load_profile(site / "database-install.toml")["database"], config["database"])
        self.assert_preserved(site, original)
        _, intermediate_rows = site_check_plan.plan(site, "configured")
        intermediate = {row[0]: row for row in intermediate_rows}
        self.assertEqual(intermediate["pg-http"][2:4], ("postgres", "no"))
        self.assertEqual(intermediate["kafka"][2:4], ("kafka", "yes"))
        after_pg = self.snapshot(site)
        kafka_receipt = self.receipt(site, "kafka-check")
        self.helper("kafka", "prepare", site, kafka_receipt)
        self.result(kafka_receipt, "check-topics-empty", "")
        self.helper("kafka", "begin", site, kafka_receipt)
        self.topic_readback(kafka_receipt)
        self.helper("kafka", "finish", site, kafka_receipt)
        self.assertEqual(site_update.kafka_initialization_state(site, config), "complete")
        self.assertEqual(configure.load(site / site_update.KAFKA_COMPLETE),
                         site_update.kafka_initialization_target(site, config))
        self.assert_preserved(site, after_pg)
        self.assertTrue(site_config.collect(site, configure.load(site / "site.json")) == config)
        _, final_rows = site_check_plan.plan(site, "configured")
        final = {row[0]: row for row in final_rows}
        for name, initial_row in initial.items():
            if name in ("pg-http", "pg-ueba", "kafka"):
                self.assertEqual(final[name][3], "no")
            else:
                self.assertEqual(final[name], initial_row)
        self.assertEqual(final["lake-reader"][2], "-")
        self.assertFalse((site / site_update.CLICKHOUSE_START).exists())
        self.assertFalse((site / site_update.CLICKHOUSE_COMPLETE).exists())
        self.assertFalse((site / "receipts/initialization-start.json").exists())
        self.assertFalse((site / "receipts/initialized.json").exists())
        with self.assertRaises(site_config.SiteImportError):
            site_update.require_bundled_initialization(site)

    def test_pair_selection_and_other_component_receipts_cannot_bypass_guards(self):
        sites = {}
        components = {"postgres", "clickhouse", "kafka"}
        for external in ("postgres", "clickhouse", "kafka"):
            bundled = components - {external}
            site = self.fresh_site("external-" + external, bundled)
            sites[external] = site
            for selected in sorted(bundled):
                saved = site_update.require_bundled_initialization(site, component=selected)
                self.assertEqual(saved["connections"][selected]["mode"], "bundled")
            # Existing is still external even while its address equals the default.
            with self.assertRaises(site_config.SiteImportError):
                site_update.require_bundled_initialization(site, component=external)
            with self.assertRaises(site_config.SiteImportError):
                site_update.require_bundled_initialization(site)
        full = self.fresh_site("all-bundled", components)
        site_update.require_bundled_initialization(full)
        for selected in sorted(components):
            with self.assertRaisesRegex(site_config.SiteImportError, "initialization.component_requires_mixed_site"):
                site_update.require_bundled_initialization(full, component=selected)
        site = sites["clickhouse"]
        config = configure.load(site / "site.json")
        target = site_update.postgres_initialization_target(site, config)
        configure.save(site / site_update.POSTGRES_START, target)
        with self.assertRaisesRegex(site_config.SiteImportError, "initialization.postgres_component_exists"):
            site_update.require_bundled_initialization(site, component="kafka")
        configure.save(site / site_update.POSTGRES_COMPLETE, target)
        site_update.require_bundled_initialization(site, component="kafka")
        configure.save(site / site_update.POSTGRES_COMPLETE, dict(target, database="different_fixture_db"))
        with self.assertRaisesRegex(site_config.SiteImportError, "initialization.postgres_target_changed"):
            site_update.require_bundled_initialization(site, component="kafka")
        configure.save(site / site_update.POSTGRES_COMPLETE, target)
        (site / site_update.POSTGRES_START).unlink()
        with self.assertRaisesRegex(site_config.SiteImportError, "initialization.postgres_start_missing"):
            site_update.require_bundled_initialization(site, component="kafka")
        # A matching receipt must not turn a currently external component into bundled.
        external_pg = sites["postgres"]
        target = site_update.postgres_initialization_target(external_pg, configure.load(external_pg / "site.json"))
        configure.save(external_pg / site_update.POSTGRES_START, target)
        configure.save(external_pg / site_update.POSTGRES_COMPLETE, target)
        with self.assertRaisesRegex(site_config.SiteImportError, "initialization.postgres_component_exists"):
            site_update.require_bundled_initialization(external_pg, component="kafka")


if __name__ == "__main__":
    unittest.main()
