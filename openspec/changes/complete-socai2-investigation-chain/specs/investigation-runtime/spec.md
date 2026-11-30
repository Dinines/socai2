## ADDED Requirements

### Requirement: Standalone configuration generation preserves existing settings

The standalone configuration entry SHALL derive caller files from the private unified site configuration. It SHALL preserve existing credentials, certificates, image selections and unchanged runtime settings during updates, and SHALL never invoke fresh-install password generation to update an existing site. Unmanaged runtime parameters SHALL be represented in the master without duplicating common connection or credential fields.

#### Scenario: A site is generated and updated locally
- **WHEN** an operator generates a new site or edits an imported site's connection, listener or concurrency settings and explicitly applies the configuration
- **THEN** each affected caller receives the selected values in its native format, unchanged files remain unchanged, and supplied credentials or previously generated credentials are retained
- **AND** a repeated application with no changes performs no rewrite or password rotation

#### Scenario: Saved files conflict with the last applied configuration
- **WHEN** derived files have drifted, common fields are duplicated in runtime settings, or an update changes saved credentials
- **THEN** the entry stops before replacing runtime files and reports field/file categories without disclosing values
- **AND** generation does not restart services, initialize external databases, publish records or modify Kafka offsets

#### Scenario: An auxiliary command uses an already generated site
- **WHEN** the operator selects a workbench-only image upgrade or initializes Compose-owned dependencies
- **THEN** pending master edits or derived-file drift are rejected before the operation
- **AND** initialization checks the selected dependency targets and binds Compose interpolation to the checked site's values instead of inherited values for the same variables

#### Scenario: A credential cannot be represented faithfully in a generated env file
- **WHEN** a value includes unsupported control characters or an imported double-quoted value uses escapes outside the generator's literal encoding
- **THEN** generation or import rejects the field without rewriting its value or leaking its contents

### Requirement: An installed standalone site can import its effective configuration without changing runtime files

The offline configuration entry SHALL consolidate an existing generated site's saved connection settings and credentials into its private site.json only after checking caller consistency. It SHALL retain original files and credentials, make an owner-only backup, and keep the resulting master file owner-readable and owner-writable only. This import SHALL NOT deploy, rotate credentials, initialize databases or alter Kafka data or offsets.

#### Scenario: A consistent installed site is imported again
- **WHEN** the saved service env files, credential files, role exports and runtime profiles identify consistent connections
- **THEN** import records the actual PG, Redis, ClickHouse, Kafka and model/HTTP settings with their existing identities, and an identical subsequent import leaves files unchanged
- **AND** all previously generated caller files and ClickHouse role exports remain byte-for-byte unchanged

#### Scenario: Saved callers disagree about shared settings
- **WHEN** existing caller files conflict on a shared connection, credential, role or topic
- **THEN** import reports the field category without disclosing its value and stops before writing the master configuration or backup
- **AND** the older fresh-install helper rejects the new master format; the public unified entry uses the dedicated renderer and never calls fresh generation for an existing site

### Requirement: Workbench artifact absence requires a complete directory read

The saved execution view SHALL preserve artifact directory read errors and readable entries separately. Prompt, input, output and model reply views SHALL NOT describe an unresolved artifact as unsaved when its directory read failed or remained partial. Existing explicit artifact links remain usable, with the selected Run and artifact checks unchanged.

#### Scenario: An artifact directory cannot be fully read
- **WHEN** the directory fails before or after returning entries
- **THEN** the node view shows the original directory read error and states that missing artifacts cannot yet be confirmed absent
- **AND** already readable input, output or response artifacts remain available through their saved references without additional automatic reads or retries

#### Scenario: A complete directory distinguishes absence from unresolved references
- **WHEN** the directory has been fully read
- **THEN** a step with no role reference may show the existing unsaved-artifact state, while a step with an artifact ID but no matching readable reference shows an unresolved-reference state
- **AND** saved no-response receipts, actual artifact read errors and frozen source Run read states retain their distinct meanings

### Requirement: Workbench retains readable failed model responses

The model reply view SHALL expose the actual saved raw response for alert, incident and Case model steps even when its choices are empty or malformed. It SHALL display only saved string message content as readable reply text and retain the complete saved response and step error for inspection, without substituting parsed output or changing execution status.

#### Scenario: An existing Responses protocol request and response are inspected
- **WHEN** an alert, incident or Case model artifact uses the already supported Responses wire shape
- **THEN** the prompt view displays the saved input messages and text.format, and both model-node and complete-artifact views display only saved assistant output_text strings at their actual output positions
- **AND** native response/message status remains inspectable even without displayable text; incomplete reason and error code remain distinct from Chat Completions finish reasons, without fabricated choices, inferred success or reasoning/tool text substituting for the model reply
- **AND** complete saved artifacts, local validation errors and original HTTP downloads remain unchanged

