"""Bind real tasks and attempts to immutable source versions, then check saved business evidence."""
import json

from sqlalchemy import func, select, text, update

from .analysis_task_store import S, T
from .baseline_store import F, StoreError, digest


async def active_work(store, kind, identity):
    return await store.one(select(T).where(*store.where(T, T.c.subject_type == kind,
        T.c.subject_id == identity, T.c.intent.in_(("initial", "check", "rerun")),
        T.c.state.in_(("accepted", "waiting", "running"))))
        .order_by((T.c.state == "running").desc(), T.c.submitted_at, T.c.id).limit(1))


async def release_inflight(store, attempt, ended_at, *, completed=False):
    """End the busy reservation in the same transaction as the task.

    A periodic tick may have postponed both the inbox and the subject timer.
    Release only receipts deferred by running work, never a failed claim or
    an unknown execution's reconciliation delay. Coverage is independent.
    """
    kind, sid = attempt["subject_type"], attempt["subject_id"]
    if kind not in {"case", "incident"}:
        return
    due = None
    if completed and attempt["run_id"]:
        from .analysis_dispatch_store import frozen_activity_id

        # Standalone profiles without activity support have no binding.
        if await store.one(select(F.c.id).where(*store.where(
                F, F.c.id == frozen_activity_id(attempt["id"]), F.c.run_id == attempt["run_id"]))):
            from .investigation_activity_trigger_store import postflight_check_at

            due = await postflight_check_at(store, attempt, ended_at)
    wait = due if due and due > ended_at else None
    released = await store.db.execute(text("""
        UPDATE socai2.change_receipts
        SET retry_at=:wait, reason_code=:reason
        WHERE tenant_id=:t AND consumer=:k AND subject_id=:sid AND processed_at IS NULL
          AND reason_code='work_in_progress'
    """), {"t": store.tenant_id, "k": kind, "sid": sid, "wait": wait,
           "reason": "activity_wait" if wait else "awaiting_check"})
    if released.rowcount or due:
        await store.db.execute(update(S).where(*store.where(
            S, S.c.subject_type == kind, S.c.subject_id == sid,
        )).values(next_check_at=func.least(S.c.next_check_at, due or ended_at)))


async def unresolved_execution(store, kind, identity, *, reconcile=False):
    """Local interruption is not a remote failure. Never rewrite the original attempt."""
    if kind not in {"incident", "case"}:
        return False
    rows = (await store.db.execute(text("""
        SELECT a.*,r.state AS run_state,r.ended_at AS run_end
        FROM socai2.analysis_attempts a
        JOIN socai2.analysis_tasks t ON t.tenant_id=a.tenant_id AND t.id=a.task_id
        LEFT JOIN socai2.runs r ON r.tenant_id=a.tenant_id AND r.id=a.run_id
          AND r.input_artifact_id=a.input_artifact_id AND
            ((a.subject_type='case' AND r.case_id=a.subject_id AND r.kind='baseline')
             OR (a.subject_type='incident' AND r.incident_id=a.subject_id AND r.kind='incident_diagnosis'))
        WHERE a.tenant_id=:t AND a.subject_type=:k AND a.subject_id=:sid
          AND t.intent IN ('initial','check','rerun') AND a.outcome='unknown'
    """), {"t": store.tenant_id, "k": kind, "sid": identity})).mappings()
    blocked = False
    for row in rows:
        if row["run_state"] not in {"failed", "completed"} or row["run_end"] is None:
            blocked = True
        elif reconcile:
            await finish_changes(store, row, row["run_state"])
    return blocked


_PENDING = """
    FROM socai2.change_targets x JOIN socai2.change_events e USING(tenant_id,change_id)
    WHERE x.tenant_id=:t AND x.subject_type=:k AND x.subject_id=:sid AND x.impact<>'record_only'
      AND NOT EXISTS (SELECT FROM socai2.work_changes v WHERE v.tenant_id=x.tenant_id
        AND v.subject_type=x.subject_type AND v.subject_id=x.subject_id
        AND v.change_id=x.change_id AND v.verified_at IS NOT NULL)
"""


async def link_pending(store, task):
    await store.db.execute(text("""
        INSERT INTO socai2.work_changes(tenant_id,change_id,subject_type,subject_id,task_id,reason_code)
        SELECT x.tenant_id,x.change_id,x.subject_type,x.subject_id,:task,'queued'
    """ + _PENDING + " ON CONFLICT DO NOTHING"),
        {"t": store.tenant_id, "k": task["subject_type"], "sid": task["subject_id"], "task": task["id"]})


