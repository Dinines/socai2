# 第 3 步之二 · 新一轮核查后回答同一道题

## 要解决的问题

[在办事件跟随](incident-inflow.md)已经保留实际新增和待核序号。本步让分析员在看过新材料后更新同一题。打开旧序号能看到原答，再往后是待核，最后是带新一轮依据的回答。该回答可以明确证据仍不足。批次核对完成和命题得到确定结论是两件事。

本步仅支持同案、明确接续、只新增成员的全案题。复用已冻结的两轮 C1、人工身份、案锁、幂等回执及可追溯工件。没有指针或原件、未能绑定观察、原件换版、范围变窄或缺少接续关系时保留待核。移除、跨案、范围重定、自动分析、模型质量、正式采用和外部接口留在后续。不改告警交接、V1 表、运行配置或调度。

## 内部输入输出

`CaseService.write_investigation_memory(tenant_id, case_id, request, *, actor) → MemoryReceipt` 新增命令 `RecheckAnswer`，保留 `WriteAnswer` 的 `operation_key, question_id, expected_version, verdict, answer, change_reason, gaps, next_step, alternatives, disputed, limits, support, counter`。新增以下参数。

| 字段 | 类型和含义 |
| --- | --- |
| `run_id, context_artifact_id, target_question_id` | 新一轮 ID、冻结输入工件 ID 和目标业务题键。原题以 `question_id` 的首次冻结为准，保留原命题，不以标题或下标猜接续 |
| `checks[]` | 每个待核批次的每个实际新增成员一项 `MemberCheck(inflow_sequence, alert_id, field: FieldRef, finding, reason)`。`field` 是人工实际核对的原件叶字段，`reason` 为非空原话。`support / counter` 的字段须在对应依据清单内，`unrelated` 的字段不得作为正反依据。缺查的批次保留待核 |
| `support[], counter[]` | 本次回答采用的全部正反字段，按新轮冻结材料绑定。支持或反对的确定结论须在相应方向有原始观察。无确定结论须给出缺口和下一步 |

输出沿用 `MemoryReceipt(sequence, artifact_id, affected_question_ids)`。当前回答通过 `read_investigation_memory` 读回，`current_answer.recheck` 留新轮定位、目标题、范围、案版和本次核查明细。`QuestionMemory.checked_members` 保留先前仍有效的逐成员检查，`last_recheck_sequence` 保留最新复核位置。后续仅提交新到或退回的批次。复核过的原题不再通过 `WriteAnswer` 回到初始轮；已复核后的修订仍走显式复核命令，无新增时可交空核查清单。

## 调用、版本和保护

1. `write_memory → prepare_change` 沿用案锁与同键重放，先比内容版。按 `read_context_record → build_catalog` 分别读原轮和目标轮。对照 `question_continuation` 里原运行、工件、原题、路径、原文、范围以及目标题、路径。程序覆盖项不接收，人工映射可以跨题键，不能依靠映射推断判断正确。
2. 两题范围须各自等于对应全案范围，目标成员恰为原成员和已记录新增成员的并集。保留旧对象与原成员材料版。显式时窗不变，自动时窗从各自冻结策略核算，允许随新增扩大。新轮案版须覆盖待核批次并与本案现版一致。提交前在事务内核对当前在案成员与材料指针。
3. 以案内批次为准逐对检查序号和成员，漏项、多项、重复、无原件、异版、方向错位都不清除。复用 `read_material → source_binding` 验证原件身份、版号、实际叶字段和证据角色。程序核对范围和引用，保留人的判断，不代替人工判断语义。
4. `save_input_artifact → event` 同次提交。`apply_change` 重放时核对覆盖与历史依赖，独立推进一题，保留分配、旧答序号和首次命题。只有提交成功才解除已覆盖批次。已检查字段被更正时退回相应批次，即使该成员曾被判为无关或已有下一批待核。旧答与当时核查结论按序号仍可读。

## 分步验证

