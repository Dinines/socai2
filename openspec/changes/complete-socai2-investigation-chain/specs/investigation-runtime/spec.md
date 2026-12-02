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

### Requirement: PostgreSQL configuration checks one dependency group before continuing

The host configuration entry SHALL accept an interactive input or one private configuration file and use the same PostgreSQL group check. New unified input MAY explicitly select `connections.postgres.mode` as `bundled` or `existing`. Old inputs without that field SHALL retain their existing behavior and unchanged saved configuration. Explicit existing PostgreSQL SHALL NOT be initialized as a bundled service based only on an equal host name.

#### Scenario: Check an existing PostgreSQL group

- **WHEN** PostgreSQL connection and application/migration credentials are supplied by either entry
- **THEN** the host runs the packaged native read-only authentication check before the interactive Redis questions or final configuration placement
- **AND** a failure stops continuation, credentials remain private and no database roles or tables are changed
- **AND** file-only Python rendering does not perform networking or invoke Docker

#### Scenario: Select a bundled PostgreSQL that is not started

- **WHEN** a new site selects bundled PostgreSQL
- **THEN** its saved connection uses the bundled contract and reports pending startup/initialization rather than successful authentication
- **AND** existing-site password/TLS preservation and incomplete-initialization checks remain in effect

### Requirement: Redis configuration checks both caller connections before continuing

The host configuration entry SHALL check the Redis group after PostgreSQL and before requesting ClickHouse settings. File and interactive input SHALL share `connections.redis.mode` (bundled/existing), one password, the ACL username, transport options and the Fusion/dispatcher logical database choices. Missing mode in an existing file SHALL retain compatibility without rewriting unchanged settings.

#### Scenario: Reuse Redis with two caller URLs

- **WHEN** the existing Redis group is supplied from a file or interactive answers
- **THEN** the host performs PING through each of the two derived native caller connections before continuing
- **AND** failure stops configuration; no user, key, logical database or external service is altered

#### Scenario: Configure a bundled Redis

- **WHEN** bundled Redis is selected but not yet started
- **THEN** the group reports pending startup and keeps one generated or supplied password for subsequent rendering
- **AND** once running its connection check does not require PostgreSQL, lake or Kafka initialization receipts
- **AND** existing passwords, ACL names, transport options and unchanged files are preserved

### Requirement: ClickHouse configuration checks both native caller identities before continuing

The host configuration entry SHALL check ClickHouse after Redis and before the remaining Kafka/model settings. File and interactive inputs SHALL share an explicit optional `connections.clickhouse.mode` (bundled/existing), Native endpoint, database, existing account names and the fresh-site shared password contract. Saved sites without mode SHALL retain their current mode inference and original passwords without rewriting unchanged fields.

#### Scenario: Reuse a ClickHouse database

- **WHEN** an existing ClickHouse connection is supplied through either input form
- **THEN** the host uses the derived reader and writer Native connections to check the actual database and user before continuing
- **AND** a failed check stops configuration without changing external accounts, privileges, tables or data
- **AND** explicitly existing endpoints are not treated as bundled initialization targets even if their names equal the bundled defaults

#### Scenario: Prepare a bundled ClickHouse before initialization

- **WHEN** bundled ClickHouse is not running or its application identities have not been initialized
- **THEN** configuration reports pending startup/initialization rather than successful authentication, and preserves incomplete-initialization failures
- **AND** the generated or supplied password is kept in the checked draft for final rendering, while unchanged existing-site passwords remain distinct if originally distinct
- **AND** mixed sites with prepared components can use the existing explicit storage checks without requiring an all-bundled initialization marker

### Requirement: Model configuration uses one group before application settings

The host configuration entry SHALL prepare the generation model, investigation gateway and tokenizer after Kafka and before task and HTTP settings. File and interactive modes SHALL share the same group preparation, native policy validation and read-only provider, tokenizer and gateway probes. Gateway mode SHALL distinguish bundled from existing explicitly for new configuration, while legacy sites without the field retain their original values and credentials.

#### Scenario: Check a selected model group

- **WHEN** the operator supplies the upstream URL and model, gateway connection and alias, and matching tokenizer and context window
- **THEN** both input modes validate the same fields and policy, and check ready endpoints before asking the next group
- **AND** an unstarted bundled gateway is pending rather than passed, an explicit existing endpoint is probed even at the default address, and probes do not send generation requests

