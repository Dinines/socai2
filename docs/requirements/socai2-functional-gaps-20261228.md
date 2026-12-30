# AI SOC2 功能差距核对

2026-12-28 · 产品范围 · 源码与交接记录审查

从现有告警出发，平台能分诊、组织事件、人工升案、继续调查和复核，也能把建议送去审批。**最大的业务缺口在调查结果如何转为可核查的攻击路径，以及获批方案如何执行、回到案件并计入运营统计。** 另有几条数据通路分离，平台已经掌握的检测结果、漏洞和边界设备信息，调查不一定能用上。

> **12 月 29 日本机进展**　下表保留 12 月 28 日核对时的判断。后续在独立分支完成了[活动还原和单项人工复核](../integration/case-attack-chain.md)及[三层独立建议](../integration/response-advice.md)。P239 的确认、修正与补充已能在原项上操作。P236–238、P306 和 P308 仍受证据范围限制，未证明完整攻击入口和传播路径。[本机测试](../operations/evidence/case-attack-chain-20261228-01/README.md)不代表 21 已上线，也未启用响应执行。

## 核对口径

- 以 [AI SOC2.docx](AI%20SOC2.docx) V1.1 和[原文段落](ai-soc2-requirements.md)为准。两份文件的 SHA-256 均与[提取记录](markdown-source.json)相符。按原文 §3.3 的 6 个模块、35 个子组、164 条功能细项分组核对。P 号是原文段落号。沿用[旧矩阵](socai2-requirements-matrix-20261022.md)的编号，不沿用当时的完成状态。
- 核对 socai2 当前工作树 `codex/investigation-v2`（`4c2b0e1c5`，含本地修改）与本机 `main`（`815c0c33f`）。同时查 SpiritHub 本机保存的 `origin/main`（`b4694e7f`，引用 socai2 `b7bf0004d`）。此后 socai2 主线补入 BDW。分别检查平台、调查服务和探针，未假定它们已在同一站点同步部署。
- **缺失**指现行产品入口没有找到对应功能，或源码明确限制。**部分**指能完成部分操作，所缺环节写在同一行。**待证**指存在相关实现，尚不能从源码认定覆盖或效果。三者可出现在同一子组的不同条款中。没有按条数计算完成率。
- 本次未连站点、数据库、模型或设备。已有部署和试验记录只说明对应版本及范围。旧通用 API、单独可运行的服务、内部 4177 和演示原型分别看待。未把全产品差距自动转为 [socai2 服务端任务](README.md)。
- 表中的相对链接指向 socai2。跨仓库路径以 SpiritHub 为根，`B/` 代表 `backend/src/spirithub/`，`W/` 代表 `web/src/features/`。行号以所核快照为准。

## 1　日志采集与管理

