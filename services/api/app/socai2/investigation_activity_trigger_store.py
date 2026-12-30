"""Append-only activity decisions in the caller's subject transaction."""
from uuid import UUID, uuid4

from pydantic import ValidationError
from sqlalchemy import func, insert, select, text, update

from .analysis_dispatch_store import ACTIVITY_TRIGGER_SCHEMA, frozen_activity_id
from .analysis_task_store import A, S, T
from .baseline_context import reference
from .baseline_store import F, StoreError, digest, encoded
from .investigation_activity_store import read_activity, save_activity
from .investigation_activity_trigger import (
    Decision,
    TriggerRecord,
    business_change,
    evaluate_activity,
)

SCHEMA = ACTIVITY_TRIGGER_SCHEMA


def _parent(subject_type):
    if subject_type not in {"incident", "case"}:
        raise ValueError("invalid activity subject")
    return F.c[subject_type + "_id"]


async def save_trigger(store, record: TriggerRecord) -> UUID:
    """Scans are independent observations. A bound attempt has just one frozen version."""
    if record.phase == "freeze":
        if not (record.attempt_id and record.task_id and record.run_id):
            raise StoreError("activity_attempt_not_bound")
        identity = frozen_activity_id(record.attempt_id)
    else:
        identity = uuid4()
    body = record.model_dump(mode="json")
    length, sha = len(encoded(body)), digest(body)
    await store.db.execute(insert(F).values(
        id=identity, tenant_id=store.tenant_id, **{_parent(record.subject_type).name: record.subject_id},
        run_id=record.run_id, kind="source_snapshot", schema_version=SCHEMA,
        content_json=body, mime_type="application/json", sha256=sha, size_bytes=length,
        captured_at=func.clock_timestamp(), material_state="complete",
        source_refs=[reference("artifact", record.activity_id, "execution_receipt")],
        retention={"original_size_bytes": length, "retained_size_bytes": length,
                   "original_sha256": sha, "retained_sha256": sha, "truncated": False,
                   "reason": None, "omitted_paths": []},
    ))
    return identity


async def read_trigger(
    store, subject_type, subject_id, *, phase=None, attempt_id=None, task_id=None, artifact_id=None,
) -> TriggerRecord | None:
    """Read a specific frozen attempt, a decision by ID, or the latest matching decision."""
    query = select(F).where(*store.where(
        F, _parent(subject_type) == subject_id, F.c.kind == "source_snapshot", F.c.schema_version == SCHEMA,
    ))
    if attempt_id is not None:
        query = query.where(F.c.id == frozen_activity_id(attempt_id))
    if artifact_id is not None:
        query = query.where(F.c.id == artifact_id)
    if phase:
        phases = (phase,) if isinstance(phase, str) else phase
        query = query.where(F.c.content_json["phase"].astext.in_(phases))
    if task_id:
        query = query.where(F.c.content_json["task_id"].astext == str(task_id))
    row = await store.one(query.order_by(F.c.captured_at.desc(), F.c.id.desc()).limit(1))
    if not row:
        return None
    body = row["content_json"]
    try:
        record = TriggerRecord.model_validate(body)
    except ValidationError:
        raise StoreError("activity_trigger_invalid") from None
    if (row["material_state"] != "complete" or row["sha256"] != digest(body)
            or row["size_bytes"] != len(encoded(body)) or row["run_id"] != record.run_id
            or record.subject_id != subject_id or record.subject_type != subject_type
            or (attempt_id and (record.attempt_id != attempt_id or record.phase != "freeze"))):
        raise StoreError("activity_trigger_invalid")
    return record


async def read_progress(store, state, *, stopped=False) -> TriggerRecord | None:
    """Use the original task state as the commit pointer, never the newest activity.

    The returned scope is processed input (or a stop guard), not a claim of coverage.
    Missing bindings from older configurations stay missing.
    """
    if not state:
        return None
    subject_type, subject_id = state["subject_type"], state["subject_id"]
    key = state["stopped_task_id" if stopped else "last_completed_attempt_id"]
    if key is None:
        return None
    attempt = await store.one(select(A).where(*store.where(
        A, A.c.subject_type == subject_type, A.c.subject_id == subject_id,
        A.c.task_id == key if stopped else A.c.id == key,
    )).order_by(A.c.attempt_no.desc()).limit(1))
    if not attempt or not attempt["run_id"] or attempt["local_state"] != "ended":
        return None
    expected = {"failed", "unknown"} if stopped else {"completed"}
    if attempt["outcome"] not in expected:
        raise StoreError("activity_attempt_outcome_mismatch")
    record = await read_trigger(store, subject_type, subject_id, attempt_id=attempt["id"])
    if record and (record.task_id != attempt["task_id"] or record.run_id != attempt["run_id"]
                   or record.input_digest != attempt["input_digest"]):
        raise StoreError("activity_attempt_scope_mismatch")
    return record