#### Scenario: Start native configuration probes from the packaged application

- **WHEN** the host runs a configuration-group probe in a packaged service image
- **THEN** the script is supplied through its own standard input and Python resolves the native application from the image's working directory, as in the existing site-check entry
- **AND** probe input is separate from interactive answers, with unchanged configuration, pending states and failure receipts

#### Scenario: Preserve saved model configuration

- **WHEN** an existing site is saved without model changes
- **THEN** saved credentials, absent legacy mode, policy budgets and unrelated runtime values remain unchanged
- **AND** the environment and policy preserve the same registered alias, protocol, schema profile, tokenizer and window

### Requirement: Kafka configuration preserves existing sites and supports reachable bundled listeners

The host configuration entry SHALL prepare Kafka after ClickHouse and before model settings. File and interactive input SHALL use the same `connections.kafka.mode`, transport, credentials, four topic names and consumer groups. New sites SHALL use unauthenticated PLAINTEXT without requesting usernames, passwords or certificates. Explicit existing mode SHALL not be initialized as bundled even when its bootstrap address equals the default. Existing sites without mode or a public listener SHALL retain their original files, credentials and consumer groups.

#### Scenario: Check an existing broker without producing messages

- **WHEN** an existing Kafka group is supplied by either input method
- **THEN** its native client requests all topic metadata and checks the four configured topics and their usable partitions before continuing
- **AND** failure stops configuration, no topic or offset is changed and no message is produced or consumed
- **AND** bundled services not started or initialized report pending while incomplete initialization still stops

#### Scenario: Expose a newly configured bundled broker to publishers

- **WHEN** a bundled site explicitly configures `public_listener` with a bind address, host port and reachable advertised host
- **THEN** the default host binding is 0.0.0.0:9092, the external advertised endpoint uses the supplied host and port, and internal clients retain kafka:9092 on a separate listener
- **AND** only that checked configuration enables the ordered base-plus-public Compose files; all deployment/check/init entry points use the same selection and verified interpolation inputs
- **AND** unspecified bind addresses or the container-only service name are rejected as advertised hosts, missing selected Compose files stop before startup, and old sites do not gain a listener implicitly

### Requirement: Fresh PostgreSQL configuration uses one supplied password

New standalone sites SHALL use `credentials.database_roles.owner` as the single supplied PostgreSQL password in both file and interactive configuration. Generation SHALL derive the owner, investigation reader/writer and UEBA runtime/migration credentials from that value, retaining the existing role names and privilege definitions. The input templates SHALL request only this PostgreSQL password, and interactive configuration SHALL ask once within the PostgreSQL group. Other components' credentials SHALL remain independent of this PostgreSQL-only change.

#### Scenario: Generate a fresh site with one PostgreSQL password

- **WHEN** the operator supplies the owner password through either fresh file template or the interactive entry
- **THEN** all five saved PostgreSQL role credentials, the bundled server environment, native caller DSNs and initialization role statements use that same password
- **AND** a missing or empty owner password is rejected before generation; for new sites other PostgreSQL role password slots are derived rather than independent inputs
- **AND** configuration of external PostgreSQL generates local client files only, without connecting, changing external roles or granting privileges

#### Scenario: Preserve an existing site with different role passwords

- **WHEN** an existing site is imported or saved without configuration changes
- **THEN** its original distinct PostgreSQL passwords, TLS choices and unchanged files are preserved and are not normalized to the fresh-site shared password
- **AND** successful configuration readback does not claim immediate PostgreSQL authentication; that connection-check timing remains a separate implementation step

### Requirement: Fresh ClickHouse configuration uses one supplied password

New standalone sites SHALL use `credentials.database_roles.lake_admin` as the single ClickHouse password input in both file and interactive configuration. The generator SHALL derive the existing lake_admin, lake_reader and lake_writer passwords from this value without changing account names or privileges. PostgreSQL and other components SHALL retain their own configured credentials.

#### Scenario: Generate ClickHouse caller files with one password

- **WHEN** the operator supplies lake_admin through either fresh file template or once in the interactive ClickHouse group
- **THEN** the three saved ClickHouse passwords, server environment, native callers and exported role-specific connection files all use that input unchanged
- **AND** the existing initializer continues to obtain user passwords from the same saved keyring, and configuring an external service does not connect to it or change users or grants

