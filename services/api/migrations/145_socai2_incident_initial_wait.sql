-- The original admission is the only place that records a first batch.
-- Legacy tasks have no row and are immediately eligible under the old rules.
DO $preflight$
BEGIN
 IF current_database() IS DISTINCT FROM current_setting('socai2.migration.expected_database',true)
    OR to_regclass('public.aisoc_schema_migrations') IS NULL THEN
  RAISE EXCEPTION 'incident_initial_wait_target_mismatch';
 END IF;
 PERFORM pg_advisory_xact_lock(hashtext('socai2'),hashtext('schema-initialization'));
 IF NOT EXISTS (SELECT FROM public.aisoc_schema_migrations WHERE name='144_socai2_change_events.sql') THEN
  RAISE EXCEPTION 'incident_initial_wait_baseline_missing';
 END IF;
END $preflight$;

CREATE TABLE IF NOT EXISTS socai2.incident_initial_waits (
 tenant_id uuid NOT NULL, task_id uuid NOT NULL, incident_id uuid NOT NULL,
 first_batch jsonb NOT NULL CHECK(jsonb_typeof(first_batch)='array' AND jsonb_array_length(first_batch)>0),
 urgent_severities text[] NOT NULL,
 deadline_at timestamptz NOT NULL, ready_at timestamptz NOT NULL,
 reason_code text NOT NULL CHECK(reason_code IN
    ('disabled','awaiting_triage','triage_ready','triage_terminal','scope_changed','urgent','deadline')),
 PRIMARY KEY(tenant_id,task_id), UNIQUE(tenant_id,incident_id),
 FOREIGN KEY(tenant_id,task_id) REFERENCES socai2.analysis_tasks(tenant_id,id),
 FOREIGN KEY(tenant_id,incident_id) REFERENCES socai2.incidents(tenant_id,id),
 CHECK(ready_at<=deadline_at AND (reason_code<>'awaiting_triage' OR ready_at=deadline_at))
);
ALTER TABLE socai2.incident_initial_waits ENABLE ROW LEVEL SECURITY;
ALTER TABLE socai2.incident_initial_waits FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_scope ON socai2.incident_initial_waits;
CREATE POLICY tenant_scope ON socai2.incident_initial_waits USING (tenant_id=public.current_tenant_id())
 WITH CHECK (tenant_id=public.current_tenant_id());

-- Read-only, shared by replenishment, claim and direct attempt admission.
-- Every still-applicable member must have usable A or its OWN terminal task.
CREATE OR REPLACE FUNCTION socai2.initial_wait_reason(t uuid, tid uuid, observed timestamptz)
RETURNS text LANGUAGE sql STABLE SET search_path=pg_catalog AS $body$
 SELECT CASE
  WHEN w.reason_code<>'awaiting_triage' THEN w.reason_code
  WHEN observed>=w.deadline_at THEN 'deadline'
  WHEN (i.severity_source IN ('manual','manual_override') AND i.severity=ANY(w.urgent_severities))
    OR EXISTS (
     SELECT FROM socai2.incident_alerts l JOIN socai2.alerts a
       ON a.tenant_id=l.tenant_id AND a.id=l.alert_id
     WHERE l.tenant_id=t AND l.incident_id=w.incident_id AND a.severity=ANY(w.urgent_severities)
    ) THEN 'urgent'
  ELSE (
    SELECT CASE WHEN NOT bool_and(usable OR terminal OR removed) THEN 'awaiting_triage'
                WHEN bool_or(removed) THEN 'scope_changed'
                WHEN bool_and(usable) THEN 'triage_ready' ELSE 'triage_terminal' END
    FROM (
     SELECT l.id IS NULL OR a.latest_material_id IS DISTINCT FROM b.material_id AS removed,
       r.id IS NOT NULL AS usable, coalesce(q.state IN ('completed','failed','skipped','merged'),false) AS terminal
     FROM jsonb_to_recordset(w.first_batch) b(alert_id uuid,material_id uuid,triage_task_id uuid)
     LEFT JOIN socai2.incident_alerts l ON l.tenant_id=t AND l.incident_id=w.incident_id AND l.alert_id=b.alert_id
     LEFT JOIN socai2.alerts a ON a.tenant_id=t AND a.id=b.alert_id
     LEFT JOIN socai2.alert_assessments x ON x.tenant_id=t AND x.alert_id=b.alert_id
       AND x.id=a.latest_triage_id AND x.kind='triage' AND x.input_material_id=b.material_id
     LEFT JOIN socai2.runs r ON r.tenant_id=t AND r.alert_id=b.alert_id AND r.id=x.source_run_id
       AND r.kind='alert_basic' AND r.state='completed'
     LEFT JOIN socai2.analysis_tasks q ON q.tenant_id=t AND q.id=b.triage_task_id
       AND q.kind='alert_triage' AND q.subject_id=b.alert_id AND q.intent='initial'
    ) status
  ) END
 FROM socai2.incident_initial_waits w JOIN socai2.incidents i ON i.tenant_id=t AND i.id=w.incident_id
 WHERE w.tenant_id=t AND w.task_id=tid