#### Scenario: A saved model response has no displayable choices
- **WHEN** a readable model response artifact contains raw choices that are empty or include malformed entries
- **THEN** the view states that the saved response has no displayable reply text, or displays any valid saved text, and offers the complete raw response
- **AND** it does not turn the rendering condition into a failed artifact read or a no-response receipt; original validation errors remain inspectable

#### Scenario: No reply and unavailable artifacts remain distinct
- **WHEN** the saved local receipt records raw as null, an invalid received JSON envelope, or the original artifact cannot be read
- **THEN** the view retains the respective no-response, invalid-envelope or read-error state without manufacturing a model reply

#### Scenario: Direct artifact content remains inspectable when the saved response is malformed
- **WHEN** a user opens the complete content of an alert, incident or Case model artifact from a step or artifact directory
- **THEN** empty, non-array or malformed choices do not prevent the complete saved content, validation errors, HTTP metadata and download from being displayed
- **AND** only saved string message content is shown as readable reply text, using the same top-level raw or Case payload.raw shapes as the model node view without changing the original data or availability

### Requirement: Workbench business initialization is independent of test ledger readability

The workbench capabilities endpoint SHALL return configured service and investigation HTTP metadata even when the optional test ledger cannot be read. It SHALL catch only the existing ledger read error for the preparation observation and return latest_preparation_observed_at as null when that observation is unavailable. Ledger query endpoints SHALL preserve their actual errors. This behavior SHALL NOT modify ledger files, retry requests, substitute a business source or change business HTTP contracts.

#### Scenario: A corrupt test ledger does not disable saved business reads
- **WHEN** a saved test ledger cannot be decoded or validated
- **THEN** capabilities remains readable with the preparation observation unavailable and the configured investigation HTTP metadata unchanged
- **AND** ledger list/detail reads still report their real error while alert, incident and Case reads continue through the configured proxy

#### Scenario: Existing healthy and empty ledger behavior is preserved
- **WHEN** the test ledger is readable or no ledger has been published
- **THEN** capabilities returns the same latest recorded preparation time or null respectively, without creating or changing any ledger files

### Requirement: Workbench task association follows the selected saved Run

4177 SHALL use the saved Run directory task identity and the task's actual attempt relation when displaying an alert, incident or Case execution. A later attempt on the same task SHALL NOT detach or replace the selected historical Run's request, attempt or failure information. Existing subject, task, Run and artifact HTTP contracts remain unchanged.

#### Scenario: Open an earlier failed attempt after a later Run exists
- **WHEN** a selected Run directory item identifies a task whose latest_run_id refers to a later attempt
- **THEN** the workbench reads that same subject's identified task and selects the attempt matching the chosen Run
- **AND** it retains that attempt's error fields and the selected Run's original input/output links independently of the task's current state

#### Scenario: Missing or unavailable task association
- **WHEN** no task identity is available from the entry point
- **THEN** only a unique actual attempt association from the same subject may supply the task; no association remains unrecorded and ambiguous associations are not guessed
- **AND** a failed or mismatched explicitly identified task is shown as a local read error without substituting another task or hiding already readable Run steps and originals

### Requirement: Model call exceptions preserve local end and dispatch facts

系统 MUST 在已创建并保存请求的实际模型调用边界保存异常结束回执，复用既有错误分类、模型响应工件、阶段交付与读取合同。发送事实 MUST 为有依据的 `true`、`false` 或未确认的 `null`，不能由模型步骤存在或一般异常分类推断。调用建立前的准备失败 MUST NOT 伪造模型调用回执；取消和新增捕获的非预期异常 MUST 在保存后继续向外传播，不成为业务成功。

#### Scenario: A call ends locally without a complete model response

- **WHEN** A/I 或共享 Case 模型调用在实际 `gateway.complete` 边界抛出运输异常、timeout、取消或未包装异常
- **THEN** 保存真实请求关联、`raw=null` 的本地响应和 `local_state=ended` 的阶段交付回执，无可交付结论且接收状态为 `no_response`，S2 已收无效信封仍保留 `unusable`
- **AND** 既有 `Outcome` / 任务 `retryable` 分类保持，未知远端结果不写确定结束时间；发送事实无证据时为 `null`，usage 未知不记零，未知调用保留冻结预留
- **AND** 阶段 `retry_allowed=false` 仅禁止本次调用重放，不取消或扩大队列既有的新 attempt 重试资格

#### Scenario: The gateway deadline expires before any send

