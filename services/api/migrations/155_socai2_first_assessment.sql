-- Allow an analyst to record the first judgment without a model predecessor.
DO $preflight$
BEGIN
 IF current_database() IS DISTINCT FROM current_setting('socai2.migration.expected_database',true)
    OR to_regclass('public.aisoc_schema_migrations') IS NULL THEN
  RAISE EXCEPTION 'first_assessment_migration_target_mismatch';
 END IF;
 PERFORM pg_advisory_xact_lock(hashtext('socai2'),hashtext('schema-initialization'));
 IF NOT EXISTS (SELECT FROM public.aisoc_schema_migrations WHERE name='137_socai2_human_assessment.sql') THEN
  RAISE EXCEPTION 'first_assessment_migration_baseline_missing';
 END IF;
END $preflight$;

ALTER TABLE socai2.case_assessments
 DROP CONSTRAINT case_assessments_human_check,
 ADD CONSTRAINT case_assessments_human_check CHECK (
   previous_assessment_id IS DISTINCT FROM id AND (
    (human_verdict IS NULL AND (origin<>'human' OR previous_assessment_id IS NULL)) OR
    (origin='human' AND validity='accepted' AND adopted_by IS NOT NULL
     AND (revision=1 OR previous_assessment_id IS NOT NULL) AND human_verdict IS NOT NULL
     AND human_verdict IN ('malicious','benign','false_positive','needs_review')
     AND conclusion ~ '[^[:space:]]' AND reason IS NOT NULL AND reason ~ '[^[:space:]]')
   )
 );

COMMENT ON COLUMN socai2.case_assessments.previous_assessment_id IS
 'Current judgment replaced in this case. Null for a first judgment or older unlinked rows.';

INSERT INTO public.aisoc_schema_migrations(name)
VALUES ('155_socai2_first_assessment.sql') ON CONFLICT (name) DO NOTHING;
