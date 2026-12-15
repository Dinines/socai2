# War Room · 案内记忆查阅与人工办理

## 平台调查专用的本人授权

适用于 [21 同源受信平台](../specs/investigation-runtime/spec.md#requirement-调查专用办理人必须按有效账号和目标租户唯一绑定)。仅把经确认的现有启用平台登录人与在目标调查租户已启用的业务操作者一对一对应。部署前逐一核平台账户、原生上下文、原生本人绑定、Q04 目录与同源路由。办理人不必是目录内的可分配负责人。

- **配置与拒绝。** 可选 `SPIRITHUB_SOC_HTTP_CASE_ACTOR_FILE` 指向绝对路径的只读私有文件，权限为 `0600`，仅含 `local_user_id`、`tenant_id`、`upstream_user_id` 三个非空 UUID。旧来源、用户、登录令牌和全局租户均保持原状。新增文件只在既有固定同源受信平台显式选择三组专用办理时使用。登录账号还须存在于旧映射，原生办理租户与用户分别对应其实际 `tenant_id`、`actor_id`。不按人名匹配，不自动将目录人员映射为操作者。其他账号不借用此映射。
- **适用路径。** `SocBridge` 只在上节三组办理及对应的身份读回使用专用映射。其他路由使用原有登录与转发逻辑。Q04、案件列表、详情与原题读取均沿同一原生站点，负责人筛选仍取平台 UUID。新模式在办案办理前核同案 `actions` 中目标租户、操作者、当前案件及有效本人选项，常规办理复用已读的同次结果。回复、任务、改判及采用保留同案 `replies` 和原有回执检查。结案的 `actions` 按合同不列办理人，只有原生明确允许的后续人工任务沿已有回复身份与任务版本继续，不能据此开放其他操作。
- **审计。** 沿用平台既有 `request_id` 与审计服务。出站写前核审计入口和请求标识。根据回执记实际平台登录人、案号、操作名称与操作键、原生租户和操作者，不记理由、正文、凭据和返回内容。失败和未知不能记作成功，403 沿平台既有拒绝记录，不重复记账。写后审计保存失败按提交待核提示，保留原操作键回读，不自动补交。
- **验收。** 隔离平台及调查库采用旧绑定与实际办理租户不同的场景。核私有配置、原登录权限与同源限制、本人及他人拒绝、在办和结案条件、平台审计和原生写入回读。无专用文件的旧模式、告警等其他入口和直接改派合同保持。切换前后另核正式站点映射与版本，不在真实案件上代办。

## 已有受信平台接入人工办理

与 [受信 C173 旧路径](../specs/socai2-investigation-data/spec.md#scenario-shared-platform-requests-use-the-configured-trusted-c173-origin) 共存。旧环境已有 `SPIRITHUB_SOC_HTTP_TRUSTED_ORIGIN`，本地只开受信读取时则无此项。两种环境分别明确选择 `SPIRITHUB_SOC_HTTP_WAR_ROOM_WRITE_ORIGIN`、`SPIRITHUB_SOC_HTTP_CASE_REVIEW_WRITE_ORIGIN`、`SPIRITHUB_SOC_HTTP_CASE_TASK_WRITE_ORIGIN`，缺省保持既有行为。每项只能等于当前 `SPIRITHUB_SOC_HTTP_BASE_URL` 并要求 `SPIRITHUB_SOC_HTTP_TRUSTED_READS`。旧受信来源不能换站或缺令牌。原仅受信读模式中带令牌的原任务写仍走原认证方式。

1. `SocBridge.__init__` 校验受信来源、独立开关和绑定。旧全局模式固定来源及绑定内的令牌要求保留，专用办理不替其他注册操作开通权限。
2. `SocBridge.request` 在原平台权限验证后按精确路径分发。War Room 由 `_war_room_request` 进入动作或回应，人工判断与采用由 `_case_review` 处理，已显式开启的原生人工任务在既有同源环境也进入 `_case_task`。不得经通用转发绕过。每次写前用原同案 actions 或 replies 检查操作者与租户，沿原合同校验回执。未知结果不代重试。
3. 发布前对照平台启用用户、现有绑定、原生固定业务上下文。人员目录投影与办理主体单独核。存在不符时停止关联写入并登记，须按获准范围解决，不能凭账号名或单一绑定自动映射。保留旧配置回退和其他服务。无新增告警接口、字段或数据迁移。

## 同案对照人工判断、复核题内分歧与查阅阶段稿

`investigation-v2-parallel-20261215-01` · [范围](../design.md#事件综合和调查记忆的四条验收路径) · [步骤](implementation-plan.md#四条路径的直接验证与联合装载) · [原题办理](direction-review.md) · [阶段稿](stage-report.md)

分析员进入本案后先看当前整案判断。原题卡上可见哪些字段与 Hindsight 刷新意见不同，逐项复核只产生新题答。阶段稿供回顾冻结时点，不改变当前题答、采用指针和发布状态。三者的权限、来源、状态与时间各自显示。无论哪个独立查询失败，原题、办理、回复和整案判断都仍可用。保持原告警、事件和普通候选接口。

### 本批接口交接

原生与平台同路由，`W=/api/v1/socai2/cases/{case_id}/war-room`。下列字段都必有，`?` 只表示值可空。各 `*_id`、`operation_key` 为 UUID，`*_at` 为带时区日期时间，版本、版次、记忆序号为正整数，页首 `sequence` 可以为零。文本非空白，空集合返回 `[]`。沿用 [BoundField 和 ActionReceipt](../../../../docs/integration/case-war-room-actions.openapi.json) 的字段、约束及错误响应。字段引用只有 `alert_id, material_id, revision, path, role`，不随页下发叶值、模型原答、内部工件或操作参数。平台只转发合同白名单，写前沿原 `W/actions` 核同案、租户和当前办理人。浏览器不提交身份、刷新来源、证据引用或旧判断。

1. `GET W/direction-reviews[?question_id=UUID]` → `DirectionReviewPage{case_id,sequence,questions:DirectionQuestion[]}`。按案读取一次并按题匹配，无关题可省略。指定本案现存原题必返且仅返该题，包括无分歧时；跨案或找不到指定对象返回 404。只有本案当前题版、原刷新与依据仍有效且可完整核验的选项可办理。
   - `DirectionQuestion{question_id,version,options:DirectionReviewOption[],reviews:DirectionReviewRecord[],unavailable_reason:code?}`。正常可选或通常无分歧时为 null。无分歧的 `options=[]`，既往复核仍返回。仅在有分歧却没有可用选项、或原题无来源时返回一个稳定短码。页面按下表显示中文，始终只读，不能以历史办理。若有其他可用选项，仅返回已通过校验的选项，短码置空。

     | 短码 | 对应情况与页面说明 |
     | --- | --- |
     | `case_closed` | 案件已结案，仅可查阅 |
     | `source_unavailable` | 原题没有可核对的刷新来源，不虚构轮次 |
     | `memory_dispute_ineligible` | 刷新结果未满足完整复核条件 |
     | `memory_dispute_invalid` | 无法核实刷新原件与争议字段的对应关系 |
     | `memory_dispute_stale` | 原题或刷新版本已变化，旧分歧不能继续办理 |
     | `memory_material_changed` | 依据已更正、撤回或换版，须按最新材料核对 |

   - `DirectionReviewOption{option_id,run_id,prior_answer_sequence,prior_answer,items:DirectionReviewItem[],retained_support:BoundField[],retained_counter:BoundField[]}`。原答为非空**文本**，原序号与原轮供核对。未争议的有效支持、反证只读保留。`items` 非空且 `ref` 唯一。每项 `{ref:text,field:BoundField,prior_direction,model_direction,model_reason:text}`。原方向为 `support|counter`，模型方向及人工方向为 `support|counter|context|unknown`。
   - `DirectionReviewRecord{sequence,version,actor_id,recorded_at,option,decisions,verdict,answer,change_reason,gaps,next_step}`。序号和题版为写后值，`option` 是当时的 `DirectionReviewOption`。历史只读，即使字段后来失效也不能从旧记录再提交。
2. `POST W/questions/{question_id}/direction-reviews` → 200 `ActionReceipt{case_id,question_id,operation_key,sequence}`。仅收 `DirectionReviewBody{operation_key,option_id,expected_version,decisions:DirectionChoice[],verdict,answer:text,change_reason:text,gaps:text[],next_step:text?}`。每项 `DirectionChoice{ref:text,direction,reason:text}` 恰好覆盖一个争议项，无默认方向或结论。结论为 `supported|refuted|unresolved`。任一次暂不决定要求未决，未决必须列出缺口与下一步。取消不写。人工明确提交时原生按案锁重验选项、来源与题版并绑定正反依据，复用 `ReviewDirections`。同键同意图只写一次。
   - 收到回执后核案、题和操作键，再按题 GET，核对应序号、题版、来源和实际人工决定后刷新本案。结果未知或读回失败时标明尚未核实，禁止自动重发，先刷新原题和复核历史查证。409、切换案件、题版、选项或依据变动后清空选择，重新取数并明确重选，旧输入不套到新题或新来源。
3. `GET W/stage-reports[?report_id=UUID]` → `StageReportPage{case_id,reports:StageReportSummary[],report:StageReportView?}`。`StageReportSummary{report_id,run_id,sequence,scope_revision,captured_at}` 按冻结时间从近到远，平时点用稳定顺序。默认最近一份，未保存时返回 `[]` 与 `null`。指定稿不属本案或不存在返回 404，绝不回退到别稿。`StageReportView` 包含同一索引字段及 `publication:"draft",questions:StageQuestionView[]`。每题为 `{question_id,version,proposition:text,status,answer_sequence:integer?,answer:text?,support:BoundField[],counter:BoundField[],gaps:text[],pending_reasons:text[],next_step:text?}`。状态为上述三种结论或 `unanswered|needs_review`。无答不补当前答复。页面只提供切稿与关闭。

本机临时联调结构在 `.local/validation/investigation-v2-parallel-20261215-01/02/contract-preview.json`。原生负责人导出三条真实路由引用闭包到 `docs/integration/case-war-room-reviews.openapi.json`。02 仅以实际合同同步平台、生成 Web 类型并核差异，临时结构不装载。

### 02 实施及直接验收

1. 严格校验后，先以同案人工版本和更新的模型结果验证原有比较、保留、预览、显式采用、板面重读和过期拒绝。核方向、正文、范围、限制及出处。预览、保留和退出不得改当前指针。仅在缺项时补接原有接口。
2. 按冻结合同以替身分别验平台固定路由、身份与过滤参数，再验题卡分歧发现、保留反证、逐项选择、理由、明确未决、取消、旧版、提交回读和历史。缺项、错案、未知结果不当作成功。无分歧与服务不可用明确区分。原有自由题没有轮次或依据时显示真实不可用原因。
3. 阶段稿验无稿、最近及指定旧稿、无答、越案或失效、切案清空。核只发读请求。依赖原生导出后核合同差异、生成类型、定向测试，再同隔离库及插件替身联查两条读取与一次完整复核，记录原生、平台、页面各自通过边界。仅在另获本机装载安排后与 07 核清单、兼容次序、空闲状态与只读验收。不动用户案件、模型配置或共享站。

## 从案件列表读回改判和案件等级

`investigation-v2-case-list-20261215-01` · [工作区增量](../specs/socai2-case-investigation-workspace/spec.md#requirement-案件卡片显示案件等级分类及当前整案判断) · [原桌面查阅范围](../../../../docs/operations/evidence/investigation-v2-desktop-audit-20261214-01/02.md) · [原站点加载边界](../../../../docs/operations/evidence/investigation-v2-site-20261212-01/03.md)

分析员在案件资料调整分类或等级、在 War Room 改判后，回到 `/cases` 左侧即可分辨处理状态、案件等级、优先级、分类与当前整案判断的来源和结果。路由使用 SpiritHub 的 `CaseWorkbenchList → CaseDossierCard`。右侧 `CaseDossierPane` 复用判定取值规则。未挂载的旧 `SocCaseListPage`、切案和关联对象选择器、导出、分诊、事件、存储及改判写入规则均不变。

| 列表行数据 | 显示与边界 |
| --- | --- |
| `case.severity` | 案件等级用中文明确显示，危急、高、中、低、信息沿用案件快捷筛选。缺项显示未记录。保留 `casePriority(case)` 独立输出的 P 分值，不由分值、事件、告警或本轮意见推算案件等级 |
| `case.classification` | 分类使用案件资料中的真实威胁、信息性、误报，未设置显示未分类。分类与当前判断即使不同也各自保留 |
| `case.current_assessment_id` 和 `page_data.assessment` | 核对同一判断编号、来源和有效性。人工只读 `human_verdict`，AI 只读服务按唯一采用结果投影的 `business_verdict`。不取正文、旧判断、待采用结果或最新一轮填空。系统说明、历史无结构判定、无当前判断、版本无法核对及未记录判定分别表达 |
| 原卡片其他字段 | 处理状态、运行中、执行结果未知、成员范围变化、负责人、活跃告警与总数、待办、期限及更新时间沿原逻辑。保留原选择、筛选、分页与排序机制。紧凑横排，窄列允许分组换行 |

**调用与验证顺序**

1. 03 对照 E02 `GET /api/v1/socai2/cases` 的 [CaseQueueItem](../../../../services/api/app/socai2/case_contracts.py#L306)、[原生读取](../../../../services/api/app/socai2/case_reader.py#L240)、[AssessmentPageView](../../../../services/api/app/socai2/case_data_contracts.py#L126) 和[采用校验](../../../../services/api/app/socai2/case_assessment_sources.py#L26)。核实原生字段经桥按原义传递，平台契约、生成类型仅同步原生已有的可空 `human_verdict`、`previous_assessment_id`。以字段及同源只读比较核实实际结果，缺字段须显式登记，静态类型缺项不能推出实际响应丢失。
2. 02 在原列表的 `workbenchApi.cases → useInfiniteTableQuery` 已取行上展示。不为每行请求详情。管理保存使用现有 `useWorkbenchWrite` 刷新。War Room 人工改判与采用 AI 在原版号和保存回执核对成功后，`CaseReviewForm.publish` 同步使案件列表和该案队列摘要缓存失效。活动查询重取，已离开的列表在返回时按原条件重读。提交失败、关闭预览或回读未核对均不以表单值替换列表。
   - 仅点击已有「刷新」时，沿原本人目录检查和筛选分页读取 E02。通过 [人工或 AI 采用](../../../../services/api/app/socai2/case_adoption.py#L176)和[分类保存](../../../../services/api/app/socai2/case_data.py#L388)维护的 `case.row_version` 比较同案新行和右卷宗缓存。仍打开的该案详情版本落后时，按原详情键只重读这一份。列表失败、未命中、版本未升或已离开均不新增请求。不加消息、轮询或整页重载。
   - 直接验证以同一筛选、同一选中案依次手动刷新。第一次同版只更新列表，第二次列表返回新等级、分类和改判版本后，右侧同案详情只重读一次。两侧读回新判定，其他行不请求详情。现有管理保存、War Room 返回列表和普通浏览器刷新继续按原入口读取。
3. 02 使用合成合同的组件测试核对两案不同判断、人工与 AI 互斥、空态、分数与等级独立、管理及改判回读、筛选选中和既有运行信号。核对请求数量与窄列排版并运行前端类型检查。与 03 的类型同步可并行，最终以同步后版本复核。任何失败只修该路径。
4. 在本批记录分开保存平台核对与前端验证。协调装载后，由本机 4188 同源只读核对已存案件列表及对应详情的等级、分类与已采用判断，记录匹配结果和未覆盖分支。无现场对应状态时保留测试边界，不修改用户案件，不新增调查或模型执行。CLI 校验不能替代画面读回。

### 案件卡片的本机装载范围及读回

本次仅涉及本机 4188 的 Web 静态页和平台 API 已有容器中的契约缓存。原生调查服务、调度器、数据库和其他容器保持现状，不发布到 21。沿用本机现役配置，保存改前版本、构建输入和可回退的原件。

1. 03 先证明平台运行中的 OpenAPI 仍缺两项，核对上批装载源码清单，运行代码中只允许 `backend/src/spirithub/soc/bridge_contract.json` 增加对应字段。确认原镜像、配置和非合同业务源码同版且平台空闲，再定向重载[本机平台](../../../../deploy/local-investigation/product/platform/compose.yaml)的 `platform-api` 原容器。不得借此切换其他服务。核容器身份与健康，直连平台读取 `/openapi.json` 验证仅 `Socai2AssessmentPageView` 新增两项，08 核 4188 同源 E02 与原生已有投影一致。若条件不符则保留原站，若重载验证失败则先恢复本步原合同及服务状态。
2. 02 核对最终生成类型、定向测试与七份 Web 文件改前改后清单。07 对照旧站输入，Web 源码差集仅含 02 的七份和 03 的 `live.ts`。按[既有本机 Web 装载入口](../../../../deploy/local-investigation/product/web/README.md)离线构建，核制品、入口及等级与判断标记，仅切换该静态站，核对原代理与其他服务不变。失败时按本批改前记录恢复原静态站。
3. 在同源站点只读对照队列、当前卷宗及同案详情，确认手动刷新和重新进入均能回查已存信息。分别保留合成覆盖、现场可见状态与未验分支。证据按 `docs/operations/evidence/investigation-v2-case-list-20261215-01/` 的 02、03 和实际装载记录归档，不放业务正文或原始页面。

## 前批装载记录

**本机 4188 已装载并只读验收。** 从[案件列表](http://127.0.0.1:4188/cases)进入「War Room → 原题 → 复核候选答复」。有逐条反馈记录时，可查看模型取舍、理由及对该题的影响，再点「查看原反馈」核对当时的任务修订。没有记录时不显示这一段。人工任务与 AI 调查任务链接已分别核对。[两案实证及未验边界](../../../../docs/operations/evidence/investigation-v2-continuity-20261214-01/02.md#人工任务链接修正与最终读回)。

**本机 4188 上一版**见[实际加载和验证边界](../../../../docs/operations/evidence/investigation-v2-p0-live-20261214-01/02-live.md)。从[案件列表](http://127.0.0.1:4188/cases)进入在办案件的 War Room，当前判断旁可「修改整案判断」，核实记录中可「补充核实情况」。从目录提问可留空下一步，按题查看调查进度、回应和候选。本轮「调查问题与来源 → 提出问题」可直接登记，题下可点「交给人核实」。[本轮操作与验收范围](../../../../docs/operations/evidence/investigation-v2-manual-questions-20261214-01/README.md)分列隔离验收与实际装配。

## 桌面调查的状态刷新与回看

[桌面步骤](implementation-plan.md#桌面案件调查操作审计与复验)只改现有产品入口。SpiritHub Web 从案件列表进入同案工作台，平台 `soc/bridge.py` 用原有映射读取 `/api/v1/socai2/cases`。下表省略此公共前缀，`C` 表示 `/{case_id}`。不新增路由、字段或落库记录。[本机 4188 三案只读复测](../../../../docs/operations/evidence/investigation-v2-desktop-audit-20261214-01/README.md)于 2026-12-15 完成。同标签返回保留列表筛选。跨标签核反馈修订和原题定位，没有验证跨标签携带列表筛选。实案预览后关页，取消和写操作按[组件范围](../../../../docs/operations/evidence/investigation-v2-desktop-audit-20261214-01/02.md#按路径核对)核验。

| 意图 | 读取或动作 | 页面核对 |
| --- | --- | --- |
| 在列表、案头和概览看进展 | [列表、详情](../../../../services/api/investigation_http/external_routes/cases.py)的 `baseline_records[].run`、`start_eligibility`。按[保存查询](../../../../services/api/app/socai2/case_reader.py#L219)可能同时返回多个旧轮 | `running` 才显示运行指示。未知用中性「执行结果未知」及原轮入口，不占用真实在途任务的位置。`pending_update` 按可启动条件展示。无进行中任务不等于无历史，空的结束时间不推断正在运行，执行未知时不能把读回时刻与开始时刻之差当最终用时 |
| 辨认判断与原轮 | `C.current_assessment`、[历史](../../../../services/api/app/socai2/case_reader.py#L316)的 `run` 与可空 `result`、[指定轮目录](../../../../services/api/investigation_http/case_investigation_contracts.py)与过程 | 看进度用 `investigations?run=…&view=process`，看结果再传经核实的结果号。按[实际来源](../../../../services/api/app/socai2/case_assessment_sources.py)核非空、同案同轮真实模型结果和唯一有效采用关系。人工引用、任务修订、工件与缺失结果均不标成已采用模型结果。无当前判断与部分交付可同时成立。未知用量保持未知 |
| 复查原题及任务 | `C/war-room`、[办理选项](../../../../services/api/app/socai2/investigation_war_room_actions.py#L38)、原题、关联任务与当次修订、[图谱](investigation-graph.md#产品页入口和题目来源) | 保留原题和版本语义，`qid`、`scene`、`originTask` 依入口传递。`tasks` 页的 `task` 和 `revision` 指人工任务与修订，不能串为 AI 调查任务。无匹配时说明缺口，不能用别题、当前修订或临近轮替代 |
| 刷新与返回 | `CaseWorkbenchDetail.refreshCase` 和当前激活的同案、指定轮查询。用已有 `caseListSearch` 保留筛选和排序 | 切页签、选择原轮、从任务看原题再返回，保留同案必要参数与已有列表状态。刷新覆盖详情和本页可见数据，不取无关人或案，不调用写接口。读取失败给出针对该读取的重新加载，不能引导重新调查 |
| 登记新问题 | `CaseWorkspaceFrame` → 同案 War Room 的 `newQuestion=1` → `CaseRoomActions`。按现有 `investigations.update`、在办、`can_open`、`open_reason`、办理版本与序号检查。显式保存才走 `POST C/war-room/questions` | 顶部「提出调查问题」与 War Room 同功能入口不重复。无可用目录仍能自由提问，沿用提出人为默认跟进人和可选分派。取消回原案、原页签及原定位，不再次弹出。保存回到问题记录，不连发 `investigate`。不可办或读取失败明确显示原因 |
| 遇到旧范围链接 | [对话保留接口](../../../../services/api/investigation_http/external_routes/case_ai.py)只返回 501。沿用已有对象、告警或结果定位，没有带限定范围的可用提问协议 | 不再展示点击必进未开放对话的可用按钮。旧范围链接解释当前限制，并可退回相应来源。不可把限定问题升级成全案登记，不能让未开放 AI 对话与调查问题混用 |

**直接验收。** 逐步用组件检查未知与运行中并存、无判断与已有判断、有无结果及来源不符。再从带筛选的列表查历史过程、切换轮次，回原问题及任务，核页面刷新请求、错修订和返回状态。最后验证顶部入口及受控保存、已结案、只读、取消、无目录和旧范围链接。常驻站只打开、核对和取消。真实提交不属于本轮。桌面实点沿首轮 1366 × 850 和可用的较宽窗口，检查长标题、状态与主要按钮不会互相遮挡，导航与弹窗内容、底部按钮可达。记录实际视口与已走路径，未测不推定通过。

### 对象与证据按需读取

桌面第二步的独立子项。原 `CaseEvidence` 在两种视图都挂载对象查询。`currentCaseObjects` 每次按分页位置先读详情，再查成员告警的对象记录。可见的自动翻页控件会继续读取后续成员，选中对象的关联资产又按成员分别读取。有限游标下的连续请求不能据此称为死循环。首个成员为空时，原空态没有继续加载入口。

1. 仅「按对象」激活时启动对象目录。复用当前案已取得的完整详情，以案号、`scope_revision`、成员及其 `latest_material_id` 约束页身份。逐条核返回的告警与材料。主动刷新、复用失效、范围变化或成员更正时重新核详情并重建对应目录。发现不符、成员列表截断、读取失败不能假报没有对象或混入旧页。保留[原生分页](../../../../services/api/app/socai2/page_reader.py#L311)及共享组件。
2. 未读完时明确标注当前已载入范围，首批为空、连续空页或筛选未命中仍可继续。页位置按成员与该成员的下一页偏移推进，不能因条数不增长就假定已结束。只在当前页按需读取，保留到末页的操作。前一页和关联证据不因翻页丢失。
3. 资产按当前所选对象的关联成员及权限按需读取，按实际对象身份核对，不为不可见、未选择或不适用的对象连续发请求。未读、无匹配和失败分开。桌面多成员时不让重复空资产标签挤占主要证据或挡住翻页。
4. 定向检查首空次有、同一成员多页、全部为空、材料换版、错误后重新读取。以受控组件和实点分别记录详情、对象、资产的请求数及不同成员数。无用户操作时请求应收敛，直接进入「按轮」时对象和资产请求均为零。核显示数量、来源和末项可达，不设会漏掉后续证据的固定上限。

## 在候选答复里核对人工任务反馈

批次 `investigation-v2-continuity-20261214-01`。**第一步已完成本机查询和展示，后续场景分列验收。** [上一批本机验收](../../../../docs/operations/evidence/investigation-v2-war-room-kafka-20261214-02/02.md)已证明原题下有任务结果，候选中有答复和变化原因。[调查服务](../../../../docs/operations/evidence/investigation-v2-war-room-kafka-20261214-02/06.md)另存了模型如何看待每一条反馈。原先分析员需到 4177 核查，现在 4188 用原轮保存的记录补齐展示，无需重跑模型、重写历史或提交正式答复。

### 先看判断，再查当时的反馈

从「案件详情 → War Room → 原问题 → 复核候选答复」进入，复用 `CaseRoomReview.tsx` 的 `CandidateReview`。不另设菜单或新办理动作。

1. 保留顶部「当前情况」与「待确认候选」的对照，展示题级判断、说明、缺口、下一步和截至哪条记忆。切换候选后整段切换，不能混用同题另一轮的反馈。
2. 在对照下方、「候选依据」上方显示「任务反馈对本题的影响」。每项显示「任务反馈 · 第 N 版」、本次模型取舍和「查看原反馈」。下方按「理由」「对答复的影响」显示原文。单项默认展开，多项显示数量并可逐项展开，顺序沿服务返回。手机依次纵排，长文本换行。取舍仅描述这一版候选怎样使用人工陈述，不改变任务状态、正式答复或整案判断。
3. 「查看原反馈」按同案 `/cases/{caseId}/tasks?task={task_id}&revision={task_revision_id}` 打开现有「人工任务版本」抽屉。保留预览页和未提交选择，链接用独立页打开。`CaseTasks.tsx` 按任务和修订直接读取，脱离当前筛选、任务列表页次和历史页次。核对 `TaskView.origin_question_id/origin_question_version` 和 `TaskRevisionView.case_id/task_id/id/revision`，显示该版 `result_text`、`result_scope`、`completed_by`、`completed_at`。当前版另行标识。找不到指定修订或身份不符时提示「无法核对这版反馈」，不自动打开最新版。原题卡片的任务进展继续显示当前任务版，两处用途不同。
4. 保留「候选依据」、逐成员复核、确认理由和原有确认按钮。反馈不作为原始观察，不计入 `required_checks`，不替用户勾选或代填意见。展开、查看原版、取消仅查询。显式确认仍走 `POST W/questions/{question_id}/confirm`，只送 `operation_key, option_id, expected_version, reason, checks`，由服务端重新核验。

### 办理查询增量与来源

`C = /api/v1/socai2/cases/{case_id}`，`W = C/war-room`。仅扩展 [GET W/actions](../../../../services/api/investigation_http/external_routes/cases.py) 的 `WarRoomActions.questions[].candidates[].feedback_checks`。新原生始终返回 `CandidateFeedbackCheck[]`。不增加请求参数、单独候选路由、模型调用、数据库列或新的确认字段。告警、事件及其成员材料合同不变。

| 每条反馈的公开字段 | 类型与约束 | 取值与展示 |
| --- | --- | --- |
| `task_id` | UUID | 本案原题显式委托的人工任务，区别于 `investigation.task_id` 调查执行任务 |
| `task_revision_id` | UUID | 实际入包来源的 `revision_id`，作为原修订链接参数 |
| `revision` | 严格整数，至少 1 | 该修订显示版号，不用它替代修订 UUID、题版或分派版 |
| `decision` | `adopted / partial / pending / not_adopted` 四选一 | 「采纳 / 部分采纳 / 待核实 / 未采纳」，限定于本题候选 |
| `reason` | 非空白字符串 | 模型对该条反馈作此取舍的理由，保留原文 |
| `impact` | 非空白字符串 | 模型说明对本题答复的影响，保留原文 |

**06 原生绑定。** [current_candidate](../../../../services/api/app/socai2/investigation_candidates.py) 先核同租户、同案、原题、题版、轮次和候选来源。沿 [verify_question_additions](../../../../services/api/app/socai2/investigation_task_feedback.py) 核准冻结材料、范围和有效修订。用 `QuestionReview.feedback_checks[].ref` 与该轮 `PreparedContext.sources[review.question].task_feedback[]` 中 `reason=task_feedback` 且 `packets` 非空的来源一一对应。跨包同一条反馈只列一次。由 [candidate_option](../../../../services/api/app/socai2/investigation_war_room_options.py) 输出上表，题号用外层 `question_id`，题版、轮次和记忆位置用该候选 `version/run_id/sequence`。内部引用、工件、材料指纹及整段任务原文不另发。禁止按标题、关键词、任务时间、最新修订或其他题的反馈推断来源。

| 可见条件 | 处理 |
| --- | --- |
| 旧原生响应缺字段，或新端给 `[]` | 缺字段兼容旧端。空数组仅表明此次无可展示的逐条核对记录，可能没有反馈、未入包或旧工件未留记录。两者均省略该段，保留答复、证据和既有复核规则，不能显示为「未采纳」 |
| 已有取舍却缺来源、重复或错题错版 | 原生判无效，排除该候选。无其它合格候选时按原 `candidate_reason=no_candidate` 处理，`memory_candidate_unverified` 显示「本题核查记录不完整，暂不能确认」。不得清空取舍后继续放行 |
| 来源修订或材料已变化、待更正、在查 | 沿 `candidate_stale / revision_pending` 或实际调查状态展示，等待重新读取。不得沿用先前可提交候选。仅整案收尾中断而本题独立成功，仍按下节规则复核 |
| 已返回字段为 `null`、类型错误、取舍非法、缺必填项或同一候选重复修订 | 视为办理响应异常。保留原题只读展示，提示重新读取，不提供基于异常数据的确认，也不把异常转成无记录 |

### 两端对接与本机验收

1. **先冻结原生合同并隔离核验。** 06 按上表生成 [case-war-room-actions.openapi.json](../../../../docs/integration/case-war-room-actions.openapi.json)，对照有取舍、无记录、修订变更和错配不可复核。`GET C/tasks/{task_id}/revisions/{revision_id}` 沿用 [E43](../../../../services/api/investigation_http/external_routes/tasks.py)。不把任务详情拼入整案办理查询。
2. **平台兼容先行。** 现状是 SpiritHub `soc/bridge.py::_war_room_request` 用 `WarRoomContext` 校验同案、租户、受信登录身份和序号后透传选项，未逐个严格解析候选。02 在办理读响应对新增字段存在时严格校验六字段与唯一修订，保留旧端缺字段兼容及其他选项原样传递。身份预检、写指令回放、登录映射、原有权限不变。经 `scripts/sync_socai2_contract.py --war-room-actions` 定向同步 `soc/bridge_contract.json`、`schemas/platform-api.v1.json` 与关联清单，重新生成 `web/src/shared/api/generated/live.ts`，沿 `generated/socai2.ts` 导出。以本轮合同检查生成结果，旧响应缺字段在读取边界处理，不手改生成类型。
3. **页面定向核验。** `room-actions-api.ts` 保留同案序号、题版、分派版、候选轮次核对。验证旧响应、空数组、四种取舍、多候选切换、异常响应、取消不提交、两个宽度和历史版链接。用受控记录让目标修订与任务当前版不同，核抽屉只展开所选历史版。保存原生及平台合同差异、身份校验与转发测试结果、定向组件检查、静态构建及可回退版本指纹，作为本机切换前证据。
4. **本机切换与读回。** 确认窗口、备份与基线后先装兼容旧响应的平台及 Web，再装新原生，核真实装载版本。仅在上一批已有反馈取舍的同案用原登录打开 4188，逐项对照内部保存的取舍、理由、影响与 E43 修订，点「查看原反馈」后返回、取消。以请求记录确认无业务提交、无新模型调用，前后正式答复、原题分派、任务修订和整案判断指针不变。该案若目标修订恰为当前版，只能证明链接准确，历史非当前版由上一步单列证明。切换异常先停止后续切换，按逆序恢复本机原制品并核原入口，保留数据和证据。未授权前不切换，不触碰其他站。

### 本机直验补充：按页签区分任务号

本批首次真实浏览器直验发现，指定人工任务与修订正确返回后，详情顶部又按同一个 `task` 参数误查了 `C/analysis-tasks/{task_id}`。侧栏也会把当前调查任务号带入人工任务页。只修这两个方向的前端参数传递，沿用原有链接和服务端合同。

1. `CaseWorkbenchDetail` 在 `tasks` 页将 `task` 留给 `CaseTasks` 定位人工任务，保留 `revision` 与原题、题版和修订号核对。顶部不读取同号 AI 调查任务。返回其它页签时不传播人工任务号。原题返回仍按 `originTask` 定位。
2. `CaseWorkspaceFrame` 从其他页签进入 `tasks` 时，不复制调查任务的 `task`。其余页签之间的 AI 深链保留原参数和调查任务条，不做轮询猜测或以 404 试探任务类型。
3. 先在真实详情外框中复现错误，再验证双向切换、普通任务直达、指定修订及现有 AI 调查深链。仅更新本机静态 Web，原平台、原生服务及数据库不动。用相同两案、相同登录重查并保存分路由只读记录。验收须见原任务与修订匹配、错误定位无回退、人工号无调查任务请求、AI 号无人工任务请求、无额外 404、无业务写入。保留首次直验记录，复验结果单列。

### 连续调查中各条记录怎样衔接

下表区分现有入口与后续验证。**这些操作不在本次只读复核中执行。** 先让分析员看见任务取舍，再按已有流程分别验收题目变化、人工陈述、整案选择和跟进人变化。不能把一个环节通过计作其他环节也已通过。

| 场景 | 现在如何读写 | 下一步要核清 |
| --- | --- | --- |
| 新材料进入已在查的案件 | `GET W?since_sequence=起点&sequence=终点` 比较左开右闭的案内记忆窗口。按 `changes[].affected_question_ids` 定位原题，对照 `before/current`、`previous_answer_sequence`、`change_reason`、`pending_reasons` 和正反依据。当前窗口再读 `GET W/actions` 的 `investigation` 和候选。`POST W/questions/{question_id}/investigate` 仍只送 `operation_key, expected_version`，返回 202 受理回执 | 按新增材料、登记、受理、实际核查、候选、显式确认分别显示。区分受理时 `accepted_question_version/accepted_scope_revision` 与实际 `question_version/scope_revision/checked_scope`。历史窗口不混入当前办理按钮。部分覆盖显示未核范围，只有合格候选可复核，不能把未核当未决 |
| 直接提供人工说明 | 题下「回应此问题」与「核实记录 → 补充核实情况」走 `POST W/replies`，送 `operation_key, body, target`。题绑定 `kind=question, question_id, version`，整案绑定 `kind=assessment, assessment_id` 并由服务解析判断版。`GET W/replies` 按 `reply_id`、对象、版次、作者、时间回查 | 保存不调用模型、不单独触发周期调查，下一次符合条件的调查核对当时版本、适用范围及实际入包。当前与历史陈述分列。后续若逐条说明回应影响，按回应身份单独核对，不借用 `task_revision_id`，不复制到任务中 |
| 显式交给人核实 | `POST C/tasks` 除原字段外带 `origin_question_id, expected_question_version`，填写动作和执行人。`PUT C/tasks/{task_id}` 带 `expected_scope_revision, expected_row_version`，完成时核 `state=completed, result_text, result_scope`。题卡查看当前修订，候选查看真正入包的修订 | 完成人、任务执行人、提问人和跟进人独立。任务完成不直接确认题答或改判。本步仅核已保存的取舍，旧题版及未入包反馈不得冒充本版采用依据 |
| 人工改判后又有 AI 结果 | 「修改整案判断」走 `POST C/assessments`，带 `operation_key, expected_assessment_id, expected_scope_revision, human_verdict, conclusion, reason`。`GET C/assessments` 按前版指针追溯。读取 `C/history`、`C/runs/{run_id}` 和 `C/results/{result_id}`，显示原人工判断及有效整案 AI 结果的判定、正文、范围、覆盖和缺口 | 保留人工判断，区分最近一轮与此前有效结果。明确「预览采用」才读 `GET C/results/{result_id}/adoption-preview`，核可用性、范围和未完事项。仅「确认采用」调用 `POST C/results/{result_id}/adopt`，带 `operation_key, reason, expected_review_token, acknowledge_pending_work`。另验新一轮真实 AI 不覆盖人工版、取消保持原版、显式采用新增历史版。上批自动采用不能证明此链 |
| 跨人跟进与题目交接 | 从 `GET W/actions` 的 `assignees[]` 选人。登记省略 `assignee_id` 默认真实登录人，`POST W/questions/{question_id}/assign` 送 `operation_key, expected_assignment_version, assignee_id`。回读 `assigned` 事件和 `current.assignment_version/assignee_id` | 现已核本人、清空、分回本人。异人场景须有第二个真实可选人，另验分派版增加、`opened_by` 和题版不变、原答与反馈可回看、任务执行人不跟随改派。缺第二人单列未验，不新增账号、不以清空再分回代替 |

**核查中断的补充文案。** 既有 `investigation.state/stop_reason/gaps` 足以给出以下解释，后续只在原题进度中映射，不增查整案接口。`context_blocked` 表示材料无法组包，`incomplete_coverage` 表示必核材料尚未核全。`final_model_call_reserved / final_model_tokens_reserved / final_model_time_reserved` 分别说明为整案收尾预留调用次数、令牌或时间，本题暂未核完。`model_call_budget_exhausted` 为本轮调用额度不足，`step_not_completed:<n>` 只说明第 n 步未完成，`final_answer_missing` 为未形成完整题答，`prior_model_execution_unknown` 为前序调用结果未知。没有明确记录时不能按步骤序号推断是哪一包，或声称跨包综合已经完成。

## 本题已查与整案收尾的区分

批次 `investigation-v2-war-room-kafka-20261214-02`，按[三项修正与新案真实复测](implementation-plan.md#三项修正与新案真实复测)执行。02 仅处理案件详情中 War Room 当前题的状态和展开进度，使用既有 `W/actions` 结果。复核资格由原生层判定，页面继续核对同题版本、同一轮次和真实候选，不从整案任务失败倒推可复核资格。保留独立的「复核候选答复」操作及显式确认，不生成正式答复或改变当前判断。

| 原生条件 | 页面与直接验收 |
| --- | --- |
| 已核查，`stop_reason=case_finalization_incomplete`，无候选阻断且有本题本版同轮候选 | 默认显示「本题可复核，整案收尾未完成」，保留候选复核入口。展开进度时无原始原因码，可预览后取消，业务提交为零 |
| 未能核实，`stop_reason=memory_candidate_unverified`，`candidate_reason=no_candidate` | 显示「本题核查记录不完整，暂不能确认」，无复核按钮，不提示过期 |
| 真实换版，`candidate_reason=candidate_stale` | 保留候选已过期。运行中显示调查中，不误报可复核、过期或核查不完整 |

先核工作树基线，在不挂载的候选目录验证各状态、同轮候选与旧流程，构建后检查制品。联合装载前复核原文件指纹与实际镜像，在原登录映射和站点配置不变的前提下仅更新本机 Web。核对入口、静态资源、进度与候选实际读取，异常恢复原 Web 镜像。证据见[02 页面修正](../../../../docs/operations/evidence/investigation-v2-war-room-kafka-20261214-02/02-fix.md)。

## 提出问题与人工任务怎样配合

### 本轮原生合同与直接验收

批次 `investigation-v2-manual-questions-20261214-01`。案件根路径为 `/api/v1/socai2/cases/{case_id}`，`W` 为其下 `/war-room`。路由只接业务动作，内核保留记忆命令、冻结及执行，外部不用指定 Run、证据、提出人或内部阶段。候选先在独立库按顺序核验，见[05 分步记录](../../../../docs/operations/evidence/investigation-v2-manual-questions-20261214-01/05.md)。

1. **登记与分派**。在办案 `POST W/questions` 必填 `operation_key, proposition`，可填 `next_step, assignee_id`。无定位为独立提问，`option_id` 由当前目录核验，或成对提供 `parent_question_id, expected_parent_version` 指向同案原题。目录与父题互斥。首次登记由内核原子追加原题和分派，回执含原 `sequence` 和可空 `assignment_sequence`。省略跟进人取受信本人，显式异人核目录。旧键只返回原回执。直接核无基础轮次、指定他人、改派和同键重放，拒绝伪造来源、错版或来源混用，确认无模型、任务或题答变化。
2. **查阅与办理**。`GET W` 的 `questions[]` 增 `source_kind`（`manual/catalog/followup`）、`parent_question_id, parent_version, origin_run_id, origin_option_id, opened_by, opened_at`。仅目录题可返回目录定位。按原记忆序号读当时题答及分派。`GET W/actions` 增 `can_open, open_reason`，保留已选目录项及 `registered_question_ids`。可空 `answer` 仅在本案本轮同题原答可读时包含 `result_id, state, answer, scope, evidence_refs, limitations`，与按原题号确认的答复分列。核有无原答、原题及父子来源、无目录可登记、只读案禁止办理。首次查题仍按原主动或周期受理与实际冻结逐项核题、读回，人工陈述只作参考。
3. **委托及反馈**。前两步通过后核 `POST /tasks` 成对的 `origin_question_id, expected_question_version`，与整案结果及发现来源互斥。委托须填具体动作和执行人，期限选填。可显式委托给本人，新指定他人校验同案可选人员。普通任务仍允许不指定执行人。`TaskView` 只读 `origin_question_id, origin_question_version`，任务修改不接受来源覆盖。沿 `GET /tasks` 当前版和 `GET /tasks/{task_id}/revisions` 真实修订定位反馈。按题与题版从同案往返，不使用标题映射。核原普通任务和操作键、跨题错版、同题多项、改派不改题及完成反馈不自动作答。

题号及版号存入既有 `human_task_created` 活动的真实任务目标 `after_value`，与任务、首修订及回执同事务。列表按本租户、案件及本页任务号批量读取，修改按创建目标读取，旧目标无两项时不补填。创建时只在明确关联时校验案内题版，普通任务沿原意图散列。单独核同案通用活动投影、登记后改派再委托、历次反馈均可定位，关联任务不追加问题答复。

### 本轮产品实施与验收

**2026-12-14 · 已确认范围，候选与本机装载分开。** 批次 `investigation-v2-manual-questions-20261214-01`。改造前页面阻断无目录登记，并将题干和问题分开重复填写。已有任务 POST 和 PUT 虽有路由，本机个人身份没有独立令牌，原普通写入会在转发前返回 403。本轮先让人在一处提出问题并看到谁跟进，再显式把一件事交给人核实。沿用已确认的原题受理、人工回应、整案改判和图谱。无新增告警字段，不替用户启动模型、确认候选或改判。

1. **统一提问和首任跟进。** 在非挂载副本使用 05 的最新原生合同，同步平台与前端类型。平台继续沿 `W/questions` 的显式写入，核提交范围、登录映射和同案回执。War Room 直接输入「想查什么」，建议选填。可选基础题，未答可直接采用题干，有原答先看原答与适用范围，明确追问才生成不同疑点。保留输入草稿、父题来源和原版本。首任跟进默认由登录者承担，可指定其他可选人员。登记与首次分派同事务，回读从登记前到首次分派后的完整区间，再读最新题目核原话、提出人、首任和分派历史。旧回执没有首次分派序号时沿原序号核对。验无目录、改选、已答与追问、同案同题回读、只读和旧数据。
2. **显式委托与反馈。** 依赖首步通过。人工任务保留独立「创建任务」，轻入口回同案提问表单，关闭回原筛选。仅「交给人核实」显式创建关联任务。填写具体动作，明确选择本人或目录中其他执行人，期限选填。向原任务 POST 加题号和期望题版，反馈和改派沿原 PUT，不能改写来源。任务状态与题答状态分别显示，按任务、反馈版、题号和原题版来回定位。沿列表游标读取早期关联记录。核无源普通任务、同题登记不自动创建任务、关联创建、任务反馈不改跟进人和题答、旧版标识与读回。
3. **平台受信任务转发。** 仅本机显式配置 `SPIRITHUB_SOC_HTTP_CASE_TASK_WRITE_ORIGIN` 时，沿原平台权限和路由 E38 `POST /cases/{case_id}/tasks`、E40 `PUT /cases/{case_id}/tasks/{task_id}` 转交。启动时要求受信读、配置与原生同源且未启用全局信任。每次写前按已有同案 `GET W/replies?limit=1` 核平台映射、租户和原生操作者，用户不能指定作者。核回执的案件、任务、当前修订和原题来源，未知结果不自动重放。未配置时保留既有个人令牌通路。其他方法和资源不因本次配置开放。同步本机选择文件示例、加载和关闭说明，直接检查未配置、错源、身份错位、普通任务与关联任务。
4. **联合验证与交接。** 在同批隔离 PostgreSQL 上经平台、原生应用和真实存储完成一条登记、跟进、任务、反馈和回题读回，保留 05/06 既有可复用流程。不新增真实案件。组件、生成类型、宽窄屏和服务端检查分别列入[02 验收记录](../../../../docs/operations/evidence/investigation-v2-manual-questions-20261214-01/02.md)。候选通过后再与 07 按实际清单核对、原位、定向装载和回退，不先写挂载，不动共享站。

### 本机联合切换和撤回

1. 本批候选验证通过后，记录两仓工作树各目标文件、原镜像、配置选择、挂载、端口和数据库身份，逐项备份。确认非挂载后，先更新 Web、生成合同与本机可选配置示例，按原 `live` 配置构建新镜像，验证三份冻结合同、既有改判、核实及图谱标志。加载前确认任务转发只选 E38 和 E40，站点用户、租户与受信服务同源。
2. 旧平台会拒收首次分派扩展回执。与 07 同窗，在无业务连接且候选可用时暂停旧平台入口，保留数据库和原生数据。仅替换通过指纹校验的平台源与测试。07 复核原生装载和旧案读取后，恢复平台及同源 Web，检查运行时合同、三项独立选用的来源、登录与消费者状态。不新增真实业务操作。通过 4188 静态成品与隔离响应测试同案跳转、无目录可直接提问、取消回筛选和历史任务回题，单列浏览器模拟与真实服务证据。旧标签页重新加载后使用新流程。
3. 原位前指纹不符即保留原文件并停切。原生或平台核验未过时保持入口暂停，协调 07 恢复原生或修复阻断后再恢复成套版本。撤回时仅按本批清单核版本并还原备份，移除本批新建且未被修改的文件，使用上批两个办理配置和原 Web 镜像。原始记录与其他服务不变。

**现场界面补验。** 4188 首版成品测试中，任务版本抽屉内的原题链接在滚动后仍位于视口上方。限本次任务创建、编辑和版本抽屉，定位布局问题，直接核对宽窄屏顶部、可滚动内容和原题链接的实际点击。仅在验证需要时更新任务样式并重新构建 Web，保留原 Web 镜像、平台和原生服务。复测不创建任何真实案件内容。

**2026-12-14 · 需求基线。** 上一版从有效基础调查目录登记，已登记项会退出可选目录。人工任务可独立创建，已有来源限整案结果或发现，尚无题号。登记可省略下一步、原题主动发起和判断入口调整见[上一批进展](../../../../docs/operations/evidence/investigation-v2-p0-live-20261214-01/02-design.md)。以下自由提问、首任跟进、追问和关联任务已确认按本轮步骤实施。

### 两个页面各做一件事

War Room 回答「还有什么要查清」，人工任务回答「请谁在何时做哪件事」。两处共用一张提问表单，人工任务页用文字链接定位到同案 War Room 并打开它。保留案件返回位置，关闭表单后能回到原任务列表和筛选条件。

```text
War Room
  当前判断       判断正文 · 来源 · 版本               [修改整案判断]
  核实记录       对应判断版本 · 作者 · 时间             [补充核实情况]
  调查问题与来源  待跟进 / 其他问题                     [提出问题]
    想查清的内容 · 提出人 · 跟进人             [立即调查] 或 [查看进度]
    题目来源 · 原答与依据 · 待核事项   [回应此问题] [追问] [交给人核实]
    关联任务     任务状态 · 执行人 · 最近反馈             [查看任务]
    候选答复     仅有本题有效候选时                     [复核候选答复]

人工任务                                             [创建任务]
  待办 / 全部                                       [去 War Room 提问]
  要做的事 · 执行人 · 期限 · 状态 · 反馈              [查看或填写反馈]
  来源（如有）   原题及当时版本 / 调查结果 / 发现        [返回来源]
```

- 当前判断只保留一个修改入口。修改时核对原版，填写判定、正文和修改理由，另存新版本。原判断和来源可回看。原「仅作回应」移出修改弹窗。旁边独立「核实记录」沿用判断版本的回应线程，保存不修改判断。未能定位判断时不虚构整案目标。题下原「人工回应」改为「回应此问题」，留在原问题版本。两类记录均标明作者、时间和原版本。
- 原「提出问题」移到问题列表顶部，作为 War Room 的主操作。原题直接提供「交给人核实」，跟进人可另行改派。「查看当前原题」显示关联或追问时的原题版，定位当前题卡。历史按「前后对比 → 回看当时」查。已完成、已核查和待确认各自按记录展示。手机按同样顺序上下排布，详情、来源和历史可展开，避免并列多个主按钮。
- 人工任务保留独立创建、编辑、分派、期限、反馈和历史。无来源任务正常使用，来源留空。任务页不复制问题列表、判断表单或候选确认按钮。原结果、发现来源保留各自跳转，不根据标题猜测关联题目。

### 提问时只写一件事

```text
提出问题
  想查什么       [直接写具体问题或方向                         ]
                 [从基础题选]    可展开查看原答与依据
  建议怎么查     [选填，写建议核对的材料或做法                   ]
  跟进人         [我 ▾]
  保存只登记问题。之后可立即调查，也可以等周期检查。
                                            [取消] [登记问题]
```

1. **直接写。** 默认光标在「想查什么」，这是唯一必填正文。无需先运行基础调查、具备目录、证明有资料或选择工具。未填建议不补写。独立新题以原文作唯一标题，来源标「人工提出」，不重复展示题干和待核命题。
2. **从基础题选。** 打开可选列表，查看基础题、适用范围、证据要求和原答与依据。基础调查的已答、未决、未尝试与 War Room 的已登记、正式答复分区展示，标明各自来源。仅有目录不能推断已答，未能核对显示「暂未读到原答」。**已有有效答案时先显示原答和范围，默认「查看原答」。只有明确「追问」新疑点并登记才生成新题。** 未答可直接采用原题干，无需照抄。保留已写内容，允许补充具体方向。仅查看、重复选中、返回均不发起调查。若已登记则可定位「查看原题」，同一基础题的不同方向按题号区分。清除关联仍可独立登记。
3. **从原题追问。** 仅用户点击「追问」才带原题及版本，展开可看当时的答复、已查范围、证据、缺口和关联任务。新增独立题号，保留父题及其当时版本。原题未答也能追问，原答、候选、跟进人和任务不复制。单纯补充事实使用「回应此问题」。
4. **谁提出谁默认跟进。** 由服务按登录身份确定提出人和首任跟进人，可改选同案可选人员。提问和首次分派同一事务保存，失败不残留半条记录。成功后原题可改派，保留分派历史和提出人。跟进人负责看进度、补材料和协调，不等于调查执行器或具体任务执行人。

### 问题与执行状态分别读回

| 用户动作 | 保存内容与页面反馈 | 与其他动作的关系 |
| --- | --- | --- |
| 登记问题 | 新题、来源、原话、首任跟进人和登记时间。按题展开「已登记，待调查」 | 不调用模型，不自动建人工任务。仅服务确认有周期资格及排期时展示时间 |
| 立即调查或等待周期 | 共用同一输入受理。按真实回执依次核对已受理、调查中、已核查、未能继续或结果未知 | 仅受理不算已查。缺资料显示已查范围、缺口与待补材料。候选待确认与正式答复分开 |
| 回应此问题 | 原题版新增人工说明 | 保存不启动调查、不改答。后续有效调查按人工来源参考 |
| 交给人核实 | 从本题明确创建关联任务，填写具体动作、执行人和适用期限，可回原题 | 跟进人不随任务改派而变化。一题可有多项任务，创建前展示已有任务，避免重复委派 |
| 提交任务反馈 | 保存任务及反馈版，在原题回显执行人、时间、状态和反馈入口 | 反馈为人工材料，完成任务不自动回答问题或修改判断 |
| 复核候选答复 / 修改整案判断 | 分别保存本题正式答复及依据，或另存整案判断与修改理由 | 两者独立。新 AI 结果与现有人工判断有差异时，仍由人决定是否采用 |

### 最小接口增量与验证

- `GET W/actions` 保留原办理能力与可选人员。增加独立提问能力及可选来源定位。独立题没有目录也可登记。按当前案号、基础轮次、目录键、题号和版本读历史，不靠题干、时间或最新报告映射。目录保留已登记项及其题号。目录原答与本案人工确认的正式答复分别读取。已有沉淀按需读取，未取得时不阻断独立提问。
- `POST W/questions` 保留 `operation_key, proposition, next_step?`。无关联字段为独立题。可选目录 `option_id` 与追问 `parent_question_id + expected_parent_version` 互斥。可选 `assignee_id` 省略时由服务取本人，明确指定时校验可选人员，不能由客户端指定提出人。旧操作键回放原结果。回执定位登记及首次分派序号，读回原题版、首任跟进人和后续改派。旧数据不补分派。
- 沿用旧 `OpenQuestion` 重放历史。新提问使用 `OpenHumanQuestion`，由 `QuestionOpened` 按来源记录。目录题保留已冻结定位。独立题只保存真实题号、案内记忆序号和人工原文，追问另存父题与版本。无基础轮次时不造目录、材料或运行号。首次实际执行时在 C1 冻结本题、版本和本案范围，复用原按题受理、周期和候选确认。登记来源和首次实际作答来源分别保留。
- `POST /cases/{case_id}/tasks` 仅显式从问题创建时新增成对的 `origin_question_id, expected_question_version`。核同案、题版及来源一致，关联随任务版本保留。按 `task_id, revision_id` 在原题展示反馈，可往返定位。问题已换版时标注「此前版本」。不以整案结果、发现定位替代题号。
- 验收顺序为无目录直接登记和本人跟进 → 选他人及改派 → 选基础题与原题追问 → 点击或到期按真实题号核查 → 显式关联任务与反馈 → 独立确认答复和改判。直接核对有效答复默认展示原答与范围，重复选中不新建、不重查，明确追问新疑点才新建。未答可采用原题干，已填内容不丢。另核任务页轻入口回到同案表单、原普通任务不受影响、宽窄屏和只读。每步逐一核保存与回读，未实施前不记通过。

**连贯示例（说明交互，不是运行记录）。** 分析员想知道夜间归档是否获批，直接写下问题，默认由自己跟进。查看基础题发现已有进程活动说明，但没有授权记录，浏览原答不会重查。登记后点「立即调查」，在题下看到已核范围和授权材料缺口。分析员点「交给人核实」，请值班负责人于交班前查排期。负责人在人工任务中提交反馈，原题出现反馈链接。分析员可继续追问另一时间段，也可在候选依据充分时确认本题答复。只有需要调整整案时才另点「修改整案判断」并填写理由。

### 整案修改与核实记录分区

2026-12-14 · 本步只调整现有判断和回应的入口、文案及布局。依赖[原题办理验证](../../../../docs/operations/evidence/investigation-v2-p0-live-20261214-01/02-investigate.md)通过。自由题、任务关联、首任分派和新业务写入另行实施。此前操作名称仅适用于原版本。

1. 当前判断旁只保留「修改整案判断」，同名弹窗展示原版和原文，人工判定、判断正文、修改理由均保留。显式保存另存新版本，原版仍从历史查阅。移除弹窗内重复的「仅作回应」。AI 结果预览与明确采用保持原合同。
2. 另列「核实记录」并在可写时提供「补充核实情况」。标明原判断版本、保存不修改判断。仅原有有效判断可写，无记录、无可用版本、读取失败和只读分别显示。历史记录仍按所属版本回看，保留时间线定位。原题使用「回应此问题」。两种目标继续用原回复接口、原身份与原版本校验，查询或保存均不触发调查。
3. 验证弹窗分离、必填理由、原版保留、确认写入和核实记录读回。核只读、无有效判断、空态、跨版本及快速返回。用离线组件在宽窄屏验证入口与定位，结果见[02 分区验收](../../../../docs/operations/evidence/investigation-v2-p0-live-20261214-01/02-review.md)。实际装载另验。

### 平台与 4188 本机加载

2026-12-14 · 当前 change 内针对本机常驻站的定向加载。范围只有通过候选验证的目录登记下一步选填、按题发起与进度、整案修改与核实记录分区和 03 调查历史图谱。独立自由题、首任分派和关联任务不在本次实施范围。不新建案件，不写实际业务或调用模型。共享环境不动。

1. 核本机平台工作树、已有修改、目标文件和绑定目录。按候选与基线逐份核对和保留原件，03 六份图谱文件只读验证。原生 05 与 06 按职责去重，由 07 负责。旧平台只验证办理外层身份和序号，转发选项时兼容新增字段。先落非挂载的 Web 和合同构建文件，使用[原 Web 流程](../../../../deploy/local-investigation/product/web/README.md)以 live 模式离线构建，复算输入与产物，核两版仅镜像选择不同。保留现有站点配置和旧镜像。
2. 与 07 核空闲和原生版本。原生通过且平台配置、实际挂载与基线吻合后，精确落位后端文件。沿[原受信双配置](../../../../deploy/local-investigation/product/platform/README.md)只定向加载平台 API。核原有映射、两类写入配置、匿名拒绝、真实加载的路径及 202 合同、服务状态和旧端点。仅受控身份验证可以登录和注销本次会话，业务仅只读。
3. 平台通过后仅切换 4188 的 Web 镜像，核容器、回环端口、网络、健康、nginx、静态文件摘要、同源路由和新入口。用浏览器在同版页面隔离接口样例核验控件，03 图谱核同一版源码和打包标记。真实按题执行另验，不把静态资源到位算成真实调查。
4. 如基线漂移或活动窗口变化则停切并交接。切换后出现直接阻断，先将 Web 切回保存的旧选择文件。平台按指纹仅还原本次改动且未再变化的目标，按原配置重新加载，复核原入口。保留原生状态由 07 对齐，不清数据和旧镜像。受控证据写入[02 本机验收](../../../../docs/operations/evidence/investigation-v2-p0-live-20261214-01/02-live.md)。

## 本版已定的人工研判与主动调查

[业务结论与验收用例](../../../../docs/investigation/v2-release-acceptance.md#三项业务规则怎样验收)已定，**本机已核本人保存人工判断、独立读回及改判前后查阅。真实新 AI 的保护与采用、下轮回应取材、跨人协作及新题主动或到期调查另验**。下文原办理批保留首次交接的两读四写范围。该批[原生 HTTP](../../../../docs/operations/evidence/investigation-war-room-actions-20261213-01/05-deploy.md)已核实际装载和同案只读，[平台和 4188](../../../../docs/operations/evidence/investigation-war-room-actions-20261213-01/03-live.md#运行核验)已加载基础办理版。[七笔办理已读回](#本机办理与查阅实证)。首屏返回交互见[快速返回复验](#从判断原轮快速返回)。沿用 `W = /api/v1/socai2/cases/{case_id}/war-room`。以下 `/cases` 均相对同一调查业务 API 前缀。

### 给使用者的动作与原生边界

在 4188 的在办案打开「协作与跟进 → War Room → 整案进展 → 当前判断 → 复核判断」。选「仅作回应」并保存，只补充说明。要另存整案判断，选人工判定，写判断正文、修改理由，点「保存人工判断」。两者都不发起调查。用「查看原判断与来源 → 查看原 AI 调查」回到原轮。确认候选仍须在原题点「复核候选答复 → 确认为本题正式答复」。

| 入口及依赖 | 输入、处理与回执 | 页面如何读回，什么不能随之改变 |
| --- | --- | --- |
| 只作说明 · 既有 `GET / POST W/replies` | 按下节目标与原版保存原话，由受信上下文给作者和时间。无候选、无法查询时仍可回应 | 只追加回应。没有新材料、新问题或人工发起时，到期也不启动模型。有真实下一轮时按[原轮冻结规则](task-memory.md#人工回应和待查新题如何进入原轮)参考。正文不能自动作为证据、已完成任务或改判 |
| 修改当前判断 · 新增 `POST /cases/{case_id}/assessments` | 仅收 `operation_key, expected_assessment_id, expected_scope_revision, human_verdict, conclusion, reason`。页面从本案当前判断和范围带入预期值。人给出判定、判断正文和非空理由，人工判定使用[业务判定取值](../../../../services/api/app/socai2/enums.py)，与题级枚举区分。服务核当前在办案、身份、原判断和范围，取得服务端时间 | 成功回执定位前版、新判断及修订。案件详情及原 `GET /cases/{case_id}/assessments` 能按版核人工判定、结论、作者、时间、原因、范围、前版和原 AI 来源。前版原话和回应留在原处。不写题答、不触发模型 |
| 最新 AI 与人工判断对照 · 已有 `GET /cases/{case_id}/results/{result_id}/adoption-preview` 和 `POST /cases/{case_id}/results/{result_id}/adopt` | 顶部仍取当前人工版。另沿最近调查的 Run、Result 展示 AI 判定、结论和原轮入口，对照方向、正文、材料范围和缺口。按[原采用用例](../../../../services/api/app/socai2/case_adoption.py)核同案、全案完成、有效模型结论、成员覆盖、范围和输入时效。显式提交 `operation_key, expected_review_token, reason` 和需要时的 `acknowledge_pending_work` | 仅采用成功切换当前指针，写新采用版，保留模型来源和之前人工版。页面重读详情与历史。预览、关闭、保留、不可采用或预览已变时不切换。无原结果或仅系统说明时明确缺口，禁止伪造可用结论 |
| 目录提问 · 拟扩展 `POST W/questions` | 选本案原题，写具体问题或方向。`next_step` 改为选填 | 无对应数据也能登记。保存只登记，按回执查提出人和原题 |
| 立即调查 · 拟增 `POST W/questions/{question_id}/investigate` | 只收 `operation_key, expected_version`，与原周期共用一次受理 | [在本题查进度、卡点和候选](#新题从登记到确认答复)。正式答复仍由人确认 |

### 先验目录问题登记与记忆读回

2026-12-14 · 本步仅处理新题登记。沿用 `GET W/actions` 的本案可用目录。用户选择题干后自己写具体问题或方向，无材料也能登记。`proposition` 非空白，`next_step` 选填。提交非空字段时保留原话，页面空白选填项省略。原生与平台只放宽提问，不增加任意目录、自由聊天或调查受理入口。保留旧升案目标、答复校验、告警合同与原存档。

1. 先验原生登记。沿 `OpenBody → OpenQuestion → QuestionOpened → apply_change` 统一省略与显式 `null`，回放旧题不改原话。用业务 HTTP 提交，按序号重读作者、方向、下一步及原题未答，核同操作键重放、空白拒绝和旧题答复。只新增登记记录与原回执，不写任务或调用模型。同步登记操作 Schema。
2. 再验平台。保持原路由、身份复核及额外字段拒绝，只允许 `war_room_open` 少传 `next_step`。核三种合法请求、缺方向及越界字段，核桥接合同、平台 OpenAPI 和生成类型同步。其他办理操作保留原字段要求。
3. 最后验页面。用反映上述登记合同的接口替身核选题、方向必填、下一步可空或显式填写、单次提交、同案回执 `(S−1, S]` 与最新未答读回。回执下一步与提交不符时不显示成功。用户必须能区分登记和执行，暂不承诺立即或周期受理。

以上登记部分已在非挂载副本及独立 PostgreSQL 逐项验证，见 [02 登记验收](../../../../docs/operations/evidence/investigation-v2-p0-live-20261214-01/02.md)。上批[本机服务加载](../../../../docs/operations/evidence/investigation-v2-p0-live-20261214-01/02-live.md)已另核。按题受理沿下节另验，读取 `question_id`、题版与原始登记，不能以缺少下一步为跳过理由。

### 新题从登记到确认答复

**2026-12-14 · 目录题设计评审时的范围。** 分析员登记一个方向后，回到原题要能说清「有人在查吗？查到哪里？还缺什么？现在能确认什么？」初版要求填待核命题和下一步。现用[自由提问入口](../../../../docs/operations/evidence/investigation-v2-manual-questions-20261214-01/README.md#从哪里操作)只需填写「想查什么」。下文保留[新题调查步骤](implementation-plan.md#三项已定需求的依赖与验收边界)的原验收条件，原办理、自然续查和整案改判独立核验。

**最小通过条件。** 选定有效目录题后，即使暂无对应数据，只写方向也能登记，保存不发起调查。没有新告警时，用两道新题分别验证本人点击和原周期自然到点。两路命中同一题同一输入只能受理一次，下一周期无变化不再执行。每题都能查回实际范围和候选或卡点。未确认前原题正式答复保持原状。

#### 分析员在原页怎样操作

| 位置 | 界面和反馈 |
| --- | --- |
| 「整案进展 → 提出问题」 | 从本案目录选原题，显示范围和所需依据。填写「具体问题或调查方向」，「下一步（选填）」可留空。按钮「登记问题」，提示「保存后可立即调查，也可等下次周期检查」。无目录显示「本案暂无可选原题」，已用完显示「可用原题均已登记」 |
| 登记后自动展开「调查问题与来源」中的本题 | 先显示填写的方向，再显示「系统预设题干」、提出人、时间和处理人。提示「已登记，待调查」，允许发起时显示「立即调查」。等周期无需操作。已排期显示「下次检查时间」，未排期或不具资格要说明。分派、改派、清空只改处理人 |
| 本题「查看进度」 | 原位展开「正在做什么」「已查范围」「卡在哪里」「下一步」。已受理时把发起按钮换成进度入口。有真实入队记录才写「排队中」，有运行记录才写「调查中」。未核到范围显示「尚无已查范围记录」。没有可用接口也能点「人工回应」补充线下信息 |
| 「待确认答复 → 原题 → 复核候选答复」 | 可用候选出现即提示，整案仍在综合可以同时显示。先比对现答与候选、支持和反证、材料版及缺口，再逐项核查并填理由。点「确认为本题正式答复」才换题版，提示「仅更新本题答复，整案判断保持不变」。无候选显示真实原因，保留已有正式答复或未答状态 |

#### 页面请求和服务读回

**请求方向。** 02 页面 → 04 平台核真实会话与调查身份 → 05 调查业务 HTTP 解析本案原题 → 06 调查核心。手动入口与原扫描器在[登记任务前](task-memory.md#受理执行与实际冻结)按租户、案、题及题版、范围、材料版本和已核位置判同，换操作键或发起人不能多开任务。执行器在实际轮次 C1 冻结来源和材料。原告警、升案目标及整案重查合同不变。

**读回方向。** 核查记录 → 05 按题读取 → 04 同路径转发 → 02 在原题展示。任务先有受理，后有尝试和轮次。题级核查在 `C4.routing` 后落存，整案 C6 另读。页面不按标题、时间或案件最近一轮拼接。

下表为拟接线合同，沿用[现有办理类型](../../../../services/api/app/socai2/investigation_war_room_contracts.py)和[任务受理回执](../../../../services/api/investigation_http/analysis_submission_contracts.py)。三个 POST 均无查询参数。标识和操作键为 UUID，题版和记忆序号为正整数。每次明确操作单独生成一个操作键。

| 业务动作 | 请求 | 成功响应和核对 |
| --- | --- | --- |
| 登记，扩展原接口 | `POST W/questions` 传 `operation_key, option_id, proposition`，选项取 `GET W/actions` 的 `catalog[]`。方向为非空白原文。`next_step` 可省略或传 `null`，填写时为非空白原文 | 200 `ActionReceipt {case_id, question_id, operation_key, sequence}`。按序号核 `opened` 和登记人。命令、事件、回放均容许缺值，页面回读按 `null` 核对。只放宽登记，未决答复仍需缺口及下一步 |
| 发起，唯一新增路由 | `POST W/questions/{question_id}/investigate` 只传 `operation_key, expected_version`。版本取最新 `W.questions[].current.version`。不传分派版、目录键、调查模式、轮次或作者 | 202 `AnalysisTaskReceipt {task_id, subject_type, subject_id, status, status_url}`。核 `subject_type=case`、本案、`status=accepted` 和同案任务地址。已受理的同输入返回原任务，实际进度重新读取。无作答序号，不写正式答复 |
| 确认，沿用原接口 | `POST W/questions/{question_id}/confirm` 传 `operation_key, option_id, expected_version, reason, checks`。选项取该题 `candidates[]`。按 `required_checks` 逐项提交 `{ref, finding, reason}`，方向限所选观察的 `allowed_findings`，无需逐项核查时传 `[]` | 200 同一 `ActionReceipt` 结构。核 `answered`、确认人、正式答复、原件版本及引用。登记和确认均用 `GET W?sequence=S&since_sequence=S-1` 读取回执所在区间，实际传整数，再重读最新 `W` 与 `W/actions` |

**逐题读取提议。** `GET W/actions` 仍只取最新。与 `GET W` 按案号、记忆序号、题号、题版和分派版核对，保留 `questions[].candidates` 和 `candidate_reason`。每题拟增加以下字段，供 05、04 核定。列表无记录用 `[]`，可空字段无记录用 `null`。

| 拟增字段 | 类型与来源 |
| --- | --- |
| `can_investigate`、`investigate_reason` | 布尔值和可空原因码。允许发起时原因空。否则由服务给出 `case_closed / no_pending_input / already_accepted / input_changed / source_unavailable`，分别提示已结案、无新增待查项、已受理、输入已变化或来源不可用 |
| `investigation` | 可空对象。无本题绑定时留空，不能凭「未答」推测待查。下列字段均在此对象内 |
| `state`、`task_id`、`attempt_no`、`run_id` | `pending / accepted / running / checked / blocked / unknown` 分别为待查、已受理、核查中、已有核查记录、未能继续、结果未知。后面三个字段依次取实际受理、尝试和轮次，类型为 UUID、正整数和 UUID，各自未产生时留空 |
| `accepted_question_version`、`accepted_scope_revision` | 原任务受理时保存的题版（正整数）和案件范围版（非负整数）。尚未受理均为 `null`，复用任务保留原值 |
| `question_version`、`scope_revision` | [实际 C1](task-memory.md#受理执行与实际冻结) 冻结的本题版和案件范围版，均为正整数。范围版沿用 `TaskMemoryPreview` 与 `PreparedContext` 的 [Version](../../../../services/api/app/socai2/investigation_memory_contracts.py#L20) 约束。尚未冻结本题均为 `null`，不拿受理值或最新版本补齐 |
| `checked_scope`、`fields`、`queries` | 已核范围沿用可空 [Scope](../../../../services/api/app/socai2/baseline_contracts.py)，保留实际成员、对象、时间窗及限制。已核字段用 [BoundField](../../../../services/api/app/socai2/investigation_memory_contracts.py) 数组，保留原件、版次、路径及角色。查询数组逐项返回 `{source, state, scope, reason}`，来源是业务名称，实际范围为可空 Scope，原因为可空说明。计划范围不能充作已查范围 |
| `gaps`、`next_step`、`stop_reason` | 缺口为原文字符串数组，后两项为可空原文。来自核查、未核或停止记录。与登记时手写的下一步分列，缺项显示「未记录」 |

**进度属于哪一版。** `questions[].version` 是当前题版。服务按同案同题、任务、尝试和轮次核对两次记录。受理后范围有变化，提示「受理后调查范围有变化」，展开对照两版。已查范围、字段、查询与核查缺口只取本轮实际冻结题版和范围版对应的核查记录。仅受理或仅冻结都不算已查。题版失效或未能绑定时显示原因，不能把旧进度挂到新题版。

**候选来自哪一轮。** 登记原轮用于还原目录题干。新轮候选由服务按本题 `option_id` 追到生成它的原轮，`candidates[].version, run_id` 与本次冻结题版和实际分析轮一致才列入这次进度。候选的 `sequence` 是取材时的记忆位置，可能早于确认回执。确认后保留正式答复及其引用，旧轮已查范围归「此前版本」。新题版无新核查时显示「本版暂无新核查」，换版本身不触发调查。

**状态怎样读。** 复用[同案任务查询](../../../../services/api/investigation_http/analysis_task_contracts.py)。`GET /cases/{case_id}/analysis-tasks` 的 `update_state` 给出 `eligible, next_check_at, ineligible_reason`。受理后或重新进页，按本题 `task_id` 查 `GET /cases/{case_id}/analysis-tasks/{task_id}`。核原受理来源 `source`、`status`、`reason_code`、`timing.pending_queue_seconds`、`active_step` 和 `attempts`。周期先受理仍显示「周期发起」。任务结束、跳过或失败均不能推断本题已有答复。

`queries[].state` 逐来源显示 `unavailable`「暂无可用查询入口」、`not_queried`「尚未查询」、`empty`「已查范围内未找到记录」、`failed`「查询失败」、`unknown`「结果未知」、`returned`「已返回记录」。只有已完成且明确为空才显示查空。查询没命中不证明安全，返回记录也要核对证据角色。缺材料可留待补充，未决、无候选或回应本身都不触发反复调查。

**与整案进展联动。** 「仅作回应」留在原目标版本，保存和到期均不单独启动模型。下次有效调查按[原话与来源](task-memory.md#人工回应与各次实际输入)选入，标明人工陈述。「复核判断」另存人工版并保留原 AI。后续有同案新整案结果时顶部仍保留人工版，旁列「有新的 AI 判断，尚未采用」，展示判定、正文、范围、缺口及原轮。沿[原预览与明确采用](#版本与自动采用保护)办理，查看、退出和「保留当前判断」均不换版。

#### 按题发起的转发与页面实施

2026-12-14 · 本步只接[05 冻结合同](../../../../docs/operations/evidence/investigation-v2-p0-live-20261214-01/05.md)，保留已验的方向登记。原生核题、自动周期、模型和常驻装载分别验收。以受控覆盖目录验证，不改正在运行的挂载、配置或服务。

1. 平台先接第五项办理写入，复用 `SPIRITHUB_SOC_HTTP_WAR_ROOM_WRITE_ORIGIN` 和登录映射，写前读同案 `W/actions` 核案件、租户和用户，禁止通用写。只接受指定路径、UUID 操作键和正整数题版。后端校验实际响应为 202 且任务、主体、状态及地址一致，错案、重定向、错误码或未知响应均不能替用户重发。用原同步脚本核平台合同、接口清单、API 检查、受信转发和异常回执。
2. 页面生成客户端后，在原题分开登记方向、主动发起、查看进度及复核候选。方向表示要查清什么，选填下一步用于建议怎样查。只有 `can_investigate` 允许且对应当前题版时显示发起。沿用任务目录提供的周期资格与时间，不凭未答推定有排期。受理、重新进入、刷新和任务进展变化都重新核对 `actions`。异步任务以实际绑定和同案任务为准，只有已核版本相合才显示范围。没有资料时展示真实缺口，保持人工回应入口。
3. 用接口替身实点登记后发起、同序号重读、受理后未执行和后续进展、查询状态、候选独立确认、冲突、未知与切案。仅登记、刷新和人工回应均无调查提交。验证类型、窄屏交互和长内容。结果写入[02 按题办理](../../../../docs/operations/evidence/investigation-v2-p0-live-20261214-01/02-investigate.md)。真实执行后核查进度由 05、06 另验，不将模拟的已查范围计作实库结论。

#### 最小验收补充

1. 收到 202、刷新、快速返回或任务进度变化时，即使记忆序号没变也重读 `actions`。两入口核同一任务和实际发起来源。C1 前核受理版本与空的冻结字段，C1 后按实际尝试核冻结版本及范围变化。
2. 原题在新轮生成候选，先取消核零写入，再确认只更新本题，其他题和整案判断不变。按回执 `GET W?sequence=S&since_sequence=S-1` 比对确认前后，再按候选原 `sequence` 回看当时题版，沿[原任务和原轮](task-memory.md#结果停止与原版回查)核已查范围。新版能查正式答复依据，未查不沿用旧范围。`W/actions` 只读最新，不还原历史。
3. 桌面和窄屏切案、换版、进入历史或只读状态均禁用旧选择。冲突重读，发起结果未知提示「暂未确认是否受理，请先查看进度」，不自动重发。
4. 查空、失败、不可查、未查和未知分别核回执。错题、重复执行、旧依据串入或静默改判均不通过。

### 版本与自动采用保护

`investigation-war-room-review-20261213-01` 的 [05 隔离验证](../../../../docs/operations/evidence/investigation-war-room-review-20261213-01/05-native.md)已核增量 137、同案追加、旧版读回、过期拒绝及原自动采用入口。固定交付输入覆盖改判前、改判后启动的两类调查。[05 项目复验](../../../../docs/operations/evidence/investigation-war-room-review-20261213-01/05-project.md)已过。平台、前端、配置和候选镜像的[直接检查与实际加载](implementation-plan.md#第七步人工改判回迁与本机验收)分开记录。[常驻库 137](../../../../docs/operations/evidence/investigation-war-room-review-20261213-01/05-migration.md)、[原生读取](../../../../docs/operations/evidence/investigation-war-room-review-20261213-01/05-live.md)和[调度进程](../../../../docs/operations/evidence/investigation-war-room-review-20261213-01/07-live.md)已核。[03 已核平台与 4188 实载](../../../../docs/operations/evidence/investigation-war-room-review-20261213-01/03-live.md)，完整平台 `/health/ready` 仍为既有 503。[02 本人桌面新增一版人工判断、窄屏只读](../../../../docs/operations/evidence/investigation-war-room-review-20261213-01/02-live.md)，[05 核原库](../../../../docs/operations/evidence/investigation-war-room-review-20261213-01/05-review.md)确认原 AI、原回应、题答与分派保留，零新增调查和模型调用。[08 改判前后实点](../../../../docs/operations/evidence/investigation-war-room-review-20261213-01/08.md)核同案两份快照。人工版的调查依据时效显示「未核对」，因这版无单一模型来源轮次。未提交采用。

- **保留原件。** 在案锁内按操作者、操作键和原意图校验。原版或范围已变拒绝，已成功的相同操作重读原回执。独立人工判断沿 `case_assessments` 追加 `origin=human` 的新修订并原子更新 `cases.current_assessment_id`，记录操作及前后版。人工判定和前版需有可读的结构化持久关联。沿原判断回查 AI 原判定、正文和来源，不把原模型结果挂作本次人工采用。保留 `business_verdict` 对唯一已采用模型结果的原语义，独立返回 `human_verdict`。历史旧版无扩展字段时不能推断或回填。增量 137 在原判断表新增可空的 `human_verdict` 和 `previous_assessment_id`。同步核对新装、升级、reader 与旧版可空读回，保留 V1 原件。
- **拦截位置。** [原自动采用函数](../../../../services/api/migrations/125_socai2_baseline_input_freshness.sql#L66)的时间比较只挡住先启动的旧轮。本步验收须覆盖 `socai2.auto_adopt_baseline_result`。持案锁核当前 `origin=human` 时保留新结果和交付，不写入新的自动采用版、不移动人工指针。先后启动的轮次都要核，保留原时效和覆盖约束。[系统说明](../../../../services/api/app/socai2/baseline_closing.py)也不能覆盖现有人工判断。人选用 AI 的 `adopted_by` 和人另写判断的 `origin` 分别判断。
- **两条操作的专用来源。** 按[04 平台约定](../../../../docs/operations/evidence/investigation-war-room-review-20261213-01/04-bridge.md#03-配置交接)，`SPIRITHUB_SOC_HTTP_CASE_REVIEW_WRITE_ORIGIN` 默认不设，启用时须与 `SPIRITHUB_SOC_HTTP_BASE_URL` 的受控原生来源一致。保留 `SPIRITHUB_SOC_HTTP_TRUSTED_READS`、租户、私密身份映射和基础办理 `SPIRITHUB_SOC_HTTP_WAR_ROOM_WRITE_ORIGIN`。不得启用全局 `SPIRITHUB_SOC_HTTP_TRUSTED_ORIGIN`。仅 `POST /cases/{case_id}/assessments`、`POST /cases/{case_id}/results/{result_id}/adopt` 使用该专用配置，两路均不接收查询参数。提交前沿原更新权限通过同案 `GET W/replies?limit=1` 核案件、租户和操作者。未启用返回 `403 soc_case_review_disabled`。定向检查验证关闭、允许和越界，现场无合格新结果不为验证而提交采用。
- **读回与身份。** 按[判断版与来源](../../../../docs/operations/evidence/investigation-war-room-review-20261213-01/05-contract.md#读回及对照)，详情用 `current_assessment.value`，历史用 `items[]`，按同案前版指针追溯，必要时续页。当前人工判断的 `business_verdict` 留空。原 AI 从原判断来源回结果和轮次。对照最新结果须核同轮关联、覆盖、时效及交付限制。原生固定单身份只能核本人路径。多人场景须有两份独立的真实平台登录和对应的原生身份，核第二人刷新可见原作者、时间与版本。仅第二个显示名、一个账号切换视图或两份模拟会话不能通过。02 按[原八步](../../../../docs/investigation/v2-release-acceptance.md#分析员同案验收脚本)核已有办理，新增三场景分别沿[原任务表](../tasks.md#当前范围与顺序)验收，缺哪条实证保留哪条。

## 回应整案判断或具体问题

2026-12-13 · `investigation-war-room-actions-20261213-01` · **本机整案和两题的实际回应均已核，跨用户查阅待验。** 本机办理版在「当前判断」旁及每道原题旁提供独立的「人工回应」。只填一段非空纯文本，即可说明线下核实情况、还不知道什么或接下来要做什么。整案「待复核」、题目未答、旧答暂停、未决或没有可用候选，都可回应。不要求对接外部系统、填写进程号、引用、选择结论、先分派或先确认候选。

### 写到哪一版

| 入口 | 页面自动带入，原生服务在同一案内核验 | 保存后如何看 |
| --- | --- | --- |
| 当前判断旁 | 案件详情中 `case.current_assessment_id` 与 `current_assessment.value.id` 须相符。送 `kind=assessment` 和 `assessment_id`，服务端核当前已采用判断并解析 `revision`。无已采用判断或只有系统收尾说明时不虚构对象 | 该判断旁展示作者、时间与原文。判断更新后，原回应归在当时的判断版，保留回看位置 |
| 每道原题旁 | 从本案最新 `GET W` 自动带入 `kind=question`、`question_id` 和 `current.version`。只要原题已登记就有题版，无须答复号。改派版和全案记忆序号不能代替题版 | 在该题下看本版回应，题版更新后仍能按原题查看旧版回应。与整案和其他题分列 |

**[05 回应合同](../../../../docs/operations/evidence/investigation-war-room-actions-20261213-01/05-replies.md#路由与字段)已冻结。** 相对 `W = /api/v1/socai2/cases/{case_id}/war-room` 独立读写，无须先读 `actions` 或取得候选。

- `POST W/replies` 接收 `operation_key, target, body`。页面生成一次操作键，自动带入目标。原文限 1 至 20000 字符，至少一个非空白字符，保留换行。平台按实际登录映射校验同案、同租户及原生操作者。原生服务在案锁内复核目标与版本，作者和时间由服务端确定。错案、混填或过期时拒绝，不静默改挂。按原案、原作者、原键和原意图重放返回首份 `Reply`，同键换正文或对象冲突。其他题登记或分派不影响本题的可回应性。
- `GET W/replies` 只按本案 `limit / offset` 读 `ReplyPage`，按 `created_at, reply_id` 升序。沿 `next_offset` 取后续页，按 `reply_id` 核新记录，不能只查第一页。按 `target` 区分对象和版本，`is_current` 只说明目标仍属当前版本。显示 `author_name_snapshot, created_at, body`。历史比较和结案只读。

**落库与读取。** 在现有业务端口下追加可按案、对象和版本查询的独立记录，持久化稳定回应定位、目标类型与原版本、服务端作者、服务端时间和原文。按[持久化合同](../../../../docs/operations/evidence/investigation-war-room-actions-20261213-01/05-replies.md#04-桥接与-05-持久化)复用现有案件活动和目标记录，以专用动作同事务追加原文及结构化关联。不迁移旧表，不改评论，不从正文前缀、时间或题干猜关联。提交返回能核对原记录和目标的回执。重新打开或另一位同案查阅者刷新后仍能看见，旧版有清晰标记。单列普通陈述，不改变原判断或题目的正文、业务判定、题版、证据、候选、分派及正式答复，不算任务反馈或已核事实。不自动调用模型、触发调查、采用整案、发布或结案。原 `GET W`、告警字段和原三项命令保持不变。回应不推进案内记忆序号、不计模型用量，按自身回执定位。

### 本步接线与验收

1. **05** 在原调查 HTTP、应用用例及本机存储走通两个目标的提交与独立读回。直接验证无候选与待复核、非空校验、同键只追加一次、作者来自受信身份、错案和版本变化不串写。用原 GET 核题答、分派和整案判断保持不变。用另一条授权读取及对象换版后读回核可见性与旧版保留。
2. **04、02** 按 05 合同并行。04 仅增两条相对路径的转发及生成类型，写入按本机明确启用的受信范围校验身份，不开放整案采用。02 在两处直接输入、提交、收起和回看，按纯文本显示。读取与提交错误分开，保留冲突提示，写结果未知先查回执。回应入口不依赖选中候选、完成成员核查或持有外部工具。核桌面与窄屏、切案及刷新。
3. **03、02** 原三项直接验证可先完成。回应与原三项都通过后只定向部署同批本机版本，核平台、Web 和原生 HTTP 版本。02 在 07 留存的同案上核整案回应及新登记未答题的回应，刷新并核作者、时间、原文和目标，确认原题候选仍可单独办理。若该案有适用的换版时点，再查旧版回应。仅凭本账号刷新不得宣称已验另一人可见。实际未覆盖的分支单列。沿用本批证据目录，只留结构及状态。

## 在办案件人工提问分派与确认候选

2026-12-13 · `investigation-war-room-actions-20261213-01` · **单人提问、分派、清空、确认及快速返回已核，跨人改派未验。** 在原 4188 War Room 增加三项明确操作，原只读首屏、历史区间与图谱保留。使用者从本案可用目录提出问题，直接指定或更换处理人，逐项核准已有候选。提问只登记，分派只改办理关系。均不启动模型，不做自由聊天、自动作答、接手审批、整案采用、发布或结案。

### 应用与页面合同

05 在 `services/api/investigation_http/` 通过原用例端口接 [CaseService](../../../../services/api/app/socai2/case_service.py)，新增按案可选目录、可用候选与办理人读源及三项显式写操作。[05 的路由与类型](../../../../docs/operations/evidence/investigation-war-room-actions-20261213-01/05-contract.md#路由与类型)已冻结，作为 04 和 02 的共同输入。接口实现和现场办理另验。沿用原 `GET /war-room` 及比较区间，不扩展告警交接字段。浏览器只回送服务给出的同案选项、预期版本、操作键与必要人工输入。服务从真实会话核定操作者和租户，按本案重新解析选择，拒绝自行填入身份、内部工件与来源指针。以下命令名仅指服务内部。

**先读可用选项。** 路径相对 `/api/v1/socai2/cases/{case_id}/war-room`。`GET /actions` 只给最新 `WarRoomActions`，与主视图核同案、同序号、同题及两个版本。平台先将登录者受控映射的调查租户和用户与原生 `tenant_id / actor_id` 核实，写前也须一致。原生使用服务端受控身份，不取客户端身份。除上节独立回应外，仅显式启用下面三项写入，其他路径继续沿用原配置。不可用、错位和历史视图保留原只读查询。办理选项用 `option_id` 绑定目录或候选的原始来源，不按题干匹配或取最近一轮替换。

| 业务动作 | 界面输入与真实来源 | 服务写入与读回 |
| --- | --- | --- |
| 提问 `POST /questions` | `read_investigation_catalog` 只列本案有效冻结轮次中尚未登记的 `business` 题，排除程序覆盖项，展示题干、范围和证据要求。本批办理版要求 `proposition / next_step`，新增要求保留 `proposition` 必填，`next_step` 可选。无目录说明原因 | 服务还原同一 Run、C1 工件和目录键，调用 `write_investigation_memory(OpenQuestion)`。读回原题、提出人来源、登记序号、待核命题、下一步和未答状态。不得把新题关联到原题的旧候选 |
| 分派 `POST /questions/{question_id}/assign` | 选择原题及同租户 `assignees` 中的处理人，或明确传 `assignee_id=null` 清空。可直接改派，无须接手。空列表不补造账户 | `AssignQuestion` 使用独立 `expected_assignment_version` 和服务解析的处理人或空值。读回处理人、分派版与分派历史。题答、证据、案件负责人和人工任务保持原状 |
| 确认答复 `POST /questions/{question_id}/confirm` | 从本案同题实际分析来源经 `read_investigation_candidate` 筛选可用候选。预览判断、理由、依据角色与版本、反证、缺口和下一步。人核对并填写确认理由。按 `required_checks` 每项从可选 `refs` 中选一条观察和该字段容许的 `allowed_findings` 方向，逐项填理由。无待核成员传空检查列表。 | `ConfirmCandidate` 按原题、`expected_version`、冻结候选来源和 `checks` 重验范围、材料与适用性，服务从原候选恢复答复与引用。不能把案外参考、旧判断或模型建议作观察。核确认人、正式题版、当前依据与按号历史。未决仍可待跟进，暂停时确认前无有效旧答。无候选、过期、缺核或版本冲突不能转正 |

**题目状态显示。** 题目判定 `refuted` 统一显示「与证据不符」，表示所提命题与现有证据不符。`unresolved` 显示「未决」，已有正式答复但仍无法定性。`needs_review` 显示「待复核」，已暂停的题答及其依据只在历史位置查阅。候选预览、正式题答、前后对比及题目来源按同一映射显示。仅改界面标签，保留枚举、已存答复正文、历史原件和字段角色「反证」。顶部「当前判断」的「待复核」另取已采用整案结果的 `business_verdict`，确认一题不会改写整案判定。

**保存边界。** 保留[原命令](../../../../services/api/app/socai2/investigation_memory_contracts.py)的 `operation_key` 和写入回执。同一操作重读一致，换内容不可复用，不重复落记忆。服务按[原写入顺序](../../../../services/api/app/socai2/investigation_memory_store.py)核原案、原操作者及同键原意图。已登记或已确认后，不能因为选项已从可用列表消失就拦掉原操作回执。分派版本和题版各自核验，其他题登记或改派不直接判旧候选失效。只对最新有效对象办理，已结案和历史回看只读，切案清空待办选择。成功按 [`ActionReceipt`](../../../../docs/operations/evidence/investigation-war-room-actions-20261213-01/05-contract.md#回读与失败) 的案号、题号、操作键、序号 `S`，用原 GET 读取 `(S−1, S]`，核 `opened / assigned / answered`、`actor_id`、受影响题及答复和引用，然后刷新最新主视图与选项。提出人取登记位置，确认人取作答位置，处理人取分派状态。失败显示原因，不补默认值、猜测成功或自动重发未知操作。

### 接线顺序与直接验收

1. **05 原生服务。** 复用同案真实目录、人员来源、单包或分批候选的原生资格验证和现有记忆存储。先交字段与路由，再核三类选择与三项命令的写入、按号读取、同键防重及错题、版本冲突、缺核不可写。原 GET 及告警合同保持不变。与 07 协作定向加载本机原生 HTTP，勿中断在途调查。
2. **04 平台与 02 产品可并行。** 以 05 合同为准。04 在既有平台桥接三项显式操作及所需读取，核真实登录、租户与用户映射、窄范围写入配置、错误与回执透传、类型生成。原只读配置不自动取得写入，禁止放开无关路由。02 用同合同做选择、预览、提交、冲突提示和保存后刷新。定向核对无候选、未答、复核前后、改派清空、只读比较与窄屏，复用现有组件测试、类型检查和构建。
3. **03 定向部署，02 一人实点。** 原三项操作可以先验。待[人工回应](#回应整案判断或具体问题)也通过直接验证后，03 同批更新本机原平台必要配置、API 和 Web，核运行版本、真实映射、读取及写入口。02 待 [07 交付同案未确认候选](memory-context.md#常驻调查同轮取用跨案参考)后，真实登录 4188。记录原题与候选的原位置，另从目录提一题、核未答，给选定题分派、改派及清空，确认原题候选。按每次回执重读同案、原题、分派史、确认前后正式答复及依据并核窄屏。若只有一位可办理人，保留改派现场未验，禁止编造人选。无需给新题伪造候选。仅验实际具备材料的分支。

非私密回执在 `docs/operations/evidence/investigation-war-room-actions-20261213-01/`，受控材料仅在 `.local/validation/investigation-war-room-actions-20261213-01/`。只记录步骤、结构及通过状态，不含请求或响应正文、标识、日志、截图及凭据。

### 本机办理与查阅实证

[07 从原轮交接的候选](../../../../docs/operations/evidence/investigation-v2-history-live-20261213-01/07-run.md#受控交接)在办理前保持未确认。03 核基础加载，02 在 4188 以同一真实用户[办理七笔](../../../../docs/operations/evidence/investigation-war-room-actions-20261213-01/02-live.md#已完成且不重做的办理)，05 在[原库独立逐笔核对](../../../../docs/operations/evidence/investigation-war-room-actions-20261213-01/05-live.md)。以本案回执及当时版本为准。已保存操作不重做。

- 三次回应分别绑定现有整案判断、另一道尚无候选的新题和原题。原话、作者、时间和当时版本可回查，回应不改题版、判断或分派。新题从目录登记后分派给本人再清空，分别只改分派关系。
- 复核人根据实际原题及冻结材料逐项查观察和反证方向，显式确认一次。只形成原题正式首答。先前回应转为历史题版，原候选不再可确认，另一题仍未答、未分派。整案判断、来源、调查任务、轮次与调用没有改变。
- [桌面、窄屏和图谱](../../../../docs/operations/evidence/investigation-war-room-actions-20261213-01/02-live.md#只读查看和窄屏)已核原题依据、版本与原件以及未答题隔离。旧自然周期案只读回看首答、暂停和复答，已有整案采用预览打开后退出，未实际采用。新案七笔未验证真实跨用户、改派、单独到期或回应在后轮的使用。[08 已核改判前快照](../../../../docs/operations/evidence/investigation-v2-history-live-20261213-01/08.md)中的原轮工件、确认来源和两题变化。三次回应从原库活动及目标记录追溯，4177 没有单独回应面板。[06 单独到期核验](../../../../docs/operations/evidence/investigation-v2-reply-memory-20261213-01/06-periodic.md)使用隔离库。

### 从判断原轮快速返回

**适用范围。** 对应[浏览与显式写入分开](../specs/socai2-case-investigation-workspace/spec.md#scenario-浏览与显式写入分开)及[同案八步脚本第一步](../../../../docs/investigation/v2-release-acceptance.md#分析员同案验收脚本)。[03 已核基础加载](../../../../docs/operations/evidence/investigation-war-room-actions-20261213-01/03-live.md#运行核验)。[02 现场首查](../../../../docs/operations/evidence/investigation-war-room-actions-20261213-01/02-live.md)从「查看判断原轮」快速切回 War Room，原题可见，提问、候选复核及回应入口消失，整页刷新后恢复。**首查未通过，修正后同案复验通过。** 本步仅修复现有页面往返的读取与状态恢复，不新增操作、请求字段、全局缓存规则、模型调用或后台补写。

1. **重读与恢复。** `CaseRoomActions` 和 `CaseRoomReplies` 都要求挂载后取得新结果。快速返回时仍在缓存有效期内，也须对有读取条件的本案分别重取 `GET W/actions`、`GET W/replies`，不可简单取消新读校验。按最新案、会话和可办理状态核对，选项再核记忆位置、题版与分派版，回应按当前判断或原题及版本独立核对。无候选不能阻挡合法回应。同案、同版本且仍可办理时自动恢复原许可入口，不要求整页刷新、等缓存过期或重新提交。
2. **清除旧视图。** 离开、切案或版本变化时废弃旧选择、弹窗与过期目标，旧请求晚到不得盖掉当前结果。新读期间不开放可能错投的操作。原目标换版只展示新目标可用项，旧回应仍按原版可查。历史、比较、结案、失去办理条件仍依原规则只读。读失败明确提示，可只读重取，不以旧缓存冒充可写结果。已受理或结果未知的写入保持可核对，不因重新挂载再次提交。
3. **直接验证。** 02 用现有组件验证缓存仍有效时立即返回、切案及目标换版。核两路实际发起新读、身份与版本一致、入口恢复、迟到结果不串案和没有新增写入。03 核定向加载后的 Web 资源。02 在 4188 同案记录最新入口和版本，打开「查看判断原轮」后立即返回，先核无需手动刷新已恢复并有两路成功新读，再整页刷新对照同版入口、回应归属、候选和分派状态。原任务及操作回执未增加，本段仅 GET，无 POST 或重复业务写入。
4. **判定。** 只有整页刷新后才出现、原题可读但可办入口缺失、拿旧缓存解锁、串题串案或自动重交均未通过。现场已换版时按新版本核隔离，不将其算作同版恢复证据。基础加载、修复后直接测试、真实快速返回与实际业务写后读回分别记录。

**复验结果。** 修正后 80 项定向检查通过。[03 只更新 4188 Web](../../../../docs/operations/evidence/investigation-war-room-actions-20261213-01/03-return.md#实际读回)。[02 在桌面及窄屏实点](../../../../docs/operations/evidence/investigation-war-room-actions-20261213-01/02-live.md#修正版快速返回实点通过)，不刷新直接返回时实际重取 War Room、`actions` 和 `replies`。与原生同案、同人、同版结果一致。提问、新题分派、整案及两题回应可打开再取消，已确认的候选未重开。切到自然周期案再切回没有串案，最后整页刷新与返回时一致，无业务写入。实际并发换版和第二位用户仍未验，未另外制造待确认候选。

## 前期只读链路

2026-12-12 · [首屏交接](war-room-handover.md)已有共享投影。本步只接同一宗调查的读取，覆盖用户要求的产品页面、平台 Python 后端、调查对外 HTTP、用例、服务和 PostgreSQL。[4177](4177-war-room-overview.md)是同一投影的冻结查阅端，继续由专门会话维护。两条读取路径互不依赖。

## 目的与边界

分析员从原案件页面打开 War Room，直接看该案已有问题、当前有效答复、逐次方向、正反引用、业务变化、分派、缺口和下一步。无案内记忆的案件显示空态。切换案号不带入旧案的记录，服务失败不能显示成无记录。案件采用、影响、任务、发布保持原来源。本步不新增写入、改派操作、自动调查、数据库迁移、外部图谱查询、模型、告警交接字段或配置开关。原入口不连 4177 取数，不用演练数据填充页面。所有运行地址和身份走现有配置，保持离线能力。

```mermaid
sequenceDiagram
    actor U as 调查员
    participant F as SpiritHub 案件页
    participant B as 平台 Python API
    participant H as socai2 对外调查 HTTP
    participant S as CaseService
    participant D as PostgreSQL
    U->>F: 选择本案 War Room
    F->>B: GET 案号与可选比较区间
    B->>H: 按案件读权限与调查服务配置转发
    H->>S: CaseOperations 传租户、案号、起止序号
    S->>D: 同一只读快照核对案件及案内记忆
    D-->>S: 按序的已保存记忆工件
    S->>S: 校验历史，逐题还原前后变化
    S-->>H: WarRoom 或已定义错误
    H-->>B: 响应模型或业务错误
    B-->>F: 同案响应、原状态及错误
    F-->>U: 进展、分工、待跟进和原题依据
```

## 约定和分工

1. **原生调查入口。** `GET /api/v1/socai2/cases/{case_id}/war-room`。路径为 UUID，沿用读身份，不接受客户端传租户。`sequence` 可选正整数，`since_sequence` 可选非负整数，沿用案内记忆序号的有符号 64 位范围。比较区间为 `(since_sequence, sequence]`。省略时保持共享投影的默认基准。显式 `since_sequence=0` 从头看。拒绝重复、未知和非法查询。额外上限校验沿用服务。只有这个业务读取公开，内部记忆写入、模型调用和调度不对外。
2. **错误与空态。** 正常 `200 WarRoom`，含 `case_id, since_sequence, sequence, counts, handover, questions, changes`，字段见[原合同](war-room.md)与[交接增量](war-room-handover.md)。空案有效返回空集合，指定案件或序号不存在为 404，历史无效为 409，非法区间或参数为 422。服务不可用沿用已有错误及平台处理。不得把缺失记录或失败回退到别的案号、最近一轮或 4177。
3. **服务和数据库。** 原生 `external_routes/cases.py → CaseOperations → CaseBackend → CaseService.read_investigation_war_room → read_memory → WarRoomProjection`。同一只读事务核对案件，校验同案 `source_snapshot` 中 `socai2.investigation-memory.v1` 的摘要、归属和序号。数据库层复用已有存储，不新增冗余表。原生导出仅含本条 GET 与可达 Schema，位于 `docs/integration/case-war-room.openapi.json`。核对变更前后的完整原生合同，旧路径与组件不得漂移。
4. **平台后端。** 使用含产品代码的 SpiritHub 本地 `a4a255d0` 为起点，在 `codex/investigation-v2-war-room` 上增加平台同路径的 `socai2_war_room` 操作，沿用 Python 案件读权限与已配置的 SOC bridge。仅同步增量合同，更新平台 OpenAPI 和生成的 TypeScript 类型，核对原路径及无关组件保持不变。原分支、未提交改动、子模块引用及部署不变。
5. **前端。** 案件工作台 `/cases/:caseId/war-room` 复用现有页面路由、浏览器 API 和交互样式。按真实案号请求，默认不传比较序号。定位涉及题，展示保留的证据路径、判断方向、缺口及下一步。未分派和未答分别显示。选择别案或刷新时核对响应身份，不混案。仅使用已有可核实来源。
6. **对照范围。** 原生、平台、产品页在同一接口上并行接线。优先验证本机真实数据库与两层 HTTP，前端使用真实平台读取。复用隔离库已保存的合成案，仅构造必要的本机测试身份和运行配置，记录替身位置，不能宣称正式登录或现场模型验证。既有 4177 验收不替代产品验收。

## 验收步骤

1. 完成现状和改前合同留存，先对本 change 严格校验。原生定向测试验证查询、响应、授权边界及异常，核对完整合同只有 War Room 增量。改前历史兼容用例已在旧路径比较处失败，保留原失败，不放宽既有断言。
2. 平台定向验证转发路径、查询和错误并核对生成类型。前端核对渲染、变化定位、待核、切案与缺失状态。代码和测试限定本入口。独立复核发现序号缺失可能误报空案，交接引用缺失可能漏列。读入时核对有效序号、实际问题与变化及其交接引用，损坏响应显示读取失败并可重试。追加同案缺字段、空态冲突与引用错失的组件测试，再走原产品读取链验证合法响应，保留有效空案和区间内无变化的区别。
3. 临时 PostgreSQL 16 恢复[上轮合成记忆](../../../../docs/operations/evidence/investigation-handover-20261212-01/README.md)，同一案按默认与指定序号经服务、原生及平台读回并比对。产品页验证实际发起请求及对应的展示。验证记录保存在 `docs/operations/evidence/investigation-war-room-http-20261212-01`，原件只留本机。未能贯通的层单列，不把静态页面、测试替身或 HTTP 成功计作端到端通过。收尾定向关闭本批进程并清理临时容器和网络，不发版、不推送。

## 联调结果及代码入口

[本机浏览器和两层 HTTP 验收](../../../../docs/operations/evidence/investigation-war-room-http-20261212-01/README.md)通过。沿用 SpiritHub 的案件工作台，在“协作与跟进”增加 War Room。打开时读取默认比较区间，点击进展可定位原题，能查看正式答复、上次位置、反证路径和负责人。用户刷新案件时同步刷新该案记录。区间查询只在接口层开放。未据此开放改派写入、图谱或整案发布。

| 层次 | 入口与返回 |
| --- | --- |
| SpiritHub 界面 | `web/src/features/soc-cases/CaseWorkspaceFrame.tsx` 注册入口，`CaseWorkbenchDetail.tsx` 随案号装配，`CaseWarRoom.tsx` 展示。`workbench-api.ts` 的 `caseApi.warRoom` 使用生成的 `SocSchema['WarRoom']` 并核对案号、序号、交接引用与空态。读取不完整可重试 |
| 平台转发 | `backend/src/spirithub/api/routes/socai2.py` 注册 `war_room`，检查 `investigations.read`，由 `SocBridge` 按用户与租户映射转发。`bridge_contract.json`、`schemas/platform-api.v1.json` 和 `web/src/shared/api/generated/live.ts` 同步本条增量 |
| 原生 HTTP | [GET 路由](../../../../services/api/investigation_http/external_routes/cases.py#L127)校验参数，依照[用例端口](../../../../services/api/investigation_http/ports.py#L46)和[业务适配器](../../../../services/api/investigation_http/adapters/services.py#L97)调用调查服务。见[原生 OpenAPI 片段](../../../../docs/integration/case-war-room.openapi.json) |
| 服务与数据库 | [只读服务](../../../../services/api/app/socai2/case_service.py#L336)读取[同案工件](../../../../services/api/app/socai2/investigation_memory_store.py#L70)，[共享投影](../../../../services/api/app/socai2/investigation_war_room.py#L227)组装结果。原始正文留在后台。页面接收题答和字段引用，不接收整份告警原件或执行台账 |

## 后续同步规则

后续每次增加 War Room 内容都沿此表核对。先确认记忆原件和来源，再更新投影与原生 GET 的可达字段、平台路由契约、生成类型和案件界面，最后在同案同区间对照实际读回。只涉及已有字段的排版变化无需增改后端。4177 使用同一投影做冻结回放，分别核对线上读取与静态导出的时点差异。对外告警交接字段仍按原合同维护。

## 产品首屏的整案进展

2026-12-13 · 采用现有整案结果配合办理进展。第一步只在 SpiritHub 案件作战室组织原有 GET 返回的数据，不新增模型、后端字段、业务写入、五阶段工作流或部署。沿用后文的来源分工。无目标时仍能了解整案。首屏提供当前判断、最近调查与材料变化、主要疑点和下一步，保留题目详情、分派和调查图谱。案情简报按需生成与独立人工研判仍待讨论。

1. **本步**从已加载的案件详情核对判断与来源，采用、系统说明、范围与时效分列。沿本案历史原顺序取基础调查和固定结果，展示已保存的发现及交付边界。按任务当前版本展示完成反馈和未完待办，按原记忆读取近期入案、正式答复、待核与下一步。只列近期可见记录，分页或缺失明确说明。记录时间只标识发生先后。缺少冻结输入与修订绑定时不声称已纳入或漏核。不同来源分别加载、按本案刷新和报错。浏览不调用模型。
2. **本步验证**复用案件工作台和图谱组件测试，以离线接口替身核对采用来源、系统收尾、无题、旧依据、部分交付、人工反馈和待办、来源错案或错轮、刷新和问题定位。复查实际 GET 和跳转路径，并跑前端类型检查。无新增保存操作。记录在[整案进展验收](../../../../docs/operations/evidence/investigation-war-room-progress-20261213-01/README.md)，组件结果与实际站点验收分开。
3. **后续依赖**同案同一快照的跨来源汇总以及“本轮已纳入”需要调查层返回冻结来源与当前版本的明确关系，再由平台转发、产品联验。此步先保留独立来源和原件入口，不能用时间、题名或最新一轮替代关联。

## 4188 整案进展与同题对照

`investigation-war-room-live-20261213-01` · **Web 直接验证通过，[03 已核本机 4188 部署与静态读回](../../../../docs/operations/evidence/investigation-war-room-live-20261213-01/03-web.md#实际读回)。[新版真实登录后的桌面、窄屏同案核验](../../../../docs/operations/evidence/investigation-war-room-live-20261213-01/02-live.md#真实浏览器核验)通过。** [02](../../../../docs/operations/evidence/investigation-war-room-live-20261213-01/02-ui.md#直接验证)核过 56 项组件测试、类型、构建及离线桌面与窄屏交互。[04](../../../../docs/operations/evidence/investigation-war-room-live-20261213-01/04.md)已核原生同题区间，平台转发与类型为静态核对。本步在原 SpiritHub 关联工作树实现，只更新本机 4188 Web。沿用原有样式、图谱与直接分派展示。业务只读已有 GET，后台和调度保持不变。

**同案核对。** [调查自然周期](task-memory.md#部署通过后走同一案)期间由原版核[首答](../../../../docs/operations/evidence/investigation-v2-periodic-live-20261213-01/02.md#首答现场核验)与[暂停现场](../../../../docs/operations/evidence/investigation-v2-periodic-live-20261213-01/02.md#暂停现场核验)。新版由 02 真实登录，在复答后对照两次正式答复，查上次依据，回看暂停，返回最新，核图谱连线与同区间服务读回。窄屏向下滚动可见疑点和下一步，前后答复上下排列。已采用与最近结果分属不同轮次的情形仅经[组件验证](../../../../docs/operations/evidence/investigation-war-room-live-20261213-01/02-live.md#取数与边界)。[4177 快照](http://127.0.0.1:4177/#20261213T130229457622Z)的[冻结查阅](../../../../docs/operations/evidence/investigation-v2-periodic-live-20261213-01/08.md#查阅验收)单列。

1. **先读整案。** `CaseRoomProgress` 保留当前判断、最新进展、主要疑点、下一步。已采用结果、系统说明和最近一轮整案发现标明来源，部分交付保留缺口。从「主要疑点」的命题或「调查问题与来源」的题干展开原题。点「前后对比」后才按需读取上次答复和本段进展。首屏不为每题预取历史。[按页面回看与查依据](../../../../docs/investigation/v2-case-design.md#怎样对照同一题的两次答复)。
2. **固定同题区间。** `CaseWarRoom → caseApi.warRoom` 沿用[原 GET](#约定和分工)和默认读法。以当前返回的 `case_id / sequence` 固定案件和终点，取同一 `question_id` 的 `previous_answer_sequence` 为上次正式答复位置。按需读 `GET /war-room?sequence=终点&since_sequence=上次位置`。核对案号、两端序号、原题与 `before.answer_sequence`，再对照 `before / current`。起点只含[状态和答复](../../../../services/api/app/socai2/investigation_war_room.py#L29)，要展示旧依据时另读 `sequence=上次位置` 并核同题 `current.answer_sequence`。整案默认区间可从另一题的答复开始，届时本题可能已暂停。上次正式答复只认同题原序号，不按时间或相邻位置推断。首次无上次答复时明确标出，不补造历史。
3. **看变化和暂停。** 只列区间内原题 `change_sequences` 与 `changes[].affected_question_ids` 相符的记录，改派与进展分列。沿 `answer_change` 区分首次、同方向、方向变化。同方向不能推断内容未变。可点该题变化记录的实际 `sequence` 看当时状态并返回最新，保留原首屏。`unresolved` 有正式答复，结论仍未决，`needs_review` 表示待核，`unanswered` 表示尚未答复。暂停的旧答、旧支持和反证只能放在历史栏。读当时的待核原因、变化原因和下一步，不猜暂停时点。无记录、错案、错题、区间不符或失败在局部说明，切案或刷新不得串用旧对照。
4. **顺序验收。** 02 先在关联工作树用已有组件与请求测试核默认首屏、按需参数、上次答复跨默认区间、暂停和复答、错位隔离及图谱跳转，完成类型检查与 Web 构建。通过后 03 只更新原站 Web，核版本、静态资源及后台未变。再由 02 真实登录 4188，沿 `investigation-v2-periodic-live-20261213-01` 的受控同案指针，桌面和窄屏实点首屏、原题、历史位置、返回及图谱，与同区间 GET 核对。只验实际存在的版本，缺项保留未验，不催跑或补数据。

私密指针、页面与网络检查材料仅留 `.local/validation/investigation-war-room-live-20261213-01/`。非私密步骤和状态放 `docs/operations/evidence/investigation-war-room-live-20261213-01/`，分列直接检查、Web 部署及同案实点，三者不相互替代。

## 给 02 的讨论交接 · 整案协作中心

2026-12-13 · **早期只读方案的讨论记录。** 以下按当时界面说明设想。后续办理见[本机实证](#本机办理与查阅实证)，已定新增要求见[版本和操作](#本版已定的人工研判与主动调查)。首期设想是按案只读汇总，原题下沉到二级详情。现有 `GET /war-room` 只读案内记忆，页面取默认区间。调查、结果、故事、活动、任务和[四个图谱场景](investigation-graph.md#产品页入口和题目来源)已有平台转发。缺口在跨来源关联和整案汇总。

| 首屏关心什么 | 现有来源与判断边界 |
| --- | --- |
| 当前判断 | [案件详情](../../../../services/api/app/socai2/case_reader.py#L272)查 `current_assessment.value`、来源、范围与输入时效。沿 `sources[].result_id` 核已采用整案结果，区分[符合条件时系统自动采用](../../../../services/api/migrations/125_socai2_baseline_input_freshness.sql#L66)和[人工显式采用](../../../../services/api/app/socai2/case_adoption.py#L120)。人工采用模型结果仍保留模型来源。[系统收尾](../../../../services/api/app/socai2/baseline_closing.py#L35)也能填入当前判断，`system / system_only` 须单列。缺少采用记录时不拿最新发现补位。 |
| 最新进展 | 按同案调查轮次查执行状态、交付和缺口，结合 `/story`、`/activities` 回到最近入案材料和办理记录，另列未完人工任务。C3 是初判。新轮 C6 保存整案结果后可更新 AI 发现，交付为 `partial` 时列出缺口，采用另查。执行阶段不折算成五段业务进度。 |
| 主要疑点 | 从本案基础调查 `run_id → result_id → findings[].id` 查[已存发现](../../../../services/api/app/socai2/baseline_contracts.py#L90)的范围、正反依据和限制。题级查依据用案号、`question_id` 和记忆序号回到[原材料版本](investigation-graph.md#产品页入口和题目来源)。发现编号、整案问题键和案内题号不能互换。无明确引用时分列。 |
| 下一步 | [交接摘要](war-room-handover.md#范围及接线)按进展、改派和待跟进题回查 `changes` 与原题 `next_step`。[人工任务](../../../../services/api/app/socai2/human_task_contracts.py#L84)按当前修订查负责人、期限、状态和反馈。待核题不自动建任务。案件负责人、任务执行人和原题处理人分开，沿用[直接分派](../alert-investigation-overview-20261212.md#后来的人如何接着查)，无需认领或接手审批。原题改派仅有内部 `AssignQuestion`。 |

**人工研判与题答。** [同轮核查](task-memory.md#同轮调用合同)在补查后、C6 前独立保存候选。复核人显式确认或独立写答后，原题才有正式答复。改派不改答，前后对比按记忆区间看业务变化，暂停的旧答只供回查。评论、任务反馈和正式题答均不自动成为整案判断。独立人工整案研判和额外 AI 案情摘要仍在讨论，本稿不增加模型调用。
