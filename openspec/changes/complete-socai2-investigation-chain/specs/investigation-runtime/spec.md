## ADDED Requirements

### Requirement: 事件最终综合回放须限定来源和派发次数

独立验收工具 SHALL 只读显式指定的冻结合成事件。它沿用原综合业务合同，核实每个局部已在同一轮按相同成员、材料、协议与来源签收。验证不得发布业务诊断、修改原件或补发原任务。

#### Scenario: 离线复验或缺少原综合
- **WHEN** 工具默认运行，原计划、请求、原答和全部局部签收可核对
- **THEN** 工具 SHALL 在不联网生成的情况下重建并计量综合，核每个成员唯一归属、每条跨包关系及正反来源。有同版综合原答时按正式规则复验。无原综合请求或无可用同版原答时只报告可重建范围，不能记为答复通过
- **AND** 错轮、缺包、材料变化、来源或签收不符、协议与计量无法复现、实际容量不足时 SHALL 拒绝派发，不得以旧结论或新造证据补齐

#### Scenario: 显式比较当前正式综合引导
- **WHEN** 已明确允许仅改变综合提示，当前正式组装结果与冻结的综合请求有差异
- **THEN** 工具 SHALL 核实差异仅在综合 system 引导，留存两版请求和差异摘要，重新计量。业务内容、模型参数、输出约束、局部与关系变更一律拒绝。旧综合答复不得作为新版的结果

#### Scenario: 新验证批次显式只发一次综合
- **WHEN** 已选择真实模式且全部前置检查通过
- **THEN** 工具 SHALL 在首次发送前按验证批次独占留证，仅提交最终综合一次。不得因并发重入、失败、超时、断连或未取得回执再次派发。保留未知状态及未知用量
- **AND** 新原答 SHALL 独立通过正式综合校验才可记为签收通过，逐项核全员范围、关系两端、方向、例外、反证和未决。标明局部与综合各自真实或模拟来源，区分发送、返回、校验和交付

#### Scenario: 事件综合回放的客户端等待阶段
- **WHEN** 单次综合的客户端建立连接、发送请求、等待响应头、接收正文或在任一过程超时
- **THEN** 工具 SHALL 将已观测的阶段以及单调时钟相对耗时写入该次私有传输回执。缺少阶段信息时保留未知，不以客户端写完请求推断上游已经接收、执行或计费
- **AND** 计时字段 SHALL 只含已定义的技术阶段和计时数值，不保留协议内容或异常正文。既有签收、超时、用量、单次限制和历史回执不变
- **AND** 命令行在失败时 SHALL 只从本次传输回执提取已知的最后阶段和传输结果枚举，缺项或旧回执保留未知，不转抄外部字符串，不覆盖原始错误和本次请求计数

### Requirement: 调查完整版本必须按同一组提交在目标站可追溯地运行

部署 SHALL 将服务端源版本、平台和 Web 源版本、产品引用、运行镜像或静态产物、加载入口及受控配置指纹逐项关联。现站升级保留原库、原件和运行状态，调查通过独立网关使用已授权的硅基流动 27B，保留 21 既有私网模型代理和其他应用的接线。

#### Scenario: 21 从既有版本增量升级
- **WHEN** 两仓候选、兼容性及单案链路验收通过，远端引用已核对
- **THEN** 部署 SHALL 检查目标库前置条件并验证迁移 137，按实际服务入口核 Fusion、原生 HTTP、调度器、调查记忆、平台桥及 Web 对应版本。调查模型别名、实际生成路由与分词策略必须匹配，不能用本机配置代替
- **AND** 旧轮按原有范围与版本读回。单锁、消费组和已登记任务不重复执行，其他租户、原有启停与未授权的可选依赖不被改写

#### Scenario: 身份待定或局部切换失败
- **WHEN** 平台与办理主体不能证明同租户对应，或发布后版本、配置或依赖核验失败
- **THEN** 系统 SHALL 拒绝不匹配的办理，保留原业务与未决状态。按实际影响停止后续切换或回退受影响版本，不改授权或用另一个用户代办。健康检查、只读成功与真实写入分列，未验范围不得认定通过

#### Scenario: 21 调查采用独立模型路由
- **WHEN** 在 21 切换本版调查应用
- **THEN** 调查 SHALL 通过受控文件显式选择专用硅基流动网关和 27B 计量，不得修改既有私网代理或将新账号用于其他应用。新受理任务的通用和 Case 单次窗口分别为 65,536 和 81,920，事件和 Case 每轮调用上限分别为 8 和 10
- **AND** 既有任务、原冻结版本、原件与既有用量保持。未能证实映射一致时停止启用该入口，不静默回落到其他模型

