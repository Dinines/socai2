"""An explicit continuation must account for every member added to the case."""

import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from app.socai2.baseline_context import QUESTIONS, Context
from app.socai2.baseline_store import StoreError
from app.socai2.case_execution_input import CaseExecutionPolicy, prepare
from app.socai2.case_question_continuation import (
    QuestionSelection,
    question_at,
    resolve_source,
)
from app.socai2.investigation_memory import apply_change, prepare_change, prepare_inflow
from app.socai2.investigation_memory_contracts import (
    CorrectField,
    FieldRef,
    MemberCheck,
    MemoryChange,
    RecheckAnswer,
)
from test_socai2_case_execution_input import limits
from test_socai2_case_material_mirrors import (
    profile as profile,  # noqa: PLC0414 -- shared generated C1
)
from test_socai2_investigation_catalog import (
    frozen as frozen,  # noqa: PLC0414 -- shared generated C1
)
from test_socai2_investigation_inflow import batch, member
from test_socai2_investigation_inflow import (
    run as run,  # noqa: PLC0414 -- shared generated C1
)
from test_socai2_investigation_memory import FrozenRun, answer


class LinkedRuns:
    def __init__(self, original, target, checks):
        self.original, self.target, self.checks = original, target, checks
        self.state = original.state
        self.runs = {entry.run_id: entry for entry in (original, target)}

    async def read_context_record(self, case_id, run_id):
        return await self.runs[run_id].read_context_record(case_id, run_id)

    async def read_material(self, case_id, run_id, material_id):
        return await self.runs[run_id].read_material(case_id, run_id, material_id)

    def request(self, **overrides):
        fields = answer(
            self.state.questions[0],
            support=[self.checks[0].field],
            counter=[self.checks[1].field],
        ).model_dump()
        fields.update(
            run_id=self.target.run_id,
            context_artifact_id=self.target.artifact_id,
            target_question_id=self.target.context.questions[1].id,
            checks=self.checks,
        )
        return RecheckAnswer.model_validate(fields | overrides)

    async def submit(self, request):
        change = await prepare_change(
            self, self.state, request, self.original.actor_id, datetime.now(UTC)
        )
        apply_change(self.state, change)
        return change

    async def reject(self, request, code):
        before = self.state.model_copy(deep=True)
        with pytest.raises(StoreError, match=code):
            await self.submit(request)
        assert self.state == before


@pytest.fixture
async def linked(run):
    return await link_runs(run)


async def link_runs(run):
    run.context.case["scope_revision"] = 1
    await run.submit(run.question())
    (q,) = run.state.questions
    await run.submit(answer(q, support=[run.field()]))
    raw = run.context.model_dump(mode="json")
    checks = []
    for group in ((member(), member()), (member(),)):
        item = batch(run, *group)
        apply_change(run.state, prepare_inflow(run.state, item))
        raw["case"]["scope_revision"] = item.scope_revision
        for addition in group:
            aid = str(addition.alert_id)
            mid = str(addition.material_id)
            copied = deepcopy(next(iter(raw["alerts"].values())))
            copied["alert"].update(id=aid, latest_material_id=mid)
            copied["material"].update(id=mid, revision=addition.revision)
            raw["alerts"][aid] = copied
            raw["citation_roles"][f"$.alerts.{aid}.material"] = "source_label"
            raw["scope"]["alert_ids"].append(aid)
            incident = raw["incidents"][str(item.incident_id)]
            incident["member_ids"].append(aid)
            incident["case_member_ids"].append(aid)
            checks.append(
                MemberCheck(
                    inflow_sequence=item.sequence,
                    alert_id=addition.alert_id,
                    field=FieldRef(
                        material_id=addition.material_id, path="/ocsf_json/process/pid"
                    ),
                    finding=("support", "counter", "unrelated")[len(checks)],
                    reason=uuid4().hex,
                )
            )

    # Only the explicit mapping distinguishes the new target from a same-title sibling.
    target_key = next(key for key, _, _ in QUESTIONS if key != "coverage")
    raw["questions"] = [
        {**raw["questions"][0], "id": key, "scope": raw["scope"]}
        for key in (uuid4().hex, target_key, "coverage")
    ]
    raw["captured_at"] = datetime.now(UTC)
    target = FrozenRun(Context.model_validate(raw))
    target.rows[: len(run.rows)] = deepcopy(run.rows)
    selection = QuestionSelection(
        source_run_id=run.run_id,
        source_context_artifact_id=run.artifact_id,
        source_question_id=q.question_key,
        target_question_id=target_key,
    )
    source = await resolve_source(run, run.state.case_id, selection)
    path, _ = question_at(target.context.questions, target_key)
    target.context = target.context.model_copy(
        update={
            "update_context": {
                "question_continuation": {**source, "target_question_path": path}
            }
        }
    )
    return LinkedRuns(run, target, checks)


