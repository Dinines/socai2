\set ON_ERROR_STOP on
-- 仅用于已有 bdw 表结构的 PostgreSQL 测试库。用 psql 执行整个文件。
-- LIKE 只复制定义，临时表的 identity 单独计数。所有读写均显式指定 pg_temp。
BEGIN;
SET LOCAL search_path = pg_catalog, pg_temp;
SET LOCAL plpgsql.check_asserts = on;
SET LOCAL lock_timeout = '3s';
CREATE TEMP TABLE "0508_device" (LIKE bdw."0508_device" INCLUDING ALL);
CREATE TEMP TABLE agent_heartbeat (LIKE bdw.agent_heartbeat INCLUDING ALL);
CREATE TEMP TABLE "0508_file_black_list" (LIKE bdw."0508_file_black_list" INCLUDING ALL);
CREATE TEMP TABLE "0511_investigation_module" (LIKE bdw."0511_investigation_module" INCLUDING ALL);
CREATE TEMP TABLE "0531_inv_task_all" (LIKE bdw."0531_inv_task_all" INCLUDING ALL);
CREATE TEMP TABLE alert (LIKE bdw.alert INCLUDING ALL);
CREATE TEMP TABLE alert_template (LIKE bdw.alert_template INCLUDING ALL);
CREATE TEMP TABLE incident (LIKE bdw.incident INCLUDING ALL);

\echo 'B01 设备与心跳 | 联系时间决定在线状态，心跳展示同一次采样'
-- 固定查询时刻 1800000000000 毫秒。A 的采样比最近联系更早，B 恰好离线。
INSERT INTO pg_temp."0508_device" (agent_guid, name, category, last_online_timestamp, file_check_extension)
VALUES ('demo-a','边界甲','VPN',1799999940000,'conf'),
       ('demo-b','边界乙','VPN',1799989200000,'conf'),
       ('demo-c','边界丙','VPN',NULL,NULL);
INSERT INTO pg_temp.agent_heartbeat (uuid, agent_guid, "timestamp", cle_pid, sch_pid)
VALUES ('h1','demo-a',1799996300000,101,201), ('h2','demo-a',1799996400000,102,202);
CREATE TEMP VIEW device_page AS
SELECT d.agent_guid, d.name, d.last_online_timestamp,
       CASE WHEN d.last_online_timestamp IS NULL OR d.last_online_timestamp <= 0
                   OR d.last_online_timestamp > 1800000000000 THEN 'unknown'
            WHEN 1800000000000 - d.last_online_timestamp >= 10800000 THEN 'offline'
            ELSE 'online' END AS contact_status,
       h."timestamp" AS heartbeat_ms, h.cle_pid, h.sch_pid
FROM pg_temp."0508_device" d
LEFT JOIN LATERAL (
    SELECT "timestamp", cle_pid, sch_pid
    FROM pg_temp.agent_heartbeat
    WHERE agent_guid = d.agent_guid
    ORDER BY "timestamp" DESC NULLS LAST, uuid DESC LIMIT 1
) h ON true;
SELECT * FROM pg_temp.device_page ORDER BY agent_guid;
DO $$ BEGIN
  ASSERT (SELECT array_agg(contact_status ORDER BY agent_guid) FROM pg_temp.device_page)
         = ARRAY['online','offline','unknown'], 'B01 status';
  ASSERT (SELECT cle_pid=102 AND sch_pid=202 AND heartbeat_ms=1799996400000
          FROM pg_temp.device_page WHERE agent_guid='demo-a'), 'B01 heartbeat';
END $$;

\echo 'B02 保存探针设置 | 分钟、小时按原单位入库，显式清空与省略分开'
UPDATE pg_temp."0508_device"
SET rules_update=45, file_check_freq=12, file_check_extension='conf,ini'
WHERE agent_guid='demo-a'
RETURNING agent_guid, rules_update, file_check_freq, file_check_extension;
SELECT agent_guid, rules_update * 60 AS rule_update_seconds,
       file_check_freq * 3600 AS baseline_seconds, file_check_extension
