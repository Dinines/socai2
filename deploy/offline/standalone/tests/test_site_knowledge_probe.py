"""Native knowledge probe contracts with local files and MockTransport only."""

import asyncio
import contextlib
import io
import json
import os
import secrets
import sys
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import httpx

ROOT = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(ROOT / "deploy/offline/standalone"), str(ROOT / "services/api")]

import site_probe

# Native settings must not import a developer's unrelated .env file.
with tempfile.TemporaryDirectory() as empty, contextlib.chdir(empty), \
        patch.dict(os.environ, {"ENVIRONMENT": "test"}, clear=True):
    from app.core import airgap
    from app.socai2.baseline_optional_sources import SourceUnavailable
    from app.socai2.knowledge_config import Profile
    from app.socai2.knowledge_vectors import Vectors

CLIENT = httpx.AsyncClient


class KnowledgeProbeTests(TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.profile_path = self.directory / "knowledge-profile.json"
        self.probe_path = self.directory / "knowledge.json"
        self.value = json.loads((ROOT / "deploy/local-investigation/knowledge-profile.json").read_bytes())
        self.value["embedding"].update(protocol="openai", url="http://embedding.internal/v1/embeddings",
                                       model="fixture-embedding", dimension=2, options={})
        self.value["vector"].update(url="http://vector.internal", collection="fixture_collection", api_key_file=None)
        self.calls = []
        self.space = {"size": 2, "distance": "Cosine"}
        self.status = 200
        self.save()

    def save(self):
        self.profile_path.write_text(json.dumps(self.value))
        self.probe_path.write_text(json.dumps({"profile_path": str(self.profile_path), "environment": {
            "AISOC_AIRGAPPED": "true", "AISOC_AIRGAP_ALLOWLIST": "",
        }}))

    def respond(self, request):
        self.calls.append(request)
        if request.url.path == "/v1/embeddings":
            self.assertEqual(request.extensions["timeout"]["read"], self.value["embedding"]["timeout_seconds"])
            self.assertEqual(request.method, "POST")
            self.assertNotIn("authorization", request.headers)
            self.assertEqual(json.loads(request.content), {"model": "fixture-embedding",
                "input": ["Knowledge connection check."], "encoding_format": "float"})
            return httpx.Response(200, json={"model": "fixture-embedding",
                "data": [{"index": 0, "embedding": [1.0, 0.0]}]})
        self.assertEqual(request.method, "GET")
        self.assertEqual(request.extensions["timeout"]["read"], self.value["vector"]["timeout_seconds"])
        self.assertEqual(request.url.path, "/collections/fixture_collection")
        return httpx.Response(self.status, json={"result": {"config": {"params": {"vectors": self.space}}}})

    def native(self):
        stack = contextlib.ExitStack()
        stack.enter_context(patch.dict(os.environ, {"SOCAI2_KNOWLEDGE_PROFILE": str(self.profile_path)}))
        stack.enter_context(patch.multiple(airgap.settings, AISOC_AIRGAPPED=True, AISOC_AIRGAP_ALLOWLIST=[]))
        stack.enter_context(patch("app.socai2.knowledge_vectors.httpx.AsyncClient", side_effect=lambda **kwargs:
            CLIENT(**{**kwargs, "transport": httpx.MockTransport(self.respond)})))
        stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        return stack

    def test_group_and_saved_profile_use_native_load_and_read_only_probe(self):
        original = self.profile_path.read_bytes()
        with self.native():
            self.assertEqual(site_probe.run("knowledge-group", 5, str(self.probe_path), "configured"), 0)
            self.assertFalse(self.calls)
            with patch.object(asyncio, "wait_for", side_effect=AssertionError("generic timeout used for knowledge")):
                self.assertEqual(site_probe.run("knowledge-group", 5, str(self.probe_path), "knowledge"), 0)
            self.assertEqual([call.method for call in self.calls], ["POST", "GET"])
            self.calls.clear()
            self.assertEqual(site_probe.run("knowledge", 5, "-", "services"), 0)
            self.assertEqual(len(self.calls), 2)
            self.assertEqual(self.profile_path.read_bytes(), original)
            self.calls.clear()
            self.value["purposes"].pop("technical_explanation")
            self.save()
            with self.assertRaisesRegex(SourceUnavailable, "knowledge_profile_missing_or_invalid"):
                site_probe.run("knowledge-group", 5, str(self.probe_path), "configured")
            self.assertFalse(self.calls)

    def test_missing_index_is_pending_and_space_or_http_failure_is_rejected(self):
        with self.native():
            self.status = 404
            self.assertEqual(site_probe.run("knowledge-group", 5, str(self.probe_path), "knowledge"), 3)
            self.assertEqual([call.method for call in self.calls], ["POST", "GET"])
            with patch.object(sys, "argv", ["site_probe.py", "knowledge-group", "5", str(self.probe_path), "knowledge"]), \
                    self.assertRaises(SystemExit) as result:
                site_probe.main()
            self.assertEqual(result.exception.code, 3)
            self.status = 200
            for wrong in ({"size": 3, "distance": "Cosine"}, {"size": 2, "distance": "Dot"}):
                self.space = wrong
                with self.assertRaisesRegex(SourceUnavailable, "knowledge_collection_space_mismatch"):
                    site_probe.run("knowledge-group", 5, str(self.probe_path), "knowledge")
            self.status = 401
            with self.assertRaisesRegex(SourceUnavailable, "knowledge_vector_request_failed"):
                site_probe.run("knowledge-group", 5, str(self.probe_path), "knowledge")
            self.assertTrue(all(call.method in ("POST", "GET") for call in self.calls))

    def test_key_readability_and_native_allowlist_are_not_bypassed(self):
        key = self.directory / "qdrant-key"
        secret = secrets.token_urlsafe(24)
        key.write_text(secret)
        key.chmod(0o600)
        self.value["vector"]["api_key_file"] = str(key)
        self.save()
        with self.native():
            with self.assertRaisesRegex(SourceUnavailable, "knowledge_vector_credential_unavailable"):
                site_probe.run("knowledge-group", 5, str(self.probe_path), "configured")
            with self.assertRaisesRegex(SourceUnavailable, "knowledge_vector_credential_unavailable"):
                site_probe.run("knowledge-group", 5, str(self.probe_path), "knowledge")
            self.assertFalse(self.calls)
            # Model the production config mount with a temporary directory.
            with patch.object(site_probe, "Path", side_effect=lambda value:
                    self.directory if value == "/app/config" else Path(value)):
                self.assertEqual(site_probe.run("knowledge-group", 5, str(self.probe_path), "configured"), 0)
                self.assertFalse(self.calls)
                self.assertEqual(site_probe.run("knowledge-group", 5, str(self.probe_path), "knowledge"), 0)
                self.assertTrue(self.calls[-1].headers.get("api-key") == secret)
                self.calls.clear()
                key.unlink()
                with self.assertRaisesRegex(SourceUnavailable, "knowledge_vector_credential_unavailable"):
                    site_probe.run("knowledge-group", 5, str(self.probe_path), "knowledge")
                self.assertFalse(self.calls)
            self.value["vector"]["api_key_file"] = None
            self.value["embedding"]["url"] = "http://embedding.fixture.invalid/v1/embeddings"
            self.save()
            with patch.object(airgap.log, "warning"), self.assertRaises(airgap.AirgapViolation):
                site_probe.run("knowledge-group", 5, str(self.probe_path), "knowledge")
            self.assertFalse(self.calls)

    def test_original_collection_check_keeps_explicit_create_behavior(self):
        profile = Profile.model_validate(self.value)
        calls = []

        def response(request):
            calls.append(request.method)
            if request.method == "PUT":
                self.assertEqual(json.loads(request.content), {"vectors": {"size": 2, "distance": "Cosine"}})
                return httpx.Response(200, json={"result": True})
            return httpx.Response(404 if self.status == 404 else 200,
                json={"result": {"config": {"params": {"vectors": self.space}}}})

        vectors = Vectors(profile, transport=httpx.MockTransport(response))
        with patch.multiple(airgap.settings, AISOC_AIRGAPPED=True, AISOC_AIRGAP_ALLOWLIST=[]):
            asyncio.run(vectors.check())
            self.assertEqual(calls, ["GET"])
            self.status = 404
            with self.assertRaisesRegex(SourceUnavailable, "knowledge_vector_request_failed"):
                asyncio.run(vectors.check())
            asyncio.run(vectors.check(create=True))
            self.assertEqual(calls, ["GET", "GET", "GET", "PUT"])
