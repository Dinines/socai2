# socai2 离线部署指南

目标机为 Linux x86-64，已有 Docker 和 Compose。业务镜像、Python 3.11.17 镜像、Compose、配置模板和本指南在进场前备齐。遇到失败就在当前步骤记录命令、参数文件和退出码，再决定如何处理。

<a id="u91-完整配置与执行顺序规划2026-12-01"></a>

**安装人员有两种填法。** 文件模式一次读取进场前填好的站点 JSON。交互模式逐组选择使用已有服务或由本站部署，输入参数后随即检查。两种方式共用 `configure-site.sh`，最终从 `$SITE/site.json` 读回配置。新建依赖在启动和初始化后再做实际连接检查。

| 安装顺序 | 做什么 | 进入下一步的条件 |
| --- | --- | --- |
| 1. 收齐配置，第 1–2 节 | 确认站点目录、租户、端口、各依赖的归属、密码及模型参数。只为选用的外部能力准备文件。导入所需镜像，生成并读回站点配置 | 必填值齐全，文件和 Compose 可读，项目、卷和端口归属明确 |
| 2. 核已有服务，第 3–4 节 | 从调用方容器网络检查外部依赖。数据库用应用账号登录，Kafka 读目标 Topic，上游生成 API 列出配置的真实模型 | 已有服务能用本站参数访问。新建项记为待启动或待初始化 |
| 3. 准备本站依赖，第 3–4 节 | 逐个启动选定的存储。本地 Kafka 先启动 ZooKeeper，再启动 broker。准备库、表、账号和 Topic 后，用实际应用连接核验 | PostgreSQL、Redis、ClickHouse 和四个 Topic 均通过各自检查。PG、ClickHouse、Kafka 全自建且为空时用全量初始化。混合部署按第 3 节组合表，只初始化选为本站新建的组件；外部库表和 Topic 由维护方准备 |
| 4. 核模型与按需依赖，第 5、7 节 | 内置 LiteLLM 先启动，外部网关直接核。调查侧验证别名、tokenizer、上下文和一次短句推理。启用知识时，部署带所选协议的客户端后先核 embedding 服务、模型、原生维度和 Qdrant 集合配置；启用图时先核图连接 | 业务应用依赖的存储、模型路由和已选外部服务均就绪 |
| 5. 部署并验收业务，第 5、7 节 | 依次启动调查 HTTP、UEBA、Fusion、dispatcher 和 4177。共享 Kafka 在启动消费者前核位点，调度前核待执行任务。服务就绪后由调用方做业务读回 | 空站核空态，已有站沿原告警读到事件、Case 和调查记录。启用知识后，用一份文档完成入库、索引及同租户调查查询，将命中分块的内容哈希与 PG 对照。图关系或 SpiritHub 用户读取按需核验 |

服务和测试数据清理在第 6 节，版本升级在第 8 节。仓库中的实现计划见 `openspec/changes/complete-socai2-investigation-chain/site-configuration-20261129.md#u91-完整配置与执行顺序规划2026-12-01`，上述步骤可直接在离线指南中查阅。

### 进场前生成并校验离线包

在准备机上检出准备交付的 Git 提交。从该提交的干净仓库根目录运行以下命令。打包器和应用源码都取这个提交。准备机使用 Python 和 Docker；目标机使用宿主 Docker、Compose 以及另行交付的 Python 镜像。

```bash
git rev-parse HEAD
python3 deploy/offline/package_images.py --config deploy/offline/images-socai2.toml --with-infrastructure
```

最后一行输出本次介质目录的绝对路径。用同一打包器核对文件、导入镜像并检查架构和离线入口。

```bash
read -r -p '粘贴上条命令输出的介质目录：' BUNDLE
python3 deploy/offline/package_images.py --verify "$BUNDLE"
```

核包成功后，交付整个目录和 `socai2-python-3.11.17-linux-amd64-offline-v2.tar`。整个目录包括 11 个服务镜像、Compose、配置模板、安装脚本、指南和校验清单。站点密码在目标环境填写，正式知识原文由现场另行交付。

## 1. 哪些字段要填，从哪里拿

只准备一份站点输入，格式见介质的 `deployment/site.example.json`。**可以在进场前预填，也可以在离线目标机填写**。模板随包提供字段、账号名和服务默认值。密码在现场明文写入受控 JSON，或者在首次建站时由本站生成，全程可离线完成。

| 使用方式 | 进场前要准备 | 现场怎么填 |
| --- | --- | --- |
| 全部自建 | 一个独立项目名、站点目录和可用端口。向模型服务方拿上游 URL、真实模型名、同模型 tokenizer URL 和实际窗口 | 确认内置服务地址。要指定的密码填明文字符串，其余可生成的凭据保留 JSON 的 `null` |
| 复用已有组件 | 向该组件维护方拿**从应用容器可达的地址、端口、库或 Topic、已开通的身份和凭据**。对接已有业务还需该租户与来源的配置 | 逐组件替换下表对应字段。外部账号密码必须填原值，本地生成的密码无法登录对方服务。内置与外部可按组件组合 |
| 已有本站 | 原站点目录、原 `site.json`、实际使用的 Compose 文件和保留记录 | 从原配置维护，保留原密码、租户和 Kafka 组。普通参数修改用第 2 节的 `--apply`，切换应用版本用第 8 节 |

PostgreSQL、Redis、ClickHouse、Kafka 和 LiteLLM 网关可按组件选择归属。用现有服务时填现场可达的地址、端口和认证；由本套部署时沿用模板的服务名和端口。已有站点默认沿用原选择。生成模型和 tokenizer 由模型服务方提供，知识库、图数据库及平台对接按需填写。

**建表前单独确定数据处理方式。** 复用现有库时，保留库表并核对结构。新建时，发现同名目标即停。需要先清理再建表时，安装计划须显式列出本站的目标库、schema 和表；保留其他项目、其他租户的数据和共享 Kafka 消息。文件配置和交互选择应表达相同意图。首次安装按第 3 节选择初始化方式。定向清理后重建仍是规划项。

### 连接和业务参数

表中字段均相对于站点 JSON。可选能力的独立文件在第 7 节。

| 顺序 | 填写的字段和来源 | 默认值或必填条件 | 现场验证 |
| --- | --- | --- | --- |
| 1. 站点、租户和端口 | `project`、`bind_address`、`http_port`、`workbench_port`。关联平台时与后端对齐 `tenant_id`、`actor_id`、`source_namespace`、`dispatch_namespace`，按需填 `actor_name/actor_email` | 独立空站的两个 ID 留 `null` 可生成。宿主默认 `127.0.0.1`、HTTP `18024`、工作台 `4177`。模板 `lyc-offline-acceptance` 是测试来源，业务接入填实际来源 | 第 2 节核同名资源、端口和 Compose 展开。跨主机对接时选择可达的监听地址，并从调用方网络测 HTTP |
| 2. PostgreSQL | `connections.postgres.host/port/options.sslmode`、`database`、`ueba_database` 和 `roles`。带分组检查的配置入口另读 `connections.postgres.mode`，默认 `bundled`；复用已有库选 `existing`，由后端提供实际地址、库名、账号和共用密码 | 内置 `postgres:5432`，调查库 `socai2_investigation`，UEBA 库 `socai2_ueba`，新装默认 `sslmode=disable`、账号密码登录 | 第 3 节查服务就绪，第 4 节用 HTTP、Fusion、UEBA 的实际连接核当前库和用户，再核拒收表的两个 Kafka 位点字段及 INSERT 权限 |
| 3. Redis | `connections.redis.scheme/host/port/username`、`databases.fusion/dispatcher`（均在 `connections.redis` 下）。分组检查入口用 `connections.redis.mode` 选 `bundled` 或 `existing`。外部 Redis 提供实际密码，启用命名 ACL 用户时填用户名 | 内置 `redis://redis:6379` 仅供 Compose 网络访问，用户名留空。Fusion 默认库 `2`、dispatcher 默认库 `3`，两者须不同。外部按服务实际选 `redis` 或 `rediss` 和端口 | 第 4 节分别从 Fusion 的 URL 和 dispatcher 挂载的连接文件登录，两个 `PING` 均成功 |
| 4. ClickHouse | `connections.clickhouse.host/port`、`lake_database` 和湖角色。分组检查入口用 `connections.clickhouse.mode` 选 `bundled` 或 `existing`；外部服务提供 Native 端口及应用读写身份 | 内置 `clickhouse:9000`、库 `aisoc` | 第 3 节管理员 `SELECT 1`。第 4 节分别用调查读账号和 Fusion 写账号核 `currentDatabase()`、`currentUser()` |
| 5. ZooKeeper、Kafka | `connections.kafka.transport.KAFKA_BOOTSTRAP_SERVERS`、`KAFKA_SECURITY_PROTOCOL`，以及 `connections.kafka.topics/groups`。共享 broker 需确认四个 Topic 和两个消费组归属。自建并供其他主机接入时，还需提供本站可达的 IP 或主机名，字段和介质要求见第 2 节 | 内置 ZooKeeper `zookeeper:2181` 由本包 Kafka 使用，内置 broker `kafka:9092`、`PLAINTEXT`。四个 Topic 默认 `socai2.alerts.raw`、`socai2.alerts.fused`、`socai2.raw_events`、`socai2.ueba.anomalies`。组默认 `socai2-fusion`、`socai2-ueba` | 第 3–4 节查 ZooKeeper、broker 和四个 Topic 的分区、leader、同步副本。共享队列在启动消费者前按第 5 节核原组位点。跨主机发布另按第 4 节，从发布方网络验 broker 地址和告警输入 Topic |
| 6. 先配 LiteLLM 的上游 | **必填** `model.api_base`、`model.served_model`，向模型服务方拿生成 API 的 base URL 和对外真实模型名。新环境应替换模板占位值 | 1.42 接 1.43 的现场示例是 `http://192.168.1.43:8000/v1` 和 `aisoc-test-investigation` | 第 3 节从网关网络查上游 `GET /v1/models`，返回列表包含真实模型名 |
| 7. 再配调查使用的别名和计量 | 分组入口先选 `connections.llm_gateway.mode`，内置为 `bundled`，复用为 `existing`。在 `connections.llm_gateway.OPENAI_BASE_URL/OPENAI_MODEL` 填网关 URL 和已登记的别名，`SOCAI2_MODEL_PROTOCOL/SOCAI2_MODEL_SCHEMA_PROFILE` 与路由一致。**必填** `model.tokenizer_url` 并确认 `model.context_tokens` | 内置 `http://litellm:4000/v1`、别名 `aisoc-investigation`、协议 `chat_completions`、Schema `vllm_grammar_v1`。窗口示例 `65536` 须按模型确认。1.43 的计量示例为 `http://192.168.1.43:8000/tokenize` | 第 5 节从 dispatcher 核策略、网关 `GET /v1/models` 和计量，再以**别名**做一次中性短句推理 |
| 8. 调查并发与模型预算 | `max_running_tasks`；生成后按需调整 `site.json` 中的 `runtime["config/investigation-policy.toml"]`。网关请求时限在 `connections.llm_gateway.request_timeout_seconds` | 并发默认 `1`，网关请求时限 `300` 秒。告警、事件、Case 每次调查的模型调用上限分别为 `2/2/6`，可沿用 | 第 2 节核最终预算和时限，并读回生成配置；第 5 节核 dispatcher 实际加载的策略和路由 |
| 9. HTTP 与工作台 | `connections.investigation_http.base_url`、`connections.workbench.host/port`，对外监听见第 1 行 | 工作台访问 `http://investigation-http:8000`，工作台容器监听 `0.0.0.0:4177` | 第 5 节逐项检查调查 HTTP、UEBA、Fusion、dispatcher 和工作台，再从 HTTP 和 4177 读回已有 Case |
| 10. 知识正文、embedding 和 Qdrant | 启用时准备原始文件、校验值、租户，或已有 PG 正文分块。带知识配置组的介质在 `connections.knowledge.profile` 填完整 JSON 对象。其中 `embedding.protocol/url/model/dimension` 配置向量模型，`vector.url/collection` 配置 Qdrant。保存后得到 `$SITE/config/knowledge-profile.json`。向服务方确认模型版本和输入限制 | 基础安装默认关闭。本站选 vLLM 内网 `/v1/embeddings`，无需 embedding key。外部 Qdrant 按其实际认证，索引端与调查端共用模型、租户和集合 | 第 7 节以中性文本核原生维度，再核集合维度、距离和同租户分块命中。本地客户端已接入 vLLM 协议，真实服务、知识导入和调查检索待验 |
| 11. 可选调查来源 | 启用身份图时由现场提供 Neo4j 服务、约束和租户数据，在 `connections.graph.profile` 填 `uri/username/password/database`，由分组入口生成本站私密连接文件。需要调查读取 UEBA 背景时在 `runtime["dispatcher.env"]` 设置 `SOCAI2_SOURCE_UEBA_ENABLED` | 图来源默认关闭。图的约束与关系定义在 `deployment/source/schemas/graph-schema.yaml`，第 7 节列图开关和挂载位置 | Neo4j 用调查账号执行连接检查，再读一条已知关系。UEBA 启用后核同租户的实际记录 |
| 12. 平台后端 SpiritHub | 调查侧交付 `deployment/openapi.json`、调查 HTTP Origin 和租户。平台侧在其 `.env` 填 `SPIRITHUB_SOC_HTTP_BASE_URL`、`SPIRITHUB_SOC_TENANT_ID`，并准备用户绑定和凭据文件 | 只在接平台时填写，Origin 必须从平台 API 容器可达。平台服务由现场提供 | 第 7 节先核调查 `/readyz`，再从平台用已绑定用户读告警列表 |

