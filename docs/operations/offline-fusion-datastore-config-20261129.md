# 离线配置附录：Fusion、入湖与数据存储

适用版本、填写标记及部署填写表见[总清单](offline-deployment-configuration-20261129.md)。本页只核源码和公开模板，不是 21 私密配置导出。表中数值均为**源码默认**或明确标出的**模板值**；地址、密码、库名、来源、消费组不能直接照搬示例。

## 1. 加载与进程边界

- Fusion 主服务：[Settings](../../services/fusion/app/core/config.py) 读取环境及 `.env`，实际进程环境优先；[入口](../../services/fusion/app/main.py)按开关装载各组件。生产部署应显式选择环境文件和启动命令。
- `HTTP_PORT` 被 Settings 读取，但现有 [Dockerfile](../../services/fusion/Dockerfile) 的 Uvicorn CMD 固定为 `--port 8003`。改监听端口时必须同步 Compose 的 `command`、容器映射和健康检查；只改 `HTTP_PORT` 不会改 Uvicorn 的实际监听。
- 裸 OCSF 消费由 `AISOC_LAKE_CONSUMER_PROFILE_FILE` 与 `AISOC_LAKE_INGRESS_PROFILE_FILE` 接线，使用自己的 `bootstrap_servers/group_id/topics`。不能只改传统 `KAFKA_TOPIC_*` 就认为裸 OCSF 消费已切换。
- 湖告警交付是**独立进程** `python -m app.workers.lake_alert_delivery --profile <文件>`，有自己的 PG/Redis/ClickHouse 连接及 runtime；不因主服务启动就自动启动。`--once` 会实际交付，不能当连通检查。配置解析见[worker](../../services/fusion/app/workers/lake_alert_delivery.py)。
- 日志路径由 `SOCAI2_LOGGING_PROFILE_FILE` 选择；启用时需持久可写目录。调度与主服务配置不能替代交付 worker 的配置。

## 2. Fusion 主服务环境字段

标记：**必填**＝目标环境明确填写/选择；**策略**＝明确保留或调整，非运行值；**条件**＝启用对应能力时填写；**未接线**＝有定义但不能据此宣称功能生效。

