"""Install/verify V1.2 reader dependencies using one explicit deployment profile."""

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

import tomllib

HERE = Path(__file__).resolve().parent
ENTRIES = {"initialize": "init_socai2_v1_2_reader.sql",
           "upgrade": "upgrade_socai2_v1_2_reader.sql", "verify": "verify_socai2_v1_2_reader.sql",
           "enable-api": "api_read_access_20261108.sql",
           "initialize-current": "init_socai2_current_reader.sql",
           "remove-unused-graph": "remove_unused_graph_table.sql",
           "analysis-lifecycle": "analysis_lifecycle.sql", "analysis-ingress": "analysis_ingress_access.sql", "case-allocation": "case_allocation.sql",
           "fusion-support": "fusion_public_support_20261115.sql", "fusion-dlq-coordinates": "fusion_dead_letter_coordinates.sql",
           "lake-alert-receipts": "lake_alert_receipts.sql",
           "lake-alert-deliveries": "lake_alert_deliveries.sql", "subject-risk": "subject_risk.sql",
           "analysis-task-times": "analysis_task_times.sql", "business-verdict": "business_verdict.sql",
           "run-escalation-decision": "run_escalation_decision.sql",
           "human-assessment": "human_assessment.sql", "response-advice": "response_advice.sql",
           "baseline-basis": "baseline_basis.sql", "memory-events": "memory_events.sql",
           "knowledge-revisions": "knowledge_revisions.sql", "membership": "membership.sql",
           "membership-reviews": "membership_reviews.sql", "change-events": "change_events.sql",
           "incident-initial-wait": "incident_initial_wait.sql",
           "analysis-subject-guard": "analysis_subject_guard.sql", "case-membership": "case_membership.sql",
           "platform-detection": "platform_detection.sql", "clue-index": "clue_index.sql",
           "asset-findings": "asset_findings.sql", "knowledge-use": "knowledge_use.sql", "risk-levels": "risk_levels.sql", "incident-risk": "incident_risk.sql", "joint-candidates": "joint_candidates.sql", "joint-runs": "joint_runs.sql",
           "first-assessment": "first_assessment.sql", "case-preparation": "case_preparation.sql", "investigation-plan": "investigation_plan.sql", "case-scope": "case_scope.sql", "case-plan-starts": "case_plan_starts.sql", "confirmed-scope": "confirmed_scope.sql", "confirmed-followup": "confirmed_followup.sql"}
