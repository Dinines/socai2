# socai2 离线部署指南

**1.2 昇腾旧站重装**　按[专用清理清单](ascend-1.2.md#clean-install)退役旧版，再使用 `site-ascend.example.json` 和独立空库。本次不保留旧版和历史业务数据。通用的原地升级、仅卸载应用及保留旧库流程不适用于本次重装。

适用于 Linux x86-64 的全新站点。本文以基础服务全部自建为例，现场需要 Docker Engine、Docker Compose v2、Bash 和 `curl`。Python 由随附镜像提供。在同一 Bash 会话按顺序执行，每步成功再继续，并保存命令、非敏感参数、时间和退出码。

早期介质做过全新安装及接口读回。1.2 的新装、升级、实际模型生成和案件交付分别验收，历史批次不替代本次现场验证。

## 1. 准备离线介质

拿到完整离线包的现场直接使用下方目标机步骤。自行制包的准备机须具备本次发布方交付的完整、同版源码及其固定版本。GitHub 上的安装文档可单独更新，文档提交不标识完整制包源码。准备机从本次交付的固定提交检出完整项目，使用该提交的打包器、应用源码和已固定版本的第三方镜像。在准备机设置 `deploy/offline/images-socai2.toml` 所需的源码位置和版本，随后运行：

```bash
python3 deploy/offline/package_images.py --config deploy/offline/images-socai2.toml --with-infrastructure
```

目标机的完整套件在业务介质外同时供应下文所列 Python 工具包、知识原件和 Qdrant 镜像。这条制包命令生成业务镜像及安装文件。对命令输出的包目录运行 `python3 deploy/offline/package_images.py --verify "$BUNDLE"`，其中 `BUNDLE` 是该目录的绝对路径。交付完整目录、Python 3.11.17 amd64 离线工具包及其交付校验值。完整目录包括 `manifest.json`、`SHA256SUMS`、`images.tar`、`litellm-offline.env` 和 `deployment/`。11 个服务是 PostgreSQL、Redis、ClickHouse、ZooKeeper、Kafka、LiteLLM、调查 HTTP、UEBA、Fusion、dispatcher 和工作台。可选的 Qdrant 镜像和 Compose 在 `knowledge/qdrant/`。生成模型、embedding 模型、外部 Neo4j 和知识管理服务由现场另行配置。

目标机将交付的外层 `.tar` 和同名 `.tar.sha256` 保存在同一目录。本次交付文件为 `socai2-offline-amd64-20261202.tar` 和 `socai2-offline-amd64-20261202.tar.sha256`。解包顶层为 `socai2-offline-amd64/`，其中 `START-HERE.md` 说明套件布局，`delivery.json` 记录本次交付的来源与摘要。下方命令先核外层摘要，再解压到新建的专属目录，并核包内总清单。此处的 `ROOT` 是新站点的专用目录，和介质分开。每套站点使用不同的项目名、目录、发布端口、来源命名空间和调度命名空间。共享 Kafka 时还需分别指定 Topic 和消费组。

```bash
set -euo pipefail
set +x
umask 077
read -r -p '收到的外层 .tar 文件绝对路径: ' ARCHIVE
read -r -p '供解包使用的新目录绝对路径: ' EXTRACT
[[ "$ARCHIVE" = /*.tar && "$EXTRACT" = /* && -f "$ARCHIVE" && -f "$ARCHIVE.sha256" ]]
archive_name=$(basename -- "$ARCHIVE")
(cd -- "$(dirname -- "$ARCHIVE")" && sha256sum -c --strict -- "$archive_name.sha256")
mkdir -m 700 -- "$EXTRACT"
tar -xf "$ARCHIVE" -C "$EXTRACT"
ROOTKIT=$(cd -- "$EXTRACT/socai2-offline-amd64" && pwd -P)
(cd -- "$ROOTKIT" && sha256sum -c --strict SHA256SUMS)
MEDIA="$ROOTKIT/socai2-media"
PYTAR="$ROOTKIT/socai2-python-3.11.17-linux-amd64-offline-v2.tar"
read -r -p '新站点根目录绝对路径: ' ROOT
[[ "$ROOT" = /* && -d "$MEDIA" && -f "$PYTAR" ]]
MEDIA=$(cd "$MEDIA" && pwd -P)
mkdir -m 700 -- "$ROOT"
ROOT=$(cd "$ROOT" && pwd -P)
SITE="$ROOT/site"; DEP="$MEDIA/deployment"; OPS="$ROOT/install-log"; KIT="$OPS/python"
mkdir -p "$KIT"
unset DOCKER_HOST DOCKER_TLS_VERIFY DOCKER_CERT_PATH DOCKER_API_VERSION
export DOCKER_CONTEXT=default
[[ "$(docker context inspect default --format '{{.Endpoints.docker.Host}}')" = unix://* ]]
test -s "$DEP/compose.postgres-public.yaml"
test -s "$DEP/initialize.sh"
test "$(uname -s)/$(uname -m)" = Linux/x86_64
docker version --format '{{.Server.Version}}'
docker compose version
(cd "$MEDIA" && sha256sum -c SHA256SUMS)
PYSHA=$(awk -v f="$(basename -- "$PYTAR")" '$2 == f {print $1; n++} END {if (n != 1) exit 1}' "$ROOTKIT/SHA256SUMS")
[[ "$PYSHA" =~ ^[[:xdigit:]]{64}$ ]]
printf '%s  %s\n' "$PYSHA" "$PYTAR" | sha256sum -c -
tar -xf "$PYTAR" -C "$KIT" --strip-components=1
(cd "$KIT" && sha256sum -c SHA256SUMS)
docker image load -i "$MEDIA/images.tar"
docker image load -i "$KIT/python-3.11.17-linux-amd64.tar.gz"
PY_IMAGE=socai2-offline/python:3.11.17-amd64
docker run --rm --pull never --network none "$PY_IMAGE" python --version
```

核对版本显示 `Python 3.11.17`。核对包内 `deployment/README.md` 和交付清单使用同一版。查看 `ss -ltn`、`docker ps --format '{{.Names}} {{.Ports}}'` 和 `docker compose ls -a`，另用 `docker volume ls`、`docker network ls` 排除新项目的同名资源。如果端口已占用，在站点配置中选另一个空闲宿主端口并记录最终值。后续命令选择本机 Docker context。

## 2. 一次填好配置，或逐组输入

| 配置组 | 新站怎么填 | 如何验证 |
| --- | --- | --- |
| 站点和单租户 | `project` 唯一。空站 `tenant_id=null` 时生成 UUID；对接已有平台须填平台原 UUID。`source_namespace` 和 `dispatch_namespace` 取本站值。 | 消息和平台都使用保存后的租户 UUID。安装后在 PG 核对租户 UUID。 |
| 发布地址 | `bind_address` 默认回环，`http_port` 默认 18024，`workbench_port` 默认 4177。平台在另一网络时选择平台可达的宿主监听 IP。 | 宿主运行 `ss -ltn`，从调用方网络测试已发布地址。 |
| PostgreSQL | `connections.postgres.mode=bundled`；内部 `postgres:5432`，库名见 `database`、`ueba_database`。必填 `credentials.database_roles.owner`，新建站点现有五个 PG 角色共用这一个密码，默认用户名见 `roles`。新装 `sslmode=disable`。本版安装器默认仅在内部网络提供 PostgreSQL，不读取 PG 的 `public_listener`。 | 第 4 节按应用身份登录。跨网使用另行核实的可达地址。 |
| Redis / ClickHouse | `connections.redis.mode` 与 `connections.clickhouse.mode` 默认 `bundled`。Redis 内部 `redis:6379`，Fusion 库 2、dispatcher 库 3，各用同一密码。ClickHouse 内部 `clickhouse:9000`（Native）、库 `lake_database`。自建时 `credentials.redis_password` 和 `credentials.database_roles.lake_admin` 可填写，留 `null` 时各生成一次。 | Redis 两个客户端分别 PING；ClickHouse 用读写账号分别核身份与库。 |
| Kafka / ZooKeeper | 自建选 `connections.kafka.mode=bundled`，内部 `kafka:9092`，新站采用 PLAINTEXT。必填 `public_listener.advertised_host` 为发布方可达的宿主 IP 或 DNS；`port` 默认 9092，监听可用 `bind_address=0.0.0.0`。四个 Topic 名及两个消费组在 `topics` 和 `groups`。ZooKeeper 随自建 Kafka 启动。 | 从另一网络读 broker 通告和 Topic 元数据。 |
| 生成模型 | 先填 `model.api_base`（上游 vLLM 的 `/v1`）、`served_model`（真实模型名）、`tokenizer_url`（同模型 `/tokenize`）、`context_tokens`（实际窗口）。无鉴权内网 vLLM 的 `credentials.upstream_api_key` 留 `null`。再选内置 LiteLLM，调查填写 `connections.llm_gateway.OPENAI_MODEL` 中已登记的别名，默认 `aisoc-investigation`。 | 第 5 节核上游模型列表、别名和同模型计量，再验一条短生成。仅开放聊天接口时需由服务方补开同模型计量端点。 |
| 调度与可选来源 | `max_running_tasks` 默认 1。任务阶段输出上限、时限等保存在实际站点的 `runtime["config/investigation-policy.toml"]`。知识 `connections.knowledge.enabled` 和身份图 `connections.graph.enabled` 默认关闭，启用条件见第 7 节。 | 实际模型请求中的模型别名与 I 阶段输出上限须与发布配置相符。 |

需要复用某项现有服务时，设该组 `mode=existing`，填写从应用容器能访问的真实地址、库名、账号和已有密码。Redis 和 ClickHouse 的现有服务须提供实际认证。复用的 Kafka 需要已有 Topic，复用的模型网关需要可访问的地址和已有别名。现有站点沿用已保存的角色、密码、租户与认证配置。

**文件方式**：使用完整模板创建输入副本，将上表必填项和正式来源写入其中。下方 `vi` 也可换成将已填妥的文件复制至同一位置。密码可以在受控终端直接输入。

```bash
install -m 600 "$DEP/site.example.json" "$OPS/site-input.json"
vi "$OPS/site-input.json"
sh "$DEP/configure-site.sh" --site "$SITE" --config "$OPS/site-input.json"
```

**交互方式**：首次建站时改为单独运行 `sh "$DEP/configure-site.sh" --site "$SITE"`。向导按 PostgreSQL → Redis → ClickHouse → Kafka → 生成模型 → 可选知识和图 → 其他策略逐组提问。两种入口共用保存和检查流程。现场提供的外部依赖随配置检查；尚未启动的自建项显示 `PENDING`，在基础服务启动后继续核实。

确认 `$SITE/site.json`、`$SITE/db-credentials.json` 和各连接文件由本站操作者持有，权限为 `0600`。生成后统一维护 `$SITE/site.json`，数据库及 Redis 凭据另存 `$SITE/db-credentials.json`。按角色将 PG 的用户名、库名及对应密码私下交给后端；ClickHouse 按需要提供 `$SITE/clickhouse-access/lake_reader.env` 或 `lake_writer.env`。原站变更沿用原文件，无需重新生成凭据。

## 3. 按本站配置选取 Compose

在前述 Bash 会话中定义下列函数。函数使用包内工具按站点配置选择基础 Compose、PG 发布文件、Kafka 发布文件；介质及站点保持原绝对路径。导出的环境变量含站点凭据，保存在部署日志目录，权限为 0600。

```bash
sp() {
  docker run --rm -i --pull never --network none --read-only --user "$(id -u):$(id -g)" \
    --tmpfs /tmp -v "$MEDIA:$MEDIA:ro" -v "$ROOT:$ROOT" --entrypoint python "$PY_IMAGE" -B "$@"
}
field() {
  sp -c 'import json,sys
with open(sys.argv[1]) as f: v=json.load(f)
for k in sys.argv[2:]: v=v[k]
print(v)' "$SITE/site.json" "$@"
}
PROJECT=$(field project)
compose_env() { sp "$DEP/site_kafka.py" --site "$SITE" --compose-environment > "$OPS/compose-selection.env"; }
dc() (
  set -e
  . "$OPS/compose-selection.env"
  files=(-f "$DEP/compose.yaml")
  if [[ -n "${SOCAI2_POSTGRES_COMPOSE_OVERRIDE:-}" ]]; then files+=(-f "$SOCAI2_POSTGRES_COMPOSE_OVERRIDE"); fi
  if [[ -n "$SOCAI2_KAFKA_COMPOSE_OVERRIDE" ]]; then files+=(-f "$SOCAI2_KAFKA_COMPOSE_OVERRIDE"); fi
  docker compose -p "$PROJECT" --env-file "$SITE/compose.env" "${files[@]}" "$@"
)
start_one() { dc up -d --no-deps --no-build --pull never --wait --wait-timeout 240 "$1"; dc ps --all "$1"; }
compose_env
dc config --quiet
```

## 4. 启动基础服务、初始化并验证

以下是五项全部自建的流程。按行执行，遇到非零退出时保存原因和最近的 `$SITE/receipts/` 步骤记录。

```bash
start_one postgres
dc exec -T postgres sh -ec 'pg_isready -U "$POSTGRES_USER" -d postgres -t 5'
start_one redis
dc exec -T redis sh -ec 'test "$(redis-cli PING)" = PONG'
start_one clickhouse
dc exec -T clickhouse sh -ec 'test "$(clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --query "SELECT 1")" = 1'
start_one zookeeper
dc exec -T zookeeper cub zk-ready localhost:2181 5
start_one kafka
dc exec -T kafka kafka-broker-api-versions --bootstrap-server kafka:9092 > "$OPS/broker-before.txt"
sh "$DEP/initialize.sh" --site "$SITE"
test -s "$SITE/receipts/initialized.json"
sh "$DEP/check-site.sh" --site "$SITE" --stage storage
```

初始化建调查库表、创建 Kafka Topic、建立湖表和账号，并记录完成状态。检查会读取实际 PG 角色和拒收表字段、Redis 两个应用库、ClickHouse 读写身份、四个 Topic 及分区。已有开始标记且缺少完成标记时，保存现场、核实已执行步骤后再决定如何恢复。

混合部署按 PG → ClickHouse → Kafka 的顺序，只为显式 `bundled` 的组件启动服务，Kafka 先启动 ZooKeeper。PG、ClickHouse、Kafka 三项含 `existing` 时，逐个执行 `sh "$DEP/initialize.sh" --site "$SITE" --component postgres`、`--component clickhouse` 或 `--component kafka` 中适用的一项并核对应的完成标记。若三项全部复用，直接按实际身份执行 `--stage storage`。Redis 按自身模式启动，只需就绪检查。混合组合须按交付版本在目标环境单独验收。

**可选的跨网络验证**　仅在已按部署要求提供专用访问地址和端口时执行。默认内置库跳过此项。介质中的 `compose.postgres-public.yaml` 是可选覆盖文件，默认流程和站点检查工具均不会自动选择它。先确认后端所在 Docker 网络能访问配置的宿主 IP，PG 可留在自己的 Compose 网络。以下在另一网络的临时客户端执行只读查询，按提示输入 PG 写账号的密码。将 `BACKEND_NET` 设为已有的独立网络名，`PG_HOST` 填后端实际可达的宿主地址。

```bash
: "${BACKEND_NET:?后端所在网络}" "${PG_HOST:?后端可达的部署机地址}"
: "${PG_PORT:?指定已核实并允许访问的 PG 宿主端口}"
PG_USER=$(field roles writer); PG_DB=$(field database)
PG_IMAGE=$(docker inspect -f '{{.Config.Image}}' "$(dc ps -q postgres)")
docker run --rm -it --pull never --network "$BACKEND_NET" --entrypoint psql \
  -e PGSSLMODE=disable -e 'PGOPTIONS=-c default_transaction_read_only=on' "$PG_IMAGE" \
  -X -W -v ON_ERROR_STOP=1 -h "$PG_HOST" -p "$PG_PORT" -U "$PG_USER" -d "$PG_DB" \
  -c 'SELECT current_database(), current_user, inet_server_port()'
```

返回所选库、用户和容器服务端口 5432 即通过。容器内的 `127.0.0.1` 指调用方自身。启用 TLS 的外部 PG 按其证书和服务端配置测试。

## 5. 启动模型网关和应用

内置网关先启动 LiteLLM。使用外部网关时跳过第一行。模型列表和分词检查通过后，再发一次最小生成请求。

```bash
start_one litellm
sh "$DEP/check-site.sh" --site "$SITE" --stage model
dc run --rm --no-deps -T --entrypoint python dispatcher - <<'PY'
import os, tomllib
from pathlib import Path
import httpx
e = os.environ
m = tomllib.loads(Path(e["SOCAI2_INVESTIGATION_POLICY"]).read_text())["model"]
t = m["tokenizer"]
with httpx.Client(trust_env=False, timeout=20) as c:
    for sample in ({"prompt":"hello"},{"messages":[{"role":"user","content":"hello"}],"add_generation_prompt":True}):
        r = c.post(t["endpoint"], json={"model":t["served_model"],"add_special_tokens":False,
                   "return_token_strs":False, **sample})
        r.raise_for_status()
        v = r.json()
        assert type(v["count"]) is int and v["count"] > 0 and v["max_model_len"] == m["context_tokens"]
    r = c.post(e["OPENAI_BASE_URL"].rstrip("/") + "/chat/completions", timeout=120,
               headers={"Authorization":"Bearer " + e["OPENAI_API_KEY"]},
               json={"model":m["alias"], "messages":[{"role":"user","content":"Reply OK."}],
                     "temperature":0, "max_tokens":128})
    r.raise_for_status()
    assert (r.json()["choices"][0]["message"].get("content") or "").strip()
PY
```

先核四个目标 Topic 的分区末端和 Fusion、UEBA 消费组的已有位点。新站预期 Topic 为空、组尚无位点，同时确认调查库没有历史待执行任务。新 Fusion 组使用 `latest`，首次测试的告警在分区分配后投递。

```bash
broker=$(field connections kafka transport KAFKA_BOOTSTRAP_SERVERS)
dc exec -T kafka kafka-consumer-groups --bootstrap-server "$broker" --list </dev/null > "$OPS/groups.before"
for group_key in fusion ueba; do
  group=$(field connections kafka groups "$group_key")
  if grep -Fxq -- "$group" "$OPS/groups.before"; then
    dc exec -T kafka kafka-consumer-groups --bootstrap-server "$broker" --describe --group "$group" </dev/null
    echo '新站的消费组已存在，先核实归属。' >&2; exit 1
  fi
done
partition_count=$(sed -n 's/^KAFKA_PARTITIONS=//p' "$DEP/initialization-runtime.env")
[[ "$partition_count" =~ ^[1-9][0-9]*$ ]]
for key in alerts.raw alerts.fused raw_events ueba.anomalies; do
  target=$(field connections kafka topics "$key")
  dc exec -T kafka kafka-get-offsets --bootstrap-server "$broker" --topic "$target" --time -1 </dev/null > "$OPS/offsets-$key"
  sp -c 'import sys
from pathlib import Path
lines = Path(sys.argv[1]).read_text().splitlines()
expected = {f"{sys.argv[2]}:{i}:0" for i in range(int(sys.argv[3]))}
assert len(lines) == len(expected) and set(lines) == expected' "$OPS/offsets-$key" "$target" "$partition_count"
done
db=$(field database)
ready=$(dc exec -T postgres sh -ec 'exec psql -XwAtq -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$1"' sh "$db" <<'SQL'
SELECT NOT EXISTS (SELECT 1 FROM socai2.analysis_tasks);
SQL
)
[[ "$ready" = t ]]
```

以上命令适用于使用默认分区数配置文件、自建 PG 和 Kafka 的新空站。分区数经显式调整时，使用初始化时传入的同一份 runtime 文件。复用外部 broker 请从调用方网络用相同的原生客户端检查。新消费组尚不存在时，记录无组状态；认证失败或网络失败须先排查。

```bash
start_one investigation-http
start_one ueba
start_one fusion
start_one dispatcher
start_one workbench
sh "$DEP/check-site.sh" --site "$SITE" --stage services
dc ps --all
```

从平台可达网络执行 `curl -fsS "$SOC_ORIGIN/readyz"`、`curl -fsS "$SOC_ORIGIN/api/v1/socai2/alerts?limit=1"`，并从运维网络打开 `$VIEWER_ORIGIN/viewer/`。这里两个 Origin 分别是部署人交付的调查 HTTP 和工作台实际地址。业务验收另投一条新中性 OCSF 告警，记录 ACK 的 Topic、分区和位点。沿同一告警核分诊结果、关联事件诊断、Case 创建与首轮调查，再从调查 HTTP 和工作台读回同一 Case。任务状态、模型是否真实返回、是否保存结论和 `delivery_state` 分别记录。遇到失败或发送状态不明时，保留原请求，先查这一次的回执。

## 6. 部署方交给后端的清单

从**保存成功的本站配置**填写下表右栏并交付一份私密副本。接收方可直接按表转发。共享 PG 主机地址的调用端处于另一网络时，填写经第 4 节验过的宿主地址。

| 交付信息 | 从哪儿取、如何验证 |
| --- | --- |
| Kafka 地址和协议 | `connections.kafka.public_listener.advertised_host:port`，新装 `PLAINTEXT`。独立客户端用该地址运行 `kafka-topics --bootstrap-server "$BROKER" --describe --topic "$TOPIC"`，核真实分区和 leader，再发布。 |
| 已判定的 OCSF 告警 | Topic 取 `connections.kafka.topics["alerts.raw"]`。每条一个含 `schema_version="v1"` 的 RawAlert JSON 信封，`identity_version=source-v1`，包含本站租户 UUID、稳定的 `source_alert_id` UUID、`source`、`connector_type`、`title`，原始 OCSF finding 放入 `raw_event.ocsf_event`。 |
| OCSF 原始行为 | Topic 取 `connections.kafka.topics["raw_events"]`。每条一个含 `schema_version="v1"` 的 JSON 信封，含本站租户 UUID、稳定的 `event_id`、`source`、`connector_type` 和顶层 `ocsf_event`。双侧落库的验收按同条消息分别查 Fusion 与 UEBA 的实际记录。 |
| 调查接口和租户 | 给平台后端 `SOC_ORIGIN`、`tenant_id` UUID、`deployment/openapi.json`。SpiritHub 的平台后端设置 `SPIRITHUB_SOC_HTTP_BASE_URL`、`SPIRITHUB_SOC_TENANT_ID` 及既有用户映射，平台前端经其后端调用调查 HTTP。最终从平台以已绑定用户读一条获准告警。 |
| PG 与工作台 | 跨网启用时填已核验地址、端口、库、角色、SSL 模式与凭据交付方式；给运维人员工作台 Origin。资产表由平台维护，连接测试用只读查询。 |

<a id="7-按需接知识库图数据库和-spirithub"></a>

## 7. 可选知识库和身份图

离线套件中 `$ROOTKIT/knowledge/originals/` 放知识原件。独立 Qdrant v1.7.0 的 amd64 镜像、校验值和 Compose 位于 `$ROOTKIT/knowledge/qdrant/`。核对交付的 `knowledge/source-manifest.json`、`verification.json` 和目标租户。用随包 Python 镜像逐文件验证原件：

```bash
docker run --rm --pull never --network none --read-only -v "$ROOTKIT/knowledge:/knowledge:ro" \
  -w /knowledge "$PY_IMAGE" python -B supply-originals.py --inventory source-manifest.json --verify-only originals
```

知识管理方参照 `knowledge/README.md` 选择正文，保留来源、版本和摘要。已由现场保存完整 PG 原文分块时也可据此重新索引。复用现有 Qdrant 时填写其实际 HTTP 地址。现场新建 Qdrant 时，先在第 2 节保留知识关闭完成基本建站，再按以下步骤准备向量存储。选唯一 Compose 项目名、空闲端口和实际可达的宿主监听 IP。

```bash
QDIR="$ROOTKIT/knowledge/qdrant"
(cd -- "$QDIR" && sha256sum -c --strict SHA256SUMS)
docker load -i "$QDIR/qdrant-1.7.0-linux-amd64.tar"
test "$(docker image inspect -f '{{.Os}}/{{.Architecture}}' socai2-offline/qdrant:1.7.0-amd64)" = linux/amd64
read -r -p 'Qdrant 宿主监听 IP: ' QDRANT_BIND_ADDRESS
read -r -p 'Qdrant 空闲宿主端口 [6333]: ' QDRANT_HOST_PORT
read -r -p 'Qdrant 独立项目名: ' QDRANT_PROJECT
: "${QDRANT_BIND_ADDRESS:?}" "${QDRANT_PROJECT:?}"
export QDRANT_BIND_ADDRESS QDRANT_HOST_PORT="${QDRANT_HOST_PORT:-6333}"
export QDRANT_SERVER_ENV="$SITE/qdrant-server.env"
test -e "$QDRANT_SERVER_ENV" || touch "$QDRANT_SERVER_ENV"
chmod 600 "$QDRANT_SERVER_ENV"
docker compose -p "$QDRANT_PROJECT" -f "$QDIR/compose.yaml" config --quiet
docker compose -p "$QDRANT_PROJECT" -f "$QDIR/compose.yaml" up -d --no-deps --no-build --pull never qdrant
read -r -p '从客户端可达的 Qdrant HTTP 地址: ' QDRANT_URL
curl -fsS "${QDRANT_URL%/}/collections"
```

以上探测适用于内网免认证部署。需鉴权时，在启动前按 `knowledge/qdrant/README.md` 配置服务端和客户端的同一密钥，并在请求中使用 `api-key` 头。新库集合列表可为空。在两种输入入口重新选择启用知识，向量服务地址填两端均可访问的 Qdrant 地址。vLLM 的嵌入服务和生成模型是两个端点。配置 `connections.knowledge.enabled=true`，其 `profile` 参照包内 `deployment/source/deploy/local-investigation/knowledge-profile.json` 的完整结构。vLLM 选择 `embedding.protocol=openai`，填完整 `/v1/embeddings` URL、对外模型名、原生维度和 `options={}`。本地免认证 API 可直接访问；Ollama 服务选择 `ollama` 协议并填其实际端点。另填 Qdrant 地址、集合、距离及所需认证。知识 API 和 dispatcher 使用同一 profile 文件、模型、集合及租户。

另有两个调查侧数据来源开关在 `runtime["dispatcher.env"]`：`SOCAI2_SOURCE_UEBA_ENABLED` 控制 Case 是否读已有用户风险画像，`SOCAI2_SOURCE_PRODUCT_HOST_ENABLED` 控制是否查厂商主机。启用前确认对应数据或连接器可用。

1. 用一条中性文本验证 embedding 返回模型、数量和原生维度。已有集合先核维度和模型来源；更换 embedding 权重或旧向量来源不明时，为新模型选择新集合并用原文重新索引。
2. 知识管理服务用 `POST /api/v1/kb/ingest` 导入一份有已知命中内容的原文，保存返回的分块 ID。用 `POST /api/v1/kb/index`，将这些 ID 填入 `document_ids`。保留 PG 的分块和 `content_hash`。
3. 已配置站点执行 `sh "$DEP/check-site.sh" --site "$SITE" --stage knowledge`。这会真实调用一次 embedding 并读 Qdrant 配置。集合不存在时返回 `pending_index`；完成索引后复核集合维度，并由同租户调查检索这段材料，核对命中分块及 `content_hash`。

现场部署 11 项主服务即可运行无知识来源的调查。知识全链验收另需上述知识管理服务和实际集合。vLLM 客户端协议已用真实嵌入服务验证；该验证仅覆盖向量响应的解析。

启用身份图时填 `connections.graph.enabled=true` 和 `profile.uri/username/password/database`。图维护方参照 `deployment/source/schemas/graph-schema.yaml` 在外部 Neo4j 建数据。执行 `sh "$DEP/check-site.sh" --site "$SITE" --stage graph` 只验证身份和读取连接；再查一条已知同租户关系，才能确认业务数据可用。Case 从现有证据生成的证据图保存在调查 PG，身份图查询开关不负责向 Neo4j 写节点或关系。

<a id="8-版本升级"></a>

## 8. 换模型、修改预算与版本升级

更换生成模型地址时，从 `$SITE/site.json` 中的 `model.api_base` 开始。模型 ID、tokenizer 地址或实际窗口变化时一并修改相应字段。保留现有 LiteLLM 路由别名，调查可继续用同一别名。如果改为另一个已登记别名，同步核对 `connections.llm_gateway.OPENAI_MODEL` 和 `runtime["config/investigation-policy.toml"].model.alias/protocol/schema_profile`。

修改事件诊断的单次输出额度，编辑 `$SITE/site.json` 中 `runtime["config/investigation-policy.toml"].model.output_tokens.I`。例如可将本组预算设为 12288，先确认实际模型窗口能同时容纳计量后的输入、保留量及输出，且满足单次调查总预算。示例值和成功完成一笔具体调查应分别验证。

```bash
cp -p "$SITE/site.json" "$OPS/site.before-change.json"
# 在站点 JSON 修改本次指定字段
vi "$SITE/site.json"
sp "$DEP/configure.py" --site "$SITE" --apply
compose_env
dc config --quiet
```

若有在途任务，记录任务和消费位点并等到可维护窗口。改上游路由时重新创建 LiteLLM；改执行策略时重新创建 dispatcher；其他服务按实际读取的字段选择。使用 `dc up -d --no-deps --no-build --pull never --force-recreate --wait <服务名>`。再运行第 5 节模型和服务检查。实际任务的请求回执可核最终别名和 `max_tokens`。若事件诊断返回 `finish_reason=length` 且 JSON 未闭合，记录已用输出 token、输入/窗口余量及解析状态；确认这次结论是否保存，再决定后续处理。显式重新诊断同一事件时使用 `POST /api/v1/socai2/incidents/{incident_id}/diagnose`，请求包含 `mode="rerun"` 与唯一 `operation_key`，按返回的 `status_url` 查询原任务。

升级应用镜像前，保留原目录和 Compose 来源，记录数据库卷、五个基础容器身份、凭据文件哈希、消费位点和已接收告警。将**新介质**放在独立目录并校验交付摘要、核 `SHA256SUMS`、导入镜像。在站点配置的 `runtime["compose.env"]` 只替换本次升级的应用 `IMG_*` 为新包 `manifest.json` 对应标签。用原站 Compose 文件和原选定顺序重新应用配置；现有 PG 的容器身份、数据卷与安装绑定沿用。启动前逐项核新标签、linux/amd64，以及新归档的**标签 → 清单摘要 → config 摘要**对应关系。Docker 26/29 的 `inspect .Id` 可能是该标签的平台清单摘要或配置摘要，只接受能由新包归档映射到同一个 `config_digest` 的值。逐项重建应用后，核运行容器 `.Config.Image`、`.Image`、运行状态和原数据/位点。具体升级的来源映射或已有站点绑定不明时，保留原版本并停在启动前。

<a id="6-清理服务与测试数据"></a>

## 9. 服务清理和测试数据

本次昇腾旧站按[旧版清理与重新安装](ascend-1.2.md#clean-install)执行。该节仅用于其他站点需要保留原库时的应用维护。

只清理应用时，在原站目录用第 3 节相同的项目名及 Compose 文件顺序执行 `dc ps --all` 预览。核对每个目标容器的 `com.docker.compose.project`、`com.docker.compose.project.config_files` 和站点挂载路径。只停止、移除确认归属的 6 个业务容器，复用外部 LiteLLM 时只选其余 5 个。核 PostgreSQL、Redis、ClickHouse、ZooKeeper、Kafka 及其卷仍在，凭据和 Kafka 消息仍可读。

下面的命令仅适用于第 3 节定义的本站 Bash 环境，执行前先暂停流量、核正在处理的任务，确认清理目标为本次站点。先预览应用和基础设施：

```bash
dc ps --all
. "$OPS/compose-selection.env"
expected_sources="$DEP/compose.yaml"
if [[ -n "${SOCAI2_POSTGRES_COMPOSE_OVERRIDE:-}" ]]; then expected_sources+=",$SOCAI2_POSTGRES_COMPOSE_OVERRIDE"; fi
if [[ -n "$SOCAI2_KAFKA_COMPOSE_OVERRIDE" ]]; then expected_sources+=",$SOCAI2_KAFKA_COMPOSE_OVERRIDE"; fi
http_id=$(dc ps --all -q investigation-http)
[[ -n "$http_id" && "$http_id" != *$'\n'* ]]
mount=$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/app/config"}}{{.Source}}{{end}}{{end}}' "$http_id")
test "$(realpath "$mount")" = "$(realpath "$SITE/config")"
apps=(workbench dispatcher fusion ueba investigation-http)
if [[ "$(field connections llm_gateway mode)" = bundled ]]; then apps+=(litellm); fi
ids=()
for svc in "${apps[@]}"; do
  cid=$(dc ps --all -q "$svc")
  [[ -z "$cid" ]] && continue
  [[ "$cid" != *$'\n'* ]]
  actual=$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}} {{index .Config.Labels "com.docker.compose.service"}}' "$cid")
  test "$actual" = "$PROJECT $svc"
  label_files=$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project.config_files"}}' "$cid")
  test "$label_files" = "$expected_sources"
  ids+=("$cid")
done
printf '本次预览的应用容器：%s\n' "${ids[@]}"
```

确认预览后，仅操作上一步已核身份的容器。停止前将预览结果保存在运维记录中。

```bash
(("${#ids[@]}" > 0))
docker stop "${ids[@]}"
docker rm "${ids[@]}"
dc ps --all
docker volume ls --filter "label=com.docker.compose.project=$PROJECT"
test -s "$SITE/db-credentials.json"
```

业务数据清理按本站租户、测试批次、`lyc` 开头的测试来源、实际告警/事件/Case ID、Kafka 位点先列出影响对象。现有自动化按批删除尚待完整验证；共享环境停在清单预览，交由数据维护者确认关联范围。完整新装使用新的项目名、目录、卷和 Topic，已验证哈希相同的只读介质可复用。
