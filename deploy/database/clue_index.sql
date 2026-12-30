\set ON_ERROR_STOP on
BEGIN;
SELECT set_config('socai2.migration.expected_database', :'expected_database', true);
SELECT set_config('lock_timeout', :'analysis_lock_timeout', true);
SELECT set_config('statement_timeout', :'analysis_statement_timeout', true);
\if :{?analysis_ingress_role}
\set clue_writer :analysis_ingress_role
\else
\set clue_writer :analysis_writer_role
\endif
SELECT EXISTS (SELECT FROM pg_roles WHERE rolname=:'clue_writer'
 AND NOT (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb))
 AND :'clue_writer'<>:'reader_role' AS clue_ready \gset
\if :clue_ready
\ir ../../services/api/migrations/149_socai2_clue_index.sql
REVOKE ALL ON socai2.clue_index_coverage,socai2.clue_index,
 socai2.clue_index_entries
 FROM PUBLIC, :"reader_role", :"analysis_writer_role", :"clue_writer";
GRANT SELECT ON socai2.clue_index_coverage,socai2.clue_index,
 socai2.clue_index_entries TO :"reader_role", :"analysis_writer_role";
GRANT SELECT,INSERT ON socai2.clue_index_coverage,socai2.clue_index TO :"clue_writer";
\else
DO $failure$ BEGIN RAISE EXCEPTION 'clue_ingress_role_invalid'; END $failure$;
\endif
COMMIT;
