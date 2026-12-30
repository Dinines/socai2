"""Read-only change history in a repeatable-read transaction. No scanner side effects."""
import base64
import binascii
import json
from datetime import datetime

from sqlalchemy import text

from .baseline_store import StoreError, digest
from .investigation_activity_trigger_store import read_trigger


def _cursor(value, scope):
    try:
        point = json.loads(base64.b64decode(value, altchars=b"-_", validate=True))
        if set(point) != {"scope", "at", "head", "before", "revision"} or point["scope"] != scope:
            raise ValueError
        observed = datetime.fromisoformat(point["at"])
        if (observed.tzinfo is None or type(point["head"]) is not int or type(point["before"]) is not int
                or not 0 < point["before"] <= point["head"] < 2**63):
            raise ValueError
        return point
    except (ValueError, TypeError, KeyError, binascii.Error, OverflowError):
        raise StoreError("invalid_cursor", 422) from None


async def _assessment(store, subject):
    assessment = subject["current_assessment_id"]
    row = await store.one(text("""
        SELECT a.id,a.revision,a.origin,a.scope_revision,
          CASE WHEN a.origin='model' AND a.validity='accepted' AND count(s.id)=1
               THEN (array_agg(r.source_run_id))[1] END AS run_id
        FROM socai2.case_assessments a LEFT JOIN socai2.case_assessment_sources s
          ON s.tenant_id=a.tenant_id AND s.case_id=a.case_id AND s.assessment_id=a.id
        LEFT JOIN socai2.results r ON r.tenant_id=a.tenant_id AND r.case_id=a.case_id
          AND r.id=s.result_id AND r.kind='baseline' AND r.validation_state='accepted'
        WHERE a.tenant_id=:t AND a.case_id=:sid AND a.id=:aid
        GROUP BY a.id,a.revision,a.origin,a.validity,a.scope_revision
    """).bindparams(t=store.tenant_id, sid=subject["id"], aid=assessment)) if assessment else None
    if row and row["run_id"]:
        fresh = await store.input_freshness(row["run_id"])
    elif row and subject["scope_revision"] != row["scope_revision"]:
        fresh = {"state": "stale", "reasons": ["scope_changed"]}
    else:
        fresh = {"state": "unverified", "reasons": ["assessment_run_unbound" if row else "no_current_assessment"]}
    return dict(row) if row else None, fresh


