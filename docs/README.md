# socai2 文档目录

**1.2**　[功能清单](requirements/features-1.2.md) · [设计](design/README.md) · [接口](integration/README.md) · [昇腾部署](operations/ascend-1.2.md) · [21 联调实测](operations/evidence/release-v12-20261231-01/README.md)

[平台后端交接](integration/backend-handoff-20261230/README.md) · [调查服务接入](../FRONTEND_BACKEND_HANDOFF.md) · [实际部署和未完项](../PROGRESS.md)

| 想核对的内容 | 阅读入口 |
|---|---|
| 产品需求和职责范围 | [需求原件与索引](requirements/README.md) · [现行设计](design/README.md) |
| 告警、归并、事件更新、调查触发 | [完整业务流程](design/alert-lifecycle-20261229.md) · [Fusion](../services/fusion/README.md) |
| 主动案、在途更新、攻击链、报告和人工协作 | [调查模块](investigation/README.md) · [办案操作](integration/case-workspace-actions.md) · [攻击链](integration/case-attack-chain.md) |
| 记忆与经验 | [知识使用、案内记忆与人工反馈](investigation/knowledge-memory.md) |
| 模块接口、参数和读取顺序 | [模块接口目录](integration/README.md) · [操作索引](integration/backend-handoff-20261230/routes.csv) · [HTTP 服务边界](design/investigation-http-boundary.md) |
| 运营指标和应用场景 | [指标说明](integration/backend-handoff-20261230/statistics.md) · [助手场景](integration/backend-handoff-20261230/assistant-functional-scenarios.md) · [BDW](integration/backend-handoff-20261230/boundary.md) |
| 三层响应建议 | [设计](design/response-advice.md) · [读取与状态](integration/response-advice.md) |
| 数据库、安装、环境 | [数据库与增量](../deploy/database/CURRENT.md) · [运行配置](../deploy/aisoc21/flow-runtime.md) · [离线安装](operations/offline-deployment-steps.md) · [打包](operations/offline-package-build.md) |
| 开发与验证 | [运行约定](../AGENTS.md) · [变更说明](../openspec/README.md) · [调查任务](../openspec/changes/complete-socai2-investigation-chain/tasks.md) · [测试工具](../tools/testdata/README.md) |

原始需求、冻结的 V1 数据字典和已结束批次的验收回执保留供追溯。复查某个版本时从[历史索引](handoff/history/README.md)进入。联调使用上表中的现行合同。
