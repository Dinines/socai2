# 事件诊断：本轮范围与实际覆盖查询

**1.2 诊断读取**　若本轮签收报告判定引用超出成员范围，`analysis-status` 会说明未形成全事件判断的原因。已发布诊断只覆盖对应轮次。当前没有有效判断时可调用 [response-advice](response-advice.md) 查询复核提示，不能因为没有建议就推断风险已排除。

事件详情以已发布诊断为准，历史尝试独立展示。`input_selection` 记录当轮选入成员，`analysis_coverage` 记录结论实际覆盖。案件使用时保留来源范围及本案交集。另见[更新](change-updates.openapi.json)及[联合研判](joint-runs.openapi.json)。

[模块接口与调用顺序](README.md) · [平台合同](spirithub-socai2.openapi.json) · [原生合同](../design/socai2-independent-api-v2.openapi.json)

## 请求与结果位置

路径省略`/api/v1/socai2`。

| GET接口 | 输入 | 返回与操作结果 |
| --- | --- | --- |
| `/incidents/{incident_id}/analysis` | `incident_id`必填UUID；`limit`可选，默认20、1–50；`before_run_id`可选，使用上一页`next_before_run_id` | `current`返回当前诊断指针对应记录，`entries`返回历史分析；两处的每个事件Entry均含下述对象。请求只读取保存内容，不发起诊断。 |
| `/incidents/{incident_id}/analysis/runs/{run_id}` | 事件UUID和属于该事件的Run UUID | 返回该Run的执行状态、实际诊断及冻结范围/覆盖。任务GET和统一Run目录中的结果链接指向这里。 |

上述查询参数`limit`是历史列表单页条数，与响应`input_selection.limit`所表示的单次诊断选入上限无关。

事件详情沿原`analysis_url`进入诊断目录；当前指针、历史尝试、是否适用于当前材料分别保留原字段。不把最新失败尝试当成当前有效诊断，也不在事件列表复制一份全事件结论。

## input_selection：本轮实际选入范围

| 字段 | 含义 |
| --- | --- |
| policy | `recently_linked`，按最近加入事件的成员选择，不按告警发生时间选择。 |
| limit | 本轮实际采用的选入上限，来自执行配置；默认100。 |
| order | `linked_at_desc_alert_id_asc`，加入时间倒序，同时间按告警UUID升序稳定选择。 |
| captured_at | 本轮捕获成员范围的时间，带时区。 |
| total_member_count | 捕获时事件的全部成员数，不是页面当前数量。 |
| selected_count | 本轮实际选入数量，等于`selected_alert_ids`长度。 |
| omitted_count | 捕获时未选入数量；与selected_count之和等于total_member_count。 |
| selected_alert_ids | 本轮实际选入的告警UUID，沿保存的选择顺序返回；不能拿当前成员替换。 |
| input_artifact_id | 保存本轮冻结输入的工件UUID，可沿该Run工件目录/正文接口追溯。 |

本对象来自同一次Run保存的输入。开始后新加入事件的告警不会改写它；需要查看当前成员时使用原事件成员查询。

读取时的新鲜度按该Run冻结的选择规则与当前业务材料比较；运行配置调整选入上限后，下一次check/执行才重新选择，不回写旧Run的范围回执。

## analysis_coverage：结论实际覆盖

| 字段 | 含义 |
| --- | --- |
| state | `complete`覆盖捕获时整个事件；`partial`只覆盖部分；`none`已知没有成员被实际覆盖；`unknown`无法可靠确定。 |
| analyzed_count | 已分析且给出判断的选入成员数，不含下面待核成员。 |
| unresolved_count | 已分析，但结论仍待核的选入成员数。待核不等于没有分析。 |
| not_analyzed_count | 已选入但未被实际分析覆盖的成员数。 |
| covered_alert_ids | analyzed和unresolved两组的成员ID并集；数量等于这两项之和。 |
| limitations | 保存结果对应的覆盖限制说明；不能把限制说明当成新的分析结论。 |

三种计数在选入集合内互斥，已知时之和等于selected_count。未选入的成员只记在omitted_count，不再算进not_analyzed_count。无法可靠确定时计数和covered_alert_ids保持null，state为unknown，不补成0。

例如捕获事件260条，实际选入100条，其中80条给出判断、20条待核、0条未分析：选入范围全部交付仍可为`delivery_state=complete`，但另160条没有纳入，因此`analysis_coverage.state=partial`。执行是否结束、交付是否完整、覆盖范围和模型质量分别判断。

## 历史、失败及错误

- 历史Run未保存选入或覆盖信息时，相应对象为null，不用当前数据回填统计。
- Run失败或结果未知时保留原状态和已保存原件；覆盖字段按真实保存情况返回，不因为HTTP成功而标成complete。
- 不存在的事件或不属于该事件的Run返回404；UUID/分页参数不合法返回422；依赖不可用返回相应5xx。合法空历史返回200，不能把读取失败当成空历史。

新增字段仅属于事件Entry及事件目录。告警的分析列表和Run详情继续原StageEntry/StagePage合同，没有这两个对象。

## 验收与接入状态

配置、开关及验收范围见[运行说明](../../deploy/aisoc21/flow-runtime.md)和[项目进展](../../PROGRESS.md)。[原批次验证记录](https://github.com/Dinines/socai2/blob/6a58c925cb55d2f7b03984746c5a0cdd7c1f1aa3/docs/integration/incident-analysis-http.md)保留当时的接口和现场限制。
