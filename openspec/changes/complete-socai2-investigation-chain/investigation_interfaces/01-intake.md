# 01　告警接收、辨重与单条分诊

[逐函数签名和业务类型](intake.pyi) · [消息字段与约束](../alert-intake-triage-v1.schema.yaml) · [接收判定与验收 A–E](../alert-intake-triage-design-20261212.md)

本节对应[六个模块](README.md#六个模块)中的 01。接入端在收到持久回执后即可结束本次提交。事件关联可先读事实，随后再读分诊和反馈。以下函数为拟议内部接口，每次调用首参均为 `ctx: Context`，表中省略该参数和共同的失败分支 `Failure`。类型详见[共享定义](shared.pyi)和[消息签名](wire.pyi)。

## 接收和回读

接入端调用 `accept_alert(command) → Receipt`。按 [AcceptAlert](../alert-intake-triage-v1.schema.yaml#L31) 严格校验合同和可信范围，依次调用下列四项。调用方构造的 `scope` 必须与接入端绑定一致。范围内的原件出现归属冲突时只返回本次待核原因。

| 调用 | 成功输出及分支 |
| --- | --- |
| `check_delivery(command)` | 以范围、来源、投递键取第一次结果。同一次提交重试直接返回原 `Receipt`。同键异文隔离冲突并返回 `delivery_conflict`。未提交返回 `None`，才读取新原件。 |
| `inspect_report(command)` | 回读受控原件并校验原字节摘要。按来源规则提取身份、修订证明、正文摘要及可追溯的字段，返回 `Inspected`。无法访问原件时报告依赖失败。身份缺失、归属冲突、内容无法解释分别标记待核原因。 |
| `classify_report(report)` | 输出 `Admission`。先处理待核，再对照已存的来源身份、修订号和正文。同版本同文为 `duplicate`，指向历史材料和原首次变化号。不可修订身份异文、同版异文、前版缺失或分叉均为 `held`。允许首版且没有前版声明才 `created`，能证明直接取代当前版才 `revised`。两者预分配新材料身份，实际变化号在写入时确定。 |
| `commit_receipt(report, decision)` | 同一提交内重验投递键、身份与当前前版。冲突时重读重判，不覆盖并发写入。待核和重复只追加接收记录，待核的版本与首次变化号为空。首收或更正同时保存原件引用、观察、前版关系、分组变动、`TriageWork`、紧急检查待办、快照、待发变化与回执。内部调用 `group_key` 与 `append_change`，成功提交后才返回回执。 |

- 成批送入时，`accept_batch(commands) → list[Receipt | Failure]` 先对各条调用 `check_delivery` 和 `inspect_report`。分组检查尚未生效的同一报告同一修订异文，冲突项全标待核，再逐条走分类、提交。已提交的回执保持原样，同键冲突优先。逐条结果按输入位置返回，无法确定整批边界时返回调用失败。
- `recheck_held(receipt_id, command) → Receipt` 核对原待核记录和新投递键，调用 `accept_alert` 重新判定。在接收提交中同时保存前后回执关联。原待核记录保留，不能用该操作绕过投递键冲突。
- `get_receipt(query: GetReceipt) → Receipt` 按原范围、来源和投递键查提交结果。出现 `commit_unknown` 先读取，未查到不能推断一定没写。确认未提交才用原键重试。
- `get_alert(query: GetAlert) → Snapshot` 显式传空变化号取最新，指定序号只取当次快照和完整 `Snapshot.change`。指定版本不存在返回 `not_found`。按快照中的 `facts_ref` 调用 `get_observations(facts_ref) → list[Evidence]` 读取当版观察和检测声明，逐条保留对象、时间、角色及原始路径。

## 分组和统计

| 调用 | 如何使用 |
| --- | --- |
| `group_key(occurred_at, facts) → GroupKey 或 None` | 在可信范围内，按配置的规则版本、时区、左闭右开窗口和标准化匹配字段得到组键。关闭归并、时间或关键字段缺失时单独保留。配置无效时记录失败并保留告警事实，不能换用其他规则。 |
| `regroup_alert(expected, rule_ref) → Snapshot` | 独立调整分组时先按 `expected` 读取并核对当前版，再调 `group_key`。关系变化时同一提交移出旧组、加入新组并调用 `append_change` 记 `regrouped`。关系相同直接返回现有快照。材料更正时相同的关系操作随 `revised` 一起提交，不多发一次变化。 |
| `get_group(group_id, as_of) → GroupView` | 展开当时有效的成员版本、首末活动时间和例外。最高风险只取可用分数并注明成员。分组不决定事件归属，也不把判断复制给其他成员。 |
| `group_counts(rule_ref, start, end, as_of) → GroupCounts` | 按同一有效告警范围、规则和统计时点分别统计投递、告警、非空组和未入组数。每条至多归一个展示组。按[归并公式](../alert-intake-triage-design-20261212.md#L58)计算比例，零分母留空。实际行为次数缺独立证据时留空。 |

## 先看紧急风险，再准备分诊

接收提交后，通知、分诊和变化投递分别领取持久待办。先完成紧急条件的检查，不等待可选历史查询、模型或外部通知回执。调度调用 `notify_urgent(snapshot) → list[Ack]`，按告警、材料、规则逐项去重，保留通知目标和执行回执。没有命中返回空列表。通知结果未知时保留待核，不重复发送。

调度调用 `prepare_triage(work: TriageWork) → TriageJob`。先按工作所指的 `source` 读 `get_alert`、`get_observations`，确认当前有效材料。已被取代的工作标记 `stale_basis`，不启动旧材料的调用。对仍有效的材料按准备时点读适用反馈和已知上下文。

| 顺序 | 调用和输出 | 使用边界 |
| --- | --- | --- |
| 1 | `collect_context(snapshot, facts) → list[Background]` | 按配置取能影响解释的资产、漏洞、情报和适用人工意见。每个来源分别保留查询状态、结果与回执。可选来源失败保留缺口。 |
| 2 | `plan_history(snapshot, facts) → FindHistory 或 None` | 用可比较的实体或行为及活动区间形成查询，`as_of` 固定为本轮准备时点，默认以本次发生时间作区间上界。缺条件时不扩大检索。 |
| 3 | `history_for_triage(work, query) → HistoryPage` | 有条件才调用 `history.find_history(ctx, query)`。校验范围、查询键、版本和当时可知性，排除自身所有版本。无条件时以本次工作登记的查询键记录 `not_queried`。可选查询失败或结果未知分别留存 `failed`、`unknown`，保留部分覆盖与已查无匹配的区别。越界结果不得入模。 |
| 4 | `history.expand_hit(ctx, query_id, hit) → HistoryDetail` | 只展开同一查询中与本条相关的命中。对照观察、历史判断和处置效果分列。无法核对或已撤回的判断不沿用，展开缺口单独记录，原查询页不改。 |
| 5 | `freeze_job(basis) → TriageJob` | 将上述结果、材料与人工修订、证据和策略版本绑定到 `basis_ref`，与作业、派发记录同时保存。重复领取同一工作复用作业，回放不重查历史。 |

## 模型调用和签收

执行端调用 `run_triage(job: TriageJob) → TriageResult`。先查该作业是否已执行，最后按尝试编号独立留存原答、可用单元、质量和采用结果。

| 顺序 | 调用和输出 | 成功与失败分别怎么走 |
| --- | --- | --- |
| 1 | `begin_attempt(job) → Attempt 或 TriageResult` | 有结果直接返回。已有在途或执行未知的尝试先核对，不发第二次。新尝试核对冻结依据，登记 `run_id`、作业和顺序，之后才能调用模型。 |
| 2 | `build_triage_input(attempt) → Prepared` | 选择当前观察、检测说明、相关上下文、历史对照和缺口。通过 `shared.resolve_evidence(ctx, ref)` 核对引用，建立本轮别名表。去掉重复背景后仍放不下必要材料时返回 `over_budget`，转第 5 步记未发送及待核项。 |
| 3 | `call_triage_model(attempt, prepared) → Reply` | 将[任务指令](../alert-intake-triage-design-20261212.md#L154)、`ModelInput` 和 `ModelAnswer` 输出约束发送给选定模型。后台固定请求与发送状态，保存原答及实际用量引用。调用失败或无法确认执行结果直接转第 5 步。 |
| 4 | `check_triage_reply(attempt, prepared, reply) → Checked` | 从原答分单元核对格式、引用、来源角色、对象范围和正文支持。保留全部拒收路径。逐个调用 `check_mapping(prepared, mapping) → list[EvidenceRef]`。得到可用判断后调用 `derive_factors` 和 `score_alert`，评分暂不可用不抹掉原答。 |
| 5 | `finish_attempt(attempt, result, factors, risk) → TriageResult` | 在一次提交内保存尝试、审计、判断与证据反向引用。重验材料、采用的上下文和反馈、策略及已采用轮次。通过采用检查才写当前判断，调 `append_change` 发 `assessed`，同次风险和问题修订一并保存。旧答只保存当时结果，依据不可核对时标记未核对。 |

`ModelInput` 仅含可见业务字段、角色和证据短号。字段保留原有的零值、否定值、有意义的空列表和未知项。查询只给业务结果及必要状态，未查询只列工具名和未查询。租户、作业、投递、原件定位、查询计划及执行日志留在后台。

`ModelAnswer` 的核心 `Decision` 给出判定、理由、非空证据编号及可空的模型自评。自评必须在 0 到 1 之间。确定性判断要求适用的直接观察或人工依据，历史对照不能补足当前证明。`needs_review` 仍需给出有出处的理由。核实建议按问题列动作、理由与本轮编号。映射的战术和技术至少一项存在，按冻结词表核关系和行为依据。明确没有映射保留空列表，整项不可用留空，个别错误仅拒收该项。

执行结果分完整、部分、失败、未知和未发送。独立有效部分可以保存，核心无效不发布。失败、未知和未发送没有 `assessment_ref`。按 `get_attempt(query: GetAttempt) → TriageResult` 读取指定作业及尝试。若保存结果未知，先凭预登记编号查回，不因 `not_found` 重发。按 `get_assessment(assessment_ref) → Assessment` 读指定判断、别名、词表与分项引用。执行完整、证据充足、质量通过和被采用分别记录。

## 评分、反馈和待核事项

| 调用 | 结果和约束 |
| --- | --- |
| `derive_factors(basis, checked) → Factors` | 按独立来源去重，记录直接观察、佐证、冲突及来源质量，计算可信度。误报可能的正反理由另列。资产、漏洞、情报和异常度按配置取值。可不依赖模型单独计算，缺失不补零。 |
| `score_alert(factors, policy_ref) → Risk` | 按[权重与最低覆盖要求](../alert-intake-triage-design-20261212.md#L185)计算。未计算、缺策略、缺必要依据、已评分分别为 `pending`、`unconfigured`、`insufficient`、`scored`。仅已评分有分数和等级，比较用未舍入分。 |
| `rescore_alert(expected, basis_ref) → Snapshot` | 读冻结依据及仍适用的判断，重新调用分项和评分函数，核对当前版后独立保存 `rescored`。用 `get_factors(factors_ref) → Factors` 读取分项、来源和缺项依据。 |
| `prioritize_alerts(changes) → PriorityView` | 按变化号读取各告警指定快照，每条只取一版。紧急优先，其余已评分按风险降序、接收时间和告警编号排序。未评分单列待核。 |
| `record_feedback(expected, feedback) → Snapshot` | 以可信人员和请求键提交确认、更正或撤回，核对材料、原判断和前一反馈。引用经核对后另存人工版本，随 `feedback` 变化写入，并处理受影响判断的时效。用 `get_feedback(feedback_ref) → Feedback` 读原版，不改模型原答。 |
| `save_review(expected, review) → Snapshot` | 新增、补证、解决和重开沿同一问题编号追加修订，保存前版、范围、依据、已核、缺口与下一步。单独变化发 `review_updated`，与分诊同次产生只写入该次快照。`get_review(review_ref) → Review` 只读该修订。 |
| `assign_review(question, assignee_ref) → Ack` | 在稳定问题编号下直接分配或取消分配。无需认领。只换人不修改业务修订，不重新评分。 |
| `invalidate_basis(withdrawn) → list[AlertChanged]` | 沿原版本路径反查依赖。逐条核对当前判断、评分和未决问题，过期判断保留旧版，失效评分退出当前快照，必要时登记复诊。独立变化用 `invalidated`，已随材料更正或反馈一并提交的同一影响不重复发布。 |

## 变化交给两个独立消费者

按[历史引用与撤回约定](02-history.md)，采用判断时调用 `history.register_uses(ctx, uses) → Ack`，区分对照、支持和反证。更正材料或撤回原依据时，用原变化号对应的唯一标识调用 `history.invalidate_uses(ctx, event_id, withdrawn, reason_ref) → Impact`。两者都与结果同时保存或在同一提交中登记待处理事项。收到历史模块返回的影响时，对撤回项逐一调用 `invalidate_basis`。同一来源版本的同一次撤回只处理一次。

- `append_change(previous_no, snapshot) → AlertChanged` 仅由上述写操作在其提交内调用。检查当前序号与预期相同，新序号连续且首次为 1。材料更正必须指向紧邻前版，其余原因不填前版。将快照、当前指针、原通知及两个消费者的待发记录一并保存。重复业务请求复用已提交结果，过期写入拒绝并回读。
- 提交后分别调用 `publish_alert_change(change, target) → Ack`，目标为 `history` 或 `incidents`。同一份变化分别交给 `history.index_alert(ctx, change)` 与 `incidents.consume_alert(ctx, change)`。某一路未确认只保留该路待办。重投沿用原变化身份，已确认的另一路独立推进。
- 消费者按本地已处理位置调用 `get_alert` 补齐缺失序号，依次读取原通知及材料。遇到更正先检查旧依据，再核对新对象。无法取得中间版时保留缺口。完成本地写入才推进位置。告警评分不直接创建调查。

## 01 的记忆边界与连续位置（设计）

- **来源归属。** 按可信范围、来源和投递键留回执，按来源记录键与修订关系定位材料版本。保留身份规则版、原件引用及校验值、发生与接收时间。下游用 `Version` 和字段路径回查，分诊、反馈各引当时版本。来源或前版不明先保留待核回执。
- **处理进度。** 接入端把来源流、分区、代次和位置关联到回执，作为内部记录。按同一分区同一代次分别记录已提交的连续接收位置 `received`、事件办理位置 `routed` 和历史索引位置 `indexed`。单条告警的 `change_no` 只用于补读该告警。缺号、换代衔接不明或位置未知时记缺口，已接收但归属待核的记录另列 `unresolved_refs`。
- **更正与读回。** 用 `get_receipt → get_alert → get_observations` 还原指定版。更正沿 [`apply_field_change`](memory.pyi) 传递被替代字段与新增依据，未改字段保留原引用。用 `read_processing_cut(ctx, domain_ref, include_history)` 查相关来源各自处理到哪里。历史索引滞后只限制历史对照，不能据此跳过尚未确定归属的相关告警。
