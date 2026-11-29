# socai2 单机离线配置与新装

本套介质运行 Fusion、UEBA、调查 HTTP、dispatcher、LiteLLM 和 4177。PostgreSQL、Redis、ClickHouse、Kafka、ZooKeeper 均在同一独立 Compose 项目中使用新卷。站点对外仅发布配置的调查 HTTP 和 4177 端口，样例绑定宿主回环。推理和 tokenizer 由已选内网端点提供。

## 1. 校验并配置站点

在完整交付目录中操作。42 有 Docker 26 和 Compose 2.27，应使用下列兼容入口。`SITE_PYTHON` 指向已有的 Python 3.11+，42 默认的 `python3` 是 3.8。另需 OpenSSL。构建机从本仓库运行以下命令，按 `images-socai2.toml` 选定的提交构建应用；发布时应把 `socai2.ref` 固定为所选完整提交。构建清单记录各镜像的实际源码版本。

```sh
python3 deploy/offline/package_images.py --config deploy/offline/images-socai2.toml --with-infrastructure
```

```sh
sha256sum -c SHA256SUMS && docker image load -i images.tar
export MEDIA="$PWD"
export SITE="$HOME/socai2-42-site"
export SITE_PYTHON=/absolute/path/to/python3.12
cp "$MEDIA/deployment/site.example.json" "$HOME/socai2-42-config.json"
```

先核对站点 JSON 的 `project`、数据库名、角色名、绑定地址和端口。选择新项目和未占用端口。模型的 `api_base`、`served_model`、`tokenizer_url`、`context_tokens` 必须按现场填写，通用模板中的 `.invalid` 地址不指向真实服务。`connections` 明确填写 PG、Redis、ClickHouse、Kafka、模型网关及 HTTP/4177 连接；模板选用本 Compose 的依赖。新站点的 `credentials` 中数据库、Redis、网关和应用密钥为 `null` 时首次生成，已提供的非空值保留；上游密钥 `upstream_api_key: null` 明确表示免鉴权，启用鉴权时填写实际受控密钥。不要将填写后的私密文件提交 Git。新库的 tenant 和 actor 可明确给出 UUID，保留 `null` 时为此次新库生成并保存。`max_running_tasks` 默认 1，Kafka 使用配置的精确 Topic 名。旧的 `site-42.example.json` 及其 `upstream_key_file` 仍可作首次生成入口，生成后同样转为统一主配置。

### 必须配置的项目

“必须”表示运行前必须有正确值，不要求把内置 Compose 的每个默认值重新填写。已有站点先导入，不使用新装模板覆盖原配置。

| 类别 | 统一配置字段 | 填写要求 |
| --- | --- | --- |
| 模型与计量 | `model.api_base`、`served_model`、`tokenizer_url`、`context_tokens`；`connections.llm_gateway` | 必须换成实际模型服务、模型名和同模型 tokenizer。上下文长度按服务实际能力填写；网关地址、别名、协议和 Schema profile 须与所选路由一致。 |
| 数据存储 | `connections.postgres`、`redis`、`clickhouse`；`database`、`ueba_database`、`lake_database`、`roles` | 确认地址、端口、库、角色及 TLS；Redis 还须区分 Fusion 与 dispatcher 的逻辑库。内置服务可沿用模板地址；复用外部依赖必须填写实际连接。ClickHouse 使用 Native 端口。 |
| 消息接入 | `connections.kafka.transport`、`topics`、`groups` | broker、协议、精确 Topic 和消费组必须与发布者和消费者一致；使用 TLS/SASL 时再提供对应证书和认证。 |
| 服务入口 | `bind_address`、`http_port`、`workbench_port`；`connections.investigation_http`、`workbench` | 确认监听范围、可用端口和从工作台容器可达的调查 HTTP 地址。模板宿主端口为 18024、4177；端口变化需重新创建对应容器。 |
| 身份与凭据 | `tenant_id`、`actor_id`、`source_namespace`、`dispatch_namespace`、`credentials` | 已有环境沿用原租户、身份和密码。新库可生成 UUID；新装留空的数据库、Redis、网关及应用密钥可生成。上游 API key 留空只表示免鉴权，不能用于需要认证的上游。 |
| 并发与预算 | `max_running_tasks`；`runtime["config/dispatcher.json"]`、`runtime["config/investigation-policy.toml"]` | 必须保留完整策略；首次可沿用并发 1 及随包预算、时限。按实际资源调整任务数、调用次数、输入/输出 Token、单 Run 总预算和超时，不用增大预算掩盖模型实际窗口限制。 |

