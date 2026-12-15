"""Replacement evidence must resolve only the changed fields of one frozen question."""

from copy import deepcopy
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from app.socai2.baseline_store import StoreError
from app.socai2.case_question_continuation import (
    QuestionSelection,
    question_at,
    resolve_source,
)
from app.socai2.investigation_memory import (
    apply_change,
    prepare_inflow,
    prepare_revision,
)
from app.socai2.investigation_memory_contracts import (
    FieldRef,
    MemberCheck,
    MemoryChange,
    RecheckAnswer,
    ReplaceAnswer,
    ReplacementCheck,
)
from test_socai2_case_material_mirrors import (
    profile as profile,  # noqa: PLC0414 -- shared synthetic C1
)
from test_socai2_investigation_catalog import (
    frozen as frozen,  # noqa: PLC0414 -- shared synthetic C1
)
from test_socai2_investigation_inflow import batch, member
from test_socai2_investigation_inflow import (
    run as run,  # noqa: PLC0414 -- shared synthetic C1
)
from test_socai2_investigation_memory import FrozenRun, answer
from test_socai2_investigation_recheck import LinkedRuns
from test_socai2_investigation_recheck import (
    linked as linked,  # noqa: PLC0414 -- shared synthetic C1
)
from test_socai2_investigation_revision import changed, revision


async def next_round(original, base, *fields, advance=1):
    """Commit the first difference and freeze a later, explicitly linked C1."""
    target = FrozenRun(base.context.model_copy(deep=True))
    target.rows = deepcopy(base.rows)
    changed_ids = {f.alert_id for f in fields}
    first = {aid: uuid4() for aid in changed_ids}
    for row in target.rows:
        aid = row["alert_id"]
        if aid not in first:
            continue
        mid = first[aid] if advance == 1 else uuid4()
        row.update(id=mid, revision=row["revision"] + advance)
        for field in fields:
            if field.alert_id == aid:
                if field.role == "source_label":
                    row["raw_json"]["flags"][0]["a/b~c"] = True
                    continue
                process = row["ocsf_json"]["process"]
                key = field.path.rsplit("/", 1)[1]
                process[key] = process[key] + 1 if key == "pid" else uuid4().hex
        alert = target.context.alerts[str(aid)]
        alert.alert["latest_material_id"] = str(mid)
        alert.material.update(id=str(mid), revision=row["revision"])
    state = original.state
    delta = revision(
        state, *(changed(field, first[field.alert_id]) for field in fields)
    )
    apply_change(state, prepare_revision(state, delta))
    origin = state.questions[0].origin
    key = target.context.questions[0].id
    selection = QuestionSelection(
        source_run_id=origin.run_id,
        source_context_artifact_id=origin.context_artifact_id,
        source_question_id=origin.question_key,
        target_question_id=key,
    )
    link = await resolve_source(original, state.case_id, selection)
    path, _ = question_at(target.context.questions, key)
    target.context = target.context.model_copy(
        update={
            "captured_at": datetime.now(UTC),
            "update_context": {
                "question_continuation": {**link, "target_question_path": path}
            },
        }
    )
    runs = LinkedRuns(original, target, [])
    runs.runs[base.run_id] = base
    return runs


def replacement(runs, **overrides):
    q = runs.state.questions[0]
    rows = {row["alert_id"]: row for row in runs.target.rows}
    items = []
    for pending in q.pending_revision_fields:
        old = pending.previous
        items.append(
            ReplacementCheck(
                revision_sequence=pending.revision_sequence,
                previous=FieldRef(material_id=old.material_id, path=old.path),
                field=FieldRef(material_id=rows[old.alert_id]["id"], path=old.path),
                finding="support",
                reason=uuid4().hex,
            )
        )
    fields = answer(q, support=[item.field for item in items]).model_dump()
    fields.update(
        run_id=runs.target.run_id,
        context_artifact_id=runs.target.artifact_id,
        target_question_id=runs.target.context.questions[0].id,
        replacements=items,
        checks=[],
    )
    return ReplaceAnswer.model_validate(fields | overrides)