- **WHEN** 网关精确 `timeout <= 0` 分支在任何发送前拒绝调用
- **THEN** 使用既有 `ExecutionFailure` 表达 `model_deadline_before_dispatch`、明确未执行及非临时失败，保存 `request_dispatched=false` 的本地回执，并按明确未执行核算预算
- **AND** 该规则不套用到发送后或无法确认发送事实的 timeout；HTTP schema 拒绝的既有未执行预算待遇与请求已发送事实分别保留

#### Scenario: Original reply views distinguish both local response shapes

- **WHEN** 动态原答页读取 A/I 顶层 `raw=null` 或 Case `payload.raw=null` 的已存本地响应
- **THEN** 两者均显示对应的无回复空态，保持缺工件、读取失败、正常原答与 S2 无效信封的区别，不为展示改写保存合同

### Requirement: Received invalid model envelopes have explicit failed receipts

对于调查模型 HTTP 成功响应已完整返回后发生的 JSON 解码失败或非对象顶层，系统 MUST 记录 `model_response_envelope_invalid`、已发送、本地已结束、响应不可用及不可自动重试，且不生成模型结论或新业务结果。该信封解码接点 MUST 仅用于明确选择它的调查调用，不改变其他共享客户端调用者的默认行为。

系统 MUST 保存原请求及关联错误回执和阶段交付回执；证据来自实际 HTTP 响应的状态、错误类别、字节数、SHA-256 和既有允许错误字段的受限脱敏投影。任意非 JSON 正文未保留时 MUST 如实标记，不伪造或将投影称为原文，不保存请求 URL/header、凭据或自由格式异常字符串。usage MUST 保持未知，已发送请求的冻结 token 预留不得按未执行释放。

#### Scenario: A received invalid envelope is different from no response

- **WHEN** 调查模型适配器收到 HTTP 成功响应，但响应 JSON 无法解码或顶层为数组、标量或 null
- **THEN** 本地保存的调用状态为 `failed`、`request_dispatched=true`、`local_state=ended`、`parse.state=unusable`、交付为 `none`，没有模型原答替代物或自动重发
- **AND** A/I、Case 及既有读取适配保留真实 Run/步骤/原件关联，C3 不针对该信封发起缺项补充，动态原答页能与 `no_response` 区分

#### Scenario: Neighboring failures keep existing behavior

- **WHEN** 本地 guard 在发送前拒绝、HTTP 状态非成功、完整响应尚未返回即超时，或合法 JSON 对象内的正文协议不合格
- **THEN** 不套用本条信封错误规则，保留 S1 和已有接收/未知处理，不根据任意 `ValueError/TypeError` 猜测输入错误或发送事实

### Requirement: Model input guard refusal has a known unsent receipt

当共享模型网关在 HTTP 发送前因 `LLMContractViolation` 拒绝输入时，系统 MUST 保留 guard，并通过既有 `ExecutionFailure` 表达 `not_executed=True`、`temporary=False` 和代码拥有的原因 `model_input_contract_rejected`。A、I 及 Case 模型步骤 MUST 保存失败、未发送、本地已结束、无正文、不可自动重试的回执；不得保存 guard evidence、自由格式异常消息或伪造 provider 原答/实测 usage。

该分支 MUST 复用既有模型请求/本地响应工件、`stage_delivery`、原件引用和读取接口。C3 汇总 MUST 继承底层发送事实，不能由模型步骤存在推断已发送。Case 预算核算 MUST 将该明确未执行分支按未执行处理，保持原有预算上限及未知调用的预留规则。外部告警字段合同和旧失败记录 MUST 保持原状。

#### Scenario: A or I guard refuses before sending

- **WHEN** 已保存模型请求的 A 或 I 执行在共享网关收到 `LLMContractViolation`
- **THEN** 网络不会收到该请求，模型步骤与 Run 明确失败，原件读取可取得 `raw=null` 的本地失败回执和关联阶段交付回执
- **AND** 交付回执记录 `request_dispatched=false`、`local_state=ended`、`parse.state=no_response`、无保留单元且不允许重试，原有业务结果不被新判断覆盖

#### Scenario: Case guard refusal preserves local continuation facts

- **WHEN** C3、Deep 或 C6 的共享模型调用因该 guard 被明确拒绝发送
- **THEN** 保存同类本地结束回执，现有独立阶段可依据真实终态继续或收尾；C3 不为该无回复调用发起缺项补充，汇总回执仍记录未发送
- **AND** 预算核算不虚构已用 tokens 为零；未知 usage 与明确未执行分别处理，不能占用后续阶段的 token 预留作为远端消耗

#### Scenario: Adjacent uncertain failures keep their meaning

