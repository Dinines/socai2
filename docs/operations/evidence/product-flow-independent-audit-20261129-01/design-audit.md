# 告警、事件、案件管理与调查设计独立审计

2026-11-29，北京时间。审计从分析员要做的决定出发，核对每一层拿到什么材料、能回答什么、如何保存，以及页面和接口能读回什么。首次建案由分析员决定。新材料到达后先更新事件，再提示已有案件，两层均支持人工发起和到期检查，作为本次设计评审的业务口径。[上轮流程与部署审计](README.md) · 本轮结构化核验回执（本机留存 `design-checks.json`）

| 分析员面对的问题 | 当前已经能做什么 | 最值得先处理的设计问题 |
| --- | --- | --- |
| 这条告警该怎样判？ | 自动分诊，给出判定、置信度、理由、证据与建议，接受人工反馈并保存历史 | 人看的是旧材料，系统可能把人工判定记到新材料上 |
| 为什么这些告警是同一事件，合起来说明什么？ | 单告警立事件，按确定规则归并，逐成员诊断，给出整体判断与待核问题 | 归并对共享 IP、战术顺序及迟到数据敏感。结论旁也看不到本次诊断漏看几条 |
| 案件由谁负责，哪一个判断代表当前案件，可以结案吗？ | 分析员建案、定范围、安排人工任务、查看历次判断、采用结果并结案或重开 | 局部结论可以自动成为当前判断，人工采用同一结果却被拒绝。结案也可能跳过已受理的首轮调查 |
| 调查根据什么解释攻击经过？ | 冻结材料、丰富背景、提出和追查问题、生成证据图、交付调查报告 | 支持查看观察关系和调查历程。从入口到影响的每一步如何成立、缺什么证据，还没有单独的交付合同 |

### 第一批　告警与事件

