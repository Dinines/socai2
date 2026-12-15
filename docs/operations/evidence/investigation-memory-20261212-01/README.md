# 案件记忆的保存与历史读回

2026-12-12 · [本步合同](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/question-storage.md) · 合成输入（本机留存 `fixture.py`） · 用例验证（本机留存 `probe.py`） · 离线复核（本机留存 `review.py`）

**最终本机 PostgreSQL 16 的 25 项检查通过。** 两题引用同一份原件中的不同字段时，更正其中一个字段只让对应题答退出当前视图。后来两题分别以同一字段作为支持和反证，撤回该字段后两题都需复核。更正保留原件和历史答案。

| 操作 | 另建连接读回的结果 |
| --- | --- |
| 从同一轮冻结目录留两道业务题，逐题写入答案 | 原题、范围、题号、下一步与冻结来源可核对，数值为零的观察字段可作依据 |
| 另一人更正第一题的依据 | 第一题保留历史答案序号和待复核原因。第二题内容、版本均不变。按更正前、后序号读回的完整视图各自与当时一致 |
| 指定处理人、直接改派、清空 | 只有分配版和处理人变化。待复核原因和题版不变，另一题不受影响 |
| 缺证时写未决意见，再写新答 | 缺口、下一步和作者可查。新答指向前版。正反两题共用依据时均受更正影响 |
| 读取同一序号存在两条记录的异常历史 | 在单独事务注入重复序号，前一时点仍可读。读至重复位置报 `memory_history_invalid`。事务回滚后当前视图与注入前相同 |
| 重发旧请求或使用过期输入 | 原身份同文重发得到原回执。异文、旧题版、旧分配版和已撤回字段均被拒绝。另一案无记忆，不存在的序号返回缺失 |

11 次成功写入对应 11 个案级工件和 11 笔活动回执。序号连续，按工件号逐个读回。离线复核另外比对工件摘要、作者、案件、受影响题号、回执与快照。原案件、运行记录、运行成员、告警原件及原调查工件未改，未生成新调查运行。

## 直接测试和独立审查

- [新单测](../../../../services/api/tests/test_socai2_investigation_memory.py)19 项通过。另跑冻结目录、原题定位、事件覆盖，共 54 项通过。校验包括一字段跨题分别作为正反依据、另一字段保留、仅历史使用的字段退出、未决意见、改派、错误字段与错案。
- 独立审查发现更正漏列依赖方、前一答案引用不符及历史截止处同序号未被识别的风险。前两项拒绝测试在修复前失败，修复后通过，且失败时状态保持。恢复前现会复算引用范围和前版。指定序号按数值条件读取该位置全部工件，再逐一核对连续性。
- 本机批次 `run.3B9frJXM` 为最初 24 项，尚无重复序号试验。`run.MmMia02x` 增加该项后通过 25 项。`run.W14KcLIY` 复核最终版，另在原定向更正断言中核对受影响题能按 `correction_sequences` 查到更正。三批分开留档，最终结论用最后一批。

## 复核与复跑

从仓库根目录执行。前一条 Python 命令只读本机存档。最后一条命令使用隔离数据库配置（本机留存 `../memory-selection-20261212-01/baseline/compose.yaml`）和本机已有镜像新建一轮，依赖本仓本地 Python 环境及 Docker Compose。

```bash
E=docs/operations/evidence/investigation-memory-20261212-01
L=.local/validation/investigation-memory-20261212-01
.local/conda-envs/socai2/bin/python -B "$E/review.py" "$L/run.W14KcLIY"
PYTHONPATH=services/api:. .local/conda-envs/socai2/bin/python -B -m pytest -q --tb=no -p no:cacheprovider services/api/tests/test_socai2_investigation_memory.py services/api/tests/test_socai2_investigation_catalog.py services/api/tests/test_socai2_case_question_continuation.py services/api/tests/test_socai2_case_material_coverage.py
bash "$E/run.sh"
```

启动脚本（本机留存 `run.sh`）只启动随机项目下的回环临时库，使用 tmpfs、[原生 V1 初始化](../../../../deploy/database/init_socai2_v1.sql)和[既有增量](../../../../services/api/migrations/) 128、129、132–135。脚本保留原生约束和触发器，写入一轮合成旧快照，随后通过 CaseService 操作记忆。每轮原档仅保存在本机新目录。退出时定向清理，本轮复查项目容器和网络均无残留。

本轮只验证案内人工记忆。字段更正由人明确指出，未验证自动接入新材料、模型判断、跨案传播、并发或业务站部署。