GRAPH_MIGRATION = "../../services/api/migrations/127_socai2_remove_unused_graph_table.sql"
ANALYSIS_MIGRATION = "../../services/api/migrations/128_socai2_analysis_lifecycle.sql"
CASE_MIGRATION = "../../services/api/migrations/129_socai2_case_allocation.sql"
LAKE_MIGRATION = "../../services/api/migrations/130_socai2_lake_alert_receipts.sql"
LAKE_DELIVERY_MIGRATION = "../../services/api/migrations/131_socai2_lake_alert_deliveries.sql"
RISK_MIGRATION = "../../services/api/migrations/132_socai2_subject_risk.sql"
RISK_INGRESS_MIGRATION = "../../services/api/migrations/136_socai2_subject_risk_ingress.sql"
TASK_TIMES_MIGRATION = "../../services/api/migrations/133_socai2_analysis_task_times.sql"
VERDICT_MIGRATION = "../../services/api/migrations/134_socai2_business_verdict.sql"
ESCALATION_MIGRATION = "../../services/api/migrations/135_socai2_run_escalation_decision.sql"
HUMAN_MIGRATION = "../../services/api/migrations/137_socai2_human_assessment.sql"
CASE_MEMBERSHIP_MIGRATION = "../../services/api/migrations/147_socai2_case_membership.sql"
PLATFORM_DETECTION_MIGRATION = "../../services/api/migrations/148_socai2_platform_detection.sql"
RISK_LEVELS_MIGRATION = "../../services/api/migrations/152_socai2_risk_levels.sql"
CONFIRMED_FOLLOWUP_MIGRATION = "../../services/api/migrations/161_socai2_confirmed_followup.sql"
CONFIRMED_SCOPE_MIGRATION = "../../services/api/migrations/160_socai2_confirmed_scope.sql"
CASE_PLAN_STARTS_MIGRATION = "../../services/api/migrations/159_socai2_case_plan_starts.sql"
CASE_SCOPE_MIGRATION = "../../services/api/migrations/158_socai2_case_scope.sql"
INVESTIGATION_PLAN_MIGRATION = "../../services/api/migrations/157_socai2_investigation_plan.sql"
CASE_PREPARATION_MIGRATION = "../../services/api/migrations/156_socai2_case_preparation.sql"
FIRST_ASSESSMENT_MIGRATION = "../../services/api/migrations/155_socai2_first_assessment.sql"
JOINT_RUNS_MIGRATION = "../../services/api/migrations/154_socai2_joint_runs.sql"
JOINT_CANDIDATES_MIGRATION = "../../services/api/migrations/153_socai2_joint_candidates.sql"
INCIDENT_RISK_MIGRATION = "../../services/api/migrations/152b_socai2_incident_risk.sql"
KNOWLEDGE_USE_MIGRATION = "../../services/api/migrations/151_socai2_knowledge_use.sql"
ASSET_FINDINGS_MIGRATION = "../../services/api/migrations/150_socai2_asset_findings.sql"
CLUE_INDEX_MIGRATION = "../../services/api/migrations/149_socai2_clue_index.sql"
SUBJECT_GUARD_MIGRATION = "../../services/api/migrations/146_socai2_analysis_subject_guard.sql"
INITIAL_WAIT_MIGRATION = "../../services/api/migrations/145_socai2_incident_initial_wait.sql"
CHANGES_MIGRATION = "../../services/api/migrations/144_socai2_change_events.sql"
REVIEWS_MIGRATION = "../../services/api/migrations/143_socai2_membership_reviews.sql"
MEMBERSHIP_MIGRATION = "../../services/api/migrations/142_socai2_membership.sql"
KNOWLEDGE_MIGRATION = "../../services/api/migrations/141_socai2_knowledge_revisions.sql"
MEMORY_MIGRATION = "../../services/api/migrations/140_socai2_memory_events.sql"
BASIS_MIGRATION = "../../services/api/migrations/139_socai2_baseline_basis.sql"
ADVICE_MIGRATION = "../../services/api/migrations/138_socai2_response_advice.sql"


def render(name, parents=()):
    """Inline repository-owned includes so local/SSH/container psql sees identical SQL."""
    increments = {GRAPH_MIGRATION, ANALYSIS_MIGRATION, CASE_MIGRATION, LAKE_MIGRATION,
                  LAKE_DELIVERY_MIGRATION, RISK_MIGRATION, RISK_INGRESS_MIGRATION,
                  TASK_TIMES_MIGRATION, VERDICT_MIGRATION, ESCALATION_MIGRATION, HUMAN_MIGRATION, ADVICE_MIGRATION,
                  BASIS_MIGRATION, MEMORY_MIGRATION, KNOWLEDGE_MIGRATION, MEMBERSHIP_MIGRATION, REVIEWS_MIGRATION,
                  CHANGES_MIGRATION, INITIAL_WAIT_MIGRATION, SUBJECT_GUARD_MIGRATION, CASE_MEMBERSHIP_MIGRATION,
                  PLATFORM_DETECTION_MIGRATION, CLUE_INDEX_MIGRATION, ASSET_FINDINGS_MIGRATION, KNOWLEDGE_USE_MIGRATION, RISK_LEVELS_MIGRATION, INCIDENT_RISK_MIGRATION, JOINT_CANDIDATES_MIGRATION, JOINT_RUNS_MIGRATION,
                  FIRST_ASSESSMENT_MIGRATION, CASE_PREPARATION_MIGRATION, INVESTIGATION_PLAN_MIGRATION, CASE_SCOPE_MIGRATION, CASE_PLAN_STARTS_MIGRATION, CONFIRMED_SCOPE_MIGRATION, CONFIRMED_FOLLOWUP_MIGRATION}
    if (not re.fullmatch(r"[a-z0-9_]+\.sql", name) and name not in increments) or name in parents:
        raise ValueError("invalid_sql_include")
    lines = []
    for line in (HERE / name).read_text(encoding="utf-8").splitlines():
        if line.startswith("\\ir "):
            lines.append(render(line.removeprefix("\\ir ").strip(), (*parents, name)))
        else:
            lines.append(line)
    return "\n".join(lines) + "\n"


