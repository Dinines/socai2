# 05 · 用本轮记忆逐题作答

[首答实测](../../../../docs/operations/evidence/investigation-answers-20261212-01/README.md) · [退回题的单次补核](memory-followup.md)

## 目标与边界

先验证小案的一次模型调用。选择服务已冻结的完整单包，逐题得到支持、反驳或未决的候选、依据方向、限制和下一步。分析员可用编号查回原本问了什么、模型看了什么、说了什么、哪一题可复核及为什么退回。原题记忆和采用状态不动。只接内部调查服务，复用上一步 LangGraph 生成的整包和 Qdrant 历史参考。本步不处理分批综合、报告发布、自动派发或处置，不修改告警交接、旧 Run、表和现有外部路由。

[接口类型](../../../../services/api/app/socai2/investigation_answer_contracts.py) · [执行入口](../../../../services/api/app/socai2/case_service.py#L245) · [按题组织与复核](../../../../services/api/app/socai2/investigation_answer_review.py) · [计量与调用](../../../../services/api/app/socai2/investigation_answer_gateway.py) · [存取](../../../../services/api/app/socai2/investigation_answer_store.py)

## 调用顺序和判据

1. `CaseService.analyze_investigation_context(tenant_id, case_id, MemoryAnalysisRequest(operation_key, prepared_artifact_id), *, actor, gateway=None)`。先校验同案回执，再读 `PreparedContext`。批包、缺项、材料过时、记忆位置或范围变化、已结案均不发起新调用。每份冻结包只准启动本次整案分析一次，复读同键不得再次请求。独立分析按当前调查策略限定，既有基线的额度、结果和状态不动。
2. `prepare_questions` 从包内按题分组。原题和命题明确判断目标，范围和发生时间限定对象及时间，题目状态、有效旧答、已知争议和待核项提示需要重新核实之处。题内材料按每个原件字段分配唯一代号，给出对象代号、路径、值、角色、是否新增及前次用途。历史告警只给可比较的观察和原判断，用于提示其他解释。来源编号、材料版和映射留后台。程序负责归属和覆盖，模型负责逐个解释证据和命题的关系、综合作答并给出变化原因。不得把已有结论或历史定性当作独立证据。
3. `prepare_request → measure_with_deadline → budget_reason` 按配置核完整请求、Deep 档预留和时限。核验通过后锁案重读时效，先存实际请求、输出 Schema、代号映射、计量、配置身份和认领回执，提交后出锁调用一次。正式适配用 `TenantChatGateway`，测试用本机适配器。返回后只保留可见原答、结束状态、用量和安全错误码。未返回的认领能按号查询，未知结果不自动重发。失败、未调用、未知、返回格式不合格分开。
4. `review_answers` 按题验收 `answers[]` 的 `question, verdict, answer, checks[{ref,direction,reason}], change_reason, gaps, next_step`。方向 `support / counter / context / unknown` 相对于原命题。缺题、重题、跨题、引用历史、遗漏或重复核查、颠倒已核方向、只靠标签做确定判断均退回相关题。未决要有缺口及下一步。逐项校验后的方向映射回原件和路径。整份无法解析时留原答，单题错误不丢其他题。程序不能证明正文语义正确。
5. 再核记忆序号、案版、在办状态和原件指针，迟到的候选只留历史。`MemoryAnalysisReceipt(analysis_id, execution, delivery, freshness, candidate_count, rejected_count)` 和 `CaseService.read_investigation_analysis(tenant_id, case_id, analysis_id)` 分别提供摘要和按号读回。保存请求、响应、逐题候选与退回原因，各自关联冻结包。正式题答和历史快照均保持可读。这里的 `complete` 仅表示原题结构及依据核查覆盖，不评价模型准确率。

## 结果读取

- `analysis_id` 同时定位请求工件，绑定同案 `prepared_artifact_id`。同键换包或更换操作人报 `operation_key_conflict`。对已认领的包换键报 `memory_analysis_already_claimed`。预检拒绝不会发起生成。并发中的同键请求如只读到发送意图，返回 `unknown`，后续仍可读回结果。
- `record.request` 有实际消息、Schema 和计量，`mapping` 按字段代号查题、告警、原件版本、路径、角色和前次用途。`record.response` 有可见正文、结束原因、计量和错误码。非助手消息不留正文。`record.questions[]` 有题号、题版和本次 `candidate / rejected`。退回原因见 `issues`，不改写或补写模型检查项。
- `execution` 区分 `returned / failed / not_sent / unknown`。`delivery` 为 `complete / partial / none`。`freshness` 为核验提交时的 `current / stale / unknown`，日后阅读仍是当时的快照。题级候选不会自动成为正式判断。
- 本机[两题一次作答](../../../../docs/operations/evidence/investigation-answers-20261212-01/README.md)已验证。模型一题形成候选，另一题既有方向不符且遗漏字段。程序处理已验，模型完整交付未通过。

## 实施与直接验收

严格校验后并行完成服务接线、题级视图与核验、网关适配及验收脚本。先用定向用例验证同源不同题、同告警不同字段、正反颠倒、漏核、格式错误、单题保留、缺口和重放。再用独立 PostgreSQL、Qdrant、本机嵌入和本机生成模型，合成一案两题。从留题和取材到正式分析入口，核实际模型调用一次、每题验收、原答和定位可查、无自动采用、同键重放。用替身补超时或迟到边界，不将替身算作真实模型。保留各步原档和失败，不因正文质量重复抽样。导出后更新本机 4177 并清理本批临时服务。证据目录 `docs/operations/evidence/investigation-answers-20261212-01`。
