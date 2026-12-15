# 新告警进入已有案件：四条产品线的调查设计对照

**对 socai2 最有价值的借鉴是分别保存三件事：告警为什么归入此案，这一轮实际查了什么，谁采纳了哪一版判断。** Defender 的案件与调查会话、Sentinel 的假设与证据书签、SentinelOne 的 Incident 与 Notebook、Falcon 的 Case 与证据追加，各自解决这三个问题中的不同部分。回到本产品，每条新告警先有自己的分诊任务；事件诊断使用领取时可以配对的材料；Case 可连续办理，一次模型请求只取当前问题需要的内容。[本系统现行流程](alert-incident-case-flow-audit-20261203.md#L5)

## 同一场景的四种处理方式

假设一宗案昨天仍有待核问题，今天收到一条关联告警。分析员需要决定是否纳入、是否补查、旧结论是否仍适用。下表依据截至 2026-12-03 可查的官方操作文档、API 或产品演示，未登录厂商租户实测。

| 产品 | 新告警怎样进入调查 | 分析员怎样接着查，对本系统意味着什么 |
| --- | --- | --- |
| **Microsoft Defender XDR** | Defender 把相关告警和上下文关联到 Incident case，分析员可以移动误归的告警、合并确认相关的案件。已解决的 Incident case 不允许合并。微软另行说明旧版 Incident 体验在一定时间内把足够独特的告警建为新事件、足够相关的加入既有事件，具体算法未公开 | 案件保存告警、证据、任务、决定和活动记录。具备相应资格的租户还可在案内发起独立的 Agent 会话，回查该次活动及产物。我们应提供“为什么是这个接收案”和“哪一轮审过新成员”两个可回查入口。[新版案件关联与范围修订](https://learn.microsoft.com/en-us/defender-xdr/manage-incident-case-merging) · [旧版事件关联口径](https://learn.microsoft.com/en-us/defender-xdr/alerts-incidents-correlation) · [案内会话](https://learn.microsoft.com/en-us/defender-xdr/manage-incident-cases#work-with-agentic-sessions-in-an-incident-case) |
| **Microsoft Sentinel** | 定时分析规则可以按窗口和匹配条件分组。在 Azure 门户，规则可配置匹配晚到告警时重开已关闭事件；接入 Defender 门户后没有这一开关，分组配置在事件创建时作为初始指引，后续关联由 Defender 处理 | Hunts 让分析员围绕假设保存查询和发现，可用书签固定选中的结果行、原查询、时间窗和注记。Sentinel 的新建书签在 Azure 门户完成；Defender 门户可查看既有书签，Advanced hunting 有自己的能力边界。我们应让增员、人工重开和新 Run 分别留痕，并让补查结果回到原疑问。[规则分组与重开](https://learn.microsoft.com/en-us/azure/sentinel/scheduled-rules-overview) · [迁入 Defender 门户后的行为](https://learn.microsoft.com/en-us/azure/sentinel/move-to-defender) · [Hunts](https://learn.microsoft.com/en-us/azure/sentinel/hunts) · [书签与门户限制](https://learn.microsoft.com/en-us/azure/sentinel/bookmarks) |
| **SentinelOne Singularity / Purple AI** | 官方导览明确，Alerts 可由内置关联自动归入 Incident，也可手工归组；Incident 汇集相关告警、资产和工件。从告警进入 Storyline 可查到相关事件。公开导览没有给出每条迟到告警追加旧案或重开已关闭案件的判定条件 | 调查发现可存为命名 Notebook，默认私有、可在当前范围分享。Purple AI 的结论可为无法确定，并附证据、时间线和理由，再由分析员接手。我们应区分案内关系、原生行为链和人工确认的经验，保留待核及其原因。[官方产品导览](https://www.sentinelone.com/tour/) · [从告警下钻事件](https://www.sentinelone.com/blog/singularity-operations-center-unified-security-operations-for-rapid-triage/) · [证据不足与交接](https://www.sentinelone.com/blog/agents-in-the-soc-data-you-own-verdicts-you-can-inspect-limits-you-set/) |
| **CrowdStrike Falcon / Charlotte AI** | Falcon Case 提供显式操作，将指定告警或 LogScale 事件作为证据加入已有 Case，再读回结果。Case 可查负责人、状态和证据；更新案件属性时可带期望版本。这个合同未规定每次追加都会重新调查、重开案件或改写旧结论 | Charlotte AI Detection Triage 为第一方检测提供判定、置信度、建议和解释；是否升级、关闭或转派按团队规则及工作流处理。我们应保留告警分诊的独立判断、Case 的证据追加记录和最后采用操作，且三者可分别定位。[Case API](https://developer.crowdstrike.com/api-reference/collections/case-management/) · [已有案件的告警与事件证据、版本控制](https://developer.crowdstrike.com/falcon-mcp/modules/cases/) · [Charlotte AI 能力与适用对象](https://www.crowdstrike.com/en-us/platform/charlotte-ai/) |

用户提到的 Windows Defender 需分层理解。Microsoft Defender Antivirus 是 Windows 的防病毒组件；设备层调查见 Defender for Endpoint；跨来源的告警关联和案件协作参照 Defender XDR。原 Defender for Endpoint AIR 自 **2026-09-01** 起已退出独立调查体验和手动触发，其历史状态适合用来理解过去的设计。微软当前另有基于案件的 Agent 工作流，Perception 的调查代理文档标明有限公开预览，需相应访问资格。[Antivirus 产品定位](https://learn.microsoft.com/en-us/defender-endpoint/microsoft-defender-antivirus-windows) · [端点 AIR 变更](https://learn.microsoft.com/en-us/defender-endpoint/automated-investigations) · [调查代理及预览范围](https://learn.microsoft.com/en-us/security/agentic-security/attack-investigation-agent)

## 对我们四个设计问题的回答

**1. 新告警能否像一条新消息加入旧案？** 用户体验上可以这样做，但需要记录四个可独立发生的动作：成员纳入、材料进入某次 Run、原问题重审、当前结论更新。Defender 的人工范围修订和 Falcon 的证据追加都提供了可查的归属动作。对本产品，沿已关联事件找到当前接收 Case，排除人工排除或已经纳入的成员，保留原 Run 的范围。按现行规格，Case 用关联事件当前材料的业务变化、可用性及有效人工反馈决定是否受理下一轮，已关闭及超期案件另按原有规则处理。建议受理后优先复查受新证据影响的旧问题，并检查新增告警是否提出新问题。影响范围无法判定时，在当轮案件范围内重新评估。[本地调度规格](../schedule-streaming-investigation-updates/specs/investigation-update-scheduling/spec.md#L150) · [Falcon Case 证据操作](https://developer.crowdstrike.com/falcon-mcp/modules/cases/) · [Defender 移动告警](https://learn.microsoft.com/en-us/defender-xdr/move-alert-to-another-incident-case)

**2. 退出后恢复什么？** 建议优先显示原问题、上轮结论及其适用成员、决定性反证、实际查询、人工修订和新增告警。案件保存这些事实和引用，各轮模型可独立组包。Sentinel Hunts 的书签保留“为什么查、在哪个时段查到哪行”；SentinelOne Notebook 让分析员主动选择分享范围。相应地，跨案知识需要来源、适用范围、版本与撤回；某条案内意见被采用，本身不足以将其发布为项目事实。厂商是否把完整历史送入每一次推理、如何压缩和分配 token，引用的文档没有披露。[Sentinel 证据书签](https://learn.microsoft.com/en-us/azure/sentinel/bookmarks) · [SentinelOne Notebook](https://www.sentinelone.com/tour/) · [本系统跨轮缺口](case-session-context-audit-20261203.md#L17)

**3. 每次模型调用出错以后怎么办？** 对照里有两类不同的“没做完”。微软预览调查代理有完成但存在失败的会话状态，可以回看详情和已经形成的产物。SentinelOne 的“无法确定”则是证据不足的业务结论，交分析员复核。应用到本系统的告警分诊（A）、事件诊断（I）、Case 初查（C3）、深查和汇总（C6），要分别显示执行是否确定、哪些分析片段已签收、原问题是否解决、动作是否实际执行。对派发未知、局部解析、补答次数的规则，以本系统实际回执和校验为准；厂商公开的会话状态本身没有规定这些协议细节。[微软调查会话状态](https://learn.microsoft.com/en-us/security/agentic-security/agentic-security-sessions#understand-session-statuses) · [Purple AI 的结论与响应条件](https://www.sentinelone.com/blog/agents-in-the-soc-data-you-own-verdicts-you-can-inspect-limits-you-set/) · [本系统八种调用的兜底](model-failure-fallback-audit-20261203.md#L20)

**4. 先接哪种工具，如何判断值得接？** 选一个分析员确实要回答、后台也有原生记录的问题。Defender for Endpoint 支持从文件调查它在组织中被哪些设备观察到；CrowdStrike 的演示从可能涉及的收件人进一步核查实际执行活动。对我们，第一项候选就是“同一个 SHA-256 在哪些案内设备被观察到”，只交付限定时窗、设备和原始事件引用。是否执行、是否造成影响，要用相应进程或行为记录另证。验收是分析员能否回答原问题并点回证据，平台有搜索接口只证明有一个数据入口。[Defender 文件调查](https://learn.microsoft.com/en-us/defender-endpoint/investigate-files) · [Falcon 调查演示](https://www.crowdstrike.com/en-us/resources/tech-hub/endpoint-security/falcon-insight-xdr-walkthrough/) · [案内工具候选设计](investigation-tools-audit-20261203.md#L40)

## 用本地交接校验产品取舍

在两名事件成员、仅一名原属 Case 的合成场景中，分别核查材料冻结、C3 实际请求可见的事件来源，以及自动跟进能否抵达分配入口。

| 同一事件的 I 产物 | Case 和 C3 实际看到什么 | 自动跟进到达分配入口 |
| --- | --- | --- |
| 有核心，基本诊断签收 8 个单元 | 材料冻结成功，C3 有 6 个来自 I 冻结单元的来源；跨成员发现正文可见 | 1 次 |
| 在基本诊断上单加业务判定或等级意见，各签收 9 个单元；两者齐全签收 10 个、I 完整交付 | 三组均整份冻结失败。C3 仍能组包，但 I 材料来源为 0，跨成员发现也未进入最终消息 | 三组均为 0 次 |
| 仅有摘要和跨成员发现，签收 2 个单元，尚无诊断核心 | C3 可见 2 个来源。发现保留两名成员原始范围，本案原有成员仍为一名 | 1 次 |
| 在上述局部结果中加入合法业务判定，签收 3 个单元 | 冻结失败，C3 仍能组包，I 材料来源为 0 | 0 次 |
| 已本地终结且有合法回执，签收 0 个业务单元 | 冻结对象记录本次没有可用分析，C3 有 0 个 I 材料来源 | 1 次 |

**最后一行符合已有业务规格。** 当前输入的 I 已本地终结、受理依据可信时，Case 可以携带明确缺口，继续分析自己的原始成员材料。纳入事件成员、提供可引用业务单元、给出可采用结论有不同条件。首修应让合法扩展字段保住已签收的独立内容，同时保持零单元如实为空。若增加“必须有结论或至少一条业务单元才准跟进”的条件，反而会改变已确认的运行语义。[新成员分配规格](../schedule-streaming-investigation-updates/specs/investigation-update-scheduling/spec.md#L160) · [零单元续查规格](../schedule-streaming-investigation-updates/specs/investigation-update-scheduling/spec.md#L164) · [I 到 Case 的转换](../../../services/api/app/socai2/case_incident_material.py#L120) · [跟进筛选](../../../services/api/app/socai2/case_update_scanner.py#L41)

七组均运行了真实的 I 单元接收与原件校验、Case 输入捕获、C3 最终消息构造，以及跟进函数。表中来源数只计最终来源映射的事件材料单元，独立核验了跨成员发现是否出现在模型可见正文。数据库行、事务及最终分配写入使用内存替身。本次没有执行线上 SQL、模型调用或厂商操作，也没有验证实际成员落库或下一轮任务登记。[签收与原件校验](../../../services/api/app/socai2/ai_delivery_store.py#L137) · [Case 输入捕获](../../../services/api/app/socai2/baseline_context.py#L257) · [C3 最终消息组装](../../../services/api/app/socai2/case_model_boundary.py#L142)
