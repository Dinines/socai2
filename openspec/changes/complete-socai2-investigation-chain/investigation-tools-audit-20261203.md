# 调查工具能回答的问题与接入设计

第 6 步沿用同一宗 Case 新增一条告警的场景。应优先修正一个可直接验证的产品问题：模型有时会看到执行器已经能判定无法查询的候选，有时又需要在外观完全相同的候选中选一个。两种情况都能在派发模型请求前处理。建议优先接入的新增能力是核查同一文件摘要在案内其他设备上的观测，数据已有原生落点，适合用来验证从提出问题到证据回读的整条路径。[总体计划](investigation-product-design-audit-plan-20261203.md) · [前一步的知识审计](knowledge-and-memory-use-audit-20261203.md)

## 新告警到原调查问题

1. **单条告警分诊（A）**先按冻结对象尝试资产、历史告警和威胁情报查询，再做本告警判断。程序决定查哪些来源，工具结果和所属告警成对保存。**事件诊断（I）**独立调用模型，按已纳入事件的成员重取与分诊及材料版本匹配的回执。新告警先进入 A；已关联事件是否重跑 I，由事件输入版本与调度条件决定。随后能否续入既有 Case，要再看成员关联和 Case 更新调度。[A 的三个来源](../../../services/api/app/socai2/alert_basic_executor.py#L82) · [I 的回执匹配](../../../services/api/app/socai2/incident_query_receipts.py#L19) · [Case 跟进条件](alert-incident-case-flow-audit-20261203.md)
2. **Case 初步调查（C2、C3）**先由程序按对象、来源、既有成员回执和预算选取背景。初判模型可针对证据缺口选择一个服务端已冻结的工具与对象组合，即代码中的 binding。程序才解析编号并发起查证。I、C3 再看到同一份 A 回执时，原始来源仍只有一份。[C2 选择](../../../services/api/app/socai2/baseline_enrichment_sources.py#L65) · [C3 候选生成](../../../services/api/app/socai2/baseline_analysis.py#L166) · [后续分派](../../../services/api/app/socai2/baseline_dispatch.py#L68)
3. **补查与收口（C4、Deep、C5、C6）**可以围绕原问题直接查询，也可以由 Deep 读现有材料、选择补查，再用实际结果回答。同一 Run、同一冻结绑定只派发一次，后续问题可以关联同一回执。C5 用留存证据构图；C6 读取已取得的证据和问题答案。C3 提出转人工时，调度只记交接，单凭这一步不能认定已创建任务。[绑定复用](../../../services/api/app/socai2/baseline_evidence.py#L127) · [问题、查询与人工分路](../../../services/api/app/socai2/baseline_dispatch.py#L75) · [Deep 循环](../../../services/api/app/socai2/baseline_deep.py#L67) · [C6 对原问题的读取](../../../services/api/app/socai2/case_followup_input.py#L515)

## 现有能力清单

表中“可用”指满足程序准入条件。要确认某站点某次确实查询，应进一步查验该 Run 的执行回执。

| 能力与入口 | 可以回答的问题、返回材料 | 对象、来源、时间条件和解释边界 |
| --- | --- | --- |
| 资产 `assets`（A、C2） | 当前资产库是否登记该主机或 IP？返回匹配方式、主机或地址、资产属性及更新时间 | 租户内 PostgreSQL 资产库按名称、FQDN 或 IP 匹配。取查询时快照，同名或地址复用需再核身份。[选择与查询](../../../services/api/app/socai2/baseline_enrichment_sources.py#L111) |
| 历史告警 `history`（A、C2） | 有哪些已记录告警包含相同对象？可带回原告警、分诊与人工意见 | 按类型、命名空间、对象和事件窗口查 PG，排除当前成员。A 的窗口在代码中固定为告警时间向前 24 小时；C2 使用本轮冻结窗口。同一对象曾出现只能提供历史线索。[A 的窗口](../../../services/api/app/socai2/alert_basic_executor.py#L206) · [历史记录查询](../../../services/api/app/socai2/baseline_enrichment_sources.py#L125) |
| 情报 `threat_intel`（A、C2） | 该指示器在租户情报库中有何标记？返回来源、有效期、标签及原有评分 | 需有明确 IOC 角色与支持的类型，读取查询时有效的情报条目。命中只说明库中有该标记。[资格与类型](../../../services/api/app/socai2/baseline_enrichment_sources.py#L38) · [读取合同](../../../services/api/app/socai2/baseline_enrichment_sources.py#L145) |
| 行为画像 `ueba`（C2 可选） | 用户当前风险画像及其更新时间是什么？ | 输入需有命名空间的用户；PG 画像以租户和账号名匹配，未校验输入命名空间。当前分数属于已有分析。[画像查询及限制](../../../services/api/app/socai2/baseline_optional_sources.py#L25) |
| 知识 `knowledge`（C2 可选） | 哪些资料能解释现象、指引调查，哪些历史告警可供类比？ | 需启用来源；用途检索还需 profile、索引及合格的主题，历史用途另查时间与版本。旧全文模式的返回合同存在已复现的兼容问题。[知识从检索到模型的核对](knowledge-and-memory-use-audit-20261203.md) |
| 身份关系 `graph`（C2 可选） | 当前身份目录能提供哪些账号关系？返回已有身份映射 | 冻结账号、来源开关和身份图读取器共同决定是否查询。按账号名匹配，不能据当前图推断历史身份或因果。C5 案内构图是另外一个步骤。[身份图读取](../../../services/api/app/socai2/baseline_optional_sources.py#L65) |
| 进程 `process_activity`（C3/Deep 提出，C4 查） | 该设备或端点在指定时段有哪些进程活动记录？ | ClickHouse 进程事件，按对象角色、时窗和类别检索。返回记录中的进程、文件、用户等已有观察。父子关系需有相应原生字段。[类型与返回字段](../../../services/api/app/socai2/baseline_evidence_tools.py#L12) |
| 网络 `network_connections`（同上） | 在该设备、源端或目的端附近观察到哪些网络通信？ | 同一日志湖的网络事件，按角色区分设备、源、目的端。按记录返回对端、协议、端口等；通信记录本身不证明由哪个进程发起。[角色与来源绑定](../../../services/api/app/socai2/lake_evidence_v2.py#L39) |
| 认证 `authentication_activity`（同上） | 本设备或端点的认证记录显示了什么账号、动作及结果？ | 同一日志湖的认证事件。v2 选择器仅接受主机名或 IP，用户可作为记录字段返回；目前无法在此工具中按账号跨设备检索。[选择器合同](../../../services/api/app/socai2/lake_query_contracts.py#L13) |
| 产品主机详情 `product_host_details`（同上） | 与该告警来源对应的 CrowdStrike 连接器能否返回此主机当前登记信息？ | 需要冻结来源告警、明确连接器和主机、打开产品源，执行时再核对返回主机与连接器。结果包括产品设备身份、最近可见时间、状态等。查询当前快照，无需案件事件窗。[专用绑定](../../../services/api/app/socai2/baseline_evidence_tools.py#L67) · [只读产品适配器](../../../services/api/app/socai2/baseline_optional_sources.py#L96) |

前三个背景来源已有程序接线。后三个可选背景来源各有独立开关。三项湖工具也需有冻结对象、可用来源、时间窗及预算。v2 绑定带租户、来源域、映射版本、对象角色；未选择 v2 的旧湖路径按源主机名查，来源覆盖能力不同。A、C2 和 C4 的额度及剩余时限各有检查。设计建议把 A 的历史回看窗口移入既有策略配置，保持当前查询口径可复现。[来源开关](../../../services/api/app/socai2/baseline_enrichment_sources.py#L14) · [旧湖合同](../../../services/api/app/socai2/baseline_evidence_tools.py#L83) · [C2 使用额度](../../../services/api/app/socai2/baseline_enrichment.py#L166) · [C4 执行前复核](../../../services/api/app/socai2/baseline_evidence.py#L150)

## 哪些候选会让模型选错或白走一轮

**Deep 会把缺少事件时间的成员也列为可查。** 构造两个不同主机的成员，一条有可靠事件时间，一条缺失。实际 C3 只提供有窗口的绑定；Deep 用 Case 整体窗口判断可用，准备完成的请求里同时出现两类。执行端仍按绑定自己的时间窗判定，缺窗项会跳过。这里复现到真实 Deep 输入构造；未计作实际模型或工具消耗。建议 C3、Deep 和派发器共用按绑定检查窗口的判断，产品快照保留免窗口规则。验收应在同一轮同时放入一条可查、一条不可查和一个无须时间窗的候选。[冻结窗口](../../../services/api/app/socai2/case_execution_input.py#L67) · [C3 筛选](../../../services/api/app/socai2/baseline_dispatch.py#L47) · [Deep 筛选](../../../services/api/app/socai2/case_followup_loader.py#L53) · [执行跳过](../../../services/api/app/socai2/baseline_evidence.py#L156)

**同设备的新告警还可能把合并窗口拉到来源上限之外。** 用 v2 湖查询示例的窗口上限，配置两个合成来源；同一设备、一个成员时，18 个候选全部能生成合法查询。只增加第二个成员，把两条可靠活动时间的间隔设为该上限，两端再加正的调查余量。C3 仍提供 18 项，实际湖查询构造器对 18 项均返回 `invalid_lake_time_window`，在读数据库之前即可判定。触发条件是同设备合并后的时段超过所选 profile 上限。示例上限为 400 天，本次验证的是边界条件，现场发生率未知。建议优先围绕新增成员和原问题生成有证据依据的小窗；确需跨窗，再按预算分段并保存已查、未查区间。[成员时窗](../../../services/api/app/socai2/case_execution_input.py#L45) · [湖查询上限](../../../services/api/app/socai2/lake_queries.py#L169) · [示例配置](../../../deploy/aisoc21/lake-query-3f/query.example.json#L13)

**两个可查询来源，在模型眼里可能只有编号不同。** 上述单成员对照中，后台 18 个绑定都有效，来源隔离正确。去掉选项编号后，C3 选项目录只有 9 种内容，每种恰好重复两遍。两个来源的名字均未进入实际工具展示函数的输出。若问题是“用另一份独立记录核对”，模型没有选择依据。建议优先由程序按本问题所需来源执行或复用；确需模型选时，只显示两个来源的业务区别，例如“当前告警来源”“另一已配置来源”，且这些关系须能从冻结元数据证明。租户、连接器原值和执行参数留在回执。验收应同时覆盖单源、双源和来源关系无法确定的情况。[后台绑定中的来源](../../../services/api/app/socai2/lake_evidence_v2.py#L45) · [C3 选项字段](../../../services/api/app/socai2/baseline_dispatch.py#L56) · [展示入口](../../../services/api/app/socai2/case_model_boundary.py#L142)

**执行失败应回到原问题。** Deep 选到无窗绑定时，跳过查询还会结束本次问题深挖，即使目录里另有可执行选项。同样值得区分的是模型额度和其他工作所需的资源。用真实路由函数做对照，Deep 返回模型容量原因后，后续人工交接、使用留存证据构图的路线都被记为跳过。移除该原因后，两者分别记为交接和待构图。主执行器随后仍独立尝试 C5，仅向待构图路线回填图工件。建议按实际依赖决定哪些动作能继续，让分析员在原问题下看见仍可进行的交接和已得到的图。该对照仅验证路由分支，C5 真实产物须另按 Run 读回。[Deep 的退出条件](../../../services/api/app/socai2/baseline_deep.py#L88) · [容量后的分派](../../../services/api/app/socai2/baseline_dispatch.py#L82) · [C5 与问题路线回接](../../../services/api/app/socai2/baseline_executor.py#L102)

## 新工具接入示例：按文件 SHA-256 核查案内设备观测

**问题。** 新告警里有一份可核实的文件摘要。已有 Case 范围内的其他设备，在相关时段是否也记录过相同内容？当前进程工具可以返回文件摘要，情报工具可以查摘要的已有标签，平台通用猎查也已经支持按 SHA-256 过滤。缺的是从 Case 的原问题选中此查询、冻结设备和准确时窗、按原生事件回读证据的路径。通用猎查使用相对当前时间的回看条件，不能直接代替旧 Run 的固定时间窗。[猎查字段与时间口径](../../../services/api/app/services/lake_hunt.py#L211) · [Case 当前的选择器](../../../services/api/app/socai2/lake_query_contracts.py#L13)

| 接入步骤 | 建议合同及直接验证 |
| --- | --- |
| 1. 确认原生来源 | 已有 ClickHouse `raw_events` 的摘要、文件路径、设备角色、事件类型、事件时间、来源及版本字段。按本轮允许的来源和映射读原生事件。现场哪些设备、哪些事件类型实际填了这些字段，仍需在目标环境核实。[原生表](../../../services/api/clickhouse/001_init.sql#L16) · [入湖映射](../../../services/fusion/app/services/lake_ingress.py#L384) |
| 2. 生成可选绑定 | 拟用工具名 `file_hash_observations`。由程序从冻结成员材料取得**明确、唯一、无冲突**的文件 SHA-256 和原路径；从 Case 取具备设备身份依据的允许设备、可靠时窗、来源及映射版本。关联原问题与摘要出处。缺少摘要、设备角色、时窗或来源时登记未查原因。设备、源端、目的端角色须分别判断，避免拿网络对端代替观察设备。 |
| 3. 配置和目录 | 在所选调查策略中配置名称、可回答的问题、字段及限制，在湖 profile 中使用站点既有范围和预算。模型只看到“按本案文件核查这些设备上的相同内容”、可选范围的业务区别及绑定编号。当前目录会校验策略与代码工具集合完全相等，而且旧有三项湖工具各绑定单一事件类。此查询可以跨类别，需要专用分派分支和返回合同，并保留旧绑定的重放能力。[运行策略与目录检查](../../../services/api/app/socai2/baseline_tool_catalog.py#L8) · [单类查询构造](../../../services/api/app/socai2/lake_evidence_v2.py#L62) |
| 4. 执行与回执 | 只接收冻结绑定和已有问题编号。派发前复核租户、来源、profile 版本、设备、半开时间窗和行数额度。沿用同一事件按原生身份去重、版本可追溯的湖读取；用规范化摘要匹配，以实际原件复核文件摘要、算法和设备角色。保留完整请求、回执、行数与截断。无需新建对外执行接口。[湖读取边界](../../../services/api/app/socai2/lake_queries.py#L149) · [按版本读原件](../../../services/api/app/socai2/lake_queries.py#L298) · [回执保存](../../../services/api/app/socai2/baseline_evidence.py#L238) |
| 5. 回到原问题 | 业务行保留观察设备、事件时间、文件路径（若有）、事件类型，以及能解析到原生事件版本的引用。保存哪个问题请求了它，以及哪些成员提供了选择依据。Deep 判断是否回答了范围问题，C6 的必要字段映射增加该工具的摘要、观察设备及相关时间，分析员可从 Run 追到原件。相同文件的观察只能支持在该设备上“记录过”，文件执行需要进程证据。若只交付有界记录，显示“已返回记录中可见的设备”，不推算全组织首次、末次或总数。[记录的证据角色](../../../services/api/app/socai2/baseline_final_evidence.py#L19) · [Run 读取](../../../services/api/investigation_http/external_routes/cases.py#L221) |

**摘要字段已有一个接入前须处理的差异。** 单独用合成条目运行两端现行函数，入湖能识别仅带标准算法编号的 SHA-256，并保留摘要原有大小写；同一数组含两个不同合法 SHA-256 时，扁平列可保留第一项。两数组间检测到冲突时则会清掉该列。Case 语义投影对原生数组要求有算法名称，对仅有编号的条目没有生成摘要字段；对于名称表示 SHA-256、编号表示其他算法的条目，又可生成摘要字段。建议以原条目为准统一核实规则，同一算法大小写归一后比较，冲突不得产生可查询绑定或可引用命中。这个结论来自函数级对照，现场冲突频率未知。[入湖算法与冲突检查](../../../services/fusion/app/services/lake_ingress.py#L316) · [Case 语义投影](../../../services/api/app/socai2/baseline_semantics.py#L176)

**最小业务验收。** 用一宗 Case、两个已纳入范围且身份明确的设备，加入含同一摘要的新告警。两设备在窗内留下同摘要、不同文件路径时，均能回到原始事件；同名不同摘要、窗外、其他租户或范围外设备不得命中。把输入换成编号与名称冲突时，不提供绑定。把运行条件分别换成未配置、查空、明确失败、派发结果未知、返回超限，逐项核对原问题上的显示。最后重新打开 Case，检查工具回执、引用来源、回答状态三者可分别复核。候选仍为设计，当前未实现或部署此工具。

| 查证结果 | 调查员和下一阶段该看到什么 |
| --- | --- |
| 查到数据 | 提供可引用业务记录及真实归属；证据是否解决原问题由后续判断。 |
| 成功查空 | 已执行的限定范围内返回 0 条，保留该范围；无法据此确认其他设备或时段也没有。 |
| 未查询 | 显示工具与“未查询”，操作人可从回执查看缺哪项条件。 |
| 明确失败 | 单列失败，本轮无有效结果的部分仍待核实。 |
| 结果未知 | 单列未知，留存已接收片段与状态。只有已复核的字段才能按相应角色引用，不能把未知改写为零条或自动重复外部动作。 |
| 截断或同一绑定复用 | 截断单列，已见范围可引用；复用指向原查询回执并关联本问题，不增加独立证据次数。[现行状态与复用记录](../../../services/api/app/socai2/followup_activity.py#L7) |

## 与官方调查流程对照

- Defender for Endpoint 可从告警或设备时间线进入文件，并查看该文件在组织可见设备上的观测。借鉴点是让“在哪些设备见过”成为一个可验证的问题，保留设备可见范围。[Microsoft Defender 文件调查](https://learn.microsoft.com/en-us/defender-endpoint/investigate-files)
- Microsoft Sentinel 的实体页能在相关告警的时间范围展示时间线和调查线索。对本产品，实体相同但两条告警相距很远时，应让分析员知道实际核查了哪一段。[Microsoft Sentinel 实体页](https://learn.microsoft.com/en-us/azure/sentinel/entity-pages)
- SentinelOne 用 Storyline ID 取回产品已关联的一组事件、进程及文件。可借鉴按原生关系继续查证的交互；本产品若只有主机和时间相同，应保留这层较弱的关联依据。[SentinelOne Storylines](https://www.sentinelone.com/blog/rapid-threat-hunting-with-deep-visibility-feature-spotlight/)
- CrowdStrike Falcon Insight XDR 的演示从主机或域名继续查看实际关联进程，再展开进程关系。对本产品，主机快照可作为导航起点，父子关系还要由相应记录支持。[CrowdStrike Falcon Insight XDR](https://www.crowdstrike.com/en-us/resources/tech-hub/endpoint-security/falcon-insight-xdr-walkthrough/)
- Anthropic 的工具设计实践建议按代理实际要完成的任务选择工具，并让返回内容直接帮助下一次决策。本次接入据此把验收落在“能否回答指定设备上的文件观测、能否回到原记录”，同时记录查空、不可查和无法判断。[Anthropic 工具设计实践](https://www.anthropic.com/research/writing-tools-for-agents)

## 验证边界与顺序

本地共运行 **22 项既有定向用例，全部通过**：查询范围、对象角色及状态等 9 项，后续问题路由和复用 8 项，原生文件摘要入湖 5 项。另以合成材料核对混合时窗、双来源选项、湖时间上限、容量后的交接路由及摘要解析，验证止点已逐项标注。11 月 19 日的隔离湖查询批次另有历史验收。当前 21 的来源开关、厂商连通、某个真实 Case 的工具消费与新能力的命中率均未在本步验证。[湖查询用例](../../../services/api/tests/test_socai2_lake_queries.py#L115) · [分派用例](../../../services/api/tests/test_socai2_followup_routing.py#L33) · [摘要用例](../../../services/fusion/tests/test_lake_ingress.py#L83) · [既有隔离验收范围](../../../docs/operations/evidence/lake-query-3f-20261119-01/README.md#L41)

先统一选工具和执行时的准入条件，再解决来源重名和原问题的交接。文件观测工具依赖摘要规则一致、设备角色明确，宜作为第一个新增能力单独验收。下一步为第 7 步，合并前六步的发现，按业务收益、依赖、交接合同影响和最小验收场景排定实施顺序。
