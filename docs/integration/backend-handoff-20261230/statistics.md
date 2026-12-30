# SOC 指标接线说明

**可以直接接入**。[P316–318](../../requirements/ai-soc2-requirements.md#p316) 与 [P344](../../requirements/ai-soc2-requirements.md#p344)。常说的 MTDD 在这里按平均发现时间 MTTD 交接，接口代码是 `mttd_seconds`。服务端已有目录及六类查询，当前产品总览 `features/overview/api.ts` 仍请求 `/api/v1/soc/overview`，当前 Web 业务代码未找到直接消费此组新统计的页面。不要重新建设另一套同名计时。

## 81 项如何使用

[可直接筛选的中文表](metrics.csv)包含中文名、资源、字段、单位、计算口径、维度和可复制的请求示例。由工作树的 `StatisticsService.catalog()` 与仓库 JSON 目录逐项核对。共 51 项计数、15 项比例、11 项平均耗时、3 项 Token 用量、1 项费用。查询使用一条目录接口和六条按业务域划分的统计接口。

建议首屏先放 8 项，其他保留在详情和助手查询。告警数、MTTD 和 MTTA 看发现与接手。事件数和归并压缩率看归并量。未结案件数、完整交付率和平均结案耗时看调查结果。未结案件数如展示全部在办，单独去掉创建窗口并标明截至时点。其他指标沿用所选窗口，耗时标注有效数和未知数。费用查询按实际币种组汇总。

同名指标须带上资源。`alerts.overturn_rate` 每条告警看最新可比反馈，`human.overturn_rate` 逐次看告警和案件的可比人工操作。`investigations.completion_rate` 衡量调查轮次，`human.completion_rate` 衡量未取消的人工委托。`models.attempts` 只数有已发模型请求的不同尝试，`investigations.attempts` 包含未产生轮次的调查尝试。`knowledge.recommendations` 与 `human.recommendations` 均观察经验候选，不能相加。新告警数与归并统计范围内告警数也不能相加。

## 可以交给 Web 的请求

以下均为平台 GET。先读目录，再按卡片或面板查询。只要已有单域统计就不加新聚合路由。现有平台登录态决定租户。时间参数使用带时区的 ISO 8601。

```http
GET /api/v1/socai2/statistics/catalog
GET /api/v1/socai2/statistics/alerts?time_from=2026-10-01T00:00:00Z&time_to=2026-10-01T12:00:00Z&as_of=2026-10-01T12:00:00Z&metric=mttd_seconds&dimension=origin&limit=20
```

[上面第二条的完整响应体](examples/statistics-alerts.json)用三条独立合成事实经过现有 `statistics_alerts._fact → statistics_core.aggregate` 计算，按 `StatisticsPage` 校验。可核对这几个值。

| 条件 | 观察 | 页面 |
|---|---|---|
| 第一条、第二条平台成警 | 08:10:00 → 08:10:30 和 08:20:00 → 08:21:30，均为 UTC | 30 秒、90 秒 |
| 第三条其他来源 | 缺可核实的起点与成警时间 | 无法计算，保留明细 |
| `summary.mttd_seconds` | `numerator=120, denominator=2, value=60, valid=2, unknown=1, excluded=0` | 平均发现 60 秒，2 条可计算，1 条缺依据 |
| `groups` 的 `other` | `value=null`，有效数 0 | 显示暂无可计算数据，不补成零 |
| 点开卡片 | `total=3`，读 `items[].refs.alert_id` 及 `times` | 进入原告警，解释每条计入与否 |

### 第二批卡片按域接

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
2. `metric` 选一个指标，全窗 summary、trend、groups 只列该指标，items 保留适用且未知的行。需要同域多张卡片时省略 metric 一次读取，分页只影响 items。`source_namespace` 精确匹配来源，`dimension` 从目录选，配 `group` 下钻。空字符串代表未记录维度。`cursor=0` 起，`limit` 1–200，使用 `next_cursor` 保留其他筛选。
3. `trend` 按 UTC 日。来源及日期切片内分别去重，禁止将各组事件数相加或直接平均组均值。比率原值为 0–1。无有效分母显示缺依据，未知和不适用分开。某域无权限或失败时只影响该卡片。
4. [目录中的五个未开放指标](../soc-operations-metrics.catalog.json)依赖真实回执。首次响应从检测到首次执行，遏制从检测到确认遏制，恢复从影响开始到业务恢复，另外两项为响应成功率和自动化使用率。不可用结案、建议生成或页面点击代算 MTTR。

**直接验收**　相同时间窗查总数和分组，复核上例 60 秒及一条未知。改变筛选后卡片、趋势、原警保持一致。查一轮部分交付，保留可读报告，完成数不代替完整交付数。此处交付计算示例，实际页面接入仍待实现。
