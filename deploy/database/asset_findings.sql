\set ON_ERROR_STOP on
BEGIN;
SELECT set_config('socai2.migration.expected_database', :'expected_database', true);
SELECT set_config('lock_timeout', :'analysis_lock_timeout', true);
SELECT set_config('statement_timeout', :'analysis_statement_timeout', true);
\ir ../../services/api/migrations/150_socai2_asset_findings.sql
REVOKE ALL ON socai2.asset_finding_queries,socai2.asset_identity_links,socai2.asset_finding_refs
 FROM PUBLIC, :"reader_role", :"analysis_writer_role";
GRANT SELECT ON socai2.asset_finding_queries,socai2.asset_identity_links,socai2.asset_finding_refs TO :"reader_role";
GRANT SELECT,INSERT ON socai2.asset_finding_queries,socai2.asset_identity_links,socai2.asset_finding_refs TO :"analysis_writer_role";
GRANT UPDATE (receipt,completed_at) ON socai2.asset_finding_queries TO :"analysis_writer_role";
SELECT to_regclass('public.asset_vulnerabilities') IS NOT NULL AS has_local_findings \gset
\if :has_local_findings
GRANT SELECT ON public.asset_vulnerabilities TO :"analysis_writer_role";
\endif
COMMIT;
