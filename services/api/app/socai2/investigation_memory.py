"""Resolve human input against a frozen Run, then project only recorded changes."""

from datetime import datetime
from uuid import UUID, uuid5

from .baseline_store import StoreError
from .case_data import source_binding
from .case_data_contracts import SavedReference
from .investigation_catalog import build_catalog
from .investigation_confirmation import validate_confirmation
from .investigation_direction_review import evidence_directions, validate_review
from .investigation_memory_contracts import (
    AnswerContent,
    AnswerVersion,
    Assignment,
    AssignQuestion,
    BoundField,
    CaseMembership,
    CaseMemory,
    CorrectField,
    DirectionBasis,
    DirectionReview,
    FieldCorrection,
    FieldRef,
    IncidentInflow,
    MaterialRevision,
    MembershipCorrection,
    MemoryChange,
    MemoryCommand,
    OpenHumanQuestion,
    OpenQuestion,
    PendingRevision,
    QuestionMemory,
    QuestionOpened,
    RecheckAnswer,
    ReplaceAnswer,
    ReviewDirections,
    WriteAnswer,
)
from .investigation_recheck import (
    bind_review,
    replacement_versions,
    verify_review,
    verify_target,
)
from .investigation_revision import checked_leaf


def _key(ref: FieldRef) -> tuple[UUID, str]:
    return ref.material_id, ref.path


def answer_fields(answer: AnswerVersion):
    yield from answer.support
    yield from answer.counter
    if answer.direction_review:
        cited = set(answer.support) | set(answer.counter)
        for item in answer.direction_review.basis.items:
            if item.field not in cited:
                yield item.field
    if answer.recheck:
        # The same observation can satisfy a batch and a replacement check.
        seen = set()
        for check in [*answer.recheck.checks, *answer.recheck.replacements]:
            key = _key(check.field)
            if check.finding == "unrelated" and key not in seen:
                seen.add(key)
                yield check.field


def _question(state: CaseMemory, question_id: UUID) -> QuestionMemory:
    for question in state.questions:
        if question.question_id == question_id:
            return question
    raise StoreError("memory_question_not_found", 404)


def _previous(question: QuestionMemory) -> int | None:
    if question.current_answer:
        return question.current_answer.sequence
    return (
        question.previous_answer_sequences[-1]
        if question.previous_answer_sequences
        else None
    )


def active_fields(question: QuestionMemory):
    yield from question.paused_fields
    for check in [*question.checked_members, *question.checked_replacements]:
        yield check.field
    answer = question.current_answer
    if answer:
        # Recheck fields are already included through the checked lists above.
        if answer.direction_review:
            yield from answer_fields(answer)
        else:
            yield from answer.support
            yield from answer.counter


def _retired(item):
    if isinstance(item, MaterialRevision):
        return {_key(change.previous) for change in item.changes}
    return {_key(item.field)}


def membership_references(question, alert_id):
    # A broad Case scope alone does not prove that this question used the
    # member. Keep checked references, including ones paused by a prior change.
    return [field for field in active_fields(question) if field.alert_id == alert_id]


def _affected(state, item):
    if isinstance(item, MembershipCorrection):
        return [q.question_id for q in state.questions if membership_references(q, item.alert_id)]
    if isinstance(item, CaseMembership):
        changed = {m.alert_id for m in item.added}.union(item.removed_alert_ids)
        return [
            q.question_id for q in state.questions
            if q.origin.scope and (
                q.origin.scope.kind == "whole_case"
                or not changed.isdisjoint(q.origin.scope.alert_ids)
                or any(r.alert_id in changed for r in active_fields(q))
            )
        ]
    if isinstance(item, IncidentInflow):
        # A score cannot rule out counterevidence. Only a closed list of
        # selected alerts can exclude an arrival using member IDs alone.
        incoming = {member.alert_id for member in item.added}
        return [
            q.question_id
            for q in state.questions
            if q.origin.scope is not None and (
                q.origin.scope.kind != "selected_alerts"
                or not incoming.isdisjoint(q.origin.scope.alert_ids)
            )
        ]
    if isinstance(item, (FieldCorrection, MaterialRevision)):
        retired = _retired(item)
        return [
            q.question_id
            for q in state.questions
            if any(_key(ref) in retired for ref in active_fields(q))
        ]
    return [item.question_id]


def prepare_membership_correction(state, item: MembershipCorrection):
    return _prepare_system_change(state, item)


def prepare_inflow(state: CaseMemory, item: IncidentInflow | CaseMembership) -> MemoryChange:
    return _prepare_system_change(state, item)


