-- Fusion writes the Kafka coordinates defined by migration 075. Historical rows stay NULL.
\set ON_ERROR_STOP on
BEGIN;
SELECT current_database() = :'expected_database'
   AND to_regclass('socai2.alerts') IS NOT NULL
   AND to_regclass('public.aisoc_dead_letters') IS NOT NULL
   AND EXISTS (SELECT FROM pg_roles WHERE rolname = :'analysis_ingress_role'
               AND NOT (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb))
   AS dlq_target_ok \gset
\if :dlq_target_ok
SELECT set_config('lock_timeout', :'analysis_ingress_lock_timeout', true);
SELECT set_config('statement_timeout', :'analysis_ingress_statement_timeout', true);
SET LOCAL ROLE :"function_owner";
SELECT count(*) < 2 AS dlq_columns_missing FROM pg_attribute
WHERE attrelid = 'public.aisoc_dead_letters'::regclass AND NOT attisdropped
  AND attname IN ('topic_partition', 'kafka_offset') \gset
\if :dlq_columns_missing
ALTER TABLE public.aisoc_dead_letters
    ADD COLUMN IF NOT EXISTS topic_partition integer,
    ADD COLUMN IF NOT EXISTS kafka_offset bigint;
\endif
RESET ROLE;
SELECT count(*) = 2 AND bool_and(
         NOT attnotnull AND NOT atthasdef
         AND has_column_privilege(:'analysis_ingress_role', attrelid, attname, 'INSERT')
       ) AS dlq_coordinates_ok
FROM pg_attribute
WHERE attrelid = 'public.aisoc_dead_letters'::regclass AND NOT attisdropped
  AND (attname, atttypid) IN (('topic_partition', 'integer'::regtype), ('kafka_offset', 'bigint'::regtype)) \gset
\if :dlq_coordinates_ok
COMMIT;
\else
DO $$ BEGIN RAISE EXCEPTION 'fusion_dead_letter_coordinates_or_insert_privileges_invalid'; END $$;
\endif
\else
DO $$ BEGIN RAISE EXCEPTION 'fusion_dead_letter_coordinates_target_invalid'; END $$;
\endif
