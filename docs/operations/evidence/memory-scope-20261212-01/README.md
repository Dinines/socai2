# 调查记忆对照 · 同一原件只更正一个字段

2026-12-12 · [验证计划](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/question-scope-pilot.md) · [上一轮单题验证](../memory-selection-20261212-01/README.md) · 合成输入（本机留存 `fixture.py`）

**建议由调查服务维护问题与依据的关系，按题检查和发布答案。** 完整原件保留历史，能独立更正的字段按来源、不可变版本和路径分别引用。LangGraph 可编排核查，Hindsight 可提供候选。两者都需要应用提供问题归属和替代关系。答案能否采信还要核对反证方向。

同案同主题下，两道题各依赖一份共享原件中的一个字段。先给第一题补反证，再更正该题的字段。仅台账组继续向第二题送入三次更新。三组存档的合成输入一致。台账与模型分别构造更正前、后的视图，已逐项比对材料键、按题分组和键集合摘要，两个时点均一致。三组独立运行，未串接为线上调查流程。

| 对照 | 验证结果 | 适用边界 |
| --- | --- | --- |
| PostgreSQL 台账与 LangGraph 编排（本机留存 `ledger/probe.py`） | 13 项结构检查通过。反证到达后旧答过期，漏核反证或未综合时阻止发布。第二题连续更新时，第一题仍能独立发布，第二题追平后再发布。新连接查回当前版本、旧字段、更正前后两批依赖和核查明细。 | 使用试验表（本机留存 `ledger/tables.sql`）和程序模拟的核查结果。按题发布不能推断整案完成。 |
| [Hindsight 存储与召回](hindsight/README.md) | 追加更正后旧单元仍有效。显式失效共享单元会使第二题失去唯一依据，按字段拆存则保留。两种存法均可回查历史。 | 同案检索曾召回另一题的材料。题号标签可筛选单元，不能裁掉单元内的其他字段。 |
| [本机模型整案与分批回答](model/README.md) | 8 次调用均符合结构。整案 4 项题答中 3 项越题引用。两次分批综合均未越题，但都误判第一题的反证方向。两条路径均未通过全部语义检查。 | 综合仍读取全部有效原件。未验证长上下文压缩，不能推断分批方案总体更准。 |

本批预先给定材料归属和替代关系。未验证自动判定范围、真实告警接入与关联时序、生产并发或跨题建议，未变更业务服务。

## 复验

本机原档位于 `.local/validation/memory-scope-20261212-01/`。台账以 `ledger/run.B4wthUTC` 为准。保留早轮 `ledger/run.v0jA80Ki`，该轮对两批依赖和核查明细只作内存比较。模型与 Hindsight 的复核命令只读原档。台账复跑脚本（本机留存 `ledger/run.sh`）沿用上轮的本地配置和 Docker Compose，单独创建临时库、写入新目录并在退出时清理本次容器和网络。

在仓库根目录执行以下命令。另起 Hindsight 或模型新轮的步骤见表中对应记录。

```bash
E=docs/operations/evidence/memory-scope-20261212-01
L=.local/validation/memory-scope-20261212-01
.local/conda-envs/socai2/bin/python -B "$E/model/probe.py" --review run-6ea8aa0ff5e8
.local/validation/memory-selection-20261212-01/hindsight/venv/bin/python -B "$E/hindsight/check.py" "$L/hindsight/runs/20261212-112003-chunks"
bash "$E/ledger/run.sh"
```
