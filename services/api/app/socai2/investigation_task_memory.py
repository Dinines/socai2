"""Resolve the Case task and its frozen questions for preview or execution."""

from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from pydantic import Field, ValidationError
from sqlalchemy import and_, select
from sqlalchemy.exc import MultipleResultsFound

from app.models.socai2 import RunSteps

from .analysis_task_store import A, T
from .baseline_contracts import FULL_EXECUTOR_VERSION, Claim, Contract
from .baseline_store import F, R, StoreError, digest, encoded
from .case_opening_goal import read_opening
from .case_question_continuation import QuestionSelection
from .investigation_catalog import build_catalog
from .investigation_continuations import check_members, linked_entry, read_plan
from .investigation_memory import _question, _source
from .investigation_memory_contracts import Version
from .investigation_periodic import ScanRegistration, read_registration
from .investigation_recheck import (
    _check_materials,
    check_pending_materials,
    material_digest,
    verify_continuation,
)

_POLICY = "socai2.runtime-policy.v1"
_BLOCKED = {
    "memory_recheck_scope",
    "memory_recheck_material",
    "memory_replacement_material",
    "memory_replacement_coverage",
}


class TaskMemoryQuestion(Contract):
    question_id: UUID
    version: Version
    source_run_id: UUID
    source_context_artifact_id: UUID
    source_question_id: str
    target_question_id: str
    pending_inflow_sequences: list[Version]
    pending_revision_sequences: list[Version]


class BlockedQuestion(Contract):
    question_id: UUID
    reason: str


class TaskMemoryPreview(Contract):
    task_id: UUID
    attempt_id: UUID
    run_id: UUID
    input_artifact_id: UUID
    context_artifact_id: UUID
    policy_artifact_id: UUID
    scope_revision: Version
    selection: Literal["opening", "explicit", "pending", "first_check", "none"]
    sequence: int = Field(ge=0)
    questions: list[TaskMemoryQuestion]
    blocked_questions: list[BlockedQuestion]
    reason: str | None


@dataclass(frozen=True)
class CurrentAttempt:
    attempt_id: UUID
    claim: Claim
    actor_id: UUID | None
    scan: ScanRegistration | None = None


def supported_task(task):
    return (task["source"], task["intent"]) in {
        ("case_create", "initial"),
        ("user", "check"),
        ("user", "rerun"),
    }


async def check_scan(store, row, case_id, task_id, scan):
    saved = await read_registration(store, case_id, task_id, row=row)
    if (
        saved is None
        or scan != saved
        or row["requested_by"] is not None
        or row["trigger"] != ("retry" if row["attempt_no"] > 1 else "refresh")
        or row["executor_version"] != FULL_EXECUTOR_VERSION
    ):
        raise StoreError("analysis_attempt_subject_mismatch")


async def _current_attempt(store, row, case_id, task_id, run_id, current):
    claim = current.claim
    if current.scan is not None:
        await check_scan(store, row, case_id, task_id, current.scan)
    elif not supported_task(row) or current.actor_id is None:
        raise StoreError("analysis_attempt_subject_mismatch")
    if (
        row["attempt_id"] != current.attempt_id
        or row["executor_version"] != FULL_EXECUTOR_VERSION
        or row["submitted_by"] != current.actor_id
        or row["requested_by"] != current.actor_id
        or claim.case_id != case_id
        or claim.run_id != run_id
        or not claim.newly_claimed
        or claim.state != "running"
        or claim.input_artifact_id != row["manifest_id"]
        or claim.scope_revision != row["scope_revision"]
    ):
        raise StoreError("analysis_attempt_subject_mismatch")
    steps = RunSteps.__table__
    stages = await store.db.execute(
        select(steps.c.stage_code, steps.c.state).where(
            *store.where(
                steps,
                steps.c.run_id == run_id,
                steps.c.stage_code.in_(["C4.routing", "C6"]),
            )
        )
    )
    if stages.all() != [("C4.routing", "completed")]:
        raise StoreError("analysis_run_outcome_mismatch")


