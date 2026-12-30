-- Uses the same analysis writer and reader as the existing processing service.
\set ON_ERROR_STOP on
BEGIN;
SELECT set_config('socai2.migration.expected_database', :'expected_database', true);
SELECT set_config('lock_timeout', :'analysis_lock_timeout', true);
SELECT set_config('statement_timeout', :'analysis_statement_timeout', true);
SELECT count(*)=2 AS advice_roles_exist FROM pg_roles
 WHERE rolname IN (:'analysis_writer_role', :'reader_role')
   AND NOT (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb) \gset
\if :advice_roles_exist
\ir ../../services/api/migrations/138_socai2_response_advice.sql
GRANT USAGE ON SCHEMA socai2 TO :"analysis_writer_role", :"reader_role";
-- The consumer verifies the published pointer, evidence and input freshness
-- from its own transaction, independently of the original analysis writer.
GRANT SELECT ON socai2.alerts, socai2.alert_objects, socai2.alert_materials, socai2.alert_assessments,
  socai2.incidents, socai2.incident_alerts, socai2.incident_diagnoses, socai2.cases,
  socai2.case_assessments, socai2.case_assessment_sources, socai2.results, socai2.artifacts,
  socai2.case_incidents, socai2.tasks, socai2.task_revisions,
  socai2.case_alerts, socai2.case_assessment_members, socai2.run_members, socai2.result_members,
  socai2.runs, socai2.run_steps TO :"analysis_writer_role";
GRANT EXECUTE ON FUNCTION socai2.task_feedback_signature(jsonb) TO :"analysis_writer_role";
GRANT EXECUTE ON FUNCTION socai2.baseline_input_freshness(uuid,uuid) TO :"analysis_writer_role";
REVOKE ALL ON socai2.response_advice_tasks,socai2.response_advice_attempts
  FROM PUBLIC, :"analysis_writer_role", :"reader_role";
GRANT SELECT,INSERT,UPDATE ON socai2.response_advice_tasks,socai2.response_advice_attempts TO :"analysis_writer_role";
GRANT SELECT ON socai2.response_advice_tasks TO :"reader_role";
GRANT SELECT (tenant_id,task_id,attempt,started_at,ended_at,state,advice,sha256,error_code)
  ON socai2.response_advice_attempts TO :"reader_role";
COMMIT;
\else
ROLLBACK;
DO $failure$ BEGIN RAISE EXCEPTION 'response_advice_runtime_roles_invalid'; END $failure$;
\endif
