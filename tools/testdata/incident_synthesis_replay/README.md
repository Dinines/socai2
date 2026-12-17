# 单独复测事件最终综合

适用于已有**同一轮完整分批计划和全部已签收局部结果**的隔离合成事件。工具只读冻结文件，按原计划的输出协议重建最终综合请求。它不会重放 Kafka、逐条分诊、调用局部模型、启动服务、回写数据库或推进调查任务。

## 默认断网核对

在本机仓库根目录有[原 56 成员验证](../../../docs/operations/evidence/investigation-v2-parallel-20261215-01/05.md)的私有材料时，可直接运行一次。

```sh
.local/conda-envs/socai2/bin/python -B -m tools.testdata.incident_synthesis_replay --profile .local/validation/investigation-v2-incident-synthesis-replay-20261215-01/08/offline-56.json
```

这份配置的局部与旧综合均为模拟结果。期望分组为 55 + 1，核对 56 名成员、1 项跨包关系及两端，新增模型请求为 0。分词器可能提示未安装 PyTorch。本工具只用本地分词，无需通过 PyTorch 加载模型权重。请保留诊断输出并检查退出码。

标准输出为一行 JSON。按 `receipt` 在 `output_directory/<batch_id>/` 下找到本次独立目录。计时 `elapsed_seconds` 仅覆盖本次回放。

| 状态 | 可确认的结果 |
| --- | --- |
| `verified` | 答复通过正式综合校验，核对成员、关系、支持与反证方向。离线另核旧签收结果。结合 `mode`、`local_source`、`synthesis_source` 和 `delivery` 判断来源与交付情况。 |
| `prepared` | 仅确认请求可组装和计量。没有旧请求、没有旧答复或显式允许的提示已变化时，不复用旧答。两项核对数为 `null`，没有 `review.json`。 |
| `failed` | 非零退出，标准错误给出短码。已创建目录时按回执查失败步骤。不要把超时、未知用量或拒收当成成功。 |

`new_model_requests` 只计本次。未派发为 0，已收到答复即使验收拒绝也为 1，传输结果不明时为 `null`。核对通过只能说明指定材料下的合同与引用符合要求，不能证明模型判断准确或全链路实际运行过。

## 怎样区分新旧综合结果

版本取自原事件计划的 `synthesis_protocol`。无标记的 V1 保留逐成员完整字段，V2 使用短字段名，V3 分开保存共用判断原文和每名成员的引用。V4 进一步为例外、冲突、含反证、需跨批核对的成员和关系两端分配独用位置，并限定每项发现和待核问题的范围。重建时核对同版计划、请求、签收和成员来源。未知或不一致的版本会停止。

V5 使用成员、组与原始来源映射。按计划另核 `synthesis_prompt_version`，无标记和修订 2 使用各自原提示与原答格式。修订 3 允许合格单条明确沿用局部状态与支持，按每个发现和问题的实际来源恢复成员，等级可明确引用诊断的整份依据。换版测量须独立生成新请求和模拟答复。旧真实答复只在旧协议下核验。因拆题拒收时，即使另有可复核的成员记录，综合仍失败。详见[设计与验收](../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/incident-synthesis-v5.md)。

