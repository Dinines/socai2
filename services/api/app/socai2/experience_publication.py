"""Publish only explicitly reviewed experience as scoped investigation guidance."""

from typing import Annotated
from uuid import UUID

from httpx import TransportError
from pydantic import AwareDatetime, Field, StringConstraints
from sqlalchemy import text

from . import (
    experience_recommendations,
    knowledge_config,
    knowledge_lifecycle,
    knowledge_source,
)
from .baseline_contracts import Actor, Contract
from .baseline_optional_sources import SourceUnavailable
from .baseline_store import BaselineStore, StoreError, digest
from .knowledge_applicability import normalize

Nonblank = Annotated[str, StringConstraints(pattern=r"\S")]


class WithdrawExperience(Contract):
    operation_key: UUID
    document_id: UUID
    version_id: UUID


class PublishExperience(WithdrawExperience):
    recommendation_id: UUID
    source_version: Nonblank
    title: Nonblank
    text: Nonblank
    applicability: list[Nonblank] = Field(min_length=1)
    limitations: list[Nonblank] = Field(min_length=1)
    expires_at: AwareDatetime


class ExperienceReceipt(Contract):
    document_id: UUID
    version_id: UUID
    available: bool


def _options(recommendation, profile):
    choices = set()
    for row in recommendation.sources[0].conditions:
        for name, facet in profile.applicability.facets.items():
            if facet.topic:
                for path in facet.paths:
                    if path.startswith("$.ocsf_json."):
                        value = normalize(
                            row.get(path.removeprefix("$.ocsf_json.")), facet
                        )
                        if value:
                            choices.add(f"{name}={value}")
    return sorted(choices)


def selectable_conditions(recommendation) -> list[str]:
    profile, _ = knowledge_config.load()
    return _options(recommendation, profile)


def with_selectable_conditions(page: experience_recommendations.RecommendationPage):
    if not page.items:
        return page
    try:
        profile, _ = knowledge_config.load()
    except SourceUnavailable:
        # Raw recommendations default to unavailable and remain readable.
        return page
    items = [
        row.model_copy(
            update={
                "selectable_conditions": _options(row, profile),
                "selectable_conditions_available": True,
            }
        )
        for row in page.items
    ]
    return page.model_copy(update={"items": items})


class ExperiencePublications(Contract):
    items: list[ExperienceReceipt]


def _version_id(doc):
    try:
        prefix, version = doc["source_url"].rsplit(":version:", 1)
        if not prefix.startswith(knowledge_lifecycle.EXPERIENCE):
            raise ValueError
        UUID(prefix.removeprefix(knowledge_lifecycle.EXPERIENCE))
        value = UUID(version)
        if f"experience-version:{value}" in doc["tags"]:
            return value
    except (ValueError, TypeError, AttributeError):
        pass
    raise StoreError("experience_version_conflict")


async def publications(store: BaselineStore) -> ExperiencePublications:
    ids = (
        (
            await store.db.execute(
                text("""SELECT id FROM public.aisoc_kb_documents
          WHERE tenant_id=:tenant AND source_url LIKE :prefix ORDER BY created_at,id"""),
                {
                    "tenant": store.tenant_id,
                    "prefix": knowledge_lifecycle.EXPERIENCE + "%",
                },
            )
        )
        .scalars()
        .all()
    )
    docs = await knowledge_lifecycle.documents(store.db, store.tenant_id, ids)
    now = await store.now()
    return ExperiencePublications(
        items=[
            ExperienceReceipt(
                document_id=ident,
                version_id=_version_id(doc),
                available=not knowledge_lifecycle.unavailable(
                    doc, store.tenant_id, now
                ),
            )
            for ident in ids
            if (doc := docs.get(str(ident)))
        ]
    )


async def _current(store, body):
    await store.db.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:tenant),hashtext(:doc))"),
        {"tenant": str(store.tenant_id), "doc": str(body.document_id)},
    )
    doc = (
        await knowledge_lifecycle.documents(
            store.db, store.tenant_id, [body.document_id]
        )
    ).get(str(body.document_id))
    if doc and _version_id(doc) != body.version_id:
        raise StoreError("experience_version_conflict")
    return doc


