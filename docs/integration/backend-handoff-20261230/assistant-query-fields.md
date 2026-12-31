# 办案查询与字段速查

[平台交接清单](README.md) · [功能场景](assistant-functional-scenarios.md) · [全部 20 个场景的查询索引](assistant-scenarios.csv) · [接口索引](routes.csv)

此页仅补充与选定轮次、事件覆盖、案件判断和原题协作有关的字段。下文出现的办理操作均需明确的业务意图，通用问答不自动调用。

## 通用会话

平台前缀 `/api/v1/assistant/conversations`。[会话收发示例](examples/conversation.json)展示普通提问受理及消息读取，`202` 只表示受理。脚本入口使用现有 `promptbook.id` 和 `promptbook.inputs` 传递所选对象。询问用户指定的轮次时，先验证结果属于该轮次和案件，不能只取最近一次结果。

| HTTP | 必要操作 | 页面 |
|---|---|---|
| POST 根路径 | `X-Request-ID` 使用新 UUID，无请求体 | 201 后保存 `id`。已有对话直接使用原 ID |
| POST `/{conversation_id}/messages` | 新消息用新的 `X-Request-ID`。正文 `question` 最多 2000 字符，`base_message_seq` 填刚看到的序号，新会话为 0，`attachment_ids` 最多 8 个 | 202 表示受理。持有 `id/seq`，不把 queued 当成已有回答 |
| GET `/{conversation_id}/events?after=0` | 本会话 SSE，续读传上次事件序号 | 跟踪这一轮增量。根路径下 `/stream` 用于会话列表更新 |
| GET `/{conversation_id}/messages?after=0&limit=50` | `after` 为消息序号，下一页 `next_after`。已有消息变更应重读包含该消息的页或 `/{conversation_id}/snapshot` | `queued/running/succeeded/failed/cancelled` 分开展示。事件序号和消息序号分别保存 |

会话序号、调查轮次、案件协作序号各自独立。以下是调查业务接口，路径前缀、操作键与助手会话分别处理。

## 通用调用约定

- **地址和身份**　均从 SpiritHub 已登录用户上下文访问，同源前缀为 `/api/v1/socai2`。下文路径均省略前缀。按固定业务路由映射，沿用当前用户权限和调查办理身份。禁止把任意 URL、身份或凭据交给模型选择。
- **输入**　路径中 `{…}` 都必填，业务 ID 为 UUID。GET 只传表中列出的查询参数，不发请求体。表中 `?` 表示可省略。下表中需要操作键的业务 POST 使用 JSON，`operation_key` 为 UUID，表中列其余字段。新意图用新键，同一请求重放沿用原键和原内容。
- **输出**　本文列出回答问题所需的字段。`items[]` 表示数组成员，`null` 表示没有可用值，不能补成零。按 `next_cursor`、`next_offset` 或 `next_before_run_id` 续读。只查了一页时说清范围。答案保留主体、轮次、问题版本和可回查位置，只给模型与本题相关的事实。
- **操作**　“为什么、有没有、能不能”只查。明确要求办理时展示对象、拟提交内容和影响，本人确认后再写。未接入审批的操作跳原页面。普通问答不登记问题、不触发分析、不改判断。版本冲突先刷新，结果未知先回读，不换键自动重发。`401/403` 说明身份或权限受限，`404` 核对对象，`409` 复查版本或操作键，`422` 核对参数，超时和服务错误不能当作查无记录。
- **分析任务**　目录 GET 返回 `items[]、total、next_cursor、observed_at、update_state`。`items[]` 与详情同结构。用 `update_state.eligible / ineligible_reason / next_check_at` 回答是否纳入自动检查和预计下次检查时间。`task_id` 是任务，`latest_run_id` 是执行轮次，`results[].id` 是该轮输出的业务对象。人工任务另走 `/tasks`，War Room 序号另行计数。
- **实时性**　按需轮询任务详情，以 `observed_at` 标注查询时刻。`accepted` 已受理，`running` 执行中，`completed` 流程完成，`failed` 失败，`skipped` 跳过。`attempts[].outcome=unknown` 表示该次尝试结果未知。失败看 `reason_code` 与 `attempts[].error_stage/error_code`。没有步骤或百分比时不推算。`202` 仅表示已受理，按本页任务路由核对 `subject_type、subject_id、task_id` 后读 `status_url`，已含前缀的地址不要再拼前缀。

## 一、告警页

