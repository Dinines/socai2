"""Direct compatibility checks; all runtime records below are controlled fixtures."""

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPOSITORY = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPOSITORY / "deploy/offline/standalone"))
sys.path.insert(0, str(REPOSITORY / "services/api"))

import initialize_files
from app.db import lake_migrations, lake_schema
from site_config import SiteImportError

spec = importlib.util.spec_from_file_location(
    "native_installer", REPOSITORY / "deploy/database/install_reader.py"
)
native_installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(native_installer)


class InitializationFilesTests(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.site = Path(self.scratch.name)
        self.receipt = self.site / "receipts/check"
        (self.receipt / "sql").mkdir(parents=True)
        self.modules = patch.object(
            initialize_files,
            "native_modules",
            return_value=(native_installer, lake_schema, lake_migrations),
        )
        self.modules.start()
        self.addCleanup(self.modules.stop)
        guard = patch("subprocess.run", side_effect=AssertionError("file-only check"))
        guard.start()
        self.addCleanup(guard.stop)

    def result(self, name, content):
        (self.receipt / (name + ".status")).write_text("0\n")
        (self.receipt / (name + ".out")).write_text(content)

    def test_profile_loads_in_original_installer_and_refuses_overwrite(self):
        config = {
            "project": "fixture-project",
            "database": "fixture_db",
            "roles": {
                "owner": "fixture_owner",
                "reader": "fixture_reader",
                "writer": "fixture_writer",
            },
        }
        runtime = {
            "DOCKER_CONTEXT": "default",
            "INSTALL_TIMEOUT_SECONDS": "180",
            "LOCK_TIMEOUT_SECONDS": "3",
            "STATEMENT_TIMEOUT_SECONDS": "60",
        }
        self.result("postgres-container", "a" * 64 + "\n")
        self.result("postgres-identity", "fixture-project/postgres\n")
        previous_umask = os.umask(0o077)
        try:
            with patch.object(
                initialize_files, "require_bundled_initialization", return_value=config
            ):
                initialize_files.save_install_profile(self.site, self.receipt, runtime)
                profile = self.site / "database-install.toml"
                saved = profile.read_bytes()
                parsed = native_installer.load_profile(profile)
                self.assertEqual(profile.stat().st_mode & 0o777, 0o600)
                self.assertEqual(
                    parsed["psql_argv"],
                    [
                        "docker",
                        "--context",
                        "default",
                        "exec",
                        "-i",
                        "a" * 64,
                        "psql",
                        "-XwAtq",
                    ],
                )
                variables = native_installer.sql_variables(
                    parsed, "fusion-dlq-coordinates"
                )
                self.assertEqual(variables["expected_database"], config["database"])
                self.assertEqual(
                    variables["analysis_ingress_role"], config["roles"]["writer"]
                )
                self.assertEqual(variables["analysis_ingress_statement_timeout"], "60s")
                with self.assertRaises(FileExistsError):
                    initialize_files.save_install_profile(
                        self.site, self.receipt, runtime
                    )
                self.assertEqual(profile.read_bytes(), saved)
        finally:
            os.umask(previous_umask)

    def test_lake_compares_ast_receipts_not_sql_text(self):
        policy = lake_schema.LakeStoragePolicy("fixture_lake", ("fixture_v1",), 30, 90)
        config = self.site / "config"
        config.mkdir()
        (config / "lake-storage.json").write_text(
            json.dumps(
                {
                    "database": policy.database,
                    "retention": {
                        "ingest_mapping_versions": list(policy.ingest_mapping_versions),
                        "ingest_days": policy.ingest_days,
                        "legacy_days": policy.legacy_days,
                    },
                }
            )
        )
        columns = [
            {
                "name": name,
                "type": kind,
                "default_kind": "DEFAULT" if default else "",
                "default_expression": default,
            }
            for name, kind, default, _codec in lake_schema.COLUMNS
        ]
        self.result("verify-lake-columns", "\n".join(map(json.dumps, columns)))
        # Equivalent spelling intentionally differs from the schema source.
        create = (
            lake_schema.create_table_sql(policy)
            .replace(
                "isNull(is_alert) OR is_alert IN (0, 1)",
                "isNull(is_alert) OR (is_alert IN (0, 1))",
            )
            .replace(policy.ttl, "(" + policy.ttl + ")")
        )
        row = {
            "engine_full": "ReplacingMergeTree(ingest_time)",
            "partition_key": "(toYYYYMM(event_time), tenant_id)",
            "sorting_key": "tenant_id, event_time, class_uid, event_id",
            "create_table_query": create.rstrip(";\n"),
        }
        self.result("verify-lake-layout", json.dumps(row))
        initialize_files.check_lake(self.site, self.receipt, render_ast=True)
        expressions = initialize_files.lake_expressions(self.site, row, lake_schema)
        for name, (actual, expected) in expressions.items():
            for side, value in (("actual", actual), ("expected", expected)):
                label = f"lake-ast-{name}-{side}"
                self.assertEqual(
                    (self.receipt / "sql" / (label + ".sql")).read_text(),
                    f"EXPLAIN AST SELECT {value};\n",
                )
                self.result(
                    label, json.dumps({"explain": "fixture-identical-AST-" + name})
                )
        initialize_files.check_lake(self.site, self.receipt)
        self.result(
            "lake-ast-ttl-actual", json.dumps({"explain": "fixture-different-AST"})
        )
        with self.assertRaisesRegex(SiteImportError, r"initialization.lake_ast.ttl"):
            initialize_files.check_lake(self.site, self.receipt)


if __name__ == "__main__":
    unittest.main()