def load_profile(path):
    with Path(path).open("rb") as f:
        cfg = tomllib.load(f)
    if set(cfg) - {"cleanup", "analysis", "analysis_ingress"} != {"database", "admin_role", "function_owner", "reader_role", "timeout_seconds", "psql_argv", "environment", "transport"}:
        raise ValueError("reader_install_configuration_incomplete")
    if "cleanup" in cfg:
        cleanup = cfg["cleanup"]
        if (not isinstance(cleanup, dict) or set(cleanup) != {"lock_timeout_seconds", "statement_timeout_seconds"}
                or any(type(v) is not int or v <= 0 for v in cleanup.values())):
            raise ValueError("reader_cleanup_limits_invalid")
    if "analysis" in cfg:
        value = cfg["analysis"]
        if (not isinstance(value, dict) or set(value) != {"writer_role", "lock_timeout_seconds", "statement_timeout_seconds"}
                or not isinstance(value["writer_role"], str) or not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", value["writer_role"])
                or any(type(value[k]) is not int or value[k] <= 0 for k in ("lock_timeout_seconds", "statement_timeout_seconds"))):
            raise ValueError("analysis_migration_configuration_invalid")
    if "analysis_ingress" in cfg:
        value = cfg["analysis_ingress"]
        if (not isinstance(value, dict) or set(value) != {"role", "lock_timeout_seconds", "statement_timeout_seconds"}
                or not isinstance(value["role"], str) or not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", value["role"])
                or any(type(value[k]) is not int or value[k] <= 0 for k in ("lock_timeout_seconds", "statement_timeout_seconds"))):
            raise ValueError("analysis_ingress_configuration_invalid")
    for key in ("database", "admin_role", "function_owner", "reader_role"):
        if not isinstance(cfg[key], str) or not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", cfg[key]):
            raise ValueError("reader_install_identifier_invalid")
    if type(cfg["timeout_seconds"]) is not int or cfg["timeout_seconds"] <= 0:
        raise ValueError("reader_install_timeout_invalid")
    if not isinstance(cfg["psql_argv"], list) or not cfg["psql_argv"] or not all(isinstance(x, str) and x for x in cfg["psql_argv"]):
        raise ValueError("reader_install_command_invalid")
    allowed = {"PGHOST", "PGHOSTADDR", "PGPORT", "PGSSLMODE", "PGPASSFILE"}
    if not isinstance(cfg["environment"], dict) or set(cfg["environment"]) - allowed:
        raise ValueError("reader_install_environment_invalid")
    if not all(isinstance(x, str) for x in cfg["environment"].values()):
        raise ValueError("reader_install_environment_invalid")
    command, env = cfg["psql_argv"], cfg["environment"]
    if cfg["transport"] == "docker_socket":
        # Explicit container and its local socket; no inherited Docker context/host.
        if len(command) != 8 or command[1] != "--context" or command[3:5] != ["exec", "-i"] or command[6:] != ["psql", "-XwAtq"] or env:
            raise ValueError("reader_install_container_target_incomplete")
    elif cfg["transport"] == "libpq":
        if not {"PGHOST", "PGPORT", "PGSSLMODE", "PGPASSFILE"} <= set(env) or not all(env.values()):
            raise ValueError("reader_install_libpq_target_incomplete")
        if len(command) != 3 or command[1:] != ["-X", "-w"] or not env["PGPORT"].isdigit():
            raise ValueError("reader_install_libpq_target_invalid")
        if env["PGSSLMODE"] not in {"require", "disable"}:
            raise ValueError("reader_install_tls_configuration_invalid")
    else:
        raise ValueError("reader_install_transport_invalid")
    return cfg


