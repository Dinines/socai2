# socai2 1.2 昇腾部署预设与测试手册

**适用范围**　本手册根据历史部署记录编制。文中的 95 是历史应用节点编号。本轮没有可供实装验证的昇腾环境。预设值用于准备安装材料，部署时按实际设备复核。

[填参单](#presets) · [窗口与预算](#capacity) · [新装与升级](#setup) · [测试步骤与验收](#checks) · [回退](#rollback)

历史拓扑为应用与华为昇腾推理分机部署。应用主机运行 Linux amd64 离线包，推理主机提供 vLLM 生成、分词计量与向量服务。应用包不安装 NPU 驱动、CANN、模型权重或推理引擎。21 是业务联调环境。不要把 21 的模型地址、数据库、用户、容器名和端口复制到现场。

## 按可用条件选择步骤

| 条件 | 从哪里开始 | 通过后做什么 |
|---|---|---|
| 目前没有目标机器 | 核对填参单并执行 T0 | 保留占位地址和空凭据，T1–T7 标为未测 |
| 已有站点升级 | 先做第 1、2 节，确认有备份、有维护窗口、运行任务已清点 | 保留原站点与数据库，按第 3 节升级，跳过空库初始化 |
| 新应用站点复用昇腾服务 | 确认生成与向量服务，导入签名或校验和已核实的介质 | 用第 3 节的新装模板，按包内 README 启动，执行第 4–6 节 |
| 仅调整模型窗口 | 先查上游和实际应用两端，再备份配置 | 只更新对应的模型参数和使用它的进程，保留队列与数据库 |

以下命令供具备目标环境后使用。制包时本手册和 `site-ascend.example.json` 随安装源进入 `deployment/`。包内 `README.md` 定义 `ROOT`、`MEDIA`、`DEP`、`SITE`、`OPS`、`sp`、`dc`、`compose_env` 等命令和变量。先完成对应环境准备，在同一个 Bash 会话中执行。升级时沿用现有站点的绝对路径和 Compose 项目名，用新介质中的部署工具。凭据文件、完整环境、原始回执和模型原答仅保存在受控位置。

<a id="presets"></a>

## 现场填参单

**将来新装**时，按本节填写介质中的 `deployment/site-ascend.example.json` 副本。**升级原站**时，保留原站 `$SITE/site.json` 和实际服务身份，只改本次核准的差异。下列端口、库名和预算来自 1.2 模板，现场实测值单独标注。21 用于业务联调，配置独立。

| 顺序 | 字段 | 昇腾新装预设 | 交付前的动作 |
|---|---|---|---|
| 1 站点 | `project`、`bind_address`、`http_port`、`workbench_port` | `socai2-ascend`、`127.0.0.1`、`18024`、`4177` | 查同名项目、端口和卷。平台后端跨机或在另一容器时，改为调用方可达的受控监听地址。内部调查地址为 `http://investigation-http:8000`。 |
| 2 身份 | `tenant_id`、`actor_id`、`actor_name`、`actor_email`、`source_namespace` | 独立空站可生成 UUID。示例命名空间仅用于验收 | 接灵枢须填原租户与实际操作人，协调平台投递、湖命名空间和来源合同。新测试来源以 `lyc` 开头。 |
| 3 主模型 | `model.served_model`、`model.context_tokens` | 现场复测为 `qwen3.5-35b-a3b`、`262144` | 先读模型列表和相同模型的分词回执。名称、大小写和窗口有变时同步改。 |
| 4 主模型地址 | `model.api_base`、`model.tokenizer_url`、`credentials.upstream_api_key` | 地址留有 `.invalid` 占位 | 填推理机从应用容器可达的实际地址，分别以 `/v1` 和 `/tokenize` 结尾。上游需要认证时填受控密钥。分词端需能按当前客户端的无认证合同调用。 |
| 5 网关 | `connections.llm_gateway` | `bundled`，`http://litellm:4000/v1`，别名 `aisoc-investigation`，`chat_completions`、`vllm_grammar_v1`，请求超时 300 秒 | 内置模式保留别名，首次生成网关凭据。复用时选 `existing`，填现网地址、已登记别名和所需的 `credentials.gateway_master_key`。核对策略别名。 |
| 6 调查库 | `connections.postgres`、`database`、`ueba_database`、`roles` | 内置 `postgres:5432`，`socai2_investigation`、`socai2_ueba`，默认无宿主端口 | 新装必填 `credentials.database_roles.owner`。安装器以此初始化五个 PG 角色的密码。原站保留各自角色和凭据。复用数据库时检查 TLS、账号与库的配对。 |
| 7 缓存与湖 | `connections.redis`、`connections.clickhouse`、`lake_database` | `redis:6379`，Fusion 库 2、调度库 3。湖为 `clickhouse:9000`、`aisoc` | 内置可生成密码。复用时填现网身份、密码和实际逻辑库，分别查两个 Redis 客户端及湖读、写账号。保持站点的调度命名空间。 |
| 8 消息 | `connections.kafka` | 内部 `kafka:9092`，内置新站公布端口 9092 | 必填 `public_listener.advertised_host`，同时选定允许的监听网卡。平台发布端应能解析并访问 broker 返回的地址。复用时去掉内置 `public_listener`，按实际协议、主题和消费组配置。 |
| 9 知识与图 | `connections.knowledge`、`connections.graph` | 空站默认关闭。现场嵌入模型 `qwen3-embedding-8b`，输入上限 8192，向量 4096 维 | 原站保留已用来源。知识启用前核实 `profile.embedding` 的协议、URL、模型、维度及 `profile.vector` 的地址、集合和凭据文件。未提供图服务时保留未接入状态。 |

最少必须替换主模型的两个地址、数据库口令和内置 Kafka 公布主机。对接已有平台还要落实站点身份、可达地址、投递及接收来源、用户映射。填写后检查模板占位名，任何真实凭据均留在受控站点。

### 新站执行预算

以下取自离线安装源的 `deploy/local-investigation/investigation-policy-case-v1.toml`。首次生成后在 `site.json` 的 `runtime["config/investigation-policy.toml"]` 下核对各节。上游容量单独在 `model.context_tokens` 维护。

| 环节 | 模型调用上限 | 工具调用上限 | 每轮总 Token 上限 | 单次输出上限 | 轮次期限 |
|---|---:|---:|---:|---|---:|
| 告警 `alert_basic` | 2 | 4 | 131072 | A 8192 | 300 秒 |
| 事件 `incident_diagnosis` | 8 | 1 | 131072 | I 12288 | 300 秒 |
| 案件 `case` | 6 | 6 | 393216 | C3 16384、Deep 8192、C6 16384 | 1500 秒 |

- 调度预设 `max_running_tasks=1`。在 `config/dispatcher.json` 的 `dispatch` 中核对轮询 60 秒、补充上限 100、外层执行时限 3600 秒。单次模型上限 300 秒，C3 读取和 C6 流式调用的专用设置为 600 秒。实际还受网关和本轮剩余时间限制。
- 新站 C6 预留输入 48128、允许输出 16384、安全量 1024，合计 65536。历史 95 的 32K 策略见第 1 节，升级可保留原预留。21 的案件模型调用上限为 10，沿用本站值。各站点均按任务实际取材和计量。

<a id="capacity"></a>

## 1. 先查推理端，再对照应用端

**现有历史资料中，最后一次模型复测记录的窗口为 262144 tokens（256K）。** 12 月 3 日模型评估报告第 10.1、10.3 节记录了实机变更。早期部署回执及两份应用策略快照仍为 32768。没有后续应用配置回执，现场要实际读回。下表只描述对应批次的配置，部署当天用正在服务的实例确认。

| 核对对象 | 复测或安装记录 | 本次处理 |
|---|---|---|
| 主模型 | `qwen3.5-35b-a3b`，`--max-model-len 262144`，张量并行 4，`--max-num-seqs 64`，`--max-num-batched-tokens 8192` | 检查运行服务的实际启动参数、模型列表和同一模型的 `/tokenize` 回执。8192 在这里是调度批量上限。MTP 试验已回滚。保留已验模板与思考开关。 |
| 向量模型 | `qwen3-embedding-8b`，张量并行 2，输入窗口 8192。知识导入记录的向量维度为 4096 | 使用向量端点做一次受控嵌入。核对返回向量长度、知识配置和 Qdrant 集合维度。旧 1024 维集合与 4096 维不可混写。 |
| 应用 | 旧 32K 策略的 C6 预留输入 16384、输出 15360、安全量 1024。通用新装模板为 64K | 昇腾新装模板默认 256K。若当前服务返回不同窗口，以复核后的实际服务为准。升级优先保留原有输出额度、总预算和并发。 |
| 调度 | 95 历史主任务并发为 1，轮询间隔 60 秒 | 保留站点设置。推理服务的 64 条并发序列不能直接填入应用任务并发。 |

### 1.1 在不发起业务调查的情况下核对

- 推理主机运维人员用 `npu-smi info` 查看设备及运行进程，核对实际启动单元、驱动和 CANN 组合是否仍与已验环境一致。只对照目标进程的必要参数，避免将启动命令或密钥整段打印进工单。
- 应用侧分别核对主模型的 `model.api_base`、`model.served_model`、`model.tokenizer_url` 和网关别名。分词端点使用相同权重和聊天模板。生成服务地址通常以 `/v1` 结尾，分词服务使用 `/tokenize`。向量端点单独核实。不能用模型标称窗口、显存大小或工作台可打开来推断实际窗口。
- 对已运行的 HTTP、dispatcher 逐个执行下列只读检查。只输出窗口与预算校验结果。新装在服务启动后执行。若进程使用另一个挂载，先修正该进程的选择。

```bash
for role in investigation-http dispatcher
do
  dc exec -T "$role" python -B - <<'PY'
import os, tomllib
from pathlib import Path
m = tomllib.loads(Path(os.environ["SOCAI2_INVESTIGATION_POLICY"]).read_text())["model"]
case_limit = m.get("case_context_tokens", m["context_tokens"])
reserve = m["final_reserved_input_tokens"] + m["output_tokens"]["C6"] + m["tokenizer"]["safety_tokens"]
print("context_tokens", m["context_tokens"], "case_limit", case_limit, "C6_reserved", reserve)
assert reserve <= case_limit
PY
done
```

`case_context_tokens` 如有设置，C3、Deep、C6 另受它约束。单次请求还要扣除输出与安全量，并受本轮总额度和期限限制。把 32K 升到 256K 不会自动放宽案件输出限制。若接口返回 `finish_reason=length`，先核对具体阶段输出预算和计量回执。

### 1.2 窗口、预算和实际消耗分开验收

**256K 是可用容量，业务没有填满窗口的目标。** 程序先按阶段选取证据、对象和引用，再对实际请求计量。分诊只分析本条告警，事件取当轮选入成员，案件按问题取证。不能因为窗口变大就把全量历史、日志或工具回执送入请求。

| 要确认的量 | 配置或回执 | 怎样判定 |
|---|---|---|
| 主模型实际可用窗口 | `model.context_tokens` 和同一服务 `/tokenize` 返回的 `max_model_len` | 应与服务的真实能力一致。计量器会比对声明的服务容量，不用虚报较小窗口来节省用量。 |
| 业务允许的单次窗口 | 案件已设置 `model.case_context_tokens` 时，C3、Deep、C6 使用此值 | 如现场决定把案件单次请求限制在 64K，可在支持该字段的策略中保留 65536。先验证预留输入、输出和安全量之和。该值不是自动下发的全站默认值。 |
| 执行上限 | 分层 `max_total_tokens`、`max_model_calls`、`deadline_seconds` 及 `model.output_tokens` | 整轮按实际阶段共享预算。升窗口时不同比例放大这些值。 |
| 单次用量 | 输入计量、输出上限及完成回执的 usage | 例如实际计量输入 6000，安全量 1024，最多输出 4096，单次容量检查为 11120。实际生成 500 时不能把 4096 或 262144 记为实际输出。缺少 usage 时保留未知。 |

## 2. 原站升级前的检查

1. 登录应用主机确认 Docker 上下文、CPU 架构、镜像平台、磁盘空间、Compose 项目和真实卷挂载。与灵枢同机时逐项核对 PostgreSQL、Redis、Kafka、ClickHouse、Qdrant、平台、调查服务的项目名、网络与端口归属。不要对其他项目执行停机、清理或重新初始化。
2. 保存旧介质摘要、镜像 ID、站点目录、历史配置、密钥文件权限、Kafka 分区位点和消费组。对涉及的数据库、向量集合及原始知识做可恢复备份。保留原目录、挂载和服务名。对迁移的库先在隔离副本还原核验。记录工具的返回码，导出失败不能当作已有备份。
3. 约定停止新写入的窗口。先暂停本项目新增投递和人工发起，再确认 Kafka 待投递项与未确认回执。待运行任务和建议生成结束再停 dispatcher。上次现场中断诊断留下 `execution_unknown`，不能通过重启或重发解决已有未知回执。
4. 用本站配置身份和授权租户范围只读检查下列统计，同时核对调度器回执目录、独占锁和活动标记。存在运行尝试、未确认回执时保持原消费者运行并先核实。待执行任务可在核实持久化及队列一致性后保留，切换时禁止两个调度器同时消费同一命名空间。

```sql
SELECT subject_type, state, count(*) FROM socai2.analysis_tasks
 WHERE state IN ('accepted','waiting','running') GROUP BY subject_type, state;
SELECT local_state, outcome, count(*) FROM socai2.analysis_attempts
 WHERE local_state='running' OR outcome='unknown' GROUP BY local_state, outcome;
```

记录历史未知项与本批在途任务的区别。PostgreSQL 是任务和执行历史的依据。保留 Redis 数据库编号、`dispatch.namespace`、优先级、回执目录和锁文件的挂载。重启会按原逻辑核对完成回执与未结束尝试，无法恢复服务商内部正在生成的请求。

<a id="setup"></a>

## 3. 生成或升级站点配置

### 新站

先按包内 README 第 1 节准备介质，再在第 2 节选用 `site-ascend.example.json` 替换通用输入模板。按实际站点填写模型服务名、生成和计量地址、网关凭据、租户、端口和 Kafka 公布地址。示例地址不可直接投产。配置步骤会检查依赖，先保证上游可用。

```bash
umask 077
test ! -e "$OPS/site-input.json"
install -m 600 "$DEP/site-ascend.example.json" "$OPS/site-input.json"
vi "$OPS/site-input.json"
sh "$DEP/configure-site.sh" --site "$SITE" --config "$OPS/site-input.json"
```

首次建站时跳过通用模板的二次配置，沿用 README 第 3、4 节的 `dc`、`sp`、`start_one` 函数和存储启动顺序。仅在确认空库、空站点、目标正确时执行初始化。部署知识库另需知识原件、向量服务镜像和对应的索引材料。

### 已有站点

升级不执行新站专用的创建目录或初始化操作。保留原 `ROOT`、`SITE`、项目名和有效 Compose 文件，在独立目录准备新介质，设置 `MEDIA`、`DEP`、`PY_IMAGE` 和新的私密 `OPS` 目录，按包内 README 第 3 节加载函数。

1. 先在原路径核对 `$SITE/site.json` 和同版配套配置。两者齐全且已有 `receipts/applied-site.json` 基线时，备份后编辑原站点文件。旧站有完整配置但尚未纳入统一管理时，先用 `sp "$DEP/configure.py" --site "$SITE" --import-existing` 导入并比对，再编辑。缺失 `site.json`、仅剩分散文件或配套配置不全时，先从同一批备份恢复并核对。无法恢复时停在检查环节，禁止用新站模板补写身份或凭据。
2. `model.context_tokens` 按同一模型的 `/tokenize` 返回值填写。若读回 262144，模型服务容量填 262144。更新工具从该字段渲染 `config/investigation-policy.toml`。原先较小的 `case_context_tokens` 如需保留，应标注为案件单独限制。不要把 262144 写进 `max_prepared_bytes` 或模型输出次数。
3. 保留实际路由、`model.tokenizer_url`、`model.served_model`、服务别名和凭据文件。仅在变更时按同一服务一起改。单次输入预留、输出和安全量之和不能超过对应阶段窗口。对旧 32K 配置，先核对原回执中的 `16384 + 15360 + 1024 = 32768` 是否仍成立。64K 模板的 C6 预留不适用于原 32K 服务。
4. 核对 `runtime["config/investigation-policy.toml"]`。本次案件的 `max_tool_calls` 至少为 6，告警至少为 4，事件至少为 1 且 `max_rows_per_query` 至少为 1。保留原来更大的上限，确认各阶段剩余总预算。应用预算、单请求上限和任务轮询分别配置。
5. 从旧版本升级到调查 161 前，按对应安装源 `deploy/database` 中的增量顺序执行缺失迁移，保留 V1 原件。灵枢共用库由平台核对其迁移版本。原 95 记录不能证明当前数据库已在 161。只换模型窗口不需要建表。
6. 新介质放在独立目录。按包内 README 第 8 节更新目标应用镜像，在旧站点使用原有卷和数据库。按原受控文件同步任务、风险、来源、历史、知识与建议策略。空来源模板不能替代现场登记。平台派生告警使用 `platform_detection`，湖来源用 `ocsf`，新配置须由新版程序加载。安装源的 `deploy/aisoc21/flow_membership.py` 和 `flow_query_policy.py` 可用于生成候选，不会自行启用接收或覆盖站点。

```bash
sp "$DEP/configure.py" --site "$SITE" --apply
compose_env
dc config --quiet
sh "$DEP/check-site.sh" --site "$SITE" --stage configured
```

若配置检查失败，停在本步核对旧文件、实际已应用版本及错误字段。不要绕过校验直接改生成的 TOML。保留 `receipts/configuration-update-*` 和升级前完整备份。核对控制台、API、数据库、缓存、Kafka、湖、Qdrant 是否仍是原约定的服务。

## 4. 按依赖验证后启用消费

| 顺序 | 操作 | 通过条件与失败处理 |
|---|---|---|
| 1 存储 | `sh "$DEP/check-site.sh" --site "$SITE" --stage storage` | 应用身份能读取目标库，Redis 角色可用，湖连接和 Kafka 元数据符合现场预期。核对 broker 和客户端拿到的 advertised 地址，避免平台写远端、调查端消费本地。 |
| 2 推理 | 内置网关先启 LiteLLM，外部网关按原地址。执行 `sh "$DEP/check-site.sh" --site "$SITE" --stage model` 和 README 第 5 节的分词及生成探测 | 脚本查两个模型列表与分词端点。第 5 节的短生成才实际调用聊天模型，应通过同一网关别名返回非空正文。 |
| 3 知识 | 启用时执行 `sh "$DEP/check-site.sh" --site "$SITE" --stage knowledge` | 实际嵌入维度、配置、集合一致。旧索引需在独立集合重建并核对后切换。检查中文回执编码，分别核对可用记录数、集合点数和实际检索引用。仅命中候选不能证明已被调查采用。 |
| 4 服务 | 先启调查 HTTP，再启本次涉及的 UEBA、Fusion，最后启 dispatcher 和工作台。复用基础设施时只重建变更应用 | 每个角色先核实就绪及加载文件，检查两个进程的知识开关、配置指纹和模型预算。确认只有一个 dispatcher 持锁。核对消费组和消息位点后恢复新投递。 |
| 5 服务读回 | `sh "$DEP/check-site.sh" --site "$SITE" --stage services`，再执行 `dc ps --all` | 核查 `/readyz`、应用 OpenAPI、平台转发、日志目录和工作台。所有检查都用实际应用身份，不仅验证容器状态。 |

升级实际替换服务的命令如下。每次只给 `role` 指定经确认的变更服务。旧实例仍有运行任务时禁止强制重建调度器。

```bash
dc up -d --no-deps --no-build --pull never --force-recreate --wait "$role"
dc ps --all "$role"
```

## 5. 灵枢联调与业务验收

- 在平台后端网络检查 `SPIRITHUB_SOC_HTTP_BASE_URL`、`SPIRITHUB_SOC_HTTP_TRUSTED_ORIGIN`、用户映射和目标租户。可信来源的协议、主机及端口应与实际服务匹配。核对挂载在容器内的路径、文件类型、读取身份和有效映射，目录、空文件或仅有一个管理员映射都不能代替指定用户的验收。
- 先查告警、事件、案件，再查 `/api/v1/socai2/people`。负责人目录依赖 `SOCAI2_OWNER_DIRECTORY_PROFILE_FILE` 的绝对路径、匹配租户和非空 `user_ids`，还需有对应可用的用户记录。503 时查服务配置，空候选时查用户投影。不把只读桥接成功写成逐用户写操作验收。
- 在独立测试批次投放一次中性来源的合成活动。核对平台和湖两条路的选取条件、标题、来源、投递与接收回执，再核对事件成员。平台 `sent` 尚待确认，按投递 ID 查回执。核实分诊和诊断后只升案一次。每次动作以当前行版本和操作键跟踪。
- 查看任务详情的 `pending_queue_seconds`、每次尝试的 `queue_seconds`、`execution_seconds` 和模型步骤回执。等待重试的主任务与失败的历史轮次分开展示。执行未知先核实，不能直接重发。
- 案件分别核对初判、补查、综合研判、结论引用、报告版本及采用记录。`partial` 需继续读本轮 `partial-report`，核对失败环节、未查来源、缺少的依据和已有成果。没有合格结论时保持未采用。工具未查、查空、查询失败分别留痕。确认响应建议只读，不执行处置。
- 另核对沉淀知识确实参与本案的适用范围判断，能看到当轮采纳或未采纳原因。保留新批次、镜像摘要、配置指纹、前后位点及脱敏结果。日志与原件留在受控现场，工单不粘贴真实告警、模型正文或密钥。

<a id="checks"></a>

## 测试顺序与记录

**手头没有目标机器时先做 T0。** T1–T7 留到有相应环境再执行。21 只能验证它所接入的服务，不能证明另一套环境的驱动、推理、网络、知识集合或权限已验收。每步记录日期、环境、版本、操作、通过条件、结果和受控回执位置。未执行写“未测”，缺少可选依赖写“未接入”。不得把脚本退出码或旧批次成功当作本批结论。

| 编号 | 操作 | 通过条件 |
|---|---|---|
| T0 离线配置 | 在 1.2 源码根目录用已装项目测试依赖的 Python 执行下方测试。仅需本地 Git 和临时目录 | 新模板能生成配置。重新读取后服务名、分词模型、窗口、各段预算相符。32K 配置升级保留已有输出预算，二次应用无变动。安装源可归档并加载原生校验器。 |
| T1 介质和站点 | 依照安装指南第 1–3 节校验镜像、路径、卷、租户、地址和 Compose 项目。新装先核对模型，升级先核对在途任务与备份 | 制品版本一致，目标无冲突，已有数据和位点有可追溯基线。配置工具列出的 `PENDING` 逐项留待后续验证。 |
| T2 存储与消息 | 按第 4 节验证库、Redis、湖、Kafka。确认外部发布客户端实际拿到的 broker 地址、分区、消费组和起始位点 | 应用各身份能访问正确目标。原站无位点重置，新站等分区分配完成再投放。 |
| T3 模型及知识 | 执行 `--stage model`，另执行安装指南第 5 节两种分词和一次短生成。知识或图已启用再执行对应阶段 | 模型名及别名可查。纯文本及消息模板计数有效且容量一致。生成返回非空正文。启用知识时检查维度、集合和检索。 |
| T4 启动与平台 | 启动变更的角色，执行 `--stage services`。从平台侧以已映射用户读列表和负责人 | 各服务就绪，单一调度器持锁。租户与角色正确，接口可读。平台查询不会触发新调查。 |
| T5 告警到事件 | 在批准的测试来源中投放一个新批次，使用同一活动的两条平台规则命中和另一条无相同归并依据的活动。查平台回执、原生告警和事件成员 | 按启用的归并规则，前两条同事件，另一条单独成事件。投递与接收逐条对应。核对分诊、诊断任务和当轮有效判断，失败须可见原因。若另接湖通道，单列该通道的数量和回执。 |
| T6 事件到案件 | 只对上一步的双成员事件升案一次，读取同一轮的计划、任务、结果、依据、报告和采用状态 | 案件成员正确，已完成环节可读。正式报告单独验收。若为部分交付，查失败环节、依据和缺口，记录为“部分内容可读，完整报告未通过”。 |
| T7 收尾 | 停止本批投放，复核位点、任务、建议和日志，按第 6 节备好回退信息 | 无本批意外重复接收或在途未核项。建议与判断来源一致。异常记录保留，不为获得通过结果重复派发。 |

```bash
python3 -B -m pytest -q -p no:cacheprovider \
  deploy/offline/standalone/tests/test_site_policy_before_save.py \
  deploy/offline/standalone/tests/test_site_models_group.py
```

T0 在源码树使用隔离文件和测试替身，Docker 与模型接口不发真实请求。手中只有交付介质时，从 T1 开始。每次 `check-site.sh` 查看当次 `$SITE/receipts/site-check-*/checks.tsv` 与 `exit.tsv`。配置检查允许依赖尚未启动。知识出现 `pending_index` 和退出码 3 时，先核对集合和索引再验收。

### T5 和 T6 的只读核对

下表在应用或平台已授权的上下文中使用。原生接口统一加 `/api/v1/socai2`，ID 从本批受理结果和查询中取得。受理后优先用返回的 `status_url` 轮询，页面刷新不重复提交。

| GET 路径 | 要核对的内容 |
|---|---|
| `/alerts/{alert_id}`、`/incidents/{incident_id}` | 告警归属、成员与当前结论。业务 ID 和投递 ID 分开核对。 |
| `/alerts/{subject_id}/analysis-status`、`/incidents/{subject_id}/analysis-status` | 任务是否排队、是否已安排重试、当前有效判断与上次失败轮次。 |
| `/cases/{case_id}/history`、`/cases/{subject_id}/analysis-status` | 锁定同一案件、同轮运行和结果。 |
| `/cases/{case_id}/results/{result_id}/reports` | 核明确有正式版本，结果存在不能替代此项。 |
| `/cases/{case_id}/investigations/{run_id}/partial-report` | 部分交付时读取已完成环节、问题、缺少的依据和可用发现。 |
| `/cases/{subject_id}/response-advice` | 只在有合格来源时核对建议。没有来源的案件不得显示已执行处置。 |

<a id="rollback"></a>

## 6. 回退

配置校验失败时不切换。切换后若出现分词窗口不一致、模型别名失效、消费异常或身份错误，先停止本批新增写入，等待在途任务核实。按原挂载恢复旧介质与该版完整配置，按上节顺序仅重建变更的角色。恢复后复查同一任务、回执、消费位点和已建案记录。保留升级后的新数据，跨库版本回退先在隔离副本恢复验证。不得清卷、清 Redis、重置消费位点或批量重派。

### 依据与验证范围

流程依据为 2026-12-03 的 95 站点部署记录、部署回执、问题台账 S2-01 至 S2-13 与 S2-20 至 S2-33，以及模型评估报告第 10 节。原始材料不随发布包分发。1.2 在隔离目录通过 T0 的新装配置和 32K 到 256K 升级校验。21 做过独立业务联调，双成员案件可读部分结果，完整报告未通过。本轮尚未在 95 和昇腾推理机上执行升级，历史的整机重启与恢复检查也没有转记为通过。
