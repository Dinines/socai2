## MODIFIED Requirements

### Requirement: Knowledge selection checks purpose and comparable applicability conditions
C2 SHALL 在现有三目的检索中，以冻结材料的主题、原角色和 profile 指定的结构条件选择资料。系统 MUST 保留同租户／资料类型／目的过滤，以及历史窗口和当前成员排除；有明确适用条件冲突或缺必要条件的候选不得仅因相似度达标而进入模型。取证指引也可由知识作者声明适用的冻结业务问题，作为方法资料的适用依据。系统 SHALL 在同一查询成员的实际题目范围内核对该声明，保留文档已有技术条件并排除冲突或无法核对的必要条件。相同目的、主题和实际范围的查询可合并，但必须保留全部查询来源。

#### Scenario: A similar document belongs to an incompatible topic
- **WHEN** 候选相似度达标，但存在同语义、同命名空间的主题条件冲突，或缺少该目的必要条件
- **THEN** 候选被排除并记录原因；候选全被筛掉与原始无命中、未查、来源失败分别显示，不再补搜凑满

#### Scenario: Applicable knowledge is selected within existing limits
- **WHEN** 候选目的正确，至少一个声明的主题条件匹配、没有已知冲突，或是明确标注适用该主题的通用技术／方法资料
- **THEN** 在配置上限内回读核原文并选入，保留条件／未知和使用限制；相似度不作为事实置信度，历史卡片不能走通用兜底

#### Scenario: An authored method is applicable to one frozen investigation question
- **WHEN** 已召回的取证指引声明一个或多个业务问题，当前查询成员属于其中至少一道题，且其余已声明条件都可满足
- **THEN** C2 冻结文档版本、原查询行及命中的题目与成员。C3 只展示一次方法及其题目范围，Deep 按本题和成员选入，C6 按仍需核查的题目和成员选入。阶段目的规则、容量和前序引用恢复继续生效。

#### Scenario: No authorized question or technical condition matches
- **WHEN** 声明只命中未知题号、程序覆盖题或范围外成员，或声明的技术条件与材料冲突、无法核对
- **THEN** 回执保留候选与排除原因。没有题目声明的资料继续按现有主题规则筛选，技术解释和历史参考沿用各自的适用依据。

#### Scenario: Final delivery cites a question-scoped guide
- **WHEN** C6 的业务问题逐句支持／反证，或有题号的后续指令引用带适用题号的指引
- **THEN** 系统 SHALL 按冻结请求中允许的用途及同一出处上的题号、成员签收引用。问题判断须有适用的本题成员，显式列出目标的指令须覆盖所列各成员。题号或成员不符时记录该单元的位置和拒收原因，其余有效单元及原答可独立查回。不同用途可以分别满足条件，历史无题号资料仍按原合同签收。
