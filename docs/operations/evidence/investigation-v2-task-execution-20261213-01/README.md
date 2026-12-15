# 06 调查任务在同轮 C6 前核查原题

2026-12-13 · [同轮调用合同](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/task-memory.md#同轮调用合同) · [前版显式入口](../investigation-v2-task-memory-20261213-01/README.md)

## 本步结果

[Case 执行器](../../../../services/api/app/socai2/analysis_case_executor.py)在准备时核本次提交人。首轮 `case_create / initial` 以及用户 `user / check、rerun` 由[基础执行器](../../../../services/api/app/socai2/baseline_executor.py)在补查和图构建收尾、`C4.routing` 事务提交后调用一次题级服务，再进入 `finalize`。运行中资格限本次执行器持有的尝试、Claim 和身份。普通预览、显式命令仍要求已完成任务。周期任务不借用用户身份。

[原轮额度](../../../../services/api/app/socai2/investigation_task_budget.py)核 C1、策略、原截止时间、已用步骤和冻结的 C6 留量。分批额外保留后续综合。题级工件独立提交，[按任务读回](../../../../services/api/app/socai2/investigation_task_run.py)的本轮调用按分析号与步骤号计量。[C6 计量和发送前](../../../../services/api/app/socai2/baseline_reasoning.py)与[整案用量汇总](../../../../services/api/app/socai2/baseline_delivery.py)复用这一口径。保留原模型步骤及其来源，候选不进入整案结论或正式答复。

## 直接验证

实施前、完成后 `openspec validate complete-socai2-investigation-chain --strict --no-interactive` 通过。改动 Python 文件的 Ruff 检查、执行器独立导入和已跟踪改动的空白检查通过。API 定向测试 **217 项通过**，含[本步新增 7 项](../../../../services/api/tests/test_socai2_investigation_task_execution.py)。

| 核对项 | 直接结果 |
| --- | --- |
| 首轮与用户普通续轮 | 通过执行器工厂、真实 `prepare / execute`、题级服务及 LangGraph 编排。在进入 C6 时已能按任务和 Run 读取候选或阻断。原轮完成后再次读取一致，显式命令不重复发送。 |
| 复核与草稿 | 首题候选未改正式答复。人工确认后新增入案，普通检查未传接续参数，按同题取回旧答作历史判断，核新材料并产生新候选。第二次显式确认后可读旧版、新版及对应阶段草稿。 |
| 额度 | 单包保留 C6 调用、token 和时间。只余 C6 额度时零发送。两包加综合需要三次题级额度，仅余两次时整项不发，余量够时按计划发送。按实际题级用量检查 C6 剩余额度及整案汇总，没有重复计入前序步骤。 |
| 基础路径 | 无目标无适用题保留原因，周期任务不发题级请求。未选取材配置时工厂仍使用基础服务。 |

测试以本地 Python 在 `services/api` 运行，命令选择如下。测试日志不进入本记录。

```bash
../../.local/conda-envs/socai2/bin/python -B -m pytest -q -p no:cacheprovider --tb=short \
  tests/test_socai2_investigation_{task_execution,answer_gateway,answer_service,batch_service,memory_run,task_memory,context,context_packets,confirm,stage_report,batch_projection,continuations,task_application}.py \
  tests/test_socai2_{local_dependency,case_final_retry,investigation_opening}.py \
  tests/test_socai2_execution_contract.py::test_complete_factory_and_configured_budget_remain_valid
```

另在较宽的执行合同检查中发现[事件诊断用例](../../../../services/api/tests/test_socai2_execution_contract.py#L144)失败，单独复核可重现。替身缺少 [ai_delivery_store 所读的 `run.kind`](../../../../services/api/app/socai2/ai_delivery_store.py#L121)，未改该路径，该项不在上述通过数中。

## 07 装配与读回

- dispatcher 使用[共享装配](../../../../services/api/app/socai2/investigation_task_application.py)，配置 `SOCAI2_INVESTIGATION_MEMORY_PROFILE` 指向容器内已选取材配置文件的绝对路径。沿用 `SOCAI2_INVESTIGATION_POLICY` 和它所引用的配置、分词器、租户网关及原任务会话工厂。原轮策略快照须完整匹配。
- 运行环境需加载本次 API 源码和 `agents.app.investigation_v2.memory_graph`。可使用 API 导入根 `services/api` 和适配器导入根 `services`，核[可选依赖声明](../../../../services/api/requirements-investigation-task-memory.txt)。未选取材配置不构成题级验收通过。
- 独立新批仅发起原业务任务。以建案回执或普通检查回执定位任务，从该任务绑定的尝试取 Run。按受信身份构造 `InvestigationTaskMemory(tenant_id=..., actor=...)`，调用 `await app.read(case_id, task_id, run_id)`。不再调用 `app.run` 补段。人工复核与按版草稿仍走原显式入口。

本记录仅覆盖进程内验证。存储、模型网关、补查外部操作和整案生成使用替身，验到 C6 准入与用量计算。未连接真实数据库、模型或 Kafka，未部署，未重复派发旧批。真实 dispatcher 装配、同案执行与模型内容由 07 独立核实。
