"""Refresh a bounded inventory of authorized alert references while its single writer owns the collection."""

import hashlib
import json
from uuid import NAMESPACE_URL, UUID, uuid5

from . import investigation_alert_reference as refs
from . import knowledge_history
from .baseline_optional_sources import SourceUnavailable
from .investigation_alert_index import inspect_points
from .knowledge_vectors import Vectors

VERSION = "socai2.alert-reference-refresh.v1"


def require(condition, code="history_previous_index_invalid"):
    if not condition:
        raise SourceUnavailable(code)


def _ids(items):
    require(isinstance(items, list) and all(type(i) is str for i in items))
    try:
        require(all(str(UUID(i)) == i for i in items) and len(items) == len(set(items)))
    except ValueError:
        raise SourceUnavailable("history_refresh_range_invalid") from None
    return items


def _scope(manifest, profile, prior, additions):
    """Only a verified receipt may carry forward temporarily ineligible alert identities."""
    tenant = manifest.tenant_id
    approved = manifest.authorized(tenant, profile, manifest.profile_sha256)
    require(prior["profile_sha256"] == manifest.profile_sha256)
    require(prior["state"] in {"completed", "partial", "unchanged"})
    previous = list(approved)
    if "version" in prior:
        require(
            prior["version"] == VERSION
            and prior["tenant_id"] == str(tenant)
            and prior["collection"] == manifest.collection
        )
        previous = _ids(prior["alert_ids"])
        require(set(approved) <= set(previous))
    ids = list(dict.fromkeys([*previous, *_ids(additions)]))
    limit = min(profile.max_index_chunks, profile.history.max_import_alerts)
    require(len(ids) <= limit, "history_index_chunk_limit")
    points = prior["points"]
    require(isinstance(points, list) and len(points) <= len(approved))
    seen = set()
    for point in points:
        payload = point["payload"]
        aid = payload["source_alert_id"]
        require(aid in approved and aid not in seen)
        seen.add(aid)
        content = payload["content_sha256"]
        require(
            point["id"]
            == str(
                uuid5(NAMESPACE_URL, f"{knowledge_history.SCHEMA}:{tenant}:{content}")
            )
            and payload["source_mode"] == refs.MODE
            and payload["tenant_id"] == str(tenant)
            and payload["profile_sha256"] == manifest.profile_sha256
            and payload["doc_kind"] == "other"
            and payload["purposes"] == [refs.PURPOSE]
            and payload["embedding_model"] == profile.embedding.model
            and payload["dimension"] == profile.embedding.dimension
            and all(
                payload[k] == v
                for k, v in approved[aid]
                .model_dump(mode="json", exclude={"alert_id"})
                .items()
            )
        )
    return ids


async def verify_points(vectors, points):
    if points:
        await inspect_points(vectors, points, empty=False)
    else:
        await vectors.check()
        response = await vectors.request(
            "vector", "POST", vectors.collection + "/points/count", {"exact": True}
        )
        require(response["result"]["count"] == 0, "history_collection_conflict")


async def prepare(service, manifest, profile, prior, additions):
    """Return pointer-only metadata for review. Embedding inputs remain in memory only."""
    tenant = manifest.tenant_id
    ids = _scope(manifest, profile, prior, additions)
    sources, points, gaps, texts = [], [], [], []
    previous = {p["id"]: p for p in prior["points"]}
    changes = []
    for aid in ids:
        try:
            row, card = await refs.latest_card(service, tenant, UUID(aid), profile)
            text, _ = refs.observation(row["material"], profile)
        except SourceUnavailable as exc:
            # A wrong database, foreign alert or inconsistent read must not authorize a deletion.
            if str(exc) not in {
                "history_complete_material_missing",
                "history_event_time_missing",
                "history_assessment_missing",
                "history_aligned_usable_assessment_missing",
                "history_card_exceeds_limit",
                "history_topic_missing",
                "history_observation_too_large",
            }:
                raise
            gaps.append({"alert_id": aid, "reason": str(exc)})
            continue
        point = refs.point(tenant, card, profile, manifest.profile_sha256)
        sources.append(refs.Source.model_validate_json(json.dumps(card["source"])))
        points.append(point)
        if point["id"] in previous:
            require(previous[point["id"]] == point, "history_point_mismatch")
        else:
            changes.append(point["id"])
            texts.append(text)
    target = manifest.model_copy(update={"sources": sources}) if sources else None
    if target:
        target.authorized(tenant, profile, manifest.profile_sha256)
    raw = target.model_dump_json().encode() if target else None
    current = {p["id"] for p in points}
    retire = [key for key in previous if key not in current]
    return (
        {
            "version": VERSION,
            "tenant_id": str(tenant),
            "collection": manifest.collection,
            "profile_sha256": manifest.profile_sha256,
            "alert_ids": ids,
            "points": points,
            "gaps": gaps,
            "upsert": changes,
            "retire": retire,
            "kept": len(points) - len(changes),
            "next_manifest_sha256": hashlib.sha256(raw).hexdigest() if raw else None,
        },
        texts,
        raw,
    )


async def refresh(
    service, path, manifest, prior, additions, expected, *, reserve, reload=None
):
    """Recheck both sides before writing. Never remove an unverified or foreign point."""
    profile = refs.selected_profile(path, manifest.profile_sha256)
    plan, texts, raw = await prepare(service, manifest, profile, prior, additions)
    require(plan == expected, "history_refresh_plan_changed")
    vectors = Vectors(profile)
    old = prior["points"]
    await verify_points(vectors, old)
    additions_set = set(plan["upsert"])
    changed = [p for p in plan["points"] if p["id"] in additions_set]
    drops = plan["retire"]
    if changed or drops:
        embeddings = await vectors.embed(texts) if changed else []
        request = [{**p, "vector": v} for p, v in zip(changed, embeddings, strict=True)]
        refs.selected_profile(path, manifest.profile_sha256)
        require(
            (reload() if reload else refs.load_manifest()) == manifest
            and (await prepare(service, manifest, profile, prior, additions))
            == (plan, texts, raw),
            "history_source_changed",
        )
        await verify_points(vectors, old)
        reserve(plan)
        if request:
            await vectors.put(request)
            await verify_points(vectors, [*old, *changed])
        if drops:
            result = await vectors.request(
                "vector",
                "POST",
                vectors.collection + "/points/delete?wait=true",
                {"points": drops},
            )
            require(
                result.get("result", {}).get("status") == "completed",
                "history_retire_unconfirmed",
            )
        await verify_points(vectors, plan["points"])
    state = (
        "partial" if plan["gaps"] else "completed" if changed or drops else "unchanged"
    )
    return {**plan, "state": state, "calls": vectors.calls}