#### Scenario: 目标站未装配所选模型的计量服务
- **WHEN** 目标站启用对应硅基流动模型的专用计量入口
- **THEN** 服务 SHALL 从同版本制品和受控配置读取已验摘要的本地分词资产，按原生请求和响应合同校验模板、分词、模型及窗口。缺件、错版或容量不符时 SHALL 拒绝，不得以估算、不同模型或绕开预算替代。调用计量不得触发生成

### Requirement: 调查专用办理人必须按有效账号和目标租户唯一绑定

平台 SHALL 在原全局凭据和受信来源规则基础上，仅为显式选择的调查办理路径读取独立的一对一绑定。原生保留实际办理人、租户、范围、幂等和错误合同，其他业务路径不继承调查身份。

#### Scenario: 原有平台登录人与专用调查办理人已配对
- **WHEN** 唯一启用的指定平台账号通过既有登录和凭据检查，受信来源精确匹配，目标租户和原生办理人均有效
- **THEN** 仅 War Room、整案判断与采用、人工任务三组授权操作及必要身份读取 SHALL 使用该调查对应，写前复查身份与范围。原生保存实际办理人，能在受控审计中关联操作来源，不能泄露密钥或正文

#### Scenario: 已结案仍有允许办理的人工任务
- **WHEN** 在办案的可选本人列表在结案后不再返回
- **THEN** 仅在原业务允许结案后办理该人工任务时，平台 SHALL 复核原同案回应上下文中的办理人、案件、租户及任务归属，其余已结案写入继续拒绝

#### Scenario: 调查专用写入的审计与回执
- **WHEN** 平台发起专用办理
- **THEN** 平台 SHALL 在发送前核审计依赖与请求标识。每次请求至多记一次，既有拒绝路径不重复记录。只有原生可证成功才能记成功。已发请求的结果或审计落账未知时 SHALL 保留按原操作键核对的路径，禁止自动重发

#### Scenario: 缺省、身份失效或范围不符
- **WHEN** 未选择专用配置，或已选择但给定身份、来源、角色或租户不合法
- **THEN** 未选择时 SHALL 保留旧行为。已配置但无法确证对应时 SHALL 在办理前拒绝，不得退用其他身份、改变全局绑定或增加目录授权

### Requirement: 题级历史定时维护须复用授权范围、原调度和增量回执

系统 SHALL 仅在显式装配后通过既有唯一调度器办理题级索引维护，保留原分诊触发和案内人工判断读取边界。启用、间隔与维护时限来自配置。状态查询 SHALL 区分未装配、暂停、到期、已受理、进行中、已完成、未变化、跳过、失败和写入未知。

#### Scenario: 业务优先与人工控制
- **WHEN** 到期或有单次检查、手动执行请求
- **THEN** 系统 SHALL 在正常调度路径的独立空闲窗口内互斥办理。业务繁忙、依赖不可用或回执未存时保留待办，不重复受理、不抢占；维护限时且异常隔离。暂停时只允许显式单次请求，不自动恢复。未装配不执行
- **AND** 仅检查不得写点或切换清单。启停和调频 SHALL 保留已受理及未核实的事实，受理不等于成功

#### Scenario: 同版交接与未知写入
- **WHEN** 维护核对获准清单、原件、有效判断和完整前态
- **THEN** 系统 SHALL 复用原增量合同，核新点、精确退出和最终点集后才原子交接，旧题继续按当时版本回查。无变化不写点，无合格记录停用本库参考，不允许自动扩大授权
- **AND** 写意图后结果未知时 SHALL 保留意图和原指针，阻断新写和不可信参考，下次到期为空，直到另行核实。任何手动、定时或启停路径均不得绕开

#### Scenario: 本机先暂停装配再启用原范围
- **WHEN** 隔离直验和装载前独审通过，已核实专用目录、唯一消费及写入路径、原点集与已签收的本机清单
- **THEN** 系统 SHALL 从显式暂停状态装配，仅在原调度器空闲时办理检查。签收和原库、点集、模型及授权范围均匹配且无增删缺口后，才可启用 3600 秒周期
- **AND** 启用后只检查 SHALL 保留原下次到期且不写点、不嵌入、不切清单。暂停、受理、检查完成、后续实际到期执行须分别记实。未匹配、差异或未知时停止启用验收，不得借全量重建或清除意图继续

### Requirement: 本机任务入口须分开报告调度状态与业务结果

系统 SHALL 为本机提供统一管理命令和清单。按执行链、显式配置和运行记录区分轮询、业务到期、按条件重试、系统计划及事件或人工触发。非本站服务按原入口另列。

