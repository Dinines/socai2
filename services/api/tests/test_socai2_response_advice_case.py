"""Case response advice follows the adopted decision and each original evidence scope."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from app.socai2.baseline_store import BaselineStore, StoreError
from app.socai2.response_advice import (
    AdviceAnswer,
    AdviceChoice,
    AdviceSource,
    assemble,
)
from app.socai2.response_advice_case import project_case
from app.socai2.response_advice_generation import messages
from app.socai2.response_advice_operations import bind_operations
from app.socai2.response_advice_sources import ResolvedSource
from sqlalchemy.dialects.postgresql import dialect


@pytest.fixture
def case(monkeypatch):
    monkeypatch.setattr("app.socai2.baseline_semantics.field_limit", lambda: 8192)
    source = AdviceSource(
        subject_type="case",
        subject_id=uuid4(),
        assessment_id=uuid4(),
        assessment_revision=2,
        scope_revision=1,
        run_id=uuid4(),
        result_id=uuid4(),
        material_revision=None,
        diagnosis_revision=None,
    )
    ids = tuple(sorted(uuid4() for _ in range(3)))
    covered = [{"alert_id": aid} for aid in ids]
    members = [
        {
            "alert_id": aid,
            "read_state": "read",
            "analysis_state": "analyzed",
            "assessment_state": "analyzed",
            "conclusion_covered": True,
            "member_id": uuid4(),
            "id": uuid4(),
            "material_state": "complete",
            "ocsf_json": {
                "device": {"hostname": "station"},
                "time": 0,
                "process": {"name": "service", "cmd_line": "excluded_command"},
            },
            "raw_json": {"opaque": "excluded_envelope"},
        }
        for aid in ids
    ]
    row = {
        "conclusion": "本版结论",
        "reason": None,
        "conclusion_state": "supported",
        "delivery_state": "complete",
        "findings": [],
        "questions": [],
        "recommendations": ["excluded_advice"],
        "previous_assessment_id": str(uuid4()),
    }
    cursor, materials = Mock(), Mock()
    cursor.mappings.return_value = covered
    materials.mappings.return_value = members
    db = Mock(execute=AsyncMock(side_effect=[cursor, materials]))
    store = BaselineStore(db, uuid4())
    store.one = AsyncMock(return_value=row)
    store.members = AsyncMock(return_value=set(ids))
    return store, source, ids, row, covered, members


def choice(target, action, keys):
    return AdviceChoice(
        target_id=target,
        action_type=action,
        evidence_ids=tuple(keys),
        knowledge_ids=(),
        playbook_ids=(),
        priority="normal",
        risk_level="low",
        instruction="核对原始活动。",
        timing="当班",
        reason="核实范围",
        preconditions=(),
        business_impact="只读复核",
        limitations=(),
        verification="复核后记录差异",
        escalation_condition="出现差异时复查",
        observation_minutes=30 if action == "monitor_activity" else None,
    )


def operations(view, *items):
    answer = AdviceAnswer(items=items)
    advice = assemble(
        view.context, answer, datetime.now(UTC), incomplete_scope=view.incomplete_scope
    )
    return bind_operations(view.context, answer, advice).operations


@pytest.mark.parametrize(
    "verdict", ["malicious", "needs_review", "benign", "false_positive"]
)
async def test_human_reassessment_never_borrows_model_context(case, verdict):
    store, source, ids, row, _, _ = case
    human = source.model_copy(update={"run_id": None, "result_id": None})
    row.update(reason="人工理由", findings=[{"statement": "excluded_finding"}])
    view = await project_case(store, ResolvedSource(human, verdict, "current"))
    assert view.context.source == human and view.context.verdict == verdict
    assert view.context.choices() == {"T1": ["verify_activity"]}
    assert view.context.targets["T1"].member_refs == ids
    assert view.evidence == {"E1": row["conclusion"], "E2": row["reason"]}
    assert {e.role for e in view.context.evidence.values()} == {"human_statement"}
    assert not view.incomplete_scope
    sql = str(store.one.await_args.args[0].compile(dialect=dialect()))
    assert (
        "human_verdict" in sql
        and "results" not in sql
        and "case_assessment_sources" not in sql
    )
    assert "previous_assessment_id" not in sql and "FOR UPDATE" not in sql
    store.db.execute.assert_awaited_once()
    (op,) = operations(view, choice("T1", "verify_activity", ("E1", "E2")))
    assert op.member_refs == ids
    assert op.evidence_refs == tuple(
        f"case_assessment:{human.assessment_id}:$.{name}"
        for name in ("conclusion", "reason")
    )
    prompt = messages(view)[1]["content"]
    assert not any(
        value in prompt
        for value in (
            "excluded_finding",
            "excluded_advice",
            row["previous_assessment_id"],
            str(source.result_id),
            str(source.run_id),
        )
    )


async def test_human_judgment_preserves_original_beyond_instruction_limit(case):
    store, source, _, row, _, _ = case
    human = source.model_copy(update={"run_id": None, "result_id": None})
    row.update(conclusion="待核" * 2100, reason="核对原始记录")
    view = await project_case(store, ResolvedSource(human, "needs_review", "current"))
    assert view.evidence["E1"] == row["conclusion"]


async def test_model_adoption_links_final_findings_and_per_member_operations(case):
    store, source, ids, row, _, members = case
    row.update(
        reason="人工采用依据",
        findings=[
            {
                "state": "observed",
                "statement": "同一范围的发现",
                "scope": {
                    "kind": "selected_alerts",
                    "alert_ids": list(map(str, ids[:2])),
                },
            },
            {
                "state": "inferred",
                "statement": "案件整体发现",
                "scope": {
                    "kind": "selected_alerts",
                    "alert_ids": list(map(str, reversed(ids))),
                },
            },
        ],
        questions=[
            {
                "state": "open",
                "text": "待核事项",
                "scope": {"kind": "whole_case", "alert_ids": list(map(str, ids))},
            },
            {"state": "answered", "text": "excluded_question"},
        ],
    )
    view = await project_case(store, ResolvedSource(source, "malicious", "current"))
    statement = store.one.await_args.args[0].compile(dialect=dialect())
    assert {
        store.tenant_id,
        source.subject_id,
        source.assessment_id,
        source.result_id,
        source.run_id,
    } <= set(statement.params.values())
    assert "current_assessment_id" in str(statement) and "recommendations" not in str(
        statement
    )
    sql = str(store.db.execute.await_args.args[0].compile(dialect=dialect()))
    assert "run_members.material_id" in sql and "latest_material_id" not in sql
    context = view.context
    assert not view.incomplete_scope and context.members == frozenset(ids)
    assert context.choices()["T1"] == ["verify_activity"]
    assert context.choices()["T2"] == ["verify_activity", "monitor_activity"]
    assert context.choices()["T3"] == ["inspect_asset"]
    assert "M1" not in messages(view)[1]["content"]
    assert context.evidence["E2"].role == "human_statement"
    assert context.evidence["E3"].role == "prior_analysis"
    assert context.targets["T1"].evidence_ids == {"E1", "E2", "E4", "E5"}
    (subset,) = [
        key for key, target in context.targets.items() if target.member_refs == ids[:2]
    ]
    assert context.targets[subset].evidence_ids == {"E3"}
    assert (
        context.targets["T2"].member_refs
        == context.targets["T3"].member_refs
        == ids[:1]
    )
    monitor, inspect, verify = operations(
        view,
        choice("T2", "monitor_activity", context.targets["T2"].signal_ids),
        choice("T3", "inspect_asset", context.targets["T3"].evidence_ids),
        choice(subset, "verify_activity", ("E3",)),
    )
    assert monitor.signal_refs == (
        f"alert_material:{members[0]['id']}:$.ocsf_json.process.name",
    )
    assert monitor.observation_minutes == 30
    assert inspect.asset_refs == (
        f"alert_material:{members[0]['id']}:$.ocsf_json.device.hostname",
    )
    assert verify.member_refs == ids[:2]
    assert verify.evidence_refs == (
        f"result:{source.result_id}:$.findings.0.statement",
    )
    with pytest.raises(ValueError, match="evidence outside target"):
        operations(view, choice("T1", "verify_activity", ("E3",)))
    prompt = messages(view)[1]["content"]
    assert not any(
        value in prompt
        for value in (
            "excluded_envelope",
            "excluded_advice",
            "excluded_command",
            "excluded_question",
            str(source.assessment_id),
            str(members[0]["id"]),
            *map(str, ids),
        )
    )


async def test_partial_auto_adoption_does_not_expand_findings_or_member_scope(case):
    store, source, ids, row, covered, members = case
    covered.pop()
    members[-1].update(
        conclusion_covered=False, analysis_state="excluded", assessment_state="excluded"
    )
    members[1].update(analysis_state="unresolved", assessment_state="unresolved")
    row.update(
        delivery_state="partial",
        findings=[
            {
                "state": "inferred",
                "statement": "excluded_overbroad",
                "scope": {"kind": "selected_alerts", "alert_ids": list(map(str, ids))},
            }
        ],
    )
    view = await project_case(store, ResolvedSource(source, "needs_review", "current"))
    assert view.incomplete_scope and view.context.members == frozenset(ids[:2])
    assert view.context.targets["T1"].member_refs == ids[:2]
    assert all(
        ids[-1] not in target.member_refs for target in view.context.targets.values()
    )
    assert all(
        ids[1] not in target.member_refs
        for target in view.context.targets.values()
        if target.signal_ids
    )
    assert "excluded_overbroad" not in messages(view)[1]["content"]


@pytest.mark.parametrize("verdict", ["benign", "false_positive"])
async def test_complete_benign_allows_manual_review_only_for_the_adopted_scope(
    case, verdict
):
    store, source, ids, _, _, _ = case
    view = await project_case(store, ResolvedSource(source, verdict, "current"))
    assert view.context.choices()["T1"] == ["verify_activity", "no_intervention"]
    assert all(
        menu == ["verify_activity"]
        for key, menu in view.context.choices().items()
        if key != "T1"
    )
    (op,) = operations(view, choice("T1", "no_intervention", ("E1",)))
    assert op.manual_review_only and op.member_refs == ids


@pytest.mark.parametrize("verdict", ["benign", "malicious", None])
async def test_insufficient_evidence_only_enables_verification(case, verdict):
    store, source, _, _, _, members = case
    members[0]["read_state"] = "not_read"
    members[1]["material_state"] = "truncated"
    members[2]["ocsf_json"].pop("process")
    view = await project_case(store, ResolvedSource(source, verdict, "current"))
    assert view.incomplete_scope and view.context.choices() == {
        "T1": ["verify_activity"]
    }


async def test_monitor_pair_requires_both_original_endpoints(case):
    store, source, _, _, _, members = case
    members[0]["ocsf_json"] = {
        "src_endpoint": {"ip": "192.0.2.1"},
        "dst_endpoint": {"ip": "192.0.2.2"},
    }
    view = await project_case(store, ResolvedSource(source, "needs_review", "current"))
    target = view.context.targets["T2"]
    assert target.signal_ids == target.address_pair and len(target.address_pair) == 2
    with pytest.raises(ValueError, match="both endpoints"):
        operations(
            view, choice("T2", "monitor_activity", sorted(target.address_pair)[:1])
        )
    (op,) = operations(view, choice("T2", "monitor_activity", target.address_pair))
    assert len(op.signal_refs) == 2


@pytest.mark.parametrize(
    "issue", ["stale", "pointer", "outside", "delivery", "coverage"]
)
async def test_reject_inconsistent_assessment_or_scope(case, issue):
    store, source, _, row, covered, members = case
    if issue == "pointer":
        store.one.return_value = None
    if issue == "outside":
        row["findings"] = [
            {
                "state": "inferred",
                "statement": "范围错配",
                "scope": {"kind": "selected_alerts", "alert_ids": [str(uuid4())]},
            }
        ]
    if issue == "delivery":
        members[0]["analysis_state"] = "unresolved"
    if issue == "coverage":
        covered.pop()
    with pytest.raises(StoreError, match="advice_projection_mismatch"):
        await project_case(
            store,
            ResolvedSource(
                source, "malicious", "stale" if issue == "stale" else "current"
            ),
        )


@pytest.mark.parametrize(
    ("source_time", "class_uid", "expected"),
    [
        ("2026-12-29T00:15:00+08:00", 3002, "2026-12-28 16:15:00 UTC"),
        ("2026-12-28T16:15:00Z", 3002, "2026-12-28 16:15:00 UTC"),
        (0, 4001, "1970-01-01 00:00:00 UTC"),
        (0, None, "单位不明"),
        ("2026-12-28T16:15:00", 3002, None),
        ("0001-01-01T00:00:00+08:00", 3002, "无法换算"),
    ],
)
async def test_activity_time_uses_record_offset_without_changing_its_reference(
    case, source_time, class_uid, expected
):
    store, source, ids, _, _, members = case
    observed = {"time": source_time, "activity": {"action": "登录"}}
    if class_uid is not None:
        observed["class_uid"] = class_uid
    members[0]["ocsf_json"] = observed
    for m in members[1:]:
        m["ocsf_json"].pop("time")
    view = await project_case(store, ResolvedSource(source, "needs_review", "current"))
    ref = f"alert_material:{members[0]['id']}:$.ocsf_json.time"
    keys = [k for k, v in view.context.evidence.items() if v.ref == ref]
    system, payload = messages(view)
    assert "发生时间" in system["content"] and "UTC" in system["content"]
    if expected is None:
        assert not keys and source_time not in payload["content"]
    else:
        (key,) = keys
        assert str(source_time) in view.evidence[key] and expected in view.evidence[key]
        assert expected in payload["content"]
        if "UTC" not in expected:
            assert " UTC" not in view.evidence[key]
        target = view.context.targets["T2"]
        assert target.member_refs == ids[:1] and key in target.evidence_ids
        (operation,) = operations(
            view, choice("T2", "monitor_activity", (*target.signal_ids, key))
        )
        assert ref in operation.evidence_refs and ref not in operation.signal_refs
    assert members[0]["ocsf_json"]["time"] == source_time


async def test_case_advice_uses_the_same_start_as_the_original_chain(case):
    store, source, _, _, _, members = case
    first = members[0]
    first["ocsf_json"].update(
        class_uid=3002,
        start_time="2026-12-29T00:05:00+08:00",
        time="2026-12-29T00:15:00+08:00",
        end_time="2026-12-28T10:30:00+08:00",
    )
    view = await project_case(store, ResolvedSource(source, "needs_review", "current"))
    refs = {v.ref: view.evidence[k] for k, v in view.context.evidence.items()}
    prefix = f"alert_material:{first['id']}:$.ocsf_json."
    assert "2026-12-28 16:05:00 UTC" in refs[prefix + "start_time"]
    assert prefix + "time" not in refs and prefix + "end_time" not in refs


async def test_unknown_start_unit_does_not_hide_known_activity_time(case):
    store, source, _, _, _, members = case
    first = members[0]
    first["ocsf_json"].update(start_time=0, time="2026-12-28T16:11:00Z")
    view = await project_case(store, ResolvedSource(source, "needs_review", "current"))
    refs = {v.ref: view.evidence[k] for k, v in view.context.evidence.items()}
    prefix = f"alert_material:{first['id']}:$.ocsf_json."
    assert "2026-12-28 16:11:00 UTC" in refs[prefix + "time"]
    assert prefix + "start_time" not in refs
