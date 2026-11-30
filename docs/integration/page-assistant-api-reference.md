# 页面助手接口参考

告警基本信息用 `alert_id`，回答“这条告警怎么判的”还要选定一次分诊，用 `alert_id` 和 `run_id` 读取当轮输出。安全事件详情用 `incident_id`，案件详情用 `case_id`。问“调查有更新吗”时，先明确要比较的是所选轮次的进展、后续轮次，还是调查依据。

业务查询走 SpiritHub 同源前缀 `/api/v1/socai2`，沿用页面登录身份。下文业务路径省略此前缀，花括号表示待填参数。平台通用助手的路径写全。接口和按钮状态按 socai2 `51963fa4`、SpiritHub `d54a46ac` 源码整理。

## 从当前页面取得查询对象

| 用户所在位置 | 页面交给助手的标识 | ID 从哪里来 |
| --- | --- | --- |
| 告警详情 `/alerts/:alertId/:tab?` | `alert_id`（UUID），查看某次分诊时再传 `run_id`（UUID） | 路由 `alertId` 与详情 `facts.id` 对齐，轮次取分诊目录所选项的 `run.id`。`source_alert_id`、`vendor_alert_id` 属于来源系统。 |
| 安全事件详情 `/security-events/:eventId/:tab?` | `incident_id`（UUID） | 路由 `eventId` 就是这条聚合事件的 `facts.id`。`source_incident_id` 单独展示。 |
| 案件详情 `/cases/:caseId/:tab?` | `case_id`（UUID），按选择附 `run_id`、`result_id` 或成员告警 ID | 案件主键是 `case.id`。案件可以有多轮调查，每轮也可以有多个结果。 |
| 调查详情 `/investigations/:runId/:view?` | `run_id`（UUID） | 只有 Run 深链接时，现有页面先读 `GET /analysis-runs/{run_id}/artifacts?limit=1`，从响应顶层取 `subject_type`、`subject_id`，工件列表为空也能定位。 |
| 告警、事件或案件列表 | 当前筛选条件，用户选中后传对应业务 ID | 告警与事件列表行取 `items[].facts.id`，案件取 `items[].case.id`。多选保留所选集合，单条详情有多个候选时展示标题、时间和 ID 供选择。 |

## 告警与事件可以直接回答的问题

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

## 怎样回答调查有没有更新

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

## 现有“询问 AI”按钮各自要做什么

