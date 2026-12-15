# 05 · 原生 HTTP 定向加载及同案读回

2026-12-14 · [第七步第 4 小步](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/implementation-plan.md#第七步人工改判回迁与本机验收)通过。**本机原生 HTTP 可交 07。** 部署前和收尾时 OpenSpec 严格校验通过。

## 本次更新

- 在当前工作树复核[项目实测版](05-project.md)、[已提交的 137](05-migration.md)、原站读写连接、身份与办理人映射。库内登记、约束和保护函数符合实测版。原案与迁移后只读基线一致。切换前核过请求、在途任务和锁状态。
- 按[原生装配说明](../../../../deploy/local-investigation/product/native/README.md#启用人工整案研判)，沿用两份配置与办理人叠加文件，定向执行一次 Compose 更新，仅重建 `investigation-v2-http`。未拉取或构建镜像，未更新依赖。新增的唯一挂载为 `services/api/app/models/socai2.py` 到 `/app/app/models/socai2.py` 的只读 bind。原镜像、运行用户、命令、上下文、人员、旧挂载、端口、网络和重启策略保持一致。
- 核过新容器与服务启动时点、单进程解释器、工作目录、挂载实际文件与已验版指纹。容器内用服务同一解释器导入 ORM、详情、判断历史、系统收尾与路由，确认加载目标文件及两列映射、关联和检查约束。实际 HTTP 存活、就绪、OpenAPI 与旧版判断读取均通过。

## 原生 GET 核验

| 范围 | 结果 |
| --- | --- |
| 合同 | 对比切换前后实际 OpenAPI。唯一新增操作为 [POST 整案判断](../../../../docs/integration/case-human-assessment.openapi.json)。原 GET、回应、办理和显式采用保留。判断视图新增两个可空字段，详情字段说明同步。告警路径及递归引用的合同定义前后一致 |
| 判断与 AI | 案件详情、页面判断和判断历史均读回原版，人工判定和前版指针为空。原判断指针、版本、判定、正文与来源一致。按调查历史、指定轮次、结果详情及只读采用预览核同案同轮，任务终态与用量保持原记录 |
| 题答与回应 | 对照[原七笔办理](../investigation-war-room-actions-20261213-01/05-live.md)及原库。War Room 当前与办理前、各办理记忆序号按号可重读。原题、已确认答案、目录新题、分派及清空保留。回应按原目标、作者、时间、原文及换行核对，办理人和身份映射一致 |
| 只读收尾 | 原 reader 在只读事务中复核七笔回执、判断原件和来源、题答与回应、活动、执行任务、轮次、步骤及工件。与更新前同案基线一致，无新增业务写入、调查或模型记录。原站 HTTP、原库及 dispatcher 容器和启动时点均未变化 |

本批私密目录保留 `05-live-before.json`、`05-live-applied.json` 和 `05-live-after.json`，以新容器回执作为本批后续定位依据。未改平台或 Web，未发送业务 POST，未实际改判、显式采用或运行新一轮调查。07 仍须独立核原 dispatcher 的运行版本、在途条件及配置，原生 HTTP 通过不能证明 dispatcher 已加载新版。
