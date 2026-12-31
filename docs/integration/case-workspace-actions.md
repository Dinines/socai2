# 案件空间的人工操作与接口取舍

适用于案件列表、详情、问题与协作、判断、报告和图谱。按[平台调查 OpenAPI](spirithub-socai2.openapi.json)核对方法与路径，按[调查服务合同](../design/socai2-independent-api-v2.openapi.json)说明服务端能力。页面与助手分工另见[办案场景](backend-handoff-20261230/assistant-functional-scenarios.md)。

## 办案主流程

**接手案件 → 看判断和依据 → 按需协作 → 确定处理结果 → 结案。** 这是操作指引，系统只沿用新建、处理中、已结案等已有状态，不新增关卡。

1. 在列表选案，必要时用「管理案件」指定整案负责人，进入概览查看当前判断和依据。
2. 材料充分时直接处理。需要修正判断才修改或采用，有待核事实才进入 War Room。无需为了结案补建问题或任务。
3. 在原题下跟进，需要别人交付结果才委托。反馈回到原题，必要时确认答复或继续调查。
4. 回到概览核对整案判断。结案时核对阻塞中的运行和未完任务。有未完任务时按既有规则确认保留并填写原因。结案不会取消任务，后续有需要再重开。

## 案件分类接口

列表和详情共用「管理案件 → 案件分类」。分类可选真实威胁、信息性、误报或未分类。保存时提交 `operation_key`、`expected_row_version`、`classification`、`source` 和 `source_note`。分类值依次为 `true_positive`、`informational`、`false_positive` 和显式 `null`。人工操作使用 `source=manual` 并填写修改说明。版本冲突后先读取最新版本，核对草稿再保存。用详情或资料 GET 读回。

新版 `CaseDataUpdate`、`CaseView` 和 `CasePageData` 均移除案件 `due_at`。提交该字段会返回 422，包括传空值。列表显示 `business_updated_at`。CSV 已移除 `case.due_at`。任务仍可用自己的 `due_at`，任务到期不改变案件状态。

## 从调查员的动作出发

| 想做的事 | 在哪里做 | 保存后改变什么 | 容易混淆的地方 |
| --- | --- | --- | --- |
| 接手、分派整案、改优先级或结案 | 管理案件 | 案件资料或办理状态 | 没有另一个通用的「审核案件」步骤。负责人也不自动接手每个调查问题。 |
| 判断本案性质，接受或修正 AI 的结论 | 概览的当前判断，或在指定结果预览后采用 | 正式判断版本 | 「待复核」是判断结果的一种，和案件处于新建、处理中、已结案是两个维度。修改分类不能代替修改判断。 |
| 对当前判断补一句核实情况 | 概览的判断补充说明 | 该判断版本上的说明 | 不再单列「核实记录」。如需改结论，必须显式修改或采用。 |
| 弄清一个还没有答案的疑点 | War Room 提出问题 | 可追踪的题目及跟进人 | 已有题目先回应或委托。只有新疑点才追问，保留父题。 |
| 让某人负责推进，或让某人交一份材料 | 题内指定跟进人，或委托核实 | 前者只更新归属，后者创建需要结果的任务 | 同一问题可以委托多人，避免同一人为了接手再建一条任务。 |
| 交代跨问题的独立工作 | War Room 的独立任务 | 没有绑定原题的人工任务 | 任务列表只是查询和办理途径，不再建一份「待跟进」。 |
| 交流情况、传文件 | 案件讨论与附件 | 全案评论或文件关联 | 不调用模型，不自动进入正式判断、证据或任务反馈。 |
| 确认某个答案，或核对一条连线 | 原题确认答复，或链路内复核 | 各自的答复、节点或关系版本 | 不能相互代替，也不会触发结案或响应执行。 |
| 查看调查报告与执行情况 | 报告看结果，记录看轮次，处理记录看人做过什么 | 只读 | 时间线只按安全活动的发生时间组织，协作变更留在原题履历。 |

### 一次协作怎样结束

调查员先查是否已有相同问题。只需同步情况就评论，有确切疑点才登记。若需他人交付材料，在原题下委托，执行人到任务中反馈，跟进人回到原题看同版结果。需要分析时明确发起调查，有候选才确认答复，有方向争议才处理争议。仍有缺口的题目继续跟进。只有判断本身需要变化时才去概览正式改判或采用结果。结案单独办理，未完成任务按服务端返回条件处理。

