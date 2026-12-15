# 调查 V2 · 新告警入案后按原题续查

2026-12-12 · [接口与计划](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/incremental-analysis.md) · [打开 4177 演练](http://127.0.0.1:4177/#incremental)

**第二轮 4 包中，3 包沿用原核查，只核查新增的 1 包，再综合全部 4 包。** 选择“当前记忆”，在同一道题下对照两轮“分批核查”。沿用的步骤能查前次真实的工件号、原答和短号变化。本轮新请求可展开调用目的、问题、输入、输出和核验结果。

| 轮次 | 本题材料 | 已核验后沿用 | 当轮局部请求 | 当轮综合请求 | 本轮合计 | 交付 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 第一次新增后完整分批 | 3 包 | 0 | 3 | 1 | 4 | 未决候选 |
| 再次新增后接续原题 | 4 包 | 3 | 1 | 1 | 2 | 未决候选 |

第二轮同样 4 包按完整分批规则需要 4 次局部核查和 1 次综合。实际派发给替身 2 次，免去 3 次局部核查。5 次是按本轮计划计算的对照，没有重复发送完整分批。综合仍收到 4 包的有效发现与必要证据。不能按请求数推算 token、费用、耗时或真实准确率。

## 实际调用与保存

1. 本机入口（本机留存 `run.sh`）在两套新隔离 PostgreSQL 16 中分别执行 `prepare` 和 `verify`，从同一份[前期冻结导出](../investigation-answers-20261212-01/README.md)恢复测试副本。之前和本次的源导出均保留。为在同案开始新轮，通过 `CaseService.publish` 显式取消副本中两个仅冻结、尚未调用执行器的测试基线，标为无结论，未采用。只对测试副本执行。
2. 接续流程（本机留存 `verify.py`）两次向已关联事件追加测试告警。每次调用 `follow_incident` 写入案内变化，沿用同一道全案题，通过 `prepare_baseline` 和冻结接续关系准备当轮材料。LangGraph 按同一测试配置分包。两轮开始分析时均已待核，原题、时间窗、对象、旧材料及其用途保持一致。未查历史，未调用插件。
3. 逐步核对（本机留存 `continuation.py`）第一次走 `analyze_investigation_batches`，第二次走 `continue_investigation_batches`。实际出现短号变化。核对旧答原件、字段映射、来源、每次替身输入输出和整题跨包关系。沿用步骤没有本轮请求、响应和用量。重复提交未重发，两轮候选均保留缺口及下一步，没有改写正式答复。读取先前分析和原记忆序号，内容保持一致。
4. 导出三轮冻结记录（本机留存 `snapshot.py`），用离线复验（本机留存 `replay.py`）从同一份数据库导出重建目录、计划、复用决定及 6 次替身请求和核验结果。最终版本复验通过，没有重调模型。两套临时数据库和所属网络已清理。
5. [站点更新工具](../../update_processing_audit.py)追加本次 `verify` 快照。HTTP 读回与原有条目保留检查通过。浏览器逐一验证三份沿用原答及短号对应、两份本轮请求与回执、上一记忆序号跳转和四包关系覆盖。

## 结果及限制

- 仅准备批 21 项检查，完整替身批 50 项检查，分别通过。私有材料保存在 `.local/validation/investigation-incremental-20261212-01`，准备批 `run.jwpjg6Vv`，完整批 `run.kO0sn4yj`。原始内容仅在本机受控目录。
- 调查及记忆相关服务定向测试 425 项，含[局部比对](../../../../services/api/tests/test_socai2_investigation_packet_reuse.py)和[续查服务](../../../../services/api/tests/test_socai2_investigation_batch_service.py)。[编排](../../../../services/agents/tests/test_investigation_memory_graph.py) 10 项、[记忆页面](../../test_processing_audit_memory_batches.py)相关测试 27 项及 11 个子测试通过。
- PostgreSQL 和取材编排为真实本机执行，模型返回与用量为测试替身。按一包一个成员的条件验证，包内一项变化时整包重查。当前没有验证真实模型的综合能力或生产持续执行。[既有真实分歧](../../../investigation/current-issues.md#调查-v2-分批核查的方向分歧)没有被替身结果核销。
