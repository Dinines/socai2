# 调查流程独立审计 · 四项 P1 本机结束复核

2026-12-12。本记录只覆盖[原审计](../investigation-independent-audit-20261212-01/README.md)的四项 P1。四项均已完成本机分步、[贯通验证](../case-audit-p1-linked-20261212-01/README.md)和独立源码复审。[五项 P2](../../../investigation/current-issues.md#独立审计-p2-登记)仍开放。本轮未归档整项 OpenSpec 变更，未推送或部署。

| 项目 | 核验结果与详细证据 |
| --- | --- |
| [P1-01 事件分析范围](../case-incident-analysis-coverage-20261212-01/README.md) | 总体判断只关联实际分析与本案交集，独立发现保留原范围。旧记录按当时字段核验。 |
| P1-02 事件终结与 Case 跟随 | [已有失败](../case-incident-terminal-receipt-20261212-01/README.md)与[实测容量拒绝](../case-incident-capacity-receipt-20261212-01/README.md)均能留下真实缺口。按[当前输入与可用性](../case-incident-update-eligibility-20261212-01/README.md)选择单一来源，在[分配](../case-follow-eligibility-20261212-01/README.md)及[执行](../case-preparation-eligibility-20261212-01/README.md)前复核，资格失效不误建 Run。 |
| [P1-03 移动实际接收案](../case-move-effective-target-20261212-01/README.md) | 间接移回源案整批拒绝，保留成员与排除，成功移动可重放原回执。 |
| [P1-04 人工反馈](../human-feedback-source-scope-20261212-01/README.md) | 重新确认同时验证范围和全部来源。新调查分别核实当前和已采用修订，失效陈述退出取材，历史仍可查。 |

## 结束审计

未参与实现的独立审计会话对照[解决方案](../../../../openspec/changes/schedule-streaming-investigation-updates/investigation-audit-p1-20261212.md)复核调用、保存、读取、调度路径和非私密证据。首次复核在内存中证明，仅剩摘要或空数组的部分交付可能在同一输入上替换有效内容。主线在隔离库以十轮专项复现并修正，另一个租户按同一条件复验通过。

复审独立走过接收、索引核对、投影、成员绑定和业务比较。孤立摘要、空发现、空问题和未读占位均按缺口比较，独立问题的有效信号保持稳定。原阻断解除，四项 P1 未见其他已证实的正常业务阻断。独立审计未读取私有原件或另跑数据库，数据库和 HTTP 证据由各实施与验证会话取得。

## 最终版本与交接

候选排序修正后，新租户重走同一贯通流程。源案三轮和目标案首轮均完成 C1 至 C6，历史工件、来源和 HTTP 复查通过。移动后的 I 业务信号不变，原有人工反馈退出触发一次有效更新，重复检查未再受理。首批验证脚本的读回断言修正与原始结果保留在[两批贯通记录](../case-audit-p1-linked-20261212-01/README.md)。

从 P1-02a 起共追加 43 份本机 4177 记录，包括修前反例、修后对照和仅 I 的快照。以首次追加前的索引为基准，剔除新增项后旧索引摘要不变，首页和全部新增详情经临时回环 HTTP 逐份核对一致。核对后关闭临时服务。未改历史工件，未将失败或主动停止统计为成功调查。

本轮代码与直接测试的 [SHA-256 清单](sources.sha256)以仓库根为基准。Ruff、两处接口的 OpenAPI 说明、两项 OpenSpec 严格校验与受影响文件的空白检查通过。[前后端交接](../../../../FRONTEND_BACKEND_HANDOFF.md#5-状态交付和空态)已说明未发送、准备跳过、移动拒绝和人工来源失效的读取方式。

## 验证范围

- 本轮最终合跑 267 项定向 pytest 通过。下方命令从仓库根执行，项目 Python 位于 `.local/conda-envs/socai2/bin/`。独立调用的 PG 用例按各自证据记录，不累加到 pytest 数字。

```sh
PYTHONPATH=services/api:services/api/tests:. .local/conda-envs/socai2/bin/python -m pytest -q \
  services/api/tests/test_socai2_{case_material_coverage,case_diagnosis_coverage,severity_opinion,d4b_independent}.py \
  services/api/tests/test_socai2_{case_incident_scope,case_model_boundary,case_followup_boundary,incident_terminal_material,case_update_inputs}.py \
  services/api/tests/test_socai2_{incident_failure_material,analysis_dispatch,case_final_retry,completion_clock}.py \
  services/api/tests/test_socai2_{case_relations,human_feedback_source_scope_pg,case_allocation_http_pg,case_preparation_pg,case_follow_eligibility_pg,incident_capacity_pg}.py
```

- 本机真实 PostgreSQL、进程内 ASGI 请求及只读回查。模型、Redis 后端和外部服务按各步使用替身或禁用。现场定时进程、真实模型正文质量、厂商服务及 21 站未验证。运行记录页按实际阶段保留失败、未知和主动停止，环回 HTTP 核验首页及新增详情，未做页面交互验收。
- P1-01 扩围 265 项中的两项既有失败保留，分别是超长原文拒绝和旧快照的输入配置身份不匹配，见[原失败及对照](../case-incident-analysis-coverage-20261212-01/README.md#扩展回归的两项未通过)。本次没有改这些断言或重跑全仓。

## 本地提交版本复核

原审计和各轮验收的 `sources.sha256` 对应各自执行时的工作区，包含并行开发内容。上文 267 项结果沿用该次工作区。另以 `1ec106d94843` 为底，叠加本批提交内容，按[提交版本清单](commit-sources.sha256)复核代码、定向测试和审计脚本。该清单在本批提交的独立目录内从仓库根校验。

- 使用分支已有的阶段回执模块取得版本号。保留本次取材所需的案外依赖筛选和按问题恢复逻辑，未带入并行的续查和 C6 重试功能。
- 在独立目录复用上面的 pytest 命令，从第三组文件名移除另批的 `case_final_retry`，其余测试文件取提交版本。242 项通过。服务和测试文件的 Ruff 检查、两项 OpenSpec 严格校验通过。未在该目录重跑真实数据库或模型。
- 首次拆分遗漏案外依赖筛选，补齐后验证仅关联问题能取回原发现。历史去重测试在基线也失败，旧用例未显式引用目录记录。纳入该用例已有的引用设置，同时验证两条原始引用在 C3 和 C6 合并展示后仍可反查。
- 扩围的两条旧断言单独复核，未计入 242 项。当前工作区仍可复现。观察正文合同对程序还原的原文只要求非空，模型撰写的正文另有长度限制。旧用例要求原文超长时报错。另一用例依赖另批未提交的历史快照，在独立目录缺少输入，在完整工作区因配置身份不同止于校验。保留两项未通过记录。