快捷脚本 `alert-deep-triage`，入口参数 `alert_id`。限工作台告警，平台识别 `alert_origin=socai2` 后再查。任务路径的 `subject_id` 取该 `alert_id`。

### A02　分诊进度与结果去向

| 用户可以问 | 业务接口 | 输入 | 关键输出与处理 |
| --- | --- | --- | --- |
| 这条告警开始分诊了吗？还会自动检查吗？ | `GET /alerts/{subject_id}/analysis-tasks` | `limit?、cursor?` | `items[].task_id、kind、intent、status、submitted_at` 和 `update_state`。核对 `kind=alert_triage`。没有任务时说明未查到记录。 |
| 跑到哪一步？为什么很慢？有结果吗？ | `GET /alerts/{subject_id}/analysis-tasks/{task_id}` | 取目录或受理回执的 `task_id` | `status、active_step.name/elapsed_seconds、timing.pending_queue_seconds、retry_count、next_retry_at、reason_code、attempts[]、latest_run_id、results[]`。按 `result_type=alert_assessment` 取结果引用，按执行轮次复用已有 `alert_analysis_run` 看分诊依据。 |

### A03、E01　从这条告警继续追问

| 用户可以问 | 业务接口 | 输入 | 关键输出与处理 |
| --- | --- | --- | --- |
| 事件诊断实际分析了这条告警吗？ | 复用 `GET /alerts/{alert_id}/records/incidents`，再查 `GET /incidents/{incident_id}/analysis` | 首个接口 `limit?、offset?`。用 `items[].id` 选择事件，保留原 `alert_id`。指定轮次可改查 `GET /incidents/{incident_id}/analysis/runs/{run_id}` | 当前轮取 `current`，指定轮直接取响应根。比对 `input_selection.selected_alert_ids` 与 `analysis_coverage.covered_alert_ids`。先确认当轮成员关系，再区分未选入、选入未分析、已覆盖、无法核实。多个事件分开回答。 |
| 哪些案件包含这条告警？ | `GET /alerts/{alert_id}/records/cases` | `limit?、offset?` | `items[].id、title、handling_status、via_member_alert、scope_revision` 和 `next_offset、limitations`。按成员关联定位案件。要查续案，选定 `case_id` 后查案件页的关联接口。 |

**操作边界**　当前没有暴露单条告警手动重新分诊的提交路由。人工反馈仍走已有反馈功能。用户要重新分析所属事件时，先明确具体事件，提示会以整个事件为范围，再走事件页的重新诊断。

**验收问法**　“这条分诊完成了，为什么事件里还没看见它？”先给出告警任务和结果，再给出选定事件的诊断轮次与覆盖情况。单条分诊完成不能证明该轮事件已分析它。

## 二、安全事件页

快捷脚本 `incident-evidence-enrichment`，入口参数 `incident_id`。任务路径的 `subject_id` 取该 `incident_id`。已有 `incident` 资源能查事件概况和已发布诊断，本次补充对具体一次诊断的追溯。

### E02　当轮选入、分析覆盖与漏项

| 用户可以问 | 业务接口 | 输入 | 关键输出与处理 |
| --- | --- | --- | --- |
| 当前采用哪轮？最近一次尝试和它相同吗？ | 复用 `GET /incidents/{incident_id}`，再查 `GET /incidents/{incident_id}/analysis` | 详情无查询参数。诊断列表 `limit?` 取 1–50，`before_run_id?` 接上页游标 | 详情看 `published_diagnosis、latest_attempt`。列表看 `current_pointer_id、current、current_unavailable_reason、entries[]、next_before_run_id`。当前轮用 `current`，不拿列表首条代替。 |
| 这一轮看了多少条？哪几条没分析？这条到底用过吗？ | `GET /incidents/{incident_id}/analysis/runs/{run_id}` | `run_id` 取所选 `entries[].run.id` 或本事件任务的 `latest_run_id` | 返回单轮对象，结构同 `current`。看 `run.id/state/delivery_state、is_current_pointer、freshness、valid_for_current_input、input_selection、analysis_coverage、result`。`partial_analysis.available` 只说明有可查看的局部材料。 |
| 没分析的具体是哪几条？现在还在事件中吗？ | 复用 `GET /incidents/{incident_id}/records/members` | `limit?、offset?`，使用上一步确定的告警 ID 匹配 | `items[].id、linked_at、membership_source、correlation_basis` 及 `next_offset`。用于补当前成员信息。不得用今天的成员列表倒推历史漏项名单。 |