先通过 OpenSpec 严格校验，再并行接入核心、编写定向测试和隔离库脚本。定向测试核对显式关联、两批逐项覆盖、错版错题、并发再来一批、旧入口拦截、历史重放与更正。隔离 PostgreSQL 使用合成原生表、真实跟随和新轮输入冻结，核对拒绝时无新工件，成功后同题新答、旧轮和待核时点、幂等重送、其他题和更正。人工复核不要求运行或伪造模型成功。验收后补齐[证据](../../../../docs/operations/evidence/investigation-recheck-20261212-01/README.md)、进度图和独立复核边界。本步不核销完整的增量处理和整案调查。

## 实际接线与失败处理

| 位置 | 读写规则 |
| --- | --- |
| [复核命令](../../../../services/api/app/socai2/investigation_memory_contracts.py#L141) → [组装同题答复](../../../../services/api/app/socai2/investigation_memory.py#L236) | `memory_version_conflict` 表示题版已变。原轮写入存在未核批次时报 `memory_inflow_pending`，已复核后再走旧入口报 `memory_recheck_required`。首次没有新增批次无需跨轮复核 |
| [校验两轮关联](../../../../services/api/app/socai2/investigation_recheck.py#L179) | `memory_recheck_link` 表示缺少原题接续或映射不符。`memory_recheck_scope` 表示全案范围、时窗或版号不符。旧成员在两轮都必须有可用的原件目录项。明确时窗相同，自动窗须在各自冻结策略下重算且覆盖原窗 |
| [核对每批成员](../../../../services/api/app/socai2/investigation_recheck.py#L266) | `memory_recheck_coverage` 表示提交的批次与成员组合不全、多报或重复。`memory_recheck_finding` 表示方向与引用不符。后续回答可不再引用某旧字段，但仍有效的原核查方向不可擅自更换。“无关”的字段也须绑定原始观察，不能改作支持或反证 |
| [提交前核对](../../../../services/api/app/socai2/investigation_memory_store.py#L282) | 持有案锁时按告警号排序读锁当前在案告警，对照冻结案版和成员到原件的映射摘要。`memory_recheck_material` 表示原件不齐、版本或当前指针不匹配。拒绝时不提交新答案和活动回执；已成功的同键同文重送返回原回执 |
| [按序号读回](../../../../services/api/app/socai2/investigation_memory.py#L461) | 重放只看当时已保存的变更，不把当前指针带回旧时点。更正命中核查字段时，原批所有成员退回待核，其他有效批次沿用。`pending_inflow_sequences` 为空只说明已核过记录内的新增批次，仍须看 `verdict, gaps, next_step` |

## 本步验收

- [新增 24 项定向测试](../../../../services/api/tests/test_socai2_investigation_recheck.py)，与原目录、手工记忆、事件跟随、问题接续和材料覆盖共 82 项通过。覆盖同名题不串用、旧轮无法改写新答、漏批漏成员、方向不符、两轮同缺原件、自动扩窗和显式缩窗、核查后新到一批、退回与历史校验。定向测试调用项目真实窗口计算，隔离库未启用自动查询窗。
- [隔离 PostgreSQL 16 证据与复跑](../../../../docs/operations/evidence/investigation-recheck-20261212-01/README.md)使用合成材料。正式跟随两批，再冻结新轮并保留原题到不同目标题键的明确关联。最终批 28 项通过，包含首批的 22 项。分别按序号读回原答、新增待核、首次核完和更正后。补核一批后，其余批次和另一道限定题保持不变。两个批次的存档独立复核通过，临时数据库和网络已清理。
- 独立审阅指出既有无关字段可能在后续被当作正反证、旧成员两轮同缺原件、自动时窗未覆盖。已收紧核对并补测，复审无新增阻断。仅为本步审阅，未做整个 change 的结束审计。
- 本轮无模型调用，无结论采用或部署。已能拒绝冻结后原件换版的迟交。[后续换版检查](material-revision.md)已接入旧答定位，新版依据由[同题替代版复核](replacement.md)接续。尚未核验多轮长历史的性能与模型语义质量。

```bash
PYTHONPATH=services/api:. .local/conda-envs/socai2/bin/python -B -m pytest -q --tb=no --disable-warnings -p no:cacheprovider services/api/tests/test_socai2_{investigation_memory,investigation_inflow,investigation_recheck,investigation_catalog,case_question_continuation,case_material_coverage}.py
```