@pytest.fixture
async def pending(run):
    run.context.case["scope_revision"] = 1
    await run.submit(run.question())
    q = run.state.questions[0]
    await run.submit(
        answer(q, support=[run.field(), run.field("/ocsf_json/process/name")])
    )
    return await next_round(run, run, *run.state.questions[0].current_answer.support)


async def test_replacement_updates_only_own_field_subset_and_replays(run):
    run.context.case["scope_revision"] = 1
    other = run.context.questions[0].model_copy(update={"id": uuid4().hex})
    run.context.questions.append(other)
    for index, field in ((0, run.field()), (-1, run.field("/ocsf_json/process/name"))):
        await run.submit(run.question(index))
        await run.submit(answer(run.state.questions[-1], support=[field]))
    old = run.state.model_copy(deep=True)
    before, sibling = old.questions
    first = before.current_answer.support[0]
    second = sibling.current_answer.support[0]
    runs = await next_round(run, run, first, second)
    paused = run.state.model_copy(deep=True)
    q, other = paused.questions
    assert [p.previous for p in q.pending_revision_fields] == [first]
    assert [p.previous for p in other.pending_revision_fields] == [second]
    cmd = replacement(runs)
    extra = cmd.replacements[0].model_copy(
        update={
            "previous": FieldRef(material_id=second.material_id, path=second.path),
            "field": runs.target.field(second.path),
        }
    )
    await runs.reject(
        cmd.model_copy(update={"replacements": [*cmd.replacements, extra]}),
        "memory_replacement_coverage",
    )
    entry = await runs.submit(cmd)
    fresh = runs.state.questions[0]
    assert fresh.origin == before.origin and fresh.question_id == before.question_id
    assert fresh.version == q.version + 1 and fresh.applicability == "current"
    assert fresh.current_answer.previous_sequence == before.current_answer.sequence
    assert not fresh.pending_revision_fields and not fresh.pending_revision_sequences
    assert runs.state.questions[1] == other
    (bound,) = fresh.current_answer.recheck.replacements
    assert bound.previous == first and bound.field == fresh.current_answer.support[0]
    assert bound.field.revision == first.revision + 1
    assert bound.reason == cmd.replacements[0].reason
    assert bound in fresh.checked_replacements
    replay = MemoryChange.model_validate_json(entry.model_dump_json())
    apply_change(paused, replay)
    assert paused == runs.state
    await runs.reject(cmd, "memory_version_conflict")
    await runs.reject(
        cmd.model_copy(update={"expected_version": fresh.version}),
        "memory_replacement_coverage",
    )


async def test_replacement_uses_current_version_after_first_difference(run):
    run.context.case["scope_revision"] = 1
    await run.submit(run.question())
    await run.submit(answer(run.state.questions[0], support=[run.field()]))
    previous = run.state.questions[0].current_answer.support[0]
    runs = await next_round(run, run, previous, advance=2)
    first = runs.state.material_revisions[0].changes[0]
    cmd = replacement(runs)
    (check,) = cmd.replacements
    outdated = FieldRef(material_id=first.material_id, path=previous.path)
    await runs.reject(
        cmd.model_copy(
            update={
                "replacements": [check.model_copy(update={"field": outdated})],
                "support": [outdated],
            }
        ),
        "memory_replacement_material",
    )
    await runs.submit(
        cmd.model_copy(
            update={
                "replacements": [check.model_copy(update={"finding": "counter"})],
                "verdict": "refuted",
                "support": [],
                "counter": [check.field],
            }
        )
    )
    fresh = runs.state.questions[0]
    (latest,) = fresh.current_answer.counter
    assert latest.revision == previous.revision + 2
    assert latest.material_id != first.material_id
    assert (
        fresh.replacement_versions[previous.alert_id].material_id == latest.material_id
    )
    assert fresh.checked_replacements[0].field == latest