#### Scenario: Generate one password only for a fresh bundled ClickHouse

- **WHEN** lake_admin is omitted or null for the bundled ClickHouse defaults
- **THEN** the generator creates one password with the existing `Ch` prefix and `token_urlsafe(32)` random length, saves it and derives all three role values from it
- **AND** external ClickHouse requires the supplied shared password instead of generating a credential for an existing server

#### Scenario: Retain installed ClickHouse credentials

- **WHEN** an existing site with different ClickHouse role passwords is imported and saved without changes
- **THEN** its passwords and all unmodified files are preserved without applying fresh-site normalization or asking for the passwords again

### Requirement: Interactive site configuration preserves native callers and staged checks

The offline installation SHALL provide a host shell configuration entry using the delivered pure Python image. It SHALL reuse the unified private site configuration and native render/update functions, retain existing credentials and unmodified fields, and synchronize the investigation gateway alias, protocol and schema profile with the actual model policy. Network checks SHALL run through host-dispatched native clients with configured timeouts and SHALL NOT start consumers, publish business messages or invoke generative models.

#### Scenario: Configure or update an offline site without host Python

- **WHEN** the operator selects defaults or supplies required external connection/model values
- **THEN** the entry renders and reads back all native caller files using the existing generator, saves secrets only in private site files and does not ask for existing passwords again
- **AND** the configuration Python container has no Docker client or socket and does not open network connections

#### Scenario: Distinguish pending dependencies from failed checks

- **WHEN** configuration is followed by the configured-stage check
- **THEN** not-yet-started bundled dependencies are explicitly pending, external or ready dependencies receive real checks, and a failed check records a private receipt and returns nonzero without retry
- **AND** a required storage/model/services stage cannot report success while its required dependencies remain pending

#### Scenario: Reject invalid final investigation budgets before saving

- **WHEN** file input or the final interactive questions change investigation budgets, token limits or timeouts
- **THEN** the rendered candidate policy is checked by the same revision's native policy loader before any installed file is replaced or a new site is exposed
- **AND** invalid candidates leave the original site files and credentials unchanged; the loader and its public profiles are included from the selected Git revision, without network calls or duplicated validation rules

#### Scenario: Share the delivered runtime file between initialization and group checks

- **WHEN** initialization reads the delivered runtime file containing both its required settings and the existing component check settings
- **THEN** it accepts the explicitly supported check keys without interpreting them as initialization inputs, preserves the file and retains the required initialization settings and their existing validation
- **AND** the original initialization-only file remains valid, while duplicate keys, unknown keys or missing required settings are rejected before initialization work

#### Scenario: Check prepared components in a mixed storage site

- **WHEN** the operator explicitly runs storage or services checks for a mixed bundled/external site with no incomplete native initialization
- **THEN** running bundled storage components are checked with the existing read-only native clients without requiring an all-bundled initialization receipt
- **AND** configured checks and all-bundled first installation keep their not-started/not-initialized pending states; an initialization-start receipt without a completion receipt rejects storage checks before any client probe and remains unchanged
- **AND** checking does not initialize stores, create missing topics, publish messages or start consumers

#### Scenario: Initialize only bundled PostgreSQL in a mixed site

- **WHEN** the operator explicitly selects the PostgreSQL component, PostgreSQL is explicitly bundled and ClickHouse and Kafka are explicitly existing services
- **THEN** the installer checks the site and container ownership and empty PostgreSQL targets, reuses the native PostgreSQL scripts and maintenance profile, and records a PostgreSQL-only start and completion
- **AND** it does not invoke ClickHouse or Kafka clients or write the all-stores completion marker; a partial PostgreSQL initialization prevents reinitialization and cannot pass the relevant storage check
- **AND** the default all-bundled initialization remains separate, and an existing PostgreSQL service cannot be provisioned through this component entry

#### Scenario: Initialize only bundled ClickHouse in a mixed site

