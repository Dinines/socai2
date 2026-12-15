"""Freeze links for pending questions on a newly captured Case investigation."""

from typing import Literal
from uuid import UUID

from pydantic import Field, ValidationError, model_validator

from .baseline_contracts import Contract
from .baseline_store import StoreError
from .case_question_continuation import QuestionSelection, question_at
from .investigation_memory_contracts import CaseMemory, Version


class Continuation(QuestionSelection):
    question_id: UUID
    question_version: Version
    source_question_path: str
    target_question_path: str | None
    pending_inflow_sequences: list[Version]
    pending_revision_sequences: list[Version]
    blocked_reason: str | None
    manual_text: str | None = None


class ContinuationPlan(Contract):
    version: Literal["socai2.memory-continuations.v1"] = (
        "socai2.memory-continuations.v1"
    )
    case_id: UUID
    sequence: Version
    entries: list[Continuation] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_entries(self):
        if len({e.question_id for e in self.entries}) != len(self.entries):
            raise ValueError("Duplicate original question")
        for entry in self.entries:
            pending = entry.pending_inflow_sequences + entry.pending_revision_sequences
            if (
                not pending
                or len(set(pending)) != len(pending)
                or max(pending) > self.sequence
                or entry.question_version > self.sequence
                or entry.target_question_id != entry.source_question_id
                or (
                    entry.blocked_reason is None
                    and (
                        not entry.target_question_path
                        or entry.target_question_id == "coverage"
                    )
                )
            ):
                raise ValueError("Invalid continuation")
        return self


def read_plan(context) -> ContinuationPlan | None:
    update = context.update_context or {}
    if "question_continuation" in update or "memory_continuations" not in update:
        return None
    try:
        plan = ContinuationPlan.model_validate(update["memory_continuations"])
    except ValidationError:
        raise StoreError("memory_recheck_link") from None
    if plan.case_id != context.case_id:
        raise StoreError("memory_recheck_link")
    return plan


def linked_entry(plan, question, *, current):
    """Historical evidence uses the frozen origin even after a new answer."""
    entry = next(
        (item for item in plan.entries if item.question_id == question.question_id),
        None,
    )
    origin = question.origin
    if (
        entry is None
        or entry.blocked_reason is not None
        or entry.source_run_id != origin.run_id
        or entry.source_context_artifact_id != origin.context_artifact_id
        or entry.source_question_id != origin.question_key
        or entry.source_question_path != origin.source_path
        or origin.sequence > plan.sequence
    ):
        raise StoreError("memory_recheck_link")
    if current and (
        entry.question_version != question.version
        or entry.pending_inflow_sequences != question.pending_inflow_sequences
        or entry.pending_revision_sequences != question.pending_revision_sequences
    ):
        raise StoreError("memory_context_changed")
    return entry


def check_members(state, question, target_scope):
    """Only recorded arrivals can enlarge the original question's scope."""
    arrivals = set(question.pending_inflow_sequences) | {
        c.inflow_sequence for c in question.checked_members
    }
    expected = set(question.origin.scope.alert_ids)
    for batch in state.inflows:
        if batch.sequence in arrivals:
            expected.update(m.alert_id for m in batch.added)
    if expected != set(target_scope.alert_ids):
        raise StoreError("memory_recheck_scope")


def _catalog_alerts(context):
    # The destination artifact ID is assigned only after C1 is saved. Project
    # the same material pointers as the catalog, once per distinct snapshot.
    from .investigation_catalog import _alert

    if set(map(str, context.scope.alert_ids)) != set(context.alerts):
        raise StoreError("memory_recheck_scope")
    try:
        alerts = [_alert(aid, item, context) for aid, item in context.alerts.items()]
    except ValidationError:
        raise StoreError("frozen_c1_context_invalid") from None
    return {alert.alert_id: alert for alert in alerts}


