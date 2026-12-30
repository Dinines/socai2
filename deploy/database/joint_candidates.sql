\set ON_ERROR_STOP on
BEGIN;
SELECT set_config('socai2.migration.expected_database', :'expected_database', true);
SELECT set_config('lock_timeout', :'analysis_lock_timeout', true);
SELECT set_config('statement_timeout', :'analysis_statement_timeout', true);
\ir ../../services/api/migrations/153_socai2_joint_candidates.sql
REVOKE ALL ON socai2.joint_work,socai2.joint_candidates
 FROM PUBLIC, :"reader_role", :"analysis_writer_role";
GRANT SELECT ON socai2.joint_work,socai2.joint_candidates TO :"reader_role";
GRANT SELECT,INSERT ON socai2.joint_work,socai2.joint_candidates TO :"analysis_writer_role";
GRANT UPDATE (processed,policy,refreshed_at) ON socai2.joint_work TO :"analysis_writer_role";
GRANT UPDATE (is_current) ON socai2.joint_candidates TO :"analysis_writer_role";
COMMIT;
