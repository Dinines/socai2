# 接口清单 · 请求从哪里进，结果到哪里读

[调用总览](README.md) · [函数全文索引](functions.md) · [告警前后端现有交接](../../../../FRONTEND_BACKEND_HANDOFF.md#L45)

这是一份**拟议接口映射**。路径统一相对拟议前缀 `/next` 书写，方便评审方法、参数位置和调用边界。尚未注册新路由。已有告警页面及接口保留原字段和语义，不能把内部快照对象直接替换成现有页面返回值。实现时优先用既有适配器承接相同操作。

## 传输约定

1. **可信上下文。** 入口从认证范围、操作人或服务身份、选定配置和服务时间生成 `Context`。写入携带 `Idempotency-Key`，用于本操作的 request_id。同键同请求返回首次结果，同键异内容报冲突。路径和请求体出现相同身份时必须一致。原件仅在授权范围内按引用读取。
2. **字段。** 下表中 POST 提交单一参数对象本身，多个参数按同名字段组成对象。GET 只取路径及注明的查询字段。完整对象字段、类型和空值见各模块的签名。路径里的身份已占用同名业务字段时由适配器绑定。调用方传入指定版本时找不到就返回缺失，不以当前版本代替。
3. **返回。** 拟议新接口成功返回表中业务类型的 JSON 投影，内部 `scope`、调用主体、策略密钥、别名映射、执行台账、模型原答和内部存储位置不作为业务字段返回。业务引用按权限解析，不能用引用扩大读取范围。同步结果 200，已登记异步工作 202，返回的是该次登记凭据。状态可从同一业务对象读回。
4. **失败。** 拟议新接口返回 `{code: string, correlation_id: string}`。400 对应 invalid_contract，403 对应 not_allowed，404 对应 not_found，409 对应 delivery_conflict、conflict、stale_basis、gap、closed，422 对应 insufficient_evidence、over_budget，502 对应 invalid_output，503 对应 unavailable、invalid_profile、dependency_unavailable、commit_unknown、unknown_execution。最后两种先核实原请求，禁止自动重复派发。待核、拒绝决定和查空是已得到的业务结果。

## 业务操作

### 事件和办理分流

[参数与返回类型](incidents.pyi)

| 方法与路径 | 输入 → 直接调用 | 返回与下一步 |
| --- | --- | --- |
| `GET /incidents/{incident_id}` | 可选 revision 组成 GetIncident → `get_incident` | IncidentView，读取成员、例外和当前关联的诊断编号 |
| `GET /diagnoses/{job_id}` | job_id → `get_diagnosis` | Diagnosis，保留本轮输入版本 |
| `POST /incident-assignments` | AssignmentReview → `resolve_assignment` | Ack，ref 指向归属变化。这里核实的是告警与事件的联系 |
| `GET /routing/{change_ref}` | change_ref → `get_routing` | Routing，各范围的相关调查、候选和理由 |
| `POST /routing/decisions` | RouteDecision → `decide_route` | Route，返回核对后的办理结果 |
| `POST /incident-promotions` | PromoteIncident → `promote_incident` | Promotion，opened 返回首版调查和变化 ID，covered 指向已有范围，review 留待核原因 |
| `GET /incident-promotions/{request_id}` | 原提交键 → `get_promotion` | 首次提交的 Promotion，不再升级 |

### 调查、问题与补证

[问题和调查字段](cases.pyi) · [当前进展和证据引用](shared.pyi)

| 方法与路径 | 输入 → 直接调用 | 返回与下一步 |
| --- | --- | --- |
| `GET /cases/{case_id}/progress` | case_id → `get_progress` | CaseProgress，含已知版、已核版、待处理变化、各题和已发布报告引用 |
| `GET /cases/{case_id}/questions/{question_id}/revisions/{revision}` | case_id、QuestionRef → `get_question` | QuestionDetail，含当前所选题版的依据、分歧、补查和可选处理人 |
| `POST /case-questions` | NewQuestion → `open_question` | QuestionRef，无需指定处理人 |
| `POST /case-questions/assignment` | Assignment → `assign_question` | Ack，处理人可为空。更新后通过原题读取，不触发分析 |
| `POST /case-questions/feedback` | cases.Feedback → `submit_feedback` | Ack，人工原文与变更理由按原问题回查 |
| `POST /evidence-requests` | EvidenceRequest → `request_evidence` | 202 Ack，ref 为补证请求号。人工答复携带此号进入反馈接口 |
| `POST /investigation-runs` | RunRequest → `schedule_run` 按 run_id 持久登记，消费者调用 `run_investigation` | 202 RunResult，初始 state 为 planned。登记和执行复用同一 run_id，重复登记只返回原状态 |
| `GET /cases/{case_id}/runs/{run_id}` | case_id、run_id → `get_run` | RunResult，分别显示执行、交付和采用 |
| `GET /cases/{case_id}/reports/{report_ref}` | case_id、report_ref → `get_report` | StageReport，保留原轮次、逐题覆盖和剩余风险 |
| `GET /cases/{case_id}/summaries/{summary_ref}` | case_id、summary_ref → `get_summary` | Summary，读取覆盖和反证 |
| `GET /cases/{case_id}/summaries/{summary_ref}/evidence` | case_id、summary_ref → `expand_summary` | 按原引用展开有权读取的 Evidence 列表 |

### 响应与复查

[方案、决定、回执与复查字段](response.pyi)

| 方法与路径 | 输入 → 直接调用 | 返回与下一步 |
| --- | --- | --- |
| `POST /response-plans` | PlanRequest → `propose_plan` | Plan，保存建议版和审核条件 |
| `POST /response-decisions` | DecisionRequest → `decide_plan` | Decision，拒绝或暂缓也回写原问题 |
| `POST /response-orders` | ReleaseRequest → `release_step` | WorkOrder，明确只登记待办。实际调度在内部重新校验决定 |
| `GET /response-orders/{order_id}` | order_id → `get_order` | WorkOrder，不派发动作 |
| `POST /response-executions` | 人工提交 Execution → `record_execution` | Ack，核实登记人、单号、决定、目标及实际凭据。口头完成说明只可作为人工陈述 |
| `POST /response-effects` | EffectInput → `verify_effect` | Effect，按目标核验，证据不全时保留限制 |
| `GET /cases/{case_id}/response` | case_id → `get_response` | ResponseView，按方案、决定、执行和验证查询 |
| `POST /closure-checks` | CloseRequest → `check_closure` | ClosureCheck，列阻断项并返回基于当前依据的 basis_token |
| `POST /closures` | request 为 CloseRequest，basis_token 为检查凭据 → `close_case` | Closure，版本不一致须重新检查 |
| `GET /closures/{closure_id}` | closure_id → `get_closure` | 当时的 Closure |
| `GET /closures/{closure_id}/reviews` | closure_id → `list_reviews` | 待决定的 ReviewSignal 列表 |
| `POST /closure-reviews` | ReviewDecision → `resolve_review` | ReviewResult，维持、重开或交回事件另行办理 |

## 服务内调用与消息

下列名称用于标明业务调用方和消费者，不指定中间件、主题、端口或部署拓扑。同步调用直接返回结果，异步消费者独立持久确认。消息有稳定身份，只有本地提交成功才确认消费。

| 产生方 → 消费方 | 输入 → 函数 → 结果 | 重复或失败依据 |
| --- | --- | --- |
| 告警源适配 → 接收 | AcceptAlert → `intake.accept_alert` → Receipt | 按来源与投递号 `get_receipt` 核实；原告警 JSON Schema 的 Error 只使用已有枚举 |
| 首诊登记 → 分诊准备 | TriageWork → `intake.prepare_triage` → TriageJob | work_id 固定。查询可降级，原件缺失不伪造分析 |
| 分诊准备 → 执行 | TriageJob → `intake.run_triage` → TriageResult | job_id 与 run_id 分开，`get_attempt` 核对某次尝试 |
| 告警 → 历史和事件 | AlertChanged → `history.index_alert`、`incidents.consume_alert` → 各自 Ack | 按消费者、告警和 change_id 防重，缺版精确回读 |
| 分诊、事件、调查 → 历史 | FindHistory → `history.find_history` → HistoryPage | query_id 绑定冻结查询，展开原件用 `expand_hit` |
| 事件关联 → 事件诊断 | IncidentJob → `incidents.diagnose_incident` → Diagnosis | 已保存的 job_id 只能读回，证据变化另发新轮 |
| 关联或诊断 → 分流 | incidents.Impact → `incidents.route_change` → Routing | 同事务直接调用。按 change_ref 和涉及范围分别留痕 |
| 接受问题变化 → 调查 | CaseDelta → `cases.apply_delta` → Ack | 先由 `shared.append_delta` 写入。按调查版本检查连续性 |
| 调查调度 → 分析 | RunRequest → `cases.run_investigation` → RunResult | 自动调度与人工请求共享登记。仅登记为 planned 且未被执行者原子占用的运行可开始 |
| 补查适配器 → 原题 | EvidenceResult → `cases.record_evidence` → Ack | request_ref 与 result_ref 对应同一原始范围 |
| 调查 → 处置复核 | CaseUpdate → `response.consume_update` → Ack | update_id 去重，迟到撤回仍核对原决定 |
| 处置端 → 调查 | Execution → `record_execution`，EffectInput → `verify_effect`，再 `write_feedback` | order_id、receipt_id、effect_id 各自保留。未知回执不重发 |
| 已结案的新材料 → 复查 | ReviewSignal → `response.flag_review` → Ack | 原结案版本和信号号去重，不能自动覆盖原结论 |

## 模型调用边界

| 哪次判断 | 组装函数 → 发送字段 | 模型输出 → 接收函数 |
| --- | --- | --- |
| 单条告警 | `intake.build_triage_input` 生成 `intake.Prepared`，`call_triage_model` 只发送 `prepared.body` 中的 ModelInput 与任务指令及输出约束 | ModelAnswer 原答保留为 Reply 引用，`check_triage_reply` 对照原 Prepared 校验 |
| 一次事件 | `incidents.prepare_incident` 生成 IncidentRequest，`call_incident_model` 只发送 `request.body` 中的 IncidentInput 与本步指令及约束 | IncidentAnswer 封装进 IncidentReply，`check_diagnosis` 按本轮成员和依据核对 |
| 调查整案、分批或跨批核查 | `cases.prepare_unit` 生成 `cases.Prepared`，调用 `cases.analyze(ctx, prepared.prompt)` 发送本批 AnalysisInput 与相应指令及约束 | AnalysisOutput 交 `validate_answers(ctx, prepared, output)`，以原题号和别名映射还原逐题引用 |

后台来源映射、作业身份和原始回执均留在本地。不得把本页任何完整提交对象直接用作提示词。
## V2 的调查读取与内部调用

现有服务已增加[只读目录入口](first-read.md)和[案内记忆的内部写入、读取](question-storage.md)，未增加 HTTP 路由。上文拟议的 `get_progress` 先给案号下各题及题版，`get_question` 直接返回 `QuestionDetail.notes / pending_reasons / last_check_state`，保留即使尚未生成报告也能接续的原话和缺口。下列拟议用例按用途调用，参数和返回值见 [memory.pyi](memory.pyi)、[continuity.pyi](continuity.pyi) 和 [函数索引](functions.md)。内部核查账目只供执行和审计。对外读业务投影。

| 入口或调用人 | 提交与输出 | 约束与后续读取 |
| --- | --- | --- |
| 人工确认归属与升级 | `get_alert_routing(alert_id) → AlertRouting`，`preview_promotion(incident, limits) → ScopePreview` | 根据当前归属引用调用 `resolve_assignment`。按范围预览中的 `scope_ref`、事件版及人工确认的问题调用 `promote_incident`。保留排除项与未覆盖范围，冲突先重读 |
| 成员变动 | `change_membership(command) → Ack` | 指定案版和事件版。排除或重加须带成员，停止跟随不带成员。`get_progress` 读受影响题，已有引用继续可追溯 |
| 历史告警 | `record_resolution(resolution) → Ack`，`read_resolutions(query_id, comparison_ref) → list[Resolution]` | 独立办结记录只能有一个告警或事件主体。按冻结查询页和当时版本核关联，不伪造执行或效果 |
| 待核项转成补证 | `plan_evidence(gap) → QueryPlan`，`request_evidence → execute_read(request_ref, query_ref) → record_evidence` | 应用限定来源、只读参数、对象、时窗与预算。人工路径用原请求补记。无可用来源保留缺口。查空与失败、未知分别处理 |
| 风险提示 | `notify_review(source_ref, revision, reason_ref) → Notice`，`get_notice(notice_ref)` | 事件或调查固定来源版与理由去重，发送状态独立保存。是否通知不改变判断 |
| 知识和报告 | `select_knowledge(snapshot_ref, question, purpose) → list[KnowledgeUse]`，`get_report_view(case_id, run_id, report_ref) → ReportView` | 按用途和适用条件选择知识，传入独立参考栏。事实、实体、关系、技术映射、时间线及影响各有原件和状态。关系两端用实体引用，改判生成新项指回前版。保留轮次意见、当时有效等级与原报告正文，告警级别不直接替换调查等级 |
| 追溯一刻或一题 | `read_memory_at(case_id, sequence) → MemoryView`，`get_answer(case_id, answer_ref) → AnswerVersion` | 序号为空读当前。固定序号按当时可知状态重建，缺失原件明示。`get_run_memory(case_id, run_id)` 用于后台逐项核对 |
| 历次结案和复查 | `list_archives(case_id) → list[Archive]` | 以每次 `closure_id` 区分归档、信号和确认结果，不用当前状态回填先前结案。人工确认重开沿原办理入口 |

同案只允许一个发布事务。`publish_report` 逐题读取已存 `Reviewed` 和核查明细，再调用 `publish_question_progress`。它是内部事务步骤，不对外提供写入入口。指定版人工请求和领取时确定范围的自动工作分别固定 `selection`，不允许调用方借选择模式替换原请求。
