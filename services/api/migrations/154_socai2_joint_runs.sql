DO $preflight$
BEGIN
 IF current_database() IS DISTINCT FROM current_setting('socai2.migration.expected_database',true)
    OR to_regclass('public.aisoc_schema_migrations') IS NULL THEN
  RAISE EXCEPTION 'joint_candidates_target_mismatch';
 END IF;
 PERFORM pg_advisory_xact_lock(hashtext('socai2'),hashtext('schema-initialization'));
 IF NOT EXISTS (SELECT FROM public.aisoc_schema_migrations WHERE name='153_socai2_joint_candidates.sql') THEN
  RAISE EXCEPTION 'joint_candidates_baseline_missing';
 END IF;
END $preflight$;


CREATE TABLE IF NOT EXISTS socai2.joint_runs (
 tenant_id uuid NOT NULL, run_id uuid NOT NULL, anchor_id uuid NOT NULL,
 operation_key text NOT NULL, intent text NOT NULL, actor_id uuid NOT NULL,
 snapshot jsonb NOT NULL, status text NOT NULL DEFAULT 'pending',
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 request_id uuid, request jsonb, dispatched_at timestamptz, receipt jsonb,
 findings jsonb NOT NULL DEFAULT '[]', reason text, changed_ids uuid[] NOT NULL DEFAULT '{}',
 finished_at timestamptz,
 PRIMARY KEY(tenant_id,run_id), UNIQUE(tenant_id,operation_key),
 CHECK(status IN ('pending','not_sent','unknown','failed','succeeded'))
);
CREATE INDEX IF NOT EXISTS joint_pending ON socai2.joint_runs(tenant_id,created_at) WHERE status='pending';
CREATE TABLE IF NOT EXISTS socai2.joint_members (
 tenant_id uuid NOT NULL, run_id uuid NOT NULL, incident_id uuid NOT NULL,
 version text NOT NULL, scope_token text, sources jsonb NOT NULL,
 PRIMARY KEY(tenant_id,run_id,incident_id),
 FOREIGN KEY(tenant_id,run_id) REFERENCES socai2.joint_runs(tenant_id,run_id)
);
CREATE INDEX IF NOT EXISTS joint_member_history ON socai2.joint_members(tenant_id,incident_id,run_id);

DO $policies$
DECLARE rel text;
BEGIN
 FOREACH rel IN ARRAY ARRAY['joint_members','joint_runs']
 LOOP
  EXECUTE format('ALTER TABLE socai2.%I ENABLE ROW LEVEL SECURITY',rel);
  EXECUTE format('ALTER TABLE socai2.%I FORCE ROW LEVEL SECURITY',rel);
  EXECUTE format('DROP POLICY IF EXISTS tenant_scope ON socai2.%I',rel);
  EXECUTE format('CREATE POLICY tenant_scope ON socai2.%I USING (tenant_id=public.current_tenant_id())
                  WITH CHECK (tenant_id=public.current_tenant_id())',rel);
 END LOOP;
END $policies$;

INSERT INTO public.aisoc_schema_migrations(name)
VALUES ('154_socai2_joint_runs.sql') ON CONFLICT (name) DO NOTHING;
