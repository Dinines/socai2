DO $preflight$
BEGIN
 IF current_database() IS DISTINCT FROM current_setting('socai2.migration.expected_database',true)
    OR to_regclass('public.aisoc_schema_migrations') IS NULL THEN
  RAISE EXCEPTION 'knowledge_use_target_mismatch';
 END IF;
 PERFORM pg_advisory_xact_lock(hashtext('socai2'),hashtext('schema-initialization'));
 IF NOT EXISTS (SELECT FROM public.aisoc_schema_migrations WHERE name='150_socai2_asset_findings.sql') THEN
  RAISE EXCEPTION 'knowledge_use_baseline_missing';
 END IF;
END $preflight$;

CREATE TABLE IF NOT EXISTS socai2.knowledge_queries (
 tenant_id uuid NOT NULL, id uuid NOT NULL, run_id uuid, step_id uuid,
 subject_kind text NOT NULL, subject_id uuid NOT NULL, material_version text NOT NULL,
 prepared_artifact_id uuid, analysis_id uuid, question_id text, revision bigint, request_id uuid,
 need_key text NOT NULL, purpose text NOT NULL, channel text NOT NULL, attempt integer NOT NULL CHECK(attempt>0),
 as_of timestamptz NOT NULL, input_digest text NOT NULL, status text NOT NULL, plan jsonb NOT NULL,
 history jsonb NOT NULL DEFAULT '[]', created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY (tenant_id,id),
 FOREIGN KEY (tenant_id,run_id,step_id) REFERENCES socai2.run_steps(tenant_id,run_id,id),
 FOREIGN KEY (tenant_id,run_id) REFERENCES socai2.runs(tenant_id,id),
 FOREIGN KEY (tenant_id,prepared_artifact_id) REFERENCES socai2.artifacts(tenant_id,id),
 CHECK ((step_id IS NOT NULL AND run_id IS NOT NULL AND prepared_artifact_id IS NULL
          AND analysis_id IS NULL AND request_id IS NULL)
     OR (step_id IS NULL AND subject_kind='case' AND prepared_artifact_id IS NOT NULL
          AND analysis_id IS NOT NULL AND question_id IS NOT NULL AND revision IS NOT NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS knowledge_step_attempt ON socai2.knowledge_queries
 (tenant_id,run_id,step_id,question_id,revision,need_key,channel,attempt) NULLS NOT DISTINCT WHERE step_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS knowledge_answer_attempt ON socai2.knowledge_queries
 (tenant_id,subject_id,prepared_artifact_id,analysis_id,question_id,revision,request_id,need_key,channel,attempt)
 NULLS NOT DISTINCT WHERE step_id IS NULL;
CREATE INDEX IF NOT EXISTS knowledge_query_subject ON socai2.knowledge_queries
 (tenant_id,subject_kind,subject_id,material_version,need_key,purpose);

CREATE TABLE IF NOT EXISTS socai2.context_items (
 tenant_id uuid NOT NULL, id uuid NOT NULL, query_id uuid NOT NULL, scope_digest text NOT NULL,
 alias text NOT NULL, document_id uuid, revision text, chunk_index integer, purpose text NOT NULL,
 snapshot_digest text NOT NULL, snapshot jsonb NOT NULL,
 PRIMARY KEY (tenant_id,id),
 FOREIGN KEY (tenant_id,query_id) REFERENCES socai2.knowledge_queries(tenant_id,id),
 UNIQUE (tenant_id,scope_digest,alias),
 UNIQUE (tenant_id,scope_digest,document_id,revision,chunk_index,purpose)
);
CREATE INDEX IF NOT EXISTS knowledge_document_lookup ON socai2.context_items
 (tenant_id,document_id,revision,chunk_index);
CREATE INDEX IF NOT EXISTS knowledge_item_query ON socai2.context_items (tenant_id,query_id);

CREATE TABLE IF NOT EXISTS socai2.knowledge_uses (
 tenant_id uuid NOT NULL, id uuid NOT NULL, item_id uuid NOT NULL, action text NOT NULL,
 request_id uuid, operation_id uuid, original_id uuid, location text, created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY (tenant_id,id),
 FOREIGN KEY (tenant_id,item_id) REFERENCES socai2.context_items(tenant_id,id),
 CHECK (num_nonnulls(request_id,operation_id)=1),
 CHECK (action<>'cited' OR (original_id IS NOT NULL AND location IS NOT NULL AND request_id IS NOT NULL)),
 UNIQUE NULLS NOT DISTINCT (tenant_id,item_id,action,request_id,operation_id,location)
);
CREATE INDEX IF NOT EXISTS knowledge_use_request ON socai2.knowledge_uses (tenant_id,request_id);

DO $policies$
DECLARE rel text;
BEGIN
 FOREACH rel IN ARRAY ARRAY['knowledge_queries','context_items','knowledge_uses']
 LOOP
  EXECUTE format('ALTER TABLE socai2.%I ENABLE ROW LEVEL SECURITY',rel);
  EXECUTE format('ALTER TABLE socai2.%I FORCE ROW LEVEL SECURITY',rel);
  EXECUTE format('DROP POLICY IF EXISTS tenant_scope ON socai2.%I',rel);
  EXECUTE format('CREATE POLICY tenant_scope ON socai2.%I USING (tenant_id=public.current_tenant_id())
                  WITH CHECK (tenant_id=public.current_tenant_id())',rel);
 END LOOP;
END $policies$;

INSERT INTO public.aisoc_schema_migrations(name)
VALUES ('151_socai2_knowledge_use.sql') ON CONFLICT (name) DO NOTHING;
