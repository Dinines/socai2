"""Projection-only checks over synthetic fields. No database, runtime model or tools."""

import json
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy.dialects.postgresql import dialect

from app.socai2.analysis_dispatch_runtime import load_profile
from app.socai2.baseline_store import BaselineStore, StoreError, digest, encoded
from app.socai2.response_advice import AdviceSource
from app.socai2.response_advice_alert import project_alert
from app.socai2.response_advice_generation import AdvicePolicy, messages
from app.socai2.response_advice_schema import answer_schema
from app.socai2.response_advice_sources import ResolvedSource
from app.socai2.stage_inputs import VERSION


def test_alert_advice_profile_is_explicit_and_packaged(tmp_path):
    config = Path(__file__).resolve().parents[3] / "deploy/local-investigation"
    profile = load_profile(config / "analysis-aic-dispatch.example.json")
    manifest = json.loads((config / "analysis-case-release-fragment.json").read_text())
    policy = config / "response-advice.example.toml"
    target = manifest["config_files"]["deploy/local-investigation/" + policy.name]
    assert Path(profile["response_advice_policy_file"]).relative_to("/app") == Path(
        target
    )
    assert AdvicePolicy.load(policy).enabled is False
    for module in (
        "response_advice_alert",
        "response_advice_runtime",
        "response_advice_incident",
        "response_advice_operations",
    ):
        dest = f"app/socai2/{module}.py"
        assert manifest["patches"]["services/api/" + dest] == dest
    bad = tmp_path / "dispatch.json"
    bad.write_text(json.dumps({**profile, "response_advice_policy_file": policy.name}))
    with pytest.raises(ValueError, match="absolute response advice"):
        load_profile(bad)


def _seal(row):
    row.update(
        sha256=digest(row["content_json"]), size_bytes=len(encoded(row["content_json"]))
    )


@pytest.fixture
def triage(monkeypatch):
    # Only the field allowance depends on the process's configured tokenizer policy.
    monkeypatch.setattr("app.socai2.baseline_semantics.field_limit", lambda: 8192)
    tenant, alert_id, material_id = uuid4(), uuid4(), uuid4()
    source = AdviceSource(
        subject_type="alert",
        subject_id=alert_id,
        run_id=uuid4(),
        result_id=uuid4(),
        material_revision=2,
        scope_revision=None,
        diagnosis_revision=None,
        assessment_id=None,
        assessment_revision=None,
    )
    member = {
        "alert": {
            "id": str(alert_id),
            "tenant_id": str(tenant),
            "latest_material_id": str(material_id),
            "title": "Detection title",
            "source_namespace": "lyc_projection",
            "connector_type": "lyc_projection",
        },
        "material": {
            "id": str(material_id),
            "tenant_id": str(tenant),
            "alert_id": str(alert_id),
            "revision": source.material_revision,
            "material_state": "complete",
            "raw_text": "raw_payload_excluded",
            "ocsf_json": {
                "device": {"hostname": "station"},
                "activity": {"action": "access", "outcome": "denied"},
                "dst_endpoint": {"port": 0},
                "process": {"cmd_line": "command_excluded"},
            },
        },
        "feedback": None,
    }
    row = {
        "id": uuid4(),
        "input_material_id": material_id,
        "rationale": "Original rationale",
        "delivery_state": "complete",
        "content_json": {
            "version": VERSION,
            "kind": "alert_basic",
            "members": [member],
        },
    }
    _seal(row)
    store = BaselineStore(None, tenant)
    store.one = AsyncMock(return_value=row)
    return store, source, row, member