@pytest.mark.parametrize("original,target", [(1, None), (1, 0), (1, 2), (True, 1)])
async def test_without_inflow_replacement_requires_same_scope(
    pending, original, target
):
    pending.original.context.case["scope_revision"] = original
    pending.target.context.case["scope_revision"] = target
    await pending.reject(replacement(pending), "memory_recheck_scope")


@pytest.mark.parametrize("fault", ["missing", "duplicate", "sequence", "previous"])
async def test_only_exact_pending_revision_fields_can_be_cleared(pending, fault):
    cmd = replacement(pending)
    first, second = cmd.replacements
    if fault == "missing":
        items = [first]
    elif fault == "duplicate":
        items = [first, first]
    elif fault == "sequence":
        items = [
            first.model_copy(update={"revision_sequence": first.revision_sequence + 1}),
            second,
        ]
    else:
        wrong = first.previous.model_copy(update={"material_id": uuid4()})
        items = [first.model_copy(update={"previous": wrong}), second]
    await pending.reject(
        cmd.model_copy(update={"replacements": items}), "memory_replacement_coverage"
    )


@pytest.mark.parametrize("fault", ["path", "other_alert", "stale", "direction"])
async def test_each_replacement_must_bind_new_observation_and_direction(pending, fault):
    cmd = replacement(pending)
    first, second = cmd.replacements
    error = "memory_replacement_material"
    if fault == "direction":
        error = "memory_recheck_finding"
        first = first.model_copy(update={"finding": "unrelated"})
    else:
        wrong = {
            "path": second.field,
            "other_alert": pending.target.field(row=1),
            "stale": first.previous,
        }[fault]
        first = first.model_copy(update={"field": wrong})
    await pending.reject(
        cmd.model_copy(update={"replacements": [first, second]}), error
    )


async def test_replay_cannot_drop_one_of_two_replacements(pending):
    before = pending.state.model_copy(deep=True)
    entry = await pending.submit(replacement(pending))
    raw = entry.model_dump(mode="json")
    raw["payload"]["recheck"]["replacements"].pop()
    prior = before.model_copy(deep=True)
    with pytest.raises(StoreError, match="memory_history_invalid"):
        apply_change(before, MemoryChange.model_validate(raw))
    assert before == prior


async def test_second_replacement_starts_at_the_last_checked_version(pending):
    await pending.submit(replacement(pending))
    completed = pending.state.questions[0]
    field = completed.current_answer.support[0]
    runs = await next_round(pending.original, pending.target, field)
    q = runs.state.questions[0]
    assert [p.previous for p in q.pending_revision_fields] == [field]
    await runs.reject(
        answer(q, support=[runs.original.field()]), "memory_revision_pending"
    )
    await runs.submit(replacement(runs))
    fresh = runs.state.questions[0]
    assert fresh.current_answer.previous_sequence == completed.current_answer.sequence
    assert fresh.current_answer.support[0].revision == field.revision + 1
    assert not fresh.pending_revision_sequences


async def test_changed_source_label_can_only_be_logged_as_unrelated(run):
    run.context.case["scope_revision"] = 1
    await run.submit(run.question())
    label = run.field("/raw_json/flags/0/a~1b~0c")
    await run.submit(answer(run.state.questions[0], support=[run.field(), label]))
    old = run.state.questions[0].current_answer.support[1]
    runs = await next_round(run, run, old)
    cmd = replacement(runs)
    (item,) = cmd.replacements
    observed = runs.target.field()
    for finding in ("support", "counter"):
        args = {"support": [observed], "counter": []}
        args[finding].append(item.field)
        check = item.model_copy(update={"finding": finding})
        await runs.reject(
            cmd.model_copy(update={**args, "replacements": [check]}),
            "memory_recheck_finding",
        )
    unrelated = item.model_copy(update={"finding": "unrelated"})
    await runs.submit(
        cmd.model_copy(update={"support": [observed], "replacements": [unrelated]})
    )
    q = runs.state.questions[0]
    (bound,) = q.checked_replacements
    assert bound.field.role == bound.previous.role == "source_label"
    assert bound.finding == "unrelated" and bound.field not in q.current_answer.support
    assert not q.pending_revision_fields


