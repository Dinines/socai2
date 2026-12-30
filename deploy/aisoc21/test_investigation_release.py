"""Exercise the explicit V2 packaging path before a release commit exists."""

import io
import json
import tarfile

import prepare_processing_release as release
import pytest


def snapshot(*, omit=None, extra=None):
    names = release.INVESTIGATION_FILES | release.REQUIRED_RUNTIME
    if omit:
        names.remove(omit)
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w") as archive:
        for name in sorted(names):
            archive.add(release.ROOT / name, name, recursive=False)
        if extra:
            archive.addfile(tarfile.TarInfo(extra))
    return stream.getvalue()


def test_v2_frozen_bundle_is_separate_from_the_processing_profile(tmp_path, monkeypatch):
    commit = "1" * 40
    source = snapshot()

    def git(command, **kwargs):
        assert kwargs["cwd"] == release.ROOT
        if command[1] == "rev-parse":
            return commit
        assert command[:5] == ["git", "archive", "--format=tar", commit, "--"]
        assert set(command[5:]) == set(release.INVESTIGATION_ROOTS) | release.INVESTIGATION_FILES
        return source

    monkeypatch.setattr(release.subprocess, "check_output", git)
    directory = release.build_investigation(commit, tmp_path)
    assert release.build_investigation(commit, tmp_path) == directory
    manifest = json.loads((directory / "manifest.json").read_bytes())
    assert manifest["format"] == "socai2.investigation-release.v2"
    assert manifest["source_commit"] == commit
    with tarfile.open(directory / "release.tar.gz") as files:
        for path, item in manifest["files"].items():
            assert release.sha256(files.extractfile(path).read()) == item["sha256"]
    with pytest.raises(ValueError, match="differs from HEAD"):
        release.build_investigation("2" * 40, tmp_path)


