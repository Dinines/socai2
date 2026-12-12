# socai2 调查流程独立审计

2026-12-12 · 本机 `V1.1` · 基准提交 `1ec106d94843e5eb098446465de05ab8991ea610`

**结论为本轮审计未通过。** 当前实现中，事件选入范围可以越过实际分析覆盖进入 Case，特定终结失败又会被当作没有事件材料。成员移动和人工反馈重新确认也存在与实际归属不一致的路径。建议先处理下表前四项，再依据同一输入核对保存和重读。审计不改动业务实现、原始证据或发布状态。

本轮检查实际工作树，包含已有未提交文件。开始时 `git status --short` 有 846 条，含未跟踪目录，不能仅按提交号还原。[35 个关键源文件的散列](sources.sha256)供核对。没有读取站点业务表、连接现场、投递消息或发起模型请求。下文只判本地代码在已列条件下的行为，不推断发生频率和模型结论正确率。

| 顺序 | 优先级 | 对业务的影响 | 本次证据 |
| --- | --- | --- | --- |
| 01 | P1 | 事件未分析的告警被关联到摘要和结论，影响 Case 主分析输入 | 模型返回结构校验、实际覆盖计算、C3 请求装配 |
| 02 | P1 | 特定事件失败已本地终结，Case 仍可能漏跟新增成员 | 真实失败回执构造、来源校验、冻结与变化比较 |
| 03 | P1 | 同串移动称已移出，成员仍在源案，范围版本被抬高 | 内存 SQL 写入、回执、成员重读 |
| 04 | P1 | 重新确认人工结论时可沿用已移出成员的材料 | 内存 SQL 写入、版本重读和 C1 资格判断 |
| 05 | P2 | 引用错成员已诊断，正式支持引用仍保留该关联 | 模型返回结构校验、结果投影、发布前引用校验 |
| 06 | P2 | 接收案结案会阻止同串开放旧案纯移除 | 内存 SQL 与接收案开放对照 |
| 07 | P2 | 配置容量可能超过全案输出合同 | 配置类、生成 Schema 和接收器 |
| 08 | P2 | 中断恢复后同一事件的 Run 和诊断显示不同执行状态 | 内存语句替身、恢复函数和阶段读取器 |
| 09 | P2 | 无异常通知的队列项丢失可让已受理任务长期等待 | SQLite、队列替身、调度轮询与全量补投对照 |

P1 表示能直接改变调查归属、遗漏应处理的输入或错误确认业务操作。P2 表示有条件的阻断、来源解释或状态一致性问题。另有一项跨事务风险和四项设计、交接差异，列在后文，未计入上述九项。

## 1. 从需求追至读回