$body$;

-- The ingress role need not read assessments/Runs or update frozen columns.
CREATE OR REPLACE FUNCTION socai2.register_initial_wait(t uuid,tid uuid,seconds integer,urgent text[])
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $body$
DECLARE
 task socai2.analysis_tasks; batch jsonb; due timestamptz; reason text;
BEGIN
 IF t IS DISTINCT FROM public.current_tenant_id() OR seconds IS NULL OR seconds<0 OR urgent IS NULL THEN
  RAISE EXCEPTION 'invalid_initial_wait_context';
 END IF;
 SELECT * INTO STRICT task FROM socai2.analysis_tasks
  WHERE tenant_id=t AND id=tid AND kind='incident_diagnosis' AND intent='initial' AND state='accepted';
 SELECT jsonb_agg(jsonb_build_object('alert_id',l.alert_id,'material_id',a.latest_material_id,
     'triage_task_id',(SELECT q.id FROM socai2.analysis_tasks q
        WHERE q.tenant_id=t AND q.subject_type='alert' AND q.subject_id=l.alert_id
          AND q.kind='alert_triage' AND q.intent='initial' ORDER BY q.submitted_at,q.id LIMIT 1))
    ORDER BY l.alert_id) INTO batch
 FROM socai2.incident_alerts l JOIN socai2.alerts a ON a.tenant_id=t AND a.id=l.alert_id
 WHERE l.tenant_id=t AND l.incident_id=task.subject_id;
 due:=task.submitted_at+make_interval(secs=>seconds);
 INSERT INTO socai2.incident_initial_waits
  (tenant_id,task_id,incident_id,first_batch,urgent_severities,deadline_at,ready_at,reason_code)
 VALUES(t,tid,task.subject_id,batch,urgent,due,due,CASE WHEN seconds=0 THEN 'disabled' ELSE 'awaiting_triage' END)
 ON CONFLICT (tenant_id,task_id) DO NOTHING;
 IF FOUND AND seconds>0 THEN
  reason:=socai2.initial_wait_reason(t,tid,task.submitted_at);
  IF reason<>'awaiting_triage' THEN
   UPDATE socai2.incident_initial_waits SET ready_at=task.submitted_at,reason_code=reason
    WHERE tenant_id=t AND task_id=tid;
  END IF;
 END IF;
END $body$;
REVOKE ALL ON FUNCTION socai2.register_initial_wait(uuid,uuid,integer,text[]),
 socai2.initial_wait_reason(uuid,uuid,timestamptz) FROM PUBLIC;

INSERT INTO public.aisoc_schema_migrations(name)
 VALUES ('145_socai2_incident_initial_wait.sql') ON CONFLICT(name) DO NOTHING;