# All aggregates have the same tenant, subject, filter and high-water mark as
# the page. A change in a prior receipt or task invalidates continuation.
_BASE = """
    FROM socai2.change_targets x JOIN socai2.change_events e USING(tenant_id,change_id)
    LEFT JOIN socai2.change_receipts c ON c.tenant_id=x.tenant_id AND c.consumer=x.subject_type
      AND c.subject_id=x.subject_id AND c.change_id=x.change_id
    LEFT JOIN LATERAL (
      SELECT jsonb_agg(jsonb_build_object('task_id',w.task_id,'task_state',a.state,'attempt_id',w.attempt_id,
        'run_id',w.run_id,'run_state',r.state,'attempt_outcome',b.outcome,
        'execution_state',CASE WHEN b.outcome='unknown' AND r.state IN ('completed','failed') AND r.ended_at IS NOT NULL
          THEN r.state ELSE coalesce(b.outcome,r.state,a.state) END,'frozen_sequence',w.frozen_sequence,
        'selected',w.selected,'verified_at',w.verified_at,'proof',w.proof,
        'reason_code',CASE WHEN b.outcome='unknown' AND (r.state IS NULL OR r.state NOT IN ('completed','failed'))
          THEN 'execution_unknown' WHEN w.attempt_id IS NULL AND a.state IN ('skipped','failed')
          THEN coalesce(a.reason_code,a.state) ELSE w.reason_code END)
        ORDER BY a.submitted_at DESC,b.attempt_no DESC,a.id) AS work,
        max(w.verified_at) AS verified_at
      FROM socai2.work_changes w JOIN socai2.analysis_tasks a ON a.tenant_id=w.tenant_id
        AND a.subject_type=w.subject_type AND a.subject_id=w.subject_id AND a.id=w.task_id
      LEFT JOIN socai2.analysis_attempts b ON b.tenant_id=w.tenant_id AND b.task_id=w.task_id AND b.id=w.attempt_id
      LEFT JOIN socai2.runs r ON r.tenant_id=b.tenant_id AND r.id=b.run_id AND r.id=w.run_id
      WHERE w.tenant_id=x.tenant_id AND w.subject_type=x.subject_type AND w.subject_id=x.subject_id
        AND w.change_id=x.change_id AND (CAST(:rid AS uuid) IS NULL OR w.run_id=:rid)
        AND (w.attempt_id IS NOT NULL OR NOT EXISTS (
          SELECT FROM socai2.work_changes bnd WHERE bnd.tenant_id=w.tenant_id AND bnd.task_id=w.task_id
            AND bnd.change_id=w.change_id AND bnd.attempt_id IS NOT NULL))
    ) q ON true
    WHERE x.tenant_id=:t AND x.subject_type=:k AND x.subject_id=:sid
      AND (CAST(:cid AS uuid) IS NULL OR x.change_id=:cid)
      AND (CAST(:rid AS uuid) IS NULL OR q.work IS NOT NULL) AND x.change_sequence<=:head
"""
_SUMMARY = """
    SELECT count(*) AS total, count(c.received_at) AS received,count(c.processed_at) AS processed,
        count(*) FILTER (WHERE x.impact<>'record_only') AS reviewable,
        count(q.verified_at) AS verified,
        md5(string_agg(jsonb_build_array(x.change_id,c.received_at,c.processed_at,c.reason_code,
          c.retry_at,q.work)::text,',' ORDER BY x.change_sequence)) AS revision
""" + _BASE
_PAGE = """
    SELECT x.change_id,x.change_sequence,x.subject_type,x.subject_id,x.impact,
      e.source_type,e.source_id,e.source_version,e.change_kind,e.operation_key,e.occurred_at,
      e.before_ref,e.after_ref || coalesce(CASE
        WHEN e.source_type='case_member' THEN (
          SELECT jsonb_build_object('memory_sequence',m.sequence,
              'affected_question_count',cardinality(m.affected_question_ids),
              'feedback_count',coalesce(jsonb_array_length(m.content_json#>'{payload,feedback}'),0))
          FROM socai2.memory_events m WHERE m.tenant_id=x.tenant_id AND m.case_id=x.subject_id
            AND m.operation_key::text=e.operation_key AND m.kind IN ('case_membership','incident_inflow')
            AND m.content_json#>>'{payload,scope_revision}'=e.source_version::text)
        WHEN e.change_kind='task_feedback' THEN (
          SELECT jsonb_build_object('origin_question_id',t.after_value->'origin_question_id',
              'origin_question_version',t.after_value->'origin_question_version',
              'review_state',CASE WHEN v.state='completed' THEN 'pending' ELSE 'withdrawn' END)
          FROM socai2.activities a JOIN socai2.activity_targets t
            ON t.tenant_id=a.tenant_id AND t.activity_id=a.id AND t.task_id=e.source_id
          JOIN socai2.task_revisions v ON v.tenant_id=a.tenant_id AND v.case_id=a.subject_case_id
            AND v.task_id=t.task_id AND v.id::text=e.after_ref->>'task_revision_id'
          WHERE a.tenant_id=x.tenant_id AND a.subject_case_id=x.subject_id AND a.action='human_task_created'
            AND t.result_state='succeeded' AND t.after_value ? 'origin_question_id')
        END,'{}'::jsonb) AS after_ref,e.upstream_change_id,c.received_at,c.processed_at,
      c.reason_code AS processing_reason,c.retry_at,q.work,q.verified_at,
      ARRAY(SELECT z.subject_id FROM socai2.change_targets z
        WHERE z.tenant_id=x.tenant_id AND z.change_id=x.change_id AND z.subject_type='case'
        ORDER BY z.subject_id) AS target_case_ids,
      ARRAY(SELECT DISTINCT y.subject_id FROM socai2.change_events child
        JOIN socai2.change_targets y ON y.tenant_id=child.tenant_id AND y.change_id=child.change_id
        WHERE child.tenant_id=x.tenant_id AND child.upstream_change_id=x.change_id
          AND child.change_kind='case_member_added' AND y.subject_type='case' ORDER BY y.subject_id) AS receiving_case_ids
""" + _BASE + """
      AND (CAST(:before AS bigint) IS NULL OR x.change_sequence<:before)
    ORDER BY x.change_sequence DESC LIMIT :size
"""


