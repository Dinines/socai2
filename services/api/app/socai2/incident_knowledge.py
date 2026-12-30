"""Reuse cited guidance from frozen triage runs and query one shared-object question."""

import asyncio
from uuid import UUID

from sqlalchemy import func, select, text, update
from sqlalchemy.exc import DBAPIError

from . import baseline_enrichment_sources as sources
from . import (
    knowledge_context,
    knowledge_fulltext,
    knowledge_ledger,
    knowledge_lifecycle,
)
from .baseline_contracts import Limits
from .baseline_enrichment import S, error
from .baseline_store import digest
from .evidence_qualification import assessment_matches
from .knowledge_applicability import check, material_facets
from .knowledge_config import at
from .knowledge_context import PURPOSE
from .runtime_policy import active_policy


def _owner(member):
    return {
        "alert_id": member["alert"]["id"],
        "material_version": (member.get("material") or {}).get("id"),
    }


async def member_basis(store, source, plan, rules):
    frozen = {}
    for member in source["members"]:
        aid = member["alert"]["id"]
        triage = member.get("triage")
        validation = source.get("triage_validation", {}).get(aid, {})
        if (
            assessment_matches(triage, member["alert"], member.get("material"))
            and validation.get("usable") is True
            and validation["triage_id"] == triage["id"]
            and validation["source_run_id"] == triage["source_run_id"]
        ):
            frozen[UUID(triage["source_run_id"])] = member
    if not frozen:
        return
    rows = (
        await store.db.execute(
            text("""
        SELECT DISTINCT q.run_id, q.id AS query_id, q.subject_id, q.material_version,
               i.id AS item_id, i.document_id, i.snapshot
        FROM socai2.knowledge_queries q
        JOIN socai2.context_items i ON (i.tenant_id,i.query_id)=(q.tenant_id,q.id)
        JOIN socai2.knowledge_uses u ON (u.tenant_id,u.item_id)=(i.tenant_id,i.id)
        WHERE q.tenant_id=:tenant AND q.run_id=ANY(CAST(:runs AS uuid[]))
          AND q.subject_kind='alert' AND q.purpose=:purpose AND i.purpose=q.purpose
          AND u.action='cited' AND i.document_id IS NOT NULL
        ORDER BY i.document_id,q.subject_id
    """),
            {"tenant": store.tenant_id, "runs": list(frozen), "purpose": PURPOSE},
        )
    ).all()
    docs = await knowledge_lifecycle.documents(
        store.db, store.tenant_id, [r.document_id for r in rows]
    )
    merged = {}
    for row in rows:
        member = frozen[row.run_id]
        owner = _owner(member)
        aid = owner["alert_id"]
        if (
            str(row.subject_id) != aid
            or row.material_version != owner["material_version"]
        ):
            continue
        ref = dict(
            owner,
            run_id=str(row.run_id),
            query_id=str(row.query_id),
            item_id=str(row.item_id),
            triage_id=member["triage"]["id"],
        )
        did = str(row.document_id)
        doc = docs.get(did)
        issue = knowledge_lifecycle.unavailable(doc, store.tenant_id, plan["as_of"])
        previous = row.snapshot["binding"]
        if not issue:
            binding = knowledge_lifecycle.binding(
                doc, plan["profile_digest"], PURPOSE, plan["as_of"]
            )
            if binding != {**previous, "as_of": binding["as_of"]}:
                issue = "knowledge_version_changed"
            elif doc[
                "doc_kind"
            ] not in rules.document_kinds or rules.guidance_tag not in (
                doc["tags"] or []
            ):
                issue = "knowledge_guidance_not_declared"
            else:
                applicability = check(
                    {
                        "purpose": PURPOSE,
                        "alert_ids": [aid],
                        "facets": material_facets(member["material"], rules),
                    },
                    doc,
                    rules,
                )
                issue = applicability["reason"]
        if issue:
            plan["candidates"].append(
                {
                    "document_id": did,
                    "binding": previous,
                    "alias": None,
                    "alert_ids": [aid],
                    "member_refs": [ref],
                    "exclusion": issue,
                    "snippet": "",
                }
            )
            continue
        key = (did, binding["source_version"], binding["chunk_index"], PURPOSE)
        if key not in merged:
            merged[key] = {
                "document_id": did,
                "binding": binding,
                "alias": f"K{len(merged) + 1}",
                "alert_ids": [],
                "member_refs": [],
                "exclusion": None,
                "snippet": doc["content"],
                "conditions": applicability["conditions"],
            }
            plan["candidates"].append(merged[key])
        merged[key]["alert_ids"].append(aid)
        merged[key]["member_refs"].append(ref)
    plan.update(
        status="matched" if merged else "excluded" if rows else "no_need",
        reason="member_guidance_reused" if merged else "no_eligible_member_guidance",
    )


