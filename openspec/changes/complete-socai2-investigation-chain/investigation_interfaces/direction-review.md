# 05 · 人工复核同题证据方向
## War Room 发现并提交同案刷新分歧

`investigation-v2-parallel-20261215-01` · [规格](../specs/socai2-investigation-data/spec.md#requirement-原题中的-hindsight-方向分歧须可发现和人工逐项复核) · [页面合同与错误码](war-room-product.md#本批接口交接) · [四条路径](implementation-plan.md#四条路径的直接验证与联合装载)

本批补齐原题编号已知、刷新号未知时的发现、人工提交和历史查阅。仅新增对 Hindsight 刷新的公开复核，原内部补核、普通候选、分组确认和整案采用独立。业务函数位于 `app.socai2.investigation_war_room_directions`，输入输出类型位于 `investigation_war_room_direction_contracts`。04 负责 CaseService、原生路由和 OpenAPI，02 负责同案平台和 Web。调用方在租户事务内检查身份，业务核心不依赖 HTTP。

| 入口 | 处理、输出与保存 |
| --- | --- |
| `read_direction_reviews(store, case_id, *, question_id=None) → DirectionReviewPage` | 只读。校验案件，按 `read_memory(on_change=…)` 回放有效序列，按题保存原答位置与复核时的前后状态。指定本案题只返回该题，越案或缺题报 404。全案读按题归组。题外告警和旧版不会成为新候选。 |
| 依原题发现 | 按租户、案、题查 Hindsight 最新刷新序号，先读原件并用 `current_disputes` 重算原插件输出、历史对照、原题依据、题版、范围、材料和签收。新刷新已取代旧刷新时不回退。对于合格项，按本案、题、题版及原刷新绑定稳定选项，保留原轮、原答序号与正文、争议字段定位、双方方向和模型理由，另列未撤回且无争议的正反依据。失效或无来源按页面合同返回稳定原因，通常无争议、已有复核历史且无新分歧时只给空选项。异常源只影响该题。 |
| `apply_direction_review(store, case_id, question_id, body: DirectionReviewBody, actor) → ActionReceipt` | 写事务先持案锁、查既有回执。新操作按现状重建选项，核预期题版与每项决定唯一全覆盖，禁止接收刷新号、依据、人员及工件。按显式选择绑定字段，背景、未知不进入正反引用，未知要求未决、缺口、下一步。未争议且仍有效的支持及反证按原方向保留。复用 `ReviewDirections → write_memory` 再核材料当前指针、角色及确定结论的直接依据，成功只追加一条原题回答。 |
| 回执重放及历史 | 已提交时按原操作键取原序号，按当时的题版、争议项和原选项重建同一命令，原存储再核操作者和全部意图。内容或身份不同报冲突。回放记录给出当时选项、逐项决定及理由、人员、提交时刻、写后版、答复、变化理由、缺口和下一步。后续更正不改旧答，下一轮按正式回答取仍适用的正反依据，背景和未知仅保留复核用途。 |

**直接验收顺序。** 严格校验后，在非挂载候选先核请求、返回、唯一决定、越权字段及未决约束。再对本批独立 PostgreSQL 用合成原案及插件替身生成方向分歧，按题发现、逐项选择、保存、重读、重放、再取材。验证保留原方向、采纳模型方向、暂不决定、未争议反证、错案或错号、过期、漏项、同键冲突和旧版保持。只允许同案明确提交产生一版回答。读写不生成新模型请求，不改变整案采用。将同一合成路径交 04 和 02 各自独立联验，记录原生、平台、页面边界。无实案操作、无新部署。原件只在本地受控目录，结果见[本批原生验收](../../../../docs/operations/evidence/investigation-v2-parallel-20261215-01/hindsight.md)。

## 既有内部补核与刷新用例

## 目标与范围

同题的模型补核或 Hindsight 刷新与已记录的证据方向有分歧时，分析员需要查明争议在哪些字段，说明自己如何判断，留下新的题答或明确未决事项。后来接手的人应能同时看到之前的答案、模型意见、人工决定及其来源。下一轮只用已提交的正式题答与仍有效的依据。延续[逐题记忆](question-storage.md)、[定向补核](memory-followup.md)和[固定题刷新](hindsight-refresh.md)。

本步只处理在办案中可直接人工复答的原题。已进入跨轮核查的题、待核新成员或待核换版走原有复核入口，不能借此越过校验。分批综合、自动采用、审批或交接流程、复杂成员移出再加入、自动调度、外部 HTTP 与部署均不在本步。未新增模型请求、表或告警交接字段。模型返回、离线复核、人工意见和整案采用各自独立。

[查争议](../../../../services/api/app/socai2/case_service.py#L280) · [复验来源](../../../../services/api/app/socai2/investigation_dispute_sources.py#L179) · [提交合同](../../../../services/api/app/socai2/investigation_memory_contracts.py#L86) · [写入](../../../../services/api/app/socai2/investigation_memory_store.py#L338) · [按序读回](../../../../services/api/app/socai2/case_service.py#L223) · [隔离查验](../../../../docs/operations/evidence/investigation-directions-20261212-01/README.md)

## 输入、处理与输出

1. 内部调用 `CaseService.read_investigation_disputes(tenant_id, case_id, source, question_id) → DirectionBasis`。`DirectionSource(kind, source_id)` 只允许 `followup` 补核分析号或 `refresh` 刷新号。程序在同案加载来源回执及冻结取材包，按题版、调查范围和原件指针核实适用性。调派只改变人，另题更新未改变本题的范围或证据时仍可复核。以题版防止在旧答上重复写。返回清单供内部调用方核实，不能代替提交时的再检查。
2. `load_disputes` 核实模型执行已返回且当时有效。补核沿 `parent_analysis_id` 读回原分析、重验原文及字段映射，用补核的实际答复和 `changes` 确定争议。刷新沿 `refresh_id` 读原件和实际结构答复，核实字段来源、题号、覆盖与核验结果。更正暂停旧答时按[同版历史对照](hindsight-refresh.md#同一步核验发现的遗漏)核查，允许对原先缺少历史对照的冻结答复按同一规则重验，不改原状态。仅限题内可核实的方向冲突。存在其他未解决的输出或来源错误时不把局部判断当作完整候选。已撤回字段、旁题、相似历史和页面导出的复核信息均不可作为本入口的决定来源。
3. `DirectionBasis` 记录 `source, question_id, version, sequence, prepared_artifact_id, result_artifact_id, prior_answer_sequence, items`。每项 `DirectionDispute(ref, field, prior_direction, model_direction, model_reason)` 对应冻结字段号，`BoundField` 保留告警、材料、版次、路径及角色。原题依据从最近正式回答核对，模型方向和理由取实际提交的可见核查项。来源号用于回溯，叶字段值仍查原件。
4. 人工经 `CaseService.write_investigation_memory(tenant_id, case_id, ReviewDirections(...), actor=...) → MemoryReceipt` 提交。继承 `WriteAnswer` 的操作键、原题号、预期题版、结论、答案、更改理由、支持和反证引用、缺口及下一步。另传同一 `source` 和 `decisions[]`。每个 `DirectionDecision(ref, direction, reason)` 必须恰好对应一个争议项。支持或反证须在同方向的正式引用里，背景和无法判断不能进入正反引用。无法判断须交付未决、缺口及下一步。人工必须亲自提供完整答案，程序不依据多数、模型、旧标注或反馈推断结论。有效的其他正反依据不能随本次异议无声丢失或换向。
5. 在原有案锁下重新加载并核对来源、题版及当前指针，按原件绑定所有争议字段并复用确定结论需要直接观察等规则。成功只追加一笔 `answered`，`AnswerVersion.direction_review` 含 `basis` 及 `decisions`，同键重读原回执，原题内容版加一。通过 `read_investigation_memory(..., sequence=...)` 可按变更序号取回前后版本。背景或无法判断作为复核依赖保留，后续更正仍可影响本题，不视作方向证据。旧版没有该字段的读回与序列化不改变。再次取材沿已有题答与依据关系读取，后台操作号和整份模型答复不进入分析输入。
6. 4177 只读当前记忆与变化前后状态，显示每个字段此前方向、模型方向、人工判断及理由、待核下一步和来源入口。旧模型回执和采用状态原样保留，无新增插件或模型计数。不在页面计算正式答案。

## 交接和后续变化

- `prior_answer_sequence` 可以定位本题此前的一次正式回答。新的 `support/counter` 只对本次争议项作方向选择，保留上次仍有效、没有争议的引用。已撤回的引用必须移除。人工判断为背景或无法判断时，该项仍参与更正和换版检查。取材按题在 `uses` 中标记 `reviewed_context` 或 `reviewed_unknown`，只说明此前的审核用途。当前答复及下一步随原题进入新快照。模型原答、后台操作号和完整复核记录留在调查库。
- `memory_dispute_ineligible` 表示来源无法提供完整的方向复核，`memory_dispute_empty` 表示没有待核分歧，`memory_dispute_invalid` 表示原件或来源不能对应。`memory_dispute_stale`、`memory_material_changed` 或 `memory_version_conflict` 要重新看当前题与材料。缺项和引用矛盾分别为 `memory_dispute_coverage`、`memory_dispute_direction`。格式错误或重复决定在输入合同即拒绝。
- [本机模拟复核](http://127.0.0.1:4177/#directions-refresh)和[补核分歧复核](http://127.0.0.1:4177/#directions-followup)已验证两个来源的未决提交、同键读回、下一轮取材和页面追溯。真实证据的方向仍待分析员判断。没有改变正式整案结论。

## 实施与验收顺序

先校验 OpenSpec。本步并行准备来源绑定、题答写入、隔离验收和 4177 只读展示，使用上面同一合同。先跑服务与页面定向测试，验证两个入口、跨案或跨题拒绝、过期、缺项或重复、方向矛盾、未决、同键、历史读回、更正跟随与原题隔离。再用[已保存的补核](../../../../docs/operations/evidence/investigation-followup-20261212-01/README.md)或[固定题刷新](../../../../docs/operations/evidence/investigation-hindsight-20261212-01/README.md)冻结快照在本机隔离 PostgreSQL 还原，采用明确标明的模拟人工输入，走查询、提交、保存、读回与再取材。确认旧原件和另一题保持、正式记忆只推进一次、无新模型请求。前后状态用 4177 浏览器核对。定向清理本批临时资源。程序检查和非敏感验收结论放在 `docs/operations/evidence/investigation-directions-20261212-01`，原始材料留在本机。只核销此步，真实方向与整案采用不据此推进。后续仍按[原计划](implementation-plan.md)处理跨批综合与报告。
