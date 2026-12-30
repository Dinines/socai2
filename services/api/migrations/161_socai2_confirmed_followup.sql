DO $preflight$
BEGIN
 IF current_database() IS DISTINCT FROM current_setting('socai2.migration.expected_database',true)
    OR to_regclass('public.aisoc_schema_migrations') IS NULL THEN
  RAISE EXCEPTION 'confirmed_followup_target_mismatch';
 END IF;
 PERFORM pg_advisory_xact_lock(hashtext('socai2'),hashtext('schema-initialization'));
 IF NOT EXISTS (SELECT FROM public.aisoc_schema_migrations WHERE name='160_socai2_confirmed_scope.sql') THEN
  RAISE EXCEPTION 'confirmed_followup_baseline_missing';
 END IF;
END $preflight$;


-- Preserve 160. For a follow-up, bind the running attempt and its own input
-- to the existing start, without treating a task of the same Case as approval.
CREATE OR REPLACE FUNCTION socai2.guard_run() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,socai2 AS $fn$
DECLARE current_scope bigint;
BEGIN
 IF TG_OP='DELETE' THEN
  RAISE EXCEPTION 'run history cannot be deleted' USING ERRCODE='23514';
 END IF;
 IF TG_OP='INSERT' THEN
  IF NEW.kind='baseline' AND NEW.state<>'pending_update' THEN
   RAISE EXCEPTION 'baseline must be created pending, then claimed atomically' USING ERRCODE='23514';
  END IF;
 ELSE
  IF ROW(NEW.id,NEW.tenant_id,NEW.kind,NEW.case_id,NEW.alert_id,NEW.incident_id)
     IS DISTINCT FROM ROW(OLD.id,OLD.tenant_id,OLD.kind,OLD.case_id,OLD.alert_id,OLD.incident_id) THEN
   RAISE EXCEPTION 'run identity and parent are immutable' USING ERRCODE='23514';
  END IF;
  IF OLD.state IN ('completed','failed','cancelled') THEN
   RAISE EXCEPTION 'terminal run is immutable' USING ERRCODE='23514';
  END IF;
  IF OLD.state='pending_update' AND NEW.state NOT IN ('pending_update','running','cancelled')
     OR OLD.state='running' AND NEW.state NOT IN ('running','unknown','completed','failed','cancelled')
     OR OLD.state='unknown' AND NEW.state NOT IN ('unknown','completed','failed','cancelled') THEN
   RAISE EXCEPTION 'invalid run state transition' USING ERRCODE='23514';
  END IF;
  IF OLD.state<>'pending_update' AND
     (to_jsonb(NEW)-ARRAY['state','ended_at','stop_reason','stop_detail',
                            'delivery_state','escalation_decision','row_version'])
      IS DISTINCT FROM
     (to_jsonb(OLD)-ARRAY['state','ended_at','stop_reason','stop_detail',
                            'delivery_state','escalation_decision','row_version']) THEN
   RAISE EXCEPTION 'claimed run input is frozen' USING ERRCODE='23514';
  END IF;
 END IF;
 IF NEW.kind='baseline' AND NEW.state='running' AND TG_OP='UPDATE' AND OLD.state='pending_update' THEN
  -- API acquires Case then Run before this UPDATE; this lock also protects direct SQL writers.
  SELECT scope_revision INTO current_scope FROM socai2.cases
   WHERE tenant_id=NEW.tenant_id AND id=NEW.case_id FOR UPDATE;
  IF NOT FOUND OR current_scope<>NEW.scope_revision THEN
   RAISE EXCEPTION 'case scope changed before claim' USING ERRCODE='23514';
  END IF;
  IF NOT EXISTS(SELECT 1 FROM socai2.run_members WHERE tenant_id=NEW.tenant_id AND run_id=NEW.id)
     AND NOT EXISTS (
       SELECT 1 FROM socai2.artifacts a
       JOIN socai2.case_plan_starts s ON s.tenant_id=a.tenant_id AND s.case_id=a.case_id
       JOIN socai2.case_preparations p ON p.tenant_id=s.tenant_id AND p.case_id=s.case_id
         AND p.scope_version=s.scope_version AND p.status='started'
       JOIN socai2.case_investigation_plans plan ON plan.tenant_id=s.tenant_id AND plan.case_id=s.case_id
         AND plan.scope_version=s.scope_version AND plan.plan_version=s.plan_version
       JOIN socai2.artifacts c ON c.tenant_id=a.tenant_id AND c.case_id=a.case_id AND c.run_id=a.run_id
         AND c.id::text=a.content_json#>>'{basis_binding,context_id}' AND c.kind='source_snapshot'
       JOIN socai2.analysis_tasks t ON t.tenant_id=s.tenant_id AND t.subject_id=s.case_id
         AND t.kind='case_investigation' AND t.state='running'
       JOIN socai2.analysis_attempts x ON x.tenant_id=t.tenant_id AND x.task_id=t.id
         AND x.subject_id=s.case_id AND x.kind=t.kind AND x.local_state='running' AND x.run_id IS NULL
       WHERE NEW.executor_version='socai2.confirmed-scope.v1'
         AND a.tenant_id=NEW.tenant_id AND a.case_id=NEW.case_id AND a.run_id=NEW.id
         AND a.id=NEW.input_artifact_id AND a.kind='input_snapshot'
         AND a.content_json->'confirmed_scope'=jsonb_build_object(
           'task_id',t.id,'scope_version',s.scope_version,'plan_version',s.plan_version)
         AND c.content_json#>'{update_context,confirmed_plan}' @> (a.content_json->'confirmed_scope')
         AND c.content_json#>'{update_context,confirmed_plan,scope}'=p.scope
         AND (t.id=s.task_id OR (
           t.intent IN ('rerun','check')
           AND c.content_json#>>'{update_context,confirmed_plan,start_task_id}'=s.task_id::text
           AND NEW.window_start=(p.scope->>'time_from')::timestamptz
           AND NEW.window_end=(p.scope->>'time_to')::timestamptz))
         AND NOT EXISTS (SELECT FROM socai2.case_preparations newer
           WHERE newer.tenant_id=p.tenant_id AND newer.case_id=p.case_id AND newer.scope_version>p.scope_version)
         AND NOT EXISTS (SELECT FROM socai2.case_alerts ca
           WHERE ca.tenant_id=NEW.tenant_id AND ca.case_id=NEW.case_id)
     ) THEN
   RAISE EXCEPTION 'cannot claim empty baseline' USING ERRCODE='23514';
  END IF;
  IF EXISTS(
   (SELECT alert_id FROM socai2.case_alerts WHERE tenant_id=NEW.tenant_id AND case_id=NEW.case_id
    EXCEPT SELECT alert_id FROM socai2.run_members WHERE tenant_id=NEW.tenant_id AND run_id=NEW.id)
   UNION ALL
   (SELECT alert_id FROM socai2.run_members WHERE tenant_id=NEW.tenant_id AND run_id=NEW.id
    EXCEPT SELECT alert_id FROM socai2.case_alerts WHERE tenant_id=NEW.tenant_id AND case_id=NEW.case_id)
  ) THEN RAISE EXCEPTION 'baseline must cover complete current case' USING ERRCODE='23514'; END IF;
 END IF;
 RETURN NEW;
