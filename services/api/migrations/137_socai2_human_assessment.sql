-- Independent whole-case judgments. Old rows remain untouched, including
-- historical human entries without a structured verdict or predecessor.
DO $preflight$
BEGIN
 IF current_database() IS DISTINCT FROM current_setting('socai2.migration.expected_database',true)
    OR to_regclass('public.aisoc_schema_migrations') IS NULL THEN
  RAISE EXCEPTION 'human_assessment_migration_target_mismatch';
 END IF;
 PERFORM pg_advisory_xact_lock(hashtext('socai2'),hashtext('schema-initialization'));
 IF NOT EXISTS (SELECT FROM public.aisoc_schema_migrations WHERE name='135_socai2_run_escalation_decision.sql') THEN
  RAISE EXCEPTION 'human_assessment_migration_baseline_missing';
 END IF;
END $preflight$;

ALTER TABLE socai2.case_assessments
 ADD COLUMN IF NOT EXISTS human_verdict text,
 ADD COLUMN IF NOT EXISTS previous_assessment_id uuid;

DO $constraints$
BEGIN
 IF NOT EXISTS(SELECT FROM pg_constraint WHERE conrelid='socai2.case_assessments'::regclass
               AND conname='case_assessments_previous_fk') THEN
  ALTER TABLE socai2.case_assessments ADD CONSTRAINT case_assessments_previous_fk
   FOREIGN KEY(tenant_id,case_id,previous_assessment_id)
   REFERENCES socai2.case_assessments(tenant_id,case_id,id) ON DELETE RESTRICT;
 END IF;
 IF NOT EXISTS(SELECT FROM pg_constraint WHERE conrelid='socai2.case_assessments'::regclass
               AND conname='case_assessments_human_check') THEN
  -- Keep legacy writers with neither extension compatible. Structured human
  -- decisions always have both fields and must retain the adopting user.
  ALTER TABLE socai2.case_assessments ADD CONSTRAINT case_assessments_human_check CHECK (
   previous_assessment_id IS DISTINCT FROM id AND (
    (human_verdict IS NULL AND (origin<>'human' OR previous_assessment_id IS NULL)) OR
    (origin='human' AND validity='accepted' AND adopted_by IS NOT NULL
     AND previous_assessment_id IS NOT NULL AND human_verdict IS NOT NULL
     AND human_verdict IN ('malicious','benign','false_positive','needs_review')
     AND conclusion ~ '[^[:space:]]' AND reason IS NOT NULL AND reason ~ '[^[:space:]]')
   )
  );
 END IF;
END $constraints$;

COMMENT ON COLUMN socai2.case_assessments.human_verdict IS 'Verbatim human decision category, never inferred from a model Result.';
COMMENT ON COLUMN socai2.case_assessments.previous_assessment_id IS 'Current judgment replaced by this revision in the same case. Null on older unlinked rows.';

-- Retain the original tenant, duplicate, coverage and input checks from 125.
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
 freshness:=socai2.baseline_input_freshness(p_tenant,run.id);
 IF freshness->>'state'<>'current' THEN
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
VALUES ('137_socai2_human_assessment.sql') ON CONFLICT (name) DO NOTHING;
