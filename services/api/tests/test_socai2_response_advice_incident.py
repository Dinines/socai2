"""Only the adopted incident synthesis and its own frozen coverage can drive advice."""

from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from sqlalchemy.dialects.postgresql import dialect

from app.socai2.baseline_store import BaselineStore, StoreError, digest, encoded
from app.socai2.incident_delivery import assess
from app.socai2.incident_inputs import SELECTION_VERSION
from app.socai2.response_advice import AdviceSource
from app.socai2.response_advice_generation import messages
from app.socai2.response_advice_incident import project_incident
from app.socai2.response_advice_sources import ResolvedSource
from app.socai2.stage_inputs import VERSION


@pytest.fixture
def diagnosis(monkeypatch):
    monkeypatch.setattr("app.socai2.baseline_semantics.field_limit", lambda: 8192)
    store = BaselineStore(None, uuid4())
    source = AdviceSource(
        subject_type="incident",
        subject_id=uuid4(),
        run_id=uuid4(),
        result_id=uuid4(),
        material_revision=None,
        diagnosis_revision=2,
        scope_revision=None,
        assessment_id=None,
        assessment_revision=None,
    )
    tenant, incident = str(store.tenant_id), str(source.subject_id)
    ids = sorted(str(uuid4()) for _ in range(3))
    members = []
    for index, aid in enumerate(ids):
        mid = str(uuid4())
        members.append(
            {
                "alert": {
                    "id": aid,
                    "tenant_id": tenant,
                    "latest_material_id": mid,
                    "source_namespace": "lyc_advice",
                },
                "membership": {"incident_id": incident, "alert_id": aid, "tenant_id": tenant},
                "material": {
                    "id": mid,
                    "alert_id": aid,
                    "tenant_id": tenant,
                    "material_state": "complete",
                    "ocsf_json": {
                        "device": {"hostname": "shared" if index < 2 else "other"},
                        "activity": {"action": "review"},
                        "time": index,
                        "process": {"cmd_line": "excluded_command"},
                    },
                },
                "triage": {"recommendations": ["excluded_triage"]},
            }
        )
    snapshot = {
        "version": VERSION,
        "kind": "incident_diagnosis",
        "parent": {"tenant_id": tenant, "id": incident},
        "members": members,
    }
    row = {
        "summary": "最终综合",
        "content_json": snapshot,
        "open_questions": [],
        "diagnosis": {"validation_state": "accepted", "conclusion": "最终结论", "findings": []},
    }
    store.one = AsyncMock(return_value=row)

    def publish(states=("summarized",) * 3):
        delivery = assess(
            snapshot,
            output={"findings": row["diagnosis"]["findings"], "open_questions": row["open_questions"]},
            members=[{"alert_id": aid, "state": state} for aid, state in zip(ids, states)],
        )
        row["diagnosis"]["delivery_assessment"] = delivery
        row.update(
            delivery_state=delivery["state"],
            sha256=digest(snapshot),
            source_fingerprint=digest(snapshot),
            size_bytes=len(encoded(snapshot)),
        )

    return store, source, ids, row, publish


@pytest.mark.parametrize("verdict", ["malicious", "needs_review"])
async def test_project_final_only_scope_devices_and_bind_original_signals(diagnosis, verdict):
    store, source, ids, row, publish = diagnosis
    row["diagnosis"]["findings"].append(
        {
            "id": "F1",
            "state": "inferred",
            "statement": "共同发现",
            "scope": {"alert_ids": ids[::-1]},
        }
    )
    publish()
    view = await project_incident(store, ResolvedSource(source, verdict, "current"))
    statement = store.one.await_args.args[0].compile(dialect=dialect())
    assert "latest_diagnosis_id" in str(statement) and "FOR UPDATE" not in str(statement)
    assert {store.tenant_id, source.run_id, source.result_id, source.subject_id} <= set(
        statement.params.values()
    )
    context = view.context
    assert not view.incomplete_scope and view.assessment == row["summary"]
    assert context.choices() == {"T1": ["verify_activity", "monitor_activity"], "T2": ["inspect_asset"]}
    event, device = context.targets.values()
    assert event.member_refs == tuple(map(UUID, ids)) and context.members == frozenset(event.member_refs)
    assert device.member_refs == event.member_refs[:2] and not device.confirmed
    mats = [m["material"]["id"] for m in row["content_json"]["members"]]
    assert {context.evidence[key].ref for key in event.signal_ids} == {
        f"alert_material:{mid}:$.ocsf_json.activity.action" for mid in mats
    }
    assert device.ref == f"alert_material:{mats[0]}:$.ocsf_json.device.hostname"
    assert {context.evidence[key].ref for key in device.evidence_ids} == {
        f"alert_material:{mid}:$.ocsf_json.device.hostname" for mid in mats[:2]
    }
    assert any(
        context.evidence[key].ref.endswith(".diagnosis.findings.0.statement") for key in event.evidence_ids
    )
    prompt = messages(view)[1]["content"]
    assert not any(s in prompt for s in [*ids, *mats, "lyc_advice", "excluded_command", "excluded_triage"])


