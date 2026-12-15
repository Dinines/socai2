"""One writer for an explicitly handed-off empty alert reference collection."""

from . import investigation_alert_reference as references
from .baseline_optional_sources import SourceUnavailable
from .knowledge_vectors import Vectors


async def prepare(service, manifest, profile):
    """All source reads are scoped, version-bound and read-only, including rechecks."""
    tenant = manifest.tenant_id
    sources = manifest.authorized(tenant, profile, manifest.profile_sha256)
    if len(sources) > profile.max_index_chunks:
        raise SourceUnavailable("history_index_chunk_limit")
    points, texts, gaps = [], [], []
    for source in sources.values():
        try:
            row, card = await references.current_card(service, tenant, source, profile)
            text, _ = references.observation(row["material"], profile)
        except SourceUnavailable as exc:
            gaps.append({"alert_id": str(source.alert_id), "reason": str(exc)})
            continue
        points.append(references.point(tenant, card, profile, manifest.profile_sha256))
        texts.append(text)
    return points, texts, gaps


async def inspect_points(vectors, points, *, empty):
    """Check existing space and exact ownership. Never create or clear a collection."""
    await vectors.check()
    expected = {p["id"]: p["payload"] for p in points}
    if not expected or len(expected) != len(points):
        raise SourceUnavailable("history_index_invalid_plan")
    result = await vectors.request(
        "vector", "POST", vectors.collection + "/points/count", {"exact": True}
    )
    if result["result"]["count"] != (0 if empty else len(expected)):
        raise SourceUnavailable("history_collection_conflict")
    result = await vectors.request(
        "vector",
        "POST",
        vectors.collection + "/points",
        {"ids": list(expected), "with_payload": True, "with_vector": False},
    )
    rows = result["result"]
    if (
        not isinstance(rows, list)
        or len(rows) != (0 if empty else len(expected))
        or {str(p["id"]): p["payload"] for p in rows} != ({} if empty else expected)
    ):
        raise SourceUnavailable("history_points_mismatch")


async def index_once(service, path, manifest, *, reserve):
    """Persist the caller's exclusive intent before the sole point write."""
    profile = references.selected_profile(path, manifest.profile_sha256)
    points, texts, gaps = await prepare(service, manifest, profile)
    if not points:
        return {"state": "not_attempted", "gaps": gaps}
    vectors = Vectors(profile)
    await inspect_points(vectors, points, empty=True)
    embeddings = await vectors.embed(texts)
    references.selected_profile(path, manifest.profile_sha256)
    if references.load_manifest() != manifest or await prepare(
        service, manifest, profile
    ) != (points, texts, gaps):
        raise SourceUnavailable("history_source_changed")
    await inspect_points(vectors, points, empty=True)
    request = [
        {**item, "vector": vector}
        for item, vector in zip(points, embeddings, strict=True)
    ]
    reserve({"points": points, "gaps": gaps, "calls": vectors.calls})
    await vectors.put(request)
    await inspect_points(vectors, points, empty=False)
    return {
        "state": "partial" if gaps else "completed",
        "points": points,
        "gaps": gaps,
        "calls": vectors.calls,
    }
