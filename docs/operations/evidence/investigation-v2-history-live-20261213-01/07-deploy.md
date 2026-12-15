# 07 · 本机常驻调查启用题级跨案参考

2026-12-13 · [同轮合同](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/memory-context.md#常驻调查同轮取用跨案参考) · [06 准入](06-ready.md) · [装配说明](../../../../deploy/local-investigation/product/dispatcher/README.md#可选的题级历史参考)

**本机单一 dispatcher 已定向切换，运行装配通过。** 与历史相关的业务证据另按本批任务核对。没有改调查 HTTP、业务策略、现有案件、排期或索引。

## 切换及读回

1. 实施前对原 change 严格校验通过。对照前批已验证进程，核原容器、命令、策略、生命周期、唯一实例持锁、Redis 队列、在途索引、回执目录和只读数据库。切换前再次核对无在途尝试、未完成任务或下一轮询内到期的事件和调查。
2. 逐字节保留 06 指定的取材、历史、密钥、清单文件，验证原租户授权、文件指纹与代码指纹。用[原工具](../../../../deploy/local-investigation/product/dispatcher/prepare.py)及显式 `--history-config` 生成本批覆盖。真实工厂与原策略断网核验通过。独立向量服务、嵌入模型、集合配置和清单元数据相符。没有重建索引或打开共享知识同步。
3. 从运行标签取得项目、工作目录、环境文件及有序 Compose 文件。只替换最后一层记忆覆盖，保留前序文件。比对渲染结果后仅对 dispatcher 执行 `up -d --no-deps --no-build --pull never dispatcher`，保留原镜像、原挂载来源、重启策略与事件 4 小时、调查 6 小时的调度间隔。取材配置只将 `use_history` 打开，按 `alert_reference` 挂载专用历史文件、清单和密钥，均只读。
4. 核新实例与原项目其他容器的身份及启动时间，只有 dispatcher 更换。实查新进程命令、配置路径、持锁、数据库及 Redis 连接。容器内复核受信工厂、同一会话来源、LangGraph 工作流、模型配置解析、原三份策略资产及完整策略一致。核新进程启动时点与本批源码指纹、清单授权、共享知识配置未变。未另起活动消费者。

进程文件读写计数未能证明跨轮询活动。沿用[上批核验](../investigation-v2-periodic-live-20261213-01/07-deploy.md)，按运行进程持有的连接只读匹配数据库会话，核到连接匹配、跨过首个调度间隔且仍有近期活动。没有采集查询正文。此项只证调度活动，跨案参考实际进入模型须按同轮请求另核。

## 复用和回退

本机受控目录为 `.local/validation/investigation-v2-history-live-20261213-01/dispatcher/`。保留 `history.toml`、`compose.dispatcher.history.json`、`compose-plan.json` 及切换前后核验。常驻复用沿用计划中的 `project`、`kit`、`environment_file` 和完整有序 `candidate_files`，末层只用本批新覆盖。仅启动基础层或旧记忆覆盖会漏掉这次选择。原有站点文件未改写。

如后续获准回退，先复核原文件指纹、单实例、锁、回执、队列、无在途及临近调度，再按同一项目、目录和环境文件改用 `original_files`，仍只定向更新 dispatcher。复核恢复原取材、历史入口关闭、策略与调度不变、其他服务未重建。若已有本批在途任务或执行未知，先只读定位。本次未执行回退。
