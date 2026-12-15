# 07 · 调查任务与原题记忆的本机同案验收

2026-12-13，独立批次 `investigation-v2-task-memory-20261213-01`。范围见[同案验收顺序](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/implementation-plan.md#本轮同案顺序验收)、[场景设计](../../../investigation/v2-scenario-design.md#07-优先使用的两波主线)与[06 应用入口](README.md)。业务原件、标识、配置、身份及模型原答仅存本机受控批次和站点。

**同案验收未通过。** 首轮 C6 读取模型响应超时，尝试本地已结束，模型执行未知。正式记忆仅有未答原题。应用按原案、原任务和指定轮次只读回查为 `not_started`。本批未重发，后续步骤未开始。

## 本批配置及调用计划

- 复用[装配核对](07-runtime.md)的本地镜像、工作树应用、正式站点策略和三个随包配置。现场无历史知识入口，题级启动最终选用 06 提供的 [context.json](context.json)。与装配检查的取材文件对比，仅 `use_history` 改为关闭，观察路径、并发和容量相同。实际网络内复核身份映射、只读数据库访问和完整策略快照通过。
- [逐轮输入输出](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/implementation-plan.md#每轮为什么调用模型)依次核单条分诊、成员关系诊断、整案初判与按需补查、整案报告，再围绕同一原题核对各观察字段。续查增加旧答、原依据、待核增量和缺口。限定在原轮绝对截止、模型次数及令牌预算内，实际取材决定单包或分批。
- [内部应用](../../../../services/api/app/socai2/investigation_task_application.py)由已验证的本机人工角色调用。业务参数仅案、任务和轮次。初始任务取建案分配回执，普通检查取提交回执，周期检查沿用登记记录。由 [read_task](../../../../services/api/app/socai2/analysis_tasks.py) 读取明确绑定的已完成尝试。脚本不向应用提供 C1、选题、操作键、取材请求、网关或工作流。

## 分步回执

| 环节 | 核对结果 |
| --- | --- |
| 首波采集 | 两条高危输入，内外层等级、原件双表示、确定性标识及非来源字段标记检查通过。Kafka 仅投一次，逐条 ACK 与冻结输入匹配。 |
| 分诊和诊断 | 原生关联到同一事件。两条分诊、一次诊断均完成，读回原件与分诊版本逐项配对。三次模型业务输入的来源隔离和标记检查通过。 |
| 人工升案 | 本机映射身份核验通过。调用一次 `CaseService.create_case`，同案分配、初始任务、目标落库及回执读回通过，已登记首题。 |
| 基础调查 | 从分配回执按 `read_task` 定位唯一尝试，经 `read_run`、`read_investigation_catalog`、`read_investigation_memory` 核实同案、同事件、两条成员告警、原 Run、冻结 C1 和唯一未答原题。C3 返回。C4 未触发 Deep 生成。C6 已存请求和错误回执。 |
| 首轮终态 | `task=failed`，`attempt=ended / unknown`，`Run=unknown`，`stop_reason=executor_dispatch_uncertain`，`delivery=partial`，无可采用结果。记忆 #1 按号读回一致。 |
| 题级入口 | 本批采用[当时入口](../../../../services/api/app/socai2/investigation_task_memory.py)的完成条件。目标尝试和 Run 未正常完成，未发起 `run`。真实 [read](../../../../services/api/app/socai2/investigation_task_application.py) 返回 `not_started`，无绑定、取材、题级认领或候选。 |
| 后续 | 未提交首答，未投增量，未发续查，未复核，未生成阶段草稿。历史知识未查询。单包、分批、同题综合、插件、续查、四版记忆与三份草稿的本批效果均未验。 |

## 首轮中断及限制

1. 已保存 5 个模型步骤，其中分诊 2、事件诊断 1、整案 C3 和 C6 各 1。四份原答及五份业务输入的严格标记检查通过，来源和租户隔离检查通过。C6 未获得可用原答，不能据此评价其正文质量。
2. C6 错误回执为 `ReadTimeout`，步骤为 `call_timeout / unknown`。本机核对错误发生时接近单次模型时限，原 Run 尚未到绝对截止时间。没有可确认的 HTTP 状态，`request_dispatched` 为空，无法确认模型侧是否执行。请求存档、错误回执和校验摘要均匹配，原答为空，用量及费用未知。模型请求的保存数不能作为服务端执行数。
3. [异常分类](../../../../services/api/app/socai2/analysis_dispatch_types.py)将读取超时归为未知。[模型步骤保存](../../../../services/api/app/socai2/baseline_reasoning.py)记录传输异常，`payload.validation_error=model_transport_error` 表示传输结果。[整案交付](../../../../services/api/app/socai2/baseline_delivery.py)保留部分报告及本地结束状态。尝试不可重试。未发现本批题级程序已执行后失败的迹象。后续执行器若调整调用顺序，应单列新版本验收。
4. 08 的受控输入 `audit/case.json` 只含 `case_id`、`final_run_id`，后者定位本批中断轮次。未更新 4177、常驻服务或其他站点。一次性应用容器已移除，无新增网络。

## 本机复核

在仓库根运行 verify_07.py（本机留存 `verify_07.py`）。仅读本批私密快照，复核 Kafka 回执、诊断配对、任务绑定、C3 和 C6 工件、未答原题与 08 输入。通过表示中断状态可复核。无数据库写入、模型调用或新消息。

```sh
.local/conda-envs/socai2/bin/python -B docs/operations/evidence/investigation-v2-task-memory-20261213-01/verify_07.py
```