内置 LiteLLM 的五个别名在 `deployment/source/deploy/aisoc21/litellm.config.yaml`。当前离线模板把 FAST 和 DEEP 都指向同一个 `model.served_model`，共用 `model.api_base`。上游地址、真实模型名和对应 tokenizer 只填一组。告警、事件和 Case 调查默认通过网关别名 `aisoc-investigation` 请求。复用外部网关时采用其实际登记的别名。知识 embedding 单独配置，见第 7 节。

### 密码和密钥逐项填写

`roles.<角色>` 填用户名。新建站点的 PostgreSQL 管理员密码只填一次，写在 `credentials.database_roles.owner`。其他组件的密码按下表填写。指定值使用单行 JSON 字符串，连接串由生成器转义。允许自动生成的项目可留 JSON 的 `null`。

| 用途 | 字段及使用方 | 自建 / 外部如何取值 |
| --- | --- | --- |
| PostgreSQL | 新装填 `credentials.database_roles.owner`。生成器将同一密码用于 `owner`、`reader`、`writer`、`ueba_owner`、`ueba`，分别写入建库材料和各应用连接。生成后可在受控的 `$SITE/db-credentials.json` 找到角色密码 | 自建 PG 用该值建账号。复用外部 PG 时，填写外部账号已共用的实际密码，连接地址和用户名仍取自现场。已有站点的日常更新沿用原凭据 |
| ClickHouse | 指定密码时只填 `credentials.database_roles.lake_admin` 一项，管理员、读账号和写账号共用。生成的 `lake_reader.env` 和 `lake_writer.env` 仍各自带对应的用户名 | 自建库可用 `null` 生成一份 `Ch` 前缀的随机密码，随机后缀沿用 32 字节熵。自填值原样保存。复用外部库要填该库账号实际共用的密码 |
| Redis | `credentials.redis_password`，两条逻辑库连接共用 | 自建可留 `null`。外部填已开通的密码，ACL 用户名另填在 Redis 连接项 |
| Kafka / ZooKeeper | 本次新站使用免认证 Kafka，自建或复用都沿用 `KAFKA_SECURITY_PROTOCOL=PLAINTEXT`、`AISOC_ALLOW_CLEARTEXT_KAFKA="true"` 和 `credentials.kafka={}` | 现场无需提供 Kafka 的用户名、密码或证书。维护已配置认证的原站时，沿用原协议、身份和客户端配置文件 |
| LiteLLM 上游与调查网关 | `credentials.upstream_api_key` 是 LiteLLM 访问**生成服务**的 key。`credentials.gateway_master_key` 是调查访问**网关**的 key | 上游有鉴权时填服务方的 key，无鉴权可留 `null`。内置网关可自动生成自己的 key。外部网关需要认证时填其签发的调用 key。新站使用免认证的外部网关时，在分组入口留 `null`，程序按现有客户端约定填写占位值。原站保留已配置的 key |
| 应用内部的 6 项密钥 | `credentials.application` 下的 `AISOC_CREDENTIAL_KEY`、`SECRET_KEY`、`JWT_SECRET`、`METRICS_TOKEN`、`REALTIME_INTERNAL_TOKEN`、`AISOC_REALTIME_JWT_SECRET` | 独立新站每项均可留 `null`，安装时生成并分发到 HTTP 与 dispatcher。既有站点沿用原值 |
| 可选服务 | 本站 vLLM embedding 无需密码。Qdrant 如开鉴权，用 `vector.api_key_file`，Neo4j 取现场提供的 `profile.username/password`，SpiritHub 按平台对接方式提供用户绑定和 token | 由对应服务维护方交付，文件位置和实际验证见第 7 节 |

生成后以 **`$SITE/site.json`** 为统一维护入口。数据库和 Redis 的本地凭据另存 `$SITE/db-credentials.json`。给其他模块使用 ClickHouse 时，按用途交付 `$SITE/clickhouse-access/lake_reader.env` 或 `lake_writer.env`，两份分别保存主机、Native 端口、库、用户名和明文密码。接收方需能访问文件中的主机名。以上文件权限为 `0600`。交付清单和操作日志只记角色、文件路径及结果，实际值留在站点私密文件里。

## 2. 导入介质并生成整套配置

准备好业务介质目录，默认使用 `$HOME/socai2-media`。可预先将 `MEDIA`、`ROOT`、`PYTAR` 分别设为实际介质目录、独立安装目录和 Python 压缩包的绝对路径；站点固定在所选 `ROOT` 的 `site/` 下。介质根应有 `images.tar`、`manifest.json`、`SHA256SUMS`、`litellm-offline.env` 和 `deployment/`。LiteLLM 的 Compose 配置从介质根目录读取 `litellm-offline.env`，随下方清单一起验。Python 离线 tar 的默认位置是当前账号家目录。业务介质已含 PostgreSQL、Redis、ClickHouse、ZooKeeper、Kafka 和六个应用镜像。以下在同一 Bash 会话执行。先选择填法：文件填报用 `SITE_CONFIG_MODE=file`（默认），终端逐组填报用 `SITE_CONFIG_MODE=interactive`。需要非默认本机 Docker context 时，在第一段命令前设置 `DOCKER_CONTEXT`。

```bash
set +x
set -euo pipefail
umask 077
MEDIA="${MEDIA:-$HOME/socai2-media}"
ROOT="${ROOT:-$HOME/socai2-install}"
PYTAR="${PYTAR:-$HOME/socai2-python-3.11.17-linux-amd64-offline-v2.tar}"
[[ "$MEDIA" = /* && "$ROOT" = /* && "$PYTAR" = /* && -d "$MEDIA" && -f "$PYTAR" ]]
MEDIA=$(cd -- "$MEDIA" && pwd -P)
mkdir -p "$ROOT"
ROOT=$(cd -- "$ROOT" && pwd -P)
SITE="$ROOT/site"
PY_IMAGE=socai2-offline/python:3.11.17-amd64
export DOCKER_CONTEXT="${DOCKER_CONTEXT:-default}"
SITE_CONFIG_MODE=${SITE_CONFIG_MODE:-file}
GROUP_ENTRY="$MEDIA/deployment/configure-site.sh"
case "$SITE_CONFIG_MODE" in
  file) [[ -f "$GROUP_ENTRY" || -f "$MEDIA/deployment/configure.py" ]] ;;
  interactive) [[ -f "$GROUP_ENTRY" ]] || { echo "此介质不含交互入口，请选用文件模式或取得含向导的介质" >&2; exit 2; } ;;
  *) echo "SITE_CONFIG_MODE 请选择 file 或 interactive" >&2; exit 2 ;;
esac
OPS=$(mktemp -d "$ROOT/operations.XXXXXXXX")
KIT="$OPS/python"
mkdir "$KIT"
run() {
  local rc
  { date -u '+%FT%TZ'; printf ' %q' "$@"; printf '\n'; } >> "$OPS/commands.log"
  "$@" && rc=0 || rc=$?
  printf 'exit=%s\n' "$rc" >> "$OPS/commands.log"
  return "$rc"
}
run test "$(uname -s)/$(uname -m)" = Linux/x86_64
run docker version --format '{{.Server.Version}}'
run docker compose version
(cd "$MEDIA" && run sha256sum -c SHA256SUMS)
printf '%s  %s\n' 4528389ad17b746dbdceafd68a87ed73240ecf34a2f1bb8887c36aa92b59a6d6 "$PYTAR" | sha256sum -c -
run tar -xf "$PYTAR" -C "$KIT" --strip-components=1
(cd "$KIT" && run sha256sum -c SHA256SUMS)
run docker image load -i "$MEDIA/images.tar"
run docker image load -i "$KIT/python-3.11.17-linux-amd64.tar.gz"
run docker run --rm --pull never --network none "$PY_IMAGE" python --version
```

目标机最后一条命令应显示 `Python 3.11.17`。如果现场只缺 ClickHouse，把该镜像和同名 `.sha256` 放到同一目录，执行 `sha256sum -c clickhouse-23.8.16.16-linux-amd64.tar.sha256` 和 `docker image load -i clickhouse-23.8.16.16-linux-amd64.tar`。使用分组入口时，运行配置中的 context 须与本次镜像导入一致。下方命令从同包默认运行配置生成需要的副本；已有自己的完整副本可将 `SITE_RUNTIME_CONFIG` 设为其绝对路径。使用副本时，本指南后续所有直接调用 `initialize.sh` 或 `check-site.sh` 的命令也要末尾加 `"${SITE_RUNTIME_ARGS[@]}"`。

**首次建站。** 文件模式只用一个权限为 `0600` 的工作副本 `$INPUT`。进场前已经填好的 JSON 只作复制来源，用 `SITE_INPUT_FILE` 指定其绝对路径；没有预填文件时，在工作副本内填好参数和密码。交互模式直接回答向导，不准备输入文件或预填密码。两种填法都在保存后检查实际项目、端口和派生文件。仅含容器内监听的旧介质可部署同网应用，跨主机接入停在外部发布前。使用含同版且已经核对的 Kafka 公共监听覆盖文件的候选时，可在独立站按第 3 节启动；先从实际发布方网络按第 4 节核对 broker 通告地址和目标 Topic，再接业务发布者。

**配置中途停止后续接。** 保留原 `ROOT` 和上次的操作记录。文件模式把 `SITE_INPUT_FILE` 指向上次实际使用的私密副本（原 `$OPS/site-input.json`）。使用修订包时，把 `MEDIA` 指向新验过的介质目录。若 `$ROOT/site` 尚未生成，沿用原输入，核对同名容器、卷、网络及端口后再继续首次建站，本次记录写入新的 `$OPS`。若站点目录、初始化开始标记或同名资源已存在，停在归属和完成状态核对，保留已有配置、卷及回执。

