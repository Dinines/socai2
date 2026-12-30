DO $preflight$
BEGIN
 IF current_database() IS DISTINCT FROM current_setting('socai2.migration.expected_database',true)
    OR to_regclass('public.aisoc_schema_migrations') IS NULL THEN
  RAISE EXCEPTION 'risk_levels_target_mismatch';
 END IF;
 PERFORM pg_advisory_xact_lock(hashtext('socai2'),hashtext('schema-initialization'));
 IF NOT EXISTS (SELECT FROM public.aisoc_schema_migrations WHERE name='152_socai2_risk_levels.sql') THEN
  RAISE EXCEPTION 'risk_levels_baseline_missing';
 END IF;
END $preflight$;

CREATE OR REPLACE FUNCTION socai2.queue_incident_risk() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
 t uuid := coalesce(NEW.tenant_id,OLD.tenant_id);
 targets uuid[];
 target uuid;
 task text := 'grade';
 origin text := TG_TABLE_NAME||':'||pg_current_xact_id()::text;
BEGIN
 IF t IS DISTINCT FROM public.current_tenant_id() THEN
   RAISE EXCEPTION 'risk_scope_mismatch';
 END IF;
 IF TG_TABLE_NAME='incident_alerts' THEN
   targets:=ARRAY[OLD.incident_id,NEW.incident_id];
 ELSIF TG_TABLE_NAME='incidents' THEN
   IF (OLD.severity_override,coalesce(OLD.risk_metadata->>'manual_severity_revision','0'))
      IS NOT DISTINCT FROM (NEW.severity_override,coalesce(NEW.risk_metadata->>'manual_severity_revision','0'))
      THEN RETURN NULL; END IF;
   targets:=ARRAY[NEW.id];
 ELSIF TG_TABLE_NAME='risk_work' THEN
   IF TG_OP='INSERT' AND NEW.source LIKE 'expiry:%' THEN RETURN NULL; END IF;
   targets:=ARRAY(SELECT incident_id FROM socai2.incident_alerts
                  WHERE tenant_id=t AND alert_id=NEW.subject_id);
 ELSIF TG_TABLE_NAME='risk_versions' THEN
   targets:=ARRAY[NEW.subject_id];
   task:='escalate';
   origin:='risk:'||NEW.revision::text;
 ELSE
   SELECT 'diagnosis:'||d.id::text INTO origin FROM socai2.incidents i
    JOIN socai2.incident_diagnoses d ON (d.tenant_id,d.incident_id,d.id)=(i.tenant_id,i.id,i.latest_diagnosis_id)
    JOIN socai2.runs r ON (r.tenant_id,r.incident_id,r.id)=(d.tenant_id,d.incident_id,d.source_run_id)
    WHERE i.tenant_id=t AND i.id=NEW.subject_id AND r.id=NEW.run_id
      AND r.kind='incident_diagnosis' AND r.state='completed' AND d.state='completed';
   IF origin IS NULL THEN RETURN NULL; END IF;
   targets:=ARRAY[NEW.subject_id];
   task:='escalate';
 END IF;
 FOR target IN SELECT id FROM socai2.incidents WHERE tenant_id=t AND id=ANY(targets) ORDER BY id FOR UPDATE
 LOOP
   INSERT INTO socai2.risk_work(tenant_id,kind,subject_id,action,source)
   VALUES(t,'incident',target,task,origin) ON CONFLICT DO NOTHING;
 END LOOP;
 RETURN NULL;
END $$;
REVOKE ALL ON FUNCTION socai2.queue_incident_risk() FROM PUBLIC;
CREATE OR REPLACE TRIGGER incident_risk_member AFTER INSERT OR UPDATE OR DELETE ON socai2.incident_alerts
 FOR EACH ROW EXECUTE FUNCTION socai2.queue_incident_risk();
CREATE OR REPLACE TRIGGER incident_risk_manual AFTER UPDATE OF severity_override,risk_metadata ON socai2.incidents
 FOR EACH ROW EXECUTE FUNCTION socai2.queue_incident_risk();
CREATE OR REPLACE TRIGGER incident_risk_alert AFTER INSERT OR UPDATE OF finished_at ON socai2.risk_work
 FOR EACH ROW WHEN (NEW.kind='alert' AND NEW.action='grade') EXECUTE FUNCTION socai2.queue_incident_risk();
CREATE OR REPLACE TRIGGER incident_risk_published AFTER INSERT ON socai2.risk_versions
 FOR EACH ROW WHEN (NEW.kind='incident') EXECUTE FUNCTION socai2.queue_incident_risk();
CREATE OR REPLACE TRIGGER incident_risk_diagnosis AFTER UPDATE OF outcome ON socai2.analysis_attempts
 FOR EACH ROW WHEN (NEW.subject_type='incident' AND NEW.kind='incident_diagnosis' AND NEW.outcome='completed')
 EXECUTE FUNCTION socai2.queue_incident_risk();

INSERT INTO public.aisoc_schema_migrations(name)
VALUES ('152b_socai2_incident_risk.sql') ON CONFLICT (name) DO NOTHING;