**后端负责计算，助手负责解释。** 先取选定轮次的 `input_selection` 和 `analysis_coverage`。

| 回答口径 | 字段和算法 |
| --- | --- |
| 当时有多少成员、选了多少 | `captured_at` 是截取时间。`total_member_count = selected_count + omitted_count`。`policy、limit、order` 解释筛选。`omitted_count` 表示未选入，只有入选 ID 清单时不能列出完整未选入名单。 |
| 多少已分析、多少待核 | `analyzed_count` 为已分析且非待核数，`unresolved_count` 为已分析仍待核数。两者之和是已覆盖数量。`selected_count` 等于两者加 `not_analyzed_count`。 |
| 哪些选入却没分析 | 两个 ID 集合完整且计数可核对时，`selected_alert_ids` 减 `covered_alert_ids`，数量应与 `not_analyzed_count` 一致。覆盖 ID 本身不区分待核与已判定。 |
| 结论能说到哪一步 | `analysis_coverage.state` 取 `complete、partial、none、unknown`，结合 `limitations`。缺回执、集合为空值或数量不一致时标明未知。`run.delivery_state` 描述交付，`freshness` 描述时效，分别回答。 |

**示例**　当轮取材 12 条，选入 8 条，5 条有明确判断、2 条分析后待核。已覆盖 7 条，选入未分析 1 条，未选入 4 条。若另有 2 条后到且无其他成员变动，当前共 14 条。不能用当前总数倒推当轮范围。

### E03　诊断进度、检查更新与重跑

| 用户可以问或要求 | 业务接口 | 输入 | 关键输出与处理 |
| --- | --- | --- | --- |
| 正在诊断吗？下次什么时候检查？ | `GET /incidents/{subject_id}/analysis-tasks` | `limit?、cursor?` | `items[].task_id、intent、source、status、observed_at` 和 `update_state`，核对 `kind=incident_diagnosis`。 |
| 为什么跳过？上次跑到哪一步？ | `GET /incidents/{subject_id}/analysis-tasks/{task_id}` | 本事件 `task_id` | `active_step、timing、reason_code、attempts[]、latest_run_id、results[]`。`skipped` 且 `reason_code=no_changes` 说明检查未发现变化。按 `result_type=incident_diagnosis` 核对结果，再读实际诊断轮次。 |
| 检查有没有新材料，或明确重新诊断一次 | `POST /incidents/{incident_id}/diagnose` | 确认后提交 `operation_key、mode`。`check` 允许无变化时跳过，`rerun` 明确要求重跑 | `202` 返回 `task_id、subject_type、subject_id、status、status_url`。继续查任务、实际轮次和覆盖清单。21 实测 `check` 终态为 `skipped` 且 `reason_code=no_changes`，本次未启动新轮次。展示原诊断及其时间。 |

### E05　关联案件与当前接收案

| 用户可以问 | 业务接口 | 输入 | 关键输出与处理 |
| --- | --- | --- | --- |
| 事件进了哪些案件？后续告警还会进入哪个案？ | `GET /incidents/{incident_id}/records/cases` 和复用 `GET /incidents/{incident_id}` | 前者 `limit?、offset?`，后者无查询参数 | `items[].id、title、handling_status、via_member_alert、explicit_incident_link、is_active_receiver` 说明关联类型。详情 `case_receiving.active_case_id、can_receive_automatically、reason_code` 给出当前接收条件。共享告警不能证明整起事件已关联，接收资格也不能证明某条告警已入案。 |

## 三、案件调查页与 War Room

快捷脚本 `case-evidence-review`。必带 `case_id`，案件页面可带 `run_id` 和 `result_id`。明确比较对象后再用 `compare_result_id`。`question_id、sequence、report_id` 由业务接口读取或由助手保留已选上下文。任务路径中的 `subject_id` 取 `case_id`。

### C02、C03、C04　整案调查进度与再次调查