- **需跟进**使用 [交接规则](../../services/api/app/socai2/investigation_war_room.py) 的 `handover.followup_question_ids`。未答、未决、待复核、存在待核原因、下一步或争议都可能入列。有答复也可能还需跟进。列表「有未完任务」统计有未开始或进行中任务的在办案件数。War Room「需跟进」统计本案需跟进的问题数。它是问题筛选条件，不能与人工待办数量相加。
- **委托**使用 `origin_question_id` 和 `expected_question_version` 定位原题。旧版、取消、未能核对归属的任务不计入本版反馈。任务修订、答复序号和正式判断版本分别追踪。
- **入口取舍**保留一个通用管理入口、一个新问题入口。题内操作保留来源，直接打开原题或原任务。已存在的调查材料和回执保留只读访问。权限不足、读取失败和确实为空分别呈现。
- **联动约束**案件新增成员、原件换版、实施调查、采用判断分别有自己的触发条件。评论、改派和查看记录没有启动模型的副作用。新材料复核沿用原题及证据引用，不能用协作写入暗改已采用的人工判断。

## 逐项清单

以下路径省略 `/api/v1/socai2`。平台案件前缀下共 73 条路径、87 个操作，包括 51 项 GET、31 项 POST、3 项 PUT 和 2 项 PATCH。其中 82 项与原生服务同方法同路径。平台另有文件上传、下载和 3 项旧响应方案操作。案件专用消息、消息保存、旧方案同步这 3 项预留 501。

### 主动案、扩围与执行状态（8）

| 接口 | 使用时机 | 核对结果 |
|---|---|---|
| `POST /cases/proactive` | 主动立案 | 可没有成员。先保存目标、范围和准备状态 |
| `GET /cases/{case_id}/preparation` | 查看准备进度 | 材料是否可用、待核事项和准备失败原因。已启动后查看调查任务 |
| `GET /cases/{case_id}/investigation-plan` | 读调查计划 | 核对范围、版本和拟解决的问题 |
| `GET /cases/{case_id}/plan-start` | 核对是否已启动 | 已返回任务时直接跟进，不重复确认 |
| `POST /cases/{case_id}/plan-start` | 人工确认主动案计划 | 按当前版本提交，跟进首次调查 |
| `POST /cases/{case_id}/scope` | 人工调整或确认扩围 | 记录范围版本。确认增量后检查续查任务，在途轮次保持原有输入 |
| `POST /cases/{case_id}/select-alert` | 选入查询到的已有告警 | 核对新增成员。仅列作证据时不调用 |
| `GET /cases/{subject_id}/analysis-status` | 刷新分析状态 | 区分后台执行与人工委托 |

### 后续变化、补查及报告（9）

| 接口 | 使用时机 | 核对结果 |
|---|---|---|
| `GET /cases/{subject_id}/update-status` | 检查新告警、事件或人工判断的影响 | 核对后到变化与本轮覆盖 |
| `GET /cases/{subject_id}/clues` | 线索回查 | 分清成员、证据和延伸线索 |
| `POST /cases/{case_id}/war-room/questions/{question_id}/rechecks` | 原题补查 | 保留原题与办理标识 |
| `GET /cases/{case_id}/war-room/questions/{question_id}/rechecks/{work_id}` | 查看补查 | 按原题和办理编号核对状态 |
| `POST /cases/{case_id}/war-room/questions/{question_id}/rechecks/{work_id}/answer` | 提交补查答复 | 原题答复不替换正式整案判断 |
| `GET /cases/{case_id}/investigations/{run_id}/partial-report` | 缺少完整报告或交付不齐 | 展示现有结果、失败位置和仍需补证的内容 |
| `GET /cases/{case_id}/results/{result_id}/reports` | 报告列表 | 区分原件和复核版 |
| `POST /cases/{case_id}/results/{result_id}/reports` | 生成人工复核版 | 保留原报告及该次核改依据 |
| `GET /cases/{case_id}/results/{result_id}/reports/{report_id}` | 阅读指定版本 | 同时限定案件、结果和报告 |

### 案件管理与成员范围（15）

