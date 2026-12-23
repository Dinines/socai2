# 页面助手接口参考

[功能清单和示例问法](page-assistant-read-api.md) · 面向 SpiritHub 后端、页面和调查服务联调。

核对基线为 SpiritHub 主线 `99dbb9e2`、对应 socai2 `038c182f1`。本文按源码与 HTTP 合同整理，未用线上助手发消息或提交办理。本轮沿用现有业务接口，新增的资源名仅为助手适配建议。

三个页面的业务接口已单独在 21 验证。见[逐页调用约定](page-assistant-pending.md)和[实测范围与限制](page-assistant-21-validation.md)。

## 1. 一条请求如何走

1. 页面在详情处跳转到 `/assistant?promptbook=…&…&autorun=1`。告警用 `alert-deep-triage`，事件用 `incident-evidence-enrichment`，案件用 `case-evidence-review`。前两个可选 `time_range`，案件可选 `run_id`、`result_id`、`compare_result_id`。首版告警和事件入口只带主体 ID，指定历史轮须另行选定，不能假设已经传入。
2. SpiritHub 持有会话、用户身份、审批和展示。发送给平台的 `promptbook` 结构为 `{"id":"case-evidence-review","inputs":{"case_id":"<案件 UUID>","result_id":"<所选结果 UUID>"}}`。占位符执行前替换成真实标识。未选结果时省略该键。普通文本提问沿用 `question`。
3. 平台通过 `query_soc(resource, params)` 调工作台业务接口。以下业务路径省略同源前缀 `/api/v1/socai2`。沿用平台登录身份和中转层的现有主体校验。执行前校验选中对象属于当前案件、轮次、问题和版本，切换主体清空旧选择。标准扫描告警与工作台告警共用入口，平台预取确认 `alert_origin=socai2` 后才走调查侧告警查询。
4. 程序完成 ID 关联、版本、分页、数值和状态比较。助手只对取到的必要事实解释原因、缺口和下一步，输出“判断或状态、证据链接、适用范围、仍需确认”。没有依据的地方说明未核实。点击查看原件时按引用取回。不把全案、材料全文、模型原答或执行日志默认放进对话。
5. 提问和读回不发起分诊、诊断、调查或写库办理。要推进工作时，显示拟操作、对象、范围和影响。现有动作走 `manage_soc_action` 的确认流程，未接入的动作跳转原页面。只读剧本不在同轮代用户提交。

### 已注册的 20 个工作台查询资源

一行内的资源和请求按顺序对应。查询参数只传当前问法需要的项。助手机器可见的返回是精简后的投影，HTTP 响应字段需按下文逐个保留。这里不计另外两项平台响应预案查询。

| `query_soc.resource` | 参数 | 调查侧 HTTP 路径 |
| --- | --- | --- |
| `alerts`、`incidents`、`cases` | `q`、`severity`、`handling_status`、时间窗等筛选，`limit`、`cursor` | `GET /alerts`、`GET /incidents`、`GET /cases` |
| `alert`、`alert_objects` | `alert_id`，对象页可按对象类型筛选 | `GET /alerts/{alert_id}`、`GET /alerts/{alert_id}/records/objects` |
| `alert_analysis`、`alert_analysis_run` | `alert_id`，目录可带 `before_run_id`，详情必传 `run_id` | `GET /alerts/{alert_id}/analysis`、`GET /alerts/{alert_id}/analysis/runs/{run_id}` |
| `alert_material` | `alert_id`、`material_id` | `GET /alerts/{alert_id}/materials/{material_id}` |
| `alert_incidents`、`alert_similar`、`alert_same_host` | `alert_id`，相似候选可带时间窗、`limit`、`cursor` | `GET /alerts/{alert_id}/records/incidents`、`GET /alerts/{alert_id}/review-candidates`、`GET /alerts/{alert_id}/same-host-alerts` |
| `incident`、`incident_members`、`incident_objects` | `incident_id`，成员及对象按页读 | `GET /incidents/{incident_id}`、`GET /incidents/{incident_id}/records/members`、`GET /incidents/{incident_id}/records/objects` |
| `case` | `case_id`，一个资源并行读两处 | `GET /cases/{case_id}`、`GET /cases/{case_id}/info-summary` |
| `case_tasks` | `case_id`、`limit`、`offset` | `GET /cases/{case_id}/tasks` |
| `case_investigation` | `case_id`、`run_id` | `GET /cases/{case_id}/investigations/{run_id}` |
| `case_result` | `case_id`、`result_id`，显式双结果比较可传 `compare_result_id` | `GET /cases/{case_id}/results/{result_id}`，比较时对两个结果分别读取 |
| `analysis_runs` | `subject_type`、`subject_id`、`run_kind` 等。助手的 `after_run_id` 用于比较，不直接拼给 HTTP | `GET /analysis-runs` |
| `people` | `q`、`limit` | `GET /people`。问题办理人优先用本案可选人员 |

