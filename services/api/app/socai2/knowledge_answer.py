"""Question history used by a single prepared answer, independent of Run steps."""

import json
from uuid import UUID, uuid4

from sqlalchemy import text

from .baseline_store import StoreError, digest
from .investigation_answer_contracts import RESPONSE_SCHEMA
from .investigation_answer_store import analysis_id_for, artifact_id, read_analysis
from .investigation_context import read_context
from .investigation_context_history import current_history


def freeze_answer_scope(context, analysis_id, question_id, revision):
    aliases = [
        q["ref"]
        for q in context.packets[0].view["questions"]
        if context.sources[q["ref"]]["question_id"] == str(question_id)
        and context.sources[q["ref"]]["version"] == revision
    ]
    if (
        len(aliases) != 1
        or analysis_id_for(context.case_id, context.artifact_id) != analysis_id
    ):
        raise StoreError("knowledge_answer_scope_mismatch", 404)
    return aliases[0]


async def _use(
    store, item, action, *, request=None, operation=None, original=None, location=None
):
    await store.db.execute(
        text("""
        INSERT INTO socai2.knowledge_uses
          (tenant_id,id,item_id,action,request_id,operation_id,original_id,location)
        VALUES (:tenant,:id,:item,:action,:request,:operation,:original,:location)
    """),
        {
            "tenant": store.tenant_id,
            "id": uuid4(),
            "item": item,
            "action": action,
            "request": request,
            "operation": operation,
            "original": original,
            "location": location,
        },
    )


async def record_selection(store, context, analysis_id, request):
    """Save only the already qualified, budgeted references on the measured wire."""
    from .investigation_answer_review import project_questions

    wire = request["wire"]
    messages = wire.get("messages") or wire["input"]
    projected, _ = project_questions(context)
    if json.loads(messages[1]["content"]) != {"questions": list(projected.values())}:
        raise StoreError("knowledge_answer_wire_mismatch")
    selected = {}
    for alias, question in projected.items():
        if not question["history"]:
            continue
        owner = context.sources[alias]
        qid, revision = owner["question_id"], owner["version"]
        if freeze_answer_scope(context, analysis_id, qid, revision) != alias:
            raise StoreError("knowledge_answer_scope_mismatch")
        plan = {
            "source_run_id": str(context.run_id),
            "question": alias,
            "aliases": [h["ref"] for h in question["history"]],
            "manifest_sha256": context.history.get("manifest_sha256"),
            "profile_sha256": context.history.get("profile_sha256"),
        }
        params = {
            "tenant": store.tenant_id,
            "query": uuid4(),
            "case": context.case_id,
            "prepared": context.artifact_id,
            "analysis": analysis_id,
            "question": qid,
            "revision": revision,
            "cutoff": context.captured_at,
            "plan": json.dumps(plan),
            "fingerprint": request["measurement"]["body_sha256"],
            "material": str(context.context_artifact_id),
        }
        await store.db.execute(
            text("""
            INSERT INTO socai2.knowledge_queries
              (tenant_id,id,subject_kind,subject_id,material_version,prepared_artifact_id,
               analysis_id,question_id,revision,request_id,need_key,purpose,channel,attempt,
               as_of,input_digest,status,plan)
            VALUES (:tenant,:query,'case',:case,:material,:prepared,:analysis,:question,:revision,
                    :analysis,'history','historical_case_reference','vector',1,
                    :cutoff,:fingerprint,'matched',CAST(:plan AS jsonb))
        """),
            params,
        )
        for history in question["history"]:
            ref = history["ref"]
            source = context.sources[ref]
            match = context.history["items"][source["history_index"]]
            reference = match["reference"]
            binding = reference.get("binding", {})
            item = uuid4()
            await store.db.execute(
                text("""
                INSERT INTO socai2.context_items
                  (tenant_id,id,query_id,scope_digest,alias,document_id,revision,
                   chunk_index,purpose,snapshot_digest,snapshot)
                VALUES (:tenant,:item,:query,:scope,:alias,:document,:version,:chunk,
                        :purpose,:hash,CAST(:snapshot AS jsonb))
            """),
                dict(
                    params,
                    item=item,
                    scope=digest([str(analysis_id), qid, revision]),
                    alias=ref,
                    document=UUID(str(reference["document_id"])),
                    version=str(binding.get("revision", reference["content_sha256"])),
                    chunk=binding.get("chunk_index"),
                    purpose=reference["purpose"],
                    hash=digest(match),
                    snapshot=json.dumps(match),
                ),
            )
            await _use(store, item, "selected", request=analysis_id)
            selected[(alias, ref)] = item
    return selected


