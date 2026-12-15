"""Freeze a first investigation separately from changes to a previously answered question."""

from uuid import UUID

from pydantic import Field, ValidationError
from sqlalchemy import select

from .analysis_task_store import A, T
from .baseline_contracts import Contract
from .baseline_store import StoreError, digest
from .case_question_continuation import question_at
from .investigation_continuations import (
    _catalog_alerts,
    build_continuations,
    check_members,
)
from .investigation_memory import _question
from .investigation_memory_contracts import Version
from .investigation_question_work import INVALID, read_work
from .investigation_recheck import _check_materials, _check_scopes, material_digest
from .investigation_task_memory import _original, _unanswered


class FirstQuestion(Contract):
    question_id: UUID
    question_version: Version
    scope_revision: Version
    source_run_id: UUID | None
    source_context_artifact_id: UUID | None
    source_question_id: str | None
    source_question_path: str | None
    target_question_id: str
    target_question_path: str | None
    blocked_reason: str | None
    manual_text: str | None = None


class FirstCheckPlan(Contract):
    case_id: UUID
    task_id: UUID
    attempt_id: UUID
    run_id: UUID
    sequence: Version
    accepted_hash: str
    material_digest: str
    questions: list[FirstQuestion] = Field(min_length=1)


def read_first_check(context):
    update = context.update_context or {}
    if "first_check" not in update:
        return None
    try:
        plan = FirstCheckPlan.model_validate(update["first_check"])
    except ValidationError:
        raise StoreError(INVALID) from None
    if (
        "question_continuation" in update
        or plan.case_id != context.case_id
        or len({q.question_id for q in plan.questions}) != len(plan.questions)
        or any(
            q.scope_revision != context.case["scope_revision"]
            or (q.manual_text is None and q.target_question_id != q.source_question_id)
            or (q.manual_text is not None and (
                q.target_question_id != str(q.question_id)
                or any((q.source_question_id, q.source_question_path, q.source_run_id, q.source_context_artifact_id))
            ))
            or (not q.blocked_reason and not q.target_question_path)
            for q in plan.questions
        )
    ):
        raise StoreError(INVALID)
    return plan


def first_entry(context, q, run_id, *, current=True):
    plan = read_first_check(context)
    if not plan:
        return None
    entry = next((x for x in plan.questions if x.question_id == q.question_id), None)
    if not entry:
        return None
    origin = q.origin
    if entry.blocked_reason or plan.run_id != run_id or plan.sequence < origin.sequence:
        raise StoreError(INVALID)
    if entry.manual_text is not None:
        if (origin.source_kind == "catalog" or run_id != origin.run_id
                or entry.manual_text != origin.proposition
                or entry.target_question_id != origin.question_key
                or entry.target_question_path != origin.source_path):
            raise StoreError(INVALID)
    elif (
        entry.source_run_id != origin.run_id
        or entry.source_context_artifact_id != origin.context_artifact_id
        or entry.source_question_id != origin.question_key
        or entry.source_question_path != origin.source_path
    ):
        raise StoreError(INVALID)
    if current and q.version != entry.question_version:
        raise StoreError("memory_context_changed")
    return entry


async def check_binding(store, row, context, run_id):
    plan = read_first_check(context)
    work = await read_work(store, context.case_id, row)
    if (
        not plan
        or not work
        or plan.task_id != row["id"]
        or plan.run_id != run_id
        or plan.attempt_id != row["attempt_id"]
        or plan.accepted_hash != digest(work.model_dump(mode="json"))
        or [item.question_id for item in work.questions]
        != [item.question_id for item in plan.questions]
    ):
        raise StoreError(INVALID)
    return plan


def _match_unchanged(state, q, item, context, source, alerts, pointers):
    original, catalog, _ = source
    if not _unanswered(q) or q.version != item.question_version:
        raise StoreError("memory_recheck_not_needed")
    if (
        original.case["scope_revision"] != item.scope_revision
        or item.scope_revision != context.case["scope_revision"]
    ):
        raise StoreError("memory_recheck_scope")
    if pointers != item.material_digest:
        raise StoreError("memory_recheck_material")
    path, target = question_at(context.questions, item.source_question_id)
    if (
        target.text != q.origin.text
        or target.evidence_requirements != q.origin.evidence_requirements
    ):
        raise StoreError("case_question_source_mismatch")
    if target.scope != context.scope or q.origin.scope != original.scope:
        raise StoreError("memory_recheck_scope")
    _check_scopes(original, context)
    check_members(state, q, target.scope)
    _check_materials(q, catalog.alerts, {}, alerts, set())
    return path


