"""The delivered shared runtime is accepted without widening initializer settings."""

import platform
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

STANDALONE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STANDALONE))

import initialize_files
from site_config import SiteImportError

INITIALIZATION_FIELDS = {
    "PYTHON_IMAGE", "PYTHON_VERSION", "DOCKER_CONTEXT", "INSTALL_TIMEOUT_SECONDS",
    "LOCK_TIMEOUT_SECONDS", "STATEMENT_TIMEOUT_SECONDS", "KAFKA_PARTITIONS",
    "KAFKA_REPLICATION_FACTOR",
}


class InitializationRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.path = STANDALONE / "initialization-runtime.env"
        self.original = self.path.read_bytes()
        self.values = dict(line.split("=", 1) for line in self.original.decode().splitlines()
                           if line and not line.startswith("#"))

    def parse(self, path):
        with patch.object(platform, "system", return_value="Linux"), \
                patch.object(platform, "machine", return_value="x86_64"), \
                patch.object(platform, "python_version", return_value=self.values["PYTHON_VERSION"]):
            return initialize_files.runtime_config(path)

    def test_delivered_complete_runtime_preserves_defaults_and_returns_only_initializer_keys(self):
        self.assertEqual(len(self.values), 18)
        actual = self.parse(self.path)
        expected = {key: value for key, value in self.values.items() if key in INITIALIZATION_FIELDS}
        self.assertEqual(set(actual), INITIALIZATION_FIELDS)
        self.assertEqual(actual, expected)
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_original_eight_keys_work_and_unknown_duplicate_or_missing_keys_fail(self):
        original = {key: value for key, value in self.values.items() if key in INITIALIZATION_FIELDS}
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "runtime.env"
            path.write_text("".join(f"{key}={value}\n" for key, value in original.items()))
            self.assertEqual(self.parse(path), original)
            invalid = (
                self.original.decode() + "UNKNOWN_INITIALIZER_OPTION=fixture\n",
                self.original.decode() + "PG_CHECK_TIMEOUT_SECONDS=20\n",
                "".join(f"{key}={value}\n" for key, value in self.values.items()
                        if key != "KAFKA_PARTITIONS"),
            )
            for text in invalid:
                path.write_text(text)
                with self.assertRaisesRegex(SiteImportError, "initialization.runtime"):
                    self.parse(path)


if __name__ == "__main__":
    unittest.main()
