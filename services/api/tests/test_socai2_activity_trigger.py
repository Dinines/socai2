"""Direct checks of the activity scheduling contract, without models or a dispatcher."""
import sys
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from app.socai2.analysis_dispatch_store import (
    DispatchRepository,
    preparation_skip_reason,
)
from app.socai2.analysis_dispatch_types import Completion, Material, Outcome
from app.socai2.analysis_incident_executor import IncidentTaskPolicy
from app.socai2.investigation_activity import ActivityPolicy, build_activity_snapshot
from app.socai2.investigation_activity_trigger import (
    TriggerRecord,
    business_change,
    case_signals,
    decide_activity,
    evaluate_activity,
    incident_signals,
)


def test_incident_activity_selection():
    config = {"max_alerts_per_diagnosis": 1, "scan_batch_size": 1}
    assert IncidentTaskPolicy.from_config(config) == IncidentTaskPolicy(1, 1)
    for invalid in (None, {}, [], False):
        with pytest.raises(ValueError):
            IncidentTaskPolicy.from_config({**config, "activity": invalid})
    with pytest.raises(ValueError):
        IncidentTaskPolicy(True, 1)


def test_activity_policy_parsed_once():
    fields = {"version": "v1", "window_seconds": 60, "count_threshold": 5, "max_wait_seconds": 30,
              "group_paths": ["/ocsf_json/activity_id"], "scope_paths": ["/ocsf_json/class_uid"],
              "object_paths": ["/ocsf_json/device/uid"], "result_path": "/ocsf_json/status_id"}
    config = {"max_alerts_per_diagnosis": 1, "scan_batch_size": 1, "activity": fields}
    policy = IncidentTaskPolicy.from_config(config)
    assert isinstance(policy.activity, ActivityPolicy)
    assert policy.activity.max_wait_seconds == fields["max_wait_seconds"]
    for bad in ({"extra": True}, {"group_paths": []}, {"max_wait_seconds": 0}, {"version": ""}):
        with pytest.raises(ValueError):
            IncidentTaskPolicy.from_config({**config, "activity": {**fields, **bad}})


def test_accumulation_wait_is_not_sliding_even_while_another_task_is_pending():
    start = datetime.now(UTC)
    first = decide_activity("accumulated", now=start, max_wait_seconds=30)
    assert first.action == "wait"
    repeat = decide_activity("accumulated", now=start + timedelta(seconds=9),
                             max_wait_seconds=30, pending=first, blocked="task_pending")
    assert repeat.action == "skip"
    next_scan = decide_activity("accumulated", now=start + timedelta(seconds=29),
                                max_wait_seconds=60, pending=repeat)
    assert next_scan == first
    due = decide_activity("accumulated", now=start + timedelta(seconds=30), max_wait_seconds=60, pending=next_scan)
    assert due.action == "submit" and due.first_pending_at == start and due.deadline_at == first.deadline_at
    assert decide_activity("unchanged", now=start, max_wait_seconds=30).action == "skip"


def test_new_business_input_interrupts_accumulation_but_preserves_stop():
    now = datetime.now(UTC)
    pending = decide_activity("accumulated", now=now, max_wait_seconds=30)
    for change, reason in (("material", None), ("unchanged", "alert_feedback"),
                           ("accumulated", "incident_result"), ("accumulated", "human_feedback")):
        event = {"now": now, "max_wait_seconds": 30, "pending": pending, "business_reason": reason}
        assert decide_activity(change, **event).action == "submit"
        assert decide_activity(change, blocked="automatic_attempts_stopped", **event).action == "skip"


def test_recent_selection_eviction_is_not_a_withdrawal():
    old, kept, added = (str(uuid4()) for _ in range(3))

    def selected(*ids, triage=True, feedback=False):
        return incident_signals({"members": [
            {"alert_id": aid, "triage": {"confidence": 0} if triage else None,
             "feedback": {"score_state": None} if feedback else None}
            for aid in ids
        ]})

    before = selected(old, kept)
    after = selected(kept, added)
    assert business_change("incident", before, after) is None
    assert business_change("incident", before, selected(kept, triage=False)) == "triage"
    assert business_change("incident", before, selected(kept, feedback=True)) == "alert_feedback"
    assert business_change("incident", selected(kept, feedback=True), selected(kept)) == "alert_feedback"
    assert business_change("incident", selected(kept, triage=False), selected(kept)) == "triage"
    # A true removal is determined by the full-scope activity comparison.
    assert decide_activity("material", now=datetime.now(UTC), max_wait_seconds=30).action == "submit"