## 2. 先对齐已有字段

| 用户遇到的风险 | 核对结果 | 后端调整建议 |
| --- | --- | --- |
| 人工说了原因，助手读不到 | 告警详情的 `feedback` 保存 `verdict`、`rationale`、`assessed_at`、`input_material_id`。平台现投影取 `note/comment` 与 `updated_at/created_at` | 工作台来源按原字段取值，保留 `facts.latest_feedback_id`。将反馈材料与 `triage.input_material_id` 各自核对。判定不同不等于同版改判。 |
| 人工改判后仍只讲 AI | `case.current_assessment_id` 对应 `current_assessment.value.id`。助手拿的是外层 `id`、`summary/conclusion`、`source_result_id`。摘要 `page_data.determination` 能显示正文，不能单独确定来源 | 取 `value.origin/validity/conclusion/reason/adopted_at`、`value.human_verdict`、`value.previous_assessment_id`。模型业务判定取外层 `current_assessment.business_verdict`。按 `sources[].result_id` 核对采用来源，支持多来源或无结果来源。返回 `input_freshness`、`covers_current_members` 与 `uncovered_current_alert_ids`。无当前判断时单独显示未采用的结果。 |
| 指定旧轮却拿到最新结果 | 平台 `_extract_case_result_pair` 优先取显式结果，否则从目录取首个，单独的 `run_id` 未参与这一步选取 | 传了轮次就先查 `case_investigation`，从 `item.result_refs[]` 选 `result_type=case_result`。多个结果请用户选择，零个报告该轮无结果。核 `result.case_id` 和 `source_run_id`。默认历史比较以该轮 `comparison_result_id` 为准，用户自选对比另标明。 |
| 把预览当作全量、把文字相似当同一题 | 平台案件投影有成员、关联事件、对象及发现/问题数量限制。双轮比较会按规范化题文配对 | 每个局部清单返回实际展示数、总数或未知、是否截断及续读方式。区分案件目录题、War Room 原题、同文线索。只有 `question_id` 和版本吻合才能沿用原题的答复或任务。 |
| 人工任务创建或办结可能提交失败 | `create_case_task` 及 `commit_case_followup` 的任务子请求缺 `expected_scope_revision`。`update_case_task` 没传办结所需的 `result_scope`。助手的任务列表也未保留原题版本与核实范围 | 从最新案件取 `case.scope_revision`，编辑另带任务 `row_version`。传原题绑定、核实范围和来源，见第 4 节。缺真实版本时先刷新，不填 1。组合办理逐项报成败，已写入的评论不可重复提交。 |

字段依据见[告警反馈](../../services/api/app/socai2/subject_management.py)、[案件详情组装](../../services/api/app/socai2/case_reader.py)、[任务写入合同](../../services/api/app/socai2/human_task_contracts.py)。上表列出静态对接差异，未修改平台源代码或既有告警字段。

## 3. 建议新增的助手读取资源

**以下建议只扩展平台工具，复用已经存在的调查 GET。** 首批先做前三项。资源名不能在注册前直接交给模型调用。

| 建议资源 | 输入与调用 | 最小返回与回答边界 |
| --- | --- | --- |
| `incident_analysis_run` | `incident_id`、可选 `run_id`。按指定轮查 `GET /incidents/{incident_id}/analysis/runs/{run_id}`，未选轮查 `GET /incidents/{incident_id}/analysis` 的 `current` | `run.id/state/delivery_state`、`is_current_pointer`、`freshness`、`valid_for_current_input`、`input_selection`、`analysis_coverage`、`partial_analysis.available`。最近尝试另看事件详情，不把失败轮保留的片段当成采用诊断。 |
| `analysis_tasks` | `subject_type`、`subject_id`、可选 `task_id`。固定映射到 `GET /alerts/{subject_id}/analysis-tasks`、`GET /incidents/{subject_id}/analysis-tasks`、`GET /cases/{subject_id}/analysis-tasks`，指定任务沿已校验的 `status_url` 读取 | `status`、`reason_code`、`active_step`、`latest_run_id`、`results`、目录的 `update_state.next_check_at`。区分待执行、已跳过、未知和已完成。计划时间不保证届时已经运行。 |
| `case_war_room` | `case_id`、可选 `since_sequence`、`sequence`。查 `GET /cases/{case_id}/war-room`。可在助手端按 `question_id` 过滤该案返回 | 返回区间、`counts`、`handover`、`changes[].affected_question_ids`、`questions[].before/current`、`change_reason`、`support/counter`、`pending_reasons`、`next_step`。先讲变化和待办，追问才展开题目证据。 |
| `case_question_context` | `case_id`、可选 `question_id`，读 `GET /cases/{case_id}/war-room/actions`。需回应时分页读 `GET /cases/{case_id}/war-room/replies` 并按对象和版本筛选 | `catalog[].answer/registered_question_ids` 是基础题与已登记问题的联系。核对 `questions[].version/assignment_version/investigation/candidates`。正式回答取对应原题的 `current.answer`。人工回应按 `target` 和 `is_current` 标注，候选不替代已确认答复。 |
| `case_task_revision` | 先 `GET /cases/{case_id}/tasks/{task_id}`，再 `GET /cases/{case_id}/tasks/{task_id}/revisions/{revision_id}` | 对照 `origin_question_id/origin_question_version`、`current_revision_id`、该修订 `result_text/result_scope/source_refs` 与本轮实际引用。能证明“已反馈”“已供调查参考”“已在结果中引用”中的哪一步就说哪一步。 |
| `case_assessment_review` | `case_id`、可选 `result_id`。读 `GET /cases/{case_id}/assessments`。指定结果读 `GET /cases/{case_id}/results/{result_id}/adoption-preview` | 当前和候选、覆盖差异、`input_freshness`、未完工作、`can_adopt`、`refusal_reasons`。令牌留在办理端，不发给模型。 |
| `case_related` | `GET /cases/{case_id}/related-cases`，用 `limit/cursor` 分页 | `items[].relation_types/continuation/shared_incidents/case_url` 说明可证实的关联。共享事件、续案链、语义相似和调查真实采用的历史判断分别表达。 |

