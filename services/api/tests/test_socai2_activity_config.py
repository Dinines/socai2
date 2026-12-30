"""Load both local A/I/Case templates at the real factory boundary, without a dispatcher."""

import json
from dataclasses import FrozenInstanceError
from importlib import import_module
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace

import pytest
from app.socai2.analysis_dispatch_runtime import load_profile, validate_executors
from app.socai2.runtime_policy import active_policy

ROOT = Path(__file__).resolve().parents[3]
LOCAL = ROOT / "deploy/local-investigation"
DEFAULT = "analysis-aic-executors.example.json"
ACTIVITY = "analysis-aic-executors.activity.example.json"
POLICY = LOCAL / "investigation-policy-case-v1.toml"
RELEASE = "analysis-case-release-fragment.json"
CASE_RELEASE_MODULES = (
    "baseline_context",
    "case_activity_projection",
    "case_c3_completion",
    "case_c3_passages",
    "case_followup_input",
    "case_incident_material",
    "investigation_catalog",
    "investigation_activity",
    "investigation_activity_store",
    "investigation_activity_trigger",
    "investigation_activity_trigger_store",
)
INCIDENT_RELEASE_MODULES = (
    "incident_batch_contract",
    "incident_batch_execution",
    "incident_batch_plan",
    "incident_batch_synthesis",
    "incident_input_text",
    "incident_output_adapter",
    "incident_priority",
    "incident_query_receipts",
    "ai_stage_delivery",
    "ai_delivery_store",
    "subject_risk_opinions",
    "incident_model_boundary",
    "incident_diagnosis_executor",
    "incident_inputs",
    "program_facts",
    "stage_results",
)
ALLOCATION_RELEASE_MODULES = (
    "case_relations",
    "case_successor_handoff",
    "case_successor_view",
    "investigation_replies",
)
EXECUTOR_MODULES = (
    *INCIDENT_RELEASE_MODULES,
    *ALLOCATION_RELEASE_MODULES,
    "case_update_scanner",
    "change_stream",
    "change_work",
    "change_reader",
    "analysis_incident_executor",
    "analysis_case_executor",
    "analysis_task_store",
    "analysis_dispatcher",
    "analysis_dispatch_types",
    "analysis_dispatch_store",
    *CASE_RELEASE_MODULES,
)


def read_config(name):
    return json.loads((LOCAL / name).read_text())


def test_local_release_keeps_both_templates():
    manifest = read_config(RELEASE)
    assert manifest["default_enabled"] is False
    assert (
        manifest["executor_factory"]
        == read_config("analysis-aic-dispatch.example.json")["executor_factory"]
    )
    for name in (DEFAULT, ACTIVITY):
        assert (
            manifest["config_files"][f"deploy/local-investigation/{name}"]
            == f"config/{name}"
        )


def test_executor_files_reachable_through_existing_release_dependencies():
    pending = {RELEASE}
    fragments = {}
    while pending:
        name = pending.pop()
        fragment = read_config(name)
        fragments[name] = fragment["patches"]
        required = fragment.get("requires", [])
        # The dispatcher fragment still declares its single dependency as a string.
        dependencies = {required} if isinstance(required, str) else set(required)
        pending.update(dependencies - fragments.keys())

    for module in EXECUTOR_MODULES:
        target = f"app/socai2/{module}.py"
        source = f"services/api/{target}"
        assert (ROOT / source).is_file()
        # Historical layers may repeat the same mapping. Never hide a conflicting one.
        owners = set()
        for name, patches in fragments.items():
            for src, dst in patches.items():
                if src == source or dst == target:
                    assert (src, dst) == (source, target)
                    owners.add(name)
        assert owners, module
        if module in ALLOCATION_RELEASE_MODULES:
            assert owners == {"case-allocation-release-fragment.json"}
        elif module in CASE_RELEASE_MODULES:
            assert owners == {RELEASE}
        elif module in {"incident_priority", "program_facts"}:
            assert owners == {"analysis-incident-release-fragment.json"}