@pytest.mark.parametrize(
    "verdict", ["true_positive", "needs_review", "benign", "false_positive"]
)
async def test_alert_menu_and_frozen_aliases(triage, verdict):
    store, source, row, _ = triage
    view = await project_alert(store, ResolvedSource(source, verdict, "current"))
    assert not view.incomplete_scope
    assert view.context.source == source and view.context.verdict == verdict
    assert view.context.targets["T1"].ref == str(source.subject_id)
    assert (
        view.context.evidence["E1"].role == "prior_analysis"
        and view.evidence["E1"] == row["rationale"]
    )
    assert view.context.evidence["E2"].role == "source_label"
    assert any(item.endswith(" 0") for item in view.evidence.values())
    if verdict in ("true_positive", "needs_review"):
        assert view.context.choices() == {
            "T1": ["verify_activity", "monitor_activity"],
            "T2": ["inspect_asset"],
        }
        endpoint = view.context.targets["T2"]
        assert (
            endpoint.ref
            == f"alert_material:{row['input_material_id']}:$.ocsf_json.device.hostname"
        )
        assert {view.context.evidence[k].ref for k in endpoint.evidence_ids} == {
            endpoint.ref
        }
    else:
        assert view.context.choices() == {"T1": ["verify_activity", "no_intervention"]}
    wire = messages(view)[1]["content"] + json.dumps(answer_schema(view.context))
    # Some providers validate JSON but omit the response schema from the chat template.
    fields = answer_schema(view.context)["$defs"]["AdviceChoice"]["required"]
    assert all(field in messages(view)[0]["content"] for field in fields)
    for item in (
        store.tenant_id,
        source.subject_id,
        source.result_id,
        source.run_id,
        row["id"],
        row["input_material_id"],
        "lyc_projection",
        "raw_payload_excluded",
        "command_excluded",
    ):
        assert str(item) not in wire
    sql = store.one.await_args.args[0].compile(dialect=dialect())
    assert {store.tenant_id, source.subject_id, source.run_id, source.result_id} <= set(
        sql.params.values()
    )
    assert "FOR UPDATE" not in str(sql)


@pytest.mark.parametrize(
    "verdict", ["needs_review", "true_positive", "benign", "false_positive"]
)
async def test_no_activity_or_incomplete_material_keeps_verification_only(
    triage, verdict
):
    store, source, row, member = triage
    member["material"]["material_state"] = "truncated"
    _seal(row)
    view = await project_alert(store, ResolvedSource(source, verdict, "current"))
    assert view.incomplete_scope and view.limitations
    assert view.context.choices() == {"T1": ["verify_activity"]}
    assert {entry.role for entry in view.context.evidence.values()} == {
        "prior_analysis",
        "source_label",
    }


async def test_conflicting_device_names_and_human_scope(triage):
    store, source, row, member = triage
    member["material"]["ocsf_json"]["device"]["name"] = "another-station"
    member["alert"]["latest_feedback_id"] = str(uuid4())
    member["feedback"] = {
        "kind": "human_feedback",
        "id": member["alert"]["latest_feedback_id"],
        "tenant_id": str(store.tenant_id),
        "alert_id": str(source.subject_id),
        "input_material_id": str(row["input_material_id"]),
        "rationale": "Analyst note",
        "recommendations": ["not_projected"],
    }
    _seal(row)
    view = await project_alert(
        store, ResolvedSource(source, "true_positive", "current")
    )
    assert set(view.targets) == {"T1"} and view.incomplete_scope
    assert any(
        item.role == "human_statement" for item in view.context.evidence.values()
    )
    assert "not_projected" not in messages(view)[1]["content"]
    member["feedback"]["input_material_id"] = str(uuid4())
    _seal(row)
    view = await project_alert(
        store, ResolvedSource(source, "true_positive", "current")
    )
    assert all(
        item.role != "human_statement" for item in view.context.evidence.values()
    )


@pytest.mark.parametrize(
    "defect",
    ["digest", "size", "member", "revision", "material", "tenant", "historical"],
)
async def test_invalid_snapshot_is_not_advice_input(triage, defect):
    store, source, row, member = triage
    if defect == "digest":
        row["sha256"] = "0" * 64
    elif defect == "size":
        row["size_bytes"] += 1
    elif defect == "member":
        row["content_json"]["members"].append(member)
        _seal(row)
    elif defect == "revision":
        member["material"]["revision"] += 1
        _seal(row)
    elif defect == "material":
        row["input_material_id"] = uuid4()
    elif defect == "tenant":
        store.tenant_id = uuid4()
    state = "historical" if defect == "historical" else "current"
    with pytest.raises(StoreError, match="advice_projection_mismatch"):
        await project_alert(store, ResolvedSource(source, "true_positive", state))