**事件数量口径。** `input_selection.total_member_count = selected_count + omitted_count`。当覆盖数均可核实时，选入数等于 `analysis_coverage.analyzed_count + unresolved_count + not_analyzed_count`。已分析数包含待核，即前两项之和。用 `selected_alert_ids` 和 `covered_alert_ids` 查某条是否在范围内。历史无回执或字段为 null 时显示未知。当前成员与当轮入选集合的差集可能含当时未入选成员，不能直接说都是新增。

**增量记忆口径。** 用户明确“从上次看完之后”时，用同用户同案上次成功展示的 `sequence` 作为不含起点的 `since_sequence`。截止序号取本次返回值。首次查看可取 `since_sequence=0`，省略起点则按服务默认范围展示。按截止点读历史时，不能把最新 `actions` 当作当时状态。人工任务修订、分析任务 ID、调查 Run ID、War Room 序号和助手会话序号互相独立。

## 4. 需要确认的办理动作

先判断用户想“问清楚”还是明确要“登记、办理或调查”。未明确要求执行时仅提供原页链接。使用原有审批卡或页面确认，按当前身份重新读取版本和可办理条件。每个新办理意图生成一个 `operation_key`，同一未明请求保留原键先查状态，不能改键重复提交。

### 平台已有审批动作

已有 `manage_soc_action` 注册不代表已通过实站写入验收。按当前权限及剧本允许的范围显示，调查侧不替用户做决定。

| 目的 | 平台动作 | 业务调用与复核 |
| --- | --- | --- |
| 对明确选择的告警提交人工反馈 | `triage_soc_alerts` | `POST /alerts/{alert_id}/feedback` 或 `POST /alerts/feedback-batch`。单条带 `expected_row_version`、`disposition`、`reason`，批量逐条确认 ID 与版本。相似候选默认不勾选。提示是否影响处理状态，重读 `feedback`。 |
| 事件升级调查 | `escalate_to_case` | 从当前事件建案用 `POST /cases`，提交标题、明确的 `incident_ids` 和操作键。先显示现接收案及目标，已有在办案时优先跳转。已受理首查另查任务。 |
| 分配负责人、更新事件状态 | `assign_soc_owner`、`update_incident_status`、`batch_update_incidents` | 分别使用原有主体管理接口。案件负责人、原题跟进人和任务办理人各自独立。 |
| 案件留言、人工核查、组合跟进 | `add_case_comment`、`create_case_task`、`update_case_task`、`commit_case_followup` | 评论走 `POST /cases/{case_id}/comments`。任务按下表补齐。组合跟进分别核评论、任务和状态，不用一张审批卡推断全部成功。 |
| 结案及重开 | `close_case`、`reopen_case` | 沿用已有案件生命周期办理，单独展示对象及后果，不随采用判断或回答问题自动执行。 |

### 调查侧已有，推荐先跳原页的操作

下表各业务写入均需 `operation_key`。其他入参以当前页面读取到的值为准。初版由助手预填问题或转到原页面，无需把每项写操作都注册成工具。

