# 05 · 把人工确认的候选写回原题记忆

[预览入口](../../../../services/api/app/socai2/case_service.py#L312) · [预览结果](../../../../services/api/app/socai2/investigation_answer_contracts.py#L117) · [提交命令](../../../../services/api/app/socai2/investigation_memory_contracts.py#L114) · [提交入口](../../../../services/api/app/socai2/case_service.py#L215) · [本机验收](../../../../docs/operations/evidence/investigation-confirm-20261212-01/README.md)

## 这一步解决什么

沿[第 6 步按题保存进展](implementation-plan.md)接续[增量续查](incremental-analysis.md)。分析员能看清候选判断、引用和待核成员，在不改写模型原答的前提下选择同意某一道题。确认成功后，原题多一个正式答复版本。未决仍显示缺口和下一步，后续取材可继续使用。其他题、模型工件和当时的旧答不动。改派或旁题有更新不应单独使本题过期。

本步只对完整单包首答 `single` 及分包 `batch`（含续查）开放显式内部确认。单包补核、Hindsight 刷新、方向分歧和原件换版继续用已有专门路径。未接自动采用、整案报告、结案、业务 HTTP、新表和部署。确认本身没有任何生成、检索插件或重新提问，不能把答复有效理解为命题一定成立。

## 输入、输出及职责

1. `CaseService.read_investigation_candidate(tenant_id, case_id, source: CandidateSource, question_id) → CandidatePreview`。`source.kind, source.analysis_id` 定位原始分析。按案读取已完成记录，重建题目、输入 Schema、来源映射、实际返回及核验。分包沿用项必须可追到有效的原局部答复，整题候选必须来自完整单题或已核验的综合。只处理指定题的合格候选，不能因为旁题合格而接受本题。
2. 读回 `source, question_id, version, sequence, prepared_artifact_id, result_artifact_id, run_id, context_artifact_id, target_question_id, answer, fields`。`answer` 包含原判断、正文、判断理由、逐字段方向及理由、缺口和下一步。`fields[]` 以 `ref, field, inflow_sequence` 关联原件版本、原字段及需人工核对的新增批次。再次比对当前题版、原题、适用范围、正式旧答、待核批次和原件。只读预览不能替代提交时复验。
3. `CaseService.write_investigation_memory(tenant_id, case_id, ConfirmCandidate(operation_key, question_id, expected_version, source, reason, checks), *, actor) → MemoryReceipt`。申请只能选择来源和原题、提供确认理由及必要的人工核查。不能上送替换后的候选正文或结论。锁案后复验候选、当前依据和材料指针，未通过不写。先按原操作键及操作者核对回执，同键同请求返回首次结果，不同意图冲突。
4. 有新增待核时，`checks[]` 必须对每个新增成员显式选择本题的一项直接观察 `ref`，填写 `finding, reason`。由程序恢复关联的告警、批次和原件，不信任客户端传来的身份。人工判断为支持、反证或无关。正反方向必须和模型一致，背景只有经人工明确核实才可作为无关。模型方向尚不明确时仅允许在未决候选中由人独立补充判断，并保留原模型方向、理由和新的人工判断。不能把未知自动折算成无关。漏项、重复、标签冒充观察、跨题及与候选相反的决定一律拒绝。原件换版待核仍需 `ReplaceAnswer`。
5. `WriteAnswer / RecheckAnswer → prepare_change → AnswerVersion` 复用正式写入与覆盖核验。正文、结论、变化原因、缺口和下一步从原候选读取。保留原正反依据，显式人工补充意见另记。`AnswerVersion.confirmation` 关联分析、取材、结果工件、当时记忆序号和题版、确认理由与逐项原方向，人工核查沿用 `recheck.checks`。确认者、时间、前一答案序号继续由服务保存。按题只追加一次记忆，旧版不补写新增字段。
6. `read_investigation_memory(sequence=…)` 核对旧版和当前版。`prepare_context` 下一轮从正式答案读回结论、未决事项和已核成员。4177 在当前记忆及本次变化中显示确认来源、当时理由、人工核查和原件入口，与候选生成时的状态分开。

## 调用顺序和失败处理

| 处理 | 函数及返回 | 失败时的处理 |
| --- | --- | --- |
| 核对候选身份 | [load_candidate](../../../../services/api/app/socai2/investigation_candidate_sources.py#L127) 返回该题核验结果、字段映射、结果工件号及取材快照 | 无可确认结果返回 `memory_candidate_unavailable`，原始请求、响应或核验不符返回 `memory_candidate_invalid` |
| 对照当前案卷 | [current_candidate](../../../../services/api/app/socai2/investigation_candidates.py#L47) 核对题版、题目来源、引用范围、待核批次、原件及字段角色。预览只读，提交锁案并锁定材料指针 | 过期返回 `memory_candidate_stale`。原件已换返回 `memory_material_changed`，待复核换版返回 `memory_revision_pending` |
| 还原正式命令 | [confirmation_command](../../../../services/api/app/socai2/investigation_confirmation.py#L34) 按原题选择普通答复或跨轮复核，保留本次确认来源 | 期望版本错误返回 `memory_version_conflict`。漏项、重复或错误引用返回 `memory_candidate_coverage`，不可兼容的方向返回 `memory_candidate_direction` |
| 追加与回放 | [write_memory](../../../../services/api/app/socai2/investigation_memory_store.py#L338) 返回 `sequence, artifact_id, affected_question_ids`。按序号回放时 [validate_confirmation](../../../../services/api/app/socai2/investigation_confirmation.py#L124) 核对原题版本、来源标识和逐项决定 | 同键不同意图返回 `operation_key_conflict`。历史关联损坏返回 `memory_history_invalid`。回放不依赖今天的材料指针 |

确认时仍需核对原有范围、成员和证据约束。系统不会为失败的确认重调模型，也不会按最新题版代替用户确认时看到的版本。下一轮选用正式答案和字段用途，原始请求、回执与确认台账仅留后台回查。

## 实施和验收

先严格校验，在同一步内分别处理候选来源重验、确认接线、隔离 PG16 验收脚本和 4177 展示。定向验证单包、整题综合、旧题版、新告警、新版原件、改派和旁题、错题和分歧、漏核、幂等和只读回放。隔离库恢复[上轮替身的冻结导出](../../../../docs/operations/evidence/investigation-incremental-20261212-01/README.md)，对最新未决候选作独立的模拟人工确认，检查旧候选拒绝、原记录不变、新版与后续取材一致、无新增模型调用。用项目更新工具追加原始导出至 4177，核验前后和来源跳转，清理临时资源。结果记在 `docs/operations/evidence/investigation-confirm-20261212-01`，不以模拟意见判定实际证据方向。

[隔离库 38 项检查](../../../../docs/operations/evidence/investigation-confirm-20261212-01/README.md)通过。打开[模拟人工确认记录](http://127.0.0.1:4177/#confirmed)，在“本次变化”和“当前记忆”展开“人工确认候选”，可查看两项原判断、人工核查、此前答复和原件。模拟确认后仍未决，旧记录可回查。
