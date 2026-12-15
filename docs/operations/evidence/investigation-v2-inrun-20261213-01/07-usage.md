# 07 · D25 同案两轮用量只读回查

2026-12-13 · [修正前差异](07-run.md#L40) · [读取合同](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/task-memory.md#轮次用量读回) · [06 修正与直接检查](../investigation-v2-run-usage-20261213-01/README.md)

## 结果

同一案两次原任务，分别按建案和普通检查的任务回执，取原任务唯一已结束尝试绑定的 Run。对照原 `execution`、题级回执和步骤，三个读取入口均通过。

| 轮次 | 修正前详情 | 原整案交付 | 修正后详情 | 历史列表对应项 | 指定轮次卡片 | 实报用量 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 首轮 | 2 | 3 | 3 | 3 | 3 | 三处与原轮一致 |
| 续轮 | 2 | 3 | 3 | 3 | 3 | 三处与原轮一致 |

- 每轮包括 C3、题级主分析、C6 各一次。对照 `model_calls`、`known_total_tokens`、`unknown_token_calls` 和 `total_tokens`，两轮均实报齐备。列表和指定卡片逐项相等。卡片没有额外费用字段。
- 原步骤标识、序号顺序、类型、阶段和状态保持一致，没有增加题级步骤。每轮详情 `tool_calls` 为 4，排除计划及跳过项。卡片 `tool_record_count` 为 8，包含所有已存工具记录。
- 两轮详情各增加 1 次未计价调用，按币种和价格版本汇总的已计费用未变。本案无插件刷新认领或结果。没有用本批验证缺报、插件实际执行或其他分支。
- 题级原调用、整案交付工件摘要、旧回执及其原核验脚本（本机留存 `verify_07.py`）复核通过。保留原差异和两轮整案交付 `partial`。没有发模型请求、投递消息、改派或写业务库。

## 读取来源与交接

新进程加载 `codex/investigation-v2` 本机工作树。分别调用 [CaseService.read_run](../../../../services/api/app/socai2/case_service.py#L213)、[CaseInvestigationService.read 与 lookup](../../../../services/api/app/socai2/case_investigations.py#L130)，并按原案、任务和轮次读回题级回执。使用本机只读连接配置，核实默认事务和实际事务为只读。核验前后模块 SHA-256 前缀一致。

| 读取模块 | SHA-256 前缀 |
| --- | --- |
| `case_service.py` | `57936ccd1365` |
| `case_reader.py` | `184f2d5d61f3` |
| `case_investigations.py` | `dd004fb09cdb` |
| `investigation_task_run.py` | `e68b86805cfc` |

本次校验脚本及新回执单列于本批私密目录的 `d25/`，文件权限 0600，目录权限 0700。原件不变。05 若接入本机调查 HTTP，从下列文件取得原轮指针，按各自的 Run 精确查找。

- `.local/validation/investigation-v2-inrun-20261213-01/first-locator.json`
- `.local/validation/investigation-v2-inrun-20261213-01/second-locator.json`

本次验证止于直接服务读取。核对时 05 的原生 HTTP 容器健康，源码只读挂载，但启动早于两个读取模块的修改，未启用自动重载。若需在运 HTTP 生效，交 05 单独加载并核对。这一步没有修改部署、前端或共享环境。
