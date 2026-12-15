# 05 · 本机 V2 调查 HTTP 部署核验

2026-12-13 14:26（北京时间）通过。范围限[本机运行版本](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/task-memory.md#先核本机运行版本)的调查 HTTP 部分。

- 当前工作树 OpenSpec 严格校验通过。核实独立 [Compose](../../../../deploy/local-investigation/product/native/compose.yaml) 仅指向一个 V2 实例，源码只读挂载，无自动重载。确认监听正常、无在途连接和排队连接后，仅执行一次 `restart --no-deps --timeout 45 investigation-v2-http`。新进程于 14:24:53 启动。
- 首次整体比对未通过。复核时按挂载目标逐项对照，挂载集合、源路径、只读属性及核验文件字节一致。现有容器、镜像、运行用户、环境、业务身份与原站配置核对通过。与本机 dispatcher 的库目标和租户一致，未改配置。Docker 健康、`/livez`、`/readyz` 及运行中 OpenAPI 检查通过。
- 核对实际 Uvicorn 入口、源码更新时间及容器内加载路径。容器内独立只读导入与源文件编译结果一致，覆盖扫描登记核验、服务身份、单包及分包来源、任务按号读回、War Room 和同轮用量。未调用执行器或生成入口。
- 使用[上批既有私密指针](../investigation-v2-inrun-20261213-01/07-usage.md)只读核对原案。按记忆序号读取 War Room 通过。两轮 `GET /runs/{run_id}`、`GET /investigations`、`GET /investigations/{run_id}` 的本案归属及用量四字段一致。未保存响应正文。

未访问新案、写业务、投递、调用模型或重启其他服务。dispatcher 验收归 07。新批自然周期、候选、人工复核与同案读回另验。