```bash
[[ ! -e "$SITE" && ! -L "$SITE" ]]
SITE_RUNTIME_ARGS=()
default_runtime="$MEDIA/deployment/initialization-runtime.env"
if [[ -f "$default_runtime" ]]; then
  runtime=${SITE_RUNTIME_CONFIG:-$default_runtime}
  [[ "$runtime" = /* && -f "$runtime" ]]
  if [[ -z "${SITE_RUNTIME_CONFIG:-}" && "$(sed -n 's/^DOCKER_CONTEXT=//p' "$runtime")" != "$DOCKER_CONTEXT" ]]; then
    runtime="$OPS/initialization-runtime.env"
    awk -v ctx="$DOCKER_CONTEXT" '/^DOCKER_CONTEXT=/ {$0="DOCKER_CONTEXT=" ctx} {print}' "$default_runtime" > "$runtime"
  fi
  [[ "$(sed -n 's/^DOCKER_CONTEXT=//p' "$runtime")" = "$DOCKER_CONTEXT" ]]
  SITE_RUNTIME_ARGS=(--runtime-config "$runtime")
elif [[ -f "$GROUP_ENTRY" || -n "${SITE_RUNTIME_CONFIG:-}" ]]; then
  echo "请核对同版介质中的 initialization-runtime.env" >&2
  exit 1
fi
site_python() {
  docker --context "$DOCKER_CONTEXT" run --rm -i --pull never --platform linux/amd64 --network none --read-only \
    --user "$(id -u):$(id -g)" --mount "type=bind,src=$MEDIA,dst=$MEDIA,readonly" \
    --mount "type=bind,src=$ROOT,dst=$ROOT" "$PY_IMAGE" python -B "$@"
}
field() {
  site_python -c 'import json,sys
v=json.load(open(sys.argv[1]))
for key in sys.argv[2:]: v=v[key]
print(v)' "$@"
}
# 新站落位前须无同名资源。向导落位后，configured 的临时探针可能已创建本站网络或命名卷。
check_new_resources() {
  local phase=$1 kind names tagged resource logical labels containers
  local -a allowed
  [[ "$PROJECT" =~ ^[a-z0-9][a-z0-9_-]*$ ]] || return 1
  containers=$(docker ps -aq --filter "label=com.docker.compose.project=$PROJECT") || return 1
  [[ -z "$containers" ]] || { echo "项目 $PROJECT 已有容器，请核对来源" >&2; return 1; }
  for kind in volume network; do
    if [[ "$kind" = network ]]; then allowed=(default)
    else allowed=(pg-data ch-data redis-data zk-data zk-log zk-secrets kafka-data kafka-secrets); fi
    names=$(docker "$kind" ls --format '{{.Name}}') || return 1
    tagged=$(docker "$kind" ls --filter "label=com.docker.compose.project=$PROJECT" --format '{{.Name}}') || return 1
    while IFS= read -r resource; do
      [[ -n "$resource" ]] || continue
      [[ "$phase" = configured ]] || { echo "项目 $PROJECT 已有 $kind" >&2; return 1; }
      logical=${resource#"${PROJECT}_"}
      [[ "$resource" = "${PROJECT}_$logical" && " ${allowed[*]} " = *" $logical "* ]] || return 1
    done <<< "$tagged"
    for logical in "${allowed[@]}"; do
      resource="${PROJECT}_$logical"
      if grep -Fxq -- "$resource" <<< "$names"; then
        [[ "$phase" = configured ]] || { echo "同名 $kind $resource 已存在" >&2; return 1; }
        labels=$(docker "$kind" inspect --format '{{index .Labels "com.docker.compose.project"}}/{{index .Labels "com.docker.compose.'"$kind"'"}}' "$resource") || return 1
        [[ "$labels" = "$PROJECT/$logical" ]] || { echo "$resource 的 Compose 归属不符" >&2; return 1; }
      fi
    done
  done
}
check_new_ports() {
  local listeners published port kafka_port HTTP_PORT VIEWER_PORT
  local -a ports
  listeners=$(ss -H -ltn) || return 1
  published=$(docker ps --format '{{.Ports}}') || return 1
  HTTP_PORT=$(field "$1" http_port) || return 1
  VIEWER_PORT=$(field "$1" workbench_port) || return 1
  [[ "$HTTP_PORT" != "$VIEWER_PORT" ]] || return 1
  ports=("$HTTP_PORT" "$VIEWER_PORT")
  kafka_port=$(site_python - "$1" <<'PY'
import json, sys
with open(sys.argv[1]) as src:
    kafka = json.load(src).get("connections", {}).get("kafka", {})
if kafka.get("public_listener") is not None:
    if kafka.get("mode") != "bundled":
        raise SystemExit("开启 Kafka 宿主监听须显式选择 bundled")
    port = kafka["public_listener"]["port"]
    if type(port) is not int or not 1 <= port <= 65535:
        raise SystemExit("Kafka 宿主端口应为 1–65535 的整数")
    print(port)
PY
  ) || return 1
  if [[ -n "$kafka_port" ]]; then
    run test -f "$GROUP_ENTRY" || return 1
    run test -f "$MEDIA/deployment/site_kafka.py" || return 1
    run test -f "$MEDIA/deployment/compose.kafka-public.yaml" || return 1
    [[ "$kafka_port" != "$HTTP_PORT" && "$kafka_port" != "$VIEWER_PORT" ]] || return 1
    ports+=("$kafka_port")
  fi
  for port in "${ports[@]}"; do
    if awk -v p="$port" '$4 ~ (":"p"$") {busy=1} END {exit !busy}' <<<"$listeners" ||
       grep -Eq ":${port}->" <<<"$published"; then echo "宿主端口 $port 已有监听"; return 1; fi
  done
}
if [[ "$SITE_CONFIG_MODE" = interactive ]]; then
  run sh "$GROUP_ENTRY" --site "$SITE" "${SITE_RUNTIME_ARGS[@]}"
else
  INPUT="$OPS/site-input.json"
  input_source=${SITE_INPUT_FILE:-$MEDIA/deployment/site.example.json}
  [[ "$input_source" = /* && -f "$input_source" ]]
  run install -m 600 -- "$input_source" "$INPUT"
  if [[ -z "${SITE_INPUT_FILE:-}" ]]; then vi "$INPUT"; fi
  PROJECT=$(field "$INPUT" project)
  run check_new_resources empty
  run check_new_ports "$INPUT"
  if [[ -f "$GROUP_ENTRY" ]]; then
    run sh "$GROUP_ENTRY" --site "$SITE" --config "$INPUT" "${SITE_RUNTIME_ARGS[@]}"
  else
    # 旧介质的 configure.py 可能要求逐角色字段，只展开当前工作副本。
    run site_python - "$INPUT" "$MEDIA/deployment/site.example.json" <<'PY'
import json
import os
import secrets
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

path, template = map(Path, sys.argv[1:])
config = json.loads(path.read_text())
roles = config["credentials"]["database_roles"]
password = roles.get("owner")
if not isinstance(password, str) or not password:
    raise SystemExit("请填写 credentials.database_roles.owner")
# 部分介质按角色读取输入。只展开本轮私密副本，保留进场前的原文件。
defaults = json.loads(template.read_text())
fields = defaults["credentials"]["database_roles"]
if "reader" in fields:
    roles.update(dict.fromkeys(("reader", "writer", "ueba_owner", "ueba"), password))
if "lake_reader" in fields:
    lake_password = roles.get("lake_admin")
    bundled = defaults.get("connections", {}).get("clickhouse", {})
    connection = config.get("connections", {}).get("clickhouse", bundled)
    internal = connection.get("mode") != "existing" and all(
        connection.get(k) == bundled.get(k) for k in ("host", "port")
    )
    if lake_password is None and internal:
        lake_password = "Ch" + secrets.token_urlsafe(32)
    if not isinstance(lake_password, str) or not lake_password:
        raise SystemExit("请填写 credentials.database_roles.lake_admin")
    roles.update(dict.fromkeys(("lake_admin", "lake_reader", "lake_writer"), lake_password))
if "reader" in fields or "lake_reader" in fields:
    with NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as tmp:
        json.dump(config, tmp, ensure_ascii=False, indent=2)
        tmp.write("\n")
    os.replace(tmp.name, path)
PY
    run site_python "$MEDIA/deployment/configure.py" --config "$INPUT" --site "$SITE"
  fi
fi

# 后续一律按保存后的站点；后续登录与初始化要使用这里读回的项目和端口。
PROJECT=$(field "$SITE/site.json" project)
HTTP_PORT=$(field "$SITE/site.json" http_port)
VIEWER_PORT=$(field "$SITE/site.json" workbench_port)
if [[ -f "$GROUP_ENTRY" ]]; then
  run site_python - "$SITE" "$PROJECT" <<'PY'
import json, sys
from pathlib import Path
site = Path(sys.argv[1])
with (site / "receipts/site-ownership.json").open() as src:
    if json.load(src) != {"site": str(site), "project": sys.argv[2]}:
        raise SystemExit("保存站点与本次项目归属不一致")
PY
  run check_new_resources configured
else
  run check_new_resources empty
fi
run check_new_ports "$SITE/site.json"
COMPOSE_FILE_SITE="$MEDIA/deployment/compose.yaml"
select_compose() {
  local base dir selection exports override
  local -a files
  SITE_COMPOSE_FILES=()
  SITE_COMPOSE_ENV=
  [[ -f "$COMPOSE_FILE_SITE" ]] || return 1
  base=$(realpath "$COMPOSE_FILE_SITE") || return 1
  dir=$(dirname "$base") || return 1
  files=("$base")
  selection=$(mktemp -d "$OPS/compose.XXXXXXXX") || return 1
  exports="$selection/environment.sh"
  : > "$exports" || return 1
  if [[ -f "$dir/site_kafka.py" ]]; then
    [[ "$base" = "$dir/compose.yaml" ]] || return 1
    docker --context "$DOCKER_CONTEXT" run --rm --pull never --platform linux/amd64 \
      --network none --read-only --user "$(id -u):$(id -g)" \
      --mount "type=bind,src=$dir,dst=$dir,readonly" --mount "type=bind,src=$SITE,dst=$SITE,readonly" \
      --entrypoint python "$PY_IMAGE" -B "$dir/site_kafka.py" --site "$SITE" --compose-environment \
      > "$exports" || return 1
    override=$(unset SOCAI2_KAFKA_COMPOSE_OVERRIDE
      . "$exports" && printf '%s' "${SOCAI2_KAFKA_COMPOSE_OVERRIDE?}") || return 1
    if [[ -n "$override" ]]; then
      [[ "$override" = "$dir/compose.kafka-public.yaml" && -f "$override" ]] || return 1
      files+=("$override")
    fi
  else
    site_python -c 'import json,sys
with open(sys.argv[1]) as src:
    if json.load(src)["connections"]["kafka"].get("public_listener") is not None:
        sys.exit("本站启用了公共监听，原介质缺 site_kafka.py")' "$SITE/site.json" || return 1
  fi
  printf '%s\n' "${files[@]}" > "$selection/files" || return 1
  SITE_COMPOSE_ENV="$exports"
  SITE_COMPOSE_FILES=("${files[@]}")
}
dc() {
  local path
  local -a args=()
  (( ${#SITE_COMPOSE_FILES[@]} )) || return 1
  for path in "${SITE_COMPOSE_FILES[@]}"; do args+=(-f "$path"); done
  env -i HOME="$HOME" PATH="$PATH" DOCKER_CONFIG="${DOCKER_CONFIG:-$HOME/.docker}" \
    bash -c '. "$1" || exit 1; shift; exec "$@"' _ "$SITE_COMPOSE_ENV" \
    docker --context "$DOCKER_CONTEXT" compose -p "$PROJECT" --env-file "$SITE/compose.env" \
    "${args[@]}" "$@"
}
check_compose_origin() {
  local origin i path
  local -a actual
  origin=$(docker --context "$DOCKER_CONTEXT" inspect \
    -f '{{index .Config.Labels "com.docker.compose.project.config_files"}}' "$1") || return 1
  [[ "$origin" = /* && "$origin" != *, ]] || return 1
  IFS=, read -r -a actual <<<"$origin"
  (( ${#actual[@]} == ${#SITE_COMPOSE_FILES[@]} )) || return 1
  for i in "${!actual[@]}"; do
    [[ "${actual[i]}" = /* && -f "${actual[i]}" ]] || return 1
    path=$(realpath "${actual[i]}") || return 1
    [[ "$path" = "${SITE_COMPOSE_FILES[i]}" ]] || return 1
  done
}
run select_compose
run dc config --quiet
for path in site.json db-credentials.json clickhouse-access/lake_reader.env clickhouse-access/lake_writer.env; do
  run test "$(stat -c %a "$SITE/$path")" = 600
done
verify_input=()
if [[ "$SITE_CONFIG_MODE" = file ]]; then verify_input=("$INPUT"); fi
run site_python - "$MEDIA/deployment" "$SITE" "${verify_input[@]}" <<'PY'
import json
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from site_config import read_env
from site_update import baseline_and_desired, check_derived

site = Path(sys.argv[2])
applied, configured = baseline_and_desired(site)
if configured != applied:
    raise SystemExit("站点配置有尚未应用的修改")
check_derived(site, applied)
passwords = applied["credentials"]["database_roles"]
pg_password = passwords["owner"]
pg_keys = ("owner", "reader", "writer", "ueba_owner", "ueba")
lake_password = passwords["lake_admin"]
if not pg_password or any(passwords[k] != pg_password for k in pg_keys):
    raise SystemExit("PostgreSQL 五个角色未共用本站密码")
if not lake_password:
    raise SystemExit("缺少 ClickHouse 账号密码")
if len(sys.argv) == 4:
    supplied = json.loads(Path(sys.argv[3]).read_text())["credentials"]["database_roles"]
    if supplied.get("owner") != pg_password or supplied.get("lake_admin") not in (None, lake_password):
        raise SystemExit("保存的 PG 或 ClickHouse 密码与文件输入不符")
for role in ("lake_reader", "lake_writer"):
    connection = read_env(site, f"clickhouse-access/{role}.env")
    if (passwords[role] != lake_password or connection["CLICKHOUSE_PASSWORD"] != lake_password
            or connection["CLICKHOUSE_USER"] != applied["roles"][role]):
        raise SystemExit(f"ClickHouse 的 {role} 账号、密码或连接文件不一致")
print("站点配置、PG 和 ClickHouse 各账号的密码及连接文件核对通过")
PY
```