**告警分诊。** 成功入库的告警有一个事件归属，首条即建立事件。Fusion 保存材料版本，并登记告警分诊和首轮事件诊断任务。分诊使用本条告警的原始观察，按可用条件查资产、历史记录和威胁情报，区分未查、查空、失败和有业务结果。模型分别回答“有据成立的威胁”“行为真实且有正常或授权依据”“告警描述已被证据推翻”“仍待复核”，保留理由、证据引用和建议。确定性结论的证据角色限于原始观察或人工陈述。ATT&CK 映射另行保存。仅在自动分诊完整、置信度达到配置门槛、判为正常或误报且没有建议等条件都满足时，程序可记录明确的无需升级决定。首次建案仍留给分析员。[告警入库](../../../../services/fusion/app/services/socai2_sink.py#L89) · [基本查询](../../../../services/api/app/socai2/alert_basic_executor.py#L82) · [判定合同](../../../../services/api/app/socai2/alert_basic_contract.py#L83) · [证据角色](../../../../services/api/app/socai2/alert_output_adapter.py#L28) · [结果与升级决定](../../../../services/api/app/socai2/stage_results.py#L340)

**人工判定的材料版本会错位，建议优先处理。** 先读告警详情，让同一告警的新材料入库，再携旧页面拿到的行版本提交人工“误报”。反馈接口返回 200，告警转为已完成。库中这条人工判断指向第二版材料，分析员实际只看过第一版。随后用同一旧版本提交“待复核”又转为处理中，两条人工记录均保留。现有设计有意让告警的显式修改按最后一次成功提交生效；风险出在证据归属。建议保留负责人、标签等字段各自更新的便利，让人工判断能指回实际审阅的材料。材料已更新时，可提示分析员重看，或明确保留“针对上一版”的意见。[反馈写入](../../../../services/api/app/socai2/subject_management.py#L60) · [原交互约定](../../../../openspec/changes/complete-socai2-investigation-chain/alert-management-feedback-backend-support-20261124.md#L28) · [目标 Web 操作](https://github.com/wangjuelong26/SpiritHub/blob/63688c2883c731cf78e5aff65e9b7b5c918e5556/web/src/features/soc-workbench/SubjectCommands.tsx) · 核验回执（本机留存 `design-checks.json`）

**事件归并。** Fusion 在同租户内依次选源 IP、主机、用户名、域名中的第一个可用值，配上第一项战术，在 Redis 关联索引有效期及成员数量上限内决定归组。缺少这些实体时用告警自身身份建组，保住单告警事件。关联器实际运行的三个对照揭示了规则的取舍。不同主机共享源 IP 和首项战术会进入同一事件。同一主机、相同战术集合只交换顺序就会拆成两个。告警时间相隔七天、同时送达时仍能归到一起。回放场景反映索引按处理时间生效。是否属于同一攻击仍需业务证据。[归并键](../../../../services/fusion/app/models/alert.py#L161) · [关联决策与有效期](../../../../services/fusion/app/services/correlator.py#L41) · 四项 Redis 对照（本机留存 `design-checks.json`）

**事件诊断。** 诊断以既有事件为对象，读取入选成员的观察、适用的分诊、人工陈述和已有查询结果，说明成员之间的共性、差异与矛盾，给出各成员对结论的意义、整体良恶判断、独立等级意见、待核问题和需要的证据。程序保存成员范围、版本、执行状态及已发布结果，最近一次尝试另可查询。这样的分工能避免把同组成员直接当成一条已证实的攻击链。上轮已实际执行手动诊断和到期诊断，目标版事件详情仍缺普通检查与重诊按钮。[诊断职责](../../../../openspec/changes/complete-socai2-investigation-chain/incident-input-field-audit-20261127.md#L5) · [诊断输出](../../../../services/api/app/socai2/incident_output_adapter.py#L63) · [流程实测](README.md)

**已发布结论缺少同轮覆盖提示。** 输入按最近关联的告警选取。本次在隔离配置中把单轮上限调为 1，让两成员事件完成诊断。同一轮运行详情返回总计 2、入选 1、遗漏 1、部分覆盖。事件详情能返回已发布结论，却未随这条结论给出所选范围。目标组件还单列最近一次尝试的交付状态，最近尝试可能与发布这条结论的调查轮次不同。分析员在摘要上无法直接判断另一条告警是否被考虑。建议把发布轮次的“本次诊断覆盖 1/2”紧邻结论，能点到该轮遗漏成员。归并依据另在事件成员处展示，供复核共享出口、迟到及拆分争议。[选入与覆盖](../../../../services/api/app/socai2/incident_inputs.py#L6) · [事件详情合同](../../../../services/api/app/socai2/page_contracts.py#L147) · [运行详情](../../../../services/api/app/socai2/stage_reader.py#L94) · [目标 Web 诊断区](https://github.com/wangjuelong26/SpiritHub/blob/63688c2883c731cf78e5aff65e9b7b5c918e5556/web/src/features/security-events/IncidentDetailContext.tsx#L109)

### 第二批　案件管理

**分析员控制范围和工作状态。** 分析员可选告警或事件建案、关联或移入成员。建案时受理首轮调查任务。案件有负责人、处理状态、严重度、优先级和标签。人工待办有单独的负责人、状态和修订记录。调查结果、当前采用的判断、判断历史、结案活动分别保存。普通检查、再次调查、到期检查和按轮读取已经接通。保留每轮产出及采用理由，使分析员能够追溯“当时查到了什么”和“后来采用了哪次判断”。案件内的自由 AI 问答和保存回答仍是 501 预留接口。[建案及范围操作](../../../../services/api/investigation_http/external_routes/cases.py#L175) · [案件管理规格](../../../../openspec/specs/case-management/spec.md) · [人工任务](../../../../services/api/investigation_http/external_routes/tasks.py#L35) · [判断历史](../../../../services/api/app/socai2/case_adoption.py#L168) · [预留问答](../../../../services/api/investigation_http/external_routes/case_ai.py#L40)

**同一份局部结论，自动与人工采用的标准不同，建议优先处理。** 两条告警都在案件内，都有交付记录，冻结范围与当前范围一致，输入也仍有效。完成一轮调查后，最终结论明示只覆盖其中一条。数据库已自动将该结果选为当前案件判断。人工采用预览却列出一条未覆盖，使用刚取得的预览凭据提交采用，实际返回 409 和 `result_member_coverage_incomplete`。这是现有设计明确保留的差异。产品上需要定清“当前案件判断”的含义。建议仅当结论对全部当前成员有交代时显示为全案判断；有价值的局部结论可立即可见，并明示覆盖数及未覆盖对象。证明路径、交付状态和支持力度仍可分别保留。[自动采用规则](../../../../services/api/migrations/125_socai2_baseline_input_freshness.sql#L105) · [人工采用规则](../../../../services/api/app/socai2/case_adoption.py#L99) · [原设计取舍](../../../../openspec/changes/complete-socai2-investigation-chain/result-adoption.md#L7) · 双路径实测（本机留存 `design-checks.json`）

**结案前看不到即将放弃的首轮调查。** 建案后首轮已受理但执行器尚未启动，案件没有未完人工任务。管理接口返回可结案，确认界面读取的条件没有排队中的首轮。提交结案成功，调度器随后把这轮标为 `closed_before_start`，没有生成调查运行或结果。已有的运行中、执行状态未知、未完人工任务都有相应结案规则。建议在确认处列出“首轮调查待启动，结案会跳过，本案尚无调查结果”，再由分析员决定能否接受；这能保留快速关案的业务用途。[结案条件](../../../../services/api/app/socai2/case_management.py#L16) · [调度器对已结案任务的处理](../../../../services/api/app/socai2/analysis_dispatch_store.py#L48) · [目标 Web 结案确认](https://github.com/wangjuelong26/SpiritHub/blob/63688c2883c731cf78e5aff65e9b7b5c918e5556/web/src/features/soc-cases/CaseManagementDialog.tsx#L123)

普通手动 Case 检查能否早于事件新诊断，按用户意见暂缓。本次保留上轮记录。上述采用和结案发生在各自独立的案件操作中。[原观察及状态](README.md)

### 第三批　调查实际做什么，攻击重建做到哪里

用同一案件的一次完整调查，分页读取步骤、工件目录及案件时间线，并核对结果与当前判断的来源。六阶段都有步骤记录，读到冻结来源、证据图、结构化报告和 Markdown 报告。在此次受控运行中，模型替身只在初步分析和最终交付两处被调用。以下表格分别说明程序实际做的工作和条件能力。[运行步骤与工件 API](../../../../services/api/investigation_http/external_routes/run_records.py#L31) · [执行器](../../../../services/api/app/socai2/baseline_executor.py#L75) · 该轮结构回执（本机留存 `design-checks.json`）

| 阶段 | 实际工作 | 对分析员有何意义 |
| --- | --- | --- |
| C1 固定范围 | 冻结本轮成员、材料版本、可用事件诊断、适用的人工作业反馈和时间范围。另选可比较的上一轮完整调查，有缺口保留原因 | 后续可以回答这轮看到了哪些材料，新增成员不会被套用旧的人工确认。[范围冻结](../../../../services/api/app/socai2/baseline_context.py#L21) · [前轮比较](../../../../services/api/app/socai2/case_comparison.py#L11) |
| C2 补充背景 | 根据已有对象规划资产、历史和内部威胁情报查询。用户与实体行为分析、知识和图查询依赖已启用的数据源及可用对象，各项有自己的回执 | 可以区分查到、查空、不可用或未查；没有结果不能证明安全。[来源与条件](../../../../services/api/app/socai2/baseline_enrichment_sources.py#L14) |
| C3 提出和检验解释 | 回答六类问题，包括原始行为、成员联系、行为性质、授权、实际影响和覆盖缺口。发现保留观察、推断、未决、支持证据、反证与替代解释。从身份、云、钓鱼、内部威胁四个角度检查适用性 | 四个角度共享一次初步分析。分析员可看到分歧、待查什么，以及哪条告警支持哪个判断。[六类问题](../../../../services/api/app/socai2/baseline_context.py#L191) · [分析合同](../../../../services/api/app/socai2/baseline_analysis_contract.py#L31) |
| C4 按问题追查 | 按问题、已有对象、可用工具及预算安排查询、深入分析、图或人工跟进。可查询进程、网络、认证活动，并在可用时查产品主机详情。深入分析可以回答、申请允许的查询或把缺口交回 | 本轮走过跟进分派，没有触发 Deep。未执行或需人工确认的问题保留未决。工具可用性与查询路由另有定向测试。[查询目录](../../../../services/api/app/socai2/baseline_evidence_tools.py#L12) · [分派](../../../../services/api/app/socai2/baseline_executor.py#L99) · [深入分析](../../../../services/api/app/socai2/baseline_deep.py) |
| C5 整理证据关系 | 用已保留材料构图，为节点、关系保留来源和成员范围。能表达记录明确报告的父子进程、网络端点等。另提供保存人工图探索状态的接口 | 专项对照中，两笔材料报告相同进程号，各自的父子边仍指向各自来源，未跨记录拼接。分析员能检查观察关系及出处。[图投影](../../../../services/api/app/socai2/baseline_graph_projection.py#L120) · [人工探索](../../../../services/api/investigation_http/external_routes/exploration_state.py#L32) |
| C6 形成可复核报告 | 汇合证据、问题和跟进结果，交付结论、适用成员、影响、与上一轮的差异、建议及限制。结构化结果、可读报告和实际采用范围分别保存 | 可回看本轮比前次扩展、修订或撤回了什么，以及还有什么待核。遏制、修复等建议有来源；实际执行处置需另有回执。[报告合同](../../../../services/api/app/socai2/baseline_delivery_contract.py#L23) · [结果交付](../../../../services/api/app/socai2/case_c6_delivery.py#L199) |

**攻击重建的边界。** 在同一案件的时间线，告警项取告警发生时间，此次已完成的调查项取运行结束时间。两者分别回答“何时发生”和“我们何时调查”。证据图每条边可回到原记录，图合同也明确限定连通性和影响推断。目前六阶段产出支持带来源的解释；在已核的交付合同中，没有独立要求逐段说明从初始活动到影响的每一步如何成立。建议先在案件结果上呈现“步骤与发生时间、涉及对象、与上一步的关系、支持与反对的来源、尚待验证的缺口”。只有共享主机或时间相近时，显示候选联系；两段之间缺证据，保留断点。之后可用一份有独立事件记录的脱敏样本检验，分别评价单条事实、相邻步骤和最终影响结论。[时间线](../../../../services/api/app/socai2/case_story.py#L73) · [图的推断边界](../../../../services/api/app/socai2/baseline_graph_projection.py#L19) · [交付范围](../../../../services/api/app/socai2/baseline_delivery_contract.py#L55)

一次整案运行内部的追查已有实现。让分析员另开一个独立的定向调查，再手动将其结果汇入新的全案调查，是项目单独后置的第 8、9 步。[已记录的后置范围](../../../../openspec/changes/schedule-streaming-investigation-updates/deferred-scope.md)

### 厂商与论文对照

从用户提供的《SOC调查与攻击重建》资料中选取与本轮决定有关的四篇厂商原文和一篇论文，逐篇按原文描述的能力对照。下表用来确定可借鉴的做法；项目的验收口径仍取自本项目设计和分析员需求。

| 原文里的具体做法 | 对本产品的启发 |
| --- | --- |
| Google SecOps 的告警分诊展示结论、置信度、理由和调查步骤。对同一告警重新调查会形成可区分的调查记录 | 本产品已有分诊五项输出及运行历史。可把“这次分析或人工判定看了哪版材料”放在同一处，便于复盘。[Google SecOps 分诊文档](https://docs.cloud.google.com/chronicle/docs/secops/triage-investigation-agent) |
| Microsoft 的 Attack Investigation Agent 在有限公开预览中将事件分类、受影响实体、攻击图、时间线及依据放在同一调查体验中 | 本产品已经有案件时间线和证据图。下一步可让分析员从一条攻击步骤点到支持或反对该步的记录，并区分行为发生时间和调查时间。[Microsoft 产品文档](https://learn.microsoft.com/en-us/security/agentic-security/attack-investigation-agent) |
| Palo Alto Networks 的 Case Investigation Agent 随新证据或新问题更新案件摘要，并支持继续追问、查看关联材料 | 本产品已经保存前后轮比较。可先让分析员在当前摘要看见新增哪份证据、哪条原判断被改变、哪些问题仍未解决。[Palo Alto Networks 产品说明](https://www.paloaltonetworks.com/blog/security-operations/always-on-the-case-introducing-the-agentix-case-investigation-agent/) |
| SentinelOne 的调查评估分别检查假设、查询、结果解释、后续追查和停止时机，即使最终判定正确也会核查判断依据 | 本产品可先抽查一次“结论正确但所引材料只涉及另一成员”的受控调查，在证据、覆盖、结论三处分别验收。[SentinelOne 技术说明](https://www.sentinelone.com/blog/building-agents-backwards-from-evaluation/) |
| OCR-APT 研究从可追溯事件构造子图，验证攻击阶段后再生成叙述 | 可借鉴先验证每段关系、再叙述经过的顺序。论文使用其特定数据与方法，本审计没有将论文指标换算为本产品准确率。[OCR-APT 论文](https://arxiv.org/abs/2510.15188) |

### 建议的后续顺序与验收

1. **先让两个高影响判断经得起回看。** 告警以“旧页面遇到新材料”为验收，检查人工记录实际指向的版本。案件以“两条都有交付，最终结论只覆盖一条”为验收，使自动与人工对同一结果的适用范围一致，保留局部发现。
2. **让事件和案件的下一步对分析员可见。** 事件结论注明发布轮次的实际覆盖，接通已有手动诊断入口。事件成员可看归并依据与时间，结案确认明确将跳过的调查。各自用上述实际触发条件验收。[此前的手动更新及流式变化提示](README.md)
3. **再建设可验证的攻击经过。** 选择一条有已知观察、也有中间断点的调查，要求从报告追到证据，待核步骤单列，出现反证时保留调查如何修订。用同一份材料检验逐步推断，最终判定准确率另需独立真值。

### 版本与验证边界

- 21 的正式 Web 宿主机端口是 **8080**。09:16 流程审计及 09:28 只读复核都观察到旧包。09:44 对同一端口复查，实际响应的首页与容器一致，首页和容器内全部预期静态资源均匹配目标版。此处结论限定于 8080。正式登录后的业务写入未在 21 执行。分时部署核验（本机留存 `design-checks.json`）
- 当前仍可确认两处旧交接内容。09:48 从 21 重新读取独立 Swagger 与原生 HTTP 的路径、方法，分别为 82 和 87 项，独立 Swagger 漏列 5 个已部署 GET。根交接表仍描述旧的准备和启动流程，同一文件后段已经写明新建案即受理首轮。这会使按表格接入的人调用已退役的入口。接口差集（本机留存 `design-checks.json`） · [旧交接表](../../../../FRONTEND_BACKEND_HANDOFF.md#L50) · [新建案说明](../../../../FRONTEND_BACKEND_HANDOFF.md#L270)
- 平台按 `SpiritHub@63688c2883c7` 核验，服务固定提交 `789faaa365e1`，本机审阅提交 `42d04c9f5e92` 在 `services/` 下无版本差异。使用平台 HTTP、实际转发、原生调查 HTTP、业务执行器、PostgreSQL 16 及迁移 123–136。源告警、登录身份、外部查询返回和模型答复采用隔离替身。归并另用真实 Redis 7，任务处理直接驱动调度入口。24 项结构观测复现文中的行为，包含暴露缺陷的观测。分项回执（本机留存 `design-checks.json`）
- 目标 Web 的告警操作、事件详情、采用和结案组件共 23 项通过。相关后端定向测试 83 项通过、1 项失败。失败用例在重建 11 月 5 日冻结材料，旧上下文缺少当前 Case 输入配置身份，在补证后再次执行 C3 前触发 `case_input_profile_changed`。这一历史兼容场景仍待核；本次完整六阶段运行已单独读回。本轮未调用正式模型或厂商数据源，不能据此量化归并误差、模型准确率或真实攻击还原率。[失败用例](../../../../services/api/tests/test_socai2_final_evidence.py#L120) · [配置身份检查](../../../../services/api/app/socai2/case_model_boundary.py#L24)