def prepare_revision(state: CaseMemory, item: MaterialRevision) -> MemoryChange:
    return _prepare_system_change(state, item)


def _prepare_system_change(state, item):
    change = MemoryChange(
        dependency_policy="until_review",
        case_id=state.case_id,
        affected_question_ids=_affected(state, item),
        payload=item,
    )
    _verify_link(state, change)
    return change


def _missed_inflows(state: CaseMemory, item: QuestionOpened) -> list[int]:
    # A user may open an old frozen question after a newer batch was committed.
    if item.scope is None or item.scope.kind == "selected_alerts":
        return []
    covered = set(item.scope.alert_ids)
    return [
        batch.sequence
        for batch in state.inflows
        if any(member.alert_id not in covered for member in batch.added)
    ]


async def _source(store, case_id, run_id, context_artifact_id, question_key):
    if run_id is None or context_artifact_id is None or question_key is None:
        raise StoreError("case_question_source_mismatch")
    identity, context = await store.read_context_record(case_id, run_id)
    if context.case_id != case_id or identity != context_artifact_id:
        raise StoreError("case_question_source_mismatch")
    catalog = build_catalog(run_id, identity, context)
    for question in catalog.questions:
        if question.question_id == question_key and question.role == "business":
            return context, catalog, question
    from .investigation_catalog import manual_questions

    manual = manual_questions(context).get(question_key)
    if manual is not None:
        return context, catalog, manual
    raise StoreError("memory_business_question_not_found", 404)


async def _bind_fields(store, state, source, fields):
    context, catalog, question = source
    scope = question.scope
    if fields and (
        scope.kind == "explicit_objects"
        or (
            scope.object_keys
            and set(scope.object_keys) != set(context.scope.object_keys)
        )
        or (scope.window_start, scope.window_end)
        != (context.scope.window_start, context.scope.window_end)
    ):
        # A matching alert alone does not prove a narrower object/time scope.
        raise StoreError("memory_field_scope_unverified", 422)
    members = set(scope.alert_ids)
    candidates = {
        alert.material_id: alert
        for alert in catalog.alerts
        if alert.available and alert.alert_id in members
    }
    bound, materials = {}, {}
    for ref in fields:
        if _key(ref) in state._withdrawn:
            raise StoreError("memory_field_withdrawn")
        if _key(ref) in bound:
            raise StoreError("memory_duplicate_field", 422)
        alert = candidates.get(ref.material_id)
        if not alert:
            raise StoreError("memory_field_outside_question", 422)
        if ref.material_id not in materials:
            row = await store.read_material(
                state.case_id, catalog.run_id, ref.material_id
            )
            frozen = context.alerts[str(alert.alert_id)].material
            if (
                str(row.get("id")) != str(ref.material_id)
                or str(row.get("alert_id")) != str(alert.alert_id)
                or type(row.get("revision")) is not int
                or row["revision"] != alert.revision
                or row.get("material_state") != "complete"
                or (
                    frozen.get("sha256") is not None
                    and frozen["sha256"] != row.get("sha256")
                )
            ):
                raise StoreError("memory_field_version_mismatch")
            materials[ref.material_id] = row
        row = materials[ref.material_id]
        checked_leaf(row, ref.path)
        pointer = SavedReference(
            type="alert_material",
            id=ref.material_id,
            external=None,
            source_path=ref.path,
            row_keys=[],
            role="source_label",
        )
        role, _ = source_binding(pointer, row)
        bound[_key(ref)] = BoundField(
            material_id=ref.material_id,
            path=ref.path,
            alert_id=alert.alert_id,
            revision=alert.revision,
            role=role,
        )
    return bound


