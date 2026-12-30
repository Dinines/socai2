"""Tenant-scoped knowledge decisions in the caller's transaction."""

import json
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import text

from .baseline_store import StoreError, digest


def _step(store, run_id, step_id):
    return {
        "tenant": store.tenant_id,
        "run": UUID(str(run_id)),
        "step": UUID(str(step_id)),
    }


async def record_plan(store, run, stage, plan):
    """Keep the original intent and each subsequent qualification before selection."""
    params = _step(store, run["id"], stage)
    subject = (
        (
            await store.db.execute(
                text("""
        SELECT r.alert_id,r.incident_id,r.case_id,r.input_artifact_id,s.question_id
        FROM socai2.runs r JOIN socai2.run_steps s ON (s.tenant_id,s.run_id)=(r.tenant_id,r.id)
        WHERE r.tenant_id=:tenant AND r.id=:run AND s.id=:step FOR UPDATE OF r,s
    """),
                params,
            )
        )
        .mappings()
        .one_or_none()
    )
    kind = plan.get("subject_kind", "alert")
    if (
        subject is None
        or kind not in {"alert", "incident", "case"}
        or str(store.tenant_id) != str(run["tenant_id"])
        or not subject[kind + "_id"]
        or subject[kind + "_id"] != run[kind + "_id"]
        or str(subject[kind + "_id"]) != str(plan.get("subject_id", run[kind + "_id"]))
        or subject["input_artifact_id"] != run["input_artifact_id"]
    ):
        raise StoreError("knowledge_scope_mismatch")
    question = plan.get("question_id", subject["question_id"])
    if subject["question_id"] and question != subject["question_id"]:
        raise StoreError("knowledge_question_mismatch")
    frozen = {
        key: plan.get(key)
        for key in (
            "material_version",
            "need_key",
            "purpose",
            "channel",
            "selector",
            "profile_digest",
            "as_of",
            "owner_refs",
            "manifest",
            "revision",
        )
    }
    frozen["input_artifact_id"] = str(subject["input_artifact_id"])
    params.update(
        id=uuid4(),
        kind=kind,
        subject=subject[kind + "_id"],
        version=plan["material_version"],
        question=question,
        revision=plan.get("revision"),
        need=plan["need_key"],
        purpose=plan["purpose"],
        channel=plan["channel"],
        attempt=plan.get("attempt", 1),
        cutoff=datetime.fromisoformat(plan["as_of"]),
        fingerprint=digest(frozen),
        status=plan["status"],
        plan=json.dumps({**plan, "input_artifact_id": frozen["input_artifact_id"]}),
    )
    inserted = (
        await store.db.execute(
            text("""
        INSERT INTO socai2.knowledge_queries
          (tenant_id,id,run_id,step_id,subject_kind,subject_id,material_version,question_id,revision,
           need_key,purpose,channel,attempt,as_of,input_digest,status,plan)
        VALUES (:tenant,:id,:run,:step,:kind,:subject,:version,:question,:revision,
                :need,:purpose,:channel,:attempt,:cutoff,:fingerprint,:status,CAST(:plan AS jsonb))
        ON CONFLICT DO NOTHING RETURNING id
    """),
            params,
        )
    ).scalar_one_or_none()
    if inserted:
        return
    old = (
        await store.db.execute(
            text("""
        SELECT q.id,q.input_digest,q.plan,EXISTS(SELECT FROM socai2.context_items i
           WHERE (i.tenant_id,i.query_id)=(q.tenant_id,q.id)) AS selected
        FROM socai2.knowledge_queries q
        WHERE tenant_id=:tenant AND run_id=:run AND step_id=:step AND need_key=:need
          AND channel=:channel AND attempt=:attempt AND question_id IS NOT DISTINCT FROM :question
          AND revision IS NOT DISTINCT FROM :revision FOR UPDATE
    """),
            params,
        )
    ).one()
    if old.input_digest != params["fingerprint"]:
        raise StoreError("knowledge_input_conflict")
    if old.plan == json.loads(params["plan"]) or plan["status"] == "planned":
        return
    if old.selected:
        raise StoreError("knowledge_selection_frozen")
    await store.db.execute(
        text("""
        UPDATE socai2.knowledge_queries SET history=history || jsonb_build_array(plan),
         plan=CAST(:plan AS jsonb), status=:status,updated_at=clock_timestamp()
        WHERE tenant_id=:tenant AND id=:id
    """),
        dict(params, id=old.id),
    )


