\set ON_ERROR_STOP on
BEGIN;
SELECT set_config('socai2.migration.expected_database', :'expected_database', true);
SELECT set_config('lock_timeout', :'analysis_lock_timeout', true);
SELECT set_config('statement_timeout', :'analysis_statement_timeout', true);
\if :{?analysis_ingress_role}
\set initial_ingress :analysis_ingress_role
\else
\set initial_ingress :analysis_writer_role
\endif
SELECT count(*)=count(DISTINCT rolname) AND count(*)=CASE WHEN :'initial_ingress'=:'analysis_writer_role' THEN 2 ELSE 3 END
 AND :'initial_ingress'<>:'reader_role' AS initial_wait_ready FROM pg_roles
 WHERE rolname IN (:'reader_role',:'analysis_writer_role',:'initial_ingress')
 AND NOT (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb) \gset
\if :initial_wait_ready
\ir ../../services/api/migrations/145_socai2_incident_initial_wait.sql
REVOKE ALL ON socai2.incident_initial_waits FROM PUBLIC, :"reader_role", :"analysis_writer_role", :"initial_ingress";
GRANT SELECT ON socai2.incident_initial_waits TO :"reader_role", :"analysis_writer_role";
GRANT UPDATE(ready_at,reason_code) ON socai2.incident_initial_waits TO :"analysis_writer_role";
GRANT EXECUTE ON FUNCTION socai2.register_initial_wait(uuid,uuid,integer,text[])
 TO :"initial_ingress", :"analysis_writer_role";
GRANT EXECUTE ON FUNCTION socai2.initial_wait_reason(uuid,uuid,timestamptz) TO :"analysis_writer_role";
\else
DO $failure$ BEGIN RAISE EXCEPTION 'incident_initial_wait_roles_invalid'; END $failure$;
\endif
COMMIT;
