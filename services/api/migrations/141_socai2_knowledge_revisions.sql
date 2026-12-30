-- Explicit lifecycle transitions for a public document row (= one chunk).
-- No changes to the upstream store. Revision zero is the original publication.
DO $preflight$
BEGIN
 IF current_database() IS DISTINCT FROM current_setting('socai2.migration.expected_database',true)
    OR to_regclass('public.aisoc_schema_migrations') IS NULL THEN
  RAISE EXCEPTION 'knowledge_migration_target_mismatch';
 END IF;
 PERFORM pg_advisory_xact_lock(hashtext('socai2'),hashtext('schema-initialization'));
 IF NOT EXISTS (SELECT FROM public.aisoc_schema_migrations WHERE name='140_socai2_memory_events.sql') THEN
  RAISE EXCEPTION 'knowledge_migration_baseline_missing';
 END IF;
END $preflight$;

CREATE TABLE IF NOT EXISTS socai2.knowledge_revisions (
 tenant_id uuid NOT NULL, document_id uuid NOT NULL,
 revision bigint NOT NULL CHECK(revision>0), available boolean NOT NULL,
 changed_at timestamptz NOT NULL DEFAULT clock_timestamp(), operation_key uuid NOT NULL,
 source_version text NOT NULL CHECK (source_version ~ '^[a-f0-9]{64}$'),
 PRIMARY KEY (tenant_id,document_id,revision), UNIQUE (tenant_id,operation_key)
);
ALTER TABLE socai2.knowledge_revisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE socai2.knowledge_revisions FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_scope ON socai2.knowledge_revisions;
CREATE POLICY tenant_scope ON socai2.knowledge_revisions
 USING (tenant_id=public.current_tenant_id()) WITH CHECK (tenant_id=public.current_tenant_id());
INSERT INTO public.aisoc_schema_migrations(name)
VALUES ('141_socai2_knowledge_revisions.sql') ON CONFLICT (name) DO NOTHING;
