# 调查流程独立审计 · 四项 P1 解决方案

本稿承接[独立审计 01–04](../../../docs/operations/evidence/investigation-independent-audit-20261212-01/README.md)。各项本机实施结果见[分步任务](tasks.md)与[贯通验证](../../../docs/operations/evidence/case-audit-p1-linked-20261212-01/README.md)，05–09 只进[问题清单](../../../docs/investigation/current-issues.md)。审计探针记录缺陷出现时的行为，重现旧行为不能作为修复通过证据。

## 范围、顺序和完成条件

告警分诊记为 A，事件诊断为 I，人工任务反馈为 H。Case 在 C1 冻结本轮调查输入，在 C3 形成基线分析，后续按问题深入调查并在 C6 综合。以下文件名相对于 [服务端调查核心](../../../services/api/app/socai2/)，测试名相对于 [API 测试目录](../../../services/api/tests/)。

| 顺序 | 要保证的业务结果 | 实施依赖与本步出口 |
| --- | --- | --- |
| P1-01 | 选入但未分析的告警不会出现在事件结论的本案依据中 | 先统一冻结范围和下游取材。通过部分覆盖与无交集的保存、取材、读回对照后再接入新的失败路径 |
| P1-02a | 现有真实失败回执可让 Case 识别输入已终结，缺口不会变成结论 | 复用 01 的选材约束。先打通已有回执的严格读取 |
| P1-02b | 已完成容量测量且拒绝发送的 I 也能交代为何无结果 | 沿 02a 的缺口表达，补齐写入、收尾及读取 |
| P1-02c | 只有仍满足条件的事件才能自动扩员、续建或触发周期调查 | 用 02a/b 的真实写入路径验证分配与执行前复核 |
| P1-03 | 移动成功后告警确实离开源案，失败无副作用 | 独立修正手工移动，保留 02c 共用的分配和排除规则 |
| P1-04 | 重新确认的人工陈述及其来源同时适用，旧确认仍可查 | 独立修正 H 写入，再验证 C1 读取和周期检查 |

各步只处理表中一个落点。按用户 12 月 12 日补充，互不影响的修复可分会话并行，02a、02b、02c 保持依赖顺序。先核规格与受影响的调用方，再实施、直接验证、记录和回报，失败留在本步处理。复用已有表、回执、业务 API 与 profile，不改告警交接字段、模型输出合同、原始事实或历史 Run，不增加模型调用、自动重试、清理或回填。内部冻结结构需兼容旧记录，变更公开错误条件时同步接口说明和前后端交接。

## P1-01 事件结论只关联实际分析过的本案成员

[范围探针](../../../docs/operations/evidence/investigation-independent-audit-20261212-01/probes/incident_scope.py)的第一项对应总体结论关联。`case_incident_material.project` 先按选入成员生成事件单元，`baseline_context.capture` 后算出可信覆盖。`case_input_text.prepare`、`baseline_model_view` 和 `model_input_view` 的新材料分支直接读单元范围，绕过已有的 `diagnosis_usable` 约束。只改提示词会留下错误来源映射，简单写空成员还可能被 C3 当成共享材料。

用同一来源 Run 的冻结输入确定选入集合 S，用 `case_incident_scope.freeze` 及 `incident_inputs.coverage` 核定实际分析集合 D，用本轮 C1 全部成员确定 C。核对租户、事件、Run、输入工件、摘要、选择版本及成员一致性，要求 D ⊆ S。按 `incident_delivery` 核 `expected_ids` 与 S 一致，`analyzed_ids`、`not_reviewed_ids`、`missing_ids` 各自无重复、两两互斥且并集为 S。`unresolved_member_ids` 须为 D 的子集。字段缺失或分类矛盾时按覆盖未知处理，禁止默认为空集合。已分析待核的 `unresolved` 计入 D，未审阅、未分析和缺少证明的成员不计。覆盖未知与已知交集为空分别保存原因。`complete`、选入数量、当前事件成员和引用数量均不能替代 D。

