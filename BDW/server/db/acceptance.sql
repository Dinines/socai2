-- 适用已执行 agent-registration-binding.sql 的第 57 步及后续站点。
-- 在目标库运行，模式名不同请替换 bdw. 前缀。将下方占位符替换为本次 verify.json 中的 agent_guid，保留单引号。
-- 只读。可在 pgAdmin Query Tool 直接执行。没有设备行时仍返回该标识，注册与心跳分开核对。
WITH target(agent_guid, now_ms, offline_ms) AS (
  VALUES ('__AGENT_GUID__'::text,
          floor(extract(epoch FROM statement_timestamp()) * 1000)::bigint,
          3 * 60 * 60 * 1000)
),
modules(category) AS (
  VALUES ('NetLS'), ('ProcessLS'), ('ScheduleTaskLS'), ('ServiceLS')
)
SELECT x.agent_guid, (d.agent_guid IS NOT NULL) AS registered,
       d.last_online_timestamp AS last_contact_ms,
       CASE WHEN d.last_online_timestamp IS NULL OR d.last_online_timestamp <= 0
                 OR d.last_online_timestamp > x.now_ms THEN 'unknown'
            WHEN x.now_ms - d.last_online_timestamp >= x.offline_ms THEN 'offline'
            ELSE 'online' END AS contact_status,
       d.agent_version,
       EXISTS (SELECT FROM bdw.agent_license_binding ab
               WHERE ab.agent_guid=x.agent_guid AND ab.revoked_at IS NULL) AS has_active_binding,
       h.last_heartbeat, current_timestamp AS checked_at,
       d.bpf_on, d.if_name, d.netstat_bash_on, d.rules_update,
       d.file_watch_list, d.file_check_extension, d.file_check_list,
       d.file_check_freq, d.schedule_investigation,
       m.category AS scheduled_module, s.status AS scheduled_status,
       s.uuid AS scheduled_uuid, s.prior_uuid AS previous_scheduled_uuid,
       to_timestamp(s.completed_timestamp / 1000.0) AS scheduled_completed,
       to_timestamp(s.prior_completed / 1000.0) AS previous_scheduled_completed,
       s.result_length AS scheduled_result_length,
       s.bytes AS scheduled_result_bytes,
       CASE WHEN s.id IS NULL THEN 'not_received'
            WHEN s.status IS DISTINCT FROM 'finished' OR s.completed_timestamp IS NULL THEN 'unfinished'
            WHEN s.result_length IS NULL THEN 'missing'
            WHEN s.result_length=0 AND m.category='ProcessLS' THEN 'invalid_process'
            WHEN s.result_length=0 THEN 'empty'
            ELSE 'has_text' END AS scheduled_content,
       al.uuid AS latest_alert, al.category AS latest_template,
       al.detection_source, al.incident_uuid,
       to_timestamp(al.detection_timestamp / 1000.0) AS latest_detection,
       inv.status AS automatic_status, inv.result_length AS automatic_result_length
FROM target x
CROSS JOIN modules m
LEFT JOIN bdw."0508_device" d ON d.agent_guid = x.agent_guid
LEFT JOIN LATERAL (
  SELECT max(hb.date_time) AS last_heartbeat
  FROM bdw.agent_heartbeat hb WHERE hb.agent_guid = x.agent_guid
) h ON true
LEFT JOIN LATERAL (
  SELECT t.id, t.uuid, t.status, t.completed_timestamp,
         length(btrim(t.raw_res, E' \t\n\r\f\013\u0085\u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000')) AS result_length,
         octet_length(t.raw_res) AS bytes,
         lead(t.uuid) OVER recent AS prior_uuid,
         lead(t.completed_timestamp) OVER recent AS prior_completed
  FROM (
    SELECT id, uuid, status, raw_res, completed_timestamp, created_timestamp
    FROM bdw."0531_inv_task_all"
    WHERE agent_guid = x.agent_guid AND source = 'schedule' AND category = m.category
    ORDER BY created_timestamp DESC, id DESC LIMIT 2
  ) t
  WINDOW recent AS (ORDER BY t.created_timestamp DESC, t.id DESC)
  ORDER BY t.created_timestamp DESC, t.id DESC LIMIT 1
) s ON true
LEFT JOIN LATERAL (
  SELECT a.uuid, a.category, a.detection_source, a.incident_uuid, a.detection_timestamp
  FROM bdw.alert a WHERE a.agent_guid = x.agent_guid
  ORDER BY a.detection_timestamp DESC NULLS LAST, a.uuid DESC LIMIT 1
) al ON true
LEFT JOIN LATERAL (
  SELECT t.status, length(trim(t.raw_res)) AS result_length
  FROM bdw."0531_inv_task_all" t
  WHERE t.agent_guid = x.agent_guid AND t.source = 'alert'
    AND t.alert_ids = al.uuid AND t.category = m.category
  ORDER BY t.created_timestamp DESC, t.id DESC LIMIT 1
) inv ON true
ORDER BY m.category;
