"""An existing task and Run resolve to original questions without dispatch."""

from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4, uuid5

import pytest
import test_socai2_investigation_continuations as continuations
from app.socai2 import investigation_memory_store as memory
from app.socai2 import investigation_opening as opening
from app.socai2 import investigation_task_memory as tasks
from app.socai2.baseline_context import reference
from app.socai2.baseline_contracts import Actor
from app.socai2.baseline_store import BaselineStore, StoreError, digest, encoded
from app.socai2.case_opening_goal import SCHEMA as OPENING_SCHEMA
from app.socai2.case_question_continuation import (
    QuestionSelection,
    question_at,
    resolve_source,
)
from app.socai2.case_service import CaseService
from app.socai2.case_update_scanner import AutomaticCaseActor
from sqlalchemy.dialects import postgresql
from test_socai2_investigation_memory import FrozenRun, answer
from test_socai2_investigation_opening import goal as goal  # noqa: PLC0414
from test_socai2_investigation_recheck import LinkedRuns
from test_socai2_investigation_replacement import next_round

profile, frozen, run = continuations.profile, continuations.frozen, continuations.run
linked, incoming = continuations.linked, continuations.incoming


@pytest.fixture
def bind(monkeypatch):
    # Load the readers before the store double. Otherwise a lazy import in
    # the selector can bind the patched read_memory in later execution tests.
    from app.socai2 import investigation_answers, investigation_context  # noqa: F401

    def attach(runs, *, registration=None, task_id=None):
        target, state = runs.target, runs.state
        case_id, tenant = state.case_id, uuid4()
        actor = Actor(user_id=uuid4(), name=uuid4().hex)
        task_id = task_id or uuid4()
        revision = target.context.case["scope_revision"]
        manifest, policy = uuid4(), uuid4()
        snapshot = {
            "schema_version": "socai2.runtime-policy.v1",
            "policy_id": uuid4().hex,
        }
        link = (target.context.update_context or {}).get("question_continuation")
        row = {
            "task_state": "completed",
            "local_state": "ended",
            "outcome": "completed",
            "run_state": "completed",
            "attempt_id": uuid4(),
            "manifest_id": manifest,
            "input_artifact_id": manifest,
            "policy_artifact_id": policy,
            "scope_revision": revision,
            "limits": {"policy_version": snapshot["policy_id"]},
            "refs": [
                reference("artifact", key, "execution_receipt")
                for key in (target.artifact_id, policy)
            ],
            "source": "user" if link else "periodic",
            "intent": "rerun" if link else "check",
            "request_payload": {
                "question_continuation": {
                    k: link[k] for k in QuestionSelection.model_fields
                }
            }
            if link
            else {},
        }
        policy_row = {
            "content_json": snapshot,
            "sha256": digest(snapshot),
            "size_bytes": len(encoded(snapshot)),
        }
        pointers = [(item["alert_id"], item["id"]) for item in target.rows]
        service = CaseService(None)
        store = BaselineStore(SimpleNamespace(), tenant)
        store.read_context_record = runs.read_context_record
        store.case = AsyncMock(
            return_value={"handling_status": "open", "scope_revision": revision}
        )
        store.members = AsyncMock(return_value=set(target.context.scope.alert_ids))
        store.receipt = AsyncMock(
            return_value=registration[1] if registration else None
        )
        monkeypatch.setattr(
            tasks,
            "read_opening",
            AsyncMock(return_value=registration[0] if registration else None),
        )
        monkeypatch.setattr(memory, "read_memory", AsyncMock(return_value=state))

        async def execute(statement):
            compiled = statement.compile(dialect=postgresql.dialect())
            assert (
                statement.is_select
                and "FOR UPDATE" not in str(compiled)
                and "FOR SHARE" not in str(compiled)
            )
            params = compiled.params.values()
            assert tenant in params
            columns = statement.selected_columns.keys()
            if "attempt_id" in columns:
                assert all(key in params for key in (case_id, task_id, target.run_id))
                value = row
            elif "sha256" in columns:
                assert all(key in params for key in (case_id, target.run_id, policy))
                value = policy_row
            elif "latest_material_id" in columns:
                return SimpleNamespace(all=lambda: pointers)
            else:
                assert "users" in str(compiled)
                value = {"id": actor.user_id} if actor.user_id in params else None
            return SimpleNamespace(
                mappings=lambda: SimpleNamespace(one_or_none=lambda: value)
            )

        store.db.execute = execute
        reads = []

        @asynccontextmanager
        async def transaction(tenant_id, *, readonly=False):
            assert tenant_id == tenant and readonly
            reads.append(tenant_id)
            yield store

        service.transaction = transaction
        service.run_investigation_memory = service.write_investigation_memory = (
            AsyncMock(side_effect=AssertionError)
        )

        async def preview(caller=actor):
            before = len(reads)
            result = await service.preview_investigation_task_memory(
                tenant, case_id, task_id, target.run_id, actor=caller
            )
            assert len(reads) == before + 1
            store.case.assert_awaited_with(case_id, lock=False)
            return result

        return SimpleNamespace(
            preview=preview,
            row=row,
            policy=policy_row,
            pointers=pointers,
            task_id=task_id,
        )

    return attach