async def task_row(store, case_id, task_id, run_id):
    # The attempt references the manifest. read_context_record verifies that
    # manifest and its C1 below. Check the other reference independently.
    query = (
        select(
            T.c.id,
            T.c.kind,
            T.c.subject_type,
            T.c.subject_id,
            T.c.state.label("task_state"),
            T.c.source,
            T.c.operation_key,
            T.c.request_hash,
            T.c.submitted_by,
            T.c.intent,
            T.c.request_payload,
            A.c.id.label("attempt_id"),
            A.c.attempt_no,
            A.c.input_digest,
            A.c.local_state,
            A.c.outcome,
            A.c.input_artifact_id,
            A.c.policy_artifact_id,
            R.c.state.label("run_state"),
            R.c.executor_version,
            R.c.requested_by,
            R.c.trigger,
            R.c.scope_revision,
            R.c.input_artifact_id.label("manifest_id"),
            R.c.limits,
            F.c.content_json["source_materials"].label("refs"),
        )
        .select_from(T)
        .join(A, and_(A.c.tenant_id == T.c.tenant_id, A.c.task_id == T.c.id))
        .join(R, and_(R.c.tenant_id == A.c.tenant_id, R.c.id == A.c.run_id))
        .join(F, and_(F.c.tenant_id == R.c.tenant_id, F.c.id == R.c.input_artifact_id))
        .where(
            *store.where(
                T,
                T.c.id == task_id,
                T.c.subject_id == case_id,
                T.c.subject_type == "case",
                T.c.kind == "case_investigation",
            ),
            A.c.subject_id == T.c.subject_id,
            A.c.subject_type == T.c.subject_type,
            A.c.kind == T.c.kind,
            A.c.run_id == run_id,
            R.c.case_id == case_id,
            R.c.kind == "baseline",
            F.c.case_id == case_id,
            F.c.run_id == run_id,
        )
        .limit(2)
    )
    try:
        row = await store.one(query)
    except MultipleResultsFound:
        raise StoreError("analysis_attempt_subject_mismatch") from None
    if not row or row["input_artifact_id"] != row["manifest_id"]:
        raise StoreError("analysis_attempt_subject_mismatch")
    return row


async def _binding(store, case_id, task_id, run_id, *, current=None):
    row = await task_row(store, case_id, task_id, run_id)
    expected = (
        ("running", "running", None, "running")
        if current
        else ("completed", "ended", "completed", "completed")
    )
    if (
        row["task_state"],
        row["local_state"],
        row["outcome"],
        row["run_state"],
    ) != expected:
        raise StoreError("analysis_run_outcome_mismatch")
    if current:
        await _current_attempt(store, row, case_id, task_id, run_id, current)
    return await _frozen_policy(store, case_id, run_id, row)


async def _frozen_policy(store, case_id, run_id, row):
    policy_id = row["policy_artifact_id"]
    if (
        not policy_id
        or not isinstance(row["refs"], list)
        or not any(
            isinstance(ref, dict)
            and ref.get("type") == "artifact"
            and ref.get("id") == str(policy_id)
            for ref in row["refs"]
        )
    ):
        raise StoreError("frozen_c1_context_invalid")
    policy = await store.one(
        select(F.c.content_json, F.c.sha256, F.c.size_bytes).where(
            *store.where(
                F,
                F.c.id == policy_id,
                F.c.case_id == case_id,
                F.c.run_id == run_id,
                F.c.step_id.is_(None),
                F.c.kind == "source_snapshot",
                F.c.schema_version == _POLICY,
                F.c.material_state == "complete",
                F.c.blob_ref.is_(None),
            )
        )
    )
    body = policy["content_json"] if policy else None
    if (
        not isinstance(body, dict)
        or body.get("schema_version") != _POLICY
        or not isinstance(body.get("policy_id"), str)
        or not body["policy_id"]
        or not isinstance(row["limits"], dict)
        or body["policy_id"] != row["limits"].get("policy_version")
        or len(encoded(body)) != policy["size_bytes"]
        or digest(body) != policy["sha256"]
    ):
        raise StoreError("frozen_c1_context_invalid")
    return row, body


async def _registered(store, state):
    from .investigation_memory_store import ACTION
    from .investigation_opening import _original_receipt

    record = await read_opening(store, state.case_id)
    if record is None:
        return None
    prior = await store.receipt(state.case_id, record.goal_id, ACTION)
    receipt = await _original_receipt(store, record, prior)
    question = _question(state, receipt.affected_question_ids[0])
    if question.origin.sequence != receipt.sequence:
        raise StoreError("case_opening_binding_invalid")
    return question


def _unanswered(question):
    return (
        question.version == 1
        and question.applicability == "unanswered"
        and not question.current_answer
        and not question.previous_answer_sequences
        and not question.pending_inflow_sequences
        and not question.pending_revision_sequences
    )


