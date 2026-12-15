"""Read one human question through its own admission and actual attempt only."""

from sqlalchemy import and_, select

from .analysis_task_store import A, T
from .baseline_contracts import Scope
from .baseline_store import StoreError
from .investigation_first_check import check_binding, first_entry
from .investigation_task_memory import task_row
from .investigation_task_run import read_task
from .investigation_war_room_contracts import InvestigationQuery, QuestionInvestigation
from .investigation_war_room_options import candidate_key


def _progress(state, **values):
    return QuestionInvestigation(
        **{
            "state": state,
            "task_id": None,
            "attempt_no": None,
            "run_id": None,
            "accepted_question_version": None,
            "accepted_scope_revision": None,
            "question_version": None,
            "scope_revision": None,
            "checked_scope": None,
            "fields": [],
            "queries": [],
            "gaps": [],
            "next_step": None,
            "stop_reason": None,
            **values,
        }
    )


async def _attempt(store, case_id, task_id):
    row = await store.one(
        select(
            T.c.state,
            T.c.reason_code,
            A.c.id.label("attempt_id"),
            A.c.attempt_no,
            A.c.local_state,
            A.c.outcome,
            A.c.run_id,
            A.c.error_code,
        )
        .select_from(T)
        .outerjoin(
            A,
            and_(
                A.c.task_id == T.c.id,
                A.c.tenant_id == T.c.tenant_id,
                A.c.kind == T.c.kind,
                A.c.subject_id == T.c.subject_id,
                A.c.subject_type == T.c.subject_type,
            ),
        )
        .where(
            *store.where(
                T,
                T.c.id == task_id,
                T.c.kind == "case_investigation",
                T.c.subject_type == "case",
                T.c.subject_id == case_id,
            )
        )
        .order_by(A.c.attempt_no.desc())
        .limit(1)
    )
    if row is None:
        raise StoreError("memory_recheck_link")
    return row


def _status(row):
    if row["outcome"] == "unknown" or row["local_state"] == "interrupted":
        return "unknown"
    if row["state"] in {"accepted", "waiting"}:
        return "accepted"
    if row["local_state"] == "running":
        return "running"
    return "blocked"


def _review(case_id, question, saved, choices, data, fallback, unavailable):
    binding = saved.decision.binding
    blocked = next(
        (b for b in binding.blocked_questions if b.question_id == question.question_id),
        None,
    )
    if blocked:
        return _progress("blocked", stop_reason=blocked.reason, **data)
    selected = [q for q in binding.questions if q.question_id == question.question_id]
    if len(selected) != 1 or selected[0].version != data["question_version"]:
        raise StoreError("memory_run_mismatch")
    # The stored history receipt is for the whole packet, not each of its questions.
    if len(binding.questions) == 1 and saved.context:
        state = saved.context.history_status
        if state != "partial":
            data["queries"] = [
                InvestigationQuery(
                    source="跨案历史",
                    state="returned" if state == "matched" else state,
                    scope=None,
                    reason=None,
                )
            ]
        data["gaps"] = [
            g["reason"]
            for g in saved.gaps
            if isinstance(g.get("reason"), str) and g["reason"].strip()
        ]
    if saved.state == "unknown":
        return _progress("unknown", stop_reason=saved.reason, **data)
    if saved.state in {"blocked", "failed", "not_sent"}:
        return _progress("blocked", stop_reason=saved.reason, **data)
    if saved.state != "returned":
        return _progress(fallback, stop_reason=saved.reason, **data)
    rows = [
        q
        for q in saved.questions
        if q.question_id == question.question_id and q.version == question.version
    ]
    if len(rows) != 1 or rows[0].status != "candidate" or not saved.candidate_source:
        reasons = (
            rows[0].issues
            if len(rows) == 1
            else saved.issues
            if len(binding.questions) == 1
            else []
        )
        return _progress(
            "blocked", stop_reason=next(iter(reasons), saved.reason), **data
        )
    key = candidate_key(
        case_id, question.question_id, question.version, saved.candidate_source
    )
    chosen = next(
        (
            option
            for option in choices
            if option.option_id == key
            and option.run_id == data["run_id"]
            and option.version == question.version
        ),
        None,
    )
    if not chosen:
        if fallback in {"accepted", "running"}:
            return _progress(fallback, **data)
        reason = (
            "memory_candidate_stale"
            if unavailable == "candidate_stale"
            else "memory_candidate_unverified"
        )
        return _progress("blocked", stop_reason=reason, **data)
    # A checked field is scoped to its actual member, never the planned whole-case scope.
    fields = [item.field for item in chosen.fields]
    members = list(dict.fromkeys(field.alert_id for field in fields))
    scope = (
        Scope(
            kind="selected_alerts",
            alert_ids=members,
            object_keys=[],
            window_start=None,
            window_end=None,
            limitations=[],
        )
        if members
        else None
    )
    data.update(
        fields=fields, checked_scope=scope, gaps=chosen.gaps, next_step=chosen.next_step
    )
    # An eligible question is not a successful whole-case delivery.
    reason = "case_finalization_incomplete" if fallback == "unknown" else None
    return _progress("checked", stop_reason=reason, **data)


async def investigation_progress(
    store, case_id, question, work, choices, unavailable=None
):
    if not work.task_id:
        return _progress("pending") if work.pending else None
    if work.accepted_question_version != question.version:
        return None
    row = await _attempt(store, case_id, work.task_id)
    data = {
        "task_id": work.task_id,
        "accepted_question_version": work.accepted_question_version,
        "accepted_scope_revision": work.accepted_scope_revision,
        "attempt_no": row["attempt_no"],
        "run_id": row["run_id"],
    }
    state = _status(row)
    reason = row["error_code"] or row["reason_code"]
    if not row["run_id"]:
        return _progress(state, stop_reason=reason, **data)
    bound = await task_row(store, case_id, work.task_id, row["run_id"])
    context_id, context = await store.read_context_record(case_id, row["run_id"])
    plan = await check_binding(store, bound, context, row["run_id"])
    if plan.attempt_id != row["attempt_id"]:
        raise StoreError("memory_run_mismatch")
    entry = next(
        (item for item in plan.questions if item.question_id == question.question_id),
        None,
    )
    if entry is None or entry.question_version != question.version:
        return _progress("blocked", stop_reason="memory_context_changed", **data)
    data.update(
        question_version=entry.question_version, scope_revision=entry.scope_revision
    )
    if entry.blocked_reason:
        return _progress("blocked", stop_reason=entry.blocked_reason, **data)
    first_entry(context, question, row["run_id"])
    try:
        saved = await read_task(store, case_id, work.task_id, row["run_id"])
    except StoreError as exc:
        if choices or exc.code not in {
            "memory_run_mismatch",
            "memory_analysis_invalid",
            "memory_context_invalid",
            "memory_analysis_not_found",
            "memory_batch_invalid",
        }:
            raise
        return _progress("blocked", stop_reason="memory_candidate_unverified", **data)
    if not saved.decision:
        return _progress(state, stop_reason=reason, **data)
    binding = saved.decision.binding
    if (
        binding.attempt_id != plan.attempt_id
        or binding.context_artifact_id != context_id
        or binding.scope_revision != entry.scope_revision
        or binding.selection != "first_check"
    ):
        raise StoreError("memory_run_mismatch")
    return _review(case_id, question, saved, choices, data, state, unavailable)
