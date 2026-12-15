# 06 · 冻结续轮原题的跨案历史只读核验

2026-12-13 · [周期续轮原记录](../investigation-v2-periodic-live-20261213-01/07-run.md#调查自然周期) · [专用来源与清单](06-read.md) · [按题检索合同](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/memory-context.md#06-专用历史来源)

**原周期任务运行时没有查询历史。** 本次在任务结束后，以原题冻结输入独立执行真实检索，取得可回核的跨案历史引用。查询状态为 `partial`，保留结果截断及适用条件冲突。有效历史项可在原材料包容量内作为参考附入，无容量递延。未将这次观察写回调查，也未交给生成模型。

| 核对项 | 只读结果 |
| --- | --- |
| 定位和版本 | 从周期批次 `second-locator.json` 按案、任务、轮次核已完成尝试、扫描登记、策略、[已存决定](../../../../services/api/app/socai2/investigation_task_budget.py#L191)、[已存取材](../../../../services/api/app/socai2/investigation_context.py#L256)及冻结 C1。与原批保留的快照、范围、成员、原题接续及版本绑定一致。 |
| 恢复原输入 | [按原取材序号读记忆](../../../../services/api/app/socai2/investigation_memory_store.py#L70)，复用 [select_questions、historical_answers 和 read_materials](../../../../services/api/app/socai2/investigation_context_inputs.py)。检索前核过必需题目、来源、材料字段和原缺口与保存的取材包一致。暂停前旧答仍为历史判断。 |
| 真实跨案检索 | 独立进程使用 03 容器版配置及 06 已验清单，原取材配置仅在进程内选择历史。调用 [ContextWork.recall](../../../../services/api/app/socai2/investigation_context_packets.py#L104) 和 [recall_history](../../../../services/api/app/socai2/investigation_context_history.py#L116)。核过每次查询使用冻结窗口起点、原回看窗、原阈值、候选与结果上限及查询预算，排除冻结全案成员。仅访问前批获准的合成历史来源，未将当前案加入索引。 |
| 原件与角色 | 真实本机嵌入及向量搜索完成。命中后按受信租户[回原库重建并检查适用性](../../../../services/api/app/socai2/investigation_alert_reference.py#L246)，核对点号、内容指纹、事件时间、材料、分诊与反馈版本。有效项均来自案外。按原题和匹配成员在内存组包，使用[原生投影](../../../../services/api/app/socai2/investigation_answer_review.py#L74)核对 `historical_reference` 未进入证据字段映射，必查材料和题目保持原样。 |
| 无写入 | PG 会话默认只读，事务为可重复读且强制只读。查询前后复核原决定、C1、取材快照和专属集合点引用一致。未启动消费者或生成分析，未写业务库、向量或调查工件，原任务和站点选择保持不变。临时容器已移除，同网络原服务核对通过。 |

实施前 OpenSpec 严格校验通过。独立私密脚本、文件绑定和核验回执仅在本批 `06-cross-read/` 目录留存。此次只证明该冻结输入可以取得部分有效历史参考，不说明原轮已用、常驻站已启用或参考对答案质量的影响。
