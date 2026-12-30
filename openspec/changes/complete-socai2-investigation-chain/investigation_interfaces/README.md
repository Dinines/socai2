# 调查重构 · 从业务入口到函数调用

2026-12-29 · [R1–R6 实施合同与首步验收](alert-investigation-implementation-20261229.md) · [告警、事件、调查与人工交班](../../../../docs/design/alert-incident-case-collaboration-20261229.md) · [案件空间现有操作清单](../../../../docs/integration/case-workspace-actions.md)。本次只落设计，任务以[现有变更](../tasks.md#告警到持续调查重构-r1r6)为准。

2026-12-29 · [告警到持续调查的整体方案](../../../../docs/design/alert-investigation-refactor-20261229.md) · [内部接口替换、对外兼容和分步验收](alert-investigation-refactor-20261229.md)。两份均为设计评审稿，尚未切换现行行为。

2026-12-12 · [三层业务流程](../alert-investigation-overview-20261212.md) · [调用方与请求合同](ports.md) · [全部函数索引](functions.md) · [共享数据结构](shared.pyi) · [需求到接口审计](design-audit.md) · [开源选型](open-source.md) · [三路同题接入验证](open-source-trial.md) · [首版需求和实施顺序](implementation-plan.md) · [案件记忆逐项定义](memory-contract.md) · [案件历史流程](02-history.md#案件历史如何进入更新和使用) · [冻结目录](first-read.md) · [案内记忆的保存与恢复](question-storage.md) · [在办事件跟随](incident-inflow.md) · [跨轮人工复核](recheck.md) · [换版核对](material-revision.md) · [替代版复核](replacement.md) · [题级记忆取材](memory-context.md) · [整案逐题作答](memory-answers.md) · [退回题定向补核](memory-followup.md) · [Hindsight 固定题刷新](hindsight-refresh.md) · [人工复核证据方向](direction-review.md) · [同题跨批综合](batch-analysis.md) · [按题增量续查](incremental-analysis.md) · [逐题确认](confirm-candidate.md) · [综合压缩与回溯](summary-compression.md) · [War Room 同案协作](war-room.md) · [首屏交接和依赖](war-room-handover.md) · [产品页到数据库](war-room-product.md) · [阶段报告草稿](stage-report.md) · [证据与来源](report-evidence.md) · [关键实体](report-entities.md) · [调查图谱的场景与输入输出](investigation-graph.md) · [4177 记忆查阅](4177-memory-view.md) · [调查进度图](../alert-investigation-progress.svg) · [记忆进度图](../investigation-memory-progress.svg)

**怎样查一个需求。** 例如“把事件升级为调查”，从 [人工升级入口](03-incidents.md#L54) 找到 `promote_incident`，查看 [PromoteIncident 和 Promotion](incidents.pyi#L178) 的每个字段，再沿 `ensure_opening → append_delta → apply_delta` 查看什么时候产生调查编号、首版材料和待核问题。已经在办时走 `route_case`，无需再次调用升级入口。

本文是从零设计的目标调用关系。文件中的函数名、消息和路径为开发提案。签名文件只声明输入和输出，不包含业务实现。页面既有告警字段、服务路由、已部署功能和开关均保持原状。

## 六个模块

| 业务模块 | 触发入口 | 交付结果 | 详细设计与字段 |
| --- | --- | --- | --- |
| 告警接收与分诊 | 收到原件 `accept_alert`，准备和运行 `prepare_triage → run_triage` | 接收回执、版本快照、分诊结果和变化通知 | [按步调用](01-intake.md) · [函数和类型](intake.pyi) · [12 类消息](wire.pyi) |
| 历史告警记忆 | 历史更新 `index_alert`，查询 `find_history`，撤回 `invalidate_uses` | 指定时点的对照、可展开的依据与受影响问题 | [读写与修订](02-history.md) · [函数和类型](history.pyi) |
| 事件关联与诊断 | `consume_alert → commit_association`，异步 `diagnose_incident` | 新旧事件版、成员变化、诊断和缺口 | [事件调用](03-incidents.md) · [函数和类型](incidents.pyi) · [事件综合 V5 设计与验收](incident-synthesis-v5.md) |
| 分流与升级 | `route_change`，人工 `promote_incident` | 在办更新、独立升级、候选、办结或复查 | [分流与规则](03-incidents.md#L39) · [函数和类型](incidents.pyi#L170) |
| 持续调查 | `apply_delta → schedule_run → run_investigation`，按题查阅 `get_progress → get_question` | 可续查的问题、支持与反证、范围、进展和阶段报告 | [逐轮调用](05-cases.md) · [函数和类型](cases.pyi) · [记忆结构](memory.pyi) |
| 处置、结案与复盘 | `consume_update`、`decide_plan`、`verify_effect`、`close_case` | 分开记录决定、执行、效果、归档和复查 | [处置回路](06-response.md) · [函数和类型](response.pyi) |

## 从一份新材料到更新原问题

图中实线表示直接调用或返回，虚线表示持久记录提交后由另一个处理者消费。模型可能晚于事实到达，查询记录始终标出依据版本。

```mermaid
sequenceDiagram
    participant A as 告警
    participant H as 历史记忆
    participant I as 事件
    participant R as 分流
    participant C as 调查
    participant P as 处置
    A->>A: accept_alert → commit_receipt
    par 同一份事实独立使用
        A-->>H: index_alert(AlertChanged)
    and
        A-->>I: consume_alert(AlertChanged)
        I->>R: route_change(Impact)
    and
        A->>H: find_history(FindHistory)
        H->>A: HistoryPage
        A->>A: prepare_triage → run_triage
        A-->>I: 采用分诊后的新变化
        A-->>H: 同步同一告警的新版本
    end
    I->>I: diagnose_incident → finish_diagnosis
    I->>R: route_change(新的诊断变化)
    alt 需要独立调查且人工已决定升级
        R->>R: promote_incident → ensure_opening
        R-->>C: opened 首题和材料
    else 影响已有调查
        R->>R: route_case → build_case_delta
        R-->>C: CaseDelta 变化及旧引用
    else 无需进入调查
        R->>R: 保留复核点、候选或办结理由
    end
    opt 有调查变化
        C->>C: apply_delta → schedule_run → run_investigation
        C-->>P: CaseUpdate 影响或阶段报告
        P->>P: consume_update → assess_change
        P-->>C: 决定回到原题，执行事实引入新材料
        P-->>H: record_disposition 登记核实过的目标关系
    end
```

首次事实和稍后采用的分诊各产生一次独立变化，均需路由。图在最后一段集中展示两种调查入口，任何一次实际变化都可独立触发，已有调查的更新不等待诊断。识别为重送、冲突或越界时在接收边界终止。没有新判断时不补发一次成功通知。

## 所有函数共同遵守的合同

- **读法。** 文件名是模块，`def` 声明参数和返回值。每次首参均为 `Context`，包含可信范围、请求号、操作主体、策略版本和当前时点。类型内的字段均必传，`T | None` 允许明确为空，`list[T]` 保留逐项身份。时刻含时区，比较时换算到同一时间基准。结构返回与失败返回互斥。
- **身份。** 告警用来源身份、材料版和变化序号区分报告与更新。事件用 `IncidentRef`，调查用 `CaseRef`，问题用 `QuestionRef`。同名类型按模块区分，例如 `incidents.Impact` 是事件差额，`history.Impact` 是依据失效影响，`cases.Impact` 是本案要复核的题。它们不可互传。
- **保存。** 新命令用可信范围、业务操作与请求号防重复，重试复用原号和原内容。每条异步消息另有稳定业务身份，按消费者分别记录处理位置。提交只包含本地写入和待发记录，网络调用、模型调用和其他消费者不放进同一事务。并发冲突须先重读绑定版本。
- **冻结。** 材料版只因有效材料变化而推进。报告有自己的引用，问题正文或判断有实质变化时推进题版。只换处理人只修改分配记录。某版调查材料相同，问题和处置状态仍可能改变，因此发布、执行和结案须同时检查各自依赖的题版、报告和实际依据。
- **失败。** `Failure.code` 决定调用方动作，`correlation_id` 供查回原请求，`detail_ref` 指向受控详情。查空、业务待核、失败、已发送但未知和明确未发送分别保存。执行或提交未知时先沿原请求核对，不能从没有返回消息推断失败并重发。

### 三个共用函数

| 函数签名（省略首参和 Failure） | 调用者与约束 |
| --- | --- |
| `shared.append_delta(delta: CaseDelta) → CaseDelta` | 04 首次升级、在办更新，05 补证与反馈，06 执行事实与重开，历史依据撤回。由发起用例在锁内构造下一材料版，首版 1。按变化 ID 查重后核对连续版本和范围。依次执行影响定位、保存快照与待核标记、登记投递，关键依据变化同时通知 06。提交时返回原样已存变化。此处不调用模型 |
| `shared.read_delta(case: CaseRef) → CaseDelta` | 按精确调查号和材料版补缺，缺版返回 gap。拒绝跨范围、同版异文和跳过缺口推进覆盖 |
| `shared.resolve_evidence(ref: EvidenceRef) → Evidence` | 按来源、不可变版本与原字段路径查证据。返回来源角色、发生及知悉时间、对象、正文引用。引用过期可以回看当时的依据，但当前采用前另查有效性 |

`append_delta` 是一次写入用例的合同名。由发起方在事务中组合 `cases.locate_impact`、上述写入与必要的 `cases.enqueue_update`，共享结构层不反向依赖调查模块。两路同时发现同一更正时，以原始变更身份、调查及受影响的具体事实为幂等依据。相同事实只处理一次，后来发现的其他受影响问题仍须补记。

## 如何验证各模块能接起来

| 路径 | 输入和函数链 | 要读回的结果 |
| --- | --- | --- |
| 新告警与重送 | 两次接收同一报告，随后 `get_receipt → get_alert` | 同份原件只生效一次。单条初判采用后变化序号可增加，告警数量不增加 |
| 一次升级、多次更新 | `promote_incident → get_opening → apply_delta`，再收到低分反证 | 一个调查，初始题号不变，新增待核材料有独立版本。人工与未来规则同时命中不重复开案 |
| 反证更换对象 | `invalidate_uses → publish_impact` 与 `consume_alert` 分别到达 | 原事件撤销失效依据，新对象另核。分诊、摘要、原题和待执行决定按依赖复核。两路重送不重复计数 |
| 调查中插入新材料 | `freeze_basis → analyze` 期间追加材料，再 `publish_report` | 原答可查，未覆盖的新事实仍可见。整案转分批后可从题级摘要展开唯一反证 |
| 后来的人接着查 | 留下未分配问题，读取 `get_progress → get_question`，可选 `assign_question` | 直接看到上次核到哪里、后续要查什么。分配不引入换班、认领或审批动作 |
| 处置与结案交错 | 方案获批后到达反证，复核待执行步骤，再核查效果与结案，最后收到迟到答复 | 旧批准不能直接放行已变化的范围，未执行不写成已执行，原结案档案保持原样，迟到材料有复查去向 |

这轮完成接口设计和静态核对。表中是实施时的直接业务验收路径。后续依照[整体顺序](../alert-investigation-overview-20261212.md#模块之间如何交接)分步实施，保留每步输入、保存结果和原编号读回证据。

### 设计检查记录

2026-12-12 以 Python 3.11 类型规则检查了 8 份声明文件，包含 147 个有类型标注的函数和 140 个结构。逐项核对了原告警消息 Schema 与字段投影、函数索引与源码位置、调用示例的参数衔接。另使用临时静态调用样例贯通接收、历史查询、事件诊断、人工升级、调查组批、发布、处置反馈和结案的返回类型。严格类型检查、Ruff 和 OpenSpec 严格校验通过。没有发送业务数据、写入业务库或执行实际响应操作。路径、计分参数和部署方式仍需在实施时核定。
### V2 增量

同案应用服务分两步处理问题记忆。[首题登记](opening-goal.md)沿用升级时明确提供的可选目标。[续轮选题和取材](pending-continuation.md)按已登记的新增或换版记录生成逐题清单。显式选择优先。普通检查不要求调用者填写原轮工件号和题键。由[题级核查入口](memory-run.md)一次发起取材与分析，并按取材工件号回查。

新增的 [记忆](memory.pyi) 和 [上下游补充](continuity.pyi) 仍归属于原六个模块。合计 10 份类型声明、173 个函数、178 个结构。[函数索引](functions.md)中每个函数均可定位。原 12 类告警消息继续按原 Schema 校验。首步已接入的 [CaseService 读取](first-read.md)是现有存储与目标设计之间的适配入口。第二步的[内部记忆用例](question-storage.md)已实现按原题保存和回读，未接入对外路由。后续实施及未验边界见[分步计划](implementation-plan.md)。
