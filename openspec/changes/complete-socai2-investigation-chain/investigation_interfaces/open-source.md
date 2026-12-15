# 调查记忆的开源选型

2026-12-12 · [六模块设计](README.md) · [需求到函数的审计](design-audit.md) · [前期记忆分析](../case-memory-design-20261212.md#开源模块怎么选)

**建议第一版复用 LangGraph、PostgreSQL 和 Qdrant。** LangGraph 编排一轮调查，PostgreSQL 记住原题及依据的有效版本，Qdrant 补充相似线索。项目只维护调查所需的范围、证据、覆盖和纠错规则。[Hindsight](hindsight-refresh.md) 通过可选 SDK 接口生成一题的候选。正式题答继续由调查库保存。

2026-12-12 先做[三条本地验证路径](../../../../docs/operations/evidence/memory-selection-20261212-01/README.md)，再把[题级取材](memory-context.md)接入内部调查服务。已用本机 PostgreSQL、LangGraph、Qdrant 和 Ollama 嵌入[跑通两批](../../../../docs/operations/evidence/investigation-context-20261212-01/README.md)。没有变更线上环境。

## 哪个组件可以直接接入

[第二次同题验证](../../../../docs/operations/evidence/investigation-oss-20261212-01/README.md)把三个组件都跑到了保存及读回。[按题刷新](hindsight-refresh.md)已接到内部调查服务，由调用方显式选用 Hindsight。应用保存来源映射，明确撤回失效的依据，按同一问题刷新，再将引用同本题当前必核项对照。原材料、正式题答和采用状态仍从调查服务读取。[真实联调](../../../../docs/operations/evidence/investigation-hindsight-20261212-01/README.md)中，更正后的来源已核对，原生文档和结构化题答已分开读取。[本轮调用计划与字段核验](http://127.0.0.1:4177/#hindsight-plan)可对照实际请求和每个必查字段。插件调用单独计数。两轮题号、字段号与来源均已核对，更正后保留字段仍有两项方向异议，待人工复核。

Graphiti 的嵌入库可处理显式关系及时间过滤，单跳取证先沿用当前存储。Lossless Claw 的发行包能在最小宿主中运行，完整组装入口仍依赖 OpenClaw。本轮只能通过包内接口完成组装和展开。再次压缩前按题隔离，关键反证单列，更正影响到的旧摘要须重新核对。没有同时引入三个服务的依据。

## 组件如何取舍

| 组件 | 建议 | 采用依据和边界 |
| --- | --- | --- |
| [LangGraph](https://docs.langchain.com/oss/python/langgraph/graph-api) | 采用，限单轮调查编排 | 仓库有[编排依赖](../../../../services/agents/pyproject.toml#L28)。[实际入口](../../../../services/agents/app/investigation_v2/memory_graph.py#L86)已组织本案与历史两路取材、分包与汇合。图只传局部编号，已存结果由案件服务读取。整包交给[调查服务逐题作答](memory-answers.md)。[同题跨包综合](batch-analysis.md)由调查服务显式执行，图恢复待接入 |
| [PostgreSQL](https://www.postgresql.org/docs/current/transaction-iso.html) | 采用，存业务状态 | 保存稳定问题身份、不可变修订、原件路径、版本替代、引用用途与核查覆盖。明确替代关系和同主题双题的独立更新已做隔离读回，完整调查事务待验 |
| [Qdrant](https://qdrant.tech/documentation/search/filtering/) | 复用现有检索 | [项目客户端](../../../../services/api/app/socai2/knowledge_vectors.py#L120) 支持按租户、用途等过滤。本次仅按所选成员查历史卡，排除冻结全案，命中后核对原库版本和适用范围。当前案内事实和反证直接按引用取，不依赖向量排名 |
| [Mem0 OSS](https://docs.mem0.ai/components/vectordbs/dbs/qdrant) | 暂不作为主记忆 | [本地实测](../../../../docs/operations/evidence/memory-selection-20261212-01/mem0/README.md)支持显式更新和读取历史。抽取可能漏记，附上替代标记不足以使旧依据退出。受测版本调用的查询接口与 Qdrant 1.7.0 不兼容 |
| [Hindsight](https://hindsight.ai/oss/developer/api/mental-models) | [可选的固定题刷新](hindsight-refresh.md)，不自动采用 | [首验](../../../../docs/operations/evidence/memory-selection-20261212-01/hindsight/README.md)只写替代标记未让旧支持退出。[再次实测](../../../../docs/operations/evidence/investigation-oss-20261212-01/hindsight/README.md)显式撤回成功，刷新后反证和更正保留。普通召回含同案其他主题，不能直接用于定案。两次刷新内部共八次本机生成 |
| [Lossless Claw](https://github.com/Martian-Engineering/lossless-claw) | 已验证插件，保留为压缩备选 | [最小宿主实测](../../../../docs/operations/evidence/investigation-oss-20261212-01/lossless/README.md)可从摘要追溯唯一反证。按案会混入旁题，按案和主题隔离后该问题消失。更正不会自动清除旧摘要依赖，组装依赖包内接口 |
| [Graphiti](https://github.com/getzep/graphiti) | 已验证 SDK，暂缓新增图索引 | [嵌入式 Relate 验证](../../../../docs/operations/evidence/investigation-oss-20261212-01/graphiti/README.md)支持重开、分案、双时间和一跳查询。由应用提供关系与失效时间，未验自动抽取和多跳 |

## 本地组件怎样接到六模块

| 调用边界 | 责任分配 | 不能越过的限制 |
| --- | --- | --- |
| 01 至 04 接收、事件与分流 | 仍按原始变化号和业务版本提交，再由消费者处理。历史查询复用 [knowledge_source.query](../../../../services/api/app/socai2/knowledge_source.py#L101) 的命中回查思路 | 未升级事件的告警也要有历史记录。模型提取为空不能抹掉原始观察 |
| 05 新一轮启动 | 调度端决定何时启动。`schedule_run → run_investigation → freeze_basis` 绑定当前问题和材料版。拟以范围内唯一的运行标识作图线程键，恢复同一轮复用，另一轮另建 | 案号和稳定问题号跨轮保留。图的[检查点](https://docs.langchain.com/oss/python/langgraph/persistence)只服务于恢复，业务进展从调查记录读取 |
| 05 取材 | 先读本题必须核对的正反证及未决项，同时用 Qdrant 查相似历史。返回的候选经范围、实际时间、知悉时间和版本检查再入题。失效记录只供追溯 | 必查集合不受相似度前几名限制。超预算分批并列未覆盖。跨案材料要先说明联系和用途 |
| 05 分批、综合与发布 | `plan_units` 决定整案或动态分批。按题与批号保存 `validate_answers` 的结果，显式做跨批核查。服务端 `publish_report` 再核对期间新到的变化 | 图节点成功不等于本题实核通过。恢复时按原作业身份核实已发请求，避免对未知执行重复调用 |
| 05 留题与 06 反馈 | 题目和下一步写回原调查，未分配也可读。新答复作为新变化输入，按题复核支持、反证、受影响决定和适用范围 | 无需让一条图线程长期阻塞等待人员交接。新事实进入后保留原轮次，不自动授权真实处置 |

## 调查服务必须掌握的五项决定

| 要解决的问题 | 写入和读取的职责 | 对外部组件的约束 |
| --- | --- | --- |
| 哪些材料不能丢 | 01 保留有效原件版本和来源，03 保存事件成员及关联理由。没有被摘要引用的原始观察也能回查 | 提取失败不影响原件留存，相似度低不能删除事实 |
| 调查究竟记住什么 | 05 在五类问题下保存各个具体问题、适用范围、支持、反证、旧解释、缺口、已核范围和下一步。原题允许没有处理人 | 固定主题下可以有多个独立问题，不能用同一个问答缓存互相覆盖 |
| 如何选入上下文 | 先按题和来源找出必须核对的依据、变化、反证和例外，再补相似历史。能放下时一次通读，超限就分批并复核跨批关系 | 外部候选可为空。精确依赖和反证不受相似度排名或返回条数限制，仍超限时显示未覆盖 |
| 什么时候重查 | `register_uses → invalidate_uses → locate_impact` 处理旧引用。另按新对象和时段检查新增成员是否改变原范围 | 过期内容仅供回看。撤销和修订持续生效，即使索引尚未更新 |
| 谁能把候选变成结论 | `publish_report` 校验版本、范围和覆盖。06 分别记录建议、实际决定、执行、效果与迟到反馈 | 检索命中、摘要刷新或恢复一个任务均不构成采纳、批准或执行 |

历史对照只返回候选。需要把别案观察用作本案证据时，先确认联系、固定原版本并登记纳入理由。人工反馈保留原文和修订。跨案方法另走复核，不能从一次办结直接生成有效经验。

## 还需要验证什么

[第二轮同主题双题](../../../../docs/operations/evidence/memory-scope-20261212-01/README.md)验证了同一来源按字段定向撤回和另一题持续变化时的独立题发布。整案有越题引用，分批综合有反证方向错误。首版保留上述技术选型，补充[逐题核验和压缩要求](memory-contract.md)。后续重点验证实际调查范围映射、连续收到与关联进度、长材料下能否展开关键反证，以及模型是否正确理解其方向。
