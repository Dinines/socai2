"""The dedicated collection stores pointers and the wire receives only observations."""

import json
from datetime import UTC, datetime
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from app.socai2 import investigation_alert_index as index
from app.socai2 import investigation_alert_reference as refs
from app.socai2 import knowledge_config, knowledge_history, knowledge_source
from app.socai2.baseline_optional_sources import SourceUnavailable
from app.socai2.baseline_store import digest, encoded
from app.socai2.investigation_answer_review import project_questions
from app.socai2.investigation_context import read_context
from app.socai2.investigation_context_contracts import PreparedContext
from app.socai2.knowledge_vectors import Vectors
from test_socai2_case_material_mirrors import profile as profile  # noqa: PLC0414
from test_socai2_investigation_catalog import frozen as frozen  # noqa: PLC0414
from test_socai2_investigation_context_history import _history
from test_socai2_investigation_context_packets import (
    assemble as assemble,  # noqa: PLC0414
)


@pytest.fixture
def history(monkeypatch, frozen, tmp_path):
    h = _history(monkeypatch, frozen)
    h.row["alert"]["tenant_id"] = str(h.tenant)
    h.profile.history.source = refs.MODE
    h.profile.history.sync_after_adopted_triage = False
    h.profile.embedding.dimension = 2
    h.path = str(tmp_path / "profile.json")
    (tmp_path / "profile.json").write_text(h.profile.model_dump_json())
    monkeypatch.setenv(refs.PROFILE, h.path)
    _, sha = knowledge_config.load(profile_path=h.path)
    h.manifest = refs.Manifest(
        tenant_id=h.tenant,
        profile_sha256=sha,
        collection=h.profile.vector.collection,
        sources=[refs.Source.model_validate_json(json.dumps(h.card["source"]))],
    )
    binding = tmp_path / "manifest.json"
    binding.write_text(h.manifest.model_dump_json())
    monkeypatch.setenv(refs.MANIFEST, str(binding))
    h.inputs, h.points, h.searches, h.reservations = [], [], [], []
    h.execute = AsyncMock(side_effect=AssertionError("knowledge document query"))
    monkeypatch.setattr(knowledge_source, "query", h.execute)
    monkeypatch.setattr(knowledge_source, "index", h.execute)

    async def request(client, backend, method, path, body=None, **_):
        client.calls.append({"method": method})
        if backend == "embedding":
            h.inputs.extend(body["input"])
            return {
                "model": body["model"],
                "embeddings": [[1, 0] for _ in body["input"]],
            }
        if method == "GET":
            return {
                "result": {
                    "config": {"params": {"vectors": {"size": 2, "distance": "Cosine"}}}
                }
            }
        if method == "PUT":
            assert not h.points and h.reservations
            h.points.extend(body["points"])
            return {"result": {"status": "completed"}}
        if path.endswith("/count"):
            return {"result": {"count": len(h.points)}}
        if path.endswith("/search"):
            h.searches.append(body)
            return {"result": [{**p, "score": 1.0} for p in h.points]}
        assert path.endswith("/points") and not body["with_vector"]
        return {"result": h.points}

    monkeypatch.setattr(Vectors, "request", request)
    return h


async def publish(h):
    return await index.index_once(h, h.path, h.manifest, reserve=h.reservations.append)


async def test_only_projected_observations_and_versioned_points(history, assemble):
    h = history
    receipt = await publish(h)
    assert receipt["state"] == "completed"
    (point,) = h.points
    assert set(point) == {"id", "vector", "payload"}
    assert set(point["payload"]) == {
        "tenant_id",
        "embedding_model",
        "dimension",
        "purposes",
        "doc_kind",
        "event_epoch",
        "source_alert_id",
        "source_mode",
        "profile_sha256",
        "content_sha256",
        "material_id",
        "material_revision",
        "material_sha256",
        "triage_id",
        "feedback_id",
    }
    assert point["id"] == str(knowledge_history.document_id(h.tenant, h.card))
    assert point["payload"]["content_sha256"] == digest(h.card)
    with pytest.raises(SourceUnavailable, match="collection_conflict"):
        await publish(h)
    assert len(h.reservations) == 1
    work, packets = await assemble(use_history=True)
    assert work.history["status"] == "matched"
    assert set(h.inputs) == {h.inputs[0]} and len(h.inputs) > 1
    assert json.loads(h.inputs[0]) == {
        "$.ocsf_json.process.name": h.row["material"]["ocsf_json"]["process"]["name"]
    }
    assert set(h.searches[0]["filter"]["must_not"][0]["match"]["any"]) == set(
        h.materials
    )
    ref = work.history["items"][0]["reference"]
    assert ref["document_id"] == point["id"] and ref["source_mode"] == refs.MODE
    assert ref["content_sha256"] == digest(h.card) and ref["limitations"]
    snapshot = PreparedContext(
        artifact_id=uuid4(),
        case_id=work.state.case_id,
        run_id=uuid4(),
        context_artifact_id=uuid4(),
        sequence=work.state.sequence,
        scope_revision=1,
        actor_id=uuid4(),
        captured_at=datetime.now(UTC),
        profile=work.profile,
        mode="single",
        coverage="complete",
        sources=work.sources,
        packets=packets,
        gaps=work.gaps,
        history=work.history,
    )
    body = snapshot.model_dump(mode="json")
    saved = {
        "material_state": "complete",
        "blob_ref": None,
        "content_json": body,
        "size_bytes": len(encoded(body)),
        "sha256": digest(body),
        "created_by": snapshot.actor_id,
        "captured_at": snapshot.captured_at,
    }
    store = Mock(
        where=lambda _, *conditions: conditions, one=AsyncMock(return_value=saved)
    )
    actual = await read_context(store, snapshot.case_id, snapshot.artifact_id)
    assert actual == snapshot
    questions, fields = project_questions(actual)
    for question in questions.values():
        assert question["history"]
        for item in question["history"]:
            assert item["role"] == "historical_reference" and item["ref"] not in fields
            assert set(item["alerts"]) <= {m["alert"] for m in question["materials"]}
    h.execute.assert_not_called()