FROM pg_temp."0508_device" WHERE agent_guid='demo-a';
DO $$ BEGIN
  ASSERT (SELECT rules_update=45 AND file_check_freq=12 AND file_check_extension='conf,ini'
          FROM pg_temp."0508_device" WHERE agent_guid='demo-a'), 'B02 write';
  UPDATE pg_temp."0508_device" SET file_check_extension=NULL WHERE agent_guid='demo-a';
  ASSERT (SELECT rules_update=45 AND file_check_extension IS NULL
          FROM pg_temp."0508_device" WHERE agent_guid='demo-a'), 'B02 clear';
  ASSERT (SELECT file_check_extension='conf' FROM pg_temp."0508_device"
          WHERE agent_guid='demo-b'), 'B02 isolation';
END $$;

SELECT agent_guid, rules_update, file_check_extension IS NULL AS extensions_cleared
FROM pg_temp."0508_device" WHERE agent_guid IN ('demo-a','demo-b') ORDER BY agent_guid;

\echo 'B03 文件黑名单 | 仅本探针可见，按返回的主键删除'
INSERT INTO pg_temp."0508_file_black_list"
       (scope, device_id, file_name, file_path, md5, created_timestamp)
SELECT 'device', agent_guid, 'demo.ini', '/srv/example', NULL, 1800000000000
FROM pg_temp."0508_device" WHERE agent_guid='demo-a'
RETURNING id AS file_rule_id \gset
CREATE TEMP VIEW effective_files AS
SELECT d.agent_guid, r.id, r.file_name, r.file_path, r.md5
FROM pg_temp."0508_device" d
JOIN pg_temp."0508_file_black_list" r ON r.scope='global'
  OR (r.scope IN ('category','group') AND r.category=d.category)
  OR (r.scope='device' AND r.device_id=d.agent_guid);
SELECT * FROM pg_temp.effective_files;
DO $$ BEGIN
  ASSERT (SELECT count(*)=1 AND min(agent_guid)='demo-a' FROM pg_temp.effective_files),
         'B03 scope';
END $$;
DELETE FROM pg_temp."0508_file_black_list"
WHERE id=:file_rule_id AND scope='device' AND device_id='demo-a' RETURNING id;
DO $$ BEGIN
  ASSERT NOT EXISTS (SELECT 1 FROM pg_temp."0508_file_black_list"), 'B03 delete';
END $$;

\echo 'B04 普通手动调查 | 新任务待领取，同类定时结果独立保留'
-- 模块 501 和 scope 是合成测试条件，无可执行指令。此处只演示已核准的无参模块。
INSERT INTO pg_temp."0511_investigation_module"
       (id,name,description,base_64_command,scope,category)
VALUES (501,'ServiceLS','服务清单',encode(convert_to('示意文本','UTF8'),'base64'),'example-only','inventory');
INSERT INTO pg_temp."0531_inv_task_all"
       (uuid,agent_guid,category,source,status,created_timestamp,completed_timestamp,raw_res)
VALUES ('scheduled-1','demo-a','ServiceLS','schedule','finished',1799999000000,1799999000001,'demo.service active');
-- 仅模拟页面选项和已校验模块的落库映射。业务服务须事先验证实际定义、适用范围与参数。
SELECT id, name, description, category FROM pg_temp."0511_investigation_module" WHERE id=501;
INSERT INTO pg_temp."0531_inv_task_all"
       (uuid,agent_guid,category,source,status,created_timestamp,para,"read")
SELECT '00000000-0000-4000-8000-000000000501', d.agent_guid, m.name,
       'manual','created',1800000000000,'',0
FROM pg_temp."0508_device" d JOIN pg_temp."0511_investigation_module" m ON m.id=501
WHERE d.agent_guid='demo-a' AND d.category='VPN' AND m.name='ServiceLS'
  AND m.scope='example-only' AND btrim(m.base_64_command)<>''
RETURNING uuid, category, source, status;
SELECT uuid, category, source, status, completed_timestamp, raw_res
FROM pg_temp."0531_inv_task_all" WHERE agent_guid='demo-a' AND category='ServiceLS'
ORDER BY created_timestamp DESC, id DESC;
DO $$ BEGIN
  ASSERT (SELECT count(*)=1 FROM pg_temp."0531_inv_task_all" WHERE agent_guid='demo-a'
          AND uuid='00000000-0000-4000-8000-000000000501' AND category='ServiceLS'
          AND source='manual' AND status='created' AND "read"=0 AND para=''
          AND raw_res IS NULL AND completed_timestamp IS NULL), 'B04 new task';
  ASSERT (SELECT count(*)=1 FROM pg_temp."0531_inv_task_all"
          WHERE source='schedule' AND status='finished' AND raw_res='demo.service active'),
         'B04 preserve schedule';
  ASSERT NOT EXISTS (SELECT 1 FROM pg_temp."0531_inv_task_all" WHERE agent_guid='demo-b'
          AND uuid='00000000-0000-4000-8000-000000000501'), 'B04 wrong device';
