-- R1b. Preserve the immutable C1 and 123-138. The four-column revision
-- directory tracks pointer withdrawal/reinstatement, including within one tx.
DO $preflight$
BEGIN
 IF current_database() IS DISTINCT FROM current_setting('socai2.migration.expected_database',true)
    OR to_regclass('public.aisoc_schema_migrations') IS NULL THEN
  RAISE EXCEPTION 'baseline_basis_migration_target_mismatch';
 END IF;
 PERFORM pg_advisory_xact_lock(hashtext('socai2'),hashtext('schema-initialization'));
 IF NOT EXISTS (SELECT FROM public.aisoc_schema_migrations WHERE name='138_socai2_response_advice.sql') THEN
  RAISE EXCEPTION 'baseline_basis_migration_baseline_missing';
 END IF;
END $preflight$;

CREATE TABLE IF NOT EXISTS socai2.baseline_source_revisions (
 tenant_id uuid NOT NULL, source_kind text NOT NULL CHECK (source_kind IN ('alert','incident','task','link')),
 source_id uuid NOT NULL, revision bigint NOT NULL CHECK (revision>0),
 PRIMARY KEY (tenant_id,source_kind,source_id)
);
ALTER TABLE socai2.baseline_source_revisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE socai2.baseline_source_revisions FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_scope ON socai2.baseline_source_revisions;
CREATE POLICY tenant_scope ON socai2.baseline_source_revisions
 USING (tenant_id=public.current_tenant_id()) WITH CHECK (tenant_id=public.current_tenant_id());

-- No runtime role needs to write the directory, including the ingress writer.
CREATE OR REPLACE FUNCTION socai2.bump_basis_generation()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $fn$
BEGIN
 IF TG_TABLE_SCHEMA <> 'socai2' OR TG_TABLE_NAME NOT IN ('alerts','incidents','tasks','incident_alerts')
    OR OLD.tenant_id IS DISTINCT FROM public.current_tenant_id() THEN
  RAISE EXCEPTION 'invalid basis trigger context' USING ERRCODE='42501';
 END IF;
 IF TG_TABLE_NAME='incident_alerts' AND TG_OP='UPDATE' THEN
  IF (OLD.incident_id,OLD.alert_id) IS NOT DISTINCT FROM (NEW.incident_id,NEW.alert_id)
  THEN RETURN NULL; END IF;
 END IF;
 IF TG_TABLE_NAME='tasks' THEN
  IF (SELECT socai2.task_feedback_signature(to_jsonb(v)) FROM socai2.task_revisions v
      WHERE v.tenant_id=OLD.tenant_id AND v.task_id=OLD.id AND v.id=OLD.current_revision_id)
     IS NOT DISTINCT FROM
     (SELECT socai2.task_feedback_signature(to_jsonb(v)) FROM socai2.task_revisions v
      WHERE v.tenant_id=NEW.tenant_id AND v.task_id=NEW.id AND v.id=NEW.current_revision_id)
  THEN RETURN NULL; END IF;
 END IF;
 INSERT INTO socai2.baseline_source_revisions AS b(tenant_id,source_kind,source_id,revision)
 VALUES(OLD.tenant_id,TG_ARGV[0],OLD.id,1)
 ON CONFLICT (tenant_id,source_kind,source_id) DO UPDATE SET revision=b.revision+1;
 RETURN NULL;
END $fn$;
REVOKE ALL ON FUNCTION socai2.bump_basis_generation() FROM PUBLIC;
DROP TRIGGER IF EXISTS basis_revision ON socai2.alerts;
CREATE TRIGGER basis_revision AFTER UPDATE OF latest_material_id,latest_triage_id,latest_feedback_id,event_time,event_time_source
 ON socai2.alerts FOR EACH ROW WHEN (
 (OLD.latest_material_id,OLD.latest_triage_id,OLD.latest_feedback_id,OLD.event_time,OLD.event_time_source)
 IS DISTINCT FROM (NEW.latest_material_id,NEW.latest_triage_id,NEW.latest_feedback_id,NEW.event_time,NEW.event_time_source))
 EXECUTE FUNCTION socai2.bump_basis_generation('alert');
DROP TRIGGER IF EXISTS basis_revision ON socai2.incidents;
CREATE TRIGGER basis_revision AFTER UPDATE OF latest_diagnosis_id ON socai2.incidents
 FOR EACH ROW WHEN (OLD.latest_diagnosis_id IS DISTINCT FROM NEW.latest_diagnosis_id)
 EXECUTE FUNCTION socai2.bump_basis_generation('incident');
DROP TRIGGER IF EXISTS basis_revision ON socai2.tasks;
CREATE TRIGGER basis_revision AFTER UPDATE OF current_revision_id ON socai2.tasks
 FOR EACH ROW WHEN (OLD.current_revision_id IS DISTINCT FROM NEW.current_revision_id)
 EXECUTE FUNCTION socai2.bump_basis_generation('task');
DROP TRIGGER IF EXISTS basis_revision ON socai2.incident_alerts;
CREATE TRIGGER basis_revision AFTER DELETE OR UPDATE OF incident_id,alert_id ON socai2.incident_alerts
 FOR EACH ROW EXECUTE FUNCTION socai2.bump_basis_generation('link');