| 字段 | 类型 / 源码默认 | 填写与用途 |
| --- | --- | --- |
| `service_name` | string / `aisoc-fusion` | 未接线到当前入口健康名称，不作为修改服务行为的开关 |
| `HTTP_PORT` | int / 8003 | 必填；须与实际 Uvicorn 命令一致，见上节 |
| `LOG_LEVEL` | string / `INFO` | 策略；结构化文件日志另见日志 profile |
| `SOCAI2_LOGGING_PROFILE_FILE` | string / 空 | 条件；文件日志 profile 的容器内路径 |
| `ENVIRONMENT` | string / `development` | 必填；部署明确所选环境，Kafka 传输检查使用此值 |
| `KAFKA_BOOTSTRAP_SERVERS` | string / 开发地址 | 必填；传统流入口的 broker 列表 |
| `KAFKA_TOPIC_ALERTS_RAW` | string / 演示 Topic | 必填；传统告警输入 Topic |
| `KAFKA_TOPIC_ALERTS_FUSED` | string / 演示 Topic | 必填；归并输出 Topic |
| `KAFKA_CONSUMER_GROUP` | string / 演示 group | 必填；传统消费者位点身份 |
| `KAFKA_TOPIC_RAW_EVENTS` | string / 演示 Topic | 条件；传统原始事件入口 |
| `AISOC_EVENT_PROMOTION_ENABLED` | bool / true | 策略；原始事件提升能力；纯 OCSF 已检测告警接入不因此额外开启原始检测 |
| `AISOC_ALERT_SINK_ENABLED` | bool / true | 策略；主服务保存告警/事件 |
| `AISOC_ALERT_STORE_SCHEMA` | `public` / `socai2`，源为 `public` | 必填；本调查链选择 `socai2`，不能使用开发默认 |
| `AISOC_LAKE_WRITER_ENABLED` | bool / true | 策略；湖写入，与是否提升告警分开 |
| `AISOC_LAKE_INGRESS_PROFILE_FILE` | string / 空 | 条件；裸 OCSF 入湖启用时必填 |
| `AISOC_LAKE_CONSUMER_PROFILE_FILE` | string / 空 | 条件；持久确认消费启用时必填 |
| `CLICKHOUSE_HOST` / `CLICKHOUSE_PORT` | string / int，开发地址 / 9000 | 条件；湖写入的 Native 协议地址，不能填 HTTP 8123 |
| `CLICKHOUSE_DATABASE` / `CLICKHOUSE_USER` / `CLICKHOUSE_PASSWORD` | string，开发库/账号/空密码 | 条件；必须与入湖和查询 profile 的库一致，私密值外置 |
| `CLICKHOUSE_CONNECT_TIMEOUT_SECONDS` | float > 0 / 10 | 策略；主服务湖连接超时，秒 |
| `CLICKHOUSE_SEND_RECEIVE_TIMEOUT_SECONDS` | float > 0 / 300 | 策略；主服务湖收发超时，秒；交付 worker 使用其 `read_limits` |
| `AISOC_LAKE_BATCH_SIZE` | int / 100 | 策略；主服务缓冲写入条数，不是模型并发 |
| `AISOC_LAKE_BATCH_MAX_AGE_SECONDS` | float / 2 | 策略；缓冲刷新间隔，秒 |
| `REDIS_URL` | URL / 开发地址 | 必填；含账号、密码、主机、端口、逻辑 DB；与 dispatcher 各自明确绑定 |
| `DATABASE_URL` | URL / 开发连接 | 必填；本调查链的业务库；主服务代码接受 SQLAlchemy asyncpg 连接形式，交付 worker 的 DSN 形式另见下表 |
| `DEDUP_WINDOW_SECONDS` | int / 300 | 策略；告警去重窗口，秒 |
| `CORRELATION_WINDOW_SECONDS` | int / 3600 | 策略；事件关联窗口，秒；不等于事件诊断检查周期 |
| `DEDUP_SIMILARITY_THRESHOLD` | float / 0.85 | 策略；去重相似度阈值 |
| `MAX_ALERTS_PER_INCIDENT` | int / 500 | 策略；同关联键的事件成员容量，不等于单次模型成员数或 Case 容量 |
| `INCIDENT_AUTO_CLOSE_HOURS` | int / 72 | 未接线；不能据此声称会自动关闭事件 |
| `AISOC_DETECTION_ENGINE_ENABLED` / `AISOC_WINDOWED_DETECTION_ENABLED` | bool / true / true | 策略；原始规则/窗口检测，明确关闭未部署能力 |
| `AISOC_UEBA_FUSION_ENABLED` | bool / true | 策略；将 UEBA 信号合入评分，不代表 UEBA 生产者已启动 |
| `KAFKA_TOPIC_UEBA_ANOMALIES` | string / 演示 Topic | 条件；启用 UEBA 信号时填写 |
| `AISOC_UEBA_SIGNAL_TTL_SECONDS` | int / 86400 | 策略；信号缓存有效期，秒 |
| `AISOC_ATTACK_CHAIN_GROUPING_ENABLED` / `AISOC_ATTACK_CHAIN_WINDOW_SECONDS` | bool / true；int / 3600 | 策略；额外攻击链归并及窗口，非基本事件关联 |
| `AISOC_FEATURE_RBA` | bool / true | 策略；累积风险计算 |
| `RBA_PROMOTION_THRESHOLD` / `RBA_WINDOW_SECONDS` / `RBA_DECAY_HALF_LIFE_SECONDS` | float / 80；int / 86400 / 14400 | 策略；提升阈值、累计窗口和衰减半衰期 |
| `RBA_W_CRITICAL` / `RBA_W_HIGH` / `RBA_W_MEDIUM` / `RBA_W_LOW` / `RBA_W_INFO` | float / 40 / 20 / 8 / 3 / 1 | 策略；各级严重程度权重 |
| `RBA_MAX_TOP_ENTITIES` | int / 100 | 策略；风险排行实体数上限 |
| `AISOC_FEATURE_CONFIDENCE` | bool / true | 策略；Fusion 评分开关，和源 OCSF 置信度、AI 分诊置信度是不同字段 |
| `AISOC_VULN_BOOST` | bool / true | 策略；漏洞关联风险增强 |
| `ENRICHMENT_SERVICE_URL` | URL / 开发地址 | 条件；启用归并富化时必须可达，离线使用内网已部署服务 |
| `AISOC_FUSE_ENRICHMENT` | bool / true | 策略；是否在归并时调用富化 |
| `AISOC_FUSE_ENRICHMENT_TIMEOUT` / `AISOC_FUSE_ENRICHMENT_RISK_FLOOR` | float / 3 秒 / 50 | 策略；富化超时和恶意命中的风险下限 |

