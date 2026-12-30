"""Per-Case event journal. The caller owns the Case lock and transaction."""

import re
from uuid import uuid5

from sqlalchemy import BigInteger, bindparam, text
from sqlalchemy.dialects.postgresql import JSONB

from .baseline_store import StoreError
from .investigation_memory_contracts import (
    CaseMembership,
    IncidentInflow,
    MaterialRevision,
    MembershipCorrection,
    QuestionOpened,
)

SCHEMA = "socai2.investigation-memory.v1"
ACTION = "investigation_memory_appended"
INVALID = "memory_history_invalid"

# A single snapshot covers the head, the journal, every original and command
# receipt. A missing side of a join must not present as an empty/shorter Case.
_REPLAY = text("""
WITH snapshots AS (
 SELECT id, content_json, sha256, size_bytes, material_state, created_by, captured_at, source_refs
 FROM socai2.artifacts WHERE tenant_id=:tenant AND case_id=:cid
 AND schema_version=:schema AND kind='source_snapshot' AND run_id IS NULL
), commands AS (
 SELECT a.id AS aid,a.operation_id,a.actor,t.after_value->'operation_receipt' AS receipt
 FROM socai2.activities a JOIN socai2.activity_targets t
 ON a.tenant_id=t.tenant_id AND a.id=t.activity_id AND t.case_id=a.subject_case_id
 WHERE a.tenant_id=:tenant AND a.subject_case_id=:cid AND a.action=:action
 AND t.result_state='succeeded'
), journal AS (
 SELECT * FROM socai2.memory_events WHERE tenant_id=:tenant AND case_id=:cid
), head AS (
 SELECT last_sequence,version FROM socai2.memory_heads WHERE tenant_id=:tenant AND case_id=:cid
)
SELECT s.*,c.*,h.*,e.recorded_at AS event_time,to_jsonb(e)-'recorded_at' AS event
 FROM snapshots s FULL JOIN journal e ON s.id=e.artifact_id
 FULL JOIN commands c ON c.receipt#>>'{outcome,artifact_id}'=s.id::text
 FULL JOIN head h ON true
 WHERE :upto IS NULL OR s.id IS NULL OR e.artifact_id IS NULL
 OR e.sequence<=:upto OR s.content_json#>'{payload,sequence}'<=to_jsonb(:upto)
 ORDER BY COALESCE(s.content_json#>'{payload,sequence}',to_jsonb(e.sequence),c.receipt#>'{outcome,sequence}')
""").bindparams(bindparam("upto", type_=BigInteger))


async def entries(store, cid, upto):
    return await store.db.stream(
        _REPLAY.bindparams(
            tenant=store.tenant_id,
            cid=cid,
            schema=SCHEMA,
            action=ACTION,
            upto=upto,
        )
    )


def source_identity(cid, payload, operation=None):
    if isinstance(payload, CaseMembership):
        return uuid5(cid, f"{SCHEMA}:case-membership:{payload.operation_key}")
    if isinstance(payload, MembershipCorrection):
        return uuid5(cid, f"{SCHEMA}:membership-review:{payload.decision_id}")
    if isinstance(payload, IncidentInflow):
        return uuid5(
            cid, f"{SCHEMA}:follow:{payload.operation_key}:{payload.incident_id}"
        )
    if isinstance(payload, MaterialRevision):
        return uuid5(cid, f"{SCHEMA}:material-revision:{payload.sequence}")
    return uuid5(cid, f"{SCHEMA}:{operation}")


def event_record(
    tenant,
    state,
    change,
    artifact,
    refs,
    content,
    *,
    operation=None,
    activity=None,
    request_hash=None,
):
    """Derive version pairs from replay, including the independent assignment counter."""
    item = change.payload
    cid = state.case_id
    if artifact != source_identity(cid, item, operation):
        raise StoreError(INVALID)
    if isinstance(item, QuestionOpened):
        if item.operation_key is not None:
            if item.operation_key != operation:
                raise StoreError(INVALID)
        elif item.question_id != uuid5(
            cid,
            f"investigation:{item.run_id}:{item.context_artifact_id}:{item.question_key}",
        ):
            raise StoreError(INVALID)
    if isinstance(item, (IncidentInflow, CaseMembership)):
        operation = item.operation_key
    if isinstance(item, MembershipCorrection):
        operation = item.decision_id
    affected = set(change.affected_question_ids)
    return {
        "tenant_id": str(tenant),
        "case_id": str(cid),
        "sequence": item.sequence,
        "artifact_id": str(artifact),
        "kind": item.kind,
        "actor_id": str(item.actor_id) if item.actor_id else None,
        "question_id": str(item.question_id) if hasattr(item, "question_id") else None,
        "versions": {
            str(q.question_id): [q.version, q.assignment_version]
            for q in state.questions
            if q.question_id in affected
        },
        "affected_question_ids": list(map(str, change.affected_question_ids)),
        "content_json": content,
        "source_refs": refs,
        "operation_key": str(operation) if operation else None,
        "incident_id": str(item.incident_id)
        if isinstance(item, (IncidentInflow, MembershipCorrection))
        else None,
        "activity_id": str(activity) if activity else None,
        "request_hash": request_hash,
    }


def checked_record(store, state, change, row, refs):
    item = change.payload
    command = {}
    if row["source_refs"] != refs:
        raise StoreError(INVALID)
    if isinstance(item, (IncidentInflow, CaseMembership, MaterialRevision, MembershipCorrection)):
        if row["aid"] is not None:
            raise StoreError(INVALID)
    else:
        receipt = row["receipt"]
        if (
            not row["aid"]
            or row["actor"].get("user_id") != str(item.actor_id)
            or not isinstance(receipt, dict)
            or not re.fullmatch("[0-9a-f]{64}", str(receipt.get("request_hash")))
            or receipt.get("outcome")
            != {
                "artifact_id": str(row["id"]),
                "sequence": item.sequence,
                "affected_question_ids": list(map(str, change.affected_question_ids)),
            }
        ):
            raise StoreError(INVALID)
        command = {
            "operation": row["operation_id"],
            "activity": row["aid"],
            "request_hash": receipt["request_hash"],
        }
    return event_record(
        store.tenant_id, state, change, row["id"], refs, row["content_json"], **command
    )


_APPEND = text("""
WITH advanced AS (
 INSERT INTO socai2.memory_heads AS h (tenant_id,case_id,last_sequence,version)
 VALUES (:tenant,:cid,:seq,:seq)
 ON CONFLICT (tenant_id,case_id) DO UPDATE
 SET last_sequence=excluded.last_sequence,version=h.version+1
 WHERE h.last_sequence=excluded.last_sequence-1
 RETURNING last_sequence
)
INSERT INTO socai2.memory_events
 SELECT e.* FROM advanced, jsonb_populate_record(NULL::socai2.memory_events,:event) e
 RETURNING sequence
""").bindparams(bindparam("event", type_=JSONB))


async def append_event(store, state, change, record):
    result = await store.db.execute(
        _APPEND.bindparams(
            tenant=store.tenant_id,
            cid=state.case_id,
            seq=change.payload.sequence,
            event={**record, "recorded_at": change.payload.recorded_at.isoformat()},
        )
    )
    if result.scalar_one_or_none() != change.payload.sequence:
        raise StoreError(INVALID)