| 输入类型 | 保留的原范围 | 可用于本案的范围与限制 |
| --- | --- | --- |
| 事件摘要、结论及从属的诊断限制 | `input_selection` 保留 S，`analysis_coverage` 单列 D，说明选入和实际分析的区别 | 仅当结论可用、诊断通过现有校验、同源且覆盖可信时使用 `case_covered_alert_ids = D ∩ C`。交集为空时整体退出普通候选，独立的程序缺口仍可读 |
| 发现、未决问题、成员级分析 | 保留该单元自己的声明范围 U 与原出处，核对 U ⊆ S | 经该单元自身合法性校验后仅关联 U ∩ C。不得把跨成员陈述重写为某个成员独有。未审阅状态只作缺口。没有总体结论时仍保留独立有效单元 |
| 业务判定和等级意见 | 沿用各自证据和适用范围 | 作为总体意见关联成员时，须同时在该意见自身范围和 D ∩ C 内。无可信覆盖或无交集时不进入成员证据候选，独立意见保留原角色，不能恢复被排除的总体结论。引用支持的独立问题见 P2-05 |

### 实施路径

1. `case_incident_material.freeze` 继续保留来源原件身份、单元路径、原范围和用于比较的 `business_view`。在 `baseline_context` 完成同源范围核验后，共用一个按单元路径取材的函数，输入为整个冻结事件项、单元和 C，返回适用性、原范围、本案关联及不适用原因。`analysis_material.units[].scope` 表达上游原范围，不作为 Case 的关联字段。总体单元的本案关联只读同源 `diagnosis_scope.case_covered_alert_ids`，并核 `diagnosis_usable`，不再只传孤立的 `analysis_material`。交付 `partial` 有合法结论及覆盖时允许使用其有效部分。
2. C1 保留原件及缺口。可供模型引用的角色目录、`case_input_text` 的正文和 `source_map`、`baseline_model_view` 的候选、`model_input_view` 的成员反查及 `case_model_boundary` 的校验均使用同一结果。总体单元的 `original_scope` 保留原选入语义，显示时明确选入与已分析范围，本案关联取 D ∩ C。不可用时不发出该候选及引用，禁止以 `alert_ids=[]` 表示可共享。保留稳定的原路径索引，不能删数组后错指其他单元。
3. `case_c3_input_selection`、`case_followup_selection` 和 `case_followup_input` 用同一冻结结果生成问题、标题、依赖和来源。仅[已规定的显式依赖](../complete-socai2-investigation-chain/specs/socai2-investigation-data/spec.md)可带入有可核关系的案外发现作背景，保持原范围且不绑定本案成员。不得靠兜底搜索、缺失覆盖或错误角色找回总体结论。旧 C1 后续新取材只用当时可信字段，不能向最新诊断借范围。原请求、历史工件及 HTTP 读取不重写。
4. C 始终来自 Case 自身，其他告警和原始材料继续分析。保留事件级变化比较，不把本案交集、展示变化和过滤原因写成新增 I 内容，也不因仅交集变化自动重跑。

**P1-01 验收**　扩展 `test_socai2_case_incident_scope.py`、`test_socai2_case_model_boundary.py`、`test_socai2_case_followup_boundary.py` 和 `test_socai2_incident_case_scope_http_pg.py` 的相关用例。用同一份已落库 I 覆盖已分析待核、未分析、案外成员，分别核对本案仅含未分析成员、仅含已分析成员、两者均含。逐层核 C1、C3 请求与来源映射、深入调查及 C6 取材、工件 GET。再核缺覆盖、分类交叠、来源不符、独立部分发现、跨成员问题与显式案外依赖。要求无越界引用、无空范围共享、无额外触发，后续增加成员或新 I 不改变旧记录。

## P1-02 本地终结的 I 可以带缺口交给 Case

[失败回执探针](../../../docs/operations/evidence/investigation-independent-audit-20261212-01/probes/incident_failure.py)对应已有错误原件的读取路径。`case_incident_material.source_sql` 和 `freeze` 只承认带解析索引的响应，`ai_delivery_store.save_local_failure` 保存的真实错误原件没有这个索引。另一路 `incident_diagnosis_executor` 已保存容量预检请求后直接结束，缺 I 阶段回执。两种情况都可能使 `analysis_material` 为空，自动跟随和变化比较均看不到当前输入已结束。

