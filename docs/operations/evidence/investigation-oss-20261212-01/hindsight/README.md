# Hindsight 固定问题的来源更正

2026-12-12，按[共同计划](../../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/open-source-trial.md)验证。**本案显式撤回有效。** 只写 `metadata.replaces` 后，旧支持仍可召回。应用定位并失效旧事实，再刷新同一个固定问题，原支持退出当前来源，反证和更正均保留。原文及上一版候选可查。

| 本机读回 | 原支持 | 反证 | 更正 | 范围 |
| --- | --- | --- | --- | --- |
| 初始普通召回 | 有 | 仅一份 | 未写入 | 含同案其他主题 |
| 首次刷新来源 | 有 | 有 | 未写入 | 与本题有效来源一致 |
| 写入更正，仅标替代关系 | 仍有效 | 仅一份 | 有 | 普通召回仍有新旧两份 |
| 显式失效后普通召回 | 无 | 仅一份 | 有 | 含同案其他主题 |
| 同一问题再次刷新来源 | 无 | 有 | 有 | 与本题有效来源一致 |

两次普通召回及中间对照均未发现跨案来源。原题检索没有预先按主题筛选，表中的关键项在完整返回和约定截取范围内均已核对。第二次刷新前固定问题已标旧，刷新后清除，候选内容发生变化。刷新来源只表示 `reflect_response.based_on` 的事实关联，不保证模型正确解读正文或以后每次都能召全。

## 实际分工

- 适配代码（本机留存 `run.py`）用 Hindsight API Slim 1.3.2 的 Python 引擎，按案分 bank，按稳定文档号以 `chunks` 写入。应用用显式替代键找到原写入回执，核对同案、同主题、原文档和所属事实，再调用 `update_memory_unit(state="invalidated")`。更正写入和旧来源退出之间存在可见窗口，期间未发布新候选。
- 两次调用同一 Mental Model 的 `full` 刷新。未给模型人工答案或强行指定返回来源。用引擎包内的 `based_on_fact_ids` 解析关联，再用 `get_memory_unit` 和 `get_document` 回查原件，`get_mental_model_history` 回查前版。没有从调查业务库补填缺项。包内解析函数依赖版本，未验证独立 HTTP 入口。
- 这是整条事实撤回。未验证自动判定更正、共享事实部分字段撤回、并发可见性或长期留存。候选不写入正式题答，原始记录未改动。普通召回仍需项目按题核查，不能直接用作证据清单。

## 复验与记录

首批 `run.25dnh85f` 的沙箱不允许 PostgreSQL 共享内存，数据库未就绪，没有模型调用。独立批 `run.okv3mftu` 使用本机 pg0、pgvector 和本机 Ollama，实际完成两次刷新，内部共 8 次生成，整个流程 16 次嵌入。各刷新在共享 `model.lock` 下独占生成窗口，用量按请求留存。两批均已确认 pg0 停止，未触碰其他服务。

复用[上批本机环境和受控配置](../../memory-selection-20261212-01/hindsight/README.md)。从仓库根目录执行以下命令仅离线核验，不调用模型。

```bash
E=docs/operations/evidence/investigation-oss-20261212-01/hindsight
L=.local/validation/investigation-oss-20261212-01/hindsight
V=.local/validation/memory-selection-20261212-01/hindsight/venv/bin/python
"$V" -B "$E/check.py" "$L/run.okv3mftu"
```

若需新建独立批次，运行 `"$V" -B "$E/launch.py"`。需已有共享输入和本机 PostgreSQL 共享内存权限。启动器（本机留存 `launch.py`）在新目录生成隔离版启动和记录脚本，只允许回环通信，退出时只停止本次临时库。离线检查（本机留存 `check.py`）核对 `verified.json` 中的 `fixture_sha256`、来源、状态、原文及版本，另存 `scope-verification.json` 比较主题范围。模型结果可能不同，复算一致只说明与本批存档一致。
