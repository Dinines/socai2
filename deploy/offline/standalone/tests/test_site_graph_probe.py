"""Identity graph configuration and fixed read probe; no graph server."""

import asyncio
import contextlib
import json
import os
import secrets
import sys
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(ROOT / "deploy/offline/standalone"), str(ROOT / "services/api")]

import site_probe

with tempfile.TemporaryDirectory() as empty, contextlib.chdir(empty), \
        patch.dict(os.environ, {"ENVIRONMENT": "test"}, clear=True):
    from app.db import neo4j as native
    from neo4j.exceptions import AuthError


class GraphProbeTests(TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.profile = self.directory / "identity-graph.json"
        self.document = self.directory / "graph.json"
        self.value = {"uri": "bolt://graph.internal:7687", "username": "fixture-user",
                      "password": secrets.token_urlsafe(24), "database": "neo4j"}
        self.profile.write_text(json.dumps(self.value))
        self.profile.chmod(0o600)
        self.document.write_text(json.dumps({"profile_path": str(self.profile)}))
        self.document.chmod(0o600)
        self.events = []
        self.failure = False
        self.sentinel = object()

    def isolated_driver(self):
        owner = self

        class Result:
            async def data(self):
                return [{"ok": 1}]

        class Session:
            async def __aenter__(self):
                owner.events.append("session_open")
                return self

            async def __aexit__(self, *args):
                owner.events.append("session_closed")

            async def run(self, query):
                owner.assertEqual(query, "RETURN 1 AS ok")
                owner.events.append("return_one")
                if owner.failure:
                    raise AuthError("fixture authentication refused")
                return Result()

        class Driver:
            async def __aenter__(self):
                owner.events.append("driver_open")
                return self

            async def __aexit__(self, *args):
                owner.events.append("driver_closed")

            def session(self, **kwargs):
                owner.assertEqual(kwargs, {"database": "neo4j", "default_access_mode": native.READ_ACCESS})
                return Session()

        def create(uri, **kwargs):
            self.assertTrue(uri == self.value["uri"] and kwargs["auth"]
                            == (self.value["username"], self.value["password"]))
            self.assertEqual(kwargs["max_transaction_retry_time"], 0)
            return Driver()

        stack = contextlib.ExitStack()
        stack.enter_context(patch.dict(os.environ, {"AISOC_IDENTITY_GRAPH_CONFIG_FILE": str(self.profile)}))
        stack.enter_context(patch.object(native, "_driver", self.sentinel))
        for name in ("init_neo4j", "get_session", "_create_schema", "run_migrations"):
            stack.enter_context(patch.object(native, name, side_effect=AssertionError("global graph path called")))
        stack.enter_context(patch.object(native.AsyncGraphDatabase, "driver", side_effect=create))
        return stack

    def test_configured_validates_native_file_without_connecting(self):
        original = self.profile.read_bytes()
        with self.isolated_driver(), patch.object(native.AsyncGraphDatabase, "driver",
                side_effect=AssertionError("configured probe connected")):
            self.assertEqual(site_probe.run("graph-group", 5, str(self.document), "configured"), 0)
            self.assertEqual(site_probe.run("graph", 5, "-", "configured"), 0)
            self.assertEqual(self.profile.read_bytes(), original)
            self.profile.chmod(0o644)
            with self.assertRaises(native.IdentityGraphNotConfigured):
                site_probe.run("graph-group", 5, str(self.document), "configured")
            self.assertFalse(self.events)
            self.assertIs(native._driver, self.sentinel)

    def test_group_and_saved_probe_use_read_session_fixed_query_and_timeout(self):
        with self.isolated_driver(), patch.object(asyncio, "wait_for", wraps=asyncio.wait_for) as limited:
            self.assertEqual(site_probe.run("graph-group", 4.5, str(self.document), "graph"), 0)
            self.assertEqual(limited.call_args.kwargs, {"timeout": 4.5})
            self.assertEqual(site_probe.run("graph", 6, "-", "services"), 0)
            self.assertEqual(limited.call_args.kwargs, {"timeout": 6})
            self.assertEqual(self.events, ["driver_open", "session_open", "return_one",
                "session_closed", "driver_closed"] * 2)
            self.assertIs(native._driver, self.sentinel)

    def test_authentication_failure_propagates_and_closes_owned_session(self):
        self.failure = True
        with self.isolated_driver(), patch.object(sys, "argv",
                ["site_probe.py", "graph-group", "5", str(self.document), "graph"]):
            with self.assertRaises(AuthError):
                site_probe.main()
            self.assertEqual(self.events, ["driver_open", "session_open", "return_one",
                "session_closed", "driver_closed"])
            self.assertIs(native._driver, self.sentinel)
