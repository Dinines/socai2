# 知识文档示例目录

这里只保留两篇为仓库编写的公开演示文档，提供文件摆放和知识接入的起点，不是现场知识库，也不是已验证的事件结论。

| 文档 | 可用于演示的查询 |
| --- | --- |
| [调查证据的来源与状态](documents/evidence-status.md) | 怎样区分未查询、查空与查询失败？ |
| [服务连接问题的排查顺序](documents/service-connection.md) | 应用连不上依赖时先检查什么？ |

实际文档在仓库外单独交付；准备机临时材料可放已被 Git 忽略的 `.local/knowledge/`。不把完整知识库、现场原件、向量集合或模型权重复制到本目录。

导入前由操作者选择文件和租户，核对文件 SHA-256、知识 profile、embedding 模型/维度和目标集合。索引与调查查询使用同一明确的 profile。接入入口及验证范围见[现场指南](../../docs/operations/offline-deployment-steps.md#7-按需接知识库图数据库和-spirithub)与[知识交接](../../docs/investigation/case-knowledge-handoff.md)。

基础部署和配置生成不会自动导入这两篇示例；仓库不为示例文档增加业务特判。是否选用它们做导入验证由该次测试范围决定。
