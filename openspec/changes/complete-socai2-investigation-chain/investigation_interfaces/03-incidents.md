# 03 事件关联与诊断、04 办理分流

[函数及字段](incidents.pyi) · [公共消息](shared.pyi) · [上游告警变化](../alert-intake-triage-design-20261212.md#变化通知怎样读) · [整体分流原则](../alert-investigation-overview-20261212.md#哪些情况立案哪些情况续查)

03 回答哪些告警属于同一次活动、合看出现了什么变化。04 先更新已经受影响的调查，再处理尚未覆盖的独立范围。**当前由人首次升级事件。** 单条告警也能形成事件。补证、反馈或低分反证影响在办调查时，直接检查原问题，无须再次升级。下文为内部接口设计，均省略首参 `ctx: Context` 和共同失败类型 `Failure`。

## 1　从告警变化到事件版本

| 顺序与函数 | 输入、处理与返回 |
| --- | --- |
| 1　`consume_alert(change) → Ack` 调用 `read_changes(change) → list[Snapshot]` | 输入 `AlertChanged`。核对 `ctx.scope`，按告警读取上次完成的序号，调用 [`intake.get_alert`](intake.pyi) 取得逐号 `Snapshot`，包括缺失的中间变化。核对快照内的变化编号、原因及前版。空列表表示已核实的重送。 |
| 2　`find_incidents(snapshot, observations) → list[Candidate]` | 用 `get_observations(snapshot.facts_ref)` 取得原观察，在允许的来源、对象和活动范围内，沿旧成员、旧引用和新对象、行为、时间查候选事件。每个 `Candidate` 列版本、支持、反证和缺口。告警组、同账号或同主机只提供线索，跨组、跨窗仍可关联。 |
| 3　`associate_alert(snapshot, candidates) → Association` | 对快照及候选给出 `Association`。有唯一可证明的活动联系才 `attach`。活动独立可界定时 `create`，可单独解释时 `standalone`，归属矛盾或多个可能归属时 `review`。只有关联已有事件时必须给 `target`。保留原归属、理由、依据及待核问题。 |
| 4　`commit_association(decision) → Ack` | 重验告警消费位置及相关事件版次，按固定顺序锁定新旧归属与活动身份，冲突则重新选候选。保存关系前后版、全部受影响事件、`Impact`、诊断待办，调用第 3 节 `route_change`，一并提交消费位置。返回 `Ack.ref = change_ref`。原决定存入 `prior_ref`，关联新建事件时保存生成的版本到 `Impact.after`。本次只登记待核时也有可见去向。 |
| 5　`resolve_assignment(review) → Ack` | 人工提交 `AssignmentReview`，按 `expected_ref` 读原归属决定，重验当前告警和事件版本、补充依据及理由。也可纠正已判归属。复用 `commit_association` 另存一次关系变化，不再推进告警消费位置。旧决定已变返回 `stale_basis`。 |
| 6　`invalidate_incidents(impact) → Ack` | 接收 [历史依据失效通知](history.pyi) 的 `Impact`。按事件用途与原字段反查现行依赖，将受影响的诊断、风险及关联标为待核，重查归属并经 04 传播。与告警变化重复指出同一撤回事实时只记一次失效，保留两次通知来源。 |

**变化顺序。** 每个序号独立提交。同一消费方和变化 ID 重送返回原引用及 `duplicate`。同号不同内容报 `delivery_conflict`。缺版报 `gap`，不越过缺口。更正先核对旧材料，再检查新归属。原依据已失效时撤出旧关系，即使新对象仍待核也要通知原案。移出后不剩成员时留下空事件版本供回查，停发诊断。重新分组、再评分、补充分诊和人的答复均不增加行为次数。没有业务影响则保留检查依据，返回 `ignored`。

**读回。** 用 `get_change_receipt(origin_ref) → Ack` 按告警变化 ID、人工请求号或历史失效通知号查提交结果。`get_association(ref) → Association` 查该次关联或人工决定，`get_impact(change_ref) → Impact` 查前后事件、增加和撤出的原字段。每次人工决定与诊断都有独立的 `change_ref`，`origin_ref` 指向原变化或该次决定。按 `get_incident(query: GetIncident) → IncidentView` 查成员、时间线、未定时材料、风险、待办和诊断指针。指定版必须精确匹配，只有 `revision=null` 才读当前版。未知发生时间不拿接收时间代替。重复引用同一观察只计一次，不能据告警数推算行为次数。

## 2　诊断一次活动

1. `diagnose_incident(job) → Diagnosis` 领取 `IncidentJob`，锁定该任务的事件版、观察截止时间及策略。用 `get_incident` 和各成员的告警变化号恢复当时材料。后续新版本另行办理。按任务号检查已有结果，已派发而执行结果未知时先核实，不能重复发起模型调用。
2. `plan_comparisons(incident, job) → list[FindHistory]` 按有可靠对象或行为条件的成员生成 `FindHistory` 列表。依次调用 `history.find_history`、`expand_hit`。历史用于解释常见组合和例外，排除本次活动成员的重复佐证。未查、失败、未知或覆盖不全各自说明，历史缺失时当前事实仍可诊断。
3. `prepare_incident(job, incident, history) → IncidentRequest` 按成员调用 `get_observations`、`get_assessment`、`get_feedback`、`get_review`，按需用 `shared.resolve_evidence` 核对原字段。上游分诊要与成员材料配对，过时判断不当现行依据。先保存 `IncidentRequest` 和提示、结构、成员别名及证据映射，只交付下表中的 `body`。按配置为输出预留空间。不能纳入的成员记入 `omitted`。必要反证放不下时停止该次请求，记录 `over_budget`。
4. `call_incident_model(request) → IncidentReply` 判断共同活动、例外和影响，供分析员和 04 使用。保存 `IncidentReply.raw_ref`、可解析的答复和已知用量。`check_diagnosis(request, reply) → CheckedDiagnosis` 校验引用、成员覆盖和来源方向，输出 `CheckedDiagnosis`。保留独立有效项及被拒路径。成员按已分析、经核仍未决、未覆盖分列，三类互斥且并集等于冻结成员。
5. `score_incident(incident, checked) → Risk` 根据配置版本、已核成员风险和可复核的关联、影响因素生成 `Risk`。保存分项来源和缺项。必要输入不足时标明不足，不能拿模型自评或缺省零分替代。紧急信号可直接通知值守人员并保留通知结果，不等首次升级。
6. `finish_diagnosis(job, result, risk) → Diagnosis` 以任务号找回请求和原答，保存结果及错误。可读结果按 `complete / partial` 区分，失败、执行未知、未发送分别为 `failed / unknown / not_sent`。若事件版与证据仍有效且有合格内容，更新诊断指针并为实际判断或评分变化形成新版本、调用 `route_change`。诊断写回本身不再触发同一轮诊断。无合格内容时只留尝试与缺口。旧答仅留原版，`current_at_commit=false`。`IncidentView.diagnosis_ref` 指向该次诊断的 `job_id`。用 `get_diagnosis(job_id) → Diagnosis` 和 `get_diagnosis_input(request_ref) → IncidentRequest` 查回交付与冻结映射。

| 模型字段 | 用途与约束 |
| --- | --- |
| `IncidentInput.members[]` | 局部成员代号、活动时间、原始观察、检测标签、分诊意见、人工陈述及缺口。每个 `VisibleField` 保留局部依据号、角色、字段名和原值。 |
| `relations / comparisons / questions / gaps` | 待验证的活动联系、历史对照、具体问题及局限。相似记录不证明属于同一活动。任务编号、后台指针和调用过程不进入正文。 |
| `IncidentAnswer.findings[] / open_questions[]` | 前者给观察、联系、解释、例外和影响，后者给待核问题。每项列 `members / text / support / counter / limitations`，按原范围使用支持与反证。观察要有相应成员的原始观察。无法证实的内容标为待核。 |

保存采用的原字段依赖时调用 `history.register_uses`。同一条原件经过多个观点引用仍是一份依据。06 核实效果时用固定版事件及其成员的变化号读取发生时间、对象和覆盖缺口。每项判断可沿任务、原答路径和别名找到原字段。模型无权变更成员、分流、升级或办结。

### 事件目录超量时优先核哪些成员

**适用条件。** [事件任务](../../../../services/api/app/socai2/analysis_incident_executor.py#L74)显式配置活动策略且成员数超过 `max_alerts_per_diagnosis` 时，才在全体活动索引上预选。未启用或未超量仍用[最近关联目录](../../../../services/api/app/socai2/incident_inputs.py#L35)。不改变事件归属、逐条分诊、首次升案及调查成员名额。未入选不等于低风险，也不等于已核。

| 调用 | 传入和返回 | 业务规则 |
| --- | --- | --- |
| [capture_activity](../../../../services/api/app/socai2/investigation_activity_store.py#L111) | 事件、活动策略，得到全部成员快照。同一查询另提供临时排序字段 | 对同一来源、时段、动作和范围的可比观察按带类型的结果归类。未能归类的成员单独保留，来源角色和原件版本不变 |
| [priority_plan / select_priority](../../../../services/api/app/socai2/incident_priority.py#L66) | 当前快照、上次完成时的活动、可用的历史发现范围、等级、归入时间、名额，得到有序成员和未核索引 | 先保护同组的唯一异值、上次有原件引用的反证、更正、人工反馈和手工归入项。新范围、新结果和同组差异各优先取代表。原发现涉及的成员和同设备下强实例线索两端优先于普通重复项。高危变化、组代表和无法归类项纳入排序，余下按等级、归入时间和稳定 ID 补位。同名或共享 IP 不能单独提升为强关联 |
| [source_input](../../../../services/api/app/socai2/stage_results.py#L31) | 仅将入选 ID 顺序交给原 SQL 取同版告警、分诊及反馈 | 初次冻结保存 `input_selection.policy=activity_priority`。内部 `selection_priority` 记录活动与排序指纹、前版引用、成员到原件及版本的索引、入选原因、未核状态与关系缺失端。必查项超过名额仍不扩容 |
| [read_incident_selection](../../../../services/api/app/socai2/incident_priority.py#L211) | `store, incident_id, run_id` 返回 `input_artifact_id / input_selection / selection_priority / analysis_coverage` | 内部按原轮读取并核对工件归属和摘要。未选项可按同轮活动引用调用 [expand_activity_member](../../../../services/api/app/socai2/investigation_activity_store.py#L287) 展开。无优先索引的原轮不补造索引 |

**判断边界。** 可确定的是字段差异、已有反证引用和候选关系。程序不会把少数结果、人工反馈或同设备实例命中直接写成业务结论。优先轮的[程序事实](../../../../services/api/app/socai2/program_facts.py#L28)标记 `partial_member_scope`，不能将子集最高等级当作全体自动等级。模型只收到目录外未核数量及范围限制。单次、局部与综合继续按原预算计量。本轮预算容纳不了已选的必要材料时仍按既有保护停止。

**时效与读回。** 发布、历史时效和调查 C1 都按原轮选中成员及材料版本复核。目录外原件更正留给活动判变，不反推已核。未变化时复用原选择，避免本次结果反过来改变自身范围。现有对外选择回执只能表示最近关联顺序。优先轮在[旧接口](../../../../services/api/app/socai2/stage_reader.py#L112)将 `input_selection` 留空，`analysis_coverage` 保留真实状态和实际已核 ID，同时列明 `incident_priority_selection_internal`。新排序及目录外索引只在后台读取。详见[本机验收与未验边界](../../../../docs/operations/evidence/investigation-v2-case-memory-20261214-01/09.md)。

### 事件初诊容量下界

**本次单次表达未通过。** [09 的同案下界检查](../../../../docs/operations/evidence/investigation-v2-batches-live-20261213-01/09-diagnosis.md#不计引用别名的同案补核)表明，不计归属与引用开销且相同文字仅计一次时，必要原文的算术下界在限内。保留现行逐条正文时，即使不计来源别名仍超限。沿[原保护和逐项回查](batch-analysis.md#事件初诊的输入阻断与离线核验)只试过[一种可逆表达](../../../../docs/operations/evidence/investigation-v2-batches-live-20261213-01/09-projection.md)。用成员范围和字段列索引能还原来源、角色、字段原值、版本、顺序与例外，未新增省略。计入说明、索引、差异和完整正文后，用户消息转义前仍超限，整体编码检查也未过。准备字节在限内，网关、令牌和时限未实测。只否决这一种表达，未改变引用合同或接入解析器。

### 事件级分批与整事件综合

[事件综合 V5 设计与验收](incident-synthesis-v5.md)明确程序、局部分析和综合判断的分工，含完整请求与答复示例、容量及 C1 读回。仅新建且显式启用 V5 的分批计划走新协议。单次诊断和历史回执保持原样。

**综合已请求但没收到结果时**，前面各批的签收记录和已知用量保留。本地任务的 `failed / call_timeout` 与上游结果 `unknown` 分开记。没有新的正式判断，不从局部生成待采纳答复。调查只读取仍符合当前材料范围和版本的旧采用判断。详见[正式调度和隔离读回](../../../../docs/operations/evidence/investigation-v2-incident-v5-timeout-20261216-01/05.md)。

**要解决的问题。** 一次诊断装不下全部材料时，分析员如何判断后批低危告警能否推翻前批结论，并查到双方依据？[R4 的 40 项分诊](../../../../docs/operations/evidence/investigation-v2-batches-live-20261213-01/07-run.md#L49)均已完成，事件初诊在发送前失败。未升案，无法据此推算批数。[本机新版](../../../../docs/operations/evidence/investigation-v2-incident-batches-20261214-01/README.md)已实现单次容量拒绝后的完整成员分批。原冻结材料离线复验与[新批 Kafka 到 C1](../../../../docs/operations/evidence/investigation-v2-incident-batches-20261214-01/README.md#入口复验)均完成两批局部和一次综合，覆盖 40 条。原批为字符超限，新批为上下文超限。两次均用真实分词器和回答替身，未重派旧轮，未验证真实模型质量或常驻运行。

#### P1 事件容量的实施与接口

本阶段聚焦 40 条告警能否进入一次完整事件诊断。先对同一冻结输入离线核对单次保护与分批完整性，再用独立新轮核同一事件的步骤、综合结果与下游适用性。历史失败保留。仅改事件诊断内部实现，沿用所选策略的运行总额和原单次保护。告警分诊、Case 压缩、人工升案、外部 HTTP 字段及常驻站均不改。只有明确容量原因才尝试分批，未配足预算仍拒发。

| 责任 | 输入、处理和交给下游的结果 | 直接验收 |
| --- | --- | --- |
| 09 选材和计划 | `incident_model_boundary.project` 复用单次业务视图，保留全域别名及冻结来源。`message_capacity(messages, source_map)` 只返回明确容量原因或空，其他保护拒绝。单次测量也能触发上下文分支。`incident_batch_plan.plan_incident` 使用本轮剩余额度和时间，返回局部请求、最坏综合预留、待核关系和可存计划 | 单次可用不分批。完整成员主批互斥、并集正确，保护命中不绕过，无法预留则全部不发。原批 40 条仅作离线构造与测量 |
| 05 关系与回答 | `incident_batch_contract` 先按全体入选材料定位关系和可回查的证据，生成局部与综合独立消息、Schema 及核验。局部用有限的判断选项、引用与例外，综合重取同版依据，校验跨批清单、成员归属、正反证并恢复原交付格式 | 核跨批两端、弱关联、反证、漏项与错版。正文不代写，空或超界引用不允许发布。全部候选允许的综合输入须能在首发前保守计量，实际综合另测 |
| 06 执行与保存 | `IncidentDiagnosisExecutor.execute` 按单次或分批分流。每个模型步骤留输入用途、映射、原答、校验、用量及失败。共用一个截止时间。只允许最终综合进入原诊断与等级发布，按原运行标识读回计划、各步及最终引用 | 验分批正常完成、途中拒收不发布、零发送原因、旧单轮兼容、C1 仍只使用有效覆盖。不得把局部工件当作独立诊断 |
| 00 对齐与验收 | 复核真实冻结 40 条在原单次边界失败、原约束分批是否可容纳，按本机模板检查打包与隔离新轮 | 分清本地离线测量、数据库读回、替身与真实推理。只在验过的层次记录结果，不核销既有失败或扩大到整案 |

**内部调用约定。** 09 提供 `async plan_incident(prepared, *, gateway, limits, steps, now, reason)`，返回字典 `reason, parts, context, receipt, reserve`，每批 `part_no, prepared, body, measurement, max_output_bytes`。05 提供 `batch_context(prepared)`、`prepare_part(prepared, part_no, context)`、`check_part(payload, prepared, part_no, context)`、`prepare_synthesis(prepared, context, checked_parts=None)` 与 `check_synthesis(payload, prepared, original_id, recorded, request)`。准备返回 `prepared, messages, schema`，综合上界另有保守余量。局部核验返回可序列化结构，综合核验返回原接收合同。后续调整以本节和实现一并核对。所有新步骤均使用原输入策略，不将计划或模型执行台账当作事实。

#### 最小验收

下表列出应满足的验收条件。跨批完整行为链与模型判断质量仍需独立实证，实际已验范围见[分层回执](../../../../docs/operations/evidence/investigation-v2-incident-batches-20261214-01/README.md)。

| 输入与动作 | 应能从同一轮读回 |
| --- | --- |
| 单次可容纳 | 沿原路径只发一次。成员、引用、覆盖、交付和采用规则不变 |
| 容量迫使同一条行为链的登录、进程和文件观察分入不同批，局部均未提出关联。另有同名对象，后批低危告警提供会话归属反证 | 全范围清单仍列出两段关系。预检通过的新轮完成 N 次局部和 1 次综合。综合引用两端原字段和低危反证，能排除或限定错误的登录归属，保留有直接依据的进程与文件关系。同名不能补证。追溯任一判断可回到原批、原版与正反依据 |
| 缺少一端依据、漏答核对项或只选入部分成员 | 证据不足可明确未决并指出缺什么。漏项、漏批、遗漏反证或越界引用不得发布。选取范围外显示未核，不能用已核部分外推 |
| 来源无效、保护拒绝、完整成员装不下，或剩余次数不足 N+1、无法预留综合 | 首发前分别记录原因和未核范围，模型发送为零。未发送不能显示成已核或查空 |
| 分批期间新增、更正或移出成员 | 旧轮按原版可查，新版另登记待核。旧结果不覆盖新版诊断，在办调查能收到实际变化 |

#### 从入口到调用计划

**入口。** [提交诊断](../../../../services/api/investigation_http/external_routes/analysis_submissions.py#L38)返回任务回执。[调度器](../../../../services/api/app/socai2/analysis_incident_executor.py#L74)按[本轮目录策略](#事件目录超量时优先核哪些成员)限量选取成员，由[事件执行器](../../../../services/api/app/socai2/incident_diagnosis_executor.py#L163)按冻结材料分流。单次能容纳就沿用原合同和原核验，只有明确容量超限才转入分批评估。Case 的题级分包在下游独立执行。

**内部合同。** 前端不指定批数、成员或预算。[单次接口](incidents.pyi#L108)不扩充分批字段。新流程使用原任务、轮次和成员别名，局部与综合各自有业务消息和回答字段约束。运行记录、预算、调度详情留在后台。

| 顺序与实际函数 | 目的、输入和返回 |
| --- | --- |
| 1　[plan_incident](../../../../services/api/app/socai2/incident_batch_plan.py#L305) | 只在单次容量超限后执行。用本轮入选目录、冻结字段、角色、材料版本和证据别名建立关联清单，划分主批，预留一次综合。返回各批请求、计量、关系与预留。计划回执的 `mode` 为 `batched` 或 `not_sent`，沿原单次路径无此计划 |
| 2　[prepare_part](../../../../services/api/app/socai2/incident_batch_contract.py#L164) | 判断主批内的事实、冲突和例外。读取本批完整成员的观察、时间、对象、检测标签、有效分诊、人工陈述和按原范围选用的业务背景。只允许引用对应成员的已映射证据。输出该步消息、Schema 和答复字节上界 |
| 3　[check_part](../../../../services/api/app/socai2/incident_batch_contract.py#L200) | 仅接收逐成员的 `members`。核完整交付、成员一一对应、支持与反证各自归属。通过时返回 `part_no / source_binding / members`，只交后续综合。局部不生成整事件等级或独立诊断 |
| 4　[prepare_synthesis](../../../../services/api/app/socai2/incident_batch_synthesis.py#L120) | 检查各批齐全和同版来源。按成员和角色组织原值与引用表，加入关系清单中的跨批两端、核对号及逐成员局部判断。首发前用局部答复上界预留，实际综合前按校验通过的答复重测 |
| 5　[check_synthesis](../../../../services/api/app/socai2/incident_batch_synthesis.py#L242) | 核 `diagnosis / business_verdict / severity_opinion / members / findings / open_questions`。发现用 `check_ids` 指向关系、`source_ids` 和 `counterevidence_ids` 区分正反依据、`determination` 给出 `supported / excluded / limited / unresolved`。未决须给出缺口和覆盖对应范围的待核问题 |

**局部字段。** [LocalMember](../../../../services/api/app/socai2/incident_batch_contract.py#L32) 用 `alert_ref` 标明成员。`assessment` 取 `observed / conflict / unknown`，`state` 取 `summarized / unresolved`。`support` 是一条支持引用，`counterevidence` 最多一条，冲突必须保留反证。`exception` 标记例外。`gap` 取 `none / identity / time / context / missing_source`，缺来源会被拒收。`cross_check` 仅标方向，取 `none / identity / chronology / ownership / outcome`。局部没有自由文本发现列表，也不动态创建跨批核对号。

**还原发布合同。** [综合校验](../../../../services/api/app/socai2/incident_batch_synthesis.py#L159)恢复 `Finding.support` 和 `Finding.counterevidence`，按原交付合同返回 `result / validated_members / delivery / use` 等字段。局部反证和例外要在对应发现内保留其成员及方向，不能放到其他发现中抵数。核对项缺漏、重复、引用越界或有未读成员时拒收，只保留原因和原答。仅合格的综合提交[原发布入口](../../../../services/api/app/socai2/incident_diagnosis_executor.py#L118)。

**分批条件。** [消息与来源检查](../../../../services/api/app/socai2/incident_model_boundary.py#L226)区分字符保护、准备字节超限和其他拦截。正常构造后若实测上下文超限且有多个成员，也可尝试分批。来源缺失、版本错配、其他保护拒绝或原因不明均不转分批。目录未选全须保留缺口，不能扩大为事件全量覆盖。

#### 先检查全范围关联，再决定分批

1. **先列候选。** [batch_context](../../../../services/api/app/socai2/incident_batch_contract.py#L120)核对全体入选成员的来源角色、归属与字段路径，保留可核的单成员观察和人工陈述。仅原始观察参与[关系提取](../../../../services/api/app/socai2/incident_batch_contract.py#L63)。对进程与父进程、会话、文件、端点按对象类别、属性、适用设备和带类型的原值匹配，沿同值成员顺序连接相邻持有者。保留同一字段的多个不同值。身份或设备范围冲突标为弱线索，只能未决。
2. **按完整成员分批。** 有明确设备范围的实例标识或哈希等强线索优先放在同一批。仅同名、共享地址不证明身份。[重复字段展示](../../../../services/api/app/socai2/incident_batch_plan.py#L26)用历史依据、角色、字段、带类型的值与显示文本区分。符合条件时共用一行，按成员顺序保留引用和记录位置，保留同一成员重复出现的次数。主批互斥且并集等于入选目录。不能硬拆完整成员或跨成员共同证据。原说明、差异与例外保留。
3. **拆开的候选必须逐号核对。** 即使局部都未标待核方向，已识别的跨批候选仍进入综合。每个核对号须出现一次且包含两端成员和依据。弱线索要作确定判断，两端还须各有其他原始观察。局部标了待核方向但无相应关系核对项时，缺少核对依据应保留未决。
4. **仍需验证的能力。** 当前是指定字段的相邻匹配，尚未穷举所有组合、时间因果或多跳登录链。全体入选成员都参与建表，不表示所有可能关系已核清。低危唯一反证必须保留，真实模型能否识别、限定或排除错误归属仍需独立验证。

#### 唯一预算决策

**仓内本机模板已将 [`incident_diagnosis.max_model_calls`](../../../../deploy/local-investigation/investigation-policy-case-v1.toml#L29) 从 2 调至 8，已通过 [07 离线核验](../../../../docs/operations/evidence/investigation-v2-event-budget-20261214-01/07-policy.md#判定结果)。新版分批已接线，常驻站未切换。** 仅调整事件轮调用上限，其他限制不变，以[各轮冻结策略](../../../../services/api/app/socai2/stage_results.py#L182)为准。原 2 次容不下任何 N ≥ 2 的分批计划。新上限下，同轮尚未用额度时，N 次局部加 1 次综合（N+1）最多允许 7 个主批。单次可用沿用原流程。调大上限不会自行启用分批或重派旧轮。

**8 次能否用满还取决于材料。** 按[原模型预留](../../../../deploy/local-investigation/investigation-policy-case-v1.toml#L58)，每次输出 12288 令牌、安全余量 1024。若首发前按 8 次全部预留，共占 106496 令牌，整轮 131072 令牌中仅剩 24576 供所有输入、模板与封装合计使用。每次仍受 65536 令牌上下文、原字符与字节检查约束。整轮共用 300 秒绝对时限，不按批重置，不借 Case 额度。

1. **首发前核综合上界。** [计划器](../../../../services/api/app/socai2/incident_batch_plan.py#L305)构造全部局部请求、跨批核对项和去重后的同版证据表，按局部判断矩阵的最大编码长度与综合答复上界预留。逐次检查消息字符、准备字节、上下文和令牌，包含输出与安全余量。原字符保护为 60,000，准备字节仍按原配置。综合无法容纳时不发首批。
2. **按整轮准入。** [扣除已用及有效预留](../../../../services/api/app/socai2/baseline_analysis.py#L58)后，剩余次数须覆盖全部局部和综合。待发各步的输入、输出上限与安全余量合计不得超过剩余令牌，分步耗时预留不得越过同一绝对截止时间。任一完整成员或综合放不下，预算不足或上界无法确认，首发前记 `not_sent` 和具体原因。每次发前按实际请求复测并保留后续额度。中途不足则停后续，保留已发记录，不能把整轮记为零发送。执行未知先核原回执。

#### 保存、读回与流式变化

- **同轮保存。** [执行与计划读取](../../../../services/api/app/socai2/incident_batch_execution.py#L161)沿原 `run_id` 记录输入工件、计划、各步请求与原答、用量和失败。`read_incident_plan(store, incident_id, run_id)` 核对归属、步骤、指纹与映射，返回 `plan / attempts / state / stop_reason / delivery / publication`。没有分批计划的旧轮返回空，不补建历史。当前为内部读取，尚无本批计划或关系逐项复查的新产品接口。
- **按关系复查。** 计划记录核对号、两端成员及主批、依据和强弱。按原答、成员与来源映射可回查冻结材料及正反引用。将其组合成可从一条发现打开两端原件的详情页仍属后续设计。
- **覆盖与发布。** 事件总数、冻结入选、实际已核分别计。按[原定义](../../../../services/api/app/socai2/incident_delivery.py#L32)区分已判断、已核未决和未覆盖。分批路径缺批、遗漏必要引用、存在未覆盖入选成员或综合未通过时不发布。只有合格的综合才进入事件结果与等级提交。
- **执行中材料变化。** [提交时](../../../../services/api/app/socai2/stage_results.py#L300)额外比较[冻结与当前输入](../../../../services/api/app/socai2/incident_inputs.py#L9)，排除本轮风险输出和采集快照时间等无关差异。执行中换版导致依据变化时，旧轮保留结果，`current_at_commit=false`，不推进当前指针。仍遵守较新结果优先规则。
- **事件到 Case。** 首次由人升级。显式选择活动策略的在办案可按接收资格先收，不重复升案，旧配置仍需匹配当前输入的终态回执。C1 仅使用[实际覆盖与本案范围相交](../../../../services/api/app/socai2/case_incident_material.py#L335)的适用内容，保留案外成员的原范围。局部判断和弱线索不自动成为案内正式答复或跨案记忆。

## 3　办理分流与在办更新

`route_change(change: Impact) → Routing` 在关联或诊断提交时运行。**先处理所有受影响调查，再分流其余范围。** 原件一到即可让相关问题进入待核，模型诊断稍后补到时再按变化更新。

| 函数 | 决定与输出 |
| --- | --- |
| `affected_cases(change) → list[CaseImpact]` | 按旧版依赖以及新版事件、对象和活动范围找回相关调查，按案合并为 `CaseImpact`。直接影响、仅有线索、动摇已结案依据、查明无关分别记录。即使无直接引用，范围扩大也要复核依赖原范围完整性的判断。受影响问题难以缩小时列全部待核范围。 |
| `route_case(change, impact) → Route` 调用 `build_case_delta(change, impact) → CaseDelta` | 在办且确认影响时重验案件状态和当前版，构造下一个材料版的 `CaseDelta`，调用 `shared.append_delta`。保留新旧依据、有关事件与具体问题。仅移出部分成员更新事件版，整个事件退出才列 `removed_incidents`。一个变化对一宗案只送一个差异，逐案限定原件范围。 |
| `route_case` 的其他分支 | 候选仅保留待核线索，已结案且受到影响时登记 `review_closed`，持久投递 `response.flag_review(ReviewSignal)`。信号带原案版本、来源、证据、问题与理由。保留原结论。已查明无关记 `unaffected` 和核查依据。 |
| `remaining_scopes(change, cases) → list[PromotionScope]` | 依事件、对象、行为、时段和问题扣除已覆盖部分。按当前事件版登记可独立办理的范围及 `scope_ref`，范围不清则先待核。候选线索不算已纳入。 |
| `decide_route(decision) → Route` | 人工按当前办理记录确认或排除候选、继续待核或独立办结。确认候选须给实际联系依据，重新检查案件状态后调用 `route_case`。排除候选只结束这一条关联线索，独立范围仍保留原去向。归属尚未明确的先走 `resolve_assignment`。办结只针对可独立解释、无遗漏影响的范围，必填理由和复查条件，不关闭关联案件。 |
| `get_routing(change_ref) → Routing`、`get_route(route_ref) → Route` | 前者按 `change_ref` 查本次各范围办理结果、升级记录及规则评估，后者按 `route_ref` 查固定版。保留关联调查、受影响问题、办理理由、后续条件和信号或差异编号。 |

剩余范围缺依据记 `review`，同时列出待核点与下一步。确认存在独立问题的事件记 `awaiting_promotion`。不强制认领或签收。单条已解释的告警可独立办结。新线索要求调查时先确认所属事件。所有去向都要可追溯，等待处理不会自动变为办结。

## 4　人工首次升级与后续配置

- **人工入口。** `promote_incident(request: PromoteIncident) → Promotion` 校验当前事件版、非空范围、调查目标、初始依据和具体疑问。每道首题 `Goal` 有类别、标题 `title`、明确的待核命题 `proposition`、适用范围和第一步核查。空事件、未定归属或依据缺失返回明确失败。人工升级不要求达到分数门槛。若由 06 决定另行办理，核验 `referral_ref` 与已保存的 `refer_incident` 决定、事件及证据是否一致。人工提交明确独立的新范围，重新核对覆盖。其他首次升级传空。重开原调查由 06 办理，不经过本入口。
- **配置入口。** `route_change` 对未覆盖的独立范围调用 `evaluate_promotion(incident, scope_ref, policy) → Evaluation`。当前策略为 `manual`，不自动提出申请。后续仅显式启用 `automatic` 时才按事件等级、事件分数、成员分数组合匹配。等级按顺序比较，分数按原精度比较下限。只用有效的 `scored`。成员规则记录命中的具体成员。任一命中或全部命中按配置判定，缺值会影响结论时返回 `insufficient`，不默认命中。匹配后由目标模板和本次依据形成相同的 `PromoteIncident`。配置缺失或矛盾时该项评估返回 `invalid_profile`，分流记录缺口和人工入口，仍提交在办更新。
- **统一提交。** 两条路径调用 `ensure_opening(request, evaluation_ref) → Promotion`。人工传空，自动路径必须回查有效的匹配及提案。按业务范围、事件身份及规范化的调查范围确保唯一。范围按对象、行为、适用时段及调查主题核对，不随评分、告警数量、申请人或文案改变。锁内重查现有覆盖。完全覆盖返回 `covered` 并记录本次触发理由。对同一已覆盖范围的新补证仍要经过 `route_case`，不能因复用调查身份丢失变化。部分重叠先处理原案影响，仅对明确独立的剩余范围办理，不清楚时返回 `review`。已结案事项先复查，不能当作未立案自动重建。
- **第一版。** 在同一事务生成调查身份、范围占用、初始问题身份与 `Opening`，再调用 `append_delta` 保存首个 `opened` 差异、第一版快照、待核问题和待发消息。此时 `case.revision=1`，`reason_ref` 定位 `Opening` 及触发理由。05 通过 `get_opening(reason_ref) → Opening` 恢复首题与依据。提交后向 `cases.apply_delta` 投递，返回 `opened` 只表示已经登记。人工与自动并发时只产生一个首版，另一次保留自己的理由并指向同案。
- **再次读取。** `get_promotion_scope(scope_ref) → PromotionScope` 查事件的独立问题范围，`get_promotion(request_id) → Promotion` 核实该次申请，`get_evaluation(evaluation_ref) → Evaluation` 回查规则命中、缺值、对应成员和当时提案。评分回落不会自动关闭调查。

## 5　提交失败与直接验收

`ctx.request_id` 限定同范围、同操作的提交身份。相同请求返回已保存的结果，外部操作换内容报 `conflict`。自动升级请求按触发变化、策略及范围派生稳定请求号。所有按版本读取的入口找不到原版返回 `not_found`，不得回退当前版。提交不明先按原请求或变化号核实。未确认前不重发模型请求或另建调查。关联、分流、调查变更及其待发记录一起提交，失败不推进消费位置。异步发送失败保留待发记录，按原消息身份接续。收到新版依据时旧版结果不能覆盖当前指针。

建议直接走通一条路径。单条告警形成事件，人工升级时并发命中同范围规则，核对只读到一个调查首版及两个触发理由。再乱序送达低分反证和跨事件更正，核对先补齐中间变化，旧事件及新事件同步更新，原调查标出待核，另一案只有候选线索。最后查回旧版归属、旧诊断和首题依据。已结案时相同影响只产生复查线索。

## 6　从归属预览到持续跟随（设计）

- **确认范围。** 从告警进入时用 [`get_alert_routing(alert_id)`](continuity.pyi) 查材料版、归属决定及各范围去向。调用 `preview_promotion(incident, limits) → ScopePreview` 核对事件版、对象、活动、时段与选中成员，展示排除项、冲突及建议首题的来源。预览不建案。提交时按 `scope_ref` 重验原选择，过期要求重新预览。
- **记录跟随决定。** 03 保留事件成员关系和诊断版本。04 按案保留范围、跟随方式、排除项、理由和前后版本，引用原材料及诊断。选择 `follow=incident` 时只跟随限定范围内的新成员，同一事件至多一个活跃跟随案。`follow=selected` 仅纳入明确选择的成员。用 `change_membership(command) → Ack` 排除或恢复指定成员、停止跟随事件。排除后须显式恢复，停止跟随保留已纳入记录。
- **更新与读回。** 新告警、成员变更和更正先核对原案的跟随范围及旧依据用途。受影响的在办案经 `route_case → append_delta` 更新，低分反证同样进入待核。停止跟随后，旧引用被撤回仍通知原题。用 `get_routing → get_route` 查当次去向，按差异对应的案版用 `read_delta` 查变化。仅剩余独立范围考虑首次升级，当前人工办理，后续按配置启用事件等级、事件评分或成员告警评分规则，按 `get_evaluation` 回查触发依据。

### 04 → 05 本机已接入的部分

[在办事件跟随](incident-inflow.md)只读取分配回执里实际加入本案的成员，与待核批次一并提交。已留全案题进入待核，指定告警题按交集判定。首次升级仍由人工发起。[新一轮人工复核](recheck.md)可按原题逐批核对已入案的新增告警，提交后仍能按旧序号读回。完整增量消息、跨题传播、自动复核与通知属于后续计划。