async def test_inflow_keeps_prior_citations_live_for_subsequent_revisions(run):
    await run.submit(run.question())
    state = run.state
    await run.submit(
        answer(state.questions[0], support=[run.field(), run.field(row=1)])
    )
    old = state.questions[0].current_answer
    inflow = batch(run, member())
    apply_change(state, prepare_inflow(state, inflow))
    paused = state.questions[0]
    assert paused.current_answer is None
    assert paused.paused_fields == old.support
    for index, ref in enumerate(old.support):
        delta = revision(state, changed(ref, uuid4()))
        change = prepare_revision(state, delta)
        assert change.affected_question_ids == [paused.question_id]
        apply_change(state, MemoryChange.model_validate_json(change.model_dump_json()))
        q = state.questions[0]
        assert q.paused_fields == old.support[index + 1 :]
        assert [p.previous for p in q.pending_revision_fields] == old.support[
            : index + 1
        ]
        assert q.pending_inflow_sequences == [inflow.sequence]
        assert q.previous_answer_sequences == [old.sequence]


async def test_reopened_inflow_and_replacement_must_be_reviewed_together(linked):
    await linked.submit(linked.request())
    before = linked.state.questions[0]
    prior = next(c for c in before.checked_members if c.finding == "unrelated")
    runs = await next_round(linked.original, linked.target, prior.field)
    q = runs.state.questions[0]
    assert q.pending_inflow_sequences == [prior.inflow_sequence]
    cmd = replacement(runs)
    await runs.reject(cmd, "memory_recheck_coverage")
    check = MemberCheck(
        inflow_sequence=prior.inflow_sequence,
        alert_id=prior.alert_id,
        field=cmd.replacements[0].field,
        finding="support",
        reason=uuid4().hex,
    )
    cmd = cmd.model_copy(update={"checks": [check]})
    ordinary = RecheckAnswer.model_validate(cmd.model_dump(exclude={"replacements"}))
    await runs.reject(ordinary, "memory_revision_pending")
    await runs.submit(cmd)
    fresh = runs.state.questions[0]
    assert not fresh.pending_inflow_sequences and not fresh.pending_revision_sequences
    assert [
        c for c in fresh.checked_members if c.inflow_sequence != prior.inflow_sequence
    ] == q.checked_members
    assert fresh.current_answer.support[0].alert_id == prior.alert_id


async def test_replacing_one_field_cannot_promote_unchanged_unrelated_member_field(
    linked,
):
    original = linked.request()
    unrelated = next(c for c in original.checks if c.finding == "unrelated")
    name = unrelated.field.model_copy(update={"path": "/ocsf_json/process/name"})
    original.support.append(name)
    await linked.submit(original)
    before = linked.state.questions[0]
    old = before.current_answer.support[-1]
    runs = await next_round(linked.original, linked.target, old)
    q = runs.state.questions[0]
    assert (
        q.checked_members == before.checked_members and not q.pending_inflow_sequences
    )
    cmd = replacement(runs)
    new = cmd.replacements[0].field
    unchanged = FieldRef(material_id=new.material_id, path=unrelated.field.path)
    assert unchanged.material_id != unrelated.field.material_id
    await runs.reject(
        cmd.model_copy(update={"support": [new, unchanged]}), "memory_recheck_finding"
    )
    await runs.submit(cmd)
    assert runs.state.questions[0].checked_members == before.checked_members
