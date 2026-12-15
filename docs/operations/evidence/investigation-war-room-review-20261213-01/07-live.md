# 07 · 原 dispatcher 定向重载

2026-12-14 · [第七步第 5 小步](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/implementation-plan.md#第七步人工改判回迁与本机验收)通过，**可交 03**。已按 [05 迁移](05-migration.md)、[原生加载](05-live.md)、[05 项目复验](05-project.md)和 [06 回应取材复验](../investigation-v2-reply-memory-20261213-01/06-project.md)核对版本。实施前与收尾时 OpenSpec 严格校验通过。

## 依赖与版本

- [调查读模型](../../../../services/api/app/socai2/case_reader.py#L274)查询整张 `CaseAssessments` 映射。[C1](../../../../services/api/app/socai2/baseline_context.py#L118)以 SQL 读取当前判断。[调查收尾](../../../../services/api/app/socai2/baseline_store.py#L537)调用库内自动采用函数。三处都需要与增量 137 配套。dispatcher 既有只读目录挂载已覆盖 [ORM 源码](../../../../services/api/app/models/socai2.py#L455)，无需增加单文件挂载。
- 重启前后均从同一容器的解释器核对导入，实际路径和文件指纹与回迁清单相符。核过 05 的 7 个运行模块、06 的 13 个运行模块，以及项目内两组变更的整体清单。读模型、采用入口、调查存储引用同一 ORM 表。两列分别映射为可空文本和 UUID，前版关联含租户和案件。
- 按原站只读连接核实目标库、两列类型、可空无默认值、同租户同案前版外键和人工判断约束。[库内函数体](../../../../services/api/migrations/137_socai2_human_assessment.sql#L47)与 137 逐字一致，含原时间保护和人工来源保护。迁移登记沿用 05 的核验记录，本步没有执行迁移或调用自动采用函数。

## 单实例切换和调度读回

| 时点 | 实际核对 |
| --- | --- |
| 切换前 | 原 dispatcher 唯一实例、持锁进程、运行连接正常。两次检查均无在途尝试、排队任务、运行索引、待落回执或下一轮询前到期扫描。原 Compose 解析结果、挂载、镜像、启动命令和重启策略与[原站选择](../investigation-v2-history-live-20261213-01/07-deploy.md)一致。 |
| 定向重载 | 记录受控意图，按已核定的原容器身份仅执行一次定向重启，等待其正常退出。容器未重建，启动时间更新且晚于本次回迁文件。运行配置、镜像、挂载和同项目其他容器身份、启动时间及运行状态均保持一致。 |
| 启动后 | 新进程单实例持原锁，使用原命令和指定配置，数据库与 Redis 均有活动连接。独立只读导入核过原 A、I、Case 执行器工厂、任务记忆、LangGraph、历史来源清单及策略指纹。保留原 32 KiB 取材、受控历史、原模型额度、单槽、事件 4 小时和调查 6 小时周期。 |
| 自然轮询后 | 按新进程的连接核到后续轮询活动，复核持续持锁、队列、运行索引和回执目录均正常。从切换前最后一次空闲检查至复查，没有新增业务任务、尝试或轮次，未增加消费者。 |

## 06 取材与未验项

已核 [C1 冻结回应](../../../../services/api/app/socai2/baseline_store.py#L285)、[C3](../../../../services/api/app/socai2/case_model_boundary.py#L153)、[题级取材](../../../../services/api/app/socai2/investigation_context_packets.py#L266)、[分包投影](../../../../services/api/app/socai2/investigation_batch_projection.py#L396) 和 [C6](../../../../services/api/app/socai2/case_followup_input.py#L982) 的回迁版本。加载依据为新进程启动时点、原锁与连接、相同挂载内的独立导入及工厂核验。没有发起业务、登录、调用模型、人工检查、重发旧批或写入旧案。真实回应进入下一轮、真实新 AI 结果保护和页面人工改判仍需各自实证。

本批私密目录 `07/` 保留版本指纹、重启意图、回执和首轮及后续调度复核。保留原站选择，复查仅用读路径。不得用本次重启意图重复发起重启。
