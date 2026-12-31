# SOC 响应建议合同

产品范围、三层时点与流程见[设计说明](../design/response-advice.md)。本页列出可供实现和联调核对的字段与约束。

本规范面向告警、事件、调查的独立响应建议会话及其下游消费者。第一份正式协议为 `socai2.response-advice.v1`。三层共用类型目录，分别取材，每次只针对一份已提交的判断。当前只交付建议，不承诺动作已接入执行器。

开发接入以[动作目录](response-advice.catalog.json)和[下游 JSON Schema](response-advice.delivery.json)为准。目录按 `actions[action_type]` 查阅，`required_facts` 需全部成立，非空的 `one_of_facts` 至少一项成立。两份文件由[同一实现](../../services/api/app/socai2/response_advice_schema.py)导出。调查服务已实现三条只读 GET，见[OpenAPI 片段](response-advice.openapi.json)。平台与原生服务均已登记。21 的[业务发布核对](../operations/evidence/flow-enable-21-20261230-01/README.md)与[调用样例](backend-handoff-20261230/examples/advice.json)分别说明现场验证范围和返回结构。生成取决于对应判断、配置及任务状态。

## 服务端交接结构

本轮交付告警、事件和案件的响应建议读取结构，沿用 `socai2.response-advice.v1`。不增加计划创建、审批、执行、回写或案件处置页。完整 HTTP 字段、类型和可空性以 [OpenAPI](response-advice.openapi.json) 为准。[交付 JSON Schema](response-advice.delivery.json) 只描述响应中的 `advice` 对象。

| 查询入口（GET） | 默认依据 | 核对历史版本 |
|---|---|---|
| `/api/v1/socai2/alerts/{subject_id}/response-advice` | 告警分诊和材料版本 | 传入同一轮的 `run_id`、`result_id` |
| `/api/v1/socai2/incidents/{subject_id}/response-advice` | 已接受的最终诊断和诊断版本 | 传入同一轮的 `run_id`、`result_id` |
| `/api/v1/socai2/cases/{subject_id}/response-advice` | 案件采用判断及范围版本 | 传入 `assessment_id`，模型判断可再传成对的轮次与结果编号 |

下面按读取顺序列出字段层级。案件的独立人工判断使用自己的判断编号和版本，允许 `run_id` 和 `result_id` 同时为空。来源不适用的版本字段保留为 `null`。

```text
AdviceView / CaseAdviceView
├─ subject_type, subject_id
├─ source_state
├─ source  (AdviceSource | null)
│  ├─ subject_type, subject_id, run_id, result_id
│  ├─ material_revision, diagnosis_revision
│  └─ assessment_id, assessment_revision, scope_revision
├─ state, task_id, attempt, error_code
├─ review_hint  (可空的程序复核提示)
├─ advice  (ResponseAdvice | null)
│  ├─ AdviceSource 的全部字段，平铺在该对象中
│  ├─ schema_version, generated_at, status, gaps[]
│  └─ items[]  (AdviceItem，最多三项)
│     ├─ id, sequence, category, intent, action_type, priority, risk_level
│     ├─ target_type, target_ref, member_refs[]
│     ├─ instruction, timing, reason, preconditions[], business_impact, limitations[]
│     ├─ verification, escalation_condition, observation_minutes
│     └─ evidence_refs[], knowledge_refs[], playbook_refs[]
└─ chain_reviews[]  (仅案件)
   └─ advice_id, run_id, version_id, item_id
```

**程序复核提示**　独立查询可选返回 `review_hint`。当前来源有效但缺少生成任务、生成失败、结果未知或无合适对象时可提示。另一个入口是告警或事件没有当前判断，且本轮确已失败或执行结果未知。此时不带历史定位参数的查询可返回 `source_state=missing`、`state=not_generated`、空建议及复核提示。页面没有判断版本时也可查当前提示，须匹配主体、类型及来源状态。无任务记录、排队、运行中、来源冲突或历史查询不因缺少判断补提示。结果未知先核对调用回执。程序提示单列展示，不能当作正式判定、模型建议或处置结果。