以上检查核对配置能被 Compose 和应用读取，尚需分别登录各依赖。继续按第 3–5 节操作。修改既有站点的普通参数时，编辑 `$SITE/site.json`，执行 `site_python "$MEDIA/deployment/configure.py" --site "$SITE" --apply`。成功后执行 `run select_compose` 和 `run dc config --quiet`，再重建受影响的应用。若手动 `--apply` 在保存前拒绝策略，你已编辑的 `site.json` 仍保留待修内容，应用使用的派生文件和 `receipts/applied-site.json` 仍是上次生效值。先记录原因，修正输入后再应用。这个入口会检查原密码并拒绝轮换。改用另一个已登记的模型别名时，还要对齐 `site.json` 的 `connections.llm_gateway` 和 `runtime["config/investigation-policy.toml"].model` 下的 `alias/protocol/schema_profile`，按第 5 节检查实际加载值。

<details>
<summary>带分组入口介质的配置顺序和通过条件</summary>

以上两种填法任选一种执行一次。保存前依次检查 PostgreSQL、Redis、ClickHouse、Kafka、生成模型以及启用的知识库和图数据库。保存后自动执行 `configured`。服务启动后再按下表核实真实连接。

**PostgreSQL 的两种选择**

- `existing` 用已有数据库。填 `connections.postgres.host/port/options.sslmode`、调查库 `database`、UEBA 库 `ueba_database` 和四个实际角色 `roles.reader/writer/ueba/ueba_owner`。新站只填一次 `credentials.database_roles.owner`，这四个外部账号须已使用该密码。检查器分别登录，以 `SELECT current_database(), current_user()` 核对四个身份；全部匹配才显示 `PASS PostgreSQL`。外部服务地址必须从探针容器和实际应用可达。新站需要导入客户端证书的接法尚未覆盖。
- `bundled` 由本站新建。沿用 `postgres:5432` 和默认库名，新站输入一次 PG 密码。尚未启动时显示 `PENDING PostgreSQL: not_started`；已启动但尚未初始化时显示 `not_initialized`。继续填写其余配置，按第 3 节启动、初始化后执行下表的存储检查。已有初始化开始标记而无完成标记时停止，保留该次记录。

**Redis 的两种选择**

- `existing` 用已有 Redis。填实际主机、端口、协议和一份 `credentials.redis_password`。按需填 ACL 用户名，确认两个不同的逻辑库，默认 Fusion 为 `2`、dispatcher 为 `3`。脚本按两条应用连接分别选择对应库并执行 `PING`，均成功才显示 `PASS Redis: Fusion and dispatcher`。若使用私有 CA，还须确认分组探针能读取证书。
- `bundled` 用本站 Redis。沿用 `redis:6379`，新站密码可手填，也可留空生成一次供两条连接共用。未启动时显示 `PENDING Redis: not_started`；启动后即可按第 4 节验证两条连接，无需等待 PG、ClickHouse 或 Kafka 初始化。

**ClickHouse 的两种选择**

- `existing` 使用后端提供的库。在 `connections.clickhouse.host/port` 填 Native 地址和端口，确认 `lake_database` 及 `roles.lake_reader/lake_writer` 两个不同的账号名。新站在 `credentials.database_roles.lake_admin` 填一次这两个账号已共用的密码。脚本以两个身份分别核对当前库和用户名；成功时显示 `PASS ClickHouse: reader` 和 `PASS ClickHouse: writer`，随后进入 Kafka 组。该检查只查询身份，不写湖表。
- `bundled` 使用内置 `clickhouse:9000`。新站可手填一份密码，或留空生成一份带 `Ch` 前缀的密码。尚未启动时显示 `not_started`，已运行但缺初始化完成记录时显示 `not_initialized`。应用账号准备好后按第 4 节核两次登录；混合站的库、账号及其他存储依赖均准备好后，用下表的 `storage` 检查读回。已有站点保留各账号原密码。给其他模块的两个连接文件见第 1 节。

**Kafka 怎么填（宿主监听已确定配置，介质待验收）**

两种填法使用同一组字段。文件模式编辑 `connections.kafka`，交互模式按 PostgreSQL、Redis、ClickHouse、Kafka 的顺序填写。以下是 Kafka 分组入口的配置约定。

| 选择 | 必填与默认 | 准备和检查 |
| --- | --- | --- |
| 本站新建，`mode=bundled` | `public_listener.advertised_host` 填发布方能访问的本站 IP 或主机名。监听地址 `public_listener.bind_address` 默认 `0.0.0.0`，宿主端口 `public_listener.port` 默认 `9092`。Fusion、UEBA 的 bootstrap 沿用 `kafka:9092` | 启动前核宿主端口空闲，并与本站调查 HTTP、4177 端口查重。依次启动 ZooKeeper、Kafka。四个 Topic 准备好后，在应用网络核这四个 Topic，再从发布方网络核 broker 通告地址和 `alerts.raw` 对应的输入 Topic，命令见第 4 节 |
| 复用已有服务，`mode=existing` | 填维护方提供的 `transport.KAFKA_BOOTSTRAP_SERVERS`。新站使用免认证的 `PLAINTEXT` 入口，`credentials.kafka` 保持 `{}`，省略 `public_listener` | 跳过本站 ZooKeeper、Kafka 的启动及 Kafka 的宿主端口占用检查。按应用实际配置核四个 Topic，再从发布方网络核告警输入 Topic |

两种选择都保存第 1 节的四个 Topic 和两个消费组。已有站点沿用原值。缺少 `mode` 和 `public_listener` 的原内置站继续使用容器内监听。新站显式启用公共监听时，有序使用同包的 `deployment/compose.yaml`、`deployment/compose.kafka-public.yaml`。缺覆盖文件即停。三个 `KAFKA_PUBLIC_*` 环境变量由站点配置派生，操作员只填 JSON 或回答提示。第 2 节的 `select_compose` 通过原 Compose 所在目录的同版 `site_kafka.py` 读取已应用的配置。每次选取的文件顺序保存在本次 `$OPS/compose.*/files`，相邻的环境文件只留在本站私密目录。

**生成模型怎么填**

Kafka 之后，文件和交互入口都先读 `model.api_base`（生成服务的 `/v1` 地址）、`model.served_model`（真实模型名）、`model.tokenizer_url` 和 `model.context_tokens`。然后选 LiteLLM 网关的归属。自建时从随包路由选已登记的别名。复用时填现有网关地址和它提供的别名。调查通过 `connections.llm_gateway.OPENAI_MODEL` 使用这个别名。

分组检查先解析调查策略，再从上游的 `/models` 核真实模型，用对应 tokenizer 核计量和窗口，最后从网关的 `/models` 核别名。新建内置网关尚未启动时，前两项仍要通过，网关一项显示 `PENDING`。网关就绪后执行下表的 `model` 检查，真实短句生成留到第 5 节。准备机已用替身核过这组调用顺序，现场包仍按第 3、5 节操作。

**可选知识配置**在生成模型组之后。文件模式用 `connections.knowledge`，默认值为 `{"enabled": false, "profile": null}`。要启用时设 `enabled=true`，把完整的原生 profile 作为 `profile` 的值。交互模式在“启用调查知识查询”处答 `y` 后填同一组参数。身份图在知识组之后独立选择，使用 `connections.graph`；两个开关都默认关闭。第 7 节列出各自要填的字段和检查命令。

**最后核调查预算和时限。** 在含保存前策略校验的介质中，文件输入与交互输入走同一保存流程。最后一次调整完成后，配置工具先把完整策略写成临时 TOML，用随包的同版本 `load_policy` 读取并校验，成功后才替换正式配置。零修改的更新直接沿用原文件。当前 1.42 交付包尚未包含这项修正。

- 出现 `policy.native_validation_failed` 时，检查输入中的 `runtime["config/investigation-policy.toml"]`，特别是最后调整的预算和时限。新装的目标 `$SITE` 尚未生成；通过交互或独立输入文件更新已有站点时，原主配置、派生文件和上次生效记录均保留。
- 出现 `policy.native_source_unavailable` 时，停在保存步骤，按第 2 节核验介质的 `SHA256SUMS`。解析器及告警、事件、Case 的三份输入定义都应来自同包的 `deployment/source/services/api/app/socai2/`。

分组认证失败也会在保存前停止。终端给出本次私密回执目录，`exit.tsv` 记录阶段和退出码。若失败发生在最后的 `configured-checks`，脚本已经在检查保存后的配置：有改动时已写入，零改时沿用原文件。查本次 `$SITE/receipts/site-check-*/` 中的 `exit.tsv` 和已生成的 `checks.tsv`。记录原因后，可按下表单独复查该阶段。

| 何时检查 | 命令 | 通过条件 |
| --- | --- | --- |
| 全套配置保存后 | 上述两种入口都会执行 `configured`；单独复查用 `run sh "$MEDIA/deployment/check-site.sh" --site "$SITE" "${SITE_RUNTIME_ARGS[@]}" --stage configured` | 配置、Compose 及可连接的依赖通过；待启动项留到对应阶段补验 |
| 存储就绪后 | `run sh "$MEDIA/deployment/check-site.sh" --site "$SITE" "${SITE_RUNTIME_ARGS[@]}" --stage storage` | PG、Redis、ClickHouse 应用身份和四个 Kafka Topic 通过，PG 另核拒收表的 Kafka 位点字段和写入权限 |
| 模型就绪后 | `run sh "$MEDIA/deployment/check-site.sh" --site "$SITE" "${SITE_RUNTIME_ARGS[@]}" --stage model` | 上游真实模型、网关别名、tokenizer 和窗口通过。只验连接时到此完成模型检查；另需验生成能力时再执行第 5 节的短句请求 |
| 知识配置已启用，要单独复核时 | `run sh "$MEDIA/deployment/check-site.sh" --site "$SITE" "${SITE_RUNTIME_ARGS[@]}" --stage knowledge` | 发送一条中性文本做 embedding，按保存的模型和维度核对响应，再 GET 已配置的 Qdrant 集合。维度及 Cosine 距离匹配才通过 |
| 身份图配置已启用，要单独复核时 | `run sh "$MEDIA/deployment/check-site.sh" --site "$SITE" "${SITE_RUNTIME_ARGS[@]}" --stage graph` | dispatcher 使用保存的专用连接，在 `neo4j` 库执行只读 `RETURN 1 AS ok`，返回一行整数 1 |
| 应用启动后 | `run sh "$MEDIA/deployment/check-site.sh" --site "$SITE" "${SITE_RUNTIME_ARGS[@]}" --stage services` | 依次实测已启用的知识、身份图，再验 HTTP、4177。遇到失败或待索引会停在该项。按第 5 节另做业务读回 |

