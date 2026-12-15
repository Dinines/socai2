# 06 · 本机 dispatcher 题级历史可选装配

2026-12-13 · [装配范围](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/memory-context.md#交给-06-的装配边界) · [操作与回退](../../../../deploy/local-investigation/product/dispatcher/README.md#可选的题级历史参考)

**离线装配通过，常驻站未切换。** 本步验证 Compose 文件选择、实际容器读回和执行器工厂。前步的[隔离合成召回](README.md#隔离实测)独立记录。两项均不能证明在用 dispatcher 已加载历史来源。

## 交付

- [本机准备工具](../../../../deploy/local-investigation/product/dispatcher/prepare.py#L70)增加 `--history-config`。无选项时沿用原取材文件及关闭历史的选择。按[私密选择示例](../../../../deploy/local-investigation/product/dispatcher/history.example.toml)显式准备时，取材副本只变更 `use_history`，专用原生知识文件与按需提供的向量密钥各自只读挂载。保留共享知识选择，不开启同步。
- [基线核对和替换](../../../../deploy/local-investigation/product/dispatcher/prepare.py#L257)核验末项原覆盖与既有生成内容、原只读挂载及完整渲染差异。在已安装记忆覆盖的情形，新文件替换最后一项，旧文件留存可恢复。没有在原覆盖上再追加一套取材挂载。
- [断网探针](../../../../deploy/local-investigation/product/dispatcher/probe.py#L28)以原非特权用户校验文件读取、指纹、历史用途、同步关闭、容器端点与可选密钥。沿用真实 A/I/Case 执行器工厂和 `task_memory_runtime`，核过共用会话、LangGraph 适配器、取材配置及完整策略快照。容器只读，网络为 `none`，无写目录和业务入口。

## 验证

实施前已通过 `openspec validate complete-socai2-investigation-chain --strict --no-interactive`。本机 [3 项定向用例](../../../../deploy/local-investigation/product/dispatcher/test_dispatcher_history.py) 及 Ruff 检查通过。另用仓库独立部署模板和原取材基线，在本批私密目录生成离线副本。站点标签、在用容器元数据及原策略对照使用离线输入，原策略指纹从该副本完整加载计算，未执行现场 `docker exec`。真实 Compose 渲染和缓存镜像的断网工厂结果如下。

| 检查 | 结果 |
| --- | --- |
| 无专用选择 | 原取材关闭，原环境、原只读挂载、真实工厂和策略核对通过。 |
| 从已有记忆覆盖切换选择 | 仅替换取材源并增加专用历史环境项及只读挂载。用户、镜像、其他配置、策略和其他服务保持一致。目标路径唯一，恢复原文件列表后渲染与基线完全一致。 |
| 原共享知识配置已存在并指定向量密钥 | 共享选择保持不变。额外密钥文件与容器绝对路径匹配，非特权用户可读，密钥正文不进入覆盖或环境。 |
| 输入不完整或冲突 | 缺少文件、密钥未绑定、覆盖既有挂载、原记忆只读挂载漂移、取材容量变化、开启同步均被拒绝。 |
| 容器读取不符 | 准备后仅改变历史文件空白，原字节指纹不符时停止。误选容器回环地址时停止。两项均在断网容器复核。 |

按独立项目标签核过本批探针容器、网络和卷均无残留。仅保留本机 `.local/validation/investigation-v2-history-runtime-20261213-01/` 下的私密输入与检查记录。未修改站点文件或原选择，未执行 Compose 切换或重载，未启动调度、获取锁、读取业务库、访问队列、Qdrant、嵌入或生成服务。未验证现场标签及挂载、本机服务连通或实际集合可用性，未涉及 Kafka 周期验收。
