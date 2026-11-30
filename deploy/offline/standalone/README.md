# socai2 单机离线配置与新装

本套介质运行 Fusion、UEBA、调查 HTTP、dispatcher、LiteLLM 和 4177。内置 PostgreSQL、Redis、ClickHouse、Kafka、ZooKeeper 使用同一 Compose 项目的独立卷。站点对外发布调查 HTTP 和 4177 的配置端口，样例绑定宿主回环。推理和 tokenizer 由选定的内网端点提供。

**先核手中介质的版本。** `20261129t134730944847z-amd64`（U4，`51963fa4`）的新装 PostgreSQL 仍自动生成服务端证书、使用 TLS。本稿的账号密码直连默认值属于后续 U5 新装改动。现场以所选介质的 `manifest.json`、`deployment/compose.yaml` 和 `deployment/site.example.json` 为准。

### 必须配置的项目

**新站点**先在私密目录填写 `deployment/site.example.json` 的副本，配置工具一次生成 `$SITE/site.json` 和各模块文件。**已有站点**使用自己的 `site.json`，首次纳入管理才执行 `--import-existing`。下表先列提供服务的一端，再列使用方。存储、Kafka 和推理服务可同时准备。探测从实际调用方所在网络发起。

| 填写顺序 | 必填、可沿用或按需配置 | 在哪一步检验，什么结果算通过 |
| --- | --- | --- |
| 1. 站点身份与网络 | 核对 `project`、`bind_address`、宿主端口、`tenant_id`、`actor_id`、`source_namespace` 和 `dispatch_namespace`。新库可生成 UUID，原站点沿用其身份。 | 生成后用 `dc config --quiet` 验 Compose。核 `compose.env` 的项目和端口、`config/context.json` 与 `config/dispatcher.json` 的租户。 |
| 2. PostgreSQL → HTTP、dispatcher、Fusion、UEBA | `connections.postgres` 填主机、端口、连接方式，`database` 和 `ueba_database` 指定库，`roles` 指定用户，密码在 `credentials.database_roles`。内置可沿用 `postgres:5432`。新装留空的密码首次生成，已有站点复用原密码。 | 先用 `pg_isready` 查服务。使用已就绪的读、写和 UEBA 账号各查 `SELECT current_database(), current_user`，核库名和身份。新库在第 4 步后验应用账号。 |
| 2. Redis → Fusion、dispatcher | `connections.redis` 填 scheme、主机、端口、ACL 用户（如有）和各自的逻辑库，密码在 `credentials.redis_password`。内置可沿用 `redis:6379`、Fusion 库 2 和 dispatcher 库 3。 | 带各自的连接参数在两个逻辑库分别执行 `PING`，均需返回 `PONG`。 |
| 2. ClickHouse → Fusion 写湖、调查侧查询 | `connections.clickhouse` 填 Native 主机和端口，另填 `lake_database`、湖读写角色及 `credentials.database_roles` 中的对应密码。内置可沿用 `clickhouse:9000`。 | 管理连接先查 `SELECT 1`。应用账号就绪后，分别用 `clickhouse-access/lake_reader.env` 和 `lake_writer.env` 查 `SELECT currentDatabase(), currentUser()`，两次均要匹配。 |
| 3. ZooKeeper → Kafka → Fusion、UEBA | 内置 broker 使用 `zookeeper:2181`。`connections.kafka.transport` 填消费者可达的 broker 及协议，`topics` 填四个实际 Topic，`groups.fusion` 和 `groups.ueba` 分别指定消费组。开启认证时填 `credentials.kafka`。 | 内置先核 ZooKeeper，再读 broker 元数据。外部 Kafka 从 broker 开始探测。新装在初始化后 `--describe` 四个 Topic。已有站点在启动消费者前再核原组的各分区位点。 |
| 4. 数据库对象和授权 | 新装按上述角色建调查库、UEBA 库、湖表和 Topic。复用依赖时由后端按本版建表并给对应应用角色授权。 | 新装看 `receipts/initialized.json`。复用时核调查 schema、拒收表的 `topic_partition/kafka_offset` 和写入授权、湖表及 Topic。UEBA 的 Alembic 迁移在 UEBA 启动时完成。 |
| 5. 推理服务与 LiteLLM | **现场必填** `model.api_base` 和真实 `model.served_model`，上游要求鉴权时填 `credentials.upstream_api_key`。网关读取 `$SITE/gateway.env`。别名在 `$MEDIA/deployment/source/deploy/aisoc21/litellm.config.yaml` 的 `model_list` 中登记。随包五个别名共用一个上游，FAST 和 DEEP 都指向所填模型。不同上游需由网关方提供对应路由。 | 在网关网络确认上游 `/v1/models` 有真实模型名。启动 LiteLLM 后，使用网关客户端 key 从调查侧读 `/v1/models`，清单含准备交给调查的别名。 |
| 6. 调查模型和 Token 计量 | `connections.llm_gateway.OPENAI_BASE_URL` 填网关地址，`OPENAI_MODEL` 填第 5 步的别名（默认 `aisoc-investigation`）。`model.tokenizer_url` 和 `context_tokens` **按该别名的实际后端填**。 | 核 `dispatcher.env` 的模型名与调查策略 `model.alias` 一致。从执行器网络直接用真实模型名调 `/tokenize`，返回有效计数和相同窗口。具体命令见下文。 |
| 7. 接入、调查与调度 | UEBA 使用本身的 PG 和 Kafka。Fusion 使用调查 PG 写角色、Redis、Kafka 和湖写角色。调查 HTTP 使用调查库读写角色和本站租户。dispatcher 使用调查库写角色、自己的 Redis 库及第 6 步的模型设置。`max_running_tasks` 可沿用 1，预算、时限可沿用同版策略。 | 对照生成的 `ueba.env`、`fusion.env`、`http.env`、`dispatcher.env` 及 `config/dispatcher.json`。启动后分别核三项 `/readyz`、HTTP 告警列表及 dispatcher 进程。已有任务可按 ID 读 Run。 |
| 8. HTTP 调用方 | 调查 HTTP 可用后，给 4177 配 `connections.investigation_http.base_url`、`connections.workbench` 和 `workbench_port`。接 SpiritHub 时，再给平台配置其容器可达的 HTTP Origin、租户与用户绑定。 | 从调用方读调查告警列表。4177 的 `/viewer/` 可访问。有数据时用同一 ID 核对页面和原生 HTTP。 |