记录每个阶段的实际结果。标记为待启动或待初始化的组件，在第 3 节完成准备后，按第 4 节用应用账号复核。

</details>

## 3. 填完立即测试，再启动基础服务

先定义两个命令。`probe` 用同版应用镜像、本站实际凭据和应用网络执行给定检查。`start_one` 只启动指定服务、等待就绪并打印状态。`run` 记录操作时间、命令和退出码，实际生效的参数从 `$SITE/site.json` 读回。文件模式另保存本批输入副本 `$INPUT`。

```bash
start_one() {
  run dc up -d --no-deps --no-build --pull never --wait --wait-timeout 240 "$1" &&
    run dc ps --all "$1"
}
probe() {
  local service=$1; shift
  run dc run --rm --no-deps -T --entrypoint python "$service" - "$@"
}
probe litellm <<'PY'
import json, os, urllib.request
e = os.environ
url = e["AISOC_LLM_API_BASE"].rstrip("/") + "/models"
model = e["AISOC_LLM_MODEL_DEEP"].removeprefix("openai/")
headers = {"Authorization":"Bearer " + e["OPENAI_API_KEY"]} if e.get("OPENAI_API_KEY") else {}
request = urllib.request.Request(url, headers=headers)
with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=12) as r:
    assert model in {row["id"] for row in json.load(r)["data"]}
PY
```

`pg_isready` 检查 PostgreSQL 能否接受连接。实际角色、密码、目标库和授权要在库及角色准备好后用第 4 节的命令验证。应用探测从容器网络执行，数据库和 Redis 的 `localhost` 指向调用方自己，外部服务应填可从调用方访问的主机名或 IP。

上游校验通过后，先确认本次选择的存储组合。

**按三个存储的实际归属选择一行。** 在站点 JSON 中显式填写 `connections.postgres.mode`、`connections.clickhouse.mode`、`connections.kafka.mode`。自建填 `bundled`，复用填 `existing`。Redis 独立选择，自建时按下方 Redis 命令启动并验证 `PING`。表中每个组件名对应下方的一段初始化命令。

| PostgreSQL | ClickHouse | Kafka | 本站按序启动的服务（不含 Redis） | 初始化步骤 |
| --- | --- | --- | --- | --- |
| 复用 | 复用 | 复用 | 无 | 由维护方备齐对象，直接到第 4 节核验 |
| 自建 | 复用 | 复用 | PostgreSQL | `postgres` |
| 复用 | 自建 | 复用 | ClickHouse | `clickhouse` |
| 复用 | 复用 | 自建 | ZooKeeper → Kafka | `kafka` |
| 自建 | 自建 | 复用 | PostgreSQL → ClickHouse | `postgres` → `clickhouse` |
| 自建 | 复用 | 自建 | PostgreSQL → ZooKeeper → Kafka | `postgres` → `kafka` |
| 复用 | 自建 | 自建 | ClickHouse → ZooKeeper → Kafka | `clickhouse` → `kafka` |
| 自建 | 自建 | 自建 | PostgreSQL → ClickHouse → ZooKeeper → Kafka | 三个目标均为空时，执行一次全量初始化 |

混合部署已有本地配置及回执检查记录，完整 Linux 实装仍待验证。取得交付说明明确支持该组合的同版介质后，再按表执行。`--help` 可以查参数名称，组合支持范围以交付版本为准。若选择两项自建，按表从左到右串行执行两个 `--component` 步骤。第一项成功退出并生成本站的完成记录后，再运行第二项。如果第一项先前已经完成，保留原记录和对象，直接执行剩余项，脚本会复核站点、组件模式及已完成目标的绑定。

- **后端已提供**的组件，直接执行第 4 节对应的应用连接检查。PG 的库、schema、角色及授权，ClickHouse 的表和读写身份，Kafka 的 Topic 和授权由对应管理员提前准备。
- **本站新建**的组件，按上表顺序运行下列对应的启动和就绪检查，再执行选定的初始化步骤。

**本站自建 PostgreSQL**

```bash
start_one postgres
run dc exec -T postgres sh -ec 'pg_isready -U "$POSTGRES_USER" -d postgres -t 5'
```

**本站自建 Redis**

```bash
start_one redis
run dc exec -T redis sh -ec 'test "$(redis-cli PING)" = PONG'
```

**本站自建 ClickHouse**

```bash
start_one clickhouse
run dc exec -T clickhouse sh -ec 'test "$(clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --query "SELECT 1")" = 1'
```

以下四条仅供本站自建 Kafka 使用。复用已有 broker 时跳过这四条，继续按本站组合选择初始化方式，Topic 在第 4 节核验。最后一条检查容器内监听。就绪后按本节组合表选择全量或 Kafka 单项初始化；发布方网络的检查见第 4 节。

```bash
start_one zookeeper
run dc exec -T zookeeper cub zk-ready localhost:2181 5
start_one kafka
run dc exec -T kafka kafka-broker-api-versions --bootstrap-server kafka:9092 >/dev/null
```

**以下初始化方式共用同一份运行配置。** 采用随包默认值时，直接执行下方对应命令。完整模板含 8 个初始化参数和 10 个分组检查参数，后者由对应组件使用。如果脚本在 `render-files` 报 `initialization.runtime` 或 `initialization.runtime.keys`，先记录错误并停止，检查有无未知、重复、空值或缺少的必填项。此时还没有执行建库、建 Topic 或写入初始化开始标记的步骤。使用同一固定版本的脚本和完整 `initialization-runtime.env`，不要删掉分组检查的网络或超时参数来绕过报错。

**PostgreSQL、ClickHouse、Kafka 三项全自建且为空。** 首次初始化执行下面四行。PG、ClickHouse 的读写身份和四个 Topic 在此步骤创建，PG 拒收字段、湖表约束、TTL、迁移记录及角色按同版定义核验。

```bash
run test ! -e "$SITE/receipts/initialization-start.json"
run test ! -e "$SITE/receipts/initialized.json"
run sh "$MEDIA/deployment/initialize.sh" --site "$SITE"
run test -s "$SITE/receipts/initialized.json"
```

**PostgreSQL 单项（表中选到 `postgres` 时执行）。**

首次安装时，按上面的命令启动本站 `postgres`，等 `pg_isready` 成功。调查库、UEBA 库以及 `roles.reader/writer/ueba_owner/ueba` 对应的四个角色必须尚未创建。脚本会在写库前核对站点目录、项目、实际 PG 容器和 Compose 文件来源。在本轮新站点执行下面两条命令。

```bash
run sh "$MEDIA/deployment/initialize.sh" --site "$SITE" --component postgres
run test -s "$SITE/receipts/postgres-initialized.json"
```

完成标记记录站点目录、项目名、调查库和 UEBA 库。接着按第 4 节用应用账号登录 PG。UEBA 的业务表迁移在第 5 节启动 UEBA 时执行。

**ClickHouse 单项（表中选到 `clickhouse` 时执行）。**

使用上面的 ClickHouse 命令启动服务，用管理员执行 `SELECT 1`。镜像已创建的空库可以直接用。目标 `lake_database` 必须没有表，`roles.lake_reader` 和 `roles.lake_writer` 对应的两个账号必须尚未创建。若已有表或账号，停止并核对目标。首次初始化执行下面两条命令。

```bash
run sh "$MEDIA/deployment/initialize.sh" --site "$SITE" --component clickhouse
run test -s "$SITE/receipts/clickhouse-initialized.json"
```

脚本会建湖表、应用迁移、校验约束和 TTL，再核对迁移记录和应用账号。完成标记与站点目录、项目名、湖库和两个账号绑定，只解除 ClickHouse 的待初始化状态。接着按第 4 节分别用调查读账号和 Fusion 写账号登录，核对当前库名和用户名。

**Kafka 单项（表中选到 `kafka` 时执行）。** 四个目标名称取自 `connections.kafka.topics`。分区数和副本数取自 `deployment/initialization-runtime.env`，默认 `KAFKA_PARTITIONS=1`、`KAFKA_REPLICATION_FACTOR=1`。本站 Compose 只有一个 broker，副本数保持 1。

先完成第 2 节的镜像及监听配置核对，再按上文依次启动本站 ZooKeeper 和 Kafka。脚本会核对实际 broker 容器归属和 Compose 来源，并列出已有 Topic。四个目标中只要一个已经存在，就在创建前停止并核对本站配置，保留已有 Topic 和消息。

```bash
run sh "$MEDIA/deployment/initialize.sh" --site "$SITE" --component kafka
run test -s "$SITE/receipts/kafka-initialized.json"
```

脚本逐个创建 Topic，用 `--describe` 核对名称、分区数和副本数，全部符合预期才写入本站完成标记，记录项目、站点目录、broker 和四个 Topic 名称。发布方还须按第 4 节从自己的网络查询 broker 和 Fusion 输入 Topic。已有告警沿原位点读回。

**混合站的完成条件。** 每个自建组件有独立的 `receipts/<组件>-initialization-start.json` 和 `receipts/<组件>-initialized.json`，其中组件名为 `postgres`、`clickhouse` 或 `kafka`。任一步失败即停止。如果开始与完成记录不成对、绑定目标不一致，或已完成组件改为复用，保留数据库、Topic、标记、回执和已生成的 `database-install.toml`，记录原因。不要重跑该项、跳到下一项或切换成全量初始化。

全部选定组件均完成且复用项、Redis 均就绪后，执行 `run sh "$MEDIA/deployment/check-site.sh" --site "$SITE" --stage storage`，检查应用账号、目标数据库及 Kafka 分区的 leader、同步副本。混合站按各组件的完成标记和这次连接检查验收。全站的 `receipts/initialized.json` 只在全量初始化时生成。

任一步失败时，查看终端提示的本次 `$SITE/receipts/initialize-shell.*/status` 及失败步骤的 `.err`。全量初始化若只有开始标记，也应停止并保留现场。PostgreSQL 建库与迁移源在 `deployment/source/deploy/database/` 和 `deployment/source/services/api/migrations/`，UEBA 镜像自带 Alembic 迁移。ClickHouse 建表源在 `deployment/source/services/api/clickhouse/`，迁移和结构定义在 `deployment/source/services/api/app/db/`。

## 4. 用应用账号验证存储

先用已就绪组件对应的下列命令测连接。取各应用实际加载的配置，只有拿到预期库名、用户名和权限才记为通过。元数据检查和登录探测均不写入测试告警。

<details>
<summary>PostgreSQL 应用账号检查</summary>

