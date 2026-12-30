DO $preflight$
BEGIN
 IF current_database() IS DISTINCT FROM current_setting('socai2.migration.expected_database',true)
    OR to_regclass('public.aisoc_schema_migrations') IS NULL THEN
  RAISE EXCEPTION 'asset_findings_target_mismatch';
 END IF;
 PERFORM pg_advisory_xact_lock(hashtext('socai2'),hashtext('schema-initialization'));
 IF NOT EXISTS (SELECT FROM public.aisoc_schema_migrations WHERE name='149_socai2_clue_index.sql') THEN
  RAISE EXCEPTION 'asset_findings_baseline_missing';
 END IF;
END $preflight$;


CREATE TABLE IF NOT EXISTS socai2.asset_finding_queries (
 tenant_id uuid NOT NULL, id uuid NOT NULL, run_id uuid NOT NULL, step_id uuid NOT NULL,
 subject_kind text NOT NULL, subject_id uuid NOT NULL, material_version text NOT NULL,
 target_ref text NOT NULL, as_of timestamptz NOT NULL, input_digest text NOT NULL,
 scope jsonb NOT NULL, target jsonb NOT NULL, queried_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 receipt jsonb, completed_at timestamptz,
 PRIMARY KEY (tenant_id,id), UNIQUE (tenant_id,run_id,step_id,target_ref),
 FOREIGN KEY (tenant_id,run_id,step_id) REFERENCES socai2.run_steps(tenant_id,run_id,id),
 CHECK ((completed_at IS NULL)=(receipt IS NULL))
);
CREATE INDEX IF NOT EXISTS asset_finding_subject
 ON socai2.asset_finding_queries(tenant_id,subject_kind,subject_id,material_version,target_ref);

CREATE TABLE IF NOT EXISTS socai2.asset_identity_links (
 tenant_id uuid NOT NULL, query_id uuid NOT NULL, target_ref text NOT NULL,
 local_asset_id uuid NOT NULL, instance text NOT NULL, platform_asset_id text NOT NULL,
 valid_from timestamptz NOT NULL, valid_to timestamptz, evidence jsonb NOT NULL, digest text NOT NULL,
 PRIMARY KEY (tenant_id,query_id,digest),
 FOREIGN KEY (tenant_id,query_id) REFERENCES socai2.asset_finding_queries(tenant_id,id)
);
CREATE INDEX IF NOT EXISTS asset_identity_target
 ON socai2.asset_identity_links(tenant_id,target_ref,valid_from,valid_to);

CREATE TABLE IF NOT EXISTS socai2.asset_finding_refs (
 tenant_id uuid NOT NULL, id uuid NOT NULL, query_id uuid NOT NULL,
 finding_key text NOT NULL, snapshot_digest text NOT NULL, snapshot jsonb NOT NULL,
 evidence_refs jsonb NOT NULL, observed_at timestamptz, severity text, applicability text NOT NULL,
 PRIMARY KEY (tenant_id,id), UNIQUE (tenant_id,query_id,finding_key,snapshot_digest),
 FOREIGN KEY (tenant_id,query_id) REFERENCES socai2.asset_finding_queries(tenant_id,id)
);
CREATE INDEX IF NOT EXISTS asset_finding_observed
 ON socai2.asset_finding_refs(tenant_id,query_id,observed_at);

DO $policies$
DECLARE rel text;
BEGIN
 FOREACH rel IN ARRAY ARRAY['asset_finding_queries','asset_identity_links','asset_finding_refs']
 LOOP
  EXECUTE format('ALTER TABLE socai2.%I ENABLE ROW LEVEL SECURITY',rel);
  EXECUTE format('ALTER TABLE socai2.%I FORCE ROW LEVEL SECURITY',rel);
  EXECUTE format('DROP POLICY IF EXISTS tenant_scope ON socai2.%I',rel);
  EXECUTE format('CREATE POLICY tenant_scope ON socai2.%I USING (tenant_id=public.current_tenant_id())
                  WITH CHECK (tenant_id=public.current_tenant_id())',rel);
 END LOOP;
END $policies$;

INSERT INTO public.aisoc_schema_migrations(name)
VALUES ('150_socai2_asset_findings.sql') ON CONFLICT (name) DO NOTHING;