def _item(row, pending, *, incident_deadline=None):
    data = dict(row)
    work = data["work"] = data["work"] or []
    latest = work[0] if work else {}
    ref = data["after_ref"] or {}
    if data["change_kind"] == "case_member_added":
        data["receiving_case_ids"] = [data["subject_id"]]
    if ref.get("receiving_case_id"):
        data["receiving_case_ids"] = sorted(set(map(str, data["receiving_case_ids"])) | {ref["receiving_case_id"]})
    deadline = pending.get(ref.get("alert_id"))
    if data["subject_type"] == "incident" and (
            data["change_kind"] != "member_added" or not deadline
            or deadline.membership_id and deadline.membership_id != ref.get("membership_id")):
        deadline = None
    data["deadline_at"] = ((incident_deadline or deadline.deadline_at)
                           if deadline and deadline.material_id == ref.get("material_id")
                           and not data["verified_at"] else None)
    data["analysis_task_id"] = latest.get("task_id")
    data["human_task_id"] = ref.get("task_id")
    data["task_revision_id"] = ref.get("task_revision_id")
    data["selected"] = latest.get("selected")
    data["received"] = data["received_at"] is not None
    data["processed"] = data["processed_at"] is not None
    data["verified"] = data["verified_at"] is not None
    data["pending"] = not data["verified"] and data["impact"] != "record_only"
    reason = data["processing_reason"]
    if data["verified"]:
        reason, action = "verified", "none"
    elif not data["pending"]:
        reason, action = "record_only", "none"
    elif reason == "execution_unknown" or latest.get("reason_code") == "execution_unknown":
        reason, action = "execution_unknown", "reconcile_execution"
    elif reason in {"expired", "closed", "not_registered", "subject_scope_empty"}:
        action = "manual_review"
    elif not data["processed"] and data["retry_at"] and reason not in {"work_in_progress", "activity_wait"}:
        action = "retry_check"
    elif latest.get("task_state") in {"running", "waiting", "accepted"}:
        reason, action = latest["reason_code"], "await_task"
    elif not data["received"]:
        reason, action = "awaiting_receipt", "receive"
    elif data["deadline_at"]:
        reason, action = "activity_wait", "await_deadline"
    elif not data["processed"]:
        action = "check"
    else:
        reason = latest.get("reason_code") or reason
        action = "review_reference" if data["impact"] in {"reference_changed", "review"} else "review_pending"
    data.update(reason_code=reason, next_action=action)
    return data


async def read_updates(store, kind, identity, *, limit, cursor=None, change_id=None, run_id=None):
    if kind not in {"incident", "case"}:
        raise StoreError("invalid_input", 422)
    subject = await store.subject(kind, identity)
    scope = digest(["updates.v1", str(store.tenant_id), kind, str(identity), str(change_id), str(run_id)])
    marker = _cursor(cursor, scope) if cursor is not None else None
    args = {"t": store.tenant_id, "k": kind, "sid": identity, "cid": change_id, "rid": run_id}
    current = await store.one(text("""
        SELECT max(x.change_sequence) AS head,
          (SELECT max(m.member_version) FROM socai2.membership_changes m
           WHERE m.tenant_id=:t AND m.incident_id=:sid) AS member_version,
          (SELECT s.next_check_at FROM socai2.analysis_subject_state s
           WHERE s.tenant_id=:t AND s.subject_type=:k AND s.subject_id=:sid) AS next_check_at
        FROM socai2.change_targets x WHERE x.tenant_id=:t AND x.subject_type=:k AND x.subject_id=:sid
    """).bindparams(t=store.tenant_id, k=kind, sid=identity))
    head = marker["head"] if marker else current["head"]
    observed = datetime.fromisoformat(marker["at"]) if marker else await store.now()
    args.update(head=head, before=marker["before"] if marker else None, size=limit+1)
    summary = (await store.db.execute(text(_SUMMARY), args)).mappings().one()
    trigger = await read_trigger(store, kind, identity)
    pending = trigger.pending_members if trigger else {}
    fields = {"observed_at": observed, "subject_type": kind, "subject_id": identity, "change_sequence": head,
                  "next_check_at": current["next_check_at"]}
    if kind == "case":
        from .investigation_opening import opening_status

        assessment, fresh = await _assessment(store, subject)
        verification = None
        if assessment:
            # Filters locate evidence, they can never change the applicability
            # of the current judgment for the entire Case.
            whole = summary
            if change_id is not None or run_id is not None:
                whole = (await store.db.execute(text(_SUMMARY), {**args, "cid": None, "rid": None})).mappings().one()
            verification = ("pending" if fresh["state"] != "current" or whole["reviewable"] != whole["verified"]
                            else "verified" if whole["verified"] else "unverified")
        fields.update(scope_revision=subject["scope_revision"], current_assessment=assessment,
                      input_freshness=fresh, verification=verification,
                      opening=(await opening_status(store, identity)).model_dump())
    else:
        fields.update(scope_revision=current["member_version"], active_case_id=subject["active_case_id"])
    revision = digest([scope, head, summary["revision"], str(fields), str(trigger.observed_at) if trigger else None])
    if marker and (revision != marker["revision"] or head > (current["head"] or 0)):
        raise StoreError("invalid_cursor", 422)
    rows = (await store.db.execute(text(_PAGE), args)).mappings().all()
    deadline = trigger.decision.deadline_at if kind == "incident" and trigger else None
    items = [_item(row, pending, incident_deadline=deadline) for row in rows[:limit]]
    token = None
    if len(rows) > limit:
        point = {"scope": scope, "head": head, "before": items[-1]["change_sequence"],
                     "at": observed.isoformat(), "revision": revision}
        token = base64.urlsafe_b64encode(json.dumps(point).encode()).decode()
    known = bool(summary["reviewable"])
    counts = {key: summary[key] for key in ("total", "received", "processed")}
    counts.update(verified=summary["verified"] if known else None,
                  pending=summary["reviewable"] - summary["verified"] if known else None)
    return dict(**fields, coverage=counts, items=items, next_cursor=token)