```bash
for svc in investigation-http fusion ueba; do
  printf 'CHECK PostgreSQL %s\n' "$svc"
  probe "$svc" "$svc" <<'PY'
import asyncio, os, sys
from urllib.parse import urlsplit, unquote
import asyncpg

async def check(key):
    url = os.environ[key].replace("postgresql+asyncpg://", "postgresql://", 1)
    parts = urlsplit(url)
    conn = await asyncpg.connect(url, timeout=6)
    try:
        actual = await conn.fetchrow("SELECT current_database(), current_user")
        assert tuple(actual) == (unquote(parts.path[1:]), unquote(parts.username))
        if key == "SOCAI2_CASE_DATABASE_URL":
            rows = await conn.fetch("""SELECT column_name, data_type, is_nullable,
                has_column_privilege(current_user, 'public.aisoc_dead_letters', column_name, 'INSERT')
                FROM information_schema.columns WHERE table_schema='public' AND table_name='aisoc_dead_letters'
                AND column_name IN ('topic_partition','kafka_offset')""")
            assert {tuple(r) for r in rows} == {("topic_partition","integer","YES",True),("kafka_offset","bigint","YES",True)}
    finally:
        await conn.close()
async def main():
    await check("DATABASE_URL")
    if sys.argv[1] == "investigation-http":
        await check("SOCAI2_CASE_DATABASE_URL")
    if sys.argv[1] == "ueba":
        await check("UEBA_DATABASE_MIGRATION_URL")
asyncio.run(main())
PY
done
```

</details>

<details>
<summary>Redis 双连接检查（Fusion 和 dispatcher）</summary>

复用已有 Redis 时直接运行本段。自建时先按第 3 节启动 Redis，确认容器内 `redis-cli PING` 返回 `PONG`，然后立即运行本段。Redis 不需要建表。两应用共用 `credentials.redis_password`；命名 ACL 用户另填 `connections.redis.username`。外部 `rediss` 若需自定义 CA，证书须在两个调用容器中均可从配置路径读取。

```bash
for svc in fusion dispatcher; do
  printf 'CHECK Redis %s\n' "$svc"
  probe "$svc" "$svc" <<'PY'
import os, sys
from pathlib import Path
from redis import Redis
url = os.environ["REDIS_URL"] if sys.argv[1] == "fusion" else Path("/run/secrets/analysis-redis-url").read_text().strip()
with Redis.from_url(url, socket_connect_timeout=5, socket_timeout=5) as client:
    assert client.ping() is True
    print(f"{sys.argv[1]} Redis PONG")
PY
done
```

两个服务各打印一行 `Redis PONG` 才通过。此步骤使用各自配置的逻辑库并验证连接，全程只发 `PING` 及驱动的连接初始化命令。若有一条失败，记录对应服务和退出码。

</details>

<details>
<summary>ClickHouse 两个应用账号检查（调查读、Fusion 写）</summary>

复用外部库时，先取得从应用网络可达的 **Native TCP** 主机、端口、库名和已开通的两个账号。填写 `connections.clickhouse.host/port`、`lake_database`、`roles.lake_reader/lake_writer`；新站将两账号已共用的密码填入 `credentials.database_roles.lake_admin`。内置默认 `clickhouse:9000`、库 `aisoc`。内置服务启动后先按第 3 节用管理员执行 `SELECT 1`，初始化创建应用账号后再运行下段。已有库和应用账号都就绪时可直接运行下段。

```bash
for svc in investigation-http fusion; do
  printf 'CHECK ClickHouse %s\n' "$svc"
  probe "$svc" "$svc" <<'PY'
import os, sys
from clickhouse_driver import Client
e = os.environ
c = Client(e["CLICKHOUSE_HOST"], port=int(e["CLICKHOUSE_PORT"]), database=e["CLICKHOUSE_DATABASE"],
           user=e["CLICKHOUSE_USER"], password=e["CLICKHOUSE_PASSWORD"], connect_timeout=5, send_receive_timeout=8)
try:
    expected = (e["CLICKHOUSE_DATABASE"], e["CLICKHOUSE_USER"])
    if c.execute("SELECT currentDatabase(), currentUser()") != [expected]:
        raise SystemExit("ClickHouse 返回的库名或账号与配置不符")
    print(f"PASS ClickHouse {sys.argv[1]}")
finally:
    c.disconnect()
PY
done
```

</details>

看到 `PASS ClickHouse investigation-http` 和 `PASS ClickHouse fusion` 两行才通过。查询分别使用调查 HTTP 的 `http.env`、Fusion 的 `fusion.env`，验证登录身份和目标库。内置空库初始化会执行湖表授权并读回两个账号名；外部库由维护方核对表授权。如已有共享行为回执，可沿原事件 ID 核 Fusion 入湖和 UEBA 基线。给其他模块使用的连接文件分别是 `$SITE/clickhouse-access/lake_reader.env` 和 `lake_writer.env`。

Kafka 内置时，按下列命令检查。外部 Kafka 在调用方同网的 Kafka 客户端执行同样的 `kafka-topics --describe --topic`，已部署的原站采用认证时加 `--command-config <客户端可读的认证配置>`，文件中的身份须与应用配置相符。每个 Topic 都应存在、分区数大于零、各分区有 leader 和非空 ISR（同步副本）。检查只读取元数据。

以下在内置 broker 容器中核四个 Topic。新站免认证，直接执行。已有站点使用认证时，先将 `KAFKA_CLIENT_CONFIG` 设为该容器内已有客户端配置文件的绝对路径。

```bash
broker=$(field "$SITE/site.json" connections kafka transport KAFKA_BOOTSTRAP_SERVERS)
describe_topic=(kafka-topics --bootstrap-server "$broker" --describe)
if [[ -n "${KAFKA_CLIENT_CONFIG:-}" ]]; then
  describe_topic+=(--command-config "$KAFKA_CLIENT_CONFIG")
fi
for key in alerts.raw alerts.fused raw_events ueba.anomalies; do
  topic=$(field "$SITE/site.json" connections kafka topics "$key")
  run dc exec -T kafka "${describe_topic[@]}" --topic "$topic"
done
```

**从发布方网络验证 Fusion 告警入口。** 自建站预期返回 `public_listener.advertised_host:port`（第 2 节），其中端口取 `public_listener.port`。发布方使用宿主端口，容器内的外部监听端口 `19092` 由 Compose 映射。收到 `kafka:9092` 或 `0.0.0.0` 作为跨主机通告地址时，记录结果并停止。复用已有 Kafka 时，从维护方取得本网络可达的免认证 broker 入口。原站已启用认证的，使用其既有客户端配置。

在发布方所在网络设置 `PUBLISHER_BOOTSTRAP` 为实际入口，`FUSION_INPUT_TOPIC` 取 `connections.kafka.topics["alerts.raw"]`（默认 `socai2.alerts.raw`）。使用发布方的 Kafka 客户端逐条执行；原站已启用认证时给两条命令均加上 `--command-config <客户端配置文件>`。

```bash
kafka-broker-api-versions --bootstrap-server "$PUBLISHER_BOOTSTRAP"
kafka-topics --bootstrap-server "$PUBLISHER_BOOTSTRAP" --describe --topic "$FUSION_INPUT_TOPIC"
```

第一条核 broker 返回的各地址从发布方可达；自建站应看到配置的实际主机名或 IP 和外部端口。第二条核目标 Topic、分区、leader 和同步副本。两条命令都只读元数据，已有告警沿原投递位点验收。

## 5. 验证调查模型，再逐个启动应用

内置网关先执行 `start_one litellm`。外部网关由其维护方运行。随后从 dispatcher 的网络执行下列测试，依次核策略、网关别名、同模型 tokenizer 和一次真实的中性短句推理。若已有租户配置了独立模型凭据，再核对其最终生效的地址、别名及身份。

<details>
<summary>展开调查别名和计量的可执行检查命令</summary>

```bash
probe dispatcher <<'PY'
import os, tomllib
from pathlib import Path
import httpx
e = os.environ
p = tomllib.loads(Path(e["SOCAI2_INVESTIGATION_POLICY"]).read_text())["model"]
assert (e["OPENAI_MODEL"],e["SOCAI2_MODEL_PROTOCOL"],e["SOCAI2_MODEL_SCHEMA_PROFILE"]) == (p["alias"],p["protocol"],p["schema_profile"])
with httpx.Client(timeout=10, trust_env=False) as c:
    r = c.get(e["OPENAI_BASE_URL"].rstrip("/")+"/models",headers={"Authorization":"Bearer "+e["OPENAI_API_KEY"]})
    r.raise_for_status()
    assert e["OPENAI_MODEL"] in {row["id"] for row in r.json()["data"]}
    t = p["tokenizer"]
    r = c.post(t["endpoint"],json={"model":t["served_model"],"prompt":"hello"})
    r.raise_for_status()
    data = r.json()
    assert type(data.get("count")) is int and data["count"] > 0 and data["max_model_len"] == p["context_tokens"]
    r = c.post(e["OPENAI_BASE_URL"].rstrip("/")+"/chat/completions",
               headers={"Authorization":"Bearer "+e["OPENAI_API_KEY"]},
               json={"model":e["OPENAI_MODEL"],"messages":[{"role":"user","content":"Reply with the single word OK."}],
                     "max_tokens":128,"temperature":0}, timeout=120)
    r.raise_for_status()
    assert (r.json()["choices"][0]["message"].get("content") or "").strip()
PY
```

</details>

共享队列启动消费者前，从本站配置读出应用实际使用的地址和组名。以下命令在部署机的同一终端执行。

```bash
broker=$(field "$SITE/site.json" connections kafka transport KAFKA_BOOTSTRAP_SERVERS)
fusion_group=$(field "$SITE/site.json" connections kafka groups fusion)
ueba_group=$(field "$SITE/site.json" connections kafka groups ueba)
```

在应用同网的 Kafka 客户端分别执行 `kafka-consumer-groups --bootstrap-server "$broker" --describe --group "$fusion_group"` 和同一命令的 `--group "$ueba_group"`。若使用单独的客户端终端，先将上面三个变量设为本站相同的值。自建 Kafka 可在本站用 `run dc exec -T kafka kafka-consumer-groups …` 执行。原站已启用认证时，两条命令均加 `--command-config <客户端可读的认证配置文件>`。保存两个组各分区的提交位点和积压，新站尚无组或提交时单独记录该状态。Fusion 常规告警消费者配置为 `latest`。有有效提交位点的分区从该位点续读；新消费组在没有提交位点的分区从当时的末端起读。若安排一条新的业务样本，应先确认 Fusion 已获得分区，再由发布方投递一次。已有告警沿原位点读回。独立裸 OCSF 入湖消费者按自己的 `initial_offset` 和组位点执行。启动 dispatcher 前，在调查库核对本站租户的 `socai2.analysis_tasks`，确认 `accepted/waiting/running` 任务应由本站接手。

```bash
start_one investigation-http
run dc exec -T investigation-http python -c "import urllib.request as u; assert u.urlopen('http://127.0.0.1:8000/readyz',timeout=5).status == 200"
start_one ueba
run dc exec -T ueba python -c "import urllib.request as u; assert u.urlopen('http://127.0.0.1:8004/readyz',timeout=5).status == 200"
start_one fusion
run dc exec -T fusion python -c "import urllib.request as u; assert u.urlopen('http://127.0.0.1:8003/readyz',timeout=5).status == 200"
start_one dispatcher
run test "$(docker inspect -f '{{.State.Status}}' "$(dc ps -q dispatcher)")" = running
start_one workbench
bind=$(field "$SITE/site.json" bind_address)
if [[ "$bind" = 0.0.0.0 ]]; then bind=127.0.0.1; fi
if [[ "$bind" = :: ]]; then bind=::1; fi
if [[ "$bind" = *:* ]]; then bind="[$bind]"; fi
HTTP="http://$bind:$HTTP_PORT"
VIEWER="http://$bind:$VIEWER_PORT"
for url in "$HTTP/readyz" "$HTTP/api/v1/socai2/alerts?limit=1" "$VIEWER/viewer/"; do
  code=$(run curl --noproxy '*' -fsS --max-time 12 -o /dev/null -w '%{http_code}' "$url")
  run test "$code" = 200
done
run dc ps --all
```

