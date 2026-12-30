-- R4c. Keep every historical journal entry and change receipt immutable.
DO $preflight$
BEGIN
 IF current_database() IS DISTINCT FROM current_setting('socai2.migration.expected_database',true)
    OR to_regclass('public.aisoc_schema_migrations') IS NULL THEN
  RAISE EXCEPTION 'case_membership_target_mismatch';
 END IF;
 PERFORM pg_advisory_xact_lock(hashtext('socai2'),hashtext('schema-initialization'));
 IF NOT EXISTS (SELECT FROM public.aisoc_schema_migrations WHERE name='146_socai2_analysis_subject_guard.sql') THEN
  RAISE EXCEPTION 'case_membership_baseline_missing';
 END IF;
END $preflight$;

ALTER TABLE socai2.memory_events DROP CONSTRAINT IF EXISTS memory_events_check;
ALTER TABLE socai2.memory_events ADD CONSTRAINT memory_events_check CHECK (
 CASE WHEN kind='material_revision' THEN
       operation_key IS NULL AND incident_id IS NULL AND activity_id IS NULL AND request_hash IS NULL
      WHEN kind IN ('incident_inflow','membership_review') THEN
       operation_key IS NOT NULL AND incident_id IS NOT NULL AND activity_id IS NULL AND request_hash IS NULL
      WHEN kind='case_membership' THEN
       operation_key IS NOT NULL AND incident_id IS NULL AND actor_id IS NOT NULL
       AND activity_id IS NULL AND request_hash IS NULL
      ELSE kind IN ('opened','assigned','answered','corrected')
       AND operation_key IS NOT NULL AND incident_id IS NULL AND activity_id IS NOT NULL
       AND request_hash IS NOT NULL AND request_hash ~ '^[a-f0-9]{64}$' END);
CREATE UNIQUE INDEX IF NOT EXISTS memory_case_membership ON socai2.memory_events
 (tenant_id,case_id,operation_key) WHERE kind='case_membership';

-- Replace only the I route from 144. A newly applicable diagnosis may wake
-- its explicit receiver. Withdrawal/replacement follows actual frozen users
-- of the prior version, independently of the new scope and current owner.
CREATE OR REPLACE FUNCTION socai2.record_case_reference() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $fn$
DECLARE
 t uuid:=NEW.tenant_id; sid uuid:=NEW.id; eid uuid:=gen_random_uuid();
 op text; kind text; typ text; ver bigint; prior jsonb; current_ref jsonb;
 old_id uuid; receiver uuid; owners uuid[]; cid uuid; pos bigint; stamp timestamptz;
