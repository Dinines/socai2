"""Manual upgrade intent at the Case allocation boundary. No database or model."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, Mock
from uuid import uuid4, uuid5

import pytest
from app.socai2 import case_relations
from app.socai2.baseline_contracts import Actor
from app.socai2.baseline_store import BaselineStore, StoreError, digest, encoded
from app.socai2.case_allocation_contracts import CaseAllocationReceipt
from app.socai2.case_contracts import CaseCreate
from app.socai2.case_opening_goal import (
    SCHEMA,
    CaseCreateWithGoal,
    OpeningGoal,
    OpeningRecord,
    read_opening,
)
from pydantic import ValidationError
from sqlalchemy.exc import MultipleResultsFound


@pytest.fixture
def command():
    return CaseCreateWithGoal(
        operation_key=uuid4(),
        title="变更窗口内的访问核查",
        incident_ids=[uuid4()],
        opening_goal=OpeningGoal(
            question_key="authorization",
            proposition="本次访问在批准的变更范围内。",
            next_step="  对照变更单核对授权对象和时段。\n",
        ),
    )


def test_explicit_business_goal_and_unchanged_public_contract(command):
    fields = command.model_dump()
    with pytest.raises(ValidationError):
        CaseCreate.model_validate(fields)
    for change in (
        {"incident_ids": [uuid4(), uuid4()]},
        {"alert_ids": [uuid4()]},
        {"incident_ids": [], "alert_ids": [uuid4()]},
        {"actor_id": uuid4()},
        {"opening_goal": None},
    ):
        with pytest.raises(ValidationError):
            CaseCreateWithGoal.model_validate({**fields, **change})
    goal = fields.pop("opening_goal")
    with pytest.raises(ValidationError):
        CaseCreateWithGoal.model_validate(fields)
    for key in goal:
        with pytest.raises(ValidationError):
            OpeningGoal.model_validate({k: v for k, v in goal.items() if k != key})
    for change in (
        {"question_key": "coverage"},
        {"proposition": "  "},
        {"next_step": "\n\t"},
    ):
        with pytest.raises(ValidationError):
            OpeningGoal.model_validate({**goal, **change})


@pytest.fixture
def allocation(command, monkeypatch):
    store = BaselineStore(AsyncMock(), uuid4())
    actor = Actor(user_id=uuid4(), name="陈静")
    cid = uuid5(store.tenant_id, "socai2.case.create:" + str(command.operation_key))
    iid = command.incident_ids[0]
    aid = uuid4()
    receipt = CaseAllocationReceipt(
        operation_key=command.operation_key,
        requested_case_id=None,
        primary_case_id=cid,
        continuation_root_case_id=cid,
        receiving_case_id=cid,
        changed=True,
        allocations=[
            {
                "case_id": cid,
                "scope_revision": 1,
                "created": True,
                "changed": True,
                "previous_case_id": None,
                "added_alert_ids": [aid],
                "existing_alert_ids": [],
                "linked_incident_ids": [iid],
                "initial_task": {"task_id": uuid4(), "subject_id": cid},
            }
        ],
        incident_receivers=[{"incident_id": iid, "active_case_id": cid}],
        excluded_alert_ids=[],
    )
    store.db.execute.return_value = Mock()
    store.db.execute.return_value.scalar_one_or_none.return_value = cid
    store.case = AsyncMock()
    store.now = AsyncMock(return_value=datetime.now(UTC))
    store.event = AsyncMock()
    store.one = AsyncMock()
    allocator = Mock(
        allocate=AsyncMock(return_value=cid), receipt=AsyncMock(return_value=receipt)
    )
    monkeypatch.setattr(case_relations, "Allocator", Mock(return_value=allocator))
    monkeypatch.setattr(
        case_relations, "incident_selection", AsyncMock(return_value={iid: {aid}})
    )
    return store, actor, receipt


async def create(store, request, actor):
    return await case_relations.create(
        store, request, actor, Mock(source_page_size=1), None
    )


def snapshot(store):
    # Inspect the values written by the real BaselineStore.save_input_artifact.
    values = store.db.execute.await_args.args[0].compile().params
    return dict(values, blob_ref=None)


async def test_create_read_replay_and_changed_intent(command, allocation):
    store, actor, receipt = allocation
    cid = receipt.primary_case_id
    assert await create(store, command, actor) == receipt
    row = snapshot(store)
    store.one.side_effect = [row, {"id": cid}]
    assert await read_opening(store, cid) == OpeningRecord(
        goal_id=uuid5(cid, SCHEMA),
        case_id=cid,
        incident_id=command.incident_ids[0],
        operation_key=command.operation_key,
        actor_id=actor.user_id,
        scope="whole_case",
        source="manual_upgrade",
        opening_goal=command.opening_goal,
    )
    assert row["id"] not in (cid, command.operation_key)
    store.db.execute.return_value.scalar_one_or_none.return_value = None
    store.receipt = AsyncMock(return_value=store.event.await_args.args[4])
    assert await create(store, command, actor) == receipt
    changed = command.opening_goal.model_copy(update={"question_key": "impact"})
    with pytest.raises(StoreError, match="operation_key_conflict"):
        await create(store, command.model_copy(update={"opening_goal": changed}), actor)
    store.event.assert_awaited_once()
    assert store.db.execute.await_count == 4  # Three create attempts, one snapshot.


async def test_legacy_request_hash_and_absent_goal(command, allocation):
    store, actor, receipt = allocation
    legacy = CaseCreate.model_validate(command.model_dump(exclude={"opening_goal"}))
    assert await create(store, legacy, actor) == receipt
    assert store.event.await_args.args[4]["request_hash"] == digest(
        {"actor": str(actor.user_id), "request": legacy.model_dump(mode="json")}
    )
    store.db.execute.assert_awaited_once()
    store.one.return_value = None
    assert await read_opening(store, receipt.primary_case_id) is None


@pytest.mark.parametrize("split", [True, False])
async def test_reject_split_or_wrong_receiver_before_persisting(
    command, allocation, split
):
    store, actor, receipt = allocation
    if split:
        receipt.allocations.append(
            receipt.allocations[0].model_copy(update={"case_id": uuid4()})
        )
    else:
        receipt.incident_receivers[0] = receipt.incident_receivers[0].model_copy(
            update={"active_case_id": uuid4()}
        )
    with pytest.raises(StoreError, match="case_opening_goal_scope_mismatch"):
        await create(store, command, actor)
    store.db.execute.assert_awaited_once()
    store.event.assert_not_awaited()


async def test_refuse_damaged_duplicate_or_unbound_snapshot(command, allocation):
    store, actor, receipt = allocation
    await create(store, command, actor)
    row = snapshot(store)
    cid = receipt.primary_case_id
    for change in (
        {"id": uuid4()},
        {"case_id": uuid4()},
        {"tenant_id": uuid4()},
        {"created_by": uuid4()},
        {"run_id": uuid4()},
        {"step_id": uuid4()},
        {"material_state": "truncated"},
        {"kind": "input_snapshot"},
        {"schema_version": "activity.v1"},
        {"sha256": digest({})},
        {"size_bytes": row["size_bytes"] + 1},
    ):
        store.one.return_value = {**row, **change}
        with pytest.raises(StoreError, match="case_opening_goal_invalid"):
            await read_opening(store, cid)
    for field in ("case_id", "goal_id", "operation_key", "actor_id", "scope", "source"):
        content = {**row["content_json"], field: str(uuid4())}
        store.one.return_value = dict(
            row,
            content_json=content,
            sha256=digest(content),
            size_bytes=len(encoded(content)),
        )
        with pytest.raises(StoreError, match="case_opening_goal_invalid"):
            await read_opening(store, cid)
    store.one.side_effect = [row, None, MultipleResultsFound()]
    for _ in range(2):
        with pytest.raises(StoreError, match="case_opening_goal_invalid"):
            await read_opening(store, cid)