| 接口 | 入口或来源 | 功能与影响 | 取舍与原因 |
| --- | --- | --- | --- |
| `GET /cases` | 列表 | 按条件查案件、状态和分页 | 保留。接手案件的入口。 |
| `GET /cases/export` | 列表导出 | 按选定条件下载案件清单 | 保留在列表，详情无须重复。 |
| `POST /cases` | 人工建案 | 分配成员并返回实际接收案件，可能附首轮任务 | 保留。按回执定位，不能假定均回到原案。 |
| `GET /cases/{case_id}` | 各页共用 | 取案件、当前采用判断、成员和基础调查上下文 | 保留共用读取。不是单独功能。 |
| `GET /cases/{case_id}/info-summary` | 概览 | 读取案件汇总及覆盖信息 | 保留。摘要不代替判断原版。 |
| `GET /cases/{case_id}/management` | 管理表单 | 读取可编辑资料、版本、结案条件及任务限制 | 保留。进入结案或重开时读取，冲突时核对最新版本。 |
| `PATCH /cases/{case_id}/management` | 管理案件 → 基础资料 | 改标题、描述、负责人、优先级、严重程度、标签、在办状态 | 合并入口。状态、负责人、严重程度只作展示，统一在表单修改。 |
| `GET /cases/{case_id}/page-data` | 证据与案件资料 | 读取页面资料和证据目录 | 保留共用读取，与办理条件分开。 |
| `PATCH /cases/{case_id}/page-data` | 管理案件 → 案件分类 | 更新分类并记录来源和修改说明 | 使用案件行版本。清空分类传 `null`，不改变整案判断或任务期限。 |
| `POST /cases/{case_id}/close` | 管理案件 → 结案 | 核对调查阻塞条件及未完任务，按需确认并填写理由 | 保留独立提交。不能由修改判断、任务完成或状态编辑代办。 |
| `POST /cases/{case_id}/reopen` | 管理案件 → 重开 | 重新打开已结案件，重开本身不启动调查 | 只在已结案可办理时开放，与结案互斥。 |
| `POST /cases/{case_id}/associations` | 添加告警 / 事件 | 追加关联并按实际接收案返回 | 保留。改变调查范围，独立于编辑资料。 |
| `POST /cases/{case_id}/members/move` | 成员告警 → 移动 | 将指定成员转到目标案件 | 仅在选中成员后办理，核对两案范围，避免隐式改归属。 |
| `PUT /cases/{case_id}/members` | 未见在用页面调用 | 按提交集合整体更新成员 | 不开放整表覆盖按钮。常用新增、移交已有专用入口，保留原合同。 |
| `GET /cases/{case_id}/activities` | 处理记录 | 查询案件处理活动 | 保留为只读履历。区别于告警发生时间线及调查轮次。 |

### 问题与答复（11）

| 接口 | 入口或来源 | 功能与影响 | 取舍与原因 |
| --- | --- | --- | --- |
| `GET /cases/{case_id}/war-room` | War Room、问题依据与变化 | 读取题目、序号、交接、历史答复与争议 | 保留。需跟进来自本次交接，按题去重。 |
| `GET /cases/{case_id}/war-room/actions` | 问题操作前 | 读取当前人员、可选跟进人、候选答复与可办理条件 | 保留。判断是否显示操作，不另做审核队列。 |
| `POST /cases/{case_id}/war-room/questions` | 提出问题、从目录选题、原题追问 | 登记新题。追问保存父题来源，可指定跟进人 | 只保留一个通用新建入口，追问留在原题。登记本身不派工、不调用模型。 |
| `POST /cases/{case_id}/war-room/questions/{question_id}/assign` | 题内指定或改派跟进人 | 设置或清空本题负责人 | 保留在题内。没有任务交付要求时用它，不同时建任务。 |
| `POST /cases/{case_id}/war-room/questions/{question_id}/investigate` | 题内立即调查 | 明确提交针对该题的调查，取得异步任务回执 | 按需显示。与登记分开，受理后查运行状态。 |
| `POST /cases/{case_id}/war-room/questions/{question_id}/confirm` | 题内确认候选答复 | 核对候选和依据后保存正式答复 | 有合适候选才办理。仍有缺口可继续跟进，不改变整案判断。 |
| `GET /cases/{case_id}/war-room/direction-reviews` | 题内方向复核记录 | 读取原答复的支持、反证方向争议及历次决定 | 按题查阅。普通问题不展示专门的空面板。 |
| `POST /cases/{case_id}/war-room/questions/{question_id}/direction-reviews` | 题内处理方向争议 | 裁决依据方向并留下复核答复、理由和缺口 | 仅在存在争议且可办理时提供。与确认候选的输入和保存对象不同。 |
| `GET /cases/{case_id}/war-room/replies` | 题内回应、概览判断补充说明 | 读出原题或原判断版本的人工说明 | 保留同一读取，按对象和版本分开显示，旧版不混入当前版。 |
| `POST /cases/{case_id}/war-room/replies` | 回应问题、补充判断说明 | 写入指定对象及版本的说明 | 保留两个上下文，共用合同。普通说明不产生正式答复或新判断。 |
| `GET /cases/{case_id}/war-room/stage-reports` | 调查报告 → 阶段稿 | 按案或稿件标识读取阶段性汇总 | 移至报告。与最终报告、指定历史轮次分开，协作区不重复展示。 |

