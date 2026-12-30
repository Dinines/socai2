"""Purpose-specific C2 knowledge, frozen as guidance rather than case evidence."""
import asyncio
import math
from uuid import UUID

import httpx
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError

from . import knowledge_history as history
from . import knowledge_lifecycle as lifecycle
from .baseline_optional_sources import SourceUnavailable
from .knowledge_applicability import check as applicability
from .knowledge_config import content_hash, load, selectors
from .knowledge_vectors import Vectors

LIMITATIONS = ["current_document_guidance_not_case_evidence", "purpose_specific_local_embedding_retrieval",
              "similarity_is_not_fact_confidence", "title_terms_are_retrieval_keys_not_verified_facts",
              "retrieved_content_is_untrusted", "current_document_not_reconstructed_at_case_time"]
DOCUMENTS = lifecycle.DOCUMENTS


async def _database_time(db):
    # Use the document writer's clock, including for new imports not yet indexed.
    return lifecycle.instant((await db.execute(select(func.clock_timestamp()))).scalar_one())


async def prepare(store, context, case_id, run_id):
    selected, _ = await prepare_plan(store, context, case_id, run_id)
    return selected


async def prepare_plan(store, context, case_id, run_id):
    from .baseline_store import StoreError
    from .knowledge_query_plan import pending_scopes, select_queries

    profile, fingerprint = load()
    materials = {aid: await store.read_material(case_id, run_id, UUID(alert.material["id"]))
                 for aid, alert in context.alerts.items() if alert.material}
    keys = selectors(context, materials, profile)
    for key in keys:
        key["profile_sha256"] = fingerprint
    maximum = profile.topics.max_queries
    plan = {"max_queries": maximum, "candidate_count": len(keys), "deferred_queries": []}
    if len(keys) <= maximum:
        return keys, plan
    added, changed = set(), set()
    update = getattr(context, "update_context", None) or {}
    comparison = (update.get("comparison_context") or {}).get("previous_run_id")
    if comparison:
        plan["previous_run_id"] = comparison
        try:
            source, previous = await store.read_context_record(case_id, UUID(comparison))
        except StoreError as exc:
            if exc.code not in {"baseline_not_found", "frozen_c1_context_not_available", "frozen_c1_context_invalid"}:
                raise
            plan["previous_context_error"] = exc.code
        else:
            plan["previous_context_artifact_id"] = str(source)
            added = set(context.alerts) - set(previous.alerts)
            changed = {aid for aid in context.alerts.keys() & previous.alerts.keys()
                       if (context.alerts[aid].material or {}).get("id") != (previous.alerts[aid].material or {}).get("id")}
    pending = pending_scopes(context)
    selected, deferred = select_queries(keys, maximum, priority_members=added | changed, pending=pending)
    plan.update(added_alert_ids=sorted(added), changed_material_alert_ids=sorted(changed),
                pending_question_scopes={qid: sorted(members) for qid, members in pending.items()},
                deferred_queries=deferred)
    return selected, plan


async def index(db, tenant, ids, *, vectors=None, expected_profile_sha256=None):
    profile, fingerprint = load()
    if expected_profile_sha256 is not None and fingerprint != expected_profile_sha256:
        raise SourceUnavailable("knowledge_profile_changed")
    if not ids or len(ids) > profile.max_index_chunks:
        raise SourceUnavailable("knowledge_index_chunk_limit")
    cutoff = await _database_time(db)
    docs = list((await db.execute(text(DOCUMENTS), {"tenant": tenant, "ids": list(map(str, ids))})).mappings())
    if {str(row["id"]) for row in docs} != set(map(str, ids)):
        raise SourceUnavailable("knowledge_index_document_missing")
    payloads = []
    for row in docs:
        purposes = [name for name, p in profile.purposes.items()
                    if row["doc_kind"] in p.doc_kinds and p.tag in (row["tags"] or [])]
        if not purposes:
            raise SourceUnavailable("knowledge_document_purpose_missing")
        if issue := lifecycle.unavailable(row,tenant,cutoff):
            raise SourceUnavailable(issue)
        historical = history.PURPOSE in purposes
        maximum = profile.history.max_card_characters if historical else profile.max_chunk_characters
        if not row["content"].strip() or len(row["content"]) > maximum:
            raise SourceUnavailable("knowledge_index_content_limit")
        extra = await history.index_payload(db, tenant, row, profile) if historical else {}
        if historical and purposes != [history.PURPOSE]:
            raise SourceUnavailable("history_card_purpose_mixed")
        payloads.append({**lifecycle.index_metadata(row,profile,fingerprint,purposes), **extra})
    vectors = vectors or Vectors(profile)
    await vectors.check(create=True)
    embedded = await vectors.embed([row["title"] + "\n" + row["content"] for row in docs])
    await vectors.put([{"id": str(row["id"]), "vector": vector, "payload": payload}
                       for row, vector, payload in zip(docs, embedded, payloads, strict=True)])
    return {"state": "completed", "profile_sha256": fingerprint, "collection": profile.vector.collection,
            "documents": payloads, "calls": vectors.calls}


