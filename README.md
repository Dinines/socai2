# socai2 · 安全调查服务

**1.2**　[功能范围](docs/requirements/features-1.2.md) · [昇腾旧站清理与重装](docs/operations/ascend-1.2.md#clean-install) · [参数预设](docs/operations/ascend-1.2.md#presets) · [测试流程](docs/operations/ascend-1.2.md#checks) · [昇腾新装模板](deploy/offline/standalone/site-ascend.example.json) · [21 联调配置](deploy/aisoc21/release-1.2.md) · [21 验收记录](docs/operations/evidence/release-v12-20261231-01/README.md)

socai2 负责告警入站后的归并、分诊、事件诊断和案件调查。平台负责页面、身份与租户上下文，以及业务接口转发。分析由后台任务执行，读取页面不会发起新调查。

[设计与流程](docs/design/README.md) · [接口与调用顺序](docs/integration/README.md) · [当前进展](PROGRESS.md) · [运行与部署](deploy/README.md)

## 平台后端后续工作

| 文档 | 内容 |
|---|---|
| [SOC 运营指标](docs/integration/backend-handoff-20261230/statistics.md) | [81 项指标及计算方式](docs/integration/backend-handoff-20261230/metrics.csv)。首页先接入 8 项，卡片、趋势和明细统一使用现有统计接口。[接口示例](docs/integration/backend-handoff-20261230/examples/statistics-alerts.json) |
| [BDW 边界管理](docs/integration/backend-handoff-20261230/boundary.md) | 按功能需求新增 5 个查询接口，覆盖安装包、设备和关联告警。另开发 1 个后台任务接入告警并保存平台告警映射。[接口草案](docs/integration/backend-handoff-20261230/boundary-p0.proposed.openapi.json) · [请求与返回示例](docs/integration/backend-handoff-20261230/examples/boundary.proposed.json) |
| [安全助手](docs/integration/backend-handoff-20261230/assistant-functional-scenarios.md) | 沿用平台 10 个快捷入口，围绕告警研判、事件补证和案件复盘完善 [20 个办案场景](docs/integration/backend-handoff-20261230/assistant-scenarios.csv)，先核对 9 个高频场景。[查询字段](docs/integration/backend-handoff-20261230/assistant-query-fields.md) · [会话示例](docs/integration/backend-handoff-20261230/examples/conversation.json) |

[交接清单与验收标准](docs/integration/backend-handoff-20261230/README.md) · [接口索引与可用状态](docs/integration/backend-handoff-20261230/routes.csv)

## 接口从哪里查

| 调用方 | 使用的合同 | 核对范围 |
|---|---|---|
| Web、平台业务调用方 | [平台调查 OpenAPI](docs/integration/spirithub-socai2.openapi.json) | 平台前缀 `/api/v1/socai2` 下 147 个操作，含 3 个 501 预留 |
| 平台后端接调查服务 | [调查服务 OpenAPI](docs/design/socai2-independent-api-v2.openapi.json) | 148 个操作，含 2 个 501 预留。与平台有 142 个相同的方法和路径，字段仍按调用侧核对 |
| 安全助手、知识管理 | [通用会话与调查经验 OpenAPI](docs/integration/spirithub-assistant.openapi.json) | 平台另有 30 个助手操作和 4 个调查经验操作 |
| 数据与部署维护 | [现行字段字典](docs/design/socai2-data-contract-current.json) · [迁移说明](deploy/database/CURRENT.md) | 调查迁移到 161。数据库记录、页面返回和模型输入分别定义 |

以上范围按 2026-12-31 的代码和 21 实际服务结构核对。操作数包含同一路径的不同方法。接口登记、功能可用、页面使用及现场验收分别判断。

## 按业务找资料

| 用户要做什么 | 阅读入口 |
|---|---|
| 从一条告警找到所属事件、补证并判断是否升案 | [主流程](docs/design/alert-lifecycle-20261229.md) · [告警、事件、案件交接](FRONTEND_BACKEND_HANDOFF.md) |
| 新建主动案，跟进在办调查，复核判断与报告 | [调查模块](docs/investigation/README.md) · [案件操作](docs/integration/case-workspace-actions.md) · [攻击链](docs/integration/case-attack-chain.md) |
| 回查历史经验、记忆与建议 | [知识和记忆](docs/investigation/knowledge-memory.md) · [响应建议](docs/integration/response-advice.md) |

## 开发与验证

- [需求原件与范围](docs/requirements/README.md) · [文档目录](docs/README.md) · [项目约定](AGENTS.md) · [OpenSpec](openspec/README.md)
- [独立 HTTP 应用](services/api/investigation_http/README.md) · [Fusion 归并与接入](services/fusion/README.md) · [21 运行配置](deploy/aisoc21/flow-runtime.md) · [离线安装](docs/operations/offline-deployment-steps.md)
- [测试数据工具](tools/testdata/README.md) · [流程验收](tools/testdata/ACCEPTANCE.md) · [历史回执](docs/handoff/history/README.md)

响应执行及独立处置报告由响应模块负责。BDW 管理路径仍供评审。示例、历史验收和接口草案不能作为当前已上线清单。
