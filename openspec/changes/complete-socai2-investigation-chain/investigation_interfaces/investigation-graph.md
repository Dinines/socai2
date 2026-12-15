# 调查图谱 · 从一个问题查到原件，再决定下一步

2026-12-12 · 适用于 Case 调查、[War Room](war-room.md)和[阶段报告](stage-report.md)。[产品页入口](#产品页入口和题目来源)先连接现有四类读取。指定报告组合查询、实时材料校验及其余设计见[接口分工](#接口分工)。

**图谱帮助分析员决定下一步查什么，并解释当前判断为什么成立、为什么需要重查。** 进入一宗调查，优先打开选中的原题，看正反依据和缺口。需要了解行为时再看原记录中的对象关系。新告警入案后看哪些题被影响。确需扩大范围时单独探索其他告警。模型也可以按题取回相关原件，避免把整案关系和全部历史重复塞进每一轮。

[直接跳到场景表](#一个入口四种用法) · [字段和调用顺序](#拟议内部调用) · [记忆与模型](#记忆与模型怎样使用) · [分步验收](#逐步实施与直接验收)

对应[调查工作台 P299–303](../../../../docs/requirements/ai-soc2-requirements.md#p299)、[活动关系 P304–308](../../../../docs/requirements/ai-soc2-requirements.md#p304)和[报告 P244–250](../../../../docs/requirements/ai-soc2-requirements.md#p244)。这里先解决对象、关系及依据。攻击入口、传播、技术映射、影响范围和 IOC 认定分别需要独立依据。

## 产品页入口和题目来源

首个产品步骤只在 SpiritHub 的案件关系图及 War Room 接通已提供的读取。会话里的场景示意不能充当产品交付。保留 `/cases/:caseId/attack` 与 `run` 旧链，图上可直接切换四个场景。War Room 提供每题的查依据入口。用 `scene` 选场景，`qid` 定位原题，参数有误不静默换题。无需新增数据库读写、业务端点、模型调用或改变告警合同。此入口与下文新增图谱服务的实施顺序分别记录。

1. **题目从哪里来。** [基础调查](../../../../services/api/app/socai2/baseline_context.py#L198)预设五道业务题和一项程序覆盖检查。生成一轮上下文时按实际案件范围固定题目。[目录](../../../../services/api/app/socai2/investigation_catalog.py#L147)将覆盖项单列。题干取自[本轮 C1](../../../../services/api/app/socai2/baseline_context.py#L345)，预设题不会全部登记。[带目标的单事件人工升案](opening-goal.md)由升级人选题键，填写待核命题和下一步。首次有效任务冻结 C1 并绑定尝试后，执行器在同一事务内调用 [ensure_opening](../../../../services/api/app/socai2/investigation_opening.py#L70)，按原提交人身份执行 [OpenQuestion](../../../../services/api/app/socai2/investigation_memory_contracts.py#L38) 登记一次。后轮沿用原题。无目标不自动补题。内部仍可显式登记。题干、命题、答复及方向分别取原记录，候选确认人取自[实际复核写入](task-memory.md#分析结果怎样交给复核人)，不能从登记人或当前负责人推断。此处不表示已有前端目标表单、自由提问或聊天转入。演练登记和首答（本机留存 `../../../../docs/operations/evidence/investigation-answers-20261212-01/scenario.py`）、后续入案（本机留存 `../../../../docs/operations/evidence/investigation-incremental-20261212-01/verify.py`）、模拟确认（本机留存 `../../../../docs/operations/evidence/investigation-confirm-20261212-01/confirm.py`）与改派（本机留存 `../../../../docs/operations/evidence/investigation-war-room-20261212-01/room.py`）分别有脚本，不能当作生产触发证明。
2. **查依据、看变化。** 读取同案 `GET /war-room` 已登记的记忆快照，标出序号。不根据时间、题目或图位置拼接。查依据按用户所选题只画当时有效答复的支持与反证，每个引用保留方向、来源角色、字段路径、告警、原件和版次，选择后可查详情。待复核不画旧依据。看变化按已保存的变化定位原题，区间前后状态与单次答复对照分别标明。分派单列。缺题或接口错误明确显示。
3. **看关系、找线索。** 复用已有成员或调查底图及保存快照。找线索由用户选择后才调用 `GET /exploration-candidates`，按接口显示候选、两端匹配来源及无结果状态，不能导致保存或纳入。跨场景不把当前搜索结果当作原题证据，也不把同案告警自动连线。
4. **本步验收。** 先做 OpenSpec 严格校验。沿用 [War Room 联调](war-room-product.md)的两层 HTTP 与本机隔离库合成案件。定向组件验正确题号、引用方向、待复核、旧关系入口、区间变化和只读候选。用浏览器实际从 War Room 进入四个场景，核对接口返回、切题、刷新、来源详情和窄屏。核对本步只读请求及读取前后记忆，记录缺失来源和原有检查差异。验收记录保存在 `docs/operations/evidence/investigation-graph-entry-20261212-01`。未验证的写入、真实身份、现场数据和部署单列。

[产品实点](../../../../docs/operations/evidence/investigation-graph-entry-20261212-01/README.md)已验证原题、连线、换题、回放及线索入口。`scene=basis&qid=…` 定位本案问题，`relations` 使用原底图，`changes` 查区间变化，`clues` 查匹配。原 `/attack` 默认看关系。默认区间内点击依据显示引用位置，尚未提供材料原值展开或报告号切换。常驻站已切换生产构建，有数据的交互在隔离合成案验证。

## 调查历史中的重复 IP

**本步只改原轮的显示。** SpiritHub 的「案件 → 调查历史 → 调查关系图」经 `CaseInvestigationHistory`、`RunWorkspace`、`RunGraph` 读取本轮已保存的图。C5 为每条记录的两端分别保留节点，这是逐条回查的必要条件。画布可把同一地址的多次出现放在一起。仍按原记录和字段定位对象，不据 IP 认定同一资产、主机、活动或因果。独立调查页、案件底图、其他共享入口、探索保存、4177、模型、数据库和对外合同均不改。

1. 先在当前案件、调查轮次和图工件内按原条件筛选。只分组类型为 IP、地址可严格规范化且来源范围明确一致的观察节点。C5 用引用工件和材料成员或查询观察的来源类别限定范围，保留明确的网络命名空间和版本差异。行号与字段位置用于逐次回查。缺失或冲突的来源、未知地址、原始对象键、来源标签和非 IP 类型维持原节点。旧案件材料入口 `CaseEvidence → CaseInvestigations` 读取同一案件调查的 `RunGraph` 时沿用此规则，切换为告警或事件时不启用。
2. 仅重画已有关系，按显示起点、终点、关系类型、强度和引用角色及来源范围区分。同组显示原节点数和原关系条数，不折算成告警数或活动数。保留反向、并行关系及折叠后的自环。选择节点或关系可逐项核实原告警、来源引用及限制。可切回原图再折叠，筛选或换版不得残留其他图的选择。展示状态不写入原图。
3. 严格校验通过后，在隔离候选中用合成 C5 结构核对分组、筛选、计数、方向、自环、不同来源与角色、原图切换及原始输入不变。复用共享图和独立调查图定向测试。核对候选与本机落位文件的一致性，实际挂载情况另记。[本步证据](../../../../docs/operations/evidence/investigation-v2-p0-live-20261214-01/03-graph.md)区分组件、浏览器、挂载和未验范围。

## 一个入口，四种用法

| 分析员要解决的问题 | 进入条件和输入 | 直接输出 | 据此做什么 |
| --- | --- | --- | --- |
| **判断依据** · 这道题为什么这么答 | 选题，指定本案记忆位置或一份报告。取该版正式答复、适用范围、支持、反证、限制和缺口 | 题目与答复版 → 每个引用的用途 → 原件字段 → 对象属性和告警。来源标签单列，原值按需展开 | 核对原件、指出反例、继续核实。未答或待复核时先显示原因与下一步 |
| **对象关系** · 哪些行为有记录 | 从事件、告警或对象进入，固定一次调查的成员、材料和结构化观察，可限定活动时间 | 已有记录报告的父子进程、网络或认证两端、各自来源与时间。并列缺失的连接和未覆盖范围 | 决定还要查哪段记录。没有进程与连接之间的依据时，两条关系分开 |
| **前后变化** · 新告警来了，原判断还能用吗 | 选择同案的上次已读序号和本次序号。读取实际入案批次、字段更正、换版、答复和分派 | 变化来源 → 受影响题 → 之前与现在、暂停的引用、仍可沿用的判断、跟进人和下一步 | 接班人只复核变化涉及的题。仅换人时保留原判断，不要求接手确认 |
| **线索探索** · 还有哪些告警值得看 | 主动选择本案、一个告警或一条可查询的原对象记录，以及查询时间窗 | 起点与候选的匹配对象对、匹配原因、时间差、所属事件和案件、是否已在案。案外候选单列 | 预览后决定是否通过正式业务操作纳入。看过、匹配或保存视图都不改变成员 |

没有选题时，War Room 先列出有变化和待跟进的题，由人选择。尚未登记问题时，从事件和告警范围开始，只展示已有材料。入口保留案号与来源位置，切换到另一时点或实时搜索时明确提示。默认展开所选对象的直接关联，其他关系按需展开。点一条线能看到**关系含义、谁记录、发生时间、适用范围、原件、相反依据和仍缺什么**，只有同一命题上的证据才谈得上相反。

### 一次续查怎样走

以“能否把这次网络活动归到这个进程”为例。下面是说明规则的假设场景，不使用现场记录。

1. **首次查看。** 原记录给出父子进程，另一条记录给出网络活动的源端和目的端。已有两条可回查的关系，缺少进程与该次连接的绑定。保留两段，题目可处于未决。主机相同、时间相近都不能补出缺失的连线。
2. **新告警抵达。** 先更新对应事件。只有实际跟随进入在办调查的成员才产生本案新增批次。按[实际影响判定](../../../../services/api/app/socai2/investigation_memory.py#L105)，全案题和限定对象题（`explicit_objects`）需要复核。只有显式列举告警的题（`selected_alerts`）能凭成员不相交沿用原答。图直接读取已登记的 `affected_question_ids`。变化图先给出“新增了什么、哪道题暂停、为什么”，新材料尚未核查，不能预先算作支持或反证。
3. **跟进核查。** 从受影响题定位新旧字段，核实是否有同源记录明确把进程绑定到连接。若只有同名进程或相同地址，缺口保留。当前 C5 尚无这类进程到连接的边。后续即使具备绑定，也需独立核查成功、授权和影响。
4. **交接或更正。** 复核结果走原题正式写入，图谱随版本重读。旧报告保留当时引用，实时入口只显示当前可用的引用。接班人看到已核到哪一步、欠缺哪段证据，直接续查原题。

## 数据从哪里来，到哪里去

```mermaid
flowchart TB
  subgraph source["业务记录 · 各自保留版本"]
    direction LR
    A["流式告警与材料版"] -->|归入或更新| I["事件"]
    I -->|人工首次升级| C["调查 Case"]
    I -->|已关联且实际入案| D["后续入案批次"]
    C -->|按轮冻结| F["成员、材料和工具观察"]
    C -->|按题保存| M["案内记忆"]
    D -->|更新受影响题| M
    M -->|按序号固定| R["阶段报告"]
    X["候选告警与原对象"]
  end
  subgraph view["按目的读取 · 各有独立依据"]
    direction LR
    Q["判断依据"]
    O["对象关系"]
    T["前后变化"]
    L["线索探索"]
  end
  M -->|原题的当前答复| Q
  R -->|指定旧稿的正式引用| Q
  F -->|按答复实际取材版核实| Q
  F -->|同一记录的明确关系| O
  M -->|区间内的变化和分派| T
  X -->|按原对象及时间窗匹配| L
  Q -->|正反引用与缺口| W["调查员 / War Room"]
  O -->|活动及缺失关联| W
  T -->|要重查的问题| W
  L -->|候选预览| W
  W -->|显式复核或改派| B["原调查业务入口"]
  B -->|追加正式变化| M
```

告警、事件与调查保留各自的身份。图谱不决定建案。日后若配置事件等级、事件评分或成员告警评分阈值，触发的是**对应事件**的首次升级。在办事件后续变化沿既有跟随路径处理，避免重复立案。案外探索与正式的成员变更分开。

## 哪些线可以画

| 关系与方向 | 必须能定位的依据 | 缺少依据时的处理 |
| --- | --- | --- |
| 事件 → 告警，调查 → 已关联事件或实际成员 | 同一冻结目录的 `linked_from_case / member_ids / case_member_ids` 和成员记录，或本案实际接收回执 | 只在事件中出现的告警不列为调查成员。无法确定所属事件时保留已知归属 |
| 正式答复 → 字段，标注支持或反证 | 同一 `question_id, version, answer_sequence` 的明确引用。每条引用独立保留 `direction`、取材轮次和 `scope` | 原值不一致时标明无法核实。暂停的答案只在历史展示。支持一道题的字段也可以反驳另一道题 |
| 对象 → 属性，字段 → 原告警材料 | `alert_id, material_id, revision, object_path` 定位一次出现，`path` 定位叶子属性 | 不按同名、相同 PID、IP 或镜像字段合并，不把引用一个属性扩大成引用整个对象 |
| 父进程 → 子进程，源端 → 目的端 | 同一有效结构化记录内的嵌套父子标识，或两端及明确网络、认证活动类型。保留 `record_key, source_refs, time_basis` 和限制 | 查询结果仅带查询范围时不能说属于其中某条告警。缺任一端、来源冲突或缺活动类型时不补边 |
| 变化 → 受影响题 | 同案 `MemoryChange.affected_question_ids` 与变化类型，回到对应的入案批次、材料更正或派单 | 不能按邻居遍历扩大受影响题。仅改派只更新负责人。无受影响题的变化仍可见 |
| 起点对象 ↔ 候选对象 | `matches.seed / candidate / basis` 精确匹配及两端实际版本 | 画为候选匹配，无行为方向。标签、历史相似、模型推测不能升格为直接观察 |

**把线上的事实和人的结论分开。** 实线说明原记录报告了行为，点线表示引用或成员归属，虚线用于候选或有出处的推测，文字同时注明类型。缺依据的连接不画，侧栏列缺口。原始观察、来源标签、人工陈述、历史材料和模型推测保留不同来源角色。判断另列已确认、推测、证据不足及其适用命题，缺少明确确认来源时不标已确认。节点出现、告警命中、活动成功、恶意和业务受影响分别判断。不会把一条网络活动涂成整台设备已受影响。

活动按记录自己的发生时间定位，未知独列。入案、核查、更正和改派按记忆序号与记录时间排序。晚到告警可以在活动时间线上更早出现，在交接记录里仍属于刚发生的变化。一次活动只提供时间点，不据此推定关系长期有效。撤销引用改变的是判断可用性，原始观察仍可按原版回查。

## 接口分工

下表列出现有读取能力。拟新增的组装函数在下一节。调用端必须带当前访问范围的 `tenant_id` 和 `case_id`。同一张图的各部分用同一[可重复读的只读事务](../../../../services/api/app/socai2/baseline_service.py#L20)或已核实的固定版本读取，避免分次获取“最新”后拼接。引用的材料可以来自不同调查轮次，必须按每道题实际取材的轮次分别核对。

| 场景 | 现有入口和结构 | 仍需实现的部分 |
| --- | --- | --- |
| 当前原题与旧稿 | [read_investigation_memory](../../../../services/api/app/socai2/case_service.py#L223) 按 `sequence` 读取 `CaseMemory`。[read_investigation_stage_report](../../../../services/api/app/socai2/case_service.py#L355) 固定旧稿。[报告证据](report-evidence.md)已有逐字段用途和展开，[报告实体](report-entities.md)已有五类对象的已引用属性 | 同一稿按题选取、反向查哪些题使用该字段。当前题须核对自身的来源轮次，不能为看图自动创建报告，不能把旧稿拼成现状 |
| 范围与活动 | [read_investigation_catalog](../../../../services/api/app/socai2/case_service.py#L209) 返回冻结成员与事件范围。[C5](../../../../services/api/app/socai2/baseline_graph.py#L19) 已根据冻结目录 C1 及材料和查询观察 C4 生成[原图与记录依据](../../../../services/api/app/socai2/baseline_graph_projection.py#L166)。[E67 底图](../../../../services/api/app/socai2/exploration_state.py#L53) 返回 `graph_state, graph, graph_artifact_id, sources, scope_revision` 等 | 按[结果与原图绑定](../../../../services/api/app/socai2/exploration_state_sources.py#L29)区分原图种类。只有同案同轮的 `alert_graph` 才按工件 ID 配对 C5 快照和记录。旧稿不自动使用最近一轮。有源字段映射才能回接题目引用 |
| 更新与交接 | [War Room](war-room.md) 以 `since_sequence, sequence` 比较前后，返回 `questions, changes, counts`。[入案变化](incident-inflow.md)有 `IncidentInflow.added` | 联结 `changes[].sequence` 与同案 `inflows[].sequence` 查看新增成员。`added_count` 只有数量。前后状态与区间内每次变化都要保留，避免暂停后恢复被误读成没有变化 |
| 关联线索 | [E66](../../../../services/api/app/socai2/exploration.py#L66) 按[查询合同](../../../../services/api/app/socai2/exploration_contracts.py#L12)返回 `ExplorationPage`。[E68 和 E69](../../../../services/api/app/socai2/exploration_state_contracts.py#L37) 保存和复开底图、展开记录与布局 | 实时查询以指定对象为起点时必须有真实原对象 ID，限[已有类型](../../../../services/api/app/socai2/exploration_matching.py#L9)的主机、账号、IP、域名、URL 和哈希。证据中的对象路径、C5 节点 ID 都不能直接代用。E66 用最新有效原对象，旧版已变时提示重新选择。保存探索不改变案件。页面迁移仍按[原分工](../case-graph-migration-20261127.md)分别验收 |

### 拟议内部调用

第一步只做 `read_report_question_graph`。其余为设计顺序，不是已上线的 API。内部视图不加入公开 Swagger，不修改 E66–E69 或告警合同。一个入口按场景调用，避免调用方把报告号、实时轮次、变化区间和候选游标任意混用。

| 调用，省略共同的租户和案号 | 处理顺序 | 返回 |
| --- | --- | --- |
| `read_report_question_graph(report_id, question_id)` | `read_stage_report → report_evidence → 按题选择引用 → ReportFieldReader.value → 按原对象路径展示已核实的属性`。同字段被多题共用时沿用所有来源一致性核对，题外用途单列，默认不展开题外正文 | `QuestionGraph`。原题、该版正式答复或空态、逐字段用途、实体、实际取材来源、无法核实项、缺口和下一步 |
| `read_current_question_graph(question_id, sequence?)` | `read_memory → 固定序号 → 选原题 → 核对取材轮次、字段与范围`。显式序号读历史，不传序号时另验当前成员及材料。没有可用答复时停止取旧证据 | 同一题图合同，以记忆序号为准。沿用 `needs_review / unanswered / unresolved` 的区别 |
| `read_activity_graph(run_id, focus?, window?)` | 固定 C1 和已完成轮的结果图 → 配对时核对 C5 覆盖和原记录 → 按 `focus` 保留所选告警或对象有直接依据的关系及完整来源。缺图保留已知成员和缺图原因 | `ActivityGraph`。记录级关系、时间、来源、查询范围、覆盖和省略。没有已完成调查时仅可另看 E67 成员底图 |
| `read_graph_changes(since_sequence, sequence?)` | `read_memory(on_change=...) → WarRoomProjection → 关联变化原件与前后状态`。比较区间为 `(since_sequence, sequence]`。记忆序号只比较题答与影响，比较两张活动图还要分别指定两轮工件 | `ChangeGraph`。变化、每题之前与现在、旧答位置、涉及的批次、待核范围、负责人和下一步。无新变化直接说明 |
| `ExplorationService.read(query)`，沿用 E66 | `alert_id / object_id` 互斥，均省略则以本案为起点。可提供成对 `time_from, time_to`，依原合同分页。按原对象类型、来源范围、规范值和必要的哈希算法匹配 | `items[].matches, already_in_case, incident_ids, case_ids, time_delta_seconds`，并保留 `scope, observed_at, total, next_cursor`。只有相似文本时另走历史查询 |

### 结果需要保留什么

以下是内部投影建议，字段为结构定义。沿用已有对象的原类型与可空性。`nodes` 和 `edges` 仅服务阅读，业务定位使用 `refs` 中的原件键。没有原始来源的推测不生成事实边。

```text
QuestionGraph
  basis          case_id, report_id?, sequence, question_id, version, answer_sequence?
  freshness      mode (report / as_of / current), state, reasons[]
  question       text, proposition, status, answer?, previous_answer_sequence?
  source?        run_id, context_artifact_id, source_question_id, source_question_path, scope
  citations[]    field: BoundField, uses: EvidenceUse[], other_uses: EvidenceUse[]
  entities[]     kind, alert_id, material_id, revision, object_path, attributes[]
  unavailable[]  field, uses, reason
  followup       gaps[], limits[], disputed[], pending_reasons[], next_step?
  nodes[]        id, kind, label, refs[]
  edges[]        from, to, relation, refs[], limitations[]

ActivityGraph
  basis          case_id, run_id, scope_revision
  result         result_id?, graph_artifact_id?, artifact_kind?, graph_state, delivery_state?
  c5             match_state, snapshot_id?, state?, delivery_state?, coverage_state?
  nodes[], edges[], records[], coverage?, queries?, omissions?
  records[]      record_key?, node_ids[], edge_ids[], membership_basis?, time_basis?, fields[]?

ChangeGraph
  case_id, since_sequence, sequence, changes[], questions[], counts
  batches[]      sequence, incident_id, scope_revision, added[]
  questions[]    question_id, before?, current, change_sequences[], previous_answer_sequence?,
                 action_required, pending_reasons[], assignee_id?, next_step?
```

- **定位。** `BoundField` 由 `alert_id, material_id, revision, path, role` 组成。`EvidenceUse` 保留 `question_id, version, answer_sequence, direction`。`uses` 只含所选题，`other_uses` 保留同字段其余题的引用方向。实体属性同步按当前题过滤，共用一个字段不能共享整道题的结论。`refs` 分别指向题答位置、材料字段、原工件中的路径或记忆变化，不拿屏幕坐标或节点名作键。活动图的 `snapshot_id` 只指 C5 记录依据工件，与探索保存号分开。
- **当前与历史。** `report / as_of` 只按当时的题答和原件回放。`current` 在同一只读快照内核本题依赖的成员范围、已入案变化和材料最新指针。若已换版，按版本顺序读差异，复用 [compare_versions](../../../../services/api/app/socai2/investigation_revision.py#L48) 逐字段核对，保留中途改动后恢复的情况。不能将[带锁的检查](../../../../services/api/app/socai2/investigation_revision.py#L94)直接用在只读入口。已变、缺版或无法核实分别在 `freshness` 给出原因，暂停当前展示，仅可回看上次记录。正式记忆状态由原更新流程决定，读图不补写。
- **活动来源。** `result.graph_state` 表示结果关联的图材料状态，`result.delivery_state` 表示整轮交付。另核同案同轮的原图 ID、类型、快照和来源摘要。`c5.match_state` 区分已配对、无配对、歧义和不适用，`c5.state / delivery_state` 表示该次构图执行及交付，`coverage_state` 单列对当前取材范围是否仍适用。无精确配对不借最新快照。`attack_path / attack_chain` 保留各自来源，不按 C5 解释。原图缺失或仅有失败记录时不造边，缺失覆盖信息与实际零条分开。
- **缺口。** 题号不属于该案该稿时返回找不到，来源版本冲突沿用原错误。单项原件无法核实，保留引用方向和原因，不给出该属性原值。无正式答复时 `answer_sequence` 和 `source` 为空，可回看旧答位置。正式未决仍可有引用。查无命中、未查询、失败、截断和缺图分别展示，不能用空图表达所有情况。
- **规模。** 首屏按一题、一次变化或一个对象展开。完整保留该题的反证、分歧和未核查项，重复字段只展开一次。内容过多时按来源分组和分页，展示实际已看与未覆盖范围。折叠、筛选与删除证据分开。缺失、超限或前后覆盖不同的关系不能直接标成“已经消失”。

## 记忆与模型怎样使用

**记忆留在原业务记录里，图按需要读出。** PostgreSQL 中的记忆变化、材料版本、冻结工件和报告索引负责重放。图上一个点或一条线不复制成新的事实。活动发生时间与系统获知时间分开，历史查询才能同时回答“当时发生了什么”和“当时我们知道什么”。Graphiti 的[隔离试验](open-source-trial.md)可供将来查询跨轮有效关系时参考，当前四个场景可先用现有读取能力。LangGraph 负责按题组织取材，Qdrant 负责历史相似候选，Hindsight 可刷新指定题的候选答案。三者均不能确认实体身份、写入正式关系或替人采纳答案。

本轮方案不增加模型轮次。若后续把图用于[按题取材](memory-context.md)，先做独立的输入输出验收，再接模型。后台保留身份、版本、字段映射和范围校验。图是已有材料的索引，不重复计为独立证据。

| 调用时点与目的 | 模型可见输入 | 要回答的问题及输出 | 下游 |
| --- | --- | --- | --- |
| 局部核查，判断一条关系是否有足够依据 | 原题、适用范围、该记录的必要字段与本地引用号、直接反证、仍未核实项。需要看某个字段时回原记录展开 | 哪段有依据，哪段仍缺证据。本题候选方向、支持与反证引用、缺口和下一步 | 程序核别名、版本、范围和引用，保留未决。可放进一个上下文时一次完成 |
| 超出预算后的跨批综合，判断局部发现能否连起来 | 同一题的分批发现、关系两端各自的来源和范围、可验证的绑定依据、反证、冲突和未覆盖范围。旧结论标明适用状态 | 能否确认是同一对象或同一活动，哪些判断要修订，仍缺哪个直接依据。输出候选答复、依据和限制 | 走现有候选核查和正式采用流程。缺绑定保留两段，不用相似度补边 |

模型不接收全案图、布局、图库执行回执或插件日志。可由程序决定的归属、数量、方向和版本核对由程序完成。历史或其他案件材料只有按正式流程固定版本、范围与纳入理由后才能作为本案的新增依据。

## 逐步实施与直接验收

1. **先验一题的证据图。** 复用[两版报告回查](../../../../docs/operations/evidence/investigation-report-entities-20261212-01/README.md)。指定旧稿题号，核对每条线的方向、对象属性和实际取材范围。更正后的新稿显示待复核，不带旧答的线。同字段在不同题方向相反时，切题能看到各自用途。读前读后记忆和报告无变化。
2. **再验当前题与变化。** 复用[War Room 验收](../../../../docs/operations/evidence/investigation-war-room-20261212-01/README.md)中的入案、待核、复答和改派流程。原题只读某一时点，变化按序列出，新增批次可定位到原回执。换人不影响题答和证据。未受影响题保留原答。材料已变但案内尚未登记时，实时入口提示时效问题，历史仍可回查。
3. **接入记录中的活动。** 用同一已冻结轮验证父子进程、网络或认证关系能回到成对字段，缺少绑定时无跨记录连线。缺图、缺时间、只绑定查询范围和被省略的记录分别显示。区分结果图材料状态、整轮交付与 C5 快照状态，核对缺少精确配对时不串图。活动时间与处理时间分开。
4. **最后接可选探索。** 复用 E66–E69 的来源和已保存快照。核对一条匹配的两端依据、是否已在案和原范围。只读预览不新增成员、不写调查记忆。实际纳入后由正式回执驱动调查，沿用既有页面和业务分工。

每步分别记录实现、调用、保存来源与读回证据。以上为未来的组合读取验收。产品已能使用现有 GET 分场景查阅，尚未验证报告组合服务、原件实时换版核验或活动图跨记录绑定。