案件页头、案件故事、对象证据和调查结果都能表达提问意图。页面已经有抽屉、预填或禁用按钮。下表的读取顺序供接线时使用。打开入口只准备问题与范围，用户点发送后才处理问题。[案件助手产品设计](../design/alert-incident-case-product-requirements.md#10-案件-ai-助手) · [正式页面交接](../../openspec/changes/complete-socai2-investigation-chain/spirithub-frontend-release-handoff-20261128.md)

| 页面上的入口与现状 | 助手需要回答什么 | 发送时要用的上下文与业务读取 |
| --- | --- | --- |
| 告警“关联到案件”、事件“加入调查”表单可勾选打开助手 | 围绕刚选的告警或事件追问 | 普通查详情直接用主体 ID。需要案内上下文时先读该主体 `records/cases`，多案让用户选。用户另行确认新建或关联时，现有表单才用 `POST /cases` 或 `POST /cases/{case_id}/associations`，再按回执进入接收案。当前 `ask=1` 打开抽屉，定向问原主体还需传入并核对其 ID。 |
| 案件页头“询问 AI”，或故事中的“询问整个案件” | 当前采用什么判断、还缺什么依据、最近有什么进展 | 带 `case_id`，读案件详情的 `current_assessment` 和成员范围，按问题补读案内调查目录或人工事项。页头可打开占位抽屉，故事内按钮当前禁用。 |
| 故事“围绕此告警提问”“询问所选告警”，当前禁用 | 解释单条告警的判定，或指出所选告警有哪些共同对象、涉及哪些调查 | 带 `case_id` 和选中的 `alert_ids`。问分诊判定时，对应告警还要选 `run_id` 并读该轮输出。问关系时，用 `GET /cases/{case_id}/members/{alert_id}/relations` 读案内共同对象、关联调查及来源。回答标出每条告警的适用范围。 |
| 调查结果“围绕此结果提问”、未决项“准备提问”可打开或跳回抽屉。故事内“询问本轮结果”当前禁用 | 解释这一轮为何得出该结论、与前轮有什么变化，或回答选中的待核问题 | 带 `case_id`、所选 `result_id`，保留原 `run_id` 和预填问题。读结果详情，从 `result.source_run_id` 读 `GET /cases/{case_id}/runs/{run_id}`。需核材料时，用该轮成员的冻结材料 ID 读 `GET /cases/{case_id}/runs/{run_id}/materials/{material_id}`。关联告警／事件轮次沿案内目录的 `detail_url` 打开。 |
| 对象证据“围绕此对象提问”可带入抽屉，关系图有“询问所选对象”的原型设计 | 解释这个对象在哪些成员材料出现、与哪些告警有已保存的关系 | 带 `case_id` 和所选 `material_id`、`object_key` 对，核成员 `alert_id` 与对象 `namespace`、`object_type`。当前对象证据页按成员查 `records/objects`，证据索引读 `GET /cases/{case_id}/page-data`。解释指定调查图时读 `GET /cases/{case_id}/exploration-base?run_id={run_id}`。正式关系图组件尚未挂接节点提问。 |
| 故事“询问任务影响”，当前禁用 | 这次人工核实了什么、哪些调查判断仍需复核 | 带 `case_id`、人工 `task_id`、当时的 `revision_id`。读固定修订中的 `result_text`、`result_scope`、`completed_at` 和来源，再按问题读被引用的调查结果。后续修订单独展示。 |

### 案件第二轮为什么仍需复核

假设分析员在案件第二轮基础调查的一条结果上点“围绕此结果提问”，问“两条告警都出现在同一台主机上，为什么还要复核？”

1. 页面交给助手 `case_id` 和选中的 `result_id`。助手读 `GET /cases/{case_id}/results/{result_id}`，从 `result.business_verdict` 和 `result.conclusion` 取该结果保存的判定与结论，从 `result.findings[]` 看每项发现适用于哪些告警（`scope`）、使用了哪些依据（`support`），从 `result.questions[]` 看哪些问题仍待核实。旧结果的 `business_verdict` 可能为 `null`，此时引用已有结论，并提示这轮未记录单独的业务判定。
2. 用返回的 `result.source_run_id` 读 `GET /cases/{case_id}/runs/{run_id}`。若上述发现引用了两份 `type=alert_material` 的材料，就用两条引用各自的 `id` 作 `material_id`，分别读 `GET /cases/{case_id}/runs/{run_id}/materials/{material_id}`。每份材料都限定在这一轮冻结的版本，可由其 `alert_id` 对回告警。助手只把该发现实际引用的材料列为依据。
3. 假设这轮保存的判定是待复核，两份材料支持同机关系，未决项是操作是否获授权。助手可以回答“第二轮确认这两条告警涉及同一台主机。操作是否获授权仍待核实，因此这一轮保留了待复核判定。”回答附这条结果和两份当轮材料的入口。若再问“与上一轮相比改了什么”，按结果详情的 `comparison_result_url` 打开当时选定的比较结果。该字段为空时只说明这一轮。

结果、发现、未决项及冻结材料的实现见[案件结果合同](../../services/api/app/socai2/case_contracts.py)、[证据引用字段](../../services/api/app/socai2/baseline_contracts.py)和[轮次材料读取](../../services/api/app/socai2/baseline_store.py)。

### 发送问题和保存回答

| 接口 | 现有请求合同 | 当前实现及开发缺口 |
| --- | --- | --- |
| `POST /cases/{case_id}/ai/messages` | 必填 `operation_key: UUID`、`question: string`（1–4000 字符），可选 `conversation_id: UUID` | 有效请求进入业务处理后返回 `501`、`detail.code=case_ai_not_implemented`。抽屉没有发送链路。页面意图已有 `whole_case`、`selected_alerts`、`explicit_objects` 及引用，现行请求体没有这些字段，也缺案内历史／答复状态读取合同。接线需约定如何传范围、返回会话与消息 ID 并续读答复。 |
| `POST /cases/{case_id}/ai/messages/{message_id}/save` | 路径需本案回答的 `message_id`，必填 `operation_key: UUID`、`title: string`（1–200 字符）、`conclusion: string`（1–20000 字符） | 同为 `501`。产品要求用户确认后冻结原问答、输入范围与引用，重复保存同一回答只形成一条正式记录。成功合同需能定位保存的 `result_id`，供结果详情与调查历史回读。采用为案件当前判断另走已有结果采用流程。 |

接线时，推荐问题只填入可编辑草稿。用户发送后，程序按选定范围读取必要材料。本地分析模型负责解释判断，答复给出结论、引用、适用范围和仍待确认的事项。缺少人工事实时指出待核事项，后续沿同案会话和指定的人工修订继续追问。受理、失败、结果未知和已回答分别展示。业务原文和查询结果留在受控环境，向 Codex 或 GPT 提交数据须按项目约定先获脱敏确认。[现有问答路由](../../services/api/investigation_http/external_routes/case_ai.py) · [请求字段定义](../../services/api/app/socai2/case_ai_contracts.py) · [项目数据约定](../../AGENTS.md#codex-和-gpt-服务的数据边界)

### SpiritHub 通用助手可以复用的接口

独立的 `/assistant` 页面已有会话、消息和进度读取。创建会话用 `POST /api/v1/assistant/conversations`（201），发送用 `POST /api/v1/assistant/conversations/{conversation_id}/messages`（202），两者均带 UUID 格式的 `X-Request-ID`。普通文本提问传 `question`，响应给消息 `id`、`seq`、`status`。重新打开读 `GET /api/v1/assistant/conversations/{conversation_id}/snapshot`，从 `snapshot_seq` 续接 `GET /api/v1/assistant/conversations/{conversation_id}/events?after={seq}` 的 SSE 消息流。

这套接口可复用对话展示与进度。通用消息合同没有告警、事件、案件或所选材料的结构化范围。接 SOC 页面时仍需把登录身份、当前主体与上表的只读业务接口接起来，校验回复引用，另行对接保存为 Case 调查结果。会话事件序号只跟踪聊天进度。父项目实现入口为 `assistant_conversations.py`、`useAssistantConversation.ts` 和 `useConversationFeed.ts`。

## 哪些内容需要存储

| 用途 | 保留什么 | 保存位置与时机 |
| --- | --- | --- |
| 打开详情、切页和继续追问 | 业务类型、主体 UUID、选中的告警／材料／轮次／结果／人工修订 ID。问对象时保留材料 ID 和对象键 | 页面会话按需保留，切换主体时切换范围。告警、事件、Case 的业务正文由接口按 ID 回读。 |
| 回答“自上次查看后” | 告警按所问内容记 `facts.latest_material_id`、`facts.latest_triage_id`、`facts.latest_feedback_id`。事件记已采用的 `published_diagnosis.id`。案件记 `case.scope_revision`、`case.current_assessment_id`。跟踪运行另记上节的任务、步骤和结果引用 | 建议由助手在成功展示后记录。仅查询当前状态时无需已读存储。 |
| 业务事实与调查过程 | 告警主档、材料、对象、分诊及人工判定已有 `alerts`、`alert_materials`、`alert_objects`、`alert_assessments`。事件、成员及诊断已有 `incidents`、`incident_alerts`、`incident_diagnoses`。任务、尝试、执行轮次、结果及采用关系由 `analysis_tasks`、`analysis_attempts`、`runs`、`results`、`case_assessments` 等保存 | 均在调查服务端。页面读已有事实，无需为助手另建一份告警、事件或调查结果表。 |
| 案件聊天与正式留档 | 会话、问题、回答、消息状态、回复关系及来源引用。用户明确保存时，还需保留当时的材料、成员范围、Run、结果及人工修订引用 | socai2 已定义案内 `conversations`、`messages` 表，两个预留 POST 当前均无写入。通用聊天收到一条回复与 Case 生成一条正式调查记录有各自的保存时机。 |

详情未找到、无权、服务读取失败和成功返回空集合应给出各自的提示。页面只可用成功读取的记录回答“查到了什么”。[页面读取字段](../../services/api/app/socai2/page_contracts.py) · [案件调查目录合同](../../services/api/investigation_http/case_investigation_contracts.py) · [存储模型](../../services/api/app/models/socai2.py)
