# 05 · 同一题跨批综合的重复观察压缩与原件回溯

[读取摘要](../../../../services/api/app/socai2/case_service.py#L322) · [展开原件](../../../../services/api/app/socai2/case_service.py#L329) · [请求与结果类型](../../../../services/api/app/socai2/investigation_summary_contracts.py#L44) · [本机验收](../../../../docs/operations/evidence/investigation-compression-20261212-01/README.md)

## 本步目标与边界

沿[实施计划第 6 步](implementation-plan.md)完成[分层记忆](memory-contract.md#compression)中的一个环节。多包材料都已逐项核查后，综合请求仍可能重复提供长观察。要求少带重复文字，逐批发现、反证、限制、未决、下一步、原件和覆盖关系仍能对照。先按题核查原包，再从原始字段和局部结果生成综合视图，最后可由综合请求沿字段索引直达当轮原件。每轮从本题的冻结来源构建，不从上一次摘要继续压缩。

小案、逐批核查、历史召回与正式答案不改。程序只复用完全相同的字段内容，不判断不同告警是否同一行为，不合并主体、成员或计数，不新增模型和插件请求。本次不实现自由文本改写、递归摘要或整案概览，不改告警交接、外部 HTTP、数据库、运行配置、自动调度和部署。

## 业务规则与执行顺序

1. `plan_batches → BatchStep` 保留综合目的、问题、原字段号和逐包范围。新综合步骤输入计划显式列出可选 `shared_values, value_ref`。历史计划按原投影回放，已有候选与增量沿用须能重验。
2. [`prepare_batch_input`](../../../../services/api/app/socai2/investigation_batch_projection.py#L370) 先复核本题所有包和字段的完整性。局部核验不通过不发综合。只有同题同版、未拆分成员、整组已选字段的路径、类型、原值、角色、用途与核查方向完全一致才允许复用支持性直接观察。只处理没有待核新增、冲突、暂停或换版的重复项。条目保留原批、成员、时间、字段号、方向和理由，支撑不同条件的相似文本不合并。反证、未知、例外、上次答复和局部缺口仍单列。不能用重复次数推断发生次数或作多数投票。
3. 共享正文用 `shared_values` 按局部短号给出，每项 `value_ref` 仅指向本次综合的一个值，原 `ref` 继续作为关系引用。核对覆盖互斥且完整。`direct_refs` 保留直接值，`groups[].refs` 使用共享值，`locator_refs` 沿用此前普通背景的定位和理由。完整综合不允许遗留必查项。对照含额外指令的序列化消息长度，未缩短时保持原输入。继续由现有网关计量实际请求并执行预算，仍超限时保留真实缺口，不截断再发。
4. 请求工件的 `request.compression` 只在产生净节省时记录 `before_bytes, after_bytes, groups[{key, refs}], direct_refs, locator_refs`。计量口径为规范序列化后的整组消息 UTF-8 字节，不能当成 token、费用或准确率。压缩记录不随模型请求外发。`review_batch` 仍按原字段号及原批次验证跨批关系与覆盖。来源重验应复算压缩和实际发出的请求。
5. `CaseService.read_investigation_summary(tenant_id, case_id, reference: SummaryRef) → SynthesisSummary`，`SummaryRef(analysis_id, step_number)` 唯一定位原综合请求。返回 `reference, request_id, prepared_artifact_id, run_id, question_id, version, sequence, freshness, compression, view, bindings`。`view` 为当时给综合步骤的结构化业务视图，`bindings[ref]` 直达 `packet_number, field: BoundField`。回查只读，按案、题版、范围和当前指针区分 `current / stale`，历史输入不冒充当前答案。
6. `CaseService.expand_investigation_summary(tenant_id, case_id, reference) → list[SummaryEvidence]` 返回每个字段的 `ref, packet_number, field, value`。用当轮 Run 和原件版、路径、角色及类型核对所有原叶，不以新版本替代。没有对应压缩请求、原件缺失或索引损坏分别显式报错。4177 在综合步骤下显示前后大小、共享项和原件定位，不把摘要或展开计作调用。

## 综合模型的任务

原命题需要跨包比较对象、时序、适用范围和例外。局部核查的 `finding, gaps` 限定各批判断，`question` 提供原题、命题、适用范围、旧答及待核项，`materials` 中原字段的 `path, role, uses, direction, reason` 与原值或对应的共享值用于逐项核实，保留成员和时间。短号只表示复用正文，关系必须引用原字段号。输出沿用 `relations[].refs/finding/reason, verdict, answer, change_reason, gaps, next_step`。程序检查覆盖和引用，结果交给[逐题确认](confirm-candidate.md)，不能自动改写正式答复。

## 核对来源与失效

| 环节 | 程序执行 | 读者得到什么 |
| --- | --- | --- |
| 计划及压缩 | [按计划投影](../../../../services/api/app/socai2/investigation_batch_projection.py#L265) → [共享正文](../../../../services/api/app/socai2/investigation_compression.py#L47) → [实际请求计量与保存](../../../../services/api/app/socai2/investigation_batches.py#L77) | 只有同一成员的选中字段都具备支持方向、无待核问题且与其他完整成员的选中字段全部相同时才复用正文。只选能降低长度的列。每次局部核查都独立保留 |
| 请求读回 | [核对索引和消息](../../../../services/api/app/socai2/investigation_compression.py#L87) → [按冻结来源复算](../../../../services/api/app/socai2/investigation_summary.py#L73) | 已留存的压缩请求即使没有最终答复也能查看。局部请求、未派发、未压缩或无此分析号返回 `memory_summary_unavailable`。压缩索引、原计划或实际请求核对失败返回 `memory_summary_invalid` |
| 时效 | [read_summary](../../../../services/api/app/socai2/investigation_summary.py#L142) | 本题改版、引用已撤回、范围或材料指针变化、案件已结束均标为历史。仅改派或无关题更新不单独使本题过期。`current` 只说明本轮材料仍适用 |
| 展开 | [expand_summary](../../../../services/api/app/socai2/investigation_summary.py#L170) | 共享、直接、仅定位的字段都按原版读取。任何原件缺失或不一致返回 `memory_summary_material`，不输出貌似完整的部分结果 |

## 验证与通过证据

先严格校验。同一步内并行处理投影与兼容、只读回溯、定向测试和 4177，接线后验证。一组可重复生成的合成调查进入隔离 PostgreSQL 16，真实取材分包，以确定性替身完成局部核查和综合。对照重复长支持项、唯一反证、未决和下一步，检查实际消息缩短、按原版展开、旧案回放、无额外调用。定向测试覆盖差异项、待核项、无收益、旧计划、损坏、换版和预算。通过项目更新工具在 4177 追加导出并核对原件跳转。验收存入 `docs/operations/evidence/investigation-compression-20261212-01`，清理临时资源，不对真实模型质量作推断。

[隔离库 43 项检查](../../../../docs/operations/evidence/investigation-compression-20261212-01/README.md)通过。四包合成案综合消息由 11,492 降至 7,883 字节。原始投影只做离线对照。唯一反证保留，四项原件均可查，未决与下一步仍在。查看[4177 的实际请求和字段去向](http://127.0.0.1:4177/#compression)。
