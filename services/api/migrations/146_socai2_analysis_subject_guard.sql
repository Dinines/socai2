-- Keep null references out of relation-dependent statements. A generic plan
-- can otherwise check analysis_attempts privileges even on initial admission.
DO $preflight$
BEGIN
 IF current_database() IS DISTINCT FROM current_setting('socai2.migration.expected_database',true)
    OR to_regclass('public.aisoc_schema_migrations') IS NULL THEN
  RAISE EXCEPTION 'analysis_subject_guard_target_mismatch';
 END IF;
 PERFORM pg_advisory_xact_lock(hashtext('socai2'),hashtext('schema-initialization'));
 IF NOT EXISTS (SELECT FROM public.aisoc_schema_migrations WHERE name='145_socai2_incident_initial_wait.sql')
    OR NOT EXISTS (SELECT FROM pg_trigger WHERE tgname='analysis_task_guard'
      AND tgrelid=to_regclass('socai2.analysis_tasks') AND tgenabled IN ('O','A')
      AND tgfoid=to_regprocedure('socai2.guard_analysis_task()'))
    OR NOT EXISTS (SELECT FROM pg_trigger WHERE tgname='analysis_state_guard'
      AND tgrelid=to_regclass('socai2.analysis_subject_state') AND tgenabled IN ('O','A')
      AND tgfoid=to_regprocedure('socai2.guard_analysis_subject_state()')) THEN
  RAISE EXCEPTION 'analysis_subject_guard_baseline_missing';
 END IF;
END $preflight$;

CREATE OR REPLACE FUNCTION socai2.guard_analysis_task() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,public,socai2 AS $body$
DECLARE root socai2.analysis_tasks;
BEGIN
  IF TG_OP='UPDATE' THEN
    IF (to_jsonb(NEW)-ARRAY['state','reason_code','error_detail','merged_into_task_id','retry_count',
        'next_retry_at','started_at','ended_at','observed_input_digest','last_enqueued_at',
        'first_enqueued_at','next_attempt_enqueued_at']) IS DISTINCT FROM
       (to_jsonb(OLD)-ARRAY['state','reason_code','error_detail','merged_into_task_id','retry_count',
        'next_retry_at','started_at','ended_at','observed_input_digest','last_enqueued_at',
        'first_enqueued_at','next_attempt_enqueued_at'])
       OR (OLD.state IN ('completed','failed','skipped','merged') AND NEW IS DISTINCT FROM OLD)
       OR (OLD.first_enqueued_at IS NOT NULL AND NEW.first_enqueued_at IS DISTINCT FROM OLD.first_enqueued_at)
       OR (OLD.next_attempt_enqueued_at IS NOT NULL AND NEW.next_attempt_enqueued_at IS NOT NULL
           AND NEW.next_attempt_enqueued_at IS DISTINCT FROM OLD.next_attempt_enqueued_at)
       OR NEW.retry_count<OLD.retry_count
       OR (OLD.started_at IS NOT NULL AND NEW.started_at IS DISTINCT FROM OLD.started_at) THEN
      RAISE EXCEPTION 'analysis_task_history_immutable' USING ERRCODE='23514';
    END IF;
  END IF;
  IF NEW.submitted_by IS NOT NULL THEN
    IF NOT EXISTS (SELECT FROM public.users
        WHERE id=NEW.submitted_by AND tenant_id=NEW.tenant_id) THEN
      RAISE EXCEPTION 'analysis_actor_not_in_tenant' USING ERRCODE='23503';
    END IF;
  END IF;
  IF NEW.kind='knowledge_sync' THEN
    IF NOT EXISTS (SELECT FROM socai2.alert_assessments a
        JOIN socai2.runs r ON (r.tenant_id,r.id)=(a.tenant_id,a.source_run_id)
        WHERE a.tenant_id=NEW.tenant_id AND a.id=NEW.source_result_id AND r.id=NEW.source_run_id
        AND a.alert_id=NEW.subject_id AND r.kind='alert_basic') THEN
      RAISE EXCEPTION 'analysis_knowledge_source_invalid' USING ERRCODE='23503';
    END IF;
  END IF;
  IF NEW.merged_into_task_id IS NOT NULL THEN
    SELECT * INTO root FROM socai2.analysis_tasks
      WHERE tenant_id=NEW.tenant_id AND id=NEW.merged_into_task_id FOR UPDATE;
    IF root.id IS NULL OR root.merged_into_task_id IS NOT NULL OR root.state NOT IN ('accepted','waiting')
       OR (NEW.subject_type,NEW.subject_id,NEW.kind) IS DISTINCT FROM (root.subject_type,root.subject_id,root.kind)
       OR NEW.intent NOT IN ('initial','check') OR root.intent NOT IN ('initial','check')
       OR EXISTS (SELECT FROM socai2.analysis_tasks WHERE tenant_id=NEW.tenant_id AND merged_into_task_id=NEW.id) THEN
      RAISE EXCEPTION 'analysis_merge_target_invalid' USING ERRCODE='23514';
    END IF;
  END IF;
  RETURN NEW;
END $body$;

CREATE OR REPLACE FUNCTION socai2.guard_analysis_subject_state() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,public,socai2 AS $body$
BEGIN
  IF NEW.last_attempt_id IS NOT NULL THEN
    IF NOT EXISTS (SELECT FROM socai2.analysis_attempts
      WHERE tenant_id=NEW.tenant_id AND id=NEW.last_attempt_id AND subject_type=NEW.subject_type
        AND subject_id=NEW.subject_id AND kind<>'knowledge_sync') THEN
      RAISE EXCEPTION 'analysis_last_attempt_invalid' USING ERRCODE='23503';
    END IF;
  END IF;
  IF NEW.last_completed_attempt_id IS NOT NULL THEN
    IF NOT EXISTS (SELECT FROM socai2.analysis_attempts a
      JOIN socai2.analysis_tasks t ON (t.tenant_id,t.id)=(a.tenant_id,a.task_id)
      WHERE a.tenant_id=NEW.tenant_id AND a.id=NEW.last_completed_attempt_id
        AND a.subject_type=NEW.subject_type AND a.subject_id=NEW.subject_id
        AND a.kind<>'knowledge_sync' AND t.intent<>'targeted' AND a.outcome='completed'
        AND a.run_id IS NOT NULL AND a.local_state='ended' AND a.local_ended_at=NEW.last_normal_completed_at) THEN
      RAISE EXCEPTION 'analysis_completed_attempt_invalid' USING ERRCODE='23503';
    END IF;
  END IF;
  IF NEW.stopped_task_id IS NOT NULL THEN
    IF NOT EXISTS (SELECT FROM socai2.analysis_tasks
      WHERE tenant_id=NEW.tenant_id AND id=NEW.stopped_task_id AND subject_type=NEW.subject_type
        AND subject_id=NEW.subject_id AND kind<>'knowledge_sync' AND intent<>'targeted' AND state='failed') THEN
      RAISE EXCEPTION 'analysis_stopped_task_invalid' USING ERRCODE='23503';
    END IF;
  END IF;
  RETURN NEW;
END $body$;

INSERT INTO public.aisoc_schema_migrations(name)
 VALUES ('146_socai2_analysis_subject_guard.sql') ON CONFLICT(name) DO NOTHING;
