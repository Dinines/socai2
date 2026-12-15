# 调查 V2 · 按待核变化接续原题

2026-12-13 · [应用场景 R3、R4](implementation-plan.md) · [案内记忆](memory-contract.md) · [上一批双波记录](../../../../docs/operations/evidence/investigation-opening-20261212-01/README.md)

## 目标和范围

上一批新告警触发旧答暂停，脚本仍手填原轮号、上下文工件号、原题键和目标题键。现在让调查服务在同案新轮次中，从已经登记的记忆找出哪些题因新增或原件换版需要重核。调用方只需要案号、轮次和操作号即可准备对应的题级上下文。涉及多题时保留各自的查证范围、旧答位置、待核原因和材料引用。调查结果、候选和正式答复仍分开保存。

本步只接已有在办调查。沿用调度检查、显式业务请求、跟随入案、原件校验、模型预算和人工采用。保留不带目标的普通建案。新案自动拟题、改变自动调度周期、页面交互、改造告警字段、成员移出再加入、自动判案和新增插件均不在本步。不修改 21。

## 数据方向和接口

1. `CaseTaskExecutor.load → refresh_current` 先处理原件变化和新增成员。沿用现有资格与事务。没有实际变化时不强制产生轮次。
2. `CaseTaskExecutor.prepare → BaselineStore.claim` 在实际捕获 C1 后、输入工件写入前运行。仅对未指定原题的调查续轮读取同案记忆。显式 `question_continuation` 保持原行为。新结果单独存在 `Context.update_context.memory_continuations`。不写任务请求，不参与业务材料变化摘要，不将关联元数据发给模型。跳过或回滚不留记录。
3. 按案内题号逐题匹配原始冻结轮次、题键、路径、题干、证据要求与整案范围，检查当前成员等于原成员和实际登记的新增成员，沿用查询窗口和对象边界。只纳入待核新增或待核换版。排除覆盖检查、仅改派和无关题。题号、题版、原始轮次和工件、本轮目标、入案与换版序号是后台引用。不能按题名猜测或把缺失材料当作已查。不能明确接续时保留待核及原因。相同题键也不合并不同原题。
4. `CaseService.read_investigation_continuations(tenant_id, case_id, run_id)` 读取经原清单和摘要核实的本轮选择。`prepare_pending_investigation_context(tenant_id, case_id, request, *, actor, profile_path, workflow)` 只需 `PendingContextRequest(operation_key, run_id)`，沿用 `prepare_context` 的前后校验、LangGraph 与取材回执。新待核不能借旧题版解除。无可用题时明确返回原因。单纯改派不使同一题的内容版变化。
5. 取材、候选确认、`RecheckAnswer / ReplaceAnswer` 与历史报告共用原题来源核验，保留逐项材料、当前指针、内容版本和范围约束。核查充分且显式复核后才改变正式记忆。关联选择和准备上下文均不附加生成调用。

### 调用方读写的结构

| 内部入口 | 输入 | 返回及用途 |
| --- | --- | --- |
| [freeze_pending](../../../../services/api/app/socai2/investigation_continuations.py#L224) | `store, case_id, context`，由任务准备事务提供 | 原 `Context` 或带清单的副本。命中与阻断都保存在本轮 C1，不追加题答版本 |
| [read_investigation_continuations](../../../../services/api/app/socai2/case_service.py#L233) | `tenant_id, case_id, run_id` | `ContinuationPlan(version, case_id, sequence, entries)` 或 `None`。`entries` 逐项包含 `question_id, question_version, source_run_id, source_context_artifact_id, source_question_id, source_question_path, target_question_id, target_question_path, pending_inflow_sequences, pending_revision_sequences, blocked_reason`。来源键与目标键来自 C1，`question_id` 是案内稳定标识 |
| [prepare_pending_context](../../../../services/agents/app/investigation_v2/memory_graph.py#L97) | `service, tenant_id, case_id, PendingContextRequest(operation_key, run_id)`，另传 `actor, profile_path` | 注入工作流并调用 `prepare_pending_investigation_context`。返回 `MemoryContextReceipt(artifact_id, sequence, mode, packet_count, coverage, history_status)`。按工件号读已保存的题级上下文，按模式走既有单包或分批核查 |
| [verify_target](../../../../services/api/app/socai2/investigation_recheck.py#L246) | 原题、原始和本轮目录、当前记忆、显式提交的逐项核查 | 校验当前范围、原件版本、覆盖及替代关系。通过后由原有记忆写入用例追加新版，保留旧答位置 |

## 多题与原件校验

- 逐题核对从原轮到本轮的成员版本，覆盖已查过和新增的成员。允许有本题待核换版记录的字段走替代版复核。已换版但本题没有对应记录时，本题保留 `memory_recheck_material`，不能借用同案另一题的换版凭据。可解释的原件变化仍须按正式复核合同提交约定检查。
- 同一操作号重放返回原回执。新操作号重新取材时，跳过冻结后已复核且没有新增待核的题，继续准备未完成的题。若待核题版本或批次已变，返回 `memory_context_changed`，须使用新轮。原清单不回写。
- 没有清单返回 `memory_continuation_not_found`。只剩受阻项返回 `memory_continuation_blocked`，调用方按清单读取每题原因。全部已复核返回 `memory_recheck_not_needed`。读取历史依据仍核对当时的题源、轮次和材料，不要求旧答使用最新题版。

## 验收结果

[本机 Kafka 到同案复核](../../../../docs/operations/evidence/investigation-v2-continuation-20261213-01/README.md)已验证普通检查使用空业务参数，在新轮固定原题。四次记忆变化依次为登记、初答、增量入案暂停旧答、显式复核。两次题级核查各保留一份候选，未改变正式记忆。多题、换版与历史报告在定向测试验证。自动周期、自然业务、整案交付质量仍独立验收。

## 实施和直接验收

- 先严格验证现有 change。实现选题、存取和调用接线，定向核对多题与混合变化、显式优先、范围错配、过期、未变、旧轮和历史证据。独立检查来源及范围，保留已完成批次。
- 用独立本机批次从 Kafka 投递。只在 `source` 与 `connector_type` 标记 `lyc`，扫描其他进入字段及原件。先分诊、事件诊断、人工升级和首答，再投新增。待分诊和本批诊断齐备，提交不含接续选择的普通检查或重查，验证新轮自动选题、题级取材、新增待核、显式复核与按版读回。周期扫描、自动调用与手动命令分别记录。复用已确认本机站，按本步需要更新调度器，保留回退与配置，保持原站和其他数据不变。按原要求更新本机 4177 冻结记录。
- A 针对单条来源观察，I 核对事件成员及配对分诊，Case 按 C3 和 C6 的既有合同初判与综合。需题级模型时沿用[调用计划](opening-goal.md#本案调用计划与正式记忆)，仅核本题。题干、命题、依据要求、下一步与原始观察区分对象、时间和归属，新告警待核标记指出差异。输出 `question、verdict、answer、checks、change_reason、gaps、next_step`。候选只用于逐项核查，程序决定关联与覆盖。保留原始请求、输出、限制和校验。读回不调模型。