- **WHEN** the operator explicitly selects the ClickHouse component, ClickHouse is explicitly bundled and PostgreSQL and Kafka are explicitly existing services
- **THEN** the installer verifies site/container ownership and the original empty lake tables and application users, reuses the native lake SQL and constraint/TTL AST checks, and records a ClickHouse-only start and completion bound to the site and lake target
- **AND** it does not invoke PostgreSQL or Kafka clients, create a PostgreSQL maintenance profile or write the all-stores completion marker; incomplete or mismatched component state rejects further initialization and relevant storage checks
- **AND** only the lake checks can use that component completion to leave their pending state; existing ClickHouse services cannot be provisioned through this entry and the default all-bundled and PostgreSQL flows retain their boundaries

#### Scenario: Initialize only bundled Kafka topics in a mixed site

- **WHEN** the operator explicitly selects the Kafka component, Kafka is explicitly bundled and PostgreSQL and ClickHouse are explicitly existing services
- **THEN** the installer verifies site and ordered Compose/container ownership, refuses any already existing configured target topic, and creates and reads back only the four configured topics using the original partition and replication settings
- **AND** it records Kafka-only start and completion bound to the site, broker and topic mapping, refuses incomplete or changed component targets, and does not invoke database clients, write database or all-stores completion markers, publish messages or change consumer offsets
- **AND** this completion only releases Kafka's pending-initialization state; partition health and publisher-network reachability still require their existing actual checks and are not implied by topic initialization

#### Scenario: Initialize two bundled stores sequentially in a mixed site

- **WHEN** all three storage modes are explicit, exactly two are bundled and one is existing, and the operator selects one bundled component for initialization
- **THEN** the component entry reuses its existing ownership, empty-target, creation and readback flow without accessing the existing store or initializing the other component
- **AND** a different bundled component's completion may be retained only when its start and completion both match the current site target; incomplete, orphaned, changed-target or now-existing component receipts reject further initialization
- **AND** each completion releases only its own pending state and preserves previous receipts and configuration; no all-stores completion is synthesized and the all-bundled initializer still rejects component receipts

### Requirement: Knowledge embedding uses an explicit compatible protocol

The shared knowledge indexing and investigation-query client SHALL select its embedding request and response contract from the explicit `embedding.protocol` value `ollama` or `openai`. An existing profile without this field SHALL keep the Ollama contract. Loading a profile SHALL preserve its original bytes and byte-based fingerprint. OpenAI-compatible text embedding SHALL use the configured complete URL and model with `encoding_format=float`, SHALL NOT send Ollama-specific options, and SHALL NOT request a reduced dimension. The current unauthenticated embedding deployment SHALL NOT require or send an API key; existing Qdrant credential behavior SHALL remain unchanged.

#### Scenario: Read an existing Ollama profile

- **WHEN** indexing or querying loads an unchanged profile with no embedding protocol field
- **THEN** the existing Ollama request, response interpretation and original profile fingerprint are retained without rewriting the file

#### Scenario: Read an OpenAI-compatible embedding response

- **WHEN** the profile explicitly selects openai and the service returns indexed floating-point vectors
- **THEN** the client restores input order using unique complete integer indices, validates the configured model, input count, original dimension and finite nonzero vectors, and preserves unknown prompt-token usage as unknown
- **AND** a protocol mismatch, missing or repeated index, malformed vector or request failure does not become successful empty retrieval, retry or a switch to another protocol

### Requirement: Optional knowledge configuration shares one native profile

The standalone host configuration entry SHALL use one optional `connections.knowledge` group containing an explicit enabled flag and the native full knowledge profile for file and interactive input. The interactive group SHALL follow model configuration and precede remaining settings. Disabled fresh sites SHALL not request knowledge parameters or create a profile. Selected profiles SHALL generate the known optional profile file without adding it to the required legacy runtime file set. The dispatcher SHALL load that file through its existing configuration mount, and the knowledge-management process outside the standalone service set SHALL receive the same file and byte fingerprint through explicit handoff. Existing file-only rendering utilities SHALL not claim native validation or connectivity.

#### Scenario: Save and check a selected knowledge profile

- **WHEN** either input method explicitly enables knowledge
- **THEN** the same native profile validator and configured embedding client check the profile and one neutral text's model and dimension before replacing saved configuration
- **AND** the vector collection check is read-only, a missing collection remains pending indexing, an existing collection must match dimension and distance, and failures stop without creating a collection or switching protocol
- **AND** dispatcher enablement, profile path and caller allowlists derive from the same saved profile, without enabling a knowledge-management service or ingesting documents

