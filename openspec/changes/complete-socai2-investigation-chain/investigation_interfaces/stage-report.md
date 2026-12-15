# 05 · 从正式调查记忆生成阶段报告草稿

## War Room 按案查阅已保存的阶段稿

2026-12-15 · `investigation-v2-parallel-20261215-01` · [本次边界](../design.md#事件综合和调查记忆的四条验收路径) · [三条外层合同及完整字段](war-room-product.md#本批接口交接) · [原题分歧](direction-review.md)。下文原有保存与按号回读合同保留。本次只开放读取，不开放生成、采用或发布。

**原生调用方向。** `W=/api/v1/socai2/cases/{case_id}/war-room`。外层 `investigation_http/external_routes/cases.py` 核路径、参数白名单与既有读写身份，经 `CaseOperations` 调 `CaseService`。从受信主体取得租户与办理人，办理时重核人员，禁止在请求中冒用。核心不依赖外层。三条路由成功均为 200，未知或跨案对象 404，旧版、提交冲突或索引校验失败 409，参数、结构或办理条件错误 422，服务不可用 503。提交未知沿原题读回，不自动重写。

| 外层请求 | 用例与事务 | 结果 |
| --- | --- | --- |
| `GET W/stage-reports?report_id` | `read_war_room_stage_reports(tenant_id, case_id, *, report_id=None)` → `read_stage_reports(store, case_id, report_id=...)`。只读查案及同案已保存索引，核归属、原校验值与冻结时间，按冻结时间、记忆序号、稿号依次降序。按指定编号或最近稿复用 `read_stage_report` 的冻结重建校验 | `StageReportPage`。同时带全案索引和选中稿。无稿且未指定返回空索引与空稿。指定缺失、损坏、重建不一致均不得回退或重建新稿 |
| `GET W/direction-reviews?question_id` | `read_war_room_direction_reviews(tenant_id, case_id, *, question_id=None)` → `read_direction_reviews(store, case_id, question_id=...)`。只读，指定题只返该题 | `DirectionReviewPage`，可办理选项与历史意见分开，无来源显示原因 |
| `POST W/questions/{question_id}/direction-reviews` | `apply_war_room_direction_review(tenant_id, case_id, question_id, body, *, actor)` → `apply_direction_review(store, case_id, question_id, body, actor)`。受信用户与案锁下按原题复核，重放同键同意图回原回执 | `DirectionReviewBody` → `ActionReceipt`，按题读回写后版和原复核理由。整案采用和阶段稿不变 |

**冻结内容。** 只从该稿的 `ReportQuestion` 投影题号、题版、原命题、状态、待核原因与下一步。正式答复存在时，读该版的答复序号、正文、支持与反证字段定位和缺口。无有效答复时，序号与正文均为空，正反依据和答复缺口各为空数组。保留原待核原因。无目录的自由题可列为未答，保存索引依赖时仅计入有值的真实来源，保留整案冻结目录，不向原题补原轮或来源。原件值、工件定位、内部上下文和原模型输出不出此接口。

**直接核验。** 严格校验后，在隔离库以合成案和插件替身核对无稿、自由题、两份不同时点的稿、指定旧稿、跨案和损坏。对比查阅前后的记忆序号、报告与采用指针。核同案题卡的合法复核、同键重放、异文、换版与伪造身份拒绝，读回新题版及历史。由原生 OpenAPI 只抽取这三个路径及传递引用，交平台核对。原生 HTTP 验收与平台联验分列，均不涉及常驻服务或真实模型。

## 阶段安排

沿用[第 7 步](implementation-plan.md)、[报告与发布边界](05-cases.md)和[报告栏目需求](../../../../docs/requirements/ai-soc2-requirements.md#p242)。调查负责人希望保存一次阶段判断，后来即使告警、负责人或证据已经变化，仍能看到当时哪些问题有正式答复、答复依据、反证、已核成员、待核项与缺口。[War Room](war-room.md)继续提供最新分派和区间变化。

1. **本步只做正式题答和依据覆盖的阶段草稿。** 在同一次事务中核对整案冻结目录、材料和逐题记忆，保存草稿索引，按编号回查当时的报告。只用已入账的原题与正式答复。只要有登记题就允许保存未答或仍待核的进展，不能由此推定整案已核完。
2. [P249 关键证据与来源](report-evidence.md)已按每题正式答复的实际取材轮次展开。[P244 关键实体](report-entities.md)已关联到正式引用的原始观察。其余栏目后续逐项绑定已确认的事实、关系、影响及建议，缺依据的栏目保留空缺。届时分别验证栏目来源、遗漏和人工修订。当前不根据题目自由文本生成风险、时间线、跨题结论或处置建议。
3. 完整阶段报告发布前再核对整案变更、题版、共同依据、覆盖、综合与办理状态。发布、采用、交给处置和历史归档分别验证。本步无发布、自动采用、外部路由、模型、第三方调用、告警合同或表结构变更。4177 入口与查阅由独立会话维护。

## 请求、调用与输出

- `CaseService.prepare_investigation_stage_report(tenant_id, case_id, request: StageReportRequest, *, actor) → StageReportReceipt`。显式指定 `operation_key, run_id, context_artifact_id, expected_sequence`，不让调用方挑题或提供结论。核对操作者、锁定案件，按同案同操作号与请求指纹重放原回执。新请求要求在办、当前记忆序号、指定 Run 的完整整案 C1 与当前范围版、成员和材料指针相符。用 `find_revisions` 核对仍在使用的引用，若在更新检查前已发生会影响引用的换版，拒绝本次保存。不会把有变化的旧答记为当前。
- `assemble_report` 从 `read_memory` 的已校验历史及 `build_catalog` 生成 `StageReportDraft`。按原题登记顺序列全。`questions[]` 保留 `question_id, version, origin, status, answer, previous_answer_sequence, pending_reasons, next_step, pending_inflow_sequences, pending_revision_fields, correction_sequences, checked_members, checked_replacements`。原题保留来源、命题和范围，现行答复含答复序号、判断、正反依据版本和路径、其他解释、争议、限制、人工核查及确认出处。当前为 `needs_review` 或 `unanswered` 时 `answer=null`，已暂停的回答只有上版位置。`unresolved` 是一版有缺口与下一步的正式答复。候选、历史卡和插件意见不能充任正式题答。
- `members[]` 每个冻结成员一行，列 `alert_id, material_id, revision, available, limitations, support_for, counter_for, checked_for, pending_for`。同时保留目录中的 `material_state, has_raw, source_path`。正反引用仅来自有效答复，保留原始字段角色。`checked_for` 仅取仍有效的逐成员核查和换版核查，含核实无关的成员。`pending_for` 只列能定位到成员的待核批次、待换字段与未解决的更正。每列按题去重，保留不同题间的分歧。同题限定范围不得因同批其他成员扩张。未引用或未逐条核对可分别从空列表看出，不能互相推定。题目缺口另行保留，不能拿范围内有材料、存在检测标签或题有答案冒充完整覆盖。
- 保存到既有 `source_snapshot` 及操作回执。`StageReportReceipt(report_id, sequence, scope_revision)` 指向本次草稿。索引冻结 Case、Run、C1、序号、范围版、创建人、创建时间、逐题内容版本与答复位置及报告摘要校验值。原件、正文和记忆继续按原位置保存，报告不再复制一整份调查记录。
- `CaseService.read_investigation_stage_report(tenant_id, case_id, report_id) → StageReportDraft`。核对草稿索引及归属，按固定序号、原 C1 重新装配，同版本和摘要均匹配才返回。`publication=draft`，含上述题目、成员、范围和来源。历史读取不使用新材料或后来的答案填旧版，不写入新记忆。不允许把阶段草稿作为已发布结果或当前案件判断。

## 直接验收

先严格校验本 change。复用已有合成案与定向测试，核对无题、未答、待核、正式未决、共享字段失效、部分范围、逐项核查和旧材料。再在单独本机 PostgreSQL 16 中恢复[模拟逐题确认](../../../../docs/operations/evidence/investigation-confirm-20261212-01/README.md)冻结导出，调用内部服务，核对草稿索引、来源、回执和报告正文，复验同请求返回同一编号，原记忆和已采用结论不变。追加更正后旧报告保持原答，新草稿显示待复核，过期请求不能落库。验证后清理本批隔离资源，非私密记录写入 `docs/operations/evidence/investigation-stage-report-20261212-01`。此步通过仅代表程序能生成、保存和读回阶段草稿。

## 已接入的调用与错误

| 调用方动作 | 服务路径 | 可核对结果 |
| --- | --- | --- |
| 显式保存 | [prepare_investigation_stage_report](../../../../services/api/app/socai2/case_service.py#L347) → [prepare_stage_report](../../../../services/api/app/socai2/investigation_stage_report_store.py#L43) → [assemble_report](../../../../services/api/app/socai2/investigation_stage_report.py#L135) | [请求与回执](../../../../services/api/app/socai2/investigation_stage_report.py#L29)。同一事务保存 `socai2.investigation-stage-report.v1` 索引与 `investigation_stage_report_prepared` 操作回执，关联本轮 C1、原题和复核所用的冻结目录 |
| 按编号回查 | [read_investigation_stage_report](../../../../services/api/app/socai2/case_service.py#L355) → [read_stage_report](../../../../services/api/app/socai2/investigation_stage_report_store.py#L151) → `read_memory(sequence)` → `assemble_report` | [逐题、逐成员结果](../../../../services/api/app/socai2/investigation_stage_report.py#L70)和目录中已知的省略项 `omissions`。核对[索引](../../../../services/api/app/socai2/investigation_stage_report.py#L63)和重建正文的 SHA-256 |
| 定位已更正成员 | `apply_change` 回放时按材料号和字段路径暂存原成员号。只将晚于该题上次正式答复且仍待复核的更正纳入本次待核 | 更正后的现答为空。原答位置与后续核查任务分开，旧字段不能继续支撑现行答复。该映射不进入持久化记忆合同 |

无登记题报 `stage_report_no_questions`（422），未找到对应案件下的报告报 `stage_report_not_found`（404）。以下冲突均报 409。新请求的序号、范围版、冻结目录身份、材料指针或引用字段发生变化时报 `stage_report_basis_changed`。非整案目录或题目关联成员超出目录时报 `stage_report_scope_mismatch`。同一操作号更换请求或操作者报 `operation_key_conflict`。结案后禁止新建，报 `resolved_case_memory_read_only`。索引、重建版本或摘要不符报 `stage_report_invalid`。缺失原始记忆或 C1 时沿用对应读取错误，不拿当前状态填补。

[本机验收](../../../../docs/operations/evidence/investigation-stage-report-20261212-01/README.md)已验证两份阶段草稿。更正后原稿仍可按编号恢复，受影响问题在新稿回到待复核，另一批的核查和旁题保留。未发布、未接外部接口。
