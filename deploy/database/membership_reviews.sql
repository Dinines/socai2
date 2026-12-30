\set ON_ERROR_STOP on
BEGIN;
SELECT set_config('socai2.migration.expected_database', :'expected_database', true);
SELECT set_config('lock_timeout', :'analysis_lock_timeout', true);
SELECT set_config('statement_timeout', :'analysis_statement_timeout', true);
SELECT EXISTS (SELECT FROM pg_roles WHERE rolname=:'analysis_writer_role'
 AND NOT (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb))
 AND :'analysis_writer_role'<>:'reader_role' AS review_ready \gset
\if :review_ready
\ir ../../services/api/migrations/143_socai2_membership_reviews.sql
REVOKE ALL ON socai2.membership_reviews FROM PUBLIC, :"reader_role", :"analysis_writer_role";
GRANT SELECT ON socai2.membership_reviews TO :"reader_role";
GRANT SELECT,INSERT ON socai2.membership_reviews TO :"analysis_writer_role";
GRANT INSERT ON socai2.membership_history,socai2.membership_changes TO :"analysis_writer_role";
GRANT UPDATE(unlinked_at) ON socai2.membership_history TO :"analysis_writer_role";
GRANT SELECT ON socai2.activities,socai2.activity_targets TO :"analysis_writer_role";
GRANT SELECT(id,tenant_id) ON public.users TO :"analysis_writer_role";
-- Include the existing allocator, question journal and subject update dependencies
-- even when upgrading a reader installation without the full processing profile.
GRANT UPDATE(row_version) ON socai2.alerts TO :"analysis_writer_role";
GRANT INSERT,DELETE,UPDATE(incident_id) ON socai2.incident_alerts TO :"analysis_writer_role";
GRANT INSERT,UPDATE ON socai2.incidents,socai2.cases TO :"analysis_writer_role";
GRANT INSERT ON socai2.case_alerts,socai2.case_incidents,socai2.artifacts,
 socai2.activities,socai2.activity_targets TO :"analysis_writer_role";
\else
DO $failure$ BEGIN RAISE EXCEPTION 'membership_review_writer_role_invalid'; END $failure$;
\endif
COMMIT;
