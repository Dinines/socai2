# Kafka OCSF 本批测试数据定向清理：源码审计与最小维护方案

日期：2026-11-29。所属 change：`complete-socai2-investigation-chain`。本文为源码/Schema 审计与实施建议，没有新增业务行为，不是可执行清理脚本或运行验收回执。

本轮先完成工作台/可见验收说明；本需求第 2/3 步脚本保持未交付。本次未读取运行配置、业务数据或运行报告，未连接数据库、Redis、Kafka、湖或模型；未实现清理、修改业务触发器、提交、部署或重启。本文不更新主 tasks/PROGRESS，也不据此宣称脚本可用。

## 1. 源码基线与结论

| 项目 | 固定基线与核对方式 |
| --- | --- |
| 已部署父版本的源码基线 | `d7e2e3d98d268ba6b068906b9dd13dfb27e28416`；按统筹指定的部署基线读取 Git 对象，本次不重新验证现场部署。 |
| 对应 server 子模块 | `git ls-tree` 核为 `42d04c9f5e92b1ca7ebfaca8a9c56074ec96ee36`。调查侧关键源码和迁移按此版本核对。 |
| 平台源码 | 使用父版本的 `git show` 对象；不把普通工作树 HEAD 当作现场。平台文件路径在本文以该提交为准。 |

**推荐实现管理员定向维护脚本，保留正常删除成功分支。** 普通业务连接不能删除不可变历史，不等于管理员维护不可行。最小路线是：冻结本批身份及关联清单，停止本批继续写入，排除混合及活动记录，在 PG 单事务内临时关闭明确列出的删除保护触发器，按清单删除，恢复触发器并核验后提交。应用的触发器定义、FK、CHECK、租户合同均不作永久修改。

**尚未证明的是具体删除语句在目标 PG 主版本和完整迁移上的成功路径。** 当前存在不可空的循环引用；不能仅按表名倒序删除，也不能把关闭历史触发器等同于已经解决 FK。本文第 8 节只安排一个本地直接验证步骤，验证通过后才进入脚本实施和交付。

## 2. 最小身份清单

清理单位是本批确实新增、且能够证明独占的记录集合，不是所有名称以 `lyc` 开头的数据。默认模式只生成预览计划；后续 `apply` 必须引用该计划及其摘要，在执行时重新核对。

| 清单类别 | 必须冻结的结构 |
| --- | --- |
| 环境 | 显式配置文件、预期 PG 数据库、湖数据库、Redis 实例与逻辑 DB、dispatcher namespace；不得从默认环境猜测目标。 |
| 来源 | `tenant_id`、完整且以 `lyc` 开头的接收 `source` / `connector_type`；另列湖 `source_namespace`、`mapping_version` 和必要连接器身份。各字段分别精确匹配。 |
| 原始身份 | 本次 OCSF `metadata.uid`；湖实际保存的 `event_id`、`source_event_id`、`source_version` 及定位字段；经过平台时保存 `ingest_id`、平台 event/occurrence/alert ID。 |
| 调查身份 | 已保存的 alert/material/incident/case/task/attempt/run/result/artifact 等 ID，以及可由这些 ID 严格证明归属的子记录。不能靠正文、主机名或时间窗推测身份。 |
| 新增证明 | 区分本批 `created` 与复用既有记录的 `duplicate`，保存投递前后身份对应关系。重投同 UID 不自动取得删除旧数据的范围。 |
| 计划约束 | 显式表/键允许清单、记录上限、行版本或结构摘要、关联集合摘要、预期触发器定义与启用状态。空清单、重复/冲突身份、计划漂移必须拒绝。 |

计划、备份及实际 ID 清单保存在受控本地文件；本文不存放数据值。执行状态可以报告结构化判定码，不能自动将记录正文、查询结果或实际清理清单发送到 Codex/GPT 服务。

两个容易误用的字段关系：

- `socai2.alerts`、`socai2.incidents` 的 `source_namespace` 由 `socai2_projection.STORE_NAMESPACE` 写为 `fusion.v1`。它不是测试来源。应联核 `alerts.connector_type`、`alert_materials.raw_json.source`、原 OCSF UID、`alert_source_refs` 和湖回执的精确身份。
- immutable v2 的 `source_subject_id` 从全局 `metadata.uid` 派生，不含租户。UID 与其他租户或来源冲突必须拒绝；不能仅因本次 tenant 相符就把相同 UID 的其他记录一起删除。

## 3. 清理范围及必须拒绝的情况

### 3.1 调查 PG

原生关系覆盖以下相互关联的记录。实施时只纳入实际命中的清单行；不因表在清单中就删除整表。