Settings 之外的真实环境入口也需保留：

| 字段 | 默认/填写 | 用途与来源 |
| --- | --- | --- |
| `SOCAI2_ANALYSIS_TASKS_CONFIG_FILE` | 本链必填路径 | 初诊任务重试/生命周期；[加载器](../../services/fusion/app/services/socai2_analysis_tasks.py) |
| `SOCAI2_SUBJECT_RISK_CONFIG_FILE` | 本链必填路径 | 事件初始等级/优先级；[sink](../../services/fusion/app/services/socai2_sink.py) |
| `AISOC_FUSION_MEMORY_NUDGE` / `AISOC_FUSION_MEMORY_REFRESH_SECONDS` | 源为开启 / 21600 秒，实际间隔至少 300 秒 | 组织记忆增强及刷新；[main](../../services/fusion/app/main.py)。无相应能力时明确关闭 |
| `AISOC_TENANT_IOC_MATCH` | 源为开启 | 租户 IOC 匹配；[ioc_match](../../services/fusion/app/services/ioc_match.py) |
| `AISOC_TENANT_OVERLAY_RELOAD_SECONDS` | 30 秒 | 租户配置刷新；[tenant_overlay](../../services/fusion/app/services/tenant_overlay.py) |
| `AISOC_FIRST_SEEN_TTL_SECONDS` | 7776000 秒 | 首次观测缓存；[first_seen](../../services/fusion/app/services/first_seen.py) |
| `AISOC_BASELINE_TTL_SECONDS` | 7776000 秒 | 基线缓存；[baselines](../../services/fusion/app/services/baselines.py) |
| `AISOC_BASELINE_MIN_OBSERVATIONS` / `AISOC_BASELINE_MIN_VOLUME_SAMPLES` / `AISOC_BASELINE_MIN_PEER_MEMBERS` / `AISOC_BASELINE_MAX_DISTINCT` | 20 / 12 / 5 / 512 | 基线所需观测、数量样本、同类成员及去重值上限 |
| `AISOC_NOT_PROMOTED_ROLLUP_SECONDS` | 60 秒 | 未提升统计周期；[promoter](../../services/fusion/app/services/promoter.py) |
| `SECRET_KEY`、`AISOC_FUSION_SERVICE_TOKEN`（优先）或 `AISOC_SERVICE_TOKEN` | 调用受保护 Fusion HTTP 时按调用方式填写 | [tenant_scope](../../services/fusion/app/security/tenant_scope.py)；JWT 或内部服务凭据。与平台→调查 HTTP 的可信上下文配置分开 |
| `AISOC_DEV_MODE` / `AISOC_DEV_AUTH_BYPASS` / `AISOC_PUBLISHED_BIND_ADDRS` | 开发保留项，正式部署不靠 bypass | 只控制开发匿名分支，不是离线运行的必需条件 |

## 3. Kafka 协议与裸 OCSF 消费

协议加载器：[kafka_security.py](../../services/fusion/app/core/kafka_security.py) 直接通过 `os.getenv` 读取进程环境。Compose 必须用 `env_file` 或 `environment` 注入 `ENVIRONMENT`、协议及 TLS/SASL 项；应用 Settings 读取 `.env` 或 Compose 插值本身不等于已注入容器环境。同一 broker 的端口与协议必须配套；`bootstrap_servers` 可达后，Kafka 返回的 `advertised.listeners` 也必须从容器可达。

