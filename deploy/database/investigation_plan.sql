\set ON_ERROR_STOP on
BEGIN;
SELECT set_config('socai2.migration.expected_database', :'expected_database', true);
SELECT set_config('lock_timeout', :'analysis_lock_timeout', true);
SELECT set_config('statement_timeout', :'analysis_statement_timeout', true);
\ir ../../services/api/migrations/157_socai2_investigation_plan.sql
REVOKE ALL ON socai2.case_investigation_plans
 FROM PUBLIC, :"reader_role", :"analysis_writer_role";
GRANT SELECT ON socai2.case_investigation_plans TO :"reader_role";
GRANT SELECT,INSERT ON socai2.case_investigation_plans TO :"analysis_writer_role";
COMMIT;
