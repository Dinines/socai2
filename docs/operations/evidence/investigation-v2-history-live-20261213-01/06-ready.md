# 06 · 常驻调查跨案参考的部署前核验

2026-12-13 · [同轮合同](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/memory-context.md#常驻调查同轮取用跨案参考) · [已有来源](../investigation-v2-history-local-20261213-01/06-read.md) · [前批独立回核](../investigation-v2-history-local-20261213-01/06-cross-read.md)

**部署前条件通过，可交 07 定向装配。** 复用现有执行器、持久化和覆盖工具。本步只新增同轮直接测试，未改业务代码或站点。核验时原 dispatcher 仍关闭题级历史。常驻任务真实入模和候选留存由 07 用新案核实。

## 交给 07 的选择

- 在当前工作树用 [dispatcher 准备工具](../../../../deploy/local-investigation/product/dispatcher/README.md#可选的题级历史参考)的 `--history-config` 指向前批 `.local/validation/investigation-v2-history-local-20261213-01/06-read/history.toml`。它同时绑定取材、容器版历史配置、密钥和清单。保留原字节及只读挂载。应用新覆盖时替换末层原记忆覆盖，保留前面的站点选择和唯一调度实例。
- 跨案查询只在题级取材开启。已核 `use_history` 是取材配置唯一变化，`history.source=alert_reference`，全局同步关闭。原策略、时钟、材料字段、容量、共享知识配置及集合保持原选择。无需重建索引或改 HTTP。
- 本批私密目录 `.local/validation/investigation-v2-history-live-20261213-01/06-ready/` 的 `fingerprints.json` 保存选择文件、取材、历史、清单及相关源码核验指纹。部署时复核实际加载的文件、三份原策略资产、执行器工厂及完整策略。原案和旧回执不改动。

## 已核范围

| 检查 | 结论与边界 |
| --- | --- |
| 原站与来源 | 单 dispatcher、同租户、同网络、原库映射、专用向量服务与持久目录、嵌入地址和集合配置匹配。取材、历史及清单指纹与前批索引和查询回执一致。仅核配置、前批回执和容器元数据，未向业务库、向量库或模型发送请求。 |
| 断网装配 | [原工具](../../../../deploy/local-investigation/product/dispatcher/prepare.py#L272)和[容器探针](../../../../deploy/local-investigation/product/dispatcher/probe.py#L29)核真实工厂、共用会话、LangGraph、只读配置、清单归属与原轮完整策略通过。首次附加检查因 Docker 挂载返回顺序差异停止，按挂载目标排序逐项复核后通过。原实例身份、启动时间、挂载未变，断网探针已移除。 |
| 选材与状态 | [专用引用](../../../../services/api/tests/test_socai2_investigation_alert_reference.py)、[召回](../../../../services/api/tests/test_socai2_investigation_context_history.py)与[分包](../../../../services/api/tests/test_socai2_investigation_context_packets.py)核原题成员、全案排除、同租户原件回核、版本和指纹不符排除、关闭和容量递延。未查、查空、部分、失败与未知分开，历史缺口不计入本案必查覆盖。 |
| 同轮请求与读回 | [新增定向测试](../../../../services/api/tests/test_socai2_investigation_task_history.py#L49)用原 Case 执行器及实际题级投影与请求适配，存储、向量、嵌入、网关及其他阶段使用替身。已核同轮 C6 留量、历史按题入包、待发请求和保存的请求一致、同一任务及候选按号读回。参考未进证据映射、逐项核查或正式记忆。 |

实施前 OpenSpec 严格校验通过。并行的 CaseService 入口更新后，重新核验断网工厂和代码指纹通过。API 的 `alert_reference`、`context_history`、`context_packets`、`task_application`、`task_execution`、`task_usage`、`candidate_sources`、新增 `task_history` 及[覆盖配置](../../../../deploy/local-investigation/product/dispatcher/test_dispatcher_history.py)合计 69 项通过，新增测试 Ruff 通过。没有追加生成、重派或写业务数据。

## 07 同轮只读核验

1. 从同案实际任务及已绑定尝试取得轮次，用 [CaseService.read_investigation_task_memory](../../../../services/api/app/socai2/case_service.py#L273) 按 `tenant_id, case_id, task_id, run_id` 读取。核 `decision.binding` 的尝试、C1、题及题版，`final_reservation` 与 `calls`。用 `context.artifact_id` 读 `read_investigation_context`，用 `analysis.analysis_id` 读单包 `read_investigation_analysis` 或分批 `read_investigation_batches`。这些工件按案和工件号关联，不能只筛整案步骤。
2. 对照冻结 C1 全体成员、原窗口与清单。核 `history.source_mode, profile_sha256, status, gaps, items, deferred`，沿 `sources[ref].history_index` 回查选中项及 `reference.source`。确认案外版本、命中成员与题目，核 `packets[].view.history` 只绑定本包出现的成员。保留截断、排除和递延原因。`partial` 单独不能证明有可用项。
3. 单包用 [prepare_questions(snapshot)](../../../../services/api/app/socai2/investigation_answer_review.py#L143) 还原 `messages, mapping, schema`，核 `mapping == record.mapping`。用 [verified_exchange(record.request, record.response, messages, schema)](../../../../services/api/app/socai2/investigation_packet_reuse.py#L65) 比对完整 `wire`、计量及成功响应。逐题对照用户输入 `questions[].history[]` 与实际入包项，核角色、局部引用及成员。分批按[原步骤顺序](../../../../services/api/app/socai2/investigation_candidate_sources.py#L89)用 `verified_batch_step` 核对应请求，检查局部请求的 `history[]`，综合步骤不重复附入历史。
4. 以同一 `candidate_source` 和原 `question_id` 调 `read_investigation_candidate`。核题版、取材号、轮次和 `fields[].ref`、`answer.checks[].ref` 均对应本题本案材料，历史号不进入核查或正反证。按原轮核题级调用与 C6 用量，检索、插件分开。保持候选未确认，供产品线办理。

只在真实返回的同题请求中核到有效案外参考，才记录实际取用。请求已保存但未发出、执行未知、已递延或仅独立检索均不能代替该证据。题级取材保留历史状态、选中项及缺口，未保存每次嵌入和向量请求的明细，不能由命中项反推调用量或费用。不得由请求包含参考推断模型采纳、判断改善或整案完整。
