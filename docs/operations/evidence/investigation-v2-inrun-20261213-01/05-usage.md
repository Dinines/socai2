# 05 · 本机调查 HTTP 同案两轮用量复核

2026-12-13 · 通过。依据[轮次用量合同](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/task-memory.md#轮次用量读回)和 [07 原轮指针与实库复核](07-usage.md#读取来源与交接)，只读核对原案。

仅对[本机独立 Compose](../../../../deploy/local-investigation/product/native/compose.yaml) 执行 `restart --no-deps investigation-v2-http`。进程已更新，容器、镜像、挂载和运行环境未变。Docker 健康、`/livez`、`/readyz` 和运行中 OpenAPI 的用量说明检查通过。重载前后及读取后，容器内四个核心模块与 07 确认的版本一致。

| GET 路径，相对 `/api/v1/socai2/cases/{case_id}` | 首轮 | 续轮 |
| --- | --- | --- |
| `/runs/{run_id}` 的 `usage` | 通过 | 通过 |
| `/investigations` 按原轮定位的 `items[].usage` | 通过 | 通过 |
| `/investigations/{run_id}` 的 `item.usage` | 通过 | 通过 |

两轮的案号、轮次和卡片归属均匹配。三个入口的调用数、已知 token 小计、未知调用数和总 token 均与 07 一致，调用数及总 token 与原交付相符。同轮题级调用只计一次。原步骤、计价、未计价增量、两种工具计数与原交付状态核对通过。未保存业务响应正文，未执行写入、模型调用或其他服务操作。
