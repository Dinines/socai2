# 调查 V2 第二步　按原题保存和读回案件记忆

[实施顺序](implementation-plan.md) · [第一步的输入](first-read.md) · [记忆边界](memory-contract.md) · [目标结构](memory.pyi) · [后续新增告警如何影响原题](incident-inflow.md) · [复核后接续原题](recheck.md)

## 本步目标与边界

分析员从已有调查的一轮冻结输入留题，记录自己核过的答案、支持、反证和下一步。随后对一处字段提出更正。另一人用案号可看到哪些题需要复核，按过去的序号能读回当时的原答。允许直接指定或清空处理人。这里只实现案内持久化和精确读回，以**人工指出原字段不再可信并说明理由**为触发条件，不改上游原件。替代材料的自动接入、跨案传播、模型判断、压缩、报告、页面与结案办理留在各自步骤。

沿用既有人工办理身份、Case 事务、不可变工件及活动回执。无迁移，不生成 Run，不改已有业务字段、自动消费、正式采用和案件范围。新写入仅经下述内部用例，按工件号的现有案级工件读取仍能看到所存业务正文。工件中不复制告警全文、模型原答或执行日志。

## 接口和保存规则

命令由 `CaseService.write_investigation_memory(tenant_id, case_id, request, *, actor)` 接收。共同字段 `operation_key: UUID`，返回 `MemoryReceipt(sequence, artifact_id, affected_question_ids)`。按案锁串行分配从 1 开始的连续序号。先核对同案同操作回执，原身份同文重送返回原回执，异文冲突。已结案拒绝新写入。操作仅影响本案记忆，不改变正式报告。

| 命令 | 主要输入 | 校验与效果 |
| --- | --- | --- |
| `OpenQuestion` | `run_id, context_artifact_id, question_key, proposition, next_step` | 按第一步目录确定唯一的业务原题、题意、范围和要求。程序覆盖项不能留作业务题。首次建立稳定题号，初始 `version=1`。同一来源不得重复建题，不按标题接续 |
| `WriteAnswer` | `question_id, expected_version, verdict, answer, support, counter, change_reason, gaps, next_step`，可附争议、其他解释与限制 | 核对题版、题目范围、原材料版本、字段路径和来源角色。正反方向相对固定命题，同一字段不可重复或两侧并存。肯定或否定须有相应方向的观察证据。仍未决须说明缺口及下一步。保存题答记录及前版指针，推进题的内容版本 |
| `CorrectField` | `field, reason` | 对本案用过的明确材料字段追加更正，沿全部当前正反用途逐题退出旧答并增加题的内容版本。保留原文、旧答及更正人和原因。仅历史使用时不影响已有新答。退役字段拒绝再次使用，未受影响的题可继续作答 |
| [`ReviewDirections`](direction-review.md) | `WriteAnswer` 全部字段、争议来源与逐字段决定 | 仅复核同案同题当前可用的分歧，保留模型与人工两种意见，随人工新答追加一次 |
| `AssignQuestion` | `question_id, expected_assignment_version, assignee_id` | 未分配时分配版从 0 起，处理人是现有用户或空。仅增加分配版和记账序号，不触发模型或修改题答 |

`FieldRef(material_id, path)` 沿现有案内证据 JSON Pointer 语法引用 `raw_json` 或 `ocsf_json` 叶字段。按案、来源轮次、冻结工件、在案范围、材料 ID、版及原件身份核对。空值、容器、非法转义和不规范的数组下标不能绑定，0 与 false 不被当作缺失。按已有 `source_binding` 判定角色，检测标签不能单独证明行为。同一原件不同字段独立使用。更正与分配不需重读当前告警来代替旧材料。

每笔变更使用 `BaselineStore.save_input_artifact` 追加独立的案级 `source_snapshot`，`run_id` 为空，固定 `schema_version=socai2.investigation-memory.v1`。工件记录案号、序号、作者、数据库时间、操作类型、必要变更和原件引用。`BaselineStore.event` 同事务只记请求摘要、序号、工件号与受影响题号。序号表示本案记忆的提交次序，不作为全案材料版或已分析进度。