### 02a 先读懂已有回执

[本机分步验收记录](../../../docs/operations/evidence/case-incident-terminal-receipt-20261212-01/README.md)包含修前复现、修后对照和只读复核。

先核身份，再按写入路径解释。在 C1 同一读取快照中关联同租户、同事件的任务、最后一次尝试、Run、输入快照、I 父步骤、实有的模型子步和阶段回执。校验指针、工件类型、版本、完整性、字节数和 SHA，核 `validate_sources`、原件对应关系、选择成员、`change_view` 及尝试输入摘要。只认一个 Run 的一套材料。各分支互斥，任何缺项不能通过改走更宽松的分支取得资格。

| 写入路径 | 必须能核对的事实 | 冻结结果 |
| --- | --- | --- |
| 正常返回并解析，含无可用单元的返回 | 请求、原始响应、解析后的 `model_response`、`received_analysis` 和 `citation_review` 指向同一请求及响应，父子步骤和原件相符 | 继续按 `material_paths` 投影，结论和独立部分单元分开判断。索引损坏不能转成合法失败 |
| 已有本地调用失败回执 | `execution.kind=model`，真实模型子步、请求和 `originals` 中的错误 `model_response` 对应。错误码、发送事实、失败或未知状态、本地结束、`no_response` 或 `unusable` 相符 | 直接引用实有错误工件，无须构造解析索引。区分明确未发送、已收到无效响应、调用失败与远端未知 |
| 02b 的容量预检拒绝 | `execution.kind=program`，有已测量且明示未通过的请求、父步骤和对应容量原因，没有调用与响应 | 只引用请求和回执，模型响应缺席，不能以请求代替响应 |

失败原因核对按层次进行，任务耗尽重试时可记 `retry_exhausted`，保留原 Run 和调用的具体错误，不要求各层原因码相同。后两类须满足 `delivery.state=none`，保留单元、材料路径和派发路径均为空，结论、采用和比较资格均为假。`analysis_material` 的缺口分支保留真实身份、回执、原件索引和限制，`units=[]`。正常响应和本地错误分支的 `response` 必须存在，仅预检分支允许 `response=null`。用已核验的 `receipt.execution.kind` 和步骤关系判别分支，严禁按响应缺失推断预检。02a 先处理读取兼容，02b 再启用该类写入。`baseline_context.selected_refs` 只收集实有工件，读回时仍能核验来源。原有记录按原字段读取。

当前输入的终结信号为非空 `business_view`，沿用 `input_digest`、按稳定顺序排列的 I 选入 `member_ids`、`conclusion_available=false`、`content=[]`。没有合法终结证明时该信号为空，单列缺失或损坏原因。`diagnosis_freshness`、`diagnosis_usable` 不因有回执就表示已有有效诊断。C1 显示缺口，C3 和后续仅用本案其他可用材料，错误、耗时和执行过程均不成为可引用分析。

**02a 验收**　从实际 `ai_delivery_store` 写入路径产生未发出、无效响应、调用失败和本地已结束但远端未知回执，核数据库、冻结、业务比较、来源与 GET。保留完整解析、部分交付和合法解析后为空的对照。删失解析索引、原件不匹配或跨 Run 关联的隔离反例须拒绝取得资格，不能产生空壳结论。

### 02b 补齐容量预检未发送的回执

只覆盖 `incident_diagnosis_executor` 已实测完整请求且 `budget_reason` 明确判容量不足的分支。复用 `socai2.stage-delivery.v1`。在同一短事务保存带测量和拒绝原因的真实 `model_request`、仅含该请求的 `originals` 及阶段回执，父步骤绑定输入和输出。填 `program / skipped / ended`、`request_dispatched=false`、`parse.state=no_response`、`delivery.state=none` 和真实缺口。调用未发生，不建模型子步、响应、用量或判断。

复用现有失败收尾，Run 与诊断记录容量失败，回执与结束状态一致后才允许消费。收尾未完成、写入失败、请求尚未形成或测量本身失败时不得合成证明。保留同输入同容量配置的停止规则，容量失败不自动再投，不追写历史。