def test_dispatcher_overlay_exposes_the_same_executor_sources(tmp_path):
    # Build the real mount list only. No Docker commands, private profile or service.
    prepare = run_path(str(LOCAL / "product/dispatcher/prepare.py"))
    kit = tmp_path.resolve()
    assets = kit / "source/services/api/app/socai2"
    assets.mkdir(parents=True)
    for name in prepare["CFG"]["policy_assets"]:
        (assets / name).touch()
    patch = prepare["overlay"](kit)
    mounts = patch["services"][prepare["SERVICE"]]["volumes"]
    for module in EXECUTOR_MODULES:
        target = Path(f"/app/app/socai2/{module}.py")
        (mount,) = [m for m in mounts if target.is_relative_to(m["target"])]
        assert mount["type"] == "bind" and mount["read_only"]
        source = Path(mount["source"]) / target.relative_to(mount["target"])
        assert source == ROOT / f"services/api/app/socai2/{module}.py"
        assert Path(import_module(f"app.socai2.{module}").__file__).resolve() == source


@pytest.fixture
def factory(monkeypatch):
    monkeypatch.setenv("SOCAI2_INVESTIGATION_POLICY", str(POLICY))
    monkeypatch.setenv(
        "SOCAI2_CASE_ALLOCATION_CONFIG_FILE", str(LOCAL / "case-allocation.json")
    )
    monkeypatch.delenv("SOCAI2_INVESTIGATION_MEMORY_PROFILE", raising=False)
    profile = load_profile(LOCAL / "analysis-aic-dispatch.example.json")
    module, name = profile["executor_factory"].split(":")
    build = getattr(import_module(module), name)

    def assemble(config):
        # Resolve the container's policy file locally. Leave all executor settings intact.
        return build(
            {**config, "investigation_policy_file": str(POLICY)},
            SimpleNamespace(sessions=None),
        )

    active_policy.cache_clear()
    yield assemble
    active_policy.cache_clear()


def test_default_template_keeps_activity_disabled(factory):
    handlers = factory(read_config(DEFAULT))
    validate_executors(handlers)
    policy = handlers["incident_diagnosis"].policy
    assert handlers["case_investigation"].incident_policy is policy
    assert policy.activity is None


def test_activity_template_shares_frozen_incident_policy(factory):
    from app.socai2.investigation_activity import ActivityPolicy

    config = read_config(ACTIVITY)
    handlers = factory(config)
    validate_executors(handlers)
    raw = config["incident"].pop("activity")
    assert config == read_config(DEFAULT)
    policy = handlers["incident_diagnosis"].policy
    assert handlers["case_investigation"].incident_policy is policy
    assert isinstance(policy.activity, ActivityPolicy)
    assert policy.activity.frozen() == raw
    with pytest.raises(FrozenInstanceError):
        policy.activity.count_threshold += 1


@pytest.mark.parametrize("invalid", [None, {}, [], {"version": "v1"}])
def test_empty_or_incomplete_activity_is_not_the_default(factory, invalid):
    config = read_config(DEFAULT)
    config["incident"]["activity"] = invalid
    with pytest.raises(ValueError, match="activity"):
        factory(config)


@pytest.mark.parametrize(
    "override",
    [
        {"version": "v2"},
        {"window_seconds": 0},
        {"count_threshold": True},
        {"max_wait_seconds": -1},
        {"group_paths": []},
        {"scope_paths": "/ocsf_json/dst_endpoint/ip"},
        {"object_paths": ["ocsf_json/dst_endpoint/port"]},
        {"result_path": ["/ocsf_json/status_id"]},
        {"result_path": "/raw_json/status_id"},
        {"unexpected": True},
    ],
)
def test_invalid_activity_fails_at_factory(factory, override):
    config = read_config(ACTIVITY)
    config["incident"]["activity"].update(override)
    with pytest.raises(ValueError, match="activity"):
        factory(config)
