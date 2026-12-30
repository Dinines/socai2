DO $preflight$
BEGIN
 IF current_database() IS DISTINCT FROM current_setting('socai2.migration.expected_database',true)
    OR to_regclass('public.aisoc_schema_migrations') IS NULL THEN
  RAISE EXCEPTION 'clue_index_target_mismatch';
 END IF;
 PERFORM pg_advisory_xact_lock(hashtext('socai2'),hashtext('schema-initialization'));
 IF NOT EXISTS (SELECT FROM public.aisoc_schema_migrations WHERE name='148_socai2_platform_detection.sql') THEN
  RAISE EXCEPTION 'clue_index_baseline_missing';
 END IF;
END $preflight$;

CREATE TABLE IF NOT EXISTS socai2.clue_index_coverage (
 tenant_id uuid NOT NULL, alert_id uuid NOT NULL, material_id uuid NOT NULL,
 extractor_version text NOT NULL CHECK (btrim(extractor_version)<>''),
 indexed_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY (tenant_id,alert_id,material_id),
 FOREIGN KEY (tenant_id,alert_id,material_id) REFERENCES socai2.alert_materials(tenant_id,alert_id,id)
);

CREATE TABLE IF NOT EXISTS socai2.clue_index (
 id uuid PRIMARY KEY, tenant_id uuid NOT NULL, alert_id uuid NOT NULL, material_id uuid NOT NULL,
 object_type text NOT NULL CHECK (object_type IN ('process','file','hash')),
 object_role text NOT NULL CHECK (object_role IN ('entity','ioc','both')),
 object_key text NOT NULL, namespace text NOT NULL,
 raw_value text NOT NULL, normalized_value text NOT NULL,
 source_type text NOT NULL, source_path text NOT NULL CHECK (btrim(source_path)<>''),
 attributes jsonb NOT NULL CHECK (jsonb_typeof(attributes)='object'),
 UNIQUE (tenant_id,alert_id,material_id,source_path),
 FOREIGN KEY (tenant_id,alert_id,material_id) REFERENCES socai2.clue_index_coverage(tenant_id,alert_id,material_id)
);
-- Bound index size for long paths. Always compare the full value after filtering.
CREATE INDEX IF NOT EXISTS clue_index_lookup
 ON socai2.clue_index (tenant_id,object_type,md5(normalized_value));

DO $policies$
DECLARE rel text;
BEGIN
 FOREACH rel IN ARRAY ARRAY['clue_index_coverage','clue_index']
 LOOP
  EXECUTE format('ALTER TABLE socai2.%I ENABLE ROW LEVEL SECURITY',rel);
  EXECUTE format('ALTER TABLE socai2.%I FORCE ROW LEVEL SECURITY',rel);
  EXECUTE format('DROP POLICY IF EXISTS tenant_scope ON socai2.%I',rel);
  EXECUTE format('CREATE POLICY tenant_scope ON socai2.%I USING (tenant_id=public.current_tenant_id())
                  WITH CHECK (tenant_id=public.current_tenant_id())',rel);
 END LOOP;
END $policies$;

CREATE OR REPLACE VIEW socai2.clue_index_entries WITH (security_barrier=true) AS
 SELECT o.*,a.event_time, (a.latest_material_id IS NOT DISTINCT FROM m.id) AS is_current
 FROM (
  SELECT id,tenant_id,alert_id,material_id,object_type,object_role,object_key,namespace,
         raw_value,normalized_value,source_type,source_path,attributes
    FROM socai2.alert_objects WHERE object_type IN ('host','user','ip','domain','url')
  UNION ALL
  SELECT id,tenant_id,alert_id,material_id,object_type,object_role,object_key,namespace,
         raw_value,normalized_value,source_type,source_path,attributes
    FROM socai2.clue_index
 ) o
 JOIN socai2.alert_materials m ON (m.tenant_id,m.alert_id,m.id)=(o.tenant_id,o.alert_id,o.material_id)
 JOIN socai2.alerts a ON (a.tenant_id,a.id)=(m.tenant_id,m.alert_id)
 WHERE o.tenant_id=public.current_tenant_id();

INSERT INTO public.aisoc_schema_migrations(name)
VALUES ('149_socai2_clue_index.sql') ON CONFLICT (name) DO NOTHING;