**02b 验收**　沿 `test_socai2_incident_diagnosis_executor.py` 使用实际执行器和可计次网关替身，核测量前失败与实测后超限两条路径。超限时调用次数为零，回执原件仅有请求，步骤、Run、诊断、尝试及任务收尾一致，02a 可读，无重复尝试。测量前失败不伪装成此路径。

### 02c 复核自动跟随、续建和执行时点

1. **任务资格。** 目标 I 的最新尝试须有本地结束事实，任务为 `completed` 或 `failed` 且有结束时间、无 `next_retry_at`。核实无在途或等待合法重试的当前 I。不能只用阶段 `retry_allowed`。远端 `unknown` 必须另有本地终结和完整回执，保持未知，不能重发。中断但证明不足的记录不触发。由 `analysis_case_executor.executors` 将从同一 profile 校验的 `IncidentTaskPolicy` 传给 Case 预筛、自动跟随、`load` 和最终 C1 的自动资格判断。用当前选择规则重新形成 I 输入，校验选入集合与业务摘要，旧快照中的上限只解释当时选择。手工调查仍按本案原范围取适用材料，历史读取不重新选择。
2. **可用性和去重。** 同一有效输入按有结论、仅有可用单元、仅有缺口依次选择，同级按本地结束时间及稳定标识确定单一来源。第一档要求同源已发布且通过验证的诊断，事件自身有已分析成员，无须与本案相交。第二档按已分析成员、独立发现和问题识别。仅摘要、空数组、全部未审阅且无独立内容时保留原回执，变化比较按缺口处理。以同输入连续出现独立部分、仅有缺口、有效结论、全部未审阅的对照验证。保留同输入已有的有效内容，不能拼接跨 Run 单元，不能借过期指针填补缺失。按 `case_update_inputs` 比较冻结业务内容与可用性。相同输入重复失败、不同错误时间或次数不重复触发。新输入有合法缺口、随后从缺口变为可用均可分别识别一次。不得反向触发 A 或 I。
3. **分配前。** `case_update_scanner.follow_current` 只预筛。`case_relations.follow` 显式区分自动和手动来源。自动路径按现有顺序锁续接根、接收案和目标事件，随后在同一语句快照核对明确关联、唯一活跃接收者、开放及期限、当前 I 资格和事件完整成员。分配仅用这次核对的集合。若任一条件失效，结束本次跟随，不写成功回执、排除、后继或首轮任务，留待下次正常检查。避免持锁调用模型。手工检查及单告警的既有规则不扩权。
4. **分配范围。** 合格时沿 `Allocator` 处理全部现有事件成员，去掉同串已归属与明确排除项。即使与旧案的诊断覆盖交集为空，仍允许容量续建。仅有新分配才建必要的后继及其首轮任务。事务提交后再投队列。历史关联、已关闭、超期或已切换接收者的原案不获新自动分配。
5. **执行前。** 已受理的自动周期检查在 `analysis_case_executor` 和 `baseline_store` 用即将持久化的同一份 C1 再核当前接收权、可用 I 和有效 H。沿 `analysis_dispatch_store.begin` 比较上次完成输入、自动停止摘要和容量配置变化。若无独立变化或仍应停止，分别沿用 `no_changes`、`automatic_attempts_stopped`。现有顺序先插入待执行 Run 时，用保存点包住临时 Run、尝试关联和冻结，失效时回滚这组临时写入，再调用 `skip_preparation` 结束检查。调度器须识别准备已结束且无 Run，直接释放占用，跳过模型及要求已绑定 Run 的 `finish`，防止误记 `missing_saved_run`。不得留下孤立 Run 或重取第二份输入。保留有效 H、首轮、明确重跑及期限内已受理任务的原规则。

**02c 验收**　扩展 `test_socai2_case_update_inputs.py` 和 `test_socai2_case_update_http_pg.py`。用 02a/b 的回执从扫描走到分配、任务、冻结、工件读回。核重试等待不触发、终结后一次跟随、重复失败不重复、后到失败不覆盖有效结果、同输入恢复可用、无交集满案续建及排除保持。两次读取之间分别改变有效 I 输入与接收指针，断言没有旧案误分配。补核选择上限变化后选入集合改变和不变两种情况，以及容量停止与容量配置变化。执行前信号失效应无孤立 Run 或伪失败，独立有效 H 仍可继续。