| 字段 | 分类与约束 |
| --- | --- |
| `KAFKA_SECURITY_PROTOCOL` | 部署时显式选择 `PLAINTEXT`、`SSL`、`SASL_PLAINTEXT`、`SASL_SSL`；源码缺省为 `PLAINTEXT` |
| `KAFKA_SSL_CAFILE` | SSL 且私有 CA 时填写容器内路径；未填使用系统信任库 |
| `KAFKA_SSL_CERTFILE` / `KAFKA_SSL_KEYFILE` | broker 要求客户端证书时填写并挂载；私钥与证书合封在同一文件时 `KEYFILE` 可空 |
| `KAFKA_SASL_MECHANISM` / `KAFKA_SASL_USERNAME` / `KAFKA_SASL_PASSWORD` | SASL 协议时填写与 broker 一致的机制和凭据 |
| `AISOC_ALLOW_CLEARTEXT_KAFKA` | production/prod/staging 使用明文时必须显式选择；离线不自动等于已选明文 |

[consumer.json 模板](../../deploy/aisoc21/lake-consumer-3d/consumer.example.json)字段均必须存在，[加载器](../../services/fusion/app/workers/lake_consumer.py)拒绝漏项或额外项：

| 字段 | 类型 / 模板值 | 作用 |
| --- | --- | --- |
| `enabled` | bool / true | 明确是否启动裸 OCSF 消费 |
| `bootstrap_servers` / `group_id` | string[] / string | 必填环境值；消费组不能因迁机随意改名，否则改变位点身份 |
| `initial_offset` | enum / `earliest` | `earliest` 仅允许无已提交位点时从头开始；`require_committed` 要求已存在位点，不支持默默选 latest |
| `batch_size` / `max_wait_ms` | int > 0 / 100 条 / 2000 ms | 拉取批量/等待；不是提交前并行处理多个批次 |
| `request_timeout_ms` / `max_poll_interval_ms` | int > 0 / 40000 / 900000 ms | Kafka 请求与轮询限时；`max_wait_ms < max_poll_interval_ms` |
| `max_partition_fetch_bytes` / `fetch_max_bytes` | int > 0 / 10485760 / 52428800 B | 单分区/总拉取预算；前者不能大于后者，并与 broker 最大消息配置匹配 |

## 4. 入湖、保留与选告警

以下文件来自公开模板；来源/租户字段按目标数据源填写，不以测试样本硬编码业务判断。

| 文件与字段 | 分类、单位和含义 |
| --- | --- |
| [ingress](../../deploy/aisoc21/lake-ingress-3c/ingress.example.json)：`database`、`tenant_id`、`source_namespace`、`connector_type`、`kafka_cluster`、`topics` | 必填；库与 `CLICKHOUSE_DATABASE` 相同，租户 UUID，topics 为非空数组 |
| ingress：`mapping_version`、`ocsf_version`、`legacy_activity_extension_enabled` | 合同值；当前分别为 `spirithub-ocsf-lake-v1`、`1.9.0`、false，不是可任意改动的调优项 |
| ingress：`storage_policy_file` | 必填；相对 ingress 文件目录解析 |
| [storage](../../deploy/aisoc21/lake-storage-3b/storage.example.json)：`database`、`retention.ingest_mapping_versions`、`retention.ingest_days`、`retention.legacy_days` | 必填/合同策略；库和映射一致。当前入湖加载器要求新映射 `ingest_days=400`；legacy 为 1–3650 天，不应当作可随意更改的全部保留策略 |
| [selection](../../deploy/aisoc21/lake-alert-selection-4a/selection.example.json)：`version`、`database`、`tenant_id`、`source_namespace`、`mapping_version`、`ocsf_version` | 当前选择合同 v2；目标归属必须和 ingress 一致 |
| selection：`identity_scope`、`alert_lifecycle`、`identity_scope_paths` | 合同值 `global`、`immutable`、`[]`；不为重复测试改 UID 语义 |
| selection：`rules.<class_uid>.mode`、`category_uid`、`activity_ids`、`identity_path`、`identity_semantics_confirmed` | 全部规则必填；mode 为 `finding/atomic`，当前身份路径为 `metadata.uid`；按来源合同选择类/活动，不是模型标签配置 |
| finding 规则：`create_activity_ids`、`update_activity_ids`、`close_activity_ids`、`status_ids`、`inactive_status_ids`；可选 `initial_activity_ids` | 按来源生命周期合同保留，子集合/冲突由加载器校验 |
| selection：`read_limits.max_records` / `max_result_bytes` | 模板 100000 条 / 134217728 B；选择读取上限，不是 Case 输入上限 |
| selection：`read_limits.query_timeout_seconds` / `connect_timeout_seconds` / `send_receive_timeout_seconds` | 模板 30 / 5 / 30 秒；均正整数 |

