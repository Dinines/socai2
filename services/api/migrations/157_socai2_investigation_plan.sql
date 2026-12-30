DO $preflight$
BEGIN
 IF current_database() IS DISTINCT FROM current_setting('socai2.migration.expected_database',true)
    OR to_regclass('public.aisoc_schema_migrations') IS NULL THEN
  RAISE EXCEPTION 'investigation_plan_target_mismatch';
 END IF;
 PERFORM pg_advisory_xact_lock(hashtext('socai2'),hashtext('schema-initialization'));
 IF NOT EXISTS (SELECT FROM public.aisoc_schema_migrations WHERE name='156_socai2_case_preparation.sql') THEN
  RAISE EXCEPTION 'investigation_plan_baseline_missing';
 END IF;
END $preflight$;


CREATE TABLE IF NOT EXISTS socai2.case_investigation_plans (
 tenant_id uuid NOT NULL, case_id uuid NOT NULL, scope_version integer NOT NULL,
 plan_version integer NOT NULL CHECK (plan_version > 0),
 plan jsonb NOT NULL, evidence jsonb NOT NULL, receipt jsonb NOT NULL,
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY (tenant_id,case_id,plan_version),
 FOREIGN KEY (tenant_id,case_id) REFERENCES socai2.cases(tenant_id,id)
);
ALTER TABLE socai2.case_investigation_plans ENABLE ROW LEVEL SECURITY;
ALTER TABLE socai2.case_investigation_plans FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_scope ON socai2.case_investigation_plans;
CREATE POLICY tenant_scope ON socai2.case_investigation_plans USING (tenant_id=public.current_tenant_id())
 WITH CHECK (tenant_id=public.current_tenant_id());

INSERT INTO public.aisoc_schema_migrations(name)
VALUES ('157_socai2_investigation_plan.sql') ON CONFLICT (name) DO NOTHING;
