# SOC 运营指标与首页

**平台已有可调用的目录和六类统计查询。** 首页 `GET /api/v1/soc/overview` 的告警数据来自 `soc_alerts`。建议首批迁移下表 8 项，同时切换趋势、分组和明细。保留其他卡片的原有数据来源。Web 和助手沿用服务端计算结果。

[平台交接清单](README.md) · [81 项公式、单位及请求](metrics.csv) · [指标目录](../soc-operations-metrics.catalog.json) · [OpenAPI](../soc-operations-metrics.openapi.json) · [服务端计算口径](../soc-operations-metrics.md)

## 首页首批 8 项

| 页面指标 | 资源和指标 | 计算口径 | 页面注意事项 |
|---|---|---|---|
| 告警数 | `alerts.alerts` | 按告警事件时间取窗，按告警 ID 去重 | 按 `dimension=risk` 展示风险等级，未评级单列 |
| 平均发现时间 MTTD | `alerts.mttd_seconds` | 检测生成时间减检测实际引用的最早可核实源活动时间，按有效告警取平均 | 当前可核实的是可追溯的平台规则警。缺任一端点列未知 |
| 平均人工接手时间 MTTA | `alerts.mtta_seconds` | 首次人工转为处理中或反馈的时间减检测生成时间，按有效告警取平均 | 分派和自动分诊不计人工接手 |
| 事件数 | `incidents.incident_count` | 窗内告警截至观察时点所属的不同事件数 | 跨日、跨来源可能重复，不将分组加总 |
| 归并压缩率 | `incidents.compression_rate` | （已归并告警数 − 去重事件数）÷ 已归并告警数 | 未归并另列。如 4 条已归并警形成 3 个事件，压缩率为 25% |
| 全部未结案件数 | `investigations.backlog_cases` | 截至观察时点仍未结案的案件数，含零告警主动案 | 单独查询，省略创建时间窗，仅传同一 `as_of` 和适用的来源条件 |
| 调查完整交付率 | `investigations.delivery_rate` | 完整交付轮数 ÷ 已结束且交付状态已知的轮数 | 执行完成且部分交付时，仍给出原报告和缺口 |
| 平均结案耗时 | `investigations.closure_seconds` | 窗内创建且截至观察时点已结案的案件，从创建到本次结案的有效时长均值 | 与处置响应、业务恢复时间分别展示 |

首屏可按相同筛选合并为四次统计读取。告警、事件、调查各查一次，不传 `metric`。全部未结案件再单查一次 `investigations?metric=backlog_cases`，沿用同一 `as_of` 和适用的来源筛选，去掉创建时间窗。统计窗口和趋势按下文约定展示。

## 81 项指标

目录包含 51 项计数、15 项比例、11 项平均耗时、3 项 Token 用量和 1 项费用。费用按币种分组。每项是否有值取决于样本及依据是否齐全。

同名指标须带上资源。`alerts.overturn_rate` 每条告警看最新可比反馈，`human.overturn_rate` 逐次看告警和案件的可比人工操作。`investigations.completion_rate` 衡量调查轮次，`human.completion_rate` 衡量未取消的人工委托。`models.attempts` 只数有已发模型请求的不同尝试，`investigations.attempts` 包含未产生轮次的调查尝试。`knowledge.recommendations` 与 `human.recommendations` 均观察经验候选，不能相加。新告警数与归并统计范围内告警数也不能相加。

## 可直接调用的请求

以下均为平台 GET。先读目录，再按卡片或面板查询。只要已有单域统计就不加新聚合路由。现有平台登录态决定租户。时间参数使用带时区的 ISO 8601。

```http
GET /api/v1/socai2/statistics/catalog
GET /api/v1/socai2/statistics/alerts?time_from=2026-10-01T00:00:00Z&time_to=2026-10-01T12:00:00Z&as_of=2026-10-01T12:00:00Z&metric=mttd_seconds&dimension=origin&limit=20
```

[上面第二条的完整响应体](examples/statistics-alerts.json)用三条独立合成事实经过现有 `statistics_alerts._fact → statistics_core.aggregate` 计算，按 `StatisticsPage` 校验。

