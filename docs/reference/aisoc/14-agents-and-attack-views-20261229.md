# AiSOC 的 Agent 调查、攻击路径与攻击链

2026 年 12 月 29 日 · 上游源码对照 · 供 socai2 调查设计讨论

**最值得借鉴的变化是让一条新告警触发部分未结告警重新分诊，并且让分析师看见改变的理由。** Fusion 在线维护跨告警分组，分组覆盖更多阶段后，Agent 可以重新检查部分未结项，分析师又能从 Campaigns 追到同组告警、阶段首次出现时间和相关案件。三者共用分组线索，仍然缺少从一个活动到另一个活动的逐跳因果证明。

如果只看一个实现，建议看[分组升级](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/fusion/app/services/attack_chain_grouper.py#L334-L367)如何传给[重分诊消费者](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/workers/fused_alert_consumer.py#L1555-L1610)。如果只看一个页面，建议看[跨案件活动详情](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/apps/web/src/components/campaigns/CampaignsView.tsx#L98-L175)。如果要判断能否直接采用上游的攻击链，先看[关系库回退时怎样连线](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/api/app/api/v1/endpoints/graph.py#L391-L404)。

[版本与增量](#versions) · [调查入口](#entry) · [告警分诊与重查](#triage) · [Case 与深查](#investigation) · [助手与回放](#audit) · [七种视图](#views) · [关联算法](#chain) · [路径与影响面](#path) · [疑似自动化攻击](#actor) · [对 socai2 的建议](#socai2)

<a id="versions"></a>
## 1　哪些是最近新增的

对照本地只读参考库的 [10 月 18 日基线 `34ca18c5`](https://github.com/beenuar/AiSOC/tree/34ca18c57dd4175539e5c6dd3d04a72dc057306b)、[12 月 27 日正式版 v25.1.0](https://github.com/beenuar/AiSOC/releases/tag/v25.1.0) 和 [12 月 29 日读取的 main `e3333c5b`](https://github.com/beenuar/AiSOC/tree/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff)。主干已比该发布标签多 70 个可达提交，含合并与依赖更新。下文源码链接锁定本次快照。日期按上游提交或发布记录，默认值按源码和 Compose，未核对具体部署。

| 时间 | 变化 | 对使用者的意义 |
|---|---|---|
| 10 月基线已存在 | [告警战术展示](https://github.com/beenuar/AiSOC/blob/34ca18c57dd4175539e5c6dd3d04a72dc057306b/apps/web/src/components/alerts/AttackStory.tsx)、[Case 候选链](https://github.com/beenuar/AiSOC/blob/34ca18c57dd4175539e5c6dd3d04a72dc057306b/services/api/app/services/attack_chain.py)、[攻击路径 Agent](https://github.com/beenuar/AiSOC/blob/34ca18c57dd4175539e5c6dd3d04a72dc057306b/services/agents/app/agents/attack_path_agent.py)、多种调查编排、台账 | 此后单告警 AttackStory、攻击路径 Agent 和通用图编排文件内容未变。最近的重点在跨告警关联、回查及呈现 |
| 11 月 1–11 日 | [分级关联](https://github.com/beenuar/AiSOC/commit/517a08f6)、[相似先例](https://github.com/beenuar/AiSOC/commit/b99c744b)、[复核器](https://github.com/beenuar/AiSOC/commit/575edf7f)、[Copilot 按调用人读取](https://github.com/beenuar/AiSOC/commit/a2cf25be) | 让系统说明为什么归在一起、查了什么、哪些判断需要复核 |
| 11 月 22–25 日 | [五类新策略](https://github.com/beenuar/AiSOC/commit/9939a8c1)、[多步狩猎](https://github.com/beenuar/AiSOC/commit/4c9b24a5)、[报告观测区](https://github.com/beenuar/AiSOC/commit/951ab59b)、[分组落库和候选链排序](https://github.com/beenuar/AiSOC/commit/6617ad72)、[事件时间线](https://github.com/beenuar/AiSOC/commit/6032bc1c) | 既能从一条告警向外找候选，也能向下核实它来自哪些事件 |
| 12 月 2–19 日 | [全局图风险高亮](https://github.com/beenuar/AiSOC/commit/9d6aae61)、[规则告警补战术](https://github.com/beenuar/AiSOC/commit/6619b1e4)、[专家会诊与旧成员复查](https://github.com/beenuar/AiSOC/pull/2359)、[助手回答约束](https://github.com/beenuar/AiSOC/commit/7d617cb3) | 分组开始影响下一步调查。聊天明确交代读取和动作依据 |
| 12 月 22–27 日 | [Campaigns](https://github.com/beenuar/AiSOC/commit/54b79b1c)、[取证采集计划](https://github.com/beenuar/AiSOC/commit/10219869)、[Agent 自身观测](https://github.com/beenuar/AiSOC/commit/1ec1f547)、[职责上下文](https://github.com/beenuar/AiSOC/commit/2dccb29c)、[专家回复截断修复](https://github.com/beenuar/AiSOC/commit/b8bcb413) | 可跨案回看同组活动，按需补证，复核模型行为。以上已进 v25.1.0 |
| 12 月 28–29 日，发布后主干 | [行为节奏和故事速度](https://github.com/beenuar/AiSOC/commit/a28bed26)、[入侵后行为](https://github.com/beenuar/AiSOC/commit/8882f7de)、[技术覆盖与情报](https://github.com/beenuar/AiSOC/commit/788610f7)、[情报触发狩猎](https://github.com/beenuar/AiSOC/commit/1c5300c5)、[主机和采集健康度](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/CHANGELOG.md#L8-L105) | 新增对外部疑似 AI 攻击源的识别，以及确认哪些主机实际有数据的入口。不要把它们登记为 v25.1.0 已发布能力 |

还有一项材料使用边界。上游在 [11 月 29 日调整许可](https://github.com/beenuar/AiSOC/commit/5e473739)，当前仓库标示 AGPL-3.0。本篇只提设计参考，未移植代码。

<a id="entry"></a>
## 2　先分清谁在发起调查

在 Case 页面点一次调查、让系统自动分析新告警、在侧栏问一句话，会进入不同的状态机。把这些能力连成一条默认流水线，会高估任意一次运行能看到的材料。

| 入口 | 谁决定下一步 | 产出与限制 |
|---|---|---|
| [Kafka 自动分诊](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/workers/fused_alert_consumer.py#L1193-L1318) | 消费者先判定缓存、策略、可用模型和运行模式。实际走 LLM 的不确定结果才可能会诊 | 先保存本告警的判定，满足条件再进升级子图。审批、来源回写、重分诊分别处理 |
| [手动通用调查 `/agent-runs`](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/api/router.py#L60-L106) | [LangGraph](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/graph/workflow.py#L93-L145) 先自动分诊，可提前结束。否则依次分诊、富化、调查、攻击路径 | Kafka 升级复用后四步。攻击路径节点仍依赖 Case 标识和图服务 |
| [Case 工作台 `/cases/{id}/investigate`](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/api/app/api/v1/endpoints/cases.py#L1966-L1998) | 默认 [Investigator](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/investigator/orchestrator.py#L118-L148) 串行做线索提取、取证判断、响应建议、报告 | [显式开启 Router](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/api/investigate.py#L116-L166) 才替换默认流程。默认图没有单独的 Attack Path 节点 |
| [Copilot](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/api/copilot.py#L340-L382) | 模型在只读工具集合里选择查询 | 生成本轮答复和引用，读取失败独立提示。不能凭聊天声称执行了响应 |
| [多步狩猎](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/hunt/campaign.py#L56-L100) | 模型提受限计划，程序校验、执行、累计预算 | 输出待验证线索。它与展示同组告警的 Campaigns 是不同产品入口 |

**需要核对的接线。** 通用图有 `attack_path` 节点，但[自动分诊构造状态](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/workers/fused_alert_consumer.py#L453-L507)时没有把 `case_id` 放入该节点检索的位置。[路径节点](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/agents/attack_path_agent.py#L40-L56)只从原告警或情报对象取案件标识，缺少时直接返回。与此同时，Case 页面读取攻击路径是独立的 GET 请求。因此看见图、执行过路径节点、报告引用了图证据，三件事需要分别核对。

<a id="triage"></a>
## 3　告警 Agent 怎样用新证据改变旧判断

### 3.1　先决定要不要调用模型

[分诊消费者](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/workers/fused_alert_consumer.py#L1084-L1296)从持久化告警身份开始，区分常规分析、历史复查、去重与影子运行。普通重复项可能复用已有结果。只有治理策略允许、未处在确定性模式且模型配置可用时才走 LLM 主分支。因此，无 API Key 可用和实际调用模型完成调查要分别验收。

- **先例与当前证据分开。** [相似先例](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/memory/precedent.py#L77-L171)按字段重合与权重筛选，设置共同信息下限，最多引用 3 条。它为判断提供历史背景。精确重复的判定复用另走一条路径。
- **职责匹配改变人工优先级。** [职责评估](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/context/expected_activity.py#L152-L253)核对行为人、动作、目标和有效期，另看来源等佐证与反证。满足降级条件时，[队列分数乘 0.8](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/api/app/services/alert_priority.py#L274-L288)。相同的职责也可能由失陷账号执行，故 [LLM 自动关单分支](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/agents/auto_triage_agent.py#L919-L939)遇职责匹配会撤销自动关闭资格。不能把这段保护外推到早于它返回的全部分支。
- **模型给出判断，程序决定能否关闭。** [主分诊](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/agents/auto_triage_agent.py#L821-L970)还检查租户策略、实际模型归属、关键陈述的证据、未执行的工具声明和提示注入信号。[未评测模型是否必须阻止关单](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/confidence/eligibility.py#L180-L200)受配置影响。[可选复核器](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/agents/reviewer.py#L87-L181)检查矛盾、缺失与支持度，默认关闭，启用后只能收紧关单。它是规则检查，不能按第二个独立模型计票。

### 3.2　专家什么时候参与

12 月 15 日接入的[会诊逻辑](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/workers/fused_alert_consumer.py#L1519-L1553)很克制。主分诊确实由 LLM 完成，且未提前结束，在判定为空、待复核、可疑、未知或置信度低于 0.7 时，按字段与关键词匹配钓鱼、身份、云、内部威胁四类能力，只调用首个匹配专家。专家失败保留主判断，合并后恢复原执行状态。与之相对，[可选 Router](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/orchestrator/router.py#L220-L292)可匹配多个领域，其内部并行开关默认开，外层 Case 路由默认关。

[合并逻辑](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/orchestrator/router.py#L320-L380)给识别到的标签排优先级，保留胜出标签的较高置信度，合并技术并按动作与目标去重。12 月 23 日明确让待复核优先于良性和误报，避免一个专家的局部否定消掉整案疑点。12 月 27 日把专家输出预算提高到 2,048 token，[结构化解析](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/llm/structured_output.py#L138-L218)尝试闭合残缺 JSON，修复结果仍须包含判定、置信度等必需键。**可读回判定、理由完整、结论可靠**仍需分开判断。

### 3.3　从攻击活动分组回到旧告警

1. 新告警加入分组，Fusion 计算不同已知阶段数和成员最高严重度。阶段达到 3 个且最高等级仍可上调时，故事级严重度升一级，同时带回 `escalation_reason`。已有 critical 时这条规则不再上调，也没有这个触发原因。[规则](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/fusion/app/services/attack_chain_grouper.py#L334-L367)
2. [消费者](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/workers/fused_alert_consumer.py#L1455-L1458)只让非影子、非复查的本轮触发下一批。普通入组没有升级理由就跳过。条件按本次分组结果判断，未见必须刚好从两个阶段跨到三个的限制。
3. 从 `prior_alert_ids` 中[按租户读取最近创建的最多 5 条未结告警](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/investigator/ledger.py#L615-L645)，然后再筛选上一次判定。允许 `needs_review`、`true_positive`、`suspicious`、`unknown`，单条最多重查 3 次。这里不会自动重开已结项，也不能据注释认定所有旧良性都会被翻查。[复查条件](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/workers/retriage.py#L169-L220)
4. [重建消息](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/workers/fused_alert_consumer.py#L332-L382)保留旧告警，附上链标识、成员数、阶段数、严重度与升级原因。用旧告警、工作流版本、触发指纹确定新 Run，并记录[前后判定差异](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/workers/fused_alert_consumer.py#L1378-L1396)。这是重新判断的理由，其他成员的逐项证据并未随这段摘要完整送入。

对 socai2 最有用的是第 4 步。调查员需要知道是哪一份新材料动摇了哪一句旧结论。若只能给出“同组已有三个阶段”，应先产生核查问题，再取具体依据。

<a id="investigation"></a>
## 4　深度调查和 Case 报告分别怎样生成

### 4.1　工具驱动的深查

[通用调查节点](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/agents/investigation_agent.py#L70-L110)先处理已有富化、ATT&CK 上下文、特定来源周边证据等材料，再将深查结果追加到 `investigation_depth`。深查失败或超时仍可能有前序发现。需要把已查、未查、失败、没有接入的数据源单列。

| 环节 | 当前实现 | 设计意义 |
|---|---|---|
| 选择调查策略 | [命中的租户技能优先](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/investigator/deep_investigation.py#L439-L454)。内置 [15 项含通用策略](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/investigator/strategies.py#L108-L147)，技术或其子技术匹配加 10，关键词匹配加 2，同分取在前者，无匹配走通用。[评分代码](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/investigator/strategies.py#L611-L649) | 11 月新增 AI Agent 滥用、业务数据处理、商务邮件欺诈、SaaS OAuth 滥用、云资源暴露等五类。策略给核查方向和预期覆盖，实际查询由模型选择 |
| 组装工具 | [通用工具](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/tools/registry.py#L218-L294)、[专用查询](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/tools/investigation.py#L108-L260)、租户已连接的服务和获准的 MCP 工具按需提供。缺口单列。[组装位置](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/investigator/deep_investigation.py#L468-L537) | 进程树、认证、网络、历史执行、邮箱、授权变更等可分别核查。未接入某类日志时，不能用没找到结果推断对象安全 |
| 调用与停止 | [工具循环](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/llm/tool_loop.py#L86-L133)由程序执行模型选择的调用，逐次校验身份、工具名和参数。[深查默认](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/investigator/deep_investigation.py#L60-L79)开启，模型最多 6 轮，循环默认最多 16 次工具调用，等待上限 120 秒 | [代码](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/investigator/deep_investigation.py#L540-L580)在返回后比较 0.50 美元、60,000 token 的累计差值并打标。外层图另设预算，`max_tool_calls` 实际比较[模型调用数](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/graph/runner.py#L45-L69)。不能把这些值都当作调用前的硬限制 |
| 检查调查依据 | [核对叙述中提过的工具](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/investigator/deep_investigation.py#L580-L606)，把缺乏调用记录的声明标出。有效查询分类仍依赖[结果预览中的文本](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/investigator/deep_investigation.py#L306-L335) | 能发现一部分“说查了却没查”的问题。工具确实调用过，也不代表它返回了支持本结论的记录。建议用结构化回执及记录引用核对 |

### 4.2　Case 默认调查的材料范围

[业务 API](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/api/app/api/v1/endpoints/cases.py#L1899-L1956)按案件成员从服务端重取材料。这里有三个容易混同的上限。

| 材料 | 选择方式 | 局限 |
|---|---|---|
| 传给 Agent 的摘要 | 取创建时间最新的最多 25 条，摘要按条列出标题、等级和来源等 | 早期记录可能缺席，创建时间也可能晚于实际发生时间 |
| `raw_alert.alerts` 明细 | [独立查询](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/api/app/api/v1/endpoints/cases.py#L2012-L2049)按事件时间倒序最多 3 条，说明、受影响对象列表和日志片段另有限长。[实际转交](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/api/app/api/v1/endpoints/cases.py#L2105-L2113)用该结构 | 25 条摘要与 3 条明细未必互相包含。大案入口和跨阶段连接点可能已经被截掉 |
| 报告中程序渲染的观测表 | [渲染器](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/investigator/evidence_context.py#L13-L76)在收到的材料中选择首尾和高严重度记录，最多 5 条 | 无法找回 API 在前一步就没传的成员。报告表和完整事件时间线的职责不同 |

默认顺序中，[Recon](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/investigator/recon_agent.py#L148-L210)提取指标和技术并查富化。[Forensic](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/investigator/forensic_agent.py#L215-L285)组织时间线、痕迹、根因假设、可能影响面。当告警原件中缺少可用内容且没有富化结果时，清空痕迹并将根因与摘要改为未定，置信度上限降到 0.1，但这条分支没有一并清空时间线和影响范围。[生成截断](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/investigator/forensic_agent.py#L132-L163)时另行弃用残稿。[Responder](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/investigator/responder_agent.py#L150-L182)提出控制、清除和恢复建议。[Report Writer](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/investigator/report_writer_agent.py#L225-L261)拒收截断、空白或侵占保留观测章节的模型稿，必要时回退，再由程序追加观测表。最可取的是将能逐项回查的观测与模型推断分开生成。

[详情读取层](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/api/app/api/v1/endpoints/cases.py#L2318-L2396)还可把保存的 `router_state` 投影成相同的几个面板。要确定一次运行执行了哪些模型或程序，应该查运行记录，不能数页面卡片。

### 4.3　从发现到取证和响应

- [定向取证](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/api/app/api/v1/endpoints/forensics.py#L95-L204)把 Case 涉及阶段和操作系统用于选择采集项，可先看计划，再请求审批。工作台[采集面板](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/apps/web/src/components/cases/ForensicCollectionPanel.tsx#L90-L204)单独读状态和结果。采集请求、批准、工具返回、找到新的证据，各有不同含义。
- [剧本模型步骤](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/playbook/ask_model.py#L169-L269)将模型选择限制到预先声明的分支，回答要解析和校验。自动分诊也将[提交审批、来源回写](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/workers/fused_alert_consumer.py#L1433-L1458)与判定分开。分析师应能看见建议对应的对象和缺口，并核对实际执行回执。

<a id="audit"></a>
## 5　Copilot、模型治理和决策回放

**Copilot 如何给出处。** 页面问答将页面、告警、案件、实体标识作为定位提示，使用调用人的凭据运行[三个只读工具](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/tools/copilot.py#L172-L226)，分别查告警集合、指定告警或案件、实体风险。单轮[上限](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/api/copilot.py#L340-L382)为 4 次迭代、12 次工具调用、90 秒。只用本轮实际读取的来源做[引用核对](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/api/copilot_grounding.py#L127-L150)。相同指标可以被匹配到多个出处，程序没有验证整句的主谓关系、因果、否定和授权状态。[返回合同](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/api/copilot.py#L455-L501)与[前端提示](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/apps/web/src/lib/copilotReply.ts#L14-L56)将模板答复、查不到、未读取、截断和缺少引用分别表达。建议引用能打开原记录及对应字段，保留口径和时间范围。

**Agent 自己也可被调查。** 11 月末扩展[按角色路由模型](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/llm/factory.py)，分诊、调查、报告与问答可分别选型。12 月 24 日加入[自身观测](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/core/self_observation.py#L104-L199)，在模型和工具调用处生成运行事件，保留 Agent、会话、模型、工具、延迟、调用状态、可取得的用量及提示指纹等。配置和租户上下文就绪时异步送往采集服务，[控制台接口](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/api/app/api/v1/endpoints/aisoc_agents_observed.py#L1-L37)从实际观测回看。开关默认开启，实际是否收到事件还要看采集服务与运行配置。12 月 25 日[模型调用前检查租户数据地域策略](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/llm/contract.py#L234-L258)。[A2A](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/api/app/api/v1/endpoints/a2a.py#L101-L180)允许其他 Agent 查询判定或发起 Case 调查，也提供[向指定远端委派](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/api/app/api/v1/endpoints/a2a.py#L399-L478)的入口。这和把租户已登记的 MCP 工具提供给模型是两种协作方式。

**“回放”有三种含义。**

| 入口 | 具体做法 | 核查边界 |
|---|---|---|
| [内部决策台账](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/api/app/api/v1/endpoints/investigations.py#L602-L657) | 按序号读取历史事件，配合步骤解释和工件。[前端](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/apps/web/src/components/cases/InvestigationLedger.tsx#L215-L227)可按过滤后的事件序列播放 | 这次执行经过哪些步骤。通用图的[节点事件](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/graph/runner.py#L119-L138)和[工具记录](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/investigator/deep_investigation.py#L338-L420)粒度不同，后者存预览并尽力写入，序号也有独立区间 |
| [历史影子重评](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/replay/runner.py#L326-L382) | 取历史结单，按时间切分并使用冻结的部分上下文重新分析 | 可观察新策略会怎样判。不能据此声称所有外部工具、职责数据和模型均恢复到了历史时点 |
| [公开分享回放](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/api/app/services/replay_redaction.py#L57-L69) | 用一个抽象告警和最多 10 个技术按提取顺序连成 `leads_to`，播放器按[播放进度](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/apps/web/src/app/r/%5Bslug%5D/ReplayPlayer.tsx#L51-L61)展示 | 仅供理解报告演示过程。这里的箭头没有逐条事件证明，播放顺序也不能当作真实攻击时序 |

<a id="views"></a>
## 6　七种攻击展示各自回答什么

| 入口 | 数据范围与展示 | 可以回答的问题 | 容易发生的误读 |
|---|---|---|---|
| [告警 Attack Story](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/apps/web/src/components/alerts/AttackStory.tsx#L102-L151) | 单条告警带战术的技术，按战术分组去重，按固定顺序排 | 检测标注涉及哪些阶段 | 单条告警的多个标签被看成依次发生的多个动作 |
| [Case Incident Timeline](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/apps/web/src/components/cases/IncidentTimeline.tsx#L76-L158) | 案内成员及明确引用的源事件。前端按阶段分组，组内保持时序 | 哪些观测在什么时候出现 | 分组阅读顺序被看成全局时间顺序。源事件继承告警阶段也不等于独立命中 |
| [Case Attack Chain](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/apps/web/src/components/cases/CaseWorkspace.tsx#L1740-L1808) | 从案内最早告警出发，关联同租户窗口内的候选，按时间展示 | 本案之外还该查哪些告警 | 排在相邻位置的候选被当成互相导致的活动 |
| [Case Attack Path](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/apps/web/src/components/cases/CaseWorkspace.tsx#L1527-L1684) | Case 附近的对象及关系，按类型列前 8 个节点，展示前 12 条关系 | 案件关联了哪些对象和技术 | 把对象拓扑、回退图当成已经核实的传播路线 |
| [全局 Attack Graph](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/apps/web/src/components/graph/AttackGraphView.tsx#L228-L275) | Cytoscape 画布，支持邻域聚焦、风险边高亮和截断提示 | 哪些连接值得优先核查 | 把前端高亮当成已计算出入口至目标的路径 |
| [Campaigns](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/apps/web/src/components/campaigns/CampaignsView.tsx#L26-L175) | 按在线分组 ID 汇集告警、阶段、人员、主机与相关 Case | 多个案件是否含有同组活动，有哪些未结项 | 把共组当成同一攻击者归因，或认为案件已经合并 |
| [AI Attack Agents](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/apps/web/src/components/agentic/AgenticActorsView.tsx#L188-L372) | 主干新增的来源、行为信号、基础设施、相关告警与框架覆盖 | 哪些来源值得按自动化攻击假设补查 | 把节奏分类当成确认使用了某个模型或攻击框架 |

**先还原观测，再谈关联。** [Incident Timeline 后端](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/api/app/services/incident_timeline.py#L204-L298)从 `aisoc_cases.alert_ids` 取告警，再以 `source_event_ids` 定位 ClickHouse 事件，统一 UTC，按时刻交错排列。同刻源事件在前。湖未配置、查询失败、没有匹配分别表达。单告警引用数达到 200 时提示可能缺失，整次查询默认还限 500 条源事件。这里有两个保真问题。一个事件被多条告警引用时只归给首个认领者，[返回行](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/api/app/services/incident_timeline.py#L301-L334)也未把源事件 ID 一并保留。若要让分析师逐跳核查，应保留事件身份与全部归属，另报全局截断。

<a id="chain"></a>
## 7　同样叫攻击链，实际上有两套关联算法

### 7.1　进入系统时在线分组，随后能跨案阅读

[配置](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/fusion/app/core/config.py#L164-L172)默认开启。`incident_id` 记录事件关联，`chain_id` 另记跨阶段分组。后者由 [AttackChainGrouper](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/fusion/app/services/attack_chain_grouper.py#L383-L505)在融合时增量计算，Redis 按租户隔离，索引默认滚动保留一小时，计算窗口内只保留最后 50 个成员。这个窗口与后面读库展示的 30 天无关。

- **为什么加入。** [设计顺序](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/fusion/app/services/attack_chain_grouper.py#L283-L321)为会话、原始操作者优先，其次是文件哈希、域名，再次是主机、用户名、源 IP。找到首个符合条件的旧组即加入，未命中则新建。弱关联受[跨规则与已有强依据限制](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/fusion/app/services/attack_chain_grouper.py#L510-L544)，缺少规则标识时不能提供同等的跨规则保护。共享域名仍可能是公共服务。
- **哪些排序会改变。** 一条告警有多个已知战术时，[取顺序最高者](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/fusion/app/services/attack_chain_grouper.py#L119-L134)作为这个成员的单一阶段。`chain_position` 来自当时的阶段序号与融合到达时刻排序。它不保证是最终序号，亦不等同于真实活动发生顺序。[落库](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/fusion/app/services/alert_sink.py#L632-L710)包含事件、分组、位置、阶段以及富化内容。
- **强关联有接线疑点。** [RawAlert](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/fusion/app/models/alert.py#L50-L100)没有 `session_id` 和 `originating_human` 两个属性。[Fusion](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/fusion/app/services/fusion_engine.py#L307-L317)先拿这个对象做分组，[消费入口](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/fusion/app/workers/consumer.py#L1569-L1584)在处理结束后才把会话字段赋给 FusedAlert。因此在核查的这条主路上，不能把算法支持的两个强关联键视为已实际参与匹配。要验证它，应检查分组调用当时的输入，而非只看最终落库行。
- **跨案怎样展开。** [Campaigns 列表](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/api/app/services/campaigns.py#L121-L151)默认按近 30 天、同一 `chain_id` 至少 2 条告警聚合，展示最高成员等级、未结数和阶段。分组升级后的等级另有含义。列表中的快速跨阶段和疑似 AI 标记取窗口内任一成员命中。[详情](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/api/app/services/campaigns.py#L252-L297)按整个分组取数，事件时间缺失才回落到创建时间，最多取最早 500 条并标记截断。接口保留各阶段首见告警 ID。页面阶段标签显示名称和首见时间，告警表支持跳转，案件靠成员交集定位。摘要由[固定模板](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/api/app/services/campaigns.py#L224-L249)生成。详情和列表的时间范围可能不同。

### 7.2　点开 Case 时按需检索候选

[`GET /cases/{id}/attack-chain`](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/api/app/api/v1/endpoints/attack_chain.py#L53-L144)从案件已关联告警中选事件时间最早者为种子。默认前后各 24 小时，可选 1 小时到 30 天。种子在独立字段里，候选数不包括它。**一条候选可以在 Case 之外，也可以早于种子告警。** 最早的案内告警也未必对应入侵入口。

1. [实体化](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/api/app/services/attack_chain.py#L140-L155)把用户映为身份，主机与 IP 同归端点，资产归资源。
2. [广度优先搜索](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/api/app/services/attack_chain.py#L429-L477)从种子实体集合出发，沿“告警接触实体、实体又接触其他告警”扩展，最多 3 层。[PostgreSQL 查询](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/api/app/services/attack_chain.py#L555-L602)只限制同租户、时间和实体重合，每层最多 100 条。该处限量前未见稳定排序，密集窗口中的候选不保证全集。
3. [评分权重](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/api/app/services/attack_chain.py#L93-L111)与[计算](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/api/app/services/attack_chain.py#L258-L325)将三个因素相加。55% 来自层数的倒数，30% 来自时间接近度，15% 来自风险重合。时间接近度随绝对时间差相对窗口长度线性下降。风险重合取技术集合交并比与较低严重度等级除以 5 的均值。权重用于检索排序，代码没有把它校准成真实攻击概率。
4. [后端截取](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/api/app/services/attack_chain.py#L493-L515)按分数降序、同分按时间升序保留前 50 条。接口[尝试写入](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/api/app/api/v1/endpoints/attack_chain.py#L144-L189) `aisoc_attack_chains`，失败仍可返回，本次读取路径仍先重算。前端[改为时间顺序阅读](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/apps/web/src/lib/attackChainChronology.ts#L34-L78)，时间差相对种子，缺少种子时间时保留无方向的间隔。

**两项容易误导分析师的细节。** 第一，[界面提示](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/apps/web/src/components/cases/CaseWorkspace.tsx#L1870-L1877)提到平均分和链长，实际 `confidence` 等于最高单条候选分。第二，搜索能通过中间告警找到多跳候选，但返回的 `shared_entities` 只取该候选与种子的直接交集。[TOUCHES 图](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/api/app/services/attack_chain.py#L381-L404)又仅按该交集连边。

用一个抽象关系说明后者。告警甲和乙共享账号，乙和丙共享主机，甲和丙没有直接共同实体。从甲出发可以检索到丙，但丙与甲的交集为空，返回图可能没有把乙、主机、丙之间的桥接关系带回来。即使补齐这两跳，也只能证明共享对象。要主张活动传播，还须核对进程父子关系或明确的请求与接收记录，单凭同会话也不足以定方向。

<a id="path"></a>
## 8　Attack Path 和全局图为何都可能看起来像传播链

**Case 子图。** [图服务](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/api/app/services/graph_service.py#L221-L261)从 Case 节点沿包含告警、观察主机、涉及用户、包含指标、映射技术等有向关系展开，Neo4j/APOC 返回可达子图。服务默认最多 6 跳，Case [页面请求 4 跳](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/apps/web/src/components/cases/CaseWorkspace.tsx#L1536-L1542)。这些边说明对象的业务关系。技术映射和案件包含关系天然带方向，但都不能证明横向移动。

**降级图。** [接口](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/api/app/api/v1/endpoints/graph.py#L506-L560)在图服务不可用或没有节点时可以从关系库重建。此时 [每条告警连到案件全部技术](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/api/app/api/v1/endpoints/graph.py#L369-L411)，响应中缺少逐边依据与退化来源。若一案内各告警只命中不同技术，这种连接会把案件级标签扩大到所有成员。建议只展示案件级技术集合，并保留逐项归属未知。

**攻击路径 Agent。** 它复用图查询，统计节点类型，按[技术节点出现顺序](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/agents/attack_path_agent.py#L164-L183)去重战术，选最多 5 个重要对象查询默认 3 跳的可达范围。[最高分对象](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/agents/attack_path_agent.py#L74-L145)如为主机或用户且过阈值，才提出需审批的隔离或停用建议。代码没让 LLM 为任意两条活动创造传播边。另有两处应先验证的接口问题。

- [影响分计算](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/api/app/services/graph_service.py#L635-L642)按可达节点类型加权，除以 10 后上限 100。[工具](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/tools/graph.py#L103-L129)直接返回，[Agent](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/agents/attack_path_agent.py#L32-L37)按 0 至 1 的注释使用 0.7 阈值。单个可达告警的权重为 10，折算后已达 1.0。量纲疑似不一致，实际影响取决于走到这里的请求和结果。
- [图工具](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/tools/graph.py#L76-L100)区分不可用、404 与其他错误，[调用者](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/agents/attack_path_agent.py#L45-L56)在错误或节点为空时用相同的空图描述。业务界面应分开提示未配置、失败、查空和局部结果。

**全局图。** [关键路径着色](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/apps/web/src/components/graph/AttackGraphView.tsx#L228-L275)逐条看边，两个端点风险分都至少为 80，或任一端是 critical 告警，就高亮。这组边甚至可以互相断开。全局[ATT&CK 热力图兼容接口](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/api/app/api/v1/endpoints/graph.py#L910-L940)用有无告警将 `detections` 赋为 1 或 0，并按告警量相对峰值着色。告警活跃度、规则覆盖、可观察的数据源和实测检出能力应分别标注。

<a id="actor"></a>
## 9　正式版之后新增的 AI Attack Agents

这一模块研究外部攻击来源。前面的防守 Agent 属于调查执行者，二者只在关联告警、查证和后续狩猎环节相遇。

| 层次 | 主干如何处理 | 解释限制 |
|---|---|---|
| 来源分组与节奏 | [Tempo Tracker](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/fusion/app/services/agentic_tempo.py#L465-L480)优先结合连接指纹、客户端家族和目标主机归组，否则按地址，用事件发生时间分析节奏。[分类](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/fusion/app/services/agentic_tempo.py#L644-L654)要求有自适应行为信号且总分过线，单纯快速不会直接得到 `agentic` | 这是基于可见请求模式的启发式归类。共享出口、共同客户端、缺少日志都会影响解释 |
| 组内速度与并发 | [分组速度](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/fusion/app/services/attack_chain_grouper.py#L231-L241)要求至少三个不同已知阶段，且所有有阶段的成员均有事件时间，默认跨度不超过 15 分钟。另按[处理时间的活跃窗口](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/fusion/app/services/attack_chain_grouper.py#L468-L505)统计同来源并行分组数 | `machine_speed` 和 `agentic` 独立。阶段跨度只取最早和最晚，未要求攻击沿固定顺序推进。缺时间时也可能返回 false，应结合 `stage_seconds` 是否缺失解释 |
| 入侵后活动 | 对[同主机多步行为](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/fusion/app/services/agentic_behaviours.py#L186-L256)、外联端点变化、[已经观察至少 24 小时的来源首次访问某个模型服务商](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/fusion/app/services/agentic_behaviours.py#L394-L426)、身份权限变化等提供独立观测。[行为接口](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/api/app/services/agentic_actors.py#L285-L369)分组列出证据 | 个别行为可由正常作业造成，需回到原始记录核实。不同检测对象未必属于某个已识别攻击者 |
| 运营和情报 | [来源页面](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/apps/web/src/components/agentic/AgenticActorsView.tsx#L59-L109)可看关联告警、已知基础设施、匹配理由。按技术展示直接覆盖、仅父技术覆盖与缺口。[写入指标](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/api/app/services/agentic_actors.py#L398-L438)是独立操作 | 命中既有地址、识别出框架、确认操作者身份分属不同判断。框架覆盖表也不能代替某租户实际的数据源检查 |
| 后续狩猎 | [调度器](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/main.py#L139-L162)要求租户策略启用，[按情报游标](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/hunt/hypothesis_scheduler.py#L156-L219)把新增框架相关指标汇为一次狩猎。程序执行结构化计划并记预算，有线索时[进入核查和检测提案流程](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/app/hunt/hypothesis_scheduler.py#L352-L373) | 只有线索仍需核实。游标向前推进说明该批已处理到相应步骤，不能用它证明检出了攻击 |

[官方基准说明](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/apps/docs/docs/detections/agentic-attacks.md#L52-L72)针对带标签的合成行为，且[变更记录](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/CHANGELOG.md#L116-L131)明确提到模拟浏览活动一度被误报，后来修正了静态资源与节奏判定。可借鉴其用正常活动检验误归因的方法，不外推真实环境准确率。

<a id="socai2"></a>
## 10　对 socai2 的设计建议

依据本地 `codex/case-workspace-advice` 当前工作树，包含未提交修改。下列建议供评审，未改变 API、模型、数据库或部署。对照需求见[攻击链构建 P234–239](../../requirements/ai-soc2-requirements.md#p234)、[调查报告 P242–250](../../requirements/ai-soc2-requirements.md#p242)和[展示 P305–308](../../requirements/ai-soc2-requirements.md#p305)。

**应保留的现有能力。** [本机案件攻击链](../../integration/case-attack-chain.md)已区分活动、关系、原件和人工判断。[构建代码](../../../services/api/app/socai2/case_attack_chain.py#L338-L506)对同会话要求来源、身份域、账号、会话与有效期，输出无方向联系。父子进程在可核对的范围内才有方向。仅账号、地址相同且时间接近，允许同屏出现而不连线。[ATT&CK 映射](../../../services/api/app/socai2/case_attack_attck.py)区分检测标签和分诊意见。[复核](../../../services/api/app/socai2/case_attack_review.py#L155)与[版本读取](../../../services/api/app/socai2/case_attack_store.py#L251)保留报告原版。上游这几种展示中未找到同等的逐活动、逐关系、带证据版本复核流程。本地实现也有边界，关系类型目前集中在会话与进程，不足以声称覆盖任意跨主机传播。

### 10.1　最先值得做的两件事

**第一，把旧结论与新增材料对上。** 沿用告警、事件、在办调查的更新关系，只把会影响当前判断的变化列为重查候选。用户先看到旧判断、触发变化、受影响活动、仍缺依据，再决定是否复核。程序先查定向材料，模型只回答这份新依据支持、削弱还是无法改变原判断。保存时保留旧版本、来源、复核范围和前后差异。

- 同一材料重复到达，只保留一次复核理由。无关活动和报告原版保持不变。
- 新材料只带同组统计时，保留为待核线索。获取了能连接两端的独立记录后，才允许提出有向关系候选。
- 旧案已结束、人员已排除关系或人工采用了特定版本时，提示冲突和依据，不静默重开、改判或改变处置状态。

**第二，给同组活动一个跨案件只读入口。** 借鉴 Campaigns 的阶段首次出现、未结项、成员与案件互跳。让每条候选显示“为何相关、来自哪一案、有效时间、主要反证、还缺什么”。同一活动可从多案进入，成员关系仍由各案自己的版本决定。业务上保留人工升案，不让相似度或同组活动直接改变案件成员。

### 10.2　工作台如何摆放

| 分析师的问题 | 主视图 | 单项点开后应该看到 |
|---|---|---|
| 发生了什么 | 全局按实际时间排列的案内时间线，阶段作为可选分组 | 告警、原始事件、多条归属、时间来源、是否缺数 |
| 哪些活动存在联系 | 当前采用判断下的攻击链 | 两端活动、关系类型、方向、证据、冲突、复核版本。明确区分入口候选与已确认入口 |
| 还值得查什么 | 独立的关联候选列表 | 多跳中介、共同实体、本案内外范围、为何尚不能连线、可取得的补证 |
| 为什么刚才改变了判断 | 调查记录与处理记录，各自带回跳 | 触发变化、旧结论、实际查询、受影响项、新结论，以及人工采用或排除的理由 |
| 还有哪些对象可能涉及 | 对象关系与潜在影响范围 | 图来源、深度、截断范围，分别标注可达、观察到活动、证据确认受影响 |

此布局与[案件工作台规划中四类记录的区分](../../design/case-detail-functions-20261229.md#三时间线攻击链路调查记录与处理记录)相容。可以先复用现有证据定位和[复核优先问题](../../../services/api/app/socai2/case_attack_focus.py)，无需为画图引入新图数据库，也无需改变冻结的告警交接字段。

### 10.3　评审时用四个反例检验

| 条件 | 应有结果 |
|---|---|
| 两项活动共用账号和地址，会话不同，也没有独立连接证据 | 时间线两项，候选区可说明共同点，攻击链无连接。助手明确缺少何种依据 |
| 多跳候选要通过中间项才能找到，且中间项属于别案 | 展示每一跳的依据和案件归属。缺任一跳即停在候选，不能跳过中间项直接画传播箭头 |
| 只有案件整体的 ATT&CK 标签，图读取失败 | 说明案件级标签和失败状态，单项技术归属保持未知 |
| 后续出现新证据，影响人工已复核的关系 | 新建待复核项，标注受影响版本与依据。原报告和旧建议仍可回看，处置回执独立显示 |

## 核对范围

本次以 Git 提交、正式发布、后端入口、模型与工具调用、存储、前端组件相互核对。测试文件可作为后续验证入口，包括[分组](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/fusion/tests/test_attack_stories.py)、[重分诊](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/tests/test_story_retriage_live.py)、[会诊](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/agents/tests/test_triage_specialist_consult.py)、[候选链](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/api/tests/test_attack_chain.py)、[事件时间线](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/services/api/tests/test_incident_timeline.py)和[前端排序](https://github.com/beenuar/AiSOC/blob/e3333c5bba78f2ccf97c7d84f6e114d3a1b7beff/apps/web/src/lib/attackChainChronology.test.ts)。没有启动上游、执行这些测试、调用模型、连接业务库或核验线上页面。上文接线和口径问题为该快照的静态观察，未将其表述为已复现的线上故障。
