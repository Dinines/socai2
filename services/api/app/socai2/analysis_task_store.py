"""Transactional lifecycle primitives. No Redis, HTTP, model or automatic producer."""
from datetime import timedelta
from uuid import UUID, uuid4

from pydantic import ValidationError
from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.postgresql import insert

from app.models import socai2 as m

from .baseline_context import QUESTIONS
from .baseline_store import BaselineStore, StoreError, digest
from .case_question_continuation import QuestionSelection, resolve_source

T, A, S, R = (x.__table__ for x in (m.AnalysisTasks, m.AnalysisAttempts, m.AnalysisSubjectState, m.Runs))
SUBJECTS = {"alert": m.Alerts.__table__, "incident": m.Incidents.__table__, "case": m.Cases.__table__}
KINDS = {"alert_triage": "alert", "incident_diagnosis": "incident", "case_investigation": "case"}


def request_fingerprint(kind, subject_type, subject_id, intent, source, submitted_by, payload):
    return digest({"kind": kind, "subject_type": subject_type, "subject_id": str(subject_id),
        "intent": intent, "source": source, "submitted_by": str(submitted_by) if submitted_by else None,
        "request_payload": payload})


async def active_case_work(store, case_id, *, excluding_attempt_id=None):
    """Running preparation counts even without a Run; ended unknown does not."""
    attempts = select(A.c.id, A.c.run_id).where(*store.where(A,
        A.c.subject_type == "case", A.c.subject_id == case_id, A.c.local_state == "running"))
    if excluding_attempt_id is not None:
        attempts = attempts.where(A.c.id != excluding_attempt_id)
    actual = [dict(r) for r in (await store.db.execute(attempts)).mappings()]
    linked = [a["run_id"] for a in actual if a["run_id"]]
    runs = [dict(r) for r in (await store.db.execute(select(R.c.id, R.c.state).where(
        *store.where(R, R.c.case_id == case_id),
        (R.c.state == "running") | R.c.id.in_(linked)).order_by(R.c.id))).mappings()]
    return actual, runs


