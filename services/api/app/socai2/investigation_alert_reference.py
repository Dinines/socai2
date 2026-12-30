"""Tenant-bound historical alert pointers. No access to the knowledge document table."""

import hashlib
import json
import math
import os
from datetime import datetime, timedelta
from pathlib import Path
from uuid import UUID

from pydantic import Field

from . import investigation_network_reference as network
from . import knowledge_config, knowledge_history
from .baseline_optional_sources import SourceUnavailable
from .baseline_store import digest
from .knowledge_applicability import check, normalize
from .knowledge_vectors import Vectors

MODE = "alert_reference"
PURPOSE = knowledge_history.PURPOSE
PROFILE = "SOCAI2_INVESTIGATION_HISTORY_PROFILE"
MANIFEST = "SOCAI2_INVESTIGATION_HISTORY_MANIFEST"

# Only comparable business leaves may be embedded. Neither a configured parent
# nor a new label or identifier path automatically becomes an embedding input.
OBSERVATIONS = {
    "$.ocsf_json.process.name",
    "$.ocsf_json.activity.action",
    "$.ocsf_json.device.os.name",
    "$.ocsf_json.metadata.product.name",
}


class Source(knowledge_config.Config):
    alert_id: UUID
    material_id: UUID
    material_revision: int = Field(ge=1)
    material_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    triage_id: UUID | None
    feedback_id: UUID | None


class Manifest(knowledge_config.Config):
    tenant_id: UUID
    collection: str
    profile_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    sources: list[Source] = Field(min_length=1)

    def authorized(self, tenant, profile, fingerprint):
        sources = {str(item.alert_id): item for item in self.sources}
        if (
            tenant != self.tenant_id
            or self.collection != profile.vector.collection
            or self.profile_sha256 != fingerprint
            or not profile.history
            or profile.history.source != MODE
            or len(sources) != len(self.sources)
            or len(sources) > profile.history.max_import_alerts
            or any(s.triage_id is None and s.feedback_id is None for s in self.sources)
        ):
            raise SourceUnavailable("history_manifest_mismatch")
        return sources


def load_manifest(*, expected_sha256=None):
    try:
        path = Path(os.environ[MANIFEST])
        if not path.is_absolute():
            raise ValueError
        raw = path.read_bytes()
        if (
            expected_sha256 is not None
            and hashlib.sha256(raw).hexdigest() != expected_sha256
        ):
            raise ValueError
        return Manifest.model_validate_json(raw)
    except (KeyError, ValueError, OSError):
        raise SourceUnavailable("history_manifest_invalid") from None


def selected_profile(path, fingerprint):
    profile, current = knowledge_config.load(profile_path=path)
    if current != fingerprint or not profile.history or profile.history.source != MODE:
        raise SourceUnavailable("knowledge_profile_changed")
    return profile


