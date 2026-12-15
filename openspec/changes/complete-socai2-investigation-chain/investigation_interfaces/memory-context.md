# 05 · 已有调查记忆怎样进入下一轮

## 常驻调查同轮取用跨案参考

2026-12-13 · `investigation-v2-history-live-20261213-01` · **同轮单包已取得[真实请求与候选](../../../../docs/operations/evidence/investigation-v2-history-live-20261213-01/07-run.md#调查原轮)，交接时保留待确认候选。** 随后 02 在该案明确确认原题，[05 已从原库读回](../../../../docs/operations/evidence/investigation-war-room-actions-20261213-01/05-live.md)。历史有截断，整案部分交付，严格标记扫描未通过。原案没有查询历史。目标是让调查员在原题核查时能参考过往同类观察，辨别相似处与本案差异。必须以当前原题的本案材料作答。前批[独立回核](../../../../docs/operations/evidence/investigation-v2-history-local-20261213-01/06-cross-read.md)没有投给模型，只作来源可用的依据。

1. **06 核准备与进入条件。** 从 [Case 同轮服务](task-memory.md#同轮调用合同)沿实际扫描或用户发起的任务、尝试、Run、C1 冻结范围及选回的原题进入现有 `run_memory_graph`。复用[本机覆盖配置](#本机-dispatcher-的可选历史配置)。用 `--history-config` 只读装配 `SOCAI2_INVESTIGATION_MEMORY_PROFILE`、`SOCAI2_INVESTIGATION_HISTORY_PROFILE` 和 `SOCAI2_INVESTIGATION_HISTORY_MANIFEST`。取材选 `use_history=true`，题级历史选 `history.source=alert_reference`。核同一运行租户、专用集合、嵌入、本机原库与挂载指纹。若现有路径已通，直接给出可部署配置和核验方法。保持单调度、原周期、题级及 C6 共用的计划、时限和留量。不得为此次验收改动共享知识配置或索引、追加来源、扩大授权范围、增加分析调用或给某案写特判。
2. **06 验选材、请求与读回。** 本案必核原件、题目及原有历史判断优先。可比成员的业务观察用于本地嵌入。按[既有清单和回核规则](#06-专用历史来源)先排除冻结全案成员，再核同租户原库、时间、用途、适用性、版本和指纹。按题及命中成员归属组装 [`questions[].history[]`](../../../../services/api/app/socai2/investigation_answer_review.py)，仅传 `role=historical_reference`、局部 `ref`、关联 `alerts`、有用的 `event_time` 与 `observations`，以及适用的 `triage / feedback`。观察用于比较，分诊与反馈说明当时判断和适用限制。禁入本案正反证映射、成员核查或覆盖统计，不能挤掉必查材料。现有题级分析输出仍是判断、依据检查、变化、缺口和下一步，不增加历史专用生成。[取材分包](../../../../services/api/app/socai2/investigation_context_packets.py)只将历史附到已经包含对应题和成员的包。容量不足按 `history.deferred` 对照，不建历史专包，不把容量排除计作查空或未查。
3. **06 交部署条件。** 复用题级历史、同轮执行和装配的定向用例。在本机隔离验证中核对实际待发视图与取材、请求、结果和候选按号读回。核至少一个有效案外引用、同案排除、失效或回核不符排除，未选择保持原路径。`history_status` 沿用 `matched / partial / empty / not_queried / failed / unknown`，随原回执核排除与截断原因。`partial` 可有有效参考，也可无可用项。不得把不可用来源算查空。插件及检索独立计量，题级生成逐次计入原轮。完成后向 07 交同一私密配置选择与版本核验条件。
4. **07 真实同案验收。** 仅在准备通过后定向装配本机原 dispatcher，核实际加载的版本、配置、清单、同网来源与原预算并保留既有服务。新批从 Kafka 真实分诊、同事件诊断、人工带目标升案，沿原执行器在 `C4.routing` 后、C6 前自动取材核题。逐项对齐本案选题、历史来源回核、入包引用、题级网关实际发出的业务请求、响应及持久化的取材、分析、用量和任务读回。至少一个核实的案外参考实际入题级请求且原链可读回，才记接入实证通过。只查到向量、取材含历史而请求未带、事后离线另查均不算。无可用项保留真实原因，不改材料或条件补命中。
5. **交给产品验证。** 07 交接时留存本案原题的未确认候选，后续由 02 在 4188 复核。只把同案受控指针按本批目录交 [War Room 操作](war-room-product.md#在办案件人工提问分派与确认候选)，不另造题答。分析与产品分别判定，未确认时原 GET 不能出现新正式答复。产品对该候选操作由 02 单写。不因候选产生、核准或查询命中宣称 C6 完整、采用、发布或模型准确。未知执行不重发。

非私密结果放 `docs/operations/evidence/investigation-v2-history-live-20261213-01/`，仅留结构和状态。受控材料只在 `.local/validation/investigation-v2-history-live-20261213-01/`，配置与业务值不入公开回执。

## 本步结果与边界

一案已登记多道原题。分析员选择冻结轮次、一个或多个题号及已读记忆序号。服务从 PostgreSQL 取本题可用答案、正反依据、未决事项和新增告警，交给 LangGraph 组织一次整案取材或按题分批。Qdrant 可补充历史告警参考。每一批可读回，能查哪些材料没有进入本轮。场景覆盖同一冻结轮与显式接续的整案题。复用现有知识服务与本地嵌入配置，不另建通用记忆库。此处交付模型调用前的题级材料，模型答题、综合报告、正式采用、复杂成员调整、通用索引建设和页面重排不在取材步骤内。[本机专用历史来源](#本机专用历史来源的部署与回核)另按清单索引并实读。

[服务写入及读取](../../../../services/api/app/socai2/case_service.py#L280) · [输入与回执](../../../../services/api/app/socai2/investigation_context_contracts.py) · [配置示例](../../../../deploy/local-investigation/investigation-memory-context.json) · [两批隔离验证](../../../../docs/operations/evidence/investigation-context-20261212-01/README.md)

人工复核证据方向后，仍取当前正式回答、未决原因和下一步。[待核项的处理](direction-review.md#交接和后续变化)保留已核为背景或方向不明的原件，作为这道题仍需跟踪的依据。复核原件留后台。

## 本机题级历史召回的独立接入

2026-12-13 · `investigation-v2-history-runtime-20261213-01` · **独立取材已实现，[40 项定向检查及真实隔离取材通过](../../../../docs/operations/evidence/investigation-v2-history-runtime-20261213-01/README.md#直接验收)。常驻站未启用。** [前两批隔离验证](../../../../docs/operations/evidence/investigation-context-20261212-01/README.md)已用 LangGraph、本机嵌入、Qdrant 和 PostgreSQL 取回历史卡。[用户同案实证](../../../../docs/operations/evidence/investigation-v2-inrun-20261213-01/07-run.md#实测边界与复核)未查询历史。本步解决如何在本机明确选择题级历史来源并从原取材入口核到读回。与[周期实证](task-memory.md#本机部署与自然周期同案验收)独立，互不等待、互不作为通过证据。

### 装配和调用

本节记录已验的知识文档模式。新增的[告警引用模式](#06-专用历史来源)只供题级独立选择，另按专用集合和原告警回核。

1. **只为题级读取选来源。** [本机任务装配](../../../../services/api/app/socai2/investigation_task_application.py)沿用 `SOCAI2_INVESTIGATION_MEMORY_PROFILE` 指定取材文件，`use_history` 控制是否查历史。[共用知识配置](../../../../services/api/app/socai2/knowledge_config.py)的 `SOCAI2_KNOWLEDGE_PROFILE` 还供 C2 和分诊后同步使用。增加可选的 `SOCAI2_INVESTIGATION_HISTORY_PROFILE`，只在独立本机验证进程的私密配置中指定原生知识文件绝对路径。复用[同一原生格式、校验和原字节指纹](../specs/investigation-runtime/spec.md#L430)，不新增数据库、第二种知识格式或索引服务。只读加载，取材配置和工件不保存路径、凭据或原始配置。
2. **不改变既有选择。** `use_history=false` 即不查询。未声明题级选择时沿用原有知识配置规则，不增加任何默认目标。显式选择后只允许该文件，空路径、无效文件、协议错误或指纹不符时记录失败，不回落。原生文件必须保留必需用途。题级只用 `historical_case_reference` 和配套 `history`，缺该用途按原合同记未查询。独立配置关闭 `history.sync_after_adopted_triage`，指向本机嵌入和隔离 Qdrant 集合。可变地址、端口、协议、模型、维数、时限与预算由文件提供。
3. **实际调用。** 由 `CaseService.prepare_investigation_context` 接[原 LangGraph 工作流](../../../../services/agents/app/investigation_v2/memory_graph.py)，并行执行 `required / recall`，再 `plan / render`。`ContextWork.recall →` [`recall_history`](../../../../services/api/app/socai2/investigation_context_history.py) 与 [`knowledge_source.query`](../../../../services/api/app/socai2/knowledge_source.py#L101) 当前分别读取知识配置。须让选择器和实际查询用同一明确来源并核对指纹，保留原有换版保护。只从内部传递受信配置选择，不通过业务请求、模型参数或临时改写进程环境切换来源。原 C2、通用索引与同步调用保留原配置。
4. **从命中到可用。** 本案当前问题需要的成员、正反证、旧答状态与未决项始终优先。只按入选题仍可用的成员字段组主题，排除撤回来源及冻结全案，按同租户、历史用途、活动窗口和适用条件查询。既有客户端只读核集合与维度，调用本机嵌入及 Qdrant 检索。命中后回 PostgreSQL 核知识文档、内容摘要和[原告警材料、分诊及反馈版本](../../../../services/api/app/socai2/knowledge_history.py#L161)。只把适用的观察及可用旧判断以 `historical_reference` 放入对应题和成员所在包的 `history`。不挤掉本案材料，不另开历史包，不作本案字段依据、成员、答复或自动采用来源。
5. **保存和读取。** 原 `MemoryContextReceipt.history_status` 与本案 `coverage` 分开。按取材号调用 `read_investigation_context`，从 `PreparedContext.history`、`sources`、`packets[].view.history` 核命中、实际入包、延后和缺口。未查询、空、匹配、部分、失败与未知按原合同区分，历史不可用不阻断可用的必查材料。重读原工件不再检索。无新增调查生成调用、提示词或插件费用归并。

### 直接验证和边界

- 06 用独立本机进程和文件化配置走上述应用入口，复用[历史定向用例](../../../../services/api/tests/test_socai2_investigation_context_history.py)。验证显式选择且未设置全局知识来源时能完成题级取材并保存和读回。再核关闭不访问、显式无效不回退、无专用选择时兼容旧配置。确认通用来源及周期服务配置不变。仅打印校验状态。
- 以隔离合成来源核一个可用历史命中及一次原库版本不符排除，核本案排除、题目归属、历史用途、必查引用不变、历史缺口和按号读回。只读核对已有单包或分包输入映射，不能把历史引用当本案正反证。无需真实生成、重新索引或调用 Hindsight。若只有替身，明确只验装配和调用。真实查询另须有本机嵌入、隔离集合、对应隔离原库和匹配材料。缺少可用隔离来源时保留未验，不碰共享索引或借用实案。
- [Hindsight 显式刷新](hindsight-refresh.md#插件用量与调查次数分开)已有 `refresh_investigation_question / read_investigation_refresh`、调用方明确提供的 SDK 网关与独立计量。本步没有必须补的刷新入口，不在取材时自动调用。[组件取舍](open-source.md#组件如何取舍)沿用隔离结果。现有单跳关系已有原件路径，Graphiti 暂不建另一套关系索引。重复字段的可逆压缩已有按题映射，Lossless Claw 尚有宿主与旁题隔离限制。Mem0 自动抽取、重复记忆和版本兼容风险仍在，不接正式写入。
- 仅本批 `.local/validation/investigation-v2-history-runtime-20261213-01/` 存放私密配置与核对原件。非敏感验证记录写 `docs/operations/evidence/investigation-v2-history-runtime-20261213-01/`。不修改当前 dispatcher、HTTP、周期批次配置或任务状态，不新增消费者或后台同步，不读写业务原件，不操作共享向量库，不外发、不部署，不把前批或隔离结果表述为常驻站启用。

**本步结果。** [隔离实测](../../../../docs/operations/evidence/investigation-v2-history-runtime-20261213-01/README.md#隔离实测)从真实 `task_memory_runtime` 与 LangGraph 进入服务，使用本机 Ollama、Qdrant 和 PostgreSQL 取材并按号读回。原库反馈换版后，旧卡被排除，历史为部分可用，本案必查材料仍完整。临时实例和嵌入进程已清理。未验证生成模型使用历史的效果或常驻站接入，未触碰共享集合。

## 本机 dispatcher 的可选历史配置

**两种模式已分别通过离线装配验证。** 告警引用模式另需[清单绑定与核验](#06-的清单装配与断网核验)，[本批实际清单已核](../../../../docs/operations/evidence/investigation-v2-history-local-20261213-01/06-read.md#定向验证)。 [准备工具](../../../../deploy/local-investigation/product/dispatcher/README.md#可选的题级历史参考)可为原 dispatcher 选择题级历史。省略 `--history-config` 时保留原装配，本机基线为 `use_history=false`。[断网探针](../../../../docs/operations/evidence/investigation-v2-history-runtime-20261213-01/06-dispatcher.md#验证)验证加载路径和策略，[隔离实测](../../../../docs/operations/evidence/investigation-v2-history-runtime-20261213-01/README.md#隔离实测)验证真实取材与换版排除。常驻站未启用，当前 Kafka 批次保持原配置。

### 交给 06 的装配边界

1. **显式选择。** 在[本机准备入口](../../../../deploy/local-investigation/product/dispatcher/README.md)保留原无选项行为。可选 `--history-config` 指向由[配置示例](../../../../deploy/local-investigation/product/dispatcher/history.example.toml)派生的私密本机选择文件。地址、预算、凭据不作为命令行值。用原取材配置的独立副本，仅开启 `use_history`，另用[原生历史配置样例](../../../../deploy/local-investigation/investigation-history-profile.example.json)派生专用知识文件。实际选择含宿主输入、容器绝对路径及按需使用的向量密钥文件绑定。只补非私密字段示例和使用说明，不改在用 `local-sf.toml`、根配置或原取材文件。
2. **只改变本机 dispatcher 的题级选择。** `SOCAI2_INVESTIGATION_MEMORY_PROFILE` 指向启用历史的取材文件，`SOCAI2_INVESTIGATION_HISTORY_PROFILE` 指向专用知识文件。两份文件按容器路径只读挂载。若 `vector.api_key_file` 非空，其容器绝对路径必须对应同一服务可读的只读文件，不把密钥写入环境、覆盖正文或输出。原 `SOCAI2_KNOWLEDGE_PROFILE` 的有无及内容保持不变。不得开启分诊同步、C2 共享知识或索引写入。
3. **兼容已有记忆装配。** 本机已装过记忆覆盖，现有工具会检查环境重叠。先核对原记忆覆盖文件、只读挂载和渲染结果，再用新文件替换配置列表末项的原记忆覆盖。合并后同一环境项、容器挂载目标各一份。不得简单重复叠加同一覆盖或去掉原漂移检查。其他服务、镜像、用户、网络、扫描周期、策略、预算与原挂载保持不变。原文件保留，移除本次选择可恢复原配置。
4. **按容器核实际可用配置。** 同一份选择用于覆盖渲染与探针。按原非特权用户核路径、文件可读、取材容量和并发未变。由 `task_memory_runtime` 加载真实工作流，用 `knowledge_config.load(profile_path=...)` 校验专用文件、原字节指纹、历史用途、`history.sync_after_adopted_triage=false`、嵌入协议和向量配置。端点按容器可达的本机隔离服务与现有访问规则选择，不能把宿主回环地址直接当成容器内宿主。前批临时服务已清理，探针不证明来源连通或集合可用。

### 离线验收

[06 验证记录](../../../../docs/operations/evidence/investigation-v2-history-runtime-20261213-01/06-dispatcher.md#验证)中，3 项定向用例及 Ruff 通过。独立副本经真实 Compose 渲染，默认关闭、显式选择、可选密钥只读挂载及恢复原文件列表均核对通过。原非特权用户在只读、断网的探针容器中加载真实执行器工厂与 `task_memory_runtime`，取材容量和原策略一致。文件冲突、指纹不符或误用容器回环地址会停止。探针资源已清理，未启动调度、重载站点或访问业务服务。常驻站的实际挂载、来源连通和集合可用性仍未验。

## 本机专用历史来源的部署与回核

2026-12-13 · `investigation-v2-history-local-20261213-01` · **本机专用来源已部署，独立库内检索可用，结果为 `partial`。** 前批的[临时实例实测](../../../../docs/operations/evidence/investigation-v2-history-runtime-20261213-01/README.md#隔离实测)与[断网装配](../../../../docs/operations/evidence/investigation-v2-history-runtime-20261213-01/06-dispatcher.md#验证)未留下常驻可用来源。本批不向 `public.aisoc_kb_documents` 写入任何内容，保留原生共享文档路径。只允许读取[前批用户检查](../../../../docs/operations/evidence/investigation-v2-inrun-20261213-01/07-run.md#分步记录)私密清单绑定的新规合成来源。不得读取 `periodic-live` 或其他案件，禁止动 21、原站配置和全局同步，不切换或重载 dispatcher、HTTP、Kafka 或其他原服务。

**本批实证。** [03](../../../../docs/operations/evidence/investigation-v2-history-local-20261213-01/03-service.md#实际部署和核验)部署了专用 Qdrant，持久保存索引和快照。本地 Ollama 使用隔离缓存，由宿主用户进程维持，未注册开机启动。两项服务仅在本机回环提供访问。原站同网络的临时客户端通过宿主网关核验了实际嵌入和新集合的空态。[06](../../../../docs/operations/evidence/investigation-v2-history-local-20261213-01/06-read.md#交接和执行)按清单写入可比观察的向量和引用，逐点读回后换独立进程，以同库核验时点及原回看窗实际检索。每次查询均有可从同租户原件重建的有效引用。原结果上限造成截断，适用条件冲突的候选被排除，未改阈值或补搜。临时容器已移除，专用服务、存储及集合保留。

**如何更新。** [一次性索引](../../../../deploy/local-investigation/product/history-reference/README.md#一次性操作)只接受明确清单和新空集合。新增来源或原件换版不会自动写入。旧引用若与原库版本不符即排除，纳入新版需重新核清单、按新集合显式索引和读回。没有向共享知识表或共享索引写入。默认调查站未切换，原周期任务保留 `not_queried`。

**另核同一冻结题的跨案召回。** [06 事后只读实测](../../../../docs/operations/evidence/investigation-v2-history-local-20261213-01/06-cross-read.md)用已完成周期续轮的原 C1、取材记忆序号、选题与必查材料，在独立进程显式开启历史，调用 `ContextWork.recall → recall_history`。沿用原窗口、阈值和预算，排除冻结全案，仅从前批专用清单取案外引用。可用项经原库重建并按题与成员在内存组包，容量足够。检索仍因上限截断与适用性排除为 `partial`。未重跑调查、写回取材、交给模型或修改原件。真实跨案引用已核，常驻消费及对答案质量的影响未验。

### 03 本机服务独立部署

1. 03 只负责专用持久化 Qdrant 和本地嵌入。用独立项目、网络内专用地址、专用持久卷和新集合，与既有索引隔离。优先复用可用的本机嵌入资源，核本地模型已就绪，无需下载或外发。服务按配置文件确定镜像、模型、协议、维数、集合、端点、访问范围、限额、时限、密钥文件及重启策略。凭据仅留本机。只连必要本机网络，不改变原服务的网络、别名、端口、卷及解析，不向外暴露，不启动消费者、调度、自动建索引或同步。
2. 同网络的独立无消费者探针按实际容器路径加载私密配置，核端点与服务版本、持久挂载、已有资源归属及本地嵌入返回维数。只用无业务信息的探针输入，不读业务库，不依赖 06 的来源清单。确认目标是全新专属集合，既有或归属不明时停止，不覆盖、不清空。按原生 Cosine 与模型维数创建或交接新集合，核实际读回、空态和其他配置不变。缺集合、空集合和服务不可用分别记录。此步只证明服务条件，不能核销检索。
3. 03 在非私密回执登记新增常驻服务、存储、共用网络和已有嵌入资源的归属及保留范围。保留专用服务和卷，只清本批临时探针、临时网络并复查，失败亦然。服务交接仅提供私密文件位置、装配结构及核验状态，不传连接值。原站点和正在等待自然调度的 Kafka 批次完全独立。

### 04 网络活动的取材和原库回核

**适用场景。** 同轮原题选择了网络活动材料，但没有可比的进程名或动作文本。复用 `history.source=alert_reference`，仅在显式允许 `history.network_activity` 并授权双端观察、原生网络类别、动作、协议和结果时启用。先按既有进程、动作取材，若存在原主题就保持原路径。新条件只服务同一题级历史用途，不触及事件分诊或共享知识。旧版中 `applicability.facets` 的 `class_uid` 标为主题，单独的类别仍不在专用嵌入白名单内。缺少明确授权时原记录仍为 `history_topic_missing`。

1. **主题和用途。** 索引与查询按相同原件读取 `class_uid` 和 `activity_id` 确定网络行为类别与动作，校验 `src_endpoint.ip`、`dst_endpoint.ip` 都是实际地址，按 `connection_info.protocol_name`、`dst_endpoint.port` 及 `status_id` 约束可比服务与结果。类型不明、缺必要端点、动作或结果未经选择均不推断。地址只作原件完整性检查。仅将目标服务端口这一有限观察投给本机嵌入，按完整行为与结果归并查询，向量相似性只产生候选。不同结果分别核查，仍受原查询数和时间限制。
2. **回核与输入。** 专用空集合由原清单入口单次建索引。原库按清单租户、时间、原件版本、可用分诊或反馈和指纹重建，排除全案成员。逐项对照网络条件并沿用原适用性限制。标签与分类不作为直接证明。匹配后仅给命中题、命中成员的 `historical_reference` 展示可比业务观察、过去判断和原角色。历史仍为参考，不扩大当前证据或正式答复。无新增生成调用。配置指纹更新必须另备新清单、空集合，旧指纹不能替代。
3. **验收和交接。** 先测显式配置、兼容旧路、索引与查询同投影、弱相似和版本变化排除，禁止弱条件发问。再用本批临时独立 PostgreSQL、隔离 Qdrant、本机嵌入和独立清单，查同条件可用、查询无候选、命中不适用与未查询，核原题读回、不可被当作本案证据。核常驻授权只按既有清单做结构计数，不把新告警或候选自动列为历史。证据落在 `docs/operations/evidence/investigation-v2-closure-20261214-01/04.md`，按受控条件、真实向量与常驻启用分别说明。

### 06 专用历史来源

**为什么单独选择。** 前批只读预检已找到可按原生规则建卡的来源。[通用全文检索](../../../../services/api/app/api/v1/endpoints/knowledge_base.py#L384)可能读到同租户知识表新增的卡，[通用索引](../../../../services/api/app/socai2/knowledge_source.py#L94)还会嵌入标题和整卡，包含采集来源。本批不调用 `import_cards` 和通用 `index`，不写 PostgreSQL，不新增表、共享配置、业务入口或模型分析步骤。复用原卡结构做内存核验，持久新增只在 03 交接的专用向量集合。

**入口与兼容。** [原生知识文件](../../../../services/api/app/socai2/knowledge_config.py#L65)的 `history.source` 可省略，默认 `document`，沿用既有知识文档读写及指纹语义。新增 `alert_reference` 只能由 `SOCAI2_INVESTIGATION_HISTORY_PROFILE` 显式选择绝对路径，配套 `vector.collection` 为专属集合，`history.sync_after_adopted_triage=false`。不得通过 `SOCAI2_KNOWLEDGE_PROFILE`、HTTP、题目或模型切换。共享入口误选、用途不全、配置漂移或集合冲突时拒绝，不回落。`use_history=false` 仍不查。见[专用配置示例](../../../../deploy/local-investigation/investigation-alert-reference.example.json)和[操作说明](../../../../deploy/local-investigation/product/history-reference/README.md)。原站文件未改。

| 步骤 | 调用与检查 | 输出与停止条件 |
| --- | --- | --- |
| 限定原件 | 06 用受控批次清单逐条固定原租户、获准告警和版本。只读 [`source_row → card_from`](../../../../services/api/app/socai2/knowledge_history.py#L52)，核事件时间、完整材料、原件版本及同材料可用分诊或反馈。分诊带来源轮次时核完成状态，反馈可缺 | 仅合格项进入下一步。按原数量和卡片限制留缺口，不按前缀、时间或相似性扩大范围，不补写、采用或修改原件 |
| 双向选字段 | 索引和查询共用同一观察投影。按配置从 `history.observation_paths` 覆盖的可比业务叶字段取值，与 `applicability.facets` 的可比路径核对，至少匹配一个主题字段。按原字段规则归一、稳定排序并遵守容量限制。查询仍只取当题可用成员，排除撤回字段 | 只有可比观察的字段和标量值进入本机嵌入。不得直接嵌入整卡、父对象、标题、采集来源或命名空间、检测标签、标识、历史判断、反馈、提示或回执。不得直接使用混有标签的通用 `selectors[].value`。无可比主题不嵌入，不按样本值修补 |
| 显式建索引 | 03 实读通过后，独立进程核文件原字节指纹、集合归属、维数和目标点无冲突，使用 [`Vectors.check / embed / put`](../../../../services/api/app/socai2/knowledge_vectors.py#L57)，只写本批新集合。写前核原版本，按号读回点并核实集合范围 | 点号用 [`document_id(tenant, card)`](../../../../services/api/app/socai2/knowledge_history.py#L93)。除向量外，只保留原生过滤元数据、原件引用、版本与指纹，见下文。已有点不覆盖，写入未知不重发，未完成项原样留证 |
| 按题检索 | [`ContextWork.recall`](../../../../services/api/app/socai2/investigation_context_packets.py#L106) → [`recall_history`](../../../../services/api/app/socai2/investigation_context_history.py#L116) 在选定专用来源后调用[观察检索](../../../../services/api/app/socai2/investigation_alert_reference.py#L277)，复用 `Vectors.search`。文档模式仍调用 `knowledge_source.query`。沿用历史用途、同租户、回看窗、冻结全案排除、阈值及预算 | 专用路径不查知识表。逐点先核归属、用途、配置、模型、时间与排除范围。本批只允许读明确清单内的源引用，命中范围外不得继续取原件。不得以搜索分数代替核验 |
| 命中后重建 | 始终用受信租户和获准告警引用，回原 PG 只读 `source_row → card_from`。核点号、卡片指纹、告警、材料版本和摘要、分诊和反馈指针、事件时间与实际窗口，再核 [`applicability`](../../../../services/api/app/socai2/knowledge_applicability.py#L32) 和判断可用性 | 仅有效项交给 [`_reference`](../../../../services/api/app/socai2/investigation_context_history.py#L46)，沿用题与成员归属、`historical_reference` 和历史限制。缺失、换版、指纹不符或条件冲突均排除留因，不扩大本案覆盖、不写题答。历史不可用不影响本案必查材料 |

**持久边界。** 过滤沿用 `tenant_id / embedding_model / dimension / purposes / doc_kind / event_epoch / source_alert_id`，用途仅 `historical_case_reference`。携带材料引用、修订、摘要及已有分诊、反馈版引用，保留来源模式、配置和内容指纹。使用 `digest(card)` 核完整原生卡，整卡只在本机内存重建。Qdrant 不保存卡片、业务字段值、嵌入原文、反馈或解释。为兼容[题级引用与取材复用](../../../../services/api/app/socai2/investigation_packet_reuse.py#L156)，专用模式在后台将确定性点号和卡片摘要映射为 `reference.document_id / content_sha256`，标明来源模式，不能据此声称有 PostgreSQL 知识文档。

### 06 的清单装配与断网核验

本节属于专用历史来源的同一步。前批断网装配只证明 `document` 路径。03 的服务探针不读取业务清单，不依赖清单生成。06 负责以下接线和验证。

1. **选择与挂载。** 06 同步更新 [`--history-config` 准备入口](../../../../deploy/local-investigation/product/dispatcher/prepare.py)、[选择示例](../../../../deploy/local-investigation/product/dispatcher/history.example.toml)和[使用说明](../../../../deploy/local-investigation/product/dispatcher/README.md#可选的题级历史参考)。仅 `alert_reference` 需要独立的 `[manifest]` 绑定，`source` 指向本机私密清单，`target` 为容器内唯一绝对路径。覆盖与断网探针均只读挂载同一文件，`SOCAI2_INVESTIGATION_HISTORY_MANIFEST` 仅传该容器路径，不传清单内容。示例只给结构与占位路径。无选择或默认 `document` 沿用原行为，不注入清单。保留原有取材、知识文件、可选密钥检查及全量配置差异核对，其他设置不变。
2. **验证原文件与绑定。** 准备端分别计算取材、专用知识和清单的原字节 SHA-256。[容器断网探针](../../../../deploy/local-investigation/product/dispatcher/probe.py)以原非特权用户从挂载路径重算并逐份比对。复用 [`load_manifest → Manifest.authorized`](../../../../services/api/app/socai2/investigation_alert_reference.py#L43)，以 [dispatcher 配置的租户](../../../../services/api/app/socai2/analysis_dispatch_runtime.py#L27)、已加载的专用配置及其原字节指纹核验。`manifest.profile_sha256` 绑定知识文件，不能代替清单自身的原字节比对。核集合、模式、非空且唯一的告警引用、材料修订与摘要、分诊和反馈版本字段及数量上限。清单缺失、不可读、路径冲突、仅空白改变导致指纹不符或绑定错配时停止，不输出有效覆盖、不降级。不得打印清单、标识或指纹。
3. **直接验收。** 06 用独立副本核默认与文档模式不变、专用模式环境与只读挂载一致、真实工厂断网加载和清单漂移拒绝。离线验证可用结构替身，不向运行站应用覆盖。真实索引与独立读取则必须使用前批指针核成的实际受控清单，同一原字节版本贯穿两端。由[查询入口](../../../../services/api/app/socai2/investigation_context_history.py#L157)按真实调用租户再核清单，命中后只允许回查清单内来源。离线检查和实际回核分别留证。

[本批核验](../../../../docs/operations/evidence/investigation-v2-history-local-20261213-01/06-read.md#定向验证)使用实际清单及容器文件，通过断网工厂检查。`--history-config` 须使用 06 包含清单的组合选择文件。03 交付的服务选择文件本身不含该清单，不能用于告警引用查询。覆盖未应用到原站。

### 直接验收与停止位置

[52 项 API 与装配定向检查及 Ruff](../../../../docs/operations/evidence/investigation-v2-history-local-20261213-01/06-read.md#定向验证)通过。真实库内检索与原件回核见[执行回执](../../../../docs/operations/evidence/investigation-v2-history-local-20261213-01/06-read.md#交接和执行)。冻结全案排除和清单外命中不取原件用替身核过，未新建或重跑调查。

- **06 先定向核合同。** 同步核[清单装配](#06-的清单装配与断网核验)，用既有取材用例及必要替身核默认文档路径、关闭、显式专用选择。检查两端嵌入字段和点载荷、无知识表读写、同租户全案排除、换版拒绝和题级引用读回。替身验证不能替代真实服务。
- **真实来源分段核。** 依赖 03 服务及清单预检。索引结束后换同网络、无消费者和调度的独立只读进程，从文件重新加载专用选择。用批准范围内的实际可比观察作库内检索，按核验时点与配置回看窗核真实嵌入、搜索、命中点和同租户原件重建。只验证历史来源可追溯性，不写调查工件。库内查询不能冒充跨案题级命中。走真实题级路径必须沿用原案冻结窗口和全案排除，不拆同案、假造题目、移动窗口或借其他案补命中。
- **核销按实证。** 分列服务实读、落点与独立检索回核，只有真实检索返回且原件有效才算来源可用。仅能按号读点、空集合、查空、全部被排除、部分、未查、失败与未知分别记录。范围或原生字段不足保留缺口。不得将本步记为常驻站启用、真实跨案效果或当前周期验收。06 按本批标签清理一次性进程、临时容器和临时网络，含失败时复查，保留 03 的常驻服务、卷、专用集合及原站。

**留证。** 私密输入、标识、配置、指纹、回执、原件和值只进 `.local/validation/investigation-v2-history-local-20261213-01/`，目录 `0700`、文件 `0600`。非私密步骤及通过状态分别放 `docs/operations/evidence/investigation-v2-history-local-20261213-01/` 的 `03-service.md` 与 `06-read.md`。

## 接口和顺序

1. [LangGraph 入口](../../../../services/agents/app/investigation_v2/memory_graph.py#L86)的 `prepare_context(service, tenant_id, case_id, request, *, actor, profile_path)` 将 LangGraph 适配器注入 `CaseService.prepare_investigation_context(..., actor, profile_path, workflow)`。`app.socai2.investigation_context_contracts.MemoryContextRequest` 含 `operation_key, run_id, context_artifact_id, expected_sequence, question_ids`。按该轮明确覆盖的题取材。配置文件 `max_packet_bytes, max_concurrency, use_history, observation_paths`，最后一项为允许按路径取出的原件观察 JSON Pointer 列表。开启历史时，优先用显式指定的 `SOCAI2_INVESTIGATION_HISTORY_PROFILE`。告警引用模式还须绑定 `SOCAI2_INVESTIGATION_HISTORY_MANIFEST`。未指定专用文件时，文档模式沿用 `SOCAI2_KNOWLEDGE_PROFILE`。
2. [核原题与原件](../../../../services/api/app/socai2/investigation_context_inputs.py#L26)。先查原回执。读取案内题、题版、来源轮次、材料目录和当前轮 C1。除本轮原题外，只接受冻结输入明确续查的同案原题。核调查范围版和案内成员，发现未登记的范围变化或原件过时拒绝准备。材料按本题成员取一次。独立取材在原答暂停时只保留历史定位。[绑定任务的取材](task-memory.md#选题与实际取材)核对已保存的决定，按序号读同题上一版正式答复并标为历史判断，当前证据仍须核实。保存待核批次、正反引用、缺口、下一步及更正、换版定位。题目和引用使用本轮局部编号，材料号等追溯信息保留后台。程序只选取明确字段，不截断原答，不发起生成式模型调用。
3. [分包与核对](../../../../services/api/app/socai2/investigation_context_packets.py#L12)。`run_memory_graph(work, *, max_concurrency)` 并行调用 `await work.required()` 与 `await work.recall()`，两者仅返回局部键列表。`work.plan(required, history)` 返回批号。整案可放入一包则一次渲染，否则按题分批并分发 `work.render(number)`，汇总返回实际渲染的批号。图只传局部键和批号。按配置限制并发。服务逐项核对完成的批次、必查引用及字节上限，超长单项留明确缺口和原件索引，不假装覆盖。
4. [历史召回](../../../../services/api/app/socai2/investigation_context_history.py#L116)。`investigation_context_history.recall_history(service, tenant_id, context, materials, member_ids)` 只用现有历史告警用途的查询。以本次所选成员产生主题，排除冻结全案，按活动窗口和原件版本复核。文档模式核知识原文，告警引用模式按[受控清单回原告警重建](../../../../services/api/app/socai2/investigation_alert_reference.py#L246)。区分匹配、空、未查、部分、失败、未知。相似度不代表证据方向。历史卡按命中的本题成员限定，仅在必需材料装配后择机补入，超额候选不挤占必查材料。查询仅作当前已知的参考，不声称重建历史时刻可知的全部知识。
5. [保存和读回](../../../../services/api/app/socai2/investigation_context.py#L46)。远程调用不持案锁。保存前重取案锁并核记忆序号、调查范围和冻结材料指针。`source_snapshot` 工件 `socai2.investigation-context.v1` 独立于答案变更序列。`MemoryContextReceipt` 返回 `artifact_id,sequence,mode,packet_count,coverage,history_status`。`CaseService.read_investigation_context(tenant_id, case_id, artifact_id)` 校验工件并返回包含 `packets[].view, packets[].bytes_used, sources, gaps, history` 的冻结结果。原键重读不重查向量库。覆盖只说明装配状况，不证明模型看过或结论正确。

## 如何使用结果

- `single` 和 `batched` 分别表示实际交付一包和多包。`blocked` 表示零包。`coverage=partial` 意味着本案材料有缺口，必须查看 `gaps`。字节上限按每包 `view` 的 UTF-8 JSON 计算，不包含后续模型指令、输出和分词成本。
- 题、材料和历史卡的 `ref` 在 `sources` 查回原题版本、原件及字段用途、匹配范围。过长的字段保持原文在原件中可查，其引用单独保留在缺口对应的来源上。同卡跨多个包命中时，展示限于当前包。`history.items` 保存完整命中，`history.deferred` 记录没有进入任何包的参考。`history_status` 与本案覆盖分开。
- 取材时案件范围、原件或记忆位置发生变化会返回 `memory_context_changed`，调用方须重新读取当前版本再决定是否发起新一轮。同键变更参数、操作人或取材配置会返回 `operation_key_conflict`。单纯重读已存结果不需要重新提交。

## 验收

先严格校验，再并行实施服务、LangGraph、历史查询和独立验证。定向用例核题间隔离、整案与分批所需引用一致、反证、空值、换版待核、不可容纳单项、历史可用和缺口、乱序汇合。用隔离 PostgreSQL 16、Qdrant 和本机嵌入从原生历史告警卡、已落库题答走到正式取材入口，核整案、分批、提交时过期拦截、幂等和同编号读回。保留本地原档，记录通过与未覆盖项，单独清理本批容器和网络。证据放 `docs/operations/evidence/investigation-context-20261212-01/`。
