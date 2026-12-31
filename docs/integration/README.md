# 模块接口与调用顺序

**1.2 调用约定**　[功能与状态](../requirements/features-1.2.md) · [执行与排队](analysis-tasks-http.md) · [响应建议和程序复核](response-advice.md) · [报告缺口](case-partial-report.openapi.json)。本次复用现有字段和路径。原生合同中的 v2 表示接口合同代际，应用版本为 1.2。

[业务流程](../design/alert-lifecycle-20261229.md) · [平台交接](backend-handoff-20261230/README.md) · [逐项操作索引](backend-handoff-20261230/routes.csv) · [请求与返回示例](backend-handoff-20261230/examples)

## 先选调用端

| 接入点 | 路径和操作 | 使用者 |
|---|---|---|
| [平台调查合同](spirithub-socai2.openapi.json) | 132 条路径、147 个操作 | Web 与平台业务调用方 |
| [原生调查合同](../design/socai2-independent-api-v2.openapi.json) | 134 条路径、148 个操作 | 平台后端与调查服务对接 |
| [助手与知识合同](spirithub-assistant.openapi.json) | 通用助手 30 个操作、调查经验 4 个操作 | 平台会话、附件、人工确认与知识管理 |

前两份合同均以 `/api/v1/socai2` 开头，下文省略此前缀。2026-12-31 按方法和路径比对，有 142 个共同操作。两端的身份、请求头、参数、包装及异常分别以各自合同为准。操作登记数包含预留项。

| 差异 | 哪端有 | 接入方式 |
|---|---|---|
| 告警归属历史、预览、确认 | 调查服务独有 3 项 | `GET alerts/{alert_id}/membership-history`、`POST …/membership-preview`、`POST …/membership-reviews`。页面仍需平台转发 |
| 经验发布记录、发布及撤回 | 调查服务独有 3 项 | `GET experiences/publications`、`POST experiences/publish`、`POST experiences/withdraw`。平台另有 `/api/v1/knowledge/investigation-experiences` |
| 案件附件上传、下载 | 平台独有 2 项 | `POST cases/{case_id}/attachment-uploads`、`GET cases/{case_id}/attachments/{attachment_id}/download`。附件引用用共有接口 |
| 既有响应方案 | 平台独有 3 项 | `GET/POST cases/{case_id}/results/{result_id}/response` 用于已有方案读取和导入。`POST cases/{case_id}/responses/{plan_id}/sync` 预留 501 |
| 案件专用问答和另存 | 两端均预留 2 项 | `POST cases/{case_id}/ai/messages` 和 `POST …/ai/messages/{message_id}/save` 均为 501。普通对话使用平台通用助手 |

## 告警与事件

| 场景 | 读取与办理顺序 |
|---|---|
| 查告警与原文 | `GET alerts` → `GET alerts/{alert_id}` → 按引用读 `GET alerts/{alert_id}/materials/{material_id}`。可按[列表筛选](alert-list-filters.openapi.json)和[线索](clues.openapi.json)回查同类告警 |
| 读分诊和人工作业 | [首次分诊](alert-auto-http.md)由入站触发。`GET alerts/{alert_id}/analysis` 查看历次结果，`POST alerts/{alert_id}/feedback` 提交反馈。批量反馈和复查见[反馈合同](alert-feedback-reviews.openapi.json) |
| 查归并依据 | `GET incidents/grouping-summary` 查汇总，`GET incidents/{incident_id}/records/members` 查成员。个别成员的完整历史及纠正见上表 |
| 核对诊断 | `GET incidents/{incident_id}` 取已发布结论。`GET incidents/{incident_id}/analysis` 和指定 `/runs/{run_id}` 取[选入与覆盖](incident-analysis-http.md)。`GET incidents/{subject_id}/updates` 回查变化 |
| 诊断与联合研判 | `POST incidents/{incident_id}/diagnose` 明确意图。[联合候选](joint-candidates.openapi.json)经用户选定后用 [joint-runs](joint-runs.openapi.json) 执行，不改变事件归属 |
| 事件升案 | `POST incidents/{incident_id}/investigation-cases`。根据[分配回执](incident-investigation-cases.openapi.json)读取接收案、纳入成员与任务。风险展示用[风险等级](risk-levels.openapi.json) |

## 案件调查与复核

以下表格第一列中的案件操作均在 `cases/{case_id}` 下，创建入口除外。

| 操作 | 何时使用 | 返回后看什么 |
|---|---|---|
| `POST cases` 或 `POST cases/proactive` | 普通案需要已有调查对象。主动案可没有成员告警 | 普通案读分配与任务。主动案读 [preparation](case-preparation.openapi.json) 和 [investigation-plan](investigation-plan.openapi.json)，当前版本经人工确认再 [plan-start](case-plan-start.openapi.json) |
| `GET update-status`、`POST investigations` | 检查新增材料或明确再次调查 | [变化记录](change-updates.openapi.json)、任务和轮次。扩围走 [scope](socai2-case-scope.openapi.json)，选入查到的告警走 `POST select-alert` |
| `GET investigations`、`GET investigations/{run_id}` | 选择轮次，核查执行情况 | 缺全案报告时继续查 [partial-report](case-partial-report.openapi.json)，保留已有发现、失败步骤和证据缺口 |
| `GET results/{result_id}`、`GET attack-chain` | 阅读结论与[攻击链](case-attack-chain.md) | 用 `run_id` 定位执行，用 `result_id` 定位结果。`POST attack-chain/reviews` 保存人工复核 |
| `GET war-room`、`GET tasks` | 跟进问题和人工任务 | [原题与回复](case-war-room-replies.openapi.json)、[办理动作](case-war-room-actions.openapi.json)、[方向复核](case-war-room-reviews.openapi.json)和[委托修订](case-human-tasks.openapi.json) |
| `GET results/{result_id}/adoption-preview` | 对照当前判断、待采用结果及范围 | 人工选择后 `POST results/{result_id}/adopt`。直接填写人工判断走 [assessments](case-human-assessment.openapi.json) |
| `GET/POST results/{result_id}/reports` | 查原版、生成复核版 | 按 [report_id](case-report-editions.openapi.json) 读该版本。生成报告不会替代正式判断 |

## 通用读取和平台能力

- [异步受理](analysis-submission-http.md)后按 [analysis-status](analysis-status.openapi.json) 或[任务详情](analysis-tasks-http.md)跟进。诊断和调查结束后再读结果。排查具体步骤时用[轮次目录](run-directory-http.md)与[步骤记录](run-records-http.md)。
- 告警、事件、案件分别查询 [response-advice](response-advice.md)。无有效来源时结束加载。告警与事件即使没有判断版本也查询一次当前提示，匹配主体并单列非空 `review_hint`，不取旧版建议。
- [运营统计](soc-operations-metrics.md)先查 `GET statistics/catalog`。按[指标公式](backend-handoff-20261230/metrics.csv)核对可用性、贡献记录和未知分母。
- [助手场景](backend-handoff-20261230/assistant-functional-scenarios.md)按[字段索引](backend-handoff-20261230/assistant-query-fields.md)取证。知识检索、记忆和发布见[判断依据](../investigation/knowledge-memory.md)。
- [BDW 首批查询](backend-handoff-20261230/boundary-p0.proposed.openapi.json)供平台评审。拟议接口未计入上述登记数。详细分工见 [BDW 清单](backend-handoff-20261230/boundary.md)。

当前完整字段以上方三份合同为准。模块片段便于定位单项功能。带批次号的早期运行回执、候选合同与历史快照仅用于追溯。
