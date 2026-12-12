# P1-03 手动移动前核对实际接收案

2026-12-12 本机隔离 PostgreSQL 与业务 HTTP 验收通过。对应[移动设计](../../../../openspec/changes/schedule-streaming-investigation-updates/investigation-audit-p1-20261212.md#p1-03-移动前核对实际接收案)。

## 本步改动

[移动用例](../../../../services/api/app/socai2/case_relations.py)沿用既有重放、根案锁、双方版本和成员归属校验。移出前读取已锁定的目标根案，若实际接收案就是源案，整批拒绝。事务持有根锁直到分配结束，移出不会修改接收指针。[移动接口](../../../../services/api/investigation_http/external_routes/cases.py)补充 HTTP 422 和 `case_move_requires_different_target` 的含义，沿用现有错误结构。

## 验证方法和结论

实施前执行 `openspec validate schedule-streaming-investigation-updates --strict --no-interactive` 通过。使用独立批次和新租户。通过业务 ASGI 应用发起 HTTP 请求，写入与只读核对分别使用隔离库的写入和只读角色。测试使用合成告警，按专用测试配置触发容量续建。当前判断来自测试原生表，核对其适用范围和时效标记前后一致。未生成调查快照。

| 核对项 | 验收状态 |
| --- | --- |
| 修前核心调用顺序和 HTTP 反例 | 复现。间接移回源案会先移出又加回，并给出成功回执 |
| 修后显式同案、间接同案单条、批量、满额和重复拒绝 | 通过。移出前整批拒绝，HTTP 错误含 `detail.code`、`detail.message`、`detail.context` |
| 拒绝前后双方 GET 和数据库比对 | 通过。成员、排除、版本、业务更新时间、当前判断、接收指针、续建、活动回执和任务均无变化 |
| 同串合法移动和容量续建 | 通过。实际接收案变化后可通过旧案移动，已拒绝操作没有成功回执。核实每项唯一归属、排除解除及后继初始任务 |
| 跨串部分已有归属 | 通过。已有归属不重占容量，源案保留排除，核实移出与实际分配、双方保存的回执 |
| 双方版本分别过期、同键不同意图、实际接收案已结案 | 通过。保持既有冲突语义，后续分配失败整笔回滚 |
| 成功后改变接收指针再重放 | 通过。原回执不变，未新增活动或任务 |
| 路由 OpenAPI、改动文件 Ruff、Git 差异空白检查 | 通过 |

直接测试入口为[移出前顺序断言](../../../../services/api/tests/test_socai2_case_relations.py)的 `test_move_checks_locked_receiver_before_removal` 与[隔离库 HTTP 检查](../../../../services/api/tests/test_socai2_case_allocation_http_pg.py)的 `run_move_effective_target(writer, reader, tenant, actor, record)`。后者要求独立租户和用户、明确的分配和任务配置及私有记录回调。增加初始任务核验时曾把受理误判为排队等待，已按正式回执的任务状态校正断言，另用新租户完整复验。修前、过程和最终记录分开保留于本机受控目录 `.local/validation/p1-03-move-20261212-01/`。

## 边界

仅涵盖手动移动。P2-06 的纯移除条件另记，当前成员替换即使只移除也会进入分配与接收案校验，本步未作调整。未变更自动跟随，未启动调度、调用模型、发布或推送。验收使用进程内 HTTP，未验证现场网关。
