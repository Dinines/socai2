# Hindsight 本机网关复核

整案脚本（本机留存 `../run.sh`）在独立进程内用 open_gateway（本机留存 `isolated.py`） 包住同题两次调用。复用 [Hindsight 1.3.2 的 pg0 启动器及设置](../../memory-selection-20261212-01/hindsight/)和本机模型配置。每个进程使用全新的 pg0 数据目录。首次创建题库再读取配置，后续按已有写入回执核对。结束时关闭 SDK 和回环代理，定向停止本批 pg0 并检查停库标记。

传输层（本机留存 `transport.py`）只转发指定回环模型的原生聊天和嵌入请求，拒绝其他外发。每次生成前按实际请求的完整上下文预留预算，同时限制单次输出、总 token 与等待时间。插件独立计量后不再复用主调查生成次数上限。历史回执保留原限制。回执使用上游返回的实际输入输出用量。未返回用量时保持未知。嵌入只计请求次数，启动探测单列。按完整上下文预留可能提前用完预算，不能证明原生模型未截断提示。

私有运行目录位于仓库下的 `.local/validation/investigation-hindsight-20261212-01/engine/run.*/`。只在本机核对请求和可见输出、`usage.json` 和 `pg/*/stopped`。成功退出上下文还会写 `closed`。整案读回与候选质量见上级记录。

首批 `run.guq1kl44` 在启动探测后、发起生成前终止。SDK 读取配置要求题库已经存在。用独立 pg0 和本机嵌入替身复现后，仅在没有前次回执时先创建题库。原批保留。替身预检 `run.3b9f6syk` 完成两轮写入与撤回，未调用真实模型。预检和首批实例均已停止。

整案联调批次 `run.5_4jrlhr` 的两次刷新已按原生请求和可见响应逐次回算。生成次数、实际输入输出用量、嵌入次数和启动探测均与记录一致，回复未保留隐藏推理字段。SDK 和代理已关闭，本批 pg0 已停止。

仓库根目录可单独运行以下测试，不需要安装 Hindsight 或启动服务。

```sh
PYTHONPATH=services/api:. .local/conda-envs/socai2/bin/python -B -m pytest -q -p no:cacheprovider services/api/tests/test_socai2_investigation_hindsight_engine.py
```

## 结构化题答验证

- 接口修正前的 `run.5_4jrlhr` 取到了原生文档，两次题答格式核验均未通过。
- 带结构化抽取的真实批次 `run.y9r1k444` 第一轮已用完 6 次生成。原生请求前两次为检索参数，第三次为工具选择，第四和第五次为带文档字段的答复，第六次为无格式约束的合成。没有向上游发送题答结构抽取请求。第七次生成被计量器拦截，未开始第二轮。保留该次失败。该批异常退出没有写入 `closed`，已查停库标记并复核 pg0 和代理端口均无监听。
- 独立替身批次 `stub.lo3tzcle` 使用真实 SDK、pg0 和原生网关。两轮均通过文档、结构化投影、来源及题级核验。第二轮只撤回原支持，退役事实退出当前来源，反证沿用原事实号，仍能在历史中读到第一轮文档。两轮各有 6 次生成，含一次题答投影，正好达到次数上限。替身用量为固定协议返回值。已查 `pg/*/stopped`、`closed` 及 `stub-stopped`。

替身入口（本机留存 `stub_verify.py`）直接构造合成题和映射，仅调用 SDK 网关和题级核验。两个模型端点均由本进程的回环 HTTP 服务提供固定结果。它不读取本机真实模型配置，不连接既有调查库，不创建调查运行。结果只证明这条接线可走通，不能判断生成质量或实际预算是否足够。

在仓库根目录使用已有独立 SDK 环境复跑。脚本另起新批，原始请求、可见回复、两次核验及用量留在私有 `engine/stub.*/` 下。

```sh
sdk=.local/validation/memory-selection-20261212-01/hindsight/venv/bin/python
base=docs/operations/evidence/investigation-hindsight-20261212-01
site=$(.local/conda-envs/socai2/bin/python -c 'import sysconfig; print(sysconfig.get_path("purelib"))')
private=.local/validation/investigation-hindsight-20261212-01/engine
umask 077
mkdir -p "$private"
log=$(mktemp "$private/stub-log.XXXXXXXX")
PYTHONPATH="services/api:.:$base" "$sdk" -B -c 'import sys; sys.path.append(sys.argv[1]); from engine.stub_verify import main; main()' "$site" > "$log" 2>&1
grep -E '^(batch stub\.|before \[\]|after \[\]|verified$)' "$log"
```

## 按字段清单刷新与派发核验

后续批次 `stub.t8fnr3xt` 沿用上述入口。真实 SDK 和 pg0 配固定的生成及嵌入替身。首次按本题清单创建查询和 `q1.checks[字段号]` 结构。第二轮先将后端原有查询及提取结构与前次合同摘要比对，核对通过才撤回支持并更新查询和结构。新清单只保留反证。两轮从 SDK 回读的文档、结构化输出、实际来源及题级核验均通过。反证的事实号保持一致，旧支持失效，旧文档可查。临时 pg0、代理与替身均已关闭。

每次向上游发送前，`*.dispatch.json` 保存实际阶段、全局顺序、申请中的目的与问题、输入输出约束和本次协议字段名。相同前缀下的 `.request`、`.response` 用于本机核对。启动探测单列为第 0 轮 `startup_embed`。本批两轮的实际阶段序列均与 `usage.stages` 一致，包含在案嵌入，排除启动探测。未声明的用途和未知协议形状不转发。定向测试也核对了旧合同漂移时阻止写入、清单不变时跳过更新、缺少计划和计划外请求的拦截。

本批没有调用真实模型。固定回复只检验 SDK 能否接收当轮清单、写入并读回新格式。历史批次的限制和结论只适用于各自冻结配置。