接 SpiritHub 时，另在父项目配置 `SPIRITHUB_SOC_HTTP_BASE_URL`、`SPIRITHUB_SOC_TENANT_ID`、可信 Origin/读写设置、用户映射文件及 `SPIRITHUB_PUBLIC_ORIGIN`，与本站调查身份和入口对齐。知识向量、图和外部富化只在启用时配置，不是本套基础链的统一必填项。

```sh
"$SITE_PYTHON" -B "$MEDIA/deployment/configure.py" --config "$HOME/socai2-42-config.json" --site "$SITE"
dc() { docker compose --env-file "$SITE/compose.env" -f "$MEDIA/deployment/compose.yaml" "$@"; }
dc config --quiet && dc config --services
```

配置工具只在新的 `SITE` 生成本套数据库凭据、网关 key、PG 服务端证书、各服务 env、引用的 profile 和私密状态目录。此后只维护 `$SITE/site.json`，原填写模板不再作为更新入口。主配置中的 `runtime` 保留各模块其余开关、预算、时限、镜像及 UID/GID；只有新装会从本版模板取得初值，更新不重套模板。保留整个私密站点目录用于启动与读回。初始化前核项目名下没有既有容器和数据卷。`dc config --quiet` 验语法与变量，`dc config --images` 列出的 11 个标签均须在随包清单中。交付包的 `source/` 和工作台 `openapi.json` 对应本版安装与查询合同。

### ClickHouse 密码保存和模块接入

新站点未提供密码时，为管理员、读账号、写账号各生成一个独立密码，格式为固定的 `Ch` 加 32 个随机字节的完整 Base64url 编码（43 个字符）。账号名在 `$SITE/site.json` 的 `roles` 中，密码在 `credentials.database_roles` 中；`db-credentials.json` 为派生文件，不再手工维护。首次生成后沿用原值，主配置和派生文件随站点一起私密备份。

| 用途 | 模块使用的站点文件 |
| --- | --- |
| 日志查询 | `$SITE/clickhouse-access/lake_reader.env` |
| 写入日志及读回 | `$SITE/clickhouse-access/lake_writer.env` |
| 数据库管理 | 账号和密码分别取 `site.json` 的 `roles.lake_admin` 与 `credentials.database_roles.lake_admin`，ClickHouse 本身读取派生的 `$SITE/clickhouse.env`。 |

应用文件各含 `CLICKHOUSE_HOST`、`CLICKHOUSE_PORT`、`CLICKHOUSE_DATABASE`、`CLICKHOUSE_USER`、`CLICKHOUSE_PASSWORD`，可由同一 Docker 网络内的模块通过 Compose `env_file` 加载。默认地址为 `clickhouse:9000`（Native TCP）。其他网络的调用方需使用其可达的内网地址。私密目录权限为 0700、凭据文件为 0600，按用途向模块提供相应角色文件。

### 已有站点导入及更新统一配置

未导入的旧站点先执行导入。已有 `socai2.site.v1` 主配置且存在 `receipts/applied-site.json` 的站点可直接进入更新；早期 U1 缺少此基准的站点，应在编辑前重新执行一次导入。修改主配置后显式执行 `--apply`；仅编辑 JSON 不会自动改变服务配置。更新使用当前站点原镜像、证书和运行参数，不调用新装流程；`project` 与已有密码在本入口中不能更换。迁移到新项目使用新站点流程，密码轮换需另行同步实际依赖，不能只改文件。