| 意图与现有接口 | 关键入参 | 成功后怎么核对 |
| --- | --- | --- |
| 自由提问或追问 `POST /cases/{case_id}/war-room/questions` | `proposition` 必填，`next_step` 可选。自由题不传目录，目录题传 `option_id`，追问传 `parent_question_id + expected_parent_version`。目录与追问互斥。可指定 `assignee_id`，否则默认提出人 | 先看 `actions.can_open`、已保存的目录答案和 `registered_question_ids`。相同问题默认打开原题，不自动重复登记。回读 `question_id`、`sequence`、`assignment_sequence`。 |
| 改派原题 `POST /cases/{case_id}/war-room/questions/{question_id}/assign` | `expected_assignment_version`、`assignee_id`。使用该案可用人员 | 只改跟进关系，回读题目当前办理人。 |
| 回应问题或判断 `POST /cases/{case_id}/war-room/replies` | `body` 加 `target`。原题用 `kind=question, question_id, version`，整案用 `kind=assessment, assessment_id` | 回读 `reply_id` 和目标版本。标注人工来源，保存不调模型，仅增加回应不触发周期调查。 |
| 关联人工任务 `POST /cases/{case_id}/tasks`、`PUT /cases/{case_id}/tasks/{task_id}` | 创建带 `title`、`expected_scope_revision`。原题委派还需 `origin_question_id`、`expected_question_version`、`assignee_id`，不混传结果来源。编辑带案件范围版和 `expected_row_version`，保留仍有效的办理字段。办结须 `state=completed`、非空 `result_text` 与完整 `result_scope`，有依据则带 `source_refs`。整案须传全部成员的 `alert_ids`，部分告警也要明确非空列表 | 核 `task.id/current_revision_id`，对照 `origin_question_version`。任务完成后原题是否采纳反馈仍要看该题后续调查和确认结果。 |
| 针对原题发起调查 `POST /cases/{case_id}/war-room/questions/{question_id}/investigate` | 先看 `can_investigate` 与 `investigate_reason`，传 `expected_version` 即原题版本 | `202` 表示已受理。按 `task_id/status_url` 看进度，再读 `actions.questions[].investigation` 和候选。同轮可能更新整案结果，另读案件当前判断。 |
| 确认候选 `POST /cases/{case_id}/war-room/questions/{question_id}/confirm` | 用当次候选的 `option_id`、`expected_version`、`reason`、`checks`。方向不一致先看 `GET /cases/{case_id}/war-room/direction-reviews?question_id={question_id}` | 核正式回答序号、答案及正反依据。不得代人填写逐项核查结果。原题确认不会自动成为整案判断。 |
| 人工改判 `POST /cases/{case_id}/assessments` | `expected_assessment_id`、`expected_scope_revision`、`human_verdict`、`conclusion`、`reason` | 回读 `case.current_assessment_id` 及上一版。后续 AI 与人工判断有差异时展示差异，不自动替换人工版。 |
| 采用已有结果 `POST /cases/{case_id}/results/{result_id}/adopt` | 先读取采用预览，确认资格、未覆盖范围及未完工作。带 `expected_review_token`、`reason`，按预览要求显式确认 `acknowledge_pending_work` | 回读采用来源，不将助手回答伪装成已有结果。采用、结案分别办理。 |

[原题和候选合同](../../services/api/app/socai2/investigation_war_room_contracts.py) · [人工回应](../../services/api/app/socai2/investigation_reply_contracts.py) · [采用预览与人工改判](../../services/api/app/socai2/case_adoption_contracts.py) · [提交与进度](analysis-submission-http.md)

## 5. 会话、提问与结果保存

SpiritHub 通用会话沿用以下接口。

- `POST /api/v1/assistant/conversations` 创建会话，`POST /api/v1/assistant/conversations/{conversation_id}/messages` 发送文本或剧本，沿用 UUID 格式的 `X-Request-ID`。分别返回 201 和 202，后者仅代表消息受理。
- `GET /api/v1/assistant/conversations/{conversation_id}/snapshot` 恢复会话，`GET /api/v1/assistant/conversations/{conversation_id}/events?after={seq}` 按快照序号续接 SSE。会话进度与调查执行进度分别读取。
- socai2 的 `POST /cases/{case_id}/ai/messages` 和 `POST /cases/{case_id}/ai/messages/{message_id}/save` 仍为预留接口，通过前置校验后返回 `501 case_ai_not_implemented`。不要将其用作平台剧本入口、提问办理或正式结果保存。见[原生保留路由](../../services/api/investigation_http/external_routes/case_ai.py)。

### 追问时要带回的范围

