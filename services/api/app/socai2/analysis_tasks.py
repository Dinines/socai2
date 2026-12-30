"""Core task acceptance and reads; HTTP owns URLs and external route wiring."""
import base64
import binascii
import json
from contextlib import asynccontextmanager
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, literal, select, text, tuple_
from sqlalchemy.exc import IntegrityError

from app.models import socai2 as m

from .analysis_task_store import A, AnalysisTaskStore, T
from .analysis_task_times import attempt_timing, seconds, task_timing
from .baseline_service import BaselineService
from .baseline_store import StoreError, digest


def cursor_point(cursor, fingerprint):
    try:
        value = json.loads(base64.b64decode(cursor, altchars=b"-_", validate=True))
        if set(value) != {"scope", "at", "id"} or value["scope"] != fingerprint:
            raise ValueError("cursor scope mismatch")
        at = datetime.fromisoformat(value["at"])
        if at.tzinfo is None:
            raise ValueError("timezone required")
        return at, UUID(value["id"])
    except (ValueError, TypeError, KeyError, binascii.Error):
        raise StoreError("invalid_cursor", 422) from None


async def project_task(store, original, observed_at):
    root = await store.task(original["merged_into_task_id"], lock=False) if original["merged_into_task_id"] else original
    if root["state"] == "merged":
        raise StoreError("analysis_task_link_invalid", 503)
    attempts = [dict(row) for row in (await store.db.execute(select(A).where(
        *store.where(A, A.c.task_id == root["id"])).order_by(A.c.attempt_no))).mappings()]
    run_ids = [a["run_id"] for a in attempts if a["run_id"]]
    results = []
    for result_type, table, result_kind in (
            ("case_result", m.Results.__table__, m.Results.kind),
            ("alert_assessment", m.AlertAssessments.__table__, m.AlertAssessments.kind),
            ("incident_diagnosis", m.IncidentDiagnoses.__table__, literal("incident_diagnosis"))):
        if run_ids:
            query = select(table.c.id, table.c.source_run_id, result_kind.label("kind")).where(
                *store.where(table, table.c.source_run_id.in_(run_ids)))
            if result_type == "alert_assessment":
                query = query.where(table.c.kind == "triage")
            rows = (await store.db.execute(query.order_by(table.c.id))).mappings()
            results.extend({"result_type": result_type, **dict(row)} for row in rows)
    active_step = None
    current = attempts[-1] if attempts else None
    if root["state"] == "running" and current and current["local_state"] == "running" and current["run_id"]:
        step, run = m.RunSteps.__table__, m.Runs.__table__
        row = await store.one(select(step.c.id.label("step_id"), step.c.run_id, step.c.name, step.c.started_at)
            .select_from(step.join(run, (run.c.tenant_id == step.c.tenant_id) & (run.c.id == step.c.run_id)))
            .where(*store.where(step, step.c.run_id == current["run_id"], step.c.state == "running",
                step.c.started_at.is_not(None), step.c.ended_at.is_(None), run.c.state == "running"))
            .order_by(step.c.started_at.desc(), step.c.seq.desc()).limit(1))
        if row:
            anomalies = []
            active_step = {**dict(row), "elapsed_seconds": seconds(row["started_at"], observed_at,
                "elapsed_seconds", anomalies), "anomalies": anomalies}
    fields = ("attempt_no", "run_id", "enqueued_at", "started_at", "local_ended_at", "interruption_observed_at",
              "local_state", "outcome", "failed_at", "error_code", "error_stage", "error_detail", "retryable")
    details = {}
    if original["kind"] == "incident_diagnosis" and original["intent"] == "initial":
        wait = await store.one(text("""
            SELECT ready_at,deadline_at,reason_code,first_batch FROM socai2.incident_initial_waits
            WHERE tenant_id=:tenant AND task_id=:task AND incident_id=:incident
        """).bindparams(tenant=store.tenant_id, task=original["id"], incident=original["subject_id"]))
        if wait:
            details["initial_wait"] = dict(wait)
    return {**details, "task_id": original["id"], **{k: original[k] for k in (
        "subject_type", "subject_id", "kind", "intent", "source", "submitted_at", "request_payload",
        "first_enqueued_at", "last_enqueued_at")},
        "status": "accepted" if root["state"] in {"accepted", "waiting"} else root["state"],
        **{k: root[k] for k in ("reason_code", "started_at", "ended_at", "retry_count", "next_retry_at")},
        "latest_run_id": run_ids[-1] if run_ids else None,
        "observed_at": observed_at, "active_step": active_step,
        "execution_shared": original["merged_into_task_id"] is not None,
        "timing": task_timing(original, root, attempts, observed_at),
        "attempts": [{**{k: a[k] for k in fields}, "timing": attempt_timing(a, observed_at)} for a in attempts],
        "results": results}


