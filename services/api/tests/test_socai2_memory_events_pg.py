"""Upgrade snapshots with their original bytes, identities and activity receipts."""

import asyncio
from uuid import uuid4, uuid5

import pytest
import test_socai2_manual_questions_pg as manual
from app.socai2.baseline_store import StoreError, digest
from app.socai2.case_contracts import CaseCreate
from app.socai2.investigation_memory import apply_change, prepare_change
from app.socai2.investigation_memory_contracts import (
    AssignQuestion,
    CaseMemory,
    MemoryReceipt,
    OpenHumanQuestion,
)
from app.socai2.investigation_memory_store import ACTION, SCHEMA, migrate_tenant_memory
from sqlalchemy import text

manual_case, memory, pytestmark, register = manual.manual_case, manual.memory, manual.pytestmark, manual.register


async def legacy(store, cid, actor, *, fault=None):
    state = CaseMemory(case_id=cid)
    first = OpenHumanQuestion(
        operation_key=uuid4(), proposition=uuid4().hex, assignee_id=actor.user_id
    )
    snapshots = []
    for number in range(1, 12):
        if number == 2 and fault == "unassigned":
            break
        command = (
            first
            if number == 1
            else AssignQuestion(
                question_id=state.questions[0].question_id,
                expected_assignment_version=number - 2,
                assignee_id=actor.user_id if number % 2 == 0 else None,
                operation_key=(
                    uuid5(first.operation_key, "war-room-first-assignment")
                    if number == 2
                    else uuid4()
                ),
            )
        )
        now = await store.now()
        change = await prepare_change(store, state, command, actor.user_id, now)
        apply_change(state, change)
        snapshots.append(state.model_dump(mode="json"))
        if number == 3 and fault == "missing":
            continue
        if number == 3 and fault == "affected":
            change.affected_question_ids[:] = [uuid4()]
        if number == 3 and fault == "cross":
            change = change.model_copy(update={"case_id": uuid4()})
        artifact = uuid5(cid, f"{SCHEMA}:{command.operation_key}")
        await store.save_input_artifact(
            cid,
            None,
            artifact,
            change.model_dump(mode="json"),
            kind="source_snapshot",
            schema=SCHEMA,
            captured_at=now,
            refs=[],
            actor_id=actor.user_id,
        )
        outcome = MemoryReceipt(
            artifact_id=artifact,
            sequence=number,
            affected_question_ids=change.affected_question_ids,
        )
        intent = digest(
            {
                "case_id": str(cid),
                "actor_id": str(actor.user_id),
                "command": type(command).__name__,
                "input": command.model_dump(mode="json"),
            }
        )
        await store.event(
            cid,
            command.operation_key,
            actor.snapshot(),
            ACTION,
            {"request_hash": intent, "outcome": outcome.model_dump(mode="json")},
            [],
        )
    return snapshots


async def test_upgrade_and_replay(manual_case):
    flow, _, _ = manual_case
    bad = []
    faults = {"missing": 3, "affected": 3, "cross": 3, "unassigned": 2}
    for _ in faults:
        created = await flow.service.create_case(
            flow.tenant,
            CaseCreate(
                operation_key=uuid4(),
                title=uuid4().hex,
                alert_ids=list(flow.members)[:1],
            ),
            actor=flow.actor,
        )
        bad.append(created.primary_case_id)
    async with flow.service.transaction(flow.tenant) as store:
        expected = await legacy(store, flow.cid, flow.actor)
        for cid, fault in zip(bad, faults, strict=True):
            await legacy(store, cid, flow.actor, fault=fault)
    with pytest.raises(StoreError, match="memory_migration_required"):
        await memory(flow)
    async with flow.service.transaction(flow.tenant) as store:
        report = await migrate_tenant_memory(store)
        assert report[flow.cid] == {"state": "migrated", "sequence": 11}
        assert all(
            report[cid]["state"] == "rejected" and report[cid]["sequence"] == position
            for cid, position in zip(bad, faults.values(), strict=True)
        )
    for index, snapshot in enumerate(expected, 1):
        assert (await memory(flow, index)).model_dump(mode="json") == snapshot
    async with flow.service.transaction(flow.tenant) as store:
        assert (await migrate_tenant_memory(store))[flow.cid]["state"] == "verified"
        assert (
            await store.db.execute(
                text("""
            SELECT count(*) FROM socai2.memory_events WHERE tenant_id=:tenant
        """),
                {"tenant": flow.tenant},
            )
        ).scalar_one() == 11
    for cid in bad:
        with pytest.raises(StoreError, match="memory_migration_required"):
            await flow.read.read_investigation_memory(flow.tenant, cid)


async def test_assignment_race(manual_case):
    flow, other, _ = manual_case
    opened, _ = await register(
        flow, OpenHumanQuestion(operation_key=uuid4(), proposition=uuid4().hex)
    )

    async def submit(user):
        return await flow.service.write_investigation_memory(
            flow.tenant,
            flow.cid,
            AssignQuestion(
                operation_key=uuid4(),
                question_id=opened.affected_question_ids[0],
                expected_assignment_version=1,
                assignee_id=user,
            ),
            actor=flow.actor,
        )

    outcomes = await asyncio.gather(submit(None), submit(other), return_exceptions=True)
    assert sum(isinstance(item, MemoryReceipt) for item in outcomes) == 1
    assert [item.code for item in outcomes if isinstance(item, StoreError)] == [
        "memory_assignment_conflict"
    ]
    state = await memory(flow)
    assert state.sequence == 3 and state.questions[0].version == 1
