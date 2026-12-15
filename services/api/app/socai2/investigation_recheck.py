"""Validate question provenance and the batch members reviewed by a human."""

from .baseline_store import StoreError, digest
from .case_execution_input import CaseExecutionPolicy, window
from .investigation_continuations import linked_entry, read_plan
from .investigation_memory_contracts import (
    CaseMemory,
    CheckedMember,
    CheckedReplacement,
    IncomingMember,
    QuestionMemory,
    RecheckRecord,
    ReplaceAnswer,
)


def material_digest(pairs):
    """Compare current and frozen material pointers without copying the original records."""
    return digest(
        {str(aid): str(mid) if mid is not None else None for aid, mid in pairs}
    )


def _window_policy(context):
    preparation = context.query_preparation
    if preparation is None:
        return None
    try:
        policy = CaseExecutionPolicy.from_config(
            {key: preparation[key] for key in ("query_window", "log_query")}
        )
        expected = window(context, context.alerts, policy)
    except (KeyError, TypeError, ValueError, OverflowError):
        raise StoreError("memory_recheck_scope") from None
    if expected != (context.scope.window_start, context.scope.window_end):
        raise StoreError("memory_recheck_scope")
    return preparation["query_window"]


def _check_scopes(original, target):
    old, new = original.scope, target.scope
    if old.kind != "whole_case" or new.kind != "whole_case":
        raise StoreError("memory_recheck_scope")
    old_policy, policy = _window_policy(original), _window_policy(target)
    if old_policy != policy:
        raise StoreError("memory_recheck_scope")
    if policy is None:
        if (old.window_start, old.window_end) != (new.window_start, new.window_end):
            raise StoreError("memory_recheck_scope")
    elif old.window_start is not None and (
        new.window_start is None
        or new.window_start > old.window_start
        or new.window_end < old.window_end
    ):
        raise StoreError("memory_recheck_scope")
    if not set(old.object_keys).issubset(new.object_keys):
        raise StoreError("memory_recheck_scope")


def _scope_members(state: CaseMemory, question: QuestionMemory, scope, revision):
    pending = set(question.pending_inflow_sequences)
    if (
        not pending
        and not question.pending_revision_sequences
        and question.last_recheck_sequence is None
    ):
        raise StoreError("memory_recheck_not_needed")
    reviewed = {c.inflow_sequence for c in question.checked_members}
    affected = pending | reviewed
    batches = [batch for batch in state.inflows if batch.sequence in affected]
    members = {
        (batch.sequence, member.alert_id): member
        for batch in batches
        for member in batch.added
    }
    ids = set(question.origin.scope.alert_ids)
    ids.update(aid for _, aid in members)
    if (
        type(revision) is not int
        or revision < 1
        or (batches and batches[-1].scope_revision != revision)
        or (
            not batches
            and not (
                question.pending_revision_sequences or question.replacement_versions
            )
        )
        or scope.kind != "whole_case"
        or set(scope.alert_ids) != ids
    ):
        raise StoreError("memory_recheck_scope")
    return members


def _coverage(state, question, checks, scope, revision):
    members = _scope_members(state, question, scope, revision)
    pending = set(question.pending_inflow_sequences)
    expected = {key for key in members if key[0] in pending}
    submitted = {(check.inflow_sequence, check.alert_id) for check in checks}
    if len(checks) != len(submitted) or submitted != expected:
        raise StoreError("memory_recheck_coverage")
    return members


def _pending_key(check):
    return check.revision_sequence, check.previous.material_id, check.previous.path


def _replacements(state, question, checks):
    """Only dependencies active on this question at the time of withdrawal count."""
    expected = {_pending_key(p) for p in question.pending_revision_fields}
    submitted = {_pending_key(c) for c in checks}
    if len(submitted) != len(checks) or submitted != expected:
        raise StoreError("memory_replacement_coverage")
    if not expected:
        return {}
    return {
        (item.sequence, change.previous.material_id, change.previous.path): change
        for item in state.material_revisions
        if item.sequence in question.pending_revision_sequences
        for change in item.changes
    }


def _validate_version(change, target):
    old = change.previous
    if (
        target.alert_id != old.alert_id
        or target.material_id == old.material_id
        or target.revision is None
        or target.revision <= old.revision
        or (change.revision is not None and target.revision < change.revision)
        or (
            target.revision == change.revision
            and target.material_id != change.material_id
        )
        or (
            target.material_id == change.material_id
            and target.revision != change.revision
        )
    ):
        raise StoreError("memory_replacement_material")


