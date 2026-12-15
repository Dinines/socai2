# Hindsight 部分撤回对照

2026-12-12 · [题级验证计划](../../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/question-scope-pilot.md) · 共用输入生成器（本机留存 `../fixture.py`） · 测试（本机留存 `run.py`） · 存档核验（本机留存 `check.py`）

**建议保留完整原件，同时将可能独立失效的字段分别索引。** 同一份原件有两个不同适用范围。整份只存成一个记忆单元，直接使该单元失效会同时撤掉另一题的有效依据。应用按字段拆开后，只失效被替代的单元，另一题仍有原先的有效依据。两种存法都能按原编号回看历史。

## 同一输入下的结果

本机 Hindsight 1.3.2 的 `MemoryEngine`，临时 pg0、PostgreSQL 和 pgvector，使用本地 Ollama 嵌入。两组分别用独立 bank，组内同案、同主题的两题共用一个 bank。初始共享来源有两个字段，各字段分别用于一道题。先写反证，再单独追加更正文档，最后调用 update_memory_unit（本机留存 `run.py`） 显式使旧单元失效。每次保存时均核对一份试验文档恰好对应一个 chunks 单元。

| 检查 | 两字段合为一个单元 | 两字段各存一个单元 |
| --- | --- | --- |
| 追加更正，尚未显式失效 | 旧依据仍有效 | 旧依据仍有效 |
| 显式失效后甲题 | 旧依据退出，反证和更正可查 | 旧依据退出，反证和更正可查 |
| 显式失效后乙题 | 唯一依据随共享单元失效，按题过滤后无有效命中 | 原字段保持有效，按题过滤可查回 |
| 旧档可读 | 旧文档和归档单元均可按 ID 回查 | 同左 |
| 同案只按原题检索 | 曾出现其他问题的候选 | 同左 |
| 检索加题号过滤 | 各阶段返回符合标签的有效文档。合存的原文仍含两个字段 | 各阶段返回符合标签的有效文档，题号对应独立单元 |

写入（本机留存 `run.py`）由应用将来源、不可变版和路径映射到稳定文档 ID，保存题号标签并依据明确替代关系定位旧单元。检索（本机留存 `run.py`）分别按同一问题文本裸查和加 `tags_match="all_strict"` 标签过滤，独立调用 `get_document` 和 `get_memory_unit` 核实原文与生效状态。标签限制返回哪些单元，无法从共享单元中裁掉某一字段。候选覆盖按本批实际返回集合核对，不能据此保证任意预算都能召全。

这里只对照直接失效旧单元，不排除另行重建仍有效内容的做法。仅包含反证和更正这段输入。另一题持续进料及发布顺序由主验证负责。本组未启用事实抽取、模型生成或自动刷新，未测试关联推断和答案质量。

## 复核和复跑

本批本机运行目录为 `.local/validation/memory-scope-20261212-01/hindsight/runs/20261212-112003-chunks`。独立数据库已停止，确认无残留 postmaster.pid，原监听端口已关闭。沙盒不允许 PostgreSQL 共享内存，只有新库启动使用本机执行。沿用[上轮虚拟环境及本地记录器](../../memory-selection-20261212-01/hindsight/README.md)，准备脚本（本机留存 `prepare.sh`）在新忽略目录内生成仅替换批次路径的副本。没有改写旧脚本和旧记录。

在仓库根目录执行。需要本批共用的 `fixture.json`、`model.json` 和本机模型。复核存档不需要启动数据库。

```bash
E=docs/operations/evidence/memory-scope-20261212-01/hindsight
L=.local/validation/memory-scope-20261212-01/hindsight
V=.local/validation/memory-selection-20261212-01/hindsight/venv/bin/python
"$V" -B "$E/check.py" "$L/runs/20261212-112003-chunks"
```

复跑时先在支持 PostgreSQL 共享内存的本机终端执行 `bash "$E/prepare.sh"` 和 `"$V" -B "$L/db.py"`。待输出 db-ready，在另一终端设置同样的 E、L、V，使用本次新目录名执行以下命令。结束时仅通知本次数据库停止，首个终端应输出 db-stopped。新生成的运行目录可交给 check.py 核验。

```bash
(
  set -eu
  PG_RUN='替换为本次目录名'
  test -f "$L/pg/$PG_RUN/db.uri"
  trap 'touch "$L/pg/$PG_RUN/stop"' EXIT
  PYTHONPATH="$L" "$V" -B "$E/run.py" "$PG_RUN" chunks
)
```
