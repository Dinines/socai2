\set ON_ERROR_STOP on
BEGIN;
SELECT set_config('socai2.migration.expected_database', :'expected_database', true);
SELECT set_config('lock_timeout', :'analysis_lock_timeout', true);
SELECT set_config('statement_timeout', :'analysis_statement_timeout', true);
\ir ../../services/api/migrations/154_socai2_joint_runs.sql
REVOKE ALL ON socai2.joint_members,socai2.joint_runs
 FROM PUBLIC, :"reader_role", :"analysis_writer_role";
GRANT SELECT ON socai2.joint_members,socai2.joint_runs TO :"reader_role";
GRANT SELECT,INSERT ON socai2.joint_members,socai2.joint_runs TO :"analysis_writer_role";
GRANT UPDATE (status,request_id,request,dispatched_at,receipt,findings,reason,changed_ids,finished_at)
 ON socai2.joint_runs TO :"analysis_writer_role";
COMMIT;