### 人工委托与独立任务（6）

| 接口 | 入口或来源 | 功能与影响 | 取舍与原因 |
| --- | --- | --- | --- |
| `GET /cases/{case_id}/tasks` | 题下委托、独立任务与任务查询 | 分页读取案件人工任务及状态 | 保留。仅同题同版有效委托参与反馈进度，读取不全不报零。 |
| `POST /cases/{case_id}/tasks` | 委托核实、创建独立任务 | 同一写入合同。委托传原题、题版和执行人，独立任务无原题绑定 | 保留两种业务来源，一套表单。独立任务只在确有独立工作时使用。 |
| `GET /cases/{case_id}/tasks/{task_id}` | 任务详情 | 读取执行人、内容、状态和结果 | 保留。按真实任务核对，允许原路返回题目。 |
| `PUT /cases/{case_id}/tasks/{task_id}` | 办理任务 | 更新任务、转交、提交反馈或取消，形成任务修订 | 保留在任务内。完成只更新任务，不自动确认答复。 |
| `GET /cases/{case_id}/tasks/{task_id}/revisions` | 任务历史 | 分页读取同一任务的修订记录 | 按需展开，用于核实谁在何时改了什么。 |
| `GET /cases/{case_id}/tasks/{task_id}/revisions/{revision_id}` | 历史反馈引用 | 读取一条确切修订 | 保留只读。审阅引用必须回到当时版本。 |

### 案件讨论与附件（7）

| 接口 | 入口或来源 | 功能与影响 | 取舍与原因 |
| --- | --- | --- | --- |
| `GET /cases/{case_id}/comments` | 案件讨论 | 按案分页查询评论 | 保留在讨论区。与问题答复分开。 |
| `POST /cases/{case_id}/comments` | 发布评论 | 新增全案沟通记录 | 保留。临时交接无需建题，不触发调查。 |
| `POST /cases/{case_id}/attachment-uploads` | 上传文件的第一步 | 平台接收文件并返回文件标识 | 保留内部步骤，用户只看到一次上传操作。 |
| `POST /cases/{case_id}/attachments` | 上传文件的第二步 | 将已有文件标识登记到本案 | 保留。登记失败复用已有标识，避免重复传文件。 |
| `GET /cases/{case_id}/attachments` | 案件附件 | 列出已登记附件 | 并入讨论侧栏。文件与评论是两类全案记录，不能假定一一绑定。 |
| `GET /cases/{case_id}/attachments/{attachment_id}` | 单个附件 | 读取附件元数据 | 保留按需查询，无须另建附件详情菜单。 |
| `GET /cases/{case_id}/attachments/{attachment_id}/download` | 下载附件 | 按案件及附件标识取文件 | 保留在附件行。上传文件不自动成为已采信证据。 |

### 调查判断、采纳与执行记录（15）

