# 调查服务离线部署指南

新环境要跑通的是告警分诊、事件诊断和 Case 调查。先确定基础服务的内网连接，再配置 Fusion、调查执行器和模型，从调查 HTTP 提交业务操作、读回结果。需要接入 SpiritHub 正式页面的站点，再配置第 3 节的平台桥接。[11 月 28 日集成发布基线](investigation-manual-deployment-21-20261127.md#12-完整-main-版本发布2026-11-28)

后台由 Fusion 接入消息，dispatcher 用 PostgreSQL 和 Redis 调度任务，调用模型后把分析结果写回 PostgreSQL。UEBA 提供行为异常信号，4177 通过调查 HTTP 查阅已保存的记录。**1.42 部署 socai2 自有调查服务和新数据库，1.43 提供已有推理服务。** 本站通过调查 HTTP 和 4177 验收，使用第 4 节的自有服务配置打包。

**1.42 的统一配置在 `~/socai2-42-site/site.json`。** 现场已使用 `~/socai2-delivery-20261129t103630298778z-amd64` 中的配置工具，在原站点执行导入和显式更新。数据库、Redis、ClickHouse、Kafka、模型、HTTP 和任务并发均从这一入口维护。[本次部署与核验记录](../../openspec/changes/complete-socai2-investigation-chain/site-configuration-20261129.md#u3-原站点部署与最小验证)

本轮统一配置的准备机和原站点检查已通过限定独立验收，原密码、运行文件、容器、卷及 Kafka 位点保持。此次只读取已有 Case，不新增消息或模型测试。[公开验收记录](evidence/unified-site-config-20261129/README.md)列出通过项及验证边界。

| 填写标记 | 部署时怎么做 |
| --- | --- |
| **必填** | 在目标环境的配置中给出实际值。可复用现场服务，但要写明从调用容器可达的地址、身份和凭据位置。 |
| **沿用** | 配置文件已经给出可用的起始值，首次部署可以原样保留。严格 JSON/TOML 中仍须保留这些键。下文注明是模板值还是程序缺省。 |
| **按需** | 只在采用该接入方式或启用该模块时填写。 |

### 站点只维护哪一份配置

包含 `deployment/site.example.json` 的离线包使用 **`$SITE/site.json`** 作为安装后的统一配置。42 的站点目录是 `~/socai2-42-site`。文件含实际凭据，权限为 0600。新装时复制包内通用模板到私密目录，填妥后运行 `configure.py --config <已填模板> --site "$SITE"`。以后从主配置读取和修改连接、凭据引用、模型和运行参数，各模块继续读取工具生成的文件。

旧站点首次接入时，选用新包的 `MEDIA` 和本站 Python 3.11+，先运行第一行。它从实际调用文件导入现有密码、角色和配置并留下私密备份。编辑主配置后执行第二行。原站点只做格式升级时也可以直接执行第二行核对零变化。

```sh
"$SITE_PYTHON" -B "$MEDIA/deployment/configure.py" --site "$SITE" --import-existing
"$SITE_PYTHON" -B "$MEDIA/deployment/configure.py" --site "$SITE" --apply
```

按输出的变化文件重建相应服务，使进程加载新设置。显示 `Configuration is unchanged` 时可直接核查运行模块。接口调用方只取所需角色的连接参数，主配置和采用基准由站点运维保管。[导入、备份与生效步骤](../../deploy/offline/standalone/README.md#已有站点导入及更新统一配置)

### 42 全新安装时要填什么

下表适用于同一个 Compose 项目新建数据库和队列的部署。复用后端提供的依赖时，在主配置中填写从调用容器可达的地址、已有库和身份，按外部依赖用法启动应用。内置初始化命令用于本项目新建的依赖。

| 项目 | 42 的填写方式 | 生成后从哪里核对 |
| --- | --- | --- |
| **必填** · 模型 | 在 `model` 核实 43 的 `api_base`、`served_model`、`tokenizer_url`、`context_tokens` 和上游鉴权方式。 | LiteLLM 的 `gateway.env` 和执行器的 `config/investigation-policy.toml`。 |
| **必填** · PostgreSQL 和 ClickHouse | 确认 `database`、`ueba_database`、`lake_database`、`roles`。在 `connections.postgres` 填地址、端口和 TLS 选项，在 `connections.clickhouse` 填 Native 地址和端口。Compose 内置服务可沿用 `postgres:5432` 和 `clickhouse:9000`。 | `credentials.database_roles` 按角色保存密码。新装时留空的密码由工具生成。调查读、调查写和 UEBA 分别使用各自的 PG 身份。 |
| **沿用** · 内置 Redis 与 Kafka | `connections.redis` 指定地址、认证方式和两个逻辑库。模板给 Fusion 用 `/2`、dispatcher 用 `/3`。`connections.kafka` 明确配置 broker、协议、实际 Topic 名和各模块消费组。 | Redis 密码在 `credentials.redis_password`。Kafka 模板使用 `kafka:9092`，由 broker 连接 `zookeeper:2181`；启用 Kafka 认证时在 `credentials.kafka` 配置凭据。 |
| **沿用** · 任务数、端口和身份 | `max_running_tasks` 默认 1。调查 HTTP 和 4177 各绑定宿主回环的 18024 和 4177。新站点可让工具生成租户及操作人 UUID。 | `config/dispatcher.json`、`compose.env` 和 `config/context.json`。 |

Fusion 从 `SOCAI2_ANALYSIS_TASKS_CONFIG_FILE` 读取初次任务规则，从 `SOCAI2_SUBJECT_RISK_CONFIG_FILE` 读取事件风险规则。独立 Compose 挂入这两个文件。下节可用来核对主配置生成的各模块连接。[逐步新装说明](../../deploy/offline/standalone/README.md)

## 1. 先配置基础依赖

**其他模块使用 ClickHouse 时**，查询加载 `$SITE/clickhouse-access/lake_reader.env`，写入加载同目录的 `lake_writer.env`。这两份文件从统一配置派生，各自含 Native 地址、库、用户名和密码。自动生成的新密码为 `Ch` 加完整的 32 字节随机量。导入已有站点时沿用原账号和密码。[包内凭据说明](../../deploy/offline/standalone/README.md#clickhouse-密码保存和模块接入)

下表列出服务实际加载的字段和挂载位置，尖括号代表站点值。独立站点由配置工具生成这些文件和连接串，并处理用户名、密码的 URL 编码。自行编排容器时，按表提供相应私密文件和容器内路径。

| 依赖与用途 | 地址及当前连接方式 | 新环境填写位置 |
| --- | --- | --- |
| **必填 · 调查 PostgreSQL**。存告警、事件、Case、任务和 Run | 本版调查 HTTP 读、写以及 dispatcher 都用 SQLAlchemy + asyncpg，格式为 `postgresql+asyncpg://<用户>:<密码>@<PG主机>:<端口>/<数据库>`。21 手册中的 PG 入口端口为 `5432`，正式调查表在数据库 `aisoc` 的 `socai2` schema。 | HTTP 的 `runtime_environment_file` 中分别填 `DATABASE_URL`（读）和 `SOCAI2_CASE_DATABASE_URL`（写）。两者的主机、显式端口和库名须与发布 profile 的 `database_host/database_port/database` 相同。dispatcher 把写账号的完整 URL 单独存入 `database_url_file` 指定的文件。Fusion 用其私密 env 的 `DATABASE_URL`。 |
| **必填 · 调查 Redis**。供 dispatcher 排队、Fusion 去重及关联 | `redis://<ACL用户>:<密码>@<Redis主机>:<端口>/<逻辑库号>`。仅密码认证用 `redis://:<密码>@<Redis主机>:<端口>/<逻辑库号>`。常用端口 `6379`。启用 TLS 时选匹配的 `rediss://` 入口。 | Fusion 的私密 env 填 `REDIS_URL`，dispatcher 把其队列 URL 存入 `redis_url_file` 指定的文件，同时确定 `dispatch.namespace`。分别指定两者使用的逻辑库。调查 HTTP 从 PG 受理和查询任务。 |
| **Fusion 接入 Kafka 时必填**。提供输入消息 | 地址格式 `<broker>:<端口>`。21 有记录的 Fusion、UEBA 同机接法是 Docker 网络 `kafka:29092`，协议 `PLAINTEXT`。共享 SSL 入口用 `19093`。新站点选择自己的监听及认证方式。 | Fusion 传统流用 `KAFKA_BOOTSTRAP_SERVERS`、输入/输出 Topic、`KAFKA_CONSUMER_GROUP`。裸 OCSF 入湖另外在 consumer JSON 填 `bootstrap_servers/group_id/initial_offset`，在 ingress JSON 填 `topics`。安全协议用 `KAFKA_SECURITY_PROTOCOL`。TLS 私有 CA 填 `KAFKA_SSL_CAFILE`，SASL 填 `KAFKA_SASL_MECHANISM`、`KAFKA_SASL_USERNAME`、`KAFKA_SASL_PASSWORD`。生产同机明文 profile 显式设置 `AISOC_ALLOW_CLEARTEXT_KAFKA`。broker 宣告地址也须从容器可达。 |
| **入湖或补查日志时必填 · ClickHouse** | 使用 Native TCP `<CH主机>:<Native端口>`，公开模板 `9000`。`8123` 是另一个 HTTP 接口。 | 在 Fusion 写端和调查读端分别填 `CLICKHOUSE_HOST`、`CLICKHOUSE_PORT`、`CLICKHOUSE_DATABASE`、`CLICKHOUSE_USER`、`CLICKHOUSE_PASSWORD`。给写端、读端对应账号。入湖库、查询 profile 的 `database/scopes` 及来源映射要对齐。Fusion 主写端公开配置只接 Native 明文端口，TLS 接法以各客户端支持为准。 |
| **必填 · 内网生成模型及 tokenizer** | 执行器使用兼容 Chat Completions 的服务，还要访问同一模型的 `/tokenize` 计量接口。可复用现场已有推理服务。 | 先取得代理地址/凭据、实际推理服务 base URL、后端模型名、tokenizer 完整 URL 及上下文长度，分别填到第 2 节的三个调用位置。 |
| **部署 SpiritHub 平台时必填 · 平台存储** | 平台使用自己的 PostgreSQL 与 OpenSearch。父 Compose 内部示例分别为 `postgres:5432`、`http://opensearch:9200`。 | 在父项目 env 填平台 `DATABASE_URL`、`OPENSEARCH_URL`，Compose 注入 `SPIRITHUB_DATABASE_URL`、`SPIRITHUB_OPENSEARCH_URL`。若平台还要发布消息，填其 `KAFKA_BOOTSTRAP_SERVERS`。已有平台可沿用原生配置。 |

准备文件时用这些入口查格式：[调查 HTTP 运行环境 JSON](../../deploy/http-service/streaming-20261115-01/runtime-environment.example.json) · [PG 安装 profile](../../deploy/database/reader-install.example.toml) · [Fusion 入湖映射](../../deploy/aisoc21/lake-ingress-3c/ingress.example.json) · [Kafka 消费配置](../../deploy/aisoc21/lake-consumer-3d/consumer.example.json) · [调查日志查询范围](../../deploy/aisoc21/lake-query-3f/query.example.json)。各示例中的主机、库、身份和 Topic 均替换成本站值。

PG 运行凭据使用账号密码。HTTP 发布 profile 的 `postgres_sslmode` 与 dispatcher 的 `database_connect_args.ssl` 在对应模板中均为 `require`。安装/升级使用独立管理账号和 `environment.PGHOST/PGPORT/PGSSLMODE/PGPASSFILE`，密码文件 `0600`，格式 `主机:端口:库:用户:密码`。空库初始化、已有库按账本应用缺少的增量，分别按[数据库安装入口](../../deploy/database/CURRENT.md)执行。21 已记录的连接拓扑、独立 UEBA 的 `verify-full` 及其 CA 见[存储说明](deployment-datastores.md)。

## 2. 再配置调查服务和模型

| 部署组件 | 作用及连接方向 | 新环境必填 | 可以沿用 |
| --- | --- | --- | --- |
| **Fusion** | 接上游消息，按选定入口处理告警或写入数据湖。告警处理用 PG/Redis，入湖用 Kafka/ClickHouse。 | 指定 Fusion 的 env、网络、监听和已交付的输入类型。告警流核 `KAFKA_TOPIC_ALERTS_RAW`、`KAFKA_TOPIC_ALERTS_FUSED`、`AISOC_ALERT_SINK_ENABLED`。写调查表时显式用 `AISOC_ALERT_STORE_SCHEMA=socai2`（程序缺省为 `public`）。裸 OCSF 入湖核 `AISOC_LAKE_WRITER_ENABLED`、`AISOC_LAKE_INGRESS_PROFILE_FILE`、`AISOC_LAKE_CONSUMER_PROFILE_FILE` 和所引用的 storage 文件，填本站租户、来源、Topic。 | 容器启动命令示例监听 `8003`。改端口时同步 Uvicorn 命令、映射和探活。规则合同及批量参数可沿用所选 profile。 |
| **调查执行器（dispatcher）** | 一个后台进程调度告警分诊、事件诊断和 Case 调查，读 PG/Redis，调用模型与已启用的工具，结果写回 PG。 | 使用 A/I/Case 联合 profile，把 `enabled` 从示例的 `false` 改为 `true`，填 `tenant_id`、两个 URL 文件路径、`dispatch.namespace`、可写 `receipt_directory/lock_file`，挂载 `lifecycle_policy_file`、`executor_config_file` 和 `logging_profile_file`。以 `python -m app.socai2.analysis_dispatch_runtime --profile <容器内绝对路径>` 启动。同一调度范围运行一份。 | 工厂 `app.socai2.analysis_case_executor:executors` 及下表的并发/预算可沿用。该进程由后台拉取任务，无业务 HTTP 端口。 |
| **LiteLLM 模型代理** | 执行器 → LiteLLM → 内网推理服务。代理提供调查模型别名。 | 挂载 `litellm.config.yaml`，加载网关私密 env 及随包的 `litellm-offline.env`。后者用 `LITELLM_LOCAL_MODEL_COST_MAP=True` 选择镜像内置价格表。`AISOC_LLM_API_BASE` 填推理服务的 API base，`AISOC_LLM_MODEL_FAST`、`AISOC_LLM_MODEL_DEEP` 填上游模型标识，网关侧 `OPENAI_API_KEY` 填上游 key，`LITELLM_MASTER_KEY` 填客户端访问网关的 key。 | 网关模板容器端口 `4000`，宿主回环 `14000`，请求超时 `300` 秒。调查别名 `aisoc-investigation` 映射到 DEEP。 |
| **调查 HTTP** | 为平台提供告警、事件、Case 查询及显式操作，写入已受理的任务，从 PG 读回结果。 | 完整 HTTP 发布 profile 选择入口 `investigation_http.main:app`，填 `bind/port/container_port`、PG 目标、运行环境文件及配置挂载。`SOCAI2_HTTP_CONTEXT_FILE` 指向含 `tenant_id/actor_id/actor_name` 的 JSON。它们对应目标库已有身份。交付页面、记录和写操作时显式打开 `SOCAI2_PAGE_READ_ENABLED`、`SOCAI2_ANALYSIS_READ_ENABLED`、`SOCAI2_CASE_API_ENABLED`（程序缺省均为 `false`）。 | 21 手册为宿主 `18024` → 容器 `8000`。保留同版任务、分配、查询及运行记录策略。 |

**调查模型有三个地址要对好。** 执行器私密 env 的 `OPENAI_BASE_URL` 填从执行器可达的代理 API base，例如 `http://litellm:4000/v1`（同一 Docker 网络）。`OPENAI_MODEL` 填调查别名，执行器侧 `OPENAI_API_KEY` 是网关客户端 key。第二个地址是 LiteLLM 上述 `AISOC_LLM_API_BASE`。第三个地址是调查 TOML 的 `model.tokenizer.endpoint`，填推理端完整 URL `http://<计量主机>:<端口>/tokenize`。`served_model` 填后端真实模型名，当前支持 `authentication="none"`。如果租户已有启用的模型配置，`base_url/model/api_key_vault` 的有效字段会覆盖环境基线，须核最终选路。离线环境显式设置 `AISOC_AIRGAPPED`，按所用内网主机配置 `AISOC_AIRGAP_ALLOWLIST`。[网关路由](../../deploy/aisoc21/litellm.config.yaml) · [模型加载规则](offline-core-model-config-20261129.md#5-调用进程模型环境与解析优先级)

| 想调整什么 | 改哪一项 | 完整模板已填的值 |
| --- | --- | --- |
| 同时执行几个调查任务 | dispatcher JSON 的 `dispatch.max_running_tasks` | **1 个**，三类任务共用。新环境可直接保留 `1`。 |
| 多久检查一次、每次补入多少任务 | `dispatch.poll_interval_seconds`、`dispatch.replenish_limit` | `60` 秒、最多 `100` 条。 |
| 单个任务外层时限 | `dispatch.execution_timeout_seconds` | `3600` 秒。 |
| 一轮允许调用几次模型/工具 | TOML 的 `alert_basic`、`incident_diagnosis`、`case` 各自的 `max_model_calls/max_tool_calls` | 分诊 `2/3`、事件 `2/0`、Case `6/4`。 |
| 模型协议、上下文窗口 | `model.protocol/schema_profile/context_tokens` | `chat_completions`、`vllm_grammar_v1`、`65536` tokens。首次部署要确认推理端支持同一协议和窗口，并在执行器环境填 `SOCAI2_MODEL_PROTOCOL=chat_completions`、`SOCAI2_MODEL_SCHEMA_PROFILE=vllm_grammar_v1`。 |

这些数值来自[完整调度模板](../../deploy/local-investigation/analysis-aic-dispatch.example.json)和[调查策略模板](../../deploy/local-investigation/investigation-policy-case-v1.toml)。交付 `investigation_policy_file` 及其引用的告警、事件、Case 输入 JSON。`SOCAI2_INVESTIGATION_POLICY` 指向同版策略。单次输出、单 Run 总 Token、模型调用超时等其他可调项见[核心配置附录](offline-core-model-config-20261129.md)。

**同版策略文件要随进程挂载。** 登记初次任务的 Fusion 和任务读取/受理的 HTTP 都使用 `SOCAI2_ANALYSIS_TASKS_CONFIG_FILE`。HTTP 的 Case 分配与执行记录分别使用 `SOCAI2_CASE_ALLOCATION_CONFIG_FILE`、`SOCAI2_RUN_RECORDS_CONFIG_FILE`，主体风险使用 `SOCAI2_SUBJECT_RISK_CONFIG_FILE`。启用湖补查时为读取端配 `SOCAI2_LAKE_QUERY_PROFILE_FILE`，并核其租户、来源和 ClickHouse 库。文件内容可沿用同一发布版本，路径以实际容器挂载为准。[任务策略](../../deploy/local-investigation/analysis-tasks.json) · [HTTP 选择器清单](offline-http-workbench-config-20261129.md#4-http-文件选择器和全部查询保存策略字段)

### 按需部署的模块

| 何时需要 | 配置和可沿用的值 |
| --- | --- |
| **UEBA 用户与实体行为分析**。现场要独立消费行为事件并计算异常时部署。 | UEBA 私密 env 填行为库 `DATABASE_URL`、`KAFKA_BOOTSTRAP_SERVERS`、`KAFKA_INPUT_TOPIC`、`KAFKA_OUTPUT_TOPIC` 和独立 `KAFKA_CONSUMER_GROUP`。输出 Topic 对齐 Fusion `KAFKA_TOPIC_UEBA_ANOMALIES`，由 `AISOC_UEBA_FUSION_ENABLED` 选择消费。Case 的 `SOCAI2_SOURCE_UEBA_ENABLED` 另控制读取已有 PG 背景。可沿用程序缺省的 `BASELINE_WINDOW_DAYS=30`（天）和 `ANOMALY_THRESHOLD=3.0`，Compose 示例容器端口 `8004`。新库按 UEBA 自身的 Alembic 迁移准备表。交付镜像的缺省命令先运行迁移，21 的 Compose 显式使用 Uvicorn 运行已有库。[UEBA 配置](deployment-support-services.md#ueba全部14项) |
| **知识检索、身份图、外部富化**。按本次实际开放的能力供给。 | 语义知识查询用 `SOCAI2_KNOWLEDGE_PROFILE` 的 `embedding.url`、实际嵌入模型、`vector.url`、Qdrant 集合和维度。图查询用 `AISOC_IDENTITY_GRAPH_CONFIG_FILE` 指向含 `uri/username/password/database` 的私密 JSON。Fusion 调外部富化时配 `AISOC_FUSE_ENRICHMENT/ENRICHMENT_SERVICE_URL`。按已选策略明确开关，完整字段见[来源配置](offline-core-model-config-20261129.md#7-调查来源开关与查询连接)。 |
| **4177 内部查阅工作台**。运维需要看已保存的任务、Run、步骤和工件时部署。 | 配 `service` 的监听与账本目录、`upstream` 的调查 HTTP 地址及 OpenAPI 合同、`viewer` 页面配置。浏览器从 `/viewer/` 查阅，工作台经 HTTP 读回，日常无需手工导出。[工作台配置](offline-http-workbench-config-20261129.md#7-可选工作台的三份运行配置) |

调查所用的已有资产、情报和历史记录从 PostgreSQL 读取。单独的 ThreatIntel 采集、Actions 响应和旧 Agents 消费者各有自己的用途，当前告警分诊、事件诊断和 Case 调查统一交给 dispatcher。[其他支持服务](deployment-support-services.md)

仓库另有 `lake_alert_delivery`，用于把 ClickHouse 里已选中的告警导入调查库。21 的公开记录是限定批次执行，示例 `enabled=false`。它曾用于验收，模拟数据由发布者另行生成。基础部署沿已选的正常告警入口运行。只有现场明确采用从湖导入的方式，才需要为这个独立进程配 `selection/receive/connection_file` 并安排启动。[组件用途](../../deploy/aisoc21/lake-alert-delivery-4c/README.md) · [限定执行记录](../../deploy/aisoc21/README.md#11月25日发布记录)

## 3. 最后接 SpiritHub 后端和页面

本节适用于同时部署或对接 SpiritHub 的站点。42 直接进入第 4 节。

浏览器访问正式站点 → Web/Nginx 同源 `/api/v1/socai2/` → SpiritHub 平台 API → 调查 HTTP → 调查 PostgreSQL。浏览器只需正式站点地址。调查 PG、Redis 和模型凭据由服务端持有。

| 调用方 | 必填 | 可沿用 |
| --- | --- | --- |
| **SpiritHub 平台 API → 调查 HTTP** | 父项目 env 的 `SPIRITHUB_SOC_HTTP_BASE_URL` 填从 **平台容器** 可达的调查 HTTP origin，例如 `http://<调查宿主>:18024`，业务前缀由 bridge 追加。`SPIRITHUB_SOC_TENANT_ID` 与调查 context、dispatcher 一致。可信读写配置 `SPIRITHUB_SOC_HTTP_TRUSTED_READS=true`，`SPIRITHUB_SOC_HTTP_TRUSTED_ORIGIN` 与 base URL 相同。 | `SPIRITHUB_SOC_HTTP_TIMEOUT_SECONDS` 源码默认 `20` 秒。持久化受理后按回执中的 `status_url` 读进度。 |
| **平台身份映射** | 把私密 `users.json` 只读挂到 `SPIRITHUB_SOC_HTTP_CREDENTIALS_FILE` 指定的位置。数组每项含 `local_user_id/upstream_user_id/tenant_id/token`。平台进程可读，组及其他用户权限位为零。 | 父 Compose 示例容器路径 `/run/secrets/spirithub-soc/users.json`。 |
| **SpiritHub Web/Nginx → 平台 API** | 生产前端按 `VITE_API_MODE=live` 构建，配同版 Nginx upstream。`SPIRITHUB_PUBLIC_ORIGIN` 写浏览器实际看到的协议、域名和端口。正式环境同时配置 HTTPS、登录签名密钥和 Secure Cookie。 | 父 Compose 的 Web 示例 `8080:8080`，容器间 Nginx → 平台用 `api:8000`。宿主回环、容器 DNS、浏览器 Origin 各按访问方填写。 |

正式调用中，列表使用 `GET /api/v1/socai2/alerts`。显式建案使用 `POST /api/v1/socai2/cases`，返回 201 和 `allocations[]`，对已受理的首轮沿 `initial_task.status_url` 读取进度。事件诊断和 Case 后轮调查提交返回 202，最终结果按任务关联的 Run 读取。[当前业务接口合同](../integration/c173-backend-handoff-20261121.md) · [前后端交接](../../FRONTEND_BACKEND_HANDOFF.md) · [平台配置](offline-platform-config-20261129.md)

## 4. 准备离线交付物

### 构建机上一条命令出镜像包

构建机使用 Git、支持 `tarfile.data_filter` 的 Python 3.11+（本项目环境为 3.12），以及带 Buildx、支持按平台 inspect/save/load 的 Docker。首次构建需要取得基础镜像与依赖。42 使用自有调查服务配置。应用基线取配置中明确选择的 Git 提交；模板为本仓库 `HEAD`，正式打包应把 `socai2.ref` 固定为完整 SHA。以下命令只构建该提交的源码。历史现场的 4177 五步增量由相应交付包及 bundle 单独绑定，不能据本轮配置提交宣称新的工作台业务源码已部署。[打包配置及工作台文件清单](../../deploy/offline/images-socai2.toml)

```sh
python3 deploy/offline/package_images.py --config deploy/offline/images-socai2.toml --with-infrastructure
```

这条命令输出 `.local/offline-images-socai2/<批次>/`。新装配置包括 Fusion、UEBA、调查 HTTP、dispatcher、LiteLLM、4177，以及 PostgreSQL、Redis、ZooKeeper、Kafka、ClickHouse，共 11 个 `linux/amd64` 镜像。Kafka 和 ZooKeeper 沿用 Confluent Platform 7.5.0，各自固定目标架构的镜像摘要。自建基础设施时，安装目录 `deployment/` 同批交付。若现场已有基础设施，仅需应用镜像时才省略 `--with-infrastructure`。[独立 Compose](../../deploy/offline/standalone/compose.yaml) · [包内逐步新装说明](../../deploy/offline/standalone/README.md)

需要单独构建 SpiritHub 集成包时，改用 `deploy/offline/images.toml`。集成配置还读取相邻 SpiritHub 仓库的 `origin/main`，增加平台 API、Web，以及随基础设施选入的 OpenSearch、Redpanda。集成包输出在 `.local/offline-images/<批次>/`。[集成打包配置](../../deploy/offline/images.toml)

把选定批次的**整个目录**复制到离线主机。目录内含 `images.tar`、`manifest.json`、`SHA256SUMS`、验证脚本和 `litellm-offline.env`。自有服务新装包还包含 Compose、站点样例、配置和安装脚本、同版 SQL／策略及从实际调查镜像导出的 OpenAPI。校验清单覆盖全部安装文件。现场私密配置在交付目录外生成。[打包程序](../../deploy/offline/package_images.py)

在离线主机的本批目录校验并加载镜像。

```sh
sha256sum -c SHA256SUMS && docker image load -i images.tar
```

目标机有上述 Python 和 Docker 时，可直接在包目录执行 `python3 package_images.py --verify .` 完成校验、加载和镜像自检。脚本以 `--pull never --network none` 检查应用入口、Nginx 配置和基础服务可执行程序。第 5 节的测试使用现场连接，检验业务能否实际跑通。

42 在交付目录内按 `deployment/README.md` 操作。选择已有 Python 3.11+ 与本站参数，`configure.py` 将本批镜像标签写进私密 `compose.env`。`dc config --quiet` 通过后，先启动五项基础设施，`initialize.py` 在空库上执行正式迁移并保存读回；再从同一 Compose 启动六个服务，用调查 HTTP 和 4177 验收。42 的 Docker 26 使用上面的普通 `docker image load -i images.tar`。各次启动均使用 `--pull never --no-build`。[现场参数样例](../../deploy/offline/standalone/site-42.example.json) · [新装与验收步骤](../../deploy/offline/standalone/README.md)

在最终 Compose 的 `command` 给需要站点参数的镜像传参。调查 HTTP 运行 `python -m uvicorn investigation_http.main:app --host 0.0.0.0 --port <容器端口> --workers 1`。dispatcher 运行第 2 节的命令并传入绝对 profile 路径。4177 镜像已设 `python -m investigation_test` 入口，传 `serve --config <service.json> --upstream-config <upstream.json> --viewer-config <viewer.json>`。LiteLLM 使用[网关 Compose](../../deploy/aisoc21/compose.gateway.yml)的配置挂载和启动参数。

### 随镜像交给现场的文件

1. **站点配置和安装材料**。自有服务介质带有 Compose、LiteLLM 路由、调查策略、PG 安装器与增量 SQL、ClickHouse DDL。新装调查 PostgreSQL 16 使用 UTF-8 专用空库和独立角色，以同版安装器完成 `initialize-current`、Fusion 支撑和 `verify`。集成 SpiritHub 的站点另备平台 Compose、Nginx、平台原生迁移及签名规则包。[数据库安装入口](../../deploy/database/CURRENT.md#新独立空库) · [部署手册](investigation-manual-deployment-21-20261127.md#12-完整-main-版本发布2026-11-28)
2. **凭据与模型**。连接、密码、CA、租户和挂载目录按第 1 至 3 节在现场填写。复用内网推理端时取得正式地址及模型/tokenizer 合同。自建推理端时另备适配硬件的推理镜像、权重、tokenizer 和 chat template。启用语义知识时另备嵌入模型和匹配的集合。

各模块的完整配置见[Fusion 与存储](offline-fusion-datastore-config-20261129.md) · [调查核心与模型](offline-core-model-config-20261129.md) · [HTTP 与工作台](offline-http-workbench-config-20261129.md) · [平台](offline-platform-config-20261129.md)。

<a id="8-填完后的最小核对"></a>

## 5. 每个模块怎么做最小测试

先在实际调用方所在网络测试连接，再用同一个新测试批次验证处理和读回。业务记录、模型正文、密码和带凭据的命令输出保存在现场。

| 模块／执行位置 | 做一次什么 | 看到什么算通过 |
| --- | --- | --- |
| PG、Redis、ClickHouse／各自调用容器所在网络 | 分别用应用账号和相同连接配置执行 PG 的 `SELECT current_database(), current_user`、Redis 的 `PING`、ClickHouse Native 的 `SELECT currentDatabase(), currentUser()`。 | 连接到选定数据库、返回预期角色。选定 Redis 逻辑库返回 `PONG`。后续业务保存和读取再验证读写接线。 |
| Kafka 和 Fusion／发布者、Fusion | 从发布者读取目标 Topic 元数据，用该入口支持的格式发送一条独立测试消息，记录 ACK 的 partition/offset。在 Fusion 查 `GET /readyz`，按该消息 UID 核下游。 | 消费组处理该条消息。裸 OCSF 入湖看 ClickHouse 同 UID 的记录。接入调查告警流则看 PG 告警及初次任务。每次按选定入口核对相应输出。 |
| 推理端、LiteLLM、tokenizer／执行器网络 | 网关查 `GET /health/liveliness`。用网关客户端 key、实际调查别名向 `POST /v1/chat/completions` 发一条无业务数据的短请求。向配置的 `/tokenize` 提交同模型的一条短消息。 | 代理转发成功且返回模型正文。计量端返回非负整数 `count`，`max_model_len` 与策略窗口相同。 |
| 调查 HTTP／4177 或其他已配置的调用方网络 | 查调查 HTTP 的 `GET /readyz`、`GET /api/v1/socai2/alerts`。 | 就绪为 200，告警列表按合同返回。新库允许空页，有测试告警时能按该 ID 读详情。 |
| dispatcher／调查 HTTP 和执行器 | 从同批已有告警的初次任务读状态。若验 Case，用正常产品入口对本批已保存主体显式建一个 Case。沿 `allocations[].initial_task.status_url` 查已受理的首轮。 | 同一任务被执行、写回终态。已完成的调查能按关联 Run 读到步骤和结果。受理、执行失败、结果待复核分别记载。结果未知时先查原任务。 |
| SpiritHub API 和 Web／仅集成平台时 | 查看平台 `/health/ready`。在普通登录浏览器中打开同一条告警详情。 | 同源请求经 bridge 成功。页面主体 ID 及已保存分诊与调查 HTTP 读回一致。 |
| Fusion 入湖及 UEBA／共享行为 Topic | 查 `/readyz` 和 `/health`。按包内第 4 节运行 `behavior_smoke.py`。带 `ocsf_event` 的规范化信封提供同一事件 UUID、租户、实体和时间，测试工具先用两端程序校验。 | Kafka 回执包含分区与位点，ClickHouse 按同一事件 UUID 查到一条记录，UEBA 按本批唯一用户查到基线。只有达到异常判定条件才预期输出异常。 |
| 知识、图、外部富化／各已启用的客户端 | 知识用短中性文本调一次配置的嵌入端并读目标集合。图用所选账号执行 `RETURN 1`。富化经现有查询接口查一个已知测试对象。 | 向量维度与集合匹配。图返回 1。富化按合同返回测试对象的结果。各项只勾实际启用且通过的一项。 |
| 4177／启用时 | 打开 `/viewer/`，刷新后从同一主体点入任务和 Run。 | 任务 ID、Run、步骤或错误与上游读取一致。[日常查阅方法](../../deploy/investigation-test/README.md#日常查看告警与执行信息) |

### 模拟数据走完整流程时看什么

若现场安排一次业务联验，使用独立批次和 `lyc` 开头的后台 source/connector，依次核输入 ACK、所选入口的落库结果、告警分诊、关联事件诊断及一个显式创建的 Case。只有目标环境采用了从湖导入的接入方式，才把该进程及其接收回执加入此测试。记录主体/任务/Run 的对应关系，普通页面和 4177 复用同一批结果。裸 OCSF 样本生成、投递和按来源批次清理仍由部署规划另行交付；本包的共享行为冒烟入口不替代这组待完成工具。