def replacement_versions(question, checks):
    versions = dict(question.replacement_versions)
    for check in checks:
        field = check.field
        entry = IncomingMember(
            alert_id=field.alert_id,
            material_id=field.material_id,
            revision=field.revision,
        )
        versions[field.alert_id] = entry
    return versions


def verify_continuation(
    question,
    run_id,
    context_artifact_id,
    target_question_id,
    source,
    destination,
    *,
    current=True,
):
    original, _, original_question = source
    context, _, target = destination
    origin = question.origin
    expected = {
        "version": "socai2.case-question-continuation.v1",
        "source_run_id": str(origin.run_id),
        "source_context_artifact_id": str(origin.context_artifact_id),
        "source_question_id": origin.question_key,
        "source_question_path": origin.source_path,
        "source_text": origin.text,
        "source_scope": origin.scope.model_dump(mode="json"),
        "target_question_id": target_question_id,
        "target_question_path": target.source_path,
    }
    if (
        run_id == origin.run_id
        or context_artifact_id == origin.context_artifact_id
        or context.case_id != original.case_id
    ):
        raise StoreError("memory_recheck_link")
    from .investigation_first_check import first_entry

    plan = read_plan(context)
    first = first_entry(context, question, run_id, current=current)
    if plan is None and first is None:
        if (context.update_context or {}).get("question_continuation") != expected:
            raise StoreError("memory_recheck_link")
    else:
        if plan and any(e.question_id == question.question_id for e in plan.entries):
            entry = linked_entry(plan, question, current=current)
        elif first:
            entry = first
        else:
            raise StoreError("memory_recheck_link")
        if (
            entry.target_question_id != target_question_id
            or entry.target_question_path != target.source_path
            or original_question.source_path != origin.source_path
            or original_question.scope != origin.scope
            or original_question.text != origin.text
            or original_question.evidence_requirements != origin.evidence_requirements
            or target.text != origin.text
            or target.evidence_requirements != origin.evidence_requirements
        ):
            raise StoreError("memory_recheck_link")
    if original_question.scope != original.scope or target.scope != context.scope:
        raise StoreError("memory_recheck_scope")
    _check_scopes(original, context)


def _check_materials(question, old_alerts, members, alerts, replacing):
    for old in [*old_alerts, *members.values()]:
        new = alerts[old.alert_id]
        if not new.available or old.material_id is None or old.revision is None:
            raise StoreError("memory_recheck_material")
        prior = question.replacement_versions.get(old.alert_id, old)
        if old.alert_id in replacing:
            if new.revision <= prior.revision:
                raise StoreError("memory_replacement_material")
        elif (prior.material_id, prior.revision) != (new.material_id, new.revision):
            raise StoreError("memory_recheck_material")
    if any(not old.available for old in old_alerts):
        raise StoreError("memory_recheck_material")


def check_pending_materials(state, question, original, context, old_alerts, alerts):
    """Only freeze a link when the pending changes can explain each new version."""
    revision = context.case.get("scope_revision")
    members = _scope_members(state, question, context.scope, revision)
    origin_revision = original.case.get("scope_revision")
    if not members and (
        type(origin_revision) is not int or origin_revision != revision
    ):
        raise StoreError("memory_recheck_scope")
    pending = question.pending_revision_fields
    changes = _replacements(state, question, pending)
    replacing = set()
    for field in pending:
        change = changes.get(_pending_key(field))
        if change is None:
            raise StoreError("memory_replacement_coverage")
        _validate_version(change, alerts[change.previous.alert_id])
        replacing.add(change.previous.alert_id)
    _check_materials(question, old_alerts, members, alerts, replacing)


