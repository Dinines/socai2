"""Alert explanation gaps and current, tenant-bound PostgreSQL guidance."""

from uuid import UUID

from . import baseline_optional_sources, knowledge_fulltext, knowledge_lifecycle
from .alert_output_adapter import decode
from .baseline_store import StoreError, digest
from .knowledge_applicability import check, material_facets
from .knowledge_config import at, content_hash

PURPOSE = "investigation_guidance"


def alert_needs(source, run, policy):
    member = source["members"][0]
    alert, material = member["alert"], member.get("material") or {}
    title = (alert.get("title") or "").strip()
    descriptions = (
        alert.get("description"),
        at(material, "$.ocsf_json.finding_info.desc"),
        at(material, "$.ocsf_json.rule.description"),
    )
    explained = any(
        isinstance(v, str) and v.strip() and v.strip() != title for v in descriptions
    )
    plan = {
        "subject_kind": "alert",
        "subject_id": str(alert["id"]),
        "material_version": str(material.get("id") or digest(source)),
        "need_key": "detection_explanation",
        "purpose": PURPOSE,
        "selector": alert["title"][:256],
        "owner_refs": [{"alert_id": str(alert["id"]), "source_path": "$.alert.title"}],
        "as_of": run["started_at"].isoformat(),
        "profile_digest": policy.sha256,
        "attempt": 1,
        "candidates": [],
        "channel": "none",
        "status": "no_need",
        "reason": "explanation_present" if explained else "no_detection_selector",
    }
    if title and not explained:
        plan.update(
            status="planned",
            reason="detection_explanation_missing",
            channel=knowledge_fulltext.METHOD,
        )
        if not baseline_optional_sources.enabled("knowledge"):
            plan.update(status="disabled", reason="knowledge_not_enabled")
        else:
            try:
                rules, plan["profile_digest"] = knowledge_fulltext.rules()
                plan["manifest"] = {
                    "document_kinds": rules.document_kinds,
                    "tag": rules.guidance_tag,
                }
            except baseline_optional_sources.SourceUnavailable:
                plan.update(status="failed", reason="knowledge_rules_unavailable")
    return plan


def selected(plan):
    return [item for item in plan["candidates"] if item["alias"]]


def exclude(plan, reason):
    for item in selected(plan):
        item.update(alias=None, exclusion=reason)
    plan.update(status="excluded", reason=reason)


async def qualify(store, source, plan, receipt):
    plan["tool_response_id"] = str(receipt[0])
    payload = receipt[1]
    if payload["state"] != "completed":
        plan.update(status="failed", reason=payload["reason"])
        return
    rows = payload["rows"]
    if not rows:
        plan.update(status="empty")
        return
    rules, fingerprint = knowledge_fulltext.rules()
    tenant = store.tenant_id
    docs = await knowledge_lifecycle.documents(
        store.db, tenant, [UUID(row["record_id"]) for row in rows]
    )
    key = {
        "purpose": PURPOSE,
        "alert_ids": [plan["subject_id"]],
        "facets": material_facets(source["members"][0].get("material") or {}, rules),
    }
    candidates = []
    for row in rows:
        did = row["record_id"]
        doc = docs.get(did)
        item = {
            "document_id": did,
            "alias": None,
            "snippet": "",
            "binding": {},
            "exclusion": knowledge_lifecycle.unavailable(doc, tenant, plan["as_of"]),
        }
        candidates.append(item)
        if item["exclusion"]:
            continue
        item["binding"] = knowledge_lifecycle.binding(
            doc, fingerprint, PURPOSE, plan["as_of"]
        )
        if (
            doc["doc_kind"] not in rules.document_kinds
            or fingerprint != plan["profile_digest"]
            or content_hash(doc)
            != content_hash({**row["record"], "tenant_id": str(tenant)})
        ):
            item["exclusion"] = "knowledge_document_mismatch"
        elif rules.guidance_tag not in (doc["tags"] or []):
            item["exclusion"] = "knowledge_fulltext_guidance_not_declared"
        elif (applicability := check(key, doc, rules))["reason"]:
            item["exclusion"] = applicability["reason"]
        elif not doc["content"].strip():
            item["exclusion"] = "knowledge_empty_content"
        elif any(c["alias"] for c in candidates):
            item["exclusion"] = "higher_ranked_explanation_selected"
        else:
            item.update(
                alias="K1",
                snippet=doc["content"],
                conditions=applicability["conditions"],
            )
    plan.update(candidates=candidates)
    plan["status"] = (
        "partial"
        if payload["truncated"]
        else "matched"
        if selected(plan)
        else "excluded"
    )


async def recheck(store, plan):
    items = selected(plan)
    if not items:
        return
    docs = await knowledge_lifecycle.documents(
        store.db, store.tenant_id, [UUID(i["document_id"]) for i in items]
    )
    for item in items:
        doc = docs.get(item["document_id"])
        issue = knowledge_lifecycle.unavailable(doc, store.tenant_id, plan["as_of"])
        if (
            issue
            or knowledge_lifecycle.version(doc) != item["binding"]["source_version"]
        ):
            reason = issue or "knowledge_version_changed"
            item.update(alias=None, exclusion=reason)
            plan.update(status="partial" if selected(plan) else "excluded", reason=reason)


def citations(received, mapping):
    if not mapping or received["finish_reason"] != "stop" or not received["content"]:
        return {}
    try:
        body = decode(received["content"])
    except (ValueError, StoreError, RecursionError):
        return {}
    ids = body.get("knowledge_ids") if isinstance(body, dict) else None
    if (
        not isinstance(ids, list)
        or any(not isinstance(key, str) or key not in mapping for key in ids)
        or len(ids) != len(set(ids))
    ):
        return {}
    return {f"$.knowledge_ids[{i}]": key for i, key in enumerate(ids)}