BEGIN
 IF TG_TABLE_SCHEMA<>'socai2' OR t IS DISTINCT FROM public.current_tenant_id() THEN
  RAISE EXCEPTION 'invalid case reference trigger context' USING ERRCODE='42501';
 END IF;
 IF TG_TABLE_NAME='incidents' THEN
  typ:='incident'; old_id:=OLD.latest_diagnosis_id;
  prior:=jsonb_build_object('incident_id',sid,'diagnosis_id',old_id);
  IF NEW.latest_diagnosis_id IS NOT NULL THEN
   kind:='incident_diagnosis';
   SELECT d.source_run_id::text,d.revision,d.generated_at INTO op,ver,stamp
   FROM socai2.incident_diagnoses d WHERE d.tenant_id=t AND d.incident_id=sid
     AND d.id=NEW.latest_diagnosis_id AND d.state='completed';
   IF NOT FOUND THEN RETURN NULL; END IF;
   current_ref:=jsonb_build_object('incident_id',sid,'diagnosis_id',NEW.latest_diagnosis_id,'run_id',op);
   SELECT c.id INTO receiver FROM socai2.incidents i
   JOIN socai2.case_incidents ci ON ci.tenant_id=t AND ci.incident_id=sid AND ci.case_id=i.active_case_id
   JOIN socai2.cases c ON c.tenant_id=t AND c.id=ci.case_id
   JOIN socai2.cases root ON root.tenant_id=t AND root.id=c.continuation_root_case_id AND root.receiving_case_id=c.id
   JOIN socai2.incident_diagnoses d ON d.tenant_id=t AND d.incident_id=sid AND d.id=NEW.latest_diagnosis_id
   WHERE i.tenant_id=t AND i.id=sid AND c.handling_status<>'resolved'
     AND EXISTS (SELECT FROM socai2.case_alerts ca JOIN socai2.incident_alerts ia
       ON ia.tenant_id=t AND ia.alert_id=ca.alert_id AND ia.incident_id=sid
       WHERE ca.tenant_id=t AND ca.case_id=c.id
       AND d.diagnosis#>'{delivery_assessment,member_coverage,analyzed_ids}' ? ca.alert_id::text);
  ELSE
   kind:='incident_diagnosis_withdrawn';
   ver:=socai2.basis_generation(t,typ,sid);
   current_ref:=jsonb_build_object('incident_id',sid,'diagnosis_id',NULL);
  END IF;
  SELECT ARRAY(
   SELECT DISTINCT r.case_id FROM socai2.runs r
   JOIN socai2.artifacts a ON a.tenant_id=t AND a.run_id=r.id AND a.case_id=r.case_id
     AND a.kind='source_snapshot' AND a.schema_version='socai2.baseline-context.v1'
   JOIN socai2.incident_diagnoses d ON d.tenant_id=t AND d.incident_id=sid AND d.id=old_id
   WHERE r.tenant_id=t AND r.kind='baseline' AND r.input_artifact_id IS NOT NULL
     AND a.content_json->'basis'->'incidents'->sid::text->>'source_run_id'=d.source_run_id::text
     AND a.content_json->'incidents'->sid::text#>>'{diagnosis,id}'=old_id::text
     AND socai2.baseline_bound_context(t,r.id)->'basis'->'incidents'->sid::text->>'source_run_id'=d.source_run_id::text
   UNION SELECT receiver WHERE receiver IS NOT NULL
  ) INTO owners;
 ELSIF TG_TABLE_NAME='alerts' THEN
  typ:='alert'; kind:='alert_material_changed'; old_id:=OLD.latest_material_id;
  ver:=socai2.basis_generation(t,typ,sid);
  prior:=jsonb_build_object('alert_id',sid,'material_id',old_id);
  current_ref:=jsonb_build_object('alert_id',sid,'material_id',NEW.latest_material_id);
  SELECT ARRAY(
   SELECT m.case_id FROM socai2.run_members m JOIN socai2.runs r
    ON r.tenant_id=t AND r.id=m.run_id AND r.case_id=m.case_id AND r.input_artifact_id IS NOT NULL
   WHERE m.tenant_id=t AND m.alert_id=sid AND m.material_id=old_id
   UNION SELECT e.case_id FROM socai2.memory_events e WHERE e.tenant_id=t AND e.kind='answered'
     AND e.source_refs @> jsonb_build_array(jsonb_build_object('type','alert_material','id',old_id))
   UNION SELECT f.case_id FROM socai2.artifacts f
   WHERE f.tenant_id=t AND f.schema_version='socai2.baseline-context.v1' AND f.kind='source_snapshot'
    AND EXISTS (SELECT FROM jsonb_each(f.content_json#>'{basis,incidents}') b
       WHERE b.value->'selected'->sid::text#>>'{source,material_id}'=old_id::text
        AND socai2.baseline_bound_context(t,f.run_id)->'basis'->'incidents'->b.key=b.value)
  ) INTO owners;
  IF cardinality(owners)=0 THEN RETURN NULL; END IF;
 ELSE RAISE EXCEPTION 'invalid case reference source';
 END IF;
 INSERT INTO socai2.change_streams(tenant_id,position) VALUES(t,0) ON CONFLICT DO NOTHING;
 SELECT s.position+1 INTO STRICT pos FROM socai2.change_streams s WHERE s.tenant_id=t FOR UPDATE;
 INSERT INTO socai2.change_events
  (tenant_id,position,change_id,operation_key,source_type,source_id,source_version,change_kind,
   before_ref,after_ref,occurred_at)
 VALUES(t,pos,eid,coalesce(op,eid::text),typ,sid,ver,kind,prior,current_ref,coalesce(stamp,clock_timestamp()))
 ON CONFLICT(tenant_id,operation_key,source_type,source_id,change_kind,source_version) DO NOTHING;
 IF NOT FOUND THEN RETURN NULL; END IF;
 UPDATE socai2.change_streams SET position=pos WHERE tenant_id=t;
 FOREACH cid IN ARRAY owners LOOP
  INSERT INTO socai2.change_targets
  SELECT t,eid,'case',cid,coalesce(max(x.change_sequence),0)+1,
    CASE WHEN EXISTS (SELECT FROM socai2.cases c WHERE c.tenant_id=t AND c.id=cid AND c.handling_status='resolved')
       THEN 'record_only' WHEN cid=receiver THEN 'check'
       WHEN typ='alert' THEN 'review' ELSE 'reference_changed' END
  FROM socai2.change_targets x WHERE x.tenant_id=t AND x.subject_type='case' AND x.subject_id=cid;
 END LOOP;
 RETURN NULL;
END $fn$;
REVOKE ALL ON FUNCTION socai2.record_case_reference() FROM PUBLIC;
DROP TRIGGER IF EXISTS record_change_diagnosis ON socai2.incidents;
CREATE CONSTRAINT TRIGGER record_change_diagnosis AFTER UPDATE OF latest_diagnosis_id ON socai2.incidents
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
 WHEN (OLD.latest_diagnosis_id IS DISTINCT FROM NEW.latest_diagnosis_id)
 EXECUTE FUNCTION socai2.record_case_reference();
DROP TRIGGER IF EXISTS record_material_reference ON socai2.alerts;
CREATE CONSTRAINT TRIGGER record_material_reference AFTER UPDATE OF latest_material_id ON socai2.alerts
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
 WHEN (OLD.latest_material_id IS NOT NULL AND OLD.latest_material_id IS DISTINCT FROM NEW.latest_material_id)
 EXECUTE FUNCTION socai2.record_case_reference();

-- The journal writer in 144 skips a closed active receiver. Preserve the
-- notice without adding a member or creating a work request in that Case.
CREATE OR REPLACE FUNCTION socai2.record_closed_follow() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $fn$
BEGIN
 INSERT INTO socai2.change_targets
 SELECT NEW.tenant_id,NEW.change_id,'case',c.id,coalesce((
   SELECT max(x.change_sequence) FROM socai2.change_targets x
    WHERE x.tenant_id=c.tenant_id AND x.subject_type='case' AND x.subject_id=c.id
   ),0)+1,'record_only'
 FROM socai2.incidents i JOIN socai2.cases c ON c.tenant_id=i.tenant_id AND c.id=i.active_case_id
 JOIN socai2.case_incidents ci ON ci.tenant_id=i.tenant_id AND ci.incident_id=i.id AND ci.case_id=c.id
 WHERE i.tenant_id=NEW.tenant_id AND i.id=NEW.source_id AND c.handling_status='resolved'
  AND NOT EXISTS (SELECT FROM socai2.cases chain JOIN socai2.case_alert_exclusions x
    ON x.tenant_id=c.tenant_id AND x.case_id=chain.id
    WHERE chain.tenant_id=c.tenant_id AND chain.continuation_root_case_id=c.continuation_root_case_id
      AND x.alert_id::text=NEW.after_ref->>'alert_id');
 RETURN NULL;
END $fn$;
REVOKE ALL ON FUNCTION socai2.record_closed_follow() FROM PUBLIC;
DROP TRIGGER IF EXISTS closed_follow_notice ON socai2.change_events;
CREATE TRIGGER closed_follow_notice AFTER INSERT ON socai2.change_events FOR EACH ROW
 WHEN (NEW.source_type='incident_member' AND NEW.change_kind='member_added')
 EXECUTE FUNCTION socai2.record_closed_follow();
INSERT INTO public.aisoc_schema_migrations(name) VALUES('147_socai2_case_membership.sql') ON CONFLICT(name) DO NOTHING;