async def _input(store, attempt):
    """Return no selection for unreadable originals. Never select from mutable current links."""
    rid, sid = attempt["run_id"], attempt["subject_id"]
    if attempt["subject_type"] == "incident":
        from .incident_inputs import validate_selection
        from .stage_inputs import valid_original

        record = await store.one(text("""
            SELECT * FROM socai2.artifacts WHERE tenant_id=:t AND id=:fid AND run_id=:rid
              AND incident_id=:sid AND kind='input_snapshot'
        """).bindparams(t=store.tenant_id, fid=attempt["input_artifact_id"], rid=rid, sid=sid))
        if not valid_original(record, attempt["input_digest"]):
            return None
        source = record["content_json"]
        try:
            validate_selection(source, store.tenant_id, sid)
        except StoreError:
            return None
        return source
    context = (await store.db.execute(text("SELECT socai2.baseline_bound_context(:t,:rid)"),
        {"t": store.tenant_id, "rid": rid})).scalar_one()
    if not context or context.get("case_id") != str(sid):
        return None
    try:
        context_id, _ = await store.read_context_record(sid, rid)
    except StoreError:
        return None
    if digest((context.get("update_context") or {}).get("business_view")) != attempt["input_digest"]:
        return None
    return {**context, "_context_id": str(context_id)}


def _selected(event, source, incident):
    if source is None:
        return None
    ref = event["after_ref"] or {}
    aid, kind = ref.get("alert_id"), event["change_kind"]
    if kind == "incident_diagnosis":
        item = source["incidents"].get(str(event["source_id"]))
        return bool(item and item.get("diagnosis_usable") and
                    (item.get("diagnosis") or {}).get("id") == ref["diagnosis_id"])
    if kind == "task_feedback":
        item = source["tasks"].get(str(event["source_id"]))
        return bool(item and item["usable_feedback"] and item["revision"]["id"] == ref["task_revision_id"])
    if kind in {"member_removed", "case_member_removed"}:
        return False
    item = (next((m for m in source["members"] if m["alert"]["id"] == aid), None)
            if incident else source["alerts"].get(aid))
    if not item or not ref.get("material_id") or (item.get("material") or {}).get("id") != ref["material_id"]:
        return False
    if kind in {"alert_triage", "alert_feedback"}:
        name = "triage" if kind == "alert_triage" else "feedback"
        if name == "triage":
            usable = ((source.get("triage_validation") or {}).get(aid, {}).get("usable")
                      if incident else item.get("triage_usable"))
            if not usable:
                return False
        return bool(ref.get("assessment_id") and (item.get(name) or {}).get("id") == ref["assessment_id"])
    if event["impact"] == "follow":
        return item["membership"].get("id") in event["followed_memberships"]
    return bool(ref.get("membership_id") and item["membership"].get("id") == ref["membership_id"])


async def freeze_changes(store, attempt):
    if attempt["subject_type"] not in {"incident", "case"}:
        return
    args = {"t": store.tenant_id, "k": attempt["subject_type"], "sid": attempt["subject_id"]}
    # Capture the boundary in the bind transaction, including sources whose
    # asynchronous inbox has not caught up. Late arrivals cannot join this Run.
    events = (await store.db.execute(text("""
        SELECT x.change_id,x.impact,e.change_kind,e.after_ref,e.source_id,
          ARRAY(SELECT child.after_ref->>'membership_id' FROM socai2.change_events child
            WHERE child.tenant_id=x.tenant_id AND child.upstream_change_id=x.change_id
              AND child.after_ref->>'case_id'=x.subject_id::text AND child.change_kind='case_member_added')
              AS followed_memberships,
          (SELECT max(s.change_sequence) FROM socai2.change_targets s
           WHERE s.tenant_id=:t AND s.subject_type=:k AND s.subject_id=:sid) AS boundary
    """ + _PENDING), args)).mappings().all()
    if not events:
        return
    source = await _input(store, attempt)
    values = []
    for event in events:
        selected = _selected(event, source, args["k"] == "incident")
        values.append(dict(**args, task=attempt["task_id"], attempt=attempt["id"], rid=attempt["run_id"],
                           change=event["change_id"], boundary=event["boundary"], selected=selected,
                           reason="frozen" if selected else "not_selected" if selected is False else "input_unverified"))
    await store.db.execute(text("""
        INSERT INTO socai2.work_changes(tenant_id,change_id,subject_type,subject_id,task_id,
            attempt_id,run_id,frozen_sequence,selected,reason_code)
        VALUES (:t,:change,:k,:sid,:task,:attempt,:rid,:boundary,:selected,:reason)
        ON CONFLICT DO NOTHING
    """), values)