def test_case_only_admits_applicable_units_and_human_feedback():
    aid, iid, other = (str(uuid4()) for _ in range(3))
    view = {"alerts": {aid: {}}, "incidents": {}, "human_feedback": {}}
    unit = {"path": "$.members[0]", "kind": "finding", "value": {"state": "summarized"},
            "scope": {"alert_ids": [other]}}
    receiving = {iid: {"analysis_material": {
        "input_selection": {"selected_alert_ids": [aid, other]}, "units": [unit]}}}
    before = case_signals(view, receiving)
    view["alerts"][aid]["triage"] = {"confidence": 0}
    assert case_signals(view, receiving) == before
    row = {"member_ids": [aid], "conclusion_available": False, "content": [
        {"kind": "members", "value": []},
        {"kind": "members", "value": unit["value"], "scope": unit["scope"]},
    ]}
    view["incidents"][iid] = row
    assert business_change("case", before, case_signals(view, receiving)) is None
    row["content"][-1]["scope"]["alert_ids"] = [aid]
    changed = case_signals(view, receiving)
    assert business_change("case", before, changed) == "incident_result"
    row["input_digest"] = str(uuid4())
    row["member_ids"].append(other)
    assert case_signals(view, receiving) == changed
    assert case_signals(view, {}) == before
    unit["value"]["state"] = "not_reviewed"
    assert case_signals(view, receiving) == before
    assert business_change("case", changed, case_signals(view, receiving)) is None
    row["content"].pop()
    assert case_signals(view, receiving) == before
    view["human_feedback"][other] = {"source_refs": []}
    assert business_change("case", changed, case_signals(view, receiving)) == "human_feedback"


def test_whole_incident_requires_analyzed_overlap_even_when_selected():
    iid, aid, other, run, artifact, fingerprint = (str(uuid4()) for _ in range(6))
    selection = {"selected_alert_ids": [aid, other]}
    unit = {"path": "$.diagnosis.conclusion", "kind": "incident", "scope": {"alert_ids": [aid, other]},
            "value": {"confidence": 0}}
    result = {"kind": "diagnosis.conclusion", "scope": unit["scope"], "value": unit["value"]}
    row = {"member_ids": [aid, other], "content": [result], "conclusion_available": True}
    view = {"alerts": {aid: {}}, "incidents": {iid: row}, "human_feedback": {}}
    ref = {"source_run_id": run, "input_artifact_id": artifact, "source_fingerprint": fingerprint}
    directory = {"expected_ids": [aid, other], "analyzed_ids": [other], "not_reviewed_ids": [aid], "missing_ids": []}
    scope = {**ref, "input_selection": selection, "case_covered_alert_ids": [],
             "analysis_coverage": {"state": "partial", "covered_alert_ids": [other]}}
    item = {
        "diagnosis_usable": True, "diagnosis_scope": scope,
        "diagnosis": {**ref, "incident_id": iid, "diagnosis": {"delivery_assessment": {
            "member_coverage": directory, "review_items": {"unresolved_member_ids": []}}}},
        "analysis_material": {
            "input_selection": selection, "units": [unit], "input": {"id": artifact, "sha256": fingerprint},
            "source_run_id": run, "incident_id": iid, "receipt": {"use": {"conclusion_available": True}},
        },
    }
    outside = case_signals(view, {iid: item})
    assert not outside["incidents"]
    directory.update(analyzed_ids=[aid], not_reviewed_ids=[other])
    scope["analysis_coverage"]["covered_alert_ids"] = [aid]
    scope["case_covered_alert_ids"] = [aid]
    inside = case_signals(view, {iid: item})
    assert business_change("case", outside, inside) == "incident_result"
    item["analysis_material"]["receipt"]["use"]["conclusion_available"] = False
    assert business_change("case", inside, case_signals(view, {iid: item})) is None


