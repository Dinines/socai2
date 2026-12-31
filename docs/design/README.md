# 模块设计与数据合同

**1.2 设计基线**　[业务范围](../requirements/features-1.2.md) · [状态与版本读取](../integration/README.md) · [昇腾容量与应用预算](../operations/ascend-1.2.md)。策略变更仅影响新版决策，旧报告、旧签收及原始模型输出按原轮保留。

先看[告警到案件的处理流程](alert-lifecycle-20261229.md)和[接口目录](../integration/README.md)。业务对象、运行状态和正式判断分开保存。表中左侧说明设计，右侧说明可以调用什么。

| 模块 | 设计和职责 | 当前接口与证据 |
|---|---|---|
| 告警入站、Fusion、成员纠正 | [接入与归并](../../services/fusion/README.md) | [告警、归属与风险](../integration/README.md#告警与事件) |
| 事件首诊、变更、联合研判与升案 | [处理顺序及更新规则](alert-lifecycle-20261229.md) | [当轮诊断覆盖](../integration/incident-analysis-http.md) · [联合研判](../integration/joint-runs.openapi.json) |
| 普通案与零成员主动案 | [调查入口与执行规则](../investigation/README.md) | [计划](../integration/investigation-plan.openapi.json) · [确认启动](../integration/case-plan-start.openapi.json) · [范围](../integration/socai2-case-scope.openapi.json) |
| 攻击链与证据 | [链路生成、人工复核及读回](../integration/case-attack-chain.md) | [链路与复核合同](../integration/case-attack-chain.openapi.json) |
| 人工协作、当前判断与报告 | [工作区办理顺序](../integration/case-workspace-actions.md) | [人工判断](../integration/case-human-assessment.openapi.json) · [报告版本](../integration/case-report-editions.openapi.json) |
| 知识、历史与记忆 | [检索、原题记忆、引用和采纳](../investigation/knowledge-memory.md) | [经验操作](../integration/experience-review.openapi.json) · [平台经验与会话](../integration/spirithub-assistant.openapi.json) |
| 运营与助手 | [81 项指标](../integration/backend-handoff-20261230/statistics.md) · [20 个助手场景](../integration/backend-handoff-20261230/assistant-functional-scenarios.md) | [统计](../integration/soc-operations-metrics.openapi.json) · [场景与查询](../integration/backend-handoff-20261230/assistant-scenarios.csv) |
| BDW | [探针与采集职责](../../BDW/README.md) · [表和身份映射](../../BDW/docs/socai-handoff.md) | [管理分工与拟议查询](../integration/backend-handoff-20261230/boundary.md)，当前未注册 |
| 响应建议 | [三层建议设计](response-advice.md) | [状态和空态](../integration/response-advice.md)，本期只交付建议 |

## 合同基线

- [调查服务 OpenAPI](socai2-independent-api-v2.openapi.json)由 `investigation_http.main:app` 导出。[平台调查 OpenAPI](../integration/spirithub-socai2.openapi.json)按平台公开路径整理。平台与原生服务的差异查[接口说明](../integration/README.md)。
- [当前数据库字段](socai2-data-contract-current.json)只描述 PostgreSQL 结构。[按业务查看表和视图](../investigation/investigation-table-scope.md)。迁移、配置和旧库升级看[数据库说明](../../deploy/database/CURRENT.md)。[V1 原始字典](socai2-field-dictionary-20261103.md)保留最初设计。
- [调查变更设计](../../openspec/changes/complete-socai2-investigation-chain/design.md)和[阶段任务](../../openspec/changes/complete-socai2-investigation-chain/tasks.md)记录讨论、实现与验收过程。[历史资料](../handoff/history/README.md)按当批范围解释。
