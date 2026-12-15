# 调查知识库与跨案记忆使用审计

调查产品已有三种可以复用的信息：本案前序判断、按租户检索的技术资料与调查指引、从历史告警形成的带版本经验卡。历史验收可以证明知识曾进入真实模型请求，少数请求也有明确引用。尚未找到本产品把一宗 Case 的已采用结论，经复核自动变成其他案件可用的项目经验的正常路径。用户所说的“让新增告警继承已有调查”，应先用好同案的冻结事实、未决问题和证据引用；向其他案件分享经验需要单独的适用范围和来源。[前一步的 Case 会话审计](case-session-context-audit-20261203.md) · [知识使用规格](../../specs/case-purpose-knowledge/spec.md)

## 按用途核对当前能力

| 信息与用途 | 怎样产生、保存、取回 | 进入谁的判断；边界在哪里 |
| --- | --- | --- |
| 同一 Case 的调查记忆 | 保存各 Run 的冻结输入、问题、证据、判断、人工任务修订与采用意见。后续调查按同租户、同 Case、范围和版本取回前序 | 新证据可以修订旧判断，已采用的人工陈述保留身份和范围。证据链沿原件回查；没有使用跨租户向量相似度来恢复案件状态。[前序材料](../../../services/api/app/socai2/case_previous_analysis.py#L178) · [人工修订入口](../../../services/api/investigation_http/external_routes/tasks.py#L36) |
| 技术解释、调查指引 | 通用知识 API 将文档分块存入 PostgreSQL；可显式对选定分块建索引。C2 根据告警观察与标签产生不同用途的检索，读取向量候选，再回权威文档核对版本及适用条件 | 解释现象、帮助选取下一项证据。匹配主题、实体或高相似分都不足以证明本案发生了某种行为。相同版本可合并展示并保留各检索来源。[文档入库](../../../services/api/app/api/v1/endpoints/knowledge_base.py#L282) · [索引和查询](../../../services/api/app/socai2/knowledge_source.py#L29) · [适用性](../../../services/api/app/socai2/knowledge_applicability.py#L32) |
| 历史告警经验卡 | 可显式导入；自动写入只在启用独立开关且 A 已采用等条件下触发。建卡要求完整材料、活动时间和对齐同一材料版本的可用分诊或反馈。存卡、索引、事后复核源版本各有结果 | 检索限定同租户、历史时间窗、可比较主题，排除本案告警并回查最新材料、分诊、人工反馈。历史观察、模型意见、人工陈述分别归属原主体。卡片有用并不表示其中的旧判定获得了独立核实。[写卡与索引](../../../services/api/app/socai2/knowledge_sync.py#L53) · [历史版本复核](../../../services/api/app/socai2/knowledge_history.py#L161) · [向量过滤](../../../services/api/app/socai2/knowledge_vectors.py#L120) |
| 经过确认的项目环境事实、跨 Case 调查经验 | 调查知识以租户为检索范围，未见独立 `project_id` 过滤，也未见专用 Case 关案或采用流程自动发布共享知识。通用平台另有语义记忆的写入、退休、冲突裁决等入口 | 当前不能向分析员承诺“同一项目的所有 Case 均会记住这条意见”。若同租户包含多个项目，需要明确知识范围、版本、负责人和失效方式。通用 API 的存在只证明平台具备相应接口。[专用 Case 管理](../../../services/api/app/socai2/case_management.py#L36) · [通用语义记忆](../../../services/api/app/api/v1/endpoints/semantic_memory.py#L304) · [调查查询实际过滤](../../../services/api/app/socai2/knowledge_vectors.py#L120) |

## 每个模型环节能用到什么

| 环节 | 实际取材路径 |
| --- | --- |
| 新告警 A | 后台查询资产、历史记录、威胁情报。正常分诊没有调用 Case 的用途向量检索。A 结果被采用后才可能触发历史卡同步；这是给将来存资料。[A 查询清单](../../../services/api/app/socai2/alert_basic_executor.py#L82) · [分诊后同步](../../../services/api/app/socai2/stage_results.py#L377) |
| 事件 I | 读取与成员分诊及其材料版本匹配的回执；输入适配器能解释某些历史卡形状，但正常 A 不会因此额外产生一笔知识查询。I 不自行重查知识库。[I 输入](../../../services/api/app/socai2/incident_model_boundary.py#L106) · [回执配对](../../../services/api/app/socai2/incident_query_receipts.py#L19) |
| Case 背景查询 C2 | 登记的可选知识源、加载的配置、可形成的主题、预算和时间共同决定是否查询。有目的向量配置时按技术解释、调查指引、可选历史参考查取；未选择该配置时，已启用的旧知识源可走英文全文检索。后者与当前模型输入的兼容风险见下文。[查询条件](../../../services/api/app/socai2/baseline_enrichment.py#L106) · [适配器选择](../../../services/api/app/socai2/baseline_enrichment_sources.py#L171) |
| C3 初判与缺节补答 | 初判按内容版本、来源角色合并，按阶段用途、成员和字符预算选入业务视图。补答沿用原始请求中已经冻结的知识，没有额外检索动作。[C3 选择](../../../services/api/app/socai2/case_model_boundary.py#L64) · [补答重放冻结材料](../../../services/api/app/socai2/case_c3_completion.py#L89) |
| Deep 首轮、续轮与 C6 | Deep 依问题用途与范围选择，C6 结合未决问题选择，并恢复已经引用的依赖。可选候选来自 C3 保存的输入记录。于是“C2 已经找到了”不保证“后续问题还拿得到”。Deep 查后可继续使用同一冻结上下文，新查询并不自动触发新的知识检索。[后续步骤装载](../../../services/api/app/socai2/case_followup_loader.py#L17) · [分阶段选择](../../../services/api/app/socai2/knowledge_model_input.py#L51) · [后续请求选材](../../../services/api/app/socai2/case_followup_input.py#L530) |
| 同轮显式重分析 | 内部入口读取旧式初始视图及本轮新证据，知识可能随既有 C2 材料带入。其选材与限长走单独路径，不能据正常 C3/Deep/C6 的规则推定这里具有相同的用途筛选。 [重分析输入](../../../services/api/app/socai2/baseline_reanalysis.py#L28) |

**两种 embedding 输入应分开审。** 建索引发送 `title + content`，用途是定位可召回的文档。历史卡的 `content` 是序列化整卡，含原始业务字段、历史判断及版本信息。查询只编码从冻结告警按用途生成的 `selectors[].value`。查询所需的租户过滤、版本证明和追溯身份另存。若目标是找行为相似的历史经验，可以单独设计历史卡的向量文本，让业务观察和角色清楚可辨，并使程序身份字段留在元数据。更改这份文本需要给投影加版本、分别检查在线增量与离线重建；本次没有测量召回质量。[两处向量调用](../../../services/api/app/socai2/knowledge_source.py#L57) · [历史卡结构](../../../services/api/app/socai2/knowledge_history.py#L52) · [响应顺序、维度及数值检查](../../../services/api/app/socai2/knowledge_vectors.py#L57)

## 环境和消费证据

| 时间及环境 | 已有证据 | 尚不能由此判定 |
| --- | --- | --- |
| 2026-11-12，本地隔离环境 | 归档验收记载 A 已采用后写历史卡、调用真实 embedding、完成 Qdrant 索引。同日 21 的发布与运行配置有独立核对 | 21 当日新生产告警是否实际触发了同一自动写入流程；12 月 3 日当前部署开关。[分诊后同步验收](../../changes/archive/2026-11-12-sync-saved-alert-knowledge/validation.md#L20) |
| 2026-11-12，21 的历史验收 | 归档有索引、C2 检索回执与 C3 已收到知识的读回，该笔 C3 未见结构化知识引用 | 当前 21 是否仍加载相同配置；其他调用是否引用；知识对该笔结论实际产生多大影响。[按用途知识使用验收](../../changes/archive/2026-11-12-refine-purpose-aware-knowledge-use/validation.md#L22) |
| 2026-11-12 至 13，隔离环境的真实模型批次 | 公开验收说明分别记录了进入 C3、Deep、C6；Deep 既有明确引用也有收到后未引用，C6 有引用而最终结论未采用 | 同一模型输入中的全部知识均有用、引用正确或已成为项目知识。[真实调用批次的验收说明](../../../docs/operations/evidence/fixed-investigation-20261112-05/README.md#L24) |
| 当前工作树与 2026-12-03 离线交付 | 本地示例启用分诊后同步，仓内 21 的 11 月发布模板关闭该开关，离线生成默认也关闭。离线补充包提供从既有 PG 分块向新集合重建、读回并交接的工具 | 模板之间存在差异，均不能说明 12 月 3 日 21 实际加载状态。离线包的本地验收不能证明某个站点已建好索引、已切换并在调查中使用。[本地示例](../../../deploy/local-investigation/knowledge-profile.json#L84) · [历史发布模板](../../../deploy/aisoc21/streaming-release-20261116-02/analysis/knowledge-profile.json#L84) · [离线生成默认值](../../../deploy/offline/standalone/site_knowledge.py#L44) · 离线交付边界（本机留存 `knowledge-offline-addon-20261203.md`） |

核实新一轮的最短路径是从**同一 Run 的一次模型请求**反查：有效配置和知识源 → 实际 C2 回执及候选处理原因 → 被选业务行与文档版本 → 该请求可见的内容、来源别名 → 原回答对应字段的结构化引用 → 接收器和最终采用记录。每一步分别允许未查询、失败、查空、被过滤、预算省略、有输入无明确引用等结果。明确引用证明原答关联了该材料，对判断的因果贡献仍需独立评价。[知识查阅规格](../../specs/investigation-knowledge-inspector/spec.md) · [当前 Case 意见来源](../../../services/api/app/socai2/case_assessment_sources.py#L26)

## 已复现的缺口和验收方向

### 1. 新增一条告警，会让整轮知识查询从可用变成完全不查

选用仓库的本地知识配置，以不同主题的合成告警调用真实 `prepare` 和 `query`，存储和向量服务使用内存替身。每个成员都满足三种用途，查询长度均合规。4 个成员产生 12 个去重后查询，向量检索执行 12 次；增加第 5 个成员后产生 15 个查询，超过配置上限 12，embedding 与向量搜索均为 0 次。原因是构造器先为所有成员展开用途，读取器再对整批执行上限检查。同主题可能合并，无可用时间或缺少可比较主题时也可能不产生历史用途，所以五条不是通用阈值。[查询展开与合并](../../../services/api/app/socai2/knowledge_config.py#L141) · [整批入口限制](../../../services/api/app/socai2/knowledge_source.py#L64)

**建议优先改成按预算选题。** 先照顾新增或有变化的成员、未决问题以及需要验证的相反解释，并复用同一冻结版本已查的材料。达到上限时记录哪些成员和用途尚未查询。直接验收固定总预算，重复上述场景，再加入可合并的同主题成员，检查新成员获得必要的检索、旧成员的有效材料仍可追溯，未查项不会被写成查空。

### 2. 一条旧索引命中可使同批另一用途的有效资料也无法交付

同一调用中先检索技术解释，再检索调查指引。两份索引都与原文一致时返回两项业务材料。仅修改第二份 PG 原文、保持旧索引时，第一个用途已经在元数据记录一项合格结果，第二个触发版本失配，整次调用抛错；C2 将知识源记为失败，业务行为空。这里应继续拒用旧文档，但可以按候选或用途隔离错误，并保住已验证的其他内容。租户隔离、profile 校验及影响整个传输的故障仍需整批处理。验收同时读候选状态、C2 业务行和后续请求，确保旧内容没有进入模型。[逐候选读回及整批异常](../../../services/api/app/socai2/knowledge_source.py#L88) · [C2 失败映射](../../../services/api/app/socai2/baseline_enrichment.py#L233)

### 3. C2 找到的资料，后续问题未必还选得到

C3 初判先按用途和预算选材，Deep 与 C6 再从这份选后记录取可选知识。用仓内未修改的 Case 配置，在同一批合成 C2 回执中仅改变卡片顺序。目标卡靠前时，C3 和 Deep 的实际请求来源映射都包含它。目标卡靠后时，其他只在 C3 用的材料先耗尽预算，C3 记录该卡因预算省略，两个阶段均可正常构造请求，却都没有这张卡。再把同一批原始候选直接交给 Deep 选择器，目标卡获选。这一差异发生在已取得候选之后，复现覆盖到 Deep 请求构造；C6 的候选来源按代码核对，真实检索出现该排序的频率未知。[C3 材料选择](../../../services/api/app/socai2/case_model_boundary.py#L77) · [后续请求的候选来源](../../../services/api/app/socai2/case_followup_input.py#L406) · [各阶段用途和预算](../../../services/api/app/socai2/knowledge_model_input.py#L68)

建议各阶段按问题从**本轮已冻结且校验过的 C2 候选**选择，保留 C3 实际发送的视图供回查。复用这些候选无需再次调用 embedding。验收固定检索回执，让目标卡与 Deep 问题相关但超出 C3 预算，核对 C3 的省略理由、Deep 对该卡的选入，以及无关卡的排除。

### 4. 旧全文检索的返回合同与当前 C3 知识读入合同不一致

可选知识源打开而没有向量 profile 时，旧查询返回文档标识、正文和匹配方式，合同没有 `content_sha256` 或用途。按该 SQL 的返回形状构造一个命中，经过当前 C3 实际使用的查询条目转换和元数据读取，后者访问 `content_sha256` 时产生 `KeyError`。提供用途与版本的对照可以通过。此验证覆盖行转换层，没有连接 PG 或运行该模式的完整 Case。建议把文本检索作为有明确定义的来源，提供从冻结原件可验证的身份，或明确该模式的可用范围和不可用原因。不可为兼容编造用途、版本或归属。[旧查询合同](../../../services/api/app/socai2/baseline_optional_sources.py#L38) · [C3 读入](../../../services/api/app/socai2/case_model_boundary.py#L64) · [元数据要求](../../../services/api/app/socai2/knowledge_model_input.py#L7)

### 5. 4177 知识引用检查遗漏一种后端已支持的响应格式

对同一结构化引用分别构造 Chat Completions 和 Responses 信封。后端解码器均取到了相同的引用；运行 4177 知识使用检查器的 JavaScript，用同一请求别名和来源映射，前者匹配到 1 处，后者匹配到 0 处。检查器只遍历 `choices[].message.content`，Responses 的合法答案放在 `output[].content[].text`。这影响“原答有无引用”的可见性，不能据此断定该模型没有收到或引用知识。建议按实际协议定位原答，再用已签收的字段路径标出引用是否被接收，同时保留“无法解析”和“已解析但未见引用”两个状态。[后端两种响应的解码](../../../services/api/app/socai2/model_protocol.py#L142) · [4177 知识引用读取](../../../docs/operations/processing_audit_inspector.py#L199)

## 项目记忆的产品取舍

同案延续应围绕未决问题、原证据、反证、人工修订和本轮差异恢复上下文。跨案经验可以从“分析员选定一项可复用发现”开始，记录来源、适用租户或项目、可推广的条件、反例及复核人，并明确修订、撤回和有效期。通用文档当前的删除操作按租户和标题处理分块，不能当作可追溯的知识撤回。Microsoft Sentinel 的 Hunts 可围绕假设关联书签与事件。分析员在 Azure 门户可把选定的结果行连同查询、时间窗和注记保存为书签；Defender 门户支持查看已有书签。这为本产品保留“为何记住、从何而来”的交互提供了参照。[通用文档删除合同](../../../services/api/app/api/v1/endpoints/knowledge_base.py#L353) · [Microsoft Sentinel Hunts](https://learn.microsoft.com/en-us/azure/sentinel/hunts) · [书签及门户适用范围](https://learn.microsoft.com/en-us/azure/sentinel/bookmarks)

验收用同租户两宗 Case。甲案已采用的结论不自动成为乙案事实；选定并发布一条共享经验后，乙案只在范围和条件匹配时取得该版本作背景；撤回后新的调查不再选它，已冻结的旧 Run 仍能解释当时为何引用。若明确引入项目维度，再验证同租户不同项目的可见性。这样可以分别评估“提醒了分析员核对什么”“哪条本案观察最终支持判断”，避免用跨案引用数量衡量调查质量。

## 本步验证与优先顺序

本地运行 18 项既有定向用例，全部通过。其中 16 项覆盖调查查询、历史卡同步与阶段选材，另 2 项覆盖离线知识探测与重建工具。上文五项缺口另以合成材料运行对应的真实函数或检查器，并逐项注明验证止点。未向真实模型发送新请求，12 月 3 日的 21 运行配置、知识索引与实际消费情况仍待核验。[用途与检索](../../../services/api/tests/test_case_purpose_knowledge.py#L113) · [历史范围](../../../services/api/tests/test_historical_alert_knowledge.py#L155) · [同步与版本](../../../services/api/tests/test_historical_knowledge_sync.py#L79) · [后续输入](../../../services/api/tests/test_socai2_case_followup_boundary.py#L593) · [站点探测](../../../deploy/offline/standalone/tests/test_site_knowledge_probe.py#L98) · 离线重建（本机留存 `../../../deploy/offline/knowledge/test_reindex.py`）

优化顺序先解决新增告警导致整批跳查，再让深入调查从已验证候选独立选材，并保住其他用途已核实的材料。兼容旧检索合同、修正 4177 引用展示可分别验证。共享项目记忆另按“选择发现、复核、发布、撤回”的两案流程设计。产品审计下一步转入调查工具，沿同一新增告警场景核对工具准入、执行、结果保存及回到原调查问题的路径。