#### Scenario: 查看与有限控制
- **WHEN** 运营人员查看任务或调整题级索引维护
- **THEN** 查看 SHALL 只读呈现归属、开关与装配、配置和节奏、最近检查、实际结果、下一到期、跳过失败未知原因和操作边界。无可信证据不得推算成功或伪造时间，不输出业务内容及私密配置
- **AND** 只有题级索引控制可经同一受控入口启停、调频、发起检查或按需请求。其他业务 SHALL 沿原配置及已支持的受理方式，不直接改库、强启另一执行器或影响其他服务

### Requirement: 本机平台搜索服务须仅供平台命名空间使用

本机调查产品站 SHALL 按显式部署配置为原平台 API 补充独立 OpenSearch 服务，保持其开发配置下的回环地址和完整就绪检查。所有数据位于本机专用卷，禁止复用其他环境的实例或卷。

#### Scenario: 以原配置恢复真实依赖
- **WHEN** 原平台因搜索存储不可达而未就绪，且已核实平台目标、原配置、专用卷和本机镜像
- **THEN** 系统 SHALL 只在该平台网络命名空间的回环提供所需服务，宿主无端口映射，其他网络与同网外侧不得访问新增监听
- **AND** 平台原生探测、完整就绪与同源调查只读路径 SHALL 分别核实；不得禁用或替换探针、降低原服务防护、导入用户数据或重配其他站点

#### Scenario: 平台重建或运行目标不符
- **WHEN** 原平台容器重建、目标身份变化或无法验证仅回环可达
- **THEN** 操作说明 SHALL 要求重新核对现用平台身份和命名空间，按原配置及专用卷重新绑定后再验。无法确认隔离时停止新增依赖，保留原服务、数据和未通过状态

### Requirement: 本机调查执行器按显式配置启用同轮历史检索

本机运行装配 SHALL 在原单 dispatcher 中只为题级取材启用专用历史，保留共享知识、现有服务、预算和调度配置。没有显式选择时沿用既有行为。

#### Scenario: 常驻执行器接入已核实的专用来源

- **WHEN** 本机部署选择题级历史配置和已有专用告警引用清单
- **THEN** 运行核验 SHALL 对齐实际加载的取材、历史与清单配置、专用集合、嵌入及原库。不得重新导入历史、启动额外消费者或改变共享索引。独立探针、装配通过和真实任务入模须分别核对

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

### Requirement: Local dispatcher configuration can select investigation history independently

The local dispatcher assembly SHALL preserve its existing configuration unless the operator explicitly selects question history by file. The selected mode SHALL expose the enabled memory profile and native investigation history profile through separate read-only container paths. It SHALL preserve shared knowledge configuration, scheduling, budgets, and other services.

#### Scenario: Compile and verify an optional history selection offline

- **WHEN** a local operator prepares an existing memory-enabled dispatcher configuration with an explicit question history selection
- **THEN** the effective dispatcher and its isolated probe SHALL agree on the memory profile, dedicated history path, and any required read-only vector credential file, with one mount per destination
- **AND** the probe SHALL verify the native historical purpose and the original dispatcher policy offline, without starting a dispatcher, querying knowledge services or modifying the live station

#### Scenario: Retain the original baseline or reject an unusable selection

- **WHEN** the operator omits the selection or supplies conflicting, unreadable or incomplete inputs
- **THEN** omission SHALL preserve the original behavior, while an invalid explicit selection SHALL stop preparation without publishing an enabled override, modifying the shared knowledge profile or falling back to a different source

#### Scenario: 题级告警引用选择随本机覆盖装配受控清单

- **WHEN** 本机 `--history-config` 选择 `alert_reference`
- **THEN** 准备工具与断网探针 SHALL 为 `SOCAI2_INVESTIGATION_HISTORY_MANIFEST` 使用同一只读清单挂载和容器绝对路径，核对清单与两份配置的原字节指纹，按运行租户、专用集合与配置核对来源绑定。缺少清单、绑定冲突或原字节不符时不得通过装配
- **AND** 默认文档模式和原有服务设置 SHALL 保持不变。独立向量与嵌入服务的就绪检查不依赖业务清单，不得据此宣称专用查询成功

### Requirement: 本机专用调查历史来源可以独立部署和回核

本机调查历史来源 SHALL 使用专用持久化 Qdrant 集合和本地嵌入，采用显式文件选择，不写共享知识表或共享索引，不启动消费者、全局同步或调查任务，不改变在途周期调查和其他服务。

#### Scenario: 专用历史服务可读但尚无历史引用

- **WHEN** 同网络独立进程核验本地嵌入与专用向量服务
- **THEN** 系统 SHALL 分别核对实际端点、模型和维度、存储归属、集合来源及读回状态，保留专用常驻资源，清理临时探针。集合不存在或为空时不得将连通、健康检查或装配成功计为历史召回通过

