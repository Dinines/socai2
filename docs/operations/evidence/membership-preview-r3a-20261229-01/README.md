# 05　R3a 告警归并只读对照

2026-12-29 · [实施设计 §1.7](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/alert-investigation-implementation-20261229.md) · [增量规格](../../../../openspec/changes/complete-socai2-investigation-chain/specs/socai2-investigation-data/spec.md) · [规则依据 §3](../../../design/alert-investigation-refactor-20261229.md#31-归并规则的执行顺序)

**结论**　本机只读对照通过。第 05 步完成，R3a 仍有第 06 步正式写入待做。原 Fusion 消费、缓存和正式归属逻辑保持原样。此次没有新建接口、数据库表或运行服务，没有重分已有告警。

## 怎样读取对照结果

先核同租户、同来源、同稳定身份的原件，再对新身份判断活动。旧身份的 `original` 分开给出首次材料、当前材料、首份 Fusion 决定、现归属和可用的接收回执。旧警遇到规则变化不重新选择事件。新警没有原决定时保持空值。

| action | 业务含义 | 检查位置 |
|---|---|---|
| `replay` | 稳定身份与首份内容一致。只改变投递元数据仍为重送 | 对照首次内容、首次归属和当前成员关系 |
| `conflict` | 同身份业务内容不同，来源声称新版也不能直接覆盖 | 查看首份材料与来件的内容标识，不重选归属 |
| `unverifiable` | 无法核实身份或已存原件 | 查看顶层原因及原记录问题，不能据此认定为新警 |
| `join` | 在本次已核范围内，仅一个合格事件且无其他强依据冲突 | 只有此时给出 `target_incident_id`。逐成员可查匹配路径、原材料、时差、排斥依据及结果变化 |
| `new_incident` | 未能证明可安全归入已有事件，建议单独处理 | 对照弱线索、强冲突、多个合格候选或时间等排除原因。若 `complete=false` 还需核候选截断或未能排除的缺失资料，不能当作已证实无关联 |

以上均为内存结果。不得据此修改前端的当前事件、成员计数、活动时间或关联案件。只有后续正式写入的决定才改变归属。

## 内部调用及配置

[只读入口](../../../../services/fusion/app/services/membership_preview/__init__.py)接收现有 Fusion `RawAlert`、明确的带时区接收时刻和 asyncpg 连接。新建查询使用可重复读只读事务，已有事务须满足只读且可重复读或可串行化。已绑定租户与来件不一致时拒绝。命中已存身份只读原记录。新身份按同一快照取候选后可以换规则多次计算。

```python
from app.services.membership_preview import (
    MembershipPolicy, capture_snapshot, decide_membership,
)

snapshot = await capture_snapshot(
    connection, incoming, received_at=received_at,
    blocked_incident_ids=blocked_incident_ids, candidate_limit=candidate_limit,
)
comparisons = [
    decide_membership(snapshot, MembershipPolicy.model_validate_json(path.read_bytes()))
    for path in policy_paths
]
```

- [配置合同](../../../../services/fusion/app/services/membership_preview/policy.py)要求指定 `rule_version`、`window_seconds`、`max_span_seconds`、`late_tolerance_seconds`、`max_members`、`outcome_policy` 与 `sources`。来源按租户、来源、连接器类型和 ID、湖命名空间匹配。每项 `trusted_fields` 仅标明该来源明确保证的路径。不得把本机用例的配置当作站点批准的规则。
- 按[实际观察](../../../../services/fusion/app/services/membership_preview/observations.py)核来源活动组、设备与进程实例、身份域与账号会话及有效期、检测规则与设备和活动的可信组合。各成员独立核对。IP、用户名、主机名、域名或战术只能提示相关。时间未知只允许契约明确声明组号不复用、无需时间的 `timeless_group` 例外。任一方报告了结果时，配置须信任对应的 `status_id` 路径且双方都能核实。`same_only` 保持结果一致，`allow_session_change` 仅可在有效期内的完整同会话放行结果变化。缺时不能抵消已知成员已超窗或超最大跨度的事实。
- 当前没有事件归并禁止表。显式禁止由调用方通过本次 `blocked_incident_ids` 传入，案件排除不替代事件禁止。当前[快照查询](../../../../services/fusion/app/services/membership_preview/snapshot.py)按租户读取事件及其完整成员，未设置上限会读该租户全部事件。可选上限以事件为单位，截断后不能建议归入。本机对照未接入逐警在线处理。
- [判断规则](../../../../services/fusion/app/services/membership_preview/decision.py)独立于当前 Redis 归并器。版本间比较须复用同一快照。不要把含原件的快照交给页面、模型或日志。可复跑的仓库用例见[直接测试](../../../../services/fusion/tests/test_membership_preview.py)，隔离库用例需显式传入 `SOCAI2_PREVIEW_TEST_PROFILE`。

## 主会话验收

使用第 05 步启动时工作树文件作为改前基准。独立实现会话和主验分库。主会话使用本机 PostgreSQL 16 的单独读账号，该账号没有超级用户、绕过行级安全或成员写权限。准备数据用现有 Fusion 持久化和初始任务登记，湖侧经适配器和原生接收事务写入，使用 Fusion 结果替身。未接真实 Kafka、Redis、模型和 21 环境。

| 项目 | 主验结果 |
|---|---|
| 旧决定与当前归属 | 先写两警一事件与三条首次任务，给旧警保留第二版材料。另将原成员移到其他事件再关闭目标。首份原文和传输元数据重投均保留原决定，业务异文拒绝覆盖。首次决定与当前关系可以分开核对 |
| 规则对照 | 同一快照下，唯一强依据可归入。缩短时间窗或改为不具备的可信字段时建议独立处理。反序输入结果相同。两项同强或不同强依据指向不同事件时保留歧义 |
| 时间与成员 | 活动间隔、总跨度、迟到容忍和会话起止分别核。缺时间不借接收时间，字段不跨成员拼接。同一事件一名成员有相反结果时，另一名成员不能绕开结果策略 |
| 来源与排除 | 其他租户不可见，不同来源域不能归并。已解决、禁止、满员和旧版不稳定身份的目标被单独排除。可接收目标材料损坏、候选截断时不证明唯一。已确认不合格的事件不妨碍独立合格事件 |
| 读取与副作用 | 独立连接并行提交后，同一快照不变，下一次读取可见新增记录。逐场景比较告警、事件、成员、材料、工件、任务、对象、来源、案件、执行轮和活动记录，未见对照写入。湖侧对照另核接收回执不变 |
| 前端依赖 | 对外 OpenAPI 与改前快照排序后逐字节一致，93 条路径、291 个数据结构。F04、F05 限服务端事件列表、详情、成员统计与历史空值，未做浏览器逐页验收 |

验收中修正了已绑定租户被临时切换、冲突强依据被误作唯一目标、相反结果被其他成员绕过、不具资格的旧指纹事件误挡其他匹配、同组缺时成员绕过已知时间限制。测试配置中的租户上下文及只追加原件的准备方式也已纠正，损坏材料在单独测试入库时构造。

本机主验 **249 项通过，无跳过**，包含 85 项独立对照、159 项 Fusion 直接测试及相关回归、5 项事件读取及成员统计测试。重复复测和实施侧结果不累加。本次合并运行有弃用警告，未影响断言。OpenSpec 严格校验、Ruff 和改动文件检查通过。私有批次 `.local/validation/r3a-20261229-132605/` 保存测试脚本、配置、改前快照及 `combined5.log`、`f04f05.log` 等日志，未纳入 Git。本批独立启动的 PostgreSQL 容器已移除，容器、网络及卷清单与开始前一致。