CREATE OR REPLACE FUNCTION socai2.basis_generation(t uuid,k text,s uuid)
RETURNS bigint LANGUAGE sql STABLE SET search_path=pg_catalog AS $fn$
 SELECT coalesce((SELECT revision FROM socai2.baseline_source_revisions
    WHERE tenant_id=t AND source_kind=k AND source_id=s),0)
$fn$;

CREATE OR REPLACE FUNCTION socai2.baseline_member_basis(t uuid,aid uuid)
RETURNS jsonb LANGUAGE sql STABLE SET search_path=pg_catalog SET timezone='UTC' AS $fn$
 SELECT jsonb_build_object('generation',socai2.basis_generation(t,'alert',aid),
   'material_id',a.latest_material_id,'triage_id',a.latest_triage_id,'feedback_id',a.latest_feedback_id,
   'revision',m.revision,'material_state',m.material_state,'sha256',m.sha256,'source_version',m.source_version,
   'event_time',a.event_time,'event_time_source',a.event_time_source,
   'material_event_time',m.raw_json->'event_time')
 FROM socai2.alerts a LEFT JOIN socai2.alert_materials m
   ON m.tenant_id=t AND m.alert_id=aid AND m.id=a.latest_material_id
 WHERE a.tenant_id=t AND a.id=aid
$fn$;

-- Resolve exactly the context and policy named by this Run's manifest. Never
-- pick the first/last artifact on the Run or upgrade a historical snapshot.
CREATE OR REPLACE FUNCTION socai2.baseline_bound_context(t uuid,rid uuid)
RETURNS jsonb LANGUAGE sql STABLE SET search_path=pg_catalog,socai2 AS $fn$
 SELECT f.content_json
 FROM socai2.runs r JOIN socai2.artifacts m ON m.tenant_id=t AND m.run_id=rid AND m.case_id=r.case_id
   AND m.id=r.input_artifact_id AND m.kind='input_snapshot' AND m.schema_version='socai2.page-model.v1'
   AND m.material_state='complete' AND m.blob_ref IS NULL
 JOIN socai2.artifacts f ON f.tenant_id=t AND f.run_id=rid AND f.case_id=r.case_id
   AND f.kind='source_snapshot' AND f.schema_version='socai2.baseline-context.v1'
   AND f.material_state='complete' AND f.blob_ref IS NULL AND f.step_id IS NULL
 JOIN socai2.artifacts p ON p.tenant_id=t AND p.run_id=rid AND p.case_id=r.case_id
   AND p.kind='source_snapshot' AND p.schema_version='socai2.runtime-policy.v1'
   AND p.material_state='complete' AND p.blob_ref IS NULL AND p.step_id IS NULL
 WHERE r.tenant_id=t AND r.id=rid AND r.kind='baseline' AND r.scope_kind='whole_case'
   AND m.content_json->>'projection_version'='socai2.baseline-manifest.v2'
   AND m.content_json->>'run_kind'='baseline' AND m.content_json->'scope_revision'=to_jsonb(r.scope_revision)
   AND m.content_json->'scope'=f.content_json->'scope'
   AND m.content_json->'basis_binding'=jsonb_build_object('context_id',f.id,'context_sha256',f.sha256,
       'policy_id',p.id,'policy_sha256',p.sha256)
   AND m.content_json->'source_materials' @> jsonb_build_array(jsonb_build_object('type','artifact','id',f.id),
       jsonb_build_object('type','artifact','id',p.id))
   AND 1=(SELECT count(*) FROM socai2.artifacts x WHERE x.tenant_id=t AND x.case_id=r.case_id AND x.run_id=rid
      AND x.kind='source_snapshot' AND x.schema_version=f.schema_version AND m.content_json->'source_materials'
      @> jsonb_build_array(jsonb_build_object('type','artifact','id',x.id)))
   AND f.content_json->>'schema_version'=f.schema_version AND f.content_json->>'case_id'=r.case_id::text
   AND f.content_json#>>'{case,id}'=r.case_id::text AND f.content_json#>>'{case,tenant_id}'=t::text
   AND f.content_json#>'{case,scope_revision}'=to_jsonb(r.scope_revision)
   AND f.content_json#>>'{basis,version}'='socai2.baseline-basis.v1'
$fn$;