| 用户可以问或要求 | 业务接口 | 输入 | 关键输出与处理 |
| --- | --- | --- | --- |
| 案件还在查吗？谁触发的？何时再检查？ | `GET /cases/{subject_id}/analysis-tasks` | `limit?、cursor?` | `items[].task_id、source、intent、status、submitted_at` 和 `update_state`。`source` 可区分用户、周期、建案等触发渠道。不能据此编造具体操作者。 |
| 刚才那次查到哪了？结果在哪？ | `GET /cases/{subject_id}/analysis-tasks/{task_id}` | 受理回执、任务列表或原题 `investigation.task_id` | `active_step、timing、attempts[]、reason_code、latest_run_id、results[]`。核对原任务，`result_type=case_result` 时可打开对应结果。原题任务还要回读该题候选。 |
| 有新材料就续查，或重做整案调查 | `POST /cases/{case_id}/investigations` | 确认后提交 `operation_key、mode`。`check` 检查变化，`rerun` 明确重查整案 | `202` 返回 `task_id、subject_type、subject_id、status、status_url`。完成后核对轮次和结果。需要改判时分别核对 C01 的人工判断和 C08 的版本差异。 |

**任务状态与已有结果分开读。** 任务仍在运行或最终失败时也可能已有结果 ID。已有结论、影响和未核事项可以先展示，并标明失败环节和缺少的依据。先读任务的 `status、reason_code、attempts[].outcome`，再核对 `run.state、result.validation_state、result.delivery_state`。若 `reason_code=final_core_not_qualified` 且 `validation_state=rejected`，提示“本轮保存了部分分析，未形成可采用的整案判断”。保留详情链接。当前生效判断只读案件详情，允许为空。

**整案与单题的接口区别**　SpiritHub 当前整案提交合同只声明 `operation_key、mode`。socai2 另支持仅在 `rerun` 下使用的 `question_continuation`，需要 `source_run_id、source_context_artifact_id、source_question_id、target_question_id`。后两个是调查上下文的问题键。平台没有声明这个可选对象。用户指向 War Room 原题时按 C06 的原题调查流程办理。

### C07、C10　调查记忆、变化与交接

| 用户可以问 | 业务接口 | 输入 | 关键输出与处理 |
| --- | --- | --- | --- |
| 从上次查看以后，新增了什么？之前和现在的答案有何不同？ | `GET /cases/{case_id}/war-room` | `since_sequence?` 为不含的起点，传 0 从头查，省略则按最近正式回答确定。`sequence?` 为包含的截止序号，指定时至少为 1，省略取最新 | 返回 `since_sequence、sequence、counts、questions[]、changes[]、handover`。按 `changes[].sequence、kind、recorded_at、affected_question_ids、added_count、reason、answer_change` 汇总，按 `question_id` 对照 `before、current、change_reason`。 |
| 哪些问题还需要我跟进？交接后从哪儿看？ | 同一查询，按返回的题目和交接清单关联 | 可在助手侧按 `question_id` 或 `current.assignee_id` 筛选，二者都不传给这个 GET | `handover.followup_question_ids、affected_question_ids、assignment_sequences`，结合 `action_required、pending_reasons、pending_inflow_sequences、pending_revision_sequences、next_step`。区分分派变化、材料变化与答案变化。 |

用户说“上次看完之后”，按用户和案件保存上次**成功展示**的 `sequence`，下次作为 `since_sequence`。首次指定从头看用 0。历史视图只引用当时的快照。办理权限、候选和当前人员另读最新数据。

### C06　逐题回答、依据与证据方向

| 用户可以问 | 业务接口 | 输入 | 关键输出与处理 |
| --- | --- | --- | --- |
| 这道题答过吗？有什么支持或相反证据？还差什么？ | `GET /cases/{case_id}/war-room` | 时间范围按 C07 的协作序号选择。按 `questions[].question_id` 在助手端取原题 | `text、proposition、source_kind、current.status/answer/answer_sequence/version、previous_answer_sequence、support[]、counter[]、alternatives、limits、disputed、pending_reasons、next_step`。正反依据按 `alert_id、material_id、revision、path、role` 回到原件。区分直接观察和检测标签。 |
| 基础调查是不是已经答过？现在还有候选答案吗？ | `GET /cases/{case_id}/war-room/actions` | 无查询参数，读取**当前**状态 | `catalog[].text、answer、registered_question_ids` 给出基础题答复及对应原题。`answer` 含 `state、answer、scope、result_id、evidence_refs、limitations`。按 `questions[].question_id` 查看 `candidates[]、candidate_reason、investigation`。基础题答案、候选建议、原题正式答复分开显示。 |
| 同一条证据为什么上次支持、这次意见不同？ | `GET /cases/{case_id}/war-room/direction-reviews` | `question_id?`，指定原题时传入 | `questions[].options[].items[]` 取 `field、prior_direction、model_direction、model_reason`。`reviews[].decisions、verdict、answer、change_reason` 表示已记录的复核，`unavailable_reason` 解释不可用情况。 |

