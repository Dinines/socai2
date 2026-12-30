-- First assignment only. Existing links stay authoritative and acquire no synthetic history.
DO $preflight$
BEGIN
 IF current_database() IS DISTINCT FROM current_setting('socai2.migration.expected_database',true)
    OR to_regclass('public.aisoc_schema_migrations') IS NULL THEN
  RAISE EXCEPTION 'membership_migration_target_mismatch';
 END IF;
 PERFORM pg_advisory_xact_lock(hashtext('socai2'),hashtext('schema-initialization'));
 IF NOT EXISTS (SELECT FROM public.aisoc_schema_migrations WHERE name='141_socai2_knowledge_revisions.sql') THEN
  RAISE EXCEPTION 'membership_migration_baseline_missing';
 END IF;
END $preflight$;

-- The last committed change is the scope version. Numbering starts with the
-- first observed change after installation, including on pre-existing incidents.
CREATE TABLE IF NOT EXISTS socai2.membership_changes (
 tenant_id uuid NOT NULL, incident_id uuid NOT NULL,
 member_version bigint NOT NULL CHECK (member_version>0), alert_id uuid NOT NULL,
 change_kind text NOT NULL CHECK (change_kind='added'),
 changed_at timestamptz NOT NULL, outcome_changed boolean NOT NULL,
 PRIMARY KEY (tenant_id,incident_id,member_version),
 UNIQUE (tenant_id,incident_id,member_version,alert_id),
 FOREIGN KEY (tenant_id,incident_id) REFERENCES socai2.incidents(tenant_id,id),
 FOREIGN KEY (tenant_id,alert_id) REFERENCES socai2.alerts(tenant_id,id)
);
CREATE TABLE IF NOT EXISTS socai2.membership_history (
 tenant_id uuid NOT NULL, alert_id uuid NOT NULL, incident_id uuid NOT NULL,
 member_version bigint NOT NULL, membership_id uuid NOT NULL,
 linked_at timestamptz NOT NULL, unlinked_at timestamptz CHECK (unlinked_at>=linked_at),
 PRIMARY KEY (tenant_id,incident_id,member_version,alert_id),
 FOREIGN KEY (tenant_id,incident_id,member_version,alert_id)
   REFERENCES socai2.membership_changes(tenant_id,incident_id,member_version,alert_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS membership_history_one_open
 ON socai2.membership_history(tenant_id,alert_id) WHERE unlinked_at IS NULL;
CREATE TABLE IF NOT EXISTS socai2.membership_decisions (
 tenant_id uuid NOT NULL, alert_id uuid NOT NULL, material_id uuid NOT NULL, artifact_id uuid NOT NULL,
 incident_id uuid NOT NULL, member_version bigint NOT NULL, rule_version text NOT NULL CHECK (btrim(rule_version)<>''),
 action text NOT NULL CHECK (action IN ('new_incident','join')),
 report jsonb NOT NULL CHECK (jsonb_typeof(report)='object' AND report ?& ARRAY['incoming','reasons','candidates']),
 received_at timestamptz NOT NULL, decided_at timestamptz NOT NULL,
 alert_task_id uuid NOT NULL, incident_task_id uuid,
 PRIMARY KEY (tenant_id,alert_id),
 CHECK ((action='new_incident')=(incident_task_id IS NOT NULL)),
 FOREIGN KEY (tenant_id,alert_id,material_id) REFERENCES socai2.alert_materials(tenant_id,alert_id,id),
 FOREIGN KEY (tenant_id,alert_id,artifact_id) REFERENCES socai2.artifacts(tenant_id,alert_id,id),
 FOREIGN KEY (tenant_id,incident_id,member_version,alert_id)
   REFERENCES socai2.membership_history(tenant_id,incident_id,member_version,alert_id),
 FOREIGN KEY (tenant_id,alert_task_id) REFERENCES socai2.analysis_tasks(tenant_id,id),
 FOREIGN KEY (tenant_id,incident_task_id) REFERENCES socai2.analysis_tasks(tenant_id,id)
);
-- Also applies to old identities without a recorded decision. Never store a
-- second alert body or advance the material pointer to represent a conflict.
CREATE TABLE IF NOT EXISTS socai2.membership_conflicts (
 tenant_id uuid NOT NULL, alert_id uuid NOT NULL, material_id uuid NOT NULL, artifact_id uuid NOT NULL,
 first_content_digest text NOT NULL, content_digest text NOT NULL CHECK (content_digest<>first_content_digest),
 source_reference jsonb NOT NULL CHECK (jsonb_typeof(source_reference)='object'), received_at timestamptz NOT NULL,
 PRIMARY KEY (tenant_id,alert_id,content_digest),
 FOREIGN KEY (tenant_id,alert_id,material_id) REFERENCES socai2.alert_materials(tenant_id,alert_id,id),
 FOREIGN KEY (tenant_id,alert_id,artifact_id) REFERENCES socai2.artifacts(tenant_id,alert_id,id)
);
DO $policies$
DECLARE rel text;
BEGIN
 FOREACH rel IN ARRAY ARRAY['membership_decisions','membership_history','membership_changes','membership_conflicts']
 LOOP
  EXECUTE format('ALTER TABLE socai2.%I ENABLE ROW LEVEL SECURITY',rel);
  EXECUTE format('ALTER TABLE socai2.%I FORCE ROW LEVEL SECURITY',rel);
  EXECUTE format('DROP POLICY IF EXISTS tenant_scope ON socai2.%I',rel);
  EXECUTE format('CREATE POLICY tenant_scope ON socai2.%I USING (tenant_id=public.current_tenant_id())
                  WITH CHECK (tenant_id=public.current_tenant_id())',rel);
 END LOOP;
END $policies$;
INSERT INTO public.aisoc_schema_migrations(name)
VALUES ('142_socai2_membership.sql') ON CONFLICT (name) DO NOTHING;
