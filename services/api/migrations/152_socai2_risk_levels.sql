DO $preflight$
BEGIN
 IF current_database() IS DISTINCT FROM current_setting('socai2.migration.expected_database',true)
    OR to_regclass('public.aisoc_schema_migrations') IS NULL THEN
  RAISE EXCEPTION 'risk_levels_target_mismatch';
 END IF;
 PERFORM pg_advisory_xact_lock(hashtext('socai2'),hashtext('schema-initialization'));
 IF NOT EXISTS (SELECT FROM public.aisoc_schema_migrations WHERE name='151_socai2_knowledge_use.sql') THEN
  RAISE EXCEPTION 'risk_levels_baseline_missing';
 END IF;
END $preflight$;


CREATE TABLE IF NOT EXISTS socai2.risk_work (
 tenant_id uuid NOT NULL, id uuid NOT NULL DEFAULT gen_random_uuid(), kind text NOT NULL,
 subject_id uuid NOT NULL, action text NOT NULL, source text NOT NULL,
 due_at timestamptz NOT NULL DEFAULT clock_timestamp(), attempts integer NOT NULL DEFAULT 0,
 error text, finished_at timestamptz, created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(tenant_id,id), UNIQUE(tenant_id,kind,subject_id,action,source)
);
CREATE INDEX IF NOT EXISTS risk_due ON socai2.risk_work(tenant_id,due_at) WHERE finished_at IS NULL;

CREATE TABLE IF NOT EXISTS socai2.risk_versions (
 tenant_id uuid NOT NULL, kind text NOT NULL, subject_id uuid NOT NULL, revision bigint NOT NULL,
 is_current boolean NOT NULL, level text CHECK(level IN ('high','medium','low')), rule_id text,
 assessed_at timestamptz NOT NULL, valid_until timestamptz NOT NULL,
 dependencies jsonb NOT NULL, policy jsonb NOT NULL, gaps jsonb NOT NULL,
 previous_revision bigint, changes jsonb NOT NULL,
 PRIMARY KEY(tenant_id,kind,subject_id,revision)
);
CREATE UNIQUE INDEX IF NOT EXISTS risk_current ON socai2.risk_versions(tenant_id,kind,subject_id) WHERE is_current;

CREATE TABLE IF NOT EXISTS socai2.risk_factors (
 tenant_id uuid NOT NULL, kind text NOT NULL, subject_id uuid NOT NULL, revision bigint NOT NULL,
 key text NOT NULL, role text NOT NULL, effect text NOT NULL, reason text NOT NULL, refs jsonb NOT NULL,
 PRIMARY KEY(tenant_id,kind,subject_id,revision,key),
 FOREIGN KEY(tenant_id,kind,subject_id,revision) REFERENCES socai2.risk_versions
);

CREATE OR REPLACE FUNCTION socai2.queue_alert_risk() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE target uuid;
BEGIN
 IF NEW.tenant_id IS DISTINCT FROM public.current_tenant_id() THEN
   RAISE EXCEPTION 'risk_scope_mismatch';
 END IF;
 IF TG_TABLE_NAME='alerts' THEN
   IF TG_OP='UPDATE' AND (OLD.latest_material_id,OLD.latest_triage_id,OLD.latest_feedback_id)
      IS NOT DISTINCT FROM (NEW.latest_material_id,NEW.latest_triage_id,NEW.latest_feedback_id) THEN RETURN NEW; END IF;
   target:=NEW.id;
 ELSIF TG_TABLE_NAME='asset_finding_queries' THEN
   IF NEW.subject_kind='alert' THEN target:=NEW.subject_id; END IF;
 ELSE
   SELECT subject_id INTO target FROM socai2.asset_finding_queries
   WHERE tenant_id=NEW.tenant_id AND id=NEW.query_id AND subject_kind='alert';
 END IF;
 IF target IS NOT NULL THEN
   INSERT INTO socai2.risk_work(tenant_id,kind,subject_id,action,source)
   VALUES(NEW.tenant_id,'alert',target,'grade',TG_TABLE_NAME||':'||pg_current_xact_id()::text)
   ON CONFLICT DO NOTHING;
 END IF;
 RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION socai2.queue_alert_risk() FROM PUBLIC;
CREATE OR REPLACE TRIGGER alert_risk AFTER INSERT OR UPDATE OF latest_material_id,latest_triage_id,latest_feedback_id
 ON socai2.alerts FOR EACH ROW EXECUTE FUNCTION socai2.queue_alert_risk();
CREATE OR REPLACE TRIGGER query_risk AFTER INSERT OR UPDATE ON socai2.asset_finding_queries
 FOR EACH ROW EXECUTE FUNCTION socai2.queue_alert_risk();
CREATE OR REPLACE TRIGGER finding_risk AFTER INSERT OR UPDATE ON socai2.asset_finding_refs
 FOR EACH ROW EXECUTE FUNCTION socai2.queue_alert_risk();

DO $policies$
DECLARE rel text;
BEGIN
 FOREACH rel IN ARRAY ARRAY['risk_work','risk_versions','risk_factors']
 LOOP
  EXECUTE format('ALTER TABLE socai2.%I ENABLE ROW LEVEL SECURITY',rel);
  EXECUTE format('ALTER TABLE socai2.%I FORCE ROW LEVEL SECURITY',rel);
  EXECUTE format('DROP POLICY IF EXISTS tenant_scope ON socai2.%I',rel);
  EXECUTE format('CREATE POLICY tenant_scope ON socai2.%I USING (tenant_id=public.current_tenant_id())
                  WITH CHECK (tenant_id=public.current_tenant_id())',rel);
 END LOOP;
END $policies$;

INSERT INTO public.aisoc_schema_migrations(name)
VALUES ('152_socai2_risk_levels.sql') ON CONFLICT (name) DO NOTHING;
