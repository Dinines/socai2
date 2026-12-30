DO $preflight$
BEGIN
 IF current_database() IS DISTINCT FROM current_setting('socai2.migration.expected_database',true)
    OR to_regclass('public.aisoc_schema_migrations') IS NULL THEN
  RAISE EXCEPTION 'case_scope_target_mismatch';
 END IF;
 PERFORM pg_advisory_xact_lock(hashtext('socai2'),hashtext('schema-initialization'));
 IF NOT EXISTS (SELECT FROM public.aisoc_schema_migrations WHERE name='157_socai2_investigation_plan.sql') THEN
  RAISE EXCEPTION 'case_scope_baseline_missing';
 END IF;
END $preflight$;


ALTER TABLE socai2.case_preparations
 ADD COLUMN IF NOT EXISTS origin text NOT NULL DEFAULT 'proactive' CHECK (origin IN ('proactive','alert','incident')),
 ADD COLUMN IF NOT EXISTS increment_authorized boolean NOT NULL DEFAULT false,
 ADD COLUMN IF NOT EXISTS reason text;

INSERT INTO public.aisoc_schema_migrations(name)
VALUES ('158_socai2_case_scope.sql') ON CONFLICT (name) DO NOTHING;
