# War Room 首屏交接的服务验收

2026-12-12 · [首屏分工与数据合同](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/war-room-handover.md) · [服务入口](../../../../services/api/app/socai2/case_service.py#L336) · [共享投影](../../../../services/api/app/socai2/investigation_war_room.py#L227) · [合成测试](../../../../services/api/tests/test_socai2_investigation_war_room_handover.py)

当前业务变化和分派记录分别可查。单独换人不增加调查进展，未完成事项不依赖本段是否发生变化。答复方向逐次与同题上次正式答复对照，方向相同仍可能有新的理由、依据与限制。

## 直接结果

| 核对内容 | 结果 |
| --- | --- |
| 服务测试 | 原有 7 项、新增 3 项通过。涵盖五题先后顺序、无问题受影响的入案、共用反证撤回、只改派、同方向正文变更、连续复答、分题比较及跨区间回看 |
| 隔离 PostgreSQL 16 | 27 项检查通过。恢复[上轮 War Room 合成导出](../investigation-war-room-20261212-01/README.md)及其分派历史，无需重新执行调查或分派。七个读取区间按原事件逐项核对，五份既有回执去除本轮新增字段后逐项一致 |
| 交接 | 业务变化和分派序号互斥并且合计覆盖整个区间。批次涉及多题时按题去重，改派不冲掉业务更新。复答前一次正式方向和序号可追到暂停之前。当前处理人及待跟进题与对应时点一致 |
| 只读 | 重复读取一致。恢复范围内的原记录和正式记忆未发生变化。比较没有新增模型调用、运行轮次、插件请求、任务或业务写入。预检与正式验收的临时容器及网络均已清理 |

## 复验说明

在仓库根目录，使用保留的本机合成导出、既有 Python 环境和 PostgreSQL 16 容器镜像运行 `bash docs/operations/evidence/investigation-handover-20261212-01/run.sh verify`。隔离脚本（本机留存 `run.sh`）只建立本批所需临时库，核对程序（本机留存 `verify.py`）从旧导出恢复后调用只读服务，再按原记忆变化核对。私有结果位于 `.local/validation/investigation-handover-20261212-01/`，预检 `run.XTjt9sMb`，正式批 `run.qEASOkAr`。分项检查见正式批 `checks.json`，不提交业务原件。

本批服务验收只说明同案已保存记录的交接投影。4177 的展示和浏览器检查另验。整案采用、影响判定、响应成效和报告发布均未据此认定。未部署至 21。
