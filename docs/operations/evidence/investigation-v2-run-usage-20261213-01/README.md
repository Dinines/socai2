# 06 同轮题级调用的用量读回

2026-12-13 · [计量合同](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/task-memory.md#轮次用量读回) · [07 原批回执](../investigation-v2-inrun-20261213-01/07-run.md#L40)

## 本步改动

[详情](../../../../services/api/app/socai2/case_reader.py#L157)和[调查历史卡片](../../../../services/api/app/socai2/case_investigations.py#L33)共用只读汇总。仅对当前案的基础调查，按案和 Run 读取 C6 已使用的 [task_charges](../../../../services/api/app/socai2/investigation_task_run.py#L187)。每项已认领的同轮主分析调用按分析号和步骤号合计一次。原基础模型计数不取自截断列表。无绑定、未认领、任务完成后的独立分析和插件均不另加。步骤、工具、交付原件、题答和预算均未改写。

| 受影响入口 | 用量读回 |
| --- | --- |
| `CaseService.read_run(tenant_id, case_id, run_id)` · `GET /api/v1/socai2/cases/{case_id}/runs/{run_id}` | `usage`，含未计价次数及币种与计价版本分组 |
| `CaseInvestigationService.read(tenant_id, case_id, limit=..., cursor=...)` · `GET /api/v1/socai2/cases/{case_id}/investigations` | 按原轮次匹配 `items[].run_id` 后读取 `usage` |
| `CaseInvestigationService.lookup(tenant_id, case_id, run_id)` · `GET /api/v1/socai2/cases/{case_id}/investigations/{run_id}` | `item.usage` |

[历史卡片四字段](../../../../services/api/investigation_http/case_investigation_contracts.py#L11)仅同步说明。详情的 `tool_calls` 排除计划和跳过项，历史的 `tool_record_count` 仍含全部已存工具记录。

## 直接检查

- 实施前检查原合同及历史卡片增量，两次 OpenSpec 严格校验均通过。改动文件 Ruff、Git 空白检查通过。
- [新增 5 项](../../../../services/api/tests/test_socai2_investigation_task_usage.py)与关联执行器、应用和执行摘要检查共 **22 项通过**。复用首轮、普通续轮和分批执行替身的已存决定，三处读取与整案计量一致。混合主体列表、旧无绑定轮、独立事后分析、未知小计、未计价、两种工具数和卡片字段验证通过。读取端未装配题级生成。
- 另查 [HTTP 合同基线](../../../../services/api/tests/test_socai2_http_boundary.py#L608)未通过。对比失败处的路径结构，差异在案件列表 GET 参数、任务创建 POST 和更新 PUT 的说明。三个用量读口均未出现在路径差异内。该项未计入上述通过数，未修改这些接口或基线。

在 `services/api` 下运行的定向测试如下。

```bash
../../.local/conda-envs/socai2/bin/python -B -m pytest -q -p no:cacheprovider --tb=short \
  tests/test_socai2_investigation_task_{usage,execution,application}.py \
  tests/test_socai2_execution_summary.py
```

## 07 按原轮只读核对

用更新后的读取源码和原有本机只读会话，按原批各自的案、Run 调用上表三处。列表按原游标查找，指定轮次卡片核同一 Run。逐轮比较 `model_calls`、`known_total_tokens`、`unknown_token_calls`、`total_tokens`。用量完整时将次数和总量直接与已存整案 `execution` 对齐，交付数已含题级调用。缺报时总量为空、已知小计保留。核步骤列表仍为原真实步骤，工具数各按原口径。

本步只有进程内替身验证，未连接业务库、调用模型或重发消息。原批实库复核另由 07 记录，原交付状态不因本次读取修正而改变。