**回答口径**　`current.status` 分别显示未回答、待复核、未决、有依据支持、现有依据不支持。遇到 `refuted` 用“现有依据不支持该说法”。没有正式回答时直接说明，并单列已存在的候选。历史快照中的题目不能用当前候选补写。

### C06　自由提问、跟进已有问题与改派

| 用户可以问或要求 | 业务接口 | 输入 | 关键输出与处理 |
| --- | --- | --- | --- |
| 可以直接写新问题吗？能指派给谁？ | `GET /cases/{case_id}/war-room/actions` | 无查询参数 | `can_open、open_reason、read_only_reason、catalog_reason、assignees[].user_id/display_name`。先查已有答案和 `registered_question_ids`，目录为空时仍按 `can_open` 判断能否自由提问。 |
| 请登记一个问题、从目录选题，或追问原题 | `POST /cases/{case_id}/war-room/questions` | `operation_key、proposition` 必填。`next_step?、assignee_id?` 可选。三种来源见下表 | `200` 返回 `case_id、question_id、operation_key、sequence、assignment_sequence`。默认跟进人为提出人。回读 `source_kind、parent_question_id、current.assignee_id`。提问只登记，立即分析需明确发起原题调查。 |
| 把这道题转给同事，或取消分派 | `POST /cases/{case_id}/war-room/questions/{question_id}/assign` | `operation_key、expected_assignment_version、assignee_id` 必填。版本取 `actions.questions[].assignment_version`，取消时明确传 `null` | 先核 `can_assign`。`200` 返回 `case_id、question_id、operation_key、sequence`。再查新 `assignment_version、assignee_id`。仅改变该题跟进人。 |

| 用户选择 | 在提问必填项之外传什么 | 后端如何处理 |
| --- | --- | --- |
| 自由写新问题 | 不传目录和父题字段 | `proposition` 是用户具体想查的内容，`next_step` 只是可选做法。 |
| 选基础目录 | `option_id` 取 `catalog[].option_id` | 先展示该项现有答案和原题。单纯查看不重复登记，不自动重跑。 |
| 在原题下追问 | 同时传 `parent_question_id、expected_parent_version` | 版本取父题当前 `version`。不传 `option_id`。保留父子关系。 |

### C06　针对原题发起调查，查看结果与确认答复

| 用户可以问或要求 | 业务接口 | 输入 | 关键输出与处理 |
| --- | --- | --- | --- |
| 这道题能继续查吗？上次查了什么？ | `GET /cases/{case_id}/war-room/actions` | 无查询参数，按 `question_id` 选中该题 | `can_investigate、investigate_reason、version`。展开 `investigation.state、task_id、run_id、checked_scope、fields、queries、gaps、next_step、stop_reason`。`queries[].state` 区分未查询、不可用、失败、未知、查空和有记录。 |
| 请沿这道原题继续调查 | `POST /cases/{case_id}/war-room/questions/{question_id}/investigate` | `operation_key、expected_version`，后者取原题最新 `version`，不传 `mode` | `202` 返回 `task_id、subject_type、subject_id、status、status_url`。按 C03 的任务查询方式查看进度，再读同一原题 `investigation` 和 `candidates[]`。已有任务时先查原任务。 |
| 有哪些候选答案？我核实后如何确认？ | 从 `actions` 读取候选，经人工核查后 `POST /cases/{case_id}/war-room/questions/{question_id}/confirm` | `operation_key、option_id、expected_version、reason、checks[]`。选用 `candidates[].option_id`，按 `required_checks` 和 `fields[].allowed_findings` 提交每项 `ref、finding、reason` | `200` 返回 `case_id、question_id、operation_key、sequence`。再读同一题 `current.answer_sequence、answer、status` 与正反依据。确认本题不会自动修改整案判断。 |

`investigate_reason` 可能是已结案、没有待查输入、已有受理、材料已变化或来源不可用。按返回值提示，不把“没有可用材料”解释成安全。候选的 `option_id` 与基础目录的 `option_id` 用途不同。逐项核实由人完成，建议先跳转 War Room 确认。

