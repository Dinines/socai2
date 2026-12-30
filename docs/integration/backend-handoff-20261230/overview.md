# 态势首页与运营报告

## 页面缺口

[P286–290](../../requirements/ai-soc2-requirements.md#p286) 要求查看威胁来源和攻击目标分布。按实体分组展示数量和成员列表即可。攻击传播关系由已有案件攻击链展示。

现有 `GET /api/v1/soc/overview?period=24h` 另支持 `7d`、`30d`。见平台 `soc/overview.py` 的 `read_overview` 和 Web `features/overview/api.ts`。字段包括 `period/as_of/start/end/timezone` 与可空的 `alerts/assets/responses/scans`。现有告警计数、趋势、来源、战术、近期记录采用旧 `soc_alerts`，高风险资产使用平台资产关联。原接口保留。告警总数迁往[新统计](statistics.md)时，详情跳转也切到同一来源，避免两套表交叉算比例。

| 需求与页面 | 数据和计算 | 要新增或核实的工作 |
|---|---|---|
| 总体风险、实时变化 | 新告警按 `risk` 分组，事件与案件按现有等级筛选 | 总体等级的聚合规则还需产品选定。未确定前展示分布和未评级数量，不补分数 |
| 高风险资产、重点漏洞 | 已确认资产 ID、未修复且与资产绑定的发现、最后核实时间 | 补明细和资产跳转。未登记对象可查相关观察，不能按同名强行绑定漏洞 |
| 主要威胁和重大事件 | 告警检测类型、已发布诊断、在办案件及人工委托 | 点击进入原事件或案件。缺执行回执时只展示调查和建议状态 |
| 来源、攻击目标 | 标准活动里的发起端和目标端、可信资产关联 | 新增下述分组与回查。设备采集源、数据连接器、代理出口不能自动解释为攻击者 |
| 模型和运营趋势 | 六类统计按 UTC 日汇总，卡片共用截止点 | 模型调用失败、业务判断质量、人工委托完成分别展示。人工抽检样本和模板比较单独设计 |

## 拟议的分布合同，尚未注册

建议由平台提供 `GET /api/v1/soc/overview/distribution`。复用时间选择器，传解析后的 `time_from`、`time_to` 和可选 `as_of`。必填 `role=source|target` 与 `group_by=ip|host|asset`。返回 `as_of`、`total_alerts`、`unmatched_alerts`、`groups[]`。每组包含稳定键、名称、去重告警数和依据类型。

1. socai2 提供范围内告警及明确角色的观察引用。平台按租户核实资产关联。只对有明确依据的发起端和目标端分组。资产未登记时仍可按已观察到的 IP 或主机查阅。
2. 同一告警同一端同一分组只计一次。多目标可进入多组，不能相加作为总数。该角色无任何有效映射计入 `unmatched_alerts`。缺信息不推断来源或传播。
3. 点击排行请求拟议 `GET /api/v1/soc/overview/distribution/alerts`，保留原窗口、角色、分组和截止点，加 `group_key`、`limit` 与 `cursor`。单条通过 `alert_id` 打开 `GET /api/v1/socai2/alerts/{alert_id}`，沿用现有告警筛选和字段。
4. [合成示例](examples/distribution.proposed.json)中三条告警按目标资产查询，两条可归到同一资产，一条缺资产关联。点该组能核到两个不同告警 ID。

## 运营报告后续接口建议，尚未注册

对应 [P314–320](../../requirements/ai-soc2-requirements.md#p314)，平台负责排期、审核与导出。调查服务已有案件原结果、部分交付和人工复核版，复用其引用。运营报告不能作为正式案件判断，独立处置报告继续留给响应模块。

| 拟议接口，前缀 `/api/v1/soc/operations-reports` | 输入 | 输出和验收 |
|---|---|---|
| POST 根路径 | `period=daily/weekly/custom`、窗口、`as_of`、`template_version` | `report_id, revision, state`。服务端保存指标值、有效数、未知、引用和未取得的域。模型可写摘要，计算值由程序给出 |
| GET `/{report_id}` | 按需选 `revision` | 明细可回查指标、事件、案件及报告版。不可用域和空值保留 |
| POST `/{report_id}/reviews` | `expected_revision, decision, comment` | 返回被审核版本与审核记录。改稿新建版本，保留原稿 |
| GET `/{report_id}/export` | `revision, format` | 导出对应已审版，包含时间窗和来源。后续业务变化不改变该版数字 |

[日报草稿示例](examples/report.proposed.json)仅演示汇总和引用。正式定时任务、模板发布、导出格式均待平台排期。
