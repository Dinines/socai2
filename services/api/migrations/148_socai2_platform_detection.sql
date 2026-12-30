-- The first membership decision is authoritative. A claimed new version
-- cannot replace it. Only deliveries of the same content get a receipt.
DO $preflight$
BEGIN
 IF current_database() IS DISTINCT FROM current_setting('socai2.migration.expected_database',true)
    OR to_regclass('public.aisoc_schema_migrations') IS NULL THEN
  RAISE EXCEPTION 'platform_detection_target_mismatch';
 END IF;
 PERFORM pg_advisory_xact_lock(hashtext('socai2'),hashtext('schema-initialization'));
 IF NOT EXISTS (SELECT FROM public.aisoc_schema_migrations WHERE name='147_socai2_case_membership.sql') THEN
  RAISE EXCEPTION 'platform_detection_baseline_missing';
 END IF;
END $preflight$;

CREATE TABLE IF NOT EXISTS socai2.ingress_versions (
 tenant_id uuid NOT NULL, alert_id uuid NOT NULL, receipt_id uuid NOT NULL,
 source text NOT NULL CHECK (btrim(source)<>''), connector_type text NOT NULL CHECK (btrim(connector_type)<>''),
 connector_id uuid NOT NULL, source_alert_id uuid NOT NULL, alert_version integer NOT NULL CHECK (alert_version>0),
 content_digest text NOT NULL CHECK (content_digest ~ '^[0-9a-f]{64}$'),
 PRIMARY KEY (tenant_id,alert_id),
 UNIQUE (tenant_id,receipt_id),
 UNIQUE (tenant_id,source,connector_id,source_alert_id),
 FOREIGN KEY (tenant_id,alert_id) REFERENCES socai2.membership_decisions(tenant_id,alert_id),
 FOREIGN KEY (tenant_id,alert_id,receipt_id) REFERENCES socai2.artifacts(tenant_id,alert_id,id)
);
CREATE TABLE IF NOT EXISTS socai2.platform_detection_deliveries (
 tenant_id uuid NOT NULL, delivery_id uuid NOT NULL, receipt_id uuid NOT NULL,
 PRIMARY KEY (tenant_id,delivery_id),
 FOREIGN KEY (tenant_id,receipt_id) REFERENCES socai2.ingress_versions(tenant_id,receipt_id)
);

DO $policies$
DECLARE rel text;
BEGIN
 FOREACH rel IN ARRAY ARRAY['ingress_versions','platform_detection_deliveries']
 LOOP
  EXECUTE format('ALTER TABLE socai2.%I ENABLE ROW LEVEL SECURITY',rel);
  EXECUTE format('ALTER TABLE socai2.%I FORCE ROW LEVEL SECURITY',rel);
  EXECUTE format('DROP POLICY IF EXISTS tenant_scope ON socai2.%I',rel);
  EXECUTE format('CREATE POLICY tenant_scope ON socai2.%I USING (tenant_id=public.current_tenant_id())
                  WITH CHECK (tenant_id=public.current_tenant_id())',rel);
 END LOOP;
END $policies$;

-- Explicit tenant predicate also constrains a view owned by a migration admin.
CREATE OR REPLACE VIEW socai2.platform_detection_receipts WITH (security_barrier=true) AS
 SELECT p.delivery_id,v.tenant_id,v.source,v.connector_type,v.connector_id,v.source_alert_id,
        v.alert_version,v.receipt_id,v.alert_id,d.decided_at AS accepted_at
 FROM socai2.platform_detection_deliveries p
 JOIN socai2.ingress_versions v USING (tenant_id,receipt_id)
 JOIN socai2.membership_decisions d
   ON (d.tenant_id,d.alert_id,d.artifact_id)=(v.tenant_id,v.alert_id,v.receipt_id)
 WHERE v.tenant_id=public.current_tenant_id();

-- Resolve every ordered reference from the immutable first material.
-- One row per event, irrespective of subsequent deliveries of this alert.
CREATE OR REPLACE VIEW socai2.platform_detection_sources WITH (security_barrier=true) AS
 SELECT v.tenant_id,v.alert_id,v.receipt_id,d.material_id,v.alert_version,
        m.raw_json->>'rule_id' AS rule_id,m.raw_json#>>'{raw_event,rule_version}' AS rule_version,
        s.n-1 AS source_index,r.source_event_id::uuid AS event_id,
        (s.item->>'ingest_id')::uuid AS ingest_id,r.observed_at AS occurred_at,
        s.item->>'event_index' AS event_index,s.item->>'event_document_id' AS event_document_id,
        s.item->>'raw_index' AS raw_index,s.item->>'raw_document_id' AS raw_document_id
 FROM socai2.ingress_versions v
 JOIN socai2.membership_decisions d
   ON (d.tenant_id,d.alert_id,d.artifact_id)=(v.tenant_id,v.alert_id,v.receipt_id)
 JOIN socai2.alert_materials m ON (m.tenant_id,m.alert_id,m.id)=(d.tenant_id,d.alert_id,d.material_id)
 CROSS JOIN LATERAL jsonb_array_elements(m.raw_json#>'{raw_event,detection_sources}') WITH ORDINALITY AS s(item,n)
 JOIN socai2.alert_source_refs r ON (r.tenant_id,r.alert_id,r.material_id)=(m.tenant_id,m.alert_id,m.id)
   AND r.source_event_id=m.raw_json->'source_event_ids'->>(s.n-1)::integer
   AND r.relation_kind='source_event'
 WHERE v.tenant_id=public.current_tenant_id();

INSERT INTO public.aisoc_schema_migrations(name)
VALUES ('148_socai2_platform_detection.sql') ON CONFLICT (name) DO NOTHING;