```sh
"$SITE_PYTHON" -B "$MEDIA/deployment/configure.py" --site "$SITE" --import-existing
# 编辑 "$SITE/site.json" 后，生成相应模块的配置文件：
"$SITE_PYTHON" -B "$MEDIA/deployment/configure.py" --site "$SITE" --apply
```

导入读取本站已保存的 env、密钥、dispatcher、模型策略和工作台配置，核对调用方一致后更新 `$SITE/site.json`，同时收纳 `runtime` 并独立保存 `receipts/applied-site.json` 基准。首次导入在 `$SITE/receipts/site-before-unified-config.json` 保留原主配置，这些私密文件均为 0600。仅导入不改服务文件。每次更新均从主配置派生，并与最近成功版本核对。早期 U1 的首次补齐要求未编辑的主配置与现有调用文件仍一致；若已经编辑或文件漂移，应先核明并恢复原一致配置，不能把漂移直接当成更新基准。

| 主配置位置 | 保存内容 |
| --- | --- |
| `database`、`ueba_database`、`lake_database`、`roles` | 原数据库和各角色名称，保持安装器及角色导出入口可读 |
| `connections.postgres` | 各调用方一致的主机、端口、URL/TLS 选项和已配置的证书环境项；`sslmode_environment` 保留哪些模块原本显式配置 `PGSSLMODE`，不把其值重复放入 runtime |
| `connections.redis` | 连接、用户名、URL 选项和 Fusion／dispatcher 各自的逻辑库 |
| `connections.clickhouse` | Native 主机与端口；库名和角色沿用主配置已有字段 |
| `connections.kafka` | 两消费者共同的传输配置、精确 Topic 名和分别保存的消费组；不再依赖 `topic_prefix` 推导 |
| `model`、`connections.llm_gateway` | 模型上游、tokenizer、上下文和实际网关调用配置、请求时限 |
| `connections.investigation_http`、`connections.workbench` | 4177 已保存的上游 HTTP 地址与工作台内部监听；对外端口仍在主配置原字段 |
| `max_running_tasks`、`dispatch_namespace` | 与现有 dispatcher profile 核对一致的并发和命名空间 |
| `credentials` | 原 PG/ClickHouse 角色密码、Redis 密码、Kafka 认证、网关和上游密钥、应用签名密钥 |
| `runtime` | 各 env/JSON/TOML 中其余参数。env 的值保持字符串，JSON/TOML 保持原类型；不能重复放入上表已经负责的共用字段 |

上游密钥取已保存的 `gateway.env`，导入时不重新打开原机器的 `upstream_key_file`。主配置含完整凭据，按私密站点文件保存，不提交 Git，也不整份挂给业务模块。模块仍使用各自派生文件。模型 budgets/时限在 `runtime["config/investigation-policy.toml"]`、调度细节在 `runtime["config/dispatcher.json"]`；共用 context、tokenizer 和 `max_running_tasks` 仍在上表位置维护一次。

导入支持本工具原单引号 env 及本版双引号编码，按 Docker Compose 的实际语义读回。新写入使用双引号转义和字面 `$$`，保留密码中的引号、反斜杠和美元符；旧单引号中的反斜杠不擅自合并。控制字符及不属于本工具编码的双引号转义在写入或导入时拒绝，不能通过改写密码来迁就解析器。PG URL 只接受既有 `sslmode` 参数，dispatcher 连接参数只接受既有的 `ssl`、`timeout`、`server_settings`，其中会话设置限字符串类型的 `statement_timeout`、`lock_timeout`，不猜测额外目标/身份覆盖的优先级。也会核对 HTTP 库名、实际引用的身份/模型/湖配置路径和湖的租户范围、`compose.env` 的 `SITE_DIR` 以及工作台容器监听目标。缺字段或存在冲突时，在写入主配置和备份前停止，只报告字段类别，不输出值。先查明对应来源，不能重新生成密码来消除冲突。重复导入一致的站点不改变内容；如果已修改新版主配置，而服务文件仍为旧值，导入会拒绝覆盖这些修改。

