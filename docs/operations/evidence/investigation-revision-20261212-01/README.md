# 原件换版后，只暂停依赖变化字段的题答

2026-12-12 · [本步合同](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/material-revision.md) · 合成旧轮（本机留存 `seed.py`） · Fusion 写入（本机留存 `deliver.py`） · 调查验证（本机留存 `revision.py`）

**最终轮隔离 PostgreSQL 16 的 34 项检查通过。** 换版没有新增案件成员。正式检查入口一次登记两个变化字段，暂停使用它们的两道题，另一道只引用同一原件未变字段的题保留原答。

| 时点 | 直接读回结果 |
| --- | --- |
| 换版前 | 先后两批新告警已在新轮人工复核。第二批核对的字段虽标为无关，仍保留核查依据 |
| 重新投递 | 原告警一个字段改变，另一字段保持。第二批告警的核查字段先改再恢复。三份新版本均保留，原样重送没有多写版本 |
| 新版已提交、尚未检查 | 只读接口仍返回上次记忆。普通写答返回 `memory_material_changed`，跨轮提交返回 `memory_recheck_material`，均无新增写入 |
| `refresh_current(automatic=False)` | 两个字段均定位到首次出现差异的版本。共享字段影响两题，每题只推进一版。第二批退回待核，第一批已核记录、分配和下一步保留 |
| 旧答迟交、重复检查与历史 | 旧版和当前题版借旧输入重提分别返回 `memory_version_conflict`、`memory_revision_pending`。已成功的请求原样重放仍得原回执。重复检查无新增，三个历史时点完整读回 |
| 原生工件与 `read_artifact` | `source_refs` 只包含已绑定旧原件的字段路径和原角色。替代版定位保留在 `changes` 中，没有把整份新原件标为已核观察 |

## 证据和边界

首次和后续材料均通过 [Socai2AlertSink.persist](../../../../services/fusion/app/services/socai2_sink.py) 写入。换版和同版重发都可返回 `DUPLICATE`，因此另外核对原生材料表、最新指针和版本。调查侧沿用跨轮冻结（本机留存 `../investigation-recheck-20261212-01/recheck.py`）和[事件跟随](../investigation-inflow-20261212-01/README.md)，通过[执行前检查入口](../../../../services/api/app/socai2/case_update_scanner.py)主动刷新。原件提交与记忆刷新是两笔事务，期间存在可观察的延迟。

首轮 `run.NmEAPQPD` 发现数据库行映射被误判为字段不可用，导致未变字段关联的题也暂停。保留失败原档。[读取逻辑](../../../../services/api/app/socai2/investigation_revision.py)支持映射后，`run.DDaQDnYr` 通过当时 32 项检查。收窄换版工件引用后，另起 `run.Otxc3HNV` 增加两项引用检查，以该轮为准。三轮临时容器和网络均已清理并复查。

输入与人工答复均为合成。未经过消息队列或完整 Fusion 决策链，未启动周期调度、执行分析任务或调用模型。只验证已引用字段变化的识别和暂停，未验替代版复核解除、跨案传播及未引用新事实的语义影响。

## 复核与复跑

在仓库根目录执行。Python 命令只读最终轮本机存档（本机留存 `review.py`）。启动脚本（本机留存 `run.sh`）使用回环临时库（本机留存 `../memory-selection-20261212-01/baseline/compose.yaml`）、原生 V1 表和增量 128、129、132–136，在独立项目及目录中复跑。Fusion 和调查服务分别在两个本地 Python 进程加载，访问同一临时库。

```bash
E=docs/operations/evidence/investigation-revision-20261212-01
L=.local/validation/investigation-revision-20261212-01
.local/conda-envs/socai2/bin/python -B "$E/review.py" "$L/run.Otxc3HNV"
bash "$E/run.sh"
```
