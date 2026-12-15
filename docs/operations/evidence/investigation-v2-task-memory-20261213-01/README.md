# 06 调查任务接续原题

2026-12-13。本步对应[任务应用合同](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/task-memory.md)。范围为内部显式核查。原批结果保持原状，本步没有向 Kafka 投递、连接业务库或调用真实模型。

## 07 调用入口

同案验收按 [07 的独立装配核对](07-runtime.md)复用既有 agents 镜像、当前源码、站点原策略及其引用的原包配置。单独选用宿主版策略或工作树默认随包配置会导致完整快照不符。运行环境的 `PYTHONPATH` 依次包含仓库的 `services/api`、`services` 两个绝对目录，以便同时加载 `app.socai2` 和 `agents.app.investigation_v2`。

| 配置 | 要求 |
| --- | --- |
| 调查库和租户模型 | 沿用受信应用的调查库连接配置、模型协议与 schema 配置。写会话由 `get_case_write_sessions()` 创建，模型通过 `TenantChatGateway` 解析。 |
| `SOCAI2_INVESTIGATION_POLICY` | 指向本轮 dispatcher 实际选用的完整策略文件绝对路径。运行环境必须可以访问原策略中的分词器。单独改地址也会改变摘要。 |
| `SOCAI2_INVESTIGATION_MEMORY_PROFILE` | 指向取材配置绝对路径。07 装配核对使用的本机配置启用了历史查询。本步依合同提供[关闭历史查询的配置](context.json)，沿用[本机配置](../../../../deploy/local-investigation/investigation-memory-context.json)的观察路径、容量和并发。无历史入口时挂载此文件，核对 `history_status=not_queried`。 |

在已有受信业务上下文中构造[处理器](../../../../services/api/app/socai2/investigation_task_application.py)。首轮从建案分配回执的 `initial_task.task_id` 取任务号，后续从普通检查提交回执取任务号。按任务详情中已完成尝试的 `run_id` 指定轮次。

```python
from app.socai2.investigation_task_application import InvestigationTaskMemory

handler = InvestigationTaskMemory(tenant_id=tenant_id, actor=actor)
receipt = await handler.run(case_id, task_id, run_id)
saved = await handler.read(case_id, task_id, run_id)
```

返回的 `decision.binding` 记录原任务、尝试、轮次、C1、策略工件、题版及待核序号。`decision.baseline` 区分基础步骤实报量与已核预留上界。`state`、`reason`、`issues`、`gaps` 表达执行与阻断，`context` 返回取材定位和覆盖，`analysis`、`calls`、`questions` 返回分析定位、逐次计量和逐题结果。首轮和续轮共用上述调用。

候选交给 `CaseService.read_investigation_candidate` 时使用 `candidate_source` 和对应 `questions[].question_id`。正式确认仍走 `write_investigation_memory`，新增成员须带明确的逐项复核，换版继续走原替换合同。阶段草稿由 `prepare_investigation_stage_report` 单独生成。查询、候选和草稿均不会自动采用或发布。

## 数据库路径核对

- [解析](../../../../services/api/app/socai2/investigation_task_memory.py)按租户、案、任务和指定轮次关联 `analysis_tasks`、`analysis_attempts`、`runs`、`artifacts`。对照 [bind_run](../../../../services/api/app/socai2/analysis_task_store.py) 及 [read_context_record](../../../../services/api/app/socai2/baseline_store.py)，尝试输入号对应清单，C1 和策略是清单中的两个独立引用。
- [额度](../../../../services/api/app/socai2/investigation_task_budget.py)核对原 `runs.limits`、完整生效策略及 C1 中与 `case_execution` 对应的 `query_window` 和 `log_query`。原 `run_steps` 的模型步骤以 `input_artifact_id` 关联原轮请求，经 [accounted_steps](../../../../services/api/app/socai2/baseline_failure.py) 和 [budget_reason](../../../../services/api/app/socai2/baseline_analysis.py) 核算。基础执行完毕不重置期限和额度。
- 决定与停止原因由 `activities`、`activity_targets` 操作回执定位。题级工件属于案，工件表的 `run_id` 为空。同轮已有独立认领按请求或批次计划正文中的 `run_id` 查找。[读回](../../../../services/api/app/socai2/investigation_task_run.py)沿用取材回执及单包或分批工件，旧轮不重新选题。

## 直接验证

- OpenSpec 严格校验及涉及文件的 Ruff 检查通过。单独启动本机 `.local/conda-envs/socai2/bin/python` 进程，在禁止联网的条件下使用配置文件构造正式处理器，核对原策略文件摘要、调查库会话工厂、取材配置和 LangGraph 适配均通过。此项只验证启动装配。完整策略及网络核对见 07 回执。
- 定向 pytest 共 **178 项通过**，含新增应用验证 8 项。覆盖应用、任务选题、取材及分包、自动续查、统一分析、单包网关和服务、批次投影和服务、候选确认、阶段稿。存储替身使用 PostgreSQL 方言编译查询，未向真实库执行。
- [应用测试](../../../../services/api/tests/test_socai2_investigation_task_application.py)使用内存存储和租户模型网关替身，实际经过服务、LangGraph、原轮核算、工件序列化和历史读取。首轮候选经显式确认后，加入新成员并冻结普通续查清单。续轮沿用同一案内题，旧答标为历史判断，当前依据重新核查。确认后原版和新版记忆均可定位，阶段草稿按对应版本读回。
- 多包测试核对全部局部调用及同题综合、原轮截止时间、次数不足时零派发。单包测试核对已验证预留上界、认领前停止回执，以及执行未知时原任务重读和换取材号均不重发。
- 真实同案、生产容量下实际分包、真实 PostgreSQL 落库、模型质量和周期自动执行均未由本步验证。07 另行记录授权批次结果。
