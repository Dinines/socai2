-- New dedicated database only. Frozen V1 followed by the same guarded increment.
\set ON_ERROR_STOP on
SELECT current_database() = :'expected_database' AS current_target_matches \gset
\if :current_target_matches
\ir init_socai2_v1.sql
\ir remove_unused_graph_table.sql
\ir analysis_lifecycle.sql
\ir case_allocation.sql
\ir subject_risk.sql
\ir analysis_task_times.sql
\ir business_verdict.sql
\ir run_escalation_decision.sql
\ir human_assessment.sql
\ir response_advice.sql
\ir baseline_basis.sql
\ir memory_events.sql
\ir knowledge_revisions.sql
\ir membership.sql
\ir membership_reviews.sql
\ir change_events.sql
\ir incident_initial_wait.sql
\ir analysis_subject_guard.sql
\ir case_membership.sql
\ir platform_detection.sql
\ir clue_index.sql
\ir asset_findings.sql
\ir knowledge_use.sql
\ir risk_levels.sql
\ir incident_risk.sql
\ir joint_candidates.sql
\ir joint_runs.sql
\ir first_assessment.sql
\ir case_preparation.sql
\ir investigation_plan.sql
\ir case_scope.sql
\ir case_plan_starts.sql
\ir confirmed_scope.sql
\ir confirmed_followup.sql
\if :{?analysis_ingress_role}
\ir lake_alert_receipts.sql
\ir lake_alert_deliveries.sql
\endif
\else
DO $failure$ BEGIN RAISE EXCEPTION 'current_install_target_mismatch'; END $failure$;
\endif
