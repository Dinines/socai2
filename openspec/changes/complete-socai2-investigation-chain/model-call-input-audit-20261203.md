# 调查模型逐次输入审计

本步追踪一次新告警如何经过单告警分诊（A）、事件诊断（I）进入持续调查的 Case，核对程序在每次推理前构造的消息和输出 Schema。产品上应继续保留 A、I、Case 三层判断。最先要处理的是显式重分析扩大 Deep 答案的成员范围。随后值得收窄 C3 缺节补答与 Deep 续轮的材料选择。这三处的原因、下游影响和验收条件各不相同。

Anthropic 将适合预定义步骤的工作流和需要模型临场选择行动的任务区分开，并建议逐次挑选支撑当前决策的上下文。在本产品中，成员归属、已查工具和证据引用可以由程序可靠地恢复；解释矛盾、判断证据是否充分、选择下一项取证则需要模型。重开 Case 时，后台保留历史，模型按本轮问题取回证据及其原范围。这个分工也是以下逐次判断字段和约束是否必要的依据。[Building effective agents](https://www.anthropic.com/research/building-effective-agents) · [Effective context engineering for AI agents](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents)

## 调用清单

| 请求 | 触发及其判断 | 结果给谁使用 |
| --- | --- | --- |
| 1. A 单告警分诊 | 新告警进入分诊任务，判断这条告警反映的行为及待核项 | 告警详情、取得对应材料版本的 I、后续 Case |
| 2. I 事件诊断 | 事件诊断任务冻结本轮成员，判断成员之间的关系及证据缺口 | 事件结果、以该诊断为依据的 Case |
| 3. C3 初判 | Case 冻结范围并准备材料后，形成初步发现并决定需要补查的问题 | 查询、单问题深查、图和人工跟进的路由，以及 C6 |
| 4. C3 缺节补答 | 初答中有可保留单元，且缺项满足补答策略与预算 | 原 C3 接收器合并新补齐的单元 |
| 5. Deep 首轮 | C3 路由将一个冻结问题交给深查 | 回答该问题、申请一次绑定查询，或交人工 |
| 6. Deep 查询后续轮 | 前轮选择查询，查询完成，仍有本轮预算 | 使用新取证更新同一问题的判断，或决定后续动作 |
| 7. C6 最终综合 | 本轮调查进入交付，综合已获得的证据、判断和限制 | Case 结果、人工复核和采用、后轮比较 |
| 8. 显式重分析 | 内部服务可在同一 Run 有先前 C3 和新依据时调用，常规编排未见主动调用 | 下一次可使用该结果的本轮 C6，产物为一版 C3 分析 |

表中是请求形态。一次调查实际发生几次调用取决于触发、证据、预算和任务状态。新告警 A 与 I 独立调度，I 封存时使用能与成员材料配对的 A。Case 的冻结、程序背景查询、按绑定执行的查询、图构建和工件保存均有各自职责。知识侧另有两种向量输入，建索引使用文档的 `title + content`，检索使用选中的 `selectors[].value`。是否触发检索、命中以及命中结果在哪次分析中可见，留给第 5 步核实。[主编排](../../../services/api/app/socai2/baseline_executor.py#L91) · [知识向量化](../../../services/api/app/socai2/knowledge_source.py#L57) · [产品流程及触发条件](alert-incident-case-flow-audit-20261203.md)

## 1. A 单告警分诊

单条告警需要解释行为和上下文。当前行为材料保留告警标题、说明、活动时间、主体、对象、动作和结果。业务上有意义的未知字段、`0`、`false` 和有效空列表都影响可解释性，按路径和来源筛选时应保留。规则、原始等级、检测标签只提供检测背景。资产、历史和威胁情报由程序查询，按本条告警的对象和活动时间选入业务结果。历史判断和人工陈述各带原角色。查询未执行、失败、状态未知、查空、有结果应可区分。参数、调度时间、内部 ID、查询行数限制及原始信封留在后台。事件发生时间与查询执行时间承担不同用途。[消息组装](../../../services/api/app/socai2/alert_input_text.py#L148) · [三项程序查询](../../../services/api/app/socai2/alert_basic_executor.py#L82)

模型同次给出 `verdict/confidence/rationale/evidence_ids/recommendations` 和 ATT&CK 映射。限定可引用的来源、决定性结论的证据角色、置信度范围，以及建议可为空，均有明确作用。当前合同允许观察或人工陈述作为行为来源。引用合法后，仍要判断原文能否支持该结论。没有可用行为来源时，确定性结论和映射会受到约束。原始 `detection.tactics/techniques` 与派生的 `detection_labels.entries` 可以同时出现。建议同一材料、成员和路径只呈现一次标签，旁列字典释义，未知标签保留原值；历史判断或另一成员的同名标签各留自己的来源。[输出约束](../../../services/api/app/socai2/alert_output_adapter.py#L28) · [标签派生](../../../services/api/app/socai2/program_facts.py#L28) · [派生标签进入正文](../../../services/api/app/socai2/alert_input_text.py#L247)

## 2. I 事件诊断

I 的任务是解释既定事件。冻结成员别名和来源归属回答“判断覆盖谁”，成员的主体、对象、活动时间和行为回答“为何相关”，同材料的 A 结论、依据及其查询结果回答“哪些判断可以复用”。缺失或过期的 A 及其旧回执应保持有别。保留必要的人工陈述、相反材料和待核项。历史命中文本可共享一次展示，每个成员的独立引用仍须保留。原始等级、统计和派生标签均不得冒充独立行为证据。[事件输入](../../../services/api/app/socai2/incident_model_boundary.py#L100) · [成员与历史材料](../../../services/api/app/socai2/incident_input_text.py#L276)

输出分为 `diagnosis/members/findings/open_questions`，启用相应能力时同次输出事件等级意见及业务判定。成员状态和引用支撑覆盖计算，事件级发现承载跨成员结论。逐成员必写的 assessment、限制与 findings 的解释容易重复，可先评估让成员项承载状态及引用，让共享发现集中陈述依据。落库及页面会消费成员判断，改合同前须验证兼容。输入侧除同源检测标签外，成员级与事件级派生事实的额外字段按排除名单进入正文；新增内部键有被带入的可能。宜为程序派生键逐项指定判别用途，同时保留原始业务观察中的有效未知字段。[额外字段选择](../../../services/api/app/socai2/incident_input_text.py#L325) · [输出与扩展单元](../../../services/api/app/socai2/incident_output_adapter.py#L39) · [既有成员输出审计](incident-output-structure-audit-20261128.md)

## 3. C3 初判与路由

C3 负责提出跨成员发现、冲突和下一项取证目标。消息应含冻结问题的正文、证据要求、补充指令、成员与对象别名及其归属。原始观察解释“发生了什么”，A/I 提供前序解释，人工陈述保留其作者角色，查询只提供业务结果和必要的空态，选入的知识提供背景。计划查询只有在本轮存在相应工具、对象和成员绑定时才可选。完整来源映射、材料遗漏台账及程序覆盖信息留供接收器校验。[材料筛选](../../../services/api/app/socai2/case_c3_input_selection.py#L161) · [消息中的问题与材料](../../../services/api/app/socai2/case_input_text.py#L401) · [工具目录](../../../services/api/app/socai2/case_model_boundary.py#L142)

七个输出节 `summary/members/findings/questions/domains/conflicts/followups` 分别支撑总览、成员解释、发现、问题进展、领域适用性、冲突和跟进路由。应保留成员及证据枚举、支持与反证、问题与可用查询绑定；这些限制直接防止错误归属或无法执行的计划。当前按配置可由程序恢复直接观察原文和覆盖项。讨论必填节与条数时应以实际发送的 Schema 为准。若拟简化按成员、对象和动作展开的约束，验收必须仍能拒绝跨成员绑定、未知对象和无工具时的查询。[输出适配](../../../services/api/app/socai2/case_output_adapter.py#L27) · [跟进绑定](../../../services/api/app/socai2/baseline_execution_schema.py#L26) · [七节合同](../../../services/api/app/socai2/baseline_analysis_contract.py#L92)

## 4. C3 缺节补答

本次判断是补齐初答中特定的缺项。需要缺失节名、相关有效原答、冻结的证据与成员映射，以及该缺项依赖的问题或工具绑定。当前实现会按缺节挑选已接收的依赖节，也会携带未完成节中已有的有效条目；同时复制初次请求的全部非系统消息，因此首轮业务材料和当时提供的工具目录都会重发。补答 Schema 已将根字段限制为缺节，构造时仍复制了原来的定义集合。[补答触发](../../../services/api/app/socai2/case_c3_completion_flow.py#L71) · [缺节 Schema 与重发消息](../../../services/api/app/socai2/case_c3_completion.py#L72) · [发送前的 Schema 转换](../../../services/api/app/socai2/baseline_execution_schema.py#L142)

建议先按缺节选择证据依赖并裁去从所请求字段无法引用的 Schema 定义。例如，补 `conflicts` 要带发生冲突的发现、双方的证据与成员范围；补 `followups` 要带未决问题、所缺证据和可用绑定。同一来源必须沿用冻结身份，已接收的有效答案应逐项保留。验收同时检查只返回缺项、合法引用仍可用、有效原答未被重写，并从实际序列化的请求单独计量消息及 Schema 的大小。[补答合并与原答保护](../../../services/api/tests/test_socai2_c3_continuation.py#L41)

## 5. Deep 首轮

一次深查只解决一个冻结问题。需要 `question.id/text/scope/evidence_requirements`、相关 C3 答复与发现、本问题的跟进要求、当时可见的观察与反证，以及可用查询绑定。相冲突的跨成员材料须保留其原始范围。当前实现已按问题筛选 C3 的部分前序材料；基础材料和查询还会按成员范围相交纳入，对象目录也可能带入本题用不到的别名。可按显式引用、题目关联和共享对象继续筛选，特别保留会推翻已有解释的事实。[前序筛选](../../../services/api/app/socai2/case_followup_selection.py#L11) · [查询与成员交集](../../../services/api/app/socai2/case_followup_input.py#L456) · [对象目录](../../../services/api/app/socai2/case_followup_input.py#L585)

四个输出字段为 `action/binding_id/reason/answer`。`query` 需要可用绑定且答案为空，`answer` 和 `handoff` 不带绑定，交人工时保留未解决的原因。引用范围排除纯执行回执，程序恢复本轮固定的 `question_id`。这些互斥条件都直接决定下一步动作，值得保留。[输出与题目身份恢复](../../../services/api/app/socai2/case_followup_output.py#L19)

## 6. Deep 查询后续轮

本轮新增的判别信息是刚完成的查询结果。应能看到结果中的活动时间、对象、来源角色及其与原问题的关系，一并保留理解新结果必需的旧观察、反证、尚未解决的理由和剩余可用绑定。空结果只能说明这次查询未见匹配。若查询没有完成，当前循环在该次停止。每次推理独立构造消息，恢复问题与必要证据有其用途。[续轮条件](../../../services/api/app/socai2/baseline_deep.py#L63) · [查询结果与剩余绑定装载](../../../services/api/app/socai2/case_followup_loader.py#L43)

当前按成员相交选择既有查询。多个问题共享同一成员范围时，另一个问题的旧查询也可能被选入。建议优先选本问题新增结果及明确引用的旧结果，再扩入能解释或反驳它的其他材料。最低验收使用“同成员、两道问题、一项跨题反证”，分别验证无关旧结果移出、反证可见、已尝试的绑定不会被再次推荐、未知查询状态保留其语义。输出动作沿用首轮约束。[查询选择](../../../services/api/app/socai2/case_followup_input.py#L437) · [跨成员来源测试](../../../services/api/tests/test_socai2_case_followup_boundary.py#L570)

## 7. C6 最终综合

C6 应回答“本轮能支持什么、涉及谁、还缺什么，与本案最近一次实际执行并在本地结束的整案调查有何变化”。若上一轮没有合格结论，保留该轮身份和不可比原因；案件当前采用的判断另有单独的读取入口。本轮初判取同一 Run 最近一次已完成的分析。原跟进计划从实际路由所用的初始 C3 工件恢复，和已取得的业务结果分别呈现。选入 C3 发现及其支持与反证、Deep 的问题和证据、适用图关系、人工修订及其原范围。有合格的比较结果时，按冻结的 `comparison_result_id` 取得上一轮结论并检查成员交集。上一轮判断、由同一材料派生的图关系和本轮直接观察有不同的证明力。[本轮分析与原计划](../../../services/api/app/socai2/baseline_delivery.py#L123) · [比较依据](../../../services/api/app/socai2/baseline_delivery.py#L60) · [Deep 的依据与范围](../../../services/api/app/socai2/case_followup_input.py#L515)

最终合同有 `analysis/conclusion/closing_note/comparison/impact/recommendations`，可另接收等级意见与业务判定。影响部分的适用成员和不可推广事项、建议的理由与来源应保留。已有信息允许程序恢复身份、覆盖、建议编号及初次或不可比较状态。C3 与 C6 都要求结构化分析，值得评估让 C6 对有新证据的发现明确写出保留、修订或撤回及理由，再由程序关联有效前序。验收应同时覆盖没有可用前序、新证据支持旧判断、新证据推翻旧判断，并允许分析员回到原始依据。[交付合同](../../../services/api/app/socai2/baseline_delivery_contract.py#L55) · [有效输出结构与程序恢复](../../../services/api/app/socai2/case_followup_output.py#L87)

## 8. 显式重分析

核心服务另有一次在同一 Run 中纳入新证据、重新形成七节 `Analysis` 的入口。它取旧初始业务视图的范围、成员、问题和来源状态，加入新查询、图关系、上次分析与跟进，以及 Deep 答案。它与外部 Case 的重新调查任务有各自的入口。正常 C6 在共用方法内提前转入自己的材料构造器，因此显式重分析的问题范围缺陷不能直接套到正常 C6。[核心服务](../../../services/api/app/socai2/baseline_service.py#L124) · [两条输入路径](../../../services/api/app/socai2/baseline_reanalysis.py#L28) · [C6 专用构造器](../../../services/api/app/socai2/case_followup_loader.py#L93)

**已复现成员归属扩大。** 显式重分析将 Deep 答案的消息条目和后台引用映射都赋为本案所有成员。离线使用双成员、问题仅属一名成员的结构探针，调用当前输入构造器，以替身提供存储及取证视图，保留实际 profile 检查、选材、组装与来源映射。结果是问题范围 1，消息标注 2，来源映射也标注 2。若未来把该入口接入正常编排，后续判断可能将局部结论推广到其他成员。建议按冻结 `question_id` 恢复题目范围，分别保留原始证据自身的归属；验收应同时断言模型可见范围、后台别名映射和进入后续综合的范围。[显式重分析的两处赋值](../../../services/api/app/socai2/baseline_reanalysis.py#L105) · [正常 C6 的对应处理](../../../services/api/app/socai2/case_followup_input.py#L518)

## 本步验证及后续顺序

| 依据 | 本轮结果 | 能回答的问题 |
| --- | --- | --- |
| 12 个定向 pytest 节点，含参数化 | 20 项通过 | A 的证据角色、有效空值和历史视图；I 的旧 A 拒用及来源去重；C3 任务筛选和缺节合并；Deep 的绑定、归属及查询状态；C6 的支持与反证依赖 |
| 显式重分析输入探针 | 已复现窄问题扩大到全案，消息与后台映射一致扩大 | 可以将该项列为输入合同缺陷；该入口的出现频率、线上影响仍未知 |
| 显式重分析的既有集成检查 | 它是数据库检查集的内嵌函数，不能作为独立 pytest 节点收集；本步未运行该数据库检查集 | 探针验证到输入构造层，持久化、最终采用及真实模型正文保留为未验边界 |

优先修正可能改变“结论属于谁”的范围错误。随后先做缺节补答的依赖筛选，再做 Deep 按问题选材。A/I 标签合并可独立推进。I 的输出调整与 C6 复用初判涉及下游交付，需要单独核对合同。这里的优先级依据是可能影响的判断及代码中的重传机制，本步未测真实流量、token、成本和分析准确率。第 4 步沿上述八种请求形态核对出错后的业务去向，分别确认可用原答、能否补答和分析员看到的状态。[A 输入用例](../../../services/api/tests/test_socai2_alert_model_boundary.py) · [I 输入用例](../../../services/api/tests/test_socai2_incident_model_boundary.py) · [C3 输入用例](../../../services/api/tests/test_socai2_case_model_boundary.py) · [查询分支约束](../../../services/api/tests/test_socai2_execution_schema.py) · [Deep/C6 输入用例](../../../services/api/tests/test_socai2_case_followup_boundary.py) · [既有重分析集成检查](../../../services/api/tests/test_socai2_baseline_deep.py#L302)