async def publish(
    store: BaselineStore, body: PublishExperience, actor: Actor, *, vectors=None
) -> ExperienceReceipt:
    identity = {"document_id": body.document_id, "version_id": body.version_id}
    intent = "experience-intent:" + digest(
        {
            "actor": str(actor.user_id),
            "publication": body.model_dump(mode="json", exclude={"operation_key"}),
        }
    )
    operation = f"experience-operation:{body.operation_key}"
    version = f"experience-version:{body.version_id}"
    await store.db.execute(
        text(
            "SELECT pg_advisory_xact_lock(hashtext(:tenant),hashtext('experience-publication'))"
        ),
        {"tenant": str(store.tenant_id)},
    )
    if (
        await store.db.execute(
            text("""SELECT 1 FROM public.aisoc_kb_documents
        WHERE tenant_id=:tenant AND id<>:doc AND tags && CAST(:keys AS text[]) LIMIT 1"""),
            {
                "tenant": store.tenant_id,
                "doc": body.document_id,
                "keys": [operation, version],
            },
        )
    ).scalar():
        raise StoreError("operation_key_conflict")
    doc = await _current(store, body)
    now = await store.now()
    if doc:
        if intent not in doc["tags"]:
            raise StoreError("experience_version_conflict")
        return ExperienceReceipt(
            **identity,
            available=not knowledge_lifecycle.unavailable(doc, store.tenant_id, now),
        )
    if body.expires_at <= now:
        raise StoreError("experience_expired", 422)
    items = (await experience_recommendations.recommendations(store)).items
    item = next((r for r in items if r.id == body.recommendation_id), None)
    if not item or item.version != body.source_version:
        raise StoreError("experience_source_changed")
    if item.review_status != "pending_review":
        raise StoreError("experience_conflicting")
    try:
        profile, fingerprint = knowledge_config.load()
        if not set(body.applicability).issubset(_options(item, profile)):
            raise StoreError("experience_conditions_invalid", 422)
        tags = [
            profile.purposes["investigation_guidance"].tag,
            operation,
            version,
            intent,
            f"experience-source:{item.version}",
            knowledge_lifecycle.EXPIRY
            + knowledge_lifecycle.instant(body.expires_at).isoformat(),
            *(f"experience-assessment:{s.assessment_id}" for s in item.sources),
            *(
                profile.applicability.tag_prefix + condition
                for condition in body.applicability
            ),
        ]
        content = "\n".join(
            [
                "适用条件",
                *body.applicability,
                "使用限制",
                *body.limitations,
                "经验",
                body.text,
            ]
        )
        if len(content) > profile.max_chunk_characters:
            raise StoreError("knowledge_index_content_limit", 422)
        inserted = await store.db.execute(
            text("""INSERT INTO public.aisoc_kb_documents
            (id,tenant_id,title,doc_kind,source_url,content,tags,chunk_index,chunk_total,created_by)
            VALUES (:id,:tenant,:title,'runbook',:url,:content,CAST(:tags AS text[]),0,1,:actor)
            ON CONFLICT (id) DO NOTHING RETURNING id"""),
            {
                "id": body.document_id,
                "tenant": store.tenant_id,
                "title": body.title,
                "url": f"{knowledge_lifecycle.EXPERIENCE}{item.id}:version:{body.version_id}",
                "content": content,
                "tags": tags,
                "actor": str(actor.user_id),
            },
        )
        if not inserted.scalar():
            raise StoreError("experience_version_conflict")
        await knowledge_source.index(
            store.db,
            store.tenant_id,
            [body.document_id],
            vectors=vectors,
            expected_profile_sha256=fingerprint,
        )
    except (SourceUnavailable, TransportError) as exc:
        raise StoreError("experience_index_unavailable", 503) from exc
    if body.expires_at <= await store.now():
        raise StoreError("experience_expired", 422)
    return ExperienceReceipt(**identity, available=True)


async def withdraw(
    store: BaselineStore, body: WithdrawExperience, actor: Actor
) -> ExperienceReceipt:
    doc = await _current(store, body)
    if not doc:
        raise StoreError("experience_not_found", 404)
    if doc["available"]:
        await knowledge_lifecycle.set_availability(
            store,
            body.document_id,
            available=False,
            operation_key=body.operation_key,
            expected_version=knowledge_lifecycle.version(doc),
        )
    return ExperienceReceipt(
        document_id=body.document_id, version_id=body.version_id, available=False
    )
