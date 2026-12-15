# 第一步　读出一轮调查的问题和材料

本步只实现[计划第 1 步](implementation-plan.md)中的读取端，作为新版分析的第一个输入。先用现有已冻结的调查验证，不重新实现上游，不增加建案、模型、写入、服务配置或外部 HTTP 路由。无需新的权限、租户或存储机制。

1. 已有人工升级按原流程取得调查号和该案实际运行号。业务入口 `CaseService.read_investigation_catalog(tenant_id, case_id, run_id) → InvestigationCatalog` 在只读事务中调用 `BaselineStore.read_context_record(case_id, run_id)`。复用现有归属、唯一性、摘要与快照格式校验。找不到、尚未冻结或损坏时沿原错误返回，不选最近一轮。
2. 内部适配器 `build_catalog(run_id, context_artifact_id, context)` 只读已冻结结构。返回 `case_id / run_id / context_artifact_id / captured_at / scope / questions / alerts / incidents / omissions`。目录可供后续取材与查阅，禁止整包发给模型。
3. 问题只用冻结键、原文、当时范围、证据要求和路径，程序覆盖项单列角色。历史题不从现有五主题模板补写。题键冲突报错。告警只列在案材料身份、版本、完整性、可用性、原路径和限制，原文沿 `read_frozen_material` 查。事件分开列原范围、案内成员和可归属的诊断单元，沿 `bindings` 与 `citation_roles` 复核。保留缺项和局部范围，不将原事件其他成员自动加入调查。
4. 以独立合成快照直接验证指定轮次读回、重复读取不变、在案与事件范围不同、部分诊断、缺原件、缺角色、错案及无效快照、题键不唯一。对照保存的输入与返回结构，不生成调查任务。优先通过隔离 PostgreSQL 的已保存快照读回，另以定向单测核对异常，分别记录证据。首步不证明接收新告警或模型分析通过。

后续[题级存取](question-storage.md)将问题保存为能独立更新的长期记录。不同轮次同名问题需明确接续依据。目录只代表当时输入，不代表调查的最新答案或已核实范围。
## 首步本机验收

[服务入口](../../../../services/api/app/socai2/case_service.py#L209)和[目录结构与实现](../../../../services/api/app/socai2/investigation_catalog.py)已接入内部只读用例。`CatalogQuestion` 保留题键、原文、路径、范围、证据要求和业务或程序角色。`CatalogAlert` 保留原件 ID、版、状态、原路径、可用性和限制。`CatalogIncident` 分列原成员和在案成员，`CatalogUnit` 区分诊断原范围、适用成员和实际核查成员。目录不含原始告警正文或整份模型输出。

- [直接测试](../../../../services/api/tests/test_socai2_investigation_catalog.py)17 项通过，使用合成输入与数据库会话替身。两事件共享同一在案成员且原件缺失时，该成员在目录只出现一次，未将案外成员带入。加上原题定位和事件覆盖的相关测试共 35 项通过。已复核 C1 生成、角色、原版定位和只读调用，未发现本步阻断。
- [隔离 PostgreSQL 16](../../../../docs/operations/evidence/investigation-catalog-20261212-01/postgres.md)13 项检查通过。使用原生表和合成冻结工件，材料版和案件范围更新后，按原轮次仍可读到原目录和原件。
- 未新增真实业务 Run，未调用模型或接入对外页面，未验证持续入流。上游建案与自动调度不在本步验收范围内。

在仓库根目录可复验以下测试。

```bash
PYTHONPATH=services/api:. .local/conda-envs/socai2/bin/python -B -m pytest -q --tb=no -p no:cacheprovider services/api/tests/test_socai2_investigation_catalog.py services/api/tests/test_socai2_case_question_continuation.py services/api/tests/test_socai2_case_material_coverage.py
```
