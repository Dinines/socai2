-- A review records BOTH change positions. A pre-142 link is archived as
-- observed, without inventing a first decision, material or assignment date.
DO $preflight$
BEGIN
 IF current_database() IS DISTINCT FROM current_setting('socai2.migration.expected_database',true)
    OR to_regclass('public.aisoc_schema_migrations') IS NULL THEN
  RAISE EXCEPTION 'membership_reviews_migration_target_mismatch';
 END IF;
 PERFORM pg_advisory_xact_lock(hashtext('socai2'),hashtext('schema-initialization'));
 IF NOT EXISTS (SELECT FROM public.aisoc_schema_migrations WHERE name='142_socai2_membership.sql') THEN
  RAISE EXCEPTION 'membership_reviews_migration_baseline_missing';
 END IF;
END $preflight$;

ALTER TABLE socai2.membership_changes DROP CONSTRAINT IF EXISTS membership_changes_change_kind_check;
ALTER TABLE socai2.membership_changes ADD CONSTRAINT membership_changes_change_kind_check
 CHECK (change_kind IN ('added','removed'));

CREATE TABLE IF NOT EXISTS socai2.membership_reviews (
 tenant_id uuid NOT NULL, decision_id uuid NOT NULL,
 operation_key text NOT NULL CHECK (btrim(operation_key)<>''), actor_id uuid NOT NULL,
 alert_id uuid NOT NULL, material_id uuid NOT NULL,
 source_incident_id uuid NOT NULL, source_change bigint NOT NULL,
 target_incident_id uuid NOT NULL, target_change bigint NOT NULL,
 previous_link jsonb NOT NULL CHECK (jsonb_typeof(previous_link)='object'),
 request jsonb NOT NULL CHECK (request ?& ARRAY['preview_id','expected','basis','reason']),
 receipt jsonb NOT NULL CHECK (receipt ?& ARRAY['decision_id','source','target','cases','questions']),
 decided_at timestamptz NOT NULL,
 PRIMARY KEY (tenant_id,decision_id),
 UNIQUE (tenant_id,operation_key),
 UNIQUE (tenant_id,source_incident_id,source_change),
 UNIQUE (tenant_id,target_incident_id,target_change),
 CHECK (source_incident_id<>target_incident_id),
 FOREIGN KEY (tenant_id,alert_id,material_id) REFERENCES socai2.alert_materials(tenant_id,alert_id,id),
 FOREIGN KEY (tenant_id,source_incident_id,source_change,alert_id)
   REFERENCES socai2.membership_changes(tenant_id,incident_id,member_version,alert_id),
 FOREIGN KEY (tenant_id,target_incident_id,target_change,alert_id)
   REFERENCES socai2.membership_history(tenant_id,incident_id,member_version,alert_id)
);
CREATE INDEX IF NOT EXISTS membership_reviews_alert
 ON socai2.membership_reviews(tenant_id,alert_id,decided_at DESC,decision_id);
CREATE INDEX IF NOT EXISTS membership_history_alert
 ON socai2.membership_history(tenant_id,alert_id,linked_at DESC,membership_id);
ALTER TABLE socai2.membership_reviews ENABLE ROW LEVEL SECURITY;
ALTER TABLE socai2.membership_reviews FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_scope ON socai2.membership_reviews;
CREATE POLICY tenant_scope ON socai2.membership_reviews
 USING (tenant_id=public.current_tenant_id()) WITH CHECK (tenant_id=public.current_tenant_id());

-- A change of incident is neither a material withdrawal nor a new Case member.
ALTER TABLE socai2.memory_events DROP CONSTRAINT IF EXISTS memory_events_check;
ALTER TABLE socai2.memory_events ADD CONSTRAINT memory_events_check CHECK (
 CASE WHEN kind='material_revision' THEN
       operation_key IS NULL AND incident_id IS NULL AND activity_id IS NULL AND request_hash IS NULL
      WHEN kind IN ('incident_inflow','membership_review') THEN
       operation_key IS NOT NULL AND incident_id IS NOT NULL AND activity_id IS NULL AND request_hash IS NULL
      ELSE kind IN ('opened','assigned','answered','corrected')
       AND operation_key IS NOT NULL AND incident_id IS NULL AND activity_id IS NOT NULL
       AND request_hash IS NOT NULL AND request_hash ~ '^[a-f0-9]{64}$' END);