**分两次核对变化。** 指定原题发起调查后，同轮可能同时产生并采用符合条件的整案结果。任务结束时重读案件详情和该题的 `actions`。确认候选时再比较确认前后的 `current.answer_sequence` 和 `case.current_assessment_id`。21 正式站和隔离环境均验证了整案判断在调查阶段发生变化，随后确认只更新了原题。若确认返回 `409 memory_option_stale`，重新读取该题候选和版本，不自动换选其他答案。

**先读任务，再解释未知。** 当任务还在 `running` 且原题为 `unknown / result_not_recorded`，继续查询原任务。历史复验中该状态随后转为 `checked` 并提供候选。当任务已失败且显示 `already_accepted`，现版重复提交会返回旧任务。需要另查时由人决定是否发起追问，保留父题关联，单独绑定该追问的人工任务，不自动复制旧反馈。

**历史复验边界**　分析任务进度和原题能否作答分开读。即使任务仍在运行，`investigation.state` 也可能已经是 `blocked`。当 `stop_reason=prior_model_execution_unknown`、`candidate_reason=no_candidate` 且 `candidates=[]` 时，显示“上游模型执行结果未确认，本题暂无可确认的答案”。保留人工反馈和原题，隐藏确认入口，避免自动重发。

### C06　人工回应、历史反馈与采用情况

| 用户可以问或要求 | 业务接口 | 输入 | 关键输出与处理 |
| --- | --- | --- | --- |
| 谁对原题或整案回应过？是针对哪一版？ | `GET /cases/{case_id}/war-room/replies` | `limit?` 取 1–100，`offset?` 从 0 开始。按 `next_offset` 翻页，在助手侧按 `target` 匹配 | `items[].reply_id、target、body、author_id、author_name_snapshot、created_at、is_current` 及 `total、next_offset、read_only_reason`。区分旧版回应和当前回应。接口不接收 `question_id` 筛选参数。 |
| 把我的补充记到这个问题或当前判断下 | `POST /cases/{case_id}/war-room/replies` | `operation_key、body、target`。`body` 为人工原文。`target` 二选一，见下表 | `200` 返回 `reply_id、case_id、target、body、author_id、author_name_snapshot、created_at`。保存不调用分析模型，单独新增回应不触发周期调查。后续调查可参考，回应不会直接改判或确认答案。 |
| 办理人反馈了什么？是否回到原问题？ | 复用 `GET /cases/{case_id}/tasks`，必要时查 `GET /cases/{case_id}/tasks/{task_id}` | 列表 `limit?、offset?`。按 `origin_question_id` 过滤，详情带人工任务 `task_id` | 列表 `items[]` 和单条详情均含 `id、origin_question_id、origin_question_version、current_revision_id、current`。`current.state、result_text、result_scope、source_refs` 说明反馈范围。 |
| 当轮候选采用了这条反馈吗？用的哪版？ | `GET /cases/{case_id}/tasks/{task_id}/revisions/{revision_id}` 和 `GET /cases/{case_id}/war-room/actions` | 取原题候选 `feedback_checks[].task_id、task_revision_id` 查指定版本，不能只看任务最新内容 | 对齐修订的 `id、revision、result_text、result_scope、source_refs` 与候选 `feedback_checks[].decision、reason、impact`。`adopted、partial、pending、not_adopted` 分别表示采用、部分采用、待核、未采用。缺记录时只能说无法确认采用情况。 |

| 回应目标 | `target` 的必填字段 | 取值来源 |
| --- | --- | --- |
| 某一版原题 | `kind=question、question_id、version` | 当前原题 ID 和题版，取自 `actions.questions[]` |
| 某一版整案判断 | `kind=assessment、assessment_id` | 取自 `case.current_assessment_id`。保存回执还会带所回应版本的 `revision`。 |

**关联人工任务的写入条件**　以下两个是原有人工任务功能的配套操作。办理时沿用当前用户身份。任务仅在明确需要线下核实时创建。

| 操作 | 请求体的关键字段 | 回读 |
| --- | --- | --- |
| `POST /cases/{case_id}/tasks` | `operation_key、title、expected_scope_revision`。从原题委派还必须带 `origin_question_id、expected_question_version、assignee_id`。题版取当前 `version`。 | `200` 返回 `changed、task`，保存 `task.id、row_version、current_revision_id、origin_question_id、origin_question_version`。 |
| `PUT /cases/{case_id}/tasks/{task_id}` | `operation_key、title、expected_scope_revision、expected_row_version`，保留仍生效的办理人及说明等字段。办结时另传 `state=completed、result_text、result_scope`，有来源时带 `source_refs[]`。 | `200` 返回 `changed、task`。按新、旧 `current_revision_id` 分别查修订，核对历史保留且原题不变。 |

