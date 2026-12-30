\set ON_ERROR_STOP on
BEGIN;
SELECT set_config('socai2.migration.expected_database', :'expected_database', true);
SELECT set_config('lock_timeout', :'analysis_lock_timeout', true);
SELECT set_config('statement_timeout', :'analysis_statement_timeout', true);
\if :{?analysis_ingress_role}
\set membership_writer :analysis_ingress_role
\else
\set membership_writer :analysis_writer_role
\endif
SELECT EXISTS (SELECT FROM pg_roles WHERE rolname=:'membership_writer'
 AND NOT (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb))
 AND :'membership_writer'<>:'reader_role' AS membership_ready \gset
\if :membership_ready
\ir ../../services/api/migrations/142_socai2_membership.sql
REVOKE ALL ON socai2.membership_decisions,socai2.membership_history,
 socai2.membership_changes,socai2.membership_conflicts
 FROM PUBLIC, :"reader_role", :"analysis_writer_role", :"membership_writer";
GRANT SELECT ON socai2.membership_decisions,socai2.membership_history,
 socai2.membership_changes,socai2.membership_conflicts TO :"reader_role", :"analysis_writer_role";
GRANT SELECT,INSERT ON socai2.membership_decisions,socai2.membership_history,
 socai2.membership_changes,socai2.membership_conflicts TO :"membership_writer";
\else
DO $failure$ BEGIN RAISE EXCEPTION 'membership_ingress_role_invalid'; END $failure$;
\endif
COMMIT;