## P1-03 移动前核对实际接收案

[成员探针](../../../docs/operations/evidence/investigation-independent-audit-20261212-01/probes/case_members.py)的第一项对应移动回源案。`case_relations.move` 校验请求目标和源案不同，随后先 `remove` 再 `allocate`。请求指向同串旧案而源案恰是当前接收案时，移出会先腾出容量，分配又会清除排除并加回源案。源案原先满额也会发生。

对这种间接移回源案的请求，建议整批拒绝，复用显式同案移动的 HTTP 422 和 `case_move_requires_different_target`。调用方应选择实际指向另一接收案的目标。不得假称移动成功，也不为了容纳这次移动强制续建。

1. 保留显式同案拒绝、成功回执重放、`lock_chains` 对两边根案按序加锁、源案及指定目标加锁、锁后再次检查重放的顺序。成功重放优先于现时版本和接收指针判断，已保存的历史回执保持原样。通过显式同案校验后，同操作键不同意图仍走 `operation_conflict`，源案或请求目标范围版本过期走 `scope_conflict`，均为现有 HTTP 409。
2. 保留既有开放状态、来源空间、成员归属和双版本校验。从已锁定的目标根案读取 `receiving_case_id`，与本次分配共用同一接收指针。在调用 `Allocator.remove` 之前判断是否等于源案。相同则拒绝整个请求，不能先移出部分成员。实际接收案不同但不允许接收时保持原错误及事务回滚。
3. 允许同串旧案向不同接收案移动。跨串目标已有该成员时按 `existing_alert_ids` 返回真实已有归属，不重复占用容量。合法的显式移入沿用目标串取消排除规则，跨串源案保留移出排除。成功必须满足源案无所选成员、每个所选成员在目标串有且仅有一处归属，`moved_alert_ids` 与移出及实际分配回执相符。后续分配失败整笔回滚。
4. 由 [Case 分配适配器](../../../services/api/investigation_http/adapters/case_allocation.py) 透传该 422，经 [invoke_record](../../../services/api/investigation_http/errors.py) 返回现有结构化错误 `detail.code`、`detail.message` 和 `detail.context`。拒绝不产生移动成功事件或回执，不变更成员、排除、版本、业务更新时间、判断时效、接收指针、后继案和任务。已拒绝请求没有可重放的成功事实。

**P1-03 验收**　扩展 `test_socai2_case_relations.py` 与 `test_socai2_case_allocation_http_pg.py`。覆盖间接同案的单条、批量和满额，核拒绝前后的数据库状态及双案 GET。再核同串不同接收案、跨串已有归属、跨容量分配、过期版本、同键不同意图。合法操作后移动接收指针并以同键重放，要求原回执不变且无新增活动。单独记录 P2-06 的纯移除条件，不在本步调整。

## P1-04 人工反馈重新确认时同时复核范围与全部来源

[来源探针](../../../docs/operations/evidence/investigation-independent-audit-20261212-01/probes/human_sources.py)对应重新确认时沿用旧来源。`human_task_service.write` 分别比较正文及范围是否相同、来源类型和 ID 是否相同。来源列表未变就直接沿用旧引用，导致成员移出后可以带着已经不适用的引用重新完成。`baseline_context.feedback_validity` 只检查状态、正文和声明范围，无法单独识别旧版本中的失效来源。

### 写入与重放

在同一事务内先处理成功重放，核 Case 范围版本、任务版本和现有字段约束。用锁内同一份成员集合。`feedback_same` 比较原文与完整 `result_scope`，`refs_same` 沿现有类型和 ID 序列比较，不信任客户提供的角色。是否重新确认由下式决定。

```python
reattest = request.state == "completed" and (
    old is None or old["state"] != "completed" or not feedback_same or not refs_same
)
check_scope = not feedback_same or reattest
check_refs = not refs_same or reattest
```

