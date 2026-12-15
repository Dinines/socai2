"""Use a disposable embedded Qdrant collection. Only embedding and transport are substituted."""

import copy
from contextlib import contextmanager
from uuid import uuid4

import pytest
from app.socai2 import investigation_alert_reference as refs
from app.socai2 import investigation_alert_refresh as update
from app.socai2 import knowledge_history
from app.socai2.baseline_optional_sources import SourceUnavailable
from app.socai2.knowledge_vectors import Vectors
from test_socai2_case_material_mirrors import profile as profile  # noqa: PLC0414
from test_socai2_investigation_alert_reference import (
    history as history,  # noqa: PLC0414
)
from test_socai2_investigation_alert_reference import publish
from test_socai2_investigation_catalog import frozen as frozen  # noqa: PLC0414


@contextmanager
def local_collection(monkeypatch, profile):
    q = pytest.importorskip("qdrant_client")
    client = q.QdrantClient(":memory:")
    name = profile.vector.collection
    client.create_collection(
        name,
        vectors_config=q.models.VectorParams(size=2, distance=q.models.Distance.COSINE),
    )
    effects = []

    async def request(vectors, backend, method, path, body=None, **_):
        assert vectors.profile == profile
        vectors.calls.append({"backend": backend, "method": method})
        if backend == "embedding":
            effects.append(("embed", len(body["input"])))
            return {
                "model": body["model"],
                "embeddings": [[1.0, 0.0] for _ in body["input"]],
            }
        assert backend == "vector"
        if method == "GET":
            cfg = client.get_collection(name).config.params.vectors
            return {
                "result": {
                    "config": {
                        "params": {
                            "vectors": {
                                "size": cfg.size,
                                "distance": cfg.distance.value,
                            }
                        }
                    }
                }
            }
        if path.endswith("/count"):
            return {"result": {"count": client.count(name, exact=True).count}}
        if method == "PUT":
            assert path.endswith("/points?wait=true")
            points = [q.models.PointStruct(**p) for p in body["points"]]
            effects.append(("upsert", len(points)))
            result = client.upsert(name, points=points, wait=True)
            return {"result": {"status": result.status.value}}
        if path.endswith("/delete?wait=true"):
            assert method == "POST" and set(body) == {"points"}
            effects.append(("retire", len(body["points"])))
            result = client.delete(
                name, points_selector=q.models.PointIdsList(**body), wait=True
            )
            return {"result": {"status": result.status.value}}
        if path.endswith("/search"):
            rows = client.query_points(
                name,
                query=body["vector"],
                query_filter=q.models.Filter(**body["filter"]),
                limit=body["limit"],
                score_threshold=body["score_threshold"],
                with_payload=True,
                with_vectors=False,
            )
            return {
                "result": [
                    {"id": s.id, "payload": s.payload, "score": s.score}
                    for s in rows.points
                ]
            }
        assert method == "POST" and path.endswith("/points")
        rows = client.retrieve(
            name, ids=body["ids"], with_payload=True, with_vectors=False
        )
        return {"result": [{"id": s.id, "payload": s.payload} for s in rows]}

    monkeypatch.setattr(Vectors, "request", request)
    try:
        yield effects
    finally:
        client.close()


def feedback(row):
    new_id = str(uuid4())
    row["alert"]["latest_feedback_id"] = new_id
    row["feedback"].update(id=new_id, input_material_id=row["material"]["id"])


async def test_refresh_delta_and_zero_rewrite(history, monkeypatch, tmp_path):
    h = history
    first_id = h.row["alert"]["id"]
    new_id = str(uuid4())
    other = copy.deepcopy(h.row)
    other["alert"]["id"] = new_id
    for field in ("material", "feedback", "triage"):
        other[field]["alert_id"] = new_id
    rows = {first_id: h.row, new_id: other}

    async def read(db, tenant, aid):
        assert db is h and tenant == h.tenant
        return rows.get(aid)

    monkeypatch.setattr(knowledge_history, "source_row", read)
    with local_collection(monkeypatch, h.profile) as effects:
        previous = {**await publish(h), "profile_sha256": h.manifest.profile_sha256}
        first_point = previous["points"][0]["id"]
        reserves = []

        async def apply(previous, additions):
            effects.clear()
            plan, _, raw = await update.prepare(
                h, h.manifest, h.profile, previous, additions
            )
            assert not effects
            result = await update.refresh(
                h,
                h.path,
                h.manifest,
                previous,
                additions,
                plan,
                reserve=reserves.append,
            )
            if raw:
                new = tmp_path / (str(uuid4()) + ".json")
                new.write_bytes(raw)
                monkeypatch.setenv(refs.MANIFEST, str(new))
                h.manifest = refs.load_manifest(
                    expected_sha256=result["next_manifest_sha256"]
                )
            return result

        second = await apply(previous, [new_id])
        assert second["kept"] == 1 and effects == [("embed", 1), ("upsert", 1)]
        unchanged = await apply(second, [])
        assert unchanged["state"] == "unchanged" and not effects and len(reserves) == 1
        feedback(h.row)
        with pytest.raises(SourceUnavailable, match="history_superseded"):
            await refs.current_card(h, h.tenant, h.manifest.sources[0], h.profile)
        replaced = await apply(unchanged, [])
        assert replaced["retire"] == [first_point]
        assert effects == [("embed", 1), ("upsert", 1), ("retire", 1)]
        assert replaced["kept"] == 1
        for row in rows.values():
            current = str(uuid4())
            row["alert"]["latest_material_id"] = current
            row["material"].update(id=current, revision=2)
        empty = await apply(replaced, [])
        assert not empty["points"] and empty["next_manifest_sha256"] is None
        assert effects == [("retire", 2)]
        feedback(h.row)
        active = await apply(empty, [])
        assert (
            len(active["points"]) == 1
            and active["points"][0]["payload"]["material_revision"] == 2
        )
        assert (
            set(active["alert_ids"]) == set(rows)
            and active["points"][0]["id"] != first_point
        )


async def test_refresh_ownership_and_stale_plan(history, monkeypatch):
    h = history
    with local_collection(monkeypatch, h.profile) as effects:
        previous = {**await publish(h), "profile_sha256": h.manifest.profile_sha256}
        effects.clear()
        bad = copy.deepcopy(previous)
        bad["points"][0]["payload"]["tenant_id"] = str(uuid4())
        with pytest.raises(SourceUnavailable, match="history_previous_index_invalid"):
            await update.prepare(h, h.manifest, h.profile, bad, [])
        with pytest.raises(SourceUnavailable, match="history_index_chunk_limit"):
            await update.prepare(
                h,
                h.manifest,
                h.profile,
                previous,
                [str(uuid4()) for _ in range(h.profile.history.max_import_alerts)],
            )
        plan, _, _ = await update.prepare(h, h.manifest, h.profile, previous, [])
        feedback(h.row)
        with pytest.raises(SourceUnavailable, match="history_refresh_plan_changed"):
            await update.refresh(
                h, h.path, h.manifest, previous, [], plan, reserve=h.reservations.append
            )
        assert not effects and len(h.reservations) == 1
        with pytest.raises(SourceUnavailable, match="history_collection_conflict"):
            await update.verify_points(Vectors(h.profile), [])