async def freeze_first_check(store, context, work, attempt_id, run_id):
    from .investigation_memory_store import read_memory

    cid = context.case_id
    task = await store.one(
        select(T)
        .join(A, (A.c.task_id == T.c.id) & (A.c.tenant_id == T.c.tenant_id))
        .where(
            *store.where(
                T,
                T.c.id == work.task_id,
                T.c.state == "running",
                A.c.id == attempt_id,
                A.c.local_state == "running",
            )
        )
    )
    if not task or await read_work(store, cid, task) != work:
        raise StoreError(INVALID)
    state = await read_memory(store, cid)
    selected = {q.question_id for q in work.questions}
    if work.source == "user":
        state = state.model_copy(
            update={
                "questions": [q for q in state.questions if q.question_id in selected]
            }
        )
    pending = await build_continuations(store, state, context)
    changed = {e.question_id: e for e in pending.entries} if pending else {}
    alerts = _catalog_alerts(context)
    pointers = material_digest(
        (aid, alert.material_id) for aid, alert in alerts.items()
    )
    questions = []
    for item in work.questions:
        q = _question(state, item.question_id)
        origin = q.origin
        if (
            item.sequence != origin.sequence
            or item.source_run_id != origin.run_id
            or item.source_context_artifact_id != origin.context_artifact_id
            or item.source_question_id != origin.question_key
            or item.source_question_path != origin.source_path
        ):
            raise StoreError(INVALID)
        blocked = path = None
        manual = origin.source_kind != "catalog" and origin.run_id is None
        if q.current_answer or q.previous_answer_sequences:
            blocked = "memory_recheck_not_needed"
        elif manual:
            if q.version != item.question_version or not _unanswered(q):
                blocked = "memory_context_changed"
            else:
                path = f"$.update_context.first_check.questions[{len(questions)}]"
        elif q.question_id in changed:
            # An arrival since acceptance must pass the existing continuation checks.
            entry = changed[q.question_id]
            path, blocked = entry.target_question_path, entry.blocked_reason
        else:
            try:
                source = await _original(store, state, q)
                path = _match_unchanged(
                    state, q, item, context, source, alerts, pointers
                )
            except StoreError as exc:
                if exc.code not in {
                    "case_question_source_mismatch",
                    "case_question_not_found",
                    "case_question_ambiguous",
                    "memory_recheck_scope",
                    "memory_recheck_material",
                    "memory_recheck_not_needed",
                    "memory_business_question_not_found",
                    "baseline_not_found",
                    "frozen_c1_context_not_available",
                    "frozen_c1_context_invalid",
                }:
                    raise
                blocked = exc.code
        questions.append(
            FirstQuestion(
                question_id=q.question_id,
                question_version=q.version,
                scope_revision=context.case["scope_revision"],
                source_run_id=origin.run_id,
                source_context_artifact_id=origin.context_artifact_id,
                source_question_id=origin.question_key,
                source_question_path=origin.source_path,
                target_question_id=str(q.question_id) if manual else origin.question_key,
                target_question_path=path,
                blocked_reason=blocked,
                manual_text=origin.proposition if manual else None,
            )
        )
    if all(q.blocked_reason for q in questions) and not any(
        not e.blocked_reason and e.question_id not in selected for e in changed.values()
    ):
        raise StoreError(questions[0].blocked_reason)
    plan = FirstCheckPlan(
        case_id=cid,
        task_id=work.task_id,
        attempt_id=attempt_id,
        run_id=run_id,
        sequence=state.sequence,
        accepted_hash=digest(work.model_dump(mode="json")),
        material_digest=pointers,
        questions=questions,
    )
    update = {**context.update_context, "first_check": plan.model_dump(mode="json")}
    if pending:
        update["memory_continuations"] = pending.model_dump(mode="json")
    return context.model_copy(update={"update_context": update})


BOUND = "war_room_first_scope"


