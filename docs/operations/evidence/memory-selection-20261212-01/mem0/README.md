# Mem0 OSS 调查记忆验证

2026-12-12 · [共用计划](../plan.md) · 本机验证（本机留存 `probe.py`） · 隔离服务（本机留存 `isolated_qdrant.py`） · 离线复核（本机留存 `review.py`）

**建议本轮保留原有调查事实与版本管理。** 本次 Mem0 OSS 可以通过明确指定记忆 ID 完成更正、删除和正文追溯。仅追加新材料不能使旧依据失效，重复投递会占用检索名额。项目所用 Qdrant 1.7.0 也无法直接执行本版 Mem0 的检索请求。

## 验收结果

共用合成输入与模型配置在五个独立批次中复核一致。先写首轮支持、无关材料、对照案和迟到反证，关闭后重开，按原题检索主案与对照案。随后重投反证、更正首轮支持，再次关闭重开。检索只用原题、案过滤与共用 `top_k`，保持默认阈值 0.1。列表仅用于验证存储，未补入检索结果。原文一致性与来源引用分别检查。

| 路径与私有批次 | 检查结论 |
| --- | --- |
| 直接追加 `append-a8d1a53cb982` | `infer=False`。重开后支持和反证逐字命中，主案与对照案分别有命中且没有越案。重放生成新 ID。更正以带 `replaces` 的新记忆落盘，旧支持仍在当前集合及限定检索结果中，更正未进入限定结果。 |
| 显式更正 `update-4fb1642c47d8` | 初次检索和隔离同上。由脚本根据替代关系取回旧 ID，调用原生 `update` 替换正文和来源。再查时旧支持退出，能逐字查回更正和反证。重投产生的反证副本仍在。 |
| 显式删除与历史，同上批次 | 调用 `delete`，关闭重开后 `get`、`get_all`、`search` 均不再返回目标。按 ID 调用 `history` 仍能核对新增、更正与删除、原文与改后正文。历史接口没有自定义来源元数据，删除也未清除历史正文。 |
| 默认自动提取 `infer-9ff2a52a4853` | `infer=True`，使用原厂提示。六次本机聊天均正常结束且返回合法的 `memory` 数组。首轮支持、无关材料和对照案均返回空数组。首轮支持未形成可检索记忆，缺少阳性对照，自动路径的隔离与旧支持失效无法判定。反证重投时提取文本变化，生成同来源新记忆。更正后可按原题定位反证和更正的来源，未通过两份原文逐字一致检查。 |
| 1.7.0 专用容器 `server-ecfd80a57567`、`server-66776ddac77d` | 分别使用 qdrant-client 1.20.1 和项目锁定的 1.19.1。初始直接写入、关闭客户端重开及列表验证均通过，第一次主案搜索都在 `query_points` 抛出 `UnexpectedResponse`。此后步骤未在服务端执行。 |

三个嵌入式批次中，同一反证来源的多条记忆均进入了更正后的限定结果。来源键一致不能保证只计一次。自动提取批次的 SQLite `messages` 表按案保留了本次原消息，包括未提取的输入。该表按会话只保留最近 10 条，不能承担长期原件回查。检索命中和元数据引用仅说明能定位候选，未验证抽取后的断言是否保留原适用范围、模型是否采纳反证或判断是否正确。

## 1.7.0 兼容性

