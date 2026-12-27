\set ON_ERROR_STOP on
\ir config.sql
\getenv expected_schema PG_SCHEMA
\if :{?action}
\else
    \set action preview
\endif

SET search_path = pg_catalog;
SELECT current_database() = :'bdw_database'
       AND :'bdw_schema' = :'expected_schema'
       AND :'bdw_schema' ~ '^[a-z_][a-z0-9_]*$'
       AND :'bdw_schema' NOT IN ('public', 'socai2', 'information_schema')
       AND :'bdw_schema' !~ '^pg_'
       AND :'bdw_months'::integer >= 0
       AND :'bdw_traffic_months'::integer >= 0
       AND :'bdw_heartbeat_months'::integer >= 0
       AND :'bdw_batch'::integer > 0
       AND (SELECT count(*) = 4 FROM pg_tables
            WHERE schemaname = :'bdw_schema'
              AND tablename IN ('0531_inv_task_all', '0514_device_traffic', 'agent_heartbeat', 'alert'))
       AND :'action' IN ('setup', 'preview', 'apply') AS valid,
       :'action' = 'setup' AS setup,
       :'action' = 'apply' AS apply
\gset
\if :valid
\else
    DO $$ BEGIN RAISE EXCEPTION 'Check BDW database, schema, tables, policy and action'; END $$;
\endif

-- 同库同模式只允许一个外部维护会话。跨批提交仍持锁，psql 断开时自动释放。
SELECT pg_try_advisory_lock(hashtext('bdw_purge_schedule'), hashtext(:'bdw_schema')) AS acquired
\gset
\if :acquired
\else
    DO $$ BEGIN RAISE EXCEPTION 'BDW maintenance already running'; END $$;
\endif

\if :setup
    BEGIN;
    \ir routines.sql
    COMMIT;
\elif :apply
    -- 过程内分批提交，CALL 必须在显式事务外执行。
    CALL :"bdw_schema".bdw_purge_schedule(
        :'bdw_months'::integer, :'bdw_traffic_months'::integer,
        :'bdw_heartbeat_months'::integer, :'bdw_batch'::integer);
\else
    BEGIN READ ONLY;
    \ir candidates.sql
    COMMIT;
\endif