def test_decision_roundtrip_is_independent_of_input_digest():
    now = datetime.now(UTC)
    record = TriggerRecord(
        subject_type="case", subject_id=uuid4(), phase="scan", observed_at=now,
        activity_id=uuid4(), fingerprint=uuid4().hex, basis_attempt_id=uuid4(), input_digest=uuid4().hex,
        signals={}, change="accumulated", reasons=[], decision=decide_activity(
            "accumulated", now=now, max_wait_seconds=30),
    )
    restored = TriggerRecord.model_validate_json(record.model_dump_json())
    assert restored == record
    assert restored.decision.deadline_at == now + timedelta(seconds=30)


async def test_execution_gate_does_not_lose_a_new_activity_behind_the_old_digest():
    material = Material(uuid4().hex, None)
    store = SimpleNamespace(one=AsyncMock(return_value={"input_digest": material.digest}), where=lambda *args: ())
    state = {"last_completed_attempt_id": uuid4()}
    assert await preparation_skip_reason(store, state, material) == "no_changes"
    now = datetime.now(UTC)
    for change, blocked, expected in (
        ("material", None, None),
        ("unchanged", None, "no_changes"),
        ("accumulated", None, "no_changes"),
        ("material", "automatic_attempts_stopped", "automatic_attempts_stopped"),
    ):
        decision = decide_activity(change, now=now, max_wait_seconds=30, blocked=blocked)
        record = SimpleNamespace(decision=decision)
        assert await preparation_skip_reason(store, state, material, activity_record=record) == expected
    assert store.one.await_count == 1


@pytest.mark.parametrize("subject", ["incident", "case"])
async def test_completion_without_binding_does_not_require_optional_modules(subject, monkeypatch):
    monkeypatch.setitem(sys.modules, "app.socai2.investigation_activity_trigger_store", None)
    now, task = datetime.now(UTC), {"id": uuid4()}
    attempt = {"id": uuid4(), "task_id": task["id"], "run_id": uuid4(), "started_at": now,
               "subject_type": subject, "local_state": "running"}
    store = SimpleNamespace(
        attempt=AsyncMock(return_value=attempt), task=AsyncMock(return_value=task), finish_attempt=AsyncMock(),
        where=lambda table, *conditions: conditions,
        one=AsyncMock(return_value={"state": "completed", "activity_bound": False}),
    )

    @asynccontextmanager
    async def transaction(tenant):
        yield store

    repo = DispatchRepository(SimpleNamespace(transaction=transaction), uuid4())
    assert await repo.finish(Completion(task, attempt["id"], now, Outcome("completed"))) == task
    store.finish_attempt.assert_awaited_once()


def _activity_inputs(subject, *, threshold):
    tenant, sid = uuid4(), uuid4()
    now = datetime.now(UTC)
    policy = ActivityPolicy(
        version="v1", window_seconds=60, count_threshold=threshold, max_wait_seconds=30,
        group_paths=["/ocsf_json/activity_id"], scope_paths=["/ocsf_json/class_uid"],
        object_paths=["/ocsf_json/device/uid"], result_path="/ocsf_json/status_id",
    )

    def row():
        return {
            "alert_id": uuid4(), "material_id": uuid4(), "revision": 1, "material_state": "complete",
            "sha256": uuid4().hex, "source_namespace": source, "event_time_source": "source",
            "event_time": now, "triage": None, "feedback": None, "detection": {},
            "ocsf_json": {"activity_id": 1, "class_uid": 1, "device": {"uid": str(uuid4())}, "status_id": 1},
        }

    def signals(rows):
        if subject == "case":
            return case_signals({"alerts": {}, "incidents": {}, "human_feedback": {}}, {})
        return incident_signals({"members": [{"alert_id": str(rows[-1]["alert_id"]), "triage": None, "feedback": None}]})

    source = "lyc" + uuid4().hex
    rows = [row(), row()]
    previous = build_activity_snapshot(tenant, subject, sid, policy, rows)
    basis = TriggerRecord(
        subject_type=subject, subject_id=sid, phase="freeze", observed_at=now,
        activity_id=uuid4(), fingerprint=previous["fingerprint"], basis_attempt_id=None, input_digest=uuid4().hex,
        task_id=uuid4(), attempt_id=uuid4(), run_id=uuid4(), signals=signals(rows), change="material", reasons=[],
        decision=decide_activity("material", now=now, max_wait_seconds=30),
    )

    def snapshot():
        return build_activity_snapshot(tenant, subject, sid, policy, rows)

    return rows, row, signals, snapshot, previous, basis