async def save_manual_scopes(store, context, context_id, actor):
    """Index actual C1 positions, without changing the registration event or question version."""
    plan = read_first_check(context)
    for entry in plan.questions:
        if entry.manual_text is None or entry.blocked_reason:
            continue
        qid = entry.question_id
        if await store.receipt(context.case_id, qid, BOUND) is not None:
            raise StoreError(INVALID)
        await store.event(
            context.case_id, qid, actor.snapshot(), BOUND,
            {"run_id": str(plan.run_id), "context_artifact_id": str(context_id),
             "task_id": str(plan.task_id), "attempt_id": str(plan.attempt_id), "sequence": plan.sequence},
            [],
        )


async def restore_manual_scope(store, state, qid, receipt, contexts):
    """Load the registered question's first scope only from its real, frozen Run."""
    from .investigation_catalog import manual_questions

    q = _question(state, qid)
    rid = UUID(receipt["run_id"])
    if rid not in contexts:
        contexts[rid] = await store.read_context_record(state.case_id, rid)
    context_id, context = contexts[rid]
    plan = read_first_check(context)
    target = manual_questions(context).get(str(qid))
    if (
        plan is None or target is None or plan.run_id != rid or plan.sequence != state.sequence
        or str(context_id) != receipt["context_artifact_id"]
        or str(plan.task_id) != receipt["task_id"] or str(plan.attempt_id) != receipt["attempt_id"]
        or target.text != q.origin.proposition or not _unanswered(q)
    ):
        raise StoreError(INVALID)
    origin = q.origin.model_copy(update={
        "run_id": rid, "context_artifact_id": context_id,
        "question_key": target.question_id, "source_path": target.source_path, "scope": context.scope,
    })
    bound = q.model_copy(update={"origin": origin})
    if first_entry(context, bound, rid) is None:
        raise StoreError(INVALID)
    state.questions[state.questions.index(q)] = bound


async def candidate_proof(
    store, state, q, context, catalog, pointers, source, review, prepared
):
    """Cross-Run confirmation is confined to this accepted, completed first check."""
    from .investigation_finalization_proof import interrupted_candidate
    from .investigation_memory_contracts import FirstCheckProof
    from .investigation_task_memory import _binding
    from .investigation_task_run import read_task

    entry = first_entry(context, q, catalog.run_id)
    plan = read_first_check(context)
    if not entry or not _unanswered(q) or plan.material_digest != pointers:
        raise StoreError("memory_candidate_stale")
    try:
        saved = await read_task(store, state.case_id, plan.task_id, catalog.run_id)
        try:
            row, _ = await _binding(store, state.case_id, plan.task_id, catalog.run_id)
        except StoreError as exc:
            if exc.code != "analysis_run_outcome_mismatch":
                raise
            row = await interrupted_candidate(
                store, state.case_id, plan.task_id, catalog.run_id, saved
            )
        await check_binding(store, row, context, catalog.run_id)
        work = await read_work(store, state.case_id, row)
        item = next(x for x in work.questions if x.question_id == q.question_id)
        if item.question_version != q.version:
            raise StoreError("memory_candidate_stale")
        if entry.manual_text is None and (
            item.scope_revision != entry.scope_revision or item.material_digest != pointers
        ):
            raise StoreError("memory_candidate_stale")
        original, old, _ = await _original(store, state, q)
        if original.case["scope_revision"] != entry.scope_revision:
            raise StoreError("memory_candidate_stale")
        _check_materials(
            q, old.alerts, {}, {a.alert_id: a for a in catalog.alerts}, set()
        )
    except StoreError as exc:
        if exc.code in {
            "memory_candidate_stale",
            "memory_recheck_scope",
            "memory_recheck_material",
        }:
            raise StoreError("memory_candidate_stale") from None
        raise StoreError("memory_candidate_unavailable") from None
    if (
        saved.state != "returned"
        or saved.candidate_source != source
        or not saved.context
        or saved.context.artifact_id != prepared.artifact_id
        or saved.decision.binding.attempt_id != plan.attempt_id
        or saved.decision.binding.context_artifact_id != catalog.context_artifact_id
        or saved.decision.binding.selection != "first_check"
        or review not in saved.questions
    ):
        raise StoreError("memory_candidate_unavailable")
    return FirstCheckProof(
        case_id=state.case_id,
        question_id=q.question_id,
        source_run_id=entry.source_run_id,
        source_context_artifact_id=entry.source_context_artifact_id,
        task_id=plan.task_id,
        attempt_id=plan.attempt_id,
        run_id=catalog.run_id,
        context_artifact_id=catalog.context_artifact_id,
        scope_revision=entry.scope_revision,
        material_digest=pointers,
    )