async def record_use(
    store, run, stage, request_id, alias, action, original_id=None, location=None
):
    """Only a selected item can be sent. Only a confirmed send can be cited."""
    if (
        action not in {"selected", "sent", "unknown", "cited"}
        or not alias
        or not request_id
    ):
        raise StoreError("knowledge_invalid_use")
    params = _step(store, run["id"], stage)
    params.update(
        request=UUID(str(request_id)),
        alias=alias,
        action=action,
        original=original_id,
        location=location,
    )
    if action == "selected":
        rows = (
            await store.db.execute(
                text("""
            SELECT q.id,q.question_id,q.revision,q.purpose,candidate
            FROM socai2.knowledge_queries q
            CROSS JOIN LATERAL jsonb_array_elements(q.plan->'candidates') candidate
            WHERE tenant_id=:tenant AND run_id=:run AND step_id=:step
              AND candidate->>'alias'=:alias AND COALESCE(candidate->>'exclusion','')=''
              AND EXISTS (
                SELECT FROM socai2.artifacts a JOIN socai2.run_steps s
                  ON (s.tenant_id,s.run_id,s.id)=(a.tenant_id,a.run_id,a.step_id)
                WHERE a.tenant_id=q.tenant_id AND a.run_id=q.run_id AND s.parent_step_id=q.step_id
                  AND a.id=:request AND a.kind='model_request'
                  AND a.content_json->'knowledge_map'->CAST(:alias AS text)=candidate->'binding'
              )
            FOR UPDATE OF q
        """),
                params,
            )
        ).all()
        if len(rows) != 1:
            raise StoreError("knowledge_selection_mismatch")
        row = rows[0]
        candidate = row.candidate
        binding = candidate["binding"]
        scope = digest(
            [str(params["run"]), str(params["step"]), row.question_id, row.revision]
        )
        params.update(
            item=uuid4(),
            query=row.id,
            scope=scope,
            document=UUID(candidate["document_id"]),
            revision=str(binding["revision"]),
            chunk=binding["chunk_index"],
            purpose=row.purpose,
            fingerprint=digest(candidate),
            snapshot=json.dumps(candidate),
        )
        await store.db.execute(
            text("""
            INSERT INTO socai2.context_items
              (tenant_id,id,query_id,scope_digest,alias,document_id,revision,chunk_index,purpose,snapshot_digest,snapshot)
            VALUES (:tenant,:item,:query,:scope,:alias,:document,:revision,:chunk,:purpose,:fingerprint,CAST(:snapshot AS jsonb))
            ON CONFLICT (tenant_id,scope_digest,alias) DO NOTHING
        """),
            params,
        )
    items = (
        await store.db.execute(
            text("""
        SELECT i.id,i.snapshot_digest FROM socai2.context_items i
        JOIN socai2.knowledge_queries q ON (q.tenant_id,q.id)=(i.tenant_id,i.query_id)
        WHERE q.tenant_id=:tenant AND q.run_id=:run AND q.step_id=:step AND i.alias=:alias
    """),
            params,
        )
    ).all()
    if len(items) != 1 or (
        action == "selected" and items[0].snapshot_digest != params["fingerprint"]
    ):
        raise StoreError("knowledge_item_mismatch")
    params.update(item=items[0].id, id=uuid4())
    if action != "selected":
        params["prior"] = "sent" if action == "cited" else "selected"
        if not (
            await store.db.execute(
                text("""
            SELECT EXISTS(SELECT FROM socai2.knowledge_uses
            WHERE tenant_id=:tenant AND item_id=:item AND request_id=:request AND action=:prior
              AND (action<>'sent' OR original_id=:original))
        """),
                params,
            )
        ).scalar_one():
            raise StoreError("knowledge_use_missing_predecessor")
    await store.db.execute(
        text("""
        INSERT INTO socai2.knowledge_uses (tenant_id,id,item_id,action,request_id,original_id,location)
        VALUES (:tenant,:id,:item,:action,:request,:original,:location) ON CONFLICT DO NOTHING
    """),
        params,
    )


async def read_basis(store, run_id, step_id):
    """Read frozen decisions and actual uses without further retrieval."""
    params = _step(store, run_id, step_id)

    async def rows(statement):
        return [
            dict(row)
            for row in (await store.db.execute(text(statement), params)).mappings()
        ]

    queries = await rows("""
        SELECT * FROM socai2.knowledge_queries WHERE tenant_id=:tenant AND run_id=:run AND step_id=:step
        ORDER BY created_at,id
    """)
    items = await rows("""
        SELECT i.* FROM socai2.context_items i
        JOIN socai2.knowledge_queries q ON (q.tenant_id,q.id)=(i.tenant_id,i.query_id)
        WHERE q.tenant_id=:tenant AND q.run_id=:run AND q.step_id=:step ORDER BY i.alias,i.id
    """)
    uses = await rows("""
        SELECT u.*,i.alias FROM socai2.knowledge_uses u
        JOIN socai2.context_items i ON (i.tenant_id,i.id)=(u.tenant_id,u.item_id)
        JOIN socai2.knowledge_queries q ON (q.tenant_id,q.id)=(i.tenant_id,i.query_id)
        WHERE q.tenant_id=:tenant AND q.run_id=:run AND q.step_id=:step ORDER BY u.created_at,u.id
    """)
    return {"queries": queries, "items": items, "uses": uses}
