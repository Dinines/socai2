# 第 3 步之三 · 已引用的告警原件换版

## 目标和边界

一条已入案告警再次收到原件，告警号不变，调查可能没有新成员。需要让依赖被改字段的原答及时暂停使用，保留当时的引用和原因。同一条告警的另一字段仍可核对且值、类型和证据角色未变时，依赖它的题维持原答。已核过的新增成员即使原判断为无关，核查字段也要纳入比对。

本步仅处理在办案已登记的有效引用，包括当前答案正反依据和仍有效的逐成员核查。只比较已引用字段，未引用新事实的语义影响、新一轮采纳替代版、成员移动、跨案扩散、整案报告及结案复查后续单验。已结案和没有 V2 记忆的案不追加。无新模型、迁移、告警合同或调度配置，不把整个调查放进一次分析。

## 调用和保留内容

1. [Fusion 写入](../../../../services/fusion/app/services/socai2_sink.py#L105)按原告警身份追加原件、更新当前指针。重送的结果枚举无法区分换版。调查在现有到期检查和执行前共用 `refresh_current`，先独立事务核查版本，再按既有 `follow_current` 处理新成员。与事件诊断资格、是否有新成员、是否决定派发分析任务分开。非到期、过自动期或无注册的案仍受既有调度边界限制。
2. 在案锁内读已提交记忆，按告警号排序对实际依赖的指针取共享锁。只在指针变动时展开对应告警的原版及至当前的各版，按原件版号核对已存规范路径。只要中间一版出现被改字段，即使后来恢复，也需复核。缺版、字段不可用或不能核实则保守暂停直接依赖。保留第一处差异的版本、路径与原因，原字段值不进记忆。
3. `MaterialRevision` 同一案同次扫描一条变更，记录真实服务身份、序号、时间及 `changes[]`。每项含 `previous: BoundField, material_id, revision, reason`。一项能影响多个问题，每道题只推进一次。`apply_change` 重算受影响题，`CaseMemory.material_revisions` 和题上 `pending_revision_sequences` 指回变更。核查字段被改还要退回对应批次。保留未变批次、原题、缺口、分配和旧答序号。原有人工更正和成员新增独立记账。
4. 旧轮人工出答落库前在锁内再核对原引用和要写入的字段，跨轮答沿用案版与原件指针校验。命中变更时禁止旧答恢复当前状态，重送原成功操作保持原回执。读接口只读案内已提交时点，不在查询中创建变更。新版本被接收和调查完成本次检查之间可能存在延迟。[替代版复核](replacement.md)须证明已查新版和待核批次，漏项保留待核。

## 验证安排

先做 OpenSpec 严格校验，再并行接线、编写定向单测和隔离库验证，单独绘制[记忆进度图](../investigation-memory-progress.svg)。检查共享字段、同件不同字段、类型变化、无法核实、两次换版、字段恢复、已核无关依据、重复和旧答迟交。合成告警优先用真实 Fusion 接收和换版，在独立 PostgreSQL 中经调查服务检查、提交和跨连接读回，比较换版前后历史、原件和其他题，保留[非私密验收记录](../../../../docs/operations/evidence/investigation-revision-20261212-01/README.md)。定向复核读写和保留边界，不以服务启动或有工件判定已验。

## 已实现的接口和读回

| 调用和返回 | 行为 |
| --- | --- |
| [refresh_current](../../../../services/api/app/socai2/case_update_scanner.py#L28) (`executor, tenant_id, case_id, *, automatic`) → 原有分配回执列表 | [已到期且符合检查条件](../../../../services/api/app/socai2/case_update_scanner.py#L93)和[调查执行前](../../../../services/api/app/socai2/analysis_case_executor.py#L131)共用。先检查原件，再走事件新成员跟随。两次事务分开，避免持有告警锁再去锁事件。无新分配时同样可以完成换版检查 |
| [refresh_revisions](../../../../services/api/app/socai2/investigation_memory_store.py#L243) (`store, case_id, actor`) → 案级变更或无写入 | 读取当前答复和有效核查引用，按案锁下的时点计算。只在存在受影响字段时追加 `source_snapshot`。使用服务身份，不代填分析员意见 |
| [find_revisions](../../../../services/api/app/socai2/investigation_revision.py#L94) → [compare_versions](../../../../services/api/app/socai2/investigation_revision.py#L48) | 比较实际引用版与现行指针。若不同，按告警逐版读取原件，区分缺失、空值、布尔、整数、数值和文本。`changed` 表示可核对的差异，`unavailable` 表示原件链或字段不可核验。查到第一处差异即记录。未变字段继续引用原版，之后可能再次读取同一版本链，未实现独立的扫描游标 |
| [prepare_revision](../../../../services/api/app/socai2/investigation_memory.py#L130) → [apply_change](../../../../services/api/app/socai2/investigation_memory.py#L461) | 校验旧引用有效且影响集合一致。按案内序号读回 `material_revisions` 与 `pending_revision_sequences`。`source_refs` 仅保留当时已绑定的旧字段及角色，新原件指针仅供待核。人工更正仍走 `correction_sequences` |
| [write_memory](../../../../services/api/app/socai2/investigation_memory_store.py#L338) | 变更已入原件库、尚未检查时，普通迟交报 `memory_material_changed`，跨轮提交报 `memory_recheck_material`。变更已入记忆后，旧题版报 `memory_version_conflict`，用新题版但未核替代版报 `memory_revision_pending` |

## 本机验收

[17 项新增测试](../../../../services/api/tests/test_socai2_investigation_revision.py)与六份相关用例合计 99 项通过。包含原件中途改动后恢复、类型和角色变化、缺版、已核无关字段、跨题依赖、历史回放与重复拦截。此前固定的历史字段不会因为最新指针改变而重写。

[隔离 PostgreSQL 16 最终批](../../../../docs/operations/evidence/investigation-revision-20261212-01/README.md)使用真实 Fusion 持久化入口和合成材料，34 项通过。首轮发现 SQLAlchemy 行映射被当作字段不可用，同一原件未变字段也误退回。支持通用映射后另批复验。独立复核还指出未核新版原件不能直接标为原始观察，已收窄工件引用并从原生表和读取接口验证。旧失败记录未改。

工作区根目录直接复验定向测试。

```bash
PYTHONPATH=services/api:. .local/conda-envs/socai2/bin/python -B -m pytest -q --tb=no --disable-warnings -p no:cacheprovider services/api/tests/test_socai2_{investigation_memory,investigation_inflow,investigation_recheck,investigation_revision,investigation_catalog,case_question_continuation,case_material_coverage}.py
```

本轮实际调用 `refresh_current(automatic=False)`，没有启动常驻调度、消息消费、模型或真实处置。后续[替代版人工复答](replacement.md)已在原题明确接续的新轮中比对原始引用、变更位置、现行替代版及逐项核查结果。只有新依据可定位且没有遗漏待核变化时才允许更新。旧答继续按原序号读取。