async def _answer(store, state, request, stamp, direction_basis):
    current = _question(state, request.question_id)
    if request.expected_version != current.version:
        raise StoreError("memory_version_conflict")
    replacing = isinstance(request, ReplaceAnswer)
    if current.pending_revision_sequences and not replacing:
        raise StoreError("memory_revision_pending")
    if replacing and not current.pending_revision_sequences:
        raise StoreError("memory_replacement_coverage")
    reviewing = isinstance(request, RecheckAnswer)
    if not reviewing:
        if current.pending_inflow_sequences:
            raise StoreError("memory_inflow_pending")
        if current.last_recheck_sequence is not None:
            raise StoreError("memory_recheck_required")
    origin = current.origin
    source = await _source(
        store,
        state.case_id,
        origin.run_id,
        origin.context_artifact_id,
        origin.question_key,
    )
    question = source[2]
    if (
        origin.source_path,
        origin.scope,
        origin.text,
        origin.evidence_requirements,
    ) != (
        question.source_path,
        question.scope,
        question.text,
        question.evidence_requirements,
    ):
        raise StoreError("case_question_source_mismatch")
    fields = [*request.support, *request.counter]
    if reviewing:
        target = await _source(
            store,
            state.case_id,
            request.run_id,
            request.context_artifact_id,
            request.target_question_id,
        )
        basis = verify_target(state, current, request, source, target)
        source = target
        # Observations classified as unrelated also have to remain correctable.
        cited = {_key(ref) for ref in fields}
        checks = list(request.checks)
        if replacing:
            checks.extend(request.replacements)
        for check in checks:
            if _key(check.field) not in cited:
                fields.append(check.field)
                cited.add(_key(check.field))
    direction_review = None
    if isinstance(request, ReviewDirections):
        if direction_basis is None or direction_basis.source != request.source:
            raise StoreError("memory_dispute_invalid")
        direction_review = DirectionReview(
            basis=direction_basis, decisions=request.decisions
        )
        cited = {_key(ref) for ref in fields}
        fields.extend(
            item.field
            for item in direction_basis.items
            if _key(item.field) not in cited
        )
    bound = await _bind_fields(store, state, source, fields)
    if direction_review and any(
        bound[_key(item.field)] != item.field for item in direction_basis.items
    ):
        raise StoreError("memory_dispute_invalid")
    support = [bound[_key(ref)] for ref in request.support]
    counter = [bound[_key(ref)] for ref in request.counter]
    required = support if request.verdict == "supported" else counter
    if request.verdict != "unresolved" and not any(
        x.role == "observation" for x in required
    ):
        raise StoreError("memory_observation_required", 422)
    item = AnswerVersion(
        **stamp,
        previous_sequence=_previous(current),
        direction_review=direction_review,
        support=support,
        counter=counter,
        recheck=bind_review(basis, request, bound) if reviewing else None,
        **request.model_dump(include=set(AnswerContent.model_fields)),
    )
    if direction_review:
        validate_review(state, current, item)
    if reviewing:
        verify_review(state, current, item)
    return item


async def prepare_change(
    store,
    state: CaseMemory,
    request: MemoryCommand | OpenHumanQuestion,
    actor_id: UUID,
    recorded_at: datetime,
    *,
    direction_basis: DirectionBasis | None = None,
) -> MemoryChange:
    """Resolve mutable inputs once. Historical reads never call this function."""
    stamp = {
        "sequence": state.sequence + 1,
        "actor_id": actor_id,
        "recorded_at": recorded_at,
    }
    if isinstance(request, OpenHumanQuestion):
        identity = uuid5(state.case_id, f"war-room-question:{request.operation_key}")
        kind, source = "manual", None
        if request.parent_question_id is not None:
            parent = _question(state, request.parent_question_id)
            if parent.version != request.expected_parent_version:
                raise StoreError("memory_version_conflict")
            kind = "followup"
        elif request.run_id is not None:
            _, _, source = await _source(
                store, state.case_id, request.run_id,
                request.context_artifact_id, request.question_key,
            )
            kind = "catalog"
            if any(
                q.origin.source_kind == "catalog" and q.origin.run_id == request.run_id
                and q.origin.context_artifact_id == request.context_artifact_id
                and q.origin.question_key == request.question_key
                and q.origin.proposition == request.proposition
                for q in state.questions
            ):
                raise StoreError("memory_question_exists")
        item = QuestionOpened(
            **stamp, question_id=identity, source_kind=kind,
            operation_key=request.operation_key, first_assignee_id=request.assignee_id,
            parent_question_id=request.parent_question_id,
            parent_version=request.expected_parent_version,
            run_id=request.run_id, context_artifact_id=request.context_artifact_id,
            question_key=request.question_key, proposition=request.proposition,
            next_step=request.next_step, text=source.text if source else request.proposition,
            source_path=source.source_path if source else None,
            scope=source.scope if source else None,
            evidence_requirements=source.evidence_requirements if source else [],
        )
    elif isinstance(request, OpenQuestion):
        _, _, question = await _source(
            store,
            state.case_id,
            request.run_id,
            request.context_artifact_id,
            request.question_key,
        )
        identity = uuid5(
            state.case_id,
            f"investigation:{request.run_id}:{request.context_artifact_id}:{request.question_key}",
        )
        if any(q.question_id == identity for q in state.questions):
            raise StoreError("memory_question_exists")
        item = QuestionOpened(
            **stamp,
            question_id=identity,
            text=question.text,
            source_path=question.source_path,
            scope=question.scope,
            evidence_requirements=question.evidence_requirements,
            **request.model_dump(exclude={"operation_key"}),
        )
    elif isinstance(request, WriteAnswer):
        item = await _answer(store, state, request, stamp, direction_basis)
    elif isinstance(request, CorrectField):
        if _key(request.field) in state._withdrawn:
            raise StoreError("memory_field_withdrawn")
        if _key(request.field) not in state._used:
            raise StoreError("memory_field_not_found", 404)
        item = FieldCorrection(**stamp, field=request.field, reason=request.reason)
    elif isinstance(request, AssignQuestion):
        current = _question(state, request.question_id)
        if current.assignment_version != request.expected_assignment_version:
            raise StoreError("memory_assignment_conflict")
        item = Assignment(
            **stamp, question_id=request.question_id, assignee_id=request.assignee_id
        )
    else:
        raise StoreError("invalid_memory_command", 422)
    return MemoryChange(
        case_id=state.case_id,
        affected_question_ids=_affected(state, item),
        payload=item,
    )