| 条件 | 观察 | 页面 |
|---|---|---|
| 第一条、第二条平台成警 | 08:10:00 → 08:10:30 和 08:20:00 → 08:21:30，均为 UTC | 30 秒、90 秒 |
| 第三条其他来源 | 缺可核实的起点与成警时间 | 无法计算，保留明细 |
| `summary.mttd_seconds` | `numerator=120, denominator=2, value=60, valid=2, unknown=1, excluded=0` | 平均发现 60 秒，2 条可计算，1 条缺依据 |
| `groups` 的 `other` | `value=null`，有效数 0 | 显示暂无可计算数据，不补成零 |
| 点开卡片 | `total=3`，读 `items[].refs.alert_id` 及 `times` | 进入原告警，解释每条计入与否 |

## 六类统计查询

下表路径接在 `/api/v1/socai2/statistics/` 后。共 81 个定义，完整的分子、分母、排除范围和单位读[目录](../soc-operations-metrics.catalog.json)及[计算说明](../soc-operations-metrics.md)。

| 域 · 指标数 | 请求例 | 算法和注意事项 |
|---|---|---|
| 告警 · 13 | `alerts?metric=mtta_seconds&dimension=origin` | MTTD 从检测实际引用的最早已核实源活动到首份材料的检测生成时间。MTTA 从生成到首次人工明确接手或反馈。改派、自动分诊不算。`arrival_seconds` 从生成到首次接收，`triage_seconds` 从首轮有判断的分诊开始到保存 |
| 事件 · 8 | `incidents?metric=compression_rate` | （已归并警数 − 去重事件数）÷ 已归并警数。未归并单列。`diagnosis_seconds` 为首次完成诊断的生成减开始。整事件入案才算 `escalation_rate` |
| 调查 · 20 | `investigations?metric=closure_seconds&dimension=origin` | 创建到当前结案的有效均值。完成率按已开始轮次，完整交付率按已结束且交付已知轮次。扩围 `increment_works` 和主动重做 `rerun_works` 单列。全量积压须去掉窗口 |
| 模型 · 14 | `models?metric=failure_rate&dimension=model` | 明确失败数 ÷ 已发且结局明确的调用数。已发超时与结果状态可能重合。未知是否派发、已发且结果未知、费用未知分别列示 |
| 知识 · 12 | `knowledge?metric=citation_rate&dimension=stage` | 有引用的请求与文档版本组合 ÷ 确认送入的组合。检索命中、送入、引用、人工采纳、经验推荐、发布分开 |
| 人工 · 14 | `human?metric=overdue&dimension=assignee` | 仅有明确期限且到期未交的人工委托。改判率只看前后材料可比且方向明确的反馈。案件、事件不增设期限 |

### 数据窗口与下钻

1. 每个资源先取选定窗口的数据。`time_from` 含起点，`time_to` 不含终点。`as_of` 是事实截止时点，首查可省略并取返回值，后续同一报告各域与翻页共用此值。它不冻结跨请求的数据，正式发布的报告要保存当时的口径和结果。
2. `metric` 选一个指标，全窗 `summary`、`trend`、`groups` 只列该指标，`items` 保留适用且未知的行。需要同域多张卡片时省略 `metric` 一次读取，分页只影响 `items`。`source_namespace` 精确匹配来源，`dimension` 从目录选，配 `group` 下钻。空字符串代表未记录维度。`cursor=0` 起，`limit` 1–200，使用 `next_cursor` 保留其他筛选。
3. `trend` 按 UTC 日。来源及日期切片内分别去重，禁止将各组事件数相加或直接平均组均值。比率原值为 0–1。无有效分母显示缺依据，未知和不适用分开。某域无权限或失败时只影响该卡片。

**直接验收**　核对上例的平均发现时间、有效数和未知数。切换筛选后，从趋势点回对应的原告警。部分交付的案件可打开已有结果，执行完成与完整交付分别计数。

## 暂未开放的 5 项

| 指标 | 缺少的业务依据 |
|---|---|
| 首次响应 `mttr_response_seconds` | 检测生成到首次真实执行 |
| 平均遏制时间 `mttc_seconds` | 检测生成到确认遏制 |
| 平均恢复时间 `mttr_recovery_seconds` | 影响开始到业务恢复 |
| 响应成功率 `response_success_rate` | 真实执行结果与明确终态 |
| 自动化使用率 `automation_rate` | 执行记录及自动或人工方式 |

