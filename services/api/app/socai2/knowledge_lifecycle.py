"""Source checks shared by C2 retrieval and each new consumer of a saved row."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import text

from .baseline_optional_sources import SourceUnavailable
from .baseline_store import StoreError, digest
from .knowledge_config import content_hash

EXPERIENCE = "socai2:experience:"
EXPIRY = "experience-expiry:"

# The platform owns the row and its timestamps. Also bind its PostgreSQL row
# generation to catch delete/reinsert or edits that preserve both timestamps.
DOCUMENTS = """SELECT d.id,d.tenant_id,d.title,d.doc_kind,d.source_url,d.tags,d.chunk_index,
 d.chunk_total,d.content,d.created_at,d.updated_at,CAST(d.xmin AS text) AS row_generation,
 clock_timestamp() AS checked_at,coalesce(k.revision,0) AS revision,coalesce(k.available,true) AS available,k.changed_at
 FROM public.aisoc_kb_documents d LEFT JOIN LATERAL (
 SELECT revision,available,changed_at FROM socai2.knowledge_revisions
 WHERE tenant_id=d.tenant_id AND document_id=d.id ORDER BY revision DESC LIMIT 1
 ) k ON true WHERE d.tenant_id=:tenant AND d.id=ANY(CAST(:ids AS uuid[]))"""


def instant(value):
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise ValueError("knowledge_time_unknown")
    return value.astimezone(UTC)


def version(doc):
    return digest(
        {
            "sha256": content_hash(doc),
            "generation": doc["row_generation"],
            "created_at": instant(doc["created_at"]).isoformat(),
            "updated_at": instant(doc["updated_at"]).isoformat(),
            "revision": doc["revision"],
        }
    )


def unavailable(doc, tenant, cutoff):
    if not doc or str(doc.get("tenant_id")) != str(tenant):
        return "knowledge_document_missing"
    if doc.get("available") is not True:
        return "knowledge_document_withdrawn"
    if (
        not doc.get("row_generation")
        or type(doc.get("revision")) is not int
        or type(doc.get("chunk_index")) is not int
        or type(doc.get("chunk_total")) is not int
        or not 0 <= doc["chunk_index"] < doc["chunk_total"]
    ):
        return "knowledge_version_unverified"
    try:
        if (doc.get("source_url") or "").startswith(EXPERIENCE):
            (expiry,) = [
                instant(tag.removeprefix(EXPIRY))
                for tag in doc["tags"]
                if tag.startswith(EXPIRY)
            ]
            if expiry <= max(instant(cutoff), instant(doc["checked_at"])):
                return "knowledge_document_expired"
        times = [instant(doc["created_at"]), instant(doc["updated_at"])]
        if doc["revision"]:
            times.append(instant(doc["changed_at"]))
        if max(times) > instant(cutoff):
            return "knowledge_after_cutoff"
    except (ValueError, TypeError, KeyError):
        return "knowledge_time_unverified"
    return None


async def documents(db, tenant, ids):
    if not ids:
        return {}
    rows = (
        await db.execute(text(DOCUMENTS), {"tenant": tenant, "ids": list(ids)})
    ).mappings()
    return {str(row["id"]): row for row in rows if str(row["tenant_id"]) == str(tenant)}


async def set_availability(
    store,
    document_id: UUID,
    *,
    available: bool,
    operation_key: UUID,
    expected_version: str,
):
    """Explicit local withdrawal/republication. No platform write or vector deletion."""
    if type(available) is not bool:
        raise StoreError("invalid_knowledge_availability", 422)
    tenant = store.tenant_id
    await store.db.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:tenant),hashtext(:doc))"),
        {"tenant": str(tenant), "doc": str(document_id)},
    )
    params = {
        "tenant": tenant,
        "doc": document_id,
        "operation": operation_key,
        "available": available,
        "version": expected_version,
    }
    prior = (
        (
            await store.db.execute(
                text("""
        SELECT document_id,available,source_version,revision FROM socai2.knowledge_revisions
        WHERE tenant_id=:tenant AND operation_key=:operation
    """),
                params,
            )
        )
        .mappings()
        .one_or_none()
    )
    if prior:
        if (prior["document_id"], prior["available"], prior["source_version"]) != (
            document_id,
            available,
            expected_version,
        ):
            raise StoreError("operation_key_conflict")
        return prior["revision"]
    doc = (await documents(store.db, tenant, [document_id])).get(str(document_id))
    if not doc or version(doc) != expected_version or doc["available"] == available:
        raise StoreError("knowledge_version_conflict")
    return (
        await store.db.execute(
            text("""
        INSERT INTO socai2.knowledge_revisions
        (tenant_id,document_id,revision,available,operation_key,source_version)
        VALUES (:tenant,:doc,:revision,:available,:operation,:version) RETURNING revision
    """),
            {**params, "revision": doc["revision"] + 1},
        )
    ).scalar_one()


def document_fields(doc):
    return {
        k: (str(v) if isinstance(v, (UUID, datetime)) else v)
        for k, v in doc.items()
        if k
        not in {
            "tenant_id",
            "row_generation",
            "revision",
            "available",
            "changed_at",
            "checked_at",
        }
    }


def binding(doc, fingerprint, purpose, cutoff):
    return {
        "tenant_id": str(doc["tenant_id"]),
        "document_id": str(doc["id"]),
        "revision": doc["revision"],
        "source_version": version(doc),
        "chunk_index": doc["chunk_index"],
        "chunk_total": doc["chunk_total"],
        "profile_sha256": fingerprint,
        "purpose": purpose,
        "as_of": instant(cutoff).isoformat(),
    }


def index_metadata(doc, profile, fingerprint, purposes):
    return {
        "tenant_id": str(doc["tenant_id"]),
        "doc_id": str(doc["id"]),
        "doc_kind": doc["doc_kind"],
        "purposes": purposes,
        "profile_sha256": fingerprint,
        "embedding_model": profile.embedding.model,
        "dimension": profile.embedding.dimension,
        "content_sha256": content_hash(doc),
        "source_version": version(doc),
        "chunk_index": doc["chunk_index"],
        "chunk_total": doc["chunk_total"],
    }


def valid_purposes(doc, profile):
    return [
        name
        for name, p in profile.purposes.items()
        if doc["doc_kind"] in p.doc_kinds and p.tag in (doc["tags"] or [])
    ]


def candidate_error(doc, tenant, key, payload, profile, fingerprint, cutoff):
    if issue := unavailable(doc, tenant, cutoff):
        return issue
    purpose = key["purpose"]
    purposes = valid_purposes(doc, profile)
    if (
        purpose not in purposes
        or key.get("use") != profile.purposes[purpose].use
        or key.get("purpose_label") != profile.purposes[purpose].label
        or ("historical_case_reference" in purposes and len(purposes) > 1)
    ):
        return "knowledge_purpose_mismatch"
    expected = index_metadata(doc, profile, fingerprint, purposes)
    if payload.get("content_sha256") != expected["content_sha256"]:
        return "knowledge_index_content_hash_mismatch"
    if any(payload.get(k) != value for k, value in expected.items()):
        return "knowledge_index_version_mismatch"
    return None


async def recheck(store, payload, cutoff):
    """Keep C2 row offsets and original snapshots intact. Consumers use a filtered copy."""
    if payload.get("tool_name") != "knowledge" or not payload.get("rows"):
        return payload
    from . import knowledge_config, knowledge_fulltext, knowledge_history

    rows = payload["rows"]
    ids = []
    for row in rows:
        try:
            ids.append(UUID(str(row.get("record_id"))))
        except ValueError:
            continue
    docs = await documents(store.db, store.tenant_id, ids)
    updated = []
    for row in rows:
        doc = docs.get(row.get("record_id"))
        reason = row.get("input_exclusion") or unavailable(doc, store.tenant_id, cutoff)
        if not reason:
            try:
                purpose = row["purpose"]
                if row["match_basis"] == "english_full_text_current_runbook":
                    policy, fingerprint = knowledge_fulltext.rules()
                    permitted = (
                        purpose == "investigation_guidance"
                        and policy.guidance_tag in doc["tags"]
                        and doc["doc_kind"] in policy.document_kinds
                        and row["use"] == policy.use
                    )
                else:
                    profile, fingerprint = knowledge_config.load()
                    permitted = (
                        purpose in valid_purposes(doc, profile)
                        and row["use"] == profile.purposes[purpose].use
                    )
                if (
                    not permitted
                    or row.get("binding") != binding(doc, fingerprint, purpose, cutoff)
                    or row["content_sha256"] != content_hash(doc)
                ):
                    reason = "knowledge_binding_changed"
                elif purpose == knowledge_history.PURPOSE:
                    key = next(
                        k
                        for k in payload["actual_args"]["parameters"]["selectors"]
                        if k["object_key"] == row["object_key"]
                        and k["purpose"] == purpose
                    )
                    current = await knowledge_history.retrieval_record(
                        store.db,
                        store.tenant_id,
                        doc,
                        profile,
                        key["filters"],
                        as_of=cutoff,
                    )
                    expected = {
                        **current,
                        "triage": row["record"]["triage"],
                        "feedback": row["record"]["feedback"],
                    }
                    if (
                        current["source_version_state"] != "current"
                        or current != expected
                        or row["record"]["history"]
                        != {
                            k: v
                            for k, v in current.items()
                            if k not in {"triage", "feedback"}
                        }
                    ):
                        reason = "history_source_changed"
                elif row["record"]["content"] != doc["content"]:
                    reason = "knowledge_content_mismatch"
            except (KeyError, StopIteration, TypeError, ValueError, SourceUnavailable):
                reason = "knowledge_binding_unverified"
        updated.append({**row, "input_exclusion": reason} if reason else row)
    return {**payload, "rows": updated}


def row_key(ref):
    path = (ref.get("source_path") or "").split(".")
    if (
        ref.get("type") == "artifact"
        and len(path) >= 3
        and path[:2] == ["$", "rows"]
        and path[2].isdigit()
    ):
        return str(ref["id"]), int(path[2])
    return None


async def revoked_rows(store, artifacts, cutoff):
    issues = {}
    for aid, artifact in artifacts.items():
        body = artifact["content_json"]
        if artifact["kind"] != "tool_response" or body.get("tool_name") != "knowledge":
            continue
        current = await recheck(store, body, cutoff)
        for number, row in enumerate(current.get("rows") or []):
            if issue := row.get("input_exclusion"):
                issues[str(aid), number] = issue
    return issues


def eligible_ledger(base, issues):
    """Only change this execution's ledger. Never edit a stored C3 or C2 object."""
    if not issues:
        return base
    omissions, retained = [], []
    for row in base["input_ledger"]["records"]:
        refs = [
            row["ref"],
            *(o["ref"] for o in row.get("knowledge", {}).get("origins", [])),
        ]
        problem = next((issues[row_key(r)] for r in refs if row_key(r) in issues), None)
        if problem:
            omissions.append({"ref": row["ref"], "reason": problem})
        else:
            retained.append(row)
    return {
        **base,
        "knowledge_issues": issues,
        "omissions": [*base["omissions"], *omissions],
        "input_ledger": {**base["input_ledger"], "records": retained},
    }