@pytest.mark.parametrize("omit", [
    "services/agents/app/investigation_v2/memory_graph.py",
    "services/api/app/socai2/investigation_task_memory.py",
    "services/api/app/socai2/case_history_memory.json",
    "services/api/migrations/137_socai2_human_assessment.sql",
    "services/api/migrations/138_socai2_response_advice.sql",
    "services/api/migrations/139_socai2_baseline_basis.sql",
    "services/api/migrations/140_socai2_memory_events.sql",
    "services/api/migrations/141_socai2_knowledge_revisions.sql",
    "services/api/migrations/142_socai2_membership.sql",
    "services/api/migrations/143_socai2_membership_reviews.sql",
    "services/api/migrations/144_socai2_change_events.sql",
    "services/api/migrations/145_socai2_incident_initial_wait.sql",
    "services/api/migrations/146_socai2_analysis_subject_guard.sql",
    "services/api/migrations/147_socai2_case_membership.sql",
    "services/api/migrations/148_socai2_platform_detection.sql",
    "services/api/migrations/149_socai2_clue_index.sql",
    "services/api/migrations/150_socai2_asset_findings.sql",
    "services/api/migrations/151_socai2_knowledge_use.sql",
    "services/api/migrations/152_socai2_risk_levels.sql",
    "services/api/migrations/152b_socai2_incident_risk.sql",
    "services/api/migrations/153_socai2_joint_candidates.sql",
    "services/api/migrations/154_socai2_joint_runs.sql",
    "services/api/migrations/155_socai2_first_assessment.sql",
    "services/api/migrations/156_socai2_case_preparation.sql",
    "services/api/migrations/157_socai2_investigation_plan.sql",
    "services/api/migrations/158_socai2_case_scope.sql",
    "services/api/migrations/159_socai2_case_plan_starts.sql",
    "services/api/migrations/160_socai2_confirmed_scope.sql",
    "services/api/migrations/161_socai2_confirmed_followup.sql",
    "services/api/app/socai2/baseline_basis.py",
    "services/api/app/socai2/investigation_memory_events.py",
    "services/api/app/socai2/knowledge_lifecycle.py",
    "deploy/database/response_advice.sql",
    "deploy/database/baseline_basis.sql",
    "deploy/database/memory_events.sql",
    "deploy/database/knowledge_revisions.sql",
    "deploy/database/membership.sql",
    "deploy/database/membership_reviews.sql",
    "deploy/database/change_events.sql",
    "deploy/database/incident_initial_wait.sql",
    "deploy/database/analysis_subject_guard.sql",
    "deploy/database/case_membership.sql",
    "deploy/database/platform_detection.sql",
    "deploy/database/clue_index.sql",
    "deploy/database/asset_findings.sql",
    "deploy/database/knowledge_use.sql",
    "deploy/database/risk_levels.sql",
    "deploy/database/incident_risk.sql",
    "deploy/database/joint_candidates.sql",
    "deploy/database/joint_runs.sql",
    "deploy/database/first_assessment.sql",
    "deploy/database/case_preparation.sql",
    "deploy/database/investigation_plan.sql",
    "deploy/database/case_scope.sql",
    "deploy/database/case_plan_starts.sql",
    "deploy/database/confirmed_scope.sql",
    "deploy/database/confirmed_followup.sql",
    "deploy/local-investigation/membership.example.json",
    "deploy/local-investigation/membership-release-fragment.json",
    "deploy/database/verify_socai2_v1_2_reader.sql",
    "services/api/app/socai2/response_advice_tasks.py",
    "services/fusion/app/models/alert.py",
    "services/fusion/app/models/platform_detection.py",
    "services/fusion/app/api/router.py",
    "services/fusion/app/services/alert_sink.py",
    "services/fusion/app/services/delivery_recovery.py",
    "services/fusion/app/services/socai2_projection.py",
    "services/fusion/app/services/socai2_clues.py",
    "services/fusion/app/services/event_schema.py",
    "services/fusion/app/services/socai2_sink.py",
    "services/fusion/app/services/socai2_membership.py",
    "services/fusion/app/services/membership_preview/decision.py",
    "services/fusion/app/services/membership_preview/snapshot.py",
    "services/fusion/app/services/membership_preview/identity.py",
    "services/fusion/app/services/membership_preview/observations.py",
    "services/fusion/app/services/membership_preview/policy.py",
    "services/fusion/app/services/membership_preview/__init__.py",
    "services/fusion/app/services/fusion_engine.py",
    "services/fusion/app/services/attack_chain_grouper.py",
    "services/fusion/app/services/lake_alert_receiver.py",
    "services/fusion/app/workers/consumer.py",
    "services/fusion/app/workers/lake_alert_delivery.py",
    "services/api/investigation_http/external_routes/response_advice.py",
    "services/api/investigation_http/external_routes/experiences.py",
    "services/api/app/socai2/membership_review.py",
    "services/api/app/socai2/membership_cases.py",
    "services/api/app/socai2/membership_contracts.py",
    "services/api/app/socai2/membership_history.py",
    "services/api/app/socai2/membership_impact.py",
    "services/api/investigation_http/external_routes/membership.py",
    "services/api/investigation_http/external_routes/clues.py",
    "services/api/investigation_http/external_routes/risk_levels.py",
    "services/api/investigation_http/external_routes/joint.py",
    "services/api/app/socai2/clue_contracts.py",
    "services/api/app/socai2/clue_search.py",
    "services/api/app/socai2/asset_context.py",
    "services/api/app/socai2/case_knowledge_ledger.py",
    "services/api/app/socai2/case_preparation.py",
    "services/api/app/socai2/investigation_plan.py",
    "services/api/app/socai2/case_scope.py",
    "services/api/app/socai2/case_plan_start.py",
    "services/api/app/socai2/case_preparation_contracts.py",
    "services/api/app/socai2/proactive_evidence.py",
    "services/api/app/socai2/proactive_assets.py",
    "services/api/app/socai2/proactive_execution.py",
    "services/api/app/socai2/knowledge_answer.py",
    "services/api/app/socai2/knowledge_channels.py",
    "services/api/app/socai2/knowledge_ledger.py",
    "services/api/app/socai2/knowledge_context.py",
    "services/api/app/socai2/incident_knowledge.py",
    "services/api/app/socai2/asset_platform.py",
    "deploy/aisoc21/asset-platform.example.toml",
    "services/api/app/socai2/exploration_matching.py",
    "services/api/app/socai2/exploration-query.json",
    "services/api/app/socai2/change_stream.py",
    "services/api/app/socai2/change_work.py",
    "services/api/app/socai2/change_reader.py",
    "services/api/app/socai2/analysis_status.py",
    "services/api/app/socai2/risk_contracts.py",
    "services/api/app/socai2/risk_projection.py",
    "services/api/app/socai2/risk_rules.py",
    "services/api/app/socai2/risk_reads.py",
    "services/api/app/socai2/risk_runtime.py",
    "services/api/app/socai2/joint_candidates.py",
    "services/api/app/socai2/joint_contracts.py",
    "services/api/app/socai2/joint_service.py",
    "services/api/app/socai2/joint_worker.py",
    "services/api/app/socai2/joint_model.py",
    "services/api/app/socai2/analysis_tasks.py",
    "services/api/investigation_http/ports.py",
    "services/api/investigation_http/analysis_task_contracts.py",
    "services/api/investigation_http/adapters/analysis_tasks.py",
    "services/api/investigation_http/external_routes/analysis_tasks.py",
    "services/api/investigation_http/change_contracts.py",
    "services/api/investigation_http/external_routes/updates.py",
])
def test_missing_runtime_member_stops_freezing(omit):
    with (tarfile.open(fileobj=io.BytesIO(snapshot(omit=omit))) as archive,
          pytest.raises(ValueError, match="Incomplete")):
        release.investigation_files(archive)


@pytest.mark.parametrize("extra", [".local/profile.json", "services/api/app/../secret.py", "private/key"])
def test_external_material_rejected(extra):
    with tarfile.open(fileobj=io.BytesIO(snapshot(extra=extra))) as archive, pytest.raises(ValueError):
        release.investigation_files(archive)