| 关联组 | 核对范围 |
| --- | --- |
| 告警输入及结论 | alerts、alert_materials、alert_source_refs、alert_objects、alert_assessments；包括最新材料、分诊、反馈及解释指针。 |
| 事件与 Case | incidents、incident_alerts、incident_diagnoses、cases、case_alerts、case_incidents、case_alert_exclusions；包括 active Case、续案 root/previous/receiving、当前 assessment/evidence 指针。 |
| 调查执行与结果 | runs、run_members、run_steps、artifacts、results、result_members；包括重试、比较、复用、输入/输出工件及结果继承关系。 |
| 人工交互与采用 | tasks/task_revisions、conversations/messages、case_assessments/sources/members、activities/activity_targets、comments、response_links。 |
| 调度与湖投递 | analysis_tasks/attempts/subject_state、lake_alert_receipts、lake_alert_deliveries、lake_alert_delivery_attempts。 |

不得把 FK 检查当作全部引用检查。`analysis_tasks.subject_type/subject_id`、请求 JSON、工件 `content_json/source_refs`、结果证据引用、风险元数据和冻结输入都有结构引用；冻结对象还可能以 ID 作为 JSON 对象键。只检查 `_id` 列或搜索文本中的 UUID 不充分。应限定已知 Schema 路径，未知结构或外部保留记录的引用列为范围冲突。

以下情况在写入前拒绝整批完整清理：

- 一个事件、Case、历史 Run/member 或结果包含非本批成员；续案链、采用来源、复用工件或比较结果连接到保留对象。不得删混合父对象、隐式解绑保留成员或补算其结论。
- 活动记录有混合 target；外部保留快照仍引用本批且没有已定义的保留语义；共享资产、用户、身份、租户、连接器或策略被纳入删除。
- 存在 accepted/waiting/running 调度任务、运行中的 attempt、未知执行/保存结果、未落库 completion receipt，或 pending/receiving/unknown 等未收口湖投递。仅 Redis 没有 running 提示不能证明无在途工作。
- 清单命中前批既有记录、身份不一致、引用集合发生变化、读取被权限/RLS 隐藏、实际 Schema/触发器与支持基线不一致。不能把“看不到”当“没有”。

### 3.2 平台 PG 的有限边界

部署父版本中，原生 `alerts`、`standard_event_records`、`alert_occurrences`、`event_detection_matches` 等没有调查租户或 `lyc` 来源列；必须通过本批冻结的 OCSF、ingest/event/occurrence/alert ID 证明归属。窗口检测可以把其他事件并入同一告警，且部分 `event_id` 是普通 UUID 而非 FK，需检查完整成员。

同版 `backend/src/spirithub/soc/ingestion.py` 会使用平台 alert ID 写入 `public.soc_alerts`，并保留 `enrichment_data.spirithub_projection`。此外有 `public.ingestion_receipts` 和 0055 导入的 `socai2` 业务 Schema。因此不能把原生表无租户的结论推广到全部平台表，也不能假定平台和调查库一定是同一个连接。

最小脚本只处理本批实际经过且已支持的投影关系。平台审计/hash chain、共享资产和配置保留；遇到额外审批、响应、知识或其他模块引用，输出明确的未覆盖边界，不继续枚举或自动扩大到整个平台。平台 0055 的初始 Schema 也不能替代实际目标的后续增量核对。

## 4. 管理员单事务维护方案

建议将后续工具的正常成功路径限定为以下顺序：

1. 默认只读预览，生成本批身份、关联集合、触发器及删数计划。所有组件的范围预检通过前不进行任何删除。
2. 运维先停止本批继续投递，并确认相应写入者和调度执行已收口。脚本不自动停止或重启共享服务；PG accepted/waiting 仍可被 dispatcher 补入队列，不能只删 Redis。
3. 开启 PG 事务，设置明确目标、租户与有界锁/语句时限；按固定顺序锁定涉及表，再锁定计划行并复核身份、引用、版本和状态。保存受控一致性备份。
4. 校验触发器定义、所属表及启用状态符合允许清单，仅临时关闭本次 DELETE 必须经过的历史保护触发器。保持 FK、CHECK、NOT NULL、租户谓词及 RLS 配置，不使用 `session_replication_role`，不使用 `DISABLE TRIGGER ALL/USER`，不删除或改写 FK。
5. 按冻结 ID 集合执行已通过本地验证的删除语句，核对逐表删除结果、外部引用及保留哨兵；不得隐式扩大集合使约束“通过”。
6. 在同一事务恢复触发器原启用状态，核对定义和状态、强制检查可延迟约束后提交。任何失败回滚整个事务；不在另一连接的 `finally` 中补恢复。提交结果未知时先只读核实，不盲目重试。