@pytest.fixture
async def opened(run, goal, monkeypatch):
    run.context.case["scope_revision"] = 1
    run.context.questions[0] = run.context.questions[0].model_copy(
        update={"id": goal.opening_goal.question_key}
    )
    record = goal.model_copy(
        update={
            "case_id": run.state.case_id,
            "goal_id": uuid5(run.state.case_id, OPENING_SCHEMA),
            "actor_id": run.actor_id,
            "incident_id": next(iter(run.context.incidents)),
        }
    )
    command = opening._command(record, run.run_id, run.artifact_id)
    change = await run.submit(command)
    monkeypatch.setattr(
        opening, "read_memory", AsyncMock(return_value=run.state.model_copy(deep=True))
    )
    prior = {
        "outcome": {
            "sequence": change.payload.sequence,
            "affected_question_ids": [change.payload.question_id],
            "artifact_id": uuid5(record.case_id, f"{memory.SCHEMA}:{record.goal_id}"),
        },
        "request_hash": digest(
            {
                "case_id": str(record.case_id),
                "actor_id": str(record.actor_id),
                "command": type(command).__name__,
                "input": command.model_dump(mode="json"),
            }
        ),
    }
    return record, prior


async def explicit(original, target, index=0):
    origin = original.state.questions[index].origin
    key = target.context.questions[0].id
    selection = QuestionSelection(
        source_run_id=origin.run_id,
        source_context_artifact_id=origin.context_artifact_id,
        source_question_id=origin.question_key,
        target_question_id=key,
    )
    link = await resolve_source(original, original.state.case_id, selection)
    link["target_question_path"] = question_at(target.context.questions, key)[0]
    target.context = target.context.model_copy(
        update={"update_context": {"question_continuation": link}}
    )


async def test_ordinary_case_has_no_implicit_question(run, bind):
    run.context.case["scope_revision"] = 1
    result = await bind(LinkedRuns(run, run, [])).preview()
    assert (
        result.selection == "none" and result.reason == "memory_continuation_not_found"
    )
    assert (
        result.sequence == 0 and not result.questions and not result.blocked_questions
    )