END $fn$;

-- Preserve 139 member, query, incident and human-feedback checks.
CREATE OR REPLACE FUNCTION socai2.baseline_input_freshness(p_tenant uuid,p_run uuid)
RETURNS jsonb LANGUAGE plpgsql STABLE SET search_path=pg_catalog,socai2 AS $fn$
DECLARE body jsonb:=socai2.baseline_bound_context(p_tenant,p_run); b jsonb:=body->'basis';
 reasons text[]:=ARRAY[]::text[]; issue text; cid uuid; rev bigint; k text; item jsonb;
 live jsonb; frozen jsonb; rm socai2.run_members%ROWTYPE; aid uuid; cas socai2.cases%ROWTYPE;
 empty_members jsonb;
BEGIN
 -- Only the latest confirmed scope can supply the empty aggregate identity.
 -- Leave SQL NULL unchanged for ordinary runs and malformed frozen inputs.
 IF body->'alerts'='{}'::jsonb AND b->'alerts'='{}'::jsonb
    AND body#>'{scope,alert_ids}'='[]'::jsonb AND EXISTS (
     SELECT FROM socai2.runs r
     JOIN socai2.artifacts a ON a.tenant_id=r.tenant_id AND a.case_id=r.case_id
       AND a.run_id=r.id AND a.id=r.input_artifact_id AND a.kind='input_snapshot'
     JOIN socai2.analysis_attempts x ON x.tenant_id=r.tenant_id AND x.run_id=r.id
       AND x.subject_id=r.case_id AND x.kind='case_investigation'
     JOIN socai2.analysis_tasks t ON t.tenant_id=x.tenant_id AND t.id=x.task_id
       AND t.subject_id=r.case_id AND t.kind=x.kind
     JOIN socai2.case_plan_starts s ON s.tenant_id=r.tenant_id AND s.case_id=r.case_id
     JOIN socai2.case_preparations p ON p.tenant_id=s.tenant_id AND p.case_id=s.case_id
       AND p.scope_version=s.scope_version AND p.status='started'
     JOIN socai2.case_investigation_plans plan ON plan.tenant_id=s.tenant_id AND plan.case_id=s.case_id
       AND plan.scope_version=s.scope_version AND plan.plan_version=s.plan_version
     WHERE r.tenant_id=p_tenant AND r.id=p_run AND r.executor_version='socai2.confirmed-scope.v1'
       AND a.content_json->'confirmed_scope'=jsonb_build_object(
          'task_id',t.id,'scope_version',s.scope_version,'plan_version',s.plan_version)
       AND (t.id=s.task_id OR (
         t.intent IN ('rerun','check')
         AND body#>>'{update_context,confirmed_plan,start_task_id}'=s.task_id::text
         AND r.window_start=(p.scope->>'time_from')::timestamptz
         AND r.window_end=(p.scope->>'time_to')::timestamptz))
       AND body#>'{update_context,confirmed_plan}' @> (a.content_json->'confirmed_scope')
       AND body#>'{update_context,confirmed_plan,scope}'=p.scope
       AND NOT EXISTS (SELECT FROM socai2.case_preparations newer WHERE newer.tenant_id=p.tenant_id
         AND newer.case_id=p.case_id AND newer.scope_version>p.scope_version)
       AND NOT EXISTS (SELECT FROM socai2.case_alerts ca WHERE ca.tenant_id=r.tenant_id AND ca.case_id=r.case_id)
       AND NOT EXISTS (SELECT FROM socai2.run_members m WHERE m.tenant_id=r.tenant_id AND m.run_id=r.id)
    ) THEN
  empty_members:='[]'::jsonb;
 END IF;
 IF body IS NULL OR (jsonb_typeof(b->'alerts')='object' AND jsonb_typeof(b->'incidents')='object'
      AND jsonb_typeof(b->'tasks')='object' AND jsonb_typeof(body->'alerts')='object'
      AND (body->'alerts'<>'{}'::jsonb OR empty_members IS NOT NULL) AND body#>>'{scope,kind}'='whole_case') IS NOT TRUE THEN
  RETURN jsonb_build_object('state','unverified','reasons',jsonb_build_array('frozen_context_unavailable'));
 END IF;
 cid:=(body->>'case_id')::uuid;
 rev:=(body#>>'{case,scope_revision}')::bigint;
 SELECT * INTO cas FROM socai2.cases WHERE tenant_id=p_tenant AND id=cid;
 IF NOT FOUND OR cas.scope_revision IS DISTINCT FROM rev OR
    (SELECT coalesce(jsonb_agg(alert_id ORDER BY alert_id),empty_members) FROM socai2.case_alerts WHERE tenant_id=p_tenant AND case_id=cid)
      IS DISTINCT FROM body#>'{scope,alert_ids}'
 THEN reasons:=array_append(reasons,'scope_changed'); END IF;
 IF (SELECT coalesce(jsonb_agg(alert_id ORDER BY alert_id),empty_members) FROM socai2.run_members
         WHERE tenant_id=p_tenant AND case_id=cid AND run_id=p_run) IS DISTINCT FROM body#>'{scope,alert_ids}'
    OR (SELECT coalesce(jsonb_agg(a ORDER BY a),empty_members) FROM jsonb_object_keys(body->'alerts') a) IS DISTINCT FROM body#>'{scope,alert_ids}'
    OR (SELECT coalesce(jsonb_agg(a ORDER BY a),empty_members) FROM jsonb_object_keys(b->'alerts') a) IS DISTINCT FROM body#>'{scope,alert_ids}'
 THEN reasons:=array_append(reasons,'frozen_members_unverified'); END IF;
 IF body->>'query_receipts_version' IS DISTINCT FROM 'socai2.case-queries.v1'
 THEN reasons:=array_append(reasons,'case_query_version_unsupported'); END IF;
 FOR k,item IN SELECT * FROM jsonb_each(body->'alerts')
 LOOP
  aid:=k::uuid;
  frozen:=b->'alerts'->k->'source';
  live:=socai2.baseline_member_basis(p_tenant,aid);
  SELECT * INTO rm FROM socai2.run_members WHERE tenant_id=p_tenant AND case_id=cid AND run_id=p_run AND alert_id=aid;
  IF NOT FOUND OR (item#>>'{alert,tenant_id}'=p_tenant::text AND item#>>'{alert,id}'=k
      AND item#>>'{membership,case_id}'=cid::text AND item#>>'{membership,alert_id}'=k
      AND frozen->>'material_state'='complete' AND item#>>'{material,has_raw}'='true'
      AND frozen->'revision'=item#>'{material,revision}'
      AND frozen->>'material_id'=rm.material_id::text AND item#>>'{material,id}'=rm.material_id::text
      AND item#>>'{alert,latest_material_id}'=rm.material_id::text
      AND frozen->>'feedback_id' IS NOT DISTINCT FROM rm.feedback_id::text
      AND frozen->>'triage_id' IS NOT DISTINCT FROM rm.triage_id::text
      AND item#>>'{feedback,id}' IS NOT DISTINCT FROM rm.feedback_id::text
      AND item#>>'{triage,id}' IS NOT DISTINCT FROM rm.triage_id::text) IS NOT TRUE OR live IS NULL
  THEN reasons:=array_append(reasons,'member_source_unverified');
  ELSIF live->'event_time' IS DISTINCT FROM frozen->'event_time'
      OR live->'event_time_source' IS DISTINCT FROM frozen->'event_time_source'
      OR live->'material_event_time' IS DISTINCT FROM frozen->'material_event_time'
  THEN reasons:=array_append(reasons,'member_time_changed');
  ELSIF live IS DISTINCT FROM frozen THEN reasons:=array_append(reasons,'member_versions_changed');
  END IF;
  IF socai2.baseline_queries_match(p_tenant,aid,item) IS NOT TRUE
  THEN reasons:=array_append(reasons,'paired_alert_queries_changed'); END IF;
 END LOOP;
 FOR k,item IN SELECT * FROM jsonb_each(body->'incidents')
 LOOP
  IF b->'incidents' ? k THEN
   issue:=socai2.baseline_incident_issue(p_tenant,k::uuid,item,b->'incidents'->k);
   IF issue IS NOT NULL THEN reasons:=array_append(reasons,issue); END IF;
  ELSIF item->>'diagnosis_usable'='true' OR EXISTS(
    SELECT FROM jsonb_array_elements(item#>'{analysis_material,units}') u
     WHERE u->>'kind' IN ('finding','question') AND u#>>'{value,state}' IS DISTINCT FROM 'not_reviewed'
       AND u#>'{scope,alert_ids}' ?| ARRAY(SELECT jsonb_object_keys(body->'alerts')))
  THEN
   reasons:=array_append(reasons,'incident_source_unverified');
  END IF;
 END LOOP;
 IF EXISTS(SELECT FROM jsonb_object_keys(b->'incidents') n WHERE NOT (body->'incidents' ? n))
 THEN reasons:=array_append(reasons,'incident_source_unverified'); END IF;
 -- Ignore management-only edits. Completion and re-attestation keep their
 -- existing meaning, including the full scope, source references and signer.
 IF EXISTS(SELECT FROM jsonb_each(body->'tasks') x
    WHERE (x.value->>'usable_feedback'='true') IS DISTINCT FROM (b->'tasks' ? x.key))
 THEN reasons:=array_append(reasons,'task_source_unverified'); END IF;
 IF EXISTS(
   SELECT FROM socai2.tasks t JOIN socai2.task_revisions v
      ON v.tenant_id=t.tenant_id AND v.case_id=cid AND v.task_id=t.id AND v.id=t.current_revision_id
   WHERE t.tenant_id=p_tenant AND t.case_id=cid AND
     CASE WHEN b->'tasks' ? t.id::text THEN
       socai2.task_feedback_signature(to_jsonb(v)) IS DISTINCT FROM
         socai2.task_feedback_signature(body->'tasks'->(t.id::text)->'revision')
       OR socai2.basis_generation(p_tenant,'task',t.id) IS DISTINCT FROM (b->'tasks'->>(t.id::text))::bigint
     ELSE
       -- No effective feedback in C1. Only a newly applicable completion
       -- changes this Case. Dropping an out-of-scope statement cannot do so.
       v.state='completed' AND v.id::text IS DISTINCT FROM body->'tasks'->(t.id::text)#>>'{revision,id}'
       AND jsonb_typeof(v.result_scope->'alert_ids')='array' AND jsonb_array_length(v.result_scope->'alert_ids')>0
       AND body#>'{scope,alert_ids}' @> (v.result_scope->'alert_ids')
       AND NOT EXISTS(SELECT FROM jsonb_array_elements(v.source_refs) ref WHERE NOT (
         CASE ref->>'type'
           WHEN 'alert_material' THEN EXISTS(SELECT FROM socai2.alert_materials x WHERE x.tenant_id=p_tenant
             AND x.id=(ref->>'id')::uuid AND body->'alerts' ? x.alert_id::text)
           WHEN 'artifact' THEN EXISTS(SELECT FROM socai2.artifacts x WHERE x.tenant_id=p_tenant
             AND x.id=(ref->>'id')::uuid AND (x.case_id=cid OR (x.case_id IS NULL AND body->'alerts' ? x.alert_id::text)))
           WHEN 'result' THEN EXISTS(SELECT FROM socai2.results x WHERE x.tenant_id=p_tenant
             AND x.id=(ref->>'id')::uuid AND x.case_id=cid)
           WHEN 'task_revision' THEN EXISTS(SELECT FROM socai2.task_revisions x WHERE x.tenant_id=p_tenant
             AND x.id=(ref->>'id')::uuid AND x.case_id=cid)
           ELSE false END))
     END
 ) OR EXISTS(SELECT FROM jsonb_object_keys(b->'tasks') tid WHERE NOT EXISTS(
    SELECT FROM socai2.tasks t WHERE t.tenant_id=p_tenant AND t.case_id=cid AND t.id=tid::uuid))
 THEN reasons:=array_append(reasons,'human_feedback_changed'); END IF;
 SELECT coalesce(array_agg(reason ORDER BY first_seen),ARRAY[]::text[]) INTO reasons
 FROM (SELECT reason,min(n) first_seen FROM unnest(reasons) WITH ORDINALITY u(reason,n) GROUP BY reason) distinct_reasons;
 RETURN jsonb_build_object('state',CASE
    WHEN reasons && ARRAY['frozen_members_unverified','member_source_unverified','incident_source_unverified',
                          'case_query_version_unsupported','task_source_unverified'] THEN 'unverified'
    WHEN cardinality(reasons)>0 THEN 'stale' ELSE 'current' END,'reasons',to_jsonb(reasons));
EXCEPTION WHEN data_exception THEN
 RETURN jsonb_build_object('state','unverified','reasons',jsonb_build_array('frozen_basis_invalid'));
END $fn$;

INSERT INTO public.aisoc_schema_migrations(name)
VALUES ('161_socai2_confirmed_followup.sql') ON CONFLICT (name) DO NOTHING;
