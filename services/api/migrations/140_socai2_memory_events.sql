-- R2b. Existing snapshots and activity receipts stay immutable. After DDL,
-- run investigation_memory_store.migrate_tenant_memory in each tenant.
DO $preflight$
BEGIN
 IF current_database() IS DISTINCT FROM current_setting('socai2.migration.expected_database',true)
    OR to_regclass('public.aisoc_schema_migrations') IS NULL THEN
  RAISE EXCEPTION 'memory_events_migration_target_mismatch';
 END IF;
 PERFORM pg_advisory_xact_lock(hashtext('socai2'),hashtext('schema-initialization'));
 IF NOT EXISTS (SELECT FROM public.aisoc_schema_migrations WHERE name='139_socai2_baseline_basis.sql') THEN
  RAISE EXCEPTION 'memory_events_migration_baseline_missing';
 END IF;
END $preflight$;

CREATE TABLE IF NOT EXISTS socai2.memory_heads (
 tenant_id uuid NOT NULL, case_id uuid NOT NULL,
 last_sequence bigint NOT NULL CHECK (last_sequence>0),
 version bigint NOT NULL CHECK (version=last_sequence),
 PRIMARY KEY (tenant_id,case_id),
 FOREIGN KEY (tenant_id,case_id) REFERENCES socai2.cases(tenant_id,id)
);
CREATE TABLE IF NOT EXISTS socai2.memory_events (
 tenant_id uuid NOT NULL, case_id uuid NOT NULL,
 sequence bigint NOT NULL CHECK (sequence>0),
 artifact_id uuid NOT NULL, kind text NOT NULL, recorded_at timestamptz NOT NULL,
 actor_id uuid, question_id uuid, versions jsonb NOT NULL,
 affected_question_ids uuid[] NOT NULL, content_json jsonb NOT NULL,
 source_refs jsonb NOT NULL, operation_key uuid, incident_id uuid,
 activity_id uuid, request_hash text,
 PRIMARY KEY (tenant_id,case_id,sequence),
 UNIQUE (tenant_id,case_id,artifact_id),
 FOREIGN KEY (tenant_id,case_id,artifact_id) REFERENCES socai2.artifacts(tenant_id,case_id,id),
 FOREIGN KEY (tenant_id,activity_id) REFERENCES socai2.activities(tenant_id,id),
 FOREIGN KEY (tenant_id,case_id) REFERENCES socai2.memory_heads(tenant_id,case_id),
 CHECK (CASE WHEN kind='material_revision' THEN
            operation_key IS NULL AND incident_id IS NULL AND activity_id IS NULL AND request_hash IS NULL
        WHEN kind='incident_inflow' THEN
            operation_key IS NOT NULL AND incident_id IS NOT NULL AND activity_id IS NULL AND request_hash IS NULL
        ELSE kind IN ('opened','assigned','answered','corrected')
            AND operation_key IS NOT NULL AND incident_id IS NULL AND activity_id IS NOT NULL
            AND request_hash IS NOT NULL AND request_hash ~ '^[a-f0-9]{64}$' END)
);
CREATE UNIQUE INDEX IF NOT EXISTS memory_event_command ON socai2.memory_events
 (tenant_id,case_id,operation_key) WHERE activity_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS memory_event_inflow ON socai2.memory_events
 (tenant_id,case_id,operation_key,incident_id) WHERE incident_id IS NOT NULL;
ALTER TABLE socai2.memory_heads ENABLE ROW LEVEL SECURITY;
ALTER TABLE socai2.memory_heads FORCE ROW LEVEL SECURITY;
ALTER TABLE socai2.memory_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE socai2.memory_events FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_scope ON socai2.memory_heads;
CREATE POLICY tenant_scope ON socai2.memory_heads
 USING (tenant_id=public.current_tenant_id()) WITH CHECK (tenant_id=public.current_tenant_id());
DROP POLICY IF EXISTS tenant_scope ON socai2.memory_events;
CREATE POLICY tenant_scope ON socai2.memory_events
 USING (tenant_id=public.current_tenant_id()) WITH CHECK (tenant_id=public.current_tenant_id());
INSERT INTO public.aisoc_schema_migrations(name)
VALUES ('140_socai2_memory_events.sql') ON CONFLICT (name) DO NOTHING;