#### Scenario: 题级专用集合只索引可比的业务观察

- **WHEN** 独立索引进程显式选择历史引用来源并提供获准批次内的明确告警清单
- **THEN** 系统 SHALL 只读核实同租户原件和判断版本，使用可比的业务观察字段作本地嵌入。仅向归属明确的新集合写入向量、必要过滤元数据、版本引用及指纹，逐项核对读回，不保存卡片原文、嵌入文本或业务观察值
- **AND** 本步 SHALL NOT 调用共享知识库导入、覆盖已存在的点、补写反馈或改变原件。来源不全或写入未知时保留对应缺口

#### Scenario: 独立进程读取专属历史来源

- **WHEN** 另一无消费者的进程按相同专用选择检查历史检索
- **THEN** 系统 SHALL 以真实本地嵌入、向量搜索及命中后的同租户原件重建核实可追溯性。仅按号读点、无命中、全部被排除、未查、部分、失败与未知应分别记录，来源可读不代表常驻站已启用

### Requirement: 发布后的归并、知识、资产及建议应有可验证的运行路径

站点 SHALL 对生产者、Fusion、HTTP 和调度器核对实装策略，平台可信域同一触发事件作为强活动，其他身份与时间约束继续生效。系统 SHALL 分开记录模型失败、程序复核提示和真实处置。外部依赖不可用不得抹去可信本地结果。

#### Scenario: 平台触发并生成调查
- **WHEN** 新的已登记来源有多个规则命中同一个已验证触发事件，目标唯一可接收
- **THEN** Fusion SHALL 登记每个独立告警及唯一事件，并可追溯平台回执。告警和事件按需独立查知识，案件保留取证和案内记忆，历史用途排除本案

#### Scenario: 资料或模型缺失
- **WHEN** 资产平台、经验发布配置或建议模型缺失或异常
- **THEN** 系统 SHALL 仍保留已有可靠资产信息，区分未查与空结果，明确发布不可用。对已有合法建议来源仅提示人工核对，不把程序提示记成模型成功、处置或覆盖原失败

#### Scenario: 平台使用独立的调查专用绑定
- **WHEN** 本地投影租户与显式选择的调查租户不同
- **THEN** 平台 SHALL 保持原投影，独立核对投递及读回租户等于配置的调查目标。未选择独立租户时继续拒绝跨租户路由，消息内容不得改变目标

### Requirement: 分诊与诊断无有效判断时仍提供可执行的复核说明

系统 SHALL 依据同租户、同对象、同轮的执行与签收回执解释超时、不可用、无效答复和成员引用越界。说明使用已有分析状态和复核提示合同，不写入正式判定、建议或处置。

#### Scenario: 没有当前判断的模型调用
- **WHEN** 告警分诊或事件诊断未取得有效判断，已知本次失败或本地等待已结束而远端结果未知
- **THEN** 分析状态 SHALL 保留执行与交付状态并给出复核动作。没有当前结果的现行建议查询 SHALL 可返回相同复核提示，保留未生成状态，不得补造建议或触发重发
- **AND** 历史轮次、在途任务、已有正式判断和人工采纳不得因读取而发生变化

#### Scenario: 证据和交付缺口
- **WHEN** 事件成员引用超出范围，或案件收尾缺少逐句答复、影响依据、已配置来源或必要输入
- **THEN** 系统 SHALL 保留独立可查成果并说明真实缺口，不能借用其他成员证据。仅重复展示或纯目录裁剪不算证据丢失。未接入与未查询不得当作查空

### Requirement: 1.2 既有策略和观察合同修正

系统 SHALL 用实际选择的来源、规则与字段生成运行结果，不得静默忽略不支持的配置或回落到其他库。

#### Scenario: 来源、策略和库绑定
- **WHEN** 配置平台触发归并、风险评估或旧湖证据查询
- **THEN** 系统 SHALL 校验提取器与信任字段匹配，拒绝未知风险配置，保留决定所用的规则定义与版本，缺失显式库选择时不执行旧湖 SQL。新版查询仍仅使用显式 profile，产品工具独立判断

#### Scenario: 主动调查的进程活动
- **WHEN** 已匹配的观察含进程命令行、活动类型、进程身份和受支持的时间或状态
- **THEN** 程序 SHALL 按同一字段范围选取与投影上下文，保留有效零值与布尔值，通过原有敏感内容检查，原始记录及无关扩展字段不得整包发送

#### Scenario: 等待自动重试的任务不提前提示人工复核
- **WHEN** 同一分诊或诊断已有一次失败尝试且主任务仍在等待重试
- **THEN** 当前建议读取不返回该失败的终态复核提示，历史轮次仍可读，读取不触发重试
