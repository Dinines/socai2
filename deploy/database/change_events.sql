\set ON_ERROR_STOP on
BEGIN;
SELECT set_config('socai2.migration.expected_database', :'expected_database', true);
SELECT set_config('lock_timeout', :'analysis_lock_timeout', true);
SELECT set_config('statement_timeout', :'analysis_statement_timeout', true);
SELECT count(*)=2 AS change_ready FROM pg_roles
 WHERE rolname IN (:'reader_role',:'analysis_writer_role')
 AND NOT (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb) \gset
\if :change_ready
\ir ../../services/api/migrations/144_socai2_change_events.sql
REVOKE ALL ON socai2.change_streams,socai2.change_events,socai2.change_targets,
 socai2.change_offsets,socai2.change_receipts,socai2.work_changes FROM PUBLIC, :"reader_role", :"analysis_writer_role";
GRANT SELECT ON socai2.change_streams,socai2.change_events,socai2.change_targets,
 socai2.change_offsets,socai2.change_receipts,socai2.work_changes TO :"reader_role", :"analysis_writer_role";
GRANT INSERT,UPDATE(position) ON socai2.change_offsets TO :"analysis_writer_role";
GRANT INSERT,UPDATE(processed_at,reason_code,tried_at,retry_at,tries) ON socai2.change_receipts TO :"analysis_writer_role";
GRANT INSERT,UPDATE(verified_at,proof,reason_code) ON socai2.work_changes TO :"analysis_writer_role";
GRANT SELECT ON socai2.runs,socai2.artifacts,socai2.run_members,socai2.result_members,
 socai2.results,socai2.incident_diagnoses,socai2.case_assessments,socai2.case_assessment_sources
 TO :"analysis_writer_role";
\else
DO $failure$ BEGIN RAISE EXCEPTION 'change_event_roles_invalid'; END $failure$;
\endif
COMMIT;