def sql_variables(cfg, mode):
    """Use the same validated variables for native execution and offline rendering."""
    if mode in {"initialize-current", "remove-unused-graph"} and "cleanup" not in cfg:
        raise ValueError("reader_cleanup_limits_required")
    if mode in {"initialize-current", "analysis-lifecycle", "case-allocation", "lake-alert-receipts", "lake-alert-deliveries",
                "subject-risk", "analysis-task-times", "business-verdict", "run-escalation-decision",
                "human-assessment", "response-advice", "baseline-basis", "memory-events", "knowledge-revisions", "membership", "membership-reviews", "change-events",
                "incident-initial-wait", "analysis-subject-guard", "case-membership", "platform-detection", "clue-index", "asset-findings", "knowledge-use", "risk-levels", "incident-risk", "joint-candidates", "joint-runs", "first-assessment", "case-preparation", "investigation-plan", "case-scope", "case-plan-starts", "confirmed-scope", "confirmed-followup"} and "analysis" not in cfg:
        raise ValueError("analysis_migration_configuration_required")
    if mode in {"analysis-ingress", "fusion-support", "fusion-dlq-coordinates", "lake-alert-receipts", "lake-alert-deliveries"} and "analysis_ingress" not in cfg:
        raise ValueError("analysis_ingress_configuration_required")
    variables = {"ON_ERROR_STOP": "1", "expected_database": cfg["database"],
                 "reader_role": cfg["reader_role"], "function_owner": cfg["function_owner"]}
    if "cleanup" in cfg:
        variables.update(cleanup_lock_timeout=str(cfg["cleanup"]["lock_timeout_seconds"]) + "s",
                         cleanup_statement_timeout=str(cfg["cleanup"]["statement_timeout_seconds"]) + "s")
    if "analysis" in cfg:
        variables.update(analysis_writer_role=cfg["analysis"]["writer_role"],
                         analysis_lock_timeout=str(cfg["analysis"]["lock_timeout_seconds"]) + "s",
                         analysis_statement_timeout=str(cfg["analysis"]["statement_timeout_seconds"]) + "s")
    if "analysis_ingress" in cfg:
        variables.update(analysis_ingress_role=cfg["analysis_ingress"]["role"],
                         analysis_ingress_lock_timeout=str(cfg["analysis_ingress"]["lock_timeout_seconds"]) + "s",
                         analysis_ingress_statement_timeout=str(cfg["analysis_ingress"]["statement_timeout_seconds"]) + "s")
    return variables


def execute(cfg, mode):
    command = [*cfg["psql_argv"], "-U", cfg["admin_role"], "-d", cfg["database"]]
    for name, value in sql_variables(cfg, mode).items():
        command += ["-v", name + "=" + value]
    # Never inherit a different PG target/password from the parent environment.
    environment = {k: v for k, v in os.environ.items() if not k.startswith(("PG", "DOCKER_"))}
    environment.update(cfg["environment"])
    return subprocess.run(command, input=render(ENTRIES[mode]), text=True, env=environment,
                          check=False, timeout=cfg["timeout_seconds"], capture_output=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=ENTRIES)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--print-sql", action="store_true")
    args = parser.parse_args()
    cfg = load_profile(args.profile)
    if args.print_sql:
        sys.stdout.write(render(ENTRIES[args.mode]))
        return 0
    result = execute(cfg, args.mode)
    sys.stdout.write(result.stdout)
    sys.stderr.write(result.stderr)
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
