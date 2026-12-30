-- Metadata only. No business rows, permission changes or credential output.
\set ON_ERROR_STOP on
BEGIN READ ONLY;
WITH revision AS (
 SELECT EXISTS(SELECT FROM public.aisoc_schema_migrations
   WHERE name='127_socai2_remove_unused_graph_table.sql') AS cleaned,
   EXISTS(SELECT FROM public.aisoc_schema_migrations
   WHERE name='128_socai2_analysis_lifecycle.sql') AS lifecycle,
   EXISTS(SELECT FROM public.aisoc_schema_migrations
   WHERE name='129_socai2_case_allocation.sql') AS allocation,
   EXISTS(SELECT FROM public.aisoc_schema_migrations
   WHERE name='130_socai2_lake_alert_receipts.sql') AS lake_receipts,
   EXISTS(SELECT FROM public.aisoc_schema_migrations
   WHERE name='131_socai2_lake_alert_deliveries.sql') AS lake_deliveries,
   EXISTS(SELECT FROM public.aisoc_schema_migrations
   WHERE name='132_socai2_subject_risk.sql') AS subject_risk,
   EXISTS(SELECT FROM public.aisoc_schema_migrations
   WHERE name='133_socai2_analysis_task_times.sql') AS task_times,
   EXISTS(SELECT FROM public.aisoc_schema_migrations
   WHERE name='134_socai2_business_verdict.sql') AS business_verdict,
   EXISTS(SELECT FROM public.aisoc_schema_migrations
   WHERE name='135_socai2_run_escalation_decision.sql') AS run_escalation_decision,
   EXISTS(SELECT FROM public.aisoc_schema_migrations
   WHERE name='137_socai2_human_assessment.sql') AS human_assessment,
   EXISTS(SELECT FROM public.aisoc_schema_migrations
   WHERE name='138_socai2_response_advice.sql') AS response_advice,
   EXISTS(SELECT FROM public.aisoc_schema_migrations
   WHERE name='139_socai2_baseline_basis.sql') AS baseline_basis,
   EXISTS(SELECT FROM public.aisoc_schema_migrations
   WHERE name='140_socai2_memory_events.sql') AS memory_events,
   EXISTS(SELECT FROM public.aisoc_schema_migrations
   WHERE name='141_socai2_knowledge_revisions.sql') AS knowledge_revisions,
   EXISTS(SELECT FROM public.aisoc_schema_migrations
   WHERE name='142_socai2_membership.sql') AS membership,
   EXISTS(SELECT FROM public.aisoc_schema_migrations
   WHERE name='143_socai2_membership_reviews.sql') AS reviews,
   EXISTS(SELECT FROM public.aisoc_schema_migrations WHERE name='144_socai2_change_events.sql') AS changes,
   EXISTS(SELECT FROM public.aisoc_schema_migrations WHERE name='145_socai2_incident_initial_wait.sql') AS initial_wait,
   EXISTS(SELECT FROM public.aisoc_schema_migrations WHERE name='146_socai2_analysis_subject_guard.sql') AS subject_guard,
   EXISTS(SELECT FROM public.aisoc_schema_migrations WHERE name='147_socai2_case_membership.sql') AS case_membership,
   EXISTS(SELECT FROM public.aisoc_schema_migrations WHERE name='148_socai2_platform_detection.sql') AS platform_detection,
   EXISTS(SELECT FROM public.aisoc_schema_migrations WHERE name='149_socai2_clue_index.sql') AS clue_index,
   EXISTS(SELECT FROM public.aisoc_schema_migrations WHERE name='150_socai2_asset_findings.sql') AS asset_findings,
   EXISTS(SELECT FROM public.aisoc_schema_migrations WHERE name='151_socai2_knowledge_use.sql') AS knowledge_use,
   EXISTS(SELECT FROM public.aisoc_schema_migrations WHERE name='152_socai2_risk_levels.sql') AS risk_levels,
   EXISTS(SELECT FROM public.aisoc_schema_migrations WHERE name='152b_socai2_incident_risk.sql') AS incident_risk,
   EXISTS(SELECT FROM public.aisoc_schema_migrations WHERE name='153_socai2_joint_candidates.sql') AS joint_candidates,
   EXISTS(SELECT FROM public.aisoc_schema_migrations WHERE name='154_socai2_joint_runs.sql') AS joint_runs,
   EXISTS(SELECT FROM public.aisoc_schema_migrations WHERE name='155_socai2_first_assessment.sql') AS first_assessment,
   EXISTS(SELECT FROM public.aisoc_schema_migrations WHERE name='156_socai2_case_preparation.sql') AS case_preparation,
   EXISTS(SELECT FROM public.aisoc_schema_migrations WHERE name='157_socai2_investigation_plan.sql') AS investigation_plan,
   EXISTS(SELECT FROM public.aisoc_schema_migrations WHERE name='158_socai2_case_scope.sql') AS case_scope,
   EXISTS(SELECT FROM public.aisoc_schema_migrations WHERE name='159_socai2_case_plan_starts.sql') AS case_plan_starts,
   EXISTS(SELECT FROM public.aisoc_schema_migrations WHERE name='160_socai2_confirmed_scope.sql') AS confirmed_scope,
   EXISTS(SELECT FROM public.aisoc_schema_migrations WHERE name='161_socai2_confirmed_followup.sql') AS confirmed_followup
)
SELECT current_database() = :'expected_database'
 AND (to_regclass('socai2.graph_explorations') IS NULL)=cleaned
 AND (to_regclass('socai2.lake_alert_receipts') IS NOT NULL)=lake_receipts
 AND (to_regclass('socai2.lake_alert_deliveries') IS NOT NULL)=lake_deliveries
 AND (to_regclass('socai2.lake_alert_delivery_attempts') IS NOT NULL)=lake_deliveries
 AND (to_regclass('socai2.baseline_source_revisions') IS NOT NULL)=baseline_basis
 AND (to_regclass('socai2.memory_heads') IS NOT NULL)=memory_events
 AND (to_regclass('socai2.memory_events') IS NOT NULL)=memory_events
 AND (to_regclass('socai2.knowledge_revisions') IS NOT NULL)=knowledge_revisions
 AND (to_regclass('socai2.membership_history') IS NOT NULL)=membership
 AND (to_regclass('socai2.membership_changes') IS NOT NULL)=membership
 AND (to_regclass('socai2.membership_decisions') IS NOT NULL)=membership
 AND (to_regclass('socai2.membership_conflicts') IS NOT NULL)=membership
 AND (to_regclass('socai2.membership_reviews') IS NOT NULL)=reviews
 AND (to_regclass('socai2.change_events') IS NOT NULL)=changes
 AND (to_regclass('socai2.incident_initial_waits') IS NOT NULL)=initial_wait
 AND (NOT initial_wait OR (changes AND has_table_privilege(:'reader_role',to_regclass('socai2.incident_initial_waits'),'SELECT')
   AND to_regprocedure('socai2.register_initial_wait(uuid,uuid,integer,text[])') IS NOT NULL
   AND to_regprocedure('socai2.initial_wait_reason(uuid,uuid,timestamptz)') IS NOT NULL))
 AND (NOT subject_guard OR initial_wait)
 AND (to_regclass('socai2.ingress_versions') IS NOT NULL)=platform_detection
 AND (to_regclass('socai2.platform_detection_deliveries') IS NOT NULL)=platform_detection
 AND (NOT confirmed_followup OR (confirmed_scope AND EXISTS (
   SELECT FROM pg_proc WHERE oid=to_regprocedure('socai2.guard_run()')
     AND position('confirmed_plan,start_task_id' in prosrc)>0)
   AND EXISTS (SELECT FROM pg_proc WHERE oid=to_regprocedure('socai2.baseline_input_freshness(uuid,uuid)')
     AND position('confirmed_plan,start_task_id' in prosrc)>0)))
 AND (NOT confirmed_scope OR (case_plan_starts AND EXISTS (
   SELECT FROM pg_proc WHERE oid=to_regprocedure('socai2.guard_run()')
     AND position('socai2.confirmed-scope.v1' in prosrc)>0
     AND position('socai2.case_plan_starts' in prosrc)>0)
   AND EXISTS (SELECT FROM pg_proc WHERE oid=to_regprocedure('socai2.baseline_input_freshness(uuid,uuid)')
     AND position('update_context,confirmed_plan' in prosrc)>0
     AND position('socai2.case_plan_starts' in prosrc)>0)))
 AND (NOT case_plan_starts OR case_scope)
 AND (to_regclass('socai2.case_plan_starts') IS NOT NULL)=case_plan_starts
 AND (NOT case_scope OR investigation_plan)
 AND (NOT investigation_plan OR case_preparation)
 AND (to_regclass('socai2.case_investigation_plans') IS NOT NULL)=investigation_plan
 AND (NOT case_preparation OR first_assessment)
 AND (to_regclass('socai2.case_preparations') IS NOT NULL)=case_preparation
 AND (NOT joint_runs OR joint_candidates)
 AND (to_regclass('socai2.joint_runs') IS NOT NULL)=joint_runs
 AND (to_regclass('socai2.joint_members') IS NOT NULL)=joint_runs
 AND (NOT joint_candidates OR (incident_risk AND
   (SELECT count(*) FROM pg_trigger WHERE tgfoid=to_regprocedure('socai2.queue_joint()')
     AND tgenabled='O' AND tgname IN ('joint_dirty','joint_subject'))=2))
 AND (to_regclass('socai2.joint_work') IS NOT NULL)=joint_candidates
 AND (to_regclass('socai2.joint_candidates') IS NOT NULL)=joint_candidates
 AND (NOT incident_risk OR (risk_levels AND
   (SELECT count(*) FROM pg_trigger WHERE tgfoid=to_regprocedure('socai2.queue_incident_risk()')
    AND tgenabled='O' AND tgname IN ('incident_risk_member','incident_risk_manual','incident_risk_alert',
      'incident_risk_published','incident_risk_diagnosis'))=5))
 AND (NOT risk_levels OR knowledge_use)
 AND (to_regclass('socai2.risk_work') IS NOT NULL)=risk_levels
 AND (to_regclass('socai2.risk_versions') IS NOT NULL)=risk_levels
 AND (to_regclass('socai2.risk_factors') IS NOT NULL)=risk_levels
 AND (NOT knowledge_use OR asset_findings)
 AND (to_regclass('socai2.knowledge_queries') IS NOT NULL)=knowledge_use
 AND (to_regclass('socai2.context_items') IS NOT NULL)=knowledge_use
 AND (to_regclass('socai2.knowledge_uses') IS NOT NULL)=knowledge_use
 AND (NOT asset_findings OR clue_index)
 AND (to_regclass('socai2.asset_finding_queries') IS NOT NULL)=asset_findings
 AND (to_regclass('socai2.asset_identity_links') IS NOT NULL)=asset_findings
 AND (to_regclass('socai2.asset_finding_refs') IS NOT NULL)=asset_findings
 AND (to_regclass('socai2.clue_index') IS NOT NULL)=clue_index
 AND (to_regclass('socai2.clue_index_coverage') IS NOT NULL)=clue_index
 AND (to_regclass('socai2.clue_index_entries') IS NOT NULL)=clue_index
 AND (NOT clue_index OR (platform_detection AND EXISTS(
    SELECT FROM pg_class c WHERE c.oid=to_regclass('socai2.clue_index_entries') AND c.relkind='v'
      AND 'security_barrier=true'=ANY(c.reloptions)
      AND has_table_privilege(:'reader_role',c.oid,'SELECT')
      AND NOT has_table_privilege(:'reader_role',c.oid,'INSERT,UPDATE,DELETE'))))
 AND (NOT platform_detection OR (case_membership AND
   (SELECT count(*)=2 AND bool_and(has_table_privilege(:'reader_role',c.oid,'SELECT')
      AND NOT has_table_privilege(:'reader_role',c.oid,'INSERT,UPDATE,DELETE'))
    FROM pg_class c WHERE c.relnamespace='socai2'::regnamespace AND c.relkind='v'
      AND c.relname IN ('platform_detection_receipts','platform_detection_sources'))))
 AND (NOT case_membership OR (subject_guard
   AND to_regclass('socai2.memory_case_membership') IS NOT NULL
   AND EXISTS (SELECT FROM pg_trigger WHERE tgname='closed_follow_notice' AND tgenabled IN ('O','A')
     AND tgrelid=to_regclass('socai2.change_events') AND tgfoid=to_regprocedure('socai2.record_closed_follow()'))
   AND (SELECT count(*)=2 FROM pg_trigger WHERE tgname IN ('record_material_reference','record_change_diagnosis')
     AND tgfoid=to_regprocedure('socai2.record_case_reference()') AND tgenabled IN ('O','A')
     AND tgdeferrable AND tginitdeferred)))
 AND EXISTS(SELECT FROM pg_trigger t JOIN pg_proc p ON p.oid=t.tgfoid
   WHERE t.tgname='analysis_task_guard' AND t.tgenabled IN ('O','A')
     AND t.tgrelid=to_regclass('socai2.analysis_tasks')
     AND p.oid=to_regprocedure('socai2.guard_analysis_task()') AND NOT p.prosecdef
     AND position('IF NEW.submitted_by IS NOT NULL THEN' IN p.prosrc)>0
     AND position('IF NEW.kind=''knowledge_sync'' THEN' IN p.prosrc)>0)=subject_guard
 AND EXISTS(SELECT FROM pg_trigger t JOIN pg_proc p ON p.oid=t.tgfoid
   WHERE t.tgname='analysis_state_guard' AND t.tgenabled IN ('O','A')
     AND t.tgrelid=to_regclass('socai2.analysis_subject_state')
     AND p.oid=to_regprocedure('socai2.guard_analysis_subject_state()') AND NOT p.prosecdef
     AND position('IF NEW.last_attempt_id IS NOT NULL THEN' IN p.prosrc)>0
     AND position('IF NEW.last_completed_attempt_id IS NOT NULL THEN' IN p.prosrc)>0
     AND position('IF NEW.stopped_task_id IS NOT NULL THEN' IN p.prosrc)>0)=subject_guard
 AND (NOT changes OR (reviews AND
    (SELECT count(*)=6 FROM pg_class WHERE relnamespace='socai2'::regnamespace AND relkind='r'
     AND relname IN ('change_streams','change_events','change_targets','change_offsets','change_receipts','work_changes'))
    AND (SELECT count(*)=CASE WHEN case_membership THEN 6 ELSE 7 END FROM pg_trigger g JOIN pg_proc p ON p.oid=g.tgfoid
     WHERE p.pronamespace='socai2'::regnamespace AND p.proname='record_change'
       AND g.tgenabled IN ('O','A') AND g.tgdeferrable AND g.tginitdeferred)))
 AND (NOT reviews OR (membership AND has_table_privilege(:'reader_role',to_regclass('socai2.membership_reviews'),'SELECT')))
 AND (NOT baseline_basis OR (
   position('baseline_bound_context' in pg_get_functiondef('socai2.baseline_input_freshness(uuid,uuid)'::regprocedure))>0
   AND position('lock_baseline_basis' in pg_get_functiondef('socai2.auto_adopt_baseline_result(uuid,uuid)'::regprocedure))>0
   AND (SELECT count(*)=4 FROM pg_trigger WHERE tgname='basis_revision' AND tgenabled IN ('O','A')
      AND tgrelid IN ('socai2.alerts'::regclass,'socai2.incidents'::regclass,'socai2.tasks'::regclass,
                      'socai2.incident_alerts'::regclass))
   AND (SELECT count(*)=7 AND bool_and(has_function_privilege(:'reader_role',p.oid,'EXECUTE'))
     FROM pg_proc p WHERE p.pronamespace='socai2'::regnamespace AND p.proname IN (
       'basis_generation','baseline_member_basis','baseline_bound_context','baseline_queries_match','baseline_incident_issue',
       'baseline_relevant_findings','baseline_write_freshness'))))
 AND (to_regclass('socai2.response_advice_tasks') IS NOT NULL)=response_advice
 AND (to_regclass('socai2.response_advice_attempts') IS NOT NULL)=response_advice
 AND (SELECT count(*) FROM pg_class WHERE relnamespace='socai2'::regnamespace AND relkind='r')=CASE WHEN cleaned THEN 28 ELSE 29 END + CASE WHEN lifecycle THEN 3 ELSE 0 END + CASE WHEN allocation THEN 1 ELSE 0 END + CASE WHEN lake_receipts THEN 1 ELSE 0 END + CASE WHEN lake_deliveries THEN 2 ELSE 0 END
       + CASE WHEN response_advice THEN 2 ELSE 0 END + CASE WHEN baseline_basis THEN 1 ELSE 0 END + CASE WHEN memory_events THEN 2 ELSE 0 END + CASE WHEN knowledge_revisions THEN 1 ELSE 0 END + CASE WHEN membership THEN 4 ELSE 0 END + CASE WHEN reviews THEN 1 ELSE 0 END + CASE WHEN changes THEN 6 ELSE 0 END + CASE WHEN initial_wait THEN 1 ELSE 0 END
       + CASE WHEN platform_detection THEN 2 ELSE 0 END + CASE WHEN clue_index THEN 2 ELSE 0 END + CASE WHEN asset_findings THEN 3 ELSE 0 END + CASE WHEN knowledge_use THEN 3 ELSE 0 END + CASE WHEN risk_levels THEN 3 ELSE 0 END + CASE WHEN joint_candidates THEN 2 ELSE 0 END + CASE WHEN joint_runs THEN 2 ELSE 0 END + CASE WHEN case_preparation THEN 1 ELSE 0 END + CASE WHEN investigation_plan THEN 1 ELSE 0 END + CASE WHEN case_plan_starts THEN 1 ELSE 0 END
 AND (SELECT count(*) FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid
      WHERE c.relnamespace='socai2'::regnamespace AND c.relkind='r'
        AND a.attnum>0 AND NOT a.attisdropped)=CASE WHEN cleaned THEN 450 ELSE 462 END + CASE WHEN lifecycle THEN 61 ELSE 0 END + CASE WHEN allocation THEN 10 ELSE 0 END + CASE WHEN lake_receipts THEN 10 ELSE 0 END + CASE WHEN lake_deliveries THEN 25 ELSE 0 END + CASE WHEN subject_risk THEN 4 ELSE 0 END + CASE WHEN task_times THEN 3 ELSE 0 END + CASE WHEN business_verdict THEN 2 ELSE 0 END + CASE WHEN run_escalation_decision THEN 1 ELSE 0 END + CASE WHEN human_assessment THEN 2 ELSE 0 END
       + CASE WHEN response_advice THEN 23 ELSE 0 END + CASE WHEN baseline_basis THEN 4 ELSE 0 END + CASE WHEN memory_events THEN 20 ELSE 0 END + CASE WHEN knowledge_revisions THEN 7 ELSE 0 END + CASE WHEN membership THEN 35 ELSE 0 END + CASE WHEN reviews THEN 14 ELSE 0 END + CASE WHEN changes THEN 46 ELSE 0 END + CASE WHEN initial_wait THEN 8 ELSE 0 END
       + CASE WHEN platform_detection THEN 12 ELSE 0 END + CASE WHEN clue_index THEN 18 ELSE 0 END + CASE WHEN asset_findings THEN 35 ELSE 0 END + CASE WHEN knowledge_use THEN 43 ELSE 0 END + CASE WHEN risk_levels THEN 34 ELSE 0 END + CASE WHEN joint_candidates THEN 17 ELSE 0 END + CASE WHEN joint_runs THEN 23 ELSE 0 END + CASE WHEN case_preparation THEN 7 ELSE 0 END + CASE WHEN investigation_plan THEN 8 ELSE 0 END + CASE WHEN case_scope THEN 3 ELSE 0 END + CASE WHEN case_plan_starts THEN 10 ELSE 0 END
 AND (NOT response_advice OR (SELECT count(*)=11 AND bool_and(
         has_column_privilege(:'reader_role',a.attrelid,a.attnum,'SELECT') =
         (a.attname NOT IN ('request','receipt')))
       FROM pg_attribute a WHERE a.attrelid=to_regclass('socai2.response_advice_attempts')
         AND a.attnum>0 AND NOT a.attisdropped))
 AND (NOT first_assessment OR (human_assessment AND EXISTS(
    SELECT FROM pg_constraint WHERE conrelid='socai2.case_assessments'::regclass
     AND conname='case_assessments_human_check' AND convalidated
     AND pg_get_constraintdef(oid) LIKE '%revision = 1%')))
 AND (NOT human_assessment OR (
    (SELECT count(*)=2 FROM pg_attribute WHERE attrelid='socai2.case_assessments'::regclass
     AND NOT attisdropped AND NOT attnotnull AND NOT atthasdef
     AND ((attname='human_verdict' AND atttypid='text'::regtype)
       OR (attname='previous_assessment_id' AND atttypid='uuid'::regtype)))
    AND (SELECT count(*)=2 FROM pg_constraint WHERE conrelid='socai2.case_assessments'::regclass
         AND conname IN ('case_assessments_previous_fk','case_assessments_human_check'))
    AND position('existing_judgment_preserved' in pg_get_functiondef(
         'socai2.auto_adopt_baseline_result(uuid,uuid)'::regprocedure))>0))
 AND (NOT task_times OR (SELECT count(*)=3 AND bool_and(a.atttypid='timestamptz'::regtype AND NOT a.attnotnull)
     FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid
     WHERE c.relnamespace='socai2'::regnamespace AND a.attnum>0 AND NOT a.attisdropped
       AND ((c.relname='analysis_tasks' AND a.attname IN ('first_enqueued_at','next_attempt_enqueued_at'))
         OR (c.relname='analysis_attempts' AND a.attname='enqueued_at'))))
 AND (NOT business_verdict OR (SELECT count(*)=2 AND bool_and(a.atttypid='text'::regtype AND NOT a.attnotnull AND NOT a.atthasdef)
     FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid
     WHERE c.relnamespace='socai2'::regnamespace AND a.attnum>0 AND NOT a.attisdropped
       AND c.relname IN ('incident_diagnoses','results') AND a.attname='business_verdict'))
 AND (NOT run_escalation_decision OR EXISTS(SELECT FROM pg_attribute
     WHERE attrelid='socai2.runs'::regclass AND attname='escalation_decision'
       AND atttypid='text'::regtype AND attnum>0 AND NOT attisdropped AND NOT attnotnull AND NOT atthasdef))
 AND has_schema_privilege(:'reader_role','socai2','USAGE')
 AND NOT has_schema_privilege(:'reader_role','socai2','CREATE')
 AND has_table_privilege(:'reader_role','public.assets','SELECT')
 AND has_table_privilege(:'reader_role','public.users','SELECT')
 AND has_table_privilege(:'reader_role','public.aisoc_kb_documents','SELECT')
 AND NOT EXISTS (SELECT FROM pg_class c WHERE c.relnamespace='socai2'::regnamespace
   AND c.relkind='r' AND (NOT c.relrowsecurity OR NOT c.relforcerowsecurity
     OR (c.relname<>'response_advice_attempts' AND NOT has_table_privilege(:'reader_role',c.oid,'SELECT'))
     OR has_table_privilege(:'reader_role',c.oid,'INSERT,UPDATE,DELETE,TRUNCATE')
     OR has_any_column_privilege(:'reader_role',c.oid,'INSERT,UPDATE')))
 AND (SELECT count(*)=2 AND bool_and(has_function_privilege(:'reader_role',p.oid,'EXECUTE'))
      FROM pg_proc p WHERE p.oid IN (
        to_regprocedure('socai2.baseline_input_freshness(uuid,uuid)'),
        to_regprocedure('socai2.task_feedback_signature(jsonb)'))) AS reader_v1_2_ready FROM revision \gset
ROLLBACK;
\if :reader_v1_2_ready
\echo verified_socai2_v1_2_reader
\else
DO $failure$ BEGIN RAISE EXCEPTION 'reader_v1_2_dependency_or_permission_mismatch'; END $failure$;
\endif
