# 调查 V2 重构与记忆设计交接

当前案内记忆、知识检索与人工经验见[使用和核对顺序](knowledge-memory.md)及[办理接口](../integration/case-workspace-actions.md)。下文是原设计与协议，按其版本解释。

2026-12-13 · 01 负责设计与调用核对 · [本机产品分工](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/product-alignment.md) · [问题顺序](current-issues.md#调查-v2-主流程) · [唯一任务清单](../../openspec/changes/complete-socai2-investigation-chain/tasks.md#当前范围与顺序) · [本轮核对记录](../operations/evidence/investigation-v2-site-20261212-01/01.md)

[流程与入口](#六个模块如何交接) · [写入与复核](#六类变化及触发者) · [记忆与压缩](#记忆保留失效与压缩) · [逐轮模型计划](#每轮取材和模型调用计划) · [War Room](#war-room-的产品读链与字段) · [图谱与报告](#调查图谱和阶段报告) · [证据](#已有证据能证明到哪一步) · [首题与续查验收](#首题与续查验收)

**本机自然周期已核。** [案例主稿](v2-case-design.md#新告警何时改变调查)和[技术附页](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/periodic-case-flow.md)按事件接收、重新诊断和调查入案分别定位。本批增量纳入原案后才暂停旧答，扫描来源受信的服务按待核原题保存候选，受信用户显式复答。[四版记忆和三份阶段稿](../operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#原题复答和阶段稿)已按号核实。两轮整案 `partial`，续轮整案比较缺本轮来源。[本批 4177](../operations/evidence/investigation-v2-periodic-live-20261213-01/08.md#查阅验收)已核两轮、四版与三稿索引，产品新版另验。

**执行器已接同轮题级核查。** [R1–R7 调用图](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/implementation-plan.md#主流程与数据方向)和[06 接线合同](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/task-memory.md#同轮调用合同)已同步。[06 进程内直接验证](../operations/evidence/investigation-v2-task-execution-20261213-01/README.md#直接验证)通过。[07 前批用户检查](../../docs/operations/evidence/investigation-v2-inrun-20261213-01/07-run.md)已从 Kafka 多警、同事件人工升案走到普通检查接续原题。两轮单包候选均在 C6 前保存，按任务可查。整案均为部分交付，结论准确率未核。[前版入口](../operations/evidence/investigation-v2-task-memory-20261213-01/README.md#直接验证)只在已完成任务上发起。[前批实证](../operations/evidence/investigation-v2-task-memory-20261213-01/07-run.md)中首题登记与 C3 完成，C6 超时未知，整案任务失败、部分交付，记忆为登记版，未执行题级、未投续波。保留原案和配置，不补跑。

**上一批实证。** [统一题级核查](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/memory-run.md#本步验收状态)已接到显式服务。首轮单包有一项候选，续轮按待核原题分两包，第二包超时且执行未知，未综合，无续轮候选。人工角色独立复核后原题仍未决，第 2、3、4 版记忆位置的草稿均可读。08 已核对[前批 4177](http://127.0.0.1:4177/#20261213T015902616153Z)，保留旧记录。两轮整案交付仍为部分。[整案历史输入的标记检查](current-issues.md#整案历史输入的标记检查)未通过，与题级选路分开验收。

**前一批续查。** [新告警与原题接续](../operations/evidence/investigation-v2-continuation-20261213-01/README.md)已验证空业务参数的普通检查。系统接回同一题，记录第 3 条新增后暂停原答，再经显式复核写入第 4 条。可在 [4177 查看四版](http://127.0.0.1:4177/#20261212T225729387090Z)。

**本机验证范围。** [常驻站首轮](../operations/evidence/investigation-v2-site-20261212-01/README.md)核对登录、空列表和缺案。[后续 Kafka 双批](../operations/evidence/investigation-opening-20261212-01/README.md)从新消息走到同案复核，已在 [4188](http://127.0.0.1:4188/cases) 核对真实登录后的案件详情、War Room、查依据和看变化。[4177 本案快照](http://127.0.0.1:4177/#20261212T152947705779Z)可回放四条记忆。消息使用新构造的数据，人工步骤由脚本调用内部服务。自然业务实案、页面提交目标和自由提问未验。

## 先回答产品上最容易混淆的几个问题

| 问题 | 现有答案 | 去哪里核实 |
| --- | --- | --- |
| 已有案件和调查历史，为什么 War Room 可能没有题 | C1 冻结五类业务题和一项覆盖检查。内部单事件升级提交完整目标后，在首个有效 C1 登记指定的一题。普通建案没有目标时不自动登记 | [从建案到原题](#从建案到原题) |
| 是谁提的问题 | 系统预设题干。升级人选业务键并提交命题与初始下一步。服务保留升级人的身份，首次成功绑定后自动登记。前批由脚本按人工角色提交 | [题目和各字段的来源](#题目和各字段的来源) |
| 人工在哪里提 | 现在可在案件列表选事件建案，在案件的调查概览发起检查或重查，在 War Room 看已登记题。当前没有产品端自由建题、补写命题、确认候选或改派题目的入口 | [人工入口与缺口](#人工入口与缺口) |
| 模型已经回答，为什么原题不变 | 基础调查的轮次输出、题级候选、案内正式答复、案件当前采用的判断分别保存。需要显式写入正式答复才有 `answered`，案件采用另走原流程 | [六类变化及触发者](#六类变化及触发者) |
| 新告警会不会再开案 | 当前由人决定首次升级。事件后续变化应更新关联在办案。符合条件的成员可跟随入案。已有原题才逐题标记待核，已有引用才核相应字段换版 | [在办调查怎样更新](#在办调查怎样更新) |

**产品读取和业务写入分开。** 页面查询不造题、不触发分析。下文“已有”指源码中有该路径，“内部”指须由调用方显式发起，“设计”指待实施合同。“已验”均限所引批次。

## 六个模块如何交接

[总流程](../../openspec/changes/complete-socai2-investigation-chain/alert-investigation-overview-20261212.md)区分告警、事件和调查。告警记录单条来源和各版材料。事件组织相关告警，保留成员及诊断。Case 表示一次持续调查，可明确纳入多个事件及成员。Run 是某次执行，题目可以跨 Run 持续核查。下表的编号是[六个业务模块](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/README.md)，与本机专项会话编号分开。

| 模块 | 目标调用及结果 | 仓库中可定位的路径与界限 |
| --- | --- | --- |
| 01 接收与分诊 | [接收](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/01-intake.md) `accept_alert → commit_receipt` 固定来源、材料版和变化。`prepare_triage → run_triage` 针对单条观察作判断，保留依据与缺口 | [湖中告警接收](../../services/fusion/app/services/lake_alert_receiver.py#L238)调用 [Socai2AlertSink._write](../../services/fusion/app/services/socai2_sink.py#L105)。同材料重送去重，写入路径区分材料版与告警身份，维护事件归属。新告警由 [register_initial](../../services/fusion/app/services/socai2_analysis_tasks.py#L24) 登记初始分诊，新事件另登记初始诊断。[AlertTaskExecutor](../../services/api/app/socai2/analysis_alert_executor.py#L12) 取冻结来源交 `AlertBasicExecutor`。不能推断任一重送都会重新分诊 |
| 02 历史告警与经验 | [历史设计](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/02-history.md) `index_alert → find_history → expand_hit`，登记用途后沿 `invalidate_uses` 通知受影响的判断。未升级告警也有历史 | [knowledge_source.index / query](../../services/api/app/socai2/knowledge_source.py#L67) 提供文档路径。[告警引用模式](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/memory-context.md#06-专用历史来源)按受控清单索引可比观察，命中回原告警重建。[题级历史召回](../../services/api/app/socai2/investigation_context_history.py#L116)按配置查询选中成员的历史对照，核对用途、范围和原库来源，排除本案冻结成员。全量变化消费、跨案撤回传播、复盘经验自动生效均未由此证明 |
| 03 关联与诊断 | [事件设计](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/03-incidents.md) `consume_alert → commit_association` 保存成员差异并分流。`diagnose_incident → finish_diagnosis` 按成员核对共同行为、例外及待核项 | 现有写入维护 `incident_alerts`。[IncidentTaskExecutor](../../services/api/app/socai2/analysis_incident_executor.py#L34) 从成员、配对分诊及查询等取材，交 `IncidentDiagnosisExecutor`，与分诊分别走 [StageResultService](../../services/api/app/socai2/stage_results.py#L130)。现有事件可检查变化或显式诊断。诊断发现及问题在目录中属于既往分析，不直接产生案内业务题 |
| 04 分流与首次升级 | [分流设计](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/03-incidents.md#L39) `route_change` 区分在办更新、待核和独立升级。人工 `promote_incident → ensure_opening` 产出 `Opening`，后续 `route_case → build_case_delta` 将变化送回原案 | 普通建案使用 `POST /cases`。带目标的内部升级使用 `CaseCreateWithGoal`，已有接收案走 `follow`。拟议的升级预览、`POST /incident-promotions`、自动按等级或评分升级与全量变化投递尚不能当作现有入口 |
| 05 持续调查 | [调查设计](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/05-cases.md) `append_delta → apply_delta → schedule_run → run_investigation`，按题冻结、选材、核查、综合、复核和发布 | 现有基础调查走 C1–C6。V2 [CaseService](../../services/api/app/socai2/case_service.py#L209) 提供按题记忆、取材、候选、确认、阶段草稿与读回。两者通过冻结来源关联。原生 HTTP 已有 War Room GET，未找到常规任务自动串起全部 V2 写入 |
| 06 处置、结案和复盘 | [处置设计](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/06-response.md) `consume_update → assess_change → decide_plan → verify_effect → close_case`。决定、执行回执、实际效果和复查信号分别回到原题或归档 | 已有[案件采用](../../services/api/app/socai2/case_adoption.py#L120)、[管理与结案](../../services/api/investigation_http/external_routes/cases.py#L329)和人工任务。建议、下一步、题答、候选、草稿均不能证明执行或效果。完整处置反馈、正式报告发布与复查回路后置 |

目标中，告警首次事实、更正和后续采用的分诊均可独立影响事件与在办调查，新增反证不因评分低被过滤。首次升级目前由人发起。未来若配置事件等级、事件评分或成员告警评分规则，命中成员时升级其对应事件。未设定阈值，未认定已启用。同一已覆盖范围继续原案。现有代码对自动跟随还有诊断就绪等要求，见下文。

[函数索引](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/functions.md)、[拟议端口](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/ports.md)及 `.pyi` 描述目标接口。实际产品路由以 [原生应用](../../services/api/investigation_http/main.py)、[前后端交接](../../FRONTEND_BACKEND_HANDOFF.md)和调用方为准。

## 从建案到原题

下列产品 HTTP 路径省略公共前缀 `/api/v1/socai2`。以下写入描述既有业务代码和请求结构。本机专项站按[受信 GET 约定](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/product-alignment.md#真实身份的接线差异)只联调读取，未开放或验证这些写操作。

```mermaid
flowchart TD
  subgraph ingress["告警层 · Kafka 与 Fusion"]
    A["首批两条"] --> B["原件入库与分诊"]
    N["增量一条"] --> O["新成员入库与分诊"]
  end
  subgraph incident["事件层 · 关联与诊断"]
    B --> C["同一事件 · 首次诊断"]
    O --> D["原事件更新 · 显式复查诊断"]
  end
  subgraph investigation["调查层 · 同案两轮"]
    C -->|内部单事件升级| E["保存目标与初始任务"]
    U["升级人选题、提交命题和下一步"] --> E
    E --> F["首次有效 C1 绑定"]
    F --> G["首轮调查报告"]
    D -->|显式提交原题接续| H["原案跟随新增成员"]
    H --> I["第二轮 C1 至 C6"]
  end
  subgraph memory["记忆层 · 一道题的四个时点"]
    F -->|自动| J["#1 原题未答"]
    J --> P["首轮题级核查 · 候选单独保存"]
    J -->|显式写答| K["#2 原题未决"]
    K -->|再投消息| N
    H -->|自动| L["#3 待复核，暂停旧答"]
    K -->|保留历史| L
    L --> Q["增量核查 · 使用新成员与原题"]
    L -->|显式逐项复核| M["#4 原题仍未决"]
    I -->|提供本轮范围| M
  end
  G --> W["4188 实时读回 · 4177 冻结回放"]
  I --> W
  M --> W
```

上图保留前期双批验证的调用方式。“显式”指当时由程序代表人工角色提交的业务请求。当前应用入口见[任务接线](#从调查任务到统一题级核查)。两轮题级核查各自保留候选，提交正式答复必须另有明确操作。首轮完成并保存首答后才投递第三条。

1. **人选择事件。** 指定 SpiritHub 工作树中 `CaseWorkbenchList → CaseSelectionDialog → caseEntryApi.create` 提交 [CaseCreate](../../services/api/app/socai2/case_contracts.py#L47)。`POST /cases` 使用 `operation_key, title, incident_ids` 等，既有合同也允许明确选告警。`CaseBackend → CaseService.create_case → case_relations.create → Allocator.allocate → receipt` 保存实际范围和接收关系。读 `CaseAllocationReceipt.primary_case_id, receiving_case_id, incident_receivers, allocations[]`，按每案 `added_alert_ids, scope_revision, initial_task` 查实际结果。[新建分配项](../../services/api/app/socai2/case_allocation.py#L196)登记 `case_investigation` 初始任务。请求没有 `questions, proposition, next_step`。
2. **后续谁触发。** 用户可用 [POST /incidents/{incident_id}/diagnose 与 POST /cases/{case_id}/investigations](../../services/api/investigation_http/external_routes/analysis_submissions.py#L30) 提交 `operation_key, mode`。`check` 检查变化，`rerun` 明确重跑。`AnalysisSubmissionBackend.submit → AnalysisTaskService.submit → AnalysisTaskStore.accept` 返回 `202 AnalysisTaskReceipt`，沿 `task_id, status_url` 查询。另有 [AnalysisDispatcher.tick](../../services/api/app/socai2/analysis_dispatcher.py#L263) 调度各执行器的到期检查。任务已受理只能证明保存了请求。
3. **冻结 C1。** 调度执行时 [AnalysisDispatcher._run_attempt](../../services/api/app/socai2/analysis_dispatcher.py#L92) 按任务类型调用 `load → begin → execute`。案件由 [CaseTaskExecutor.prepare](../../services/api/app/socai2/analysis_case_executor.py#L138) 建轮，调用 [BaselineStore.claim](../../services/api/app/socai2/baseline_store.py#L216) 和 [baseline_context.capture](../../services/api/app/socai2/baseline_context.py#L208) 固定成员、问题、材料指针和策略。自动检查可能回滚本次准备。`Claim.input_artifact_id` 指输入清单，`read_context_record(case_id, run_id)` 沿清单定位唯一 C1 `source_snapshot`，得到 `context_artifact_id, Context`。这两个工件号用途不同。
4. **读取目录。** [read_investigation_catalog(tenant_id, case_id, run_id)](../../services/api/app/socai2/case_service.py#L209) 调 `read_context_record → build_catalog`，返回 `InvestigationCatalog`，含问题、告警版、事件范围、来源路径与遗漏。目录只读，`capture` 在资格预检中也可能执行，不能把临时预检当成已落库轮次。
5. **基础调查继续。** [BaselineExecutor](../../services/api/app/socai2/baseline_executor.py#L52) 读取 C1，走 C2 补充材料、C3 初步分析、C4 依绑定路由查询或深查、C5 按已有材料构图、C6 收尾综合。`GET /cases/{case_id}/investigations` 查目录，`/runs/{run_id}` 与 `/results/{result_id}` 查本案轮次和结果。C6 的题答和报告属于那一轮。当前未找到把它们直接写入 V2 题答的代码。
6. **首题与续查。** 带目标单事件建案在分配事务内由 [save_opening](../../services/api/app/socai2/case_opening_goal.py) 存提交人、业务键、命题和下一步。任务准备通过跳过判断并绑定后，由 [ensure_opening](../../services/api/app/socai2/investigation_opening.py) 在同一准备事务内登记首题，后轮验证原回执。普通建案无目标时不创建首题。War Room 重放已存变化，后续按原题取材、生成候选或显式复核。

## 题目和各字段的来源

[QUESTIONS](../../services/api/app/socai2/baseline_context.py#L198) 随 C1 按本轮范围构造。五类业务键分别为 `detection_facts`（行为与对象）、`member_relationships`（成员关联）、`behavior_nature`（行为解释）、`authorization`（授权范围）和 `impact`（影响）。`coverage` 是[程序覆盖检查](../../services/api/app/socai2/case_program_output.py#L130)。[目录](../../services/api/app/socai2/investigation_catalog.py#L147)将其标为 `program_coverage`，不允许登记为业务题。五类是调查方向，目标允许同类多项独立命题。

| 字段或身份 | 来源与使用方式 |
| --- | --- |
| `question_key` 与 `question_id` | `Context.questions[].id` 在目录叫 `CatalogQuestion.question_id`，是字符串题键。`OpenQuestion.question_key` 选中该键。`QuestionOpened.question_id` 是案内 UUID，由案号及来源 `run_id, context_artifact_id, question_key` 确定。模型局部题号和图谱 `qid` 不能混用，后者取案内 UUID |
| `text, scope, evidence_requirements, source_path` | [原题解析](../../services/api/app/socai2/investigation_memory.py#L157)在同案原轮目录查唯一业务题，服务从冻结题干、适用范围、要求和路径取值。事件诊断中的待核项、模型追问、标题和自由输入都不替换原题 |
| `proposition` | 要支持或反驳的具体命题，由登记调用者明确提供。`supported / refuted / unresolved` 相对于这条命题，不能直接当成整案定性。现有 `OpenQuestion` 无自由题干参数，无自动从 C1 推导命题的步骤 |
| `next_step` | 初始值由登记人提供，必填。正式作答后取该版答复的 `next_step`，允许确定答复无下一步。未决必须同时有 `gaps` 和下一步。新增、换版或更正使题待核时沿用原下一步并另列待核来源。改派不改该值 |
| `actor_id, recorded_at, sequence` | 人工命令取已核实的 `Actor`、库时间和本案下一序号。入案记录可追溯到人或版本化服务，换版由服务记账。题目登记人、答复人、当前负责人和查看人各自独立。题干来源与操作身份分别记录 |
| `current_answer, previous_answer_sequences, pending_reasons` | [按序重放](../../services/api/app/socai2/investigation_memory.py#L461)恢复当前可用正式答复。答复的 `gaps` 更新待核原因，显式更正追加理由，入案与换版另有序号。旧答从历史序号读回。未决有答复，未答没有答复，待复核暂停旧答 |

**普通续轮。** 已登记的题发生新增待核或换版后，未指定原题的 `check`、`rerun` 在真实冻结时逐题确定接续，保留原案内 UUID。新轮不会仅因未决而重复追问。材料或题源无法核实的题留在清单并标原因，能核实的题单独往下走。已冻结的清单可从 [CaseService](../../services/api/app/socai2/case_service.py#L233) 读取。

**显式选择仍优先。** 同一操作同文重放返回原回执。另换操作号对同一来源建题会报 `memory_question_exists`，换一个 Run 或 C1 即使题键相同也会生成不同 UUID。[重查合同](../../services/api/investigation_http/analysis_submission_contracts.py#L16)只在 `mode=rerun` 接受一份 `question_continuation`，传 `source_run_id, source_context_artifact_id, source_question_id, target_question_id`。后两者均是 C1 题键。[resolve_source](../../services/api/app/socai2/case_question_continuation.py#L25)与 `claim` 校验来源并固定两端路径、原文和范围。该操作只建立接续依据。后续仍以原案内 UUID 办理，不能按同名合并或假设一份接续同时覆盖五题。

## 人工入口与缺口

- **现在能做的。** 产品 `CaseInvestigationOverview → caseEntryApi.submitInvestigation` 发送 `mode, operation_key`。原生重查合同有选原题能力，所查概览提交处未传接续字段。评论、附件、人工任务、页面助手分别走自己的合同。原生 [Case AI 两条保留路由](../../services/api/investigation_http/external_routes/case_ai.py#L40)为 501。均未见写入 V2 题目的调用。
- **补充已有题。** 当前内部命令只能选择已有冻结题键，在首次登记时补充命题与下一步。已登记题不能再次 `OpenQuestion` 改写命题。后续可在 War Room 原题旁设计“补充说明／答复”，显式保留提问人、原话、题版、范围、依据、时间和更正链。涉及命题实质变化须明确新的适用范围及与原题的关系。
- **提出独立新题。** 建议在同案 War Room 设“提出问题”，选择主题、对象和时段，提交题干、命题、依据及下一步。目标 [NewQuestion / Feedback](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/cases.pyi#L30)、`POST /case-questions`、`/case-questions/feedback` 仍属设计。模型建议的新题和上游待核项须保留各自来源，核对范围及重复后再明确登记。不能把现有评论、聊天、旧轮失败或任务正文自动转为原题。真正需要人执行的工作沿用人工任务。

## 六类变化及触发者

[命令合同](../../services/api/app/socai2/investigation_memory_contracts.py#L38)有八种人工命令，最终与两种系统变化一起形成六类 `MemoryChange.payload.kind`。人工入口为 `CaseService.write_investigation_memory(tenant_id, case_id, request, *, actor) → MemoryReceipt(sequence, artifact_id, affected_question_ids)`，是内部用例。调用先核实同租户用户，`operation_key` 用于幂等，后续按题写入核对 `expected_version`，分派单独核对分配版。

| 保存的变化 | 谁触发，带入什么 | 系统保存或推导什么 |
| --- | --- | --- |
| `opened` | 带目标升级由 `ensure_opening` 自动登记，独立登记可显式提交 `OpenQuestion(operation_key, run_id, context_artifact_id, question_key, proposition, next_step)` | [prepare_change](../../services/api/app/socai2/investigation_memory.py#L333)固定来源和题号，内容版从 1 开始，分配版从 0 开始。通常未答、未派。迟登记的旧范围若漏掉本案已记入的相关批次，则直接待复核 |
| `answered` | 具名用户显式提交下表五条路径之一 | 追加 `AnswerVersion`，含答复、判断、正反引用、理由、缺口、下一步、前一答复序号及可用的复核来源。推进内容版，旧答可追溯 |
| `assigned` | `AssignQuestion(question_id, expected_assignment_version, assignee_id)` 指派、改派或清空。非空目标须为同租户用户 | 只推进本案序号和 `assignment_version`，保留内容版、答案、依据和待核。操作人和被分派人分别记录，不创建任务或触发模型 |
| `incident_inflow` | 在办案实际接收新增成员，`case_relations.follow` 在原分配事务内调用 `append_incident_inflow` | 记事件、操作、案范围版和本批新增成员的告警号、原件号及版次。受影响题暂停旧答，增加 `pending_inflow_sequences`。不预判证据方向 |
| `corrected` | 人工 `CorrectField(field, reason)` 指明案内用过的具体原件字段及理由 | 撤回该字段的可用性，按现有依赖逐题暂停，增加 `correction_sequences` 和理由。只有历史用过时可无当前受影响题。不修改上游原件 |
| `material_revision` | 服务执行 `refresh_current → refresh_revisions → find_revisions`，查已引用字段的实际换版 | 记旧字段、首次冲突版本或不可用原因，受影响题记 `pending_revision_sequences, pending_revision_fields`。保留旧序号，替代版尚待逐项核实 |

### 五条正式答复路径

| 入口与前置读取 | 具体来源及校验 | 写回效果 |
| --- | --- | --- |
| `WriteAnswer` | 调用者给 `question_id, expected_version, verdict, answer, support, counter, change_reason, gaps, next_step`，可附 `alternatives, disputed, limits`。按原轮核对引用，不能绕过待核入案、换版或既有跨轮复核要求 | 直接追加首答或另一版意见。演练中这种首答可由脚本提供，不能归因于后来才执行的模型 |
| [RecheckAnswer](../../services/api/app/socai2/investigation_recheck.py#L246) | 在完整答复上带新轮 `run_id, context_artifact_id, target_question_id` 及 `checks[]`。按 `inflow_sequence, alert_id` 逐一核对字段、支持／反驳／无关和理由。校验 C1 接续、全案范围、时间窗、成员与现行材料 | 原 UUID 下追加复答，保存已核成员及新轮来源，解除覆盖到的待核。无关判断也保留出处 |
| [ReplaceAnswer](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/replacement.md) | 在跨轮复核上增加 `replacements[]`，逐一指定 `revision_sequence, previous, field, finding, reason`，有待核新成员时一起核对 | 对照旧字段与实际替代版，核齐后追加。没有可核替代时保留缺口，不能直接复活旧答 |
| [ReviewDirections](../../services/api/app/socai2/investigation_direction_review.py#L24) | `read_investigation_disputes(source, question_id) → DirectionBasis` 仅接 `followup / refresh`。用户带完整答复及每个争议字段的 `ref, direction, reason` 提交。核对旧正式方向、候选意见、题版及争议全集。若仍有 `unknown` 只能未决 | 存 `direction_review`，保留模型理由和人工决定。不可借此改变无争议方向、跳过待核批次或处理分批模型分歧 |
| [ConfirmCandidate](../../services/api/app/socai2/investigation_confirmation.py#L34) | `read_investigation_candidate(source, question_id) → CandidatePreview` 只接 `single` 首答或 `batch` 候选。人工交 `source(kind, analysis_id), question_id, expected_version, reason, checks[]`。服务重建候选原文、引用和题版。逐个待核新成员必须有相容的观察字段、判断及理由 | 在锁内重验后转为 `WriteAnswer` 或 `RecheckAnswer`，保留 `confirmation`、取材与结果工件和人工确认理由。不能任改候选正文，补核及 Hindsight 刷新不能走此快捷路径，待换版不能确认 |

**证据能说明什么。** `FieldRef(material_id, path)` 指向 `/raw_json/` 或 `/ocsf_json/` 下的可核叶字段。[绑定](../../services/api/app/socai2/investigation_memory.py#L168)后补齐 `alert_id, revision, role`，区分 `observation` 与 `source_label`。同题同字段不得重复或同时列入正反两侧，跨题分别记录用途。确定支持或反驳须有同方向的直接观察。检测标签、旧答、历史近似、查询失败或没有查到资料都不能单独证明命题。更正按原件号和规范路径识别，不猜测别处是否为相同字段。

### 在办调查怎样更新

- **执行时机。** [CaseTaskExecutor.load](../../services/api/app/socai2/analysis_case_executor.py#L128) 执行前检查，或调度器调用 [check_updates](../../services/api/app/socai2/case_update_scanner.py#L93) 做到期检查。两者进入 `refresh_current`，先独立事务核换版并释放锁，再 `follow_current` 查可接收的事件。用户触发任务与自动任务的 `automatic` 取值不同。另有内部 `CaseService.follow_incident` 直接调用跟随用例。
- **新增只看实际分配。** [自动跟随](../../services/api/app/socai2/case_relations.py#L128)要求在办、当前接收关系、适用窗口、来源范围、可用的当前事件诊断交付及新增成员等条件。`follow → Allocator.allocate → receipt → append_incident_inflow → record` 同事务处理。按 [allocations](../../services/api/app/socai2/investigation_memory_store.py#L216) 逐案检查，跳过新建、无新增和没有登记题的案。缺原件保留空指针。手工 `associate` 没有调用这个追加点。没有登记题期间未记的批次不会在后来自动补写。
- **受影响范围。** [判定](../../services/api/app/socai2/investigation_memory.py#L105)对全案题和无法仅凭成员排除影响的限定对象题保守待核。只有 `selected_alerts` 可凭明确集合不相交排除。原轮默认五道题共用全案范围。限定对象需要待核并不意味着已支持对象级精确取材。[跨轮取材](../../services/api/app/socai2/investigation_context_inputs.py#L26)还要求有效接续、范围相容，新增范围能由已记批次解释。
- **原件变了。** [换版检查](../../services/api/app/socai2/investigation_revision.py#L48)逐版比较被依赖叶字段，捕获中途变化后又恢复、缺版和无法核实。仅材料号变化且各版引用仍一致时不暂停。跟随与换版的新记录按 `until_review` 继续关注已暂停的依赖，旧记录按自身策略重放。已核成员的依据失效会将对应批次退回待核。检查有时间差，War Room GET 只读已登记状态，不能保证所有外部换版已被扫描。
- **无隐式续答。** 初次跟随不会自动得出结论。单有 `pending_inflow_sequences` 或 `pending_revision_sequences` 就不能用原轮普通答复清除待核。案号、`scope_revision`、记忆 `sequence`、题 `version`、`assignment_version`、答复序号和材料 `revision` 分别比较。

## 记忆保留、失效与压缩

| 记忆用途 | 权威来源与保留方式 | 下一轮怎样读 |
| --- | --- | --- |
| 原件与历史事实 | 告警各版材料、事件成员、查询结果、人工修订和冻结工件保留原归属，保存发生时点与知悉时点。引用携带身份、角色、范围和路径 | 按原轮原版展开。缺失时显式标缺，不能用当前值代替。尚未被模型引用的观察也应能从原件查回 |
| 案内工作进展 | 原题、命题、历次正式答复、分歧、被否定解释、证据用途、待核批次、失效、补查和分派 | 按案号和序号重放。旧答暂停后仍可查，不能当作当前依据。签收、确实核查、未决和采用分开 |
| 本轮模型及工具审计 | 冻结取材包、局部编号映射、实际请求、可见原答、检查与执行状态、用量、复用来源、报告索引由各自工件保存 | 依据当前题和有效依赖取必要材料。原始请求、全部日志、后台映射及无关历史不进入下一次判断 |
| 跨案历史和经验 | 历史告警、办结依据、方法与知识按用途区分。原始观察、当时判断、人工声明和后续更正各留版本 | 向量召回只给候选，先核来源、范围和时效。需要按正式流程纳入时留理由及引用。跨案自动失效和长期经验发布仍属目标 |
| 展示与临时材料 | 可重建的 War Room、图谱、临时排名和缓存从有效来源重建。已冻结的发送内容和报告仍留当时索引 | 概览只用于导航，不能将上次概览反复概括成新的事实。退出模型上下文不删除业务原件 |

**写入和重建。** [write_memory](../../services/api/app/socai2/investigation_memory_store.py#L338) 持案锁，按身份、操作类型、内容和 `operation_key` 核对回执。同意图重放返回原回执，异意图冲突，已结案拒绝新写。`read_memory → prepare_change → _save_change → event` 在同一事务追加 `socai2.artifacts` 的案级 `source_snapshot`，`run_id` 为空，`schema_version=socai2.investigation-memory.v1`。人工活动回执记录请求摘要和结果索引。系统入案沿原跟随事务，换版另有服务写入，均由 `_save_change` 追加同类工件。

[read_investigation_memory(tenant_id, case_id, *, sequence=None)](../../services/api/app/socai2/case_service.py#L223) 在只读事务中按数字序号核对归属、完整性、摘要、长度、作者、时间、连续性、依赖和影响范围，`apply_change` 返回 `CaseMemory`。未指定时读最新，未记账为零序号。指定历史位置只重放当时前缀。[目标记忆模型](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/memory-contract.md)中的跨题失效、整轮发布与完整覆盖账目仍需单独实施。

**已实现的压缩只在同题分批综合时生效。**

1. [局部判断转综合](../../services/api/app/socai2/investigation_batch_projection.py#L347) 只对未被引用、无既有用途、非待核新增的普通背景省略原值，保留定位和理由。正反证、未知、例外及仍需核实的依赖保留原值。
2. [share_observations](../../services/api/app/socai2/investigation_compression.py#L47) 仅对同题、成员未被拆散、非待核新增、所选字段整体等同且均为支持方向的观察共享重复值。类型、字段用途和角色参与比较。`shared_values / value_ref` 减少重复正文，每个成员仍留时间、判断理由和原 `ref`。仅实际缩短整组序列化消息时才用。反证单列，不能将共享文字解释为同一行为或独立佐证。
3. `request.compression` 记录 `before_bytes, after_bytes, groups[].refs, direct_refs, locator_refs`。凭 `SummaryRef(analysis_id, step_number)` 调 [read_investigation_summary → expand_investigation_summary](../../services/api/app/socai2/case_service.py#L322)，按 `bindings` 核对原包及原版叶字段。无压缩请求、索引损坏或原件缺失须分别报错。字节节省不能代替判断质量或用量核对。更广的跨轮摘要与过期依赖重建见[设计](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/summary-compression.md)。

## 每轮取材和模型调用计划

[分步目标](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/implementation-plan.md)要求小案尽量一次读完，材料过多时按题分批再综合，后续只重核受影响的包。每轮先明确要判断的命题、判断给谁使用、所需字段和输出，再选路径。下述 V2 入口是**显式的内部调用**。基础调查任务、页面打开、分配变化和某份快照的生成均不会自行完成这组调用。

**先区分上游两次不同的判断。** [告警分诊](../../services/api/app/socai2/alert_basic_executor.py#L67)以单条材料和可用的资产、历史及情报查询结果解释本次检测。[输出适配](../../services/api/app/socai2/alert_output_adapter.py#L16)保留 `verdict, confidence, rationale, evidence_ids, recommendations` 和独立的 `attck_mappings`。[事件诊断](../../services/api/app/socai2/incident_model_boundary.py#L103)按实际成员和来源角色筛选观察、配对有效的分诊、人工反馈及查询结果，核查共同点、例外及限制。[事件输出](../../services/api/app/socai2/incident_output_adapter.py#L39)区分 `diagnosis, members, findings, open_questions` 等。上游待核问题可供 Case 查阅，不能当作已经由本案人员登记的题目。

### 从调查任务到统一题级核查

**同轮执行已接。** [CaseTaskExecutor](../../services/api/app/socai2/analysis_case_executor.py#L202) 绑定本次任务、尝试、Run 和经核验的发起身份。周期任务按[扫描登记及服务来源](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/task-memory.md#持续跟随的后续接线)核验，不借用升案人。[BaselineExecutor](../../services/api/app/socai2/baseline_executor.py#L129) 在 `C4.routing` 提交后等待题级结果保存，保留 C1 冻结的 C6 额度，再调用 `finalize`。首轮取建案回执的 `allocations[].initial_task.task_id`，用户普通检查取提交回执的任务号。用 [InvestigationTaskMemory.read](../../services/api/app/socai2/investigation_task_application.py) 按案、任务和指定 Run 核对，不用显式 `run` 补做。

| 交接 | 实际调用与持久化 | 下一步使用 |
| --- | --- | --- |
| 从任务到决定 | [基础执行器](../../services/api/app/socai2/analysis_case_executor.py#L143)绑定 C1、登记首题或冻结待核原题。前版需完成任务后调用。新接线由执行器在补查后复用 `run_task → bind → resolve` | 只允许当前执行器验证运行中的绑定，先核已用模型步骤和 C6 预留，再存 `TaskDecision`。已完成任务显式入口保留原条件，共用同一决定 |
| 从决定到题级结果 | [任务执行](../../services/api/app/socai2/investigation_task_run.py)在案锁外复用 `run_investigation_memory`。两轮都由服务构造 `MemoryContextRequest`。完整单包和分批按实际容量选择 | 续轮[按版取旧答](../../services/api/app/socai2/investigation_context_inputs.py#L95)，标为 `historical_judgment`，保留 `historical_answer_sequence` 和暂停的正反用途，当前观察重新核查。跨案历史缺入口则记未查询 |
| 从题级保存到整案综合 | [task_charges](../../services/api/app/socai2/investigation_task_run.py#L187) 按分析号和步骤号核算本轮主分析。[C6 准入](../../services/api/app/socai2/baseline_reasoning.py#L146)在计量前和发送前各核一次 | [整案汇总](../../services/api/app/socai2/baseline_delivery.py#L46)使用相同口径。未确认的候选不进入整案判断。按任务读取候选无需等待整案成功 |
| 按原任务读回 | `read → read_investigation_task_memory → read_task` 沿决定和取材回执查分析原件。首次调用也按此路径返回，不重选当前题版 | 查 `decision.binding, context, analysis, calls`，逐题看 `questions[].status` 和 `issues`。无候选时按 `state, reason, gaps` 区分未发起、阻断、执行与交付 |
| 从候选到正式答复 | 本人用 `candidate_source` 和案内题号调 [read_investigation_candidate](../../services/api/app/socai2/case_service.py#L376)，复核当前材料、题版及旧答来源。显式 `write_investigation_memory(ConfirmCandidate)` 提交版本、理由及增量逐项核查 | 读回正式记忆的新 `sequence`。独立人工答复与确认候选分开。另用当时的 Run、C1、序号显式生成[阶段草稿](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/stage-report.md)，按 `report_id` 回查，未自动采用或发布 |

[本机版本读回](../../docs/operations/evidence/investigation-v2-inrun-20261213-01/07-run.md#分步记录)已核第 1 版原题登记、第 2 版显式首答、第 3 版新增后暂停和第 4 版逐项复核。检查时未指定题号。第 3 版没有当前答复，第 2 版只作历史判断，复核后保留前答与候选指针。第 2、3、4 版各一份阶段稿，按原报告号读取，均未发布。题级交付 `complete` 仍可有未决问题。两轮均未触发分批综合，跨案历史未查询，未刷新插件。[整案与读口用量](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/task-memory.md#轮次用量读回)按同一 Run 分别核对。[06 三处读口](../../docs/operations/evidence/investigation-v2-run-usage-20261213-01/README.md#直接检查)已共用汇总，进程内直接检查通过，[07 实库](../../docs/operations/evidence/investigation-v2-inrun-20261213-01/07-usage.md#结果)和[05 本机 HTTP](../../docs/operations/evidence/investigation-v2-inrun-20261213-01/05-usage.md)均已核实原案两轮。三个读口每轮 3 次，token 与交付一致。08 已核[4177 新快照](http://127.0.0.1:4177/#20261213T034357978893Z)及[可见范围](../../docs/investigation/v2-test-data.md#L5)。原题、四版记忆和 War Room 均可查，题级执行查工件原件，三份草稿仅展示索引，全文按 `report_id` 走服务读回。

本步仅接有受信提交人的建案和用户检查任务。[周期扫描](../../services/api/app/socai2/case_update_scanner.py#L93)可跟随变化和登记任务，当前缺少题级所需的用户身份。保留基础调查，[服务主体接入](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/task-memory.md#持续跟随的后续接线)后续复用同轮位置，不冒用原创建人。

### 先取材，再决定是否能发送

下列参数属于仍可独立调用的内部用例。按任务执行直接进入服务，应用绑定 `run_memory_graph`，无需调用端再次装配。[统一调用](../../services/agents/app/investigation_v2/memory_graph.py#L111)使用 `run_memory_investigation`。首轮给案内题号、原 C1 和预期序号，普通续轮可只指定有待核清单的轮次及操作号。[CaseService](../../services/api/app/socai2/case_service.py#L292) 取材后按单包或分批执行。覆盖不全时只返取材回执和原因。已认领的首发、重放和按号读取[共用校验](../../services/api/app/socai2/investigation_memory_run.py#L114)，核对案、轮次、记忆序号、范围版、取材工件与分析号。单包候选来源为 `single`，多包模式 `batched` 对应候选来源 `batch`。执行未知不重发。只取材继续使用下列接口。

1. [agents.prepare_context](../../services/agents/app/investigation_v2/memory_graph.py#L86) 向 `CaseService.prepare_investigation_context` 注入 `workflow=run_memory_graph`。调用方给租户、案号、`actor, profile_path` 和 `MemoryContextRequest(operation_key, run_id, context_artifact_id, expected_sequence, question_ids)`。[服务](../../services/api/app/socai2/investigation_context.py#L117) 读当前案内记忆与 C1，核对在办、案内序号、题号、成员和范围版。题号列表非空且不重复。跨轮须校验原题关联。续轮已有系统选题时，使用 [prepare_pending_context](../../services/agents/app/investigation_v2/memory_graph.py#L97) 及 `PendingContextRequest(operation_key, run_id)`，由服务从同案清单和当前记忆选出还需要核查的原题。
2. [LangGraph](../../services/agents/app/investigation_v2/memory_graph.py#L34) 并行执行 `required` 与 `recall`，合流 `plan → render → finish`。前者按[本题用途](../../services/api/app/socai2/investigation_context_inputs.py#L197)取当前正反证、已核字段、暂停与替代依赖、新到成员及配置所选观察。后者按需查历史。历史卡只附着于相关题和成员的包，记录未查、空、失败、未知、部分和延后，不能挤掉必核证据或单独组包。
3. [ContextWork.plan](../../services/api/app/socai2/investigation_context_packets.py#L152) 按 `max_packet_bytes` 先尝试完整视图，再分包，单项无法装入或必核来源缺失时保留缺口。重新核对序号、范围版和材料指针后，保存 `PreparedContext`。`MemoryContextReceipt` 返回 `artifact_id, sequence, mode, packet_count, coverage, history_status`。`read_investigation_context(artifact_id)` 查冻结包、映射、缺口及历史状态。`blocked` 或 `partial` 不能当作完整输入。字节分包之后，实际生成请求另按网关计量。

### 哪一步需要模型

以下方法均属于 [CaseService](../../services/api/app/socai2/case_service.py#L231)，省略 `tenant_id, case_id`，写入另带 `actor, operation_key`。模型需要依据原文解释方向与关系。身份、版本、成员、条数、状态、引用绑定和采用由程序处理。每次独立请求都应能从本次输入完成判断。

| 何时由调用方发起 | 输入与判断用途 | 期望输出与后续处理 |
| --- | --- | --- |
| [完整单包](../../services/api/app/socai2/investigation_answers.py#L43) `analyze_investigation_context` | `MemoryAnalysisRequest(prepared_artifact_id)` 指向完整 `single`。一次请求可有多题，各自给 `text, proposition, evidence_requirements` 定题，`scope` 限范围和时间，`applicability, pending, next_step, answer` 交代有效旧判断和待核点。`alert, event_time, new_alert_pending` 标明对象、时间与新增，`ref, path, value, role, uses` 标明原字段和用途。历史单列 | `answers[]` 逐题给 `question, verdict, answer, checks[], change_reason, gaps, next_step`。每个本题必查字段恰有一项 `ref, direction, reason`，方向可为支持、反驳、背景或未知。逐题产生 `candidate / rejected`，不以同批其他题替代 |
| [定向补核](../../services/api/app/socai2/investigation_followup.py#L94) `supplement_investigation_analysis` | `MemoryFollowupRequest(analysis_id)` 指向仍适用的单包父分析。只补退回原因均为漏核或方向冲突的题，每个父分析最多一次。发送原命题、指定字段和必要同题参照，不给旧方向、旧答、旁题或校验提示 | 重答本题及指定字段，原合格题和非目标核查项保留。新分析号记录 `parent_analysis_id, changes[].before/after/status`。核齐字段仍可能存有异议，不能再补核一次或直接变成正式答复 |
| [完整分包](../../services/api/app/socai2/investigation_batch_projection.py#L194) `analyze_investigation_batches` | 同样用 `MemoryAnalysisRequest`，要求 `batched` 且覆盖完整。先固定 `BatchPlan.steps` 的题、题版、包号、字段、目的、问题、输入及输出。同题只占一包用 `whole`，同题跨多包则每包一次 `packet` | `whole` 给完整单题答案。`packet` 只给本包逐字段核查、局部 `finding, gaps`，不能代替整题答复。其他题独立保留 |
| 同题的 `synthesis` | 该题所有局部核验通过后才发。给本题范围、旧判断、每包发现和缺口、字段方向和理由、关键原观察及例外。核查各包对象、时间和适用条件是否可联系 | `relations[].refs, finding, reason` 必须跨包并覆盖所有包，另给整题判断、理由、缺口和下一步。程序合回已核字段。漏包、无效或冲突未解时保留未综合状态，不用多数票补齐 |
| [增量续查](../../services/api/app/socai2/investigation_batches.py#L234) `continue_investigation_batches` | `BatchContinuationRequest(prepared_artifact_id, previous_analysis_id)` 指向本轮新包和同案旧分析。核实先后、题版、冻结来源、策略、实际请求及原答。只允许完整且可复验的 `packet` 复用 | `continuation.decisions` 留每包原因、原分析、步骤、响应与编号映射。复用不新增请求或重复计量。变化和无法核实的包重核，本题综合重做。新轮若只有一包改走单包 |
| [可选固定题刷新](../../services/api/app/socai2/investigation_hindsight.py#L288) `refresh_investigation_question` | `MemoryRefreshRequest(prepared_artifact_id, question_id)` 加显式 `gateway`。从完整单包选择一道题。固定题干、命题及证据要求，只给本题必要字段，按来源同步增量并显式失效、核实已退出的依据 | `MemoryRefreshReceipt(refresh_id, execution, freshness, coverage, status)`。`read_investigation_refresh(refresh_id)` 核对文档、结构化结果、用量、实际来源、前次刷新和分歧。最多形成候选或待核，正式答复不变 |

**调用数和回查。** 计划中，完整单包首答一次。分包按题算，仅一包的题一次，跨 `n` 包的题至多 `n` 次局部核查加一次综合。增量减去已核实复用的局部包。补核与插件由调用者另行选择。不能按计划填写实际调用数。[网关](../../services/api/app/socai2/investigation_answer_gateway.py#L111)按显式策略核对协议、请求、上下文、输出、总用量和时限，分批为综合预留，补核计入父分析已用额度。先保存认领和请求，事务外发送，再存原答和核验。执行未知先核对旧记录，未发、失败、未知与正常返回分开，未知用量不记零。

主调查的 `MemoryAnalysisReceipt` 分列 `analysis_id, execution, delivery, freshness, candidate_count, rejected_count`。用 `read_investigation_analysis(analysis_id)` 查单包和补核，`read_investigation_batches(analysis_id)` 查计划、尝试、沿用和结果。提交时效和采用时效须分别核对。[候选预览](../../services/api/app/socai2/investigation_candidates.py#L47)重验当前题版、视图、成员范围和全案材料指针，仅改派或旁题变化不必然使已完成候选过期。

### 第三方组件的实际边界

[记忆设计来源](../../openspec/changes/complete-socai2-investigation-chain/case-memory-design-20261212.md)借鉴协作现场按变化交接、长期经验经选择再复用。案内事实持续记账，跨案方法另行核实。以下结论仅依据[本项目选型](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/open-source.md)和本地接线记录。

| 组件 | 当前用途 | 保留边界 |
| --- | --- | --- |
| PostgreSQL、LangGraph | 前者保存案内权威版本和可回放工件。后者只组织本轮两路取材、组包与汇合 | 图状态不决定业务有效性，未见作为常驻 V2 调度、跨轮恢复或正式发布的调用方 |
| Qdrant 和本机嵌入 | 按历史用途查相似项，原库回查范围和版本 | [本机专用来源](../operations/evidence/investigation-v2-history-local-20261213-01/03-service.md#实际部署和核验)已部署。[独立检索](../operations/evidence/investigation-v2-history-local-20261213-01/06-read.md#交接和执行)及[同题事后跨案检索](../operations/evidence/investigation-v2-history-local-20261213-01/06-cross-read.md)均有有效引用，受结果上限和适用性排除影响为 `partial`。原任务未查跨案历史。更新需显式核清单并索引，原件换版后旧引用失效。常驻站未切换。必查反证不按相似度淘汰，历史不能改变成员或结论 |
| Hindsight | 已有内部 SDK 网关按固定题刷新 Mental Model。对照实际 `based_on` 的事实号、撤回状态和冻结字段映射 | 旧依据仅加替代标记仍可召回，需显式失效。原生文档和结构化提取分开验。插件生成与嵌入单列，主调查次数上限不据此增加或扣减 |
| Graphiti | [隔离嵌入试验](../operations/evidence/investigation-oss-20261212-01/graphiti/README.md)验证显式关系、分案、双时间和一跳读取 | 有效关系和失效时间由应用提供。未验自动抽取、多跳推断，产品图谱不依赖其索引 |
| Lossless Claw | [隔离试验](../operations/evidence/investigation-oss-20261212-01/lossless/README.md)按题压缩后可展开原件 | 按案压缩曾混入旁题，更正后仍需重验旧摘要依赖。最小宿主使用包内接口，当前综合共享值由本项目程序生成 |
| Mem0 OSS | [隔离选型](../operations/evidence/memory-selection-20261212-01/mem0/README.md)验证直接写入、显式更新和历史读取 | 重投可重复记忆，自动抽取可能漏记，受测原生查询与现有 Qdrant 版本不兼容。未用作正式记忆 |

[Hindsight 每轮计划](../../services/api/app/socai2/investigation_hindsight_projection.py#L37)按用途列出可能的调用。SDK 可跳过或重复某步，不能将七种用途计成固定七次生成。`embed` 以字段或查询生成向量，`search` 据题目和已知线索选查询，`recall` 定向取回字段，`select` 选择现有动作，`document` 写本题文档和实际来源，必要时 `synthesis` 合成可见文档，`extract` 仅从文档和本轮 Schema 提取 `q1` 下的逐字段方向、理由和题答。旧答、旧标签和旁题不作提取输入。应用另核完整性与前次正式方向。单次输出、总 token、上下文与时限由插件预算控制，前次外部状态未知时不能猜测重派。

## War Room 的产品读链与字段

**入口。** 案件详情 → 协作与跟进 → War Room，路径 `/cases/:caseId/war-room`。在指定 SpiritHub 工作树 `codex/investigation-v2-war-room` 核对了 `web/src/features/soc-cases/` 下的界面、`backend/src/spirithub/api/routes/socai2.py` 和同仓桥接调用。接口合同见 [War Room OpenAPI](../integration/case-war-room.openapi.json)。

1. `CaseWorkspaceFrame → CaseWorkbenchDetail → CaseWarRoom → WarRoomRead → caseApi.warRoom` 使用当前 `case.id`，默认不带比较参数。浏览器经同源 `/api/v1` 登录及平台读取。`war_room` 路由向 `SocBridge.request` 传登录用户、GET、路径和查询参数。本机受信 GET 先核对平台登录、读权限和唯一映射，再向原生服务发读请求。原生使用[配置的业务上下文](../../services/api/investigation_http/adapters/identity.py#L39)，不签发个人登录令牌。该上下文不能证明具体用户提过问题。无令牌绑定不提供业务写入能力。
2. [GET /api/v1/socai2/cases/{case_id}/war-room](../../services/api/investigation_http/external_routes/cases.py#L127) → [CaseOperations](../../services/api/investigation_http/ports.py#L46) → [CaseBackend](../../services/api/investigation_http/adapters/services.py#L52) → [CaseService.read_investigation_war_room](../../services/api/app/socai2/case_service.py#L336)。[依赖注入](../../services/api/investigation_http/dependencies.py#L30)经 [cases(method)](../../services/api/investigation_http/adapters/services.py#L87)选取 GET 读会话。传 `tenant_id, case_id, sequence?, since_sequence?`，同一[可重复读的只读事务](../../services/api/app/socai2/baseline_service.py#L20)先核对案件，再 `read_memory(on_change=projection.observe) → WarRoomProjection.finish`。平台、原生、服务和库的检查分别见 [04](../operations/evidence/investigation-v2-site-20261212-01/04.md)、[05](../operations/evidence/investigation-v2-site-20261212-01/05.md)、[06](../operations/evidence/investigation-v2-site-20261212-01/06.md)。
3. 返回 `WarRoom(case_id, since_sequence, sequence, counts, handover, questions, changes)`。区间为 `(since_sequence, sequence]`。终点正整数，省略取最新。显式起点 0 从头看，省略则取**最后一条非分派变化之前最近的正式回答**，没有则从头。尾部连续改派不会遮掉上一段业务变化。该起点全案共享，未保存个人已读游标。
4. `workbench-api.ts` 核对同案、完整序号、统计和交接引用后才交页面。有效空案的起止、计数均为零，集合和交接索引为空。非空案起止相同仍有当时题目。案或终点不存在为 404，历史损坏为 409，区间或参数不合法为 422，不可用为 503。请求失败、串案、缺序号或断引用应报错并允许重试，不展示假空态。

| 页面信息 | [投影的真实来源](../../services/api/app/socai2/investigation_war_room.py#L118) |
| --- | --- |
| 原题、变化前后、目前依据 | `origin_sequence, text, proposition` 来自登记。`before` 取区间起点，当时未登记为 null。`current.status` 有答时用 `verdict`，否则用 `applicability`。正反证、其他解释、限制、分歧与 `change_reason` 只取当前正式答复。暂停后只保留旧答位置，按 `previous_answer_sequence` 查当时状态 |
| 每次变化的作者、原因、范围 | `changes[]` 来自各次提交的序号、时间、`actor_id / service_name` 及 `affected_question_ids`。`reason` 在登记时取命题，答复时优先取确认理由、否则取改判说明，更正时取更正理由。其他种类依据 `incident_id, added_count, assignee_id` 等实际字段显示，不能补写原因 |
| 同题方向改变与否 | `answer_change` 按同题相邻正式答复比较为 `first / same_verdict / changed_verdict`，可跨区间和暂停阶段。它比较命题判断方向，不能据此断定原文未变，也不代表模型逐字段异议已核实 |
| 交接与分派 | `handover.progress_sequences` 索引非分派变化，`assignment_sequences` 索引分派。`affected_question_ids` 只汇总业务变化，按登记顺序去重。题内 `change_sequences` 仍含分派。`counts.added_alerts` 按区间内实际新增批次求和，不能乘受影响题数 |
| 下一步与待跟进 | `action_required` 来自待复核、未答、未决，或仍有原因、下一步、争议。`followup_question_ids` 先列待复核，再列未答和未决，再列其他仍需跟进的题，同组按登记顺序。区间之前的未完事项仍可见，未分配单独计数 |

**能追溯到哪一层。** `RoomQuestion` 有登记序号，无完整原轮 ID、原题键、C1 工件号、原始提问人字段或每版答复的确认链。需从对应历史变化或内部 `QuestionMemory.origin / AnswerVersion` 核实。默认区间未必含 `opened`。`RoomChange.added_count` 只给数量，成员明细按同案同序号查 `CaseMemory.inflows[].added`。案件当前判断从 `current_assessment.sources` 及原结果采用关系读取，人工任务以任务版本为准。影响、处置和效果须另有依据。

[4177 冻结查阅](../operations/processing_audit_memory_data.py#L354)从导出重放同一投影，保留候选、复核和前后对照。它反映导出时点，正式产品直接读本机服务。当前 GET 未提供聊天、写入、个人已读或实时推送。

## 调查图谱和阶段报告

### 产品的四个只读场景

[02 接线与验收](../operations/evidence/investigation-v2-site-20261212-01/02.md)保留 `/cases/:caseId/attack` 及 `run` 旧链。`CaseGraph.tsx` 选择场景，War Room 的 `BasisLink` 用同案 `question_id` 构造跳转。下表是当前组件调用范围。常驻站已加载对应构建，非空同案读回仍待验证。

| 场景 | 输入及已有读取 | 允许展示的关系和边界 |
| --- | --- | --- |
| 查依据 `scene=basis&qid=…` | `CaseGraphRoom` 复用同案 War Room，按案内题号精确定位，有效答复读 `support / counter` | 按用途、告警、原件、版次、路径、角色分别定位。未选题让人选择，错题不切到其他题，待核不画旧线。可看引用位置，尚未直接展开原值或实时验证原件 |
| 看关系 `scene=relations` | 默认场景。无指定轮次先 [GET /cases/{case_id}/exploration](../../services/api/investigation_http/external_routes/exploration_state.py#L44) 读已存探索，有效空快照再读 `/exploration-base`。指定 `run` 时直接用 `run_id` 读原轮底图 | 分清成员底图、已完成调查原图和保存时快照，核对 `graph_state, graph_artifact_id, scope_revision, sources, delivery_state`。对象、记录或绑定缺失时可能只有告警节点。同案、同名、时间相近均不足以连线 |
| 看变化 `scene=changes` | `CaseGraphRoom` 用 `handover` 定位 `questions[].before/current` 和 `changes[]` | 列出起止状态、逐次答复比较、暂停、分派和跟进。一次变更即使没影响题也保留。仅凭记忆序号不能比较两张活动图 |
| 找线索 `scene=clues` | `CaseGraphClues → explorationApi.candidates`，主动切入才 [GET /cases/{case_id}/exploration-candidates](../../services/api/investigation_http/external_routes/exploration.py#L22)，当前从本案起查。底层可选互斥 `alert_id / object_id`、成对时间边界及分页 | `matches.seed / candidate / basis` 保留两端原对象、版本、路径及匹配理由。须用真实原对象号，图节点号或字段路径不可代用。候选不作行为方向、因果或入案证明，不自动调用保存、纳入或写题 |

### 内部报告已经能做什么

- `prepare_investigation_stage_report(StageReportRequest(operation_key, run_id, context_artifact_id, expected_sequence), actor=…)` 在案锁内核对全案目录、已登记问题、记忆位置、成员和当前原件，保存[草稿索引](../../services/api/app/socai2/investigation_stage_report_store.py#L43)，返回 `report_id, sequence, scope_revision`。`read_investigation_stage_report(report_id)` 以原序号和原目录重建 `StageReportDraft` 并核对摘要。成员按支持、反证、已核及待核用途分别列出，旧稿保留，不自动发布。
- `read_investigation_report_evidence(report_id)` 返回 [ReportEvidence](../../services/api/app/socai2/investigation_report_evidence.py#L28)，列题版、答复序号、方法、实际取材轮次、范围、逐字段方向和来源角色。`expand_investigation_report_evidence(report_id, FieldRef)` 按各题实际取材版核原字段。`read_investigation_report_entities(report_id)` 只还原[已有引用的对象属性](../../services/api/app/socai2/investigation_report_entities.py#L21)，区分设备、用户、进程、文件和端点，缺失项单列。一个属性被引用不能扩成整个实体或整段因果已证实。

### 仍属设计的组合查询

[拟议图谱接口](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/investigation-graph.md#拟议内部调用)先做 `read_report_question_graph(report_id, question_id)`，用同份报告的题答、正反用途、原版字段和对象属性生成一题视图。用更正前后的两份报告验证旧稿可查、新稿受影响题暂停、同字段跨题用途不串、读取前后记录不变。其次才接 `read_current_question_graph` 的当前时效核对和 `read_graph_changes` 的变化原件，再由 `read_activity_graph` 核 C1 范围、C4 观察、C5 原图及配对来源，最后按需展开候选。活动关系须有同一记录的明确两端、类型、时间依据和来源，活动发生时间与系统知悉时间分开。缺少绑定时保留缺口，不能把图上的邻接或历史相似关系送回模型当成新事实。

## 已有证据能证明到哪一步

以下只引用已有工程验收及其调用位置。脚本即使调用真实服务方法、真实 PostgreSQL 或本机模型，插入题目、选择判断、确认和改派的主体仍要按脚本逐步识别。

| 路径 | 调用与已验范围 | 尚不能据此认定 |
| --- | --- | --- |
| 冻结目录与案内保存 | [目录](../operations/evidence/investigation-catalog-20261212-01/postgres.md)、[隔离库保存与读回](../operations/evidence/investigation-memory-20261212-01/README.md)验证历史、幂等、分配与更正。合成案 scenario.py（本机留存 `../operations/evidence/investigation-answers-20261212-01/scenario.py`） 先显式 `OpenQuestion`、WriteAnswer（本机留存 `../operations/evidence/investigation-answers-20261212-01/scenario.py`），再取材并调用模型（本机留存 `../operations/evidence/investigation-answers-20261212-01/scenario.py`） | 屏幕已有原答不能推断模型写了首答，也不能推断常规建案已自动登记 |
| 入案、更正与跨轮 | [跟随](../operations/evidence/investigation-inflow-20261212-01/README.md)、[自动检查](../operations/evidence/investigation-inflow-auto-20261212-01/README.md)、[复核](../operations/evidence/investigation-recheck-20261212-01/README.md)、[换版](../operations/evidence/investigation-revision-20261212-01/README.md)和[替代](../operations/evidence/investigation-replacement-20261212-01/README.md)使用隔离库核对内部分支。增量脚本（本机留存 `../operations/evidence/investigation-incremental-20261212-01/verify.py`） 显式引入成员并调用跟随 | 不能证明常驻消费、真实连续入流、自动复答或所有更正均即时传播 |
| 取材与答题质量 | [两路取材](../operations/evidence/investigation-context-20261212-01/README.md)已验证必核依据与回查。[单包首答](../operations/evidence/investigation-answers-20261212-01/README.md)有候选和退回，[补核](../operations/evidence/investigation-followup-20261212-01/README.md)后仍有方向异议。[固定题刷新](../operations/evidence/investigation-hindsight-20261212-01/README.md)已核字段和来源，历史原记录与离线复核分列 | 结构齐全不能推出正文正确。真实分歧及旧快照的配置身份缺口见[问题清单](current-issues.md#调查-v2-hindsight-结构化题答未完成)，原失败保留 |
| 分包、增量与压缩 | [同题分批](../operations/evidence/investigation-batches-20261212-01/README.md)替身能综合，本机模型发生方向分歧，综合未执行。[增量续查](../operations/evidence/investigation-incremental-20261212-01/README.md)和[综合压缩](../operations/evidence/investigation-compression-20261212-01/README.md)验证替身、复用来源与按原版展开 | 真实模型增量综合、跨题依赖与方向质量仍未验。不能把未发起写成综合完成 |
| 正式答复与交班 | 模拟人工复核（本机留存 `../operations/evidence/investigation-directions-20261212-01/verify.py`）、候选确认（本机留存 `../operations/evidence/investigation-confirm-20261212-01/confirm.py`）和改派（本机留存 `../operations/evidence/investigation-war-room-20261212-01/room.py`）分别构造内部命令。[交接](../operations/evidence/investigation-handover-20261212-01/README.md)验证程序生成的对照、待跟进及顺序 | 模拟未决无法解决真实方向争议。内部写入可读不能证明产品已有操作入口 |
| 读取和报告 | [历史产品联调](../operations/evidence/investigation-war-room-http-20261212-01/README.md)用合成登录和隔离库验证两层 HTTP、同案回读、刷新和定位，旧合同差异保留。[阶段稿](../operations/evidence/investigation-stage-report-20261212-01/README.md)、[证据](../operations/evidence/investigation-report-evidence-20261212-01/README.md)和[实体](../operations/evidence/investigation-report-entities-20261212-01/README.md)核对更正前后两版 | 不能据此宣称本轮真实同案贯通、已上线组合图、已采用整案结论或完成发布 |

### 本轮读链的直接验收

1. 由 00 通过真实登录核对本机站点、案件列表与同案身份。平台映射、原生上下文和原库读回各按本批回执核验。列表无可选案件时记录到列表，未进入的详情、War Room 及图谱保留未验。已有案但零记忆是另外一种分支。
2. 有可读案件后，[06 的 check_case](../../deploy/local-investigation/product/service/check.py#L240)可直接比对同案目录、详情、记忆、War Room 和图谱。它是独立只读核对脚本，只有选到案件才进入该分支。再由 00 在相同记忆位置核对服务、原生 GET、平台 GET 和界面。核案号、比较区间、题号、条目顺序、起止状态、分派索引、当前证据和下一步。重读不产生新记忆，切案不串案。区间无变化、确实无记录、缺号和读取失败分别验收。
3. 从 War Room 按原题打开图谱，核当前正反引用、旧答暂停、改派单列、原底图及候选。没有题、有效答复或对象时说明哪个条件未具备。没有匹配不补线。已有的合成演练、组件替身和 4177 回放单列。

<a id="建议先解决的第一个写入问题"></a>

## 首题与续查验收

[内部合同与验收步骤](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/opening-goal.md)和[本机实跑记录](../operations/evidence/investigation-opening-20261212-01/README.md)覆盖从 Kafka 到同案复核。首题仅登记一次。`goal_id` 关联原建案操作，首条记忆保留原提交人、案件、题键、范围及 C1 来源。相同意图沿用原回执。重查使用 `question_continuation` 建立两轮引用，复核继续写原题号。无目标、预检或准备回滚不产生假题。

**当前重点为调查 V2 与记忆服务。** [按待核变化接续原题](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/pending-continuation.md)把新一轮查哪道已登记的问题交给调查服务。新增成员实际入案或已引用的原件换版且影响原题时，旧答暂停，原题、上一答和待核来源都保留。新轮未显式选题时，系统匹配原题、核对材料并记录阻断原因。原内部用例可按案号、轮次和操作号发起待核取材与分析。前版显式发起依赖已完成任务。当前执行器已在补查后、整案最终综合前发起，[本机同案](../../docs/operations/evidence/investigation-v2-inrun-20261213-01/07-run.md)两轮均已读回。模型只出候选，显式复核后才更新正式答复。

**产品只读交接。** 原版 4188 可查看原题与变化。[整案首屏与同题对照](../operations/evidence/investigation-war-room-live-20261213-01/02-ui.md#直接验证)已过直接验证，[新版 4188 Web 已部署](../operations/evidence/investigation-war-room-live-20261213-01/03-web.md#实际读回)。[原题对比与历史依据](v2-case-design.md#怎样对照同一题的两次答复)已通过[桌面及窄屏同案验证](../operations/evidence/investigation-war-room-live-20261213-01/02-live.md#真实浏览器核验)。原版记录当时的暂停，新版从复答后按号回看。升级目标是可选的内部输入，普通升级仍可不登记目标。新轮接续依赖已经登记的题，不能凭空生成首题。自由提问、候选核对、正式答复及改派保留在[产品问题清单](current-issues.md#调查-v2-产品问题)。