| 操作 | 校验与保存 |
| --- | --- |
| 首次完成、撤回后再完成、完成态改正文或范围或来源 | 同时复核完整范围和全部来源。任一不合法则整笔失败。通过后服务端重新记录确认人、时间和不可变修订 |
| 已完成且仅改负责人、标题等管理字段 | 保留原声明、来源、确认人及时间，即使后来有成员移出也允许维护。完全同值返回 `changed=false`，沿原重放规则，不新增修订 |
| 草稿、撤回或其他未完成状态 | 保持原字段变动校验。单纯撤回不因历史来源失效而被阻止，不将撤回当作确认 |

### 来源归属和失败处理

复用 `scope` 与 `references`。新确认的整案范围须匹配确认时的全部成员，显式范围和对象沿用现有归属检查。按租户解析每个来源，`alert_material` 所属告警必须在本案，`artifact` 须为本案工件或未绑定 Case 且属于本案成员的告警工件，`result` 和 `task_revision` 须属本案。保留合法的同案历史版本，不另加“必须最新”或“所有来源只能属于声明子集”的限制。角色按服务端已核事实生成。

来源不存在返回 404 `task_source_reference_not_found`，越案返回 422 `task_source_reference_outside_case`，沿用[任务接口](../../../services/api/investigation_http/external_routes/tasks.py)的字符串 `detail`。不删掉坏引用后继续保存。失败时任务版本、当前修订指针、确认事实、Case 版本和业务活动保持不变。原成功请求重放不按今天的成员重新确认。

### 后续调查

新 C1 在同一语句快照中批量核对任务当前修订和已采用的历史修订 `adopted_task_revisions` 的关联键，复用写入时的来源归属判定，不读入额外来源正文。对历史已确认的范围，仅检验当时声明是否仍适用于本案，扩员不扩大原 `whole_case`，也不因新增成员要求重新声明。引用已失效或无法核实的修订仍可查，冻结具体缺口。当前修订设 `usable_feedback=false`，已采用修订按各自身份独立核验，失效时将对应 `citation_roles` 记为 `execution_receipt`。两条路径都从 `selected_refs` 的人工陈述、`baseline_model_view` 和 `baseline_evidence_index` 排除失效项，周期比较仍只取有效当前修订，不能只裁掉来源继续给模型。保留历史 C1、确认原文和修订，不回写、不自动撤销采用。新有效反馈或原有效反馈退出时沿现有 H 变化规则在下次检查比较一次，纯管理编辑不单独启动调查。

**P1-04 验收**　扩展 `test_socai2_human_tasks.py`、`test_socai2_baseline_context.py` 和 `test_socai2_case_update_http_pg.py`。移出来源成员后，分别只改正文、只改范围、撤回再完成、混合多个来源中一项失效。确保用合法新范围单独验证来源拒绝。再核替换为合法引用、同案历史工件、仅改负责人、原成功重放、过期版本、整案后续扩员以及当前修订已更正但被采用的旧修订来源失效。对照任务详情、修订、活动、C1 与下一轮输入，验证失效历史可查但不可引用。

## 分步证据和交付边界

- 实施前对本 change 做 OpenSpec 严格校验。每步复用上述测试的相关用例，使用独立批次，先让新断言捕获原缺陷，再保存修正后的相同业务条件对照。[原审计探针](../../../docs/operations/evidence/investigation-independent-audit-20261212-01/probes/)只作定位，不修改其预期或覆盖旧失败。
- 每步保留输入结构、前置状态、实际路径、拒绝或成功结果、存储与 HTTP 读回、应不变字段及未验边界。证据区分隔离替身、真实 PostgreSQL、HTTP 和真实模型。仓库只放非私密记录，原始材料留受控位置。涉及实际调查快照时按项目约定核对 4177，保持旧批次。
- 四项分步通过后，用一条贯通的正常链核对 I 终结、Case 跟随与冻结、移动后的成员和 H 适用性、下一次检查以及旧 Run 读回。更新交接，交由未参与实施者复审。未验链路单列，不能因文档校验或单步通过就勾选整体完成。
