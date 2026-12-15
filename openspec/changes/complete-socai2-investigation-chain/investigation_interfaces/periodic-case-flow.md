# 持续调查何时更新记忆，调查还差哪些依据

[同轮调用合同](task-memory.md#同轮调用合同) · [自然周期记录](../../../../docs/operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md) · [独立跨案回核](../../../../docs/operations/evidence/investigation-v2-history-local-20261213-01/06-cross-read.md)

**仅有新增告警归入事件，案内首答不会自动暂停。** 在办调查跟随事件、把新成员实际纳入原题范围时，程序才追加待核记录并暂停旧答。模型可据此提出复答候选。复核人显式确认后，原题才有新的正式答复。要查某个时点的结论，先看该案的记忆序号，再看对应轮次的材料版本。

## 三层如何衔接

**设计与已实现接口。** 实线表示业务输入或登记动作。虚线注明可选参考和先后约束。首轮与续轮共用调查执行器，图中分支表示不同来源。

```mermaid
flowchart TB
  subgraph A["告警 A · 到达时处理"]
    K["Kafka → Fusion<br/>保存材料和事件归属"] -->|新告警| T["单警分诊<br/>判断绑定材料版"]
  end
  subgraph I["事件 I · 初诊或按期复查"]
    K -->|成员归属| IS["新事件登记初诊<br/>已有事件到期查变化"]
    IS -->|初诊或有效变化| IT["事件诊断任务"]
    T -->|同版可用分诊| IM["诊断成员关系<br/>保留例外与未决项"]
    IT --> IM
  end
  subgraph C["调查 Case · 人工首开或在办跟随"]
    IM -->|首次| U["人选事件并提出目标<br/>建案及初始任务"]
    IM -->|在办案到期| S["扫描核对当前诊断和范围"]
    S -->|新增入案| P["追加待核变化<br/>暂停受影响旧答"]
    P -->|符合条件| CT["周期任务与扫描登记"]
    U --> C1["C1 冻结范围与材料版<br/>登记首题或绑定待核题"]
    CT --> C1
    C1 --> B["C2 补背景 → C3 初判"]
    B --> G["C4 补查 → C5 图谱收尾<br/>提交 C4.routing"]
    G -. 提交后发起 .-> Q["按原题取材与核查<br/>保存候选或缺口"]
    X["案外历史检索<br/>回原库核版"] -. 仅独立回核 .-> Q
    G -->|整案依据| F["C6 综合<br/>整案结果及报告"]
    Q -. 先计量，不传正文 .-> F
    Q -->|可复核候选| H["人逐项复核并确认"]
    H --> V["原题追加正式答复"]
    V -->|另行请求| D["按序号留阶段稿"]
  end
  classDef manual fill:#fff2d6,stroke:#b87818,color:#4e3611
  classDef model fill:#e7f1ff,stroke:#497cbd,color:#14375b
  classDef memory fill:#e0f5ee,stroke:#258369,color:#164839
  class U,H manual
  class T,IM,B,Q,F model
  class P,V,D memory
```

| 层级与时钟 | 程序何时继续 | 可核对的输入与输出 |
| --- | --- | --- |
| [告警](../../../../services/fusion/app/services/socai2_sink.py#L176) · 每次新入库 | Fusion 保存告警、材料和事件归属，登记 `alert_triage / initial`。新建事件才同时登记初诊。成员归属不等分诊结束，单警没有这两层周期 | 以 `alert_id`、`material_id` 和修订定位原件。分诊保留输入材料引用和来源轮次，判断与原观察分开 |
| [事件](../../../../services/api/app/socai2/analysis_incident_executor.py#L79) · 本机每 4 小时检查 | 到期、仍有资格且成员、材料、分诊等有效输入有变化时，登记 `incident_diagnosis / check / periodic`。初诊可能早于分诊完成 | 逐成员核材料与配对分诊，保存诊断和可用范围。调查跟随须能核回当前事件的[有效分析材料](../../../../services/api/app/socai2/case_incident_material.py)，仅有关联键不足以入案 |
| [调查](../../../../services/api/app/socai2/case_update_scanner.py#L29) · 首次由人升级，本机每 6 小时检查在办案 | 首次 `create_case(CaseCreateWithGoal)` 保存目标并返回 `allocations[].initial_task`。到期先核换版，再核事件当前接收案、未纳入且未排除的成员、材料与容量。跟随入案和记忆变更同事务。可执行输入有变化才登记周期任务 | `case_investigation / check / periodic` 与专用扫描登记同事务创建。执行器核同租户、案、任务、尝试、Run 和策略。服务身份来自登记及绑定，不能靠空提交人或同名请求代替 |

**现场时钟。** [本批先到事件，再到调查](../../../../docs/operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#续波)。两个间隔取自站点策略。各自正常完成后按结束时间续排，到期扫描也会先续排。用 `AnalysisTaskService.list_tasks(...).update_state` 看 `next_check_at`、`auto_expires_at` 和资格，用 `read_task` 核实际尝试与轮次。不能从 Kafka 到达时刻相加推算。若同时到期，调查扫描可能尚未拿到新诊断，须等后续检查。见[资格](../../../../services/api/app/socai2/analysis_task_store.py#L129)和[续排](../../../../services/api/app/socai2/analysis_task_store.py#L286)。

## 哪一次写入改变了记忆

**本批现场已核四版记忆、三份草稿。** [按原序号和报告号回读](../../../../docs/operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#原题复答和阶段稿)均通过。序号是本例四个时间点，其他案以实际序号为准。阶段稿由用户单独请求，生成草稿不推进题答版本。

| 案内序号 | 触发与可读状态 | 对应草稿及证据 |
| --- | --- | --- |
| 1 登记 | 首个有效 C1 按升级人保存的 `question_key、proposition、next_step` [登记原题](../../../../services/api/app/socai2/investigation_opening.py#L70)。首轮候选保存后仍未答 | 未留稿。[首轮现场](../../../../docs/operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#首轮同一任务) |
| 2 首答 | 人按候选来源、原题及题版核对字段后确认。新增告警仅完成分诊和归入原事件时，当前首答仍在 | 首答稿。按原报告号可回查 |
| 3 暂停 | [新增入案](../../../../services/api/app/socai2/investigation_memory_store.py#L216)使受影响题转为 `needs_review`。当前答复和答复序号为空，`previous_answer_sequence` 指向首答。续轮候选已保存也保持暂停 | 暂停稿保留前答关联和新增待核项。[周期现场](../../../../docs/operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#同一轮次的观察与读回) |
| 4 复答 | 复核人核新增成员、字段方向和理由，再用 [ConfirmCandidate](../../../../services/api/app/socai2/investigation_memory_contracts.py#L114) 显式提交。新增成员已核，正式新答仍保留待核项，上一答指回第 2 版 | [复答稿已按号读回](../../../../docs/operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#原题复答和阶段稿)。三稿均为 `draft`，首答与暂停稿未变 |

**读写接口。** [CaseService](../../../../services/api/app/socai2/case_service.py#L220) 按 `case_id、task_id、run_id` 调 `read_investigation_task_memory`，核 `decision.binding`、`service_origin`、`candidate_source` 和缺口。用来源与 `question_id` 调 `read_investigation_candidate`，复核后才由 `write_investigation_memory` 写入。按 `sequence` 读记忆，`read_investigation_war_room` 可用 `since_sequence` 对照前后。`prepare_investigation_stage_report` 和 `read_investigation_stage_report` 分别负责显式留稿和按 `report_id` 回查。整案采用另走 `adopt_result`。

## 模型要回答什么

**设计合同。** 下表列业务视图的关键字段。程序负责关联、选题、验版、查询调度、图构建、计量和写入。[模型分工](implementation-plan.md#每轮为什么调用模型)与[实际执行顺序](../../../../services/api/app/socai2/baseline_executor.py#L96)分开核对。

| 调用目的 | 关键输入 | 输出及用途 |
| --- | --- | --- |
| A 判断单警行为 | 事件时间、对象、行为观察、分角色检测标签和可用查询结果 | `verdict, confidence, rationale, evidence_ids, recommendations` 保存为分诊判断 |
| I 判断成员关系及例外 | `members, items` 中的时间、字段、原观察、版本相符的分诊和反馈 | `diagnosis, members, findings, open_questions` 保存为事件分析 |
| C3 初判整案与补证需求 | C1 范围、C2 背景，`members, questions, items, program_facts` | `summary, findings, questions, domains, conflicts, followups` 指导补查 |
| C4 按需深查 | 指定疑问、证据要求、可用查询绑定和实际返回 | 若发起 Deep，`action, binding_id, reason, answer` 指向后续查询、回答或交接。工具查询与 C5 图构建单列 |
| 题级核查原命题及变化 | 原题、`proposition, evidence_requirements`、逐字段观察与用途、待核增量。暂停前答仅作 `historical_judgment` | [逐字段检查](../../../../services/api/app/socai2/investigation_answer_contracts.py#L47)给出 `checks[].ref, direction, reason`，以及 `verdict, answer, change_reason, gaps, next_step`，交人复核 |
| C6 综合整案影响 | 整案初判、有效补证、图关系和本轮选定的前轮比较依据 | `analysis, conclusion, comparison, impact, recommendations, closing_note` 形成整案结果和报告，不替代题答确认 |

**先后与用量。** `C4.routing` 提交后、C6 前，执行器调用 `run_task → run_investigation_memory`。题级依据取自 C1、记忆和原材料，首轮取未答原题，周期任务只取 `memory_continuations` 中仍匹配的待核题。无适用题不生成。材料不足或余量不足留原因。能装下一包就单包，超出容量按题分包，同题跨包且局部核查齐备才综合。先保留 C6 所需调用、令牌与时间，再核每次实际请求。C6 读取消耗，候选正文不进入 C6。

**本机实证。** [首轮](../../../../docs/operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#首轮同一任务)和[周期续轮](../../../../docs/operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#同一轮次的观察与读回)各计 3 次调查主模型调用，分别为 C3、题级单包和 C6。每轮详情另计 4 次工具调用。按分析号和步骤号去重，执行回执、详情及两种卡片口径一致。A 和 I 属各自轮次，插件单列，缺报用量不填零。见[同轮计量](task-memory.md#轮次用量读回)。

## 题级完整后，整案还缺什么

**[现场交付](../../../../docs/operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#两轮整案交付边界)。** 两轮题级 `complete` 表示本轮按题核查交付完整，仍可保留疑问。C6 输出单元也完整，结构校验 `accepted`，本轮成员均已分析。按交付记录的 `limitations` 对照[程序判据](../../../../services/api/app/socai2/baseline_delivery_projection.py#L22)，以下限制使整案保持 `partial`。正文质量为 `not_checked`。

| 记录中的限制 | 再下判断前应核的依据 |
| --- | --- |
| C1 冻结材料和 C6 最终输入存在省略 | 分别看冻结目录及最终输入的省略项，核清哪些字段有原件、哪些实际给了模型 |
| 背景查询覆盖不足 | 核来源状态、截断和范围，区分未查询、失败、未知与有效查空。查空也不能证明安全 |
| 图谱未查询外部拓扑 | 已有材料关系只能支持其覆盖范围。外部依赖与影响路径仍需独立来源 |
| 未决问题或后续核查项 | 按原题追查未决条件、支持和反证，核实实际取得的材料。建议本身不能证明已执行 |

### 续轮 C6 比较段为何仍待核

**本批事实。** [续轮原件核对](../../../../docs/operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#两轮整案交付边界)发现 `delivery.comparison.support_ids` 只引用指定前轮基线，缺少本轮来源，触发 `comparison_needs_selected_baseline_and_current_sources`。系统[保留原判断并登记引用质量提示](../../../../services/api/app/socai2/case_citation_quality.py#L26)。该提示与上述交付限制、原题正反依据分开记录。第 4 版复答通过不能补齐整案比较的依据。

| 核对位置 | 已有字段与核对方法 | 不足时的处理 |
| --- | --- | --- |
| [前轮选择](../../../../services/api/app/socai2/case_comparison.py#L13) | 从冻结 `comparison_context` 核 `previous_run_id, comparison_result_id, state, reason_code`。按同案直接前轮核结果归属、有效结论、原输入及范围。以 [comparable_source_ids](../../../../services/api/app/socai2/baseline_delivery_contract.py#L64) 只选 `state=eligible` 且 `source_map` 中 `ref.type=result`、`ref.id=comparison.result_id` 的短号 | 首轮无前项用 `initial`。前轮不可用或范围无交集时保留原因，按[原合同](../../../../services/api/app/socai2/case_followup_output.py#L172)作 `not_comparable`，不跳到更早结果，不借用上一版题答或案外历史 |
| [两轮范围与实际输入](../../../../services/api/app/socai2/baseline_delivery.py#L68) | 对照 `comparison.prior_scope` 与当前 C1 的 `scope`，核时间窗、对象和 `shared_alert_ids, added_alert_ids, removed_alert_ids`。前轮引用只覆盖共同成员。查[本次送入 C6 的来源](../../../../services/api/app/socai2/case_followup_input.py#L790)及 `source_map` 的 `ref, alert_ids, membership_basis`，按材料版本、路径、角色回查本轮依据 | 新增成员要有本轮原件。成员移出只说明范围变化。来源未送入、仅有执行回执、仅凭查询绑定或范围不符，不能据此断定行为改变 |
| [比较输出与回读](../../../../services/api/app/socai2/baseline_delivery_contract.py#L187) | 读 `delivery.comparison.kind, summary, support_ids`，核短号可见、无重复、无执行回执。已有可用基线时要引用它并说明理由。判为 `unchanged / expanded / revised / withdrawn` 还须引基线集合外的来源。对照保存的 `citation_review` 和原响应，区分前轮缺引和本轮缺引 | 现有检查能发现缺号，不能证明基线外的引用确实来自本轮且支持该主张。只有一侧、观察矛盾或证据无法归属时，保留原答和缺因，比较仍待核 |

**现有诊断边界。** [引用反馈](../../../../services/api/app/socai2/case_citation_feedback.py#L138)可按 `selected_baseline_ids` 分别计算 `selected_baseline_missing`、`current_source_required` 和 `current_source_missing`。[当前 C6 调用](../../../../services/api/app/socai2/baseline_delivery.py#L175)关闭自动纠正。这些字段可用于核查，不能据此认定现场已让模型重答。

**改进建议，尚未实施。** 沿用现有输入、输出字段，向模型分列指定旧结论及其可比范围、本轮实际可见的成员观察和版本差异。请模型先说明范围如何变化，再判断结论能否比较，自行选取两侧依据。程序分别核旧结果身份、本轮来源归属和主张范围。即使短号齐全，也要回看原文是否支持变化方向。程序不得自动补号、换基线、改写原答或为了过检改成不可比较。

建议用本批冻结输入、原响应和交付映射只读复现缺引，再用受控结构用例核对双侧有效、错基线、借历史当本轮、范围错配和真正不可比。验收时分别记录原件回查、引用质量与交付状态，保留原批缺口，不追认已修复。

### 案外历史的独立核验

**独立观察。** 原任务的跨案历史仍为 `not_queried`。[事后只读核验](../../../../docs/operations/evidence/investigation-v2-history-local-20261213-01/06-cross-read.md)按原序号、冻结窗口和原题选材，通过 `ContextWork.recall` 查询[独立集合](memory-context.md#06-专用历史来源)。仅嵌入可比观察，排除冻结全案成员，只允许同租户清单内来源。命中后回原库核材料、分诊、反馈、时间与适用条件。有效项以 `historical_reference` 关联原题和匹配成员，可在原容量内放入，不进入本案证据字段。截断和适用条件冲突使这次检索为 `partial`，与两轮 C6 的交付缺口分开记录。

**未验证。** 该独立查询没有重新生成答案，不能说明常驻任务使用了历史或判断质量有改善。本例也未验证完整换版周期、真实跨包综合、插件刷新、整案采用、正式发布或结案。