上面的 56 条命令始终复核原 V2。同一批材料按当前策略新建计划会选 V4。先前 V3 真实答复仍保留原拒因。`--allow-synthesis-prompt-change` 只允许同版综合提示变化，不能切换协议。比较新版时应另建计划，分别记录输入、预算和输出变化，区分模拟答复与真实模型独立生成。见[事件综合字段与验收条件](../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/batch-analysis.md#事件综合的独立判断与证据范围)。

## 换用其他隔离冻结轮次

干净检出不含私有材料。将 [example.json](example.json) 复制到受控目录并填写，文件权限设为 `0600`，输出目录设为 `0700`。相对路径从配置文件所在目录解析。保持配置、证据、令牌和原件在 Git 之外。

1. `batch_id` 指定新验证批次。用 `tenant_id` 与 `run_id` 精确选择一轮事件诊断。`snapshot_file` 指向该轮完整原库导出 `database.json`，需保留 `Runs`、`RunSteps`、`Artifacts`、`AlertMaterials` 和 `IncidentAlerts`。不要手工拼接不同轮次。
2. `policy_file` 选原调查策略，`tokenizer_file` 选与该策略匹配的[分词器 TOML 配置](../../../deploy/aisoc21/investigation_tokenizer.py)，需具备原版分词文件。三份输入各填对应原文件字节的 SHA-256。局部原请求、原答与签收结果必须逐包相符，成员、来源、模型、预算或局部合同变化需从受影响环节重测。
3. 按原验证记录声明 `local_source` 为 `simulated` 或 `real`，旧综合来源 `frozen_synthesis_source` 可另填，缺省为 `unknown`。来源声明不能替代实际执行证据。

## 提示变更与单次实调

默认严格比对同版请求。只有正式代码生成的最终综合 system 提示发生变化时才追加 `--allow-synthesis-prompt-change`。工具重新计量，保留原请求与新请求摘要，不接受外部提示文本。模型、材料、用户消息和 Schema 等其他变化仍会被拒绝。没有旧请求时 `baseline=missing`，只能建立当前基准。

仅在已获准单次实调且完成离线核对时，配置 `endpoint` 和 `api_key_file`，并在命令末尾显式追加 `--live`。前者须为包含回环 IP、端口并以 `/chat/completions` 结尾的本地网关完整 HTTP(S) 地址，后者指向仅含 Bearer 令牌的私有文件。此模式跳过旧综合答复，只发送已通过准入的最终综合。模拟局部上运行一次真实综合仍须分列两种来源。

发送前登记同批唯一 `live-claim.json`。遇到未知、拒收或中断保留原件，勿删除登记、更换批次或改目录重试。回执中 `evidence.json`、`request.json` 和存在时的 `baseline.json` 可追溯准备过程，`transport.json` 记录传输状态与用量，`review.json` 和 `summary.json` 分别用于复核答复和运行结果。

## 从客户端回执定位等待阶段

新一次发送的 `transport.json` 增加 `timing`。各 `*_ms` 均为同一次发送开始后的单调时钟读数，单位为毫秒。相邻读数之差才是阶段耗时。未观测的读数为 `null`，没有阶段信号时 `last_stage=unknown`。旧回执缺少此字段，不回填、不重发。

| 字段 | 客户端观察点 |
| --- | --- |
| `connect_started_ms`、`connected_ms` | 开始建立 TCP 连接、TCP 连接建成 |
| `request_sent_ms`、`headers_wait_started_ms` | 请求体写出完成、开始等待响应头 |
| `headers_received_ms`、`body_started_ms`、`body_received_ms` | 收到完整响应头、开始读取正文、正文读取完成 |
| `elapsed_ms` | 本次发送流程结束或中断时的累计时间，包含客户端准备和处理开销 |

用 `last_stage` 区分超时位置。`waiting_headers` 表示还在等待响应头，`receiving_body` 表示已开始读正文，可能仍在等第一个字节。`outcome` 区分传输完成（`completed`）、超时（`timeout`）、错误（`error`）和取消（`cancelled`）。完整读回 HTTP 错误或被拒收的答复也可标记为传输完成。派发、状态码、用量与签收仍按原字段判读。客户端计时无法推断上游是否已生成、排队时间或模型耗时。

命令失败时，可直接在标准错误的 JSON 摘要中查看 `last_stage` 和 `outcome`。这两项只取本次传输回执中的已知枚举。没有回执、旧版缺项或值无法识别时，对应字段显示 `unknown`，原错误短码和请求计数不变。

## 只读核对本次隔离网关的计时

只有需要单独观察本机隔离网关时，才在私有配置中加 `gateway_timing_directory`。预先创建一个当前用户独有的 `0700` 空目录，与批次回执目录分开。只将这个目录挂载给已启用计时回调的隔离网关，通过 `SOCAI_GATEWAY_TIMING_DIR` 指向同一目录。不得混放或共享配置、令牌、请求、答复或其他业务材料。不配置时维持原发送和回执格式。

单发登记后，客户端独占写入 `expected-call.json`，并在本机请求头 `x-litellm-call-id` 传递随机 UUID。该文件及本机 `transport.json` 只用 `call_sha256` 关联这次请求。网关另写 `timings.jsonl`。仅有登记文件时状态仍未知，不能复用已登记的批次或目录。

启用计时时，先看 `transport.json` 内的 **`gateway_at_end`**。客户端结束传输、保存回执前只读一次当时可见的网关记录，不等待补齐。客户端等头超时时，网关可能已经收到上游首块正文。后续即使网关追加成功记录，这份快照仍保留当时的读数。旧版和未启用的回执没有这个字段。

已有回执时，在仓库根目录执行下列命令，将两个参数分别替换为本机传输文件和当次共享目录。网关记录晚到时可以重复读取。这条命令不加载配置、不发请求、不修改回执。

```sh
.local/conda-envs/socai2/bin/python -B - /path/to/transport.json /path/to/gateway-timing <<'PY'
import json, sys
from tools.testdata.incident_synthesis_replay.transport import read_gateway_timing

print(json.dumps(read_gateway_timing(*sys.argv[1:])))
PY
```

返回每个网关阶段相对于网关预处理开始的毫秒数。三方摘要不一致、记录损坏或缺少关联时全部为 `null`。有效记录中未观测的阶段单独为 `null`。`upstream_headers_received` 表示网关收到上游响应头，`upstream_first_body_chunk` 表示首块非空正文已交给网关客户端，`upstream_body_completed` 表示正文自然读完。不要将两端的计时相减，也不能据此推断供应商实际执行、收费或改变本机的超时和签收结论。

## 无私有材料的定向测试

```sh
PYTHONPATH=services/api:services/api/tests:services .local/conda-envs/socai2/bin/python -B -m pytest -q -p no:cacheprovider tools/testdata/incident_synthesis_replay
```