async def test_final_synthesis_preserves_exception_and_reports_omitted_scope(diagnosis):
    store, source, ids, row, publish = diagnosis
    snapshot = row["content_json"]
    snapshot.update(
        selection_version=SELECTION_VERSION,
        input_selection={
            "selected_alert_ids": ids[::-1],
            "selected_count": len(ids),
            "total_member_count": len(ids) + 2,
            "omitted_count": 2,
        },
    )
    row["diagnosis"]["findings"] = [
        {
            "id": "member:" + ids[0],
            "state": "inferred",
            "statement": "excluded_summary",
            "scope": {"alert_ids": ids[:1]},
        },
        {"id": "F1", "state": "unresolved", "statement": "局部发现", "scope": {"alert_ids": ids[1:]}},
    ]
    row["open_questions"] = [
        {"id": "Q1", "state": "open", "text": "成员疑点", "scope": {"alert_ids": ids[-1:]}}
    ]
    snapshot["members"][2]["material"]["ocsf_json"]["activity"]["action"] = "different"
    publish(("summarized", "summarized", "unresolved"))
    assert row["delivery_state"] == "complete"
    view = await project_incident(store, ResolvedSource(source, "needs_review", "current"))
    assert view.incomplete_scope and any("未选入" in limit for limit in view.limitations)
    assert view.context.choices()["T1"] == ["verify_activity"]
    event, _, subset, pending = view.context.targets.values()
    assert not event.signal_ids and "excluded_summary" not in messages(view)[1]["content"]
    assert subset.member_refs == tuple(map(UUID, ids[1:])) and pending.member_refs == (UUID(ids[2]),)
    assert event.evidence_ids.isdisjoint(subset.evidence_ids | pending.evidence_ids)
    assert {view.evidence[key] for key in subset.evidence_ids} == {"局部发现"}
    assert "成员疑点" in {view.evidence[key] for key in pending.evidence_ids}


@pytest.mark.parametrize("verdict", ["benign", "false_positive", None])
async def test_no_intervention_requires_complete_coverage_and_known_verdict(diagnosis, verdict):
    store, source, ids, _, publish = diagnosis
    publish()
    resolved = ResolvedSource(source, verdict, "current")
    full = await project_incident(store, resolved)
    expected = ["verify_activity", "no_intervention"] if verdict else ["verify_activity"]
    assert full.context.choices() == {"T1": expected}
    publish(("summarized", "not_reviewed"))
    partial = await project_incident(store, resolved)
    assert partial.incomplete_scope
    assert [target.member_refs for target in partial.context.targets.values()] == [
        (UUID(aid),) for aid in ids
    ]
    assert all(menu == ["verify_activity"] for menu in partial.context.choices().values())


async def test_unresolved_question_does_not_erase_analyzed_coverage(diagnosis):
    store, source, _, _, publish = diagnosis
    publish(("summarized", "unresolved", "summarized"))
    view = await project_incident(store, ResolvedSource(source, "benign", "current"))
    assert not view.incomplete_scope and len(view.context.targets["T1"].member_refs) == 3
    assert view.context.choices() == {"T1": ["verify_activity"], "T2": ["verify_activity"]}


async def test_missing_or_conflicting_material_cannot_create_observation_targets(diagnosis):
    store, source, _, row, publish = diagnosis
    members = row["content_json"]["members"]
    members[0]["material"]["ocsf_json"]["device"]["name"] = "conflict"
    members[2]["material"] = None
    publish()
    view = await project_incident(store, ResolvedSource(source, "malicious", "current"))
    assert view.incomplete_scope and view.context.choices() == {"T1": ["verify_activity"]}
    assert any("设备名有冲突" in limit for limit in view.limitations)


@pytest.mark.parametrize("verdict", ["benign", "malicious"])
async def test_time_and_device_alone_are_not_an_activity_signal(diagnosis, verdict):
    store, source, _, row, publish = diagnosis
    for member in row["content_json"]["members"]:
        member["material"]["ocsf_json"].pop("activity")
    publish()
    view = await project_incident(store, ResolvedSource(source, verdict, "current"))
    assert view.incomplete_scope and view.context.choices() == {"T1": ["verify_activity"]}
    assert not view.context.targets["T1"].signal_ids
    assert any("unspecified_numeric_time" in text and text.endswith(" 0") for text in view.evidence.values())


async def test_common_process_is_bound_to_nested_material_not_an_activity_label(diagnosis):
    store, source, _, row, publish = diagnosis
    for member in row["content_json"]["members"]:
        material = member["material"]
        event = material.pop("ocsf_json")
        event["process"]["name"] = "worker"
        material["raw_json"] = {"raw_event": {"ocsf_event": event}}
    publish()
    view = await project_incident(store, ResolvedSource(source, "needs_review", "current"))
    event, device = view.context.targets.values()
    assert len(event.signal_ids) == len(event.member_refs)
    assert all(
        view.context.evidence[key].ref.endswith("$.raw_json.raw_event.ocsf_event.process.name")
        for key in event.signal_ids
    )
    assert device.ref.endswith("$.raw_json.raw_event.ocsf_event.device.hostname")


@pytest.mark.parametrize("issue", ["tenant", "hash", "delivery", "exception", "adoption"])
async def test_reject_inconsistent_publication(diagnosis, issue):
    store, source, _, row, publish = diagnosis
    if issue == "tenant":
        row["content_json"]["members"][0]["membership"]["tenant_id"] = str(uuid4())
    if issue == "exception":
        row["open_questions"] = [
            {"id": "Q1", "state": "open", "text": "未知成员", "scope": {"alert_ids": [str(uuid4())]}}
        ]
    publish()
    if issue == "hash":
        row["source_fingerprint"] = digest({})
    if issue == "delivery":
        row["diagnosis"]["delivery_assessment"]["member_coverage"]["analyzed_ids"].pop()
    if issue == "adoption":
        store.one.return_value = None
    with pytest.raises(StoreError, match="advice_projection_mismatch"):
        await project_incident(store, ResolvedSource(source, "malicious", "current"))