更新先在临时目录生成并解析所有候选文件，核对调用方一致后才替换有变化的文件。未变化的文件保留原字节，原证书、OpenAPI 和业务数据不改。改变的文件及上次采用的主配置保存到 `receipts/configuration-update-*`，其中 `applied-site-before.json` 是恢复旧配置时使用的主配置；本次已编辑的 `site.json` 也独立留存。写入失败即停止，保留备份和错误，不自动重试。派生文件若被另行手改、主配置重复定义共用字段或更换密码，则在写入前拒绝，先查清差异。重复执行无变化时不写文件。

`--apply` 不重启服务。由部署规划检查变更文件名并安排重新创建相应服务：HTTP、dispatcher、Fusion、UEBA、LiteLLM、workbench 分别读取自己的 env/profile；改共用 PG/模型配置可能同时影响多个服务。端口修改需重新创建对应容器。外部依赖由其负责人先准备正确的库、角色、Topic、网络和证书，再按实际选择用 `dc up --no-deps ...` 启动应用；不要运行下面针对 Compose 自有依赖的新装初始化。初始化入口会先核最近已生成配置与实际派生文件，拒绝未应用的编辑、文件漂移或外部目标；实际 Compose 调用使用已核站点的目录、项目和镜像变量，避免被父进程同名环境变量覆盖。单独工作台镜像升级同样拒绝夹带尚未应用的配置编辑。TLS 证书按主配置路径放在保留的 `SITE/config` 中，Fusion、UEBA、HTTP 和 dispatcher 挂载该目录。

10 项本地直接检查覆盖受控临时站点的新装、更新、原密钥/未改参数保持、重复执行和直接冲突拒绝；其中实际 `docker compose config` 与 Redis 启动段只用于文件解析。随后 U3 已由规划会话在原站点完成导入、无变更更新、模块加载及依赖连接核对，统筹限定独立验收通过。原密码、配置、容器、卷和 Kafka 位点保持；本次没有重跑业务、投递消息或调用模型。代码交付复用这些记录，不重复测试。

## 2. 空库和消息队列

```sh
dc up -d --no-build --pull never --wait --wait-timeout 240 postgres redis zookeeper kafka clickhouse
"$SITE_PYTHON" -B "$MEDIA/deployment/initialize.py" --site "$SITE"
```

安装器在本项目 PG 容器内用已有 `psql` 创建专用 UTF-8 调查空库、UEBA 空库和应用角色，执行正式 `initialize-current`、身份及授权、`fusion-support`、`verify`。应用通过 TLS 与密码连接 PG。随后创建并读取四个 Kafka Topic，按选定保留策略生成湖表、应用 005 并核对 62 列。每步原始输出仅保存在 `SITE/receipts`，全部通过后才写入 `initialized.json`。新装中断时先读对应阶段的 `.err` 和 `.out`，保留卷、原任务及现场状态。

新装还校验 `public.aisoc_dead_letters.topic_partition`（可空 integer）和 `kafka_offset`（可空 bigint），以及 Fusion 写入身份对两列的 INSERT 权限。旧记录保留原坐标和空值。

## 3. 启动调查服务

```sh
test -f "$SITE/receipts/initialized.json" && dc up -d --no-build --pull never --wait --wait-timeout 240 litellm investigation-http ueba fusion dispatcher workbench
dc ps --all
```

UEBA 使用自己的迁移凭据运行 Alembic 后开始消费。检查 Fusion、UEBA、调查 HTTP 的 `/readyz`，LiteLLM 的 `/health/liveliness`，并从执行器所在网络查实际 `/tokenize` 和网关的一条短 Chat Completions 请求。默认调查端口 `18024`，工作台 `4177/viewer/`。用调查 HTTP 的 `/api/v1/socai2/alerts` 验新库可查询；dispatcher 的进程状态和运行记录分别核对。

## 4. 一批告警到 Case

