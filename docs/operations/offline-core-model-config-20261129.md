# 离线部署配置附录：调查核心、调度、模型与知识

本附录以子项目提交 **`789faaa365e1c291ca49069815cda19fd1320059`** 的源码和公开配置模板为依据，核对日期为 2026-11-29。核对时本地分支为 `V1.1`；`services/api/app`、`deploy/local-investigation`、`deploy/http-service`、`deploy/aisoc21` 与该提交比较，只有 `deploy/aisoc21/README.md` 存在文档差异，以下涉及的源码、JSON/TOML/YAML 模板一致。

这是既有 `complete-socai2-investigation-chain` 的配置交接，不增加业务行为或规格。表中数值是**源码缺省值或公开模板声明值**，不是 21 的运行读回。本轮没有读取私密运行配置、连接服务、调用模型、重启或部署。既有字典中的日期批次、测试数值和“已部署／未部署”只适用于原记录，不作为本附录的运行结论。

## 1. 填写规则与加载链

| 标记 | 部署人员的处理 | 是否可以省略 |
| --- | --- | --- |
| 必填 | 明确选择环境、资源、文件或模型身份 | 无源码缺省时不可省；模板已有值也须核对目标 |
| 模板值 | 一般保留交付模板中的预算、周期和结构 | **不等于源码缺省**；严格 JSON/TOML 要求的键仍必须存在 |
| 有缺省 | 源码确实给出缺省值，表中注明 | 可以按实际 loader 省略；离线地址、环境等仍应显式选择 |
| 启用时必填 | 对应功能启用后必须有有效配置 | 仅按该结构允许的省略、空值或关闭方式处理 |

调查执行器和 dispatcher 是内部 Python 调用，不提供新的监听端口。完整调度入口是：

```text
python -m app.socai2.analysis_dispatch_runtime --profile <容器内绝对JSON路径>
  → dispatcher JSON
    → lifecycle_policy_file
    → database_url_file / redis_url_file
    → logging_profile_file
    → executor_factory + executor_config_file
      → investigation_policy_file
      → SOCAI2_INVESTIGATION_POLICY 指定的同版 TOML
        → 包内 alert-input-v1.json / incident-input-v1.json / case-input-v1.json
      → SOCAI2_CASE_ALLOCATION_CONFIG_FILE
      → SOCAI2_SUBJECT_RISK_CONFIG_FILE（发生建案／续案时）
      → 模型路由环境 + 可用的租户模型配置
      → SOCAI2_KNOWLEDGE_PROFILE（选择知识检索时）
```

`analysis_case_executor:executors` **不会替代调用方设置** `SOCAI2_INVESTIGATION_POLICY`：它先调用 `active_policy()`，随后核对 `investigation_policy_file` 的内容 SHA。两处必须明确指向同版策略。`active_policy()` 每进程缓存一次；更换策略后需要由正常发布流程重建／重启相应进程。环境变量更新需要让新进程实际获得新环境，不能仅修改宿主文件就认定生效。

`Settings` 从进程环境和工作目录 `.env` 读取声明字段；但本附录许多 `SOCAI2_*` 和模型变量直接通过 `os.environ/os.getenv` 读取，**不会因为写入任意 JSON 或 `.env` 就自动进入进程环境**。容器应通过明确的 `env_file/environment` 或受控启动器加载。根 `.env.example` 中的 `SOCAI2_OPENAI_*` 名称不是 `TenantChatGateway` 直接读取的变量，须由对应启动器明确转换；不能代替第 5 节的 `OPENAI_* / LLM_*`。

配置文件只读挂载；凭据由受控文件／环境提供，不复制到 Git 或输出正文。dispatcher 完成回执、锁目录和日志目录需要持久可写空间。`dispatch.lock_file` 是程序创建并持有的运行锁，**不是需要预先提供内容的配置文件**。

## 2. 调度器、生命周期与执行器

依据：[调度入口](../../services/api/app/socai2/analysis_dispatch_runtime.py)、[调度策略](../../services/api/app/socai2/analysis_dispatch_config.py)、[完整模板](../../deploy/local-investigation/analysis-aic-dispatch.example.json)。以下顶层 13 个字段必须完整提供，未知字段拒绝；即便 `enabled=false`，仍先校验字段与路径结构。

### 2.1 Dispatcher JSON 全字段

| 字段 | 填写类别／源码缺省 | 类型、单位和约束 | 公开完整模板值／含义 |
| --- | --- | --- | --- |
| `enabled` | 必填；无缺省 | 严格 bool | `false`；关闭时不启动循环 |
| `tenant_id` | 必填；无缺省 | 可解析 UUID 的字符串 | 模板占位租户；须与入站、HTTP 和数据归属一致 |
| `database_url_file` | 必填；无缺省 | 绝对路径，文件正文为 SQLAlchemy URL | `/run/secrets/analysis-database-url`；此链使用已安装的 asyncpg 驱动 |
| `database_connect_args` | 必填；无缺省 | object，原样交给驱动；项目只校验对象类型 | 模板子项见下表 |
| `database_pool_size` | 模板值；无缺省 | int ≥ 1 | `5`；另固定 `max_overflow=0`，不是分析并发数 |
| `redis_url_file` | 必填；无缺省 | 绝对路径，文件正文为 Redis URL | `/run/secrets/analysis-redis-url`；包含明确逻辑 DB 和必要凭据 |
| `redis_socket_timeout_seconds` | 模板值；无缺省 | 有限 number > 0，秒 | `5`；Redis 命令通信超时 |
| `redis_connect_timeout_seconds` | 模板值；无缺省 | 有限 number > 0，秒 | `5`；Redis 建连超时 |
| `lifecycle_policy_file` | 必填；无缺省 | 绝对路径 | `/app/config/analysis-tasks.json` |
| `executor_factory` | 模板值；无缺省 | 启用时为恰含一个 `:` 的字符串 | `app.socai2.analysis_case_executor:executors`；导入后仍校验实际 handler |
| `executor_config_file` | 必填；无缺省 | 绝对路径 | `/app/config/analysis-aic-executors.json` |
| `logging_profile_file` | 必填；无缺省 | 绝对路径 | `/app/config/analysis-logging.json`；字段见第 9 节 |
| `dispatch` | 必填；无缺省 | 下表完整对象 | 调度、并发、回执和锁 |

`database_connect_args` 的完整公开模板为下列四个叶字段。它们是驱动／服务器参数，不是 dispatcher 自行验证的通用 Schema；不要混用 HTTP psycopg 连接参数。

| 路径 | 模板值 | 类型／单位与用途 |
| --- | --- | --- |
| `database_connect_args.ssl` | `require` | asyncpg SSL 选择；保留 TLS，不需要客户端证书／私钥 |
| `database_connect_args.timeout` | `5` | number，秒；连接建立等待 |
| `database_connect_args.server_settings.statement_timeout` | `"10000"` | PostgreSQL 设置字符串，毫秒；语句超时 |
| `database_connect_args.server_settings.lock_timeout` | `"5000"` | PostgreSQL 设置字符串，毫秒；锁等待超时 |

`command_timeout` 可作为 asyncpg 驱动参数显式加入对象，但不在这份完整公开模板中，项目没有为它设置默认值。驱动 URL、TLS 及连接参数必须成套选择。

