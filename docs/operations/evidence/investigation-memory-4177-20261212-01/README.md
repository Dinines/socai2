# 本机 4177 · 两份调查记忆快照联调

2026-12-12，`codex/investigation-v2`，页面渲染指纹前 12 位 `dc3207556021`。两份合成案件经本机隔离 PostgreSQL 16 写入和原生查询导出。每份均有首轮合成冻结材料和实际接续冻结的新轮。新轮止于冻结，没有模型或工具分析步骤。页面据此显示步骤未记录，人工答题、改派和复核通过案级记忆显示。

## 在本机查看

| 入口 | 如何核对 |
| --- | --- |
| [新告警入案](http://127.0.0.1:4177/#inflow) · [直达本次入案](http://127.0.0.1:4177/cases/07a9047214aee499d5e25cbcfde59b2b9f3eb9df1b6589580d4cf05931aa1572.html#memory-change-7) | 本案关联事件新增告警，两道题都从有答变为待复核。点题目看当前记忆，核过的一题已有新答，另一题仍待核。点“查看上次回答”回到这道题原来的答复。可展开处理人查完整标识。 |
| [原件换版](http://127.0.0.1:4177/#replacement) · [直达本次换版](http://127.0.0.1:4177/cases/641b5854b84d3bbac97d9d29081990ba086359207f31f1099f0996d2e3ac94f6.html#memory-change-8) | 两题引用的字段被更正，另一题引用的字段没有变。点“本次变化”看受派人复核后记录的反证和更新原因。原题有新答，共用字段的另一题仍待核，未受影响的答复继续有效。 |
| 两案通用 | 上方先看告警、事件与调查的六步，再看本案记录。打开“其余轮次”切换旧轮。选择“本次变化”查看最后一条记录，在“核查依据与来源”中打开该轮原题和冻结原件。切换执行轮次不改变整案记忆的快照时点。 |

## 验收范围

1. [新告警演练](../investigation-inflow-4177-20261212-01/README.md) 19 项隔离库检查与[换版复核](../investigation-replacement-20261212-01/README.md)最终批 32 项隔离库检查均通过，临时容器和网络已清理。两批均使用原生工作台查询和 `page_export` 清单核验。本次只给导入目录加演练标题和索引键，数据库快照及其清单未改写。
2. 在本机静态站副本通过 [update_processing_audit.py](../../update_processing_audit.py) 加入两份导出。逐项比较既有登记和归档清单，先前的记录和详情保留。对每条变化，按题号核对 [memory_view](../../processing_audit_memory_data.py#L13) 与生成页面的前后答复、待核序号、上次回答、依据和变更工件。每道题的旧答链接指向本题回答，所有流程与记忆锚点可定位。
3. 用独立 Chrome 打开回环站点，在 1400 和 390 像素下核对左右并排及上下排列，展开详情后页面无水平溢出。已实点目录切换、入案和换版对照、处理人、上次回答、当前答复、两版依据、冻结原题、变化原件和轮次切换。初次浏览器脚本直接点折叠的旧轮超时，改为先展开。横向检查对照内容区及页面宽度，分层之间的方向箭头位于预留的列间距内。
4. 运行记录页面及其读取服务共 92 项定向测试通过。此数字包含[独立页面验收](../4177-memory-view-20261212-01/README.md)覆盖的测试，不重复相加。含步骤的输入输出、缺记录和损坏隔离由定向用例验证。本批未从现场采集数据，未触发模型、真实处置、自动升级、定时消费或发布。

## 本机复验

站点位于 `.local/validation/investigation-memory-4177-20261212-01/site`，保留原静态目录不动。两份受控原生导出为 `.local/validation/investigation-inflow-4177-20261212-01/run.36Bbe0ia/export` 和 `.local/validation/investigation-replacement-20261212-01/run.Sf09sSUs/export`。上面的详情链接取决于本次渲染指纹，重渲染后从目录按演练名进入。进程退出后可在仓库根目录用以下命令恢复同一份静态预览，需本机 4177 空闲。

```sh
.local/conda-envs/socai2/bin/python -B -m http.server 4177 --bind 127.0.0.1 --directory .local/validation/investigation-memory-4177-20261212-01/site
```

定向测试从仓库根目录执行。

```sh
PYTHONPATH=services/api:docs/operations:. .local/conda-envs/socai2/bin/python -B -m pytest -q --tb=no --disable-warnings -p no:cacheprovider docs/operations/test_processing_audit_{memory_data,memory,overview,flow,questions,question_queries,delivery,subjects,assessment,knowledge,logs,import}.py docs/operations/test_update_processing_audit.py docs/operations/test_serve_processing_workbench.py docs/operations/test_processing_workbench_source.py
```
