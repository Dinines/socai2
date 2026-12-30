\set ON_ERROR_STOP on
BEGIN;
SELECT set_config('socai2.migration.expected_database', :'expected_database', true);
SELECT set_config('lock_timeout', :'analysis_lock_timeout', true);
SELECT set_config('statement_timeout', :'analysis_statement_timeout', true);
\ir ../../services/api/migrations/152_socai2_risk_levels.sql
REVOKE ALL ON socai2.risk_work,socai2.risk_versions,socai2.risk_factors
 FROM PUBLIC, :"reader_role", :"analysis_writer_role";
GRANT SELECT ON socai2.risk_work,socai2.risk_versions,socai2.risk_factors TO :"reader_role";
GRANT SELECT,INSERT ON socai2.risk_work,socai2.risk_versions,socai2.risk_factors TO :"analysis_writer_role";
GRANT UPDATE (attempts,error,due_at,finished_at) ON socai2.risk_work TO :"analysis_writer_role";
GRANT UPDATE (is_current) ON socai2.risk_versions TO :"analysis_writer_role";
COMMIT;
