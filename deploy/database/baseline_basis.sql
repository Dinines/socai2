\set ON_ERROR_STOP on
BEGIN;
SELECT set_config('socai2.migration.expected_database', :'expected_database', true);
SELECT set_config('lock_timeout', :'analysis_lock_timeout', true);
SELECT set_config('statement_timeout', :'analysis_statement_timeout', true);
\ir ../../services/api/migrations/139_socai2_baseline_basis.sql
REVOKE ALL ON socai2.baseline_source_revisions FROM PUBLIC, :"reader_role", :"analysis_writer_role";
GRANT SELECT ON socai2.baseline_source_revisions TO :"reader_role", :"analysis_writer_role";
REVOKE ALL ON FUNCTION socai2.basis_generation(uuid,text,uuid), socai2.baseline_member_basis(uuid,uuid),
 socai2.baseline_bound_context(uuid,uuid), socai2.baseline_queries_match(uuid,uuid,jsonb),
 socai2.baseline_relevant_findings(jsonb,text[]), socai2.baseline_write_freshness(uuid,uuid),
 socai2.baseline_incident_issue(uuid,uuid,jsonb,jsonb), socai2.lock_baseline_basis(uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION socai2.basis_generation(uuid,text,uuid), socai2.baseline_member_basis(uuid,uuid),
 socai2.baseline_bound_context(uuid,uuid), socai2.baseline_queries_match(uuid,uuid,jsonb),
 socai2.baseline_relevant_findings(jsonb,text[]), socai2.baseline_write_freshness(uuid,uuid),
 socai2.baseline_incident_issue(uuid,uuid,jsonb,jsonb), socai2.baseline_input_freshness(uuid,uuid)
 TO :"reader_role", :"analysis_writer_role";
GRANT EXECUTE ON FUNCTION socai2.lock_baseline_basis(uuid,uuid) TO :"analysis_writer_role";
COMMIT;
