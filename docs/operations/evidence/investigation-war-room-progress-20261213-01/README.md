# War Room 整案进展首屏

2026-12-13 · 产品组件离线验证通过。本记录覆盖[本步设计](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/war-room-product.md#产品首屏的整案进展)，未访问常驻站或业务服务，未部署，未调用模型。

## 本步交付

SpiritHub 已关联工作树 `codex/investigation-v2-war-room` 中的 `web/src/features/soc-cases/`。案件详情沿用 `/cases/:caseId/war-room`，首屏先读当前判断、最新进展、主要疑点及下一步，再看 AI 调查发现与人工核查。问题、答复编号、分派与原始引用保留在详情中。图谱继续用原有四个场景。

| 位置 | 现有只读来源与显示条件 |
| --- | --- |
| 当前判断 | `CaseWorkbenchDetail.tsx` 传入已核对案号的案件详情。`case-assessment.ts` 和 `CaseInfoAssessment.tsx` 与作战室复用判断标识、判定与时效口径。`CaseRoomProgress.tsx` 核对当前采用标识、来源、有效性和采用时间，区分正文来源与采用方式。系统收尾单列。来源仅存结果标识时走调查历史已有的 `?result=` 原轮解析。|
| 最新进展 | 读取 `/war-room` 默认记忆区间内的入案、更正、换版与正式答复，合并最近基础调查状态和已完成任务当前版本的反馈。按可核对的记录时间排序，最多三条。只有严格晚于有效形成时间的记录才列在“判断形成后”。没有可证明的后续条目时保留最近记录，不宣称没有变化。|
| 主要疑点与下一步 | 按服务给出的 `handover.followup_question_ids` 顺序列出前两项，定位到原题，按所选问题进入查依据。无题与整案无判断分开。仍可单独对比记忆区间和查看改派。|
| AI 调查发现 | `/history` 首屏按接口顺序选择本案最近可见基础调查，通过 `/results/:resultId` 再核案件、原轮、结果及其来源、状态。展示保存的观察、推断、待查项及各自原范围、支持、反证和限制。撤回项不展示，部分交付单列。最近一轮与已采用判断可以来自不同结果。|
| 人工核查 | `/tasks` 首页核对案件、任务与当前修订。最近完成反馈链接固定完成版本，未完成任务按原任务打开。跟进题和人工任务分别展示。|

所有路径后缀均基于同一案件。复用已有刷新入口和活跃调查轮询，案件版本、判断或调查状态变化时更新相关读取。加载与错误按来源分开。无新增写操作，无需保存迁移。

## 直接验证

- 实施前运行 `openspec validate complete-socai2-investigation-chain --strict --no-interactive` 通过。
- SpiritHub 的 `web` 目录运行 Vitest，覆盖 `CaseWarRoom`、`CaseGraph`、`CaseGraphClues`、`CaseWorkbench`、`CaseInfo`、`CaseInvestigationHistory`、`CaseTasks` 七个测试文件，共 46 项通过。`npm run typecheck` 全量通过。
- 新增或调整的 `CaseWarRoom.test.tsx` 使用接口替身。核对 GET 路径和次数、无题仍有判断、采用方式和时效、判断原轮与最新轮分离、系统说明、错案错轮及修订不符、部分交付、时间边界、人工反馈链接、手动刷新、定位原题和图谱入口。
- 临时内存构建真实组件和样式，使用离线 Chrome 及本地替身。在 1280 与 375 像素宽度分别切换明暗主题，核对并排与纵排、展开前后无水平溢出、疑点展开后焦点落到原题、发现详情展开。四组通过，页面无异常和网络请求。仅测组件容器。
- 定向 Oxlint 退出成功，仍有四项既有提示。`CaseWarRoom.tsx` 中供图谱复用的两个非组件导出触发快速刷新提示，`CaseWorkbenchDetail.tsx` 中两处对话框状态同步触发 effect 提示。

## 留待联验

当前分别读取已加载的案件详情、案内记忆默认区间、调查历史和任务首页，来源可能在不同时间更新。不能据此认定某条后来反馈已被或尚未被某轮分析采用。要证明这点，需调查层提供冻结输入与材料、任务修订的明确对应关系，并接入平台转发。常驻站的真实登录、同案读回和部署仍需另验。独立案情摘要未接入。
