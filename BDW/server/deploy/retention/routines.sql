-- 毫秒时间是整数，向上取整后仍可用严格小于比较。关闭时没有候选行。
CREATE OR REPLACE FUNCTION :"bdw_schema".bdw_retention_cutoff(as_of timestamptz, months integer)
RETURNS bigint LANGUAGE sql IMMUTABLE
BEGIN ATOMIC
    SELECT CASE WHEN months > 0 THEN ceil(extract(epoch FROM (
        (as_of AT TIME ZONE 'UTC') - make_interval(months => months)
    )) * 1000)::bigint END;
END;

CREATE OR REPLACE FUNCTION :"bdw_schema".bdw_expired_schedule_ids(
    cutoff bigint, after_id bigint, batch_size integer
) RETURNS SETOF bigint LANGUAGE sql STABLE
BEGIN ATOMIC
    SELECT task.id
    FROM :"bdw_schema"."0531_inv_task_all" AS task
    WHERE (after_id IS NULL OR task.id > after_id)
      AND task.status = 'finished'
      AND task.source = 'schedule'
      AND task.category IN ('ProcessLS', 'ServiceLS', 'ScheduleTaskLS', 'NetLS')
      AND task.completed_timestamp >= 1000000000000
      AND task.completed_timestamp < cutoff
      AND coalesce(task.alert_ids, '') = ''
      AND coalesce(task.alert_res, '') = ''
      AND NOT EXISTS (
          SELECT FROM :"bdw_schema".alert AS alert WHERE alert.inv_id = task.uuid
      )
    ORDER BY task.id LIMIT batch_size;
END;

CREATE OR REPLACE FUNCTION :"bdw_schema".bdw_expired_traffic_ids(
    cutoff bigint, after_id bigint, batch_size integer
) RETURNS SETOF bigint LANGUAGE sql STABLE
BEGIN ATOMIC
    SELECT id FROM :"bdw_schema"."0514_device_traffic"
    WHERE (after_id IS NULL OR id > after_id)
      AND timestamp >= 1000000000000 AND timestamp < cutoff
    ORDER BY id LIMIT batch_size;
END;

CREATE OR REPLACE FUNCTION :"bdw_schema".bdw_expired_heartbeat_ids(
    cutoff bigint, after_uuid varchar, batch_size integer
) RETURNS SETOF varchar LANGUAGE sql STABLE
BEGIN ATOMIC
    SELECT uuid FROM :"bdw_schema".agent_heartbeat
    WHERE (after_uuid IS NULL OR uuid > after_uuid)
      AND timestamp >= 1000000000000 AND timestamp < cutoff
    ORDER BY uuid LIMIT batch_size;
END;

-- psql 不在带引号的过程体内替换变量。用 %I 固定模式名。
SELECT format($definition$
CREATE OR REPLACE PROCEDURE %1$I.bdw_purge_schedule(
    schedule_months integer, traffic_months integer, heartbeat_months integer,
    batch_size integer, as_of timestamptz DEFAULT clock_timestamp()
)
LANGUAGE plpgsql
AS $body$
DECLARE
    cutoff bigint;
    last_id bigint;
    last_uuid varchar;
    removed bigint;
BEGIN
    IF schedule_months IS NULL OR schedule_months < 0
       OR traffic_months IS NULL OR traffic_months < 0
       OR heartbeat_months IS NULL OR heartbeat_months < 0
       OR batch_size IS NULL OR batch_size < 1
       OR as_of IS NULL OR as_of > clock_timestamp() THEN
        RAISE EXCEPTION 'Invalid BDW retention arguments';
    END IF;

    cutoff := %1$I.bdw_retention_cutoff(as_of, schedule_months);
    WHILE cutoff IS NOT NULL LOOP
        WITH deleted AS (
            DELETE FROM %1$I."0531_inv_task_all"
            WHERE id IN (SELECT %1$I.bdw_expired_schedule_ids(cutoff, last_id, batch_size))
            RETURNING id
        )
        SELECT count(*), max(id) INTO removed, last_id FROM deleted;
        COMMIT;
        EXIT WHEN removed < batch_size;
    END LOOP;

    cutoff := %1$I.bdw_retention_cutoff(as_of, traffic_months);
    last_id := NULL;
    WHILE cutoff IS NOT NULL LOOP
        WITH deleted AS (
            DELETE FROM %1$I."0514_device_traffic"
            WHERE id IN (SELECT %1$I.bdw_expired_traffic_ids(cutoff, last_id, batch_size))
            RETURNING id
        )
        SELECT count(*), max(id) INTO removed, last_id FROM deleted;
        COMMIT;
        EXIT WHEN removed < batch_size;
    END LOOP;

    cutoff := %1$I.bdw_retention_cutoff(as_of, heartbeat_months);
    WHILE cutoff IS NOT NULL LOOP
        WITH deleted AS (
            DELETE FROM %1$I.agent_heartbeat
            WHERE uuid IN (SELECT %1$I.bdw_expired_heartbeat_ids(cutoff, last_uuid, batch_size))
            RETURNING uuid
        )
        SELECT count(*), max(uuid) INTO removed, last_uuid FROM deleted;
        COMMIT;
        EXIT WHEN removed < batch_size;
    END LOOP;
END;
$body$;
$definition$, :'bdw_schema')
\gexec

REVOKE EXECUTE ON FUNCTION :"bdw_schema".bdw_retention_cutoff(timestamptz, integer) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION :"bdw_schema".bdw_expired_schedule_ids(bigint, bigint, integer) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION :"bdw_schema".bdw_expired_traffic_ids(bigint, bigint, integer) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION :"bdw_schema".bdw_expired_heartbeat_ids(bigint, varchar, integer) FROM PUBLIC;
REVOKE EXECUTE ON PROCEDURE :"bdw_schema".bdw_purge_schedule(integer, integer, integer, integer, timestamptz) FROM PUBLIC;