空库安装可用空告警列表核服务状态。业务验收从 Fusion 的实际输入 Topic 开始。标准告警流从 `connections.kafka.topics["alerts.raw"]` 取值，沿已接收消息的 Topic、分区、位点和已有回执，核告警、关联事件、Case 与调查 Run，并从调查 HTTP 和 4177 读回。现场选择裸 OCSF 入湖时按对应 ingress profile 的输入 Topic 核接收。已有告警不重发。六个应用的常规部署沿 Kafka 告警入口验证。源码另有独立的 `lake_alert_delivery` 进程，作用是把 ClickHouse 中选定的已有告警导入调查库。只有现场选用这一接入方式时，才按源码 `deploy/aisoc21/lake-alert-delivery-4c/delivery.example.json` 准备 `selection_profile_file`、`receive_profile_file`、`connection_file` 及实际租户范围，沿原告警查接收回执。测试样本由消息发布方准备。

以下脚本用同一 Case 分别从调查 HTTP 和工作台读取详情与调查列表。执行前设置 `CASE_BATCH` 为保存该案回执的**绝对路径**。

```bash
: "${CASE_BATCH:?填写已有单案回执所在目录}"
UPGRADE=$(mktemp -d "$SITE/receipts/case-check.XXXXXXXX")
export CASE_BATCH HTTP VIEWER UPGRADE
export CASE_PYTHON_IMAGE="$PY_IMAGE"
run bash "$KIT/case-readback.bash"
```

## 6. 清理服务与测试数据

**只清理本站六个应用。** 在刚才部署该站的同一终端执行预览。先核项目名、Compose 来源与本站 HTTP 配置挂载，再停止并移除所列容器。下面逐个比较容器记录的 Compose 文件数、顺序和实际路径。任何一项不符都停在预览。命令按已核的容器 ID 操作。PostgreSQL、Redis、ClickHouse、ZooKeeper、Kafka、卷和凭据会继续保留。

<details>
<summary>展开服务清理及清理后的核对命令</summary>

```bash
run dc ps --all
http_id=$(dc ps --all -q investigation-http)
test -n "$http_id"
config_src=$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/app/config"}}{{.Source}}{{end}}{{end}}' "$http_id")
test "$(realpath "$config_src")" = "$(realpath "$SITE/config")"
apps=(workbench dispatcher fusion ueba investigation-http litellm)
ids=()
for service in "${apps[@]}"; do
  cid=$(dc ps --all -q "$service")
  [[ -n "$cid" ]] || continue
  [[ "$cid" != *$'\n'* ]]
  label=$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}} {{index .Config.Labels "com.docker.compose.service"}}' "$cid")
  test "$label" = "$PROJECT $service"
  run check_compose_origin "$cid"
  ids+=("$cid")
  printf '%s\t%s\n' "$service" "$cid"
done
```

确认预览清单属于本站后，执行以下操作。缺少可证明归属的挂载或容器时，先保留清单核对。

```bash
(( ${#ids[@]} > 0 ))
run docker stop "${ids[@]}"
run docker rm "${ids[@]}"
remaining=$(dc ps --all -q "${apps[@]}")
run test -z "$remaining"
run dc ps --all postgres redis clickhouse zookeeper kafka
```

</details>

**业务测试数据按批清理。** 上述连通、计量及中性短句检查不会写告警、事件或 Case，配置及验收回执保留。实际投递过测试告警的批次，先准备**本站租户、唯一批次、以 `lyc` 开头的测试来源、实际对象 ID 与 Kafka Topic/分区/位点**。先预览相应 PG 行、湖记录和 Redis 键或成员的关联，再核是否关联其他批次或已有 Case。执行后按相同标识验证本批记录已移除、其他批次可读，保留 Kafka 消息及原消费位点。批次清单驱动的自动删除入口尚未验收，有此需求时停在预览。

## 7. 按需接知识库、图数据库和 SpiritHub

- **知识库**　基础安装默认关闭知识查询。启用时准备选定的原始文件、校验值和租户，或复用 PG 已保存的完整正文分块。知识管理服务负责导入和索引，dispatcher 在调查时查询。两端要使用同一份知识配置、同一个 PG 租户和向量集合。
- **身份图**　启用时复用现场的 Neo4j 服务。节点、关系及属性定义随包放在 `deployment/source/schemas/graph-schema.yaml`。图数据维护方按该定义准备租户数据和约束。部署脚本只配置读取连接。
- **SpiritHub**　调查侧交接 `deployment/openapi.json`、租户和平台 API 容器可达的调查 HTTP Origin。平台后端的 `.env` 填 `SPIRITHUB_SOC_HTTP_BASE_URL` 和 `SPIRITHUB_SOC_TENANT_ID`，Origin 只含协议、主机、端口。按 `SPIRITHUB_SOC_HTTP_SECRETS_HOST` 将 `users.json` 挂到 `SPIRITHUB_SOC_HTTP_CREDENTIALS_FILE`，绑定 `local_user_id/upstream_user_id/tenant_id/token`。采用可信转发时，`SPIRITHUB_SOC_HTTP_TRUSTED_READS=true`，`SPIRITHUB_SOC_HTTP_TRUSTED_ORIGIN` 与 base URL 相同。在平台 API 的网络执行 `curl -fsS "$SOC_ORIGIN/readyz"`（`SOC_ORIGIN` 取刚配置的 Origin），再用已绑定用户经平台读 `GET /api/v1/socai2/alerts?limit=1`，已有告警时核其 ID。


### 配置知识查询

知识配置组已通过本地配置和替身验证，现场仍需核实 embedding 与 Qdrant 的真实连接。使用第 2 节的文件或交互入口时，在生成模型配置之后选择是否启用知识查询。关闭时跳过这一组。开启时填写下列参数。

| 配置位置 | 怎么填 |
| --- | --- |
| `connections.knowledge.profile` | 文件模式以内联 JSON 填**完整**配置。可从同包 `deployment/source/deploy/local-investigation/knowledge-profile.json` 复制其结构，保留检索用途等必需字段，替换其中的示例地址、集合和密钥路径。交互模式会带出检索默认值 |
| `profile.embedding` | 本站 vLLM 填 `protocol="openai"`、完整 `url`（以 `/v1/embeddings` 结尾）、服务对外的 `model`、正整数原生 `dimension` 和 `options={}`。无需 embedding 密钥。维度未知时先从模型方取得，或先关闭知识建站，再用下方首次测量命令确认 |
| `profile.vector` | 必填现场 Qdrant 的 `url` 和 `collection`。无鉴权填 `api_key_file=null`。有鉴权时先将真实 key 预置在 `$SITE/config/` 内、确保应用运行身份可读，再填对应容器路径，例如 `/app/config/qdrant-key`。新站可先保持关闭，生成站点后放好 key，再通过同一入口启用 |
| 超时和历史同步 | embedding 和 Qdrant 分别使用各自 profile 的 `timeout_seconds`。新建配置保留 `history` 时，将 `sync_after_adopted_triage` 设为 `false`，需要自动同步时再显式启用 |

**填完怎么验。** 保存前，脚本先用一条中性文本调用 embedding，再向 Qdrant 请求指定集合。返回模型、维度和集合空间匹配时通过。只有集合返回 404 时，脚本显示 `pending_index`，允许保存配置，待知识管理端建立索引。其他错误停在保存前。已有集合的维度或距离不匹配时，保留现有配置和集合。

保存后自动执行的 `configured` 阶段，对知识项只读取原生 profile 及配置的 key。显式运行第 2 节的 `knowledge` 或 `services` 阶段，才会用已保存的配置再做一次 embedding 和集合查询。此时 `pending_index` 对应退出码 `3`；`services` 在该项停下，后面的 HTTP 和 4177 检查还未执行。关闭的知识项或没有 `connections.knowledge` 的旧站会跳过此项。

**交给知识管理端。** 配置入口将 `$SITE/config/knowledge-profile.json` 挂载为 dispatcher 的 `/app/config/knowledge-profile.json`，并派生 dispatcher 的开关、profile 路径和所需的服务主机允许名单。外部知识管理端使用同一文件，设置自己的 `SOCAI2_KNOWLEDGE_PROFILE`、PG、租户、允许名单及 Qdrant key 挂载。部署方运行 `sha256sum "$SITE/config/knowledge-profile.json"`，管理方在其运行环境执行 `sha256sum "$SOCAI2_KNOWLEDGE_PROFILE"`，确认两个摘要相同后再做文档导入。已有站点没有知识组时沿用原手工文件及环境；已有组零改保留原文件字节，关闭知识时保留文件和集合。

### 配置身份图查询

使用含图配置组的介质时，第 2 节的交互入口会在知识组之后询问“启用调查身份图查询”。默认答 `n` 即可跳过。答 `y` 后填下表四项。一次交齐参数时，把 `connections.graph.enabled` 设为 `true`，将这四项作为 JSON 对象填入 `connections.graph.profile`。新站关闭时使用 `{"enabled": false, "profile": null}`。

| 字段 | 怎么填 |
| --- | --- |
| `uri` | 必填。使用从本站应用网络可达的 Neo4j 驱动地址，例如 `bolt://graph.example:7687`。按服务方提供的协议和端口填写，账号、密码放在后两项 |
| `username`、`password` | 填现场已有 Neo4j 账号和实际密码。脚本沿用这份密码 |
| `database` | 填 `neo4j`。当前身份图读取器支持这个库名 |

**保存与检查。** 启用时，向导和文件模式都先用专用只读会话执行一次 `RETURN 1 AS ok`。只有返回一行整数 1 才继续保存。连接失败时会停在图配置步骤，保留原有效配置。保存后，宿主文件是 `$SITE/dispatch-secrets/identity-graph.json`（权限 `0600`），dispatcher 从 `/run/secrets/identity-graph.json` 读取。图开关和路径由分组入口派生。

```bash
run test "$(stat -c %a "$SITE/dispatch-secrets/identity-graph.json")" = 600
run sh "$MEDIA/deployment/check-site.sh" --site "$SITE" --stage graph
```

自动 `configured` 阶段对图项只核文件和权限。以上 `graph` 命令与完整的 `services` 阶段会实际登录，查询总时限沿用调查策略的 `query_transport.query_timeout_seconds`。未启用或没有 `connections.graph` 的站点会跳过图项。已有组关闭后保留连接文件，未改配置时保留密码及文件字节。原手工站点沿用原文件和 dispatcher 的 `SOCAI2_SOURCE_GRAPH_ENABLED`、`AISOC_IDENTITY_GRAPH_CONFIG_FILE`，登录可用下方手工命令。

**验证租户关系。** 登录通过后，请图数据维护方给出一个已知的“租户、账号、预期关联身份”组合。若现场已部署平台身份图 API，在平台进程只读挂载同一份受控文件，并将其容器内路径填入 `AISOC_IDENTITY_GRAPH_CONFIG_FILE`。用该租户已有的平台认证访问 `GET /api/v1/graph/identity-context`，传入 `accounts` 和 `tenant_id`。该接口属于外部平台。下面的 `PLATFORM_ORIGIN` 取平台实际地址，`PLATFORM_CURL_CONFIG` 为已有的私密认证配置，`GRAPH_TENANT` 和 `GRAPH_ACCOUNT` 取上述已知样本。

```bash
run curl -fsS --config "$PLATFORM_CURL_CONFIG" --get \
  "${PLATFORM_ORIGIN%/}/api/v1/graph/identity-context" \
  --data-urlencode "accounts=$GRAPH_ACCOUNT" --data-urlencode "tenant_id=$GRAPH_TENANT" \
  --output "$OPS/identity-graph-readback.json"
```

在本站私密回执中核返回的 `tenant_id`，并在 `identities` 中比对预期关联。查空时记录“关系未验证”。

<details>
<summary>可选服务的现场检查命令</summary>

以下手工步骤适用于首次确定 vLLM 的维度，或维护原来单独管理 profile 的站点。已由配置入口生成 profile 的站点，通过第 2 节的 `knowledge` 阶段复核。原站使用自定义挂载位置时，沿用部署记录中的实际文件和 dispatcher 的 `SOCAI2_KNOWLEDGE_PROFILE`。

