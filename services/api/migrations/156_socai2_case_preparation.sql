DO $preflight$
BEGIN
 IF current_database() IS DISTINCT FROM current_setting('socai2.migration.expected_database',true)
    OR to_regclass('public.aisoc_schema_migrations') IS NULL THEN
  RAISE EXCEPTION 'case_preparation_target_mismatch';
 END IF;
 PERFORM pg_advisory_xact_lock(hashtext('socai2'),hashtext('schema-initialization'));
 IF NOT EXISTS (SELECT FROM public.aisoc_schema_migrations WHERE name='155_socai2_first_assessment.sql') THEN
  RAISE EXCEPTION 'case_preparation_baseline_missing';
 END IF;
END $preflight$;


CREATE TABLE IF NOT EXISTS socai2.case_preparations (
 tenant_id uuid NOT NULL, case_id uuid NOT NULL, scope_version integer NOT NULL CHECK (scope_version > 0),
 scope jsonb NOT NULL, status text NOT NULL DEFAULT 'pending', actor_id uuid NOT NULL,
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY (tenant_id,case_id,scope_version),
 FOREIGN KEY (tenant_id,case_id) REFERENCES socai2.cases(tenant_id,id)
);
CREATE INDEX IF NOT EXISTS case_preparation_pending ON socai2.case_preparations(tenant_id,created_at)
 WHERE status='pending';
ALTER TABLE socai2.case_preparations ENABLE ROW LEVEL SECURITY;
ALTER TABLE socai2.case_preparations FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_scope ON socai2.case_preparations;
CREATE POLICY tenant_scope ON socai2.case_preparations USING (tenant_id=public.current_tenant_id())
 WITH CHECK (tenant_id=public.current_tenant_id());

INSERT INTO public.aisoc_schema_migrations(name)
VALUES ('156_socai2_case_preparation.sql') ON CONFLICT (name) DO NOTHING;
