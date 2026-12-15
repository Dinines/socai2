# 调查模块 Agent 设计审计

产品流程、Case 跨轮上下文、逐次模型输入与失败交接、知识库和工具能力的后续审计，按[产品设计审计计划](investigation-product-design-audit-plan-20261203.md)分步开展。

2026-12-03。审计对象为本地 `V1.1` 工作树，基于 `1ec106d94843` 并包含当时的未提交修改。依据为服务端入口、模型和工具合同、控制流及现有 OpenSpec。本次静态审计可以定位触发条件，线上发生频率、模型判断质量和成本收益均未实测。

## 架构判断

建议保留现有分工。告警分诊判断单条告警，事件诊断解释冻结的成员集合，Case 初判（C3）提出待回答的问题，补查（C4）执行确定查询或进入单问题深查（Deep），最终综合（C6）依据已有材料形成判断。程序负责冻结、关联、工具范围和状态持久化。调查中真正需要动态决策的是“已有证据能否回答这个问题，下一次查询能补什么”。Deep 已经能读取查询结果再决定下一步，C3 的确定查询可以直接执行并复用同一绑定的回执。这些边界适合继续沿用。[阶段设计](design.md#程序流程与结果边界) · [Case 调度](../../../services/api/app/socai2/baseline_executor.py#L91) · [单问题深查](../../../services/api/app/socai2/baseline_deep.py#L66) · [Anthropic 对工作流、动态决策和停止条件的分析](https://www.anthropic.com/research/building-effective-agents)

告警和事件分别构造模型可见材料，后台保留冻结原件。知识适用性也有独立的匹配检查。以后调整上下文时，应让原始观察、历史判断和人工陈述继续带有各自的来源角色，尤其要保留影响判断的反证和成员范围。验收应检查一条关键结论能否追溯到本次实际可见的来源。[告警输入](../../../services/api/app/socai2/alert_model_boundary.py#L14) · [事件输入](../../../services/api/app/socai2/incident_model_boundary.py#L100) · [知识适用性](../../../services/api/app/socai2/knowledge_applicability.py#L32)

## 按优先级排列的发现

### 1. 深查会提供当前对象无法执行的查询

C3 按每个工具绑定的时间窗判断是否可查。Deep 用整案时间窗计算一次，再用于每个绑定。实际查询按绑定自己的时间窗判断，并扣除 C6 的预留时间。在启用按成员生成查询窗口的路径上，同案两个不同对象只要一个有事件时间，另一个对象的日志查询就可能进入 Deep 候选。模型选中后，执行器会跳过查询，Deep 随之结束。仅剩 C6 预留时间时也存在候选与执行条件不一致的窗口。[C3 候选](../../../services/api/app/socai2/baseline_dispatch.py#L41) · [Deep 候选](../../../services/api/app/socai2/case_followup_loader.py#L49) · [绑定窗口](../../../services/api/app/socai2/case_execution_input.py#L67) · [执行检查](../../../services/api/app/socai2/baseline_evidence.py#L153) · [深查停止条件](../../../services/api/app/socai2/baseline_deep.py#L94)

**建议先做这一项。** 让 C3、Deep 和执行器共用按绑定判断时间窗和剩余可用时间的规则。保留各阶段自己的排序和问题范围，真正执行前重新检查实时预算。用一个含两个不同对象的 Case 验收，其中仅一个有查询所需时间。核对缺时间的日志查询在初判、深查均不可选，有时间的查询可执行并能读回回执。产品快照查询按自身合同判断，无须日志时间窗。再用剩余时间全属 C6 预留的边界检验候选筛选。[Anthropic 的工具设计实践](https://www.anthropic.com/research/writing-tools-for-agents) · [OpenAI 关于在工具执行处校验的建议](https://developers.openai.com/api/docs/guides/agents/guardrails-approvals)

### 2. 调度器重启可能把已完成的调查记为任务失败

正常收尾会将尝试结果与已绑定 Run 的持久化终态对齐。若执行器已提交 Run、调度器尚未来得及写本地完成回执便退出，启动处理会保留已完成的 Run，却把仍标记运行中的尝试记为中断、结果未知，把任务记为失败，对符合自动停止条件的任务还会登记主体停止原因。操作人可能同时读到完成的调查和失败的任务。[写入回执](../../../services/api/app/socai2/analysis_dispatcher.py#L165) · [启动顺序](../../../services/api/app/socai2/analysis_dispatcher.py#L75) · [正常收尾](../../../services/api/app/socai2/analysis_dispatch_store.py#L155) · [中断收尾](../../../services/api/app/socai2/analysis_dispatch_store.py#L170) · [主体停止条件](../../../services/api/app/socai2/analysis_task_store.py#L212)

建议在启动收尾时按尝试已绑定的 Run 核对持久化终态，复用正常收尾规则。定向验收覆盖两条路径。已有可信完成记录时，读回 Task、Attempt、Run 与结果关联应一致。执行仍无法确认时，应保留未知。两条路径都要核对恢复过程的新增模型与工具调用数为零。

### 3. 模型容量不足会掩盖仍可交接的后续事项

一个跟进返回模型容量类原因后，分派器先把后续路线统一标为跳过，之后才区分人工交接和证据图。主流程随后仍会用已留存材料构建证据图。由此，原建议虽然保留，路由上却可能缺少人工交接状态，或者无法从相应图路线定位实际生成的图。[容量原因](../../../services/api/app/socai2/baseline_capacity.py#L8) · [跟进分派](../../../services/api/app/socai2/baseline_dispatch.py#L82) · [证据图读回关联](../../../services/api/app/socai2/baseline_executor.py#L102)

建议按每种后续动作实际消耗的资源处理停止。保留 C6 预留和模型硬上限，继续记录现有人工核查建议，把已生成的图与相应建议关联。验收从一个靠前的 Deep 容量失败开始，读回后续人工建议、实际建任务数和已有图的来源，确认没有额外模型调用。[既有交接语义](specs/socai2-investigation-data/spec.md#requirement-followup-goals-distinguish-source-queries-from-analysis-and-handoff)

### 4. 采用 Case 结论时，引用质量问题需要另外翻阅报告

C6 会记录部分来源范围错位、证据角色误用及限制说明缺失。采用预览已经核对成员覆盖、Run 完成状态和输入新鲜度，也提供报告引用，但预览合同没有直接呈现哪些问题影响候选结论。审查人难以从“可采用”判断还应点开核对哪条证据。[质量问题分类](../../../services/api/app/socai2/case_citation_quality.py#L11) · [报告保存](../../../services/api/app/socai2/baseline_delivery.py#L258) · [采用判定](../../../services/api/app/socai2/case_adoption.py#L89) · [预览合同](../../../services/api/app/socai2/case_adoption_contracts.py#L34)

建议先把已有问题按受影响的判断、问题类型和来源位置带入采用预览，复用既有报告和显式采用操作。验收应能区分影响结论的引用错位与一般说明缺失，并由预览定位对应工件。旧结果缺少质量记录时应可辨认“未记录”。本项属于审查信息的改进，本次没有核实任何实际误采用。

## 后续模型优化

| 顺序 | 建议改动 | 实施时直接验证 |
| --- | --- | --- |
| 先缩减事件诊断的重复输出 | 现合同要求每个成员提供评述及限制字段。沿用已有设计，让模型逐成员明确状态和依据，差异、冲突和待核事项写入对应发现或问题，由程序恢复身份和覆盖统计。先梳理事件对外 findings 内容语义及 Case 的下游读取。 | 同一冻结范围下，漏答仍可识别为缺失，跨成员证据保留范围，新旧结果可读。分别核对完整交付、实际输出 token 和判断依据。参见[当前成员合同](../../../services/api/app/socai2/incident_diagnosis_contract.py#L34)、[覆盖计算](../../../services/api/app/socai2/incident_delivery.py#L32)和[既有候选方案及兼容影响](incident-output-structure-audit-20261128.md#5-建议的最小结论型方案未实施)。 |
| 再评估 Case 最终综合的输出 | C6 的完整交付含一份完整分析。可按已有第二阶段设计试验显式逐项复核，让模型对 C3 判断选择沿用、修订、撤回或新增。复用依赖冻结版本、可见原依据和本轮反证。 | 同源且无新增证据、新反证改变判断、必要前序缺失三种情况分别核对。读回最终判断、变化原因及来源，再比较总输入和输出消耗。参见[当前 C6 合同](../../../services/api/app/socai2/baseline_delivery_contract.py#L55)及[既有分阶段设计](case-model-boundary-design-20261108.md#112-c6-先完成判断交接再减少输出)。 |

每次只验本次优化影响的问题。程序行为以实际保存和读回的结果为准。业务质量由有权查看材料的审查人核对关键判断是否有依据、反证是否改变结论、证据不足时是否正确待复核。效率单列实际调用数、token 和耗时。已有后置正文问题沿用原记录，本轮没有重派历史调查或测定准确率。[项目问题清单](../../../docs/investigation/current-issues.md) · [Anthropic 关于执行轨迹、最终状态和人工评价的区分](https://www.anthropic.com/research/demystifying-evals-for-ai-agents)
