# 05 · 新告警入案后按原题续查

[服务入口](../../../../services/api/app/socai2/case_service.py#L303) · [合同定义](../../../../services/api/app/socai2/investigation_batch_contracts.py#L59) · [按号读回](../../../../services/api/app/socai2/case_service.py#L296) · [本机证据](../../../../docs/operations/evidence/investigation-incremental-20261212-01/README.md)

## 本步边界

沿[实施计划第 6 步](implementation-plan.md)继续[分批核查](batch-analysis.md)。在办事件正式增加告警后，调查继续沿用原题。系统读取本次完整分包和指定的前次分析，对照两轮局部材料。输入与核查条件未变、当时核验通过的局部发现可直接交给本轮综合。新增、变化及不确定的批次重新核查。调查员能区分沿用了什么、为什么重查、实际调用了几次和仍缺什么。

只接内部显式调用。调用方用现有 `prepare_context` 固定本轮原题与成员，传入既有分析号和本轮取材号。沿用 LangGraph 取材、PostgreSQL 案级工件、原消息与业务表。只复用 `packet` 局部结果。新轮只有单包时仍按单包作答。未接自动调度、按词相似度复用、同包部分字段复用、跨案经验学习、插件对比、自动采用、报告和部署。旧分歧仍待复核。

## 分工与处理顺序

1. `CaseService.continue_investigation_batches(tenant_id, case_id, BatchContinuationRequest(operation_key, prepared_artifact_id, previous_analysis_id), *, actor, gateway=None) → MemoryAnalysisReceipt`。沿用现有认领锁、幂等键和新快照唯一分析号。校验在办、记忆序号、案件范围和当前原件。前次分析必须同案，早于本轮，已收尾，且可追溯到同一道原题。错案、错题、倒序、无效来源在请求前拒绝。
2. 按稳定题号、原题来源、命题、范围、时间、依据要求和本包实际内容逐包核对。允许全案题按原有接续约束新增成员。旧答、待核状态、字段角色或用途、历史卡、原件身份、版本或实际观察有变化时不直接套用旧结果。核对实际原答、计量、计划和原件映射，拒绝未通过、已过期或无法复验的局部结果。短号和包序号仅在当轮有效。允许一一重新绑定结构引用，原文中的短号含义无法保留时重查，不改写理由。
3. `BatchClaim.continuation` 记前次分析、取材号、原轮、序号及本题各局部包的选择、原因。复用记录另含真实来源分析号、步骤号、答复工件号、原短号到当前短号的映射和通过核验的 `BatchReview`。连续续查追到实际发起核查的来源，不能将中间转引当成一次新核查。完整计划先保存，沿用的结果不写新请求或响应、不计入本轮模型次数和 token。
4. 仅向未复用步骤派发请求。仍在每步复核案情时效，按本轮实际请求独立计量，提前预留综合的次数、时间和 token。综合需全部合格局部核查和覆盖所有包的跨包关系。缺项、冲突、超限或过期时保留缺口，不把旧结论当本轮答案。`read_investigation_batches(tenant_id, case_id, analysis_id) → BatchRecord` 读回本轮计划、来源、实际返回、交付与候选，旧记录不改。
5. 4177 在原题下显示复用数、本轮实际请求与返回数、逐包原因，区分原核查与本轮新调用。沿用的步骤提供前次来源和原答，不能显示成本轮已返回。保留旧页面、正式题答和原 Run。

## 实际选择与回执

[`_continuation`](../../../../services/api/app/socai2/investigation_batches.py#L234)读取前次分包记录。仅当本次有分散在多个包的原题、前次分析已在本次取材前收尾、案件记忆序号递增、范围版未回退、各目标题版未回退且至少一题有更新，才建立续查。缺前轮记录返回 `memory_batch_not_found`，不符合接续条件返回 `memory_batch_continuation_scope`。只改派负责人不改变题版，不会触发续查。已失效的问题仍遵循正式记忆的待核状态。

[`decide_packets`](../../../../services/api/app/socai2/investigation_packet_reuse.py)按稳定题号和包内告警、字段路径集合定位候选，逐项验证。每个 `packet` 都有一个 `PacketDecision(step_number, reason, reuse)`。沿用时 `PacketReuse` 保存 `source_analysis_id, source_step_number, source_response_id, refs, review`。`refs` 由原字段短号指向本轮短号，仅重绑结构引用。`review` 保留原判断、原理由、发现和缺口。

| 决定码 | 处理 |
| --- | --- |
| `verified` | 本包的题目、时间范围、旧答、待核、新成员批次、实际观察、历史对照和原核查均可核实。本次不重发 |
| `new_or_changed` | 新包、拆并包、材料版本或取值改变。按整包核查 |
| `context_changed` | 题目、范围、依据用途、待核条件或参考历史变化。重新核查 |
| `prior_unverified` | 原核查有问题、过期或不能证实完整有效。重新核查 |
| `reference_changed` | 短号变更后无法不改写原文地保持引用含义。重新核查 |
| `policy_changed` | 本轮模型策略与旧轮不同。重新核查 |

[`reused_reviews`](../../../../services/api/app/socai2/investigation_batch_store.py#L92)校验步骤覆盖、来源答复号、引用和检查内容。新一轮最多调用次数先扣除沿用项，后续按实际调用使用统一预算。读回时每个步骤只允许沿用或本轮新请求二者其一。前次失败的局部核查不会作为本轮已核依据，未执行综合不能得到候选。此前没有 `continuation` 的计划继续按原合同读取。

## 主动调用计划

| 步骤 | 目的和要回答的问题 | 业务输入 | 输出及去向 |
| --- | --- | --- | --- |
| 比对及沿用 | 本次局部证据是否仍能使用前次核查 | 新旧题和冻结快照、来源映射、旧请求与核验 | 程序给出决定和原因，无模型调用 |
| `packet` | 新增或变化的包中，哪些事实支持、反驳或不足以判断原命题 | 当轮题干、命题、范围、核查要求、可用旧答、待核与下一步，本批对象、时间、新增标记、字段及本批历史对照 | `checks[ref].direction/reason, finding, gaps`。通过后进入综合 |
| `synthesis` | 旧发现与新证据的对象、时间及范围是否一致，是否推翻原解释 | 本题当前状态，各批发现、理由、缺口、原始正反证和新增待核项。只在后台保留复用轨迹 | `relations[].refs/finding/reason, verdict, answer, change_reason, gaps, next_step`。新的整题候选，未自动采用 |
| `whole` | 独立完整题在本轮能否判断 | 本题全部选定材料及记忆 | 逐字段核查和本轮整题候选。独立执行，不引用旧结论替代 |

各步字段及预算沿用[分批合同](batch-analysis.md#调用计划)，实际输入在发送前按本题生成。本步不调用 Hindsight，不计插件开销为主调查用量。

## 实施和直接验收

严格校验后并行实施局部比对、服务与存取、4177 只读展示、隔离验证脚本。先以定向测试核对来源、短号、增量判断、冲突、超限、连续沿用、重放及旧合同。再用隔离 PostgreSQL 16 和已有调查测试数据，实际接入新增成员，显式接续同题、生成两轮分包。通过本机替身对照应重查的包与真正派发的请求，确认综合覆盖新增与沿用的证据，候选能按号读回，旧答和原轮保留。保留每批记录及清理回执，导出后用原更新工具追加 4177 并核实页面。使用替身是为了控制局部核查输出、验证决定和调用，不复采上一轮真实分歧，不据此证明模型质量、整体节约比例或插件优劣。证据目录 `docs/operations/evidence/investigation-incremental-20261212-01`。

## 本机结果

[4177 增量续查](http://127.0.0.1:4177/#incremental)可在“当前记忆”查看同一题的两轮记录。第二轮有四包，沿用三包后只核查新增包，并执行一次覆盖四包的综合，合计两次替身调用。整包按题续查的程序和存取已验。模型方向分歧、按题采用与整案报告仍待处理。