END $$;

\echo 'B05 告警详情 | 读取模板和证据，缺模板也要保留告警'
-- 下列记录模拟服务端已保存的结果。只演示查询，不模拟 Redis 合并或真实触发。
INSERT INTO pg_temp.alert_template (id,category,"desc",command_encoded)
VALUES (8,'FolderWatching','{folder_path} 中 {command} {file_name}',0);
INSERT INTO pg_temp.incident (incident_uuid,first_alert_at,last_alert_at)
VALUES ('event-1',1800000000001,1800000000003);
INSERT INTO pg_temp.alert (uuid,agent_guid,category,"timestamp",incident_uuid,folder_path,file_name,command)
VALUES ('a-net','demo-a',2,1800000000001,'event-1',NULL,NULL,NULL),
       ('a-file','demo-a',8,1800000000002,'event-1','/srv/example','demo.ini','创建'),
       ('a-download','demo-a',25,1800000000003,'event-1',NULL,NULL,NULL);
CREATE TEMP VIEW alert_rows AS
SELECT a.uuid, a.category AS template_id, t.id AS matched_id, t.category AS title,
       t."desc" AS pattern, t.command_encoded, a.folder_path, a.command, a.file_name
FROM pg_temp.alert a LEFT JOIN pg_temp.alert_template t ON t.id=a.category
WHERE a.agent_guid='demo-a';
SELECT * FROM pg_temp.alert_rows WHERE uuid IN ('a-file','a-net') ORDER BY uuid;
DO $$ BEGIN
  ASSERT (SELECT title='FolderWatching' AND command_encoded=0 AND file_name='demo.ini'
          FROM pg_temp.alert_rows WHERE uuid='a-file'), 'B05 template';
  ASSERT (SELECT matched_id IS NULL AND template_id=2 FROM pg_temp.alert_rows WHERE uuid='a-net'),
         'B05 missing template';
END $$;

\echo 'B06 事件与调查 | 同一事件三条告警，只有首条直接触发四项调查'
INSERT INTO pg_temp."0531_inv_task_all"
       (uuid,agent_guid,category,source,status,created_timestamp,alert_ids)
SELECT 'auto-' || module, 'demo-a', module, 'alert','created',1800000000001,'a-net'
FROM unnest(ARRAY['NetLS','ProcessLS','ServiceLS','ScheduleTaskLS']) AS modules(module);
CREATE TEMP VIEW event_members AS
SELECT m.uuid, m.category, i.incident_uuid
FROM pg_temp.alert s
JOIN pg_temp.incident i ON i.incident_uuid=s.incident_uuid AND i.is_deleted=0
JOIN pg_temp.alert m ON m.agent_guid=s.agent_guid AND m.incident_uuid=i.incident_uuid
WHERE s.agent_guid='demo-a' AND s.uuid='a-file';
CREATE TEMP VIEW direct_counts AS
SELECT m.uuid, m.category, m.incident_uuid, count(t.uuid) AS direct_tasks,
       count(t.uuid) FILTER (WHERE t.status='created') AS pending_tasks
FROM pg_temp.event_members m
LEFT JOIN pg_temp."0531_inv_task_all" t ON t.agent_guid='demo-a'
     AND t.source='alert' AND t.alert_ids=m.uuid
GROUP BY m.uuid,m.category,m.incident_uuid;
SELECT * FROM pg_temp.direct_counts ORDER BY category;
DO $$ BEGIN
  ASSERT (SELECT array_agg(direct_tasks ORDER BY category) FROM pg_temp.direct_counts)
         = ARRAY[4,0,0]::bigint[], 'B06 direct tasks';
  ASSERT (SELECT array_agg(pending_tasks ORDER BY category) FROM pg_temp.direct_counts)
         = ARRAY[4,0,0]::bigint[], 'B06 pending tasks';
  ASSERT (SELECT count(DISTINCT category)=4 FROM pg_temp."0531_inv_task_all"
          WHERE source='alert' AND agent_guid='demo-a' AND alert_ids='a-net'), 'B06 modules';
END $$;
ROLLBACK;
\echo 'PASS B01-B06 | 已回滚，未写入业务表'
