\set ON_ERROR_STOP on
BEGIN;
SELECT set_config('socai2.migration.expected_database', :'expected_database', true);
SELECT set_config('lock_timeout', :'analysis_lock_timeout', true);
SELECT set_config('statement_timeout', :'analysis_statement_timeout', true);
\ir ../../services/api/migrations/151_socai2_knowledge_use.sql
REVOKE ALL ON socai2.knowledge_queries,socai2.context_items,socai2.knowledge_uses
 FROM PUBLIC, :"reader_role", :"analysis_writer_role";
GRANT SELECT ON socai2.knowledge_queries,socai2.context_items,socai2.knowledge_uses TO :"reader_role";
GRANT SELECT,INSERT ON socai2.knowledge_queries,socai2.context_items,socai2.knowledge_uses TO :"analysis_writer_role";
GRANT UPDATE (status,plan,history,updated_at) ON socai2.knowledge_queries TO :"analysis_writer_role";
COMMIT;
