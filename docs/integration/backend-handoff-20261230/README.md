# 平台后端交接清单

**1.2 对接基线**　[当前功能](../../requirements/features-1.2.md) · [平台与原生接口差异](../README.md) · [任务状态](../analysis-tasks-http.md) · [建议复核](../response-advice.md) · [昇腾现场联调](../../operations/ascend-1.2.md)。以下三项保留原平台分工。

**先复用现有统计和安全助手，新增 BDW 管理查询及告警接入。** 三项工作的范围和验收分别见下表。助手部分说明业务场景和可用依据，平台沿用自己的会话与交互设计。

| 工作 | 现在可直接复用 | 平台还要做什么 | 第一批怎么验 |
|---|---|---|---|
| [SOC 运营指标与首页](statistics.md) | 指标目录和六类查询已转发，共 81 项定义 | 首页的 8 项指标、趋势和明细改读同一套统计。其余卡片保留现有来源 | 同一窗口下，卡片能点回贡献明细。MTTD 样例显示 60 秒，2 条有效、1 条未知 |
| [BDW 边界管理](boundary.md) | 已有探针、采集服务和数据表。告警接入后复用 Fusion 和调查链 | 新增 **5 个 GET 和 1 个后台接入任务**。绑定来源，提供安装包、设备与告警查询，保存接收进度和平台告警映射 | 同一源事件的两条告警分别可追溯。重读不新增，未确认关联时禁用跳转 |
| [安全助手功能场景](assistant-functional-scenarios.md) | 10 个快捷入口、通用会话、单警研判、事件补证、案件复盘和交班 | 围绕 20 个办案问题完善回答，先核对 9 个高频场景和统计追问。沿用现有业务入口办理 | 从告警追问到事件和案件，分清当轮覆盖、后到告警、当前判断、部分报告和建议状态。只读问答不改变案件 |

[模块设计](../../design/README.md) · [接口目录与调用顺序](../README.md) · [平台 OpenAPI](../spirithub-socai2.openapi.json) · [调查服务 OpenAPI](../../design/socai2-independent-api-v2.openapi.json) · [会话与知识 OpenAPI](../spirithub-assistant.openapi.json)

## 1. 直接调用与待补能力

页面从平台访问业务接口，示例省略域名。[接口索引](routes.csv)按方法和路径列出已登记、预留、仅调查服务提供和旧合同残留的操作。登记表示有这条路由，是否已在页面使用、是否有数据需分别核对。

| 需求 | 使用方式 | 还要留意 |
|---|---|---|
| 运营数据 | `GET /api/v1/socai2/statistics/catalog`，再查 `alerts`、`incidents`、`investigations`、`models`、`knowledge` 或 `human` | [81 项公式与请求](metrics.csv) · [统计合同](../soc-operations-metrics.openapi.json) · [MTTD 返回](examples/statistics-alerts.json)。5 项依赖真实处置记录的指标暂未开放 |
| 告警、事件、案件 | 按 [20 个场景的查询索引](assistant-scenarios.csv) 从现有业务接口取证，具体字段见[调查字段速查](assistant-query-fields.md) | 只用用户选定的对象和轮次。通用助手问答走 `/api/v1/assistant/conversations`，见[会话请求和返回](examples/conversation.json) |
| 告警归属 | `GET /api/v1/socai2/incidents/{incident_id}/records/members` 查当前成员及已有加入依据 | 完整历史、预览和纠正操作待平台转发。只解释当时的归属时先补历史读取，不能根据当前共同字段倒推原因 |
| 经验与知识 | 经验推荐查询走 `/api/v1/socai2/experiences/recommendations`，发布与撤回走平台 `/api/v1/knowledge/investigation-experiences` 相关操作 | 普通经验至少两次独立验证，重要人工改判一次可推荐。推荐、发布、被本轮引用和人工采纳分开记录 |
| 响应建议 | [只读建议](../response-advice.md)及[三层示例](examples/advice.json) | 本期保留建议结构和显示，不开发处置执行、回写或独立处置报告 |

### 待平台转发的告警归属操作

以下为调查服务[现有合同](../../../services/api/investigation_http/external_routes/membership.py)，前缀均为 `/api/v1/socai2/alerts/{alert_id}`。先读历史即可支持归并解释。预览和提交用于明确的人工纠正，不由对话自动触发。

| 方法和后缀 | 用途 |
|---|---|
| `GET /membership-history` | 按归入时间查各版有效期间。缺少历史依据时保留未知 |
| `POST /membership-preview` | 只读预览调整归属的影响 |
| `POST /membership-reviews` | 人工确认后按预览版本提交，影响变化时重新预览 |

### 避免误接的接口

- 两个案件专用操作 `POST /api/v1/socai2/cases/{case_id}/ai/messages` 及其下的 `POST /{message_id}/save` 仍预留 501。普通问答、人工判断、调查结果采用分别办理。
- `GET /api/v1/socai2/{alerts|incidents|cases}/{subject_id}/response-advice` 中的大括号表示三种主体任选其一。先看 `source_state`，区分缺少依据、过期和不可核实，再看 `state`。`not_generated` 表示尚未生成。仅当依据匹配且任务处于 `queued` 或 `running` 时继续刷新。失败或未知时保留错误及可用的 `review_hint`。
- 案件旧方案读取和导入不负责生成建议。`POST /api/v1/socai2/cases/{case_id}/responses/{plan_id}/sync` 仍预留 501。平台未提供 `response-links`，不能据此宣称执行回写已打通。

## 2. 后续安排

| 事项 | 后续需要的交付 |
|---|---|
| 首页分布、运营简报 | [来源和目标分布、运营报告](statistics.md#后续需求)依赖可回查的对象关系、统计快照和版本审核。重点资产和漏洞按可信关系展示，未登记资产仍可查已有观察 |
| BDW 第二批 | [运行资料、设置、名单和模块取证](boundary.md)另行联验。首装可独立交付，实时调查与在线升级不在本包范围 |
| 助手补证与交接 | [分批核对 20 个场景](assistant-functional-scenarios.md#建议核对顺序)，包括主动案、攻击链、人工协作、复核报告、知识与记忆 |
| 数据质量 | 按来源核对投递回执、资产与组织映射、扫描覆盖和知识命中。模型评价需可比样本与人工复核，不能用失败率或改判率代替准确率 |

## 3. 核对范围

2026-12-31 整理，依据 socai2 `b967a105c`、SpiritHub `d78c17f4`、[原始需求](../../requirements/ai-soc2-requirements.md)和[21 调查链验收](../../operations/evidence/flow-enable-21-20261230-01/README.md)。平台 `/api/v1/socai2` 下登记 147 个操作，其中 3 个为 501 预留。索引中另有 30 个助手路由、4 个平台经验操作、6 个调查服务独有操作和 1 项仅在旧桥接合同出现的记录。本轮[结构与合成联调核对](../../operations/evidence/module-contracts-21-20261231-01/README.md)列出现场通过与失败项。平台与调查服务的同名路径按各自合同解释。

文件名含 `proposed` 的是讨论稿，供评审和模拟。示例均为合成数据。示例中的 `request` 和 `response` 用于展示 HTTP 往返，实际调用只发送相应请求头和请求体。统计示例直接给出响应体。BDW 管理和助手连续问答尚未做端到端验收。