| `dispatch` 字段 | 填写类别／源码缺省 | 类型、单位和约束 | 公开模板值／含义 |
| --- | --- | --- | --- |
| `namespace` | 必填；无缺省 | 字符串，`[a-zA-Z0-9:_-]+` | `socai2-analysis`；Redis 队列前缀，另按租户隔离 |
| `max_running_tasks` | 模板值；无缺省 | int ≥ 1 | `1`；当前单个 dispatcher **所有已注册种类共用的任务槽** |
| `poll_interval_seconds` | 模板值；无缺省 | 有限 number > 0，秒 | `60`；每轮调度后的等待时间 |
| `execution_timeout_seconds` | 模板值；无缺省 | 有限 number > 0，秒 | `3600`；本地任务尝试的外围期限 |
| `replenish_limit` | 模板值；无缺省 | int ≥ 1，任务数 | `100`；持久任务补入 Redis 的批量 |
| `priorities` | 模板值；无缺省 | 四个种类各一次的字符串数组 | `case_investigation, alert_triage, incident_diagnosis, knowledge_sync`；按顺序取普通队列 |
| `receipt_directory` | 必填；无缺省 | 绝对目录 | `/app/state/analysis-completions`；保存待确认完成回执 |
| `lock_file` | 必填；无缺省 | 绝对文件路径 | `/app/state/analysis-dispatch.lock`；同宿主唯一进程的 `flock` |

当前启动校验必须有 `case_investigation`、`alert_triage`、`incident_diagnosis` 三类执行器，各提供 `load/execute`。`knowledge_sync` 是允许的第四种队列名，当前完整工厂没有注册独立知识执行器；不能因优先级列表中出现它就宣称已启后台知识消费。A 被采用后的历史知识同步是另一条有界调用，见第 8 节。

旧 `analysis-dispatch.example.json`、`analysis-alert-*`、`analysis-ai-*` 只作旧结构参照，不是当前完整链的可用替代。启动多个 profile 不会形成一个共享全局 N；文件锁也不是跨宿主分布式锁。HTTP workers 不启动调度循环。

### 2.2 生命周期 JSON 全字段

依据：[loader](../../services/api/app/socai2/analysis_task_policy.py)、[模板](../../deploy/local-investigation/analysis-tasks.json)。七项全部必填、无源码缺省；dispatcher 由 `lifecycle_policy_file` 加载，其他调用方由 `SOCAI2_ANALYSIS_TASKS_CONFIG_FILE` 选择绝对路径，应使用相同策略。

| 字段 | 类型／单位／约束 | 模板值 | 作用 |
| --- | --- | --- | --- |
| `retry_limit` | int ≥ 0，次 | `1` | 同一 task 的自动重试上限，不含初试；仅适用可重试的已知故障 |
| `retry_delay_seconds` | int ≥ 0，秒 | `60` | 最早允许重试的等待时间 |
| `automatic_window_seconds` | int > 0，秒 | `604800` | 自动检查活动窗口，模板为 7 天 |
| `incident_check_interval_seconds` | int > 0，秒 | `14400` | 事件更新检查间隔，4 小时 |
| `case_check_interval_seconds` | int > 0，秒 | `21600` | Case 更新检查间隔，6 小时 |
| `default_limit` | int > 0，条 | `50` | 任务查询的默认分页大小 |
| `max_limit` | int ≥ `default_limit`，条 | `100` | 任务查询分页上限，不是队列总容量 |

### 2.3 完整执行器 JSON 与 Case 分配 JSON 全字段

依据：[工厂](../../services/api/app/socai2/analysis_case_executor.py)、[I 参数校验](../../services/api/app/socai2/analysis_incident_executor.py)、[Case 查询策略](../../services/api/app/socai2/case_execution_input.py)、[执行器模板](../../deploy/local-investigation/analysis-aic-executors.example.json)。各项全部必填、无源码缺省。

| 执行器字段 | 类型／约束 | 模板值 | 用途 |
| --- | --- | --- | --- |
| `investigation_policy_file` | 绝对路径；内容 SHA 与 `active_policy()` 相同 | `/app/config/investigation-policy.toml` | 该路径应装入当前 case-v1 策略正文，文件名本身不决定合同 |
| `incident.max_alerts_per_diagnosis` | int > 0，告警条数 | `100` | I 单轮选入成员上限；不是事件存储容量 |
| `incident.scan_batch_size` | int > 0，事件数 | `100` | 一次周期扫描的事件数 |
| `case.scan_batch_size` | int > 0，Case 数 | `100` | 一次周期扫描的 Case 数 |
| `case.query_window.before_seconds` | int ≥ 0，秒 | `3600` | 相对选中告警最早可靠时间向前扩展 |
| `case.query_window.after_seconds` | int ≥ 0，秒 | `3600` | 相对最晚可靠时间向后扩展；前后之和须 > 0 |
| `case.log_query.max_rows_per_query` | int > 0，行 | `50` | 实际行限取本值和 Run `max_rows_per_query` 的较小值；查询层可能另有更小上限 |

`SOCAI2_CASE_ALLOCATION_CONFIG_FILE` 必须是绝对路径。依据：[分配 loader](../../services/api/app/socai2/case_allocation_policy.py)、[模板](../../deploy/local-investigation/case-allocation.json)。四个叶字段全部必填、无源码缺省。

| 分配字段 | 类型／约束 | 模板值 | 用途 |
| --- | --- | --- | --- |
| `case.max_alerts` | int > 0 | `100` | 每个 Case 的成员容量，满额按分配流程续案；不等于 I 输入上限 |
| `source_page_size` | int > 0 | `200` | 遍历来源成员的单页大小，不把第一页作为完整来源 |
| `default_limit` | int > 0 | `50` | 关系／分配回执读取默认页大小 |
| `max_limit` | int ≥ `default_limit` | `100` | 关系／分配回执读取单页上限 |

建案／续案还依赖 `SOCAI2_SUBJECT_RISK_CONFIG_FILE` 的绝对路径，不能只给 dispatcher 分配容量。其 [公开模板](../../deploy/local-investigation/subject-risk.json) 的完整配置为：`schema_version` 固定 `socai2.subject-risk-policy.v1`；`version` 非空字符串（模板 `severity-priority-20261118-v1`）；`unknown_initial_severity` 为五档 severity 枚举（模板 `medium`）；`priority_by_severity.info/low/medium/high/critical` 各为 0–100 严格整数，模板依次 `10/30/50/75/95`。均无源码缺省；依据 [RiskPolicy](../../services/api/app/socai2/subject_risk_contracts.py)。它控制保存时的等级／优先级规则，不是模型 Token 配置。

## 3. 调查 TOML：模型次数、工具次数、Token 与期限

