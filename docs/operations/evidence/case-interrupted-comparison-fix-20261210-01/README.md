# 中断后的报告如何交代上一轮

2026 年 12 月 10 日，在本机复用此前两案的业务流程。原问题是第三轮已经知道第二轮失败，报告却仍写成首次调查。原因是首次调查和前轮失败都没有可比 Result。中断收尾现与正常收口共用 C1 冻结的前轮选择，报告分别说明前轮可比性与本轮能否形成变化判断。[原问题及验收条件](../case-interrupted-comparison-20261209-01/README.md) · [实施设计](../../../../openspec/changes/complete-socai2-investigation-chain/investigation-design-roadmap-20261203.md#第二步实施与验收安排)

| 情形 | 报告、执行及采用的实际结果 |
| --- | --- |
| 第一次调查即中断 | 案件历史、Run 和冻结输入均无直接前轮。C6 明细、独立 JSON 和 Markdown 一致记为首次。工作台显示“首次调查”。本轮执行为 `unknown`，正式 Result 为 0。系统收尾说明指向本轮报告工件。首次对照（本机留存 `../../../../deliverables/investigation-validation-20261106/processing-audit/cases/5d87d5d51f1bfb773400410a538599ea173397e3041bf75599ceddcb413128f1.html`） |
| 第一轮已采用，第二轮失败，第三轮中断 | 三份报告均记为 `not_comparable`。JSON 和 Markdown 留存直接前轮身份及冻结原因 `previous_run_not_completed`。工作台写明直接前轮未成功完成、本轮中断，点击“打开直接前轮（失败）”进入第二轮。第三轮仍为 `unknown`，该轮正式 Result 为 0，当前采用判断仍指向第一轮的 Result。有失败前轮的第三轮（本机留存 `../../../../deliverables/investigation-validation-20261106/processing-audit/cases/eddce23d44470f79fc339adee7b655cbd1132b49a9aac212740c60bf979c4917.html`） |

报告使用领取时保存的原因。该原因只说明前轮未成功完成，工作台在链接上显示所指 Run 的实际状态。另用第二轮的冻结输入核实，正常收口仍能定位第一轮可比 Result。当前轮没有有效结论时，即使前轮可比，也会保留“无法比较”。缺少冻结选择的旧输入保留原因缺失的说明。

两案在现有 PostgreSQL 实例的临时库中运行，在同一网关配置位置注入超时。首轮采用走真实结果发布和采用路径，首轮业务结论由测试提供。核对覆盖任务领取、C1、异常收尾、正式业务 HTTP、4177 的两份快照及浏览器点击。两案目标轮均未派发模型或工具。23 项定向回归通过，原有 114 个工作台条目及其详情文件保持一致。本批临时库、测试浏览器及查阅服务均已释放。结构化验收回执（本机留存 `checks.json`）