源校验分别见 [IngressProfile](../../services/fusion/app/services/lake_ingress.py) 与 [SelectionPolicy](../../services/fusion/app/services/lake_alert_selection.py)。只配置保留期不会替代 DDL 的安装/升级，必须带上同版 ClickHouse 001/005 等实际所需脚本。

API 的湖 schema/清理路径另由 `AISOC_LAKE_STORAGE_POLICY_FILE` 选择同一 storage 文件，Settings 缺省为空，启用该路径时必须显式填写并挂载；Fusion 入湖使用的是 ingress 内的 `storage_policy_file`，两处不能互相替代。历史 Compose 的 `LAKE_STORAGE_PROFILE` 只用于插入宿主文件路径，容器内选择器仍须指向挂载目标。依据 [lake_schema.py](../../services/api/app/db/lake_schema.py) 与 [storage 部署入口](../../deploy/aisoc21/lake-storage-3b/README.md)；配置文件存在不代表已启用清理 worker。

## 5. 湖告警接收与独立交付

[receive 模板](../../deploy/aisoc21/lake-alert-receive-4b/receive.example.json)由 [ReceivePolicy](../../services/fusion/app/services/lake_alert_receiver.py)严格装载：

| 字段 | 分类 / 模板值与用途 |
| --- | --- |
| `version` | 合同值 `socai2.lake-alert-receive.v1` |
| `postgres_database`、`source`、`connector_type`、`connector_id` | 必填环境/来源；connector_id 可为 null，否则 UUID |
| `projection.title_paths` / `description_paths` | 合同路径数组；明确标题和描述读取，不将测试正文写入配置 |
| `projection.entity_paths.hostname/src_ip/dst_ip/username/domain/url` | 合同路径数组；六个键必须全在 |
| `projection.severity_mapping` | OCSF 等级到业务等级的映射，按稳定交接合同保留 |
| `limits.material_bytes` / `snapshot_bytes` | 正整数 / 33554432 / 67108864 B；完整材料与快照保存预算，超限不截原文；并非给模型的 Token 预算 |
| `limits.receive_timeout_seconds` / `lock_timeout_seconds` / `recovery_ttl_seconds` | 正整数 / 60 / 15 / 3600 秒 |
| `initial_analysis.retry_limit` / `retry_delay_seconds` | 非负整数 / 2 次 / 10 秒；接收初诊登记，与模型信封重试不同 |

[delivery 模板](../../deploy/aisoc21/lake-alert-delivery-4c/delivery.example.json)由 [DeliveryPolicy](../../services/fusion/app/services/lake_alert_delivery.py)装载：

| 字段 | 分类 / 模板值与用途 |
| --- | --- |
| `version` / `enabled` | 合同版本 / 显式开关；模板 false，不能把模板默认当作已持续接收 |
| `selection_profile_file` / `receive_profile_file` / `connection_file` | 必填；均相对 delivery 文件目录解析 |
| `poll_interval_seconds` / `max_deliveries_per_cycle` / `statement_timeout_seconds` | 正整数 / 10 秒 / 20 条 / 120 秒 |
| `runtime.dedup_window_seconds` / `correlation_window_seconds` / `max_alerts_per_incident` | 正整数 / 3600 秒 / 3600 秒 / 20 条；覆盖此独立进程的 Fusion 对应设置 |
| `runtime.confidence_enabled` / `runtime.log_level` | bool / false；`WARNING` 或 `ERROR` / WARNING。文件日志已选时用日志 profile |
| `read_limits` | 可省略，此时使用 selection 同名五字段；显式提供时整组保留并覆盖 selection 的读取限制 |

[connections 模板](../../deploy/aisoc21/lake-alert-delivery-4c/connections.example.json)为私密文件，不进入镜像/Git：

