"""Attach Case knowledge uses to frozen C2 rows, across model steps."""

import json
from uuid import UUID, uuid4

from sqlalchemy import text

from .baseline_store import digest
from .knowledge_config import business_question_scopes
from .knowledge_ledger import record_plan
from .knowledge_model_input import input_exclusion, recorded_citation_scopes


async def record_retrieval(store, run, step_id, context, result_id, result):
    params = result["actual_args"]["parameters"]
    deferred = params.get("knowledge_query_plan", {}).get("deferred_queries", [])
    scopes = business_question_scopes(context.questions)
    metadata = result["source_metadata"]
    receipts = {
        r["object_key"]: (n, r) for n, r in enumerate(metadata.get("queries", []))
    }
    channel = "vector" if "knowledge_query_plan" in params else "keyword"
    if metadata.get("retrieval_method") == "hybrid":
        channel = "hybrid"
    for index, key in enumerate([*params["selectors"], *deferred]):
        skipped = index >= len(params["selectors"])
        purpose = key.get("purpose", "investigation_guidance")
        receipt_index, receipt = receipts.get(key["object_key"], (None, {}))
        members = set(key.get("alert_ids", []))
        for qid, owners in scopes.items():
            shared = members & owners
            if not shared:
                continue
            candidates = []
            for position, row in enumerate(result["rows"] or []):
                if (
                    skipped
                    or row["object_key"] != key["object_key"]
                    or row.get("namespace") != key.get("namespace")
                ):
                    continue
                exclusion = input_exclusion(row)
                authored = row.get("applicability", {}).get("question_scopes")
                if authored is not None and not any(
                    s["question_id"] == qid and shared.intersection(s["alert_ids"])
                    for s in authored
                ):
                    exclusion = {"reason": "knowledge_outside_task_scope"}
                candidates.append(
                    {
                        "position": position,
                        "retrieval_channels": row.get("retrieval_channels"),
                        "binding": row.get("binding"),
                        "document_id": row["record_id"],
                        "exclusion": exclusion,
                    }
                )
            status = "deferred" if skipped else receipt.get("outcome", result["state"])
            await record_plan(
                store,
                run,
                step_id,
                {
                    "subject_kind": "case",
                    "subject_id": str(context.case_id),
                    "material_version": str(run["input_artifact_id"]),
                    "question_id": qid,
                    "revision": run["scope_revision"],
                    "need_key": key["object_key"],
                    "purpose": purpose,
                    "channel": channel,
                    "channels": receipt.get("channels", metadata.get("channels")),
                    "receipt_path": "$.source_metadata.queries." + str(receipt_index)
                    if receipt
                    else None,
                    "selector": key,
                    "owner_refs": sorted(shared),
                    "as_of": params["as_of"],
                    "profile_digest": key.get("profile_sha256"),
                    "status": status,
                    "reason": key.get("reason") if skipped else result["error"],
                    "result_id": str(result_id),
                    "candidates": candidates,
                },
            )