`CaseService.read_investigation_memory(tenant_id, case_id, *, sequence=None)` 以只读事务按案号、类型及版本读工件，按序验证完整性并还原指定时点的 `CaseMemory`。无记录返回空目录和序号 0，指定不存在的正序号返回缺失。每道题给原题、范围、命题、当前可用答案、历史答案引用、需复核原因、下一步和可选分配。历史完整原答按当时的序号读取。指定时点不借用之后的版本。首版本案内按变更顺序还原，跨案反查与大规模加速不在本步。

## 实现顺序及直接判据

1. 定义命令、题答和变更的强类型结构，复用冻结目录和现有原件字段语义。先验证只允许本题范围内的有效观察，拒绝错误版、伪路径及冲突方向。
2. 同一事务写工件和回执，按指定序号还原。直接测试同来源不同字段、一个字段影响多题、乱序旧答、改派、无证据待核、重复请求和错误快照。与前一步目录读取一起定向复验。
3. 在本机临时 PostgreSQL 的原生表保存合成快照，调用上述用例。另建连接读回留题、作答、部分更正、改派、历史恢复及重放，核对原工件未改、没有新调查运行。先不运行真实模型。保存非敏感证据至 `docs/operations/evidence/investigation-memory-20261212-01/`，原档只留本机。结束清理本轮临时容器与网络。
4. 独立复查本步代码和证据，更新原任务对应段落和进展。下一步才接新材料的实际触发源。本步不核销整项持续调查。
## 本步实际接线与验收

| 读取或写入 | 已实现的调用 | 可核对的结果 |
| --- | --- | --- |
| 入口 | [CaseService](../../../../services/api/app/socai2/case_service.py#L215) → [命令及返回结构](../../../../services/api/app/socai2/investigation_memory_contracts.py) | 写入返回序号、工件号和受影响题号。`read_investigation_memory` 返回 `CaseMemory`。案号取自调用参数，作者取自已核实的业务身份 |
| 解析原题、依据和更正 | [prepare_change](../../../../services/api/app/socai2/investigation_memory.py#L333) → `read_context_record → build_catalog`，按需调用 `read_material → source_binding` | 留题时固定原题文字、范围和要求。`supported / refuted / unresolved` 分别表示支持原命题、反对原命题、证据不足。内容版从 1 起，回答及相关失效才推进 |
| 追加记录 | [write_memory](../../../../services/api/app/socai2/investigation_memory_store.py#L338) → `case → receipt → read_memory → prepare_change → save_input_artifact → event` | 确定的题答用原件引用和方向，不保存告警叶字段原值。活动记录仅含必要回执。工件按 `payload.kind` 区分留题、答复、更正、分配 |
| 恢复历史 | [read_memory](../../../../services/api/app/socai2/investigation_memory_store.py#L70) → `_decode → _verify_link → apply_change` | 按数字序号而非时间排序。核对摘要、长度、作者、时间、案号、连续性、前版关系与字段影响范围。出现断档、同序号两个工件或影响范围有误时拒绝返回不可信状态 |

**当前和历史的区别。** `questions[].current_answer` 只给当时可用的回答，含明确待核的意见。`applicability=current` 表示该回答尚可用于继续核查，是否确定看 `verdict`。字段被撤回后 `applicability=needs_review`，当前回答为空。沿 `previous_answer_sequences` 读取旧时点的原文，沿 `correction_sequences` 找到 `corrections` 中对应的字段、理由、作者和时点。分配单独检查 `expected_assignment_version`，不改答案。指定正序号不存在报 `memory_sequence_not_found`。旧题版、旧分配版、失效字段和同键异文分别报 `memory_version_conflict`、`memory_assignment_conflict`、`memory_field_withdrawn`、`operation_key_conflict`。

**使用边界。** 本步只接受有明确案内告警归属的原题字段。显式对象范围、比冻结上下文更窄且无法核验的对象或时间限制不能只凭成员身份绑定，仍可挂未决意见。字段更正键为原材料 ID 加规范 JSON Pointer，未自动推断同一内容在另一种表示中的镜像关系。不同来源轮次的同名题不会自动合并。读写均按案内变更历史重放，未验证长历史性能。人工答复没有自动采用权。

[直接测试](../../../../services/api/tests/test_socai2_investigation_memory.py)19 项，连同冻结目录、原题定位和事件覆盖共 54 项通过。[隔离 PostgreSQL 16 最终复验](../../../../docs/operations/evidence/investigation-memory-20261212-01/README.md)25 项通过。未生成新的调查 Run，未触发模型执行或 4177 新批次展示。
