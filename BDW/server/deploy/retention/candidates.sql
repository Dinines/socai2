WITH run AS (SELECT clock_timestamp() AS as_of)
SELECT
    (SELECT count(*) FROM :"bdw_schema".bdw_expired_schedule_ids(
        :"bdw_schema".bdw_retention_cutoff(as_of, :'bdw_months'::integer), NULL, NULL
    )) AS schedule_rows,
    (SELECT count(*) FROM :"bdw_schema".bdw_expired_traffic_ids(
        :"bdw_schema".bdw_retention_cutoff(as_of, :'bdw_traffic_months'::integer), NULL, NULL
    )) AS traffic_rows,
    (SELECT count(*) FROM :"bdw_schema".bdw_expired_heartbeat_ids(
        :"bdw_schema".bdw_retention_cutoff(as_of, :'bdw_heartbeat_months'::integer), NULL, NULL
    )) AS heartbeat_rows
FROM run;
