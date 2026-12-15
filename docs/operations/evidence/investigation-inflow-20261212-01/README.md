# 在办事件新增告警后，原题如何变化

2026-12-12 · [本步范围](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/incident-inflow.md) · 合成输入（本机留存 `fixture.py`） · 用例验证（本机留存 `probe.py`） · 离线复核（本机留存 `review.py`）

**本机 PostgreSQL 16 的 26 项检查通过。** 同一案件保留两道有旧答的问题。第一道询问全案，第二道限定原告警。事件新增一条低优先级告警后，全案题暂停显示当前答，原答仍可按旧序号读取。限定题保留原答和题版。是否构成反证仍需核查。

| 操作 | 独立连接读回 |
| --- | --- |
| 通过 `CaseService.create_case` 选择事件，再用 `change_members` 移出一条告警 | 事件仍有该成员，案件保留排除记录。两次跟随均未将其带回 |
| 人工 `follow_incident`，重送同一请求，再以新操作号跟随同一事件 | 新批只记录实际入案成员。保留原处理人、缺口和下一步。重送返回原回执，无新增时记忆序号不变 |
| 用旧题版或已标待核的新题版提交旧轮答案 | 分别被版本冲突和待核批次拦截。按更早序号回查原答及第一批待核状态均与当时相同 |
| 服务身份 `follow_current(automatic=False)`，同一批新增两条告警 | 一批只增加一个题版。缺原件的一条保留空材料号和空版号。再次检查无新增，迟开的旧轮全案题也保留两批待核 |
| 在记忆工件插入后主动抛出测试异常 | 同一事务回滚。另建连接核对成员、案件版本、原件、工件、活动与任务等表，均与跟随前一致。核清回滚后原请求可成功提交 |

离线复核按操作号逐一比对实际入案成员、历史排除项、案范围版、活动回执、记忆工件摘要和材料版本。两批新增成员明细只含告警号、材料号及版号。建案时原生登记的初始任务保持未执行，跟随未增加任务或调查运行。

## 复核和复跑

在原验证机仓库根目录执行。Python 命令只读本机原档。启动脚本（本机留存 `run.sh`）另建独立目录和 Docker Compose 项目，使用回环临时库（本机留存 `../memory-selection-20261212-01/baseline/compose.yaml`）、[原生 V1 初始化](../../../../deploy/database/init_socai2_v1.sql)、[既有增量](../../../../services/api/migrations/) 128、129、132–136 和[本机分配、任务与风险配置](../../../../deploy/local-investigation/)。本轮退出后已复查本项目没有残余容器或网络。

```bash
E=docs/operations/evidence/investigation-inflow-20261212-01
L=.local/validation/investigation-inflow-20261212-01
.local/conda-envs/socai2/bin/python -B "$E/review.py" "$L/run.tmn3ILXC"
bash "$E/run.sh"
```

告警、事件关联和旧轮冻结快照由验证程序在隔离库内合成。服务身份调用使用正式跟随函数，并只提供它所需的服务和策略。未运行调度器、模型或 `automatic=True` 的事件诊断资格检查，未验证生产入流、容量续案、自动解除待核或跨案传播。