```bash
PROFILE="$SITE/config/knowledge-profile.json"
if [[ ! -e "$PROFILE" ]]; then
  run install -m 600 "$MEDIA/deployment/source/deploy/local-investigation/knowledge-profile.json" "$PROFILE"
  vi "$PROFILE"
fi
```

**首次接入本站 vLLM，测量原生维度。** 仅在为新集合准备 profile 时执行下面的命令。填 `embedding.protocol="openai"`、`embedding.options={}`、完整的 `/v1/embeddings` 地址和服务对外的模型名。本站内网 API 免认证。这条固定 OpenAI 格式的请求用一条中性文本实测维度，只打印长度。将结果填入新 profile 的 `embedding.dimension`；已有 profile 或集合直接做下方的复核。

```bash
probe dispatcher <<'PY'
import json, math
from pathlib import Path
import httpx

cfg = json.loads(Path("/app/config/knowledge-profile.json").read_text())["embedding"]
if cfg.get("protocol") != "openai" or cfg["options"] != {}:
    raise SystemExit("首次探测仅适用于本站 vLLM：protocol 填 openai，options 填 {}")
with httpx.Client(timeout=cfg["timeout_seconds"], trust_env=False) as client:
    r = client.post(cfg["url"], json={"model": cfg["model"], "input": ["offline deployment check"],
                                      "encoding_format": "float"})
    r.raise_for_status()
    body = r.json()
assert body["model"] == cfg["model"] and len(body["data"]) == 1
row = body["data"][0]
vector = row["embedding"]
assert type(row["index"]) is int and row["index"] == 0
assert isinstance(vector, list) and vector and any(vector)
assert all(type(v) in (int, float) and math.isfinite(v) for v in vector)
print("embedding.dimension =", len(vector))
PY
```

**复核已有 profile，核对保存的维度。** 保留原文件，用 dispatcher 镜像中的知识客户端读取它：`openai` 使用 profile 中的 OpenAI 兼容接口，`ollama` 使用 Ollama 接口并沿用原 `options`；旧 profile 省略协议时按 Ollama 处理。显式 `openai` 需要带双协议客户端的镜像。

```bash
probe dispatcher <<'PY'
import asyncio
import os
from app.socai2.knowledge_config import load
from app.socai2.knowledge_vectors import Vectors

if not os.environ.get("SOCAI2_KNOWLEDGE_PROFILE"):
    raise SystemExit("请先按原站记录确认并配置 dispatcher 的 SOCAI2_KNOWLEDGE_PROFILE")
profile, _ = load()
asyncio.run(Vectors(profile).embed(["offline deployment check"]))
print("PASS：服务返回的模型与配置一致，向量维度与已保存的", profile.embedding.dimension, "一致")
PY
```

`embed` 按 profile 发送一次请求，逐条比较返回模型、向量数量及 `len(vector) == profile.embedding.dimension`，并检查数值有限且向量非零。任一检查失败，命令以非零状态退出，停止索引并保留原 profile 和集合。确认更换了模型或权重时，即使维度相同，也用 PG 原文分块重建新集合。

准备机已用 HTTP 测试替身检查 Ollama 和 OpenAI 兼容协议；现场 vLLM 的实连、索引与查询须分别验收。知识导入由现场的知识管理服务提供，基础 11 个服务的 Compose 不含这个 API。确认知识管理服务和 dispatcher 均使用支持所选协议的客户端、能读取同一份 profile 后，用知识管理服务的 `POST /api/v1/kb/ingest` 写入一份中性原文，取返回的分块 ID 列表作为 `POST /api/v1/kb/index` 的 `document_ids`。在已建集合上执行下列只读检查。带知识配置组的站点统一使用 `connections.knowledge.enabled` 控制查询。原手工站点沿用已核的 dispatcher 开关和 profile 路径（`SOCAI2_SOURCE_KNOWLEDGE_ENABLED`、`SOCAI2_KNOWLEDGE_PROFILE`）。最后通过一次同租户调查知识查询，核对命中分块和 PG 的 `content_hash`。

```bash
probe dispatcher <<'PY'
import json, os
from pathlib import Path
from urllib.parse import quote
import httpx

p = json.loads(Path(os.environ["SOCAI2_KNOWLEDGE_PROFILE"]).read_text())
v = p["vector"]
headers = {"api-key": Path(v["api_key_file"]).read_text().strip()} if v["api_key_file"] else {}
url = v["url"].rstrip("/") + "/collections/" + quote(v["collection"], safe="")
with httpx.Client(timeout=v["timeout_seconds"], trust_env=False) as client:
    r = client.get(url, headers=headers)
    r.raise_for_status()
    shape = r.json()["result"]["config"]["params"]["vectors"]
assert shape["size"] == p["embedding"]["dimension"] and shape["distance"] == "Cosine"
PY
```

没有图配置组的原手工站点，先确认 dispatcher 已设置指向专用文件的 `AISOC_IDENTITY_GRAPH_CONFIG_FILE`，再执行下面的登录检查。

```bash
probe dispatcher <<'PY'
import asyncio
from app.db.neo4j import get_identity_read_session

async def check():
    async with get_identity_read_session() as session:
        result = await session.run("RETURN 1 AS ok")
        record = await result.single()
        assert record and record["ok"] == 1

asyncio.run(check())
PY
```

</details>

## 8. 版本升级

本节命令适用于本站运行 PostgreSQL、Redis、ClickHouse、ZooKeeper、Kafka 及内置 LiteLLM 的站点，切换六个应用的镜像。复用外部基础服务或外部 LiteLLM 的站点需要按本站的实际服务清单升级，这组六应用命令不适用。升级前先核五项基础服务、持久挂载、原密码文件及两个 Kafka 组的位点。沿用现场实际使用的站点目录及有序 Compose 文件清单。原站只有基础文件时继续使用原文件。打开公共监听的站点，启动、核对和清理必须使用部署记录中的基础文件与 Kafka 覆盖文件。镜像核验按每个服务的**标签、平台、OCI 镜像清单摘要和配置摘要**对应起来，兼容 Docker 26 和 29。

<details>
<summary>展开切换六个镜像、启动前后核对的命令</summary>

将 `SITE` 和 `ROOT` 设为已有站点目录及其父目录，`MEDIA`、`KIT` 取第 2 节导入的新介质和已核 Python 工具目录。`COMPOSE_FILE_SITE` 填该站部署记录中的原基础 Compose 文件绝对路径。新镜像介质和原 Compose 可以位于不同目录。复用第 2 节的 `select_compose`、`check_compose_origin`、`dc`、`site_python`、`field`、`start_one` 函数，升级记录目录 `OPS` 应位于该站点的 `ROOT` 下。下面使用本交付的六行镜像对照表。

```bash
PROJECT=$(field "$SITE/site.json" project)
: "${COMPOSE_FILE_SITE:?原站点 Compose 文件绝对路径}"
run select_compose
run dc config --quiet
kept_snapshot() {
  local svc cid
  for svc in postgres redis clickhouse zookeeper kafka; do
    cid=$(dc ps -q "$svc") || return 1
    [[ -n "$cid" && "$cid" != *$'\n'* ]] || return 1
    check_compose_origin "$cid" || return 1
    printf '%s\n' "$svc" || return 1
    docker inspect -f '{{.Id}} {{.Image}} {{.State.StartedAt}}' "$cid" || return 1
    docker inspect -f '{{range .Mounts}}{{println (json .Type) (json .Source) (json .Destination)}}{{end}}' "$cid" |
      LC_ALL=C sort || return 1
  done
}
(set -C; run kept_snapshot > "$OPS/infra.before")
IMAGE_TABLE="$KIT/r2-app-images.tsv"
run test "$(wc -l < "$IMAGE_TABLE")" -eq 6
(cd "$MEDIA" && run sha256sum -c SHA256SUMS)
(cd "$KIT" && run sha256sum -c SHA256SUMS)
printf '%s  %s\n' \
  20bde1140f589faeed97ac64caf434586351ee80daffdc5f94835a94380567c5 "$MEDIA/manifest.json" \
  616f56748160606a2dad68b62c9c0639003753d84e70b15bd372b3e352d67221 "$MEDIA/images.tar" \
  fac391ff9409d38911831c39e5f7ba0498e65a6576ff25611b8a7cd91bf44128 "$IMAGE_TABLE" | sha256sum -c -
while IFS=$'\t' read -r svc tag plat config_id manifest_id; do
  actual=$(docker image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' "$tag")
  [[ "$actual" = "$config_id $plat" || "$actual" = "$manifest_id $plat" ]]
  printf '%s\t%s\n' "$svc" "$tag"
done < "$IMAGE_TABLE"
run cp -p "$SITE/site.json" "$OPS/before-upgrade.json"
vi "$SITE/site.json"
run site_python "$MEDIA/deployment/configure.py" --site "$SITE" --apply
run select_compose
run dc config --quiet
```

在 `vi` 里，仅将 `runtime["compose.env"]` 中 `IMG_LITELLM / IMG_INVESTIGATION_HTTP / IMG_UEBA / IMG_FUSION / IMG_DISPATCHER / IMG_WORKBENCH` 改为表中各自的标签。启动前核对主配置的其他值和 Compose 生效标签。

```bash
run site_python - "$OPS/before-upgrade.json" "$SITE/site.json" "$MEDIA/manifest.json" <<'PY'
import json, sys
with open(sys.argv[1]) as f: before = json.load(f)
with open(sys.argv[2]) as f: after = json.load(f)
with open(sys.argv[3]) as f: images = json.load(f)["images"]
for name in ("litellm", "investigation-http", "ueba", "fusion", "dispatcher", "workbench"):
    before["runtime"]["compose.env"]["IMG_" + name.upper().replace("-", "_")] = images[name]["tag"]
assert before == after, "发现六个镜像以外的配置变动"
PY
run dc config --format json | site_python -c 'import json,sys
with open(sys.argv[1]) as f: images=json.load(f)["images"]
services=json.load(sys.stdin)["services"]
for name in ("litellm","investigation-http","ueba","fusion","dispatcher","workbench"):
    assert services[name]["image"].removeprefix("docker.io/") == images[name]["tag"].removeprefix("docker.io/")
    print(name, "Compose 标签通过")' "$MEDIA/manifest.json"
checked_start() {
  local svc=$1 row tag plat config_id manifest_id cid actual used id state
  row=$(awk -F '\t' -v s="$svc" '$1==s {print; n++} END {if(n!=1) exit 1}' "$IMAGE_TABLE") || return 1
  IFS=$'\t' read -r svc tag plat config_id manifest_id <<<"$row"
  start_one "$svc" || return 1
  cid=$(dc ps -q "$svc") || return 1
  [[ -n "$cid" && "$cid" != *$'\n'* ]] || return 1
  actual=$(docker inspect --format '{{.Config.Image}} {{.Image}} {{.State.Status}}' "$cid") || return 1
  read -r used id state <<<"$actual"
  [[ "$state" = running && "${used#docker.io/}" = "${tag#docker.io/}" && ( "$id" = "$config_id" || "$id" = "$manifest_id" ) ]]
}
```

依照第 5 节顺序逐项执行 `checked_start litellm`、`checked_start investigation-http`、`checked_start ueba`、`checked_start fusion`、`checked_start dispatcher`、`checked_start workbench`。网关启动后先测别名、计量和中性短句。启动消费者前核原组位点，启动调度前核待执行任务。最后按照第 5 节读回已有告警和 Case，核各站原凭据文件的校验值、Fusion 与 UEBA 的分区提交位点、四个 Topic 的分区末端。消费组尚未提交位点时，保留分区记录中的 `-`。

升级前后的五个基础容器按服务一一对应。上面的 `kept_snapshot` 记录每个容器的 ID、镜像和启动时间，并在该容器内按类型、来源和目标排序挂载项。挂载的显示顺序可以变化。同一站点中断后续验时，沿用当时保存的验前快照。

```bash
run dc ps --all
(set -C; run kept_snapshot > "$OPS/infra.after")
run cmp "$OPS/infra.before" "$OPS/infra.after"
```

</details>
