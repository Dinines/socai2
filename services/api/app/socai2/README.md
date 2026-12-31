# 调查核心用例

[业务流程](../../../../docs/design/alert-lifecycle-20261229.md) · [调查设计](../../../../docs/investigation/README.md) · [HTTP 端口和适配器](../../investigation_http/README.md)

| 要核对的流程 | 代码入口 | 要读回的结果 |
|---|---|---|
| [Fusion 入站](../../../fusion/README.md)后的任务与变更 | [调度器](analysis_dispatcher.py) · [变化处理](change_work.py) | 任务、尝试、冻结范围与后到变化 |
| 事件首次升案、接收与续建 | [升案](incident_escalation.py) · [分配](case_allocation.py) | 接收案、成员与首轮任务 |
| 主动案与扩围 | [准备](case_preparation.py) · [计划](investigation_plan.py) · [确认](case_plan_start.py) · [范围](case_scope.py) | 计划、范围、确认版本与实际轮次 |
| 记忆和经验 | [原题](investigation_memory.py) · [知识](case_knowledge_ledger.py) · [推荐](experience_recommendations.py) | 问题和依据的变化、逐题使用、独立验证及建议版本 |
| 攻击链与报告 | [攻击链](case_attack_chain.py) · [人工复核](case_attack_review.py) · [部分交付](case_partial_report.py) · [版本](case_report_editions.py) | 原版、核改记录与缺失材料 |
| 正式判断 | [采用](case_adoption.py) · [判断来源](case_assessment_sources.py) | 当前判断及其依据、前版和操作人 |

外部业务操作由 HTTP 端口调用核心。核心不反向依赖对外路由。实际取数以[当前接口](../../../../docs/integration/README.md)和[调查库结构](../../../../deploy/database/CURRENT.md)为准。