def _joint_members(source):
    groups = {}
    for member in source["members"]:
        if not (member["alert"].get("title") or "").strip():
            continue
        for obj in member["objects"]:
            key = (obj["namespace"], obj["object_type"], obj["normalized_value"])
            if key[-1]:
                groups.setdefault(key, {})[member["alert"]["id"]] = member
    for group in sorted(groups.values(), key=len, reverse=True):
        members = list(group.values())
        if len(members) < 2:
            continue
        titles = {m["alert"]["title"].strip().casefold() for m in members}
        statuses = {
            v
            for m in members
            if (v := at(m["material"], "$.ocsf_json.status_id")) is not None
            and isinstance(v, (int, str))
        }
        if len(titles) > 1 or len(statuses) > 1:
            return members
    return []


async def _retrieve(executor, tenant, run, stage, plan):
    limits = Limits.model_validate(run["limits"])
    async with executor.service.transaction(tenant) as store:
        await executor.locked(store, run["id"])
        used = (
            await store.db.execute(
                select(func.count())
                .select_from(S)
                .where(
                    *store.where(
                        S,
                        S.c.run_id == run["id"],
                        S.c.kind == "tool",
                        S.c.state.not_in(["planned", "skipped"]),
                    )
                )
            )
        ).scalar_one()
        now = await store.now()
        if used >= (limits.max_tool_calls or 0) or not limits.max_rows_per_query:
            plan.update(status="skipped", reason="tool_budget_exhausted")
            return
        if not limits.deadline_at or limits.deadline_at <= now:
            plan.update(status="skipped", reason="deadline_reached")
            return
        args = {
            "tool_name": "knowledge",
            "contract_version": sources.VERSION,
            "scope": {
                "kind": "selected_alerts",
                "alert_ids": plan["selector"]["alert_ids"],
                "window_start": None,
                "window_end": None,
            },
            "parameters": {
                "selectors": [plan["selector"]],
                "source_scope": "tenant_only",
            },
            "limit": limits.max_rows_per_query,
        }
        step = await executor.step(store, run, "tool", stage, name="knowledge")
        request = await executor.save(store, run, step, "tool_request", args)
        await store.db.execute(
            update(S)
            .where(*store.where(S, S.c.id == step))
            .values(input_artifact_id=request, provider="postgresql")
        )
        deadline = (
            asyncio.get_running_loop().time()
            + (limits.deadline_at - now).total_seconds()
        )
    rows, reason, captured = [], None, now
    try:
        async with (
            asyncio.timeout_at(deadline),
            asyncio.timeout(
                (active_policy().query_transport or {}).get("query_timeout_seconds")
            ),
        ):
            rows, captured, _ = await sources.query_postgres(
                executor.service, tenant, "knowledge", args
            )
        state = "completed"
    except TimeoutError:
        state, reason = "timeout", "source_deadline_exceeded"
    except (sources.optional.SourceUnavailable, DBAPIError):
        state, reason = "failed", "source_query_failed"
    payload = {
        "state": state,
        "reason": reason,
        "tool_name": "knowledge",
        "actual_args": args,
        "rows": rows[: args["limit"]] if not reason else None,
        "overflow_rows": rows[args["limit"] :],
        "truncated": len(rows) > args["limit"],
        "captured_at": captured.isoformat(),
    }
    async with executor.service.transaction(tenant) as store:
        await executor.locked(store, run["id"])
        response = await executor.save(store, run, step, "tool_response", payload)
        now = await store.now()
        values = {"state": state, "ended_at": now, "output_artifact_id": response}
        if reason:
            values["error"] = error(reason, now)
        else:
            values["returned_rows"] = len(payload["rows"])
        await store.db.execute(
            update(S).where(*store.where(S, S.c.id == step)).values(**values)
        )
    return response, payload


