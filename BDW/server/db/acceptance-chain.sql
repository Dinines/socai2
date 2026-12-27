-- 在 pgAdmin 连接目标库，模式名不同请替换 bdw. 前缀。填入指定探针标识及触发自动调查的告警 UUID。
-- 从本次告警出发，即使另一条告警复用了同一事件，也不借用它的调查。
WITH chosen(agent_guid, alert_uuid) AS (
    VALUES ('__AGENT_GUID__'::text, '__ALERT_UUID__'::text)
), modules(category) AS (
    VALUES ('NetLS'), ('ProcessLS'), ('ServiceLS'), ('ScheduleTaskLS')
)
SELECT c.agent_guid, a.uuid AS trigger_uuid, a.category AS alert_type,
       to_timestamp(a.detection_timestamp / 1000.0) AS detected_at,
       a.incident_uuid, i.is_deleted AS incident_deleted,
       (SELECT count(*) FROM bdw.alert b
        WHERE b.agent_guid=c.agent_guid AND b.incident_uuid=i.incident_uuid) AS member_count,
       m.category, t.uuid AS task_uuid, t.source, t.status,
       to_timestamp(t.created_timestamp / 1000.0) AS created_at,
       to_timestamp(t.completed_timestamp / 1000.0) AS completed_at,
       octet_length(t.raw_res) AS result_bytes,
       CASE WHEN a.uuid IS NULL THEN 'alert_missing'
            WHEN i.incident_uuid IS NULL OR i.is_deleted IS DISTINCT FROM 0 THEN 'check_incident'
            WHEN t.uuid IS NULL THEN 'not_created'
            WHEN t.status IS DISTINCT FROM 'finished' OR t.completed_timestamp IS NULL THEN 'not_finished'
            WHEN t.created_timestamp IS NULL OR t.completed_timestamp<t.created_timestamp THEN 'check_time'
            WHEN t.raw_res IS NULL OR t.raw_res !~ '[^[:space:]]' THEN 'empty'
            ELSE 'has_result' END AS result_check
FROM chosen c CROSS JOIN modules m
LEFT JOIN bdw.alert a ON a.agent_guid=c.agent_guid AND a.uuid=c.alert_uuid
LEFT JOIN bdw.incident i ON i.incident_uuid=a.incident_uuid
LEFT JOIN bdw."0531_inv_task_all" t
       ON t.agent_guid=a.agent_guid AND t.alert_ids=a.uuid
      AND t.source='alert' AND t.category=m.category
ORDER BY m.category, t.created_timestamp, t.id;
