# 第 3 步之四 · 在原题核对替代版

本步让分析员在同一题使用新一轮冻结材料，逐字段交代换版影响，保留旧答与未处理的其他题。范围限在办案整案题的内部服务、不可变记忆回放和 4177 只读数据对接。沿用原有人工确认、案件锁与续查映射，不增模型、外部接口、表、自动采纳或发布。

## 输入、输出与调用

1. `apply_change` 从 `MaterialRevision` 与各题在用引用的交集派生 `pending_revision_fields[]`，每项含 `revision_sequence` 和旧 `previous: BoundField`。暂停期间保留其余引用，后续换版继续登记。问题、原答案序号、分配及待核批次各自保留。新入案和换版变更携带 `dependency_policy=until_review`，暂停时继续追踪原答未撤的字段，防止新告警先到后原件换版丢失对应问题。没有该标记的旧变更按 `current_only` 回放，历史受影响题不回填。
2. `CaseService.write_investigation_memory` 新增独立命令 `ReplaceAnswer(RecheckAnswer)`，保留幂等键、期望题版、目标 Run、C1、目标题、整批新成员核查和新答。另需 `replacements: list[ReplacementCheck]`，逐项传换版序号、旧引用 `previous`、新引用 `field`（均为 `FieldRef`）、`finding`（支持、反证、无关）和 `reason`。`verify_target` 核同源续查、范围、首个差异及原件版，`_bind_fields` 核原件路径及角色，`verify_review` 核前后关联及方向。普通写答不能清待核。漏项、重复、多报、路径或告警错配、过时目标、来源标签当观察、方向不符均拒绝。替代版标签只能记为无关，仍保留来源角色。仍有效的核查结果按告警和字段路径检查方向，不能因另一字段换版而改判。
3. 存前在案锁及告警指针锁内核当前成员、范围版及其他仍有效的引用，防止冻结后再次换版。只追加一条 `answered` 及回执，`recheck.replacements[]` 保存新旧绑定、方向和理由。回放仅清该题本次已核项，`checked_replacements`、`replacement_versions` 保持可追溯，并作为再次换版和新增告警复核的依据。未登记的版本跳转不静默放宽。
4. `docs/operations/processing_audit_memory_data.py` 的 `memory_view(data)` 在本机消费已校验的单案导出，复用 `_decode` 与 `apply_change`。无该类工件返回 `None`，破损抛 `ValueError`。输出 `case_id,sequence,questions,corrections,inflows,material_revisions,changes`。变更按序，每条含 `sequence,kind,recorded_at,artifact_id,affected_question_ids,before,after,payload`。前后只列受影响题的 JSON，开题前为空，原始告警正文不进入投影。页面呈现由 4177 会话对接，保留历史输入输出。

## 已接入的调用链

| 环节 | 输入与输出 | 验收要点 |
| --- | --- | --- |
| [读取待核题](../../../../services/api/app/socai2/case_service.py#L223) | `read_investigation_memory(tenant_id, case_id, *, sequence=None) → CaseMemory` | 省略序号读已提交的当前态。历史序号只读截至该次变更的状态。以题号和题版防止迟到覆盖，改派另有分派版。 |
| [提交](../../../../services/api/app/socai2/case_service.py#L215) | `write_investigation_memory(tenant_id, case_id, request, *, actor) → MemoryReceipt` | [ReplaceAnswer](../../../../services/api/app/socai2/investigation_memory_contracts.py#L164) 继承 [RecheckAnswer 的全部请求字段](recheck.md#内部输入输出)，增加 [replacements](../../../../services/api/app/socai2/investigation_memory_contracts.py#L156)。新命令独立计算幂等摘要，旧命令输入不增字段。 |
| [核对新轮](../../../../services/api/app/socai2/investigation_recheck.py#L179) | `verify_target(state, question, request, source, destination)` 返回已核两轮定位、范围、材料摘要和本题原字段 | 以 `(revision_sequence, previous.material_id, previous.path)` 精确对齐 [pending_revision_fields](../../../../services/api/app/socai2/investigation_memory_contracts.py#L406)。仅换版时原轮与目标调查范围版须相同。若有入案批次，范围须与最新相关批次一致。 |
| [绑定字段](../../../../services/api/app/socai2/investigation_memory.py#L168) | `_bind_fields` 按新版原件和路径生成 `BoundField`，[bind_review](../../../../services/api/app/socai2/investigation_recheck.py#L243) 生成 `RecheckRecord` | 同一字段可同时用于成员及换版核查，两处须方向一致。`support` 与 `counter` 要有相应的观察引用，`unrelated` 只能留下核查记录。已核字段仅因同一原件的别处换版，不能借新材料号改变原方向。 |
| [写入与重放](../../../../services/api/app/socai2/investigation_memory_store.py#L338) | [verify_review](../../../../services/api/app/socai2/investigation_recheck.py#L266) 校验核查项，[核当前范围及指针](../../../../services/api/app/socai2/investigation_memory_store.py#L282) 后追加，返回 `sequence, artifact_id, affected_question_ids` | [apply_change](../../../../services/api/app/socai2/investigation_memory.py#L461) 回放再验逐项关联。使用旧回答序号恢复历史，不把暂停中的旧答当作当前答。 |
| [本机只读页](../../../../docs/operations/processing_audit_memory_data.py#L13) | [render_memory](../../../../docs/operations/processing_audit_memory.py#L692) 按单案冻结快照展示 | 由 `question_id` 关联变化前后，按 `previous_answer_sequences` 定位同题旧答。轮次、工件、题路径和题键均匹配才链接冻结原题。 |

### 调用方遇到拒写时

- `memory_version_conflict` 表示旧题版，重新读取题目。`memory_revision_pending` 表示使用了未覆盖替代版的普通答题命令。
- `memory_replacement_coverage` 表示本题核查项缺失、重复、多报或旧引用不匹配。`memory_recheck_coverage` 表示未准确覆盖待核的入案成员。两者都不能通过补交空数组解除。
- `memory_replacement_material` 表示新字段不是对应告警、路径和合格版次。`memory_recheck_material` 表示冻结依据不符合所需版本或现行指针已变。`memory_material_changed` 表示还有在用字段已变，需重新核对变化。
- `memory_recheck_finding` 表示核查结论和实际引用的方向或角色不符。`memory_recheck_scope` 和 `memory_recheck_link` 分别表示范围或正式续查关系不成立。拒写不清除待核。

## 顺序和验收

先确认旧命令请求摘要兼容与字段合同，再并行做服务、定向测试、隔离 PostgreSQL 验证脚本及同合同的只读投影。先验正常和异常回放、相互独立的题、批次同核、重复写及二次换版，再在隔离真库串起原生接收、换版、冻结续查、人工复核和历史读回。快照由本机 4177 直接读取，核变更前后、当前态、旧案与损坏空态。各自通过才记进度，证据分置 `docs/operations/evidence/investigation-replacement-20261212-01/` 与页面验收记录。只验证流程，不评价模型或现场。

## 本机验收结果

[换版后复答](../../../../docs/operations/evidence/investigation-replacement-20261212-01/README.md)与[新告警入案](../../../../docs/operations/evidence/investigation-inflow-4177-20261212-01/README.md)分别在隔离 PostgreSQL 上核对。[本机 4177 入口与实点记录](../../../../docs/operations/evidence/investigation-memory-4177-20261212-01/README.md)可对照两次变化及其来源。仅验证同案全案题的人工复核和冻结快照查阅。模型自动作答、周期扫描和整案采用不在本批验收范围内。
