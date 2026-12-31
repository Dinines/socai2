# 需求原件与当前交付范围

本轮已冻结的交付项、人工步骤和平台待办见[1.2 功能说明](features-1.2.md)。历史差距分析及原始 Word 保留原文。

[AI SOC2.docx](AI%20SOC2.docx)是需求原件。请按[业务流程](../design/alert-lifecycle-20261229.md)、[模块接口](../integration/README.md)和[当前进度](../../PROGRESS.md)核对实际交付。socai2 负责已接收告警的归并、分诊、事件诊断、案件调查和相关查询。平台侧统计接入、助手场景和 BDW 管理见[后端清单](../integration/backend-handoff-20261230/README.md)。

[12 月需求差距分析](socai2-functional-gaps-20261228.md)、[初始评估](../operations/tender-requirements-assessment-20261022.md)和[35 个子组、164 条功能细项](socai2-requirements-matrix-20261022.md)保留各次对照时点。原件中的全产品要求与本服务的实现范围分别核对。

## 来源与提取记录

- 日常阅读：[需求全文 Markdown](ai-soc2-requirements.md)，从同一原件完整提取正文、表格与3张插图，保留 Pnnn 定位。
- 之前已整理的版本：[标书明确需求与覆盖对照](ai-soc2-requirements-coverage.md)，含35个功能子组、164条功能细项及 REQ-P 编号。旧工程覆盖状态仅作历史对照，不继承为新项目进度。
- 最新且唯一权威需求：[AI SOC2.docx](AI%20SOC2.docx)。
- 原件来源：旧工程 `SOCAI/docs/AI SOC2.docx`，本次按原字节复制，没有重排、编辑或改写。
- SHA-256：`18880085144dbe2222a1eb8a17539b3bf1c7b452a23b1fa680d1a467869f2697`。
- 文档原件是完整产品需求；移植原版可运行不等于全部需求满足。
- [Markdown 来源与提取校验](markdown-source.json)：413个段落（387个非空文本段）、3张表、3个插图原件的来源/hash。

历史的定制化修订版不覆盖此原件。旧工程覆盖表可以作为后续差距分析的线索，但其“已实现/未实现”是旧系统时点，不能直接用于新移植版本。

新项目在服务端职责范围内建立需求—模块—场景—证据对应，不把完整产品清单、旧OpenSpec或旧接口的全部未完成任务当作本轮实施要求。需求原件、阅读版和旧覆盖表的版本/hash继续保留，当前进度只在[PROGRESS](../../PROGRESS.md)维护。
