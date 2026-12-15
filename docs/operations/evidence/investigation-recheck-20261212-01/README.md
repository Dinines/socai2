# 跨轮人工复核 · 保留原题并解除已核批次

2026-12-12 · [本步合同](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/recheck.md) · 隔离库验证（本机留存 `recheck.py`） · 存档复核（本机留存 `review.py`）

**PostgreSQL 16 最终复验的 28 项检查通过。** 一道全案题收到两批新告警，原答暂停。分析员核对两批后，可以解除待核并保留“证据仍不足”的答复、缺口和下一步。更正第二批的反证字段后，只退回第二批。改用该批同一原件的另一观察字段补核后，第一批核查记录仍然有效。

| 验证 | 读回结果 |
| --- | --- |
| 同一事件分两次跟随，每次实际新增一名成员 | 两批均有完整原件。全案题记录两个待核序号，限定原告警的另一题始终保持原答 |
| 新一轮接续原题 | 两轮题键不同。按原案、原执行、原上下文工件、问题键和路径显式关联。核对新轮成员、案范围版、材料版及正反方向 |
| 只提交第一批 | 返回 `memory_recheck_coverage`。新连接核对无新增工件或回执，待核状态保持 |
| 提交两批，随后尝试用旧入口覆盖 | 原题号、原命题、处理人和旧答序号保留。新答可读，普通写答返回 `memory_recheck_required` |
| 更正、重送原复核请求、补核第二批 | 原请求返回原回执，没有覆盖更正。只补第二批成功。按序号回读原答、两批待核、首次核完和更正后四个时点，均与当时完整视图一致 |
| 把补核时标为无关的字段再次用作反证 | 返回 `memory_recheck_finding`，无新增写入 |
| 读完历史后，将第一批的一条告警指向新版本，仍用旧冻结输入、新操作号及当前题版提交 | 返回 `memory_recheck_material`。除验证程序新增的第二版原件和指针所在行的版本更新外，所核各表均无变化。原材料保留，仍可读回原冻结目录和更换前的答案 |

## 验证边界

沿用合成旧轮和原生关联（本机留存 `../investigation-inflow-20261212-01/fixture.py`）。两次通过 `CaseService.follow_incident` 入案。新轮由 [prepare_baseline](../../../../services/api/app/socai2/case_service.py) 和 [claim](../../../../services/api/app/socai2/baseline_store.py) 实际创建并冻结，按 [QuestionSelection](../../../../services/api/app/socai2/case_question_continuation.py) 保存接续关系。两轮均无显式时间窗。提交复核后直接核对原生记录，执行、成员、原件、原工件和任务未被改写。

人工意见由验证程序合成。新轮停在已领取并冻结输入的状态，未运行分析执行器或模型，未提交正式研判。换版用例只验证当前指针变化后拒绝使用旧输入提交。尚未验证自动接收新版本、旧答自动退回待核、成员移出、自动窗口、跨案或人工意见语义。

## 复核与复跑

从仓库根目录执行。Python 命令只读本机存档，额外对照冻结 C1、成员材料摘要、逐批检查、工件摘要和活动回执。启动脚本（本机留存 `run.sh`）使用回环临时库（本机留存 `../memory-selection-20261212-01/baseline/compose.yaml`）、[原生 V1 初始化](../../../../deploy/database/init_socai2_v1.sql)、[既有增量](../../../../services/api/migrations/) 128、129、132–136 和[本机执行配置](../../../../deploy/local-investigation/investigation-policy-case-v1.toml)新建独立批次。原档只保存在本地。本轮退出后复查临时容器与网络均无残留。

```bash
E=docs/operations/evidence/investigation-recheck-20261212-01
L=.local/validation/investigation-recheck-20261212-01
.local/conda-envs/socai2/bin/python -B "$E/review.py" "$L/run.LzlrZYy7"
.local/conda-envs/socai2/bin/python -B "$E/review.py" "$L/run.Mf5G9A2L"
bash "$E/run.sh"
```

首轮 `run.Mf5G9A2L` 的 22 项检查和原档保持不变。最终轮 `run.LzlrZYy7` 对补核字段采用无关判断，并增加最后两行拒绝场景。两轮均通过离线复核，临时容器和网络均已清理。