def _match(state, question, record, context, catalogs, index):
    from .investigation_recheck import _check_scopes, check_pending_materials

    origin = question.origin
    artifact_id, original = record
    if (
        original.case_id != state.case_id
        or artifact_id != origin.context_artifact_id
        or origin.question_key == "coverage"
    ):
        raise StoreError("case_question_source_mismatch")
    if origin.source_kind == "catalog":
        path, source = question_at(original.questions, origin.question_key)
        target_path, target = question_at(context.questions, origin.question_key)
    else:
        from .investigation_catalog import manual_questions

        source = manual_questions(original).get(str(question.question_id))
        if source is None:
            raise StoreError("case_question_source_mismatch")
        path = source.source_path
        target_path = f"$.update_context.memory_continuations.entries[{index}]"
        target = source.model_copy(update={"scope": context.scope, "source_path": target_path})
    if (
        path != origin.source_path
        or source.scope != origin.scope
        or source.text != origin.text
        or target.text != origin.text
        or source.evidence_requirements != origin.evidence_requirements
        or target.evidence_requirements != origin.evidence_requirements
    ):
        raise StoreError("case_question_source_mismatch")
    if source.scope != original.scope or target.scope != context.scope:
        raise StoreError("memory_recheck_scope")
    _check_scopes(original, context)
    if None not in catalogs:
        catalogs[None] = _catalog_alerts(context)
    if origin.run_id not in catalogs:
        catalogs[origin.run_id] = _catalog_alerts(original)
    check_pending_materials(
        state,
        question,
        original,
        context,
        catalogs[origin.run_id].values(),
        catalogs[None],
    )
    return target_path


async def build_continuations(
    store, state: CaseMemory, context
) -> ContinuationPlan | None:
    if "question_continuation" in (context.update_context or {}):
        return None
    if context.case_id != state.case_id:
        raise StoreError("case_question_source_mismatch")
    entries, sources, catalogs = [], {}, {}
    for question in state.questions:
        if not (
            question.pending_inflow_sequences or question.pending_revision_sequences
        ):
            continue
        origin = question.origin
        target_path = reason = None
        try:
            if origin.run_id not in sources:
                sources[origin.run_id] = await store.read_context_record(
                    state.case_id, origin.run_id
                )
            target_path = _match(
                state, question, sources[origin.run_id], context, catalogs, len(entries)
            )
        except StoreError as exc:
            # Only a known local mismatch may defer one question. Infrastructure
            # failures must still abort preparation and roll back the attempt.
            if exc.code not in {
                "case_question_source_mismatch",
                "case_question_not_found",
                "case_question_ambiguous",
                "memory_recheck_scope",
                "memory_recheck_material",
                "memory_replacement_material",
                "memory_replacement_coverage",
                "baseline_not_found",
                "frozen_c1_context_not_available",
                "frozen_c1_context_invalid",
            }:
                raise
            reason = exc.code
        entries.append(
            Continuation(
                question_id=question.question_id,
                question_version=question.version,
                source_run_id=origin.run_id,
                source_context_artifact_id=origin.context_artifact_id,
                source_question_id=origin.question_key,
                source_question_path=origin.source_path,
                target_question_id=origin.question_key,
                target_question_path=target_path,
                pending_inflow_sequences=question.pending_inflow_sequences,
                pending_revision_sequences=question.pending_revision_sequences,
                blocked_reason=reason,
                manual_text=origin.proposition if origin.source_kind != "catalog" else None,
            )
        )
    if not entries:
        return None
    return ContinuationPlan(
        case_id=state.case_id, sequence=state.sequence, entries=entries
    )


async def freeze_pending(store, case_id, context):
    from .investigation_memory_store import read_memory

    state = await read_memory(store, case_id)
    plan = await build_continuations(store, state, context)
    if plan is None:
        return context
    return context.model_copy(
        update={
            "update_context": {
                **(context.update_context or {}),
                "memory_continuations": plan.model_dump(mode="json"),
            }
        }
    )