def _verify_link(state: CaseMemory, change: MemoryChange) -> None:
    """A valid digest alone cannot establish the dependency links between entries."""
    item = change.payload
    if (
        state.case_id != change.case_id
        or item.sequence != state.sequence + 1
        or change.affected_question_ids != _affected(state, item)
    ):
        raise StoreError("memory_history_invalid")
    if isinstance(item, MembershipCorrection):
        if not change.affected_question_ids or item.incident_id == item.target_incident_id:
            raise StoreError("memory_history_invalid")
        return
    if isinstance(item, (IncidentInflow, CaseMembership)):
        if (item.operation_key, getattr(item, "incident_id", None)) in state._allocations:
            raise StoreError("memory_history_invalid")
        return
    if isinstance(item, MaterialRevision):
        live = {_key(ref): ref for q in state.questions for ref in active_fields(q)}
        if any(live.get(_key(c.previous)) != c.previous for c in item.changes):
            raise StoreError("memory_history_invalid")
        return
    if isinstance(item, FieldCorrection):
        if _key(item.field) not in state._used or _key(item.field) in state._withdrawn:
            raise StoreError("memory_history_invalid")
        return
    prior = next(
        (q for q in state.questions if q.question_id == item.question_id), None
    )
    if isinstance(item, QuestionOpened):
        if prior is not None:
            raise StoreError("memory_history_invalid")
        if item.operation_key is not None and (
            item.question_id != uuid5(state.case_id, f"war-room-question:{item.operation_key}")
            or (item.source_kind != "catalog" and item.run_id is not None)
        ):
            raise StoreError("memory_history_invalid")
        if item.parent_question_id is not None:
            parent = next((q for q in state.questions if q.question_id == item.parent_question_id), None)
            if parent is None or parent.version != item.parent_version:
                raise StoreError("memory_history_invalid")
        return
    if prior is None:
        raise StoreError("memory_history_invalid")
    if isinstance(item, AnswerVersion):
        if prior.pending_revision_sequences and not item.recheck:
            raise StoreError("memory_history_invalid")
        if item.direction_review:
            try:
                validate_review(state, prior, item)
            except StoreError:
                raise StoreError("memory_history_invalid") from None
        if item.confirmation:
            try:
                validate_confirmation(state, prior, item)
            except StoreError:
                raise StoreError("memory_history_invalid") from None
        refs = list(answer_fields(item))
        scope = prior.origin.scope
        if item.recheck:
            try:
                verify_review(state, prior, item)
            except StoreError:
                raise StoreError("memory_history_invalid") from None
            scope = item.recheck.scope
        elif prior.pending_inflow_sequences or prior.last_recheck_sequence is not None:
            raise StoreError("memory_history_invalid")
        if scope is None:
            raise StoreError("memory_history_invalid")
        members = set(scope.alert_ids)
        if (
            item.previous_sequence != _previous(prior)
            or len({_key(ref) for ref in refs}) != len(refs)
            or any(
                _key(ref) in state._withdrawn or ref.alert_id not in members
                for ref in refs
            )
        ):
            raise StoreError("memory_history_invalid")