#### Scenario: Preserve an existing optional source configuration

- **WHEN** a legacy site has no managed knowledge group or an existing group is saved without changes
- **THEN** its original profile bytes, fingerprint, credentials and unrelated runtime settings are retained; the missing optional file does not become a new required runtime entry
- **AND** explicitly disabling a managed group stops its enablement but retains any saved profile and does not delete data or vector collections

### Requirement: Optional identity graph configuration uses the existing isolated reader

The standalone host configuration entry SHALL accept an optional `connections.graph` group with an enabled flag and the existing four-field identity-read profile. Interactive configuration SHALL ask after knowledge and before remaining settings, and SHALL not ask connection values while disabled. The selected file SHALL be saved privately as `dispatch-secrets/identity-graph.json`, loaded by dispatcher through its existing secret-directory mount and dedicated environment variables. Existing unmanaged sites and unchanged files/passwords SHALL be preserved; the optional file SHALL not become part of the required legacy runtime file set.

#### Scenario: Configure and check an external graph without provisioning it

- **WHEN** file or interactive input explicitly enables the identity graph
- **THEN** the host entry uses the native dedicated configuration validator and isolated read session to run one fixed RETURN 1 query before saving
- **AND** it uses the existing supported URI and database contract, stops on failure, does not initialize a global graph driver, alter accounts, apply schema or import data
- **AND** the post-save configured stage checks the saved file only, while explicit graph or services stages check the connection using the configured probe timeout

#### Scenario: Preserve optional graph configuration across updates

- **WHEN** the operator keeps an unmanaged legacy site or saves a managed group without changes
- **THEN** the original profile, file bytes, passwords and unrelated configuration are retained, and explicitly disabling a group keeps its file while removing its managed enablement
- **AND** the external platform graph API is handed the same profile explicitly instead of adding a graph route to investigation HTTP; connectivity is not reported as tenant data or schema validation

### Requirement: Offline installation runs without host Python

离线部署 MUST 以目标宿主已有 Docker/Compose 为前提，缺少即停止。无宿主 Python 的配置维护和空库初始化 MUST 使用已交付、固定身份的纯 Python 镜像进行文件渲染和校验；Docker/Compose 与数据库客户端调度 MUST 由宿主 shell 发起，Python 容器 MUST NOT 包含 Docker CLI、挂载 Docker socket 或中转任意宿主命令。目标机 MUST NOT 下载软件包、Python 或镜像。Python 补充包与业务服务镜像身份 MUST 分别记录，既有服务版本核对不得被放宽。全阶段统一/分步入口仍属未实施范围。

#### Scenario: Use a verified offline runtime and keep host paths

- **WHEN** 运维在具备本机 Docker/Compose 的无 Python 宿主执行安装或配置维护入口
- **THEN** 宿主先按介质校验并导入固定 Python 镜像，shell 选定本机 Docker context，Python 容器以宿主绝对路径及调用者 UID/GID 只渲染文件和核对文件内容，数据库操作由宿主客户端命令执行
- **AND** 配置导入、零变更更新和角色连接导出保留已有密码及未修改配置，私密回执和错误可查，不向终端倾倒凭据

#### Scenario: Stop a stage without repeating provisioning or starting consumers in checks

- **WHEN** 阶段失败，或新装发现已有同名项目/卷/库、初始化开始而未完成、外部依赖不支持自动初始化
- **THEN** 入口停在准确阶段并保留原因，不接管资源、不清库、不自动重做或重发业务
- **AND** 只读诊断不启动消费者或 dispatcher；安装/检查不自动发布 Kafka 消息、新建 Case 或发起生成模型调用

#### Scenario: Initialize fresh bundled stores using the same release SQL

- **WHEN** 运维在已生成配置、基础容器已启动的全新内置站点显式执行空库初始化 shell
- **THEN** 入口核已应用配置、本机项目/服务身份、PG 目标库和角色、湖表及目标 Topic 的空态，复用同版 SQL 和湖 schema 定义，按原顺序落地并读回 PG、湖表/迁移及四个 Topic
- **AND** 每步结果保存为私密文件，读取失败不视为空；开始标记排他保存，半完成或已完成的初始化不重做，全部读回通过才写完成标记，不改既有站点密码或配置
