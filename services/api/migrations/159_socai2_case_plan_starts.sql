DO $preflight$
BEGIN
 IF current_database() IS DISTINCT FROM current_setting('socai2.migration.expected_database',true)
    OR to_regclass('public.aisoc_schema_migrations') IS NULL THEN
  RAISE EXCEPTION 'case_plan_starts_target_mismatch';
 END IF;
 PERFORM pg_advisory_xact_lock(hashtext('socai2'),hashtext('schema-initialization'));
 IF NOT EXISTS (SELECT FROM public.aisoc_schema_migrations WHERE name='158_socai2_case_scope.sql') THEN
  RAISE EXCEPTION 'case_plan_starts_baseline_missing';
 END IF;
END $preflight$;


CREATE TABLE IF NOT EXISTS socai2.case_plan_starts (
 tenant_id uuid NOT NULL, case_id uuid NOT NULL, scope_version integer NOT NULL,
 plan_version integer NOT NULL CHECK (plan_version > 0),
 task_id uuid NOT NULL, actor_id uuid NOT NULL, operation_key uuid NOT NULL,
 questions jsonb NOT NULL, report jsonb,
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY (tenant_id,task_id),
 UNIQUE (tenant_id,case_id,scope_version),
 UNIQUE (tenant_id,operation_key),
 FOREIGN KEY (tenant_id,case_id,scope_version) REFERENCES socai2.case_preparations(tenant_id,case_id,scope_version),
 FOREIGN KEY (tenant_id,case_id,plan_version) REFERENCES socai2.case_investigation_plans(tenant_id,case_id,plan_version),
 FOREIGN KEY (tenant_id,task_id) REFERENCES socai2.analysis_tasks(tenant_id,id)
);
ALTER TABLE socai2.case_plan_starts ENABLE ROW LEVEL SECURITY;
ALTER TABLE socai2.case_plan_starts FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_scope ON socai2.case_plan_starts;
CREATE POLICY tenant_scope ON socai2.case_plan_starts USING (tenant_id=public.current_tenant_id())
 WITH CHECK (tenant_id=public.current_tenant_id());

INSERT INTO public.aisoc_schema_migrations(name)
VALUES ('159_socai2_case_plan_starts.sql') ON CONFLICT (name) DO NOTHING;
