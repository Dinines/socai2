# 06 在办调查的周期续核

2026-12-13 · [接线合同与验收范围](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/task-memory.md#持续跟随的后续接线)

## 已验证的业务行为

本机定向替身验证通过。在办案首答经用户确认、新成员入案使旧答暂停后，周期扫描登记的任务在同一轮查原题。C6 开始时和任务结束后，按案、任务、Run 读到相同的服务来源、题级候选及计量。用户逐项确认后，War Room 才显示新正式答复，仍可按版查回旧答和暂停状态。

| 环节 | 实现及核对 |
| --- | --- |
| 来源 | [扫描登记](../../../../services/api/app/socai2/case_update_scanner.py#L94)与[任务写入](../../../../services/api/app/socai2/analysis_task_store.py#L73)共用事务。只有本次插入新任务才以任务号派生操作键，记录 `case_periodic_registered`。通用提交同键命中不会补标。无变化时未新建任务。 |
| 绑定 | [执行器](../../../../services/api/app/socai2/analysis_case_executor.py#L144)在准备阶段查登记，在 `C4.routing` 提交后、C6 前再次[核对来源及在途绑定](../../../../services/api/app/socai2/investigation_task_memory.py#L86)。原任务操作键被调换时未发起核题。无标记的同名任务仍走基础调查。 |
| 选题和额度 | 只选本轮 C1 的待核清单，沿用原题、题版和入案或换版约束。旧答按历史判断取用。无受影响题、仅够 C6 时均无题级取材或发送，原因可读，基础调查继续。正常单包与两包加综合均走原轮[额度与 C6 预留](../../../../services/api/app/socai2/investigation_task_budget.py#L335)。 |
| 保存和读取 | [服务来源](../../../../services/api/app/socai2/investigation_periodic.py)绑定扫描登记、尝试和 Run。服务工件的用户列为空，旧用户工件保留原指纹格式。取材和分析只在本次在途决定内使用服务身份。缺登记、服务工件混入用户创建者时，候选读回被拒绝。模型请求未带服务来源或任务号。 |
| 人工复核 | [按号读取](../../../../services/api/app/socai2/case_service.py#L266)使用 `read_investigation_task_memory(tenant_id, case_id, task_id, run_id)`。用返回的 `candidate_source` 和题号调用 `read_investigation_candidate`，由用户经 `write_investigation_memory` 显式提交 `ConfirmCandidate`。服务不能代用户确认，已有服务决定不能换人重发。换版仍须按原入口逐项核替代字段。 |
| 同轮计量 | [计量读回用例](../../../../services/api/tests/test_socai2_investigation_task_usage.py#L187)核对执行计量、Run 详情、历史列表与单卡。周期题级步骤按原分析号和步骤号计入一次。 |

## 验证记录

[执行器定向用例](../../../../services/api/tests/test_socai2_investigation_task_execution.py#L421)从实际 `check_updates`、任务登记和执行器进入。到期状态、材料加载、数据库、尝试绑定、整案阶段外部执行与模型网关使用本机替身。题级使用原取材工作流、分析、序列化、读回与人工确认代码。周期主例覆盖新增入案。换版验证沿用既有待核及替代字段用例，未另跑换版的完整周期实例。

在 `services/api/` 执行以下定向检查，**240 项通过**。本步受影响的 Python 文件通过 Ruff 检查，执行器、扫描器和服务独立导入通过。实施前后 `openspec validate complete-socai2-investigation-chain --strict --no-interactive` 均通过。

```sh
../../.local/conda-envs/socai2/bin/python -B -m pytest -q -p no:cacheprovider --tb=short \
  tests/test_socai2_investigation_{task_execution,task_usage,task_application,task_memory,context,context_packets,answer_gateway,answer_service,batch_service,batch_projection,memory_run,candidate_sources,confirm,continuations,replacement,war_room,opening}.py \
  tests/test_socai2_execution_contract.py::test_complete_factory_and_configured_budget_remain_valid
```

本步未连接现场服务，未操作真实数据库、Kafka 或模型，未部署。自然周期触发、现场事务落库、实际装配和模型质量仍需独立实证。未修改对外告警合同或页面。
