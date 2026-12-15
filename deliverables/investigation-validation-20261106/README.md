# 告警、事件与 Case 联调资料

前后端统一合同从[交接指南](../../FRONTEND_BACKEND_HANDOFF.md)进入。本目录提供功能清单、字段有值／空值样例和固定测试原件；环境、接口及开放状态以当前合同为准。

| 使用目的 | 入口 |
| --- | --- |
| 本轮文档遗漏核对 | [功能范围→43接口→固定/动态字段审计](http-handoff-audit/README.md)，字段语义已合入两端Swagger docs3，按告警/事件/调查接口分类 |
| HTTP接口逐项交接 | [43个后端HTTP操作、用途、参数、结果、状态及示例](http-handoff/README.md)；[OpenAPI](http-handoff/openapi.json)；[Swagger部署入口](../../deploy/api-docs/README.md) |
| 页面功能与实现状态 | [逐页功能清单](frontend-feature-list.md)：用途、操作结果、原型／服务页／后端分别说明 |
| 规则确认记录 | [D01–D07 全部已确认](../../docs/design/investigation-product-decisions.md) |
| 功能字段与跳转 | [F01–F28／J01–J14 技术附录](frontend-data-navigation-contract.md) |
| 表、关联键和读取 | [服务端数据交接](../../docs/investigation/socai2-page-data-handoff-20261106.md) |
| 字段及空态 | [字段取数样例](page-field-samples.md) |
| 两案生产读取参照 | [365 次 GET 与 16,820 项核对](../../docs/operations/evidence/case-current-flow-20261110-01/readback-03/summary.json) |
| 本次 Case/H HTTP | [两轮调查与人工修订、一次生产写读](../../openspec/changes/archive/2026-11-11-enable-case-human-http-flow/validation.md) |
| 待完成功能 | [问题清单](../../docs/investigation/current-issues.md) |

## 调查运行记录页