@pytest.mark.parametrize("subject", ["incident", "case"])
def test_full_scope_change_outside_selection_with_identical_business_digest(subject):
    rows, row, signals, snapshot, previous, basis = _activity_inputs(subject, threshold=3)

    def evaluate():
        return evaluate_activity(snapshot(), signals(rows), previous=previous, basis=basis, last=None,
                                 now=basis.observed_at)

    assert evaluate()[1].action == "skip"
    rows[0]["revision"] += 1
    assert evaluate()[1].action == "submit"
    rows[0]["revision"] -= 1
    rows.append(row())
    assert "count_threshold" in evaluate()[0]["reasons"]
    rows.pop()
    rows.pop(0)
    assert evaluate()[1].action == "submit"


def test_wait_preserves_oldest_outstanding_version_and_drops_removed_ones():
    rows, row, signals, snapshot, previous, basis = _activity_inputs("case", threshold=8)
    now = basis.observed_at

    def scan(seconds, last):
        change, decision, pending = evaluate_activity(
            snapshot(), signals(rows), previous=previous, basis=basis, last=last,
            now=now + timedelta(seconds=seconds),
        )
        return basis.model_copy(update={
            "phase": "scan", "change": change["kind"], "decision": decision, "pending_members": pending,
        })

    rows.append(row())
    first = scan(0, None)
    rows.append(row())
    second = scan(1, first)
    assert second.decision.deadline_at == first.decision.deadline_at
    rows[-2].update(material_id=uuid4(), revision=2)
    revised = scan(2, second)
    assert revised.decision.first_pending_at == now + timedelta(seconds=1)
    assert revised.pending_members[str(rows[-2]["alert_id"])].first_pending_at == now + timedelta(seconds=2)
    del rows[-2:]
    cleared = scan(3, revised)
    assert not cleared.pending_members and cleared.decision.first_pending_at is None


@pytest.mark.parametrize("subject", ["incident", "case"])
def test_preparation_timer_survives_scans_and_only_unprocessed_members_survive_completion(subject):
    rows, row, signals, snapshot, previous, basis = _activity_inputs(subject, threshold=5)
    now = basis.observed_at
    rows.append(row())
    frozen = snapshot()
    _, waiting, timers = evaluate_activity(
        frozen, signals(rows), previous=previous, basis=basis, last=None, now=now,
    )
    assert waiting.action == "wait"
    prepared = basis.model_copy(update={"phase": "prepare", "pending_members": timers, "decision": waiting})
    _, checked, timers = evaluate_activity(
        frozen, signals(rows), previous=previous, basis=basis, last=prepared, now=now + timedelta(seconds=10),
    )
    assert checked == waiting

    completed = basis.model_copy(update={
        "attempt_id": uuid4(), "fingerprint": frozen["fingerprint"], "signals": signals(rows),
    })
    rows.append(row())
    current = snapshot()
    arrived = now + timedelta(seconds=35)
    _, busy, timers = evaluate_activity(
        current, signals(rows), previous=previous, basis=basis, last=prepared, now=arrived, blocked="task_pending",
    )
    assert len(timers) == 2 and busy.reason == "task_pending"
    scan = basis.model_copy(update={"phase": "scan", "pending_members": timers, "decision": busy})
    _, remaining, timers = evaluate_activity(
        current, signals(rows), previous=frozen, basis=completed, last=scan, now=arrived + timedelta(seconds=20),
    )
    assert set(timers) == {str(rows[-1]["alert_id"])}
    assert remaining.action == "wait" and remaining.first_pending_at == arrived
    assert remaining.deadline_at == arrived + timedelta(seconds=30)
    _, due, _ = evaluate_activity(
        current, signals(rows), previous=frozen, basis=completed, last=scan, now=remaining.deadline_at,
    )
    assert due.reason == "activity_due"