两次都只使用本机已有的 [Qdrant 1.7.0 镜像](../../../../../deploy/aisoc21/dependencies/source/docker-compose.yml#L299)，随机独立网络、回环端口和集合。原生请求均为 `POST /collections/{collection}/points/query`，返回 404。另用本批相同集合和原题向量对照，旧接口 `/points/search` 返回 200 且有结果，`/points/query` 仍为 404。单独对照不参与原生排序。两个容器均关闭遥测，按本批 ID 回收容器与网络，复查残留为零。未连接或修改站点 Qdrant，未启动其他常驻进程。

[Qdrant 1.10 发布说明](https://qdrant.tech/blog/qdrant-1.10.x/)记录了通用 Query API 和内置 IDF 的引入。两版客户端的 `qdrant_client/http/api/search_api.py:116` 都请求新路由。原生自动提取也要先检索旧记忆，源码上会经过相同接口。本批未测试较新服务器、旧版 Mem0 或自定义适配器，无法据此指定最低可用服务端版本。

## 源码与应用职责

解包检查 [mem0ai 2.2.1](https://pypi.org/project/mem0ai/2.2.1/) 的 Python wheel，许可 Apache-2.0，SHA-256 为 `fe91bb91ac8926231993a4aa58df00a60c6c74c709e6a338fe399500776eef4d`。以下路径和行号以本批解包的 `src/mem0/` 为准。

| 入口 | 原生行为及应用边界 |
| --- | --- |
| `memory/main.py:760,881,1975` | 直接写入按消息生成 UUID、向量与文本哈希，未按来源检查重复。测试脚本把案映射到 `user_id`，业务角色、来源 ID、键、题目与替代关系另存 metadata。原厂把字符串输入当作用户消息，消息角色与业务角色分开。 |
| `configs/prompts.py:468,1016`、`memory/main.py:921–1074,1207` | 默认抽取为新增模式。最多取 10 条近邻及 10 条近期消息，将新消息、历史上下文传入模型。自定义来源元数据未作为本次抽取指令，结果沿用本次写入的元数据。只检查近邻和当批已提取文本的哈希。空提取仍保存消息。脚本没有定制提示、合并同源或判定事实效力。 |
| `memory/main.py:1642`、`utils/scoring.py:60`、`vector_stores/qdrant.py:93,128,415,454` | 语义候选通过阈值后才叠加可用的 BM25 和实体分数。本次最小安装无 fastembed 和 spaCy，全部检索回执核对这两项加分为零。只验证稠密向量路径。 |
| `memory/main.py:1222,1829,1883,1960,2052,2114`、`memory/storage.py:227,257` | 当前记录存在向量库，历史正文和近期消息另存 SQLite。按 ID 读写及历史接口不接收案过滤，应用须核对案与 ID 的归属。若接入，应由调查服务保留不可变原件、版本与来源映射，按来源幂等处理，显式指定失效目标并核对必取反证。 |

## 复跑和证据

本机 Python 3.12.14、ollama 0.6.5、httpx 0.29.0、qdrant-client 1.20.1。第二个服务端批次另加载 [项目依赖](../../../../../deploy/aisoc21/dependencies/requirements/agents.all.txt#L87) 中的 qdrant-client 1.19.1、portalocker 3.2.0。两套 `pip check` 均通过。运行前已通过原 change 的 OpenSpec 严格校验。未改业务服务、共享配置和工作区依赖。

从仓库根目录运行。需共用的本机 `fixture.json`、`model.json` 以及已就绪的 Ollama 本地模型。脚本拒绝拉取模型和外部地址，导入前设置 `MEM0_TELEMETRY=false`，每次生成新批次。现有环境可直接执行前三种模式。

```sh
E=docs/operations/evidence/memory-selection-20261212-01/mem0
L=.local/validation/memory-selection-20261212-01/mem0
V="$L/venv/bin/python"
openspec validate complete-socai2-investigation-chain --strict --no-interactive
"$V" -B "$E/probe.py" update
"$V" -B "$E/probe.py" append
"$V" -B "$E/probe.py" infer
```

全新环境可用 `.local/conda-envs/socai2/bin/python -m venv "$L/venv"` 和 `"$V" -m pip install mem0ai==2.2.1 ollama==0.6.5 qdrant-client==1.20.1 httpx==0.29.0`。第二套依赖仅在空目标目录安装 `"$V" -m pip install --target "$L/project-client" --no-deps qdrant-client==1.19.1 portalocker==3.2.0`。仅在有本地镜像和 Docker 的情况下单独执行以下服务端命令。已知 404 时命令返回非零，失败原样保存，自动清理。

```sh
"$V" -B "$E/probe.py" server
PYTHONPATH="$L/project-client" "$V" -B "$E/probe.py" server
```

私有目录保存解包源码、依赖清单、配置与合成输入快照、模型请求与返回、每步存取回执、SQLite、嵌入式向量目录、服务端 HTTP 状态与异常。下列命令只读取已有批次，输出技术检查状态。`checks.json` 的 `finished` 仅指流程执行完毕。缺少初始阳性材料时，隔离或失效检查为假也可能表示无法验证。

```sh
"$V" -B "$E/review.py" update-4fb1642c47d8 append-a8d1a53cb982 infer-9ff2a52a4853 server-ecfd80a57567 server-66776ddac77d
```