两个消费组分到分区后，下面的命令生成一个独立行为事件，先用两个实际镜像校验格式，再发送一次。它按事件 UUID 读 Fusion 的 ClickHouse 行，按本次唯一用户读 UEBA 的基线。每次新测试用新的回执目录。已有发送标记、ACK 或结果未知的批次沿原回执观察。

```sh
"$SITE_PYTHON" -B "$MEDIA/deployment/behavior_smoke.py" --site "$SITE" --receipts "$SITE/receipts/shared-behavior-01"
```

使用独立批次、本站 `site.json` 的租户、`lyc` 开头的测试来源及 `topics.json` 的 `alerts.raw` Topic。向 Fusion 投入符合其 `RawAlert` 合同的中性合成告警，保存 Kafka ACK 和来源标识。读回同一告警、关联事件、各自初次任务和 Run。分诊和事件诊断有已保存的业务输出后，按同版 `openapi.json` 调用调查 HTTP 的 `POST /api/v1/socai2/cases`，使用这批已保存主体，一次显式建案。沿 `allocations[].initial_task.status_url` 核首轮终态，在调查 HTTP 与 4177 查同一 Case 的 Run、步骤和结果。执行失败、模型质量待复核、状态未知须按原结果分别登记。遇故障即停，现场保存原因及阶段，避免重复投递或建案。

## 5. 42 已有站点保留原告警续验

将新介质传到独立目录，按第 1 节校验全部文件并加载镜像。可用 rsync 以旧归档的副本为传输基础。取新目录为 `MEDIA`，原介质为 `OLD_MEDIA`，原站点为 `SITE`，沿用站点原有 Python。先核现场 Compose 项目及原 11 个运行镜像；升级程序要求除 4177 外的十个镜像配置摘要与原包一致。以下命令分别导出已有账号、补齐拒收表两列、保存原 Compose 配置回执并切换 4177 的镜像标签。原卷、应用连接配置及 Kafka 使用原站点。

```sh
"$SITE_PYTHON" -B "$MEDIA/deployment/configure.py" --site "$SITE" --export-clickhouse-access
"$SITE_PYTHON" -B "$MEDIA/deployment/initialize.py" --site "$SITE" --fusion-dlq-only
"$SITE_PYTHON" -B "$MEDIA/deployment/configure.py" --site "$SITE" --upgrade-workbench-from "$OLD_MEDIA"
dc() { docker compose --env-file "$SITE/compose.env" -f "$MEDIA/deployment/compose.yaml" "$@"; }
dc up -d --no-deps --no-build --pull never --wait --wait-timeout 120 workbench
```

用站点 4177 的 `/viewer/assets/` 分别读取 `viewer.js`、`viewer_state.mjs`、`execution_flow.mjs` 和 `artifact_content.mjs`，对照新清单 `images.workbench.runtime_files` 的对应 SHA-256。已有告警、事件或 Case 产生 Run 时，按其任务/尝试打开步骤，从模型节点和完整工件目录分别读取已有正文及错误回执。

1. 核原行为、告警的 ACK 及冻结输入。对每个已收坐标单独读取 Kafka 原记录校对，并核调查库是否已有该告警；新建案前先查同一业务批次的原回执。
2. 对已中断的 Fusion，仅停止该服务并核其原消费组已退出。分别核原两条消息所在分区的已提交位点、最早和末尾位点。已有有效提交点就沿用。首次启动若从未提交，程序会从末尾读取；仅当原 ACK 正是该分区唯一待处理首条时，为其中这一个缺位点的分区设置到 ACK 本身。用 `kafka-consumer-groups --describe` 复核，再启动 Fusion。该操作按 Topic、分区和消费组限定，保留 UEBA 自己的位点。
3. 用 `dc start fusion` 恢复原容器，核 `/readyz` 和消费组。按原行为 ACK 的坐标读取拒收表，按原告警 ID 读取告警、关联事件和首轮任务。一旦发现新错误，记录并停在该步。对成功产生调查记录的批次，沿用第 4 节执行 Case 及 HTTP／4177 读回。