class AnalysisTaskService(BaselineService):
    def __init__(self, session_factory, policy):
        super().__init__(session_factory)
        self.policy = policy

    @asynccontextmanager
    async def transaction(self, tenant_id, *, readonly=False):
        try:
            async with super().transaction(tenant_id, readonly=readonly) as store:
                yield AnalysisTaskStore(store.db, tenant_id, self.policy)
        except IntegrityError as exc:
            diag = getattr(exc.orig, "diag", None)
            constraint = getattr(diag, "constraint_name", None) or getattr(exc.orig.__cause__, "constraint_name", None)
            codes = {"analysis_attempts_one_active": "analysis_subject_busy",
                     "analysis_attempts_run_once": "analysis_run_already_bound",
                     "analysis_tasks_operation_once": "operation_key_conflict"}
            if constraint in codes:
                raise StoreError(codes[constraint]) from exc
            raise

    async def submit(self, tenant_id, **request):
        async with self.transaction(tenant_id) as store:
            row = await store.accept(**request)
            return {"task_id": row["id"], "subject_type": row["subject_type"],
                    "subject_id": row["subject_id"], "status": "accepted"}

    async def investigate_question(
        self, tenant_id, case_id, question_id, *, operation_key, expected_version, actor_id
    ):
        from .investigation_question_work import accept_question_work

        async with self.transaction(tenant_id) as store:
            case = await store.subject("case", case_id, lock=True)
            task_id = await accept_question_work(
                store, case, operation_key=operation_key, actor_id=actor_id,
                question_id=question_id, expected_version=expected_version,
            )
            return {"task_id": task_id, "subject_type": "case",
                    "subject_id": case_id, "status": "accepted"}

    async def read_status(self, tenant_id, subject_type, subject_id, *, run_id=None):
        from .analysis_status import read_status

        async with self.transaction(tenant_id, readonly=True) as store:
            return await read_status(store, subject_type, subject_id, run_id=run_id)

    async def read_updates(self, tenant_id, subject_type, subject_id, *, limit=None, cursor=None,
                           change_id=None, run_id=None):
        from .change_reader import read_updates

        size = self.policy.page_size(limit)
        async with self.transaction(tenant_id, readonly=True) as store:
            return await read_updates(store, subject_type, subject_id, limit=size, cursor=cursor,
                                      change_id=change_id, run_id=run_id)

    async def read_task(self, tenant_id, subject_type, subject_id, task_id):
        async with self.transaction(tenant_id, readonly=True) as store:
            await store.subject(subject_type, subject_id)
            task = await store.task(task_id, lock=False)
            if (task["subject_type"], task["subject_id"]) != (subject_type, subject_id) or task["kind"] == "knowledge_sync":
                raise StoreError("analysis_task_not_found", 404)
            return await project_task(store, task, await store.now())

    async def list_tasks(self, tenant_id, subject_type, subject_id, *, limit=None, cursor=None):
        limit = self.policy.page_size(limit)
        fingerprint = digest({"tenant": str(tenant_id), "type": subject_type, "id": str(subject_id)})
        point = cursor_point(cursor, fingerprint) if cursor else None
        async with self.transaction(tenant_id, readonly=True) as store:
            await store.subject(subject_type, subject_id)
            filters = store.where(T, T.c.subject_type == subject_type, T.c.subject_id == subject_id,
                                  T.c.kind != "knowledge_sync")
            total = (await store.db.execute(select(func.count()).select_from(T).where(*filters))).scalar_one()
            query = select(T).where(*filters)
            if point:
                query = query.where(tuple_(T.c.submitted_at, T.c.id) < tuple_(*point))
            rows = list((await store.db.execute(query.order_by(T.c.submitted_at.desc(), T.c.id.desc())
                                               .limit(limit + 1))).mappings())
            next_cursor = None
            if len(rows) > limit:
                last = rows[limit - 1]
                next_cursor = base64.urlsafe_b64encode(json.dumps({"scope": fingerprint,
                    "at": last["submitted_at"].isoformat(), "id": str(last["id"])}).encode()).decode()
            observed_at = await store.now()
            return {"subject_type": subject_type, "subject_id": subject_id,
                "items": [await project_task(store, row, observed_at) for row in rows[:limit]], "total": total,
                "next_cursor": next_cursor, "observed_at": observed_at,
                "update_state": await store.automatic_status(subject_type, subject_id, observed_at=observed_at)}