def affected(value, mapping, issues):
    from .case_followup_selection import references

    if not issues:
        return False
    return any(row_key(ref) in issues for ref in references(value, mapping))


def prior_units(previous, question, issues, omissions):
    """A dependent unit's prose may restate a withdrawn source. Omit it with the citation."""
    if not previous or not previous.get("analysis") or not issues:
        return previous
    mapping = previous["source_map"]
    analysis = previous["analysis"]
    if not affected(analysis, mapping, issues):
        return previous
    kept = {}
    for key, value in analysis.items():
        if not affected(value, mapping, issues):
            kept[key] = value
            continue
        omissions.append({"field": key, "reason": "knowledge_dependency_changed"})
        if isinstance(value, list):
            kept[key] = [unit for unit in value if not affected(unit, mapping, issues)]
        else:
            return None
    if question and not any(q["id"] == question.id for q in kept.get("questions", [])):
        return None
    return {**previous, "analysis": kept}


async def run_dependencies(store, run_id):
    """Use only typed citations from saved judgments. A retrieval alone has no impact."""
    from sqlalchemy import select

    from .baseline_store import F
    from .case_followup_selection import references

    rows = (
        (
            await store.db.execute(
                select(F.c.id, F.c.kind, F.c.content_json, F.c.sha256).where(
                    *store.where(
                        F,
                        F.c.run_id == run_id,
                        (
                            (F.c.kind == "tool_response")
                            & (F.c.content_json["tool_name"].astext == "knowledge")
                        )
                        | (
                            (F.c.kind == "source_snapshot")
                            & F.c.content_json.has_key("source_map")
                        ),
                    )
                )
            )
        )
        .mappings()
        .all()
    )
    docs = {str(r["id"]): r for r in rows if r["kind"] == "tool_response"}
    if not docs:
        return []
    impacts = []
    examined = {}
    for row in rows:
        body = row["content_json"]
        if not body.get("source_map"):
            continue
        value = (
            body.get("delivery")
            or body.get("analysis")
            or body.get("answer")
            or body.get("retained_output")
        )
        for ref in references(value, body["source_map"]):
            key = row_key(ref)
            if not key or key[0] not in docs:
                continue
            doc = docs[key[0]]
            payload = doc["content_json"]
            cutoff = payload.get("actual_args", {}).get("parameters", {}).get("as_of")
            if (
                digest(body) != row["sha256"]
                or digest(payload) != doc["sha256"]
                or not cutoff
            ):
                reason = "knowledge_binding_unverified"
            else:
                if key[0] not in examined:
                    examined[key[0]] = await recheck(store, payload, cutoff)
                items = examined[key[0]].get("rows") or []
                reason = (
                    items[key[1]].get("input_exclusion")
                    if key[1] < len(items)
                    else "knowledge_binding_unverified"
                )
            if reason:
                impacts.append(
                    {"artifact_id": str(row["id"]), "ref": ref, "reason": reason}
                )
    return impacts


async def freshness(store, run_id, original):
    impacts = await run_dependencies(store, run_id)
    if not impacts:
        return original
    return {
        "state": "unverified" if original["state"] == "unverified" else "stale",
        "reasons": list(
            dict.fromkeys([*original["reasons"], *(v["reason"] for v in impacts)])
        ),
    }
