# 调查模型失败后的业务去向

第 4 步沿[前一步的八种模型请求](model-call-input-audit-20261203.md)核对一次调用出错后，系统能保住哪些证据、调查能走到哪里、分析员从哪个入口可以接手。当前已有三种有不同用途的机制：保存已收到且通过校验的独立单元，C3 在限定条件下补一次缺节，有确定依据时由任务调度器安排新的尝试。产品当前的主要缺口在已保存材料如何传给下一环节、如何从业务入口读回。

## 先判断这次调用发生了什么

| 实际情况 | 现有处理 | 操作人下一步能依据什么 |
| --- | --- | --- |
| 组包、配置、预算或容量预检未通过 | 可在创建模型步骤前结束；创建步骤后又被发送前 guard 拒绝的路径有未派发回执。实际请求、原答、usage 各自反映能确认到哪一步 | 按阶段原因修正输入或运行条件。缺少模型步骤时，从阶段原因定位；不能要求每一种预检失败都有模型响应工件 |
| 有证据确认未发送，且依赖暂时不可用 | 记录发送事实、失败分类和本地结束。任务级重试还需允许重试的错误、次数、时间、主体状态等条件；间隔及适用的 Retry-After 一并检查 | 在任务详情查看是否已排入等待及下次时间。模型阶段的一张“未发送”回执本身没有授权重试所有步骤 |
| 已收到 HTTP 响应，信封无效或供应方明确拒绝 | 可确认请求已发送；记录失败和收件情况。无可接收的回答时不形成业务结论。被明确拒绝处理和远端用量未知各有自己的记录 | 从 Run 步骤看错误及其原件引用；修正协议/配置后按业务入口另行发起。格式错误不触发通用第二问 |
| 读超时、断连、取消，或提交结果无法确认 | 派发事实可为未知；对有 HTTP 证据的请求仍可能出现执行结果未知。已证实本地结束的回执允许部分 Case 流程继续收口。无法确认结束时保留在途或未知；成本未知时保留原请求预算依据 | 查同一 Run 的步骤、结束回执与已保存工件；不重放状态未知的请求。Case 仍有未知步骤时可留本地报告，不能发布这轮可采用的模型结果 |
| 回答已到，仅部分字段完整有效 | A、I、C3、Deep、C6 的接收规则不同。完整字段可独立保留；执行下一项查询、形成全案结论各有自己的门槛 | 同时读已交付单元、未交付项和可用范围，再决定是继续查某个问题、查看报告还是人工判断 |
| 回答结构合法，依据不足或引用质量有问题 | 可形成待复核判断；若属于可记录的引用质量问题，也可能保留模型原有判断和状态，再附加质量记录。现有测试覆盖了 Deep 仍保留原 `supported` 状态的情况 | 展示结论时带出有问题的来源与限制，请分析员核对。模型状态、是否有当前指针、人工是否已认可分别读取 |

