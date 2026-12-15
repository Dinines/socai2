# 调查 V2 测试数据与场景设计

2026-12-13 · 09 · 供 00 与产品负责人评审。**07 的两波主线已完成[本机同案流程验收](../operations/evidence/investigation-v2-inrun-20261213-01/07-run.md)。第六、七节的六组扩展场景仅用临时合成输入做过 OCSF 内存试验，尚未实测 Kafka、事件归并、调查、模型与报告。** 旧批保留原状。当前进度见[调查任务](../../openspec/changes/complete-socai2-investigation-chain/tasks.md)，旧验收范围见[V2 记录](v2-test-data.md)。

## 07 优先使用的两波主线

**两轮均在调查任务内自动核题。** 06 按[同轮调用合同](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/task-memory.md#同轮调用合同)接线并完成[直接核验](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/task-memory.md#同轮接线直接验收)。07 用本机独立新批次验证了两波输入。每轮在 `C4.routing` 提交后、C6 启动前，由 Case 执行器自动选题、取材、核查并保存题级结果。外部显式 `run(case_id, task_id, run_id)` 仅属前版流程。旧脚本只复用 source.py 的输入构造与字段检查（本机留存 `../operations/evidence/investigation-opening-20261212-01/source.py`）和 checks.py 的核验逻辑（本机留存 `../operations/evidence/investigation-opening-20261212-01/checks.py`）。后文四波与报告场景独立保留。

| 次序 | 新批输入与前提 | 应见结果 |
| --- | --- | --- |
| 首波 | 同一终端两条独立的 2004 高危告警，`process.name` 相同，`process.pid`、发生时刻和根 UID 各异。外层 `hostname` 与 `device.hostname` 一致，无更优先的源 IP，首战术一致或都缺失 | 先核两个告警、同一事件、分诊与诊断。人工升级该事件，首题选 `member_relationships`，命题为“本次调查涉及的进程名称一致”。逐条核对设备、名称、进程号与时间，名称一致仅支持该命题，不推断同一进程实例。显式确认首答，留首稿 |
| 续波 | 先核正式首答及在办案、原事件索引和剩余容量。相同关联键再来一条低危 2004，进程名称不同，身份独立 | 仍在原事件、原案。读到新增待核、旧答暂停并留待核稿。普通续轮按原题号复查，首波名称为原依据，新增名称为反证。核直接引用和成员覆盖，显式确认后读回反驳原命题的复答与新稿。未得到合格候选时保留实际状态 |

**07 准备新批时要调整等级。** 原分波逻辑（本机留存 `../operations/evidence/investigation-opening-20261212-01/run.py`）已有前两条同名、第三条异名的结构，原构造函数的等级固定且非高危，不能直接满足本轮要求。新合成输入按[等级映射示例](../../deploy/aisoc21/lake-alert-receive-4b/receive.example.json)同时给出内层 `severity_id` 与外层 `severity`，前两条为 4 / high，后一条为 2 / low。先定稿内层，再生成一致的 `raw_event.ocsf_event` 与 `raw_event.source_ocsf_json`，不得在已冻结材料上改级。逐条用 [source_wire](../../tools/testdata/alert_kafka.py) 核身份。只允许 `source`、`connector_type` 以 `lyc` 开头，逐层检查其他字段、嵌套字符串、人工目标、派生输入及读回，不传业务值。

**核对顺序。** 两轮沿用同一 `case_id`。从建案回执和普通检查提交回执分别取得对应的 `task_id`，用 `read_task` 核对该任务唯一活动尝试绑定的 `run_id`。外部复查题级结果只调用 `InvestigationTaskMemory.read(case_id, task_id, run_id)`，在 C6 运行期间和任务结束后按同一绑定核对回执、取材、分析和候选预览。缺少绑定时记录阻断，不按最新记录猜轮次，不补发核查。

1. 首轮人工带目标升案，初始任务自动核查登记原题。复核两条成员依据后，受信人员用 `ConfirmCandidate` 显式确认首答，单独保存并读回首答阶段稿，再投增量。
2. 续波投递后，受信人员先提交事件 `check` 更新诊断，再提交普通 Case `check`，不指定题号。新 C1 纳入第三条成员，原题转待核，旧答仅作历史。执行器自动复查原题。复核人先单独保存待核阶段稿，再核对正反依据及新增成员，用 `ConfirmCandidate` 显式确认复答，另存复核后阶段稿。三份阶段稿均按原报告标识读回，未发布。

两轮按实际取材选路，不调小容量强行分包。只有同题跨包且局部核查齐备时才核综合，未触发记为不适用。独立人工首答或复核与模型候选确认分列。证据缺失可保留未决。

**检查状态。** [07 实测记录](../operations/evidence/investigation-v2-inrun-20261213-01/07-run.md#实测边界与复核)显示两轮题级均为单包 `complete`，整案 C6 交付均为 `partial`。未触发跨包综合，未验证周期触发或结论准确率。09 另用临时结构在内存核过两高一低、三个来源身份、一个主机键及顶层 `/ocsf_json/process/name` 可见性。另配的三条 1007 只用于内存关联检查，两波主线不计入第七节六案合计。

## 一、主案例与分波

值班员面对连续高危告警，需要看出哪条新事实改变了原判断、哪些高危与本案无关，并从报告找到当时的正反依据。真实导出用于核字段和事件自然分布，受控场景用于核指定组合。两者分别记账。

**试验发现。** 同一份端点观察放在 `evidences[]` 和放在项目可读的顶层路径，会产生不同的关联与取材结果。仅凭消息解析成功挑数据，可能无法复核目的地址。优先核实原件字段位置和证据角色。

**目标为 9 条独立告警，其中 7 条高危，归入两个事件，只人工升级一个事件。** 高危只数接收后上游等级为 `high` 的唯一告警，`critical` 单列。本例另有一条中危、一条低危。分诊结论、事件评分、重复消息、独立日志均不参与这个计数。

**原题。** 分析员升级事件甲，选 C1 的 `member_relationships`（成员行为联系），命题为“本案这台终端的相关外联记录均指向同一目的地址”。先比对每条原件的终端、发起端、目的端和发生时刻，再核关联进程。结论只在已冻结范围内有效。相同目的地址不能证明同一进程、授权或恶意性。下文用甲、乙指代事件，用目的地一、二指代不同地址。这些代号和波次绝不进入业务字段。

**归并依据。** 甲为同一终端的活动，乙为另一终端的独立活动。两组各自有稳定且互异的源地址，组内首个战术相同或全部无该标签。依据 [RawAlert](../../services/fusion/app/models/alert.py) 和 [Fusion](../../services/fusion/app/services/correlator.py)，同租户按首个有效的源 IP、主机、用户、域名依次择一，结合类型及首战术建键，无对象退到单警身份。以处理时索引有效期和成员上限为准。目的地址、等级、时间接近和同一产品均不决定同组。投放前须核真实字段与索引，投放后核 `incident_alerts.correlation_basis` 和实际成员。索引过期、容量分流、已有占用或主体不明时保留实际去向，不能改键、改时间或手工塞成员凑结果。

| 波次 | 新增告警 / 高危 | 可见材料与应有去向 | 进入下一波前应核对的变化 | 实测 |
| --- | --- | --- | --- | --- |
| 一，建立原判断 | 3 / 2 | 甲两条高危和一条中危。三笔独立记录，分别侧重进程关联的连接、同端点另一时刻的连接、同端点的相关业务访问。均须有可核的源和目的端，均到目的地一 | 甲 3、乙 0。核每警分诊和甲的诊断后，人工升级甲。冻结全案首题，显式提交初答后保存首稿，记录负责人及授权缺口 | 未验 |
| 二，无关高危 | 2 / 2 | 乙两条高危，时间相近，其中一条也到目的地一，但发起终端、源地址及身份链独立 | 甲 3、乙 2。乙有自己的事件和诊断，未升级。甲案成员、原题、正式答复及引用保持，不能因乙变化暂停甲答或生成甲案进展 | 未验 |
| 三，低危反证迟到 | 1 / 0 | 甲新增一条低危，实际发生在首波两次观察之间，此波才到。相同发起端访问目的地二。无授权原件 | 甲 4、乙 2。核实实际跟随入案后，全案题旧答暂停、可回看，列新增待核，保留题号、命题、分派和下一步。冻结待核草稿，暂不提交人工复核 | 未验 |
| 四，再来多条高危 | 3 / 3 | 甲两条高危分别涉及目的地一、二，乙另到一条高危。核查进程、账号和端点在各时间段的对应关系 | 甲 6、乙 3。仍只有原甲案，甲累计 4 条高危，乙 3 条。续轮找回原题并覆盖两次增量，乙不得入案。显式复核后再存新稿 | 未验 |

每波从 Kafka 开始，按实际受理与跟随回执划界。先确认上一波已落案再安排下一波。波三要先读到待核状态，防止与波四合成一次变化。业务波次、实际入案批次、调查轮次和题级材料分包分别计数。若调度拆批则逐批核对，不能预填序号。仅首次升级由人明确选择事件、调查目标和依据。后续新增沿在办事件跟随，未来按事件等级、事件评分或成员评分升级的规则不计入本次。

## 二、验收矩阵

| 检查点 | 预期与判定 | 保存和读回依据 |
| --- | --- | --- |
| Kafka → 告警 | 每笔身份独立，正文与冻结材料同源。区分实际发生、投递、收到和入案时间。迟到记录按发生时间插回活动次序，按接收次序记调查变化 | 来源对应表、分区和位点、受理回执、`alerts`、`alert_materials`、`alert_source_refs`、分诊任务与结果。ACK 只证实投递 |
| 告警 → 事件 → 调查 | 核两组主对象、首战术、命中原因、版本和逐警去向。乙不因高危进入甲，不自动建案。按当前有效甲事件人工建案，后续只认实际新增成员 | 事件成员与诊断、`case_incidents` 和 `case_alerts` 分开查。逐案核 `allocations[].added_alert_ids`、范围版、`IncidentInflow` 与冻结成员 |
| 原题及正反引用 | 首波同端点观察可支持限定命题。第三波目的地二是直接反例，第四波保留指向目的地一的同向事实和指向目的地二的反证。逐字段核方向，禁止多数表决。来源、角色和时间可比时预期反驳该命题。对象无法绑定、地址角色不一致时应未决，并留具体缺口与下一步 | 首次有效 C1 核题键、案内题号、题干、原命题、范围。以告警、材料号、版本和原字段路径追到 `device.hostname`、`src_endpoint.ip`、`dst_endpoint.ip`、`time`。检测标签、历史意见与授权陈述分列 |
| 暂停与保留 | 全案题在实际新增待核时暂停，低危同等处理。旧版按序号可读，改派不消除待核。无关事件不影响甲。若另有既存 `selected_alerts` 限定题且成员不相交，原答保留。普通首题只有整案范围，限定题另用已有隔离用例检查 | 核 `current_answer`、`previous_answer_sequences`、`pending_inflow_sequences`、题版与责任人。同案普通续轮从 `memory_continuations` 核原题来源、目标轮次和成员并集，不按题名匹配 |
| 跨批核查 | 实际新增的每个成员均须核查，逐一对上入案序号、字段、方向和理由。完整单包按单包核，真实分包才验跨包。局部核查逐字段列支持、反证、背景或不明。综合关系须引用不同包的原字段并覆盖所有相关包，保留低危反例 | 核取材范围、实际计划、局部回执、`relations[].refs`、候选与退回原因。仅单包时本轮综合不适用，跨包能力另列未验。缺包、方向冲突、超限或过期不能冒充已综合。只复用显式核验通过且依据未变的局部结果 |
| 人工复核与交接 | 候选不改变正式答复。显式确认或人工逐项复核后，只解除已覆盖待核。可在暂停期间单独改派一次，接手人应能指出反例、待核项、负责人和下一步。单独改派不计调查进展 | 按同案序号对照 War Room 的进展、分工变化、受影响题和当前待办。分别核 4177 冻结快照与 4188 产品实际可读内容，入口缺失单列。脚本以人工角色提交与产品手工操作分别记录 |
| 阶段报告 | 首稿保留当时正式答复及支持。待核稿单列原题，暂停旧答和候选不作当前依据。复核稿列同一原题的新答、变化理由、正反字段、适用范围与未决事项。旧稿仍可按原版展开 | 每稿按报告号核取材轮次、题版与记忆位置。实体仅来自该稿正式引用的观察属性，不能把其他字段或乙案算入。草稿、整案模型交付、发布、采用和实际处置各自判定 |

若某次核查中断，先按原案、轮次、取材工件和分析号读认领、实际请求与返回。未发送、返回失败、已认领执行未知、已返回但缺合格候选分别登记。未知不重发，不补造用量、局部结论或综合。人工独立复核可单列，不核销模型缺项。以上项目均待本案实测。

依据见[首题登记](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/opening-goal.md)、[在办跟随](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/incident-inflow.md)、[按原题续查](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/pending-continuation.md)、[分批分析](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/batch-analysis.md)和[记忆与报告交接](v2-memory-handoff.md)。

## 三、上下文从哪里来

| 材料 | 允许来源与用途 | 主案例缺口和边界 |
| --- | --- | --- |
| 时间、资产与身份 | OCSF `time` 毫秒、`event_time` 核发生，`created_at` 核封装，Kafka 时间与位点核流转，`alert_materials.received_at` 核接收。按时段核设备、源端、账号、资产台账 | 主案须有可比发起端。共享地址、变更归属或同名设备需独立身份记录。无台账不写资产责任人和业务等级 |
| 进程与文件 | 进程活动、文件活动及原告警中的 `process.name/pid/file.path`，有据再核进程身份、父子、文件路径和指纹 | 进程名或 PID 单独不能证实因果。程序映像路径和被操作文件分开，缺指纹不填 |
| 网络与登录 | 网络活动核源、目的、方向、端口及时间。认证记录核 `user.name`、结果、设备与会话。独立日志须在对应来源可查 | 主案需目的地址反例。没有登录回执不认定登录成功，不把账号同名解释为同一会话 |
| 检测与历史 | `finding_info` 的标题、分析规则、原始等级和标签说明检测来源。仅有相同范围的既有告警、历史卡及判断可供比较 | 重复告警和同源日志不作两份独立证明。历史判断不证明本次性质。无可比历史保留缺项 |
| 业务、授权与人工补证 | 业务用途、变更单、授权对象、人员、时段、允许操作和实际人工任务修订各核来源及适用范围 | 主案起初无授权材料。若后续仅确认首段业务访问，只解释该段，到目的地二的活动仍需核对。评论、附件或建议不能自动算授权、正式答复或执行回执 |

[本机取材配置](../../deploy/local-investigation/investigation-memory-context.json)只默认选择时间、设备主机名、用户、进程名与 PID、映像路径、源和目的 IP、目的端口。已有引用依赖另核。[观察角色](../../services/api/app/socai2/case_data.py)与[实际取材](../../services/api/app/socai2/investigation_context_inputs.py)分别检查。湖中可查、题级可见、正式可引是三项。未查询、查空、失败、未知分开，未接入的资料留缺口。

独立上下文按对应波次先到并读回。首波争取具备同终端的认证、进程和连接记录，第二波只查乙的独立来源，第三波不得提前暴露迟到告警或其独有反例，第四波比对两端点。若早到的日志已能推翻首答，照实写首轮分歧，另选合适窗口验证“迟到”。[现有调查工具](../../services/api/app/socai2/baseline_evidence_tools.py)有认证、进程和网络三类查询，文件仅按实际原件与已接入口核，不假定有独立文件查询。

## 四、来源与入口

### 已找到并只读核过的材料

- [ES 导出说明](../operations/evidence/es-target-json-export-5a-20261119-01/README.md)和[分类样本说明](../operations/evidence/class-samples-tool-design-5a-20261120-01/README.md)对应的本机原件可读。ES 文档及 OCSF 正文与清单字节数、SHA-256 一致，分类样本的 OCSF 文件摘要一致。存在 Detection Finding 和活动结构。分类样本用于查字段差异，不跨样本拼接一次活动。
- [两批告警选样](../../openspec/changes/complete-socai2-investigation-chain/es-ocsf-test-chain-20261124.md)各自的 OCSF 文件均可读，摘要与各自选样清单匹配，逐行告警结构检查通过。优先从这里核自然告警，区分原选样、后配上下文、合成活动和后续副本。部分 ES 材料源自测试回放索引，以上检查不证明独立生产真值、完整上下文或现行接收通过。
- 旧 SOCAI 工程有 [Splunk Attack Data](https://github.com/splunk/attack_data) 的 Sysmon 原件，SHA-256 与该工程 `examples/data-prep/splunk-powershell.source.json` 一致。参考其 `docs/data-prep/datasets-and-scenarios.md` 和 `src/sting_data_prep/mapping.py` 的记录身份、时间及父子进程关系。实验遥测只用来核上下文，保留原件，旧模板的等级和判定另存。

### 既有工具与接入差距

| 入口 | 可复用 | 需要补齐或排除 |
| --- | --- | --- |
| V2 旧发送材料（本机留存 `../operations/evidence/investigation-opening-20261212-01/source.py`）及同案检查（本机留存 `../operations/evidence/investigation-opening-20261212-01/checks.py`） | `message` 的 OCSF 与 RawAlert 包装、`validate_fields`、来源身份、回执和续波前索引核验 | 原演练为同一对象两条加一条，等级固定。原件中的 `process.user.name` 不等于题级默认的 `user.name`。须按源端和目的端实际角色选材。旧执行脚本不重跑 |
| [测试材料目录](../../tools/testdata/CATALOG.md)、[流式生成](../../tools/testdata/streaming_fixture.py)、[分段验收](../../tools/testdata/ACCEPTANCE.md) | S01 的认证、进程、网络和 S04 增量，分段的告警、独立上下文、身份表与旁路期望。S02 授权反证、S03 稀疏材料见[原设计](../../openspec/changes/schedule-streaming-investigation-updates/test-data-design-20261115.md) | S01/S04 固定中危，不能覆盖多高危。上游 55 模板仅经 [alert_scenarios](../../tools/testdata/alert_scenarios.py) 取业务观察。内嵌遥测不等于独立入湖。分段工具不会自动导入人工材料或核销期望 |
| [湖接收校验](../../tools/testdata/ocsf_acceptance_materials.py)和[生成合同](../../tools/testdata/ocsf_acceptance_contract.py) | `Native.validate` 对照现有入湖、选择、接收三个步骤，区分告警和上下文 | 合成器限两项观察、统一等级，主机与账号拼接批次后缀。旧校验还约束后台来源别名。不能照搬为新批生成器，不能把批次或来源标记带进业务对象 |
| [旧评测加载器](../../services/agents/tests/fidelity/)与[仓内材料](../../services/agents/tests/eval_data/) | 有 AIT-LDS、CICIDS 和 MITRE 微型夹具，CTU-13 有读取器。可参考解析结构 | 未核到这四套完整语料。旧转换有 `unmapped.label`、分类答案、缺少稳定 UID、字符串或空时间等问题。另有[人工编写的分诊语料](../../services/agents/tests/eval_data/verdict/README.md)，只供离线评测 |

### Kafka 两种入口分别验

1. **主案优先复用本机 V2 已走过的 RawAlert 入口。** 按实际 profile 的 `alerts.raw` 合同，沿 [source_wire](../../tools/testdata/alert_kafka.py) 核 `id / source_alert_id`、`identity_version=source-v1`、租户、来源、标题、上游等级、带时区的发生与创建时间、`source_event_ids` 和 `raw_event.ocsf_event`。核外层归并字段与内层观察同源，按[投影](../../services/fusion/app/services/socai2_projection.py)回查 `raw_json` 及 `ocsf_json`。此路不能证明原生 OCSF 已入湖。
2. **需要证明原生接入时另用独立批次。** 按[入湖](../../services/fusion/app/services/lake_ingress.py) → [选择](../../services/fusion/app/services/lake_alert_selection.py) → [接收](../../services/fusion/app/services/lake_alert_receiver.py)核原始 OCSF，不能向该入口套 RawAlert，也不双投。核 `metadata.version/uid`、毫秒时间、类与活动、类别及类型一致、初始活动与状态、有效布尔 `is_alert`、标题和等级映射。核 partial 字段来源与冲突。只有符合策略且身份就绪的告警候选才可受理。活动、待核、拒收分别存证。不可变源以根 `metadata.uid` 为准，同身份同文只计一次，异文保留冲突。不能用 `finding_info.uid`、偏移或改写原件制造增量。

## 五、需核实的公开数据与转换方案

发布方资料已查，未下载新语料、转换或试投。以下按用途取舍。实际取用前核版本、许可、署名、来源身份及字段缺失，分别记录原生告警、转换告警、检测衍生告警、独立遥测和受控合成输入。

| 来源 | 推荐用途 | 转换限制 |
| --- | --- | --- |
| [AIT-ADS](https://zenodo.org/records/8263181) + [AIT-LDS v2.0](https://zenodo.org/records/5789064) | **优先补多告警。** 八个实验场景中有 Wazuh、Suricata 与 AMiner 告警和正常业务造成的误报。可在同一场景寻找时间邻近的关联组、独立组及同源日志 | 先选一个场景的一小段。[发布方解析](https://github.com/ait-aecid/alert-data-set/blob/main/analyze.py)区分原日志时间和检测时间。核规则、代理设备与实际源端的角色，防止经 Wazuh 转发的同一告警重复计数。阶段时间标签不作逐警结论，原始等级未核映射前不计高危 |
| [PIDSBench 论文](https://arxiv.org/abs/2612.12181)与[首版发布](https://github.com/LexusWang/PIDSBench/releases/tag/data-v1) | **优先补主机上下文。** 首版 12 次运行含 4 个正常日和 8 个含攻击日。取同一运行的原始 Windows ETW 核进程生命周期、文件和网络活动，溯源图仅辅助核关系 | [作者说明](https://github.com/LexusWang/PIDSBench)指出 OpTC 转换会合并部分行为类型。优先核 ETW，保留时钟、对象角色和进程复用边界。不跨运行拼主机，不用环境特征替代判据。分层标注、逻辑时间及技术标签仅供独立评查。发布清单未提供可直接接入的分级告警流 |
| [Warden](https://zenodo.org/records/4683701) 与 [Microsoft GUIDE](https://arxiv.org/html/2407.09017v1) | 补真实匿名告警的干扰对照及多警事件结构。Warden 用于网络侧，GUIDE 按组织内告警聚合多行证据，保留原事件分组作旁路对照 | Warden 匿名网络标识不能还原资产或授权。GUIDE 时间有扰动，告警创建时间不能冒充实际行为时间。事件级判定、处置和分组不得提前输入。均须另核等级、标题和可关联字段 |
| 旧项目候选 [CICIDS](https://www.unb.ca/cic/datasets/ids-2017.html)、[CTU-13](https://www.stratosphereips.org/datasets-ctu13)、[MITRE 评估](https://attackevals.mitre.org/enterprise/er8)及 [CAR](https://car.mitre.org/) | 前两套补网络流量，AIT-LDS 旧加载器只覆盖 Web 日志的一部分。后两者参考检测覆盖和语义 | 流量分类不能决定告警等级。旧 MITRE 加载器虽标为 2004，仍缺实际发生时间及本项目所需的告警身份和信号。评估结果、分析规则不充当检测回执 |

**转换取舍。** 先核来源原生记录号、时间精度与时区，再按真实对象角色映射。告警须有检测来源、实际信号及可说明的等级映射，才按 Detection Finding（2004）候选核验。等级缺失或含义不一致时不默认中高危。仅有遥测时按语义分别评估进程（1007）、文件（1001）、网络（4001）、认证（3002）等活动。以后若另有检测输出，保留检测来源、版本和输入引用，单列衍生告警。不能从真值倒推事件类别、严重度或 `is_alert`，不能把不同数据集的记录接到同一人或主机上。

**标签隔离。** 新批只允许采集源 `source` 和 `connector_type` 以 `lyc` 开头，来源及租户关联只留后台。批次、波次、抽样规则、原始标识映射、场景名、真值、期望归属、答案和外部数据集标签另放受控对照表，不进入业务消息、模型、知识、人工命题和页面。检查所有嵌套字段、字符串内 JSON、派生内容及读回。旧件含标记则剔出候选或只做离线结构核对，不改原件。来源前缀不提供运行隔离。

## 六、从 APT 溯源报告设计调查场景

按[知识数据清单](../operations/knowledge-data-inventory.json)核对旧 SOCAI 的 `knowledge/2023` 和 `knowledge/2024`。下列五个主题均能定位 Markdown 与 PDF，对应文件大小及 SHA-256 匹配。场景参考表中的发布方公开报告，主体、数量、等级、时序和反证均为本次独立设计。报告只给调查思路，既不导入原文、攻击指令或真实指标，也不把组织名称、报告归因或预设答案写入输入。UNC5537 是经济动机的对照，单独标明。

| 公开报告与场景 | 需要追到哪一步 | 迟到材料、替代解释与应见结果 |
| --- | --- | --- |
| [APT29 定向邮件](https://cloud.google.com/blog/topics/threat-intelligence/apt29-wineloader-german-political-parties) · 邮件网关与终端 | 人工升级终端事件，原题核“被记录的文件和进程是否可追到该收件人的同一封邮件”。网关另案外观察。核邮件标识、收件人、登录主体、文件来源和进程实例 | 同一网关又向不同收件人投递，原终端另有低危进程记录。网关独立变化不暂停本题，终端新增触发待核。缺少附件与落地文件的同源标识时保留未决，不能用标题或时间相邻补链。报告列已见终端行为和待补邮件凭据 |
| [APT42 云端身份调查](https://cloud.google.com/blog/topics/threat-intelligence/untangling-iran-apt42-operations) · 共享出口 | 首先核“相关登录和资源读取能否归于同一账号会话”。对照设备、账号、认证结果、会话和资源，保留共享出口与正常委托两种解释 | 第二台设备用另一账号经相同出口访问。若同事件跟随，暂停整案旧答并保留账号分歧。若分为两事件，不能把另一事件自动写入本案。即使账号不同，也不据此判定操作人或失陷 |
| [APT41 跨组织调查](https://cloud.google.com/blog/topics/threat-intelligence/apt41-arisen-from-dust) · 物流两站点 | 人工升级甲站事件，核“文件操作、进程活动与外联是否足以证明同批资料发生了跨站传输”。乙站相同应用和定时业务是独立对照 | 后到的甲站低危文件观察与乙站进程活动时间相近。只有进程身份、文件实体、会话方向和传输结果同源可核时才可认定传输。缺接收凭据时报告只列各站可证范围，乙站不并案、不计受影响资产 |
| [3CX 软件供应链调查](https://cloud.google.com/blog/topics/threat-intelligence/3cx-software-supply-chain-compromise) · 同名更新 | 对甲终端核“观察到的程序与文件是否均来自已批准发布”。分别对照映像路径、文件身份、版本、签名核验、变更范围和发布时间，乙终端作同名对照 | 低危记录指向不同路径，人工补证仅覆盖首个目录和维护时段。路径差异促使复核，不能单凭路径判定篡改。签名、摘要或来源链缺失时保留未决。交接列已确认范围、待核文件和负责人 |
| [UNC5537 云数仓调查](https://cloud.google.com/blog/topics/threat-intelligence/unc5537-snowflake-data-theft-extortion) · 授权读取与导出 | 人工升级首个来源事件，核“业务报表读取是否已经形成对外导出”。区分账号登录、资源读取、网络活动、导出作业与接收凭据 | 另一来源的高危登录独立办理，本案低危读取仍须重核。即便业务方只确认既有报表，也不扩大到其他资源。缺导出结果、传输量或接收确认时不写数据已外泄，更不据此归因于平台 |

每案沿第二节的同一验收矩阵。人工只选一个有证据的事件升级，外部关联线索保留所属来源。初答、待核、正式复答三个时点分别留稿。缺少调查所需字段时，交接要指出要向哪个系统或责任人核对什么。涉及人工授权时另走人工任务及修订链，不能用告警补写授权。

### 各案的 OCSF 输入清单

每个“高、中、低”各代表一条独立的 2004 检测告警及一条有实际关联的活动记录。“另有”只产生上下文。这里用一对一配对检查引用，真实来源按实际多对多关系保存。数量为**告警 / 其中高危 / 独立上下文**，第一节主案同口径。波次和期望只供核对，严禁写入告警。

| 场景 | 首波 | 后续各波 | 合计 |
| --- | --- | --- | --- |
| 主案 | 甲网络高、高、中，另有认证、进程 | 二波乙网络高、高。三波甲网络低且迟到。四波甲网络高、高和乙网络高 | 9 / 7 / 11 |
| 邮件 | 网关收信中，终端文件高、进程高，另有该端认证 | 网关另一收信高，原终端另一进程低 | 5 / 3 / 6 |
| 身份 | 甲设备认证高、资源读取高 | 乙设备认证低、资源读取高，两者共享出口 | 4 / 3 / 4 |
| 物流 | 甲文件高、进程高，乙文件中，另有甲网络 | 甲文件低、进程高，乙进程高，另有乙网络 | 6 / 4 / 8 |
| 更新 | 甲文件高、进程高，乙同名进程中 | 乙文件高，甲另一文件低 | 5 / 3 / 5 |
| 云仓 | 甲认证高、资源读取高 | 乙认证高、资源读取中，甲另一个资源读取低，另有甲网络 | 5 / 3 / 6 |

### 消息结构与证据关系

按 [OCSF 1.9.0](https://github.com/ocsf/ocsf-schema/tree/1.9.0/events) 核类和活动。公共头使用 `metadata.uid`（稳定字符串）、`metadata.version`、`metadata.product`、`time`（整数毫秒）、`category_uid / class_uid / activity_id / type_uid / severity_id`（整数）。`type_uid = class_uid × 100 + activity_id`。每个来源事件独立标识，告警与原活动不共用身份。

| 输入 | 类 / 活动 | 结构与关联 |
| --- | --- | --- |
| [检测告警](https://github.com/ocsf/ocsf-schema/blob/1.9.0/events/findings/detection_finding.json) | 2004 / 1 创建 | `is_alert=true`、`status_id`、`finding_info.uid/title`、`device.hostname`。[证据](https://github.com/ocsf/ocsf-schema/blob/1.9.0/objects/evidences.json)按观察角色放在 `evidences[]`。`finding_info.related_events[].uid` 指向对应活动的 `metadata.uid`。实测前另核业务读取是否解析该引用 |
| 认证 | 3002 / 1 登录 | `user.name`、`src_endpoint`、`dst_endpoint`、`status_id`。身份与结果分别核，缺会话不推断同一会话 |
| 进程 | 1007 / 1 启动 | `device`、`actor.user`、`process.uid/name/pid/file.path`。仅有启动不能证明读写目标文件 |
| 文件 | 1001 / 1 创建 | `device`、`actor.user`、`file.name/path/type_id`。摘要、签名、父进程仅在原证据具备时关联 |
| 网络 | 4001 / 1 打开连接 | `src_endpoint.ip/hostname`、`dst_endpoint.ip/port` 及有据的主体。端点相近不等于传输完成 |
| [邮件](https://github.com/ocsf/ocsf-schema/blob/1.9.0/events/network/email_activity.json) | 4009 / 2 收信 | `direction_id`、`email.message_uid/from/to[]`、接收端。仅有收信不证明后续打开 |
| [API 活动](https://github.com/ocsf/ocsf-schema/blob/1.9.0/events/application/api_activity.json) | 6003 / 2 读取 | `actor.user`、`api.operation`、`resources[].uid/name`、`src_endpoint`。作业、导出结果和审批需独立证据 |

## 七、内存试验记录

**已做。** 六个独立场景共 34 条逻辑告警，其中 23 条高危，另有 40 条上下文。全部采用临时合成观察，不读取历史业务值作输入。未运行旧生成或投递任务，未下载公开语料，未留存消息或修改配置。按本仓接收示例的等级映射，试验里的高、中、低分别对应 `severity_id` 4、3、2。上下文按普通活动单独检查。数字仅用于本次结构试验。

按相同业务关系比较两种独立结构。第一种保留 `device.hostname`，端点、用户、进程和文件仅在 `evidences[]` 内。第二种专门模拟项目已有顶层观察的输入，相应对象也出现在记录根部。两种结构分别用独立根身份，绝不同时投递或累计计数。第二种只核项目兼容性，不宣称这些附加字段是 OCSF 官方必填，也不建议复制、平铺旧原件。

| 检查 | 本次观察 | 结论范围 |
| --- | --- | --- |
| 原生结构 | 六组均通过 `adapt_ocsf → select_alert → adapt_alert` 的适用步骤。告警生成可受理候选，上下文仅入湖候选，逐项比对原文、来源、类型和关联引用 | 仅本地函数。入湖与选择的示例配置原有库名、来源命名空间不同，内存中以选择示例的范围构造一致输入，未检验站点配置 |
| 告警封装与材料 | 顶层结构另按 `source_wire` 和 `RawAlert` 校验，逐项核来源前缀、业务标记、身份、时间、等级和关联键。用内存封装调用 `project`，核材料原文和来源引用 | 未运行消费者、实际归并、写库或报告生成。未做官方完整 Schema 合规认证 |
| 原题可见性 | 仅有嵌套证据时，主案的目的 IP、邮件与更新案的进程路径、身份案的账号均不能从默认顶层选择器取得。带对应顶层观察的对照可取。独立文件、邮件和 API 记录仍不在默认三类查询中 | 有消息仍可能无法复核。对应题应保留缺口，不能从报告、标题、同名字段或历史卡补成直接观察 |
| 关联差异 | 共享出口案仅有嵌套证据时计算出两个主机键，带顶层源 IP 时为一个地址键。其余五案两种输入均各得两个键 | 仅核 `correlation_key()`。键数不代表保存的事件数，需复核索引有效期、首战术、容量和真实成员 |

**仍未验。** 原生数据能否同时具备这些字段、每个事件是否真实归并、人工升级、原题待核、跨包综合、报告和页面均无本次业务回执。人工说明、发布签名、邮件附件关联、网络传输量及导出回执均未伪造。新批要先核原生字段位置及可追溯性，业务字段合同如需变更另按项目规则处理。

## 八、恢复顺序与补充场景

1. **先核本机自然组合。** 对原选样去重、核出处和既有投递状态，在本机按源端、首战术、发生时间、身份可比性和等级筛查。只回传字段结构、检查状态与缺口。若缺关键组合，保留自然样本作映射对照，另一独立受控批次按第一节设计，绝不修改真实等级或拼接关系。
2. **再准备主案。** 后续实施仅补既有分段材料所缺的逐警等级、多对象、迟到顺序及字段隔离。先核单波材料和独立上下文能否分别读回，再按表推进。真实业务投放前核本机来源、消费范围、调度、索引时限与现有预算。旧批和未知投递只复查。无需新增框架。
3. **按缺口补两类对照。** 其一是局部授权与缺证，只确认部分时段和行为，其他成员仍待核。其二是合法材料换版与未受影响题，沿[原件换版](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/material-revision.md)核旧引用失效、无关题保留与复答，不能拿不可变源同号异文替代。公开扩样先 AIT-ADS，缺主机行为再用本机 Sysmon 或 PIDSBench，各自独立。

**通过口径。** 分别记录接收、归并、范围、题级取材、实际执行、候选、人工复核、报告和两站读回的通过、失败或未验。每项关联本批冻结输入、配置身份、原回执、版本和读回位置。模型调用另留实际输入、Schema、原答、计量和方向核查。只凭 HTTP 成功、产物存在或替身结果不能核销实测。无独立真值不报准确率。

[旧两波核查](../operations/evidence/investigation-v2-memory-run-20261213-01/README.md)已有原题接续和阶段草稿的证据，曾出现局部执行未知、综合未发，不能抵扣本案跨包通过。[按任务自动接续题级核查](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/task-memory.md)仍属设计。本文依据当前工作树，部分入口尚未提交，不代表已部署。
