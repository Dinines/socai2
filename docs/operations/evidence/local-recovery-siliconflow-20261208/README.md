# 本机离线站点与硅基流动验收 · 2026-12-08

本机已从 `socai2-offline-amd64-20261202.tar` 新建调查站点。站点使用本机 PostgreSQL、Redis、ClickHouse、ZooKeeper、Kafka 和独立的本机 LiteLLM 网关。调查 HTTP、UEBA、Fusion、dispatcher 和工作台已启动。本机恢复与当前调查切片共用的配置、凭据文件引用和回执路径集中在 handoff.json（本机留存 `../../../../.local/validation/local-recovery-siliconflow-20261208/handoff.json`）。

## 使用入口

| 用途 | 入口 | 实测结果 |
| --- | --- | --- |
| 调查 HTTP | `http://127.0.0.1:18024` | `/readyz` 及告警、事件、Case 列表均返回 HTTP 200，三类列表通过新站空态检查 |
| 新站工作台 | `http://127.0.0.1:14177/viewer/` | 返回工作台 HTML。新站使用独立 ledger，原 4177 历史记录保留在原目录 |
| PostgreSQL | `127.0.0.1:25432` | 从宿主机用 reader、writer、owner 各自的连接文件核对当前库和身份，并核对新站租户映射 |
| Kafka | `127.0.0.1:29094` | 宿主客户端读到四个配置的 Topic。启动消费前核对各分区末端、新组和空任务队列，启动后两个组均有活跃成员且为 `Stable` |
| 模型与 tokenizer | `http://127.0.0.1:14080/v1`、`http://127.0.0.1:14081/tokenize` | 调查客户端通过网关调用 `aisoc-investigation`。计量服务使用已固定版本的 `Qwen/Qwen3.8-27B` 词表和聊天模板 |

常驻服务使用本次交付镜像，应用源码 revision 为 `fdc65dec7244ba1e1bb59312f71f593acf63d50e`。验收时本地分支是 `V1.1`，HEAD 为 `1ec106d94843e5eb098446465de05ab8991ea610`，工作树含未提交修改。常驻 dispatcher 缺少本轮新加的 `case_question_continuation.py`。当前调查切片可用以下入口在同站点网络、依赖和凭据下加载当前源码。已核对该模块与工作树的文件摘要、当前 HTTP 应用导入、调查策略和 PostgreSQL 只读连接。

```bash
RECOVERY=.local/validation/local-recovery-siliconflow-20261208
"$RECOVERY/support/dc.sh" ps
"$RECOVERY/support/checkout-python.sh" -c 'from app.socai2 import case_question_continuation; print("ready")'
```

`checkout-python.sh` 使用一次性容器，按只读方式挂载 `services/api/app` 与 `services/api/investigation_http`。宿主 Python 可通过 `handoff.json` 的 `host_model_env_file` 单独选择模型，或通过 `host_env_file` 同时连接站点数据库。`host_executors_file` 及各角色 DSN 文件也在交接中。已建站点可用 `support/resume-site.sh` 启动并复验。在已运行站点执行一次，25 项分组检查通过，各常驻容器的 ID 和启动时间保持一致。

## 安装和直接验收

1. 核对外层 tar、交付清单、业务介质和 Python 工具包校验值。将 11 个服务镜像的标签、OCI 清单、配置摘要及 `linux/amd64` 架构与运行环境逐一核对。Mac 使用 OrbStack 和本地 amd64 安装器运行包内原脚本，内置 Python 实测为 3.11.17。
2. 文件配置选择五项自建存储、已有本机模型网关和独立工作台端口。首次以 `standard` 配置时，包内模型预检因模板含 vLLM 专用的 `incident_max_structure_whitespace` 而拒绝保存。用原模板建立空站配置后，经包内 `configure.py --apply` 同步网关和策略为 `standard`，移除该专用字段。业务启动前读回站点 JSON、dispatcher 环境及实际 TOML，并通过原生检查。
3. 按 PostgreSQL、Redis、ClickHouse、ZooKeeper、Kafka 顺序分别启动和检查，再运行交付包的 `initialize.sh`。`check-site.sh --stage storage` 从 HTTP、UEBA、Fusion、dispatcher 的实际客户端检查库与角色、Redis 连接、湖读写身份、Kafka 元数据和分区。
4. 用已有受控 token 实测硅基流动 `/models` 和短生成。当前 checkout 的 `TenantChatGateway` 经站点真实 PostgreSQL 租户事务选择模型和凭据，完成 A、I、C3、Deep、C6 的预算计量和一次严格 JSON Schema 生成。交付 dispatcher 镜像另用自己的环境验证标准结构化生成、纯文本计量和聊天计量。中性结构化请求的本地聊天计数和上游 `usage.prompt_tokens` 均为 28。站点配置及 tokenizer 返回的窗口为 65,536。
5. 按调查 HTTP、UEBA、Fusion、dispatcher、工作台顺序启动。交付包的 `--stage services` 通过，宿主机随后独立读回三个列表和工作台。另核对 Fusion、UEBA 两个消费组及 dispatcher 进程独占锁。业务告警到 Case 的执行由当前调查切片验收。

## 可选依赖与历史资源

独立项目 `socai2-local-sf-knowledge` 使用交付包附带的 Qdrant 镜像和新卷。交付 dispatcher 的原生知识客户端调用本机 Ollama `qwen3-embedding:0.6b`，通过 1,024 维向量检查，并用受控凭据核对新 Qdrant 集合的余弦距离和维度。验收时集合为空。主站沿用新装配置，知识与身份图查询关闭。知识管理服务、正式材料入库、同租户知识命中及身份图联查均未纳入这次站点验收。

旧 `socai2-local-investigation` 的八个命名卷已逐一核对，旧容器保持原停机状态。本次新建容器、站点、数据库及查阅账本均有独立归属。模型网关关闭消息记录，验收只留状态、计量与结构校验结果。受控文件在 `.local` 下，Git 中的本记录只提供使用入口和验收结论。