| 字段 | 分类与约束 |
| --- | --- |
| `postgres_dsn` | 必填；`postgresql://` 或 `postgres://`，显式 host/port/库；不能用 `postgresql+asyncpg://` 形式；库匹配 receive |
| `postgres_pool_size` / `postgres_connect_timeout_seconds` | 模板 3 / 10 秒；池至少 2，连接秒数为正整数 |
| `clickhouse.host/port/database/user/password/secure/verify` | 七键必须全在；库与 selection 一致，TLS 选项为 bool，Native 端口按所选 TLS 服务填写 |
| `redis.url` / `connect_timeout_seconds` / `socket_timeout_seconds` | 必填 URL（显式端口和逻辑 DB）；模板 5 / 10 秒，支持 redis/rediss |

## 6. 数据存储由部署人员提供的内容

这张表区分**应用连接**与**存储服务自身的配置**。已有可用服务可以接入，不要求为每一组件另建库。

| 服务 | 必须提供或核对 | 其他容量/运维项 |
| --- | --- | --- |
| PostgreSQL | host、port、database、普通运行账号/密码；HTTP/dispatcher/Fusion 同一调查业务库及租户；安装迁移连接单独提供 | 最大连接数与各进程池总量、数据/备份目录、磁盘、时区、连接与语句超时；新空库和已有库升级分开 |
| Redis | host、port、ACL 账号/密码、逻辑 DB、dispatcher namespace、redis/rediss | 持久卷、已选择的 RDB/AOF、内存上限/驱逐策略；调查任务数据库事实不能用清 Redis 替代 |
| Kafka | 可达 brokers/advertised listeners、协议/认证、topics、消费者 group、首次起点 | 分区、副本、最小同步副本、消息大小、保留时间/字节；不是模型并发或调查窗口 |
| ClickHouse | Native host/port、库、读写账号、TLS；ingress/selection/query 使用相同归属 | 数据卷、磁盘、保留策略及同版 DDL；HTTP 端口与 Native 端口分开 |
| Qdrant / embedding | 仅启用调查知识查询时提供 URL、key 文件、集合、向量维度、嵌入模型/端点 | 离线预置模型与已有索引/集合；两者维度一致，不能从“库可达”推断有业务知识 |
| Neo4j / OpenSearch / 外部情报 | 只在所选工具/平台原模块使用时提供地址、账号、索引/库、TLS | 不因本页列出就部署或开启；字段参考[支持服务配置](deployment-support-services.md) |

PG 安装字段由 [reader-install.example.toml](../../deploy/database/reader-install.example.toml)提供：顶层 `database/admin_role/function_owner/reader_role/timeout_seconds/transport/psql_argv`；`environment.PGHOST/PGPORT/PGSSLMODE/PGPASSFILE`；按安装命令需要保留 `cleanup.lock_timeout_seconds/statement_timeout_seconds`、`analysis_ingress.role/lock_timeout_seconds/statement_timeout_seconds`、`analysis.writer_role/lock_timeout_seconds/statement_timeout_seconds`。该通用安装模板使用用户名密码和 `sslmode=require`，不要求另配客户端证书。离线独立 Compose 的首次安装另由统一站点模板生成：内置 PG 和调用方默认关闭 TLS，使用账号密码，不生成或挂载证书；已有站点导入和更新保留原选择。不要把 PG 的默认值应用到 Kafka TLS。

迁移必须携带[当前数据库入口](../../deploy/database/CURRENT.md)及其引用的完整 SQL；父平台有自己的迁移链，不能用 child 的初始化替代。共享业务库只沿适用增量接入，不能运行独立空库初始化，也不能把“35 表”等历史计数作为任意版本的唯一验收依据。

## 7. 静态交接边界

本页未读取现役配置值、运行私密回执或业务记录，未修改上述开关/预算，也没有启动消费者。Fusion 主服务 ClickHouse Settings 没有公开 `secure/verify` 两项，不能照抄独立 delivery 的字段到主服务环境中假定生效；若目标要求该连接 TLS，应先核所用入口的实际能力，记录部署差距。旧 Compose 多为历史覆盖文件，新的离线包必须携带本次最终组合，而不是按文件名全部叠加。
