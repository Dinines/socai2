-- No historical reconstruction. A position is allocated under a tenant row
-- lock at transaction end, after the business writes, never by a sequence.
DO $preflight$
BEGIN
 IF current_database() IS DISTINCT FROM current_setting('socai2.migration.expected_database',true)
    OR to_regclass('public.aisoc_schema_migrations') IS NULL THEN
  RAISE EXCEPTION 'change_events_target_mismatch';
 END IF;
 PERFORM pg_advisory_xact_lock(hashtext('socai2'),hashtext('schema-initialization'));
 IF NOT EXISTS (SELECT FROM public.aisoc_schema_migrations WHERE name='143_socai2_membership_reviews.sql') THEN
  RAISE EXCEPTION 'change_events_baseline_missing';
 END IF;
END $preflight$;

CREATE TABLE IF NOT EXISTS socai2.change_streams (
 tenant_id uuid PRIMARY KEY, position bigint NOT NULL CHECK(position>=0)
);
CREATE TABLE IF NOT EXISTS socai2.change_events (
 tenant_id uuid NOT NULL, position bigint NOT NULL CHECK(position>0), change_id uuid NOT NULL,
 operation_key text NOT NULL CHECK(btrim(operation_key)<>''), source_type text NOT NULL,
 source_id uuid NOT NULL, source_version bigint NOT NULL CHECK(source_version>=0),
 change_kind text NOT NULL, before_ref jsonb, after_ref jsonb, occurred_at timestamptz NOT NULL,
 upstream_change_id uuid,
 PRIMARY KEY(tenant_id,position), UNIQUE(tenant_id,change_id),
 UNIQUE(tenant_id,operation_key,source_type,source_id,change_kind,source_version),
 FOREIGN KEY(tenant_id,upstream_change_id) REFERENCES socai2.change_events(tenant_id,change_id),
 CHECK (before_ref IS NOT NULL OR after_ref IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS change_event_parent ON socai2.change_events(tenant_id,upstream_change_id);
CREATE TABLE IF NOT EXISTS socai2.change_targets (
 tenant_id uuid NOT NULL, change_id uuid NOT NULL,
 subject_type text NOT NULL CHECK(subject_type IN ('incident','case')), subject_id uuid NOT NULL,
 change_sequence bigint NOT NULL CHECK(change_sequence>0), impact text NOT NULL,
 PRIMARY KEY(tenant_id,change_id,subject_type,subject_id),
 UNIQUE(tenant_id,subject_type,subject_id,change_sequence),
 FOREIGN KEY(tenant_id,change_id) REFERENCES socai2.change_events(tenant_id,change_id)
);
CREATE TABLE IF NOT EXISTS socai2.change_offsets (
 tenant_id uuid NOT NULL, consumer text NOT NULL CHECK(consumer IN ('incident','case')),
 position bigint NOT NULL CHECK(position>=0), PRIMARY KEY(tenant_id,consumer)
);
CREATE TABLE IF NOT EXISTS socai2.change_receipts (
 tenant_id uuid NOT NULL, consumer text NOT NULL, change_id uuid NOT NULL,
 subject_type text NOT NULL CHECK(subject_type=consumer), subject_id uuid NOT NULL,
 received_at timestamptz NOT NULL, processed_at timestamptz, reason_code text NOT NULL,
 tried_at timestamptz, retry_at timestamptz, tries integer NOT NULL DEFAULT 0 CHECK(tries>=0),
 PRIMARY KEY(tenant_id,consumer,change_id,subject_type,subject_id),
 FOREIGN KEY(tenant_id,change_id,subject_type,subject_id)
 REFERENCES socai2.change_targets(tenant_id,change_id,subject_type,subject_id)
);
CREATE INDEX IF NOT EXISTS change_pending ON socai2.change_receipts
 (tenant_id,consumer,retry_at,subject_id) WHERE processed_at IS NULL;
CREATE TABLE IF NOT EXISTS socai2.work_changes (
 tenant_id uuid NOT NULL, change_id uuid NOT NULL, subject_type text NOT NULL, subject_id uuid NOT NULL,
 task_id uuid NOT NULL, attempt_id uuid, run_id uuid, frozen_sequence bigint, selected boolean,
 verified_at timestamptz, proof jsonb, reason_code text NOT NULL,
 UNIQUE NULLS NOT DISTINCT(tenant_id,change_id,subject_type,subject_id,task_id,attempt_id),
 FOREIGN KEY(tenant_id,change_id,subject_type,subject_id)
 REFERENCES socai2.change_targets(tenant_id,change_id,subject_type,subject_id),
 FOREIGN KEY(tenant_id,task_id) REFERENCES socai2.analysis_tasks(tenant_id,id),
 FOREIGN KEY(tenant_id,attempt_id) REFERENCES socai2.analysis_attempts(tenant_id,id),
 FOREIGN KEY(tenant_id,run_id) REFERENCES socai2.runs(tenant_id,id),
 CHECK ((verified_at IS NULL)=(proof IS NULL)),
 CHECK (verified_at IS NULL OR (selected IS TRUE AND run_id IS NOT NULL AND proof IS NOT NULL)),
 CHECK ((attempt_id IS NULL AND run_id IS NULL AND frozen_sequence IS NULL AND selected IS NULL)
        OR (attempt_id IS NOT NULL AND run_id IS NOT NULL AND frozen_sequence IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS work_changes_task ON socai2.work_changes(tenant_id,task_id,attempt_id);
CREATE INDEX IF NOT EXISTS work_changes_run ON socai2.work_changes(tenant_id,run_id);
DO $policies$
DECLARE rel text;
BEGIN
 FOREACH rel IN ARRAY ARRAY['change_streams','change_events','change_targets','change_offsets','change_receipts','work_changes']
 LOOP
  EXECUTE format('ALTER TABLE socai2.%I ENABLE ROW LEVEL SECURITY',rel);
  EXECUTE format('ALTER TABLE socai2.%I FORCE ROW LEVEL SECURITY',rel);
  EXECUTE format('DROP POLICY IF EXISTS tenant_scope ON socai2.%I',rel);
  EXECUTE format('CREATE POLICY tenant_scope ON socai2.%I USING (tenant_id=public.current_tenant_id())
                  WITH CHECK (tenant_id=public.current_tenant_id())',rel);
 END LOOP;
END $policies$;

-- Only the trigger may append. Ingress needs neither direct journal grants
-- nor read access to Cases. All cross-table lookups include the trigger tenant.
CREATE OR REPLACE FUNCTION socai2.record_change() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $body$
DECLARE
 t uuid; op text; typ text; sid uuid; ver bigint; kind text; prior jsonb; current_ref jsonb;
 stamp timestamptz := clock_timestamp(); eid uuid := gen_random_uuid(); pos bigint;
 iid uuid; aid uuid; cid uuid; mid uuid; old_id uuid; new_id uuid; parent_id uuid;
 incident_targets uuid[] := '{}'; case_targets uuid[] := '{}'; target record;
 review socai2.membership_reviews; old_feedback jsonb; new_feedback jsonb;
 initial_task uuid; disposition text := 'check';
BEGIN
 t := CASE WHEN TG_OP='DELETE' THEN OLD.tenant_id ELSE NEW.tenant_id END;
 IF TG_TABLE_SCHEMA<>'socai2' OR t IS DISTINCT FROM public.current_tenant_id() THEN
  RAISE EXCEPTION 'invalid change trigger context' USING ERRCODE='42501';
 END IF;
 CASE TG_TABLE_NAME
 WHEN 'membership_changes' THEN
  iid:=NEW.incident_id; aid:=NEW.alert_id; typ:='incident_member'; sid:=iid;
  ver:=NEW.member_version; kind:='member_'||NEW.change_kind; stamp:=NEW.changed_at;
  incident_targets:=ARRAY[iid];
  SELECT * INTO review FROM socai2.membership_reviews r WHERE r.tenant_id=t AND r.alert_id=aid AND
    ((r.source_incident_id=iid AND r.source_change=ver) OR (r.target_incident_id=iid AND r.target_change=ver));
  IF FOUND THEN
   op:=review.operation_key; mid:=review.material_id;
   prior:=jsonb_build_object('alert_id',aid,'material_id',mid,'incident_id',review.source_incident_id,
        'member_version',review.source_change-1,'membership_id',review.previous_link->'id');
   current_ref:=jsonb_build_object('alert_id',aid,'material_id',mid,'incident_id',review.target_incident_id,
        'member_version',review.target_change,'decision_id',review.decision_id,
        'membership_id',review.receipt->'membership_id','receiving_case_id',review.receipt->'receiving_case_id');
   IF NEW.change_kind='added' THEN
    initial_task:=(review.receipt->>'incident_task_id')::uuid;
    SELECT change_id INTO parent_id FROM socai2.change_events
     WHERE tenant_id=t AND operation_key=op AND source_type=typ AND source_id=review.source_incident_id
       AND source_version=review.source_change AND change_kind='member_removed';
   ELSE
    SELECT ARRAY(SELECT ca.case_id FROM socai2.case_alerts ca WHERE ca.tenant_id=t AND ca.alert_id=aid
       AND ca.case_id IS DISTINCT FROM (review.receipt->>'receiving_case_id')::uuid
       UNION SELECT (q->>'case_id')::uuid FROM jsonb_array_elements(review.receipt->'questions') q)
       INTO case_targets;
   END IF;
  ELSE
   SELECT d.material_id,d.incident_task_id INTO mid,initial_task FROM socai2.membership_decisions d
    WHERE d.tenant_id=t AND d.incident_id=iid AND d.member_version=ver AND d.alert_id=aid;
   SELECT coalesce((SELECT l.source_operation_id FROM socai2.incident_alerts l
       WHERE l.tenant_id=t AND l.incident_id=iid AND l.alert_id=aid),aid)::text INTO op;
   current_ref:=jsonb_build_object('incident_id',iid,'alert_id',aid,'material_id',mid,'member_version',ver,
     'membership_id',(SELECT h.membership_id FROM socai2.membership_history h
       WHERE h.tenant_id=t AND h.incident_id=iid AND h.member_version=ver AND h.alert_id=aid));
   SELECT ARRAY(SELECT c.id FROM socai2.incidents i JOIN socai2.cases c
     ON c.tenant_id=t AND c.id=i.active_case_id JOIN socai2.case_incidents ci
     ON ci.tenant_id=t AND ci.case_id=c.id AND ci.incident_id=i.id
     WHERE i.tenant_id=t AND i.id=iid AND c.handling_status<>'resolved' AND NOT EXISTS (
       SELECT FROM socai2.cases chain JOIN socai2.case_alert_exclusions x ON x.tenant_id=t AND x.case_id=chain.id
       WHERE chain.tenant_id=t AND chain.continuation_root_case_id=c.continuation_root_case_id AND x.alert_id=aid))
     INTO case_targets;
  END IF;
 WHEN 'case_alerts' THEN
  typ:='case_member';
  IF TG_OP='INSERT' THEN
   aid:=NEW.alert_id; cid:=NEW.case_id; sid:=NEW.id; kind:='case_member_added';
   stamp:=NEW.added_at; op:=NEW.source_operation_id::text;
  ELSE
   aid:=OLD.alert_id; cid:=OLD.case_id; sid:=OLD.id; kind:='case_member_removed';
   SELECT x.operation_key::text,x.excluded_at INTO op,stamp FROM socai2.case_alert_exclusions x
    WHERE x.tenant_id=t AND x.case_id=cid AND x.alert_id=aid;
  END IF;
  SELECT c.scope_revision INTO STRICT ver FROM socai2.cases c WHERE c.tenant_id=t AND c.id=cid;
  SELECT a.latest_material_id INTO mid FROM socai2.alerts a WHERE a.tenant_id=t AND a.id=aid;
  case_targets:=ARRAY[cid];
  IF TG_OP='INSERT' THEN
   current_ref:=jsonb_build_object('case_id',cid,'alert_id',aid,'material_id',mid,'membership_id',sid,
       'scope_revision',ver,'membership_source',NEW.membership_source);
   IF NEW.membership_source='incident_link' THEN
    SELECT e.change_id INTO parent_id FROM socai2.incident_alerts ia JOIN socai2.change_events e
     ON e.tenant_id=t AND e.source_type='incident_member' AND e.source_id=ia.incident_id
       AND e.change_kind='member_added' AND e.after_ref->>'alert_id'=aid::text
     WHERE ia.tenant_id=t AND ia.alert_id=aid ORDER BY e.position DESC LIMIT 1;
   ELSIF NEW.membership_source='move' THEN
    SELECT e.change_id INTO parent_id FROM socai2.change_events e
     WHERE e.tenant_id=t AND e.operation_key=op AND e.change_kind='case_member_removed'
       AND e.before_ref->>'alert_id'=aid::text;
   END IF;
  ELSE
   IF op IS NULL THEN
    SELECT a.operation_id::text,a.occurred_at INTO op,stamp FROM socai2.activities a
     JOIN socai2.activity_targets b ON b.tenant_id=t AND b.activity_id=a.id AND b.case_id=cid
     WHERE a.tenant_id=t AND a.subject_case_id=cid AND a.action='case_members_changed'
       AND b.after_value->>'scope_revision'=ver::text;
   END IF;
   prior:=jsonb_build_object('case_id',cid,'alert_id',aid,'material_id',mid,'membership_id',sid,
      'source_operation_id',OLD.source_operation_id);
   current_ref:=jsonb_build_object('case_id',cid,'scope_revision',ver);
  END IF;
 WHEN 'alerts' THEN
  aid:=NEW.id; sid:=aid; ver:=NEW.row_version; typ:='alert'; mid:=NEW.latest_material_id;
  IF TG_ARGV[0]='triage' THEN
   kind:='alert_triage'; old_id:=OLD.latest_triage_id; new_id:=NEW.latest_triage_id;
  ELSE
   kind:='alert_feedback'; old_id:=OLD.latest_feedback_id; new_id:=NEW.latest_feedback_id;
  END IF;
  SELECT a.operation_key,a.assessed_at INTO op,stamp FROM socai2.alert_assessments a
   WHERE a.tenant_id=t AND a.alert_id=aid AND a.id=new_id AND a.input_material_id=mid;
  IF new_id IS NOT NULL AND NOT FOUND THEN RETURN NULL; END IF;
  IF kind='alert_feedback' THEN
   op:=coalesce((SELECT a.operation_id::text FROM socai2.activities a
    JOIN socai2.activity_targets x ON x.tenant_id=t AND x.activity_id=a.id AND x.alert_id=aid
    WHERE a.tenant_id=t AND a.action='alert_feedback_recorded'
      AND x.after_value->>'latest_feedback_id'=new_id::text),op);
  END IF;
  prior:=jsonb_build_object('alert_id',aid,'assessment_id',old_id,'material_id',OLD.latest_material_id);
  current_ref:=jsonb_build_object('alert_id',aid,'assessment_id',new_id,'material_id',mid);
  SELECT ARRAY(SELECT i.incident_id FROM socai2.incident_alerts i WHERE i.tenant_id=t AND i.alert_id=aid)
   INTO incident_targets;
  -- A and H can invalidate an actual frozen reference immediately, but
  -- must not independently admit a full Case investigation.
  SELECT ARRAY(SELECT DISTINCT m.case_id FROM socai2.run_members m JOIN socai2.runs r
   ON r.tenant_id=t AND r.id=m.run_id AND r.case_id=m.case_id AND r.kind='baseline'
   WHERE m.tenant_id=t AND m.alert_id=aid AND m.material_id=mid AND r.input_artifact_id IS NOT NULL
    AND (r.state IN ('running','unknown') OR EXISTS (
      SELECT FROM socai2.cases c JOIN socai2.case_assessment_sources s ON s.tenant_id=t
      AND s.case_id=c.id AND s.assessment_id=c.current_assessment_id
      JOIN socai2.results res ON res.tenant_id=t AND res.case_id=c.id AND res.id=s.result_id
       AND res.source_run_id=m.run_id WHERE c.tenant_id=t AND c.id=m.case_id)
     OR EXISTS (SELECT FROM socai2.analysis_subject_state st JOIN socai2.analysis_attempts a
       ON a.tenant_id=t AND a.id=st.last_completed_attempt_id AND a.run_id=m.run_id
       WHERE st.tenant_id=t AND st.subject_type='case' AND st.subject_id=m.case_id))) INTO case_targets;
 WHEN 'incidents' THEN
  iid:=NEW.id; sid:=iid; typ:='incident'; kind:='incident_diagnosis';
  SELECT d.source_run_id::text,d.revision,d.generated_at INTO op,ver,stamp FROM socai2.incident_diagnoses d
   WHERE d.tenant_id=t AND d.incident_id=iid AND d.id=NEW.latest_diagnosis_id AND d.state='completed';
  IF NOT FOUND THEN RETURN NULL; END IF;
  prior:=jsonb_build_object('incident_id',iid,'diagnosis_id',OLD.latest_diagnosis_id);
  current_ref:=jsonb_build_object('incident_id',iid,'diagnosis_id',NEW.latest_diagnosis_id,'run_id',op);
  SELECT ARRAY(SELECT DISTINCT ca.case_id FROM socai2.case_alerts ca
    JOIN socai2.incident_alerts ia ON ia.tenant_id=t AND ia.alert_id=ca.alert_id AND ia.incident_id=iid
    JOIN socai2.incident_diagnoses d ON d.tenant_id=t AND d.id=NEW.latest_diagnosis_id
    WHERE ca.tenant_id=t AND (d.diagnosis#>'{delivery_assessment,member_coverage,analyzed_ids}') ? ca.alert_id::text)
    INTO case_targets;
 WHEN 'tasks' THEN
  SELECT socai2.task_feedback_signature(to_jsonb(v)) INTO old_feedback FROM socai2.task_revisions v
   WHERE v.tenant_id=t AND v.task_id=NEW.id AND v.id=OLD.current_revision_id;
  SELECT socai2.task_feedback_signature(to_jsonb(v)),v.revision,v.changed_at INTO new_feedback,ver,stamp
   FROM socai2.task_revisions v WHERE v.tenant_id=t AND v.task_id=NEW.id AND v.id=NEW.current_revision_id;
  IF old_feedback IS NOT DISTINCT FROM new_feedback THEN RETURN NULL; END IF;
  typ:='human_task'; sid:=NEW.id; kind:='task_feedback';
  op:=coalesce((SELECT a.operation_id::text FROM socai2.activities a JOIN socai2.activity_targets x
    ON x.tenant_id=t AND x.activity_id=a.id AND x.task_id=sid
    WHERE a.tenant_id=t AND a.subject_case_id=NEW.case_id AND a.action IN ('human_task_created','human_task_updated')
     AND x.after_value->>'revision_id'=NEW.current_revision_id::text),NEW.current_revision_id::text);
  prior:=jsonb_build_object('task_id',sid,'task_revision_id',OLD.current_revision_id);
  current_ref:=jsonb_build_object('task_id',sid,'task_revision_id',NEW.current_revision_id);
  case_targets:=ARRAY[NEW.case_id];
 WHEN 'cases' THEN
  cid:=NEW.id; sid:=cid; typ:='case'; kind:='case_assessment'; disposition:='record_only';
  SELECT a.operation_key,a.revision,a.adopted_at INTO op,ver,stamp FROM socai2.case_assessments a
   WHERE a.tenant_id=t AND a.case_id=cid AND a.id=NEW.current_assessment_id;
  IF NOT FOUND THEN RETURN NULL; END IF;
  prior:=jsonb_build_object('case_id',cid,'assessment_id',OLD.current_assessment_id);
  current_ref:=jsonb_build_object('case_id',cid,'assessment_id',NEW.current_assessment_id);
  case_targets:=ARRAY[cid];
 ELSE RAISE EXCEPTION 'invalid change source';
 END CASE;
 op:=coalesce(op,eid::text);
 INSERT INTO socai2.change_streams(tenant_id,position) VALUES(t,0) ON CONFLICT DO NOTHING;
 SELECT s.position+1 INTO STRICT pos FROM socai2.change_streams s WHERE s.tenant_id=t FOR UPDATE;
 INSERT INTO socai2.change_events
 (tenant_id,position,change_id,operation_key,source_type,source_id,source_version,change_kind,
  before_ref,after_ref,occurred_at,upstream_change_id)
 VALUES(t,pos,eid,op,typ,sid,ver,kind,prior,current_ref,coalesce(stamp,clock_timestamp()),parent_id)
 ON CONFLICT(tenant_id,operation_key,source_type,source_id,change_kind,source_version) DO NOTHING;
 IF NOT FOUND THEN RETURN NULL; END IF;
 UPDATE socai2.change_streams SET position=pos WHERE tenant_id=t;
 FOR target IN SELECT 'incident' AS category,unnest(incident_targets) AS id
               UNION SELECT 'case',unnest(case_targets)
 LOOP
  INSERT INTO socai2.change_targets
  SELECT t,eid,target.category,target.id,coalesce(max(x.change_sequence),0)+1,
    CASE WHEN typ='alert' AND target.category='case' THEN 'reference_changed'
     WHEN typ='incident_member' AND target.category='case'
      THEN CASE WHEN kind='member_added' THEN 'follow' ELSE 'review' END ELSE disposition END
  FROM socai2.change_targets x WHERE x.tenant_id=t AND x.subject_type=target.category AND x.subject_id=target.id;
  -- Link the real initial task even before the first scan or freeze.
  INSERT INTO socai2.work_changes(tenant_id,change_id,subject_type,subject_id,task_id,reason_code)
   SELECT t,eid,target.category,target.id,a.id,'queued' FROM socai2.analysis_tasks a
   WHERE a.tenant_id=t AND a.subject_type=target.category AND a.subject_id=target.id
    AND a.intent='initial' AND a.state IN ('accepted','waiting')
    AND (a.id=initial_task OR typ='case_member');
 END LOOP;
 RETURN NULL;
END $body$;
REVOKE ALL ON FUNCTION socai2.record_change() FROM PUBLIC;
DO $triggers$
DECLARE rel text; clause text; arg text; name text;
BEGIN
 FOR rel,clause,arg IN VALUES
  ('membership_changes','INSERT','membership'),
  ('case_alerts','INSERT OR DELETE','membership'),
  ('alerts','UPDATE OF latest_triage_id','triage'),
  ('alerts','UPDATE OF latest_feedback_id','feedback'),
  ('incidents','UPDATE OF latest_diagnosis_id','diagnosis'),
  ('tasks','INSERT OR UPDATE OF current_revision_id','feedback'),
  ('cases','UPDATE OF current_assessment_id','assessment')
 LOOP
  name:='record_change_'||arg;
  EXECUTE format('DROP TRIGGER IF EXISTS %I ON socai2.%I',name,rel);
  EXECUTE format('CREATE CONSTRAINT TRIGGER %I AFTER %s ON socai2.%I DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW %s EXECUTE FUNCTION socai2.record_change(%L)',name,clause,rel,
    CASE WHEN clause LIKE 'UPDATE OF %' THEN
      format('WHEN (OLD.%I IS DISTINCT FROM NEW.%I)',substr(clause,11),substr(clause,11))
    ELSE '' END,arg);
 END LOOP;
END $triggers$;
INSERT INTO public.aisoc_schema_migrations(name)
 VALUES ('144_socai2_change_events.sql') ON CONFLICT(name) DO NOTHING;
