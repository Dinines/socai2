"""Knowledge embedding protocol contracts only; no network or vector database."""

import hashlib
import json
import os
import tempfile
from pathlib import Path
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

import httpx
from app.socai2.baseline_optional_sources import SourceUnavailable
from app.socai2.knowledge_config import Profile, load
from app.socai2.knowledge_vectors import Vectors
from pydantic import ValidationError

PROFILE = Path(__file__).resolve().parents[3] / "deploy/local-investigation/knowledge-profile.json"


def configuration(protocol=None):
    value = json.loads(PROFILE.read_bytes())
    value["embedding"].update(model="fixture-embedding", dimension=2)
    if protocol:
        value["embedding"].update(protocol=protocol, url="http://embedding.internal/v1/embeddings", options={})
    return value


class EmbeddingProtocolTests(IsolatedAsyncioTestCase):
    async def test_legacy_profile_bytes_fingerprint_and_request_are_unchanged(self):
        raw = json.dumps(configuration(), indent=2).encode() + b"\n"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "profile.json"
            path.write_bytes(raw)
            with patch.dict(os.environ, {"SOCAI2_KNOWLEDGE_PROFILE": str(path)}):
                profile, fingerprint = load()
            self.assertEqual(profile.embedding.protocol, "ollama")
            self.assertEqual(fingerprint, hashlib.sha256(raw).hexdigest())

            def respond(request):
                self.assertEqual(str(request.url), str(profile.embedding.url))
                self.assertNotIn("authorization", request.headers)
                self.assertEqual(json.loads(request.content), {
                    "model": profile.embedding.model, "input": ["neutral input"],
                    "truncate": False, "options": profile.embedding.options,
                })
                return httpx.Response(200, json={"model": profile.embedding.model,
                    "embeddings": [[0.1, 0.2]], "prompt_eval_count": 3})

            client = Vectors(profile, transport=httpx.MockTransport(respond))
            self.assertEqual(await client.embed(["neutral input"]), [[0.1, 0.2]])
            self.assertEqual(client.calls[-1]["prompt_tokens"], 3)
            self.assertEqual(path.read_bytes(), raw)

    async def test_openai_restores_order_and_keeps_absent_usage_unknown_without_auth(self):
        profile = Profile.model_validate(configuration("openai"))
        bodies = []

        def respond(request):
            bodies.append(json.loads(request.content))
            self.assertEqual(str(request.url), str(profile.embedding.url))
            self.assertNotIn("authorization", request.headers)
            return httpx.Response(200, json={"model": profile.embedding.model, "data": [
                {"index": 1, "embedding": [0.0, 1.0]}, {"index": 0, "embedding": [1.0, 0.0]},
            ]})

        client = Vectors(profile, transport=httpx.MockTransport(respond))
        self.assertEqual(await client.embed(["first neutral input", "second neutral input"]), [[1.0, 0.0], [0.0, 1.0]])
        self.assertEqual(bodies, [{"model": profile.embedding.model,
            "input": ["first neutral input", "second neutral input"], "encoding_format": "float"}])
        self.assertIsNone(client.calls[-1]["prompt_tokens"])
        self.assertEqual(client.calls[-1]["vector_sha256"], [
            hashlib.sha256(json.dumps(vector).encode()).hexdigest() for vector in [[1.0, 0.0], [0.0, 1.0]]])

    async def test_invalid_openai_response_and_request_failure_do_not_switch_or_retry(self):
        value = configuration("openai")
        value["embedding"]["options"] = {"num_ctx": 10}
        with self.assertRaises(ValidationError):
            Profile.model_validate(value)
        profile = Profile.model_validate(configuration("openai"))
        for response, code in (
            ({"data": [{"index": 0, "embedding": [1.0, 0.0]}] * 2}, "knowledge_embedding_response_mismatch"),
            ({"data": [{"index": 1, "embedding": [0.0, 1.0]}]}, "knowledge_embedding_response_mismatch"),
            ({"data": [{"index": 0, "embedding": [1.0]}, {"index": 1, "embedding": [0.0, 1.0]}]},
             "knowledge_embedding_vector_invalid"),
            ({"embeddings": [[1.0, 0.0], [0.0, 1.0]]}, "knowledge_embedding_response_mismatch"),
        ):
            with self.subTest(code=code, shape=tuple(response)):
                calls = []

                def respond(request, calls=calls, response=response):
                    calls.append(request)
                    return httpx.Response(200, json={"model": profile.embedding.model, **response})

                with self.assertRaisesRegex(SourceUnavailable, code):
                    await Vectors(profile, transport=httpx.MockTransport(respond)).embed(["first", "second"])
                self.assertEqual(len(calls), 1)
        calls = []

        def fail(request):
            calls.append(request)
            return httpx.Response(503)

        with self.assertRaisesRegex(SourceUnavailable, "knowledge_embedding_request_failed"):
            await Vectors(profile, transport=httpx.MockTransport(fail)).embed(["neutral input"])
        self.assertEqual(len(calls), 1)
