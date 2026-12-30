# AI 安全助手接入

从业务问题入手可先看[告警、事件、案件调查的 20 个场景](assistant-scenarios.md)和[场景与接口对照表](assistant-scenarios.csv)。本页介绍通用会话、已有查询与需要补的能力。

[P322–328](../../requirements/ai-soc2-requirements.md#p322) 先做查询、解释和回查。复用 SpiritHub `api/routes/assistant_conversations.py`、`assistant/conversation_contracts.py`、`assistant/soc_queries.py` 与 Web `features/assistant/api.ts`。调查任务仍由业务页面提交，回答不会自动成为正式结论。

## 谁需要改什么

**平台助手先补齐只读查询和当前页面的衔接。** 工作树中通用助手的 `query_soc` 声明 22 种查询资源，`manage_soc_action` 声明 14 种需要确认的业务操作。数量来自 `assistant/harness/registry.py`，只包括这两个入口。可见项受权限、知识开关等约束。下面是静态核对结果，未逐项发起真实问答或执行写操作。

| 已有入口 | 已能定位的业务能力 |
|---|---|
| 告警 9 项 | 列表、详情、对象、分诊历史、指定轮、原材料、所属事件、相似警、同主机警 |
| 事件 4 项 | 列表、详情与已发布诊断、成员、对象 |
| 案件 5 项 | 列表、详情、人工任务、指定调查轮、指定结果及两版对比 |
| 公共和旧方案 4 项 | 分析轮次、人员、旧响应预案列表和详情 |
| 办理操作 14 项 | 告警反馈、升案或入案、分派、案件评论、建任务、改任务、记录跟进、结案、重开、事件单条和批量状态、导入旧方案、提交旧方案、保存经验 |

告警与调查之外已有资产、扫描、日志、知识等查询路径。这里重点检查如何从当前调查跳到正确的查询。通用任务修改不等于确认某个调查问题的答案，保存经验也不等于自动推荐或发布。

| 优先级 | 还差什么 | 具体接线与直接验收 |
|---|---|---|
| P0 | 页面中“这个”指谁 | Web `soc-cases/CaseWorkbenchDetail.tsx` 遇到旧 `ask=1` 仍打开 `CaseAssistant.tsx` 的未开放提示。复用通用会话，保留对象、已选告警和轮次。选中一条证据时只问这条，不自动扩大到整案 |
| P0 | 告警严重性与综合风险 | 现有 `SocAlertsList/SocIncidentsList` 能筛 `severity`。按综合风险提问要接 `GET /api/v1/socai2/risk-levels?kind=alert&level=high` 或 `kind=incident`。补告警来源、资产、类型筛选与 `clues`。验一条原始等级和综合等级不同的记录 |
| P0 | 当前结论与人工改判 | `soc_queries.py::_query_case_detail` 用 `page_data.determination` 是否有文本标记采用，投影视图未带完整人工方向与前版。助手应核对 `case.current_assessment_id` 与 `page_data.assessment.id`、`origin/validity`。人工看 `human_verdict`，已采用模型看 `business_verdict`。用一例人工改判验证新旧结论互不覆盖 |
| P0 | 任务、报告、采用与建议 | 关联 `analysis-tasks`、所选轮、`partial-report`、`assessments`、`response-advice`。问“调查完成为什么没响应”时分别回答执行、交付、采用、建议四件事，禁止把没有任务说成执行失败 |
| P0 | 运营指标 | 一种受控查询按 `resource + metric` 读目录、汇总、趋势和明细。先验 MTTD 及其有效数、未知数。只给模型用到的指标，不把 81 项都发给模型 |
| P1 | 解释归并依据 | `page_reader.py` 的事件成员查询读取 `linked_at/membership_source/correlation_basis/basis_version`。助手 `soc_queries.py::_query_incident_members` 目前没有投影这四项。按已确认字段补齐可读依据和版本。只有同主机等共性时不能倒推当时的归并理由 |
| P1 | 事件变化、攻击链及协作 | 衔接诊断覆盖、跨事件候选、攻击链、原题、记忆变化、人工修订及知识引用。先支持解释、引用和回查，确认或更改通过已有业务入口完成 |
| 后置 | BDW 和执行回执 | BDW 依赖探针与平台告警真实映射。旧 `SocResponsePlans.status` 接受 `failed`，而平台 `ResponsePlanStatus` 中没有这个值，`failed` 属于动作尝试。失效和超时筛选等响应模块提供实际执行依据后再接 |

平台新增读取时，同步更新 `assistant/soc_queries.py` 的参数、来源裁剪和查询分派，以及 `assistant/harness/registry.py` 的 `QuerySocInput`、`_SOC_RESOURCE_MAP` 和按权限生成的工具说明。能复用现有 GET 的不重复建接口。Web 展示回答对应的原业务记录，失败时保留回查入口。

## 当前就有的会话

平台前缀 `/api/v1/assistant/conversations`。[完整请求与应答示例](examples/conversation.json)使用虚构会话、案件及消息编号。已按平台的 `ConversationView / MessageInput / MessageView / MessagePage` 校验，未提交真实模型请求。

| HTTP | 必要操作 | 页面 |
|---|---|---|
| POST 根路径 | `X-Request-ID` 使用新 UUID，无请求体 | 201 后保存 `id`。已有对话直接使用原 ID |
| POST `/{conversation_id}/messages` | 新消息用新的 `X-Request-ID`。正文 `question` 最多 2000 字符，`base_message_seq` 填刚看到的序号，新会话为 0，`attachment_ids` 最多 8 个 | 202 表示受理。持有 `id/seq`，不把 queued 当成已有回答 |
| GET `/{conversation_id}/events?after=0` | 本会话 SSE，续读传上次事件序号 | 跟踪这一轮增量。根路径下 `/stream` 用于会话列表更新 |
| GET `/{conversation_id}/messages?after=0&limit=50` | `after` 为消息序号，下一页 `next_after`。已有消息变更应重读包含该消息的页或 `/{conversation_id}/snapshot` | `queued/running/succeeded/failed/cancelled` 分开展示。事件序号和消息序号分别保存 |

现有普通消息体不能自行追加 `case_id/tenant_id/context`。示例直接在问题中写明对象。后续快捷提问可由页面生成含对象标识的可见问题，平台校验租户与对象权限。更复杂的结构化上下文应独立评审后再变更消息合同。

`POST /api/v1/socai2/cases/{case_id}/ai/messages` 和其下 `/{message_id}/save` 在调查侧 `external_routes/case_ai.py` 仍为 501 预留。助手从通用会话入口接入。案件协作中的原题调查、确认答复、采用结果都有自己的业务操作，不能调用这两个预留接口保存。

## 已有工具和需要补的查询

`SOC_QUERY_TOOLS` 已登记 22 项，包括告警列表、相似和同主机、对象、分诊、材料、关联事件，事件详情及成员，案件、委托、调查轮次、结果对比、人员及原方案查询。登记工具不证明模型已会按题目正确调用。基于[原 12 类问题](../page-assistant-pending.md)，下表保留原编号以便验收。路径省略 `/api/v1/socai2`，未注明均为 GET。新增的是助手查询能力，查询来源多为已登记的业务接口。

| 类别 | 取数和分工 | 应答标准 |
|---|---|---|
| 01 事件覆盖 | `/incidents/{id}/analysis`，选定 `/incidents/{id}/analysis/runs/{run_id}`，关联已有成员工具 | 当时成员、选入、未选入、选入未分析分别说明。现有成员不能重建历史 |
| 02 进度 | 三类对象各自的 `/analysis-tasks` 和 `/analysis-tasks/{task_id}`，必要时 `/analysis-status` | 输出队列、当前步骤、结果引用和失败原因。事件读 `update_state`，案件另查 `/cases/{id}/update-status` |
| 03 记忆和交接 | `/cases/{id}/war-room?since_sequence=0`，后续使用确认过的序号 | 对比同案两个时点，保留原题、变化、未核事项。历史经验与本案证据分开 |
| 04 逐题依据 | `/cases/{id}/war-room`、`/cases/{id}/war-room/actions` | 区分原始观察、模型推断、人工答复和当前正式答案 |
| 05 提问与改派 | 读 actions、委托与人员，跳原页面 | 展示负责人和可执行入口。用户确认后由页面办理 |
| 06 沿原题调查 | 查 `war-room/actions` 和绑定的 task | 任务完成、具备答案、候选已确认分开。避免重复发起 |
| 07 反馈 | `/cases/{id}/war-room/replies`、`/cases/{id}/tasks/{task_id}/revisions/{revision_id}` 及 actions | 说明谁在何时修订、哪轮是否引用。无采用记录就说明未核实 |
| 08 判断历史 | `/cases/{id}/assessments` 对照案件 `current_assessment_id` | 人工版和采用的 AI 版分别标注，人工填写走原表单 |
| 09 人机差异 | `/cases/{id}/results/{result_id}/adoption-preview` | 同范围下说明差异及依据。无可比项保留未知 |
| 10 续案 | `/incidents/{id}/records/cases`、`/cases/{id}/related-cases` | 说明当前接收案与历史案件，关联证据不推为已入案 |
| 11 报告 | 结果、`/cases/{id}/results/{result_id}/reports`、`/cases/{id}/investigations/{run_id}/partial-report` | 优先结论、影响和缺口，再给来源、阶段和报告版本 |
| 12 再查 | 读取当前任务、范围与计划，跳转显式按钮 | 主动案允许零成员同范围再查，扩围要确认，普通查询不派新任务 |

## 首批补充四种问法

| 建议新增的助手能力，名称待定 | 受限参数与读取 | 可验收的答案 |
|---|---|---|
| `soc_statistics` | 资源、指标、维度、窗口从 [catalog](../soc-operations-metrics.catalog.json) 校验，程序查统计接口 | [示例](examples/assistant-tool.proposed.json)说明可计算数量、均值、未知和明细来源。模型不再算第二遍 |
| `soc_case_chain` | `case_id` 和可选 `run_id`，需要指定历史版本时再带 `version_id`。读 `/cases/{id}/attack-chain` | 确认关系、推测关系和依据分列，绝不凭时间相邻认定传播 |
| `soc_advice_status` | 主体、ID、可选版本。读取 `response-advice` | 分清缺判断、尚未生成、已有建议、执行情况未知。旧方案任务需单独查执行回执 |
| `soc_case_progress` | 仅本案准备、启动、任务、结果和当前判断 | 执行已结束、仅部分交付、结果未采用可以同时成立。给出查阅和人工复核入口 |

### 接入验收

先由程序核对主体、时点、权限、版本及引用，再把最小必要字段交给模型组织回答。回复带可打开的业务引用。服务未配置或超时只提示本次无法核实并保留原链接，不能把失败说成未发现。不得通过对话绕过原有采用、扩围、联合研判或处置确认。

平台还有资产、日志和知识相关能力。需按已登记或未登记对象、授权范围和来源逐项联验。待审批、失败、超时按任务或执行回执查询，不能只筛方案状态。BDW 先做好设备归属与告警跳转再接助手。执行类动作继续后置。
