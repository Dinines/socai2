"""Resolve questions on one frozen C1, then project field-level working memory."""

from collections import defaultdict
from dataclasses import dataclass, replace
from uuid import UUID

from .baseline_store import StoreError
from .case_data import material_role
from .investigation_catalog import CatalogQuestion, InvestigationCatalog
from .investigation_continuations import check_members, linked_entry, read_plan
from .investigation_memory import _source, active_fields
from .investigation_memory_contracts import AnswerVersion, CaseMemory, QuestionMemory
from .investigation_recheck import verify_continuation
from .investigation_revision import checked_leaf


@dataclass(frozen=True)
class Selection:
    memory: QuestionMemory
    target: CatalogQuestion
    previous: AnswerVersion | None = None

    @property
    def members(self):
        return {str(aid) for aid in self.target.scope.alert_ids}


async def select_questions(
    store, state: CaseMemory, request, context, catalog: InvestigationCatalog
):
    registered = {q.question_id: q for q in state.questions}
    questions = {q.question_id: q for q in catalog.questions if q.role == "business"}
    from .investigation_catalog import manual_questions

    questions.update(manual_questions(context))
    plan = read_plan(context)
    selected = []
    for qid in request.question_ids:
        q = registered.get(qid)
        if q is None:
            raise StoreError("memory_question_not_found", 404)
        origin = q.origin
        if origin.run_id == request.run_id:
            target = questions.get(origin.question_key)
            if (
                origin.context_artifact_id != request.context_artifact_id
                or not target
                or target.source_path != origin.source_path
                or target.text != origin.text
                or target.scope != origin.scope
                or target.evidence_requirements != origin.evidence_requirements
            ):
                raise StoreError("case_question_source_mismatch")
        else:
            from .investigation_first_check import first_entry

            first = first_entry(context, q, request.run_id)
            if first is not None:
                key = first.target_question_id
            elif plan is not None:
                key = linked_entry(plan, q, current=True).target_question_id
            else:
                link = (context.update_context or {}).get("question_continuation")
                key = link.get("target_question_id") if isinstance(link, dict) else None
            target = questions.get(key) if isinstance(key, str) else None
            if not target:
                raise StoreError("memory_recheck_link")
            source = await _source(
                store,
                state.case_id,
                origin.run_id,
                origin.context_artifact_id,
                origin.question_key,
            )
            verify_continuation(
                q,
                request.run_id,
                request.context_artifact_id,
                key,
                source,
                (context, catalog, target),
            )
            check_members(state, q, target.scope)
        scope = target.scope
        if (
            scope.kind == "explicit_objects"
            or not scope.alert_ids
            or not set(scope.alert_ids) <= set(context.scope.alert_ids)
            or (scope.kind == "whole_case" and scope != context.scope)
            or (
                scope.object_keys
                and set(scope.object_keys) != set(context.scope.object_keys)
            )
            or (scope.window_start, scope.window_end)
            != (context.scope.window_start, context.scope.window_end)
            or any(ref.alert_id not in scope.alert_ids for ref in active_fields(q))
        ):
            raise StoreError("memory_field_scope_unverified")
        selected.append(Selection(q, target))
    return selected


async def historical_answers(store, state, selections):
    """Load the last formal answer of each paused task question, never a candidate."""
    from .investigation_memory_store import read_memory

    positions = {
        s.memory.previous_answer_sequences[-1]: s.memory.question_id
        for s in selections
        if s.memory.applicability == "needs_review"
        and s.memory.previous_answer_sequences
    }
    if not positions:
        return selections
    previous = {}

    def collect(_, change):
        item = change.payload
        if item.sequence in positions:
            if (
                not isinstance(item, AnswerVersion)
                or positions[item.sequence] != item.question_id
            ):
                raise StoreError("memory_history_invalid")
            previous[item.question_id] = item

    await read_memory(store, state.case_id, max(positions), on_change=collect)
    if previous.keys() != set(positions.values()):
        raise StoreError("memory_history_invalid")
    return [replace(s, previous=previous.get(s.memory.question_id)) for s in selections]


