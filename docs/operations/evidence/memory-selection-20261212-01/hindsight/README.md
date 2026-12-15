# Hindsight 的固定问题、修订和失效

2026-12-12 · [共同计划](../plan.md) · 本机隔离验证

**建议只作为候选答案和版本记录的来源。** 本机实际验证了保存、原题召回、固定问题刷新、历史读回和单条事实失效。用独立文档新增更正时，框架没有自动按自定义的 `metadata.replaces` 归档旧事实。更正后刷新成功，旧事实仍为 `valid`，同时出现于检索和刷新来源中。仅凭这些结构无法断定正文把旧依据当成当前支持，也无法证明已正确解释更正的适用范围。

## 按同一问题检查

每案使用单独的 bank。每条输入以稳定的 `document_id` 保存原文，角色、条目键、主题、更正关系送入元数据。只用原题在主案检索，无主题、角色或来源过滤。Hindsight 以 token 预算返回事实，脚本同时检查全量返回及按共同条数上限截取的前段。Mental Model 用原题作 `source_query`，初始内容为空，调用原生 `full` 刷新，未将脚本的召回列表或人工答案塞给它。刷新使用框架自己的检索预算。

| 检查 | 直接分块 chunks | 模型抽取 concise |
|---|---|---|
| 逐次写入与原文回读 | 通过 | 通过 |
| 同一文档重复投递 | 反证仍为一份 | 反证仍为一份，回放无新增生成调用 |
| 原题检索 | 两种截取范围均找回早期依据、迟到反证，未见跨案 | 同左 |
| 以新文档更正 | 新旧依据和反证同在，旧原件可回看 | 同左 |
| 更正前后两次刷新 | 两次问句一致，内容变化，前一版可从历史回读 | 同左 |
| 更正触发的时效变化 | 刷新前标旧，刷新后清除，旧事实仍有效 | 同左 |
| 刷新来源核对 | 首次能回查原依据和反证，第二次还包含更正，来源 ID 均可按案回查 | 同左 |

**显式失效对照**另用新 bank 走相同分块输入。更正并刷新后，由验证脚本依据 `replaces` 和首次写入回执定位旧事实，显式调用 `update_memory_unit(state="invalidated")`。旧事实进入归档，原文仍可回读，原题检索不再命中旧事实。刷新前同一问题再次标旧，手动刷新后清除，上一版可回读，刷新来源保留反证和更正，旧事实退出。选择失效目标和发起刷新是应用决策。该对照检验整条事实失效，不能外推到一条事实只撤回部分范围的情况。

## 核对过的实现