async def test_foreign_or_unapproved_point_never_fetches_postgres(history, monkeypatch):
    h = history
    await publish(h)
    read = AsyncMock(side_effect=AssertionError("out of scope read"))
    monkeypatch.setattr(knowledge_history, "source_row", read)
    original = h.points[0]["payload"]
    for key, value in (
        ("source_alert_id", str(uuid4())),
        ("tenant_id", str(uuid4())),
        ("purposes", []),
        ("profile_sha256", uuid4().hex),
        ("event_epoch", 0),
    ):
        h.points[0]["payload"] = {**original, key: value}
        result = await h.recall(*h.materials)
        assert result["status"] == "partial" and result["gaps"] and not result["items"]
    read.assert_not_called()


async def test_other_frozen_member_is_excluded_before_source_read(history, monkeypatch):
    h = history
    await publish(h)
    aid = h.points[0]["payload"]["source_alert_id"]
    alerts = dict(h.context.alerts)
    alerts[aid] = next(iter(alerts.values()))
    h.context = h.context.model_copy(update={"alerts": alerts})
    read = AsyncMock(side_effect=AssertionError("same case source read"))
    monkeypatch.setattr(knowledge_history, "source_row", read)
    # The scripted backend deliberately returns the excluded point anyway.
    result = await h.recall(next(iter(h.materials)))
    assert set(h.searches[0]["filter"]["must_not"][0]["match"]["any"]) == set(alerts)
    assert not result["items"] and result["status"] == "partial"
    assert result["gaps"][0]["reason"] == "history_hit_outside_scope"
    read.assert_not_called()


async def test_source_revision_and_content_must_still_match(history):
    h = history
    await publish(h)
    h.row["triage"]["rationale"] += " "
    result = await h.recall(*h.materials)
    assert result["gaps"][0]["reason"] == "history_point_mismatch"
    h.row["alert"]["latest_feedback_id"] = str(uuid4())
    result = await h.recall(*h.materials)
    assert result["gaps"][0]["reason"] == "history_superseded"
    assert not result["items"]


async def test_query_never_embeds_free_text_or_unapproved_paths(history):
    h = history
    keys = refs.selectors(h.materials, datetime.now(UTC), h.profile, [])
    key = dict(keys[0], profile_sha256=h.manifest.profile_sha256)
    for invalid in (str(uuid4()), json.dumps({"$.alert.title": str(uuid4())})):
        with pytest.raises(SourceUnavailable, match="history_selector_invalid"):
            await refs.query(
                h, h.tenant, dict(key, observation=invalid), h.path, h.manifest
            )
    assert not h.inputs and not h.searches


async def test_prewrite_rechecks_source_after_embedding(history, monkeypatch):
    h = history
    original = Vectors.embed

    async def changed(client, texts):
        result = await original(client, texts)
        h.row["material"]["revision"] += 1
        return result

    monkeypatch.setattr(Vectors, "embed", changed)
    with pytest.raises(SourceUnavailable, match="history_source_changed"):
        await publish(h)
    assert h.inputs and not h.reservations and not h.points


async def test_missing_topic_or_manifest_never_uses_document_fallback(
    history, monkeypatch
):
    h = history
    for material in h.materials.values():
        material["ocsf_json"]["process"].pop("name")
    result = await h.recall(*h.materials)
    assert result["status"] == "not_queried" and result["gaps"]
    monkeypatch.delenv(refs.MANIFEST)
    result = await h.recall(*h.materials)
    assert result["status"] == "failed" and not h.inputs
    h.execute.assert_not_called()


def test_reference_mode_requires_explicit_config_and_separate_collection(
    history, monkeypatch, tmp_path
):
    h = history
    monkeypatch.setenv("SOCAI2_KNOWLEDGE_PROFILE", h.path)
    with pytest.raises(SourceUnavailable):
        knowledge_config.load()
    shared = tmp_path / "shared.json"
    original = h.profile.model_dump(mode="json")
    original["history"].pop("source")
    shared.write_text(json.dumps(original))
    monkeypatch.setenv("SOCAI2_KNOWLEDGE_PROFILE", str(shared))
    assert knowledge_config.load()[0].history.source == "document"
    with pytest.raises(SourceUnavailable):
        knowledge_config.load(profile_path=h.path)
    monkeypatch.delenv("SOCAI2_KNOWLEDGE_PROFILE")
    monkeypatch.delenv(refs.PROFILE)
    with pytest.raises(SourceUnavailable):
        knowledge_config.load(profile_path=h.path)
