# 自动跟随补验 · 事件诊断在本机终结后新增告警入案

2026-12-12 · [本步合同](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/incident-inflow.md) · [上轮人工和服务跟随](../investigation-inflow-20261212-01/README.md) · 验证脚本（本机留存 `automatic.py`）

**隔离 PostgreSQL 16 的 18 项检查通过。** 对同一新增告警直接调用 [follow_current](../../../../services/api/app/socai2/case_update_scanner.py) 的 `automatic=True` 路径。事件诊断尚无终结回执时未分配。输入被拦截、任务失败且本地尝试终结后，正式预筛与[加锁复核](../../../../services/api/app/socai2/case_relations.py)均通过。本次仅新增实际应加入的一条，已排除成员没有回归。

新增使全案题转为待核，原答仍可按旧序号读取。仅涉及原告警的限定题未变。新增批次保留服务身份、跟随操作、事件、案范围版与材料版。重复扫描没有再入案，跟随没有增加执行或任务。

复用既有合成案件和冻结问题（本机留存 `../investigation-inflow-20261212-01/fixture.py`）及[事件执行测试](../../../../services/api/tests/test_socai2_case_follow_eligibility_pg.py)中的 `run_incident`。任务、尝试、事件执行器和交付回执走项目实际流程，模型网关使用 `InputGuard` 替身。**本次验证的是无可用诊断结论时仍能登记待核材料。** 没有派发真实模型请求，没有断言诊断成功。未验证周期调度、真实生产流量及自动解除待核。

## 复核和复跑

在仓库根目录执行。首条 Python 命令只读存档（本机留存 `review.py`），另核入案差集、任务终态、事件回执、活动、记忆摘要和历史原答。最后一条命令另起隔离库（本机留存 `run.sh`），沿用上批原生表和本机策略配置，使用[案件执行合同](../../../../deploy/local-investigation/investigation-policy-case-v1.toml)和[事件选择配置](../../../../deploy/local-investigation/analysis-aic-executors.example.json)。原档只留本机。

```bash
E=docs/operations/evidence/investigation-inflow-auto-20261212-01
L=.local/validation/investigation-inflow-auto-20261212-01
.local/conda-envs/socai2/bin/python -B "$E/review.py" "$L/run.XU5XXimB"
bash "$E/run.sh"
```

首轮 `run.RycYh0Hg` 的验证脚本错误地要求没有 `model_response` 工件，在终结后、再次跟随前停止。[原执行器](../../../../services/api/app/socai2/incident_diagnosis_executor.py)也用该工件记录调用失败。保留首轮原档，改为检查未派发标记、原答为空、拦截原因和无可用结论，另起上述新轮通过。两轮临时容器和网络均已清理并复查。