本机 Darwin arm64、Python 3.12.14，使用 [hindsight-api-slim 1.3.2](https://pypi.org/project/hindsight-api-slim/1.3.2/) 官方 wheel 和 [pg0-embedded 0.18.1](https://pypi.org/project/pg0-embedded/0.18.1/)，独立 PostgreSQL 18.7、pgvector 0.8.7，Python asyncpg 0.32.0。已核验 wheel SHA-256 `5f719f10528e5d6250848d852721cd2f87692c8e72e5562ad5b1b07b7f12625f`。以下定位相对该 wheel 的 `hindsight_api/`。

- `engine/retain/types.py:112` 与 `engine/retain/orchestrator.py:1970` 以文档身份及内容变化处理重投和替换。另一个文档的自定义元数据没有定义这种替换语义。本批没有用同 ID 覆写旧原件。
- `engine/retain/fact_extraction.py:3869,3968` 的 chunks 跳过模型抽取，一块作为一项记忆。concise 经真实本地生成模型抽取。`engine/memory_engine.py:7341,9882,11882` 分别处理批写、召回和原件查询。重排选择 `engine/cross_encoder.py:1190` 的 RRF 直通，不另下重排模型。
- `engine/memory_engine.py:18758,19111,20066,18312,18369` 实现固定问题创建、执行刷新、落库及当前与历史读取。`22297` 计算时效。时效只反映所见记忆是否变化。
- `engine/reflect/agent.py:2707` 过滤工具未提供的引用。`engine/memory_engine.py:17113` 在未得到有效的使用清单时，会将检索工具返回的记忆纳入 `based_on`。本批已逐 ID 读回关联事实。这个集合不能替代逐句来源或支持、反驳方向核验。
- `engine/memory_engine.py:13333` 的原生失效将事实移至归档。`engine/reflect/retractions.py:91` 及 `engine/memory_engine.py:19231` 对照既有引用与仍有效的事实。业务端仍需保存来源、版本链和适用范围，在采用前按当前状态核验。

## 调用与耗时

按本机 Ollama 逐次响应的 `prompt_eval_count`、`eval_count` 相加。耗时为各次生成 HTTP 往返之和，包含本机运行时影响。嵌入调用含启动维度探测、检索与页面索引，另计，不并入生成 token。

| 独立运行 | 生成调用 | 输入 token | 输出 token | 生成累计秒 | 嵌入调用 |
|---|---:|---:|---:|---:|---:|
| 分块与两次刷新 | 8 | 36,132 | 702 | 17.42 | 15 |
| 抽取与两次刷新 | 13 | 51,593 | 1,111 | 23.83 | 15 |
| 分块显式失效对照，两次刷新 | 8 | 36,222 | 742 | 15.57 | 16 |

每次全量刷新均有 4 次生成调用。分块两次刷新含检索和落库分别用时 13.85、6.84 秒，抽取路径为 7.77、6.30 秒。抽取额外使用 5 次生成调用。单次、小样本、共享本机运行时，不作性能排名、业务质量或成本收益推断。

## 环境和范围

使用 本批设置（本机留存 `settings.json`） 和共同的本地模型配置。直接调 Python MemoryEngine，未开放 Hindsight 服务。模型通过仅监听回环的本地记录器调用，聊天走 Ollama 原生接口，嵌入走同一 Ollama 的兼容接口。已检查本机模型、禁用远端遥测及外部模型默认路径，限制 Python 网络目的地为本批库、回环记录器和本机 Ollama。未启动后台合并、观察生成、异步调度或 cron，未测自动刷新、增量编辑、跨租户访问控制及正式站点接入。

OpenSpec 严格校验与依赖检查通过。首次沙盒内 PostgreSQL 被共享内存权限拦截，随后仅将独立数据库启动移到获准的本机环境，模型和测试脚本留在沙盒。数据库已停止，检查无遗留 postmaster.pid，临时监听端口已关闭。未创建容器或网络，未停既有服务。原始材料、模型请求响应和数据库仅留在忽略的本批目录中。

## 复核与重跑

在仓库根目录操作。以下复核仅读取本批已存材料，输出结构匹配状态和调用统计，不需要启动数据库或模型。三个目录分别是分块、抽取、显式失效。此前只做保存和检索的最小运行单独留存，不计入上表。

```sh
E=docs/operations/evidence/memory-selection-20261212-01/hindsight
L=.local/validation/memory-selection-20261212-01/hindsight
"$L/venv/bin/python" -B "$E/check.py" \
    "$L/runs/20261212-110638-chunks" \
    "$L/runs/20261212-110711-concise" \
    "$L/runs/20261212-110827-chunks"
```

重跑需准备共同合成输入和本机模型配置。复用已建的独立 venv 即可。首次安装时可用下列命令，缓存只留在本机子目录。实测解析版本留在 `$L/requirements.lock` 中。

```sh
.local/conda-envs/socai2/bin/python -m venv "$L/venv"
PIP_CACHE_DIR="$PWD/$L/pip-cache" "$L/venv/bin/python" -m pip install uv==0.13.14
export UV_CACHE_DIR="$PWD/$L/uv-cache"
"$L/venv/bin/uv" pip install --python "$L/venv/bin/python" --only-binary :all: \
    hindsight-api-slim==1.3.2 pg0-embedded==0.18.1
"$L/venv/bin/uv" pip check --python "$L/venv/bin/python"
```

另开独立批次时，两终端均先设置上方的 E、L。第一终端在可创建 PostgreSQL 共享内存的本机运行 `"$L/venv/bin/python" -B "$E/db.py"`，等到 `db-ready`。只把提示中的新目录名填入第二终端的 PG_RUN，不复用已停止批次。第二终端在子 shell 中运行，退出时只通知对应库停止，第一终端会显示 `db-stopped`。若第二终端未启动，数据库辅助脚本也会在配置时限到达后停库。

```sh
(
  set -eu
  PG_RUN='替换为本次目录名'
  test -f "$L/pg/$PG_RUN/db.uri"
  trap 'touch "$L/pg/$PG_RUN/stop"' EXIT
  "$L/venv/bin/python" -B "$E/run.py" "$PG_RUN" chunks
  "$L/venv/bin/python" -B "$E/run.py" "$PG_RUN" concise
  "$L/venv/bin/python" -B "$E/run.py" "$PG_RUN" chunks --retire
)
```

各次执行分配新 bank 和本机运行目录。将新目录传给 check.py（本机留存 `check.py`） 可对照本批结构观察，差异需保留并复核。生成内容可能变化，检查不判断正文含义。三组存档复算和本目录 Ruff 已通过。运行后对脚本做了格式整理、按回放键定位前次写入、收窄异常捕获并将库设置移至 database.json（本机留存 `database.json`）。未为这些整理重新采样。