def _explicit(row, link, state):
    payload = row["request_payload"]
    if (
        (row["source"], row["intent"]) != ("user", "rerun")
        or not isinstance(link, dict)
        or not isinstance(payload, dict)
        or set(payload) != {"question_continuation"}
    ):
        raise StoreError("memory_recheck_link")
    try:
        request = QuestionSelection.model_validate(payload["question_continuation"])
    except ValidationError:
        raise StoreError("memory_recheck_link") from None
    if any(link.get(k) != v for k, v in request.model_dump(mode="json").items()):
        raise StoreError("memory_recheck_link")
    matches = [
        q
        for q in state.questions
        if (
            q.origin.run_id == request.source_run_id
            and q.origin.context_artifact_id == request.source_context_artifact_id
            and q.origin.question_key == request.source_question_id
            and q.origin.source_path == link.get("source_question_path")
        )
    ]
    if len(matches) != 1:
        raise StoreError("memory_recheck_link")
    return matches[0], request.target_question_id


async def _original(store, state, question):
    origin = question.origin
    source = await _source(
        store,
        state.case_id,
        origin.run_id,
        origin.context_artifact_id,
        origin.question_key,
    )
    original = source[2]
    if (
        original.source_path != origin.source_path
        or original.scope != origin.scope
        or original.text != origin.text
        or original.evidence_requirements != origin.evidence_requirements
    ):
        raise StoreError("case_question_source_mismatch")
    return source


async def _check_link(store, state, question, key, context, catalog, *, first=False):
    source = await _original(store, state, question)
    target = next(
        (
            item
            for item in catalog.questions
            if item.question_id == key and item.role == "business"
        ),
        None,
    )
    if target is None and question.origin.source_kind != "catalog":
        from .investigation_catalog import manual_questions

        target = manual_questions(context).get(key)
    if not target:
        raise StoreError("memory_recheck_link")
    if first and question.origin.source_kind != "catalog":
        from .investigation_first_check import first_entry

        if (not first_entry(context, question, catalog.run_id)
                or catalog.context_artifact_id != question.origin.context_artifact_id
                or key != str(question.question_id) or source[2] != target):
            raise StoreError("memory_recheck_link")
    else:
        verify_continuation(
            question,
            catalog.run_id,
            catalog.context_artifact_id,
            key,
            source,
            (context, catalog, target),
        )
    check_members(state, question, target.scope)
    original, old, _ = source
    alerts = {alert.alert_id: alert for alert in catalog.alerts}
    if question.pending_inflow_sequences or question.pending_revision_sequences:
        check_pending_materials(state, question, original, context, old.alerts, alerts)
    elif _unanswered(question) and (first or await _registered(store, state) == question):
        # An explicit link may locate the opening of a failed Run. No
        # pending batch exists to justify a change of members or materials.
        if original.case.get("scope_revision") != context.case["scope_revision"]:
            raise StoreError("memory_recheck_scope")
        _check_materials(question, old.alerts, {}, alerts, set())
    else:
        raise StoreError("memory_recheck_not_needed")


def _item(question, key):
    origin = question.origin
    return TaskMemoryQuestion(
        question_id=question.question_id,
        version=question.version,
        source_run_id=origin.run_id,
        source_context_artifact_id=origin.context_artifact_id,
        source_question_id=origin.question_key,
        target_question_id=key,
        pending_inflow_sequences=question.pending_inflow_sequences,
        pending_revision_sequences=question.pending_revision_sequences,
    )