def verify_target(state, question, request, source, destination):
    verify_continuation(
        question,
        request.run_id,
        request.context_artifact_id,
        request.target_question_id,
        source,
        destination,
    )
    original, old_catalog, _ = source
    context, catalog, target = destination
    revision = context.case.get("scope_revision")
    members = _coverage(state, question, request.checks, target.scope, revision)
    alerts = {alert.alert_id: alert for alert in catalog.alerts}
    origin_revision = original.case.get("scope_revision")
    if not members and (
        type(origin_revision) is not int or origin_revision != revision
    ):
        raise StoreError("memory_recheck_scope")
    replacements = request.replacements if isinstance(request, ReplaceAnswer) else []
    changes = _replacements(state, question, replacements)
    previous = {}
    for check in replacements:
        change = changes[_pending_key(check)]
        alert = alerts.get(change.previous.alert_id)
        if (
            alert is None
            or not alert.available
            or check.field.material_id != alert.material_id
            or check.field.path != change.previous.path
        ):
            raise StoreError("memory_replacement_material")
        _validate_version(change, alert)
        previous[_pending_key(check)] = change.previous
    replacing = {p.alert_id for p in previous.values()}
    _check_materials(question, old_catalog.alerts, members, alerts, replacing)
    for check in request.checks:
        if check.field.material_id != alerts[check.alert_id].material_id:
            raise StoreError("memory_recheck_material")
    return {
        "previous": previous,
        "run_id": request.run_id,
        "context_artifact_id": request.context_artifact_id,
        "target_question_id": request.target_question_id,
        "target_question_path": target.source_path,
        "scope": target.scope,
        "scope_revision": revision,
        "material_digest": material_digest(
            (a.alert_id, a.material_id) for a in catalog.alerts
        ),
    }


def bind_review(target, request, bound):
    previous = target.pop("previous")
    replacements = request.replacements if isinstance(request, ReplaceAnswer) else []
    return RecheckRecord(
        **target,
        replacements=[
            CheckedReplacement(
                **check.model_dump(exclude={"previous", "field"}),
                previous=previous[_pending_key(check)],
                field=bound[(check.field.material_id, check.field.path)],
            )
            for check in replacements
        ],
        checks=[
            CheckedMember(
                **check.model_dump(exclude={"field"}),
                field=bound[(check.field.material_id, check.field.path)],
            )
            for check in request.checks
        ],
    )


def verify_review(state, question, answer):
    """Check all links before append and again on replay, using recorded facts only."""
    review = answer.recheck
    if (
        review.run_id == question.origin.run_id
        or review.context_artifact_id == question.origin.context_artifact_id
        or review.target_question_id == "coverage"
        or question.origin.scope.kind != "whole_case"
        or not set(question.origin.scope.object_keys).issubset(review.scope.object_keys)
    ):
        raise StoreError("memory_recheck_link")
    members = _coverage(
        state, question, review.checks, review.scope, review.scope_revision
    )
    support = {(r.material_id, r.path): r for r in answer.support}
    counter = {(r.material_id, r.path): r for r in answer.counter}
    # Past checks still cover their batches. A later answer may omit an old
    # citation, but it cannot silently change its direction or repurpose a
    # field previously checked as unrelated.
    retained = {
        (c.field.alert_id, c.field.path): c
        for c in [*question.checked_members, *question.checked_replacements]
    }
    for direction, citations in (
        ("support", answer.support),
        ("counter", answer.counter),
    ):
        for field in citations:
            previous = retained.get((field.alert_id, field.path))
            if previous and (
                previous.finding != direction
                or (
                    field.material_id == previous.field.material_id
                    and field != previous.field
                )
            ):
                raise StoreError("memory_recheck_finding")
    changes = _replacements(state, question, review.replacements)
    versions = replacement_versions(question, review.replacements)
    for check in review.replacements:
        change = changes[_pending_key(check)]
        field = check.field
        _validate_version(change, field)
        prior = question.replacement_versions.get(field.alert_id)
        if (
            change.previous != check.previous
            or field.path != check.previous.path
            or (prior and field.revision <= prior.revision)
        ):
            raise StoreError("memory_replacement_material")
    for field in [
        *answer.support,
        *answer.counter,
        *(c.field for c in review.replacements),
    ]:
        version = versions.get(field.alert_id)
        if version and (version.material_id, version.revision) != (
            field.material_id,
            field.revision,
        ):
            raise StoreError("memory_replacement_material")
    for check in review.checks:
        field = check.field
        member = versions.get(
            check.alert_id, members[check.inflow_sequence, check.alert_id]
        )
        if (
            field.alert_id != check.alert_id
            or field.material_id != member.material_id
            or field.revision != member.revision
        ):
            raise StoreError("memory_recheck_material")
    for check in [*review.checks, *review.replacements]:
        field = check.field
        key = (field.material_id, field.path)
        if (
            (
                field.role != "observation"
                and (isinstance(check, CheckedMember) or check.finding != "unrelated")
            )
            or (check.finding == "support" and support.get(key) != field)
            or (check.finding == "counter" and counter.get(key) != field)
            or (check.finding == "unrelated" and (key in support or key in counter))
        ):
            raise StoreError("memory_recheck_finding")
