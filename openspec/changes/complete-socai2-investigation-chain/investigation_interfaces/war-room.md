# 05 · Case War Room 共享调查视图

## 目的和范围

沿[同一案件的记忆设计](memory-contract.md#compression)与[实施计划](implementation-plan.md)完成第 7 步中的案情概览。每个 Case 共用一个 War Room。分析员只需案号就能知道当前有哪些正式判断、哪条新告警影响了哪些题、上一次判断为什么改变、还缺什么和谁在跟进。原题继续保存问题和责任人，改派直接生效，不产生接手审批。

本步只做**基于已保存记忆的共享视图和前后比较**。事件及其新增告警通过案内登记进入视图，不把原始告警数、事件数和题数混在一起。模型候选、插件结果和历史参考均不能替代正式题答。本投影无新增模型调用、聊天系统、在线成员状态、工作流、独立房间表、自动升级或部署。后续[产品页与外部 GET](war-room-product.md)已使用同一只读服务在本机验证。此处不生成整案报告，不改办理状态、告警合同或任务状态。

## 输入输出与调用

- `CaseService.read_investigation_war_room(tenant_id, case_id, *, sequence=None, since_sequence=None) → WarRoom`。只读事务先核对案件，复用 `read_memory` 的同一条按序回放流。服务和 4177 从同一实现生成视图，不另取实时原件、候选或外部依赖。相同历史终点和比较起点应得到相同答案。
- `sequence` 指定要查看的记忆序号，省略即最新。`since_sequence` 是已看过的序号，返回区间为 `(since_sequence, sequence]`，可明确传 0 表示从头看。默认从最后一条非改派变化**之前**最近一次正式回答开始，若没有则从头看。末尾连续改派不会遮住回答及其依据变化。两种序号均为案内记忆位置，不是模型调用或调查 Run。未来起点、负数、布尔值及不存在的终点须拒绝。空案返回 0 条，不制造结论。
- `WarRoom(case_id, sequence, since_sequence, counts, questions, changes)`。`counts` 含 `total, supported, refuted, unresolved, needs_review, unanswered, action_required, unassigned, added_alerts`。支持、反驳、未决、待复核、未答五种状态互斥。待跟进和未分派可重叠。新增告警只统计本区间已登记入案的批次成员数，不按波及题数重复累加。
- `questions[]` 按原题登记顺序返回 `question_id, text, proposition, origin_sequence, before, current, previous_answer_sequence, change_sequences, action_required, support, counter, alternatives, limits, disputed, change_reason, pending_reasons, next_step, pending_inflow_sequences, pending_revision_sequences`。`before/current` 含 `status, version, assignment_version, assignee_id, answer_sequence, answer`。起点尚无该题时 `before=null`。正反依据按原字段版和路径回查。待复核只保留旧答位置，不以旧答或旧证据充当当前判断。
- `changes[]` 逐条返回 `sequence, kind, recorded_at, actor_id, service_name, affected_question_ids, incident_id, added_count, assignee_id, reason`。按来源填充可选字段，保留原始理由。按序号连到原变化；没有波及任何题的案内变化仍单列。分派变化独立于题答和内容版。
- 处理人仍通过 `write_investigation_memory(AssignQuestion)` 分派或清空。问题尚未回答、需要复核、仍未决，或留有缺口、争议、下一步时列入待跟进。反证、限制原文和不同解释可见，不用程序猜测立场，不把待跟进题自动解释为已创建人工任务。

- [首屏交接](war-room-handover.md)新增 `handover` 的业务与分派序号、去重后的业务涉及题和待跟进题。每条正式答复的 `answer_change` 给出同题上次正式答复位置、方向及本次方向的比较。未改变原区间和问题筛选。

## 本步顺序与证据

严格校验后，同一步并行准备内部投影和接口、4177 入口、直接测试及隔离 PostgreSQL 演练。以已保存的[模拟逐题确认](../../../../docs/operations/evidence/investigation-confirm-20261212-01/README.md)为基线，回查新告警前后、正式未决与改派，核对只读、按序比较、未受影响题、证据和原件链接。定向覆盖空案、同题多变、更正换版、未分派、跨题共用反证、非法区间及无新增调用。用原工具追加 4177 快照，现场核对导航、前后差异、问题和原始变化跳转并保存非敏感验证记录。见[隔离库与浏览器验收](../../../../docs/operations/evidence/investigation-war-room-20261212-01/README.md)。本机演练仅说明程序结果。

## 实际调用与读回

1. [读取入口](../../../../services/api/app/socai2/case_service.py#L336)在只读事务中核对案件。[回放](../../../../services/api/app/socai2/investigation_memory_store.py#L70)逐项验证存储内容、顺序与记忆变化。每项生效后，[observe](../../../../services/api/app/socai2/investigation_war_room.py#L242)保留比较起点和变化。最后用 [finish](../../../../services/api/app/socai2/investigation_war_room.py#L265)组合[返回结构](../../../../services/api/app/socai2/investigation_war_room.py#L108)。无需先查一次最新版本再回头查上次答复。
2. 非法终点报 `invalid_memory_sequence`（422），不存在的终点报 `memory_sequence_not_found`（404），非法起点或起点晚于终点报 `invalid_war_room_since_sequence`（422）。存储内容校验失败报 `memory_history_invalid`，不显示截短的结果。起终点相同时仍返回该时刻的题目，变化列表为空。
3. [既有写入入口](../../../../services/api/app/socai2/case_service.py#L215)追加分派记录。若要只看换人后的更新，调用方将上次返回的 `sequence` 用作下一次的 `since_sequence`。不保存个人已读状态。首次打开默认区间是全案共用的比较范围，每题还可按 `previous_answer_sequence` 定位各自的上一版。
4. 4177 从[冻结导出的 `memory_view`](../../../../docs/operations/processing_audit_memory_data.py)复用同一投影，再[显示问题卡片和变化](../../../../docs/operations/processing_audit_war_room.py#L153)。已验证先看入案引起的待复核，再看人工确认后保留的未决与下一步，最后改派仍可回到先前答复。[本机查看](http://127.0.0.1:4177/#war-room)展示这次演练结束时的快照。
