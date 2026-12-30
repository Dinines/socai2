-- Independent advice lifecycle, including Case judgments without a model Run.
-- The installer sets the target and timeouts and owns the transaction.
DO $preflight$
BEGIN
  IF current_database() IS DISTINCT FROM current_setting('socai2.migration.expected_database', true)
     OR to_regclass('public.aisoc_schema_migrations') IS NULL THEN
    RAISE EXCEPTION 'response_advice_migration_target_mismatch';
  END IF;
  PERFORM pg_advisory_xact_lock(hashtext('socai2'), hashtext('schema-initialization'));
  IF NOT EXISTS (SELECT FROM public.aisoc_schema_migrations WHERE name='137_socai2_human_assessment.sql') THEN
    RAISE EXCEPTION 'response_advice_requires_human_assessment';
  END IF;
END $preflight$;

CREATE TABLE IF NOT EXISTS socai2.response_advice_tasks (
  tenant_id uuid NOT NULL REFERENCES public.tenants(id),
  id uuid NOT NULL,
  subject_type text NOT NULL CHECK (subject_type IN ('alert','incident','case')),
  subject_id uuid NOT NULL,
  version_id uuid NOT NULL,
  schema_version text NOT NULL CHECK (btrim(schema_version)<>''),
  source jsonb NOT NULL CHECK (jsonb_typeof(source)='object'),
  state text NOT NULL DEFAULT 'queued' CHECK (state IN ('queued','running','completed','failed','unknown','skipped')),
  attempt integer NOT NULL DEFAULT 0 CHECK (attempt>=0),
  created_at timestamptz NOT NULL,
  updated_at timestamptz NOT NULL,
  error_code text,
  PRIMARY KEY (tenant_id,id),
  UNIQUE (tenant_id,subject_type,subject_id,version_id,schema_version),
  CONSTRAINT response_advice_source_binding CHECK (
    source->>'subject_type' IS NOT DISTINCT FROM subject_type
    AND source->>'subject_id' IS NOT DISTINCT FROM subject_id::text
    AND (CASE WHEN subject_type='case' THEN source->>'assessment_id' ELSE source->>'result_id' END)
        IS NOT DISTINCT FROM version_id::text
  )
);
CREATE INDEX IF NOT EXISTS response_advice_queued ON socai2.response_advice_tasks
  (tenant_id,created_at,id) WHERE state='queued';

CREATE TABLE IF NOT EXISTS socai2.response_advice_attempts (
  tenant_id uuid NOT NULL,
  task_id uuid NOT NULL,
  attempt integer NOT NULL CHECK (attempt>0),
  started_at timestamptz NOT NULL,
  ended_at timestamptz,
  state text NOT NULL CHECK (state IN ('running','completed','failed','unknown','skipped')),
  request jsonb,
  receipt jsonb,
  advice jsonb,
  sha256 text,
  error_code text,
  PRIMARY KEY (tenant_id,task_id,attempt),
  FOREIGN KEY (tenant_id,task_id) REFERENCES socai2.response_advice_tasks(tenant_id,id),
  CONSTRAINT response_advice_completed_artifact CHECK (
    (state='completed' AND advice IS NOT NULL AND jsonb_typeof(advice)='object'
      AND sha256 IS NOT NULL AND sha256 ~ '^[0-9a-f]{64}$')
    OR (state<>'completed' AND advice IS NULL AND sha256 IS NULL)
  )
);

DO $rls$
DECLARE tab text;
BEGIN
  FOREACH tab IN ARRAY ARRAY['response_advice_tasks','response_advice_attempts'] LOOP
    EXECUTE format('ALTER TABLE socai2.%I ENABLE ROW LEVEL SECURITY', tab);
    EXECUTE format('ALTER TABLE socai2.%I FORCE ROW LEVEL SECURITY', tab);
    EXECUTE format('DROP POLICY IF EXISTS tenant_scope ON socai2.%I', tab);
    EXECUTE format('CREATE POLICY tenant_scope ON socai2.%I USING (tenant_id=public.current_tenant_id()) WITH CHECK (tenant_id=public.current_tenant_id())', tab);
  END LOOP;
END $rls$;

INSERT INTO public.aisoc_schema_migrations(name) VALUES ('138_socai2_response_advice.sql') ON CONFLICT (name) DO NOTHING;