async def test_recheck_keeps_origin_and_records_new_scope_without_reopening_old_writer(
    linked,
):
    before = linked.state.model_copy(deep=True)
    request = linked.request()
    change = await linked.submit(request)
    (q,) = linked.state.questions
    original = before.questions[0]
    assert q.question_id == original.question_id and q.origin == original.origin
    assert q.version == original.version + 1 and q.applicability == "current"
    assert (
        not q.pending_inflow_sequences
        and q.last_recheck_sequence == linked.state.sequence
    )
    assert q.current_answer.previous_sequence == original.previous_answer_sequences[-1]
    record = q.current_answer.recheck
    assert (record.run_id, record.context_artifact_id) == (
        request.run_id,
        request.context_artifact_id,
    )
    assert (
        record.target_question_id == request.target_question_id
        and record.target_question_path == "$.questions[1]"
    )
    assert record.scope == linked.target.context.scope
    assert record.scope_revision == before.inflows[-1].scope_revision
    assert q.checked_members == record.checks and len(q.checked_members) == 3
    for check in record.checks:
        assert (
            check.field.alert_id == check.alert_id and check.field.role == "observation"
        )
        assert check.field.revision == 1
    apply_change(before, MemoryChange.model_validate_json(change.model_dump_json()))
    assert before == linked.state
    await linked.reject(request, "memory_version_conflict")
    await linked.reject(
        answer(q, support=[linked.original.field()]), "memory_recheck_required"
    )
    await linked.submit(linked.request(checks=[]))
    assert linked.state.questions[0].checked_members == q.checked_members


async def test_complete_checks_can_leave_the_proposition_unresolved(linked):
    gaps = [uuid4().hex]
    await linked.submit(
        linked.request(verdict="unresolved", gaps=gaps, next_step=uuid4().hex)
    )
    (q,) = linked.state.questions
    assert not q.pending_inflow_sequences and q.pending_reasons == gaps
    assert q.current_answer.verdict == "unresolved"


@pytest.mark.parametrize(
    ("index", "side"), [(2, "support"), (2, "counter"), (0, "counter"), (1, "support")]
)
async def test_empty_revision_cannot_reclassify_previous_member_checks(
    linked, index, side
):
    await linked.submit(linked.request())
    field = linked.checks[index].field
    request = linked.request(
        checks=[],
        verdict="supported" if side == "support" else "refuted",
        support=[field] if side == "support" else [],
        counter=[field] if side == "counter" else [],
    )
    await linked.reject(request, "memory_recheck_finding")


async def test_automatic_window_recomputed_from_both_runs_can_expand(run):
    root = Path(__file__).resolve().parents[3]
    config = json.loads(
        (
            root / "deploy/local-investigation/analysis-aic-executors.example.json"
        ).read_text()
    )["case"]
    policy = CaseExecutionPolicy.from_config(
        {key: config[key] for key in ("query_window", "log_query")}
    )
    budget = limits(policy.max_rows_per_query)
    base = run.context.captured_at - timedelta(days=2)
    for item in run.context.alerts.values():
        item.alert.update(event_time=base.isoformat(), event_time_source="source")
    run.context = prepare(run.context, policy, budget)
    linked = await link_runs(run)
    target = linked.target.context
    later = target.alerts[str(linked.checks[-1].alert_id)]
    later.alert["event_time"] = (base + timedelta(days=1)).isoformat()
    # The copied old window is stale for these new event times.
    await linked.reject(linked.request(), "memory_recheck_scope")
    linked.target.context = prepare(target, policy, budget)
    assert linked.target.context.scope.window_end > run.context.scope.window_end
    await linked.submit(linked.request())
    assert not linked.state.questions[0].pending_inflow_sequences


async def test_explicit_window_must_stay_fixed(run):
    def set_window(context, end):
        scope = context.scope.model_copy(
            update={
                "window_start": run.context.captured_at - timedelta(days=2),
                "window_end": end,
            }
        )
        questions = [q.model_copy(update={"scope": scope}) for q in context.questions]
        return context.model_copy(update={"scope": scope, "questions": questions})

    end = run.context.captured_at
    run.context = set_window(run.context, end)
    linked = await link_runs(run)
    linked.target.context = set_window(linked.target.context, end - timedelta(hours=1))
    await linked.reject(linked.request(), "memory_recheck_scope")