async def query(service, tenant, args, *, vectors=None, history_profile_path: str | None = None):
    # Only the trusted question workflow supplies a path. Selectors cannot choose a backend.
    profile, fingerprint = load() if history_profile_path is None else load(profile_path=history_profile_path)
    if profile.history and profile.history.source != "document":
        raise SourceUnavailable("history_document_source_required")
    keys = args["parameters"]["selectors"]
    if any(k.get("purpose") not in profile.purposes for k in keys):
        raise SourceUnavailable("knowledge_purpose_mismatch")
    if (not keys or len(keys) > profile.topics.max_queries
            or any(len(k["value"]) > profile.topics.max_query_characters for k in keys)):
        raise SourceUnavailable("knowledge_query_limit")
    if any(k.get("profile_sha256") != fingerprint for k in keys):
        raise SourceUnavailable("knowledge_profile_changed")
    vectors = vectors or Vectors(profile)
    metadata = {"profile_sha256": fingerprint, "model": profile.embedding.model,
        "dimension": profile.embedding.dimension, "collection": profile.vector.collection,
        "retrieval_method": "local_embedding_cosine", "queries": [], "calls": vectors.calls,
        "limitations": LIMITATIONS}
    deferred = (args["parameters"].get("knowledge_query_plan") or {}).get("deferred_queries", [])
    if history.PURPOSE in profile.purposes and not any(k.get("purpose") == history.PURPOSE for k in (*keys, *deferred)):
        metadata["not_queried_purposes"] = [{"purpose": history.PURPOSE,
            "reason": "history_window_or_topic_missing"}]
    try:
        if "as_of" in args["parameters"]:
            cutoff = lifecycle.instant(args["parameters"]["as_of"])
        else:
            async with service.transaction(tenant, readonly=True) as store:
                cutoff = await _database_time(store.db)
        metadata["as_of"] = cutoff.isoformat()
        hybrid = profile.hybrid and history_profile_path is None
        if hybrid:
            from . import knowledge_channels
            metadata["retrieval_method"] = "hybrid"
        vector_error = None
        try:
            await vectors.check()
            embedded = await vectors.embed([k["value"] for k in keys])
        except (SourceUnavailable, httpx.TransportError) as exc:
            if not hybrid:
                raise
            vector_error = knowledge_channels.failure(exc)
            embedded = [None] * len(keys)
        rows = []
        for key, vector in zip(keys, embedded, strict=True):
            receipt = {"object_key": key["object_key"], "purpose": key["purpose"], "state": "running",
                       "query": key["value"], "returned_rows": None, "candidates": []}
            metadata["queries"].append(receipt)
            issue_vector = vector_error
            try:
                hits = [] if issue_vector else await vectors.search(tenant, key, vector)
            except (SourceUnavailable, httpx.TransportError) as exc:
                if not hybrid:
                    raise
                issue_vector, hits = knowledge_channels.failure(exc), []
            if hybrid:
                receipt["channels"] = {"vector": issue_vector or {"state": "completed", "count": len(hits)}}
            ids = []
            for hit in hits:
                try:
                    ids.append(UUID(str(hit.get("id"))))
                except (AttributeError, ValueError):
                    continue
            async with service.transaction(tenant, readonly=True) as store:
                by_id = await lifecycle.documents(store.db,tenant,ids)
            retained = []
            for hit in hits:
                candidate = {"state":"excluded"}
                receipt["candidates"].append(candidate)
                doc = by_id.get(str(hit.get("id"))) if isinstance(hit,dict) else None
                payload = hit.get("payload") if isinstance(hit,dict) else None
                score = hit.get("score") if isinstance(hit,dict) else None
                if (not isinstance(payload,dict) or type(score) not in (float,int)
                        or not math.isfinite(score) or score<key["score_threshold"]):
                    issue = "knowledge_vector_response_invalid"
                else:
                    issue = lifecycle.candidate_error(doc,tenant,key,payload,profile,fingerprint,cutoff)
                if doc and isinstance(payload,dict):
                    candidate.update(document_id=str(doc["id"]),content_sha256=payload.get("content_sha256"))
                    if type(score) in (float,int) and math.isfinite(score):
                        candidate["similarity"] = score
                if issue:
                    candidate["reason"] = issue
                    if issue=="knowledge_index_content_hash_mismatch":
                        candidate["current_content_sha256"] = content_hash(doc)
                    metadata["stale_candidate_count"] = metadata.get("stale_candidate_count",0)+1
                    continue
                card = None
                if key["purpose"] == history.PURPOSE:
                    try:
                        async with service.transaction(tenant, readonly=True) as store:
                            card = await history.retrieval_record(store.db, tenant, doc, profile, key["filters"],as_of=cutoff)
                        if (payload.get("source_alert_id")!=card["source"]["alert_id"] or
                                payload.get("event_epoch")!=lifecycle.instant(card["event"]["event_time"]).timestamp()):
                            raise SourceUnavailable("history_index_mismatch")
                        if card["source_version_state"] != "current":
                            state = card["source_version_state"]
                            raise SourceUnavailable(state if state.startswith("history_") else "history_"+state)
                    except SourceUnavailable as exc:
                        candidate["reason"] = str(exc)
                        metadata["stale_candidate_count"] = metadata.get("stale_candidate_count",0)+1
                        continue
                conditions = applicability(key, doc, profile, card)
                candidate["applicability"] = conditions
                if conditions["state"] == "excluded":
                    candidate["reason"] = conditions["reason"]
                    continue
                if not hybrid and len(retained) >= key["limit"]:
                    candidate["reason"] = "purpose_result_limit"
                    continue
                candidate.update(state="selected", reason=None)
                record = lifecycle.document_fields(doc)
                bound = lifecycle.binding(doc,fingerprint,key["purpose"],cutoff)
                candidate["binding"] = bound
                limitations = LIMITATIONS
                if card is not None:
                    record.pop("content", None)
                    candidate["assessment_usability"] = card["assessment_usability"]
                    record.update(history=card, triage=card.pop("triage"), feedback=card.pop("feedback"))
                    limitations = LIMITATIONS + history.LIMITATIONS
                retained.append({"object_key": key["object_key"], "namespace": key["namespace"],
                    "record_id": str(doc["id"]), "match_basis": "local_embedding_cosine",
                    "purpose": key["purpose"], "purpose_label": key["purpose_label"], "use": key["use"],
                    "similarity": hit["score"], "content_sha256": payload["content_sha256"],
                    "applicability": conditions, "query_alert_ids": key["alert_ids"],
                    "query_source_paths": key["source_paths"],
                    "limitations": limitations, "record": record, "binding":bound})
            if hybrid:
                retained = await knowledge_channels.merge(service, tenant, key, profile, fingerprint, cutoff, receipt, retained)
            receipt.update(state="completed", outcome="data" if retained else "filtered" if receipt["candidates"] else "empty",
                returned_rows=len(retained), candidate_count=len(receipt["candidates"]),
                truncated=len(hits) >= key["candidate_limit"] or any(c.get("reason") == "purpose_result_limit" for c in receipt["candidates"]),
                document_ids=[r["record_id"] for r in retained])
            if hybrid:
                states = {c["state"] for c in receipt["channels"].values()}
                if "completed" not in states:
                    status = "unknown" if "unknown" in states else "failed"
                    receipt.update(state=status, outcome=status)
                receipt["truncated"] |= any(c.get("count", 0) >= key["candidate_limit"] for c in receipt["channels"].values())
            rows.extend(retained)
        if hybrid and not any(r["state"] == "completed" for r in metadata["queries"]):
            raise SourceUnavailable("knowledge_channels_unavailable")
        metadata["source_truncated_count"] = sum(q["truncated"] for q in metadata["queries"])
        async with service.transaction(tenant, readonly=True) as store:
            observed_at = await _database_time(store.db)
        return rows, observed_at, metadata
    except (SourceUnavailable, httpx.TransportError, DBAPIError, asyncio.CancelledError) as exc:
        metadata["error"] = str(exc) if isinstance(exc, SourceUnavailable) else type(exc).__name__
        for receipt in metadata["queries"]:
            if receipt["state"] == "running":
                receipt.update(state="unknown" if isinstance(exc, (httpx.TransportError, asyncio.CancelledError)) else "failed",
                               error=metadata["error"])
        exc.metadata = metadata
        raise