async def read_frozen_material(store, catalog, member, context):
    """Read one verified catalog member without scanning the other materials."""
    if not member.available:
        raise StoreError("memory_field_version_mismatch")
    aid = str(member.alert_id)
    row = await store.read_material(catalog.case_id, catalog.run_id, member.material_id)
    expected_hash = context.alerts[aid].material.get("sha256")
    if (
        (expected_hash is not None and expected_hash != row.get("sha256"))
        or str(row.get("alert_id")) != aid
        or str(row.get("id")) != str(member.material_id)
        or row.get("revision") != member.revision
        or row.get("material_state") != "complete"
    ):
        raise StoreError("memory_field_version_mismatch")
    return row


async def read_materials(store, catalog, member_ids, context):
    rows = {}
    for member in catalog.alerts:
        aid = str(member.alert_id)
        if aid in member_ids and member.available:
            rows[aid] = await read_frozen_material(store, catalog, member, context)
    return rows


def question_view(alias, selection):
    q = selection.memory
    origin = q.origin
    view = {
        "ref": alias,
        "text": origin.text,
        "proposition": origin.proposition,
        "evidence_requirements": origin.evidence_requirements,
        "applicability": q.applicability,
        "pending": q.pending_reasons,
        "next_step": q.next_step,
    }
    answer = q.current_answer or selection.previous
    if answer:
        view["answer"] = answer.model_dump(
            mode="json",
            include={
                "verdict",
                "answer",
                "change_reason",
                "alternatives",
                "limits",
                "disputed",
            },
        )
    source = {
        "question_id": str(q.question_id),
        "version": q.version,
        "run_id": str(origin.run_id),
        "context_artifact_id": str(origin.context_artifact_id),
        "source_path": origin.source_path,
        "target_path": selection.target.source_path,
        "scope": selection.target.scope.model_dump(mode="json"),
        "answer_sequence": q.current_answer.sequence if q.current_answer else None,
        "previous_answer_sequences": q.previous_answer_sequences,
        "correction_sequences": q.correction_sequences,
        "pending_inflow_sequences": q.pending_inflow_sequences,
        "pending_revision_sequences": q.pending_revision_sequences,
    }
    if selection.previous:
        view["answer"]["role"] = "historical_judgment"
        source["historical_answer_sequence"] = selection.previous.sequence
    return view, source


def dependencies(q, previous=None):
    """Keep uses separate by question even when two answers cite the same leaf."""
    uses = defaultdict(lambda: defaultdict(list))

    def mark(ref, role):
        labels = uses[str(ref.alert_id)][ref.path]
        if role not in labels:
            labels.append(role)

    if q.current_answer:
        for field in q.current_answer.support:
            mark(field, "support")
        for field in q.current_answer.counter:
            mark(field, "counter")
        review = q.current_answer.direction_review
        if review:
            choices = {
                decision.ref: decision.direction for decision in review.decisions
            }
            for item in review.basis.items:
                direction = choices[item.ref]
                if direction in ("context", "unknown"):
                    mark(item.field, "reviewed_" + direction)
    for check in [*q.checked_members, *q.checked_replacements]:
        mark(check.field, "checked_" + check.finding)
    for field in q.paused_fields:
        mark(field, "paused")
    if previous:
        paused = set(q.paused_fields)
        for direction in ("support", "counter"):
            for field in getattr(previous, direction):
                if field in paused:
                    mark(field, "paused_" + direction)
    for pending in q.pending_revision_fields:
        mark(pending.previous, "replacement_pending")
    return uses


def material_fields(row, paths, uses, withdrawn):
    """Citations always take precedence over optional profile observations."""
    fields, missing = [], []
    for path in dict.fromkeys([*uses, *paths]):
        if (UUID(str(row["id"])), path) in withdrawn:
            if path in uses:
                missing.append(path)
            continue
        try:
            value = checked_leaf(row, path)
        except StoreError:
            if path in uses:
                missing.append(path)
            continue
        parts = [s.replace("~1", "/").replace("~0", "~") for s in path.split("/")[1:]]
        fields.append(
            {
                "path": path,
                "value": value,
                "role": material_role(parts, value),
                "uses": uses.get(path, []),
            }
        )
    return fields, missing