async def test_opening_is_read_only_and_a_later_attempt_keeps_the_failed_origin(
    run, opened, bind
):
    first = bind(LinkedRuns(run, run, []), registration=opened)
    first.row.update(source="case_create", intent="initial")
    before = run.state.model_copy(deep=True)
    result = await first.preview()
    assert result.selection == "opening" and result.sequence == before.sequence
    assert result.attempt_id == first.row["attempt_id"]
    assert result.input_artifact_id == first.row["manifest_id"]
    assert result.policy_artifact_id == first.row["policy_artifact_id"]
    assert result.context_artifact_id == run.artifact_id
    assert result.questions[0].question_id == before.questions[0].question_id
    assert await first.preview() == result and run.state == before

    first.row.update(outcome="failed", run_state="failed")
    with pytest.raises(StoreError, match="analysis_run_outcome_mismatch"):
        await first.preview()
    retry = FrozenRun(run.context.model_copy(deep=True))
    later = bind(LinkedRuns(run, retry, []), registration=opened, task_id=first.task_id)
    later.row.update(source="case_create", intent="initial")
    skipped = await later.preview()
    assert skipped.selection == "none" and skipped.reason == "memory_opening_other_run"
    assert not skipped.questions and run.state == before

    target = FrozenRun(run.context.model_copy(deep=True))
    await explicit(run, target)
    rerun = bind(LinkedRuns(run, target, []), registration=opened)
    resumed = await rerun.preview()
    assert resumed.selection == "explicit" and resumed.questions == result.questions
    assert resumed.run_id == target.run_id and run.state == before
    await run.submit(answer(run.state.questions[0], support=[run.field()]))
    done = await rerun.preview()
    assert done.sequence == run.state.sequence and not done.questions
    assert done.reason == "memory_recheck_not_needed"


async def test_periodic_selection_skips_reviewed_questions_without_hiding_blocked_ones(
    incoming, bind
):
    await incoming.submit(incoming.original.question(2))
    first, missing = incoming.state.questions
    await continuations.freeze(incoming)
    task = bind(incoming)
    result = await task.preview()
    assert result.selection == "pending" and result.reason is None
    (item,) = result.questions
    assert item.question_id == first.question_id and item.version == first.version
    assert item.pending_inflow_sequences == first.pending_inflow_sequences
    assert result.blocked_questions[0].question_id == missing.question_id
    await incoming.submit(incoming.request())
    after = await task.preview()
    assert after.sequence > result.sequence and not after.questions
    assert after.reason == "memory_continuation_blocked"
    assert after.blocked_questions == result.blocked_questions


async def test_explicit_mixed_changes_cannot_borrow_a_siblings_revision(incoming, bind):
    original = incoming.original
    sibling = original.context.questions[0].model_copy(
        update={"id": incoming.target.context.questions[0].id}
    )
    original.context.questions.append(sibling)
    await incoming.submit(original.question(-1))
    (prior,) = incoming.state.questions[0].paused_fields
    runs = await next_round(original, incoming.target, prior)
    first, second = runs.state.questions
    result = await bind(runs).preview()
    (selected,) = result.questions
    assert selected.question_id == first.question_id
    assert selected.pending_inflow_sequences == first.pending_inflow_sequences
    assert selected.pending_revision_sequences == first.pending_revision_sequences
    await explicit(original, runs.target, 1)
    blocked = await bind(runs).preview()
    assert not blocked.questions
    assert blocked.blocked_questions[0].question_id == second.question_id
    assert blocked.blocked_questions[0].reason == "memory_recheck_material"


async def test_preview_requires_a_trusted_actor_and_the_bound_snapshot(linked, bind):
    task = bind(linked)
    for actor in (AutomaticCaseActor(), Actor(user_id=uuid4(), name=uuid4().hex)):
        with pytest.raises(StoreError, match="case_actor_not_in_tenant"):
            await task.preview(actor)
    for field, value, reason in [
        ("input_artifact_id", uuid4(), "analysis_attempt_subject_mismatch"),
        ("local_state", "running", "analysis_run_outcome_mismatch"),
        ("refs", [], "frozen_c1_context_invalid"),
        ("scope_revision", task.row["scope_revision"] + 1, "memory_context_changed"),
        ("source", "periodic", "memory_recheck_link"),
    ]:
        original = task.row[field]
        task.row[field] = value
        with pytest.raises(StoreError, match=reason):
            await task.preview()
        task.row[field] = original
    task.pointers.pop()
    with pytest.raises(StoreError, match="memory_material_changed"):
        await task.preview()
    task.policy["sha256"] = digest({})
    with pytest.raises(StoreError, match="frozen_c1_context_invalid"):
        await task.preview()
