"""Direct knowledge contract checks; no claim of real retrieval/model quality."""
import json
import os
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch
from uuid import UUID, uuid4

import httpx
from app.socai2.baseline_optional_sources import SourceUnavailable
from app.socai2.knowledge_applicability import check as applicability
from app.socai2.knowledge_config import Profile, content_hash, selectors
from app.socai2.knowledge_lifecycle import index_metadata, valid_purposes
from app.socai2.knowledge_source import index, query
from app.socai2.knowledge_vectors import Vectors
from app.socai2.program_facts import query_outcome, query_result_text

ROOT = Path(__file__).resolve().parents[3]
PROFILE = ROOT / "deploy/local-investigation/knowledge-profile.json"
TENANT, DOC = UUID(int=1), UUID(int=4)


def profile():
    value = json.loads(PROFILE.read_text())
    # Keep the two-purpose compatibility checks independent of optional history.
    value["purposes"].pop("historical_case_reference", None)
    value.pop("history", None)
    value["vector"]["api_key_file"] = None
    return Profile.model_validate(value)


def keys(p):
    alert = SimpleNamespace(alert={"title": "Process activity", "source_namespace": "lab"})
    context = SimpleNamespace(alerts={"a": alert})
    material = {"id": DOC, "ocsf_json": {"process": {"cmd_line": "example --list", "name": "example"}}}
    return [{**k, "profile_sha256": "fixture"} for k in selectors(context, {"a": material}, p)]


def document():
    return {"id": DOC, "tenant_id": TENANT, "title": "Technical reference", "content": "Command explanation.",
        "doc_kind": "other", "source_url": "https://example.invalid/reference", "chunk_index": 0, "chunk_total": 1,
        "tags": ["knowledge:technical_explanation", "knowledge:investigation_guidance", "applies:ocsf.process.name=example"],
        "created_at": datetime.now(UTC), "updated_at": datetime.now(UTC),
        "available": True, "revision": 0, "row_generation": uuid4().hex}


class DB:
    def __init__(self, rows):
        self.rows = rows

    async def execute(self, *args):
        return SimpleNamespace(mappings=lambda: self.rows, scalar_one=lambda: datetime.now(UTC))


class Service:
    def __init__(self, rows):
        self.rows = rows

    @asynccontextmanager
    async def transaction(self, tenant, **kwargs):
        assert tenant == TENANT
        yield SimpleNamespace(db=DB(self.rows))


class FakeVectors:
    def __init__(self, rows, fail=False):
        self.calls = []
        self.rows, self.fail = rows, fail
        self.selections = []

    async def check(self, **kwargs):
        pass

    async def embed(self, texts):
        if self.fail:
            raise SourceUnavailable("knowledge_embedding_request_failed")
        return [[1.] for _ in texts]

    async def search(self, tenant, key, vector):
        self.selections.append(key["purpose"])
        return self.rows


