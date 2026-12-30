# 01 · 事件诊断的入选依据和下一轮调查取材

2026-12-29 · 主会话本机验收通过。仅覆盖 [R1a](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/alert-investigation-implementation-20261229.md#1先做哪一步) 的诊断输入、任务、发布、时效和下一轮调查取材。未发布，未迁移。实际分支为 `codex/case-workspace-advice`，起点为 `4c2b0e1c5` 加已有工作树，以实施前源码快照比对本步差异。独立会话 01 实现，主会话回查源码和数据库，两条只读审阅分别检查下游与页面。

**业务边界。** [已明确的更新流程](../../../design/alert-investigation-refactor-20261229.md#更新流程)要求原警只接收一次。隔离测试构造不同材料版本是为了识别现有多版本历史对旧判断的影响。通用 Fusion 入口尚能接纳同身份异文，本步没有切换入口，也没有增加改警和再次分诊功能。接入切换须独立证明重投不重派、异文只留冲突、新身份正常入组。

## 实际检查

| 检查 | 结果与边界 |
|---|---|
| 修改前对照 | 在隔离库用实施前源码显式调用原有未被 pytest 发现的辅助流程。普通读取仍能复用已选材料改变前的旧诊断。修改后直接读取该批原版快照，无需重写或补齐旧件。另核原优先和分批入口 3 项通过 |
| 新写和旧读 | [比较](../../../../services/api/app/socai2/incident_inputs.py)按告警身份稳定排序，所有入选者都带材料身份与修订。先核原版摘要、原件和任务归属，再从冻结成员恢复对照项。可证同料的旧判断保留，缺件或未知版本不能作为有效依据 |
| 调度与停止 | [执行器](../../../../services/api/app/socai2/analysis_incident_executor.py)核普通检查、周期检查、明确重跑、停止与容量变化，最终冻结再次取输入。无变化不新增执行。旧输入缺件不能自行解除停止。未选变化单独核全量目录。首诊累计和活动策略沿用已有约束 |
| 发布与读回 | [发布](../../../../services/api/app/socai2/stage_results.py)保存原答后再核输入。迟到结果不占当前指针、不提风险。历史发布指针和适用性分开读，过期建议可按原版回看，不能继续取操作 |
| 案件 | [新一轮取材](../../../../services/api/app/socai2/case_incident_material.py)先验证诊断所有入选成员，含案外成员，再取本案交集。活动策略允许的案件能先接收成员。已冻结案件的发布、采用、引用时效留到 02 |

## 主会话复验

隔离 PostgreSQL 16 使用本机回环、临时内存卷、仓库 `init_socai2_current.sql`。模型及外部查询使用测试替身。真实数据库承担输入、处理、保存与读回。测试以各自新租户运行。原版对照仅重读先前冻结记录。无真实模型、站点、处置或端到端 Kafka 测试。

| 主验收集合 | 通过 | 方法 |
|---|---:|---|
| 可直接发现的数据库用例 | 23 | [材料、原版和跟随](../../../../services/api/tests/test_socai2_activity_follow_material_pg.py)、[活动更新](../../../../services/api/tests/test_socai2_activity_flow_pg.py)、[优先](../../../../services/api/tests/test_socai2_incident_priority_pg.py)、[分批](../../../../services/api/tests/test_socai2_incident_batch_execution_pg.py)。分开运行手动、周期、低于限额、超限、反馈不变、案外成员、发布前变化及最后冻结前变化 |
| 原版独立读回 | 2 | 原版实际写入的数据与当前材料直接对照，核摘要、SQL 时效、应用时效、历史页、判变字段。仅在内存构造缺失修订、重复、越界、身份冲突、辅助版未知及空值等反例 |
| 建议与容量 | 4 | 通过本机连接适配调用 [建议用例](../../../../services/api/tests/test_socai2_response_advice_incident_pg.py)中当前与历史、分批、换版 3 项。使用独立读写会话，核实际任务绑定。[容量检查](../../../../services/api/tests/test_socai2_analysis_task_times_pg.py)另 1 项用进程内 HTTP 读回新旧任务。未验正式站配置与网络 |
| 离线定向 | 132 | 见下方测试集合，覆盖局部材料、任务调度、风险、建议、跟随、原诊断详情、选择及来源约束 |

主验收合计为 **29 项隔离数据库与 132 项离线**，未叠加基线、实施方运行或中途复测。原有辅助测试的非空时间字段、建议任务绑定和离线替身已按真实合同修正。首次读旧件的 SQL 列名冲突、缺少任务绑定以及辅助协议校验分叉已修复并复测。执行时需同时将 `services/api`、`services` 加入模块路径。Ruff 在 `services/api` 下检查本步 20 个文件通过，根目录显式设置相同源码根亦通过。临时容器已移除，容器、网络和卷集合与起点一致。

**单列未通过项。** [旧全量合同比较](../../../../services/api/tests/test_socai2_http_boundary.py#L685)在实施前后均失败。路径无差异，差异只涉及 [20s](../case-classification-20261229-01/README.md) 已移除的 `CaseDataUpdate.due_at`、`CasePageData.due_at`、`CaseView.due_at`。协作会话已核实归属。使用实施前快照和本步代码分别生成完整 OpenAPI，按键排序后完全一致。未修改历史合同或恢复字段。旧测试口径待对应步骤同步。本步没有进行浏览器实测。

### 可重复运行的仓库入口

从仓库根目录运行。`PG_PROFILE` 须由操作者指定为新建的隔离 PostgreSQL 16 配置绝对路径。保留原有数据库隔离检查。其余 6 项主审适配和实施前快照仅在本机受控批次中留存。

```sh
export PYTHONPATH="$PWD/services/api:$PWD/services"
export SOCAI2_INCIDENT_PRIORITY_PG="$PG_PROFILE" SOCAI2_INCIDENT_BATCH_PG="$PG_PROFILE" SOCAI2_ACTIVITY_FLOW_PG="$PG_PROFILE"
.local/conda-envs/socai2/bin/python -m pytest -q --tb=no services/api/tests/test_socai2_{activity_follow_material_pg,activity_flow_pg,incident_priority_pg,incident_batch_execution_pg}.py
.local/conda-envs/socai2/bin/python -m pytest -q --tb=no services/api/tests/test_socai2_{incident_terminal_material,incident_priority,stage_results,analysis_dispatch,subject_risk,activity_follow,incident_read_http,incident_failure_material,case_incident_scope,response_advice_sources,activity_trigger}.py services/api/tests/test_socai2_incident_saved_diagnosis.py
```
