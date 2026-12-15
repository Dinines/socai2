# 06 · 只有新增回应时的到期检查

**隔离实库通过。** 整案判断和已答原题分别只增加一条回应，保存及原周期到点均未新增调查、尝试或模型调用。下一次增加独立有效的人工任务反馈后，原扫描器正常登记周期调查。现有实现满足[本步要求](../../../../openspec/changes/complete-socai2-investigation-chain/specs/socai2-investigation-data/spec.md#scenario-保存回应后无其他业务变化)，未改生产代码。

## 如何验证

- 实施前 `openspec validate complete-socai2-investigation-chain --strict --no-interactive` 通过。原有回应读写、输入变化判断、无变化扫描定向测试共 26 项通过。新增[隔离实库检查](../../../../services/api/tests/test_socai2_war_room_replies_periodic_pg.py#L112)通过 Ruff 检查和格式检查。
- 使用本批独立的 PostgreSQL 16 和 Redis。空库先通过 V1 初始化，再应用 127–136。两个目标各用独立租户、队列及两位同租户身份。用原生建案任务、准备和 C1 冻结建立基线。既有整案结果为通过发布接口保存的合成夹具，原题通过记忆写入口登记、答复。没有生成模型参与。
- 用 `run_checks` 分别核 `assessment` 和 `question`。取原登记的 `next_check_at` 作为本次隔离调度时钟，调用 [AnalysisDispatcher.tick](../../../../services/api/app/socai2/analysis_dispatcher.py#L263) 和 [check_updates](../../../../services/api/app/socai2/case_update_scanner.py#L105)。扫描、业务输入比较、任务登记和数据库读写均走原实现。执行入口设拦截断言，两个场景都未到达。

| 判据 | 整案回应 | 原题回应 |
| --- | --- | --- |
| 保存后两位使用者读回原文、作者、时间、对象和版本一致 | 通过 | 通过 |
| 到期前符合扫描资格，实际加载输入，无扫描异常，到期时间按原间隔递进 | 通过 | 通过 |
| 保存及到期后没有新任务、尝试、Run、步骤或工件，无人工任务反馈冒入 | 通过 | 通过 |
| 当前判断及历史、原题版本、有效答复、War Room 和回应读回保持一致 | 通过 | 通过 |
| 后续单独完成带有效范围和来源的人工任务，输入变化，扫描登记一项受信的 `periodic/check`，可受理 | 通过 | 通过 |

## 边界

正向对照止于扫描登记、来源证明和受理条件核对，未执行新调查。未验证新告警归并、常驻站自然到期、回应进入下一轮 C1、C3、题级与 C6 的真实请求或模型判断。该步不能核销[回应进入下一次实际调查](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/task-memory.md#人工回应与各次实际输入)。

仅本批临时容器及网络已移除，复查无残留，运行实例数恢复。私密资料限本批 `.local/validation/investigation-v2-reply-memory-20261213-01/06/`。未更改常驻服务、表、配置和时钟。