async def _select(store, row, context, catalog, state, *, pending_only=False):
    from .investigation_context import pending_question_ids

    update = context.update_context or {}
    blocked, selected = [], []
    first_ids, selection, pairs = set(), None, []
    if "first_check" in update:
        from .investigation_first_check import check_binding

        first = await check_binding(store, row, context, catalog.run_id)
        selection = "first_check"
        for entry in first.questions:
            first_ids.add(entry.question_id)
            if entry.blocked_reason:
                blocked.append(BlockedQuestion(question_id=entry.question_id, reason=entry.blocked_reason))
            else:
                pairs.append((_question(state, entry.question_id), entry.target_question_id))
    elif row["request_payload"] or "question_continuation" in update:
        if pending_only:
            raise StoreError("memory_recheck_link")
        selection = "explicit"
        pairs = [_explicit(row, update.get("question_continuation"), state)]
    if (plan := read_plan(context)) is not None:
        if row["intent"] not in {"check", "rerun"}:
            raise StoreError("memory_recheck_link")
        if not first_ids:
            selection = "pending"
        ready = set(pending_question_ids(plan, state))
        for entry in plan.entries:
            if entry.question_id in first_ids:
                continue
            question = _question(state, entry.question_id)
            if entry.blocked_reason is not None:
                blocked.append(
                    BlockedQuestion(
                        question_id=entry.question_id, reason=entry.blocked_reason
                    )
                )
            elif entry.question_id in ready:
                if pending_only:
                    linked_entry(plan, question, current=True)
                pairs.append((question, entry.target_question_id))
    if selection is None:
        if pending_only:
            return "none", [], [], "memory_continuation_not_found"
        question = await _registered(store, state)
        if question is None:
            return "none", [], [], "memory_continuation_not_found"
        await _original(store, state, question)
        if question.origin.run_id != catalog.run_id:
            return "none", [], [], "memory_opening_other_run"
        if question.origin.context_artifact_id != catalog.context_artifact_id:
            raise StoreError("case_opening_binding_invalid")
        if not _unanswered(question):
            return "none", [], [], "memory_recheck_not_needed"
        return "opening", [_item(question, question.question_key)], [], None

    for question, key in pairs:
        try:
            await _check_link(store, state, question, key, context, catalog,
                              first=question.question_id in first_ids)
        except StoreError as exc:
            if question.question_id in first_ids and exc.code in {
                "memory_recheck_not_needed", "memory_context_changed"
            }:
                blocked.append(BlockedQuestion(question_id=question.question_id, reason=exc.code))
                continue
            if exc.code == "memory_recheck_not_needed":
                return "none", [], [], exc.code
            if exc.code not in _BLOCKED:
                raise
            blocked.append(
                BlockedQuestion(question_id=question.question_id, reason=exc.code)
            )
        else:
            selected.append(_item(question, key))
    if not selected and not blocked:
        return "none", [], [], "memory_recheck_not_needed"
    return (
        selection,
        selected,
        blocked,
        None if selected else "memory_continuation_blocked",
    )


class InapplicableMemory(StoreError):
    """A validated in-flight attempt has lost its live scope or sources."""


async def resolve(store, case_id, task_id, run_id, case, *, current=None):
    from .investigation_memory_store import current_materials_match, read_memory

    if case["handling_status"] == "resolved" and not current:
        raise StoreError("resolved_case_memory_read_only")
    row, policy = await _binding(store, case_id, task_id, run_id, current=current)
    context_id, context = await store.read_context_record(case_id, run_id)
    periodic = current is not None and current.scan is not None
    if periodic:
        view = (context.update_context or {}).get("business_view")
        if not isinstance(view, dict) or row["input_digest"] != digest(view):
            raise StoreError("frozen_c1_context_invalid")
    revision = context.case.get("scope_revision")
    if (
        context.case_id != case_id
        or type(revision) is not int
        or revision != row["scope_revision"]
    ):
        raise StoreError("memory_context_changed")
    if current and case["handling_status"] == "resolved":
        raise InapplicableMemory("resolved_case_memory_read_only")
    if revision != case["scope_revision"] or set(context.scope.alert_ids) != await store.members(case_id):
        raise InapplicableMemory("memory_context_changed")
    catalog = build_catalog(run_id, context_id, context)
    pointers = material_digest((a.alert_id, a.material_id) for a in catalog.alerts)
    if not await current_materials_match(store, case_id, pointers, lock=False):
        raise InapplicableMemory("memory_material_changed")
    if current:
        freshness = await store.write_freshness(run_id)
        if freshness["state"] != "current":
            raise InapplicableMemory(freshness["reasons"][0])
    state = await read_memory(store, case_id)
    selection, questions, blocked, reason = await _select(
        store, row, context, catalog, state, pending_only=periodic
    )
    result = TaskMemoryPreview(
        task_id=task_id,
        attempt_id=row["attempt_id"],
        run_id=run_id,
        input_artifact_id=row["input_artifact_id"],
        context_artifact_id=context_id,
        policy_artifact_id=row["policy_artifact_id"],
        scope_revision=revision,
        selection=selection,
        sequence=state.sequence,
        questions=questions,
        blocked_questions=blocked,
        reason=reason,
    )
    return result, row, policy, context


async def preview(store, case_id, task_id, run_id):
    case = await store.case(case_id, lock=False)
    selection, *_ = await resolve(store, case_id, task_id, run_id, case)
    return selection