class TopicTests(TestCase):
    def test_authored_guide_matches_the_frozen_questions_of_each_query_member(self):
        p = profile()
        alert = SimpleNamespace(alert={"title": "shared topic", "source_namespace": "lab"})
        questions = [SimpleNamespace(id=qid, scope=SimpleNamespace(alert_ids=members)) for qid, members in (
            ("member_relationships", ["a"]), ("impact", ["b"]), ("authorization", ["b"]), ("coverage", ["a", "b"]))]
        context = SimpleNamespace(alerts={"a": alert, "b": alert}, questions=questions)
        material = {"ocsf_json": {"process": {"name": "example"}}}
        keys_by_purpose = {k["purpose"]: k for k in selectors(context, dict.fromkeys(context.alerts, material), p)}
        key = keys_by_purpose["investigation_guidance"]
        relations = {"question_id": "member_relationships", "alert_ids": ["a"]}
        impact = {"question_id": "impact", "alert_ids": ["b"]}
        authorization = {"question_id": "authorization", "alert_ids": ["b"]}
        self.assertEqual(key["question_scopes"], [relations, impact, authorization])
        tags = ["applies:question=member_relationships", "applies:question=impact"]
        result = applicability(key, {"tags": tags}, p)
        self.assertEqual(result["state"], "applicable")
        self.assertEqual(result["question_scopes"], [relations, impact])
        self.assertEqual(applicability(key, {"tags": ["applies:question=authorization"]}, p)["question_scopes"], [authorization])
        for suffix in ("", "coverage", "unknown"):
            result = applicability(key, {"tags": ["applies:question=" + suffix, "applies:ocsf.process.name=example"]}, p)
            self.assertEqual(result["reason"], "knowledge_question_not_in_scope")
        self.assertEqual(applicability({**key, "alert_ids": ["b"]}, {"tags": tags[:1]}, p)["reason"],
                         "knowledge_question_not_in_scope")
        self.assertEqual(applicability(key, {"tags": tags + ["applies:ocsf.process.name=other"]}, p)["reason"],
                         "applicability_conflict")
        self.assertEqual(applicability(key, {"tags": tags + [p.applicability.generic_tag, "applies:ocsf.device.os.name=windows"]},
                                       p)["reason"], "required_condition_unknown")
        self.assertEqual(applicability(key, {"tags": []}, p)["reason"], "comparable_topic_missing")
        self.assertEqual(applicability(keys_by_purpose["technical_explanation"], {"tags": tags}, p)["reason"],
                         "comparable_topic_missing")

    def test_same_topic_queries_merge_origins_and_conflicting_conditions_are_excluded(self):
        p = profile()
        alert = SimpleNamespace(alert={"title": "process", "source_namespace": "lab"})
        material = {"id": DOC, "ocsf_json": {"process": {"name": "example"}}}
        merged = selectors(SimpleNamespace(alerts={"a": alert, "b": alert}), {"a": material, "b": material}, p)
        self.assertEqual(len(merged), 2)
        self.assertEqual(merged[0]["alert_ids"], ["a", "b"])
        self.assertEqual(applicability(merged[0], document(), p)["state"], "applicable")
        wrong = {**document(), "tags": ["applies:ocsf.process.name=different"]}
        self.assertEqual(applicability(merged[0], wrong, p)["reason"], "applicability_conflict")
        missing = {**document(), "tags": document()["tags"] + ["applies:ocsf.device.os.name=windows"]}
        self.assertEqual(applicability(merged[0], missing, p)["reason"], "required_condition_unknown")

    def test_purposes_have_distinct_queries_filters_and_source_roles(self):
        p = profile()
        a, b = keys(p)
        self.assertNotEqual(a["value"], b["value"])
        self.assertNotEqual(a["filters"], b["filters"])
        self.assertIn("example --list", a["value"])
        self.assertEqual(a["source_paths"][-1]["role"], "source_label")
        self.assertEqual(a["source_paths"][0]["role"], "observation")
        self.assertEqual(selectors(SimpleNamespace(alerts={}), {}, p), [])

    def test_original_metadata_change_invalidates_index_identity(self):
        original = document()
        self.assertNotEqual(content_hash(original), content_hash({**original, "tags": []}))


