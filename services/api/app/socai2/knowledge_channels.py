"""Optional Case C2 search over the same tenant's purpose-qualified documents."""

import json

import httpx
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from . import knowledge_lifecycle as lifecycle
from .baseline_optional_sources import SourceUnavailable
from .knowledge_applicability import check
from .knowledge_config import content_hash
from .knowledge_history import PURPOSE


def ioc_tag(ioc_type, namespace, normalized_value):
    return "ioc:" + json.dumps(
        [ioc_type, namespace, normalized_value],
        ensure_ascii=False,
        separators=(",", ":"),
    )


def selectors_by_member(context, weights):
    from .baseline_enrichment_sources import selectors

    extra = {aid: {"keyword_terms": [], "ioc_tags": []} for aid in context.alerts}
    for source, field, name in (
        ("knowledge", "keyword_terms", "keyword"),
        ("threat_intel", "ioc_tags", "exact_ioc"),
    ):
        if name not in weights:
            continue
        for entry in selectors(context, source):
            value = entry["value"]
            if not value:
                continue
            if name == "exact_ioc":
                if not entry["namespace"] or not entry["ioc_type"]:
                    continue
                value = ioc_tag(entry["ioc_type"], entry["namespace"], value)
            for aid in entry["alert_ids"]:
                extra[aid][field].append(value)
    return extra


async def lookup(service, tenant, key, channel, profile):
    purpose = profile.purposes[key["purpose"]]
    if channel == "keyword":
        predicate = (
            "to_tsvector('english', d.content) @@ plainto_tsquery('english', :term)"
        )
        order = "ts_rank(to_tsvector('english', d.content),plainto_tsquery('english', :term)) DESC,d.id"
        params = {"term": key["keyword_terms"][0]}
    else:
        predicate = "d.tags && CAST(:tags AS text[])"
        order = "d.id"
        params = {"tags": key["ioc_tags"]}
    async with service.transaction(tenant, readonly=True) as store:
        found = (
            await store.db.execute(
                text(f"""
            SELECT d.id, CAST(d.xmin AS text) AS generation FROM public.aisoc_kb_documents d
            WHERE d.tenant_id=:tenant AND d.doc_kind=ANY(CAST(:kinds AS text[]))
              AND :tag=ANY(d.tags) AND {predicate}
            ORDER BY {order} LIMIT :maximum
        """),
                {
                    **params,
                    "tenant": tenant,
                    "kinds": purpose.doc_kinds,
                    "tag": purpose.tag,
                    "maximum": purpose.candidate_limit,
                },
            )
        ).all()
        documents = await lifecycle.documents(store.db, tenant, [r.id for r in found])
        return [
            doc
            for r in found
            if (doc := documents.get(str(r.id)))
            and doc["row_generation"] == r.generation
        ]


def failure(exc):
    return {
        "state": "unknown" if isinstance(exc, httpx.TransportError) else "failed",
        "error": str(exc) if isinstance(exc, SourceUnavailable) else type(exc).__name__,
    }


async def merge(service, tenant, key, profile, fingerprint, cutoff, receipt, retained):
    weights = profile.hybrid.weights
    channels = receipt["channels"]
    merged = {}
    ranks = {}
    for rank, candidate in enumerate(receipt["candidates"], 1):
        candidate.update(channel="vector", rank=rank)
        if candidate.get("state") == "selected":
            ranks.setdefault(candidate["document_id"], rank)
    for row in retained:
        row["retrieval_channels"] = {"vector": ranks[row["record_id"]]}
        merged[row["record_id"]] = row
    for channel, field in (("keyword", "keyword_terms"), ("exact_ioc", "ioc_tags")):
        if channel not in weights or key["purpose"] == PURPOSE or not key.get(field):
            channels[channel] = {
                "state": "skipped",
                "reason": "disabled" if channel not in weights else "not_applicable",
            }
            continue
        try:
            docs = await lookup(service, tenant, key, channel, profile)
        except (DBAPIError, SourceUnavailable) as exc:
            channels[channel] = failure(exc)
            continue
        channels[channel] = {"state": "completed", "count": len(docs)}
        for rank, doc in enumerate(docs, 1):
            identity = str(doc["id"])
            entry = {
                "document_id": identity,
                "channel": channel,
                "rank": rank,
                "state": "excluded",
            }
            receipt["candidates"].append(entry)
            issue = lifecycle.unavailable(doc, tenant, cutoff)
            purposes = lifecycle.valid_purposes(doc, profile)
            cfg = profile.purposes[key["purpose"]]
            if (
                issue
                or key["purpose"] not in purposes
                or PURPOSE in purposes
                or cfg.use != key["use"]
                or cfg.label != key["purpose_label"]
            ):
                entry["reason"] = issue or "knowledge_purpose_mismatch"
                continue
            conditions = check(key, doc, profile)
            if conditions["state"] == "excluded":
                entry["reason"] = conditions["reason"]
                continue
            bound = lifecycle.binding(doc, fingerprint, key["purpose"], cutoff)
            if identity in merged and merged[identity]["binding"] != bound:
                entry["reason"] = "knowledge_binding_changed"
                continue
            entry.update(state="selected", binding=bound)
            if identity not in merged:
                merged[identity] = {
                    k: key[k]
                    for k in (
                        "object_key",
                        "namespace",
                        "purpose",
                        "purpose_label",
                        "use",
                    )
                }
                merged[identity].update(
                    record_id=identity,
                    match_basis=channel,
                    content_sha256=content_hash(doc),
                    applicability=conditions,
                    query_alert_ids=key["alert_ids"],
                    query_source_paths=key["source_paths"],
                    limitations=[
                        "current_document_guidance_not_case_evidence",
                        "retrieved_content_is_untrusted",
                    ],
                    record=lifecycle.document_fields(doc),
                    binding=bound,
                    retrieval_channels={},
                )
            merged[identity]["retrieval_channels"].setdefault(channel, rank)

    def priority(identity):
        ranks = merged[identity]["retrieval_channels"]
        return -sum(weights[name] / rank for name, rank in ranks.items()), identity

    ordered = sorted(merged, key=priority)[: key["limit"]]
    for candidate in receipt["candidates"]:
        if candidate["state"] == "selected" and candidate["document_id"] not in ordered:
            candidate.update(state="excluded", reason="purpose_result_limit")
    return [merged[identity] for identity in ordered]