缺少依据时标记不可用。建议生成、页面点击或结案时间不能代替上述回执。

## 后续需求

[P286–290](../../requirements/ai-soc2-requirements.md#p286) 要求查看威胁来源和攻击目标分布。按实体分组展示数量和成员列表即可。攻击传播关系由已有案件攻击链展示。

现有总览支持 `period=24h`、`7d` 和 `30d`，包含 `period/as_of/start/end/timezone` 与可空的 `alerts/assets/responses/scans`。以下分布和报告路径是平台拟议能力，尚未注册。

| 需求与页面 | 数据和计算 | 要新增或核实的工作 |
|---|---|---|
| 总体风险、实时变化 | 新告警按 `risk` 分组，事件与案件按现有等级筛选 | 总体等级的聚合规则还需产品选定。未确定前展示分布和未评级数量，不补分数 |
| 高风险资产、重点漏洞 | 已确认资产 ID、未修复且与资产绑定的发现、最后核实时间 | 补明细和资产跳转。未登记对象可查相关观察，不能按同名强行绑定漏洞 |
| 主要威胁和重大事件 | 告警检测类型、已发布诊断、在办案件及人工委托 | 点击进入原事件或案件。缺执行回执时只展示调查和建议状态 |
| 来源、攻击目标 | 标准活动里的发起端和目标端、可信资产关联 | 新增下述分组与回查。设备采集源、数据连接器、代理出口不能自动解释为攻击者 |
| 模型和运营趋势 | 六类统计按 UTC 日汇总，卡片共用截止点 | 模型调用失败、业务判断质量、人工委托完成分别展示。人工抽检样本和模板比较单独设计 |

### 来源和目标分布

建议由平台提供 `GET /api/v1/soc/overview/distribution`。复用时间选择器，传解析后的 `time_from`、`time_to` 和可选 `as_of`。必填 `role=source|target` 与 `group_by=ip|host|asset`。返回 `as_of`、`total_alerts`、`unmatched_alerts`、`groups[]`。每组包含稳定键、名称、去重告警数和依据类型。

1. socai2 提供范围内告警及明确角色的观察引用。平台按租户核实资产关联。只对有明确依据的发起端和目标端分组。资产未登记时仍可按已观察到的 IP 或主机查阅。
2. 同一告警同一端同一分组只计一次。多目标可进入多组，不能相加作为总数。该角色无任何有效映射计入 `unmatched_alerts`。缺信息不推断来源或传播。
3. 点击排行请求拟议 `GET /api/v1/soc/overview/distribution/alerts`，保留原窗口、角色、分组和截止点，加 `group_key`、`limit` 与 `cursor`。单条通过 `alert_id` 打开 `GET /api/v1/socai2/alerts/{alert_id}`，沿用现有告警筛选和字段。
4. [合成示例](examples/distribution.proposed.json)中三条告警按目标资产查询，两条可归到同一资产，一条缺资产关联。点该组能核到两个不同告警 ID。

### 运营报告

对应 [P314–320](../../requirements/ai-soc2-requirements.md#p314)，平台负责排期、审核与导出。调查服务已有案件原结果、部分交付和人工复核版，复用其引用。运营报告不能作为正式案件判断，独立处置报告继续留给响应模块。

| 拟议接口，前缀 `/api/v1/soc/operations-reports` | 输入 | 输出和验收 |
|---|---|---|
| POST 根路径 | `period=daily/weekly/custom`、窗口、`as_of`、`template_version` | `report_id, revision, state`。服务端保存指标值、有效数、未知、引用和未取得的域。模型可写摘要，计算值由程序给出 |
| GET `/{report_id}` | 按需选 `revision` | 明细可回查指标、事件、案件及报告版。不可用域和空值保留 |
| POST `/{report_id}/reviews` | `expected_revision, decision, comment` | 返回被审核版本与审核记录。改稿新建版本，保留原稿 |
| GET `/{report_id}/export` | `revision, format` | 导出对应已审版，包含时间窗和来源。后续业务变化不改变该版数字 |

[日报草稿示例](examples/report.proposed.json)仅演示汇总和引用。正式定时任务、模板发布、导出格式均待平台排期。