class RetrievalTests(IsolatedAsyncioTestCase):
    async def test_fulltext_title_hits_keep_their_own_members_and_authored_questions(self):
        from app.socai2.knowledge_fulltext import qualify, rules

        policy, _ = rules()
        members = [str(uuid4()), str(uuid4())]
        question = SimpleNamespace(id="relationship", scope=SimpleNamespace(alert_ids=members[:1]))
        context = SimpleNamespace(alerts={aid: SimpleNamespace(material=None) for aid in members},
                                  questions=[question])
        keys = [{"object_key": "detection:" + aid, "namespace": "test", "alert_ids": [aid],
                 "source_paths": [{"alert_id": aid, "source_path": "$.alert.title"}]} for aid in members]
        doc = {**document(), "doc_kind": "runbook", "tags": [policy.guidance_tag,
               policy.applicability.tag_prefix + "question=" + question.id]}
        rows = [{"record_id": str(doc["id"]), "record": doc, "object_key": k["object_key"],
                 "namespace": k["namespace"]} for k in keys]
        context.captured_at = datetime.now(UTC)
        await qualify(SimpleNamespace(db=DB([doc])), TENANT, None, None, context, rows, keys)
        assert rows[0]["content_sha256"] == rows[1]["content_sha256"] == content_hash(doc)
        assert rows[0]["applicability"]["question_scopes"] == [{"question_id": question.id, "alert_ids": members[:1]}]
        assert "input_exclusion" not in rows[0]
        assert rows[1]["input_exclusion"] == "knowledge_question_not_in_scope"
        assert [r["query_source_paths"] for r in rows] == [k["source_paths"] for k in keys]

    async def test_stale_candidate_is_isolated_independent_of_order_or_purpose(self):
        p, valid = profile(), document()
        current = {**valid, "id": UUID(int=5), "content": "Revised guide"}
        previous = {**current, "content": "Original guide"}

        def hit(doc):
            return {"id": str(doc["id"]), "score": .8, "payload": index_metadata(doc,p,"fixture",valid_purposes(doc,p))}

        a, b = hit(valid), hit(previous)
        with patch("app.socai2.knowledge_source.load", return_value=(p, "fixture")):
            for ordered in ([a, b], [b, a]):
                query_args = {"parameters": {"selectors": keys(p)}}
                rows, _, meta = await query(Service([valid, current]), TENANT, query_args, vectors=FakeVectors(ordered))
                self.assertEqual(len(rows), len(query_args["parameters"]["selectors"]))
                self.assertEqual(meta["stale_candidate_count"], len(rows))
                for row, receipt in zip(rows, meta["queries"], strict=True):
                    self.assertEqual(row["record"]["content"], valid["content"])
                    self.assertEqual(receipt["outcome"], "data")
                    self.assertEqual(receipt["document_ids"], [a["id"]])
                    rejected, = [c for c in receipt["candidates"] if c["state"] == "excluded"]
                    self.assertEqual(rejected, {"document_id": b["id"], "similarity": .8,
                        "state": "excluded", "reason": "knowledge_index_content_hash_mismatch",
                        "content_sha256": content_hash(previous), "current_content_sha256": content_hash(current)})

            class ByPurpose(FakeVectors):
                async def search(self, tenant, key, vector):
                    return [a] if key["purpose"] == self.valid_purpose else [b]

            for purpose in p.purposes:
                vectors = ByPurpose([])
                vectors.valid_purpose = purpose
                rows, _, meta = await query(Service([valid, current]), TENANT, query_args, vectors=vectors)
                self.assertEqual([row["record_id"] for row in rows], [a["id"]])
                self.assertEqual({q["purpose"]: q["outcome"] for q in meta["queries"]},
                                 {key: "data" if key == purpose else "filtered" for key in p.purposes})
            rows, _, meta = await query(Service([current]), TENANT, query_args, vectors=FakeVectors([b]))
            raw = {"tool_name": "knowledge", "state": "completed", "returned_rows": len(rows), "source_metadata": meta}
            self.assertTrue(all(q["candidate_count"] == 1 and q["outcome"] == "filtered" for q in meta["queries"]))
            self.assertEqual(query_outcome(raw), "stale_filtered")
            self.assertEqual(query_outcome({**raw, "truncated": True}), "stale_filtered")
            self.assertIn("部分范围未查", query_result_text({**raw, "query_scope_complete": False}, {}))
            self.assertEqual(query_outcome({**raw, "source_metadata": {}}), "empty")

    async def test_unverified_candidate_identity_rejected_without_reporting_empty(self):
        p, doc = profile(), document()
        payload = {"content_sha256": content_hash({**doc, "content": "Earlier version"}),
                   "embedding_model": p.embedding.model, "purposes": list(p.purposes)}
        for docs, delta in [([], {}), ([doc], {"tenant_id": str(UUID(int=7))}),
                            ([doc], {"doc_id": str(UUID(int=7))}), ([doc], {"embedding_model": "another"}),
                            ([doc], {"purposes": []}), ([doc], {"content_sha256": None})]:
            with patch("app.socai2.knowledge_source.load", return_value=(p, "fixture")):
                rows, _, metadata = await query(Service(docs), TENANT, {"parameters": {"selectors": keys(p)}},
                    vectors=FakeVectors([{"id": str(doc["id"]), "score": .8, "payload": payload | delta}]))
            self.assertFalse(rows)
            self.assertTrue(all(q["outcome"]=="filtered" and q["candidates"][0]["reason"]
                                for q in metadata["queries"]))

    async def test_two_purposes_and_empty_are_saved_without_observation_role(self):
        p, doc = profile(), document()
        hit = {"id": str(DOC), "score": .8, "payload": index_metadata(doc,p,"fixture",valid_purposes(doc,p))}
        with patch("app.socai2.knowledge_source.load", return_value=(p, "fixture")):
            transport = FakeVectors([hit])
            rows, _, meta = await query(Service([doc]), TENANT, {"parameters": {"selectors": keys(p)}}, vectors=transport)
            self.assertEqual(len(rows), 2)
            self.assertEqual(transport.selections, list(p.purposes))
            self.assertTrue(all(r["record"]["content"] == doc["content"] for r in rows))
            self.assertTrue(all(q["outcome"] == "data" for q in meta["queries"]))
            rows, _, meta = await query(Service([]), TENANT, {"parameters": {"selectors": keys(p)}}, vectors=FakeVectors([]))
            self.assertEqual(rows, [])
            self.assertTrue(all(q["state"] == "completed" and q["outcome"] == "empty" for q in meta["queries"]))
            wrong = {**doc, "tags": ["applies:ocsf.process.name=different"]}
            hit["payload"]["content_sha256"] = content_hash(wrong)
            rows, _, meta = await query(Service([wrong]), TENANT, {"parameters": {"selectors": keys(p)}}, vectors=FakeVectors([hit]))
            self.assertEqual(rows, [])
            self.assertTrue(all(q["outcome"] == "filtered" for q in meta["queries"]))

    async def test_failure_is_not_successful_empty_result(self):
        p = profile()
        with patch("app.socai2.knowledge_source.load", return_value=(p, "fixture")):
            for transport, code in [
                (FakeVectors([], fail=True), "knowledge_embedding_request_failed"),

            ]:
                with self.assertRaises(SourceUnavailable) as captured:
                    await query(Service([document()]), TENANT, {"parameters": {"selectors": keys(p)}}, vectors=transport)
                self.assertEqual(str(captured.exception), code)
                self.assertEqual(captured.exception.metadata["error"], code)

    async def test_native_vector_dimension_is_enforced(self):
        p = profile()
        def response(request):
            return httpx.Response(200, json={"model": p.embedding.model, "embeddings": [[.1, .2]]})
        with patch.dict(os.environ, {"AISOC_AIRGAPPED": "false"}), \
                self.assertRaisesRegex(SourceUnavailable, "knowledge_embedding_vector_invalid"):
            await Vectors(p, transport=httpx.MockTransport(response)).embed(["text"])

    async def test_index_refuses_missing_document_or_unclassified_content(self):
        p = profile()
        with patch("app.socai2.knowledge_source.load", return_value=(p, "fixture")):
            with self.assertRaisesRegex(SourceUnavailable, "knowledge_index_document_missing"):
                await index(DB([]), TENANT, [DOC])
            with self.assertRaisesRegex(SourceUnavailable, "knowledge_document_purpose_missing"):
                await index(DB([{**document(), "tags": []}]), TENANT, [DOC])
            # Atomic JSON keeps its original text; it must not bypass the index cap.
            from app.services.kb_chunking import chunk_text
            content = json.dumps({"description": "x" * p.max_chunk_characters})
            self.assertEqual(chunk_text(content), [content])
            with self.assertRaisesRegex(SourceUnavailable, "knowledge_index_content_limit"):
                await index(DB([{**document(), "content": content}]), TENANT, [DOC])