启用知识、身份图或外部富化时，先准备来源，再打开使用方的开关。知识检索核对一份已知文档的向量命中与 PG 分块，Neo4j 用同租户的已知身份核关系，外部富化服务按其查询合同核一个已知对象。[知识库与向量检索](#知识库与向量检索) · [Neo4j 图数据库](#neo4j-图数据库) · [接入已有 SpiritHub](#接入已有-spirithub)

手动部署先核所持介质，再按当前站点选择探测或新装。应用逐项启动，首次失败时保留现场并记录原因。[已有依赖的探测命令](#保留基础服务时的启动前探测) · [各服务的部署顺序与通过条件](#各服务的部署顺序与通过条件)

### 一键部署或按服务执行

**当前交付状态。** U4 可以按第 1 至第 3 节逐服务安装，配置与空库初始化需要宿主 Python 3.11+。下列两个入口是 U7 的部署约定，目前还不能运行。准备机访问官方镜像源时代理返回 HTTP 503，已找到 Linux amd64 Python 缓存，尚缺可核验的 Docker CLI/Compose 安装工具来源。无宿主 Python 的完整安装还未实跑。

在全新站点使用本套内置数据库时，先在 Linux 宿主选用可访问本机 Docker daemon 的账号，确认本机 Docker/Compose 可用。介质、站点和输入文件使用**绝对路径**，因为安装工具和服务容器要读取同一目录。站点目录由安装器创建，输入文件放在介质和站点目录外。用文本编辑器按下节填写。

```sh
export MEDIA=/srv/socai2/media
export SITE=/srv/socai2/site
export INPUT=/srv/socai2/site-input.json
umask 077
test ! -e "$INPUT" && cp "$MEDIA/deployment/site.example.json" "$INPUT"
vi "$INPUT"
```

**一键新装**运行全部阶段，首个失败会中止。

```sh
sh "$MEDIA/deployment/deploy.sh" --site "$SITE" --config "$INPUT"
```

**分步新装**一次运行一个阶段，每次核对通过再继续。以下命令列出全部阶段，然后仅运行介质校验。

```sh
sh "$MEDIA/deployment/step.sh" --list
stage() { sh "$MEDIA/deployment/step.sh" "$1" --site "$SITE" --config "$INPUT"; }
stage media-check
```

介质校验通过后分别执行 `stage media-import` 和 `stage site-config`。再按下表每一行的阶段名执行，例如 `stage postgres`、`stage redis`。某个阶段返回非零就停下，记录输出中指明的失败步骤。查看服务状态和错误的方法在表后。

按 U7 设计，独立安装工具会提供 Python、Docker CLI 和 Compose。工具将按现场操作账号的 UID/GID 访问本机 Docker socket。准备机制作介质时使用 Python，现场宿主执行 shell 入口。

### 先确认现有依赖

- **后端已提供数据库或队列**。先向后端取得调用容器可达的地址、端口、库名和应用账号，从同一网络确认服务已启动、能用该账号连接，再填写站点配置。PostgreSQL 先查就绪，再登录目标库执行只读查询。Redis 用选定逻辑库和账号执行 `PING`，应返回 `PONG`。ClickHouse 用 Native 端口和应用账号执行 `SELECT 1`。Kafka 读取 broker 元数据和所需 Topic。连接失败时记录服务、失败步骤和错误，暂停依赖该服务的操作。复用现成库时，由后端按同版 schema 准备库和权限，跳过本套空库初始化。
- **本套 Compose 新建空库**。先选新项目名和可用端口，使用模板中的容器服务名填写配置。生成站点后按第 2 节启动五项依赖，确认全部健康，再初始化库和 Topic。

例如，接后端已有 PostgreSQL 时，可在有 PostgreSQL 客户端的应用同网终端执行下列命令。先按后端交付设置 `PGHOST`、`PGPORT`、`PGDATABASE`、`PGUSER` 和相应连接模式，`PGPASSFILE` 指向权限为 0600 的密码文件。

```sh
pg_isready -h "${PGHOST:?}" -p "${PGPORT:?}" -d "${PGDATABASE:?}" -U "${PGUSER:?}" -t 5 &&
  PGCONNECT_TIMEOUT=5 psql -X -w -h "$PGHOST" -p "$PGPORT" -d "$PGDATABASE" -U "$PGUSER" -Atqc 'SELECT 1'
```

`accepting connections` 表示服务已接受连接，第二步返回 `1` 才确认应用账号能登录目标库。应用表及读写权限在相应的 schema 验收中核对。

#### 保留基础服务时的启动前探测

1.42 手动重部署应用时，先探测仍在运行的 PostgreSQL、Redis、ClickHouse、ZooKeeper 和 Kafka，再启动第一个应用。沿用原站点的 `$SITE`，从 `site.json` 取 `project` 作为 `SITE_PROJECT`。先用下面的命令查看原 PostgreSQL 容器记录的 Compose 文件，核对后将实际路径设为 `SITE_COMPOSE`。使用旧站点的原 Compose 能保留其 PostgreSQL TLS 和挂载设置。

```sh
: "${SITE:?原站点绝对目录}" "${SITE_PROJECT:?原 site.json 中的 project}"
docker ps -a --filter "label=com.docker.compose.project=$SITE_PROJECT" \
  --filter "label=com.docker.compose.service=postgres" \
  --format '{{.Names}} {{.Label "com.docker.compose.project.config_files"}}'
```

以下只读探测适用于本套保留的内置服务，使用容器自带客户端，宿主无需 Python。两项 `SITE_*_REDIS_DB` 取原站点 `connections.redis.databases.fusion` 和 `dispatcher` 的值。新装模板分别为 2 和 3。五项命令均成功后再继续。

```sh
: "${SITE_COMPOSE:?原站点 Compose 文件的绝对路径}"
: "${SITE_FUSION_REDIS_DB:?Fusion 逻辑库}" "${SITE_DISPATCH_REDIS_DB:?dispatcher 逻辑库}"
kept_dc() {
  docker compose -p "$SITE_PROJECT" --env-file "$SITE/compose.env" -f "$SITE_COMPOSE" "$@"
}
kept_dc ps --all postgres redis clickhouse zookeeper kafka
kept_dc exec -T postgres sh -ec 'pg_isready -U "$POSTGRES_USER" -d postgres -t 5' &&
  kept_dc exec -T redis sh -ec 'test "$(redis-cli -n "$1" PING)" = PONG && test "$(redis-cli -n "$2" PING)" = PONG' sh "$SITE_FUSION_REDIS_DB" "$SITE_DISPATCH_REDIS_DB" &&
  kept_dc exec -T clickhouse sh -ec 'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --query "SELECT 1"' &&
  kept_dc exec -T zookeeper cub zk-ready localhost:2181 5 &&
  kept_dc exec -T kafka kafka-broker-api-versions --bootstrap-server kafka:9092 >/dev/null
```

随后从应用所在网络使用原应用账号核连接。PostgreSQL 按上例登录目标库。ClickHouse 用 `clickhouse-access/lake_reader.env` 和 `lake_writer.env` 对应身份分别执行 `SELECT currentDatabase(), currentUser()`。Kafka 用 `kafka-topics --bootstrap-server <broker> --describe --topic <实际Topic>` 查四个 Topic，再用 `kafka-consumer-groups --bootstrap-server <broker> --describe --group <原组>` 查两组的位点。启用鉴权时用站点已有的客户端认证配置。应用容器清除后，消费组暂时没有活动成员是正常状态。比较位点时分别记录 Topic、分区及数值型已提交位点，单列未提交分区和成员分配。

| 探测结果 | 下一步 |
| --- | --- |
| 属于本站的依赖就绪，实际连接和库、Topic 都匹配 | 直接复用，跳过基础服务启动和空库初始化。先用 `kept_dc ps --all` 查看应用。仅为缺少或计划重新部署的应用按第 3 节逐个启动，加 `--no-deps`。 |
| 服务端口开放，但认证失败、库或 Topic 不匹配、探针超时 | 停在该依赖，记录服务名、失败探针和错误，核对 `site.json` 及该服务状态。 |
| 找不到依赖容器，或发现已有同名卷 | 核对项目、原 Compose 文件、卷和外部依赖地址。只有明确是空白的新项目才走第 2 节建库。 |

例如，确认五项依赖均通过探测后，按原站点配置单独部署第一个应用。后续应用依次替换服务名，每一步都核对下表的通过条件。

```sh
kept_dc up -d --no-deps --no-build --pull never --wait --wait-timeout 240 litellm
```

### 各服务的部署顺序与通过条件

先按配置表填好依赖，再逐项执行下列启动或检查。既有站点先读原组位点和待执行任务。核对 Fusion 与 UEBA 输入时，确认 `topics.json` 的同一 `raw_events` 分别写入 `fusion.env` 的 `KAFKA_TOPIC_RAW_EVENTS` 和 `ueba.env` 的 `KAFKA_INPUT_TOPIC`。`ueba.anomalies` 对应 UEBA 的 `KAFKA_OUTPUT_TOPIC` 与 Fusion 的 `KAFKA_TOPIC_UEBA_ANOMALIES`。[配置填写顺序](#必须配置的项目)

| 执行顺序 | 部署前核对的配置 | 现场怎样判断本步通过 |
| --- | --- | --- |
| `media-check` | 本次交付目录、目标架构和本站 Docker。 | 同目录的 `SHA256SUMS` 各项通过。 |
| `media-import` | 使用刚校验的整套介质。 | 镜像加载成功，清单要求的镜像在本地可用。 |
| `site-config` | **现场必填**为 `model.api_base`、`model.served_model`、`model.tokenizer_url` 和实际 `model.context_tokens`。确认 `project` 唯一，监听地址、端口和内置依赖名符合本站时可沿用。 | 新站点产生 `site.json` 和各组件文件。首次生成的密码及 ClickHouse 分角色连接文件保存在站点私密目录。 |
| `postgres` | `connections.postgres`、`database`、`ueba_database`、`roles`。内置新装使用账号密码。 | `pg_isready` 确认接受连接。新装此时只有管理入口，应用账号和建表结果在初始化后核。复用后端已有库时用实际应用账号执行 `SELECT 1`。 |
| `redis` | `connections.redis`、`credentials.redis_password`，核对 `databases.fusion`、`databases.dispatcher`。 | 使用配置的认证和逻辑库执行 `PING`，得到 `PONG`。 |
| `clickhouse` | `connections.clickhouse` 的 Native 地址和端口、`lake_database`、湖读写角色。 | 管理连接执行 `SELECT 1` 得到 `1`。初始化后再核应用读写账号及湖表。 |
| `zookeeper` | 内置 Kafka 方案沿用 Compose 的服务名及内部端口 2181。 | ZooKeeper 就绪探针成功后再起 broker。 |
| `kafka` | `connections.kafka.transport`、`topics`、`groups`。对已有集群确认 broker 宣告地址可由消费者访问。 | broker API 能返回元数据。新装下一步核 Topic，已有集群只读其 Topic 与已有组位点。 |
| `initialize` | 核对上一行的 Topic、目标调查库、UEBA 库、湖库和角色。此步只适用于本项目管理的全新库。 | 安装器核调查 schema、拒收表两列及写权限、湖表列和四个 Topic，成功后生成 `receipts/initialized.json`。原生 UEBA 表由 UEBA 启动时执行 Alembic 迁移。 |
| `litellm` | 先确认上游的 `model.api_base`、真实 `served_model` 和网关路由。调查端才可选用已登记的别名。 | `GET /health/liveliness` 成功，再从调查网络带网关凭据读 `GET /v1/models`，返回的 `data[].id` 包含调查别名。 |
| `investigation-http` | `bind_address`、`http_port`、`tenant_id`，以及调查库读写连接。 | `GET /readyz` 返回 200。用本站访问方式读 `GET /api/v1/socai2/alerts`，空库可以返回空列表。 |
| `ueba` | `ueba_database`、UEBA 角色、输入输出 Topic 和 `connections.kafka.groups.ueba`。 | Alembic 启动迁移完成，`/readyz` 成功。需要核对分区分配时只读该消费组。 |
| `fusion` | 原始告警及行为 Topic、`connections.kafka.groups.fusion`、Redis 逻辑库、PG 和 ClickHouse 写入角色。 | `/readyz` 成功。按已收消息的原分区、位点和业务 ID 核对原 ACK。 |
| `dispatcher` | PG 写角色、Redis 调度库、网关别名和同模型 tokenizer 已核通后启动。`max_running_tasks` 可沿用 1。 | 先按第 3 节验模型别名与计量。启动后进程为 running，日志无启动错误。dispatcher 没有 Compose 健康探针，业务执行以既有任务及关联 Run 读回为准。 |
| `workbench`（4177） | `workbench_port`、`connections.investigation_http.base_url`。默认宿主端口为 4177。 | `GET /viewer/` 返回 200。已有记录时从页面和调查 HTTP 读同一个 Case，ID 和状态一致。 |
| `summary` | 沿用本次站点和 Compose 项目。 | 对照清单读回各项服务状态，标记失败或尚未核验的业务步骤。 |

启动检查只需服务探针和只读查询。接现有队列或调查库时，先核原消费组位点和待执行任务。启动 UEBA、Fusion 会消费该组的积压消息，启动 dispatcher 会认领符合条件的任务。单独的模型试调、共享行为投递和显式建 Case 按第 4 节另行执行。已有告警沿原 ACK 和任务继续查。首次遇到错误时停在该步，记录阶段、时间、容器状态及首条错误，等原因明确再决定从哪一步继续。

**定位单个服务的启动错误。** 例如卡在 Kafka 时，使用选定站点的 `SITE`、`MEDIA` 和 Docker context，在未导出其他站点 Compose 变量的终端执行以下只读命令。用实际失败的 Compose 服务名替换 `kafka`。涉及凭据或业务记录的日志只保存在站点私密目录，对外交接只写阶段、失败条件和已查明的原因。

```sh
service=kafka
dc() { docker compose --env-file "$SITE/compose.env" -f "$MEDIA/deployment/compose.yaml" "$@"; }
dc ps --all "$service"
umask 077
diag_dir=$(mktemp -d "$SITE/receipts/diagnosis.XXXXXXXX")
dc logs --no-color --tail 80 "$service" > "$diag_dir/$service.log" 2>&1
```

介质校验或镜像加载失败时还没有站点回执，保存校验失败的文件名和命令退出码即可。建库中断先查看 `$SITE/receipts/initialization-start.json`、已完成的子步骤和出现错误的 `.err` 文件。已经创建的卷、账号、密码、Topic 和位点都保留到原因核清。

## 1. 校验并配置站点

以下是手工操作入口。准备机按 `images-socai2.toml` 选定的提交构建应用，发布时将 `socai2.ref` 固定为完整提交。该 Python 命令在准备机运行。

```sh
python3 deploy/offline/package_images.py --config deploy/offline/images-socai2.toml --with-infrastructure
```

U4 使用下列手工命令。宿主需要 Docker、Compose 和可用的 Python 3.11+。`SITE_PYTHON` 填解释器的实际路径。1.42 当时是 Docker 26、Compose 2.27，系统默认 `python3` 为 3.8。U4 新装还调用 `openssl` 为内置 PostgreSQL 生成服务端证书。U5 起新装使用密码并默认关闭 TLS。

```sh
sha256sum -c SHA256SUMS && docker image load -i images.tar
export MEDIA="$PWD"
export SITE="$HOME/socai2-42-site"
export SITE_PYTHON=/absolute/path/to/python3.12
umask 077
test ! -e "$HOME/socai2-42-config.json" && cp "$MEDIA/deployment/site.example.json" "$HOME/socai2-42-config.json"
```

按前文配置表填写私密副本。模板中 `.invalid` 的模型地址和示例模型名须换成现场值。新装的数据库、Redis、网关和应用密钥留 `null` 时生成，提供非空值时沿用。`upstream_api_key` 仅在上游免鉴权时可留空。旧版 `site-42.example.json` 也可用于首次配置，生成后从 `$SITE/site.json` 维护。[必须配置的项目](#必须配置的项目)

```sh
"$SITE_PYTHON" -B "$MEDIA/deployment/configure.py" --config "$HOME/socai2-42-config.json" --site "$SITE"
dc() { docker compose --env-file "$SITE/compose.env" -f "$MEDIA/deployment/compose.yaml" "$@"; }
dc config --quiet && dc config --services
```

配置工具在新的 `SITE` 生成数据库凭据、网关 key、服务 env、profile 和私密状态目录。U5 的两份首次安装模板均生成无 TLS 的内置 PG 连接，Compose 设为 `ssl=off`。HTTP 读写、dispatcher、Fusion 和 UEBA 采用这一设置，HTTP 与 dispatcher 还会生成 `AISOC_ALLOW_CLEARTEXT_DB=true`。以后维护 `$SITE/site.json`，其中的 `runtime` 保留各模块其余开关、预算、时限、镜像及 UID/GID。整个私密站点目录用于启动与读回。初始化前核项目名下没有既有容器和数据卷。`dc config --quiet` 验语法与变量，`dc config --images` 列出的 11 个服务镜像标签均须在随包清单中。介质中的 `deployment/source/` 和 `deployment/openapi.json` 对应本版安装与查询合同。

### ClickHouse 密码保存和模块接入

新站点未提供密码时，为管理员、读账号、写账号各生成一个独立密码，格式为固定的 `Ch` 加 32 个随机字节的完整 Base64url 编码（43 个字符）。账号名在 `$SITE/site.json` 的 `roles` 中，密码在 `credentials.database_roles` 中；`db-credentials.json` 为派生文件，不再手工维护。首次生成后沿用原值，主配置和派生文件随站点一起私密备份。

| 用途 | 模块使用的站点文件 |
| --- | --- |
| 日志查询 | `$SITE/clickhouse-access/lake_reader.env` |
| 写入日志及读回 | `$SITE/clickhouse-access/lake_writer.env` |
| 数据库管理 | 账号和密码分别取 `site.json` 的 `roles.lake_admin` 与 `credentials.database_roles.lake_admin`，ClickHouse 本身读取派生的 `$SITE/clickhouse.env`。 |

应用文件各含 `CLICKHOUSE_HOST`、`CLICKHOUSE_PORT`、`CLICKHOUSE_DATABASE`、`CLICKHOUSE_USER`、`CLICKHOUSE_PASSWORD`，可由同一 Docker 网络内的模块通过 Compose `env_file` 加载。默认地址为 `clickhouse:9000`（Native TCP）。其他网络的调用方需使用其可达的内网地址。私密目录权限为 0700、凭据文件为 0600，按用途向模块提供相应角色文件。

### 已有站点导入及更新统一配置

U7 设计的维护入口是 `deployment/run-tool.sh`。旧站点的导入、编辑后应用和导出原 ClickHouse 连接分别对应 `configure --import-existing`、`configure --apply`、`configure --export-clickhouse-access`。这些操作只处理站点文件。该入口尚待交付，当前介质使用下方 `SITE_PYTHON` 命令。

未导入的旧站点先执行导入。已有 `socai2.site.v1` 主配置且存在 `receipts/applied-site.json` 的站点可直接进入更新；早期 U1 缺少此基准的站点，应在编辑前重新执行一次导入。修改主配置后显式执行 `--apply`；仅编辑 JSON 不会自动改变服务配置。更新使用当前站点原镜像、证书和运行参数，不调用新装流程。已有 TLS 站点继续使用原介质的 PostgreSQL Compose；使用新版配置工具不表示要切换到新装的无 TLS 服务端。导入和零变更更新不会关闭原 SSL 或删除证书；`project` 与已有密码在本入口中不能更换。迁移到新项目使用新站点流程，密码轮换需另行同步实际依赖，不能只改文件。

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

`--apply` 不重启服务。由部署规划检查变更文件名并安排重新创建相应服务：HTTP、dispatcher、Fusion、UEBA、LiteLLM、workbench 分别读取自己的 env/profile；改共用 PG/模型配置可能同时影响多个服务。端口修改需重新创建对应容器。外部依赖由其负责人先准备正确的库、角色、Topic、网络和证书，再按实际选择用 `dc up --no-deps ...` 启动应用；不要运行下面针对 Compose 自有依赖的新装初始化。初始化入口会先核最近已生成配置与实际派生文件，拒绝未应用的编辑、文件漂移或外部目标；实际 Compose 调用使用已核站点的目录、项目和镜像变量，避免被父进程同名环境变量覆盖。单独工作台镜像升级同样拒绝夹带尚未应用的配置编辑。仅在外部依赖明确要求证书时，按主配置路径保留 `SITE/config` 中的证书；Fusion、UEBA、HTTP 和 dispatcher 挂载该目录。默认内置 PG 不使用证书。

10 项本地直接检查覆盖受控临时站点的新装、更新、原密钥/未改参数保持、重复执行和直接冲突拒绝；其中实际 `docker compose config` 与 Redis 启动段只用于文件解析。随后 U3 已由规划会话在原站点完成导入、无变更更新、模块加载及依赖连接核对，统筹限定独立验收通过。原密码、配置、容器、卷和 Kafka 位点保持；本次没有重跑业务、投递消息或调用模型。代码交付复用这些记录，不重复测试。

## 2. 空库和消息队列

在本节操作前，确认使用的是新站点的 Compose 项目。使用第 1 节定义的 `dc`，在同一终端定义 `start_one`。每次只启动指定服务并查看它的状态。单步时逐个执行，整段执行时 `&&` 会在首个失败处停下。

```sh
start_one() {
  dc up -d --no-deps --no-build --pull never --wait --wait-timeout 240 "$1" &&
    dc ps --all "$1"
}
start_one postgres &&
  start_one redis &&
  start_one clickhouse &&
  start_one zookeeper &&
  start_one kafka
```

启动命令须成功，五项均应显示 `healthy`。Compose 分别使用 PostgreSQL 的 `pg_isready`、Redis 的 `PING`、ClickHouse 的 `SELECT 1`、ZooKeeper 的就绪探针和 Kafka 的 broker API 检查。遇到缺项、超时或不健康，先记录对应服务的状态与错误，再处理。全部就绪后再执行空库安装。

```sh
"$SITE_PYTHON" -B "$MEDIA/deployment/initialize.py" --site "$SITE"
```

安装器在本项目 PG 容器内用已有 `psql` 创建专用 UTF-8 调查空库、UEBA 空库和应用角色，执行正式 `initialize-current`、身份及授权、`fusion-support`、`verify`。随后创建并读取四个 Kafka Topic，按选定保留策略生成湖表、应用 005 并核对 62 列。每步原始输出保存在 `$SITE/receipts`，全部通过后才写入 `initialized.json`。新装中断时先读对应阶段的 `.err` 和 `.out`，保留卷、原任务及现场状态。

新装还校验 `public.aisoc_dead_letters.topic_partition`（可空 integer）和 `kafka_offset`（可空 bigint），以及 Fusion 写入身份对两列的 INSERT 权限。旧记录保留原坐标和空值。

## 3. 启动调查服务

全新站点在初始化通过后先启动 LiteLLM。1.42 保留原库时使用前文的 `kept_dc` 单服务启动命令，先核保留依赖和原位点。

```sh
test -s "$SITE/receipts/initialized.json" && start_one litellm
```

网关和计量通过后，依次启动调查 HTTP、UEBA、Fusion、dispatcher、4177（`workbench`）。全新站点一次执行一个 `start_one <服务名>`，保留站点用 `kept_dc up -d --no-deps --no-build --pull never --wait --wait-timeout 240 <服务名>`。每起一个服务就按表核查。调查 HTTP 可先独立验列表，Fusion 和 UEBA 各自订阅 Kafka。在启动消费者或 dispatcher 前读原组位点和待执行任务。[逐项通过条件](#各服务的部署顺序与通过条件)

### 检查模型别名和计量

在网关所在网络，使用上游给定的认证方式读取推理端的 `/v1/models`，确认其中有 `model.served_model`。再从调查网络核对网关别名与计量。下面使用 dispatcher 镜像自带的 Python，只运行探测命令，适用于内置网关的 Chat Completions 路由。新站用第 1 节定义的 `dc`。1.42 保留站点把首行的 `dc` 换成原项目的 `kept_dc`。

```sh
dc run --rm --no-deps -T --entrypoint python dispatcher - <<'PY'
import os
import tomllib
from pathlib import Path

import httpx

env = os.environ
policy = tomllib.loads(Path(env["SOCAI2_INVESTIGATION_POLICY"]).read_text())["model"]
alias = env["OPENAI_MODEL"]
if (alias, env["SOCAI2_MODEL_PROTOCOL"], env["SOCAI2_MODEL_SCHEMA_PROFILE"]) != (
    policy["alias"], policy["protocol"], policy["schema_profile"]
):
    raise SystemExit("调查端的别名、协议或 Schema profile 与策略不一致")

with httpx.Client(timeout=10, trust_env=False) as client:
    models = client.get(env["OPENAI_BASE_URL"].rstrip("/") + "/models",
                        headers={"Authorization": "Bearer " + env["OPENAI_API_KEY"]})
    models.raise_for_status()
    if alias not in [item["id"] for item in models.json()["data"]]:
        raise SystemExit("网关模型清单中没有调查别名")
    print("调查别名已登记")
    meter = policy["tokenizer"]
    measured = client.post(meter["endpoint"], json={"model": meter["served_model"], "prompt": "hello"})
    measured.raise_for_status()
    result = measured.json()
    if (type(result.get("count")) is not int or result["count"] < 0
            or type(result.get("max_model_len")) is not int
            or result["max_model_len"] != policy["context_tokens"]):
        raise SystemExit("计量结果或上下文长度与站点策略不符")
    print("计量与上下文长度已核对")
PY
```

两项均通过说明调用端的环境配置能找到别名并访问同模型计量端。已有租户配置还要核其有效的模型名、地址和凭据。换别名时，在已生成的 `site.json` 同步修改 `connections.llm_gateway.OPENAI_MODEL` 和 `runtime["config/investigation-policy.toml"].model.alias`，并确认网关路由已登记，再执行 `--apply`。需要验证网关实际转发时，另用该别名向 `POST /v1/chat/completions` 发一次中性短请求，以收到有效回复为准。

### 数据库和接口的 schema 在哪里

| 对象 | 现场填哪个文件 | schema 从哪里加载 |
| --- | --- | --- |
| 调查 PostgreSQL | `$SITE/site.json` 的 `connections.postgres`、`database`、`roles` | 包内 `deployment/source/deploy/database/init_socai2_v1.sql` 和 `deployment/source/services/api/migrations/` 是建表及增量来源。空库由第 2 节的安装器按顺序执行。 |
| UEBA PostgreSQL | 同一 `site.json` 的 `ueba_database`、`roles.ueba_owner`、`roles.ueba`。生成的 `$SITE/ueba.env` 中，`UEBA_DATABASE_MIGRATION_URL` 用于迁移，`DATABASE_URL` 用于运行。输入输出 Topic 和消费组在 `connections.kafka`。 | UEBA 镜像内的 `/app/alembic.ini` 和 `/app/alembic/versions/` 对应仓库 `services/ueba/` 下同名文件。随包镜像先迁移到 head，再启动服务。 |
| ClickHouse | `$SITE/site.json` 的 `connections.clickhouse`、`lake_database`、`roles` | 安装器读取包内 `deployment/source/services/api/clickhouse/001_init.sql` 并执行后续湖表迁移。现有外部库由后端按选定版本核对表结构。 |
| 调查 HTTP | 站点的 `bind_address`、`http_port` 和 `tenant_id` 决定接入地址及上下文 | 包内 `deployment/openapi.json` 是从本批调查 HTTP 镜像导出的接口合同。 |

### 知识库与向量检索

**先定位已有知识。** 上一版 SOCAI 保存了知识原件，并在 `aisoc` 库的 `sting_knowledge` schema 登记文档和索引。旧项目的 `knowledge/` 目录存有采集资料，建库文件位置见该项目 `docs/investigation/reference/local-markdown-ollama-baseline.md`。1.20 的盘点还记录了 ATT&CK、威胁情报和语义记忆向量集合。部署 Case 时，先和后端确认要复用哪一批文档、对应租户和索引版本。

**本包交付范围。** 已发布的 U4 含知识读取代码、调查 PostgreSQL 的 `public.aisoc_kb_documents` 建表和授权 SQL。空库安装后这张表没有知识正文。U4 也未封装向量集合、Qdrant 或 Ollama 镜像、嵌入模型权重。`SOCAI2_SOURCE_KNOWLEDGE_ENABLED` 默认是 `false`。

**隔离新站先交付原文。** 将选定的知识源文件作为独立数据包拷到现场，随附文件 SHA-256 清单、来源以及导入所需的文档类型、用途标签和租户对应关系。对 PDF 等附件，已有提取正文也一并交付。目标调查库若已保存这批完整正文分块及元数据，可直接用来重建索引，省去重新解析、导入和分配分块 ID。知识 profile 使用调查 PG 的连接。

1. **确认现场的嵌入模型。** 取得 `deploy/local-investigation/knowledge-profile.json`（调用方模板）和 `deploy/aisoc21/compose.embedding.yml`（Ollama 部署示例）。U4 从同版仓库取，U6 打包清单已将二者列入 `$MEDIA/deployment/source/` 下的同名相对路径，完整新包尚未发布。模板为 `qwen3-embedding:0.6b`、1024 维。向现场嵌入服务核对实际模型版本、权重和输出维度。1.42 模板中的 1.43 为 LiteLLM 的调查生成上游。
2. **选择集合。** 模型或权重变化，即使输出维度相同，也需用现场嵌入模型重新计算全部选定分块的向量，写入新的 Qdrant 集合，查询也用同一模型。如果无法确认旧向量的生成方式，按重建处理。复用旧集合时，核对同一嵌入模型及影响向量的配置、维度和 Cosine 距离，同时确认目标调查 PG 的租户、分块 ID 和内容哈希都与旧索引对应。
3. **配置并建索引。** 在 `$SITE/config/knowledge-profile.json` 填 `embedding.url/model/dimension`、`vector.url/collection/api_key_file`。如有 Qdrant 密钥，填容器内可读的密钥文件路径。需导入时，由已有知识管理后端把提取出的正文和元数据交给 `POST /api/v1/kb/ingest`。用导入返回的分块 ID 或库中已有的分块 ID 调 `POST /api/v1/kb/index`，索引端加载所选模型和集合的 profile。这两个入口属于知识管理 API，U4 独立调查 HTTP 未发布它们。
4. **启用并读回。** 在 `$SITE/site.json` 的 `runtime["dispatcher.env"]` 设 `SOCAI2_SOURCE_KNOWLEDGE_ENABLED="true"`、`SOCAI2_KNOWLEDGE_PROFILE="/app/config/knowledge-profile.json"`。把嵌入及向量服务的内网主机加入 `model.extra_allowed_hosts`，按第 1 节应用配置并重建受影响服务。用本站一份已知文档做一次语义查询，核对命中预期分块，且能按同一租户和分块 ID 从 PG 读回相符的正文与内容哈希。

### Neo4j 图数据库

调查使用 Neo4j 读取身份关系。**图结构、站点连接和数据由三个位置负责。**

| 要配置的内容 | 文件位置和用途 |
| --- | --- |
| 节点、属性和关系的 schema | socai2 仓库的 `schemas/graph-schema.yaml`，在 SpiritHub 父项目中是 `server/schemas/graph-schema.yaml`，文内版本字段为 `v1.3`。这份文件与上游 AiSOC 同版。图迁移代码在 `services/api/app/db/graph_migrations.py`，维护约束和索引。 |
| 图库连接 | 对本套 dispatcher，可在宿主 `$SITE/dispatch-secrets/identity-graph.json` 保存下列四项。Compose 已将该目录只读挂到容器 `/run/secrets`。文件须由执行进程可读，权限 0600。Bolt 常用端口 7687，数据库名固定为 `neo4j`。 |
| 启用调查读取 | 在 `$SITE/site.json` 的 `runtime["dispatcher.env"]` 设 `SOCAI2_SOURCE_GRAPH_ENABLED="true"`，并设 `AISOC_IDENTITY_GRAPH_CONFIG_FILE="/run/secrets/identity-graph.json"`。按站点更新流程应用配置，让 dispatcher 加载。 |

```json
{
  "uri": "bolt://<图库内网主机>:7687",
  "username": "<图库读取账号>",
  "password": "<现场密码>",
  "database": "neo4j"
}
```

U4 调查镜像带有图读取和迁移代码。Neo4j 服务端、图数据及独立 schema YAML 均未收入 U4。U6 打包清单已增加 `$MEDIA/deployment/source/schemas/graph-schema.yaml`。启用前由图服务方按同版 schema 准备库、约束和本站数据。用配置的账号执行 `RETURN 1` 确认连通，再选一个本站已知账号，核其 `Identity.tenant_id` 与 `external_id` 及已有的 `Employee-[:AUTHENTICATES_AS]->Identity` 关系。调查使用专用只读会话。

### 接入已有 SpiritHub

U4 交付调查服务和接口合同，平台继续使用已有 SpiritHub API 与 Web。浏览器访问 SpiritHub，Web 将同源的 `/api/v1/socai2/` 转给平台 API，再由平台 API 转给调查 HTTP。

SpiritHub 已有自己的案例知识库，以平台 PostgreSQL 保存文档、`knowledge-data` 保存附件、OpenSearch 提供检索。如果现场还要恢复平台案例库，由平台方按父项目 `docs/案例知识库运行手册.md` 交付对应 `bundle/`，默认位置是 `offline/knowledge/cases/bundle/`。下表的 HTTP 配置负责转发调查请求。Case 调查所用的知识原文和 Qdrant 集合按上节准备。

| 谁操作 | 修改位置与动作 |
| --- | --- |
| 调查服务方 | 在 `$SITE/site.json` 核对 HTTP 监听与 `tenant_id`，将**从 SpiritHub API 容器可达的调查 HTTP Origin**、租户及本包 `deployment/openapi.json` 交平台后端。默认发布在宿主回环。跨容器或跨主机接入时，选已联通的内部网络或只转发调查 HTTP 的入口。 |
| SpiritHub 后端 | 参照父项目 `.env.example`，在部署使用的 `.env` 或 `--env-file` 填 `SPIRITHUB_SOC_HTTP_BASE_URL`（例如 `http://<调查内网主机>:18024`）及同一 `SPIRITHUB_SOC_TENANT_ID`。这里仅填协议、主机、端口，bridge 会追加 `/api/v1/socai2`。采用可信上游模式时，设 `SPIRITHUB_SOC_HTTP_TRUSTED_READS=true` 并令 `SPIRITHUB_SOC_HTTP_TRUSTED_ORIGIN` 与 base URL 完全相同。 |
| SpiritHub 后端 | 在 `SPIRITHUB_SOC_HTTP_SECRETS_HOST` 指向的私密目录准备 `users.json`，默认目录为父项目 `offline/soc/secrets/`。每个绑定含 `local_user_id`、`upstream_user_id`、`tenant_id`、`token`。父项目 `docker-compose.yml` 将目录只读挂到 `/run/secrets/spirithub-soc/`，文件权限为 0600 且平台 API 进程可读。按平台既有发布流程让 API 加载配置。 |
| SpiritHub Web | 使用 live 版 Web，父项目 `.env` 的 `SPIRITHUB_PUBLIC_ORIGIN` 填浏览器实际访问的站点 Origin。父项目 `deploy/nginx/default.conf` 将调查路由转给平台 `api:8000`。 |

**只读验收。** 先从平台 API 所在网络查询调查 HTTP 的 `GET /readyz`。再用已绑定的用户登录 SpiritHub，从浏览器同源访问 `GET /api/v1/socai2/alerts?limit=1`。新库应返回成功的空列表。已有数据时，在平台和原生接口读同一个既有告警或 Case，核对其 ID 和状态。检查接线无需重发告警或新建 Case。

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