@pytest.mark.parametrize("fault", ["batch", "member", "duplicate", "direction"])
async def test_required_member_checks_are_exact_and_directional(linked, fault):
    checks = linked.checks.copy()
    if fault == "batch":
        checks.pop()
    elif fault == "member":
        checks.pop(1)
    elif fault == "duplicate":
        checks.append(checks[0])
    else:
        checks[0] = checks[0].model_copy(update={"finding": "counter"})
    code = (
        "memory_recheck_finding" if fault == "direction" else "memory_recheck_coverage"
    )
    await linked.reject(linked.request(checks=checks), code)


@pytest.mark.parametrize("fault", ["missing_link", "source", "same_title", "coverage"])
async def test_only_explicit_business_question_mapping_is_eligible(linked, fault):
    context = linked.target.context
    link = context.update_context["question_continuation"]
    request = linked.request()
    if fault == "missing_link":
        context.update_context.clear()
    elif fault == "source":
        link["source_question_id"] = linked.original.context.questions[1].id
    elif fault == "same_title":
        request = linked.request(target_question_id=context.questions[0].id)
    else:
        link.update(
            target_question_id="coverage", target_question_path="$.questions[2]"
        )
        request = linked.request(target_question_id="coverage")
    code = (
        "memory_business_question_not_found"
        if fault == "coverage"
        else "memory_recheck_link"
    )
    await linked.reject(request, code)


@pytest.mark.parametrize(
    "fault", ["old_material", "added_material", "case_revision", "target_scope"]
)
async def test_cross_run_recheck_requires_same_material_versions_and_full_scope(
    linked, fault
):
    context = linked.target.context
    if fault == "case_revision":
        context.case["scope_revision"] -= 1
    elif fault == "target_scope":
        context.questions[1].scope.alert_ids.pop()
    else:
        aid = (
            linked.checks[0].alert_id
            if fault == "added_material"
            else linked.original.rows[0]["alert_id"]
        )
        context.alerts[str(aid)].material["revision"] += 1
    code = (
        "memory_recheck_material"
        if fault.endswith("material")
        else "memory_recheck_scope"
    )
    await linked.reject(linked.request(), code)


async def test_missing_original_in_both_runs_does_not_prove_material_continuity(linked):
    aid = str(linked.original.rows[1]["alert_id"])
    for snapshot in (linked.original, linked.target):
        item = snapshot.context.alerts[aid]
        snapshot.context.alerts[aid] = item.model_copy(
            update={
                "material": None,
                "alert": {**item.alert, "latest_material_id": None},
                "limitations": ["source_material_not_available"],
            }
        )
        del snapshot.context.citation_roles[f"$.alerts.{aid}.material"]
        del snapshot.rows[1]
    await linked.reject(linked.request(), "memory_recheck_material")


async def test_late_answer_cannot_clear_concurrent_arrival(linked):
    stale = linked.request()
    incoming = batch(linked.original, member())
    apply_change(linked.state, prepare_inflow(linked.state, incoming))
    await linked.reject(stale, "memory_version_conflict")
    assert incoming.sequence in linked.state.questions[0].pending_inflow_sequences


async def test_corrected_unrelated_field_reopens_its_batch_beside_newer_pending_work(
    linked,
):
    await linked.submit(linked.request())
    incoming = batch(linked.original, member())
    apply_change(linked.state, prepare_inflow(linked.state, incoming))
    checked = linked.checks[-1]
    await linked.submit(
        CorrectField(operation_key=uuid4(), field=checked.field, reason=uuid4().hex)
    )
    (q,) = linked.state.questions
    assert set(q.pending_inflow_sequences) == {
        checked.inflow_sequence,
        incoming.sequence,
    }
    assert q.current_answer is None and q.applicability == "needs_review"
    assert {c.alert_id for c in q.checked_members} == {
        c.alert_id for c in linked.checks[:2]
    }


async def test_history_with_one_check_removed_is_rejected_before_replay(linked):
    before = linked.state.model_copy(deep=True)
    change = await linked.submit(linked.request())
    raw = change.model_dump(mode="json")
    raw["payload"]["recheck"]["checks"].pop()
    replay = before.model_copy(deep=True)
    with pytest.raises(StoreError, match="memory_history_invalid"):
        apply_change(replay, MemoryChange.model_validate(raw))
    assert replay == before
