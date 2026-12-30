\set ON_ERROR_STOP on
BEGIN;
SELECT set_config('socai2.migration.expected_database', :'expected_database', true);
SELECT set_config('lock_timeout', :'analysis_lock_timeout', true);
SELECT set_config('statement_timeout', :'analysis_statement_timeout', true);
\if :{?analysis_ingress_role}
\set detection_writer :analysis_ingress_role
\else
\set detection_writer :analysis_writer_role
\endif
SELECT EXISTS (SELECT FROM pg_roles WHERE rolname=:'detection_writer'
 AND NOT (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb))
 AND :'detection_writer'<>:'reader_role' AS detection_ready \gset
\if :detection_ready
\ir ../../services/api/migrations/148_socai2_platform_detection.sql
REVOKE ALL ON socai2.ingress_versions,socai2.platform_detection_deliveries,
 socai2.platform_detection_receipts,socai2.platform_detection_sources
 FROM PUBLIC, :"reader_role", :"analysis_writer_role", :"detection_writer";
GRANT SELECT ON socai2.ingress_versions,socai2.platform_detection_deliveries,
 socai2.platform_detection_receipts,socai2.platform_detection_sources TO :"reader_role", :"analysis_writer_role";
GRANT SELECT,INSERT ON socai2.ingress_versions,socai2.platform_detection_deliveries TO :"detection_writer";
\else
DO $failure$ BEGIN RAISE EXCEPTION 'detection_ingress_role_invalid'; END $failure$;
\endif
COMMIT;
