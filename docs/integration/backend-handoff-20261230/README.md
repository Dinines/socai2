# SOC 前后端功能清单与后端交接

2026-12-30 · socai2 与 SpiritHub 的 `codex/case-workspace-advice` 本机工作树。读者为调查服务、平台后端、Web 和数据接入同学。[21 实际发布与验收](../../operations/evidence/flow-release-21-20261230-01/README.md)单独记录。下文标为拟议的接口和接线仍待实施，BDW 的采集工程引用需配套代码。

**建议先做三件事**。平台总览接现有统计，安全助手接调查只读查询，BDW 先通设备与告警身份。响应暂只消费建议结构。

## 交接入口

| 要查什么 | 使用哪份材料 |
|---|---|
| 从页面到接口，后台和 Web 各做什么 | 下方分工表、[可分派任务表](backlog.csv) |
| MTTD、归并、调查、模型、知识、人工 | [81 项中文清单与公式](metrics.csv) · [接线与计算](statistics.md) · [完整 JSON 示例](examples/statistics-alerts.json) · [指标目录](../soc-operations-metrics.catalog.json) · [统计 OpenAPI](../soc-operations-metrics.openapi.json) |
| 态势首页、来源与目标统计、运营日报 | [页面和拟议合同](overview.md) · [分布与下钻](examples/distribution.proposed.json) |
| 告警、事件和案件调查中怎么问助手 | [20 个办案场景与连续追问示例](assistant-scenarios.md) · [场景与接口对照表](assistant-scenarios.csv) |
| 安全助手如何查到证据 | [会话、工具及问题清单](assistant.md) · [会话收发](examples/conversation.json) · [拟议工具](examples/assistant-tool.proposed.json) |
| BDW 如何接入已有告警链 | [功能 1–10](boundary.md) · [拟议交互](examples/boundary.proposed.json) |
| 响应一直读取，或读完没有建议 | [判断方法](#响应建议和旧方案) · [三层读例和两种有效空态](examples/advice.json) · [建议对象 Schema](../response-advice.delivery.json) |
| 已有路由和模型名 | [接口对照表](routes.csv) · [工作树核对说明](#核对范围) |

示例全部为独立构造的虚构数据。`*.proposed.json` 是建议稿，不可复制到现网调用。示例中的 `request`、`response` 是展示 HTTP 的外层容器，只发送其中的请求体和相应请求头。统计样例直接是响应体。

## 谁来做，做到哪里

P0 优先复用现有接口，P1 新增跨模块能力，P2 依赖另外的数据或产品决定。各项的完成标准见任务表。未核实现场的功能保留“待联验”。

| 工作 | 现状 | socai2 / 数据接入 | SpiritHub 平台后端 | Web |
|---|---|---|---|---|
| P0 运营指标 | 已有统计与桥接，总览仍用旧表 | 维护指标公式、分母和原件引用 | 统一时间窗与访问范围，沿用统计 GET | 总览卡片、趋势、分组、明细，未知值分列 |
| P0 助手 | 通用会话和部分调查查询已有 | 复用任务、诊断、采用、攻击链及建议查询 | 在现有工具注册表加受限读取，校验对象与版本 | 从当前对象提问，列来源和可点击证据 |
| P0 BDW | 探针与安装材料已具备，管理 API 尚待开发 | 维护单路成警、回执和稳定身份 | 接固定来源，提供列表、详情、下载及关联查询 | 设备页、下载页与原告警跳转 |
| P1 态势总览 | 有趋势和排行，缺同口径来源、目标与依据 | 提供标准活动角色和事实关联 | 按实体角色聚合，核实资产关联 | 分组排行，点击回查原告警 |
| P1 报告 | 有调查报告和人工复核，运营报告需另接 | 复用结果版、部分报告和指标 | 保存统计时点、模板版本、审核状态和引用 | 日报、周报、阶段稿、审核和导出 |
| P1 生产数据 | 本机合成链路有据，正式源需单验 | 平台规则警、湖与接收回执按来源核实 | 核实资产、漏洞、知识来源及未登记对象 | 明示查空、未查询、查询失败、无可用关联 |
| P2 模型质量与系统管理 | 用量有接口，复核评价和全平台管理要另核 | 保存模型版本与有人工依据的结果关系 | 核实模板比较、数据源健康、审计与平台运维缺口 | 不拿失败率或改判率当模型准确率 |
| 后置 响应执行 | 三层建议可读，本站未启用生成 | 保留独立判断版本，按策略生成 | 本期不接审批执行、回写或处置报告 | 区分建议、执行、暂无依据和请求失败 |

### 现成的业务链，避免重做

以下路径统一省略 `/api/v1/socai2`。`{id}` 表示对应的主体标识，精确参数名见 CSV。沿用平台登录态及租户绑定，不新增身份探测依赖。页面从已授权业务接口取数，浏览器不连调查内部服务。

| 入口与动作 | 现有读写 | 页面或助手必须区分 |
|---|---|---|
| 告警筛选、分诊、线索回查 | GET `/alerts`、`/alerts/{id}/analysis`、`/alerts/{id}/clues`、`/risk-levels` | 原始警与后续分诊、人工反馈分开。只展示风险等级 |
| 事件更新与跨事件联合研判 | GET `/incidents/{id}/updates`、`/analysis-tasks`（接在同一事件后）、`/joint-candidates`，人工点击后 POST `/incidents/{id}/joint-runs` | 新成员触发更新检查，任务与已发布诊断分开。联合研判不自动并案 |
| 普通或主动调查 | POST `/incidents/{id}/investigation-cases` 或 `/cases/proactive`。GET `/cases/{id}/preparation`、`/cases/{id}/plan-start`，确认用 POST 同一启动地址 | 普通案自动执行，主动案先准备再确认。零成员允许，相关告警先是证据。自动升案按策略，默认关闭 |
| 调查变更 | GET `/cases/{id}/update-status`，POST `/cases/{id}/scope`、`/cases/{id}/investigations` | 人工确认扩围后增量执行，在途轮保留原范围。扩围与同范围重查分计 |
| 报告、攻击链与人工判断 | GET `/cases/{id}/investigations/{run_id}/partial-report`、`/cases/{id}/attack-chain`、`/cases/{id}/assessments`。人工判断 POST 同一 assessments 路径，链路核改 POST `/cases/{id}/attack-chain/reviews` | 优先结论、影响、缺口。版本化原报告和复核版并存。业务判定、采用和执行状态独立。确认实线，推测虚线，人工补录留痕 |
| 协作与经验 | GET `/cases/{id}/war-room`、`/cases/{id}/related-cases`、`/experiences/recommendations` | 记忆是当前调查上下文。知识有出处与版本。普通经验至少两次独立支持，重要人工改判一次可推荐，发布另审。事件和案件无期限 |

### 响应建议和旧方案

`GET /api/v1/socai2/{alerts|incidents|cases}/{subject_id}/response-advice` 只读。分诊、发布诊断、采用案件判断分别提供该层生成依据。案件报告完成也可能还没有采用判断。查询历史用[对应版本参数](../response-advice.md)。生成依赖服务配置和任务消费，页面刷新不派任务。

1. 请求尚未返回，检查接口耗时、错误及授权。[本机事件与相邻读取复测](../../operations/evidence/flow-close-01-06-20261230-01/response-read.md)包含不同数据库连接设置的对照。
2. 请求成功先读 `source_state`。`missing` 缺判断依据，`stale` 已过期，`unavailable` 不可核实，`historical` 是指定历史，`current` 是当前有效依据。
3. 再读 `state`。`not_generated` 没有生成任务，仅凭它无法推断开关状态。仅对匹配当前依据且 `queued/running` 的任务继续自动刷新。`failed/skipped/unknown` 分别说明失败、跳过、结果未知。`completed` 再读 `advice.status/items/gaps`，建议无执行效力。
4. [三层示例](examples/advice.json)依次给出事件已有诊断尚未生成、案件缺采用依据、告警已有一条核实建议。第三条为结构示例，未在站点触发。
5. 平台早期 `/cases/{case_id}/results/{result_id}/response` 查询或导入既有 proposal。`POST /cases/{case_id}/responses/{plan_id}/sync` 当前预留 501。上游 `POST /cases/{case_id}/response-links` 未注册到平台。不要把这三条当成新版建议生成接口。

## 核对范围

- [原始需求索引](../../requirements/ai-soc2-requirements.md#p286)、[历史差异](../../requirements/socai2-functional-gaps-20261228.md)、[近期修订与验收](../../operations/evidence/flow-close-01-06-20261230-01/README.md)。历史差异只用于找问题，后续实现和用户已定取舍优先。
- 调查侧检视 `services/api/investigation_http/external_routes` 与 `services/api/app/socai2`。平台从本机运行镜像的 `spirithub.api.routes` 读取四个路由模块的注册结构，与 `backend/src/spirithub/soc/bridge_contract.json` 和 `web/src/shared/api/generated/live.ts` 按方法加路径对照。无生产数据导出。
- `/api/v1/socai2` 有 141 个转发操作、3 个文件操作、3 个平台案件方案操作。147 个均有生成类型，含 3 个预留 501。另列上游独有的 1 个操作。助手会话模块另有 30 个登记操作，其中 9 个在本次 Web 生成类型中未匹配，须一并看手写 `features/assistant/api.ts`。例如 stream、skills、promptbooks 已有手写调用。CSV 合计 178 行操作，不等于全部可用或均已接页面。
- CSV 中上游参数和响应类型取自桥合同，平台自有接口在这些列留空，不能理解成没有参数。`—` 表示该列没有找到对应项。示例只验证所列结构和必要计算，未发真实问题、代人工采用或执行处置。