async def read_trigger_activity(store, record: TriggerRecord):
    snapshot = await read_activity(store, record.subject_type, record.subject_id, artifact_id=record.activity_id)
    if not snapshot or snapshot["fingerprint"] != record.fingerprint:
        raise StoreError("activity_trigger_scope_mismatch")
    return snapshot


async def _incident_origins(store, identity, snapshot, previous):
    """Join only the current link and exact version, even before inbox catch-up."""
    added = snapshot["members"].keys() - previous["members"].keys()
    if not added:
        return {}
    rows = (await store.db.execute(text("""
        WITH changes AS (
          SELECT e.after_ref->>'membership_id' AS link,e.after_ref->>'alert_id' AS aid,
                 e.after_ref->>'material_id' AS mid,min(e.occurred_at) AS changed
          FROM socai2.change_targets x JOIN socai2.change_events e USING(tenant_id,change_id)
          WHERE x.tenant_id=:t AND x.subject_type='incident' AND x.subject_id=:sid
            AND e.change_kind='member_added' AND x.impact<>'record_only'
          GROUP BY 1,2,3
        )
        SELECT l.alert_id,l.id,a.latest_material_id,coalesce(c.changed,l.linked_at) AS first_at
        FROM socai2.incident_alerts l JOIN socai2.alerts a ON a.tenant_id=l.tenant_id AND a.id=l.alert_id
        LEFT JOIN changes c ON c.link=l.id::text AND c.aid=l.alert_id::text AND c.mid=a.latest_material_id::text
        WHERE l.tenant_id=:t AND l.incident_id=:sid AND l.alert_id=ANY(CAST(:added AS uuid[]))
    """), {"t": store.tenant_id, "sid": identity, "added": [UUID(aid) for aid in added]})).all()
    origins = {str(r.alert_id): (str(r.id), r.first_at) for r in rows
               if snapshot["members"][str(r.alert_id)]["material_id"] ==
               (str(r.latest_material_id) if r.latest_material_id else None)}
    if origins.keys() != added:
        raise StoreError("incident_priority_scope_changed")
    return origins


async def plan_trigger(
    store, snapshot, state, *, now, phase, signals, input_digest, blocked=None, capacity_changed=False,
    task_id=None, attempt_id=None, run_id=None, completed_comparison=None, running_basis=None,
) -> TriggerRecord:
    """Plan under the same subject lock as admission. Save the decision with its actual task."""
    subject, identity = snapshot["subject_type"], UUID(snapshot["subject_id"])
    if state and (state["subject_type"] != subject or state["subject_id"] != identity):
        raise StoreError("activity_subject_mismatch")
    activity_id = await save_activity(store, snapshot, now=now)
    # While busy, measure additions against the actual freeze, even on the
    # first Run. This provisional comparison never advances committed progress.
    basis = running_basis or await read_progress(store, state)
    previous = await read_trigger_activity(store, basis) if basis else None
    # An execution check may have opened a wait after the original signal
    # disappeared. Read that decision too, not just the most recent scan.
    last = await read_trigger(store, subject, identity, phase=("scan", "prepare"))
    origins = (await _incident_origins(store, identity, snapshot, previous)
               if subject == "incident" and previous is not None else None)
    change, decision, pending = evaluate_activity(
        snapshot, signals, previous=previous, basis=basis, last=last,
        now=now, blocked=blocked, capacity_changed=capacity_changed, origins=origins,
    )
    # The directory cannot vouch for a damaged input or a changed selection.
    # A real accumulation deadline, pending task or stop still takes precedence.
    if (completed_comparison and completed_comparison.state != "same"
            and decision.reason == "no_changes" and not blocked):
        reason = "input_unverifiable" if completed_comparison.state == "unverifiable" else "selection_changed"
        decision = Decision(action="submit", reason=reason)
    return TriggerRecord(
        subject_type=subject, subject_id=identity, phase=phase, observed_at=now,
        activity_id=activity_id, fingerprint=snapshot["fingerprint"],
        basis_attempt_id=basis.attempt_id if basis else None,
        task_id=task_id, attempt_id=attempt_id, run_id=run_id,
        input_digest=input_digest, signals=signals, change=change["kind"], reasons=change["reasons"],
        decision=decision, pending_members=pending,
    )


async def _blocked(store, state, material):
    """A stopped attempt guards its own activity and business inputs only."""
    if not state["automatic_stop_reason"] or material.capacity_changed:
        return None
    if material.stopped_comparison:
        # The verified projection already accounts for selected A/H and
        # material versions. A directory-only change cannot lift this stop.
        return None if material.stopped_comparison.state == "changed" else "automatic_attempts_stopped"
    stopped = await read_progress(store, state, stopped=True)
    if stopped is None and state["stopped_task_id"]:
        stopped = await read_trigger(store, state["subject_type"], state["subject_id"],
                                     task_id=state["stopped_task_id"])
    if stopped:
        same = (stopped.fingerprint == material.activity.snapshot["fingerprint"]
                and not business_change(stopped.subject_type, stopped.signals, material.activity.signals))
    else:
        # Old attempts and input-only failures retain the existing comparison.
        same = (state["stopped_input_digest"] == material.digest
                or (material.unchanged_from_stopped_task_id is not None
                    and material.unchanged_from_stopped_task_id == state["stopped_task_id"]))
    return "automatic_attempts_stopped" if same else None