def apply_change(state: CaseMemory, change: MemoryChange) -> None:
    """Replay one committed change without consulting current source versions."""
    _verify_link(state, change)
    item = change.payload
    if isinstance(item, QuestionOpened):
        pending = _missed_inflows(state, item)
        state.questions.append(
            QuestionMemory(
                question_id=item.question_id,
                question_key=item.question_key or str(item.question_id),
                origin=item,
                version=1,
                applicability="needs_review" if pending else "unanswered",
                pending_inflow_sequences=pending,
                next_step=item.next_step,
            )
        )
    else:
        affected = set(change.affected_question_ids)
        if isinstance(item, (IncidentInflow, CaseMembership)):
            state.inflows.append(item)
            state._allocations.add((item.operation_key, getattr(item, "incident_id", None)))
        if isinstance(item, FieldCorrection):
            state.corrections.append(item)
        if isinstance(item, MaterialRevision):
            state.material_revisions.append(item)
        if isinstance(item, (FieldCorrection, MaterialRevision)):
            retired = _retired(item)
            state._withdrawn.update(retired)
        if isinstance(item, AnswerVersion):
            state._last_directions[item.question_id] = evidence_directions(item)
            state._used.update((_key(ref), ref.alert_id) for ref in answer_fields(item))
        for index, question in enumerate(state.questions):
            if question.question_id not in affected:
                continue
            if isinstance(item, Assignment):
                updates = {
                    "assignment_version": question.assignment_version + 1,
                    "assignee_id": item.assignee_id,
                }
            else:
                history = question.previous_answer_sequences
                if question.current_answer:
                    history = [*history, question.current_answer.sequence]
                updates = {
                    "version": question.version + 1,
                    "previous_answer_sequences": history,
                }
                if isinstance(item, AnswerVersion):
                    updates.update(
                        current_answer=item,
                        applicability="current",
                        pending_reasons=item.gaps,
                        next_step=item.next_step,
                    )
                    if item.recheck:
                        updates.update(
                            pending_inflow_sequences=[],
                            pending_revision_sequences=[],
                            pending_revision_fields=[],
                            paused_fields=[],
                            checked_replacements=[
                                *question.checked_replacements,
                                *item.recheck.replacements,
                            ],
                            replacement_versions=replacement_versions(
                                question, item.recheck.replacements
                            ),
                            checked_members=[
                                *question.checked_members,
                                *item.recheck.checks,
                            ],
                            last_recheck_sequence=item.sequence,
                        )
                elif isinstance(item, MembershipCorrection):
                    updates.update(
                        current_answer=None,
                        applicability="needs_review",
                        pending_reasons=[*question.pending_reasons, item.reason],
                        paused_fields=list({_key(ref): ref for ref in active_fields(question)}.values()),
                    )
                elif isinstance(item, (IncidentInflow, CaseMembership)):
                    if change.dependency_policy == "until_review":
                        updates["paused_fields"] = list(
                            {_key(ref): ref for ref in active_fields(question)}.values()
                        )
                    updates.update(
                        current_answer=None,
                        applicability="needs_review",
                    )
                    if item.added:
                        updates["pending_inflow_sequences"] = [*question.pending_inflow_sequences, item.sequence]
                    reasons = list(question.pending_reasons)
                    if isinstance(item, CaseMembership) and item.removed_alert_ids:
                        reasons.append("案件成员已移除，原题适用范围待复核")
                    if any(ref.question_id == question.question_id for ref in item.feedback):
                        reasons.append("关联委托反馈的适用范围待复核")
                    updates["pending_reasons"] = list(dict.fromkeys(reasons))
                else:
                    # Return the entire affected batch to the review queue.
                    # Subsequent reviews of independent batches stay valid.
                    invalid = {
                        c.inflow_sequence
                        for c in question.checked_members
                        if _key(c.field) in retired
                    }
                    updates.update(
                        current_answer=None,
                        applicability="needs_review",
                        checked_replacements=[
                            c
                            for c in question.checked_replacements
                            if _key(c.field) not in retired
                        ],
                        checked_members=[
                            c
                            for c in question.checked_members
                            if c.inflow_sequence not in invalid
                        ],
                        pending_inflow_sequences=sorted(
                            invalid.union(question.pending_inflow_sequences)
                        ),
                    )
                    active = {_key(ref): ref for ref in active_fields(question)}
                    if (
                        change.dependency_policy == "until_review"
                        or question.paused_fields
                    ):
                        updates["paused_fields"] = [
                            ref for key, ref in active.items() if key not in retired
                        ]
                    if isinstance(item, MaterialRevision):
                        updates["pending_revision_fields"] = [
                            *question.pending_revision_fields,
                            *(
                                PendingRevision(
                                    revision_sequence=item.sequence, previous=c.previous
                                )
                                for c in item.changes
                                if _key(c.previous) in active
                            ),
                        ]
                        updates["pending_revision_sequences"] = [
                            *question.pending_revision_sequences,
                            item.sequence,
                        ]
                    else:
                        updates.update(
                            correction_sequences=[
                                *question.correction_sequences,
                                item.sequence,
                            ],
                            pending_reasons=[*question.pending_reasons, item.reason],
                        )
            state.questions[index] = question.model_copy(update=updates)
    state.sequence = item.sequence