async def record_selection(
    store, run, stage_id, stage_code, request_id, prepared, question_id
):
    if stage_code not in {"C3", "C4.deep", "C6"}:
        return []
    sources = {
        alias: source
        for alias, source in prepared["source_map"].items()
        if source.get("knowledge")
    }
    if not sources:
        return []
    scopes = recorded_citation_scopes(prepared) if stage_code == "C6" else {}
    candidates = (
        await store.db.execute(
            text("""
        SELECT q.id,q.question_id,q.purpose,q.plan->>'result_id' AS result_id,candidate
        FROM socai2.knowledge_queries q
        CROSS JOIN LATERAL jsonb_array_elements(q.plan->'candidates') candidate
        WHERE q.tenant_id=:tenant AND q.run_id=:run AND q.subject_kind='case'
          AND q.subject_id=:subject AND q.step_id IS NOT NULL AND candidate->>'exclusion' IS NULL
          AND (CAST(:question AS text) IS NULL OR q.question_id=:question)
        """),
            {
                "tenant": store.tenant_id,
                "run": run["id"],
                "subject": run["case_id"],
                "question": question_id,
            },
        )
    ).mappings()
    lookup = {}
    for row in candidates:
        lookup.setdefault(
            (row["result_id"], str(row["candidate"]["position"])), []
        ).append(row)
    selected = {}
    for alias, source in sources.items():
        for origin in source["knowledge"]["origins"]:
            ref = origin["ref"]
            path = ref["source_path"].split(".")
            if path[:2] != ["$", "rows"] or len(path) < 3:
                continue
            for row in lookup.get((str(ref["id"]), path[2]), []):
                binding = row["candidate"]["binding"]
                if (
                    not binding
                    or binding != origin.get("binding")
                    or row["purpose"] != origin["purpose"]
                ):
                    continue
                qid = row["question_id"]
                if "shown_questions" in origin and qid not in origin["shown_questions"]:
                    continue
                if alias in scopes and not any(
                    s["question_id"] == qid for s in scopes[alias]
                ):
                    continue
                scope = digest([str(request_id), qid, alias, row["purpose"]])
                key = scope, binding["document_id"], row["purpose"]
                if key in selected:
                    continue
                snapshot = {
                    "stage": stage_code,
                    "stage_id": str(stage_id),
                    "origin": origin,
                    "question_id": qid,
                    "visible_value_sha256": source.get("visible_value_sha256"),
                }
                selected[key] = {
                    "tenant": store.tenant_id,
                    "item": uuid4(),
                    "query": row["id"],
                    "scope": scope,
                    "alias": alias,
                    "document": UUID(binding["document_id"]),
                    "revision": str(binding["revision"]),
                    "chunk": binding["chunk_index"],
                    "purpose": row["purpose"],
                    "fingerprint": digest(snapshot),
                    "snapshot": json.dumps(snapshot),
                    "question": qid,
                }
    items = list(selected.values())
    if items:
        await store.db.execute(
            text("""
            INSERT INTO socai2.context_items
              (tenant_id,id,query_id,scope_digest,alias,document_id,revision,chunk_index,purpose,snapshot_digest,snapshot)
            VALUES (:tenant,:item,:query,:scope,:alias,:document,:revision,:chunk,:purpose,:fingerprint,CAST(:snapshot AS jsonb))
        """),
            items,
        )
        await _uses(
            store, request_id, [(item, "selected", None) for item in items], None
        )
    return items


async def _uses(store, request_id, uses, response_id):
    await store.db.execute(
        text("""
        INSERT INTO socai2.knowledge_uses (tenant_id,id,item_id,action,request_id,original_id,location)
        VALUES (:tenant,:id,:item,:action,:request,:original,:location) ON CONFLICT DO NOTHING
    """),
        [
            {
                "tenant": store.tenant_id,
                "id": uuid4(),
                "item": item["item"],
                "action": action,
                "request": request_id,
                "original": response_id,
                "location": location,
            }
            for item, action, location in uses
        ],
    )


def _references(value, path="$", question=None):
    if isinstance(value, list):
        for index, child in enumerate(value):
            yield from _references(child, f"{path}[{index}]", question)
    elif isinstance(value, dict):
        question = value.get("question_id", question)
        if "evidence_ids" in value and "id" in value:
            question = value["id"]
        for key, child in value.items():
            if key in {
                "evidence_ids",
                "support_ids",
                "counter_ids",
                "source_ids",
            } and isinstance(child, list):
                for index, alias in enumerate(child):
                    yield question, alias, f"{path}.{key}[{index}]"
            else:
                yield from _references(child, f"{path}.{key}", question)


async def record_response(
    store, request_id, selection, response_id, parsed, dispatched=True
):
    if not selection or dispatched is False:
        return
    uses = [(item, "sent" if dispatched else "unknown", None) for item in selection]
    if dispatched and parsed is not None:
        value = (
            parsed.model_dump(mode="json") if hasattr(parsed, "model_dump") else parsed
        )
        for qid, alias, path in _references(value):
            matches = [
                item
                for item in selection
                if item["alias"] == alias and (qid is None or item["question"] == qid)
            ]
            if len(matches) == 1:
                uses.append((matches[0], "cited", path))
    await _uses(store, request_id, uses, response_id)