-- Preserve migration 133's Run and receipt checks. Only a real correction
-- after preparation started may also stop a user rerun before its Run exists.
CREATE OR REPLACE FUNCTION socai2.guard_analysis_attempt() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,public,socai2 AS $body$
DECLARE task socai2.analysis_tasks; run socai2.runs; prior socai2.runs; expected_kind text; preparation_skip boolean;
BEGIN
  IF TG_OP='UPDATE' AND (
      (OLD.local_state<>'running' AND NEW IS DISTINCT FROM OLD)
      OR (NEW.tenant_id,NEW.id,NEW.task_id,NEW.attempt_no,NEW.started_at,NEW.enqueued_at,NEW.subject_type,NEW.subject_id,NEW.kind,NEW.source_run_id)
         IS DISTINCT FROM (OLD.tenant_id,OLD.id,OLD.task_id,OLD.attempt_no,OLD.started_at,OLD.enqueued_at,OLD.subject_type,OLD.subject_id,OLD.kind,OLD.source_run_id)
      OR (OLD.run_id IS NOT NULL AND NEW.run_id IS DISTINCT FROM OLD.run_id)
      OR (OLD.input_artifact_id IS NOT NULL AND (NEW.input_artifact_id,NEW.input_digest,NEW.previous_run_id,
          NEW.comparison_result_id,NEW.policy_artifact_id) IS DISTINCT FROM (OLD.input_artifact_id,OLD.input_digest,
          OLD.previous_run_id,OLD.comparison_result_id,OLD.policy_artifact_id))) THEN
    RAISE EXCEPTION 'analysis_attempt_history_immutable' USING ERRCODE='23514';
  END IF;
  SELECT * INTO task FROM socai2.analysis_tasks WHERE tenant_id=NEW.tenant_id AND id=NEW.task_id;
  -- Only a finished preparation check can be completed without an analysis Run.
  -- It cannot enter the normal-completion pointer or refresh the auto window.
  preparation_skip := task.state='skipped' AND (
        (task.intent IN ('initial','check') AND task.reason_code IN ('no_changes','automatic_attempts_stopped'))
        OR (TG_OP='UPDATE' AND OLD.local_state='running' AND NEW.kind='incident_diagnosis'
            AND task.reason_code='membership_changed' AND EXISTS (
              SELECT FROM socai2.membership_reviews mr WHERE mr.tenant_id=NEW.tenant_id
                AND (mr.source_incident_id=NEW.subject_id OR mr.target_incident_id=NEW.subject_id)
                AND mr.decided_at>=NEW.started_at)))
      AND NEW.run_id IS NULL AND NEW.input_artifact_id IS NULL AND NEW.input_digest IS NULL
      AND NEW.previous_run_id IS NULL AND NEW.comparison_result_id IS NULL AND NEW.policy_artifact_id IS NULL
      AND NEW.local_state='ended' AND NEW.outcome='completed' AND NEW.local_ended_at=task.ended_at
      AND NEW.failed_at IS NULL AND NEW.error_code IS NULL AND NEW.error_stage IS NULL
      AND NEW.error_detail IS NULL AND NOT NEW.retryable;
  IF (task.state<>'running' AND NOT COALESCE(preparation_skip,false))
     OR NEW.source_run_id IS DISTINCT FROM task.source_run_id THEN
    RAISE EXCEPTION 'analysis_attempt_task_not_running' USING ERRCODE='23514';
  END IF;
  IF NEW.run_id IS NOT NULL THEN
    SELECT * INTO run FROM socai2.runs WHERE tenant_id=NEW.tenant_id AND id=NEW.run_id;
    expected_kind := CASE NEW.kind WHEN 'alert_triage' THEN 'alert_basic'
        WHEN 'incident_diagnosis' THEN 'incident_diagnosis'
        WHEN 'case_investigation' THEN CASE WHEN task.intent='targeted' THEN 'targeted' ELSE 'baseline' END END;
    IF run.id IS NULL OR COALESCE(run.alert_id,run.incident_id,run.case_id)<>NEW.subject_id
       OR run.kind IS DISTINCT FROM expected_kind
       OR run.started_at IS NULL OR run.started_at<NEW.started_at
       OR NEW.input_artifact_id IS DISTINCT FROM run.input_artifact_id
       OR NEW.comparison_result_id IS DISTINCT FROM run.comparison_result_id
       OR (NEW.outcome='completed' AND run.state<>'completed')
       OR (NEW.local_state<>'running' AND run.state IN ('running','pending_update')) THEN
      RAISE EXCEPTION 'analysis_attempt_run_invalid' USING ERRCODE='23514';
    END IF;
  END IF;
  IF NEW.outcome='completed' AND NEW.kind<>'knowledge_sync' AND NEW.run_id IS NULL
     AND NOT COALESCE(preparation_skip,false) THEN
    RAISE EXCEPTION 'analysis_completed_run_missing' USING ERRCODE='23514';
  END IF;
  IF NEW.input_artifact_id IS NOT NULL AND NOT EXISTS (SELECT FROM socai2.artifacts
      WHERE tenant_id=NEW.tenant_id AND id=NEW.input_artifact_id
        AND COALESCE(alert_id,incident_id,case_id)=NEW.subject_id) THEN
    RAISE EXCEPTION 'analysis_input_scope_invalid' USING ERRCODE='23503';
  END IF;
  IF NEW.policy_artifact_id IS NOT NULL AND NOT EXISTS (SELECT FROM socai2.artifacts
      WHERE tenant_id=NEW.tenant_id AND id=NEW.policy_artifact_id
      AND COALESCE(alert_id,incident_id,case_id)=NEW.subject_id) THEN
    RAISE EXCEPTION 'analysis_policy_scope_invalid' USING ERRCODE='23503';
  END IF;
  IF NEW.previous_run_id IS NOT NULL THEN
    SELECT * INTO prior FROM socai2.runs WHERE tenant_id=NEW.tenant_id AND id=NEW.previous_run_id;
    IF NEW.subject_type<>'case' OR prior.case_id IS DISTINCT FROM NEW.subject_id OR prior.kind<>'baseline'
       OR prior.id=NEW.run_id OR prior.state IN ('running','pending_update') THEN
      RAISE EXCEPTION 'analysis_previous_run_invalid' USING ERRCODE='23514';
    END IF;
  END IF;
  IF NEW.comparison_result_id IS NOT NULL AND (NEW.previous_run_id IS NULL OR NOT EXISTS
      (SELECT FROM socai2.results WHERE tenant_id=NEW.tenant_id AND id=NEW.comparison_result_id
       AND case_id=NEW.subject_id AND source_run_id=NEW.previous_run_id)) THEN
    RAISE EXCEPTION 'analysis_comparison_invalid' USING ERRCODE='23503';
  END IF;
  RETURN NEW;
END $body$;

INSERT INTO public.aisoc_schema_migrations(name)
VALUES ('143_socai2_membership_reviews.sql') ON CONFLICT (name) DO NOTHING;
