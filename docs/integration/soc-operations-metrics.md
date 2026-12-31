# SOC 运营指标与查询接口

[81 项定义与状态](backend-handoff-20261230/metrics.csv) · [首页分工和时间计算](backend-handoff-20261230/statistics.md) · [告警统计示例](backend-handoff-20261230/examples/statistics-alerts.json)

平台和调查服务均登记了目录与六类查询。5 项依赖处置结果的指标尚未开放。展示时按指标可用性区分未知、无样本和零值。首页需要接入的 8 项及后续分布、运营简报另见上述分工。

按 [OpenAPI](soc-operations-metrics.openapi.json) 接入。[完整指标目录](soc-operations-metrics.catalog.json)列出每个指标的代码、公式、单位和可分组维度。统计来自 socai2 的同租户数据，和旧平台告警、历史 SLA 报表分开。GET 只读，页面可先取 `/api/v1/socai2/statistics/catalog`，再用其中的资源名、指标名和维度查询。各资源均在 `/api/v1/socai2/statistics/` 下。

| GET 路径 | 可直接使用的筛选 | 查看内容 |
|---|---|---|
| `/api/v1/socai2/statistics/catalog` | 不带参数 | 指标目录、维度与不可用原因 |
| `/api/v1/socai2/statistics/alerts` | `metric=mttd_seconds&dimension=origin` | 平台成警与其他来源的发现耗时、缺失量 |
| `/api/v1/socai2/statistics/incidents` | `metric=compression_rate` | 归并压缩率和参与计算的警与事件 |
| `/api/v1/socai2/statistics/investigations` | `metric=closure_seconds&dimension=origin` | 不同发起方式的结案耗时 |
| `/api/v1/socai2/statistics/models` | `metric=failure_rate&dimension=model` | 各模型有明确结果的调用失败率 |
| `/api/v1/socai2/statistics/knowledge` | `metric=citation_rate&dimension=stage` | 按阶段核对送入后的引用比例 |
| `/api/v1/socai2/statistics/human` | `metric=overdue&dimension=assignee` | 查看执行人名下的到期未交委托 |

跨资源明细引用沿用业务读取范围。平台告警和调查分别使用原告警或调查读权限，事件明细包含告警和事件。模型、知识、人工跨三类主体，要求能读取三类主体，知识还要求知识读取权限。用户和租户由平台绑定，不接受查询方传入租户。

## 选取口径

