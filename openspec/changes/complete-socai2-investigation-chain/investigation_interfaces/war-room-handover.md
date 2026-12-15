# War Room 首屏 · 交接评估与接口分工

2026-12-12 · 对照 [4177 的四块设计](4177-war-room-overview.md)和[调查共享投影](war-room.md)。本步让换班或改派后的分析员用同一份记录看清**哪些题需要继续查、发生了哪几件事、哪些变化只涉及分工**。无需接手确认，无需新建房间。先完成首屏中的本段变化和下一步，随后再逐项补齐其他栏目。

## 哪些可以并行，哪些要等

| 位置 | 本轮判断与分工 | 依赖和边界 |
| --- | --- | --- |
| 案件与范围 | 4177 可复用同份导出的案号、名称、状态和现有范围入口。范围统计单独核实 | 成员须按 `case_alerts` 与 `case_incidents` 的实际关联，不能数导出内全部历史告警。活动时间、入案时间、快照时间分开。没有真实活动时间保留未知 |
| 当前判断 | 可链接同份导出已有的采用详情和时效结果。保留题目各自的有效答复 | 由 `current_assessment_id` 定位。未采用、采用原件缺失、依据变化和时效未核对分别呈现。不能按题目投票、最新轮或模型候选补整案结论 |
| 影响 | 没有明确材料时保留“影响尚未核实”或既有缺失状态 | 等待对象、影响内容、适用时间与直接依据的明确绑定。出现过、已关联、被复核和已受影响不得互换。[对象关系图](investigation-graph.md)仅辅助查证 |
| 本段变化与进展 | **现在接。** 调查服务生成非分派、分派两个索引，回答逐次比较，给出去重的问题。4177 从原索引展示变化并跳转到题 | 不把未影响任何题的入案批次过滤掉。不以改派覆盖证据变化，不把默认窗口误标成用户上次读到的位置 |
| 下一步与问题 | **现在接。** 服务为待跟进题排序。4177 复用问题、状态、正式答复、缺口、争议、反证、处理人和已有下一步。保留四类筛选及旧直链 | 处理人来自本题当前分派。缺失下一步保留缺失。待跟进不等于已建任务。问题负责人、案件负责人和任务负责人分别读取 |
| 证据、任务和报告 | 继续用已有原件入口。逐项核对对应版本后再接任务、动作、效果、报告 | 历史报告须有同版字段，任务归题要有明示关联。建议、决定、执行回执与效果分列。没有回执不宣称执行，缺采用不宣称发布。图谱、第三方插件和新模型均非本步前提 |

## 范围及接线

沿用 `CaseService.read_investigation_war_room(tenant_id, case_id, *, sequence?, since_sequence?) → WarRoom` 和 `memory_view(data)["war_room"]`。线上读取与本机冻结导出均复用 `read_memory / apply_change → WarRoomProjection.observe → finish` 的已校验变化。未找到记忆的旧导出继续显示原空态。新增内容是**只读投影**，不改记忆事件、告警合同、表、外部 HTTP、任务和分派流程，不增加模型、查询或插件调用。

1. `WarRoom.handover.progress_sequences` 和 `assignment_sequences` 对应 `(since_sequence, sequence]` 内的非分派与分派记录。各自升序、互斥、合起来覆盖全部 `changes`。使用序号回查变化，不复制整段记录。仅改派时实质进展为空，未完成事项仍列出。
2. `handover.affected_question_ids` 对非分派变化的 `affected_question_ids` 去重，按原题登记顺序返回。新增题、答复、实际入案、材料换版和更正按原记录保留。此数表示本段涉及的题数，与当前需复核题数、待办数分开。`counts.added_alerts` 仍按各入案批次实际成员计一次。原有 `change_sequences` 和“本段有变化”筛选仍含分派。
3. `handover.followup_question_ids` 只含 `action_required` 的题，待复核优先，未答和未决合为第二组，其余需跟进事项为第三组。组内沿原顺序。无论本段是否有变化都按当前状态计算。回查 `questions[]` 的 `current.assignee_id / pending_reasons / disputed / counter / next_step`。列表不裁剪，不改任务优先级，不推断案情。
4. `changes[].answer_change` 仅正式 `answered` 记录非空。返回 `previous_answer_sequence, previous_verdict, verdict, comparison`。本题首次作答时前两项为空，类型为 `first`。与本题最近一次正式答复的方向相同为 `same_verdict`，否则为 `changed_verdict`。包括区间开始前以及中间被暂停的原答。只表明方向是否变化，同方向时仍可有新措辞、反证、范围、缺口及下一步。已暂停原答仅用于历史比较，绝不复用作当前判断。答复序号由本条 `sequence` 提供。
5. 首屏展示回接原题、原变化和已有依据，过多条目可折叠并保留余数。缺少新增投影的老页面或旧快照保持既有阅读路径，不能由页面重算业务判断。独立 4177 会话负责生成器、直链、筛选、窄屏和页面回执。主会话负责共享投影、隔离库读回与交接。

## 实施和直接验收

1. 在同一 OpenSpec change 登记本步后严格校验。先做 `WarRoomProjection` 与合成测试，同时由 4177 会话按上述结构对接。不得从另一份导出或现场回填。
2. 定向核对空区间、仅改派、同批多题、无人受影响、逐题排序和多次答复。逐次比较跨区间，方向不变不等于全文未变。原始题序、计数、正式答案、比较起点和历史位置保持原合同。复跑原 War Room 的直接测试。
3. 在隔离 PostgreSQL 16 用前轮已保存的合成记忆验证服务只读，核对独立回放、序号、分派、答复、跟进排序和重复读取，确认读前读后原件不变并清理临时资源。证据目录为 `docs/operations/evidence/investigation-handover-20261212-01`。
4. 4177 从同一份冻结导出核对变化到题、待核事项和处理人，保留旧直链、无记录态和移动端阅读。服务与页面分别据实验收。无业务新 Run，不执行处置，不推送或发布至 21。

## 本地接线结果

[读取服务](../../../../services/api/app/socai2/case_service.py#L336)和[冻结导出回放](../../../../docs/operations/processing_audit_memory_data.py#L354)共用[按序观察](../../../../services/api/app/socai2/investigation_war_room.py#L242)、[逐次方向比较](../../../../services/api/app/socai2/investigation_war_room.py#L142)与[交接索引](../../../../services/api/app/socai2/investigation_war_room.py#L118)。[服务验证](../../../../docs/operations/evidence/investigation-handover-20261212-01/README.md)已通过 10 项定向测试和 27 项隔离数据库检查。保留原正式记忆、答复与所有历史分派。

[4177 首屏](../../../../docs/operations/evidence/4177-war-room-handover-20261212-01/README.md)已验证同批导出、旧直链和窄屏。[产品页接线](war-room-product.md)已从受控的本机浏览器经平台与调查两层 HTTP 读到隔离 PostgreSQL，服务结果与同案页面请求逐项一致。两套入口共用同一投影，正式产品不读取静态导出。
