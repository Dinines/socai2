# 调查记忆的开源接入验证

2026-12-12 · [范围与步骤](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/open-source-trial.md) · [选型结论](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/open-source.md)

**建议优先将 Hindsight 的固定问题刷新接成可选候选来源。** 按题和原件版本检查候选仍由调查服务完成。Graphiti 能执行时序查询，本轮未发现需要另建图索引才能解决的单跳问题。Lossless Claw 能压缩并展开原件，但本次依赖插件内部接口，且更正后仍需追踪摘要所依赖的旧依据。三者只在独立验证中运行，未加入在线调查服务或部署清单。

## 同一问题的三条路径

| 组件 | 具体做到了什么 | 项目要负责什么 |
| --- | --- | --- |
| [Hindsight 1.3.2](hindsight/README.md) | 同一固定问题两次刷新。显式将旧事实标记失效后，第二次返回的来源保留反证与更正，旧原文、前版候选可读。两次全量刷新合计 8 次本机生成，整个试验 16 次嵌入 | 对照原写入回执找到应失效的事实。仅写替代标记仍会召回旧依据。普通检索含同案其他主题，须按题检查。试验使用整条事实，未验多题共享事实的部分更正 |
| [Graphiti 0.32.1](graphiti/README.md) | 采用 Relate 嵌入库，原生按生效时间、登记时间和案号查询，重开后可分别查回旧版与新版。此路径没有调用模型 | 写入关系、指定来源与双时间、识别替代关系、标记失效和生成稳定键。没有验证模型自动抽取或多跳检索 |
| [Lossless Claw 1.3.0](lossless/README.md) | 未启动 OpenClaw 主程序。用最小宿主加载发行包，调用引擎写入、压缩、组装。重开后从同一摘要展开到唯一反证原件。两次实际压缩各调用一次本机模型 | 按案和题隔离会话，并负责重复投递过滤。完整组装入口依赖宿主，改用包内 `inner.assemble`。摘要可展开，实际反证原句没有逐字进入组装结果，语义保留程度未判定 |

三路共用合成输入生成器（本机留存 `../memory-selection-20261212-01/fixture.py`）的新输出。原始序列含既有支持、旁题、异案、反证、反证重投和明确指向旧支持的更正。Graphiti 使用合成时间。压缩路径另外加入重复观察并显式触发压缩，整案和分题两批的重复来源也不同，不能用这两次结果比较模型优劣或压缩率。

## 三路来源对照

离线对照代码（本机留存 `compare_sources.py`）从同一份输入独立计算每个时点本题应有的来源，逐项核对 Hindsight 返回的事实到原文档、Graphiti 关系到原件及 Lossless Claw 摘要到消息的映射。各组件独立执行，按原件身份离线比对，没有互相调用或让模型接触其他组的答案。

1. 更正前后，Graphiti 重开后的同题有效来源、Hindsight 两版候选各自返回的来源，分别与当时预期一致。将第一版候选放到更正后的范围核对，恰好发现它沿用了已撤回依据且缺少新的更正。唯一反证跨两版保留。
2. `real-01` 按案建立会话，同案另一个主题的材料进入当前上下文。`real-02` 改为按案和主题分会话，另一主题与异案均独立保存，当前题仍能找回反证。合成主题用于试验，正式接入需用稳定题号，同一主题可以有多道题。
3. 两批都能从当前摘要展开旧支持，同时在近期消息看到更正。可追溯，但旧摘要不能直接当成已更新的判断。下一轮若所依赖的原件发生更正，应让旧摘要退出当前依据，按有效版本重建，并单独带入关键反证。该重建尚未接入。

没有测量模型结论准确率。组件间对照以原件身份为限，未验调查服务的正式写回、现场数据、自动消费或生产负载。两次临时 pg0 均已停止，图和摘要使用本地文件。原始材料、请求、可见答复及数据库仅在本机忽略目录留存。

## 复核已存记录

以下命令从仓库根目录执行，仅检查原有回执。受控模型配置沿用上一批 `.local/validation/memory-selection-20261212-01/model.json`。真实压缩通过本机适配（本机留存 `local-completion.mjs`）和独占启动器（本机留存 `run_local_compression.py`）使用试验配置（本机留存 `completion-policy.json`），保留请求、可见答复和实际用量。调用启动器会发起新生成，离线复核不需要再启动它。

```bash
E=docs/operations/evidence/investigation-oss-20261212-01
L=.local/validation/investigation-oss-20261212-01
PY=.local/conda-envs/socai2/bin/python
"$PY" -B "$E/hindsight/check.py" "$L/hindsight/run.okv3mftu"
for batch in real-01 real-02; do
    node "$E/lossless/verify.mjs" "$L/lossless/$batch"
    "$PY" -B "$E/compare_sources.py" "$L/fixture.json" "$L/graphiti/run-01" \
        "$L/hindsight/run.okv3mftu" "$L/lossless/$batch"
done
```