| 接口 | 入口或来源 | 功能与影响 | 取舍与原因 |
| --- | --- | --- | --- |
| `GET /cases/{case_id}/assessments` | 概览 → 判断历史 | 读取案件判断版本及来源 | 保留。可追溯此前的人工决定。 |
| `POST /cases/{case_id}/assessments` | 概览 → 修改整案判断 | 基于当前版本保存正式人工判断及理由 | 保留显式提交。与补充说明、案件分类和结案分开。 |
| `GET /cases/{case_id}/results/{result_id}/adoption-preview` | 选择调查结果后预览 | 核对候选结果、当前判断及可采用条件 | 保留。预览只读，不允许看报告就替换判断。 |
| `POST /cases/{case_id}/results/{result_id}/adopt` | 确认采用调查结果 | 明确采用指定结果并变更当前判断 | 保留在结果上下文。保留原版本保护，不能用最新运行覆盖人工判断。 |
| `POST /cases/{case_id}/investigations` | 调查进度 → 发起调查 | 按指定模式提交案件调查，返回受理回执 | 保留案件级入口。单题调查使用题内操作，不能双发。 |
| `GET /cases/{subject_id}/analysis-tasks` | 调查进度、活动列表 | 分页读取后台分析任务 | 保留只读，不纳入人工任务待办。 |
| `GET /cases/{subject_id}/analysis-tasks/{task_id}` | 分析任务回执 | 读取单次受理任务的进度、错误或结果关联 | 保留。区分排队、运行、交付和被采用。 |
| `GET /cases/{case_id}/history` | 调查进度、结果选择和任务来源 | 按页读取结果历史及轮次上下文 | 保留内部查询。与调查目录不同，不增加第二套历史菜单。 |
| `GET /cases/{case_id}/investigations` | 调查记录、报告目录 | 按条件读取调查轮次及对应报告线索 | 保留。调查记录是轮次目录，报告是独立读者视图。 |
| `GET /cases/{case_id}/investigations/{run_id}` | 指定轮次链接 | 定位本案特定调查及其目录信息 | 保留，防止定位失败时误开最新轮次。 |
| `GET /cases/{case_id}/runs/{run_id}` | 调查详情 | 读取指定运行过程与状态 | 保留。回答这一轮执行了什么。 |
| `GET /cases/{case_id}/results/{result_id}` | 结果与判断来源 | 精确读取一份结果及依据 | 保留，同一轮可有多个结果。 |
| `GET /cases/{case_id}/runs/{run_id}/artifacts/{artifact_id}` | 按轮查看工件 | 读取给定轮次中的保存工件 | 保留，优先使用有明确轮次的引用。 |
| `GET /cases/{case_id}/artifacts/{artifact_id}` | 按案查看工件 | 按案内工件标识读取保存内容 | 仅用于案级引用，不能借此跳过原轮次校验。 |
| `GET /cases/{case_id}/runs/{run_id}/materials/{material_id}` | 材料详情 | 按轮定位原始调查材料 | 保留只读。核验事实时按需打开。 |

### 攻击链、对象、依据与证据（10）

| 接口 | 入口或来源 | 功能与影响 | 取舍与原因 |
| --- | --- | --- | --- |
| `GET /cases/{case_id}/attack-chain` | 攻击链路 | 按指定来源读取原始或复核版节点与关系 | 保留在链路。报告原版和当前复核版分开。 |
| `POST /cases/{case_id}/attack-chain/reviews` | 链路内复核 | 保存节点、关系的人工决定及其版本 | 仅在链路上办理。不能据此确认问题、改调查判断或发起响应。 |
| `GET /cases/{case_id}/story` | 调查记录 → 案件故事 | 按条件合看告警、基础调查和已完成人工任务 | 保留在记录下。调查员查阅办理过程时使用，安全活动时间线仍单独展示。 |
| `GET /cases/{case_id}/members/{alert_id}/relations` | 单条告警的相关对象和轮次 | 查本案成员对应的原始关系 | 按需展开。保留原成员范围。 |
| `GET /cases/{case_id}/exploration-candidates` | 图谱 → 候选线索 | 分页取可继续查阅的关联线索 | 保留。候选不自动并案或成为事实。 |
| `GET /cases/{case_id}/exploration-base` | 图谱 → 资产关系 | 读取成员底图或特定轮次底图 | 保留。指定轮次不借用其他快照。 |
| `GET /cases/{case_id}/exploration` | 图谱 → 资产关系 | 没有指定轮次时查询已保存探索快照 | 保留读取。明确无快照才读取底图，失败不能解释为空。 |
| `PUT /cases/{case_id}/exploration` | 旧探索编辑组件 | 保存图谱探索快照 | 当前主路由未挂载旧编辑器。暂不开放保存入口，无需复制到攻击链。 |
| `GET /cases/{case_id}/related-cases` | 关联案件历史组件 | 读取相关案件及关联原因 | 主路由未见挂载。保留查询，接入前确认和现有关系视图的区别。 |
| `POST /cases/{case_id}/evidence-index` | 后台证据索引 | 显式发布证据目录版本 | 保留服务能力。页面已去掉手动发布，用户查看证据无需再点一次。 |

### 响应与助手边界（6）

