-- 隔离验收示例。部署前填写实际维护库、模式和任务名。
\set bdw_database bdw_check
\set bdw_schema bdw
\set bdw_job bdw-schedule-retention
\set bdw_weekly '0 3 * * 0'
-- 每类独立设置。0 表示关闭该项。
\set bdw_months 6
\set bdw_traffic_months 6
\set bdw_heartbeat_months 1
\set bdw_batch 1000
