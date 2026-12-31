# 告警、事件与案件的前后端交接

**1.2**　[功能范围](docs/requirements/features-1.2.md) · [接口与读取顺序](docs/integration/README.md) · [昇腾实装手册](docs/operations/ascend-1.2.md) · [21 回归](docs/operations/evidence/release-v12-20261231-01/README.md)

[平台工作清单](docs/integration/backend-handoff-20261230/README.md) · [按模块查调用顺序](docs/integration/README.md) · [逐项接口索引](docs/integration/backend-handoff-20261230/routes.csv) · [业务设计](docs/design/README.md)

## 1 接手入口

### 按业务调用

- 接产品页面时查[平台 OpenAPI](docs/integration/spirithub-socai2.openapi.json)。对接调查服务时查[调查 OpenAPI](docs/design/socai2-independent-api-v2.openapi.json)。共同前缀 `/api/v1/socai2` 下有 142 个同方法、同路径的操作。差异及 501 预留项见[调用端对照](docs/integration/README.md#先选调用端)。
- 助手沿用[通用会话](docs/integration/spirithub-assistant.openapi.json)。办案追问按[场景](docs/integration/backend-handoff-20261230/assistant-functional-scenarios.md)和[字段](docs/integration/backend-handoff-20261230/assistant-query-fields.md)取证。正式判断在业务页确认。
- 统计和 BDW 分别查[指标口径与样例](docs/integration/backend-handoff-20261230/statistics.md)和[管理查询草案](docs/integration/backend-handoff-20261230/boundary.md)。接口示例使用合成数据。

### 请求、版本和错误

从页面沿用平台身份和租户上下文。原生服务的运行身份由站点配置。按操作所在合同传参。需要 `operation_key` 的写操作在同一次提交中复用同一个键，改变意图时换新键。需要 `expected_row_version`、判断版本或计划版本时读取目标对象的当前版本。

发生版本冲突先重读并核对变化。参数校验失败按返回字段修正。请求超时且提交结果不明时先查任务或业务回执。异步受理后按 `status_url` 和 `task_id` 查[进度](docs/integration/analysis-tasks-http.md)，结束后取轮次和交付。读取详情不会重新执行调查。

## 2 当前运行环境

### 2.1 21 生产环境

21 的页面经 SpiritHub 平台访问调查数据。调查 HTTP 独立运行，Fusion、调度器及知识处理各有配置。[运行说明](deploy/aisoc21/flow-runtime.md)列明依赖和开关。[当前进度](PROGRESS.md)记录已验证范围。此前的独立 Swagger 包和早期联调端口只供查历史。4177 为内部运行记录查阅页。

## 3 数据库与字段关系

[现行结构](docs/design/socai2-data-contract-current.json)对应调查迁移 161。[数据库说明](deploy/database/CURRENT.md)列出升级关系。界面字段以调用端的 OpenAPI 为准。

| 关联 | 用途 |
|---|---|
| `alert_id`、`material_id` | 回查本条告警和指定材料。分诊与人工反馈分别保存 |
| `incident_id`、成员记录 | 识别所属事件、加入依据和成员变化。已发布诊断只代表当轮实际覆盖 |
| `case_id`、接收及分配回执 | 确认哪些告警真正入案。相关证据、排除项和历史关联分别显示 |
| `task_id`、`run_id`、`result_id` | 分别定位调度任务、执行轮次和已形成的结果。一次任务可有多次尝试 |
| `assessment_id`、`report_id` | 分别定位正式判断和报告版本。报告生成、人工核改及结案各自留痕 |

## 4 页面读取合同

### 本期产品取数与跳转

| 页面 | 首屏 | 按需展开 |
|---|---|---|
| 告警 | 告警事实、风险等级、当前反馈与原分诊 | 原始材料、同主机和相关线索、所属事件及分诊步骤 |
| 事件 | 已发布诊断、当前成员、未处理变化 | 本轮选入和覆盖、联合候选、关联案件与升案回执 |
| 案件 | 当前判断、所选轮次的结论、实际影响、依据和待核项 | 攻击链、证据、协作、报告版本和调查记录。主动案待确认时展示计划和范围 |
| 响应 | 先读来源和状态，再显示建议或复核提示 | 查看已有关联方案。执行、处置结果回写和独立处置报告由响应模块承接 |

路径详见[告警与事件](docs/integration/README.md#告警与事件)、[案件调查与复核](docs/integration/README.md#案件调查与复核)和[响应建议](docs/integration/response-advice.md)。

### 三类列表完整导出

分别调用 `GET /api/v1/socai2/alerts/export`、`GET /api/v1/socai2/incidents/export` 和 `GET /api/v1/socai2/cases/export`。按接口复用当前筛选、排序和 `columns`，无需拼接已加载的分页。跨告警线索查[线索接口](docs/integration/clues.openapi.json)。

### 事件顶部归并统计

`GET /api/v1/socai2/incidents/grouping-summary` 返回归并统计。与事件列表保持可共用的筛选条件。总体统计、当前页数量及单轮覆盖范围分别取数。

## 5 状态、交付和空态

- 主动案准备完成后，等待人工确认。启动后优先看实际调查结果。`GET plan-start`、调查任务和报告分别回答是否启动、执行到哪一步以及交付了什么。
- 当前没有已采用判断时展示所选轮次及采用状态。缺少完整报告继续查[部分报告](docs/integration/case-partial-report.openapi.json)，保留成功环节、失败点、缺少依据和未核问题。待复核也可以是完整交付。
- 对照[调查变化](docs/integration/change-updates.openapi.json)区分本轮成员与后到告警。旧轮进行中保留原输入。当前成员总数不能替代该轮的覆盖数。
- `response-advice` 先查主体及 `source_state`。告警与事件没有判断版本时仍查当前提示，`missing` 和 `not_generated` 可附带 `review_hint`，没有建议时停止加载。只在来源匹配且生成中刷新，历史建议不得借作当前建议。

## 6 Case 与人工反馈操作

[办理流程](docs/integration/case-workspace-actions.md)覆盖分配、调查、问题、委托、人工判断及结案。告警反馈保留原分诊。案件可直接填写首版人工判断，或预览后采用本案指定结果。对比[判断历史](docs/integration/result-adoption-http.md)和[报告版本](docs/integration/case-report-editions.openapi.json)分别验证。

[攻击链](docs/integration/case-attack-chain.md)将证据和推测放在同图。核查时说明来源并保留人工操作记录。新一轮调查不能改写原版。

### Case普通评论

`GET/POST /api/v1/socai2/cases/{case_id}/comments` 用于案件交流。原题答复走 `war-room`，交付或修订委托走 `tasks`。评论不会形成正式判断。

### Case附件引用

上传和下载走平台。`GET/POST /api/v1/socai2/cases/{case_id}/attachments` 维护附件引用，按 `attachment_id` 核对归属。助手会话附件与案件附件分别关联。

## 7 知识能力与当前交付范围

告警、事件、案件按需检索。案内记忆按案件和问题接续。人工改判先进入推荐条件检查，在知识模块审核发布。具体要求和查询顺序见[知识、案内记忆与人工经验](docs/investigation/knowledge-memory.md)。

## 8 联调签收顺序与剩余事项

1. 从一条已接收的告警核对事件及成员，检查该成员是否进入本轮诊断。
2. 从事件升案核对接收案和任务。另建一个零成员主动案，核对准备、确认与首轮的先后关系。
3. 选定轮次，分别检查报告完整性、当前采用判断、人工反馈和建议来源。缺依据时应结束加载并明确说明。
4. 首页按同一窗口对照指标和明细。助手按同一对象及轮次核对引用。BDW 管理、归属纠正转发、处置执行与预留路由的进度按[平台清单](docs/integration/backend-handoff-20261230/README.md)单独判断。

<a id="81-2026-11-07-正式库数据库与-get-核对"></a>
<a id="84-12-续修后的有值结果与读取2026-11-08"></a>
<a id="85-事件交付与待复核的读取本地已验21待发布"></a>

[旧版交接原文](https://github.com/Dinines/socai2/blob/6a58c925cb55d2f7b03984746c5a0cdd7c1f1aa3/FRONTEND_BACKEND_HANDOFF.md)仅用于核对历史批次和旧编号。