1.2 已按下方完整公开模板复核本节三层额度。21 现场值与完整模板有差异，尤其是案件模型调用次数，见[生效参数](../../deploy/aisoc21/release-1.2.md#queue)。

依据：[runtime_policy.py](../../services/api/app/socai2/runtime_policy.py)、当前完整公开模板 [investigation-policy-case-v1.toml](../../deploy/local-investigation/investigation-policy-case-v1.toml)。`version` 为非空字符串且长度 ≤ 100，模板 `socai2.investigation-policy.v1.2`；以下未单列“可选”的键均必填、无源码缺省。三个 Stage 对象必须恰含下列五项。

| Stage 字段 | 类型／单位／约束 | A：`alert_basic` | I：`incident_diagnosis` | Case：`case` |
| --- | --- | --- | --- | --- |
| `max_model_calls` | int ≥ 0，生成尝试数／Run | `2` | `8` | `6` |
| `max_tool_calls` | int ≥ 0，工具调用数／Run | `4` | `1` | `6` |
| `max_total_tokens` | int ≥ 0，整个 Run 输入与输出累计预算 | `131072` | `131072` | `393216` |
| `max_rows_per_query` | int ≥ 0，单工具查询行数上限 | `200` | `1` | `200` |
| `deadline_seconds` | int > 0，Run 期限／秒 | `300` | `300` | `1500` |

每次运行共享本层预算。完整模板内案件初判、补答、深查及综合研判共用 6 次模型额度。事件可用 1 次工具调用。是否已执行、是否有结果，以当轮步骤回执为准。

| 顶层字段 | 类型／约束 | 模板值 | 用途 |
| --- | --- | --- | --- |
| `single_model_timeout_seconds` | int > 0，秒 | `300` | 单次生成等待上限，实际还受剩余 Run 时间约束 |
| `final_reserve_seconds` | int > 0，秒 | `300` | 为 C6 预留时间；须 `single_model_timeout_seconds ≤ final_reserve_seconds < case.deadline_seconds` |
| `views.max_graph_bytes` | int > 16384，字节 | `1048576` | C5 派生图视图容量，不是原始材料存储上限 |

### 3.1 `model` 全字段

| 字段 | 类型／约束／源码缺省 | case-v1 模板值 | 含义 |
| --- | --- | --- | --- |
| `alias` | 非空字符串；必填 | `aisoc-investigation` | 发送请求的模型名必须与此一致；不能只改 env model |
| `protocol` | 非空字符串；当前计量策略只接受 `chat_completions` | `chat_completions` | 完整计量链使用的协议 |
| `schema_profile` | 非空字符串；调用端仅支持 `standard / vllm_grammar_v1` | `vllm_grammar_v1` | 与调用进程 `SOCAI2_MODEL_SCHEMA_PROFILE` 一致 |
| `context_tokens` | int > 0，Token | `65536` | 单次模型上下文窗口；tokenizer 返回的 `max_model_len` 必须完全相同 |
| `max_prepared_bytes` | int > 0，字节 | `1048576` | 模型业务视图准备上限；不替代实际 tokenizer 准入，也不删除数据库原件 |
| `final_reserved_input_tokens` | int > 0，Token | `48128` | C6 每次调用最低预留输入额度 |
| `final_reserved_calls` | int > 0，次 | `2` | 从 Case 总调用预算内留给 C6；不是额外赠送次数 |
| `incident_max_structure_whitespace` | 可省，源码缺省 `None`；如提供须 int ≥ 0，且 schema profile 为 `vllm_grammar_v1` | `8` | I 的结构空白 grammar 参数；不限制正文语义长度 |
| `output_tokens.A` | int，`0 < 值 < context_tokens` | `8192` | A 请求 `max_tokens` |
| `output_tokens.I` | 同上 | `8192` | I 请求 `max_tokens` |
| `output_tokens.C3` | 同上 | `16384` | C3 请求 `max_tokens` |
| `output_tokens.Deep` | 同上 | `8192` | Deep 请求 `max_tokens` |
| `output_tokens.C6` | 同上 | `16384` | C6 请求 `max_tokens` |
| `tokenizer.endpoint` | 必填 HTTP(S) URL，须有 hostname，无用户密码、query、fragment | `http://192.168.1.43:8000/tokenize` | **独立的完整计量端点**；这是模板地址，离线目标须明确重填 |
| `tokenizer.served_model` | 必填非空字符串 | `aisoc-test-investigation` | tokenizer 后端识别的模型，不必等于网关 alias，但必须对应同一模型与模板 |
| `tokenizer.timeout_seconds` | int > 0，秒 | `30` | 每次计量 HTTP 请求的 timeout；外围还受剩余阶段／Run 时间约束 |
| `tokenizer.safety_tokens` | int > 0，Token | `1024` | 准入及预留安全余量，不是实际 usage |
| `tokenizer.authentication` | 必填，当前只接受 `none` | `none` | 此实现不发送 tokenizer 鉴权头；需要鉴权的服务不能直接只填 URL 接入 |

还须满足 `final_reserved_input_tokens + output_tokens.C6 + tokenizer.safety_tokens ≤ context_tokens`。完整模板为 `48128 + 16384 + 1024 = 65536`；通常两次 C6 预留共 `131072` Token，已经包含在 Case 的 `393216` 中。有效预留次数按 `min(final_reserved_calls, max(1, Run.max_model_calls - 1))` 计算。

### 3.2 实际计量与并发口径

依据：[TokenMeter](../../services/api/app/socai2/token_budget.py)、[共享预算检查](../../services/api/app/socai2/baseline_analysis.py)、[C6 预留](../../services/api/app/socai2/baseline_capacity.py)。每次准备好最终 wire body 后，计量器依次发送两个 tokenizer 请求：一份带 `messages` 和后端 chat template，一份对非 messages 的请求包络计量。它们不是两次模型生成，不消耗 `max_model_calls`，也不是业务工具次数。

| 计量名称 | 计算／限制 |
| --- | --- |
| Run 预算预留 | `chat_tokens + envelope_tokens + safety_tokens + 本阶段 output_tokens`；保守包络计数包括 Schema 等非 messages 字段 |
| 单请求上下文准入 | 对已识别的纯文本 `vllm_grammar_v1` 请求形状：`chat_tokens + safety_tokens + output_tokens`；其余形状另加 `envelope_tokens` |
| 实际使用量 | 使用 provider 报告并验证的 usage；未知不计零，按已保存的 reservation 保守占用或明确阻断 |
| C6 预留 | 非 C6 阶段先扣留最终调用次数、Token 和时间；C6 自己仍需重新计量并满足剩余总预算 |
| 任务并发 | `dispatch.max_running_tasks`；与每 Run 调用次数、连接池、网关／推理引擎并发独立 |
| 嵌入并发 | 公开 Ollama 模板 `OLLAMA_NUM_PARALLEL=1`；不等于生成模型并发 |

请求量未超字节上限并不表示能进模型窗口；窗口容得下也不表示 Run 累计预算尚足。tokenizer 失败、模型／协议不匹配或返回窗口不符会在生成前停止，不使用字符数估算冒充精确计量。单个请求 `temperature=0` 由当前执行器写入，不是这里提供的可变配置字段。

### 3.3 `query_transport`、工具字典与标签字典

`query_transport` 顶层在策略 loader 中可省，缺省 `None`；**旧 C4 v1 查询实际执行时必需**。当前 case-v1 模板完整提供四项，均有限 number > 0；`query_timeout_seconds` 还须 ≥ 1。C4 v2 使用第 7 节的湖查询 profile.transport，不能把这两处当作一个全局值。

| `query_transport` 字段 | 模板值／秒 | 用途 |
| --- | --- | --- |
| `query_timeout_seconds` | `20` | 与调用者剩余时间取较小值后约束查询，服务端执行秒数向下取整 |
| `connect_timeout_seconds` | `10` | 独占 ClickHouse 客户端连接／同步请求等待 |
| `send_receive_timeout_seconds` | `25` | 传输收发等待 |
| `close_timeout_seconds` | `5` | 关闭工作线程的观察期限；超时不代表线程已退出，不提前释放仍被占用的槽 |

`tools` 是非空字典。当前四个键为 `process_activity`、`network_connections`、`authentication_activity`、`product_host_details`；每项必须恰有 `purpose/inputs/can_answer/cannot_answer` 四个非空字符串。它们解释已有能力，不添加工具实现、SQL 或权限。

`labels` 必须恰有非空 `version` 与 `entries` 对象；每个 `entries.<id>` 必须恰有非空 `name/description/source_url/verified_on` 字符串，`source_url` 必须为 HTTPS。模板版本 `socai2.attack-labels.20261107`，条目 `TA0009/T1005`。完整文字保留在 [TOML 原件](../../deploy/local-investigation/investigation-policy-case-v1.toml)，不维护第二份提示词；这些标签不是本案独立证明。

### 3.4 历史公开模板差异

| 模板 | A／I 调用上限 | A／I 总 Token | Case 总 Token | 输入准备／C6 输入预留 | 活动 IO profile |
| --- | --- | --- | --- | --- | --- |
| `investigation-policy.toml` | `1 / 1` | `24000 / 24000` | `131072` | `262144` 字节／`16384` Token | 三份均未选择 |
| `investigation-policy-incident-v1.toml` | `1 / 1` | `24000 / 24000` | `131072` | 同上 | 仅 I |
| `investigation-policy-ai-v1.toml` | `2 / 2` | `24000 / 24000` | `131072` | 同上 | A、I |
| **`investigation-policy-case-v1.toml`** | **`2 / 2`** | **`131072 / 131072`** | **`393216`** | **`1048576` 字节／`48128` Token** | **A、I、Case** |

前三份输出额度为 A/I `3000`、C3 `4096`、Deep `3000`、C6 `8192`；完整模板输出额度见 3.1。普通 TOML 和 case-v1 有 `query_transport`，incident-v1 和 ai-v1 没有；只有 case-v1 声明 `incident_max_structure_whitespace=8`。四份相同的 `version` 字符串不能用于判定内容相同，必须比较完整 SHA。历史模板能解析不等于能通过当前完整工厂的 `require_execution_profiles()`。

## 4. 包内输入输出 profile：完整字典入口及当前差异

配置选择键为 `alert_io.profile`、`incident_io.profile`、`case_io.profile`，各对象必须恰有 `profile` 一项。值是 `runtime_policy.py` 同目录内 `.json` 文件名，不能是外部绝对路径或含目录的路径。当前分别选择 [alert-input-v1.json](../../services/api/app/socai2/alert-input-v1.json)、[incident-input-v1.json](../../services/api/app/socai2/incident-input-v1.json)、[case-input-v1.json](../../services/api/app/socai2/case-input-v1.json)。这些是随源码冻结的业务合同，不是逐环境手改提示词的部署槽。

完整结构字典复用 [A/I 字段字典](deployment-models.md#41-a与i共同结构及差异) 和 [Case 字段字典](deployment-models.md#42-case当前数值选择和输出配置)。它们逐组列出 `render`、`rules`、`hierarchy`、正文／别名映射、`presentation`、知识选择、前序材料选择与输出字段。原件提供全部具体路径、枚举映射和提示正文。本次按固定源码补充／修正以下差异；与旧说明冲突时以本表及固定源码为准：

| 配置路径 | 类型／源码缺省或约束 | 固定提交的值／用途 |
| --- | --- | --- |
| A `version` | 必填固定版本 | `socai2.alert-boundary.v1` |
| A `render.revision` | 包内字符串 | `alert-business-input-v2` |
| A `no_escalation_min_confidence` | 可省；省略无阈值；如有须 int/float 且 `0 < 值 ≤ 1` | `0.85`；仅在当前采用、自动 A、完整答复、benign/false_positive 且无建议等条件全部成立时参与不升级判断，不是通用模型准确率或 I／Case 阈值 |
| I `version / render.revision` | 包内字符串 | `socai2.incident-boundary.v1 / incident-business-input-v4` |
| A/I `output_validation.prose_alias_format` | 当前活动执行必需 | `namespaced_v1`；loader 可读某些旧 I，实际执行不得缺此合同 |
| Case `program_output.version / c3_coverage` | 当前活动执行必需 | `socai2.case-program-output.v2 / true` |
| Case `c3_input_selection.version` | 包内字符串 | `c3-business-input-v7` |
| Case `c3_input_selection.material_unmapped_paths` | 可省为 `[]`；无重复路径数组 | 仅允许 `$.ocsf_json.unmapped`、`$.raw_json.raw_event.ocsf_event.unmapped`；模板同时选择两处 |
| Case `c3_input_selection.material_unmapped_serialized_paths` | 可省为 `[]`；非空时前一项也须非空 | 允许 `$.raw_text`、`$.raw_json.raw_event.source_ocsf_json`、`$.ocsf_json.raw_data`、`$.raw_json.raw_event.ocsf_event.raw_data`；模板选择全部四处 |
| Case `c3_input_selection.material_mirrors[]` | 可省为 `[]`；每项恰有 `source_path/object_path` | 两个路径须以 `$.raw_json.raw_event.` 开头，各段为标识符；source 唯一且两路径不同。模板将序列化 `source_ocsf_json` 与 `ocsf_event` 配对 |
| Case `c3_input_selection.material_backend_paths` | 必需路径数组；无重复 | `$.raw_json.source`、`$.raw_json.field_metadata.lake_ingress`；只按定义路径选择 |
| Case `c3_input_selection.material_backend_reference_paths` | 可省为 `[]`；必须是上一项子集 | 模板仅 `$.raw_json.field_metadata.lake_ingress`；保留必要后台引用映射 |
| Case `c3_completion.max_attempts` | 必需整数 `0` 或 `1` | 模板 `1`，是最多一次补答；**不是省字段后会自动取 1 的源码缺省**，仍受 Case 总次数／Token／时间限制 |
| Case `c3_output.max_findings / max_followups` | 必需 int，分别 `0–24 / 0–12` | 模板 `5 / 2`；24／12 为现行存储容量校验界限 |
| Case `enrichment.reserved_tool_calls` | 必需非负 int | `2`；有效值还受工具总额度一半限制 |
| Case `enrichment.paired_source_penalty` | 必需非负 int | `100` |
| Case `enrichment.priorities` | 六种来源各必需非负 int | assets `100`、knowledge `90`、threat_intel `80`、ueba `70`、history `60`、graph `50` |
| Case `knowledge_selection.stage_max_characters.C3/Deep/C6` | 各必需非负 int，字符 | `12000 / 8000 / 8000`；是模型知识视图选择，不是 tokenizer Token 数 |
| Case `knowledge_selection.stage_purposes` | C3/Deep/C6 各为非空用途数组 | C3/C6 三用途；Deep 为 `investigation_guidance` 与 `historical_case_reference` |
| Case `knowledge_selection.deep_question_purposes / final_question_purposes` | 可省为 `{}`；每种问题的用途数组须为相应 stage 用途子集 | 模板 `authorization=[]`；明确为空，不自动补成三用途 |
| Case `token_measurement.stage / command_timeout_seconds` | 包内验证元数据 | `C3 / 45`；生产计量／生成路径未读取此组，运行超时按 TOML 与 Run 期限 |

三份 profile 的完整字典其余组沿上述链接；`material_mirrors` 等新增路径规则已在本表补齐。修改 `render/rules/hierarchy` 等正文选择内容需要按原 change 设计并直接验证，不能因 JSON 可解析就称模型质量通过。全部 profile 与其 SHA 必须随完整源码包提供，不能只打包 `.py`。

## 5. 调用进程模型环境与解析优先级

依据：[TenantChatGateway](../../services/api/app/socai2/baseline_analysis_model.py)、[resolver](../../services/api/app/services/llm_resolver.py)、[alias/key 解析](../../services/api/app/services/model_aliases.py)、[协议适配](../../services/api/app/socai2/model_protocol.py)。以下是调查核心读取的变量；LiteLLM 上游变量另见第 6 节。

| 变量 | 填写类别／源码缺省 | 类型／加载与影响 |
| --- | --- | --- |
| `OPENAI_BASE_URL` | 必填路由选择之一；空 | 非空字符串优先于 `LLM_BASE_URL`；支持 base 或完整 chat-completions URL |
| `LLM_BASE_URL` | 必填路由选择之一；空 | 仅前者空时采用 |
| `OPENAI_MODEL` | 必填模型选择之一；空 | 优先于 `LLM_MODEL`，再优先于 `AISOC_LLM_MODEL` |
| `LLM_MODEL` | 同上；空 | 模型名称，最终须与 TOML `model.alias` 一致 |
| `AISOC_LLM_MODEL` | 同上；空 | 第三个模型名称候选 |
| `LLM_GATEWAY_URL` | 启用自动网关路由时必填；空 | 没有显式 base 且环境模型为 `aisoc-` alias 时才采用；环境模型也未填时该路径使用 `aisoc-summary`，不能误认为自动选调查 alias |
| `OPENAI_API_KEY` | 启用生成时需要有效凭据来源；空 | 显式 base 路径先用本项，再 `LLM_API_KEY`；base 显式指向网关时这里仍应为网关客户端凭据 |
| `LLM_API_KEY` | 直接／显式 base 路径的备选；空 | 不属于自动采用网关路径的 key 备选 |
| `LITELLM_MASTER_KEY` | 自动采用网关时必填来源之一；空 | 自动网关路径优先取本项，再 `OPENAI_API_KEY` |
| `SOCAI2_MODEL_PROTOCOL` | 有缺省 `chat_completions` | 调用端还识别历史 `deepseek_responses`，但当前 `ModelPolicy` 计量链只允许 `chat_completions`；不能据适配器存在就启用另一协议 |
| `SOCAI2_MODEL_SCHEMA_PROFILE` | 有缺省 `standard`；当前模板需显式设 `vllm_grammar_v1` | 两种可选值；与 TOML 不一致会在计量时失败 |
| `AISOC_AGENTS_LLM_CONTRACT_MAX_CHARS` | 有缺省 `60000` | `int()` 解析，**每条 message 字符数**；导入时读取。不是字节／Token；离线部署须与准备容量协调，1 MiB 模板不能沿用 60000 后宣称支持所有 1 MiB 输入 |
| `AISOC_AGENTS_LLM_CONTRACT_ENFORCED` | 有缺省 `1`（开启） | 导入时读取；`0/false/False/no/off` 关闭，其他值开启。此文档不要求关闭；守卫在真正 POST 前运行，拒绝会保留未发送状态 |
| `AISOC_AIRGAPPED` | Settings 缺省 `false`；离线应显式选择 | 出站模型、tokenizer、embedding、vector 受相关调用处 airgap 检查；resolver 另从 env 识别 `1/true/yes` 并拒绝 OpenAI 公网默认 |
| `AISOC_AIRGAP_ALLOWLIST` | 有缺省 `[]` | Settings 接受逗号分隔主机列表；精确主机／子域匹配。私有 IP、裸服务名及源码定义的内部后缀另被允许；不是运行时 DNS 探测，也不替代网络隔离 |

源代码仍有通用 resolver 的末级回落：base `https://api.openai.com`、model `gpt-4o-mini`。**这不是离线部署可沿用的目标。** 离线应完整提供本地 URL、与策略匹配的模型名及服务要求的凭据，缺 key 时生成被拒绝。当前无 `AISOC_MODEL_PIN_INVESTIGATION` 直接接入 `TenantChatGateway` 的路径；其他 API role helper 的 pin 不能替代这条链的 `OPENAI_MODEL/LLM_MODEL`。

代理与 CA 环境的继承也不同：当前生成路径 [safe_chat_completions_request](../../services/api/app/services/llm_safety.py) 创建 `httpx.AsyncClient(timeout=...)`，没有关闭 `trust_env`，沿 HTTPX 默认继承代理／证书环境；`HTTP_PROXY/HTTPS_PROXY/ALL_PROXY/NO_PROXY` 以及 `SSL_CERT_FILE/SSL_CERT_DIR` 可能影响该客户端。第 6 节计量客户端显式 `trust_env=False`，不沿用这些 HTTPX 环境设置；知识 [Vectors](../../services/api/app/socai2/knowledge_vectors.py) 也未关闭 `trust_env`。这些变量在本项目没有统一模板值或必填规则，离线部署应明确核对进程配置，不能因生成端可达就推断 tokenizer 可达，也不能以一个 `NO_PROXY` 配置认定全部客户端行为相同。本文没有读取进程实际环境。

两个易混淆的通用配置不控制上述执行链：`AISOC_OLLAMA_URL` 在 [llm_runtime.py](../../services/api/app/services/llm_runtime.py) 默认 `http://ollama:11434`，只供模型运行状态探针（固定 `4.0` 秒）使用，不替代 `knowledge-profile.embedding.url`；Settings 的 `QDRANT_URL` 默认 `http://localhost:6333`，不替代知识 profile 的 `vector.url`。

启用的 `tenant_llm_credentials` 可逐字段覆盖环境的 `base_url/model/api_key_vault`；空字段不覆盖，凭据解密失败或查询失败可回到环境基线。它不是只改一份环境就必然生效的纯 env 路由。URL 后缀规则：完整 `/chat/completions` 保留；结尾 `/v数字` 加 `/chat/completions`；其余 base 加 `/v1/chat/completions`。这些解析规则应离线核对，不在本轮查询租户记录。

若使用租户加密凭据，以下 [vault 配置](../../services/api/app/security/credential_vault.py) 为依赖：`ENV/ENVIRONMENT` 源码均默认 `development`，部署应明确环境；`AISOC_CREDENTIAL_KEY` 默认空，生产使用时须有效 Fernet key；`AISOC_CREDENTIAL_KEY_ROTATION_FROM` 默认空，为逗号分隔旧 key；`AISOC_CREDENTIAL_ENVELOPE` 默认 `off`，允许 `off/local/aws`；`AISOC_CREDENTIAL_KEK` 和 `AISOC_CREDENTIAL_KEK_ROTATION_FROM` 默认空，`local` 模式须提供有效 KEK 及所需旧 KEK；`AISOC_KMS_KEY_ID` 默认空，`aws` 模式必填且引入 KMS 依赖。已有密文必须用匹配配置读取，不能为离线迁移临时更换 key；本附录不把 AWS KMS 当作离线默认依赖。

## 6. LiteLLM 与生成模型离线供给

完整字段字典复用 [网关全部路由／YAML／Compose 配置](deployment-models.md#2-litellm网关)，对应 [litellm.config.yaml](../../deploy/aisoc21/litellm.config.yaml)、[compose.gateway.yml](../../deploy/aisoc21/compose.gateway.yml)。本次固定提交与该字典列出的公开配置一致；下列项目专门用于防止混淆路由和容量：

| 配置组 | 全部相关字段及模板值／要求 |
| --- | --- |
| `model_list[]` | `model_name`；`litellm_params.model/api_base/api_key`。五条 alias：triage/recon/summary 使用 `AISOC_LLM_MODEL_FAST`，investigation/report 使用 `AISOC_LLM_MODEL_DEEP`；所有路由 `api_base` 引用 `AISOC_LLM_API_BASE`、`api_key` 引用 `OPENAI_API_KEY` |
| 网关环境 | `AISOC_LLM_MODEL_FAST`、`AISOC_LLM_MODEL_DEEP`、`AISOC_LLM_API_BASE`、`OPENAI_API_KEY`、`LITELLM_MASTER_KEY` 均无本项目源码缺省，启用对应网关路由时明确填写；上游 model 应包括固定 LiteLLM 版本所需 provider 标识 |
| `litellm_settings` | `drop_params=true`；`callbacks=[prometheus]`；`require_auth_for_metrics_endpoint=false`；`request_timeout=os.environ/AISOC_LITELLM_REQUEST_TIMEOUT` |
| `router_settings` | `num_retries=0`；`fallbacks=[]`；`allowed_fails=3`；`cooldown_time=30` 秒；不是 dispatcher 生命周期重试或模型纠正次数 |
| `general_settings` | `master_key=os.environ/LITELLM_MASTER_KEY`；客户端到网关的 key 与网关到上游的 key 分开 |
| Compose 加载 | `name=socai2`、`services.litellm`；固定 `image` 摘要、`pull_policy=never`；`env_file` 为明确宿主私密路径；`environment.AISOC_LITELLM_REQUEST_TIMEOUT="300"` 覆盖同名 env_file 项；`command` 明确 config 路径及端口 `4000` |
| Compose 监听／挂载 | `ports=[127.0.0.1:14000:4000]`；`volumes` 将公开 YAML 只读挂到 `/etc/litellm/config.yaml`；容器网络和宿主回环端口不能互换 |
| Compose 资源／约束 | `user=10001:10001`；`read_only=true`；`tmpfs=/tmp:rw,nosuid,size=512m,mode=1777`；`cap_drop=[ALL]`；`security_opt=[no-new-privileges:true]`；`ulimits.nofile.soft/hard=65536/65536`；`cpus=4`；`mem_limit=8g`；`restart=unless-stopped` |
| Compose 健康检查 | `healthcheck.test` 调 `/health/liveliness`（内部请求 timeout `4` 秒）；`interval=10s`、`timeout=5s`、`retries=12`；仅存活检查 |

受管理的 LiteLLM 服务存在，不表示调查请求必经它；实际路由由第 5 节 resolver 与租户覆盖决定。本轮仅核源，不声明当前调查目标或上游权重。

所审的公开部署模板没有交付一套生成引擎／tokenizer 的完整启动配置。离线安装需要另外明确提供：兼容 `chat_completions` 与所选 Schema 能力的生成服务、实际权重与 tokenizer 文件、chat template、served-model 名称、上下文窗口、GPU／内存资源和引擎自己的并发设置，以及 `/tokenize` 接口。**不能从 `max_running_tasks` 或 `max_model_calls` 推断 vLLM 的并发或 GPU 容量。** 本附录不补造引擎默认参数，不把远端模板地址当成随包自带服务。

`BackendTokenMeter` 使用 `httpx(..., trust_env=False)`，POST body 要求后端支持 `messages` 或 `prompt`、`model`、`add_special_tokens=false`、`return_token_strs=false`，chat 请求还带 `add_generation_prompt=true`。响应至少应有非负整数 `count`、等于策略窗口的整数 `max_model_len`。即使生成 endpoint 能用，缺这个兼容 tokenizer 仍不能通过当前计量准入。Schema／chat template／窗口须与生成后端匹配。

## 7. 调查来源开关与查询连接

核心无需新增来源 HTTP 监听。`assets/history/threat_intel` 使用既有调查事务中的 PostgreSQL 原生表；配置开关不证明表中有数据。A 固定选择其背景来源，I 不新增工具；Case 按冻结选择计划与总工具预算使用来源。

| 配置项 | 源码缺省／填写要求 | 实际用途 |
| --- | --- | --- |
| `SOCAI2_SOURCE_UEBA_ENABLED` | `false`；仅小写化后 `true/1` 开启 | Case UEBA 背景读取，来源为现有 PG 数据 |
| `SOCAI2_SOURCE_KNOWLEDGE_ENABLED` | 同上 | Case C2 知识来源开关；配置 profile 与开关是两件事 |
| `SOCAI2_SOURCE_GRAPH_ENABLED` | 同上 | Case 身份图背景来源；还须下述专用图连接 |
| `SOCAI2_SOURCE_PRODUCT_HOST_ENABLED` | 同上 | `product_host_details`；仍要求冻结连接器、明确主机与已接入的产品工具 |
| `SOCAI2_KNOWLEDGE_PROFILE` | 无缺省；语义知识功能启用时必填 JSON 路径 | loader 没有强制绝对路径校验，部署应显式用绝对路径；若未配置，旧 knowledge 适配分支是 PG 英文全文检索，不是嵌入检索 |
| `CLICKHOUSE_HOST` | Settings 缺省 `localhost`，应明确环境 | native 查询主机；空或关闭开关时不可用 |
| `CLICKHOUSE_PORT` | Settings 缺省 `9000` | native 端口，不能直接换成 HTTP `8123` |
| `CLICKHOUSE_DATABASE` | Settings 缺省 `aisoc` | 客户端连接库；v2 profile.database 必须相同 |
| `CLICKHOUSE_USER / CLICKHOUSE_PASSWORD` | 缺省 `default / 空`；启用查询时明确提供 | 受控普通查询身份；密码不写本文 |
| `AISOC_DISABLE_CLICKHOUSE` | Settings 缺省 `false` | `true` 禁用 LakeGateway 的 ClickHouse 路径 |
| `SOCAI2_LAKE_DATABASE` | 缺省 `aisoc`，须 `[A-Za-z_][A-Za-z0-9_]{0,62}` | 旧 v1 绑定 SQL 库名；不是 v2 profile 的替代 |
| `SOCAI2_LAKE_QUERY_PROFILE_FILE` | Settings 缺省空；v2 查询启用时必填 | 选择 JSON，当前读取端缺失返回不可用；已有 v1 冻结绑定另按旧合同识别 |
| `AISOC_IDENTITY_GRAPH_CONFIG_FILE` | 无缺省；启用图读取时必填 | 专用 JSON，文件存在且权限不得含 group/other 位；不回落到通用 `NEO4J_URI` |

专用图 JSON 必须恰有四个非空字符串：`uri/username/password/database`。`uri` 允许 `bolt/bolt+s/bolt+ssc/neo4j/neo4j+s/neo4j+ssc`，须有主机，不含 URI 用户密码、query、fragment，路径仅空或 `/`；`database` 目前固定 `neo4j`。四项无源码缺省，凭据保留受控文件。依据 [专用图读取](../../services/api/app/db/neo4j.py)。该路径连接池 `5`、连接／取连接等待各 `5` 秒、事务重试 `0`，以及 [身份查询](../../services/api/app/services/incident_context.py) 的 `8.0` 秒等待是当前源码固定值，没有对应部署字段；不是通用 Neo4j 服务连接池设置。

湖查询 JSON 依据 [LakeQueryProfile](../../services/api/app/socai2/lake_queries.py) 与 [公开模板](../../deploy/aisoc21/lake-query-3f/query.example.json)。全部字段必填，无源码缺省：

| 字段 | 类型／约束与用途 |
| --- | --- |
| `version` | 固定 `socai2.lake-query.v1` |
| `database` | 与 `CLICKHOUSE_DATABASE` 相同，合法 SQL 库标识 |
| `scopes[]` | 非空、不重复数组；每项恰含 `tenant_id`（UUID）、`source_namespace`（字符串 ≤ 512）、`mapping_version`（`spirithub-ocsf-lake-v1` 或空）；source 与 mapping 的非空状态须一致 |
| `default_page_size` | 正整数，读取默认页大小 |
| `max_page_size` | 正整数且 ≥ default；也约束证据查询单次行数 |
| `max_window_seconds` | 正整数，查询时间窗秒数上限 |
| `max_result_bytes` | 正整数，结果字节限制；不是模型输入 Token 预算 |
| `transport.query_timeout_seconds` | 有限 number ≥ 1，查询秒数上限 |
| `transport.connect_timeout_seconds` | 有限 number > 0，连接秒数 |
| `transport.send_receive_timeout_seconds` | 有限 number > 0，收发秒数 |
| `transport.close_timeout_seconds` | 有限 number > 0，关闭观察秒数 |

此查询模板的 `database=aisoc`、scope 租户与来源是公开占位选择，部署时须明确核对。数值模板为 `default_page_size=20`、`max_page_size=100`、`max_window_seconds=34560000`（400 天）、`max_result_bytes=67108864`（64 MiB）；四项 transport 依表顺序为 `30/5/30/5` 秒。它们都不是 loader 缺省，也不能用来覆盖当前环境的明确选择。

PG、Redis、ClickHouse、Qdrant 等服务本体的安装／监听／持久化配置由 [离线 Fusion 与数据存储附录](offline-fusion-datastore-config-20261129.md) 和 [数据存储字段字典](deployment-datastores.md) 承接；这里的连接配置不启动数据库。对外 HTTP 的监听、可信上下文及读写连接沿 [HTTP 完整字典](../../deploy/http-service/CONFIGURATION.md)，不能将其 worker 数当作调查并发。

## 8. 知识、嵌入与向量检索全字段

依据：[knowledge_config.py](../../services/api/app/socai2/knowledge_config.py)、[公开 JSON](../../deploy/local-investigation/knowledge-profile.json)、[向量客户端](../../services/api/app/socai2/knowledge_vectors.py)。配置模型为 strict，未知字段拒绝。除 `history=null`、`history.sync_after_adopted_triage=false`、`history.sync_timeout_seconds=null` 三处源码缺省外，以下字段均须显式提供。

### 8.1 连接与容量

| 字段 | 类型／单位／约束 | 公开模板值／填写方式 |
| --- | --- | --- |
| `version` | 固定字符串 | `socai2.case-knowledge.v1` |
| `embedding.url` | HTTP(S) 完整 URL | `http://ollama-embedding:11434/api/embed`；部署必填，当前客户端为 Ollama 原生嵌入协议 |
| `embedding.model` | 非空字符串 | `qwen3-embedding:0.6b`；响应 model 必须相同 |
| `embedding.dimension` | int > 0 | `1024`；每个向量须同维、数值有限且非全零 |
| `embedding.timeout_seconds` | int > 0，秒 | `90`；单次 HTTP 请求 |
| `embedding.options` | 必填 object，项目不验证任意子项 | 模板 `num_gpu=0, num_thread=16, num_ctx=32768`，原样交给 Ollama；不是主分析模型的窗口／并发 |
| `vector.url` | HTTP(S) base URL | `http://192.168.1.21:6333`；部署必填，不代表本轮运行值 |
| `vector.collection` | 字符串，`[A-Za-z0-9_-]+` | `socai2_knowledge_qwen06b_1024`；明确知识集合，已有集合必须维度匹配且距离为 Cosine |
| `vector.api_key_file` | **键必填**，字符串或 null | `/run/knowledge/qdrant-key`；鉴权启用时提供文件，null 时不发 `api-key` 头；loader 未强制绝对路径，部署应使用绝对路径 |
| `vector.timeout_seconds` | int > 0，秒 | `20`；单次向量 HTTP 请求 |
| `topics.material_paths` | 非空字符串数组 | 四处观察路径，完整值见模板；只用于产生检索词 |
| `topics.label_paths` | 字符串数组，可空 | 告警 title／检测规则路径；标为标签线索 |
| `topics.max_value_characters` | int > 0，字符 | `512`；单个检索词取值上限，不截原件 |
| `topics.max_query_characters` | int > 0，字符 | `4096`；完整查询超过上限则不可执行 |
| `topics.max_queries` | int > 0，选择器数 | `12`；单次知识查询上限，不是模型生成次数 |
| `max_index_chunks` | int > 0，文档块数 | `24`；单次索引必须非空且不超过本值 |
| `max_chunk_characters` | int > 0，字符 | `1600`；普通知识正文上限；历史卡片另用专门额度 |

### 8.2 `purposes` 全字段

必须包含 `technical_explanation`、`investigation_guidance`，只允许再加 `historical_case_reference`；历史用途存在当且仅当 `history` 对象存在。各 purpose 必须完整提供下列八项，无源码缺省。

| `purposes.<用途>` 子字段 | 类型／约束 | 模板／用途 |
| --- | --- | --- |
| `label` | 字符串 | 用途显示名 |
| `template` | 字符串，恰含一次 `{topic}` | 用该用途的指令构造检索词；完整正文在原件 |
| `doc_kinds` | 非空字符串数组 | 技术解释 `wiki/other/runbook`；取证指导 `runbook/playbook/sop/other`；历史参考 `other` |
| `tag` | 字符串 | `knowledge:<用途>`；用于文档用途标记 |
| `limit` | int > 0 | 技术解释／取证指导各 `2`，历史参考 `1`；适用性过滤后的保留数量 |
| `candidate_limit` | int ≥ `limit` | 三用途均 `8`；向量候选数 |
| `score_threshold` | float，`-1 ≤ 值 ≤ 1` | 三用途均 `0.45`；相似度门槛，不是事实置信度 |
| `use` | 字符串 | 结果使用边界，保留知识／历史角色 |

### 8.3 `history` 与 `applicability` 全字段

| 字段 | 类型／约束／缺省 | 公开模板值／用途 |
| --- | --- | --- |
| `history` | 可省为 null；启历史用途时必填对象 | 模板启用历史用途 |
| `history.lookback_days` | int > 0，天 | `90`；相对当前范围起点回看 |
| `history.max_import_alerts` | int > 0，告警数 | `8`；单次历史卡片导入上限 |
| `history.max_card_characters` | int > 0，字符 | `16000`；历史卡片正文上限 |
| `history.observation_paths` | 非空字符串数组 | 观察投影路径，完整值见原件 |
| `history.sync_after_adopted_triage` | bool，源码缺省 `false` | 模板 `true`；只在 A 结果已采用且有知识 profile 时进行一次维护尝试 |
| `history.sync_timeout_seconds` | 可省为 null；如提供 int > 0，秒；上一项 true 时必须非空 | 模板 `120`；包含导入、索引及回执的整体时间 |
| `applicability.tag_prefix` | 非空字符串 | `applies:` |
| `applicability.generic_tag` | 非空字符串 | `applicability:generic` |
| `applicability.facets` | 非空 facet 映射 | 定义下表五类条件；名称本身不是 loader 固定枚举 |
| `applicability.facets.<name>.paths` | 非空字符串数组 | 从对应原观察读取条件 |
| `applicability.facets.<name>.normalization` | `exact/casefold/basename_casefold` | 精确、忽略大小写、文件基名再忽略大小写 |
| `applicability.facets.<name>.topic` | bool | 是否可作为历史参考主题条件 |

| 模板 facet | 模板路径 | normalization | topic |
| --- | --- | --- | --- |
| `ocsf.process.name` | `$.ocsf_json.process.name` | `basename_casefold` | `true` |
| `ocsf.activity.action` | `$.ocsf_json.activity.action` | `casefold` | `true` |
| `ocsf.class_uid` | `$.ocsf_json.class_uid` | `exact` | `true` |
| `ocsf.device.os.name` | `$.ocsf_json.device.os.name` | `casefold` | `false` |
| `ocsf.metadata.product.name` | `$.ocsf_json.metadata.product.name` | `casefold` | `false` |

知识 prepare/index/query 会重新读取 profile 并核对 SHA；不是可任意热切的配置。索引检查文档用途、内容 hash、模型和维度；查询回到 PG 读原文并检查索引是否过期。A 后同步由 [knowledge_sync.py](../../services/api/app/socai2/knowledge_sync.py) 控制，不能从“索引成功”推断 Case 已消费，也不能从历史同步开关推断独立 `knowledge_sync` 队列已接入。

### 8.4 嵌入服务离线部署

完整 Compose 字典复用 [嵌入服务全部字段](deployment-models.md#51-嵌入服务compose全部配置)，与本次 [compose.embedding.yml](../../deploy/aisoc21/compose.embedding.yml) 一致：

- `name=socai2`、`services.ollama-embedding`、固定 `image`、`pull_policy=never`；目标需预装相同镜像与 `qwen3-embedding:0.6b` 权重。
- `environment.OLLAMA_HOST=0.0.0.0:11434`、`OLLAMA_NUM_PARALLEL="1"`、`OLLAMA_MAX_LOADED_MODELS="1"`、`CUDA_VISIBLE_DEVICES="-1"`；这些都是模板显式值，不是项目 loader 缺省。
- `ports=[127.0.0.1:11435:11434]`；`volumes` 将宿主模型持久目录挂到 `/root/.ollama`。容器间地址使用部署网络可解析的服务名，不使用宿主回环映射冒充容器地址。
- `cap_drop=[ALL]`、`security_opt=[no-new-privileges:true]`、`restart=unless-stopped`、`cpus=16`、`mem_limit=32g`、`memswap_limit=64g`。
- `healthcheck.test=[CMD,ollama,show,qwen3-embedding:0.6b]`，`interval=10s/timeout=5s/retries=12`；只检查模型存在，不生成嵌入。

模型和集合的运行身份由后续实际验收确定；本轮未加载模型或创建集合。`embedding.options.num_ctx`、单块字符数、知识视图字符数和分析模型 `context_tokens` 是不同层的限制。

## 9. 文件日志全字段

依据：[日志 loader](../../services/api/app/core/operational_logging.py)、[公开模板](../../deploy/local-investigation/operational-logging.example.json)。dispatcher 从 `logging_profile_file` 加载；API／其他已接线进程使用 `SOCAI2_LOGGING_PROFILE_FILE`（Settings 缺省空）。七项全部必填、无源码缺省，未知字段拒绝。

| 字段 | 类型／约束 | 模板值 |
| --- | --- | --- |
| `service` | 字符串，`[A-Za-z0-9_.-]+` | `socai2-analysis` |
| `instance` | 同上 | `primary` |
| `directory` | 绝对路径；运行用户可写，持久目录 | `/app/logs` |
| `level` | `DEBUG/INFO/WARNING/ERROR/CRITICAL` | `INFO` |
| `format` | 固定 `json` | `json` |
| `max_bytes` | int ≥ 1，字节 | `20971520`（20 MiB） |
| `backup_count` | int ≥ 1，份 | `10` |

文件名由程序生成 `service.instance.PID.jsonl`，同配置同时写 stdout；日志轮转容量不限制业务原件或 Run 工件大小。现有锁、回执、日志目录在升级时保留，不能当成待替换源码配置一起清空。

## 10. 离线准备及本次核对边界

离线准备至少应成套交付：固定完整源码与包内 JSON；dispatcher/lifecycle/executors/allocation/risk/TOML/logging；明确的普通数据库与 Redis 连接；匹配的模型路由、Schema、生成服务和 tokenizer；需要知识时再提供 Ollama 镜像／权重、知识 profile、Qdrant 与文档索引所需数据。仅放一个生成模型地址不足以启动当前完整链。

配置检查按本附录源代码约束核对：JSON/TOML 完整性、必填与有效路径、策略 SHA、活动 IO 合同、模型 alias／协议／Schema 一致性、tokenizer 窗口和 C6 预留公式、各来源实际选用的连接。安装时还须在授权环境核服务加载与业务输入→处理→保存→读回；本轮只做源码／模板审计，不能把静态通过写成依赖连通或业务验收通过。

本轮静态核对结果：四份公开调查 TOML 均可由独立的 `runtime_policy.load_policy` 解析；只有 case-v1 通过当前完整 A/I/Case 活动合同校验，其余按缺少的 IO profile 明确失败。dispatcher、生命周期、分配及知识配置类的字段名已与正文逐项核对，公开 JSON 语法、本文本地链接／标题锚点和尾随空格检查通过；`openspec validate complete-socai2-investigation-chain --strict --no-interactive` 通过。未导入应用运行配置、未连接数据库或外部服务。

本附录不改变 Git、部署或原始数据库合同；所有原有未提交修改保留。后续统筹可将本文纳入离线配置总入口，当前实际运行状态仍由独立验收的对应回执负责。