- [Google SecOps](https://docs.cloud.google.com/chronicle/docs/detection/optimize-detection-and-reporting-performance)区分日志接入、规则检测与人员接手，也说明不同报表的 MTTD 定义有差异。本项目按有出处的活动与检测成警时间计时。
- [Microsoft Sentinel](https://learn.microsoft.com/en-us/azure/sentinel/manage-soc-with-incident-metrics)提供分诊与结案时间、严重性分组及趋势，并提示多次更新需要去重。本项目按各类业务对象去重，独立保留工作、尝试和调用次数。
- [PagerDuty](https://support.pagerduty.com/main/docs/service-performance-insights)区分首次确认和改派。这里用有明确人工动作的办理轨迹。没有人工确认的记录单列，机器自动分诊和只分派不算人工接手。
- [Atlassian](https://www.atlassian.com/incident-management/kpis/common-metrics)区分响应、恢复和解决等多种 MTTR 含义。契约用完整名称指明端点，不返回含义不确定的单一 MTTR。

## 时间指标

| 指标 | 起点 | 终点 | 取样单位与限制 |
|---|---|---|---|
| MTTD · `alerts.mttd_seconds` | 本次检测真实引用的最早源活动 | 同一告警由检测系统生成 | 每警一次。当前只能从可追溯的平台规则警核实两端。不能推断攻击实际开始时刻。 |
| MTTA · `alerts.mtta_seconds` | 同一检测系统生成告警 | 首次人工明确开始办理或提交反馈 | 每警一次。只改派、机器分诊均不算。 |
| 到达耗时 · `alerts.arrival_seconds` | 生成告警 | 调查侧首次接收材料 | 每警一次。可定位投递耗时。 |
| 分诊耗时 · `alerts.triage_seconds` | 首次有分诊判断的运行开始 | 该次判断保存 | 每警一次。排队耗时不在内。 |
| 首次响应 · `mttr_response_seconds` | 首次检测 | 首次实际响应动作 | 暂缺执行回执。 |
| 遏制 · `mttc_seconds` | 首次检测 | 确认遏制 | 暂缺核实记录。 |
| 恢复 · `mttr_recovery_seconds` | 实际影响开始 | 确认业务恢复 | 暂缺成对记录。 |

均值 = 有效时间差之和（秒）÷ 有效对数。仅同一对象、时点有据且终点不早于起点才有效。同秒完成可以为零。缺失、倒序、无有效分母时不填零。前述三项未接入的响应指标和处置任务成功率、自动化使用率列在 `catalog.unavailable`，只提供口径及缺口。响应建议继续按[现有结构](response-advice.md#服务端交接结构)查阅。

## 联调方法

```http
GET /api/v1/socai2/statistics/catalog
GET /api/v1/socai2/statistics/alerts?metric=mttd_seconds&dimension=source&limit=20
```

| 参数 | 作用 |
|---|---|
| `time_from`、`time_to` | 带时区的业务时间窗，含起点不含终点。未给时间窗时保留时间未知的行。 |
| `as_of` | 截至时点，默认数据库当前时间。以响应的时间查同一批记录，不能选未来。 |
| `source_namespace` | 精确匹配有依据的来源命名空间。与检测源、发起方式分开。 |
| `dimension`、`group` | 选择一个维度，按需限定其中一个值。空字符串选未记录组。 |
| `metric` | 单指标回查。只返回适用行，含取值未知者。省略时看该域全部指标。 |
| `cursor`、`limit` | 首次从 0 开始，默认 50、最多 200。下一页使用 `next_cursor` 和原 `as_of`，其余条件不变。 |

`summary` 为全窗口统计，`trend` 按 UTC 日期，`groups` 按选定维度。三者以同一批事实聚合。不同日期或分组可能包含同一个对象，跨组去重数或比例须重新汇总。时间未知的组键为 null。每个指标返回 `formula`、`kind`、`unit`、`value`、`numerator`、`denominator`、`valid`、`unknown`、`excluded`。比例在 0–1 之间。计数无分母，未知用量不能按零计。有效数统计贡献记录数，去重后的对象数看 value。未知表示本应参与但缺依据，排除表示此类行不适用。

分页只有 `items` 受限。每行的 `kind` 和 `key` 标识统计单位，`refs` 定位原件，`times` 复核时点，`dimensions` 定位分组，`values` 回查该行的指标贡献。读取不传原始日志、提示词或模型正文。只读事务统一单次查询视图，`as_of` 是事实截止时间，不是跨请求保存的数据库快照。

## 告警 alerts

按告警发生时间取窗，每个已接收的告警身份算一次。分诊覆盖率、反馈覆盖率分别除以告警数。改判率只使用有明确方向的最新反馈和其之前同一材料最近的可比模型分诊。换材料、无法对照或方向未定不进入分母。反馈覆盖率不能作为检测准确率。

使用 `dimension=origin` 区分已核实的平台检测与其他来源，用 `dimension=detector` 查看检测源。风险、分诊和反馈分布使用 `risk`、`triage` 和 `feedback`。风险覆盖率取有效风险等级数除以告警数。人工误报占比 `false_positive_share` 以最新明确反馈中误报数除以真阳性、误报、良性之和。该指标不等于需要全量负样本的 FPR。

## 事件 incidents

`compression_rate` =（已归并警数 − 不同事件数）÷ 已归并警数。取窗与告警一致，按 `as_of` 回查当时的归属。未归并警不进入分母，零分母返回 null。压缩率描述合并程度，不代表判断正确率。

`diagnosis_seconds` 取首个完成诊断的生成时间减该轮开始时间。`escalation_rate` = 有明确整事件入案关联的事件数 ÷ 不同事件数，点选单警入案不算。诊断和升案按所选范围内事件的首条警计一次，趋势和来源组按代表警归属。事件数和压缩率各组独立去重。维度另有首诊结论 `diagnosis`、是否升案 `escalation`。

## 调查 investigations

案件按创建时间、工作按提交时间、尝试与轮次按开始时间计入。按 `origin` 查看告警、事件和主动发起。零警案也进案件数。按 `work_type` 分首查、续查、原题首查、反馈补查、扩围增量和显式重做。与启动任务同案同范围的准备记录已授权扩围，计 `increment_works`（`work_type=increment`），不计 `rerun_works`。两者底层 `intent` 都可为 `rerun`。`attempts` 统计任务尝试，`runs` 统计已开始的基础调查轮次，重试不增加案件数。

- `initial_seconds`、`run_seconds` 分别统计整案首查及全部轮次从开始至结束的时长。`stage_seconds` 统计单个阶段，不叠加子调用，可按 `stage` 分组。
- `completion_rate` 为执行完成轮次 ÷ 已开始轮次。`delivery_rate` 为完整交付 ÷ 已结束且交付状态已知的轮次。部分交付保留原报告定位。有交付不代表结案。
- `closure_rate` 为已结案数 ÷ 状态已知案件数。`closure_seconds` 为当前处于结案状态的案件从创建到本次结案的平均秒数。积压 `backlog_cases` 仅指创建窗口中仍未结案的案件。看全部积压应省略时间窗。

## 模型 models

按 `scene`、`model`、`provider`、`stage`、`state` 分析已保存的模型请求步骤。通常按模型步骤开始时间取窗。联合研判（`stage=joint_review`）按锚点事件归属和派发标记时间，每轮一次，回执完成前派发未知。调查规划（`stage=investigation_plan`）按案件归属和计划保存时间，每个有模型请求的计划版本一次。两者按回执判断派发和结果，已返回但输出无效计失败，缺请求的旧计划与纯程序兜底不计。独立回执不推算步骤耗时或任务数。只计有派发证据的请求，排除未发送、跳过和复用。已确认范围研判（`stage=object_review`）以明确派发标记为先，缺少标记时只用 `execution=returned` 确认已发。本地保存的未知回执本身不能证明请求已发出。已发超时按回执错误码统计。未能确认派发单列在 `model_calls.unknown`，已发但结果未定看 `unknown_calls`。`timeout_calls` 与结果状态可能重叠，不能相加。

- `tasks`、`attempts` 为已发请求关联的不同任务和尝试。`failure_rate` 为失败步骤数 ÷ 已发且明确完成或失败的模型步骤数，含输出校验失败。它不衡量业务研判的正确率。
- `latency_seconds` 为可确认的模型步骤本地起止时间差均值，不等于供应商纯推理时长。只有任务起止时不计。按 `refs.run_id`、`step_id` 和请求工件定位。
- `input_tokens`、`output_tokens`、`total_tokens` 只合计完整且一致的已知用量。若 `unknown_token_calls` 大于零，合计为已知部分。费用 `cost` 仅在 `dimension=currency` 且 `group` 指定币种时合计有价格版的记录。未定价见 `unpriced_calls`。
- 范围限已落库并能绑定运行步骤的请求。只有独立工件、汇总用量或缺少请求依据的调用不能据此反推。

## 知识 knowledge

检索按创建时间，使用按动作时间。主动准备（`stage=proactive_preparation`）按案件和查询 ID 去重，取查询观察时间，缺失时取首次计划保存时间。只读截至观察时点已保存的查询回执，无回执的旧计划不推算。命中不推断送入、引用或采纳。同范围重查只更新日志和告警，知识和资产沿用计划来源状态。`hit_rate` = 有可用候选的检索次数 ÷ 结果明确的已完成检索次数。未派发与复用不计检索，查空、过滤完、失败分列，失败不进命中率分母。`citation_rate` = 截至时点有引用的送入组合数 ÷ 窗内确认送入的请求与文档版本组合数。引用次数 `cited` 则按首次引用时间落窗。人工采纳 `adopted` 按操作和文档版本去重。可按阶段、主体、渠道、用途、状态或推荐原因分组。

`recommendations` 只计当前仍可核实、依据均不晚于截止时点的独立候选，按最后一项判断形成时间取窗。普通经验至少两次独立支持，重要人工反转一次可推荐。没有候选历史快照，不能据此还原已消失的候选。`publications` 计人工发布的版本，`published_candidates` 计不同候选。撤回不抹去历史发布和使用。发布记录缺可靠来源，指定来源时会排除。跨来源候选也不强归一方。

## 人工 human

- `operations` 按用户活动的操作编号去重，`intervened_objects` 按成功目标的类型和编号去重。批量操作、涉及对象数和 `recommendations` 独立经验候选数分别统计。
- `feedback` 逐次统计告警人工反馈与采用的案件人工判断。`overturn_rate` 以可比人工反馈为分母，同一材料或范围的有效前判发生恶意与良性或误报方向反转才计改判。仅采纳模型或同向确认不算。这里按操作逐次评估，告警统计则每警只看最新反馈。
- 委托按首次指定执行人时间入窗，按截至时点最新修订判断完成、取消和未交。`completion_rate` = 完成委托 ÷ 未取消委托。`completion_seconds` = 完成确认减首次指定执行人的有效平均秒数。改派按相邻修订的执行人变化计次，未交且已有明确期限并到期才计 `overdue`。不对事件或案件设期限。
