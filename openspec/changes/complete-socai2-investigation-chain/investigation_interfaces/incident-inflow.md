# 第 3 步之一 · 在办事件带来新告警

## 本轮要交付的行为

分析员已把事件升级为调查，并在案内留下业务问题。事件后续又纳入告警时，先让接收案知道有材料未核。即使新告警评分很低、没有被任何旧答引用，也要让可能受影响的题停止显示旧答作为当前答。未涉及的限定题继续使用原答。分数、规则名和文本相似度均不决定新材料是否构成反证，须后续核查。

范围仅限 `case_relations.follow` 的在办事件跟随，含执行前和自动扫描共用的落案位置。沿用现有事件资格检查、显式排除、容量续案、人工首次升级和旧回执。首次建案、新建续案、手工关联或移动、移除、更正原件、历史补录、独立阈值升级均不在本步。旧案没有 V2 问题时不补造记忆。本步不调用模型、不增加调度任务、不变更 HTTP、告警字段或表结构。

## 调用与保存

1. `CaseService.follow_incident` 或 `case_update_scanner.follow_current` 进入 `case_relations.follow`。重放检查、锁和资格检查沿用原流程。`Allocator.allocate → receipt` 在原事务给出每案实际新增成员、案范围版和是否新建。只看 `allocations[*].added_alert_ids`，不把事件内所有成员或最终接收案当作变更。
2. 记录原回执前调用 `append_incident_inflow(store, receipt, incident_id, actor)`。逐案 `read_memory`，跳过新建、无新增、无 V2 留题。只按本案实际新增 ID 读取告警原件指针及同源版号，缺原件留空。`IncidentInflow` 按案、操作、事件去重，一批一序号，保存 `operation_key, incident_id, scope_revision, added[{alert_id, material_id, revision}], sequence, recorded_at` 和人或服务身份。不拷贝原件、评分、摘要。沿用 `source_snapshot`、案级顺序、校验和原跟随回执，任一写入失败整笔回滚。
3. `prepare_inflow → _affected` 计算该时点影响集合。全案题纳入新增，明确圈定告警的题只看 ID 交集，限定对象尚无法凭原件指针排除时保守待核。选择与分数无关。`apply_change` 重放时重算集合。每题每批增加一个内容版，记录 `pending_inflow_sequences` 指向 `CaseMemory.inflows`，旧答转历史，保留原题、分配、缺口和下一步。新到材料不撤销旧字段，不自动推断良恶。
4. `CaseService.read_investigation_memory(tenant_id, case_id, sequence=...)` 能同时回读旧序号及新状态。已记录的批次中若有旧冻结全案题未覆盖的成员，迟开该题也保留待核。拒绝过期内容版和借旧轮回答消除待核。新一轮须[按批次核对并提交人工复核结果](recheck.md)才能解除当前待核，直接改派不改变核查状态。无跨案自动继承。

## 验证顺序和证据

先按 [OpenSpec 增量](../specs/socai2-investigation-data/spec.md) 严格校验，再并行实施服务接线、独立单测和隔离库验证脚本。定向测试覆盖两题不同范围、低分同等待遇、重复与多批、未答、旧答迟交、服务身份和非法历史。隔离 PostgreSQL 用合成原生关联和实际跟随入口，核对显式排除、入案增量、原答前后、重放和未涉及题。只在检查成功后登记 [证据目录](../../../../docs/operations/evidence/investigation-inflow-20261212-01/README.md)，注明实际入口与未验范围。图与接口说明同步更新。后续仍须处理材料换版、离案、跨题依赖、完整提交位置与重检，不据本步核销第 3 步。

## 本步接线与验收

