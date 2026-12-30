DO $preflight$
BEGIN
 IF current_database() IS DISTINCT FROM current_setting('socai2.migration.expected_database',true)
    OR to_regclass('public.aisoc_schema_migrations') IS NULL THEN
  RAISE EXCEPTION 'joint_candidates_target_mismatch';
 END IF;
 PERFORM pg_advisory_xact_lock(hashtext('socai2'),hashtext('schema-initialization'));
 IF NOT EXISTS (SELECT FROM public.aisoc_schema_migrations WHERE name='152b_socai2_incident_risk.sql') THEN
  RAISE EXCEPTION 'joint_candidates_baseline_missing';
 END IF;
END $preflight$;


CREATE TABLE IF NOT EXISTS socai2.joint_work (
 tenant_id uuid NOT NULL, incident_id uuid NOT NULL, generation bigint NOT NULL DEFAULT 1,
 processed bigint NOT NULL DEFAULT 0, policy jsonb, refreshed_at timestamptz,
 PRIMARY KEY(tenant_id,incident_id)
);
CREATE TABLE IF NOT EXISTS socai2.joint_candidates (
 tenant_id uuid NOT NULL, left_id uuid NOT NULL, right_id uuid NOT NULL,
 revision bigint NOT NULL, is_current boolean NOT NULL, status text NOT NULL,
 left_version text NOT NULL, right_version text NOT NULL, policy jsonb NOT NULL,
 evidence jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(tenant_id,left_id,right_id,revision),
 CHECK(left_id < right_id), CHECK(status IN ('candidate','weak','excluded'))
);
CREATE UNIQUE INDEX IF NOT EXISTS joint_current ON socai2.joint_candidates(tenant_id,left_id,right_id) WHERE is_current;
CREATE INDEX IF NOT EXISTS joint_reverse ON socai2.joint_candidates(tenant_id,right_id) WHERE is_current;

CREATE OR REPLACE FUNCTION socai2.queue_joint() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE target uuid;
BEGIN
 IF NEW.tenant_id IS DISTINCT FROM public.current_tenant_id() THEN
   RAISE EXCEPTION 'joint_scope_mismatch';
 END IF;
 IF TG_TABLE_NAME='incidents' THEN target:=NEW.id;
 ELSE target:=NEW.subject_id;
 END IF;
 INSERT INTO socai2.joint_work(tenant_id,incident_id) VALUES(NEW.tenant_id,target)
 ON CONFLICT(tenant_id,incident_id) DO UPDATE SET generation=socai2.joint_work.generation+1;
 RETURN NULL;
END $$;
REVOKE ALL ON FUNCTION socai2.queue_joint() FROM PUBLIC;
-- 152b emits incident invalidations in the writer transaction even without risk consumption.
CREATE OR REPLACE TRIGGER joint_dirty AFTER INSERT ON socai2.risk_work
 FOR EACH ROW WHEN (NEW.kind='incident' AND NEW.action='grade') EXECUTE FUNCTION socai2.queue_joint();
CREATE OR REPLACE TRIGGER joint_subject AFTER INSERT OR UPDATE OF latest_diagnosis_id ON socai2.incidents
 FOR EACH ROW EXECUTE FUNCTION socai2.queue_joint();

DO $policies$
DECLARE rel text;
BEGIN
 FOREACH rel IN ARRAY ARRAY['joint_work','joint_candidates']
 LOOP
  EXECUTE format('ALTER TABLE socai2.%I ENABLE ROW LEVEL SECURITY',rel);
  EXECUTE format('ALTER TABLE socai2.%I FORCE ROW LEVEL SECURITY',rel);
  EXECUTE format('DROP POLICY IF EXISTS tenant_scope ON socai2.%I',rel);
  EXECUTE format('CREATE POLICY tenant_scope ON socai2.%I USING (tenant_id=public.current_tenant_id())
                  WITH CHECK (tenant_id=public.current_tenant_id())',rel);
 END LOOP;
END $policies$;

INSERT INTO public.aisoc_schema_migrations(name)
VALUES ('153_socai2_joint_candidates.sql') ON CONFLICT (name) DO NOTHING;
