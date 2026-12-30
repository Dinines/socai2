# 08 变化接收、断点续读与实际核查

2026-12-29 · [本步范围与直接检查](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/alert-investigation-implementation-20261229.md#L149) · [任务](../../../../openspec/changes/complete-socai2-investigation-chain/tasks.md) · [更新流程](../../../design/alert-investigation-refactor-20261229.md#更新流程)

独立实施会话完成代码和仓内用例。主会话用独立数据库、业务调用和断言验收。结论限本机，未发布到 21。首次等待、新警累计和后续跟随策略仍按后续步骤验收。

## 一次变化怎样到达页面

1. Fusion 落库、纠正事件归属、案件成员增减、有效分诊和人工反馈、事件诊断、人工任务实质反馈、正式案件判断，都由[迁移 144](../../../../services/api/migrations/144_socai2_change_events.sql)在原业务事务内记录。告警原件不改，不重派分诊。纠正归属分别登记迁出、迁入和实际接收案。只改标签或委托标题不计入判断变化。
2. `change_streams` 通过租户内的事务行锁分配位置，源记录写入 `change_events`，目标和主体内序号写入 `change_targets`。主体内序号仅在当前主体内有意义。某个来源没有当前消费者的目标时，可以通过该来源位置，不生成虚构收件。
3. [现有事件与案件扫描器](../../../../services/api/app/socai2/change_stream.py)各自按配置取一页。每个目标的 `change_receipts` 和消费者的 `change_offsets` 在同一事务提交。单个主体检查异常保留重试位置和原因，其他主体继续。已排队任务复用原任务，在途任务保留后到变化。单警新判断影响已用依据时提示复核，不因此直接派发整案调查。
4. [任务与核查](../../../../services/api/app/socai2/change_work.py)用 `work_changes` 关联任务、尝试、Run、冻结序号、选材与证明。进入队列、被选中和实际核查分别记录。事件核诊断成员覆盖，案件核实际读过并已分析的结果成员及对应引用。未选、失败、未知、仍待复核、冻结后到达的变化不计入该轮已核。本地中断保留原尝试记录，按原 Run 核对实际状态，未知期间不自动重派。

## 两个只读查询

[路由](../../../../services/api/investigation_http/external_routes/updates.py) · [返回结构](../../../../services/api/investigation_http/change_contracts.py) · [查询实现](../../../../services/api/app/socai2/change_reader.py)

| 入口 | 页面如何使用 |
|---|---|
| `GET /api/v1/socai2/incidents/{subject_id}/updates` | 看成员或判断的变化来源与版本、收件和检查进度、选材及已核情况。`target_case_ids` 是拟接收或受影响的案件，成员是否已入案看 `receiving_case_ids`。|
| `GET /api/v1/socai2/cases/{subject_id}/update-status` | 当前判断、输入时效与全案核查状态独立展示。变化明细可定位人工任务及修订，分析任务另列。无正式判断不造结论。|

两者均支持 `limit`、`cursor`、`change_id`、`run_id`。按主体内变化序号倒序，游标绑定租户、主体、筛选及观察版本。游标失效后从首页刷新。筛选只限定明细和本次覆盖统计，不更改全案核查状态。无可核数据时，覆盖统计中的未知值保留空值。读取不推进消费位置，也不派发工作。

页面分别展示 `received`、`processed`、`selected`、`verified`、`pending`，用 `reason_code` 和 `next_action` 解释下一步。分批接收可能晚于执行，按实际回执展示。工作明细保留 `task_state`、`attempt_outcome`、`run_state` 和 `execution_state`，中断后查到已完成的 Run 仍须有对应证明才算已核。

## 主验结果

本机隔离 PostgreSQL 16 批次 `r4a-20261229-143026`。保留切换前快照，使用独立库复验空库安装、143 带数据升级与重复迁移。使用真实 Fusion 写入代码、ASGI HTTP、调度和数据库，模型、查询外部来源与部分异常使用测试替身。验证程序对不同结果的处理，未评估真实模型正文。未接入线上消费、真实模型或前端浏览器。没有修改页面或旧批次数据。本批容器已移除，容器、网络、卷清单恢复到批前状态。

| 验收组 | 实际结果 |
|---|---|
| 独立业务断言 | 24 项通过。包括慢提交与回滚、并发收件、断点重放、无目标页、同序号不同主体、读写角色与租户隔离、单主体失败及恢复、迁出迁入、跟随前后实际入案、在途新增及改判、局部选材、未核和失败、未知及丢失完成回执、人工任务完成与结果修改及撤回、分页与筛选、旧库不补造历史。|
| 仓内定向复验 | 162 项通过，4 项既有失败。覆盖主体被占锁后的跳过和续检、[变化测试](../../../../services/api/tests/test_socai2_changes_pg.py)、归属、任务、活动、事件、案件、人工委托及 HTTP 边界。|
| 安装和发布检查 | [数据库安装](../../../../deploy/database/test_reader_install.py)及[调查交付清单](../../../../deploy/aisoc21/test_investigation_release.py) 76 项通过。离线配置与处理包检查 12 项通过。未实际发布。|
| 兼容性与静态检查 | 与实施前独立导出的 OpenAPI 对照，原 96 条路径和 303 个结构零变更，新增 2 条路径和 7 个结构。OpenSpec 严格校验、改动文件 Ruff、Python 编译和空白检查通过。|

**问题与复验。** 初验发现已有排队任务跳过了活动决策记录、按轮次筛选改变了全案核查状态，两处都在本步修正并复验。初验期间清单早于对应文件、主验配置错配及测试替身本身返回待核的试验，均在修正后分开复验，不累加早期通过数。

**保留的 4 项失败。** 改前源码和改后分别复现。案件提交 `check`、`rerun` 的两个旧断言未计入内部已有空 `request_payload`，HTTP 受理成功。历史 HTTP 基准仍要求三处案件 `due_at`，与改前差异相同。人工委托测试在核题后期望 `checked` 的断言失败，改前源码配 143 库也失败。人工任务反馈的变化接收已单验，核题状态问题仍需后续处理。保留原失败，不据本步结果宣称整条调查流程通过。