- 范围版本取 `case.scope_revision`，行版本取 `task.row_version`。写回前重新核对。整案反馈且 `members_truncated=false` 时，`result_scope.alert_ids` 必须列出全部 `members[].alert_id`。当 `members_truncated=true` 或超过单次范围上限 200 条时，不可将截断列表当作整案。可由人按实际核实范围选择部分告警。
- `result_scope` 六个字段都需要传。整案取 `kind=whole_case`，部分告警取 `selected_alerts`，两者都需要非空的案内 `alert_ids`。按对象办理取 `explicit_objects`，还要给出对应的 `object_keys`。没有对象限定时 `object_keys=[]`，无时间限定时 `window_start=null、window_end=null`，无限制说明时 `limitations=[]`。
- 21 实测传空 `alert_ids` 会收到 `422 task_scope_outside_current_case`。核对原修订未变化并带齐成员后办结成功。范围是整案却遗漏成员时，服务会拒绝请求并返回 `task_whole_case_scope_incomplete`。

**验收问法**　“他已经把任务办完了，为什么这道题还未决？”沿原题 ID → 人工任务和修订 ID → 同题同轮候选的 `feedback_checks` → 原题正式答复查证。能证实到哪一步就回答到哪一步。普通人工回应没有人工任务修订 ID，不能套用该匹配方式。

### C01、C08　人工改判与判断历史

| 用户可以问或要求 | 业务接口 | 输入 | 关键输出与处理 |
| --- | --- | --- | --- |
| 当前生效的是谁的判断？覆盖了最新告警吗？ | 复用 `GET /cases/{case_id}` 原始返回 | 无查询参数 | `case.current_assessment_id、case.scope_revision` 及 `current_assessment`。其 `value` 内取 `id、origin、validity、human_verdict、conclusion、reason、previous_assessment_id`。同级 `business_verdict、sources[]、input_freshness、covers_current_members、uncovered_current_alert_ids` 表示来源和覆盖。 |
| 谁把案件从待复核改成误报，什么时候、为什么？ | `GET /cases/{case_id}/assessments` | `limit?` 取 1–100，`offset?` 从 0 开始 | `items[].id、revision、previous_assessment_id、origin、actor、adopted_by、adopted_at、human_verdict、business_verdict、conclusion、reason、sources[]` 和 `next_offset`。按判断 ID 找前一版，跨页继续取。 |
| 我确认这是误报，写下原因并修改当前判断 | `POST /cases/{case_id}/assessments` | `operation_key、expected_assessment_id、expected_scope_revision、human_verdict、conclusion、reason` 均必填。判断 ID 和范围版本从详情重读 | `200` 返回 `case_id、previous_assessment_id、assessment_id、assessment_revision、case_row_version`。回读当前指针及历史。没有当前判断 ID 时此接口不能用来新建第一版。 |

- `expected_assessment_id` 取 `case.current_assessment_id`，`expected_scope_revision` 取 `case.scope_revision`。`human_verdict` 可选恶意 `malicious`、正常 `benign`、误报 `false_positive`、待复核 `needs_review`。`conclusion` 与 `reason` 均须非空，原因最多 4000 字符。
- 详情中的人工判定取 `current_assessment.value.human_verdict`。`current_assessment.business_verdict` 表示对应模型结果的判定，可能为空。历史列表的字段直接位于 `items[]`。范围无法完整核实时覆盖值可能为空，应保留未知状态。
- 收到 `409 assessment_version_conflict` 时，重新展示当前判断和用户拟提交的修改，确认后再办理。采用其他版本后，旧判断下的回应仍可查询，按 `is_current` 标记是否还对应当前判断。

### C08　AI 新结果与人工判断的差异