发送事实可为真、假或未知；远端是否执行、是否有可用输出、本地协程是否结束及是否可再调分别记录。Case 的共享纠错代码要求调用方同时提供审查器并允许纠错，本轮八个入口中可实际识别出的输出补问是 C3 缺节补答。[失败分类与发送事实](../../../services/api/app/socai2/analysis_dispatch_types.py#L54) · [未知步骤的本地回执校验及预算](../../../services/api/app/socai2/baseline_failure.py#L13) · [任务级重试](../../../services/api/app/socai2/analysis_task_store.py#L248) · [共享纠错的触发条件](../../../services/api/app/socai2/baseline_reasoning.py#L332) · [Deep 引用质量用例](../../../services/api/tests/test_socai2_case_citation_quality.py#L135)

A/I 的局部接收另有一个前置条件。供应方即使给了可读正文，若回复协议不合格、usage 缺失或超过预留，执行器在读取业务字段前就会拒绝准入。此时应解释“收到响应，但没有可签收的分析”，同时保留原始回执供查阅。[正文准入顺序](../../../services/api/app/socai2/ai_delivery_store.py#L17) · [协议与预算定向用例](../../../services/api/tests/test_socai2_ai_units.py#L217)

## 八种请求逐次审计

| 请求 | 出错后保存和交付什么 | 调查怎样继续、由谁读取 |
| --- | --- | --- |
| **1. 新告警 A 分诊** | 模型收到回复后，按原文位置签收有效字段。仅有理由可留作分析片段，不能构造分诊结论。有效核心具备而建议等不完整时，可以保存带限制的部分分诊 | 正常路径单次调用；没有有效核心时保留失败历史。已有有效结果能否成为当前分诊由新鲜度和较新结果决定。“待复核”可成为当前分诊状态；自动判为无需升级还要求完整回复、规定判定、建议为空和配置置信度等条件。[单元接收](../../../services/api/app/socai2/ai_stage_delivery.py#L213) · [当前结果与升级条件](../../../services/api/app/socai2/stage_results.py#L339) |
| **2. 事件 I 诊断** | 诊断、成员、发现、问题及独立业务判定/等级意见分别签收。没有足够成员范围的诊断正文可保留，不能发布为有效的全事件诊断。I 启动时会建诊断行，失败行允许只有状态和错误 | 完整交付可仍有待核问题；部分交付也可能有可用核心。事件历史能定位 Run。Case 另行从符合条件的 I 终态工件冻结材料，需独立检查这条交接。[I 执行器](../../../services/api/app/socai2/incident_diagnosis_executor.py#L167) · [交付与待核](../../../services/api/app/socai2/incident_delivery.py#L32) · [Case 冻结入口](../../../services/api/app/socai2/baseline_context.py#L257) |
| **3. Case 初判 C3** | 预检可直接跳过；模型已派后也可能没有可用正文。已闭合且有效的单元可作为局部分析留存。缺少合格问题或绑定的跟进可以保存为材料，可执行路由另行筛选 | 没有初判正文时，具备材料与运行条件的后续步骤仍可建图、进入 C6，使用冻结事实独立综合。读初判阶段需同时读模型执行和交付状态，父阶段可显示已结束而无初判结论。[阶段收口](../../../services/api/app/socai2/baseline_analysis.py#L218) · [C3 单元与可执行路由](../../../services/api/app/socai2/case_c3_delivery.py#L162) · [主流程](../../../services/api/app/socai2/baseline_executor.py#L91) |
| **4. C3 缺节补答** | 仅在可识别的缺节或指定覆盖缺口下考虑一次。策略关闭、预算不足、初次调用状态未知或缺少所需原件时可跳过。补答无效或冲突时，初答的有效单元继续保留 | 补答只填目标单元，可能仍是部分交付。一个已闭合节中个别条目无效，不一定触发补答。查看初答、补答各自的调用状态与错误，汇总状态不总能反映第二次的已知失败。[补答选择与合并](../../../services/api/app/socai2/case_c3_completion_flow.py#L91) · [哪些缺项会触发](../../../services/api/app/socai2/case_c3_delivery.py#L214) |
| **5. 单问题 Deep 首轮** | 首轮未能派发且没有模型迭代时可记跳过。收到有效独立答案、但动作或绑定无效时，可保留答案，禁止按损坏的控制字段执行查询。没有可用答案且已派失败时记录失败 | 分析员和 C6 可读问题状态、回答、来源和停止原因。要求交人工可留下缺口说明，执行器不会因为建议而自动创建人工任务。[动作与材料签收](../../../services/api/app/socai2/case_deep_delivery.py#L55) · [问题收口](../../../services/api/app/socai2/baseline_deep.py#L103) |
| **6. Deep 查询后的续轮** | 上一步已提出有效查询时，先保存工具的真实结果或错误。查询成功且查空仍可进入下一模型轮；查询失败、跳过或未知时本分支停止。若下一模型轮无法派出，原查询回执仍保留 | 有过一次模型迭代后，父阶段可能显示 `completed`，实际仍是 `unresolved` 且 `answer_available=false`。应将问题状态、停止原因与子查询结果并列展示。查询失败不支持“查无异常”。[查询续轮与停止](../../../services/api/app/socai2/baseline_deep.py#L86) · [父阶段与答案分别记载](../../../services/api/app/socai2/baseline_deep.py#L119) · [路由回执](../../../services/api/app/socai2/baseline_dispatch.py#L112) |
| **7. C6 最终综合** | 选填部分损坏仍可保住有效核心；结论须覆盖冻结成员，并逐成员有已分析或未解决的单元。只剩片段时保存通过校验的材料。无有效模型判断时可登记系统收口。存在未知调用时保留报告而无可采用的本轮 Result | 自动采用或显式采用还要核对范围、输入新鲜度、当前版本等；系统收口保留既有模型或人工意见。C6 暂时连接失败时，如果有同一 Run、同一 C6 的未发送证明、失败代码及无交付回执，任务适配器才会给相应的重试机会。查看当前 Case 意见要循当前指针。[核心签收](../../../services/api/app/socai2/case_c6_delivery.py#L199) · [未知执行](../../../services/api/app/socai2/baseline_delivery.py#L240) · [系统收口](../../../services/api/app/socai2/baseline_closing.py#L46) · [C6 重试证明](../../../services/api/app/socai2/analysis_case_executor.py#L28) |
| **8. 同轮显式重分析** | 内部入口基于新证据集合形成一版分析，解析失败后保存阶段终态。没有 C3 初判的缺节补答机制，也不直接发布 Case Result | 同一证据集合再次请求，已失败的阶段直接读回已有工件，在途或未知的阶段拒绝重领。之后 C6 取最近的已完成 C3 或重分析。已通过结构探针核对失败重读、未知拒领，两者均未调用模型。[重分析幂等及收口](../../../services/api/app/socai2/baseline_reanalysis.py#L149) · [C6 前序选择](../../../services/api/app/socai2/baseline_delivery.py#L132) |

## 新告警通过事件进入既有 Case 时的断点

**I 已接收的合法独立字段，可能使 Case 冻结不到整份事件材料。** I 接收器将 `business_verdict`（标量）与 `severity_opinion`（对象）作为独立单元，获准的单元进入 `retained_units` 和 `use.material_paths`。Case 转换 `diagnosis.*` 之外的非空单元时，统一按“数组中有成员归属的条目”访问。合法标量或对象走到该分支后，外层 `freeze` 将整份材料判为 `incident_terminal_material_invalid`，此前已经有效的单元也没有交给 Case。[I 的独立单元接收](../../../services/api/app/socai2/ai_stage_delivery.py#L132) · [Case 转换字段](../../../services/api/app/socai2/case_incident_material.py#L120) · [整份冻结的错误出口](../../../services/api/app/socai2/case_incident_material.py#L192)

在同一个单成员诊断上运行实际接收器、原件来源校验和冻结函数。每组均有合法核心、成员判断及来源。仅有基本诊断时，I 签收 7 个单元，缺两个独立字段，Case 冻结成功。分别加入业务判定或严重度意见时，I 各签收 8 个单元，两组冻结都返回空。两个字段均齐全时，I 签收 9 个单元，交付状态为 `complete`，Case 冻结仍返回空及上述错误码。另一个只有有效摘要的局部诊断对照也呈现同一差异。所有结构在内存生成，无生产记录或真实模型参与。

事件自身的保存和历史查询独立于这个下游错误。当前 Case 捕获路径只在材料有效并且有可用核心时取该候选诊断。对已关联事件自动纳入新增成员时，执行器还检查 `item.analysis_material`。另用同一条已关联且有新成员的候选调用自动跟进函数，以替身承接实际写入：材料可用时进入跟进一次，材料缺失时零次。两个探针分别验证冻结与跟进筛选，没有执行完整数据库事务或改变真实成员。[Case 捕获与诊断可用性](../../../services/api/app/socai2/baseline_context.py#L257) · [自动跟进筛选](../../../services/api/app/socai2/case_update_scanner.py#L41)

## 分析员能读到什么

**阶段历史会漏显已签收的片段。** A 和 I 当前写入 `received_analysis`，同时将 `partial_review` 设为空，另有可校验的阶段交付回执保存 `retained_units`。公共阶段历史的 `partial_analysis` 只识别旧 `partial_review`。离线让 A 只返回有效理由、I 只返回缺少成员的诊断；两条实际执行器都发起一次模型替身调用，将部分交付写入存储替身，均无可发布核心。按相同主体和 Run 调用阶段历史读取，二者的 `partial_analysis` 都为空。同一读取器能识别完整且校验通过的旧格式对照。这个差异影响业务入口可见性，底层工件仍可追溯。[A 写入](../../../services/api/app/socai2/alert_basic_executor.py#L161) · [I 写入](../../../services/api/app/socai2/incident_diagnosis_executor.py#L171) · [阶段交付回执](../../../services/api/app/socai2/ai_delivery_store.py#L137) · [阶段历史读取](../../../services/api/app/socai2/stage_reader.py#L39)

分析员目前可从告警或事件的分析历史看 Run、当前指针和材料新鲜度，从任务详情看尝试与重试，从 Run 步骤查看错误及工件引用。Case 的调查卡片预览可显示结论或收口说明；指定 Result 的详情和 Case 当前意见另有读取入口。对结论有影响的引用质量问题保存在报告中；采用预览可显示范围、新鲜度和可采用性，目前未直接列明这些具体问题。[A/I 历史](../../../services/api/investigation_http/external_routes/analysis.py#L25) · [任务详情](../../../services/api/investigation_http/external_routes/analysis_tasks.py#L37) · [Run 记录](../../../services/api/investigation_http/external_routes/run_records.py#L31) · [当前意见来源](../../../services/api/app/socai2/case_assessment_sources.py#L26) · [采用预览](../../../services/api/app/socai2/case_adoption.py#L89)

微软旧版端点 AIR 分别呈现调查状态、证据和操作进度，并说明某个分析步骤失败时，先前已批准的操作仍可能完成。自 2026-09-01 起，端点 AIR 已退出独立调查体验。微软另有有限公开预览的案件调查代理，会话可标为“完成但存在失败”，分析员可查看详情和已生成的产物。本产品应分别呈现未决问题、已执行查询和已采用结论，让分析员能从每项状态追到对应证据。[原 AIR 结果及变更说明](https://learn.microsoft.com/en-us/defender-xdr/m365d-autoir-results) · [案件调查代理与预览范围](https://learn.microsoft.com/en-us/security/agentic-security/attack-investigation-agent) · [代理会话状态](https://learn.microsoft.com/en-us/security/agentic-security/agentic-security-sessions#understand-session-statuses)

## 优化和直接验收

1. **先修 I 到 Case 的字段映射。** 按已签收单元的合同分别处理事件级业务判定、等级意见及成员发现。是否将某项独立意见放进本轮模型输入，仍按其判断用途决定。单一扩展字段不应连带丢弃其他已验证单元；原件完整性、租户、成员范围和来源校验仍然生效。直接验收用同一诊断及成员集合，对照无扩展、各扩展单独出现及联合出现的情况，读回 Case 冻结的材料和自动跟进时的新增成员。
2. **补齐阶段历史的读取。** 复用现有可信交付回执，按租户、主体、Run、原件摘要及原答案位置校验后，只展示签收的业务单元，兼容旧格式。验收重跑上面的 A/I 两种有限回答，各自核对历史详情、部分交付原因及不可作结论的状态，再加一条工件不一致必须拒读的对照。维持冻结的告警交接合同，若要变更字段含义需另行确认。
3. **让调查页明确“还差什么”。** 首先在 Deep 的现有返回路径并列问题状态、答案可用性、工具状态和停止原因；在 C6 使用现有报告定位影响核心结论的质量问题。验收使用“查询失败导致问题未解”及“核心有效但可选节缺失”两个不同场景。分别读调查历史、业务结果和当前意见。
4. **保留有界补答和有证据的重试。** 新增措施以前，先保持当前有效单元、来源范围和原件。在未知调用后不再次派发；已有同轮证据集只读回终态。原审计中调度重启时任务终态与已提交 Run 可能不一致，属于另一条恢复路径，仍需独立核对。[调度器恢复问题](investigation-agent-design-audit-20261203.md#2-调度器重启可能把已完成的调查记为任务失败)

19 个既有定向测试节点合计 **57 项通过**。覆盖发送前拒绝、收到无效信封、远端未知与预算保留、A/I 协议与独立单元、C3 补答、Deep 动作无效、C6 局部核心与允许重试的条件。另做了事件材料冻结与自动跟进筛选、阶段历史部分交付读回、同证据集重分析失败重读和未知拒领的结构探针。验证到本地执行器、读取器及状态投影；未连接 21、真实模型、生产数据库或页面，未统计线上发生次数、正文准确率和重试成功率。[调用回执用例](../../../services/api/tests/test_socai2_model_local_end.py) · [A/I 单元用例](../../../services/api/tests/test_socai2_ai_units.py) · [C3 补答用例](../../../services/api/tests/test_socai2_c3_continuation.py) · [Deep 单元用例](../../../services/api/tests/test_socai2_deep_units.py) · [C6 单元用例](../../../services/api/tests/test_socai2_c6_units.py) · [C6 重试用例](../../../services/api/tests/test_socai2_case_final_retry.py)