async def prepare(executor, tenant, run, stage, source):
    if not sources.optional.enabled("knowledge"):
        return []
    try:
        rules, fingerprint = knowledge_fulltext.rules()
    except sources.optional.SourceUnavailable:
        rules, fingerprint = None, None
    base = {
        "subject_kind": "incident",
        "subject_id": str(run["incident_id"]),
        "material_version": str(run["input_artifact_id"]),
        "purpose": PURPOSE,
        "as_of": run["started_at"].isoformat(),
        "profile_digest": fingerprint,
        "manifest": {"document_kinds": rules.document_kinds, "tag": rules.guidance_tag}
        if rules
        else None,
    }
    reuse = dict(
        base,
        need_key="member_guidance",
        channel="reuse",
        selector=None,
        owner_refs=[_owner(m) for m in source["members"]],
        candidates=[],
        status="no_need",
        reason="no_frozen_basis",
    )
    members = _joint_members(source)
    async with executor.service.transaction(tenant) as store:
        await executor.locked(store, run["id"])
        if rules is None:
            reuse.update(status="failed", reason="knowledge_rules_unavailable")
        else:
            try:
                async with store.db.begin_nested():
                    await member_basis(store, source, reuse, rules)
            except DBAPIError:
                reuse.update(
                    status="failed",
                    reason="knowledge_qualification_failed",
                    candidates=[],
                )
        await knowledge_ledger.record_plan(store, run, stage, reuse)
        if not members or rules is None:
            return [reuse]
        owners = [_owner(m) for m in members]
        ids = [o["alert_id"] for o in owners]
        selector = {
            "object_key": "joint:" + digest(owners),
            "namespace": str(run["incident_id"]),
            "object_type": "detection",
            "alert_ids": ids,
            "value": " ".join(
                dict.fromkeys(m["alert"]["title"].strip() for m in members)
            )[:256],
            "source_paths": [
                {"alert_id": aid, "source_path": "$.alert.title"} for aid in ids
            ],
        }
        joint = dict(
            base,
            need_key="joint_behavior",
            channel=knowledge_fulltext.METHOD,
            selector=selector,
            owner_refs=owners,
            candidates=[],
            status="planned",
            reason="shared_object_behavior_gap",
        )
        await knowledge_ledger.record_plan(store, run, stage, joint)
    receipt = await _retrieve(executor, tenant, run, stage, joint)
    async with executor.service.transaction(tenant) as store:
        await executor.locked(store, run["id"])
        if receipt:
            try:
                async with store.db.begin_nested():
                    await knowledge_context.qualify(
                        store, {"members": members}, joint, receipt
                    )
            except (DBAPIError, sources.optional.SourceUnavailable):
                joint.update(
                    status="failed",
                    reason="knowledge_qualification_failed",
                    candidates=[],
                )
            prior = knowledge_context.selected(reuse)
            for item in knowledge_context.selected(joint):
                if any(i["binding"] == item["binding"] for i in prior):
                    knowledge_context.exclude(joint, "already_reused")
                    break
                doc = next(
                    r["record"]
                    for r in receipt[1]["rows"]
                    if r["record_id"] == item["document_id"]
                )
                for member in members[1:]:
                    issue = check(
                        {
                            "purpose": PURPOSE,
                            "alert_ids": ids,
                            "facets": material_facets(member["material"], rules),
                        },
                        doc,
                        rules,
                    )["reason"]
                    if issue:
                        knowledge_context.exclude(joint, issue)
                        break
                else:
                    item.update(
                        alias=f"K{len(prior) + 1}", alert_ids=ids, member_refs=owners
                    )
        await knowledge_ledger.record_plan(store, run, stage, joint)
    return [reuse, joint]