| 需求 | 已有能力 | 仍缺什么或需要核实 | 直接依据 |
|---|---|---|---|
| [P139–143](ai-soc2-requirements.md#p139) 多源接入 | Syslog UDP/TCP、天擎和天眼等内置解析、资产接入及重要度、扫描发现、BDW 客户端与服务端 | **缺失** P140 指定的天擎 EDR REST 接入未找到，当前天擎入口为 Syslog。**部分** P141–143 组织上下文、不同日志源的启停和连接测试、边界告警统一接入尚不完整。防火墙具体型号解析覆盖待证 | SpiritHub `docs/解析模板运行手册.md` 第 5–21 行、`B/api/routes/parser_templates.py`、`B/scans/connectors/base.py`、[BDW 交付边界](../../BDW/README.md#L35) |
| [P145–149](ai-soc2-requirements.md#p145) 解析与标准化 | 内置模板、试解析、标准事件、原件关联和异常处理 | **缺失** P147 分析人员对未知格式自行配置解析模板。现行目录仅提供内置模板和试解析。**待证** 各来源的缺字段提示及原始记录完整追溯 | SpiritHub `docs/解析模板运行手册.md` 第 5 行、`B/api/routes/parser_templates.py` 第 49–150 行 |
| [P151–153](ai-soc2-requirements.md#p151) 数据质量与补充 | 有事件身份校验、被动资产识别、接入统计 | **待证** 对每类重复、缺失、异常、格式错误的识别与提示，能否从同一条记录看清采集时间、来源及解析状态。没有证据将整组判作缺失 | `B/db/repository.py`、`B/assets/passive_discovery.py`、`B/api/routes/parser_templates.py` |
| [P155–158](ai-soc2-requirements.md#p155) 日志检索 | 标准事件接口可按账号、文件、进程等字段过滤，日志湖和调查另有查询 | **缺失** P158 未见按日志检索条件导出结果。**部分** 湖页面主要按主机或 IP 查询，各入口的检索维度和关联上下文不一致。告警、事件、案件列表导出已有 | `B/contracts/ocsf_query.py`、`B/api/routes/standard_events.py`、`B/api/routes/socai2.py` 第 58–60 行、`W/log-lake/LakePage.tsx` |

## 2　智能检测与去噪

| 需求 | 已有能力 | 仍缺什么或需要核实 | 直接依据 |
|---|---|---|---|
| [P166–169](ai-soc2-requirements.md#p166) 多源告警 | 已有外部告警从标准事件入湖、筛选、归入事件和列表查询。平台另有规则检测 | **部分** P167 从普通日志产生的规则告警可见写入平台旧告警表，未找到全部回送新告警入口的路径。P169 当前主列表缺按来源、资产、事件类型独立筛选 | `B/db/repository.py` 第 145–178、232–238 行、`B/soc/ingestion.py` 第 130 行、[湖筛选](../../services/fusion/app/services/lake_alert_selection.py#L214)、[查询合同](../../services/api/app/socai2/list_query_contracts.py#L35) |
| [P171–174](ai-soc2-requirements.md#p171) 平台检测 | 资产和漏洞扫描已有任务、范围、策略、周期及处置。已有规则窗口计数与实体风险累计。BDW 有外联告警、服务及计划任务调查 | **部分** P174 缺 BDW 告警进入统一工作台、关联事件和调查的接线。**待证** 设备持久化异常分析的覆盖，以及 P173 当前流程能否组合分析多个低风险行为。通用风险累计器未在所查湖投递入口装配 | `B/api/routes/scans.py`、`B/detections/rules.py` 第 228–252 行、[湖投递装配](../../services/fusion/app/workers/lake_alert_delivery.py#L88)、[BDW 交接](../../BDW/docs/socai-handoff.md#L3) |
| [P176–180](ai-soc2-requirements.md#p176) 去重与聚合 | 有来源身份去重、时间窗口、归入事件、保留原告警和查成员 | **部分** P176–179 现行关联按首个可用实体和首个战术生成键。窗口可配置，未见按业务选择匹配字段和归并规则。不同来源编号的相似告警分组能力受限 | [指纹与关联键](../../services/fusion/app/models/alert.py#L124)、[运行装配](../../services/fusion/app/workers/lake_alert_delivery.py#L71) |
| [P182–186](ai-soc2-requirements.md#p182) AI 研判 | 有判定、置信度、依据、建议、ATT&CK 映射和人工反馈 | **部分** P183 告警对象索引未完整覆盖文件、进程和哈希。通用投影能接收哈希，湖接收映射更窄，后续案件可再提取部分实体。**待证** P182 安全微调及其效果 | [接收映射](../../services/fusion/app/services/lake_alert_receiver.py#L64)、[对象索引](../../services/fusion/app/services/socai2_projection.py#L119)、[研判输出](../../services/api/app/socai2/alert_output_adapter.py#L16)、[案件实体](../../services/api/app/socai2/investigation_report_entities.py#L19) |
| [P188–191](ai-soc2-requirements.md#p188) 评分与优先级 | 有来源等级、Fusion 置信度、AI 置信度、等级与优先级、事件及调查入口 | **部分** P188–190 未见把可信度、资产重要性、漏洞、情报、行为异常统一用于当前告警风险评分，同时展示主要影响因素并据此排序。现有列表按时间或等级排。P191 可走人工升级，原文未指定自动阈值 | [列表排序](../../services/api/app/socai2/list_query_contracts.py#L12)、[Fusion 评分](../../services/fusion/app/services/fusion_engine.py#L194)、[等级映射](../../services/api/migrations/136_socai2_subject_risk_ingress.sql#L85)、`W/socai2-alerts/AlertWorkbenchList.tsx` |

## 3　调查与攻击链

| 需求 | 已有能力 | 仍缺什么或需要核实 | 直接依据 |
|---|---|---|---|
| [P201–204](ai-soc2-requirements.md#p201) 触发与范围 | 从告警或事件建案、人工给出初始问题、建案后首查、在办案件随新材料续查 | **部分** P204 分析员不能在现行发起入口统一指定资产、账号和时间窗，并让取证遵守。P201 进程、文件、连接可随告警进入，未见以单独线索直接建案。P202 写的是自动或手动，现行人工升案已覆盖一种方式，高风险自动新建调查未见接通 | [建案选择](../../services/api/app/socai2/case_contracts.py#L47)、[提交合同](../../services/api/investigation_http/analysis_submission_contracts.py#L10)、[执行时间窗](../../services/api/app/socai2/case_execution_input.py#L49)、[在办续查](../../services/api/app/socai2/case_update_scanner.py#L113) |
| [P206–208](ai-soc2-requirements.md#p206) 任务规划与协同 | 有问题拆分、按需选工具、分组分析、跨轮记忆、人工委托、执行状态和异常留存 | **待证** 目标变化后能否在真实复杂案件中完整拆解、跨组综合和交付。不能因缺少某类专项工具就判定没有调查编排 | [分析与补查](../../services/api/app/socai2/baseline_analysis_contract.py#L85)、[工具目录](../../services/api/app/socai2/baseline_tool_catalog.py#L8)、[分组执行](../../services/api/app/socai2/case_group_execution.py) |
| [P210–214](ai-soc2-requirements.md#p210) 上下文采集 | 具备前后时间窗、进程活动、网络连接、认证活动、主机详情、资产、历史告警和情报查询 | **部分** P212 当前调查工具未见按涉事资产直接取回相关漏洞及位置并关联证据。平台已有扫描结果，调查取到资产标签或通用漏洞知识仍无法说明该资产命中该漏洞 | [背景来源及资产字段](../../services/api/app/socai2/baseline_enrichment_sources.py#L112)、[工具清单](../../services/api/app/socai2/baseline_evidence_tools.py)、`B/api/routes/scans.py` |
| [P216–219](ai-soc2-requirements.md#p216) RAG | 历史参考、流程知识、全文与向量检索、按题选材、来源和相关度记录均有实现 | **部分／待证** 平台知识检索与案件检索各有来源。尚不能确认 ATT&CK、CVE、情报、历史处置和预案在案件侧按需可取，且分析员能从结论直接查来源、版本及关联度。内部查阅已有部分展示 | [知识交接](../investigation/case-knowledge-handoff.md#L7)、[全文类型](../../services/api/app/socai2/knowledge-fulltext-v1.json#L1)、`B/knowledge/contracts.py`、`B/knowledge/identifiers.py` |
| [P221–227](ai-soc2-requirements.md#p221) 分布式分析 | 有 IOC 情报匹配、进程父子字段、网络和认证记录、相关告警、影响范围及后续核查建议 | **部分／待证** 对账号权限使用、跨主机横向访问、驻留、外传和受影响同类对象，尚缺这些证据如何连续验证并还原传播路径的完整证明。分析正文可以提出假设 | [进程与端点](../../services/api/app/socai2/baseline_graph_projection.py#L120)、[情报匹配](../../services/api/app/socai2/baseline_enrichment_sources.py#L144)、[影响范围](../../services/api/app/socai2/baseline_delivery_contract.py#L40) |
| [P229–232](ai-soc2-requirements.md#p229) 证据校验与冲突 | 有逐项引用、正反依据、未决标记、人工复核 | **部分** P229–230 缺跨记录攻击步骤之间的时序与逻辑关系校验，以及据此区分已证实路径和待证路径。共享实体与时间先后只能支持提出线索 | [证据分层](../../services/api/app/socai2/baseline_analysis_contract.py#L32)、[方向复核](../../services/api/app/socai2/investigation_direction_review.py)、[图的限制](../../services/api/app/socai2/baseline_graph_projection.py#L19) |
| [P234–239](ai-soc2-requirements.md#p234) 攻击链构建 | 有案件时间线、实体关系、跨告警探索、告警级 ATT&CK 映射 | **缺失** P239 未见对攻击链节点逐个确认、修正、补充。**部分** P236–238 缺将入口、关键节点、阶段和扩散路径绑定到可核验的案件证据。关系图明确不推断传播路径 | [故事时间](../../services/api/app/socai2/case_story_contracts.py#L61)、[告警映射](../../services/api/app/socai2/alert_attck.py#L17)、[探索保存](../../services/api/app/socai2/exploration_state_contracts.py#L37)、`W/soc-cases/CaseGraph.tsx` |
| [P242–250](ai-soc2-requirements.md#p242) 综合调查报告 | 有整案结论、影响范围、实体、证据来源、建议、阶段稿、历史和人工复核 | **部分** P245–247 未见报告稳定汇集攻击活动时间线、可能入口与传播路径、逐阶段 ATT&CK 映射，并支持从这些结论回到依据。页面分散展示和模型偶尔写到均不足以证明报告完整 | [交付结构](../../services/api/app/socai2/baseline_delivery_contract.py#L58)、[阶段稿](../../services/api/app/socai2/investigation_stage_report.py#L95)、[报告证据](../../services/api/app/socai2/investigation_report_evidence.py) |

## 4　处置方案与响应管理

| 需求 | 已有能力 | 仍缺什么或需要核实 | 直接依据 |
|---|---|---|---|
| [P256–258](ai-soc2-requirements.md#p256) 智能方案 | 案件建议含动作类别、对象、理由、引用和限制。可将选定建议导入响应方案 | **部分** 导入时每条建议转成一个人工核实任务，未按实际处置对象生成多步动作、执行参数、先后顺序、具体业务影响及风险，未将证据、知识、预案一起展示为方案依据 | [调查建议结构](../../services/api/app/socai2/baseline_delivery_contract.py#L49)、`B/responses/soc_source.py` 第 47–63 行 |
| [P260–262](ai-soc2-requirements.md#p260) 方案修订与审核 | 有编辑、排序、存版、按版查看、提交审批、风险提示和人工确认 | **缺失** P261 未见两版方案的差异比较。**待证** P262 证据不足、对象不明确或影响范围大时的强制复核，需要随真实执行路径核验 | `W/responses/ResponsePlanEditor.tsx`、`W/responses/ResponseDetailPage.tsx` 第 101、211–230 行、`B/responses/safety.py` |
| [P265–272](ai-soc2-requirements.md#p265) 产品联动 | 有动作类型、人工任务、扫描发现处置及独立的旧执行器 | **部分** P265–270 案件主流程未见联动终端、进程、文件、网络策略和账号的真实调用及结果核实。P271–272 调查委托已有，未见从同一响应方案统一派发修复、排查、取证任务并通知、追踪。按 P264 依厂商接口逐步支持 | `B/domain/responses.py` 第 44–64 行、`B/responses/executors.py` 第 35–69 行、[旧执行服务](../../services/actions/)、[交付清单](../../deploy/offline/package_images.py#L49) |
| [P274–276](ai-soc2-requirements.md#p274) 分级响应 | 人工决策和登记已存在，通用平台还可模拟 | **缺失** P274–275 对满足条件的低风险操作自动执行、审核后按参数一键执行。案件来源的修订仅允许人工模式。真实结果回写案件的接口明确返回 HTTP 501，影响 P106、P385 的追溯 | `B/db/response_repository.py` 第 612–615 行、`B/api/routes/soc_responses.py` 第 109–127 行 |
| [P278–280](ai-soc2-requirements.md#p278) 响应编排 | 单案修订、失败暂停及重试，旧通用服务另有预案管理 | **部分** 现行案件侧缺可复用预案的创建、启停、版本管理和按事件类型、风险等级与条件触发。缺少贯穿真实执行的暂停、终止、重试及人工接管 | `B/domain/responses.py` 第 11–40、133–140 行、[旧预案接口](../../services/agents/app/api/playbooks.py#L114)、[当前打包](../../deploy/offline/package_images.py#L49) |

## 5　态势、工作台与运营分析

| 需求 | 已有能力 | 仍缺什么或需要核实 | 直接依据 |
|---|---|---|---|
| [P286–290](ai-soc2-requirements.md#p286) 安全态势 | 有大屏、告警计数和趋势、战术分布、高风险资产与扫描摘要 | **部分** 大屏缺总体风险等级、重点漏洞明细、威胁来源与目标分布、重大事件及处置进度联看。当前总览读取平台 `soc_alerts`，还需核对与新告警主列表的统计范围。数据源排行不能代替威胁来源分布 | `B/soc/overview.py` 第 82–134 行、`W/overview/OverviewPage.tsx` 第 54–95 行 |
| [P292–297](ai-soc2-requirements.md#p292) 告警工作台 | 统一列表、批量判定与分派、状态修改、AI 研判、关联事件、上下文和调查跳转已有 | **部分** P293、P295 主要缺来源、资产、类型筛选和综合风险排序，见第 2 节。查看某条告警上的字段无法替代按该字段筛全量列表 | `W/socai2-alerts/alertListApi.ts`、`W/socai2-alerts/AlertWorkbenchList.tsx` 第 77、471、519 行、[管理入口](../../services/api/investigation_http/external_routes/subject_management.py#L49) |
| [P299–303](ai-soc2-requirements.md#p299) 事件调查工作台 | 有责任人、状态、关联成员、调查步骤、工具结果、补充信息、人工复核。案件和人工任务有截止时间 | **部分** P299 事件本身未见独立处理时限。P300 涉事资产的具体漏洞联查不足。P303 可增减成员和提问，资产、账号、时间范围的显式控制仍有缺口 | [事件字段](../../services/api/app/socai2/page_contracts.py#L72)、[案件时限](../../services/api/app/socai2/case_contracts.py#L160)、`W/soc-cases/CaseDossierPane.tsx` 第 369 行 |
| [P305–308](ai-soc2-requirements.md#p305) 攻击链可视化 | 有实体图、活动时间线、标签和节点提问。分析结果能区分观察、推断、未决 | **部分** P306、P308 还缺把攻击阶段、已确认、推测和证据不足的状态放在同一条攻击路径的相应节点上。旧路径页也明确提示时间先后不能证明攻击因果 | `W/soc-cases/case-graph-model.ts` 第 171 行、`W/soc-cases/GraphNodeQuestion.tsx`、`W/security-events/AttackPathWorkspace.tsx` 第 65、77 行、[当前图投影](../../services/api/app/socai2/baseline_graph_projection.py#L52) |
| [P310–312](ai-soc2-requirements.md#p310) 响应面板 | 有案件建议入口、方案列表和详情、提交、审批、执行历史、人工结果、重试 | **部分** 缺真实产品回执及回案，失败动作与暂停方案分层记录。主导航隐藏了独立响应入口，但路由与案件入口存在 | SpiritHub `web/src/app/navigation.ts` 第 146 行、`web/src/app/router.tsx` 第 114–128 行、`W/soc-cases/CaseResponseProposal.tsx`、`W/responses/ResponseCommandPanel.tsx` |
| [P314–320](ai-soc2-requirements.md#p314) 报告与运营分析 | 有调查结果、阶段稿、引用回查、巡检简报、扫描报告、列表导出、事件归并数量及压缩率、研判分布和人工执行耗时 | **部分** 缺完整响应处置报告、全平台日报周报及阶段分析、模板配置与审核导出。已有统计尚未汇入同口径运营报表。发现至处置各段时长、MTTD、MTTR、任务成功率和自动化响应使用情况未见完整覆盖。总览耗时只计已完成人工执行 | [归并统计](../../services/api/app/socai2/grouping_contracts.py#L35)、`B/soc/overview.py` 第 118–126 行、`B/assistant/patrol_schedules.py`、`B/scans/pdf_report.py`、[旧统计实现](../../services/api/app/services/executive_digest.py#L222) |
| [P322–328](ai-soc2-requirements.md#p322) 运营助手 | 已有高危告警、事件、资产及按账号查标准事件、调查依据、知识问答、方案查询与提交、定时巡检 | **部分** P325 失败和超时查询不完整。助手将 `failed` 当方案状态传入，实际动作失败后方案为 `paused`，未见超时筛选。P327 处置与综合运营报告能力仍不完整。P328 真实处置前的权限与人工确认需随执行联验 | `B/assistant/detection_queries.py` 第 1283 行、`B/assistant/soc_queries.py` 第 250–255、2528–2542 行、`B/api/routes/responses.py` 第 79 行、`B/domain/responses.py` 第 133–134 行 |

## 6　系统管理

| 需求 | 已有能力 | 仍缺什么或需要核实 | 直接依据 |
|---|---|---|---|
| [P334–336](ai-soc2-requirements.md#p334) 用户与权限 | 有用户、角色、权限、账号状态和登录安全策略 | **缺失** P334 当前平台管理入口未见用户组管理。旧通用 API 另有 SCIM 组功能。这里只记录产品差距，不列为业务前置条件 | `B/api/routes/admin.py` 第 66–380 行、[旧 SCIM](../../services/api/app/api/v1/endpoints/scim.py#L859) |
| [P338–342](ai-soc2-requirements.md#p338) 数据源与接口 | 有资产连接器、日志接入统计、调查工具配置和部分超时重试控制 | **部分** 日志源与外部产品连接的启停、测试、最近同步和中断提示不齐。按接口管理频率、超时、重试和查询审计覆盖待核 | `B/api/routes/discovery_connectors.py`、`B/api/routes/parser_templates.py`、`B/api/routes/standard_events.py`、[工具装配](../../services/api/app/socai2/baseline_tool_catalog.py#L8) |
| [P344–346](ai-soc2-requirements.md#p344) AI 模型管理 | 有调用记录、单轮用量、版本标记、历史回放、助手对比工具和人工反馈 | **缺失** P345–346 未见由人工复核结果评价研判准确性和报告可用性、管理提示模板版本并比较效果的产品流程。**部分** P344 缺跨场景汇总调用量、时延及失败情况 | `W/investigations/RunViews.tsx`、`B/assistant/self_improvement.py` 第 75 行、[事件综合版本](../../services/api/app/socai2/incident_synthesis_v5.py#L73)、[旧评测服务](../../services/api/app/api/v1/endpoints/evaluations.py#L308) |
| [P348–352](ai-soc2-requirements.md#p348) 知识与智能体 | 有知识导入、审核、发布、撤回、权限控制、工具目录、调用预算、过程和结果记录 | **部分／待证** 配置与任务限制已有实现，需核对不同场景下实际可调用工具和资料范围。单次调查由分析员明确限定范围的差距见 P204。不能把资料已入库等同于案件已使用 | `B/api/routes/knowledge.py`、`B/api/routes/knowledge_updates.py`、[执行预算](../../services/api/app/socai2/baseline_contracts.py#L67)、[知识消费](../investigation/case-knowledge-handoff.md#L7) |
| [P354–357](ai-soc2-requirements.md#p354) 系统运维 | 有健康检查、监控指标、配置、日志和任务查阅 | **部分** 未见覆盖平台、接口、任务、存储、模型的统一容量和资源展示，以及针对任务失败、接口异常和数据中断的完整运行告警。站外监控需另核 | `B/api/main.py` 第 583、621 行、`B/observability.py`、[内部查阅](../../deploy/investigation-test/README.md) |
| [P359–364](ai-soc2-requirements.md#p359) 安全审计 | 有登录、部分办理、模型与工具调用、方案审批和人工执行记录。审计支持按用户、时间、动作和对象查询 | **部分** P359 现行调查代理的成功查询与列表导出未见全部记入业务审计。P361–364 真实动作、参数、操作者、执行结果与案件仍未贯通。访问日志或单轮记录只能覆盖其中一段 | `B/api/routes/audit.py` 第 44–62 行、`B/api/routes/socai2.py` 第 170–180、320–329 行、`B/soc/bridge.py` 第 67–71、408–413 行 |

## 其他章节需要单独说明的事项

- [P81–82](ai-soc2-requirements.md#p81) 要求根据运行数据持续优化规则、归并、知识和提示。已有人工反馈及[历史参考](../investigation/historical-alert-knowledge-handoff.md)，仍缺从复核发现的问题追踪到具体调整、再对比调整效果的完整证据。原文没有要求平台自动修改规则。
- [P123–125](ai-soc2-requirements.md#p123) 属于技术路线核对。原文指定 Elasticsearch、Flink 等，现行主流程可见 OpenSearch、ClickHouse、Python 处理服务与 Kafka 兼容消息链。需单列技术选型差异，不能据此判日志检索或流处理整体缺失。可对照 SpiritHub `README.md` 第 66–81 行。
- [P369–375](ai-soc2-requirements.md#p369) 明确写了领域监督微调与长短样本训练。模型接入、提示词和知识检索已有实现，未找到能确认当前所用模型完成这项训练的材料，保留为待证。[P377–392](ai-soc2-requirements.md#p377) 涉及知识检索、多智能体与证据链，关键缺口见第 3、4 节。
- [P394–398](ai-soc2-requirements.md#p394) 的边界探针已有外联名单、文件路径与摘要检测、进程等取证和关键目录基线能力，见 [客户端清单](../../BDW/docs/agent-functions.md#L170) 和[服务端清单](../../BDW/docs/server-functions.md#L104)。指定厂商版本的适配、现场开关与 SOCAI 联查要分别核对。
- [P404–408](ai-soc2-requirements.md#p404) 的阶段安排与全部产品功能范围不同。若以近期试点为目标，优先保证指定来源进入统一队列、上下文可查、报告证据可复核、处置建议可交接。[P412](ai-soc2-requirements.md#p412) 是效果目标，需独立真值、基线和同口径样本。此次审查不判断准确率、提效倍数或 MTTR 改善是否达标。

## 建议先用三条业务流程验收

1. **新告警能被发现。** 从平台规则命中或边界设备告警开始，在新工作台按来源、资产、类型找回，看到归并前成员、综合评分依据和所属事件。分别记录普通外部告警与平台新生成告警的去向。
2. **调查结论可以复核。** 从事件人工升案，指定资产、账号、时间窗，查回该资产的漏洞与活动。对有依据的步骤标明入口、阶段和传播关系，对缺证步骤保留不确定性。人工修订一个节点后，在图和报告中都能查到修订与证据。
3. **处置结果可以追踪。** 把一条调查建议转为有对象、参数、影响和次序的方案，修改并比较版本，审核后按已接入的方式执行。回到原案件查看结果、失败原因与依据，并在处置报告和分段时长统计中找到同一任务。真实设备动作另按实际接口及已授权目标验收。
