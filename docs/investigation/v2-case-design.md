# 调查 V2 设计 · 从两条高危告警到同案复核

从[本机 4188 案件列表](http://127.0.0.1:4188/cases)进入在办案件，打开「协作与跟进 → War Room」。[本机入口和验收范围](../operations/evidence/investigation-v2-manual-questions-20261214-01/README.md)。

- 只补充情况，点「核实记录 → 补充核实情况」，写下说明后点「保存核实记录」。当前判断和题答不变。
- 要改判，点「当前判断 → 修改整案判断」，填写判定、正文和修改理由，点「保存为新判断」。可保留待复核和还没查清的事项。保存后在顶部看新版本，展开「查看原判断与来源 → 查看原 AI 调查」核对原结论及依据。

这两种操作都不会启动调查。要把候选确认为某一道题的正式答复，请到[原题办理](#分析员从哪里开始)。

**一条低危告警，也能改变对两条高危告警的判断。** 调查要保留原题、当时的回答和证据范围。新增材料影响这道题时，先暂停旧答，再用新旧材料复核。接手的人可以分清当时为什么这样判断、后来变了什么、现在还有什么没查清。

![从告警分诊、事件诊断到持续调查的整体架构](../../openspec/changes/complete-socai2-investigation-chain/alert-investigation-flow.png)

[放大整体架构图](../../openspec/changes/complete-socai2-investigation-chain/alert-investigation-flow.svg) · 图中包含后续处置和复盘的设计。本机实证已走到同题复答和阶段草稿。

**接手时先看材料范围。** [第二波分诊结束时](../operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#续波)，事件已有三条告警，调查仍只有两条，首答对当时案内范围有效。后来事件自动重诊，调查到期接收第三条，受影响的旧答才暂停。服务核对原题并留下候选，复核人确认后写入新答。两轮整案都只交付了部分内容。

[分析员操作入口](#分析员从哪里开始) · [本版功能和验收讨论稿](v2-release-acceptance.md) · [两波案例](#同一台终端上的两波告警) · [入案时点](#新告警何时改变调查) · [一轮调查](#从入站到同题复核) · [模型分工](#每次调用模型要回答什么) · [四版记忆](#一道题的四个记忆版本) · [War Room 首屏](#war-room-首屏怎样交班) · [三份阶段稿](#阶段草稿整案结果和正式发布) · [同案验证](#本机同案验证到了哪里)

## 分析员从哪里开始

**整案复核。** 点「修改整案判断」先读原判定和正文。只补充情况时用「核实记录」，没有外部查询接口也能写。退出弹窗不写入。决定另存人工判断时，写清判定、还缺什么和修改理由。页面自动携带当前版本和范围，无需填写内部编号。如果提交结果不明，先刷新核对判断历史和操作回执，不重复提交。

**换版后看哪里。** 刷新看顶部人工判断、作者、时间和修改理由。点「查看原判断与来源」看前版原文和原 AI 判定，再点「查看原 AI 调查」核当时的范围和交付缺口。旧整案回应留在历史版本。保存人工判断不会消除已有证据缺口，也不能据此认定风险已排除。

**核实具体问题。** 点「主要疑点」中的命题，或在「调查问题与来源」展开原题。可查[首屏四项的数据来源](#war-room-首屏怎样交班)和[同题前后对比](#怎样对照同一题的两次答复)。

1. **想给这道题补充情况。** 在原题旁点「回应此问题」，输入说明，点「保存回应」。没有候选、问题未答时也可以写。刷新后从原处或「最新进展」核原话、作者、时间和对应题版。回应不改题答或分派。
2. **还有疑问，提出问题。** 点「提出问题」，在「想查什么」中写问题，跟进人默认本人，也可选择他人。「从基础题选」可查原答或采用未答题干。需要另查疑点时点原题的「追问」。登记不调用模型。材料和受理条件满足时点「立即调查」或等周期。需要人执行时，另点「交给人核实」并选择执行人。
3. **有候选，先核依据再决定。** 从「待确认答复」或原题点「复核候选答复」。看候选与当前状态的差异、依据方向、理由、反证和缺口。到「案件资料」打开对应原件，逐项核材料版本和实际字段。若列出新增待核项，按项选择已核实的直接观察、核查方向并写理由。本人认可后填写确认理由，点「确认为本题正式答复」。有异议可退出或留下回应，预览不写答复。
4. **确认后，查这道题究竟变了什么。** 刷新后核原题的正式答复、确认记录和依据。点「查依据」，逐条点图上的连线核字段、版本、角色和方向，必要时回原件。首次正式答复没有上次答复。有复答时再用「前后对比」和「查看上次依据」。原题确认前的回应留在当时的题版，另一道未答题不能借用该题的依据。

**前版按什么顺序验过。** 同一位分析员先在 4188 完成[七笔办理](../operations/evidence/investigation-war-room-actions-20261213-01/02-live.md#已完成且不重做的办理)，由[原库逐笔核对](../operations/evidence/investigation-war-room-actions-20261213-01/05-live.md)。整案和两道题各回应一次，另有提问、分派给本人、清空及确认原题各一次。此时整案判断没变。随后[整案复核版加载](../operations/evidence/investigation-war-room-review-20261213-01/03-live.md)，本人在[桌面追加一次人工判断](../operations/evidence/investigation-war-room-review-20261213-01/02-live.md)，用窄屏重新登录查阅。两种屏宽均核过刷新和快速返回。[原库读回](../operations/evidence/investigation-war-room-review-20261213-01/05-review.md)确认原 AI 与旧回应保留，两题、处理人和正式答复未动，调查和模型调用无新增。本次验证覆盖这条办理路径，完整平台 `/health/ready` 在该批返回 503。后续本机补齐 OpenSearch 后恢复为 200。

**查看原轮后怎样继续办。** 点「查看判断原轮」看当时的调查结果，再点 War Room。页面重新读取当前案件、办理选项和回应，不用整页刷新。回到同一版本，原先可用的提问、分派和回应入口会恢复，已确认的候选不会再次开放。首次实点曾丢失入口，[修正版](../operations/evidence/investigation-war-room-actions-20261213-01/03-return.md#实际读回)已在[桌面和窄屏](../operations/evidence/investigation-war-room-actions-20261213-01/02-live.md#修正版快速返回实点通过)核过快速返回、切案再切回及刷新前后一致，往返没有重复写入。

**在 4177 回看同案的两个时点。** 分别打开[改判后的人工版](http://127.0.0.1:4177/#20261213T164925457767Z)和[改判前的原 AI 版](http://127.0.0.1:4177/#20261213T152341891725Z)，点「War Room → 整案判断与来源」。[两份快照](../operations/evidence/investigation-war-room-review-20261213-01/08.md)都已实点并刷新核对，页面没有并排对照面板。

- 人工版点「查看当时采用的判断 → 查看完整原始记录」，可核人工判定、理由、作者、时间和前一版。这里的「未核对」只指**调查依据的时效**。人工判断独立保存，没有可用于这项检查的单一模型来源轮次。前后版本已与原库核对。
- 原 AI 版点「查看采用来源的调查结果」，回看原判定、依据和当时的交付缺口。查历史参考如何进入题级请求，可打开原轮工件。
- 两版都能在「War Room → 题目 → 当前记忆 / 本题历次变化」追到原题确认及新题登记、分派和清空。查回应原话用 4188。4177 没有独立回应面板，归属可从活动及目标记录核对。[查阅回执](../operations/evidence/investigation-v2-history-live-20261213-01/08.md)列明了可核对的记录。

**哪些还没验到。** [单有回应不会发起调查](../operations/evidence/investigation-v2-reply-memory-20261213-01/06-periodic.md)已核隔离库。[下轮选材](../operations/evidence/investigation-v2-reply-memory-20261213-01/06-project.md)已用模型替身验证，[调查执行器](../operations/evidence/investigation-war-room-review-20261213-01/07-live.md)已核加载。仍要核真实下一轮是否按题参考回应、最新 AI 是否与人工判断并列而不自动覆盖、本人能否明确采用合格新结果。跨人改派与查阅、人工新题「立即调查」及无新告警时按期核查也未完成现场验收。

## 同一台终端上的两波告警

> **讲解示意。** A、B、C 和进程名“甲”“乙”只用于说明推理边界。下文的示意判断不代表实跑模型原答。实际验证范围见[本机同案记录](#本机同案验证到了哪里)。

**第一波。** 同一台终端先后出现两条高危告警 A、B。两条记录里的进程名称都是“甲”，进程号不同。它们归入同一事件 E1。调查员决定升案，选定业务目标，把待核问题说清楚。

> 案内告警记录的进程名称是否一致？

在只有 A、B 的范围内，能确认两条记录中的名称相同。进程号不同，不能凭名称相同就认定它们是同一个进程实例，也不能据此认定行为恶意或已获授权。即使名字能直接比对，调查仍要说明判断范围、依据和不能推出的结论。

**第二波。** 事件 E1 又收到一条低危告警 C，记录的进程名为“乙”。当 C 正式进入原调查，“A、B 同名”仍然成立，但已不能回答“全案是否都同名”。系统暂停这道题的旧答。续轮把旧答作为历史判断，重新核对 A、B、C，给出候选。复核人确认后，仍在原题下写入新答。

**第 4 版示意复答**　A、B 同名，C 不同名。在当前三条告警的范围内，全案并非都同名。进程之间是否存在因果联系仍待核。

| 对象 | 回答什么 | 这次怎样变化 |
| --- | --- | --- |
| 告警 | 每条记录实际观察到了什么 | 各自保留原件、材料版本、来源和分诊。低危观察也可成为反证 |
| 事件 | 哪些告警有关联，组合起来如何解释 | 保留成员及当轮诊断。C 归入同一事件后，诊断需要覆盖更新后的成员 |
| 调查（Case） | 人决定查什么，依据是什么，谁来复核 | 首次由人把事件升级为调查。后续按在办关系跟随，沿用原案、原题和历史版本 |

![从三条告警到同一事件和调查，区分同名与同一实例](assets/case-scope-and-evidence.png)

[放大案例和依据图](assets/case-scope-and-evidence.svg) · 先看成员怎样跟随入案，再看证据能支持到哪一步。

## 从入站到同题复核

人决定首次升案的目标，也负责正式确认题答。服务负责跟随在办事件、找出受影响的原题并核查。图中以用户发起的任务说明执行顺序。周期任务沿用相同的题级阶段，发起人与选题依据见[自然周期的技术说明](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/periodic-case-flow.md)。

![一轮调查从冻结材料到整案综合、独立候选和人工复核](assets/case-investigation-round.png)

[放大单轮执行图](assets/case-investigation-round.svg) · 首轮和续轮都经过背景补充、初判和必要的补查。顺序以实际提交点为准。

<details>
<summary>展开两波告警的 Mermaid 流程源码和分支</summary>

```mermaid
flowchart TD
    K["第一波 A、B 经 Kafka 入站"] --> I["分诊与事件诊断"]
    I --> H["人工选择事件和调查目标，升为 Case"]
    H --> O["首轮冻结 C1，登记原题 · 第 1 版"]
    O --> BG["C2 背景补充，准备 C4.materials 材料目录"]
    BG --> E["C3 初判，C4 按需补查"]
    E --> GG["C5 构建图快照，随后提交 C4.routing"]
    GG --> Q["按原题和冻结记忆取材核查"]
    Q --> X["题级阶段结束，独立保存候选或原因"]
    X -->|"仅交接题级用量"| F["C6 用整案材料综合，保存结果与缺口"]
    X -->|"按任务和轮次读取候选"| P["复核人核对原题与证据"]
    P -->|"复核人显式确认"| R{"本题是哪一轮"}
    R -->|"首轮"| A["确认首答 · 第 2 版"]
    A --> N["第二波归入原事件，完成分诊，调查仍在第 2 版"]
    N --> I2["事件到期重诊，按新范围保存诊断"]
    I2 --> B["在办调查到期接收增量，暂停受影响旧答 · 第 3 版"]
    B --> T["周期任务冻结 C1 与待核原题，旧答只供比较"]
    T --> BG
    R -->|"续轮"| D["逐项核实新增材料，确认复答 · 第 4 版"]
    F --> V["另核整案采用和交付范围"]
    D --> W["按记忆序号与报告号回查，交接未决项"]
```

</details>

### 谁把告警变成调查

| 业务动作 | 谁发起，读什么 | 写下什么，下一步怎样用 |
| --- | --- | --- |
| 收到观察 | Kafka 消费端经 [LakeAlertReceiver.receive](../../services/fusion/app/services/lake_alert_receiver.py) 交 [Socai2AlertSink](../../services/fusion/app/services/socai2_sink.py) | 入库时保存告警、材料和事件归属，提交单警分诊。新建事件才同时登记初诊。分诊完成前就能有成员关系 |
| 分诊一条告警 | 调度器交 `AlertTaskExecutor → AlertBasicExecutor`，读取本条选定的业务字段 | [StageResultService.finish](../../services/api/app/socai2/stage_results.py) 保存这次分诊及依据。诊断按匹配的成员与材料版本引用，保留原观察 |
| 诊断一件事件 | `IncidentTaskExecutor → IncidentDiagnosisExecutor` 按当轮成员和可用分诊检查共同点、例外与未知项 | 同样按轮保存事件结论、逐成员判断、发现和未决问题。可由 [StageReadService.read_entry](../../services/api/app/socai2/stage_reader.py) 查回。这时还没有因为风险等级自动建立调查 |
| 首次升级 | 调查员选择一个事件和一个目标。内部命令 [CaseCreateWithGoal](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/opening-goal.md) 交 `CaseService.create_case` | `case_relations.create` 在建案事务保存目标、提交者与来源，返回案和首个任务。登记原题要等首轮输入成功绑定 |
| 跟随原案 | [调查扫描](../../services/api/app/socai2/case_update_scanner.py#L105)先核材料换版，再按接收案、有效诊断、排除项和容量判断哪些成员可入案 | `refresh_current → follow_current → case_relations.follow` 接收适用变化。新增成员和受影响题的记忆变化一同保存，继续沿用原案 |

**谁提出问题。** 人选择事实、成员关系、行为性质、授权或影响中的一项，填写要验证的说法 `proposition` 和下一步 `next_step`。系统按 `question_key` 从本轮目录取得题干 `text`、范围 `scope` 和证据要求 `evidence_requirements`。覆盖检查另算。例子里“名称是否一致”是业务问法，“当前范围内全部同名”是随材料范围变化需要重新核实的命题。建案目标、系统题干、模型回答、复核人四者都能分别追溯。这个带目标的入口属于内部应用服务，不能据此推断已有对外建案表单。

### 新告警何时改变调查

**新告警归入事件时，原答仍按原范围保留。** 只有在办调查实际接收新增材料，且材料影响这道题，旧答才会暂停。看图时可沿“在办案到期”这条线，分别核对事件已有的成员、这一轮已诊断的成员和调查实际纳入的成员。

![告警入站、事件重诊与调查接收入案的时点，以及原题暂停和人工复答](assets/case-periodic-flow.png)

[放大三层流程图](assets/case-periodic-flow.svg) · [技术附页，查看触发条件、写入位置和模型输入输出](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/periodic-case-flow.md#三层如何衔接)

1. **归入事件。** [续波告警完成分诊](../operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#续波)时，原事件多了一名成员。上一份诊断仍对应首波，调查首答和首稿也仍是原范围。此时不能用首答解释新增告警。
2. **事件重诊。** [事件到期](../operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#事件自然周期)后，系统将有变化的成员、原材料修订及对应分诊交给 `incident_diagnosis / check / periodic`。按新范围保存诊断。调查通过[事件来源校验](../../services/api/app/socai2/case_incident_material.py)才能引用这份材料。
3. **纳入调查。** [在办调查到期](../operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#调查自然周期)后，服务跟随原事件接纳增量，记下影响的题号和入案序号。这道题覆盖全案，范围扩大即暂停旧答。可执行输入有变化，才登记 `case_investigation / check / periodic` 并冻结本轮待核清单。

两个周期各自排期。本批先到事件，再到调查。处理人可用 `list_tasks(...).update_state` 查看检查资格、`next_check_at` 和 `auto_expires_at`，用 `read_task` 查实际尝试和轮次。判断是否入案，应核对跟随回执、成员材料版和案内变化。告警到达时间只能说明它何时到达。

### 同一轮的执行顺序

一次调查任务可以定位到一次尝试和一轮执行（Run）。[CaseTaskExecutor](../../services/api/app/socai2/analysis_case_executor.py) 绑定身份与本轮输入，[BaselineExecutor.execute](../../services/api/app/socai2/baseline_executor.py) 编排阶段。编号表示职责，实际调用顺序如下。

| 时点 | 操作和输入 | 保存与去向 |
| --- | --- | --- |
| C1 定范围 | `prepare → claim` 冻结成员、材料版、题目目录、策略与比较基线，绑定任务、尝试和 Run | 首次有效绑定后，`ensure_opening` 用升案人的原目标和稳定操作号登记一次。后轮沿用原绑定，冻结本轮选题及待核变化。`C1.executor` 记录计划和 C6 预留 |
| C2 补背景 | `enrich` 按配置查可用背景。随后 `prepare_evidence` 先准备 `C4.materials` 材料目录及可用查询范围 | 背景结果、目录和缺口给 C3。准备查询范围不表示已经查过 |
| C3 整案初判 | `analyze` 结合本轮成员、问题、有效背景及前后变化 | 留下初判、冲突和补查建议，交程序核实哪些建议可执行 |
| C4 按需补查 | `dispatch_followups` 在允许的范围内分派查询、深入核查、图请求或人工交接 | 保存每项实际返回、限制与未执行原因。无必要不发起额外深入分析 |
| C5 建图，再提交 C4 路由 | `build_graph` 按本轮保留的来源生成节点和关系，回写相应图请求的状态 | 保存图快照，随后提交 `C4.routing` 事务。缺失的外部拓扑保持缺失 |
| 同轮题级核查 | `before_finalize → run_task` 在提交后核验受信身份、任务、尝试、Run、C1、策略和材料。按本轮选题经 `run_investigation_memory` 取材分析 | 独立保存取材、逐项核查、候选或阻断原因。按 `case_id, task_id, run_id` 读回。题级无需等待 C6 结果 |
| C6 整案综合 | `finalize` 使用本轮整案材料、初判、实际补证和图关系。题级环节向 C6 交接用量，候选正文不送入 C6 | `BaselineDelivery → BaselineStore.publish` 保存轮次、结果、报告及交付缺口。`read_run` 查执行，`read_result` 查结论，是否采用另查 |

**哪一步自动。** 在下面两批的实证中，首轮核本次任务登记且尚未回答的题，续轮按本案变化选回原题。后续从 War Room 新提的题，只确认登记和读取。这与无新告警时立即发起或等周期核查的新增要求分开验收。

- **前批本机实测由用户发起。** 增量到达后，受信用户分别发起一次事件检查和一次普通 Case 检查。用户续查优先采用有效的 `question_continuation`。该批没有指定题号，系统从 C1 冻结的[待核清单](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/pending-continuation.md)自动选回原题。
- **自然周期案由周期服务发起。** [扫描器](../../services/api/app/socai2/case_update_scanner.py)只在实际新建 `check / periodic` 任务时同事务保存登记回执。[服务身份](../../services/api/app/socai2/investigation_periodic.py)关联该回执、租户、案、任务、尝试和本轮 Run。执行器核实后只续查本轮冻结且仍适用的待核题。仅填周期标签或留空用户不能取得这一身份，也不会借用升案人。即使整案有变化，没有受影响的题就不回到首题，不额外取材或生成。

两条路径都在 `C4.routing` 提交后核原题资格。可查时先按本轮材料[计量 C6 的需要](../operations/evidence/investigation-v2-continuity-20261214-02/05.md)，分别保留调用次数、令牌和时间，收尾前再核实际余量。已有阻断时只记录未核原因。正式答复仍须人工显式复核。[周期接续](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/task-memory.md#持续跟随的后续接线)已实现，[240 项定向检查通过](../operations/evidence/investigation-v2-periodic-20261213-01/README.md#验证记录)。主例从扫描登记走到新增入案后的同题核查、按号读回和人工确认。存储、尝试绑定、整案外部执行及模型网关使用替身。

**本机实证。** [原 dispatcher](../operations/evidence/investigation-v2-periodic-live-20261213-01/07-deploy.md#本步结果)和[调查 HTTP](../operations/evidence/investigation-v2-periodic-live-20261213-01/05-deploy.md)沿用原有扫描周期和预算。续轮的 `decision.service_origin.registration` 对应扫描登记，`binding.selection=pending` 表示从待核清单选回原题。两层周期均自然触发，未提交手工检查。[执行中保存的候选](../operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#同一轮次的观察与读回)与任务结束后按号读取的一致。完整换版周期和真实跨包综合仍未验。

**怎样回查。** [任务应用](../../services/api/app/socai2/investigation_task_application.py) 的 `InvestigationTaskMemory.read` 读取已存决定、取材范围、缺口、调用和逐题结果。若有 `candidate_source`，按它和原题号读候选。已完成任务的显式 `run` 入口与同轮回调共用[同一决定和原轮预算](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/task-memory.md)，不再为自动分析重复派发一次。预览只回答会选哪些题。

### 每次调用模型要回答什么

分诊看一条，诊断看一组，整案分析解释当前调查，题级核查只回答选中的题。下表列出每一步选择的业务字段及输出。模型只收到当前判断需要的内容，后台保留原件与对应关系。程序负责关联、计数、版本核对和执行，不假设模型记得上次对话。

| 调用目的 | 交给模型的材料 | 要返回的内容和用途 |
| --- | --- | --- |
| 告警分诊，单条观察能支持什么 | 行为、对象、时间、检测标签和可用查询结果。观察与检测解释分开 | `verdict, confidence, rationale, evidence_ids, recommendations`，另存技术映射。用于逐条复核和事件诊断 |
| 事件诊断，哪些成员相互印证，哪些例外 | `members, items, program_facts` 中的成员、时序、原观察与来源角色，配合匹配版本的分诊、反馈和查询结果 | `diagnosis, members, findings, open_questions`，保留逐成员差别与未决问题 |
| C3 初判，目前能解释什么，缺哪类依据 | C1 范围内的 `members, questions, items, program_facts`，区分原件、上游判断、旧判断、人工说明和本轮变化 | `summary, members, findings, questions, domains, conflicts, followups`，为补查和 C6 提供初判 |
| C4 深入分析，仅当需要判断下一项补查时发起 | 指定问题、所缺证据、已核范围、允许的查询绑定及已有业务结果 | `action, binding_id, reason, answer`，提出查询、作答或转交。程序再检查能否执行 |
| 题级单包，命题在本轮范围内是否成立 | `text, proposition, scope, evidence_requirements` 定义要查的题。`applicability, answer, pending, next_step` 和逐项观察、时间、路径、来源、历次用途说明当前依据 | `checks[].ref, direction, reason` 说明每项支持命题、与命题不符或无法判断的理由。`verdict, answer, change_reason, gaps, next_step` 经检查后供逐题复核 |
| 同题多包，仅在材料装不下一包时分开判断 | 局部只读本题及本包必查字段。综合读取同版原题、所有合格包的观察、正反理由、发现和缺口 | 每包先交逐项核查及 `finding, gaps`。条件满足后再核包间关联与冲突，返回 `relations[].refs, finding, reason` 及整题候选。只有局部发现时保留缺口 |
| C6 综合，当前整案如何判断、影响有什么变化 | 本轮有效材料、C3、实际补证、图关系，符合条件时另带历史采用依据 | `analysis, conclusion, closing_note, comparison, impact, recommendations` 供整案结果和报告。题级正式答复仍需逐题复核 |

**预算怎么读。** C1、C2 的材料整理、查询工具、C5、选题、取材、确认和生成阶段草稿都不增加本案的生成调用。查询未发、查空、失败、未知分别保留。模型看业务结果，执行回执留在后台。题级[单包、局部与综合](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/memory-run.md#每轮模型任务)和实际发生的深入分析都占用原 Run 的调用、令牌和剩余时间。先扣已用、留足 C6 所需额度，再决定能否执行。外部插件独立计量，未知令牌或费用保留未知。

[本批首轮](../operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#首轮同一任务)和[自然续轮](../operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#同一轮次的观察与读回)每轮各有 **C3 一次、题级单包一次、C6 一次**。告警与事件另计。题级调用按分析号与步骤号去重，执行回执、轮次详情、历史列表和指定卡片均按每轮三次读回。见[原生 HTTP 核验](../operations/evidence/investigation-v2-periodic-live-20261213-01/05-read.md#续轮终态)。

## 一道题的四个记忆版本

![同一问题从登记、确认、暂停到复答的四个版本](assets/case-memory-versions.png)

[放大四版对照图](assets/case-memory-versions.svg) · [离线切换四版记忆](assets/case-memory-walkthrough.html) · 图中的“未发布”指[当前仅支持阶段草稿](#阶段草稿整案结果和正式发布)。本批第 2、3、4 版各有一份草稿，可在服务内部按报告号读回。

这里的版本是**案内记忆序号**，用来定位某个时点。当时的题版、正式答复位置和分派版各有自己的字段。下表沿用本案实际顺序，其他案件以服务返回的序号为准。

| 记忆位置 | 发生的动作 | 当时打开原题看到什么 |
| --- | --- | --- |
| 第 1 版 · 登记 | 首轮 C1 绑定升案目标，系统登记原题 | `unanswered`。有题目、命题、范围和下一步。即使首轮候选已保存，仍无正式答复 |
| 第 2 版 · 首答 | 复核人核过原始观察和引用后显式确认 | `current.answer_sequence` 指向首答。即使原事件已有新增成员，接收进案前仍按首答时的范围解释 |
| 第 3 版 · 暂停 | 在办调查接收增量，原题范围改变 | `needs_review`。`current.answer`、当前支持与反证均为空。`previous_answer_sequence` 指回第 2 版，`pending_inflow_sequences` 定位待核增量。续轮候选保存后仍在这一版 |
| 第 4 版 · 复答 | 复核人逐项核过新增成员，提交 `ConfirmCandidate` | 最新正式答复生效，上一正式答复仍指第 2 版。保留变化理由、未解决的问题和下一步，前三版仍可按号回看 |

**原题状态怎么看。** 「与证据不符」（`refuted`）是对命题的判断，字段角色仍称「反证」。 待核说明旧答已不适用于当前范围，眼下没有有效答案。未决（`unresolved`）可以是一份正式答复，表示现有依据仍不足以确定方向。候选属于一次分析执行，等待人核对。人可以确认一份保留疑问的答复。新增成员已核，也仍可能有其他待跟进事项。

[按区间复查](../operations/evidence/investigation-v2-periodic-live-20261213-01/05-read.md#人工复答后的-war-room-终态)时，从第 2 版看到第 3 版，能查清旧答何时暂停。从第 3 版看到第 4 版，能核实新答何时生效。要比较两次正式答复，则从第 2 版看到第 4 版，中间保留暂停记录。确认身份与候选来源由内部复核记录核实。

### 暂停后，谁能把答案写回来

1. **先核影响。** C 进入案内时，即使旧答从未引用过它，覆盖全案的命题也需要重核。系统记下入案批次和受影响题，暂停原答，先核实 C 的观察，再判断它与命题是否相符。若只是已引用字段被更正或原件换版，按字段依赖找出受影响题，未受影响的题继续有效。
2. **再读旧答。** 续轮按原题和前答序号取第 2 版，标为 `historical_judgment`。旧答的支持与反证说明上次怎样判断。程序重新取回可用原字段，加上 C 的待核字段。第 3 版的当前答案仍为空，不能把旧判断当成另一条独立观察。
3. **把决定留给复核人。** `read_investigation_candidate(source, question_id)` 展示候选、依据和缺口。复核人填写理由和必要的逐项核查，页面与服务按原来源、原题及预期题版提交。`write_investigation_memory(ConfirmCandidate)` 重新核对适用范围和来源，按首答或增量复答写入 `WriteAnswer` 或 `RecheckAnswer`。有异议可保留未决或另写具名意见，不能改写原候选再称作确认。待核材料换版另走 [ReplaceAnswer](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/replacement.md)，逐一核替代字段。
4. **按需要回到任一时点。** `read_investigation_memory` 用案号和记忆序号重建当时状态。案内序号记录业务变化，题版标识题目内容，答复序号定位某次回答，`assignment_version` 单独记录分派。改派只换跟进人。一次调查轮次与一次记忆变化没有一一对应关系。

### 哪些记忆要存，哪些可以忘

| 类别 | 保留方式 | 下次怎么用 |
| --- | --- | --- |
| 原始观察与上游结论 | 原件归告警、事件和查询服务。案内留成员、材料版本、路径、时间、来源角色和用途。原件会原地改写时，先固定必要片段 | 按原版读实际字段。分诊、诊断、人工陈述和观察各自标明来源，同源转述不能增加佐证数量 |
| 调查决定与题答 | 保留建案目标、范围变更、稳定题号、答复原文、支持和反证、理由、例外、缺口、下一步及前后引用 | 当前有效答复供继续办理。暂停、更正、撤回和改判追加变化，旧版保留当时的适用条件 |
| 执行与协作 | 保存原轮输入映射、模型原答、校验、覆盖、遗漏、候选和操作回执。分派、人工反馈和确认保留各自来源 | 能区分收到、纳入、送达、核过、确认和采用。只把与当前问题相关的业务内容送给模型 |
| 人工回应 | 保留作者、服务时间、原话与所回应的判断版或题版。追加回应不推进题答记忆序号 | 原版可回看。仅回应到期不触发已在隔离环境核实。实际下轮标明人工陈述、与直接证据分开仍待验 |
| 可重建内容 | 临时排序、相似度缓存、中间拼接文本和过期概览可丢弃 | 从冻结目录、记忆序号、字段引用和工件重建。原件缺失时标明无法复验，禁止用同标识的新值替代旧值 |

这套[记忆保留原则](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/memory-contract.md)让接手人能复原**当时依据什么，后来哪条变了**。省略一次模型输入中的无关字段不会删除后台原件，也不会让一段摘要获得正式答复的效力。

### 小案、大案和持续增量怎样取材

- **小案。** [取材流程](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/memory-context.md)先保证原题、原答状态、必须核对的观察、反证和新变化。能容纳就走 `analyze_investigation_context` 单包核查。取材回执保留本轮范围、批次、覆盖和缺失，不能凭装包成功推断已全部核实。
- **大案。** 放不下时按题和证据范围拆包，`analyze_investigation_batches` 先核各包，再让综合步骤核对跨包关系。某包缺失、方向有未处理分歧或剩余额度不足时，列明未综合部分。程序不能按票数拼出答案，单个必要字段超限也要保留缺口。[独立大案](../operations/evidence/investigation-v2-batches-live-20261213-01/07-run.md)的 40 项分诊通过。事件初诊因用户消息正文超过单条字符上限，在发出模型请求前停止，未升案。从 [4177「告警与事件查询」](../operations/evidence/investigation-v2-batches-live-20261213-01/08.md#入口与边界)可看本次失败和成员分诊，当前已发布诊断为空。[试过的一种可逆表达](../operations/evidence/investigation-v2-batches-live-20261213-01/09-projection.md)能还原成员来源，正文仍超限。下一步只评估[事件级分批与综合](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/03-incidents.md#事件级分批与整事件综合)，现行执行器和额度不支持。本批未进入题级分包。
- **压缩。** 仅在能缩短综合输入时，共享同题同版、字段组与用途和方向完全一致的支持性直接观察。`shared_values / value_ref` 省去重复正文，各自的成员、时间、批次、引用和理由仍在。反证、例外、未知和待核变化单列。按分析号和步骤号[读取或展开综合输入](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/summary-compression.md)，可回到原材料版。
- **增量。** 普通续轮自动选回受影响的原题。另有显式的[分包续用](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/incremental-analysis.md)入口 `continue_investigation_batches`，逐包核对目的、范围、字段、材料版和历史依赖，只有可重验的未变部分才可沿用。变更部分重核，再综合。本案验证的是单包续查。
- **历史与开源组件。** PostgreSQL 保存权威版本和工件。LangGraph 编排必查材料、可选历史、分包和汇合。Qdrant 可按历史用途找相似项，须回查原库，旧案仅供参考。同题上一版正式答复取自本案记忆，不依赖跨案检索。Hindsight 按题显式刷新并独立计量。Graphiti、Lossless Claw、Mem0 的[隔离选型](v2-memory-handoff.md)不承担本案正式记忆的写入或采用。

### 本案旧答与跨案历史怎样区分

**自然周期案的旧答可追溯。** 该案续轮从第 3 版的前答位置取回第 2 版，标为 `historical_judgment`。它解释上一次如何判断。要判断当前范围，仍须逐条检查这一轮的原始观察和反证。两轮运行时都没有查跨案历史，状态为 `not_queried`。

**何时才查其他案。** 取材配置须启用 `use_history`。默认文档模式沿用知识文件。要使用[本机专用来源](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/memory-context.md#本机专用历史来源的部署与回核)，须显式选择 `history.source=alert_reference` 的题级配置，并挂载绑定同一租户、集合、配置和原件版本的受控清单。仅部署向量服务不会切换调查任务。专用集合按清单一次性索引可比观察，原件换版后旧引用失效，新增来源须另行纳入清单。

**自然周期案的后续核对。** 续轮结束后，[独立只读核验](../operations/evidence/investigation-v2-history-local-20261213-01/06-cross-read.md)从同一轮 C1、同一取材序号和同一原题恢复输入。检索沿用冻结时间窗和预算，排除案内全部成员，再到同租户原库重建命中的材料和判断。取得了能放入原材料包的案外参考。返回受结果上限和适用条件限制，状态为 `partial`。参考只进入内存中的 `historical_reference`，不占本题正反证字段。没有把它交给模型、补写原轮或改变答案，尚不能评价它对判断质量的影响。

**另一宗案件已在实际请求中使用历史参考。** [跨案新批的首轮](../operations/evidence/investigation-v2-history-live-20261213-01/07-run.md#调查原轮)先排除冻结全案成员，再回同租户原库核材料版本、指纹和适用性。核对原请求及响应，题级单包含 `historical_reference`，历史检索有截断，覆盖为 `partial`。模型给出的候选由[人在 4188 核原件后确认](../operations/evidence/investigation-war-room-actions-20261213-01/02-live.md#0508-可核对与冻结)。历史参考和人工陈述均未作为本题的直接观察。是否改善判断仍无独立证据。

## War Room 首屏怎样交班

从[本机案件列表](http://127.0.0.1:4188/cases)打开案件详情，进入 **协作与跟进 → War Room**。先读「整案进展」，再看「AI 调查发现」和「人工核查」。窄屏先显示当前判断，往下滚动可见主要疑点和下一步。首屏查阅、刷新和历史回看都不发起调查，也不确认答复。要办理请在最新视图选择[具体操作](#分析员从哪里开始)。下表说的更新，是后台处理并保存后，页面重新读取时能看到的变化。

| 首屏 | 看到什么，数据来自哪里 | 新告警进入原事件后，什么会变 |
| --- | --- | --- |
| **当前判断** | 案件详情的 `current_assessment` 提供当前版、来源、时间及范围。人工版可点「查看原判断与来源」。有对应调查时可回到原轮 | 新警归入事件不改判断。本人保存人工判断后顶部切到新版本。只回应和确认单题均不切换。后续新 AI 不得静默替换人工版，真实新结果与显式采用仍待验 |
| **最新进展** | 从已载入的案内变化、最近基础调查和人工任务反馈中，优先列判断形成后的进展，最多三条 | 告警入案、依据更正、原件换版、调查运行和新增正式答复分别更新。发生在判断形成之后，仍需查原轮材料才能知道是否已纳入 |
| **主要疑点** | 取案内交接记录 `followup_question_ids` 指向的待跟进题，先列两条，显示状态和待核命题。点命题可展开原题 | 新材料纳入调查且影响原题时才暂停旧答。只归入事件，或已入案但没有影响这道题，都不会自动撤下原答 |
| **下一步** | 在每条疑点下显示该题登记的 `next_step`。没有内容时标「尚未登记」。实际待办、执行人和已提交的反馈另看「人工核查」 | 随该题正式记录更新。生成候选不会替人确认下一步，写下核查建议也不会自动创建任务 |

**最新发现是否已采用。** 「AI 调查发现」按同案的轮次、结果和发现逐级读取，标明「本轮调查结果」或「当前判断来源」。点「查看本轮结果与依据」可核该轮交付缺口。只完成初判或产生题级候选时，不能拿它填整案发现。整案采用另沿 `sources[].result_id` 核对。[自动采用](../../services/api/migrations/125_socai2_baseline_input_freshness.sql)检查完成状态、来源、范围、材料时效和成员交付等条件。当前由人独立撰写判断时，另受[人工版本保护](../operations/evidence/investigation-war-room-review-20261213-01/05-migration.md)。[人工采用](../../services/api/app/socai2/case_adoption.py)保留模型来源。`system / system_only` 单列为[系统说明](../../services/api/app/socai2/baseline_closing.py)。没有采用记录时，最新发现、正式题答和任务反馈都不能代替它。

### 怎样对照同一题的两次答复

1. **找到原题。** 点「主要疑点」里的命题，页面会展开并定位原题。已不在首屏的题，往下到「调查问题与来源」，展开「查看 … 个问题、答复与分派记录」，在「待跟进」或「其他问题」里点题干。先核对登记位置、命题和下一步。
2. **点「前后对比」。** 对照「上次答复」与「当前答复」或「当前状态」。桌面左右排列，窄屏上下排列。本例第 2 版是首答，第 3 版暂停，第 4 版复答。看两次正式答复要从第 2 版比到第 4 版。首次答复没有上一版可比，页面会说明。
3. **点「查看上次依据」。** 在「回看当时」里查第 2 版的「当时依据」，核对当时引用的支持与反证。点「返回对比」后，若复答带有引用，展开「当前依据」核对新版的支持与反证。
4. **找出为何暂停。** 在「本段进展」找到影响该题的告警入案记录，点「回看当时」。第 3 版显示「待复核」，旧答及其正反依据暂停使用。哪怕服务已经保存了候选，复核人确认前这里仍然是暂停状态。「未决」则表示已经正式作答，现有依据仍不足以下定论。
5. **点「返回最新」。** 关闭回看面板，回到原案当前视图。点原题来源旁的「查依据」进入依据图，点连线查看当前答复引用的字段。图谱的「看变化」沿用整案默认区间。回看历史不会恢复旧答或更改记录。

**为什么默认起点可能不同。** [案内记忆](../../services/api/app/socai2/investigation_war_room.py)的默认区间按整案取，起点可能对应另一题的答复，那时本题可能已暂停。若只从第 3 版看到第 4 版，能解释从暂停到复答，却看不到第 2 版首答。为此，[前后对比](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/war-room-product.md#4188-整案进展与同题对照)按同题 `previous_answer_sequence` 找上次正式答复。区间起点 `before` 没有旧依据，查看时另按该位置读取。分派记录与调查进展分列。

**谁提题，谁确认。** 两波案例由升案人选择目标，服务按首轮目录登记题干。跨案新批由同一位分析员在 War Room 另选目录题，填写命题和下一步。题目处理人负责跟进，提出人、确认人、案件负责人和人工任务执行人分别按记录核实。直接分派或清空不改答复。[整案复核](v2-release-acceptance.md#二-整案可以待复核也可以由人改判)已实测本人保存人工判断。确认原题仅改变这道题的正式答复。前批「采用此结果」只看过预览。保留人工版、对照后续新 AI 并显式选择是否采用还要现场验证。

### 从首屏点进图谱

[四种图谱入口](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/investigation-graph.md)分别回答四个问题。发现号、C1 问题键、案内题号和图节点号不能互换。

| 入口 | 从哪里看，能确认什么 |
| --- | --- |
| 查依据 `basis` | 从正式题答按题号打开支持与反证路径，按原材料版继续核对。暂停期间只留旧答位置。页面展示引用位置，查原值还要回原件 |
| 看关系 `relations` | 打开已有探索快照、成员底图或指定轮次的图。两条观察同名可以对照，缺少连接记录时不画实例间的因果边 |
| 看变化 `changes` | 读取同案区间起止状态和逐次变化，区分新增、暂停、复答和改派。可以解释第 2 版为什么不能直接沿用到第 3 版 |
| 找线索 `clues` | 主动查看本案外的候选及两端对象、时间和匹配依据。查看候选不会把它加入案件或写成事实 |

## 阶段草稿、整案结果和正式发布

**本机服务已部署，三份阶段稿已保存，发布状态均为草稿。** [本批复答后](../operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#原题复答和阶段稿)按各自报告号核对了三份索引和正文。生成阶段稿不推进题答版本。[阶段稿合同](../../services/api/app/socai2/investigation_stage_report.py#L94)将 `publication` 固定为 `draft`。当前版本尚未提供将阶段稿发布为正式报告的操作，产品侧也没有阶段稿全文阅读接口。C6 整案报告有独立的[结果详情](../../services/api/investigation_http/external_routes/cases.py#L251)和[报告工件读取入口](../../services/api/investigation_http/external_routes/cases.py#L288)。

| 当时的记忆 | 草稿回答什么 | 后来怎样复查 |
| --- | --- | --- |
| 第 2 版 | 首答在当时范围内依据什么 | 回到首轮范围及其正式答复 |
| 第 3 版 | 哪些成员刚入案，哪道题已暂停 | 查看待核批次和旧答位置，不把第 2 版当当前答案 |
| 第 4 版 | 原题复核后保留什么判断和缺口 | 查回新答、逐项依据和变更理由。前两份草稿仍按各自原版读取 |

**谁生成，谁能读。** 本批由受信角色显式调用 `prepare_investigation_stage_report`，指定 `operation_key, run_id, context_artifact_id, expected_sequence`。服务核对当时的 C1、案内序号、成员和材料，保存[阶段稿索引](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/stage-report.md)并返回 `report_id`。`read_investigation_stage_report(report_id)` 按原目录和序号重建全文并核对摘要。前批 4177 只展示阶段稿索引，全文由应用服务按号读回。查依据可经 `read_investigation_report_evidence` 定位题版和引用，再由 `expand_investigation_report_evidence` 核原字段。

**整案结果另看。** C6 有自己的整案结论、交付范围和采用状态。自然周期案的[当前判断与最近调查](../operations/evidence/investigation-war-room-live-20261213-01/02-live.md#取数与边界)指向同一轮，未另行提交人工采用。后续跨案新批在页面确认原题，前后[整案判断版和来源](../operations/evidence/investigation-war-room-actions-20261213-01/05-live.md)保持一致。后来[保存人工判断](../operations/evidence/investigation-war-room-review-20261213-01/05-review.md)才更新整案判断，未改动原 C6 结果。两次操作均未发布报告、执行处置或结案。

### 题级完成后整案还缺什么

[两轮交付记录](../operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#两轮整案交付边界)中，题级单包均为 `complete`，C6 的输出单元齐全，结果校验为 `accepted`。这说明请求有返回、结构可保存。整案还要看[实际材料与分析覆盖](../../services/api/app/socai2/baseline_delivery_projection.py#L22)，两轮 `delivery_state` 均为 `partial`。

- **输入有省略。** C1 冻结范围与 C6 最终输入都留下了省略项。核查具体判断，要分别看材料目录和最终送达的字段。能查到原件，只能证明原件在库。
- **背景与关系有缺口。** 部分可选背景来源未接入，对应查询已跳过。图已生成，但没有查询外部拓扑。未查询不能推导为查空，案内关系也不足以说明外部影响。
- **成员已分析，问题仍有未决项。** 每个成员都有分析记录，仍有待核条件和后续事项。逐题确认只能解决对应范围内的问题，建议还要另查实际执行记录。

**续轮另有一处比较引用缺口。** 整案 `delivery.comparison.support_ids` 只引用选定的上轮基线，缺本轮来源，触发[比较引用检查](../../services/api/app/socai2/baseline_delivery_contract.py#L187)。这条提示针对整案前后比较，与原题逐项正反引用分开核。两轮 `prose_quality` 均为 `not_checked`，不能从结构通过推断正文准确。

**后续改良建议。** 先补[整案比较的两侧依据](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/periodic-case-flow.md#续轮-c6-比较段为何仍待核)。给 C6 分列选定的前轮结论和范围、本轮实际可见的成员观察及材料变化。要求先说明范围变化，再判断能否比较。对每个变化说明，分别回查基线与本轮来源，标出范围、版本与缺失的一侧。缺本轮依据时保留原文和提示，不能把变化当作已证实。再按受影响问题列出冻结时省略、最终未送达、背景未查和仍待核的材料。验收时应能从每个缺口定位到原轮、成员及相应记录，无法定位的保留未知。这是后续设计，本批未改检测、补采或重写原答。

## 从调查建议到处置和复查

![调查建议、处置反馈和结案复查的目标回路](../../openspec/changes/complete-socai2-investigation-chain/alert-investigation-feedback.png)

[放大处置回路图](../../openspec/changes/complete-socai2-investigation-chain/alert-investigation-feedback.svg) · 本图是目标流程。建议、决定、执行回执、实际效果和结案分别保存依据。本批没有执行处置或发布报告。

**从建议到反馈。** 按[处置设计](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/06-response.md)，先把建议与对应问题、对象和范围关联，再记录决定、授权内的执行和实际返回。执行完成还要核对效果。只有可证实的反馈才作为变化回到受影响的题。仅有建议、执行结果未知或尚未核实效果时，保留各自状态。

**结案以后。** 现有[案件办理](../../services/api/app/socai2/case_management.py)要求人工操作。调查正在准备或运行时不能结案。有未完人工任务时须说明理由并确认保留，结案不会替人完成任务。可显式重开。设计中的迟到材料还要关联原题与原结案版本，记录是否复查和重开。该回路不在这次同案实证范围内。

## 本机同案验证到了哪里

**自由题与人工任务。** [从 Kafka 到手动续查](../operations/evidence/investigation-v2-war-room-kafka-20261214-02/README.md)。在[本机 4188](../operations/evidence/investigation-v2-continuity-20261214-01/README.md)的「复核候选答复」查看正文和变化说明。在「任务反馈对本题的影响」核对取舍、理由和影响，点「查看原反馈」查当时的任务修订。本机新案的模型明确采用反馈来限定自由题的推断范围，仍保留一项待核。页面只预览后取消，尚未正式确认。报告中另有一道未决目录题引用反馈，整案结论没有直接引用。[4177 取舍与原答](../operations/evidence/investigation-v2-war-room-kafka-20261214-02/README.md#从哪里核实) · [上批收尾中断案的只读复核](../operations/evidence/investigation-v2-war-room-kafka-20261214-02/02-fix.md#本机切换与前批旧案只读复核)

**跨案新批 · 在原轮候选上办理。** 07 从 Kafka 到同案首轮，实际题级请求中有案外参考，C6 前保存候选。[办理前交接](../operations/evidence/investigation-v2-history-live-20261213-01/07-run.md#受控交接)时尚未确认。[03 加载基础办理](../operations/evidence/investigation-war-room-actions-20261213-01/03-live.md#运行核验)后，02 在该案操作，05 逐笔独立复核，见[七笔办理](#分析员从哪里开始)。整案 `partial`，[严格标记扫描](../operations/evidence/investigation-v2-history-live-20261213-01/07-run.md#严格标记扫描)在 C3 备选解释、C6 沿用该解释的输入及 C6 自身原答未通过。该批[人工改判前的 4177 快照](../operations/evidence/investigation-v2-history-live-20261213-01/08.md)已核原轮历史参考、两题变化和确认来源。分派及清空只更新分派版本。后续[同案另存人工判断](../operations/evidence/investigation-war-room-review-20261213-01/05-review.md)没有改动这些记录或原轮交付状态。下文四版和三稿属于另一个自然周期案。

**自然周期案 · 两层自然检查。** [从 Kafka 到人工升案](../operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#首波)后，首轮自动登记并核题。首答由人确认。第二波分诊后，[事件自然重诊](../operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#事件自然周期)，随后[调查自动接收增量并续核原题](../operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#调查自然周期)。两轮候选都在 C6 前保存，脚本以受信角色各确认一次并显式准备阶段稿。[四版记忆和三份阶段稿](../operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#原题复答和阶段稿)均按号核过。案仍在办，整案部分交付。详见[技术流程与调用顺序](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/periodic-case-flow.md)。

[原生调查 HTTP](../operations/evidence/investigation-v2-periodic-live-20261213-01/05-read.md#人工复答后的-war-room-终态)核过四个位置及默认最新读取。原版 4188 核过[首答](../operations/evidence/investigation-v2-periodic-live-20261213-01/02.md#首答现场核验)与[暂停现场](../operations/evidence/investigation-v2-periodic-live-20261213-01/02.md#暂停现场核验)。新版 4188 的 [Web 直接验证](../operations/evidence/investigation-war-room-live-20261213-01/02-ui.md#直接验证)已过，[常驻 Web 已部署并核过静态资源](../operations/evidence/investigation-war-room-live-20261213-01/03-web.md#实际读回)。[新版桌面与窄屏实点](../operations/evidence/investigation-war-room-live-20261213-01/02-live.md#真实浏览器核验)均通过。真实登录后从整案进入同一原题，对照两次正式答复，查上次依据，回看暂停，返回最新并查图谱。新版在复答后回看第 3 版，暂停发生时的记录来自原版。

[现场边界](../operations/evidence/investigation-war-room-live-20261213-01/02-live.md#取数与边界)包括两点。该自然周期案的已采用结果与最近调查指向同一轮，指向不同轮次的情况仅经组件验证。当时的人工核查只读已有记录，没有新建任务或补写反馈。

[自然周期案 4177 快照](http://127.0.0.1:4177/#20261213T130229457622Z)已核两轮记录、四版记忆和三稿索引。查当时的题答与变化可进入 War Room，查候选需看工件原件。详见[冻结与查阅记录](../operations/evidence/investigation-v2-periodic-live-20261213-01/08.md#查阅验收)。

**前批进展 · 用户发起检查。** [前批本机执行记录](../operations/evidence/investigation-v2-inrun-20261213-01/07-run.md)记录了两轮单包核查。增量到达后，受信用户分别发起一次事件检查和一次普通 Case 检查。没有指定题号，服务自动选回原题。复核和阶段稿由验证脚本以受信角色显式提交，没有自动确认题答。四版记忆、对应第 2、3、4 版的三份未发布草稿已按号读回。

两轮题级均完整交付，整案均为 `partial`。记忆里可保留未决答复，上面的“甲、甲、乙”仅作讲解，不能用作实测判断。冻结材料及最终输入有省略，背景查询覆盖不足，图谱缺外部拓扑，仍有未决问题。该批未评估结论准确率，未覆盖新增的周期服务核题、跨包综合、正式发布或处置结案。

**更早的中断记录。** [当时的首轮](../operations/evidence/investigation-v2-task-memory-20261213-01/07-run.md#首轮中断及限制)在 C6 超时后结果未知，任务失败，记忆停在登记。该批未执行题级分析，也没有投递第二波，旧回执与原答仍然保留。后续同轮接线与新批结果不改变这次失败。

前批的 4177 记录仍可按原批次查阅。参见[查阅方式](v2-test-data.md#4177-可以直接查看的记录)和[实施与验收顺序](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/implementation-plan.md#本轮同案顺序验收)。

## 两张原始进度图

以下两张图保留绘制时的验证进度。自然周期、跨案检索与复答的最新范围以[本机同案记录](#本机同案验证到了哪里)及对应回执为准。

### 整体调查进度

![调查 V2 从告警到同案续查的实施进度](../../openspec/changes/complete-socai2-investigation-chain/alert-investigation-progress.png)

[放大整体进度图](../../openspec/changes/complete-socai2-investigation-chain/alert-investigation-progress.svg)

### 记忆模块进度

![题答、证据变化、续查与报告的记忆模块进度](../../openspec/changes/complete-socai2-investigation-chain/investigation-memory-progress.png)

[放大记忆进度图](../../openspec/changes/complete-socai2-investigation-chain/investigation-memory-progress.svg)