async def record_delivery(store, identity, selected, execution):
    action = "sent" if execution == "returned" else execution
    for item in selected.values():
        await _use(
            store,
            item,
            action,
            request=identity,
            original=artifact_id(identity, RESPONSE_SCHEMA),
        )


async def record_citations(store, identity, selected, questions, response):
    if not any(q.knowledge_refs for q in questions):
        return
    positions = {
        row["question"]: index
        for index, row in enumerate(json.loads(response["content"])["answers"])
        if isinstance(row, dict) and isinstance(row.get("question"), str)
    }
    for review in questions:
        if review.status != "candidate":
            continue
        for index, ref in enumerate(review.knowledge_refs):
            await _use(
                store,
                selected[(review.question, ref)],
                "cited",
                request=identity,
                original=artifact_id(identity, RESPONSE_SCHEMA),
                location=f"$.answers[{positions[review.question]}].knowledge_refs[{index}]",
            )


async def read_answer_basis(store, case_id, analysis_id, question_id, revision):
    record = await read_analysis(store, case_id, analysis_id)
    context = await read_context(store, case_id, record.prepared_artifact_id)
    alias = freeze_answer_scope(context, analysis_id, question_id, revision)
    if context.run_id != record.run_id or context.sequence != record.sequence:
        raise StoreError("knowledge_answer_scope_mismatch")
    rows = await store.db.execute(
        text("""
        SELECT q.question_id,q.revision,q.prepared_artifact_id,q.analysis_id,q.request_id,
               i.id AS item_id,i.alias,i.snapshot,
               array_agg(u.action ORDER BY u.created_at,u.id) AS actions,
               max(u.location) FILTER (WHERE u.action='cited') AS location,
               array_agg(u.operation_id) FILTER (WHERE u.operation_id IS NOT NULL) AS operation_ids
        FROM socai2.knowledge_queries q
        JOIN socai2.context_items i ON (i.tenant_id,i.query_id)=(q.tenant_id,q.id)
        JOIN socai2.knowledge_uses u ON (u.tenant_id,u.item_id)=(i.tenant_id,i.id)
        WHERE q.tenant_id=:tenant AND q.subject_id=:case AND q.subject_kind='case'
          AND q.prepared_artifact_id=:prepared AND q.analysis_id=:analysis
          AND q.request_id=:analysis AND q.question_id=:question AND q.revision=:revision
          AND q.run_id IS NULL AND q.step_id IS NULL
          AND (u.request_id=q.request_id OR u.operation_id IS NOT NULL)
        GROUP BY q.tenant_id,q.id,i.tenant_id,i.id ORDER BY i.alias
    """),
        {
            "tenant": store.tenant_id,
            "case": case_id,
            "analysis": analysis_id,
            "prepared": context.artifact_id,
            "question": str(question_id),
            "revision": revision,
        },
    )
    current = await current_history(store, context, alias)
    return [
        dict(row, source_run_id=context.run_id, current=current)
        for row in rows.mappings()
    ]


async def record_adoption(store, case_id, command):
    """Only invoked after current_candidate checks the exact live question and answer."""
    if command.source.kind != "single":
        raise StoreError("knowledge_answer_scope_mismatch")
    rows = await read_answer_basis(
        store,
        case_id,
        command.source.analysis_id,
        command.question_id,
        command.expected_version,
    )
    eligible = {r["item_id"] for r in rows if r["current"] and "cited" in r["actions"]}
    requested = set(command.knowledge_item_ids)
    if len(requested) != len(command.knowledge_item_ids) or not requested <= eligible:
        raise StoreError("knowledge_adoption_stale")
    for item in requested:
        await _use(store, item, "adopted", operation=command.operation_key)