| 位置 | 本次实现的边界 |
| --- | --- |
| [跟随入口](../../../../services/api/app/socai2/case_relations.py#L174) → [案内追加](../../../../services/api/app/socai2/investigation_memory_store.py#L216) | 沿用同一个事务、跟随操作号与分配回执。工件号由案号、跟随标记、操作号及事件号确定。服务身份与人工身份互斥，原人工命令仍要求用户身份 |
| [影响判定](../../../../services/api/app/socai2/investigation_memory.py#L126) → [按序重放](../../../../services/api/app/socai2/investigation_memory.py#L461) | 逐题判断时只使用原题的范围和新增成员号。重放校验连续序号、影响集合和操作身份。历史不查询当前告警。读回待核批次时按序号连接 `pending_inflow_sequences → inflows[].sequence` |
| [人工出答](../../../../services/api/app/socai2/investigation_memory.py#L236) | 旧题版报 `memory_version_conflict`，题版虽新但仍有未核批次时，原轮答复报 `memory_inflow_pending`。改派走独立分配版，保留题干、历史与待核批次 |

**适用范围。** [默认业务题](../../../../services/api/app/socai2/baseline_context.py#L342)共用全案范围，因此新增时均待核。若原轮已经明确圈定告警，才可以用成员交集排除影响。限定对象缺可比信息时保守待核。当前没有语义相关性判定。无 V2 留题期间的旧批次不追补，迟开题保护只覆盖案内已记录的新增。无可关联原件的成员保留空指针，有指针同样需要独立核对原件状态、适用范围和内容。

**本机验证。** [四项新增单测](../../../../services/api/tests/test_socai2_investigation_inflow.py)连同目录、人工记忆、原题续查和材料覆盖合计 58 项通过。[隔离 PostgreSQL 16](../../../../docs/operations/evidence/investigation-inflow-20261212-01/README.md)完成 26 项检查和原档复核。实际走通人工跟随与执行前服务跟随 `automatic=False`，包括一批多条、低优先级、缺原件、排除、旧答迟交和写入后整体回滚。本批未运行调度器，未调用模型或刷新站点。本步另由未参与实现者只读核对，未发现阻断，保留上述默认范围和指针边界。整个 change 的结束审计仍待后续。

复验命令在仓库根目录执行。

```bash
PYTHONPATH=services/api:. .local/conda-envs/socai2/bin/python -B -m pytest -q --tb=no --disable-warnings -p no:cacheprovider services/api/tests/test_socai2_{investigation_memory,investigation_inflow,investigation_catalog,case_question_continuation,case_material_coverage}.py
```

**[自动跟随补验](../../../../docs/operations/evidence/investigation-inflow-auto-20261212-01/README.md)** 另外 18 项检查及离线复核通过。对同一新增成员直接调用 `follow_current(automatic=True)`，无诊断终结回执时不分配。网关替身拒绝输入、任务失败并且本地尝试已经终结时，项目现行资格检查通过，实际入案并记录待核。没有产生可采用的诊断结论。首轮验证脚本误将失败工件视为发起调用，保留原记录，按未派发和无原答修正检查后另批通过。两批均已清理临时资源。没有启动周期调度，也没有启用按阈值建案。

## 后续复核入口

同案全案题的[人工复核](recheck.md)已在本机验证。下表列出该入口的检查项，自动判定和自动补证仍属后续设计。

[原题选择](../../../../services/api/app/socai2/case_question_continuation.py#L10)与[新轮冻结](../../../../services/api/app/socai2/baseline_store.py#L277)能证明指定了原题和目标题。要解除待核，还要能回查每批新增材料的实际核查结果。

| 提交的内容 | 服务端核对 | 不能解除待核的情形 |
| --- | --- | --- |
| `question_id, expected_version` | 在案锁内取原轮、原题路径、范围、命题和待核序号 | 已有后到材料、题版变化或跨案 |
| `run_id, context_artifact_id, target_question_id` | 重读新一轮冻结输入的 `update_context.question_continuation`，逐项比对原题和目标业务题 | 缺明确接续关系、指向覆盖项、只靠同名或顺序猜测 |
| 待核序号与逐成员引用 | 服务端按批次展开，按原件号、版号、原题要求和新题范围比对 | 漏批、漏成员、缺原件、换版无替代依据或对象时间范围无法核实 |
| 按成员的核查结果、字段依据、答案和剩余缺口 | 区分已核支持、已核反证、无关及尚缺。保留原题版本和实际引用的新轮，按同一序号回读 | 仅新轮成功、仅有成员清单或把查询失败当查空 |

[隔离库及定向检查](recheck.md#本步验收)核对了原题更新与旧时点、漏批、并发新增和范围不符。原有 `WriteAnswer` 不承担跨轮复核。