async def _keep_deadline(store, state, record):
    due = record.decision.deadline_at
    if due and due > record.observed_at and (
            state["next_check_at"] is None or due < state["next_check_at"]):
        await store.db.execute(update(S).where(*store.where(
            S, S.c.subject_type == record.subject_type, S.c.subject_id == record.subject_id,
            S.c.next_check_at.is_(None) | (S.c.next_check_at > due),
        )).values(next_check_at=due))


async def scan_activity(store, state, material, *, now, operation_key, case_register=None) -> bool:
    """Caller already holds the subject lock and checked its automatic window."""
    subject, identity = state["subject_type"], state["subject_id"]
    active = await store.one(select(T.c.id, T.c.state).where(*store.where(
        T, T.c.subject_type == subject, T.c.subject_id == identity,
        T.c.kind == ("case_investigation" if subject == "case" else "incident_diagnosis"),
        T.c.state.in_(("accepted", "waiting", "running")), T.c.intent.in_(("initial", "check", "rerun")),
    )).order_by((T.c.state == "running").desc()).limit(1))
    running = None
    if active and active["state"] == "running" and state["last_attempt_id"]:
        running = await read_trigger(store, subject, identity, attempt_id=state["last_attempt_id"])
        if running and running.task_id != active["id"]:
            raise StoreError("activity_attempt_scope_mismatch")
    blocked = "task_pending" if active else await _blocked(store, state, material)
    if operation_key is None:
        blocked = "automatic_attempts_stopped"
    record = await plan_trigger(
        store, material.activity.snapshot, state, now=now, phase="scan", signals=material.activity.signals,
        input_digest=material.digest, blocked=blocked, capacity_changed=material.capacity_changed, running_basis=running,
        completed_comparison=material.completed_comparison,
    )
    submitted = False
    if record.decision.action == "submit":
        if subject == "case":
            submitted = await case_register(store, identity, operation_key, material.digest)
            task = await store.one(select(T.c.id).where(*store.where(
                T, T.c.kind == "case_investigation", T.c.operation_key == operation_key,
                T.c.subject_id == identity,
            )))
        else:
            task = await store.accept(kind="incident_diagnosis", subject_id=identity, intent="check",
                                      source="periodic", operation_key=operation_key, observed_input_digest=material.digest)
            submitted = True
        record = record.model_copy(update={"task_id": task["id"]})
    else:
        await _keep_deadline(store, state, record)
    await save_trigger(store, record)
    return submitted


async def prepare_activity(store, task, attempt_id, state, material):
    """Recompare the execution input with actual progress. User requests keep their own semantics."""
    periodic = (task["source"], task["intent"]) == ("periodic", "check")
    blocked = await _blocked(store, state, material) if periodic else None
    record = await plan_trigger(
        store, material.activity.snapshot, state, now=await store.now(), phase="prepare",
        signals=material.activity.signals, input_digest=material.digest, blocked=blocked,
        capacity_changed=material.capacity_changed, task_id=task["id"], attempt_id=attempt_id,
        completed_comparison=material.completed_comparison,
    )
    if not periodic:
        record = record.model_copy(update={"decision": Decision(action="submit", reason=task["intent"])})
    return record


async def save_preparation(store, state, material, record):
    """Persist a skip even if the speculative Case claim was rolled back."""
    activity_id = await save_activity(store, material.activity.snapshot, now=record.observed_at)
    await save_trigger(store, record.model_copy(update={"activity_id": activity_id}))
    await _keep_deadline(store, state, record)


async def freeze_trigger(store, attempt, run_id, input_digest):
    record = attempt["_activity_trigger"]
    if (record.input_digest != input_digest or record.attempt_id != attempt["id"]
            or record.task_id != attempt["task_id"] or record.subject_id != attempt["subject_id"]
            or record.subject_type != attempt["subject_type"]):
        raise StoreError("activity_attempt_scope_mismatch")
    await save_trigger(store, record.model_copy(update={"phase": "freeze", "run_id": run_id}))


async def postflight_check_at(store, attempt, ended_at):
    """Wake a scan-only change as well as an inbox change. Keep ordinary timers."""
    subject, identity = attempt["subject_type"], attempt["subject_id"]
    last = await read_trigger(store, subject, identity, phase="scan")
    if not last or last.basis_attempt_id != attempt["id"] or last.decision.reason != "task_pending":
        return None
    frozen = await read_trigger(store, subject, identity, attempt_id=attempt["id"])
    if not frozen or frozen.run_id != attempt["run_id"]:
        return None
    if last.change == "material" or business_change(subject, frozen.signals, last.signals):
        return ended_at
    if last.change == "accumulated" and last.decision.deadline_at:
        return max(ended_at, last.decision.deadline_at)
    if last.input_digest != frozen.input_digest:
        return ended_at
    return None