| 接口 | 入口或来源 | 功能与影响 | 取舍与原因 |
| --- | --- | --- | --- |
| `GET /cases/{subject_id}/response-advice` | 概览 → 响应建议 | 读取当前采用判断对应的独立建议 | 保留描述性建议。后台操作定义不作为案件操作按钮。 |
| `GET /cases/{case_id}/results/{result_id}/response` | 历史调查提议 → 计划记录 | 按结果及提议标识查询已有响应计划、审批和执行回执 | 案件内按需只读查阅，无原计划时如实提示。审批对象是响应计划。 |
| `POST /cases/{case_id}/results/{result_id}/response` | 独立工作台 → 导入计划 | 平台将该提议导入响应计划，导入不代表执行 | 保留在独立工作台，案件内不展示此操作。 |
| `POST /cases/{case_id}/responses/{plan_id}/sync` | 回写响应回执 | 平台预留回写路径，当前返回 501 | 未接通，不开放，不把查看计划当作已回案。 |
| `POST /cases/{case_id}/ai/messages` | 案内 AI 对话 | 预留向案件助手发送消息，原生返回 501 | 不开放。与登记调查问题和外部助手复盘均分开。 |
| `POST /cases/{case_id}/ai/messages/{message_id}/save` | 保存 AI 消息 | 预留把指定消息带回案件，原生返回 501 | 不开放。不存在自动保存对话为证据的流程。 |

## 跨模块入口和旧路径

- **成员告警管理**由 `CaseMembers → SubjectCommands` 处理。先用 `GET /alerts/{alert_id}` 核对当前版本，再按单条或批量调用 `PATCH /alerts/{alert_id}/management` 或 `POST /alerts/management-batch`。按钮明确指向所选告警，不更改整案负责人或判断。选人复用 `GET /people` 和题内可选人员。
- **调查过程**复用 `/analysis-runs` 下的步骤、工件读取。后台分析任务与人工任务使用不同标识，深链必须按页签区分。详见[分析任务](analysis-tasks-http.md)。
- **外部助手**的「交给安全助手复盘」打开独立助手上下文。它不会登记 War Room 问题。旧 `?ask` 只解释案内对话不可用。缺少对象提问能力时不把对象问题降为全案问题。
- **原有响应计划**　`investigations/RunViews.tsx` 在案件内只提供「查看响应记录」。点击后才读取原提议的审阅与执行回执。独立工作台仍可从 `CaseResponseProposal` 进入原有计划操作及 `/responses/{plan_id}`。与[响应建议](response-advice.md)分开。新的建议不会自动导入计划，历史回执也不能算作本次执行。
- **旧页面与接口** `SocCaseListPage` 和 `soc-cases/api.ts` 引用 `/soc/cases`，当前案件主路由挂载的是 `CaseWorkbenchList` 与 `CaseWorkbenchDetail`。旧详情、旧 PUT 管理包装不能当作第二套在用管理流程。旧任务和评论地址作为直接定位保留。知识库案件导入及检索不属于本次案件操作。
- **零告警主动案**　按准备、确认、任务与结果判断当前进度。已启动的案件优先显示调查结论和证据缺口。同范围再次调查可沿用已保存的范围，无需人为补一条成员告警。
- **保留范围**未见主路由调用只表示在本次核对范围内没有找到入口，不能推断没有其他消费者。本轮不删除服务接口、不迁移历史记录、不变更告警合同，不单独增加角色或审批配置。

## 实现定位与核对方法

- SpiritHub 前端的 `web/src/features/soc-cases/` 下，清点 `CaseWorkspaceFrame`、`CaseDossierPane`、`CaseManagementDialog`、`CaseRoomActions`、`CaseRoomReplies`、`CaseTaskDrawer`、`CaseJudgmentReview`、`CaseStageReports` 和 `ChainReview`。后台文件上传与响应计划由平台 `backend/src/spirithub/api/routes/soc_files.py`、`soc_responses.py` 承接。
- socai2 入口见[案件与 War Room](../../services/api/investigation_http/external_routes/cases.py)、[调查目录](../../services/api/investigation_http/external_routes/case_investigations.py)、[人工任务](../../services/api/investigation_http/external_routes/tasks.py)、[预留助手](../../services/api/investigation_http/external_routes/case_ai.py)和[攻击链路](case-attack-chain.md)。前端封装、网关路由、原生业务接口分别核对，表中同一方法同一路径只计一次。
- 复核时从平台生成合同提取案件路径下的 HTTP 方法，将每一对方法和路径与表格逐项比对，另查路由挂载、组件条件、写入目标和读回路径。静态核对不证明每个写接口都在真实站点执行成功。
