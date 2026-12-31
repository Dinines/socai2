"""Prepare an immutable 1.2 processing image context from an explicit build profile.

Historical r1-r3 packages retain their own frozen builder and isolated launcher.
This entry prepares code only; it never creates a database or changes a service.
"""
import argparse
import gzip
import hashlib
import importlib.util
import io
import json
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

import tomllib

ROOT = Path(__file__).resolve().parents[2]
DEPLOY = ROOT / "deploy/aisoc21"


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def source_bytes(path):
    if path.resolve(strict=True) != path or not path.is_file():
        raise ValueError("Expected a regular source file: " + str(path))
    return path.read_bytes()


def load_profile(path):
    path = Path(path).resolve(strict=True)
    raw = source_bytes(path)
    data = tomllib.loads(raw.decode())
    if (set(data) != {"version", "release", "output_dir", "policy_file", "image"}
            or data["version"] != "socai2.processing-build.v1.2"
            or not re.fullmatch(r"processing-[0-9]{8}-r[1-9][0-9]*", data["release"])):
        raise ValueError("Invalid processing build profile")
    image = data["image"]
    if (set(image) != {"base_tag", "base_id", "tag", "user", "platform", "build_timeout_seconds", "buildkit"}
            or not re.fullmatch(r"sha256:[0-9a-f]{64}", image["base_id"])
            or not re.fullmatch(r"[1-9][0-9]*:[1-9][0-9]*", image["user"])
            or image["platform"] not in {"linux/amd64", "linux/arm64"}
            or type(image["build_timeout_seconds"]) is not int or image["build_timeout_seconds"] <= 0
            or image["buildkit"] is not False):
        raise ValueError("Invalid build image identity")
    for name in ("base_tag", "tag"):
        if not isinstance(image[name], str) or not re.fullmatch(r"[a-z0-9][a-z0-9._/:@-]*", image[name]):
            raise ValueError("Invalid image tag")
    if image["tag"] == image["base_tag"]:
        raise ValueError("Candidate must not replace its base image tag")
    for name in ("output_dir", "policy_file"):
        value = Path(data[name])
        data[name] = str((path.parent / value).resolve() if not value.is_absolute() else value.resolve())
    spec = importlib.util.spec_from_file_location("socai2_build_policy", ROOT / "services/api/app/socai2/runtime_policy.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    validated = module.load_policy(data["policy_file"])
    policy = source_bytes(Path(data["policy_file"]))
    if validated.sha256 != sha256(policy):
        raise ValueError("Policy changed during candidate preparation")
    return data, sha256(raw), policy


def payloads(policy):
    files = {}
    for source, prefix in (("services/api/app", "app"), ("services/fusion/app", "smoke-fusion/app")):
        folder = ROOT / source
        for path in sorted(folder.rglob("*")):
            if path.suffix not in {".py", ".json"} and path != folder / "socai2/attck_data/LICENSE.txt":
                continue
            relative = path.relative_to(folder)
            if any(part.startswith(".") or part == "__pycache__" for part in relative.parts):
                raise ValueError("Unexpected hidden source")
            files[f"{prefix}/{relative.as_posix()}"] = source_bytes(path)
        if f"{prefix}/__init__.py" not in files:
            raise ValueError("Missing application package")
    for name in ("processing_job.py", "production_ingress.py", "production_projection.py", "projection_config.py", "build_processing_image.py"):
        files[name] = source_bytes(DEPLOY / name)
    files["Dockerfile"] = source_bytes(DEPLOY / "processing.Dockerfile")
    files["investigation-policy.toml"] = policy
    return files


def build(profile_path):
    profile, profile_hash, policy = load_profile(profile_path)
    output = Path(profile["output_dir"])
    directory = output / profile["release"]
    files = payloads(policy)
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()
    manifest = {
        "format": "socai2.processing-release.v1.2", "release": profile["release"],
        "source_branch": git("symbolic-ref", "--short", "HEAD"), "source_commit": git("rev-parse", "--verify", "HEAD"),
        "source_basis": "working tree; per-file SHA-256 includes local changes",
        "build_profile_sha256": profile_hash, "policy_sha256": sha256(policy), "image": profile["image"],
        "files": {name: {"sha256": sha256(body), "bytes": len(body), "mode": "0644"}
                  for name, body in sorted(files.items())},
    }
    files["manifest.json"] = (json.dumps(manifest, indent=2) + "\n").encode()
    return write_archive(output, directory, files)


def write_archive(output, directory, files):
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as temporary:
        stage = Path(temporary) / directory.name
        stage.mkdir()
        archive = stage / "release.tar.gz"
        with archive.open("wb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as gz, \
                tarfile.open(fileobj=gz, mode="w", format=tarfile.USTAR_FORMAT) as tar:
            for name, body in sorted(files.items()):
                member = tarfile.TarInfo(name)
                member.size, member.mode, member.mtime = len(body), 0o644, 0
                tar.addfile(member, io.BytesIO(body))
        (stage / "manifest.json").write_bytes(files["manifest.json"])
        sums = (f"{sha256(archive.read_bytes())}  release.tar.gz\n"
                f"{sha256(files['manifest.json'])}  manifest.json\n")
        (stage / "SHA256SUMS").write_text(sums)
        if directory.exists():
            names = {"release.tar.gz", "manifest.json", "SHA256SUMS"}
            if {p.name for p in directory.iterdir()} == names and all(
                    source_bytes(directory / name) == (stage / name).read_bytes() for name in names):
                return directory
            raise FileExistsError("Release already contains different content: " + str(directory))
        stage.rename(directory)
    return directory


# Only these committed roots enter the investigation bundle. Policy selections,
# credentials, model files and verified wheels are different, private inputs.
INVESTIGATION_ROOTS = ("services/api/app", "services/api/investigation_http", "services/fusion/app")
INVESTIGATION_FILES = {
    "deploy/aisoc21/investigation_tokenizer.py",
    "deploy/aisoc21/investigation-tokenizer.example.toml",
    "deploy/aisoc21/asset-platform.example.toml",
    "deploy/aisoc21/flow_membership.py",
    "deploy/aisoc21/flow-membership.json",
    "deploy/aisoc21/flow_query_policy.py",
    "deploy/aisoc21/flow_history.py",
    "deploy/local-investigation/asset-local-policy.json",
    "deploy/aisoc21/requirements-investigation-tokenizer.txt",
    "deploy/aisoc21/investigation.Dockerfile",
    "deploy/database/human_assessment.sql",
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
    "deploy/database/install_reader.py",
    "deploy/local-investigation/product/dispatcher/probe.py",
    "deploy/local-investigation/analysis-tasks.json",
    "deploy/local-investigation/response-advice.example.toml",
    "deploy/local-investigation/analysis-aic-dispatch.example.json",
    "deploy/local-investigation/analysis-aic-executors.activity.example.json",
    "deploy/local-investigation/investigation-policy-case-v1.toml",
    "deploy/local-investigation/case-context-80k.example.toml",
    "deploy/local-investigation/case-model-calls.example.toml",
    "deploy/local-investigation/investigation-memory-context.json",
    "deploy/local-investigation/subject-risk.json",
    "deploy/local-investigation/case-allocation.json",
    "services/agents/app/__init__.py",
    "services/agents/app/investigation_v2/__init__.py",
    "services/agents/app/investigation_v2/memory_graph.py",
    "services/api/requirements-investigation-task-memory.txt",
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
}
REQUIRED_RUNTIME = {
    "services/api/app/socai2/case_preparation.py",
    "services/api/app/socai2/investigation_plan.py",
    "services/api/app/socai2/case_scope.py",
    "services/api/app/socai2/case_plan_start.py",
    "services/api/app/socai2/proactive_execution.py",
    "services/api/app/socai2/case_preparation_contracts.py",
    "services/api/app/socai2/proactive_evidence.py",
    "services/api/app/socai2/proactive_assets.py",
    "services/api/app/socai2/investigation_answer_gateway.py",
    "services/api/investigation_http/external_routes/statistics.py",
    "services/api/app/socai2/statistics_alerts.py",
    "services/api/app/socai2/statistics_contracts.py",
    "services/api/app/socai2/statistics_core.py",
    "services/api/app/socai2/statistics_human.py",
    "services/api/app/socai2/statistics_incidents.py",
    "services/api/app/socai2/statistics_investigations.py",
    "services/api/app/socai2/statistics_knowledge.py",
    "services/api/app/socai2/statistics_models.py",
    "services/api/app/socai2/statistics_service.py",
    "services/api/app/socai2/analysis_dispatch_runtime.py",
    "services/api/app/socai2/stage_results.py",
    "services/api/app/socai2/analysis_case_executor.py",
    "services/api/app/socai2/investigation_task_memory.py",
    "services/api/app/socai2/investigation_task_application.py",
    "services/api/app/socai2/case_history_memory.json",
    "services/api/app/socai2/case_history_memory.py",
    "services/api/app/socai2/case_group_plan.py",
    "services/api/app/socai2/investigation_periodic.py",
    "services/api/app/socai2/response_advice.py",
    "services/api/app/socai2/response_advice_schema.py",
    "services/api/app/socai2/response_advice_catalog.py",
    "services/api/app/socai2/case_attack_chain.py",
    "services/api/app/socai2/case_attack_attck.py",
    "services/api/app/socai2/alert_attck.py",
    "services/api/app/socai2/attck_data/enterprise-17.1.json",
    "services/api/app/socai2/attck_data/LICENSE.txt",
    "services/api/app/socai2/case_attack_store.py",
    "services/api/app/socai2/case_attack_focus.py",
    "services/api/app/socai2/experience_publication.py",
    "services/api/app/socai2/experience_recommendations.py",
    "services/api/app/socai2/case_report_editions.py",
    "services/api/app/socai2/case_report_sections.py",
    "services/api/app/socai2/case_report_review.py",
    "services/api/app/socai2/case_attack_carry.py",
    "services/api/app/socai2/case_attack_assessment.py",
    "services/api/app/socai2/investigation_feedback_review.py",
    "services/api/app/socai2/case_attack_review.py",
    "services/api/app/socai2/response_advice_sources.py",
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
    "services/api/app/socai2/response_advice_generation.py",
    "services/api/app/socai2/response_advice_alert.py",
    "services/api/app/socai2/response_advice_incident.py",
    "services/api/app/socai2/response_advice_case.py",
    "services/api/app/socai2/response_advice_operations.py",
    "services/api/app/socai2/response_advice_runtime.py",
    "services/api/investigation_http/external_routes/response_advice.py",
    "services/api/investigation_http/external_routes/experiences.py",
    "services/api/app/socai2/membership_review.py",
    "services/api/app/socai2/membership_cases.py",
    "services/api/app/socai2/membership_contracts.py",
    "services/api/app/socai2/membership_history.py",
    "services/api/app/socai2/membership_impact.py",
    "services/api/investigation_http/external_routes/membership.py",
    "services/api/investigation_http/external_routes/clues.py",
    "services/api/app/socai2/clue_contracts.py",
    "services/api/app/socai2/clue_search.py",
    "services/api/investigation_http/external_routes/risk_levels.py",
    "services/api/investigation_http/external_routes/joint.py",
    "services/api/app/socai2/risk_contracts.py",
    "services/api/app/socai2/joint_contracts.py",
    "services/api/app/socai2/risk_projection.py",
    "services/api/app/socai2/risk_rules.py",
    "services/api/app/socai2/risk_reads.py",
    "services/api/app/socai2/joint_candidates.py",
    "services/api/app/socai2/joint_service.py",
    "services/api/app/socai2/joint_model.py",
    "services/api/app/socai2/joint_worker.py",
    "services/api/app/socai2/risk_runtime.py",
    "services/api/app/socai2/asset_context.py",
    "services/api/app/socai2/case_knowledge_ledger.py",
    "services/api/app/socai2/knowledge_answer.py",
    "services/api/app/socai2/knowledge_channels.py",
    "services/api/app/socai2/knowledge_ledger.py",
    "services/api/app/socai2/knowledge_context.py",
    "services/api/app/socai2/incident_knowledge.py",
    "services/api/app/socai2/asset_platform.py",
    "services/api/app/socai2/exploration_matching.py",
    "services/api/app/socai2/exploration-query.json",
    "services/api/app/socai2/change_stream.py",
    "services/api/app/socai2/change_work.py",
    "services/api/app/socai2/change_reader.py",
    "services/api/app/socai2/analysis_status.py",
    "services/api/app/socai2/analysis_tasks.py",
    "services/api/investigation_http/ports.py",
    "services/api/investigation_http/analysis_task_contracts.py",
    "services/api/investigation_http/adapters/analysis_tasks.py",
    "services/api/investigation_http/external_routes/analysis_tasks.py",
    "services/api/investigation_http/change_contracts.py",
    "services/api/investigation_http/external_routes/updates.py",
    "services/api/investigation_http/main.py",
    "services/fusion/app/main.py",
    "services/fusion/app/services/socai2_analysis_tasks.py",
}


def investigation_files(archive):
    files = {}
    for member in archive:
        if member.isdir():
            continue
        path = Path(member.name)
        if (not member.isfile() or path.is_absolute() or member.name in files
                or path.as_posix() != member.name or any(part.startswith(".") for part in path.parts)):
            raise ValueError("Unexpected member in investigation release")
        if member.name not in INVESTIGATION_FILES:
            if not any(path.is_relative_to(root) for root in INVESTIGATION_ROOTS):
                raise ValueError("Source outside investigation roots")
            if path.suffix not in {".py", ".sql", ".json"} and path.name != "LICENSE.txt":
                continue
        files[member.name] = archive.extractfile(member).read()
    if (INVESTIGATION_FILES | REQUIRED_RUNTIME) - files.keys():
        raise ValueError("Incomplete investigation release")
    return files


def build_investigation(commit, output):
    """Collect only Git objects at the named full HEAD, never local overlay files."""
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("A full investigation commit is required")
    head = subprocess.check_output(["git", "rev-parse", "--verify", "HEAD"], cwd=ROOT, text=True).strip()
    if commit != head:
        raise ValueError("Investigation commit differs from HEAD")
    raw = subprocess.check_output(
        ["git", "archive", "--format=tar", commit, "--", *INVESTIGATION_ROOTS, *sorted(INVESTIGATION_FILES)],
        cwd=ROOT,
    )
    with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
        files = investigation_files(archive)
    output = Path(output).resolve()
    directory = output / f"investigation-{commit}"
    manifest = {
        "format": "socai2.investigation-release.v2",
        "release": directory.name,
        "source_commit": commit,
        "files": {name: {"sha256": sha256(body), "bytes": len(body), "mode": "0644"}
                  for name, body in sorted(files.items())},
    }
    files["manifest.json"] = (json.dumps(manifest, indent=2) + "\n").encode()
    return write_archive(output, directory, files)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--profile")
    mode.add_argument("--investigation-commit")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if bool(args.investigation_commit) != (args.output is not None):
        parser.error("--output is required only with --investigation-commit")
    print(build(args.profile) if args.profile else build_investigation(args.investigation_commit, args.output))