关闭触发器不是行级开关：该操作作用于整表，并取得 `SHARE ROW EXCLUSIVE` 锁。事务期间相关表的其他写入会等待，应选择短维护窗口、固定锁序和有界超时；不能宣传成“只锁本批行、不影响其他写入”。[PostgreSQL ALTER TABLE](https://www.postgresql.org/docs/17/sql-altertable.html)

### 4.1 最小触发器允许清单

| 触发器 | 表与作用 |
| --- | --- |
| `history_immutable` | alert_materials、alert_source_refs、alert_objects、alert_assessments、case_assessments、case_assessment_sources、case_assessment_members、artifacts、results、result_members、task_revisions、activities、activity_targets、response_links。 |
| `terminal_immutable` | run_steps、incident_diagnoses、messages；其 guard 对 DELETE 总是拒绝，不仅拒绝终态更新。 |
| `run_guard` | runs；禁止删除 Run 历史。 |
| `member_guard` | run_members；冻结成员集不能直接删除。 |
| `lake_receipt_immutable` | lake_alert_receipts；禁止 UPDATE/DELETE。 |
| `lake_delivery_guard` / `lake_delivery_attempt_guard` | 对应 delivery/attempt 表；禁止删除历史。 |

仅对实际涉及的表操作上述触发器。只处理 UPDATE 的身份保护、其他业务约束和内部 FK 触发器不需要因此关闭。实际出现未知触发器或状态时拒绝套用旧清单；平台其他不可变表不自动加入此允许清单。

### 4.2 循环 FK 的实现候选与限制

`tasks.current_revision_id` 非空并回指 `task_revisions`；完成态 Run 的 `input_artifact_id` 受 CHECK 约束，工件又引用 Run；还有最新指针、采用关系和续案引用。`SET CONSTRAINTS ALL DEFERRED` 不能使 `ON DELETE RESTRICT` 的检查延迟，随意清空指针也可能违反 CHECK/NOT NULL。[PostgreSQL CREATE TABLE](https://www.postgresql.org/docs/17/sql-createtable.html)

优先验证的候选是：把完整集合冻结到临时 ID 表，以**一个数据修改 WITH 语句、每张业务表一个 DELETE**删除本批相互引用的记录，最后汇总 RETURNING。业务 FK 保持有效；不通过临时伪造 Run 状态或修改保存正文绕开限制。该候选尚未执行证明，不能在交付文档中写成已支持。

WITH 子语句执行顺序不可依赖，也不能重复修改同一行；每张表仅删除一次，所有谓词只依赖冻结清单。原版迁移上的直接验证必须证明循环关系和触发器恢复均正确；若不能通过，应修正该实现步骤，不退回整表清空或跳过 FK。[PostgreSQL WITH](https://www.postgresql.org/docs/17/queries-with.html)

## 5. 保留接收回执作 tombstone 的评估

| 方案 | 结论 |
| --- | --- |
| 保留 `socai2.lake_alert_receipts`，删除告警/材料 | 当前不可直接成立。`alert_id`、`material_id` 非空，且有指向告警和材料的 FK；保留原回执会阻止删除。 |
| 保留 delivered delivery，清空其业务引用 | 当前有三元 FK、delivered 状态 CHECK 和不可变确认保护。清空引用或把状态改成 held 不能冒充维护清理，不采用。 |
| 保留平台 `ingestion_receipts` | 可保留其统计去重记录，但它不是 socai2 的接收防重门，不会阻止湖重新产生调查业务记录。 |
| 新建独立 tombstone | 需要新的持久化及 selection/receiver 识别行为，超出本次不改业务合同的最小维护方案，后置。 |

因此最小物理清理应一并处理本批业务、材料及对应的湖 receipt/delivery/attempt，并清理精确湖记录。保留外置维护计划、备份和清理回执，不制造业务材料壳。Kafka 历史仍保留，外部重新回放仍可能重新产生数据；不声称清理阻止了所有未来重放。后续测试使用新批次、新 UID，不重置 consumer offsets。

## 6. Redis、湖及跨存储结果

| 分量 | 最小操作与保留边界 |
| --- | --- |
| dispatcher FIFO | `{namespace}:{tenant}:task:{kind}`、`pending` 仅对本批 task ID 做 `LREM`，保留同键其他成员及顺序。 |
| running 提示 | running set 仅 `SREM` 本批 task；running:{kind} hash 仅在 subject 字段当前仍等于本批 task ID 时 `HDEL`。不得复用 `reset_hints()`，它会整键删除同租户提示。 |
| Fusion dedup/recovery | dedup 键须核值等于目标 alert ID；`aisoc:fusion:delivery:v1:{tenant}:{alert_id}` 须核快照身份，按精确键移除。 |
| Fusion correlation | correlation 索引与 incident 摘要只在整个事件属于本批、索引仍指向该事件时移除；共享实体可能使不同来源进入同一事件，禁止按前缀清空。 |
| 湖原件 | 使用实际保存位置和完整 tenant/source_namespace/mapping_version/connector_type/source_event_id/event_id/source_version 精确定位，不按时间窗口或 `LIKE lyc%` 删除。读取最新逻辑行和删除本批物理重复行的口径须一致，确认 mutation 完成后再报成功。 |
| Kafka | 不删除共享 Topic、消息范围或 consumer offsets。旧 reset-kafka 工具不属于本次可复用路径。 |

该版本独立 lake delivery 入口只装配 Deduplicator/Correlator/FusionEngine；不因通用 Fusion 包存在其他缓存/模块就扩大清理。启用其他入口、知识同步或外部索引时，必须在计划中说明实际命中的独立分量；未覆盖时不能报全流程清理完成。

PG、Redis、湖和平台可能不是同一事务边界。各组件写入前先完成完整范围预检，执行后分别保存确认回执；中途失败保留暂停状态及已完成记录，核实后只续做未确认部分。不能宣称跨存储原子成功，也不能在 PG 拒删后先清掉缓存或原件。

## 7. 复用范围与暂未覆盖边界

- 可复用源码中的 source identity/projection 算法、AnalysisQueues 键构造、公开迁移，以及现有 lake receiver/delivery、dispatcher 测试的有效替身和夹具。
- 历史 `test-data-reset-20261116-01/reset-pg.py`、`reset-lake.py` 使用 TRUNCATE；reset-redis 使用整键 UNLINK；reset-kafka 使用 delete-records。可以参考其私密备份意识，不能直接复用删除入口或历史清单。
- 尚未实现身份清单加载器、关联/JSON 检查器、删除语句、触发器恢复及跨存储执行回执；没有真实 PG 验证结果。
- 暂未覆盖全平台独立模块、共享资产/身份变更、知识向量清理、附件文件删除、审计链重写、Kafka 历史擦除和自动恢复写入。发现这些关联时明确列为本批范围阻断，不编造“已清理”。

源码索引：

- [V1 Schema 与保护触发器](../../../services/api/migrations/123_socai2_page_data_model.sql)、[当前 Run guard](../../../services/api/migrations/135_socai2_run_escalation_decision.sql)。
- [分析生命周期](../../../services/api/migrations/128_socai2_analysis_lifecycle.sql)、[Case 续案与排除关系](../../../services/api/migrations/129_socai2_case_allocation.sql)。
- [湖接收回执](../../../services/api/migrations/130_socai2_lake_alert_receipts.sql)、[投递与尝试](../../../services/api/migrations/131_socai2_lake_alert_deliveries.sql)。
- [来源投影](../../../services/fusion/app/services/socai2_projection.py)、[接收器](../../../services/fusion/app/services/lake_alert_receiver.py)、[身份选择](../../../services/fusion/app/services/lake_alert_selection.py)。
- [队列键及成员操作](../../../services/api/app/socai2/analysis_dispatch_redis.py)、[PG 补队条件](../../../services/api/app/socai2/analysis_dispatch_store.py)、[独立 delivery 装配](../../../services/fusion/app/workers/lake_alert_delivery.py)。
- 平台固定 Git 对象：`d7e2e3d98d268ba6b068906b9dd13dfb27e28416:backend/src/spirithub/db/models.py`、`backend/src/spirithub/db/ingestion.py`、`backend/src/spirithub/soc/ingestion.py`，及 `backend/alembic/versions/0039_soc_schema.py`、`0044_ingestion_receipts.py`、`0055_soc_business.py` 与其同版 SQL 资产。路径不表示普通工作树当前内容。

## 8. 后续仅推进一项：既有本地测试环境的最小删除可行性验证

保留用户“不建额外库”的约束。在统筹安排下一步时，复用已明确且获准的本地测试环境，核对其 PG 主版本和已加载的原迁移约束与待验证版本一致；保留既有数据，不重新初始化或覆盖该环境。若没有现成且范围明确的环境，或原迁移约束不具备，仅记录这项实测前置缺口，不擅自建库、迁移或清空数据。

前置具备后，仅在该既有测试环境的已授权范围内，以纯合成数据构造一个有完成态 Run/材料/工件、Case 人工 task/revision 循环及湖回执的完整纯测试集合，并放入同租户非本批、其他租户和混合成员哨兵。只验证上文“明确触发器允许清单 + 单事务单语句删除候选”，不连接部署环境、Kafka、Redis 或模型。

通过证据必须同时包含：纯测试集合真实删除成功；全部 FK/CHECK 仍有效；允许清单中的触发器定义/启用状态恢复；混合/活动或计划漂移在写入前拒绝；关闭触发器后注入一次失败，证明数据及触发器状态均回滚；保留哨兵前后相同。保留结构化测试结果，数据留本批受控夹具，不以模拟器结果替代真实 PG 约束验证。

这一项通过后，再由统筹安排脚本实施范围；本审计不提前勾选脚本交付、现场 apply 或全流程清理验收。