class AnalysisTaskStore(BaselineStore):
    def __init__(self, db, tenant_id, policy):
        super().__init__(db, tenant_id)
        self.policy = policy

    async def subject(self, subject_type, subject_id, *, lock=False):
        table = SUBJECTS.get(subject_type)
        if table is None:
            raise StoreError("invalid_input", 422)
        query = select(table).where(*self.where(table, table.c.id == subject_id))
        row = await self.one(query.with_for_update() if lock else query)
        if row is None:
            raise StoreError("subject_not_found", 404)
        return row

    async def task(self, task_id, *, lock=True):
        query = select(T).where(*self.where(T, T.c.id == task_id))
        row = await self.one(query.with_for_update() if lock else query)
        if row is None:
            raise StoreError("analysis_task_not_found", 404)
        return row

    async def register(self, subject_type, subject_id, now):
        await self.db.execute(insert(S).values(tenant_id=self.tenant_id, subject_type=subject_type,
            subject_id=subject_id, registered_at=now).on_conflict_do_nothing())

    async def accept(self, *, kind, subject_id, intent, source, operation_key,
                     submitted_by=None, request_payload=None, observed_input_digest=None):
        row, _ = await self._accept(kind=kind, subject_id=subject_id, intent=intent,
            source=source, operation_key=operation_key, submitted_by=submitted_by,
            request_payload=request_payload, observed_input_digest=observed_input_digest)
        return row

    async def _accept(self, *, kind, subject_id, intent, source, operation_key,
                      submitted_by=None, request_payload=None, observed_input_digest=None, approved_scope=None):
        """Only INSERT RETURNING proves this transaction created the task."""
        # Dedicated and knowledge flows are wired in later bounded steps.
        if kind not in KINDS or intent not in {"initial", "check", "rerun"}:
            raise StoreError("analysis_intent_not_implemented", 501)
        if (source not in {"ingress", "case_create", "periodic", "user"}
                or not isinstance(operation_key, UUID) or not isinstance(subject_id, UUID)):
            raise StoreError("invalid_input", 422)
        selection = None
        payload = {} if request_payload is None else request_payload
        if payload != {}:
            if (not isinstance(payload, dict) or set(payload) != {"question_continuation"}
                    or (kind, intent, source) != ("case_investigation", "rerun", "user")):
                raise StoreError("invalid_input", 422)
            try:
                selection = QuestionSelection.model_validate(payload["question_continuation"])
            except ValidationError:
                raise StoreError("invalid_input", 422) from None
            if selection.target_question_id not in {key for key, _, _ in QUESTIONS}:
                raise StoreError("case_question_target_invalid", 422)
            payload = {"question_continuation": selection.model_dump(mode="json")}
        subject_type = KINDS[kind]
        fingerprint = request_fingerprint(kind, subject_type, subject_id, intent, source, submitted_by, payload)
        prior = await self.one(select(T).where(*self.where(T,
            T.c.kind == kind, T.c.operation_key == operation_key)))
        if prior:
            if prior["request_hash"] != fingerprint:
                raise StoreError("operation_key_conflict")
            return dict(prior), False
        subject = await self.subject(subject_type, subject_id, lock=True)
        if subject["handling_status"] in {"resolved", "completed"}:
            raise StoreError("subject_closed")
        if subject_type == "case":
            from .case_preparation import current

            prep = await current(self, subject_id)
            if approved_scope is not None:
                expected = "awaiting_confirmation" if intent == "initial" else "increment_ready"
                if not prep or prep["scope_version"] != approved_scope or prep["status"] != expected:
                    raise StoreError("case_scope_revision_conflict")
            elif prep and (prep["status"] != "started" or intent == "initial"):
                raise StoreError("case_confirmation_required")
        if subject_type == "incident" and intent == "initial":
            # A new operation cannot register a second first diagnosis. The
            # subject lock serializes this lookup with other submissions.
            existing = await self.one(select(T).where(*self.where(T,
                T.c.kind == kind, T.c.subject_id == subject_id, T.c.intent == "initial"))
                .order_by(T.c.submitted_at, T.c.id).limit(1))
            if existing:
                if existing["operation_key"] == operation_key and existing["request_hash"] != fingerprint:
                    raise StoreError("operation_key_conflict")
                return dict(existing), False
        if selection is not None:
            await resolve_source(self, subject_id, selection)
        if subject_type in {"case", "incident"} and approved_scope is None:
            members = m.CaseAlerts.__table__ if subject_type == "case" else m.IncidentAlerts.__table__
            if not await self.one(select(members.c.alert_id).where(*self.where(members,
                    members.c[subject_type + "_id"] == subject_id)).limit(1)):
                if subject_type != "case" or not prep or intent not in {"check", "rerun"}:
                    raise StoreError("subject_scope_empty")
                from .case_plan_start import lookup
                from .investigation_plan import latest

                start = await lookup(self, subject_id, prep["scope_version"])
                plan = await latest(self, subject_id)
                if (not start or not plan or plan["scope_version"] != prep["scope_version"]
                        or start["plan_version"] != plan["plan_version"]):
                    raise StoreError("case_confirmation_required")
        now = await self.now()
        values = {"tenant_id": self.tenant_id, "id": uuid4(), "kind": kind, "subject_type": subject_type,
            "subject_id": subject_id, "intent": intent, "source": source, "operation_key": operation_key,
            "request_hash": fingerprint, "request_payload": payload, "submitted_at": now, "submitted_by": submitted_by,
            "state": "accepted", "retry_limit": self.policy.retry_limit,
            "retry_delay_seconds": self.policy.retry_delay_seconds, "observed_input_digest": observed_input_digest}
        row = await self.one(insert(T).values(**values).on_conflict_do_nothing(
            constraint="analysis_tasks_operation_once").returning(T))
        created = row is not None
        if row is None:
            row = await self.one(select(T).where(*self.where(T, T.c.kind == kind, T.c.operation_key == operation_key)))
            if row["request_hash"] != fingerprint:
                raise StoreError("operation_key_conflict")
        await self.register(subject_type, subject_id, now)
        if created and subject_type == "incident" and intent == "initial":
            await self.db.execute(text("""
                SELECT socai2.register_initial_wait(:tenant,:task,:seconds,CAST(:urgent AS text[]))
            """), {"tenant": self.tenant_id, "task": row["id"],
                   "seconds": self.policy.incident_initial_wait_seconds,
                   "urgent": list(self.policy.incident_initial_urgent_severities)})
        if created and source == "user" and subject_type in {"incident", "case"}:
            from .change_work import link_pending

            await link_pending(self, row)
        return dict(row), created

    async def empty_incident(self, subject_type, subject_id):
        if subject_type != "incident":
            return False
        links = m.IncidentAlerts.__table__
        return not await self.one(select(links.c.id).where(*self.where(
            links, links.c.incident_id == subject_id)).limit(1))

    async def obsolete_attempt(self, attempt):
        if attempt["subject_type"] != "incident":
            return False
        iid = attempt["subject_id"]
        await self.subject("incident", iid, lock=True)
        # Check the decision as well as emptiness: a member can move back
        # before a late completion arrives, with the same material and count.
        return await self.empty_incident("incident", iid) or bool(await self.one(text("""
            SELECT 1 FROM socai2.membership_reviews
            WHERE tenant_id=:t AND (source_incident_id=:i OR target_incident_id=:i)
            AND decided_at >= :started LIMIT 1
        """).bindparams(t=self.tenant_id, i=iid, started=attempt["started_at"])))

    async def automatic_status(self, subject_type, subject_id, *, observed_at=None):
        subject = await self.subject(subject_type, subject_id)
        state = await self.one(select(S).where(*self.where(S,
            S.c.subject_type == subject_type, S.c.subject_id == subject_id)))
        last = state["last_normal_completed_at"] if state else None
        created = subject["ingested_at"] if subject_type == "alert" else subject["created_at"]
        expires = (last or created) + timedelta(seconds=self.policy.automatic_window_seconds)
        now = observed_at if observed_at is not None else await self.now()
        empty = await self.empty_incident(subject_type, subject_id)
        if subject_type == "case" and state is not None:
            from .case_preparation import current

            prep = await current(self, subject_id)
            if prep and prep["origin"] == "proactive" and prep["status"] != "started":
                state = None
            elif prep and prep["origin"] == "proactive":
                members = m.CaseAlerts.__table__
                empty = not await self.one(select(members.c.alert_id).where(*self.where(
                    members, members.c.case_id == subject_id)).limit(1))
        reason = ("subject_scope_empty" if empty else "not_periodic" if subject_type == "alert" else "not_registered" if state is None
            else "closed" if subject["handling_status"] == "resolved" else "expired" if now >= expires
            else state["automatic_stop_reason"])
        return {"eligible": reason is None, "last_normal_completed_at": last,
            "auto_expires_at": expires if subject_type != "alert" else None,
            "next_check_at": state["next_check_at"] if state and not empty and subject_type != "alert" else None,
            "ineligible_reason": reason}

    async def skip(self, task_id, reason_code):
        task = await self.task(task_id)
        if task["state"] not in {"accepted", "waiting"}:
            raise StoreError("analysis_task_not_unstarted")
        if reason_code not in {"no_changes", "closed_before_start", "automatic_attempts_stopped", "subject_scope_empty",
                               "expired", "not_registered"}:
            raise StoreError("invalid_input", 422)
        return await self.one(update(T).where(*self.where(T, T.c.id == task_id)).values(
            state="skipped", reason_code=reason_code, next_retry_at=None, ended_at=await self.now()).returning(T))

    async def incident_admission(self, task, now):
        """Called under both task and subject locks, before reserving any attempt."""
        if task["kind"] != "incident_diagnosis" or task["started_at"] is not None:
            return "ready"
        initial = task["intent"] == "initial"
        if not initial and task["source"] != "periodic":
            return "ready"
        status = await self.automatic_status("incident", task["subject_id"], observed_at=now)
        reason = status["ineligible_reason"]
        if reason in {"expired", "not_registered"} or (initial and reason):
            await self.skip(task["id"], reason if reason in {"expired", "not_registered"}
                            else "automatic_attempts_stopped")
            return "discard"
        if not initial:
            # A stale check hint cannot jump an existing first diagnosis.
            prior = await self.one(select(T.c.id).where(*self.where(T, T.c.kind == task["kind"],
                T.c.subject_id == task["subject_id"], T.c.intent == "initial",
                T.c.state.in_(("accepted", "waiting", "running")))).limit(1))
            return "wait" if prior else "ready"
        params = {"tenant": self.tenant_id, "task": task["id"], "now": now}
        reason = (await self.db.execute(text("""
            SELECT socai2.initial_wait_reason(:tenant,:task,:now)
        """), params)).scalar_one()
        if reason == "awaiting_triage":
            return "wait"
        if reason is not None:
            await self.db.execute(text("""
                UPDATE socai2.incident_initial_waits SET reason_code=:reason,ready_at=least(:now,deadline_at)
                WHERE tenant_id=:tenant AND task_id=:task AND reason_code='awaiting_triage'
            """), {**params, "reason": reason})
        return "ready"

    async def start_attempt(self, task_id, *, started_at=None):
        task = await self.task(task_id)
        if task["state"] not in {"accepted", "waiting"}:
            raise StoreError("analysis_task_not_waiting")
        subject = await self.subject(task["subject_type"], task["subject_id"], lock=True)
        now = await self.now()
        began = started_at or now
        if began.tzinfo is None or began > now:
            raise StoreError("invalid_attempt_start", 422)
        if task["source"] == "periodic":
            from .change_work import unresolved_execution

            if await unresolved_execution(self, task["subject_type"], task["subject_id"]):
                raise StoreError("analysis_subject_busy")
        retry = task["started_at"] is not None
        empty = await self.empty_incident(task["subject_type"], task["subject_id"])
        if empty or subject["handling_status"] in {"resolved", "completed"}:
            if retry:
                await self.stop_retry(task, "retry_stopped", now)
            else:
                await self.skip(task_id, "subject_scope_empty" if empty else "closed_before_start")
            return None
        if await self.incident_admission(task, now) != "ready":
            return None
        if retry:
            status = await self.automatic_status(task["subject_type"], task["subject_id"])
            # Alert has no periodic scan, but a bounded first-triage retry is allowed.
            if (task["retry_count"] >= task["retry_limit"]
                    or status["ineligible_reason"] in {"expired", "closed"}):
                await self.stop_retry(task, "retry_stopped", now)
                return None
            if task["next_retry_at"] is None or now < task["next_retry_at"]:
                raise StoreError("retry_not_due")
        if await self.one(select(A.c.id).where(*self.where(A, A.c.subject_type == task["subject_type"],
                A.c.subject_id == task["subject_id"], A.c.kind == task["kind"], A.c.local_state == "running"))):
            raise StoreError("analysis_subject_busy")
        field = R.c[task["subject_type"] + "_id"]
        if await self.one(select(R.c.id).where(*self.where(R, field == task["subject_id"],
                R.c.state == "running")).limit(1)):
            raise StoreError("analysis_subject_busy")
        attempt_no = (await self.db.execute(select(func.coalesce(func.max(A.c.attempt_no), 0)).where(
            *self.where(A, A.c.task_id == task_id)))).scalar_one() + 1
        await self.db.execute(update(T).where(*self.where(T, T.c.id == task_id)).values(
            state="running", started_at=task["started_at"] or began, reason_code=None, error_detail=None,
            next_retry_at=None, next_attempt_enqueued_at=None, retry_count=task["retry_count"] + int(retry)))
        attempt = await self.one(insert(A).values(tenant_id=self.tenant_id, id=uuid4(), task_id=task_id,
            attempt_no=attempt_no, subject_type=task["subject_type"], subject_id=task["subject_id"],
            kind=task["kind"], started_at=began, enqueued_at=task["next_attempt_enqueued_at"],
            local_state="running").returning(A))
        await self.db.execute(update(S).where(*self.where(S, S.c.subject_type == task["subject_type"],
            S.c.subject_id == task["subject_id"])).values(last_attempt_id=attempt["id"]))
        return dict(attempt)

    async def skip_preparation(self, attempt_id, reason):
        """A real input check ended without a Run; it is not normal analysis completion."""
        attempt = await self.attempt(attempt_id)
        task = await self.task(attempt["task_id"])
        if (task["state"] != "running" or attempt["local_state"] != "running"
                or attempt["run_id"] is not None or attempt["input_artifact_id"] is not None
                or reason not in {"no_changes", "automatic_attempts_stopped", "membership_changed", "closed_before_start"}):
            raise StoreError("analysis_preparation_not_skippable")
        closed = reason == "closed_before_start"
        if closed and (task["kind"] != "incident_diagnosis" or (
                await self.subject("incident", task["subject_id"], lock=True))["handling_status"] != "resolved"):
            raise StoreError("analysis_preparation_not_skippable")
        now = await self.now()
        if closed:
            # The claimed input attempt failed admission. There was no Run,
            # successful analysis, model fault, or automatic stop on this input.
            await self.db.execute(update(A).where(*self.where(A, A.c.id == attempt_id)).values(
                local_state="ended", local_ended_at=now, outcome="failed", failed_at=now,
                error_stage="input", error_code=reason, retryable=False))
        await self.db.execute(update(T).where(*self.where(T, T.c.id == task["id"])).values(
            state="skipped", reason_code=reason, next_retry_at=None, ended_at=now))
        if closed:
            await self.db.execute(text("""
                UPDATE socai2.change_receipts SET reason_code='closed',processed_at=:now,retry_at=NULL
                WHERE tenant_id=:t AND consumer='incident' AND subject_id=:sid
                  AND processed_at IS NULL AND reason_code='work_in_progress'
            """), {"t": self.tenant_id, "sid": task["subject_id"], "now": now})
            return
        await self.db.execute(update(A).where(*self.where(A, A.c.id == attempt_id)).values(
            local_state="ended", local_ended_at=now, outcome="completed"))
        # In particular, do not update last_completed_attempt_id or the auto window.
        from .change_work import release_inflight

        await release_inflight(self, attempt, now)

    async def attempt(self, attempt_id):
        row = await self.one(select(A).where(*self.where(A, A.c.id == attempt_id)).with_for_update())
        if row is None:
            raise StoreError("analysis_attempt_not_found", 404)
        return row

    async def bind_run(self, attempt_id, run_id, *, input_digest, previous_run_id=None,
                       comparison_result_id=None, policy_artifact_id=None):
        attempt = await self.attempt(attempt_id)
        if attempt["local_state"] != "running" or attempt["run_id"] is not None:
            raise StoreError("analysis_attempt_already_bound")
        run = await self.one(select(R).where(*self.where(R, R.c.id == run_id)))
        if run is None:
            raise StoreError("run_not_found", 404)
        if run["input_artifact_id"] is None:
            raise StoreError("run_input_not_frozen")
        from .change_work import freeze_changes

        bound = await self.one(update(A).where(*self.where(A, A.c.id == attempt_id)).values(
            run_id=run_id, input_artifact_id=run["input_artifact_id"], input_digest=input_digest,
            previous_run_id=previous_run_id, comparison_result_id=comparison_result_id,
            policy_artifact_id=policy_artifact_id).returning(A))
        await freeze_changes(self, bound)
        return bound

    async def stop_retry(self, task, reason, now):
        await self.db.execute(update(T).where(*self.where(T, T.c.id == task["id"])).values(
            state="failed", reason_code=reason, next_retry_at=None, ended_at=now))
        previous = await self.one(select(A).where(*self.where(A, A.c.task_id == task["id"]))
            .order_by(A.c.attempt_no.desc()).limit(1))
        await self.stop_subject(task, previous, reason)

    async def stop_subject(self, task, attempt, reason):
        if attempt is not None and await self.obsolete_attempt(attempt):
            return
        if task["intent"] == "targeted" or task["kind"] == "knowledge_sync":
            return
        if task["intent"] == "synthesis" and (attempt is None or attempt["input_artifact_id"] is None):
            return
        await self.db.execute(update(S).where(*self.where(S, S.c.subject_type == task["subject_type"],
            S.c.subject_id == task["subject_id"])).values(stopped_task_id=task["id"],
            stopped_input_digest=(attempt["input_digest"] if attempt else None) or task["observed_input_digest"],
            automatic_stop_reason=reason))
        if task["subject_type"] in {"incident", "case"}:
            interval = self.policy.incident_check_interval_seconds if task["subject_type"] == "incident" else self.policy.case_check_interval_seconds
            await self.db.execute(update(S).where(*self.where(S, S.c.subject_type == task["subject_type"],
                S.c.subject_id == task["subject_id"])).values(next_check_at=func.coalesce(S.c.next_check_at,
                    (await self.now()) + timedelta(seconds=interval))))
            if attempt is not None:
                from .change_work import release_inflight

                await release_inflight(self, attempt, await self.now())

    async def finish_attempt(self, attempt_id, *, outcome, error_code=None, error_stage=None,
                             error_detail=None, retryable=False, retry_after=None, ended_at=None):
        attempt = await self.attempt(attempt_id)
        task = await self.task(attempt["task_id"])
        if attempt["local_state"] != "running" or task["state"] != "running":
            raise StoreError("analysis_attempt_already_ended")
        if outcome not in {"completed", "failed", "unknown"} or (outcome != "completed" and not error_code):
            raise StoreError("invalid_input", 422)
        if (error_detail is not None and (not isinstance(error_detail, dict)
                or set(error_detail) - {"exception_type", "http_status", "stage", "code"}
                or any(not isinstance(v, (str, int, bool)) for v in error_detail.values()))):
            raise StoreError("invalid_error_detail", 422)
        now = ended_at or await self.now()
        if now.tzinfo is None or now < attempt["started_at"]:
            raise StoreError("invalid_attempt_end", 422)
        # The caller invokes this only after its execution handle has actually ended.
        # Preserve unknown Runs and their NULL ended_at; do not rewrite remote outcomes.
        if attempt["run_id"]:
            run = await self.one(select(R).where(*self.where(R, R.c.id == attempt["run_id"])).with_for_update())
            if outcome == "unknown" and run["state"] == "running":
                await self.db.execute(update(R).where(*self.where(R, R.c.id == run["id"])).values(
                    state="unknown", row_version=R.c.row_version + 1))
            elif run["state"] != outcome:
                raise StoreError("analysis_run_outcome_mismatch")
        if task["subject_type"] == "case":
            await self.subject("case", task["subject_id"], lock=True)
        superseded = await self.obsolete_attempt(attempt)
        known_retry = outcome == "failed" and retryable
        ended = await self.one(update(A).where(*self.where(A, A.c.id == attempt_id)).values(
            local_state="ended", local_ended_at=now, outcome=outcome,
            failed_at=now if outcome != "completed" else None, error_code=error_code,
            error_stage=error_stage, error_detail=error_detail, retryable=known_retry).returning(A))
        if outcome == "completed":
            await self.db.execute(update(T).where(*self.where(T, T.c.id == task["id"])).values(
                state="completed", ended_at=now, reason_code=None, next_retry_at=None))
            if not superseded and task["intent"] != "targeted" and task["kind"] != "knowledge_sync":
                interval = {"case": self.policy.case_check_interval_seconds,
                            "incident": self.policy.incident_check_interval_seconds}.get(task["subject_type"])
                await self.db.execute(update(S).where(*self.where(S, S.c.subject_type == task["subject_type"],
                    S.c.subject_id == task["subject_id"])).values(last_completed_attempt_id=attempt_id,
                    last_normal_completed_at=now, next_check_at=now + timedelta(seconds=interval) if interval else None,
                    stopped_input_digest=None, stopped_task_id=None, automatic_stop_reason=None))
        else:
            status = await self.automatic_status(task["subject_type"], task["subject_id"])
            subject = await self.subject(task["subject_type"], task["subject_id"])
            eligible = (not superseded and subject["handling_status"] not in {"resolved", "completed"}
                and status["ineligible_reason"] not in {"expired", "closed"})
            may_retry = known_retry and task["retry_count"] < task["retry_limit"] and eligible
            reason = ("retry_scheduled" if may_retry else "retry_stopped" if known_retry and not eligible
                else "retry_exhausted" if known_retry and task["retry_count"] >= task["retry_limit"] else error_code)
            earliest = now + timedelta(seconds=task["retry_delay_seconds"])
            if retry_after is not None:
                if retry_after.tzinfo is None:
                    raise StoreError("invalid_input", 422)
                earliest = max(earliest, retry_after)
            await self.db.execute(update(T).where(*self.where(T, T.c.id == task["id"])).values(
                state="waiting" if may_retry else "failed", reason_code=reason, error_detail=error_detail,
                next_retry_at=earliest if may_retry else None, ended_at=None if may_retry else now,
                next_attempt_enqueued_at=None))
            if not may_retry and not superseded:
                await self.stop_subject(task, ended, reason)
        from .change_work import finish_changes, release_inflight

        await finish_changes(self, ended, outcome)
        if outcome == "completed" and task["intent"] in {"initial", "check", "rerun"}:
            await release_inflight(self, ended, now, completed=not superseded)
        return dict(ended)