- **WHEN** 出现其他 RuntimeError、响应信封解码错误、TimeoutError 或发送后的结果未知
- **THEN** 不套用本条 guard 拒绝逻辑，不根据异常名称统一改判为未发送，不扩大自动重试、纠正或续写

### Requirement: Standalone Fusion rejection and shared behavior input

The standalone database installation MUST provide nullable integer `topic_partition` and nullable bigint `kafka_offset` on `public.aisoc_dead_letters` and verify that the configured Fusion role can insert both. Upgrading an installed site MUST preserve existing rows and their original coordinates. A behavior smoke test on the topic shared by Fusion and UEBA MUST use a normalized event envelope accepted by both consumers.

#### Scenario: Retain a rejected message position and process a shared behavior event

- **WHEN** Fusion rejects an invalid message on a freshly installed site
- **THEN** its rejection record retains the actual Kafka partition and offset, and the consumer can continue
- **AND** a valid shared test envelope is traceable in the lake and processed by UEBA

### Requirement: 21 Kafka internal client transport

21 上的 Fusion 和 UEBA 使用指定的同机 Kafka 内部监听和原有消费组。启用此 profile 时，客户端 MUST 通过配置的明文协议收发，Kafka Topic 与已提交位点 MUST 保持原业务身份。

#### Scenario: Transition the two deployed Kafka clients

- **GIVEN** 同机监听已经通过合成记录的投递与读回，业务依赖解析与当前实例一致
- **WHEN** 依次替换 21 的 Fusion 和 UEBA 并读取实际 Kafka 配置
- **THEN** 两个实例达到就绪状态，沿原消费组和位点继续工作，Kafka 和转发器保持原在役实例

### Requirement: Standalone fresh PostgreSQL uses explicit password-only transport

离线独立 Compose 首次安装 MUST 默认使用 PostgreSQL 账号密码认证并关闭 TLS，旧式与统一站点模板 MUST 生成同样的默认行为。新装 MUST NOT 生成、挂载或要求服务端证书、客户端证书、CA 或 OpenSSL。调查 HTTP 读写、dispatcher、Fusion 与 UEBA 的实际驱动参数 MUST 明确禁用 TLS。统一配置导入和更新 MUST 保留已有站点实际保存的 SSL 选择、证书、密码和未修改配置；外部 PostgreSQL 的明确加密选择 MUST NOT 因新装默认值被覆盖。

#### Scenario: Create either form of default standalone site

- **WHEN** 从任一首次安装模板生成使用内置 PostgreSQL 的新站点
- **THEN** 服务端配置为关闭 TLS 且使用密码认证，各调用方在驱动解析后均禁用 TLS
- **AND** 生成过程不调用 OpenSSL、不创建证书，默认 Compose 不挂载 TLS 目录；客户端要求 TLS 与内置无 TLS 服务端不一致时在生成前拒绝

#### Scenario: Preserve an installed TLS site or an explicitly encrypted external database

- **WHEN** 导入并零变更更新已有 TLS 站点，或为外部 PostgreSQL 显式选择加密连接
- **THEN** 已有站点的 SSL、证书、密码及未改文件保持，外部库的调用参数保留明确的加密选择
- **AND** 不切换已有站点的 Compose/服务，不把首次安装默认值用于降级旧连接

### Requirement: Offline installation runs without host Python

离线介质 MUST 提供统一与逐阶段的 shell 入口，共用一份阶段实现及可发现的阶段列表。目标宿主无 Python 时 MUST 使用随包、固定身份的安装运行环境执行原配置和初始化工具，包括它们对子进程 Docker/Compose 的调用；目标机 MUST NOT 下载软件包、Python 或镜像。安装工具与业务服务镜像身份 MUST 分别记录，既有服务版本核对不得被放宽。

#### Scenario: Use a verified offline runtime and keep host paths

- **WHEN** 运维在具备本机 Docker/Compose 的无 Python 宿主执行安装或配置维护入口
- **THEN** shell 先校验介质并加载随包运行环境，固定身份运行 Python、Docker CLI 和 Compose，嵌套调用使用同一 daemon、宿主绝对路径及调用者 UID/GID
- **AND** 配置导入、零变更更新和角色连接导出保留已有密码及未修改配置，私密回执和错误可查，不向终端倾倒凭据

#### Scenario: Stop a stage without repeating provisioning or starting consumers in checks

- **WHEN** 阶段失败，或新装发现已有同名项目/卷/库、初始化开始而未完成、外部依赖不支持自动初始化
- **THEN** 入口停在准确阶段并保留原因，不接管资源、不清库、不自动重做或重发业务
- **AND** 只读诊断不启动消费者或 dispatcher；安装/检查不自动发布 Kafka 消息、新建 Case 或发起生成模型调用