本机冻结站点可从[工作台](http://127.0.0.1:4177/)左上角进入 [War Room](http://127.0.0.1:4177/#war-room)，也可筛选有共享视图的已导出快照，按批次点击行内入口。点击题目先看当前回答和待办，再从「这个回答怎么来的」回查取材、候选与人工确认。历史分析默认收起。旧详情链接保留当时页面，最新入口见[本机查阅记录](../../docs/operations/evidence/4177-war-room-navigation-20261212-01/README.md)。

[4177 调查工作台](http://127.0.0.1:4177/)用于查看 Run、步骤、实际输入、原答、错误、交付及保存的工件。21 的当前工作台与服务版本见[交接指南运行环境](../../FRONTEND_BACKEND_HANDOFF.md#2-当前运行环境)；工作台只监听 `127.0.0.1:4177`。本机沿[SSH 接入说明](../../docs/operations/mac-ssh-relay-20261107.md)转发：

```sh
ssh -N -L 127.0.0.1:4177:127.0.0.1:4177 sting-infra21
```

生产模式从 `aisoc.socai2` 按授权租户读取最近 Case，每批五案，详情每 15 秒检查已提交变化。生产缓存位于 21 的 `/opt/sting-aisoc-socai2/data/production-workbench/`，展示源码更新后会重新生成页面。独立静态条目保留测试来源；本批发布核实时 21 为 35 份，本地 64 份，两者不混计。本轮追加一份 Case/H HTTP 两轮资料，提示、人工修订、原答和失败均可查；演练材料和助手代拟核查明确标注。既有隔离 PG 条目的模型/工具替身标签保持。追加的 143 个文件和 144 次静态 HTTP 读取核验通过，原记录保持。[发布回执](../../docs/operations/evidence/case-human-http-20261111-01/static-publication.json)

流程在左侧，节点详情在右侧；窄屏上下排列。点击阶段、模型或查询，使用“概览与原因／提示词／输入／输出／原始记录”切换内容；模型输入包含实际消息和 Schema，原答保留原文。阶段的“关联步骤”可进入每次实际模型调用；Deep 失败且没有动作结果时也可查看调用。切换轮次会清空旧选择，缺少记录明确显示空态。“定位到完整原件”仍可打开下方保存记录。页面读取和节点选择不触发模型或业务写入。

| 查阅对象 | 关联依据 |
| --- | --- |
| 告警材料与分诊 | `alerts.id`、材料指针、`runs.alert_id`；无分诊仍展示主体和原件 |
| 事件成员与诊断 | `incidents.id → incident_alerts/incident_diagnoses`、`runs.incident_id` |
| Case 各轮处理 | `runs.case_id → run_steps.run_id`，按 `seq/parent_step_id` 展开，输入输出用该步工件 ID |
| 原件与日志 | `logs/<内容指纹>/manifest.json`、逐步 JSON 和工件相对路径；复制整个日志目录保留引用 |

告警和事件 ID 入口搜索已发布主体快照。新主体可从所属 Case 加载，或导入完整主体快照。系统没有保存的步骤保留空态，不补造执行日志。页面阅读不会执行模型、工具或业务写入。

### 从导出更新静态资料

本地已更新的 Case 详情提供“按原问题接手”。在来源 Run 下展开一道问题，可用“本题链接”直达同一冻结问题。展开回答或补查可查原字段、签收回执、支持与反证及关联人工修订。页面的当前版本和成员变化以该份导出为准。已验收的原问题（本机留存 `../../docs/operations/evidence/case-question-handoff-20261207-01/question.html`）

有后轮接续的原题可在“该后轮的直接查询”中打开原始返回。点击后轮问题还能展开首条业务记录，查到绑定成员、返回行数和截断情况。明确复用的回执附派发记录。快照缺少来源时会显示缺口。查看命中与查空的例子（本机留存 `../../docs/operations/evidence/case-question-query-20261208-01/question.html`）

收尾回答的已签收观察可定位查询原始行，原题也可打开收尾阶段未签收回答的回执。[硅基流动本机验证](../../docs/operations/evidence/case-question-answer-20261208-01/README.md)

单份页面导出须包含 `manifest.json`、`database.json`，清单格式为 `socai2.page-export.v1`，有租户、批次、当前 28 表行数及逐文件 SHA-256，兼容旧 29 表快照。批次身份取导出清单，直接导入完整导出目录：

```sh
python docs/operations/update_processing_audit.py --batch '<导出目录>'
```

也支持含 `plan.json/readback/` 的登记批次、含 `exports/<取样时间>/` 的单主体采集目录及含 `cases/<案例>/export/` 的多案包。工具先核内容指纹、行数、凭据及关联；失败保留现有索引。来源只读，重复同一份资料更新同一登记，原失败和其他批次保留。

在能够访问目标 PG 的环境，用只读连接 `SOCAI2_AUDIT_DATABASE_URL` 采集指定 Case。租户和案件均使用真实 UUID，连接串留在私密配置：

```sh
python docs/operations/capture_processing_case.py --tenant '<租户UUID>' --case '<Case UUID>' --folder '<本案导出目录>' --follow 15 --site deliverables/investigation-validation-20261106/processing-audit
```

省略 `--follow` 采集一次；省略 `--site` 只生成导出。离线预览：

```sh
python -m http.server 4179 --bind 127.0.0.1 --directory deliverables/investigation-validation-20261106/processing-audit
```

静态发布到 21 使用[当前发布配置](../../deploy/aisoc21/workbench-current.json)，保存新增批次回执后运行 `publish_processing_audit_batch.py --config <配置> --publish`。此入口只更新静态材料和登记，不重启服务，不写调查数据库，不调用模型。

## 固定样例包

下列 ZIP 按生成时的指纹保留，提供可复现的字段及失败样例；不能作为当前部署包或运行状态。当前生产的样例优先使用上方两案读回。

| 材料 | 用途 |
| --- | --- |
| [四案预览与原件](21-qwen9b-handoff-cases-20261106.zip) | 解压后打开 `preview/index.html`；Q01–Q04 的 GET、29 表快照、模型回执及字段样本。SHA-256：`73f108f1c6b62dd3f82540b05f59e7009691501f33553c0fd644481d1262ffaf` |
| [单案包](21-qwen9b-pilot-20261106.zip) | 告警、事件、独立调查静态页，包含系统容量收尾与未产出 Case 模型结果的空态 |
| [逐阶段处理审计](ie-processing-audit-20261106.zip) | 独立测试库保存的输入、步骤和实际落库；结论见[处理审计](processing-functional-audit.md) |
| [完整调查测试包](socai2-investigation-tests-20261106.zip) | 已保存的模型批次、无模型合同样例、页面与回执；解压从 `START_HERE.md` 开始。SHA-256：`361eb5b37d89bf31663f813f991c373f5f65173a80789963e40bef2142b8170a` |

原测试中的 failed、unknown、partial、截断及质量未通过全部保留。有模型正文与工件不等于结论正确；待复核和交付完整性分别展示。私密运行配置、密码与访问凭据不进入资料包。