范围依据[需求矩阵的告警与调查部分](../../../../docs/requirements/socai2-requirements-matrix-20261022.md#333-攻击链构建与调查)、[服务端范围](../../../../docs/operations/alert-processing-scope.md)、[产品规则 D01–D07](../../../../docs/design/investigation-product-decisions.md)和[前后端交接](../../../../FRONTEND_BACKEND_HANDOFF.md)。实际行为以当前入口为起点，分别对照[主调查数据规格](../../../../openspec/changes/complete-socai2-investigation-chain/specs/socai2-investigation-data/spec.md)、[工作台规格](../../../../openspec/changes/complete-socai2-investigation-chain/specs/socai2-case-investigation-workspace/spec.md)和[流式调度规格](../../../../openspec/changes/schedule-streaming-investigation-updates/specs/investigation-update-scheduling/spec.md)。以下文件简称默认相对于 [services/api/app/socai2](../../../../services/api/app/socai2/)。

| 业务步骤 | 设计中的关键约束 | 追踪的实现、读回及边界 |
| --- | --- | --- |
| 入湖、选告警、归并 | 确认已提交的接收结果，重放不重复登记，材料与归并来源可追溯 | [入站](../../../../services/fusion/app/services/lake_ingress.py)、[交付](../../../../services/fusion/app/services/lake_alert_delivery.py)、[Fusion 写入](../../../../services/fusion/app/services/socai2_sink.py#L105) 与 [首轮登记](../../../../services/fusion/app/services/socai2_analysis_tasks.py#L24)。新告警登记 A，新事件另登记 I。验到结构、重复及失败分支，未做真实消息与数据库提交对账。 |
| 受理、领取与重试 | 受理、尝试、实际 Run 分开。相同操作重放，领取时复核材料，未知远端结果保留 | [受理](../../../../services/api/app/socai2/analysis_task_store.py#L60) → [调度](../../../../services/api/app/socai2/analysis_dispatcher.py#L91) → [任务读取](../../../../services/api/app/socai2/analysis_tasks.py)。任务可以暂时没有 Run。异常恢复和待投递的一致性见 08、09。 |
| A 单告警 | 仅取本告警业务事实，工具状态与正文分开，发布核对冻结输入 | [A 执行](../../../../services/api/app/socai2/alert_basic_executor.py#L67) → [分诊入库](../../../../services/api/app/socai2/stage_results.py#L290) → [告警详情](../../../../services/api/app/socai2/page_reader.py#L94)。已采用 A 才可能按配置进入 [历史知识同步](../../../../services/api/app/socai2/knowledge_sync.py#L53)。验证了边界和同步替身，未核线上模型与向量库。 |
| I 事件 | 冻结最近选入成员，区分全部成员、选入集合、已分析集合和待核成员 | [输入与覆盖](../../../../services/api/app/socai2/incident_inputs.py#L46) → [签收](../../../../services/api/app/socai2/ai_stage_delivery.py#L106) → [诊断写入](../../../../services/api/app/socai2/stage_results.py#L328) → [采用诊断与最近尝试](../../../../services/api/app/socai2/page_reader.py#L182)。覆盖在 I 已有明确计算，传到 Case 时出现 01、02、05。 |
| 建案、显式关联、移动、溢出 | 首案由用户创建，整事件按全部成员分配。同串去重、按当前接收案续建，单告警不自动跟随事件 | [操作](../../../../services/api/app/socai2/case_relations.py#L35) → [分配](../../../../services/api/app/socai2/case_allocation.py#L138) → [续建关系](../../../../services/api/app/socai2/case_relationship_reader.py#L16)。手动移动和纯移除均经过新增分配，见 03、06、07。 |
| C1 冻结、C2 背景 | 本轮开始固定源成员、前序、人工版本和问题。历史、方法、技术说明有不同用途 | [准备](../../../../services/api/app/socai2/analysis_case_executor.py#L129)、[冻结](../../../../services/api/app/socai2/baseline_context.py#L201)、[适用性](../../../../services/api/app/socai2/knowledge_applicability.py#L32)、[知识选材](../../../../services/api/app/socai2/knowledge_model_input.py#L80)。核查了冲突排除、题目与成员范围，未评价检索相关性。 |
| C3 主分析、C4 按题取证和 Deep、C5 图、C6 收尾 | 来源角色不可扩大，按既有绑定执行，失败与业务结论分开 | [执行顺序](../../../../services/api/app/socai2/baseline_executor.py#L91) → [C3 输入](../../../../services/api/app/socai2/case_input_text.py#L221) → [补查调度](../../../../services/api/app/socai2/baseline_dispatch.py#L60) → [图](../../../../services/api/app/socai2/baseline_graph.py#L19) → [最终交付](../../../../services/api/app/socai2/case_c6_delivery.py#L107)。C3 输入实证见 01。C4 和历史输入部分回归失败。图仅追踪接线。 |
| 保存、自动采用、显式采用 | 保留每轮真实交付，检查版本、覆盖、新鲜度及更新的人工选择 | [发布](../../../../services/api/app/socai2/baseline_store.py#L466)、[自动采用](../../../../services/api/migrations/125_socai2_baseline_input_freshness.sql#L66)、[人工采用](../../../../services/api/app/socai2/case_adoption.py#L47)、[系统收尾](../../../../services/api/app/socai2/baseline_closing.py#L35)。有效部分结果的自动采用与人工全员覆盖规则不同，主规格第 861 行允许这种差异。未将差异列为故障。 |
| H 反馈、续查、结案、重开 | 任务版本不可回写，适用性随当前成员复核。结案保留人工任务，重开本身不发起分析 | [H 写入](../../../../services/api/app/socai2/human_task_service.py#L81)、原题定位（审计时工作区的 `services/api/app/socai2/case_question_continuation.py`，另批交付）、[结案条件](../../../../services/api/app/socai2/case_management.py#L16)、[交班筛选](../../../../services/api/app/socai2/case_reader.py#L104)。重新确认的来源问题见 04。 |
| 产品取数与内部查阅 | 当前采用、最近尝试、历史来源、缺失和未知分别展示 | [独立 HTTP 路由](../../../../services/api/investigation_http/external_routes/)、[Case 详情](../../../../services/api/app/socai2/case_reader.py#L247)、4177 采用依据（审计时工作区的 `docs/operations/processing_audit_assessment.py`，另批交付）。验到部分进程内 HTTP、读取投影和渲染函数，未做浏览器、平台代理或现场端到端验证。 |

## 2. 已复现的业务问题

### 01 · 事件摘要和结论错误关联未分析成员

[流式规格 74–83](../../../../openspec/changes/schedule-streaming-investigation-updates/specs/investigation-update-scheduling/spec.md#L74)要求保留原选入范围，概要和结论只关联实际覆盖与 Case 的交集。

[合成复现](probes/incident_scope.py)让 I 选入两名成员，其中一名待核但已分析，另一名明确未分析。返回通过候选 Schema。正式覆盖只含前者且交付为部分，阶段结构却完整。让 Case 仅含后者，调用真实 C3 装配后，摘要和结论仍出现在对应成员的来源映射及模型可见消息中。

- [事件材料投影](../../../../services/api/app/socai2/case_incident_material.py#L136)在结论可用时直接取选入集合。同一函数的业务判定却按成员状态过滤。第 222–227 行把前者与本案取交集。
- [输入分支](../../../../services/api/app/socai2/case_input_text.py#L221)优先消费新材料后直接继续，跳过下面已有的 `case_covered_alert_ids` 校验。不能靠旧分支测试证明新路径正确。
- 修复时分别保存原选入范围和可关联范围。没有有效交集时保留缺口和其他独立材料。验收应同时核对 I 正式覆盖、C1 冻结、C3 正文及来源映射，保留跨成员发现原范围。未推断模型因此必然改判。

### 02 · 有效失败回执不能驱动 Case 跟随

[流式规格 150–168](../../../../openspec/changes/schedule-streaming-investigation-updates/specs/investigation-update-scheduling/spec.md#L150)允许已终结的不可用 I 作为变化信号。当前输入仍待重试时需继续等待。

[合成复现](probes/incident_failure.py)调用真实 `save_input_rejection` 并校验原件，得到合法的 `none` 回执。它没有正常解析才有的两个字段。将同一结构送入冻结函数，无响应索引和直接给失败原件两条路径均被判无效。只在内存对照中提供解析索引后，冻结能识别空交付。

- [异常写入](../../../../services/api/app/socai2/ai_delivery_store.py#L98)保留错误与原件。[读取 SQL](../../../../services/api/app/socai2/case_incident_material.py#L27)要求 `received_analysis` 和 `citation_review`，第 188–205 行再次强制读取解析关联。
- [自动跟随](../../../../services/api/app/socai2/case_update_scanner.py#L41)过滤缺材料事件，[变化比较](../../../../services/api/app/socai2/case_update_inputs.py#L73)忽略该事件。当前输入没有可替代的有效 I、没有独立触发时，新增成员可能长期不进活跃 Case。带正常解析索引的空交付仍可能通过。
- 另有静态发现。[容量预检](../../../../services/api/app/socai2/incident_diagnosis_executor.py#L119)保存请求后可直接停止，取材 SQL 依赖的阶段交付行也可能不存在。该路径未做真实超限运行。
- 修复时按终结类型核对任务、尝试、Run、输入和原件，允许只传递缺口与变化依据。验收要证明等待重试不触发，终结后同输入仅触发一次，旧输入不能代用，同输入已有的有效诊断不会被空内容冲掉。

### 03 · 同串移动把告警加回了源案

[移动合同](../../../../docs/integration/case-allocation-http.md#L18)承诺返回实际移出和实际接收，[范围版本定义](../../../../services/api/migrations/123_socai2_page_data_model.sql#L534)限定在真实成员变化时递增。

[内存 SQL 复现](probes/case_members.py)使用一串两案，源案正是当前接收案，显式目标是较早一案。[移动实现](../../../../services/api/app/socai2/case_relations.py#L91)只比较显式 ID，先移除。[分配器](../../../../services/api/app/socai2/case_allocation.py#L125)随后按串指针清除排除、把成员填回刚腾出的源案。两案最终成员集合均未变化，回执仍报告移出和移动成功，源案范围版本增加两次。该版本变化还可能触发[已有判断过时检查](../../../../services/api/migrations/125_socai2_baseline_input_freshness.sql#L45)。

应在锁定后解析实际去向，再决定是否允许移动。实际目标等于源案时明确拒绝或报无变化。复验需比较操作前后两案成员、排除记录、版本、回执及同键重放，另保留跨独立案件的正常移动。

### 04 · 人工反馈重新确认可绕过来源复核

[人工任务规格 889–903](../../../../openspec/changes/complete-socai2-investigation-chain/specs/socai2-investigation-data/spec.md#L889)要求校验同案来源，同时保留仅改元数据时的历史确认。

[内存 SQL 复现](probes/human_sources.py)先完成两名成员的任务并引用其中一名的材料，随后移出被引用成员。按剩余范围新建同样任务会被拒绝。仅改标题能保留历史确认且 C1 判原范围不适用。编辑原任务、改成剩余成员范围并保留原引用时，新版本却能完成并通过 C1 的人工陈述资格检查。

[写入第 113–132 行](../../../../services/api/app/socai2/human_task_service.py#L113)用引用列表是否变化决定是否重验来源，改变结论范围时也会复用旧引用。[C1](../../../../services/api/app/socai2/baseline_context.py#L21)只检查完成状态、正文和声明范围。尚未证明模型看到了被移出成员的正文。

应仅对纯元数据编辑沿用原确认。重新完成、改正文、改范围或改引用时按同一事务内的现有成员重新校验来源。旧版本和旧 Run 保持可追溯。

### 05 · 成员不匹配的引用仍进入正式支持字段

[流式规格第 443 行](../../../../openspec/changes/schedule-streaming-investigation-updates/specs/investigation-update-scheduling/spec.md#L443)要求保留原判断，非法引用不得形成有效证据绑定。[离线复现的第二段](probes/incident_scope.py#L138)构造一名成员只引用另一名成员的标签，返回符合模型 Schema。系统记录 `source_scope_diagnostic`，随后仍把错配引用放入该成员的 `findings[].support`，并通过 `validate_refs`。

[引用解析](../../../../services/api/app/socai2/ai_stage_delivery.py#L72)记录错配后返回全部已知来源。[正式投影](../../../../services/api/app/socai2/ai_stage_delivery.py#L92)将这些来源作为支持项，[发布前检查](../../../../services/api/app/socai2/stage_results.py#L96)分别核对路径、角色和成员是否属于本次输入，没有逐项复核两者的归属关系。[读取器](../../../../services/api/app/socai2/stage_reader.py#L88)直接返回保存的诊断。未证明下游将该条目当作独立观察，也未实际写入 PostgreSQL。

建议保留原答、声明范围、诊断和合法引用，仅从派生的有效支持关系中隔离明确错配项。验收既要确认错配未作为有效支持，也要确认跨成员合法引用及原业务判断未被删除。

### 06 · 接收案结案连带阻止开放旧案纯移除

[替换合同](../../../../docs/integration/case-allocation-http.md#L17)允许空数组清空当前案。[替换实现](../../../../services/api/app/socai2/case_relations.py#L71)在移除后无条件调用分配器。[分配器](../../../../services/api/app/socai2/case_allocation.py#L138)在判断有无新增前就检查接收案开放状态。

[同串对照](probes/case_members.py)中，被操作旧案保持开放。接收案已结案时，空数组请求报 `resolved_case_scope_policy_not_enabled`，回滚后成员未变。接收案开放时相同操作可以完成。应把纯移除与新增分开，仅新增、转交或需要变更接收关系时检查相应接收案。复验旧案范围和排除记录，确认接收案无变化、无额外任务。

### 07 · 容量配置与全案输出上限不一致

[容量配置](../../../../services/api/app/socai2/case_allocation_policy.py#L17)仅规定正整数。[整事件分配](../../../../services/api/app/socai2/case_allocation.py#L174)按配置填充，不受手工 ID 请求数组长度直接约束。与此同时，[分析成员](../../../../services/api/app/socai2/baseline_analysis_contract.py#L94)与[结论成员](../../../../services/api/app/socai2/baseline_delivery_contract.py#L23)上限均为 200。

[边界断言](probes/case_members.py)验证配置类允许 201，结论模型拒绝 201 个成员。只要实际案量超过该上限，现有结构就无法表达完整逐成员结果。**未发现或假定现场使用了该设置**。建议在站点配置校验时核对全案合同上限，超出时明确阻止不兼容配置，保留正常续建路径。切勿静默裁掉成员。

### 08 · 异常中断恢复留下仍在运行的诊断

[I 开始时](../../../../services/api/app/socai2/stage_results.py#L194)创建运行中的诊断。[正常停止](../../../../services/api/app/socai2/incident_diagnosis_executor.py#L59)会同步处理步骤、Run 和诊断。若执行进程在中途退出且无本地完成回执，[重启入口](../../../../services/api/app/socai2/analysis_dispatcher.py#L75)调用的[中断处理](../../../../services/api/app/socai2/analysis_dispatch_store.py#L170)只更新 Run、尝试、任务和主体停止状态。

[模拟单行写入并调用真实读取器](probes/interrupted_run.py)可得到本地任务失败、尝试中断、Run 未知、诊断和步骤仍为运行中。验证的是写入目标和读取映射，未模拟真实进程退出或数据库触发器。没有证据表明这会继续占用调度名额。建议同事务核对归属，只收尾该 Run 尚未结束的诊断和步骤，保留未知结果、空结束时间和已结束原件。

### 09 · 队列丢项后常规补投看不到已标记任务

[入队标记](../../../../services/api/app/socai2/analysis_dispatch_store.py#L27)写入后，常规补投只选未标记项。[调度器](../../../../services/api/app/socai2/analysis_dispatcher.py#L214)启动补投结束后，只有捕获相关异常等条件才重新打开全量补投。

[离线对照](probes/queue_loss.py)在两次正常轮询间模拟丢失队列项，保持依赖探测正常。连续三轮没有重新选到该任务，持久状态仍为受理。显式恢复全量补投后能重新入队。触发条件是排队项消失且调度器没有观察到异常。未核验部署中的 Redis 是否会发生这种情况。建议在已有补投逻辑内有界核对长期等待的任务，仍按主体占用和重试期限决定能否执行。

## 3. 静态风险与设计差异

**自动跟随有跨事务检查间隔。** [扫描](../../../../services/api/app/socai2/case_update_scanner.py#L28)在只读事务核当前 I 终结材料，之后仅传递事件 ID。[写入事务](../../../../services/api/app/socai2/case_relations.py#L131)重取全量成员并锁事件复核接收者，没有再次核同一输入的终结资格。若两次读取间事件又增加了会改变 I 输入的成员，写入端可能沿用前一版资格提前扩员乃至续建。这里的依据是控制流，未以并发 PostgreSQL 复现。建议在分配前比较当前输入身份，变化时重新判断本轮资格。不要把全量分配缩小成 I 选入集合。

| 主题 | 两端的差异 | 本次判断 |
| --- | --- | --- |
| 未知执行是否占槽 | [主规格第 769 行](../../../../openspec/changes/complete-socai2-investigation-chain/specs/socai2-investigation-data/spec.md#L769)和第 977 行仍称 unknown 占槽，[流式规格第 310 行](../../../../openspec/changes/schedule-streaming-investigation-updates/specs/investigation-update-scheduling/spec.md#L310)区分本地结束和远端未知 | [业务判断](../../../../services/api/app/socai2/analysis_task_store.py#L20)与结案入口按本地活动状态处理。应标明旧规则适用版本，避免把 08 误修为重新占槽。 |
| 无变化时是否存在尝试 | [早期条款](../../../../openspec/changes/schedule-streaming-investigation-updates/specs/investigation-update-scheduling/spec.md#L245)写无尝试，[准备完成逻辑](../../../../services/api/app/socai2/analysis_task_store.py#L186)保存已结束的准备尝试 | 按[任务时间交接](../../../../docs/integration/analysis-tasks-http.md)区分准备、Run 和模型调用。不要根据尝试数计算模型次数。 |
| 自动窗口 | [流式规格第 195 行](../../../../openspec/changes/schedule-streaming-investigation-updates/specs/investigation-update-scheduling/spec.md#L195)要求分别读取事件与 Case 窗口，[策略类](../../../../services/api/app/socai2/analysis_task_policy.py#L11)分开检查间隔但共用自动期限 | [主体判断](../../../../services/api/app/socai2/analysis_task_store.py#L122)与[接收判断](../../../../services/api/app/socai2/case_relationship_reader.py#L38)使用同一字段。期限相同时未据此判定执行异常，无法独立配置两个期限。 |
| 采用时存在排队分析 | [预览](../../../../services/api/app/socai2/case_adoption.py#L80)把 `unfinished_analysis_tasks` 纳入确认和摘要，[交接说明](../../../../docs/integration/result-adoption-http.md#L11)只列人工任务与 Run，[活动写入](../../../../services/api/app/socai2/case_adoption.py#L157)也只保存后两组清单 | 只有排队分析时也可能需要确认。建议交接列齐三类，活动记录保留当时的分析任务身份。后端已复核确认，不能据此声称可绕过确认。 |

## 4. 证据和未通过项

[复核说明及测试清单](verification.md)记录同一批检查范围、命令和分类。两个 OpenSpec change 严格校验通过。定向既有测试 **433 项通过，15 项失败**，另有六个专门复现问题的脚本，二者分开计数。未以通过数推断全链成功。

修复建议先做 **01**，沿同一事件输入对照 I 的正式覆盖、C1 和 C3 来源，再核 Deep、C6 及读回是否保持同一范围。之后分别处理 02 的终结信号、03 的真实去向和 04 的重新确认。每步保留原失败与对照结果。其余问题按触发条件安排。此次没有开展服务改造、远端验收、提交、发布或归档。