- **选中告警或对象。** 关联分析限定本案选中的告警。用 `GET /cases/{case_id}/members/{alert_id}/relations` 看共同对象、关联调查及来源。对象用 `material_id`、`object_key` 和命名空间回查。指定关系图可用 `GET /cases/{case_id}/exploration-base?run_id={run_id}`，按该次来源区分已记录关系和待核线索。
- **选中结果。** 保留 `case_id`、`result_id`、来源轮和问题定位。目录项的 `option_id`、War Room 的 `question_id`、候选的 `option_id` 分别按各自接口读取。没有已登记原题时，明确显示为目录答案。
- **阶段报告。** `GET /cases/{case_id}/war-room/stage-reports` 可选 `report_id`。只读并展示冻结时点和发布状态，不用阶段稿替代当前判断。
- **保存和传输。** 会话只保留回答、所需引用及选择位置。证据原件、调查记忆与正式判断各自从原系统读回。真实业务内容留在受控环境，向 Codex 或 GPT 传输另遵循[项目数据约定](../../AGENTS.md#codex-和-gpt-服务的数据边界)。

## 6. 页面取数和追溯细节

### 从当前页面取得查询对象

| 用户所在位置 | 页面交给助手的标识 | ID 从哪里来 |
| --- | --- | --- |
| 告警详情 `/alerts/:alertId/:tab?` | `alert_id`（UUID），查看某次分诊时再传 `run_id`（UUID） | 路由 `alertId` 与详情 `facts.id` 对齐，轮次取分诊目录所选项的 `run.id`。`source_alert_id`、`vendor_alert_id` 属于来源系统。 |
| 安全事件详情 `/security-events/:eventId/:tab?` | `incident_id`（UUID） | 路由 `eventId` 就是这条聚合事件的 `facts.id`。`source_incident_id` 单独展示。 |
| 案件详情 `/cases/:caseId/:tab?` | `case_id`（UUID），按选择附 `run_id`、`result_id` 或成员告警 ID | 案件主键是 `case.id`。案件可以有多轮调查，每轮也可以有多个结果。 |
| 调查详情 `/investigations/:runId/:view?` | `run_id`（UUID） | 只有 Run 深链接时，现有页面先读 `GET /analysis-runs/{run_id}/artifacts?limit=1`，从响应顶层取 `subject_type`、`subject_id`，工件列表为空也能定位。 |
| 告警、事件或案件列表 | 当前筛选条件，用户选中后传对应业务 ID | 告警与事件列表行取 `items[].facts.id`，案件取 `items[].case.id`。多选保留所选集合，单条详情有多个候选时展示标题、时间和 ID 供选择。 |

### 告警与事件可以直接回答的问题

| 用户问法 | 业务接口 | 回答依据 |
| --- | --- | --- |
| “打开这条告警，谁在处理？人工怎么判？” | `GET /alerts/{alert_id}` | `facts` 给标题、等级、发生时间和处理状态，`owner_name`、`owner_resolution` 给负责人情况。`feedback` 给当前人工反馈，`triage` 是当前已发布的分诊摘要。 |
| “打开这个安全事件，最近诊断怎么看？” | `GET /incidents/{incident_id}` | `facts`、`derived.member_count`、`derived.severity_effective` 和活动时间给事件概况。`published_diagnosis` 给已采用诊断的摘要、结论、待核问题，`business_verdict` 给业务判定。`latest_attempt` 单列最近尝试的 `run_id`、`state`、`delivery_state`，最近一次失败时仍可有先前采用的诊断。 |
| “事件涉及哪些告警、主机，归到哪个案件？” | `GET /incidents/{incident_id}/records/members`、`GET /incidents/{incident_id}/records/objects`、`GET /incidents/{incident_id}/records/cases` | 成员行 `items[].id` 可开告警。对象行保留 `object_type`、`namespace`、`object_key`、`alert_id`、`material_id`，可区分主机与 IP 并回查来源。需要匹配资产台账时读 `GET /incidents/{incident_id}/records/assets`。接收案取详情 `case_receiving.active_case_id`，相关案列表可有多项。 |
| “这条告警归到哪些事件？” | `GET /alerts/{alert_id}/records/incidents` | `items[].id` 就是可传给事件详情的 `incident_id`。空列表表示未查到该告警的事件关联。各 `records` 分区按 `next_offset` 翻页。 |
| “找标题含某关键词、某段时间内的告警或事件。” | `GET /alerts`、`GET /incidents` | 可用搜索词 `q`、`time_from`、`time_to`、`severity`、`handling_status` 等筛选。时间须带时区，区间左闭右开，事件按成员告警发生时间命中。筛选命中数取 `filtered_total`，带相同筛选和 `next_cursor` 续页。 |

### 先选告警分诊轮次，再展示输出

1. **选轮次。** 用户问“这条告警怎么判的”时，若页面已选中某轮，沿用其 `run_id`。只有 `alert_id` 时，读 `GET /alerts/{alert_id}/analysis`，用 `entries[].run.requested_at`、`run.state` 和当前采用标记 `is_current_pointer` 展示可选轮次。目录按请求时间倒序，同一时刻按 Run ID 倒序。选中后保存该项的 `run.id`。需要更早轮次时把 `next_before_run_id` 作为 `before_run_id` 续页。目录为空时显示“尚无分诊轮次”。
2. **给出该轮输出。** 用 `GET /alerts/{alert_id}/analysis/runs/{run_id}`。显示轮次时间、执行状态和交付状态，再给出当轮的判定（`result.verdict`）、理由（`result.rationale`）、置信度（`result.score_state=available` 且 `result.confidence` 有值时）和建议（`result.recommendations`）。`explanation.available=true` 时可展开 `explanation.content` 内的 `body`、`source_refs` 和 `limitations`。若 `result=null`，报告该轮实际状态以及“尚无已保存判定”，有可读的 `partial_analysis` 时标为部分分析。
3. **需要看依据时回到当轮输入。** 有 `result.input_material_id` 时，读 `GET /alerts/{alert_id}/materials/{material_id}` 取该版告警材料。要核对整轮的输入快照，用 `run.input_artifact_id` 读 `GET /alerts/{alert_id}/analysis/runs/{run_id}/artifacts/{artifact_id}`。哪个引用为空，就说明该项缺失。当轮的 `freshness`、`valid_for_current_input` 说明结果对今天的材料是否仍适用。当前人工反馈可另列，并注明它的时间与来源。[分诊轮次读取](../../services/api/app/socai2/stage_reader.py) · [分诊输出字段](../../services/api/app/socai2/stage_read_contracts.py)

### 用搜索词或主机名定位事件

`q` 是列表 URL 的可选搜索参数，值就是用户在搜索框输入的文字。例如 `GET /incidents?q={keyword}` 查标题包含该关键词的事件，英文字母不区分大小写。如果输入能解析为完整 UUID，还会按内部事件 ID 精确匹配。已知 `incident_id` 时可直接打开详情。不同接口各自定义 `q` 的搜索范围，下面的案件故事还能搜索案内对象。[列表匹配实现](../../services/api/app/socai2/list_query.py)

**用户只给主机名时，先看当前页面能提供什么。** 告警、事件列表都没有 `hostname` 筛选，标题命中也不能证明主机关联。

- **在告警页**，`GET /alerts/{alert_id}/same-host-alerts` 从起点告警的最新材料找主机，返回同来源范围内匹配的近期告警。起点可能有多台主机，用 `matches[].seed` 核实用户指定的那一台。对起点及匹配的 `items[].alert.id` 查 `records/incidents`，按事件 ID 去重供选择。返回条数受 `limit` 限制，这条链给出当前线索可达的事件。
- **已知案件**，`GET /cases/{case_id}/story?q={hostname}` 可以检索案内告警材料的主机或账号，也可能命中标题、说明等文本。取 `kind=alert` 条目的 `alert.id`，用 `GET /alerts/{alert_id}/records/objects` 核实主机，再查关联事件。
- **只有主机名，没有告警或案件上下文**，请用户补一个相关告警、案件或事件 ID。若实际要看的是这台主机的原始日志，已有只读 `POST /lake/events/search`，需 `source_namespace`、`mapping_version`、`time_basis`、`start`、`end`，并在 `selector` 指定角色、`kind=hostname` 和 `value`。返回的 `record_ref.event_id` 只用于湖记录回查。

### 怎样回答调查有没有更新

| 用户关心的变化 | 读取方式 | 如何判断 |
| --- | --- | --- |
| 已采用判断的依据是否仍是当前版本 | Case 读 `GET /cases/{case_id}`。告警或事件若已选轮次，读该轮详情 | Case 的 `current_assessment.input_freshness` 核对当前采用判断所关联的基础调查输入。`state=current` 表示跟踪的依据一致，`stale` 表示有变化，`reasons` 说明变化类别，`unverified` 表示无法核对。查看另一个历史 Run 时，按其冻结成员、材料 ID 与当前对应项逐项核对，只报告能证实的差异。告警和事件轮次详情自带 `freshness` 和 `valid_for_current_input`。 |
| 任务是否受理、正在做哪一步 | `GET /cases/{subject_id}/analysis-tasks`。告警和事件分别用 `GET /alerts/{subject_id}/analysis-tasks`、`GET /incidents/{subject_id}/analysis-tasks`。跟踪指定任务沿其 `status_url`，例如 `GET /cases/{subject_id}/analysis-tasks/{task_id}` | 看 `task_id`、`status`、`reason_code`、`active_step`、`attempts`、`latest_run_id`。排队时可以尚无 Run。已有检查任务返回 `skipped` 且 `reason_code=no_changes` 时，可说该次检查未发现变化。`update_state.next_check_at` 表示计划时点。 |
| 是否多了一轮调查、该轮是否产生结果 | 主体自身的轮次用 `GET /analysis-runs?subject_type={type}&subject_id={id}`，`type` 取 `alert`、`incident` 或 `case`。案内所有关联轮次用 `GET /cases/{case_id}/investigations`，指定一轮用 `GET /cases/{case_id}/investigations/{run_id}` | 统一目录取 `run_id`、`state`、`delivery_state`、`results[].id`。案内目录取 `result_refs`、`relations` 和真实 `detail_url`，其中可能有成员告警分诊或关联事件诊断。即使 `run_id` 相同，状态和结果也可能更新。 |
| 最新结果具体改了什么、是否已成为当前判断 | Case 结果沿引用读 `GET /cases/{case_id}/results/{result_id}`，当前判断读 `GET /cases/{case_id}`。事件读 `GET /incidents/{incident_id}`，要看诊断覆盖时读 `GET /incidents/{incident_id}/analysis/runs/{run_id}` | Case 结果用 `result.change_summary`、`comparison_result_url` 对照指定前轮，再核 `case.current_assessment_id` 与 `current_assessment.sources`。事件用 `published_diagnosis.id` 和 `source_run_id` 定位采用版本。没有比较对象时只讲本轮已保存的结果。 |
| 人工核查有没有补充 | `GET /cases/{case_id}/tasks`，指定事项用 `GET /cases/{case_id}/tasks/{task_id}` | 看 `current_revision_id`、`current.state`、`current.completed_at`。要解释上次看到的版本，读 `GET /cases/{case_id}/tasks/{task_id}/revisions/{revision_id}`，按该版本 `result_scope` 与 `source_refs` 说明人工确认的范围。这里的 `task_id` 属于人工事项。 |

**用户选了一轮，问“之后有更新吗”。** 如果要看这轮本身，重读 `GET /cases/{case_id}/investigations/{run_id}`，把 `item.state`、`item.delivery_state` 和 `item.result_refs[].id` 与上次看到的同一轮比较。例如 `run_id` 相同，状态从 `running` 变为 `completed`，多了一个结果 ID，就回答“这轮已完成，并新增了一份结果”。

如果要看选中的全案基础调查之后有没有新一轮，查 `GET /analysis-runs?subject_type=case&subject_id={case_id}&run_kind=baseline`。从第一页翻到所选轮次，列出 `requested_at` 晚于它的新 `run_id` 及执行状态。相同请求时间的记录按 ID 稳定排序，显示为同一时刻发起。若问两轮的**结论**改了什么，用上表的结果详情与当轮保存的比较对象核对。

要回答“自上次查看后”，建议助手按登录用户、租户和业务主体保存上次成功展示的轮次 ID、状态及结果引用，并沿仍在途任务的 `status_url` 回读进展。首次查看只能报告当前状态。`observed_at` 是本次读取时间。读取失败或分页未覆盖比较范围时说明范围，保留上次成功记录。

**如果用户问“系统凭什么再跑一轮”。** 案件的普通 `check` 由程序把当前适用的业务内容与上次正常完成调查时冻结的内容比较。手动检查覆盖本案成员的有效分诊与反馈、适用的事件诊断和有效人工核查结果。自动检查侧重当前由本案接收的关联事件形成的可用分析材料，以及有效人工核查结果。例如，只改人工任务负责人不会构成新的核查事实，新增一项已完成、有效且带适用范围的核查结果则会改变输入。已受理的普通检查在准备时确认无变化，可返回 `skipped/no_changes`，这次检查没有新 Run。自动扫描也可能直接略过，无新增任务。发生变化后是否已执行，以实际任务与 Run 为准。[案件输入比较](../../services/api/app/socai2/case_update_inputs.py) · [自动检查](../../services/api/app/socai2/case_update_scanner.py)

“**现在检查新材料**”是用户明确发起的操作。事件用 `POST /incidents/{incident_id}/diagnose`，案件用 `POST /cases/{case_id}/investigations`。请求体需要 `operation_key`（UUID）及 `mode`（`check` 检查变化，`rerun` 明确重跑），`202` 返回 `task_id` 与 `status_url`。查看已有进展只需读上述 GET。[分析任务合同](analysis-tasks-http.md) · [统一分析记录](run-directory-http.md) · [异步提交](analysis-submission-http.md)

### 案件第二轮为什么仍需复核

假设分析员从案件第二轮基础调查的一条结果进入复盘，问“两条告警都出现在同一台主机上，为什么还要复核？”

1. 页面交给助手 `case_id` 和选中的 `result_id`。助手读 `GET /cases/{case_id}/results/{result_id}`，从 `result.business_verdict` 和 `result.conclusion` 取该结果保存的判定与结论，从 `result.findings[]` 看每项发现适用于哪些告警（`scope`）、使用了哪些依据（`support`），从 `result.questions[]` 看哪些问题仍待核实。旧结果的 `business_verdict` 可能为 `null`，此时引用已有结论，并提示这轮未记录单独的业务判定。
2. 用返回的 `result.source_run_id` 读 `GET /cases/{case_id}/runs/{run_id}`。若上述发现引用了两份 `type=alert_material` 的材料，就用两条引用各自的 `id` 作 `material_id`，分别读 `GET /cases/{case_id}/runs/{run_id}/materials/{material_id}`。每份材料都限定在这一轮冻结的版本，可由其 `alert_id` 对回告警。助手只把该发现实际引用的材料列为依据。
3. 假设这轮保存的判定是待复核，两份材料支持同机关系，未决项是操作是否获授权。助手可以回答“第二轮确认这两条告警涉及同一台主机。操作是否获授权仍待核实，因此这一轮保留了待复核判定。”回答附这条结果和两份当轮材料的入口。若再问“与上一轮相比改了什么”，按结果详情的 `comparison_result_url` 打开当时选定的比较结果。该字段为空时只说明这一轮。

结果、发现、未决项及冻结材料的实现见[案件结果合同](../../services/api/app/socai2/case_contracts.py)、[证据引用字段](../../services/api/app/socai2/baseline_contracts.py)和[轮次材料读取](../../services/api/app/socai2/baseline_store.py)。

### 哪些内容需要存储

| 用途 | 保留什么 | 保存位置与时机 |
| --- | --- | --- |
| 打开详情、切页和继续追问 | 业务类型、主体 UUID、选中的告警／材料／轮次／结果／人工修订 ID。问对象时保留材料 ID 和对象键 | 页面会话按需保留，切换主体时切换范围。告警、事件、Case 的业务正文由接口按 ID 回读。 |
| 回答“自上次查看后” | 告警按所问内容记 `facts.latest_material_id`、`facts.latest_triage_id`、`facts.latest_feedback_id`。事件记已采用的 `published_diagnosis.id`。案件记 `case.scope_revision`、`case.current_assessment_id`。跟踪运行另记上节的任务、步骤和结果引用 | 建议由助手在成功展示后记录。仅查询当前状态时无需已读存储。 |
| 业务事实与调查过程 | 告警主档、材料、对象、分诊及人工判定已有 `alerts`、`alert_materials`、`alert_objects`、`alert_assessments`。事件、成员及诊断已有 `incidents`、`incident_alerts`、`incident_diagnoses`。任务、尝试、执行轮次、结果及采用关系由 `analysis_tasks`、`analysis_attempts`、`runs`、`results`、`case_assessments` 等保存 | 均在调查服务端。页面读已有事实，无需为助手另建一份告警、事件或调查结果表。 |
| 案件聊天与正式留档 | 会话、问题、回答、消息状态、回复关系及来源引用。用户明确保存时，还需保留当时的材料、成员范围、Run、结果及人工修订引用 | socai2 已定义案内 `conversations`、`messages` 表，两个预留 POST 当前均无写入。通用聊天收到一条回复与 Case 生成一条正式调查记录有各自的保存时机。 |

详情未找到、无权、服务读取失败和成功返回空集合应给出各自的提示。页面只可用成功读取的记录回答“查到了什么”。[页面读取字段](../../services/api/app/socai2/page_contracts.py) · [案件调查目录合同](../../services/api/investigation_http/case_investigation_contracts.py) · [存储模型](../../services/api/app/models/socai2.py)

## 7. 联调验收

| 场景 | 期望 |
| --- | --- |
| 分诊后原件更新，另有人工反馈 | 显示当轮材料、当前材料及反馈各自的来源和时间。旧判断失效时明确提示。打开原件按原轮定位。 |
| 事件最近一次诊断失败、旧诊断有效 | 分开返回最近尝试和已采用判断。保留的局部分析不能作为已采用依据。缺失覆盖数保留未知。 |
| 事件部分入选，已分析但仍待核 | 入选数和全部成员数可核，待核计入已分析。未选和未分析分列。 |
| 人工改判后 AI 给出新结果，指定历史轮追问 | 当前判断仍取人工版。先回答所选轮，仅在用户要求时与指定结果比较。不能把新结果写成已采用。 |
| 只有基础目录题，尚未人工登记 | 目录答案可读。正式跟进问题数可以为零，普通问答不会创建任务或调用调查模型。 |
| 已登记问题收到回应、任务改派并办结 | 原题版、分派版、任务修订各自正确。反馈范围和来源可追溯。引用缺失时不得声称已影响模型。 |
| 上次阅读后新增材料 | 同案按记忆区间展示变化，已处理题无变化不重开。人工回应单独保存不触发调查。状态不明先读任务，不能重复投递。 |
| 分页未完、服务未接入或缺少权限 | 已读范围有限、未查询、查询失败、查空分别呈现。无权时不改用另一个数据源绕过限制。 |

**代码定位。** SpiritHub 的页面入口在 `web/src/features/` 下的 `socai2-alerts/AlertWorkbenchDetail.tsx`、`security-events/IncidentWorkbenchDetail.tsx` 和 `soc-cases/CaseWorkspaceFrame.tsx`。平台后端在 `backend/src/spirithub/` 下核对 `assistant/harness/{registry,prefetch}.py`、`assistant/{soc_queries,conversation_tools}.py`、`api/routes/socai2.py` 以及 `soc/{bridge,bridge_schemas}.py`。调查业务路由在 [external_routes](../../services/api/investigation_http/external_routes/)。上述清单为待联调标准，不能将静态核对当作现场写入通过。