| 用户可以问或要求 | 业务接口 | 输入 | 关键输出与处理 |
| --- | --- | --- | --- |
| 新一轮有没有可比较的整案结果？ | `GET /cases/{case_id}/investigations` 或复用 `GET /cases/{case_id}/investigations/{run_id}` | 列表 `limit?、cursor?`。指定轮次传 `run_id` | 列表用 `items[]、next_cursor`，单轮用 `item`。核对 `subject_id、run_kind、state、delivery_state`。整案基础调查取 `run_kind=baseline`，在 `result_refs[]` 找 `result_type=case_result` 对应的 `id`。 |
| 新结果怎么说？依据有哪些变化？ | 复用 `GET /cases/{case_id}/results/{result_id}` | 仅用属于本案的 `result_id` | `result.source_run_id、kind、conclusion_origin、business_verdict、conclusion、findings、questions、delivery_state、comparison_result_id、change_kind、change_summary`。核对生成来源，结果间变化摘要只能说明与其比较结果的差别。 |
| 与当前人工判断相比，结论和范围差在哪？能采用吗？ | `GET /cases/{case_id}/results/{result_id}/adoption-preview` | 案件 ID、待比较的结果 ID，无查询参数 | 对照 `current_assessment` 与 `candidate`，并读 `source_run、uncovered_alert_ids、outside_alert_ids、input_freshness、unfinished_tasks、unfinished_runs、unfinished_analysis_tasks、can_adopt、refusal_reasons、requires_pending_work_acknowledgement`。`review_token` 只留办理端。 |
| 我看过差异，决定采用这版结果 | `POST /cases/{case_id}/results/{result_id}/adopt` | `operation_key、expected_review_token、reason`。令牌取最新预览。`acknowledge_pending_work?` 默认 false，需要时由人明确确认 | 仅在 `can_adopt` 且用户确认后提交。`200` 返回 `case_id、result_id、assessment_id、previous_assessment_id、assessment_revision、case_row_version`。回读采用来源。结案另行办理。 |

**差异说明由后端组装。** 预览的 `current_assessment` 直接包含 `human_verdict、conclusion、reason`，与详情的 `value` 包装不同。依次展示当前人工判断及原因、候选结果及来源轮次、范围差异、未完事项和可否采用。没有人工版时不声称存在人机分歧。查询和比较保持人工版不变。

预览允许 `current_assessment=null`。读取 `can_adopt` 和 `refusal_reasons`，若为不可采用，展示返回的原因并停在预览。收到 `409 result_adoption_preview_changed` 时，重新取预览和差异，请用户按新内容确认。采用成功后核对详情中当前判断 ID、`sources[].result_id` 及历史中前一版判断 ID。

### E05、C10　关联案件与续案历史

| 用户可以问 | 业务接口 | 输入 | 关键输出与处理 |
| --- | --- | --- | --- |
| 这个案子从哪件续过来？现在由谁接收？哪些案件共享事件？ | `GET /cases/{case_id}/related-cases` | `limit?、cursor?`，数量上限随服务配置 | `relation_revision、observed_at、total、next_cursor` 和 `items[].case_id、title、handling_status、severity、primary_relation、relation_types、continuation、shared_incidents、case_url`。`continuation` 含 `root_case_id、previous_case_id、receiving_case_id`。共享事件看 `shared_incidents[].incident_id`。 |
| 前案最后怎么判的，后来改过吗？ | 对已选的关联案复用 `GET /cases/{case_id}` 和 `GET /cases/{case_id}/assessments` | 这里的 `case_id` 换成已选关联案 ID。按 C01 的判断历史分页 | 只读有权查看的关联案当前判断及历史，注明来源案件和版本。关联、历史判定与本次调查实际引用分开说明。 |

`continuation` 和 `shared_incident` 分别表示续案和共享事件。该列表不能证明语义相似、历史记忆命中或历史结论已用于新案。

### C08、C10　阶段报告与当时的调查快照

| 用户可以问 | 业务接口 | 输入 | 关键输出与处理 |
| --- | --- | --- | --- |
| 最新阶段报告写了什么？当时哪些疑点还没解决？ | `GET /cases/{case_id}/war-room/stage-reports` | `report_id?`，省略取最新保存的草稿。指定时取目录 `reports[].report_id` | `reports[]` 为目录，`report` 是所选正文，含 `report_id、sequence、scope_revision、run_id、captured_at、publication、questions[]`。逐题返回 `question_id、version、proposition、status、answer_sequence、answer、support、counter、gaps、pending_reasons、next_step`。 |
| 报告之后又发生了什么？ | `GET /cases/{case_id}/war-room` | `since_sequence` 取 `report.sequence`，不传截止序号 | 按 `changes[].affected_question_ids` 对照报告中的问题和当前状态。分别标明报告截止时间和后续变化，保留历史快照。 |

该版本报告的 `publication` 为 `draft`。无报告时返回空目录和 `report=null`。指定报告不存在时返回 `404`。查询不生成或发布报告，草稿内容不替代当前生效判断。
