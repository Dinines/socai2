"""Explicit knowledge retrieval profile; no inferred backend or model space."""
import hashlib
import json
import os
from pathlib import Path
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    ValidationError,
    model_validator,
)

from .baseline_optional_sources import SourceUnavailable


class Config(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Embedding(Config):
    protocol: Literal["ollama", "openai"] = "ollama"
    url: HttpUrl
    model: str = Field(min_length=1)
    dimension: int = Field(gt=0)
    timeout_seconds: int = Field(gt=0)
    options: dict

    @model_validator(mode="after")
    def protocol_options(self):
        if self.protocol == "openai" and self.options:
            raise ValueError("knowledge_openai_options_must_be_empty")
        return self


class Vector(Config):
    url: HttpUrl
    collection: str = Field(pattern=r"^[A-Za-z0-9_-]+$")
    api_key_file: str | None
    timeout_seconds: int = Field(gt=0)


class Purpose(Config):
    label: str
    template: str
    doc_kinds: list[str] = Field(min_length=1)
    tag: str
    limit: int = Field(gt=0)
    candidate_limit: int = Field(gt=0)
    score_threshold: float = Field(ge=-1, le=1)
    use: str


class Topics(Config):
    material_paths: list[str] = Field(min_length=1)
    label_paths: list[str]
    max_value_characters: int = Field(gt=0)
    max_query_characters: int = Field(gt=0)
    max_queries: int = Field(gt=0)


class NetworkActivity(Config):
    """Explicit network comparison fields. These are never free-form query text."""

    class_uid: Literal[4001]
    activity_ids: list[int] = Field(min_length=1)
    status_ids: list[int] = Field(min_length=1)
    protocol_names: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def known_fields(self):
        if (
            any(not 1 <= i <= 7 for i in self.activity_ids)
            or any(not 1 <= i < 99 for i in self.status_ids)
            or any(not v or v != v.strip().casefold() or v in {"other", "unknown"}
                   for v in self.protocol_names)
        ):
            raise ValueError("history_network_conditions_invalid")
        return self


class History(Config):
    source: Literal["document", "alert_reference"] = "document"
    lookback_days: int = Field(gt=0)
    max_import_alerts: int = Field(gt=0)
    max_card_characters: int = Field(gt=0)
    observation_paths: list[str] = Field(min_length=1)
    network_activity: NetworkActivity | None = None
    sync_after_adopted_triage: bool = False
    sync_timeout_seconds: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def synchronization_limit(self):
        if self.source == "alert_reference" and self.sync_after_adopted_triage:
            raise ValueError("history_reference_sync_forbidden")
        if self.sync_after_adopted_triage and self.sync_timeout_seconds is None:
            raise ValueError("history_sync_timeout_required")
        return self


class Facet(Config):
    paths: list[str] = Field(min_length=1)
    normalization: Literal["exact", "casefold", "basename_casefold"]
    topic: bool


class Applicability(Config):
    tag_prefix: str = Field(min_length=1)
    generic_tag: str = Field(min_length=1)
    facets: dict[str, Facet] = Field(min_length=1)


class Hybrid(Config):
    weights: dict[Literal["vector", "keyword", "exact_ioc"], float] = Field(min_length=2)

    @model_validator(mode="after")
    def valid_weights(self):
        import math
        if "vector" not in self.weights or any(not math.isfinite(w) or w <= 0 for w in self.weights.values()):
            raise ValueError("knowledge_channel_weight_invalid")
        return self


class Profile(Config):
    hybrid: Hybrid | None = None
    version: Literal["socai2.case-knowledge.v1"]
    embedding: Embedding
    vector: Vector
    purposes: dict[str, Purpose]
    topics: Topics
    max_index_chunks: int = Field(gt=0)
    max_chunk_characters: int = Field(gt=0)
    history: History | None = None
    applicability: Applicability

    @model_validator(mode="after")
    def network_scope(self):
        if self.history and self.history.network_activity:
            topic = self.applicability.facets.get("ocsf.class_uid")
            if (
                self.history.source != "alert_reference"
                or not topic or not topic.topic or topic.normalization != "exact"
                or topic.paths != ["$.ocsf_json.class_uid"]
                or not {"$.ocsf_json.src_endpoint", "$.ocsf_json.dst_endpoint"}.issubset(
                    self.history.observation_paths)
            ):
                raise ValueError("history_network_scope_invalid")
        return self


def configured():
    return bool(os.environ.get("SOCAI2_KNOWLEDGE_PROFILE", "").strip())


def load(*, profile_path: str | None = None):
    """Load the shared profile unless the caller has selected an absolute file."""
    try:
        if profile_path is None:
            path = Path(os.environ["SOCAI2_KNOWLEDGE_PROFILE"])
        else:
            path = Path(profile_path)
            if not path.is_absolute():
                raise ValueError
        raw = path.read_bytes()
        profile = Profile.model_validate_json(raw)
        required = {"technical_explanation", "investigation_guidance"}
        if not required <= set(profile.purposes) <= required | {"historical_case_reference"}:
            raise ValueError
        if ("historical_case_reference" in profile.purposes) != (profile.history is not None):
            raise ValueError
        if profile.history and profile.history.source == "alert_reference":
            if not profile_path or profile_path != os.environ.get("SOCAI2_INVESTIGATION_HISTORY_PROFILE"):
                raise ValueError
            if "other" not in profile.purposes["historical_case_reference"].doc_kinds:
                raise ValueError
            if configured():
                shared, _ = load()
                if shared.vector.collection == profile.vector.collection:
                    raise ValueError
        if any(p.template.count("{topic}") != 1 for p in profile.purposes.values()):
            raise ValueError
        if any(p.candidate_limit < p.limit for p in profile.purposes.values()):
            raise ValueError
        return profile, hashlib.sha256(raw).hexdigest()
    except (KeyError, OSError, ValueError, ValidationError):
        raise SourceUnavailable("knowledge_profile_missing_or_invalid") from None


def content_hash(row):
    # Metadata participates too: changed purpose tags or source URLs invalidate an index hit.
    fields = {key: row[key] for key in (
        "id", "tenant_id", "title", "doc_kind", "source_url", "tags", "chunk_index", "chunk_total", "content")}
    return hashlib.sha256(json.dumps(fields, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()


def at(value, path):
    for part in path.removeprefix("$.").split("."):
        if not isinstance(value, dict):
            return None
        value = value.get(part)
    return value


def selectors(context, materials, profile):
    from .knowledge_applicability import material_facets
    found = []
    extras = {}
    if profile.hybrid:
        from .knowledge_channels import selectors_by_member
        extras = selectors_by_member(context, profile.hybrid.weights)
    for aid, alert in sorted(context.alerts.items()):
        material = materials.get(aid) or {}
        terms, paths = [], []
        for role, data, configured_paths in (
            ("observation", material, profile.topics.material_paths),
            ("source_label", {"alert": alert.alert, "material": material}, profile.topics.label_paths),
        ):
            for path in configured_paths:
                value = at(data, path)
                if not isinstance(value, str) or not value.strip():
                    continue
                original = value.strip()
                term = original[:profile.topics.max_value_characters]
                terms.append(f"{role} {path}={term}")
                paths.append({"alert_id": aid, "material_id": str(material["id"]) if material.get("id") else None, "source_path": path,
                    "role": role, "original_characters": len(original), "query_text_truncated": term != original})
        if not terms:
            continue
        facets = material_facets(material, profile)
        for name, purpose in profile.purposes.items():
            history_filter = {}
            if name == "historical_case_reference":
                from datetime import datetime, timedelta
                start = getattr(getattr(context, "scope", None), "window_start", None)
                if start is None or not any(facets.get(k) for k, f in profile.applicability.facets.items() if f.topic):
                    continue
                start = datetime.fromisoformat(start) if isinstance(start, str) else start
                history_filter = {"event_start": (start - timedelta(days=profile.history.lookback_days)).isoformat(),
                    "event_before": start.isoformat()}
            query = purpose.template.replace("{topic}", "\n".join(terms))
            found.append({**(extras.get(aid, {}) if name != "historical_case_reference" else {}), "object_key": f"knowledge:{aid}:{name}", "namespace": alert.alert["source_namespace"],
                "object_type": "knowledge_topic", "value": query, "ioc_type": None, "alert_ids": [aid],
                "source_paths": list(paths), "purpose": name, "purpose_label": purpose.label,
                "filters": {"doc_kinds": purpose.doc_kinds, "tag": purpose.tag, **history_filter},
                "facets": facets, "candidate_limit": purpose.candidate_limit,
                "limit": purpose.limit, "score_threshold": purpose.score_threshold, "use": purpose.use})
    merged = {}
    for key in found:
        signature = json.dumps({k: key[k] for k in ("purpose", "value", "namespace", "filters", "facets", "keyword_terms", "ioc_tags") if k in key}, sort_keys=True)
        if signature not in merged:
            merged[signature] = key
        else:
            merged[signature]["alert_ids"].extend(key["alert_ids"])
            merged[signature]["source_paths"].extend(key["source_paths"])
    scopes = business_question_scopes(getattr(context, "questions", ()))
    # All topics in this call have the same exclusions. Attach the list once
    # after grouping, so every signature need not encode the whole Case.
    excluded = sorted(context.alerts)
    for key in merged.values():
        if key["purpose"] == "historical_case_reference":
            key["filters"]["exclude_alert_ids"] = excluded
        if key["purpose"] == "investigation_guidance":
            key["question_scopes"] = [{"question_id": qid, "alert_ids": sorted(shared)}
                                      for qid, members in scopes.items() if (shared := members.intersection(key["alert_ids"]))]
    return list(merged.values())


def business_question_scopes(questions):
    return {q.id: set(map(str, q.scope.alert_ids)) for q in questions if q.id != "coverage"}
