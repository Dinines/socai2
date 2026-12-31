# 知识、案内记忆与人工经验

[调查流程](README.md) · [平台知识与助手接口](../integration/spirithub-assistant.openapi.json) · [调查服务经验操作](../integration/experience-review.openapi.json) · [运营统计](../integration/backend-handoff-20261230/statistics.md)

## 回答不同的问题

| 材料 | 解决的问题 | 使用限制 |
|---|---|---|
| 当前告警原文、活动和业务观察 | 本次发生了什么 | 指向实际对象和时间。没查到与查询失败分开 |
| 知识条目 | 应该怎样理解规则、活动或处置要求 | 按适用条件筛选。被检索、选入、引用和采纳分别记录，条目本身不能证明本次活动 |
| 历史判断 | 相似场景以前如何处理 | 核对历史适用范围和原结论。相似活动不能自动继承原结论 |
| 同案记忆 | 上一轮哪些问题已有答复，哪些依据发生变化 | 按案件和问题保留来源、证据、版本和变化。原题答复不能自动成为整案判断 |
| 人工经验 | 可否把经验证的判断推荐给其他调查 | 先推荐，由人审核发布。正式引用回到具体版本 |

## 从检索到引用

1. 告警以本条活动和待判风险构造查询。事件以成员之间的关联与差异选择材料。案件围绕具体问题补证。三个阶段都按需查询，不要求每次命中。
2. [查询计划](../../services/api/app/socai2/knowledge_query_plan.py)和[适用性](../../services/api/app/socai2/knowledge_applicability.py)决定可用材料。程序记录来源和选择结果，模型只接收本环节需要的内容。
3. [通用使用记录](../../services/api/app/socai2/knowledge_ledger.py)及[案件逐题记录](../../services/api/app/socai2/case_knowledge_ledger.py)关联运行、步骤、选材、引用及使用。页面应能回查哪个问题使用了哪项依据。检索成功不能直接计作引用或采纳。
4. 回查具体轮次用 `GET /api/v1/socai2/analysis-runs/{run_id}/steps`。统计用 `GET /api/v1/socai2/statistics/knowledge`，按目录核对分母及未知项。

## 在办案件怎样延续

以 `/api/v1/socai2/cases/{case_id}` 为前缀。先读 [GET war-room](../integration/case-war-room.openapi.json)。`sequence` 指定历史位置，`since_sequence` 用于核对指定位置之后的变化。按合同传参，切换案件时重新取该案进度。

- 人工回复与委托交付保留题目和版本。核准答复、提起同题补查和调整方向分别走[办理动作](../integration/case-war-room-actions.openapi.json)和[复核接口](../integration/case-war-room-reviews.openapi.json)。
- [案内记忆](../../services/api/app/socai2/investigation_memory.py)核对成员流入、纠正和材料修订。后到告警先记录变化，核对原题覆盖，再决定是否补查。旧轮引用保持原样。
- [更新状态](../integration/change-updates.openapi.json)说明还有什么没处理。`GET assessments` 核对正式判断。评论、回复和助手建议均不能替代采用动作。

## 怎样形成可复用经验

[推荐程序](../../services/api/app/socai2/experience_recommendations.py)从当前有效的告警人工反馈和案件人工判断中提取可比条件。要求有依据、明确方向和可追溯的完整材料。整案判断按完整成员组合比较。

- 普通经验至少两次独立验证。同批操作、同一材料、同一事件或同一案件延续关系存在重合时合并计数，间接重合也合并。
- 恶意与非恶意方向发生明确反转的重要人工改判，一次即可推荐。对立依据保留供审核。
- 用 `GET /api/v1/socai2/experiences/recommendations` 看候选与来源版本。平台 `/api/v1/knowledge/investigation-experiences` 提供列表和 `/draft`、`/publish`、`/withdraw` 三项操作。平台与调查服务的路径有差异，按[接口目录](../integration/README.md)选用。
- 推荐、发布、被具体调查检索、被模型引用、由人工采纳是不同事实。验收时分别检查候选来源、版本和使用记录，不能只凭知识库有条目就宣称已参与调查。