**消费顺序**　先核对来源 `source_state` 和版本，再读生成任务 `state`。对已返回的 `advice` 按 `status` 和 `gaps` 说明完整性。部分交付保留有效项。任务失败、超时或状态未知时保留真实错误和任务标识，不补造动作。明确的 `no_intervention` 必须来自有效建议，不能用空列表代替。来源版本与 `items[].id` 共同定位一条建议，`chain_reviews[].item_id` 则定位被核改的攻击链条目。`verification` 描述如何核实效果，不能当作核实结果。

## 预定义的动作目录

下表是合同允许的全集。当前生成器仅开放[已实现操作绑定的四种动作](#响应模块的内部操作清单)，每次请求还会按证据进一步筛选。

下游按 `action_type` 分派展示或分析，禁止解析中文说明来决定动作。程序从目录派生 `category` 和 `intent`。一个类型只表达一个操作。对不同对象或不同操作分别给条目。每份建议最多三条，第一条是唯一首选。表中条件用于程序筛选候选，全部来自该版业务材料。原文或工具结果中找不到的字段不得由模型补写。

| 类别 | 动作码 | 建议内容 | 必须能确定的对象与条件 |
|---|---|---|---|
| 核实取证 | `verify_activity` | 核实具体行为 | 本条告警、事件、案件或观察，明确待核问题和原始依据 |
| 核实取证 | `inspect_asset` | 排查受影响资产 | 资产或终端及待查范围 |
| 核实取证 | `collect_evidence` | 补充取证 | 明确调查对象、缺哪类材料和时间范围 |
| 核实取证 | `scan_endpoint` | 扫描终端 | 唯一终端和检查范围 |
| 终端 | `isolate_endpoint` | 隔离终端 | 确认受影响终端，限定隔离范围和业务依赖 |
| 终端 | `terminate_process` | 终止进程 | 终端与进程实例，不能只凭进程名或跨主机 PID |
| 终端 | `quarantine_file` | 隔离文件 | 终端及对应文件路径或散列，不能只凭同名文件 |
| 网络 | `block_indicator` | 封禁指标 | 单个 IP、域名或 URL 的确切类型、值及受影响范围 |
| 网络 | `restrict_network_access` | 限制网络访问 | 来源、目的、服务和方向明确的访问关系。禁止自由规则文本 |
| 身份 | `lock_account` | 锁定账号 | 身份域和账号，保留与停用的区别 |
| 身份 | `disable_account` | 停用账号 | 身份域和账号，明确业务依赖 |
| 身份 | `reset_credentials` | 重置凭据 | 身份域、账号和受影响凭据种类，禁止提供密钥、口令 |
| 身份 | `revoke_session` | 撤销会话 | 身份域、账号和可确定的会话范围 |
| 身份 | `require_mfa` | 要求多因素验证 | 身份域、受影响账号和验证范围 |
| 修复 | `remediate_vulnerability` | 修复漏洞 | 具体资产及已确认的漏洞，不从威胁标签推定存在漏洞 |
| 修复 | `remediate_configuration` | 修正配置 | 资源和存在问题的配置项 |
| 协作 | `notify_owner` | 通知责任方 | 受影响主体及能定位的责任方角色。建议中不带投递地址 |
| 协作 | `create_ticket` | 建议派单 | 明确任务对象、办理范围和验收条件。不得代替其他未知类型 |
| 观察与暂缓 | `monitor_activity` | 持续观察 | 具体对象、可观测信号、观察时长和升级条件 |
| 观察与暂缓 | `no_intervention` | 暂不干预 | 有依据的良性或误报判断、复查对象与重开条件。只能单独出现 |

## 字段与消费方式

| 位置 | 字段及含义 |
|---|---|
| 来源 | `subject_type` 为 `alert / incident / case`，`subject_id` 标识具体主体。`run_id` 和 `result_id` 成对。告警需要原材料版 `material_revision`，事件需要诊断版 `diagnosis_revision`。案件需要已采用判断的 `assessment_id / assessment_revision` 及 `scope_revision`，人工判断允许同时没有运行与模型结果。无关版本字段为 null。范围版可为零，其他修订为正整数 |
| 交付 | `schema_version / generated_at / status / gaps / items`。只显示当前采用版本。没有建议时不填生成时间。数组中 `sequence` 从 1 起连续递增，1 为首选。程序生成的 `id` 只用于同版建议引用 |
| 分类 | `category` 用于分组。`intent` 为核实 verify、遏制 contain、修复 remediate、协作 coordinate、观察 monitor 或暂不干预 no_intervention。`action_type` 为表中闭集。不得从 `intent` 反推具体动作 |
| 目标与来源 | 一项只引用一个 `target_type / target_ref`，范围用 `member_refs`。若对象是告警、事件或案件本身，须与源主体完全一致。告警无成员。`evidence_refs` 非空，`knowledge_refs / playbook_refs` 为补充依据。真实引用由程序从同一冻结范围恢复，消费端按引用查看原件 |
| 内容 | `instruction / timing / reason / preconditions / business_impact / limitations / verification / escalation_condition`。仅观察填写正整数 `observation_minutes`。观察和暂不干预均必须有升级或重开条件 |
| 分级 | `priority` 取 urgent、high、normal、low。`risk_level` 取 critical、high、medium、low、unknown。优先级、建议次序和操作风险独立 |

## 生成和读取

1. 告警在分诊发布后关注本次行为与影响，事件在最终诊断发布后关注共同风险与成员例外，调查在判断被采用后关注已核实路径、修正、影响范围和恢复验证。无须等待攻击链。局部分组不自行生成整起事件建议。独立模型会话不继承前文，不改变原判断或触发业务操作。
2. 程序按本轮证据生成对象候选和动作清单。候选包含对象类型、真实引用、已验证条件、依据、适用成员。模型只选别名。每个候选只放行满足条件的动作。待复核和不确定时只允许核实、观察、通知或派单。证据仅能说明缺口时，只做核实或补证。良性、误报不得提出遏制动作。直接干预建议须有已确认对象和本轮直接证据，并明确前置条件。
3. 建议交付绑定主体、源运行与结果或人工判断修订、生成时间、材料及范围版本。生成任务状态另记。首选不合格不得自动提升配套项。无合格首选时为 `unavailable` 且说明缺口，有合格首选但存在已知缺口时为 `partial`，其余为 `complete`。仅形式合格无法证明正文正确。
4. `priority` 表示处理紧迫性，`risk_level` 表示操作本身的风险，未知风险明确为 `unknown`。高优先级不代表低操作风险。说明、时机、前置条件、依据、知识与预案引用、限制、业务影响、验证、升级条件单独提供。引用键限定在同租户源快照，知识或预案不能代替直接证据。
5. 新消费者只读新合同。目录没有脚本、执行模式、审批决定、设备命令、放行、回滚或任意剧本。动作码、参数条件和引用用于提出建议，不能直接当作设备请求。下游如需执行，须重新核验对象、参数、能力和授权。未知类型明确拒绝。历史数据不转换，不维护兼容分支。

程序调用顺序为 [AdviceContext](../../services/api/app/socai2/response_advice.py) 校验原生来源和候选范围、`answer_schema(context)` 得到本次允许的动作和引用、`AdviceAnswer` 校验独立模型答复、`assemble` 校验引用并组装 `ResponseAdvice`。没有可选动作时不发模型请求。基础 JSON Schema 校验结构，真实归属、来源是否仍为当前、证据内容和用户权限由服务端负责。模型供应商是否支持整份 Schema 需接入时核验，不能省略服务端校验。

告警 `true_positive` 按[分诊合同](../../services/api/app/socai2/alert_basic_contract.py#L89)表示有依据的威胁。事件和案件使用 `malicious`。两者不能跨层传入。判定缺失时仅可核实行为或补充取证。扫描终端、遏制和修复都要求已确认目标、明确威胁、对象相关的直接观察和前置条件。风险未知不能替代这些条件。

## 调查服务查询

适用于已安装[增量 138](../../deploy/database/response_advice.sql)的本地代码。使用原业务身份和分析读取配置。完整路径和版本选择见[服务端交接结构](#服务端交接结构)。

读取顺序如下。

1. 先看 `source_state`。仅 `current` 和 `historical` 对应可追溯的 `source`。其余 `missing` 为没有当前判断，`stale` 为依据已变化，`unavailable` 为暂不可核对。这些情况下不借用其他版本。
2. 再看 `state`。没有对应任务为 `not_generated`，其余为 `queued / running / completed / failed / unknown / skipped`。通过 `task_id / attempt / error_code` 定位。等待、失败、执行未知和跳过都不伪装成空的成功建议。
3. 只有 `completed` 才有非空 `advice`。其中 `status` 为 `complete` 或 `partial`，按条目顺序展示，部分交付同时显示缺口。未形成合格建议时本接口返回 `advice=null` 和对应任务状态，不合成首选或执行结果。
4. 主体不存在或原版归属不符返回 404。选择器不完整、跨层误用或重复参数返回 422。读取关闭或建议摘要校验失败返回 503。查询不会创建任务、调用模型、修改判断或返回内部请求与模型原答。

## 任务接入

- 在源事务最终发布后，按[来源解析](../../services/api/app/socai2/response_advice_sources.py)确认身份。仅为新生效的 `current` 调用 [enqueue_advice](../../services/api/app/socai2/response_advice_tasks.py)，与源提交或回滚。当前版本不可核对时保留上游判断，不能强制为缺失来源入队。案件模型签收必须已经落地。重复登记只返回同一任务。
- 消费端显式加载[独立策略](../../deploy/local-investigation/response-advice.example.toml)，示例默认关闭。模型、协议、分词和输出上限沿用选定调查策略的 Deep 档及租户网关，建议独立限制总令牌、时限和尝试次数。由 `AdviceWorker.run_one(tenant)` 每次领取一个已配置投影器的任务。未登记的层不消费。投影器按层把筛选后的业务视图与原版映射交给[生成器](../../services/api/app/socai2/response_advice_generation.py)。本步测试投影和网关替身不用于运行环境。
- 每次尝试只有一次模型调用。明确失败后可在预算内按 `task_id` 和原尝试号显式调用 `retry_failed`。未知和完成不重复派发。生成期间版本变化只留原版回查。没有可用对象则跳过。不能从处理状态推断建议内容正确或已执行。
- 进程硬退出后未结束的任务需先核查执行记录，不自动重派。告警、事件和案件已接入独立登记、消费和页面。共用任务验证（仅本机留存）与站点状态分别记录。

## 告警层接入

已采用的告警分诊在发布事务内登记，建议消费者提交后单独取该轮冻结材料。配置见[调度说明](../../deploy/local-investigation/README.md#告警响应建议)。当前告警按证据资格从核实行为、持续观察、排查终端、暂不干预中选择。无可定位行为只允许核实，良性或误报也不能仅凭标签建议暂不干预。保持原核实项和升级判断。

SpiritHub 已开放告警同路径 GET。概览展示首选，响应页依次呈现建议与原分诊核实项。对照告警 ID、latest_triage_id、triage.source_run_id 和 material.revision。旧版或错版不展示，排队和生成中按查询有效期刷新，保留手动刷新。仅供查看，不提交审批或执行。本地验证（仅本机留存）。

## 事件层接入

单次诊断或分批最后综合已发布且被采用时登记一次。以整轮冻结的成员、最终发现、待核问题及覆盖清单判断适用范围，不读取成员告警的建议。只有相同范围成员具备可定位的共同信号时才允许持续观察。同名设备支持排查身份，不把同名当作同一资产或失陷证明。成员例外各自核实，保留原告警 ID。遗漏、未分析或原交付不完整会显式提示范围缺口。

SpiritHub 事件详情的「响应建议」页签通过 `GET /api/v1/socai2/incidents/{subject_id}/response-advice` 查询。以事件 ID、当前诊断指针、已发布诊断 ID 和 Run 交叉核验，建议的诊断修订必须与来源相同。建议查询另行核对冻结成员的关联与材料版本，材料变化时不返回旧建议。指定历史选择器仍可回看原版。普通页面展示操作描述、时机、影响、验证、成员数量、相关告警和诊断回链，隐藏动作码、内部路径和原始 ID。

## 案件层接入

案件建议区分活动发生时刻和办理时机。新建议模型的业务输入保留所选原时间，按明确单位或偏移给出 UTC 对照，未知单位不补推。原始判断和旧建议不改写。当前或固定的案件建议若绑定调查轮次和结果，可展开「查看依据与风险 → 核对本轮活动时间」，查看本轮只读原版。该入口只对照整轮，具体建议是否待重评仍看直接引用。[本机验证](../operations/evidence/case-activity-time-20261229-01/README.md)。

案件专用 `CaseAdviceView` 增加 `chain_reviews`，默认空数组。对当前建议按 `advice_id` 匹配条目，若有匹配，标出“依据已调整，建议待重评 · 查看复核”，并用 `run_id`、`version_id`、`item_id` 跳回[攻击链路原位置](case-attack-chain.md)。仅核对同一结果及范围上已修正或被排除活动的直接材料字段引用。固定版不带当前提示，告警和事件仍使用原 `AdviceView`。此提示不重派模型、不改写交付和操作。

启用后，整案结果自动采用、人工采用已有模型结果或人工改判时，随采用事务登记。C6 等交付回执保存后登记，避免使用未完成的报告。首次提交后单独消费。未采用和系统收尾不触发。按判断 ID 去重，人工重新采用同一结果也有新判断版本。人工改判使用本版结论、理由及成员范围，不能从旧轮借用设备操作。

SpiritHub 案件资料页的「响应建议」核对当前判断、范围和来源。默认 GET 不带版本，固定回看使用 `assessment_id`，模型版连带 `run_id` 和 `result_id`，独立人工版没有这对标识。新判断未生成、上游已过期或查询失败时均不代用旧建议。固定版只供回看。详见[接入与验证](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/response-advice-case.md)。

[同账号不同会话实测](../operations/evidence/case-sf-timeouts-20261229-01/README.md#第十案已采用并追加人工复核)中，原报告的一条提议与采用后的三项核实建议分开显示。第二项活动改为待补证后，原建议内容和来源保持不变。业务执行器只按已核对的结构字段关联操作，不能把时机文字中的编号当作可执行依赖。

[全案报告](../operations/evidence/case-report-links-20261229-01/README.md)将 C6 保存的提议列在「调查时的提议」中。只有当前采用的模型判断能唯一匹配选中的全案结果时才链接“查看采用后的响应建议”。此链接固定判断、轮次和结果，在 `#response-advice` 定位该判断的实际生成状态。普通案件资料入口保持原来的展开方式。原报告提议、后续正式建议与执行记录分开保留。

三层共用面板按顺序展示行动和时机，依据、适用范围、风险和验证条件按需展开。首选和配套仅保留顺序含义，页面不加这两类标签。概览不再请求或展示事件建议。实际操作参数不随普通查询下发。

## 响应模块的内部操作清单

告警、事件和案件成功生成建议时各有一份 [OperationPlan](response-advice.operations.json)。每条建议对应一个带稳定 ID 和序号的操作，整份计划共 1 至 3 项。程序根据可信候选恢复每项的目标、成员范围、证据和类型化参数。顺序表示建议优先级，不代表后续系统可以连续自动执行。三层目前只开放下列动作，具体候选受证据和范围限制。

| 建议 | 机器类型 | 内部绑定 |
|---|---|---|
| 核实具体行为 | `verify_activity` | 绑定来源版本、对象和证据引用，核实问题为给分析人员的说明 |
| 排查受影响资产 | `inspect_asset` | 绑定原材料的设备观察引用，用于查询和核实设备身份，不直接授权干预 |
| 持续观察 | `monitor_activity` | 绑定选中的直接信号、正整数分钟数及升级条件。告警和案件的成对地址不可拆开，事件恢复同一信号在原范围内的各成员引用 |
| 暂不干预 | `no_intervention` | 仅人工复核并保留重开条件，不能作为设备操作下发 |

[内部读回](../../services/api/app/socai2/response_advice_tasks.py)使用处理角色调用 `AdviceWorker.read_operations(tenant, kind, subject_id, task_id)`。按租户、当前主体及任务核对来源，在同一只读事务中验证建议摘要，并依据原答与冻结的候选映射重新装配比对。任务未完成、换版、资料变化或原件不符时拒绝。清单随成功回执写入 `response_advice_attempts.receipt.operation_plan`，不增加表列，不进入普通建议 GET。

后续响应模块按动作类型匹配实际能力，在操作前重新确认对象、条件、能力和授权。参数中的引用须按该版本解析，不能把说明文字当作命令。只有本阶段已实现绑定规则的动作才可生成操作。未实现厂商执行器、审批、执行回执或自动派发。

## 选型依据

- [需求 P256–258](../requirements/ai-soc2-requirements.md#p256)要求明确对象、顺序、影响与依据。[P265–272](../requirements/ai-soc2-requirements.md#p265)覆盖终端、文件、进程、网络、账号、修复、排查、取证和协作。IP、域名、URL 共享封禁动作，按对象类型区分。锁定、停用和凭据重置各有独立的操作影响。
- [Microsoft Defender XDR](https://learn.microsoft.com/en-us/defender-xdr/advanced-hunting-take-action)将终端取证、扫描和隔离分别处理。[Defender 身份响应](https://learn.microsoft.com/en-us/defender-for-identity/remediation-actions)区分撤销会话、停用及强制改密。[Elastic Security](https://www.elastic.co/docs/solutions/security/endpoint-response-actions/automated-response-actions)要求进程操作能定位到进程，提醒隔离对业务的影响。
- [阿里云云安全中心](https://help.aliyun.com/zh/security-center/user-guide/disposal-center)区分实体、处置组件、策略和任务。同一指标可以关联不同产品，动作码不绑定厂商。[Microsoft Sentinel](https://learn.microsoft.com/en-us/azure/sentinel/automation/playbook-recommendations)的协作场景区分工单和团队通知。
- 项目内[旧动作枚举](../../services/actions/app/models/action.py#L15)有 28 项，涵盖安全操作、查询、通知、回滚及告警管理。注册不代表现场可执行。SpiritHub 的 `backend/src/spirithub/domain/responses.py` 有六个方案动作，五个具体动作沿用同名语义，人工任务按具体目的区分。原 `responses/soc_source.py` 的统一人工任务导入不用于新规范。脚本、邮件清除、放行、恢复、告警确认及检测规则管理均不纳入本版。
- [告警核实项](../../services/api/app/socai2/alert_basic_contract.py#L344)、[事件待核问题](../../services/api/app/socai2/stage_result_contracts.py#L34)、[案件原有建议](../../services/api/app/socai2/baseline_delivery_contract.py#L49)分别服务于旧流程。新合同直接使用明确的动作和对象，禁止复用旧文字推断新类型。