-- Recheck the same paired A tool rows used in case_query_snapshot.capture_sql,
-- also on the direct database adoption path.
CREATE OR REPLACE FUNCTION socai2.baseline_queries_match(t uuid,aid uuid,item jsonb)
RETURNS boolean LANGUAGE sql STABLE SET search_path=pg_catalog,socai2 AS $fn$
 SELECT CASE WHEN item->>'triage_usable'='true' THEN
   EXISTS(SELECT FROM socai2.runs ar JOIN socai2.alert_assessments aa
     ON aa.tenant_id=t AND aa.alert_id=aid AND aa.kind='triage' AND aa.source_run_id=ar.id
     AND aa.id::text=item#>>'{triage,id}' AND aa.input_material_id::text=item#>>'{material,id}'
     WHERE ar.tenant_id=t AND ar.id=(item#>>'{triage,source_run_id}')::uuid
       AND ar.alert_id=aid AND ar.kind='alert_basic' AND ar.state='completed')
   AND item->'queries'=(SELECT coalesce(jsonb_agg(to_jsonb(receipt) ORDER BY receipt.step_id,receipt.id),'[]'::jsonb)
    FROM (SELECT f.id,f.tenant_id,f.alert_id,f.run_id,f.step_id,f.kind,f.schema_version,
         f.content_json,f.sha256,f.size_bytes,f.material_state,f.blob_ref,
         s.output_artifact_id,s.kind AS step_kind,s.state AS step_state,r.state AS source_run_state
       FROM socai2.artifacts f JOIN socai2.run_steps s ON s.tenant_id=f.tenant_id
         AND s.run_id=f.run_id AND s.id=f.step_id AND s.output_artifact_id=f.id
       JOIN socai2.runs r ON r.tenant_id=f.tenant_id AND r.id=f.run_id AND r.alert_id=f.alert_id
       WHERE f.tenant_id=t AND f.alert_id=aid AND f.run_id=(item#>>'{triage,source_run_id}')::uuid
         AND f.kind='tool_response' AND s.kind='tool' AND r.kind='alert_basic' AND r.state='completed') receipt)
 ELSE item->'queries'='[]'::jsonb END
$fn$;

-- Keep polarity and original ownership. The new input artifact id only
-- identifies its Run: compare its field paths rather than generated UUIDs.
CREATE OR REPLACE FUNCTION socai2.baseline_relevant_findings(d jsonb,owners text[])
RETURNS jsonb LANGUAGE sql IMMUTABLE SET search_path=pg_catalog AS $fn$
 WITH relevant AS (
   SELECT row_value FROM jsonb_array_elements(coalesce(d#>'{diagnosis,findings}','[]')) row_value
   WHERE row_value#>'{scope,alert_ids}' ?| owners
 ), normalized AS (
   SELECT (row_value-ARRAY['id','support','counterevidence']) ||
      (SELECT jsonb_object_agg(field_name,coalesce((
           SELECT jsonb_agg(ref ORDER BY ref) FROM (
             SELECT CASE WHEN src->>'type'='artifact' AND src->>'id'=d->>'input_artifact_id'
                        THEN src-'id' ELSE src END AS ref
             FROM jsonb_array_elements(row_value->field_name) src) refs
         ),'[]'::jsonb)) FROM unnest(ARRAY['support','counterevidence']) field_name) AS finding
     FROM relevant
 )
 SELECT coalesce(jsonb_agg(finding ORDER BY finding),'[]'::jsonb) FROM normalized
$fn$;

-- Check the frozen I and every selected input even if only one member was
-- visible to the Case. An unrelated new incident member is not a dependency.
CREATE OR REPLACE FUNCTION socai2.baseline_incident_issue(t uuid,iid uuid,item jsonb,b jsonb)
RETURNS text LANGUAGE plpgsql STABLE SET search_path=pg_catalog,socai2 AS $fn$
DECLARE mat jsonb:=item->'analysis_material'; input jsonb; sid uuid:=(b->>'source_run_id')::uuid;
 old_id uuid:=(item#>>'{incident,latest_diagnosis_id}')::uuid; now_id uuid; orig jsonb;
 member jsonb; aid uuid; live jsonb; saved jsonb; selected jsonb; gen bigint; owners text[];
BEGIN
 SELECT i.latest_diagnosis_id,socai2.basis_generation(t,'incident',iid) INTO now_id,gen
 FROM socai2.incidents i WHERE i.tenant_id=t AND i.id=iid;
 IF NOT FOUND OR (mat->>'version'='socai2.case-incident-material.v1'
    AND mat->>'tenant_id'=t::text AND mat->>'incident_id'=iid::text
    AND mat->>'source_run_id'=sid::text AND mat#>>'{business_view,input_digest}'=b->>'input_digest'
    AND jsonb_typeof(b->'selected')='object' AND b->'selected'<>'{}'::jsonb) IS NOT TRUE
 THEN RETURN 'incident_source_unverified'; END IF;
 SELECT f.content_json INTO input
 FROM socai2.runs r JOIN socai2.artifacts f ON f.tenant_id=t AND f.id=r.input_artifact_id
   AND f.run_id=sid AND f.incident_id=iid AND f.kind='input_snapshot'
 JOIN socai2.analysis_attempts a ON a.tenant_id=t AND a.run_id=sid AND a.subject_type='incident'
   AND a.subject_id=iid AND a.kind='incident_diagnosis' AND a.id::text=mat->>'attempt_id'
   AND a.input_artifact_id=f.id AND a.input_digest=b->>'input_digest'
   AND a.local_state='ended' AND a.local_ended_at IS NOT NULL AND a.outcome=r.state
 JOIN socai2.analysis_tasks task ON task.tenant_id=t AND task.id=a.task_id AND task.id::text=mat->>'task_id'
   AND task.subject_type='incident' AND task.subject_id=iid AND task.kind=a.kind
   AND task.state IN ('completed','failed') AND task.ended_at IS NOT NULL AND task.next_retry_at IS NULL
   AND (task.observed_input_digest IS NULL OR task.observed_input_digest=a.input_digest)
 WHERE r.tenant_id=t AND r.id=sid AND r.incident_id=iid AND r.kind='incident_diagnosis'
   AND r.state=b->>'run_state' AND f.id::text=mat#>>'{input,id}'
   AND f.content_json->'input_selection'=mat->'input_selection'
   AND f.content_json#>>'{parent,id}'=iid::text AND f.content_json#>>'{parent,tenant_id}'=t::text
   AND NOT EXISTS(SELECT FROM socai2.analysis_attempts later WHERE later.tenant_id=t
                    AND later.task_id=a.task_id AND later.attempt_no>a.attempt_no);
 IF NOT FOUND THEN RETURN 'incident_source_unverified'; END IF;
 FOR orig IN SELECT value FROM jsonb_array_elements(mat->'originals' ||
     jsonb_build_array(mat->'input',mat->'response',mat->'receipt_source')) WHERE value<>'null'::jsonb
 LOOP
  IF NOT EXISTS(SELECT FROM socai2.artifacts f WHERE f.tenant_id=t AND f.run_id=sid
     AND f.incident_id=iid AND f.id=(orig->>'id')::uuid AND f.schema_version=orig->>'schema_version'
     AND f.kind=orig->>'kind' AND f.sha256=orig->>'sha256' AND f.size_bytes=(orig->>'size_bytes')::bigint
     AND f.material_state='complete' AND f.blob_ref IS NULL AND f.content_json IS NOT NULL)
  THEN RETURN 'incident_source_unverified'; END IF;
 END LOOP;
 IF (jsonb_typeof(b->'paths')='object' AND b->'paths'<>'{}'::jsonb
      AND jsonb_typeof(mat->'units')='array' AND jsonb_typeof(mat->'originals')='array'
      AND mat#>>'{receipt_source,id}' IS NOT NULL AND b->'batch' IN ('true'::jsonb,'false'::jsonb)
      AND mat#>>'{receipt,run_id}'=sid::text AND mat#>'{receipt,input_artifact_id}'=mat#>'{input,id}'
      AND jsonb_array_length(mat->'originals')=jsonb_array_length(mat#>'{receipt,originals}')
      AND jsonb_array_length(mat->'originals')>0
      AND (mat#>>'{receipt,execution,kind}'='program' OR mat#>>'{response,id}' IS NOT NULL))
     IS NOT TRUE OR EXISTS(
   SELECT FROM jsonb_array_elements(mat#>'{receipt,originals}') ref WHERE NOT EXISTS(
     SELECT FROM jsonb_array_elements(mat->'originals') entry
       WHERE entry->'id'=ref->'artifact_id' AND entry->'sha256'=ref->'sha256'))
    OR EXISTS(
   SELECT FROM jsonb_each(b->'paths') x
    WHERE NOT EXISTS(SELECT FROM jsonb_array_elements(mat->'units') WITH ORDINALITY u(unit,n)
          WHERE x.key='$.incidents.'||iid::text||'.analysis_material.units.'||(n-1)::text||'.value'
            AND jsonb_array_length(x.value)>0 AND unit#>'{scope,alert_ids}' @> x.value
            AND item->'case_member_ids' @> x.value))
 THEN RETURN 'incident_source_unverified'; END IF;
 IF item->'diagnosis'<>'null'::jsonb AND NOT EXISTS(
    SELECT FROM socai2.incident_diagnoses d WHERE d.tenant_id=t AND d.incident_id=iid
      AND d.source_run_id=sid AND d.id::text=item#>>'{diagnosis,id}'
      AND d.input_artifact_id::text=mat#>>'{input,id}' AND d.source_fingerprint=mat#>>'{input,sha256}'
      AND d.state='completed' AND d.diagnosis=item#>'{diagnosis,diagnosis}'
      AND d.open_questions IS NOT DISTINCT FROM nullif(item#>'{diagnosis,open_questions}','null'::jsonb)
      AND d.summary IS NOT DISTINCT FROM item#>>'{diagnosis,summary}'
      AND d.business_verdict IS NOT DISTINCT FROM item#>>'{diagnosis,business_verdict}')
 THEN RETURN 'incident_source_unverified'; END IF;
 selected:=input#>'{input_selection,selected_alert_ids}';
 IF (SELECT jsonb_agg(k ORDER BY k) FROM jsonb_object_keys(b->'selected') k)
     IS DISTINCT FROM (SELECT jsonb_agg(k ORDER BY k) FROM jsonb_array_elements_text(selected) k)
    OR jsonb_array_length(input->'members') IS DISTINCT FROM jsonb_array_length(selected)
 THEN RETURN 'incident_source_unverified'; END IF;
 FOR member IN SELECT value FROM jsonb_array_elements(input->'members')
 LOOP
  aid:=(member#>>'{alert,id}')::uuid;
  saved:=b->'selected'->(aid::text)->'source';
  live:=socai2.baseline_member_basis(t,aid);
  IF (saved->'material_id'=member#>'{material,id}' AND saved->'revision'=member#>'{material,revision}'
       AND saved->>'material_state'='complete' AND member#>>'{material,tenant_id}'=t::text
       AND member#>>'{material,alert_id}'=aid::text
       AND saved->'source_version'=member#>'{material,source_version}'
       AND saved->'material_event_time' IS NOT DISTINCT FROM coalesce(member#>'{material,raw_json,event_time}','null'::jsonb))
     IS NOT TRUE OR live IS NULL THEN RETURN 'incident_source_unverified'; END IF;
  IF NOT EXISTS(SELECT FROM socai2.incident_alerts l WHERE l.tenant_id=t AND l.incident_id=iid AND l.alert_id=aid
      AND l.id::text=member#>>'{membership,id}'
      AND socai2.basis_generation(t,'link',l.id)=(b->'links'->>(aid::text))::bigint)
  THEN RETURN 'incident_membership_changed'; END IF;
  IF live->'event_time' IS DISTINCT FROM saved->'event_time'
      OR live->'event_time_source' IS DISTINCT FROM saved->'event_time_source'
      OR live->'material_event_time' IS DISTINCT FROM saved->'material_event_time'
      OR (saved->>'event_time')::timestamptz IS DISTINCT FROM (member#>>'{alert,event_time}')::timestamptz
      OR saved->'event_time_source' IS DISTINCT FROM member#>'{alert,event_time_source}'
  THEN RETURN 'incident_time_changed'; END IF;
  IF live IS DISTINCT FROM saved THEN RETURN 'incident_member_versions_changed'; END IF;
  IF input#>>ARRAY['triage_validation',aid::text,'usable']='true' AND NOT EXISTS (
     SELECT FROM socai2.runs ar WHERE ar.tenant_id=t AND ar.id=(member#>>'{triage,source_run_id}')::uuid
      AND ar.alert_id=aid AND ar.kind='alert_basic' AND ar.state='completed')
  THEN RETURN 'incident_source_unverified'; END IF;
  IF input ? 'query_receipts_version' AND input#>>ARRAY['triage_validation',aid::text,'usable']='true'
    AND input->'triage_queries'->(aid::text) IS DISTINCT FROM (
      SELECT coalesce(jsonb_agg(to_jsonb(q) ORDER BY q.step_id,q.id),'[]'::jsonb)
       FROM (SELECT f.id,f.tenant_id,f.alert_id,f.run_id,f.step_id,f.kind,f.schema_version,
                    f.content_json,f.sha256,f.size_bytes,f.material_state,f.blob_ref
             FROM socai2.artifacts f JOIN socai2.run_steps s ON s.tenant_id=t AND s.run_id=f.run_id
               AND s.id=f.step_id AND s.output_artifact_id=f.id
            WHERE f.tenant_id=t AND f.alert_id=aid AND f.run_id=(member#>>'{triage,source_run_id}')::uuid
              AND f.kind='tool_response' AND s.kind='tool') q)
  THEN RETURN 'incident_queries_changed'; END IF;
 END LOOP;
 IF b->>'batch'='true' AND (SELECT count(*) FROM socai2.incident_alerts WHERE tenant_id=t AND incident_id=iid)
       IS DISTINCT FROM (input#>>'{input_selection,total_member_count}')::bigint
 THEN RETURN 'incident_batch_scope_changed'; END IF;
 -- A different ID alone cannot establish a new conclusion. No equivalence
 -- classification can reauthorize adoption of the old signed result.
 IF now_id IS DISTINCT FROM old_id THEN
  IF now_id IS NULL THEN RETURN 'incident_diagnosis_withdrawn'; END IF;
  IF NOT EXISTS(SELECT FROM socai2.incident_diagnoses d WHERE d.tenant_id=t AND d.incident_id=iid
       AND d.id=now_id AND d.state='completed' AND d.diagnosis->>'validation_state'='accepted')
  THEN RETURN 'incident_source_unverified'; END IF;
  IF EXISTS(SELECT FROM socai2.incident_diagnoses d WHERE d.tenant_id=t AND d.incident_id=iid AND d.id=now_id
    AND (d.summary IS DISTINCT FROM item#>>'{diagnosis,summary}'
      OR d.business_verdict IS DISTINCT FROM item#>>'{diagnosis,business_verdict}'
      OR d.diagnosis->'conclusion' IS DISTINCT FROM item#>'{diagnosis,diagnosis,conclusion}'
      OR d.diagnosis->'limitations' IS DISTINCT FROM item#>'{diagnosis,diagnosis,limitations}'))
  THEN RETURN 'incident_conclusion_changed'; END IF;
  SELECT array_agg(DISTINCT owner_id) INTO owners
    FROM jsonb_each(b->'paths') x, LATERAL jsonb_array_elements_text(x.value) owner_id;
  IF owners IS NULL THEN RETURN 'incident_source_unverified'; END IF;
  IF EXISTS(SELECT FROM socai2.incident_diagnoses d WHERE d.tenant_id=t AND d.incident_id=iid AND d.id=now_id
     AND EXISTS(SELECT FROM unnest(owners) owner_id,
                 unnest(ARRAY['analyzed_ids','not_reviewed_ids','missing_ids']) field_name
       WHERE (d.diagnosis#>'{delivery_assessment,member_coverage}'->field_name ? owner_id)
         IS DISTINCT FROM (item#>'{diagnosis,diagnosis,delivery_assessment,member_coverage}'->field_name ? owner_id)))
  THEN RETURN 'incident_coverage_changed'; END IF;
  IF EXISTS(SELECT FROM socai2.incident_diagnoses d WHERE d.tenant_id=t AND d.incident_id=iid AND d.id=now_id
     AND socai2.baseline_relevant_findings(to_jsonb(d),owners)
       IS DISTINCT FROM socai2.baseline_relevant_findings(item->'diagnosis',owners))
  THEN RETURN 'incident_evidence_changed'; END IF;
  IF EXISTS(SELECT FROM socai2.incident_diagnoses d WHERE d.tenant_id=t AND d.incident_id=iid AND d.id=now_id
     AND (SELECT jsonb_agg(q-ARRAY['id','evidence_refs'] ORDER BY q-ARRAY['id','evidence_refs'])
          FROM jsonb_array_elements(d.open_questions) q WHERE q#>'{scope,alert_ids}' ?| owners) IS DISTINCT FROM
         (SELECT jsonb_agg(q-ARRAY['id','evidence_refs'] ORDER BY q-ARRAY['id','evidence_refs'])
          FROM jsonb_array_elements(item#>'{diagnosis,open_questions}') q WHERE q#>'{scope,alert_ids}' ?| owners))
  THEN RETURN 'incident_question_changed'; END IF;
  RETURN 'incident_version_changed';
 END IF;
 IF b->>'generation' IS NULL THEN RETURN 'incident_source_unverified'; END IF;
 IF gen IS DISTINCT FROM (b->>'generation')::bigint THEN RETURN 'incident_reference_interrupted'; END IF;
 RETURN NULL;
END $fn$;

CREATE OR REPLACE FUNCTION socai2.baseline_input_freshness(p_tenant uuid,p_run uuid)
RETURNS jsonb LANGUAGE plpgsql STABLE SET search_path=pg_catalog,socai2 AS $fn$
DECLARE body jsonb:=socai2.baseline_bound_context(p_tenant,p_run); b jsonb:=body->'basis';
 reasons text[]:=ARRAY[]::text[]; issue text; cid uuid; rev bigint; k text; item jsonb;
 live jsonb; frozen jsonb; rm socai2.run_members%ROWTYPE; aid uuid; cas socai2.cases%ROWTYPE;
BEGIN
 IF body IS NULL OR (jsonb_typeof(b->'alerts')='object' AND jsonb_typeof(b->'incidents')='object'
      AND jsonb_typeof(b->'tasks')='object' AND jsonb_typeof(body->'alerts')='object'
      AND body->'alerts'<>'{}'::jsonb AND body#>>'{scope,kind}'='whole_case') IS NOT TRUE THEN
  RETURN jsonb_build_object('state','unverified','reasons',jsonb_build_array('frozen_context_unavailable'));
 END IF;
 cid:=(body->>'case_id')::uuid;
 rev:=(body#>>'{case,scope_revision}')::bigint;
 SELECT * INTO cas FROM socai2.cases WHERE tenant_id=p_tenant AND id=cid;
 IF NOT FOUND OR cas.scope_revision IS DISTINCT FROM rev OR
    (SELECT jsonb_agg(alert_id ORDER BY alert_id) FROM socai2.case_alerts WHERE tenant_id=p_tenant AND case_id=cid)
      IS DISTINCT FROM body#>'{scope,alert_ids}'
 THEN reasons:=array_append(reasons,'scope_changed'); END IF;
 IF (SELECT jsonb_agg(alert_id ORDER BY alert_id) FROM socai2.run_members
         WHERE tenant_id=p_tenant AND case_id=cid AND run_id=p_run) IS DISTINCT FROM body#>'{scope,alert_ids}'
    OR (SELECT jsonb_agg(a ORDER BY a) FROM jsonb_object_keys(body->'alerts') a) IS DISTINCT FROM body#>'{scope,alert_ids}'
    OR (SELECT jsonb_agg(a ORDER BY a) FROM jsonb_object_keys(b->'alerts') a) IS DISTINCT FROM body#>'{scope,alert_ids}'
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

-- Human judgment is a write barrier. An analyst who sees the new judgment
-- may still explicitly select a model Result with otherwise current inputs.
CREATE OR REPLACE FUNCTION socai2.baseline_write_freshness(t uuid,rid uuid)
RETURNS jsonb LANGUAGE sql STABLE SET search_path=pg_catalog,socai2 AS $fn$
 WITH checked AS MATERIALIZED (SELECT socai2.baseline_input_freshness(t,rid) AS fresh),
 guard AS (SELECT CASE WHEN c.handling_status='resolved' THEN 'case_reopen_required'
      WHEN EXISTS(SELECT FROM socai2.case_assessments a WHERE a.tenant_id=t AND a.case_id=c.id
        AND a.origin='human' AND a.revision>coalesce(
            (socai2.baseline_bound_context(t,rid)#>>'{current_assessment,revision}')::bigint,0))
        THEN 'human_assessment_changed' END AS issue
   FROM socai2.runs r JOIN socai2.cases c ON c.tenant_id=t AND c.id=r.case_id
   WHERE r.tenant_id=t AND r.id=rid AND r.kind='baseline')
 SELECT CASE WHEN issue IS NULL OR fresh->>'state'='unverified' THEN fresh
        ELSE jsonb_build_object('state','stale','reasons',(fresh->'reasons')||jsonb_build_array(issue)) END
 FROM checked LEFT JOIN guard ON true
$fn$;

-- Called only after taking the Case lock. Locks use the same Alert -> Incident
-- ordering as upstream publication. A second statement takes a fresh snapshot.
CREATE OR REPLACE FUNCTION socai2.lock_baseline_basis(t uuid,rid uuid)
RETURNS void LANGUAGE plpgsql SET search_path=pg_catalog,socai2 AS $fn$
DECLARE b jsonb:=socai2.baseline_bound_context(t,rid)->'basis';
BEGIN
 PERFORM a.id FROM socai2.alerts a WHERE a.tenant_id=t AND a.id IN (
   SELECT k::uuid FROM jsonb_object_keys(b->'alerts') k UNION
   SELECT k::uuid FROM jsonb_each(b->'incidents') i,LATERAL jsonb_object_keys(i.value->'selected') k)
   ORDER BY a.id FOR SHARE;
 PERFORM i.id FROM socai2.incidents i WHERE i.tenant_id=t
   AND i.id IN (SELECT k::uuid FROM jsonb_object_keys(b->'incidents') k) ORDER BY i.id FOR SHARE;
 PERFORM l.id FROM socai2.incident_alerts l WHERE l.tenant_id=t
   AND l.incident_id IN (SELECT k::uuid FROM jsonb_object_keys(b->'incidents') k)
   AND b->'incidents'->(l.incident_id::text)->'selected' ? l.alert_id::text ORDER BY l.id FOR SHARE;
END $fn$;

-- Preserve 137 automatic partial-coverage and human judgment protections.
CREATE OR REPLACE FUNCTION socai2.auto_adopt_baseline_result(p_tenant uuid,p_result uuid)
RETURNS jsonb LANGUAGE plpgsql SET search_path=pg_catalog,socai2 AS $fn$
DECLARE res socai2.results%ROWTYPE; run socai2.runs%ROWTYPE; cas socai2.cases%ROWTYPE;
 cur socai2.case_assessments%ROWTYPE; prior_id uuid; next_id uuid:=gen_random_uuid();
 act_id uuid:=gen_random_uuid(); op_id uuid:=gen_random_uuid(); ts timestamptz:=clock_timestamp();
 next_revision bigint; svc jsonb; freshness jsonb;
BEGIN
 IF p_tenant IS DISTINCT FROM public.current_tenant_id() OR p_tenant IS NULL THEN
  RAISE EXCEPTION 'explicit tenant context required' USING ERRCODE='42501';
 END IF;
 SELECT * INTO res FROM socai2.results WHERE tenant_id=p_tenant AND id=p_result;
 IF NOT FOUND THEN RAISE EXCEPTION 'result not found' USING ERRCODE='23503'; END IF;
 SELECT * INTO cas FROM socai2.cases WHERE tenant_id=p_tenant AND id=res.case_id FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'case not found' USING ERRCODE='23503'; END IF;
 SELECT a.id INTO prior_id FROM socai2.case_assessments a
  JOIN socai2.case_assessment_sources s ON s.tenant_id=a.tenant_id AND s.assessment_id=a.id
  WHERE a.tenant_id=p_tenant AND a.case_id=cas.id AND s.result_id=res.id
    AND a.operation_key='baseline-auto:'||res.id::text LIMIT 1;
 IF FOUND THEN RETURN jsonb_build_object('state','already_adopted','assessment_id',prior_id); END IF;
 SELECT * INTO run FROM socai2.runs WHERE tenant_id=p_tenant AND id=res.source_run_id;
 IF NOT FOUND OR res.kind<>'baseline' OR run.kind<>'baseline' OR run.state<>'completed'
    OR res.validation_state<>'accepted' OR res.conclusion_origin<>'model'
    OR res.conclusion_state='unavailable' OR nullif(btrim(res.conclusion),'') IS NULL THEN
  RETURN jsonb_build_object('state','not_eligible');
 END IF;
 IF cas.handling_status='resolved' THEN RETURN jsonb_build_object('state','case_reopen_required'); END IF;
 IF res.input_artifact_id IS DISTINCT FROM run.input_artifact_id OR run.scope_kind IS DISTINCT FROM 'whole_case'
 THEN RETURN jsonb_build_object('state','not_eligible'); END IF;
 IF run.case_id IS DISTINCT FROM cas.id OR run.scope_revision IS DISTINCT FROM cas.scope_revision THEN
  RETURN jsonb_build_object('state','stale_scope');
 END IF;
 IF EXISTS(
  (SELECT alert_id FROM socai2.case_alerts WHERE tenant_id=p_tenant AND case_id=cas.id
   EXCEPT SELECT alert_id FROM socai2.run_members WHERE tenant_id=p_tenant AND run_id=run.id)
  UNION ALL
  (SELECT alert_id FROM socai2.run_members WHERE tenant_id=p_tenant AND run_id=run.id
   EXCEPT SELECT alert_id FROM socai2.case_alerts WHERE tenant_id=p_tenant AND case_id=cas.id)
 ) THEN RETURN jsonb_build_object('state','stale_scope'); END IF;
 PERFORM socai2.lock_baseline_basis(p_tenant,run.id);
 freshness:=socai2.baseline_write_freshness(p_tenant,run.id);
 IF freshness->'reasons' ? 'human_assessment_changed' THEN
  RETURN jsonb_build_object('state','newer_assessment','input_freshness',freshness);
 END IF;
 IF freshness->>'state' IS DISTINCT FROM 'current' THEN
  RETURN jsonb_build_object('state','stale_input','input_freshness',freshness);
 END IF;
 SELECT * INTO cur FROM socai2.case_assessments WHERE tenant_id=p_tenant AND id=cas.current_assessment_id;
 IF FOUND AND cur.adopted_at>=run.started_at THEN RETURN jsonb_build_object('state','newer_assessment'); END IF;
 IF FOUND AND cur.origin='human' THEN
  RETURN jsonb_build_object('state','existing_judgment_preserved','assessment_id',cur.id);
 END IF;
 IF NOT EXISTS(SELECT 1 FROM socai2.result_members WHERE tenant_id=p_tenant AND result_id=res.id
   AND conclusion_covered AND assessment_state IN ('analyzed','unresolved')) THEN
  RETURN jsonb_build_object('state','no_conclusion_coverage');
 END IF;
 -- Every promised member must have a delivery record, including explicit unresolved limitations.
 IF EXISTS(SELECT alert_id FROM socai2.run_members WHERE tenant_id=p_tenant AND run_id=run.id
  EXCEPT SELECT alert_id FROM socai2.result_members WHERE tenant_id=p_tenant AND result_id=res.id) THEN
  RETURN jsonb_build_object('state','missing_member_delivery');
 END IF;
 SELECT coalesce(max(revision),0)+1 INTO next_revision FROM socai2.case_assessments WHERE tenant_id=p_tenant AND case_id=cas.id;
 svc:=jsonb_build_object('type','service','user_id',NULL,'name_snapshot','基础调查结果自动采用',
  'service_name','socai2.baseline-publication','service_version','v1');
 INSERT INTO socai2.case_assessments(id,tenant_id,case_id,revision,conclusion,origin,validity,scope_revision,formed_at,adopted_at,actor,operation_key,previous_assessment_id)
 VALUES(next_id,p_tenant,cas.id,next_revision,res.conclusion,'model','accepted',run.scope_revision,res.created_at,ts,svc,'baseline-auto:'||res.id::text,cas.current_assessment_id);
 INSERT INTO socai2.case_assessment_sources(id,tenant_id,case_id,assessment_id,result_id)
 VALUES(gen_random_uuid(),p_tenant,cas.id,next_id,res.id);
 INSERT INTO socai2.case_assessment_members(id,tenant_id,case_id,assessment_id,alert_id,coverage_note)
 SELECT gen_random_uuid(),p_tenant,cas.id,next_id,alert_id,limitations FROM socai2.result_members
 WHERE tenant_id=p_tenant AND result_id=res.id AND conclusion_covered;
 UPDATE socai2.cases SET current_assessment_id=next_id,row_version=row_version+1,business_updated_at=ts
 WHERE tenant_id=p_tenant AND id=cas.id;
 INSERT INTO socai2.activities(id,tenant_id,operation_id,actor,action,subject_case_id,occurred_at,summary,detail)
 VALUES(act_id,p_tenant,op_id,svc,'case.assessment_adopted',cas.id,ts,'有效基础调查结果自动更新案件判断',
  jsonb_build_object('schema_version','activity.v1','reason',NULL,'request_key','baseline-auto:'||res.id::text,
   'source','baseline_publication','expected_version',cas.row_version,'actual_version',cas.row_version+1,'notes',jsonb_build_array()));
 INSERT INTO socai2.activity_targets(id,tenant_id,activity_id,case_id,before_value,after_value,result_state)
 VALUES(gen_random_uuid(),p_tenant,act_id,cas.id,jsonb_build_object('current_assessment_id',cas.current_assessment_id),
  jsonb_build_object('current_assessment_id',next_id),'succeeded');
 INSERT INTO socai2.activity_targets(id,tenant_id,activity_id,result_id,before_value,after_value,result_state)
 VALUES(gen_random_uuid(),p_tenant,act_id,res.id,NULL,jsonb_build_object('adopted_assessment_id',next_id),'succeeded');
 RETURN jsonb_build_object('state','adopted','assessment_id',next_id);
END $fn$;

INSERT INTO public.aisoc_schema_migrations(name)
VALUES ('139_socai2_baseline_basis.sql') ON CONFLICT (name) DO NOTHING;
