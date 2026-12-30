# 09　事件首次诊断与普通新增累计

2026-12-29，R4b 的第一个交付步骤通过本机专项验收。实施会话负责服务端、SQL 和仓内用例，主会话独立建库、通过业务入口验证、复现差异并回验修正。按[实施设计 §1.11](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/alert-investigation-implementation-20261229.md#L162)和[任务](../../../../openspec/changes/complete-socai2-investigation-chain/tasks.md)执行。第 10 步的在途合并、结束后补查和发布资格仍待实施。

## 业务读回

| 输入与操作 | 直接观察到的处理与结果 |
|---|---|
| Fusion 接收新警，或由 API 首次登记事件诊断 | 保留归属和首次任务的原顺序。在受理事务中按任务保存首批告警、材料、分诊任务引用、时间和原因。重放不创建第二份，后续普通成员不扩充首批或重置时间。告警仍只做首次分诊。 |
| 开启等待，首批尚未全部就绪 | 诊断已受理。候选查询在分页前排除尚未到时的任务，直接领取及开始执行也会复核。等待不占用模型槽位，不记尝试或退避。真实 Redis 单槽队列中，先执行分诊，再诊断一次。 |
| 首批就绪、分诊失败终止、成员移出、达到原截止或满足紧急条件 | 首批每项已有可用结果、对应任务结束或已移出原范围时可提前放行。紧急与到期可独立放行。缺分诊时按现有原件冻结输入，保留缺失状态。关闭、空事件、过期仍检查资格。重试不重新等待。 |
| 已有事件连续收到普通新警，活动策略已开启 | 用首个尚未处理的有效新增确定累计截止。按当前归属、材料匹配 08 的成员新增时间，历史关系缺回执才取当前关联时间。迟收、重复扫描、重建和继续新增都不推后。达到阈值、出现适用反证或到期后重新检查，无需等待再来一条告警。手工检查与重跑保持独立。 |
| 已结束首诊后，分诊和人工反馈晚到 | 比对已冻结与本次入选的判断、反馈和可见证据。有实质变化才触发相应复查。等价重签、无效分诊或只有来源与时间变化不反复调度。未入选的变化保留记录与待核状态。未改写旧轮，未直接派发整案。 |

### 主验发现并回验的两个问题

1. 同一会话结果先反转再恢复，历史中仍有反向结果时，重复的最新结果也可能被判为强反证。现按当前有效归属和可比材料选择最近的同会话前序成员。两次实际反转均触发，随后同向重复按普通新增处理。
2. 超出选材上限的成员晚到分诊后，原比较会产生多余重诊。现分开保留全部变化目录和诊断实际入选的内容。活动策略开关两种情况下都验证了未入选项不触发空跑、已入选的有效变化可触发复查。

## 接入与存储

- 顺序为 144 后执行 [145 增量迁移](../../../../services/api/migrations/145_socai2_incident_initial_wait.sql)，升级入口见 [incident_initial_wait.sql](../../../../deploy/database/incident_initial_wait.sql)。先升级库再启动新版服务。新表 `socai2.incident_initial_waits` 记录首批和放行依据，旧任务没有记录就不补写。已接入安装、角色、验证、发布及离线清单。
- [生命周期配置](../../../../deploy/local-investigation/analysis-tasks.json)中 `incident_initial_wait_seconds` 为 0 或旧配置缺项时关闭等待。正整数启用，受自动窗口、检查间隔和调度时限约束。`incident_initial_urgent_severities` 取成员正式严重性或事件人工定级，空列表关闭紧急例外。普通新增累计继续使用既有事件活动策略及其 `max_wait_seconds` 和阈值。
- 在 `/api/v1/socai2` 下，`GET /incidents/{subject_id}/analysis-tasks/{task_id}` 的可选 `initial_wait` 含首批 `first_batch`、原截止 `deadline_at`、最早计划放行 `ready_at` 及 `reason_code`。无记录时省略，实际执行仍看尝试。原因包括 `disabled`、`awaiting_triage`、`triage_ready`、`triage_terminal`、`scope_changed`、`urgent`、`deadline`。
- `GET /incidents/{subject_id}/updates` 用 `items[].deadline_at` 表示当前匹配、待核成员的累计截止，`next_check_at` 表示主体下次调度检查。两种等待时间均不代表事件办理期限。
- 主要入口见 [派发](../../../../services/api/app/socai2/analysis_dispatch_store.py)、[事件检查](../../../../services/api/app/socai2/analysis_incident_executor.py)、[累计决策](../../../../services/api/app/socai2/investigation_activity_trigger_store.py)、[活动选材](../../../../services/api/app/socai2/investigation_activity_store.py)和[变化读取](../../../../services/api/app/socai2/change_reader.py)。

## 主验记录

本机批次 `r4b-20261229-145448`。采用隔离 PostgreSQL 16、Redis、Fusion 真实接入代码、调度与执行服务、ASGI 和读写角色。测试使用独立构造的输入，模型和外部查询为替身。时点边界用受控时钟，并另验实际等待后无新通知的唤醒。各组范围有重叠，分列记录。

| 验证 | 结果 |
|---|---|
| 主会话独立业务用例 | 32 项通过。覆盖上述正反路径、原截止前及临界、队列竞争、实际冻结、尝试次数、覆盖与读回。首次联调有测试准备错误，修正测试后重新执行。 |
| 08 变化接收及旧库升级 | 143 先升 144 再升 145，旧任务、案件快照保留，未补造历史回执，1 项通过。另从已有 144 记录的隔离库升级并重复执行 145，逐项核对原变化及目标、事件与案件接口、旧任务和首诊表，连同 08 回归共 17 项通过。初次复用 143 的空历史断言在 144 库失败，已按两种真实前提分开重验。 |
| 服务端定向回归 | 233 项通过、4 项既有失败。包含[首诊](../../../../services/api/tests/test_socai2_incident_initial_wait_pg.py)、[累计](../../../../services/api/tests/test_socai2_incident_accumulation_pg.py)、任务、活动、事件、归属、变化接收及相关案件接口。修正既有活动快照用例缺少租户上下文的测试准备后，相关 3 项已通过。 |
| Fusion、安装发布和离线 | Fusion 归属入口 7 项通过，库安装与部署清单 79 项通过，离线相关 12 项通过。隔离库新装、升级和角色验证通过。 |
| 对外合同与静态检查 | 与 09 开始前相比，98 条路径完全一致。310 个既有定义保留原字段，仅任务详情新增可选字段和两个配套类型。Ruff、变更空白、文档链接和 OpenSpec 严格校验通过。 |

改动前快照定向对照为 162 项通过、4 项失败。最终失败用例与其逐项一致，未修改旧基准来消除差异。

- `test_socai2_case_submission_http.py` 的 check 和 rerun 两项，旧断言与传入的 `request_payload` 不一致。
- `test_socai2_http_boundary.py` 一项，旧基准中的 `due_at` 与当前三个案件类型存在差异，前后差异一致。
- `test_socai2_war_room_task_pg.py` 一项，定向调查后的委派版本反馈与用例预期的 `checked` 不一致。

测试结束后已定向移除本批两个临时实例，容器、网络和卷清单与开始前一致。未改前端页面、未进行浏览器联调、真实模型质量评测、整包镜像发布或 21 切换。仍保留上述既有失败，第 09 步专项通过不代表整个 change 收口。