def observation(material, profile):
    """Index and search use the same normalized, bounded scalar projection."""
    facets, leaves = {}, {}
    for name, facet in profile.applicability.facets.items():
        for path in facet.paths:
            if path not in OBSERVATIONS or not any(
                path == root or path.startswith(root + ".")
                for root in profile.history.observation_paths
            ):
                continue
            value = normalize(knowledge_config.at(material, path), facet)
            if not value:
                continue
            if len(value) > profile.topics.max_value_characters:
                raise SourceUnavailable("history_observation_too_large")
            leaves[path] = value
            facets.setdefault(name, set()).add(value)
    if not any(profile.applicability.facets[name].topic for name in facets):
        return network.project(material, profile)
    text = json.dumps(leaves, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    if len(text) > profile.topics.max_query_characters:
        raise SourceUnavailable("history_observation_too_large")
    return text, {name: sorted(values) for name, values in facets.items()}


def selectors(materials, window_start, profile, gaps):
    purpose = profile.purposes[PURPOSE]
    window = {
        "event_start": (
            window_start - timedelta(days=profile.history.lookback_days)
        ).isoformat(),
        "event_before": window_start.isoformat(),
        "doc_kinds": purpose.doc_kinds,
    }
    merged = {}
    for aid, material in sorted(materials.items()):
        try:
            text, facets = observation(material, profile)
        except SourceUnavailable as exc:
            gaps.append({"reason": str(exc), "alert_ids": [aid]})
            continue
        # Identical service ports can represent different actions or outcomes.
        key = merged.setdefault(
            (text, digest(facets)),
            {
                "observation": text,
                "facets": facets,
                "alert_ids": [],
                "purpose": PURPOSE,
                "filters": dict(window),
                "limit": purpose.limit,
                "candidate_limit": purpose.candidate_limit,
                "score_threshold": purpose.score_threshold,
            },
        )
        key["alert_ids"].append(aid)
    return list(merged.values())


def _query_text(key, profile):
    """Only a canonical observation from the dedicated selector may reach embed."""
    try:
        if key["purpose"] == PURPOSE and network.PORT in key["facets"]:
            return network.query_text(key, profile)
        material = {}
        for path, value in json.loads(key["observation"]).items():
            if path not in OBSERVATIONS or not isinstance(value, str):
                raise ValueError
            parts = path.removeprefix("$.").split(".")
            parent = material
            for component in parts[:-1]:
                parent = parent.setdefault(component, {})
            parent[parts[-1]] = value
        text, facets = observation(material, profile)
        if (
            key["purpose"] != PURPOSE
            or text != key["observation"]
            or facets != key["facets"]
        ):
            raise ValueError
        return text
    except (AttributeError, KeyError, TypeError, ValueError, IndexError, OverflowError):
        raise SourceUnavailable("history_selector_invalid") from None


def point(tenant, card, profile, fingerprint):
    source = card["source"]
    return {
        "id": str(knowledge_history.document_id(tenant, card)),
        "payload": {
            "source_mode": MODE,
            "profile_sha256": fingerprint,
            "content_sha256": digest(card),
            "tenant_id": str(tenant),
            "embedding_model": profile.embedding.model,
            "dimension": profile.embedding.dimension,
            "purposes": [PURPOSE],
            "doc_kind": "other",
            "event_epoch": datetime.fromisoformat(
                card["event"]["event_time"]
            ).timestamp(),
            "source_alert_id": source["alert_id"],
            **{k: v for k, v in source.items() if k != "alert_id"},
        },
    }


async def latest_card(service, tenant, alert_id, profile):
    async with service.transaction(tenant, readonly=True) as store:
        row = await knowledge_history.source_row(store.db, tenant, str(alert_id))
    if row is None:
        raise SourceUnavailable("history_source_missing")
    if str(row["alert"]["id"]) != str(alert_id) or str(
        row["alert"]["tenant_id"]
    ) != str(tenant):
        raise SourceUnavailable("history_superseded")
    if any(
        row["alert"].get(f"latest_{kind}_id") != (row[kind] or {}).get("id")
        for kind in ("material", "triage", "feedback")
    ):
        # Missing joins or contradictory ownership are not evidence to retire a point.
        raise SourceUnavailable("history_superseded")
    return row, knowledge_history.card_from(row, profile)


async def current_card(service, tenant, source, profile):
    row, card = await latest_card(service, tenant, source.alert_id, profile)
    if card["source"] != source.model_dump(mode="json"):
        raise SourceUnavailable("history_superseded")
    return row, card


def _authorized_hit(hit, approved, tenant, key, profile):
    payload = hit.get("payload")
    if not isinstance(payload, dict):
        raise SourceUnavailable("history_point_invalid")
    aid = payload.get("source_alert_id")
    source = approved.get(aid) if isinstance(aid, str) else None
    if not source:
        raise SourceUnavailable("history_source_not_allowed")
    filters = key["filters"]
    epoch = payload.get("event_epoch")
    score = hit.get("score")
    if (
        payload.get("tenant_id") != str(tenant)
        or payload.get("source_mode") != MODE
        or payload.get("purposes") != [PURPOSE]
        or payload.get("doc_kind") != "other"
        or payload.get("profile_sha256") != key["profile_sha256"]
        or payload.get("embedding_model") != profile.embedding.model
        or payload.get("dimension") != profile.embedding.dimension
        or any(
            payload.get(k) != v
            for k, v in source.model_dump(mode="json", exclude={"alert_id"}).items()
        )
        or aid in filters["exclude_alert_ids"]
        or type(epoch) not in (int, float)
        or not datetime.fromisoformat(filters["event_start"]).timestamp()
        <= epoch
        < datetime.fromisoformat(filters["event_before"]).timestamp()
        or type(score) not in (float, int)
        or not math.isfinite(score)
        or score < key["score_threshold"]
    ):
        raise SourceUnavailable("history_hit_outside_scope")
    return source


async def _rebuild(service, tenant, hit, approved, key, profile):
    source = _authorized_hit(hit, approved, tenant, key, profile)
    row, card = await current_card(service, tenant, source, profile)
    expected = point(tenant, card, profile, key["profile_sha256"])
    if hit.get("id") != expected["id"] or hit["payload"] != expected["payload"]:
        raise SourceUnavailable("history_point_mismatch")
    if not knowledge_history.in_scope(card, key["filters"]):
        raise SourceUnavailable("history_hit_outside_scope")
    usable = knowledge_history.eligible_at(row,key.get("as_of"))
    if "usable_saved_judgment" not in usable.values():
        raise SourceUnavailable("history_no_eligible_assessment")
    card = knowledge_history.eligible_card(card, "current", usable)
    comparison = card
    network_observation = None
    if network.PORT in key["facets"]:
        _, actual = observation(row["material"], profile)
        comparison = network.comparison_card(card, row["material"], key, actual)
        network_observation = {
            "field": network.PORT,
            "value": knowledge_config.at(row["material"], network.PORT_PATH),
        }
    applicability = check(key, {}, profile, comparison)
    if applicability["state"] != "applicable":
        raise SourceUnavailable("history_" + applicability["reason"])
    return {
        "source_mode": MODE,
        "record_id": expected["id"],
        "content_sha256": expected["payload"]["content_sha256"],
        "similarity": hit["score"],
        "purpose": PURPOSE,
        "query_alert_ids": key["alert_ids"],
        "applicability": applicability,
        **({"network_observation": network_observation} if network_observation else {}),
        "record": {
            "history": {k: v for k, v in card.items() if k not in {"triage", "feedback"}},
            "triage": card["triage"],
            "feedback": card["feedback"],
        },
    }


async def query(service, tenant, key, path, manifest):
    if not path or path != os.environ.get(PROFILE) or key.get("purpose") != PURPOSE:
        raise SourceUnavailable("history_selector_invalid")
    profile = selected_profile(path, key["profile_sha256"])
    approved = manifest.authorized(tenant, profile, key["profile_sha256"])
    text = _query_text(key, profile)
    vectors = Vectors(profile)
    await vectors.check()
    (vector,) = await vectors.embed([text])
    hits = await vectors.search(tenant, key, vector)
    rows, candidates = [], []
    truncated = len(hits) >= key["candidate_limit"]
    for hit in hits:
        try:
            row = await _rebuild(service, tenant, hit, approved, key, profile)
        except SourceUnavailable as exc:
            candidates.append({"reason": str(exc)})
            continue
        if len(rows) >= key["limit"]:
            truncated = True
            break
        rows.append(row)
    return rows, {
        "truncated": truncated,
        "candidates": candidates,
        "calls": vectors.calls,
    }