async def _incident_proofs(store, attempt, source):
    from .case_incident_scope import verified_analyzed

    row = await store.one(text("""
        SELECT d.id,d.diagnosis FROM socai2.incident_diagnoses d JOIN socai2.artifacts f
          ON f.tenant_id=d.tenant_id AND f.id=d.input_artifact_id AND f.sha256=d.source_fingerprint
        WHERE d.tenant_id=:t AND d.incident_id=:sid AND d.source_run_id=:rid
          AND d.input_artifact_id=:fid AND d.state='completed'
    """).bindparams(t=store.tenant_id, sid=attempt["subject_id"], rid=attempt["run_id"],
                   fid=attempt["input_artifact_id"]))
    if not row or (row["diagnosis"] or {}).get("validation_state") != "accepted":
        return {}
    analyzed = verified_analyzed(source["input_selection"], row["diagnosis"])
    if not analyzed:
        return {}
    unresolved = row["diagnosis"]["delivery_assessment"]["review_items"]["unresolved_member_ids"]
    return {aid: {"diagnosis_id": str(row["id"]), "alert_id": aid, "basis": "member_coverage"}
            for aid in analyzed.difference(unresolved)}


async def _case_proofs(store, attempt, source):
    rows = (await store.db.execute(text("""
        SELECT m.alert_id,m.material_id,b.result_id,b.evidence_refs
        FROM socai2.run_members m JOIN socai2.result_members b
          USING(tenant_id,case_id,run_id,alert_id)
        JOIN socai2.results r ON r.tenant_id=m.tenant_id AND r.case_id=m.case_id
          AND r.source_run_id=m.run_id AND r.id=b.result_id AND r.input_artifact_id=:fid
        WHERE m.tenant_id=:t AND m.case_id=:sid AND m.run_id=:rid AND m.read_state='read'
          AND m.analysis_state='analyzed' AND b.assessment_state='analyzed'
          AND r.kind='baseline' AND r.validation_state='accepted'
    """), {"t": store.tenant_id, "sid": attempt["subject_id"], "rid": attempt["run_id"],
               "fid": attempt["input_artifact_id"]})).mappings()
    proofs = {}
    for row in rows:
        aid = str(row["alert_id"])
        item = source["alerts"].get(aid)
        if not item or (item.get("material") or {}).get("id") != str(row["material_id"]):
            continue
        proof = {"result_id": str(row["result_id"]), "alert_id": aid, "basis": "result_member"}
        proofs[aid] = proof
        for ref in row["evidence_refs"]:
            if ref["type"] == "task_revision":
                proofs[("task_feedback", ref["id"])] = {**proof, "task_revision_id": ref["id"]}
            if ref["type"] != "artifact" or ref["id"] != source["_context_id"]:
                continue
            path = ref.get("source_path") or ""
            for iid, incident in source["incidents"].items():
                if (path.startswith(f"$.incidents.{iid}.diagnosis.")
                        and aid in (incident.get("diagnosis_scope") or {}).get("case_covered_alert_ids", [])):
                    proofs[("incident_diagnosis", iid)] = {**proof, "source_path": path}
            for name in ("feedback", "triage"):
                if path == f"$.alerts.{aid}.{name}":
                    proofs[("alert_" + name, aid)] = {**proof, "source_path": path}
    return proofs


async def finish_changes(store, attempt, outcome):
    if attempt["subject_type"] not in {"incident", "case"} or not attempt["run_id"]:
        return
    args = {"t": store.tenant_id, "aid": attempt["id"], "rid": attempt["run_id"], "task": attempt["task_id"]}
    pending = (await store.db.execute(text("""
        SELECT w.change_id,w.selected,e.change_kind,e.source_id,e.after_ref
        FROM socai2.work_changes w JOIN socai2.change_events e USING(tenant_id,change_id)
        WHERE w.tenant_id=:t AND w.attempt_id=:aid AND w.run_id=:rid AND w.task_id=:task
          AND w.verified_at IS NULL AND w.selected IS TRUE
    """), args)).mappings().all()
    if not pending:
        return
    proofs = {}
    incident = attempt["subject_type"] == "incident"
    if outcome == "completed" and (source := await _input(store, attempt)):
        proofs = await (_incident_proofs if incident else _case_proofs)(store, attempt, source)
    values = []
    for event in pending:
        kind, ref = event["change_kind"], event["after_ref"]
        key = ref.get("alert_id")
        if kind == "task_feedback":
            key = (kind, ref["task_revision_id"])
        elif kind == "incident_diagnosis" or (not incident and kind.startswith("alert_")):
            key = (kind, str(event["source_id"]))
        proof = proofs.get(key)
        reason = "verified" if proof else {"completed": "coverage_missing", "unknown": "execution_unknown",
                                          "failed": "execution_failed"}[outcome]
        values.append(dict(**args, change=event["change_id"], reason=reason,
                           proof=json.dumps(proof) if proof else None))
    await store.db.execute(text("""
        UPDATE socai2.work_changes SET proof=CAST(:proof AS jsonb),reason_code=:reason,
          verified_at=CASE WHEN CAST(:proof AS jsonb) IS NOT NULL THEN clock_timestamp() END
        WHERE tenant_id=:t AND task_id=:task AND attempt_id=:aid AND run_id=:rid
          AND change_id=:change AND verified_at IS NULL
    """), values)
