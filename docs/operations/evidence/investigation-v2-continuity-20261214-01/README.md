# 连续调查首批核验

2026-12-14 · [分步计划](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/implementation-plan.md#连续调查首批并行验证与后续依赖) · [任务状态](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/../tasks.md#当前范围与顺序)

**本机已可从原题候选查看模型如何使用人工反馈。** 打开[案件列表](http://127.0.0.1:4188/cases) → 案件详情 → 协作与跟进 → War Room → 原题 → 复核候选答复 → 任务反馈对本题的影响。点「查看原反馈」核对当时的人工任务修订。此次只回查两个旧案，未确认题答、改判、投递 Kafka、调用模型或更新共享站。

## 复核人能看到什么

| 已有记录 | 本次只读结果 |
| --- | --- |
| [前批有取舍案](../investigation-v2-war-room-kafka-20261214-02/README.md#从哪里核实) | 原题 1 条反馈显示「采纳」，理由及影响与原答一致，能打开第 2 版原反馈。候选仍可复核，正式答复 0。另一道报告目录题仍未决，整案总判断没有直接引用该反馈 |
| [更早的收尾中断案](../investigation-v2-war-room-kafka-20261214-01/README.md) | 该题当时没有收到任务反馈，`[]` 不展示取舍段。保留「本题可复核，整案收尾未完成」。正式答复 0，整案沿用首轮判断 |

[原题记忆设计](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/task-memory.md#连续调查中怎样核对原题的人工材料)对应 [06 核查](06.md)。[verify_question_additions](../../../../services/api/app/socai2/investigation_task_feedback.py) 用 C1、题版和发出材料核对每条反馈的来源，只有绑定唯一且仍有效的候选才交给 [candidate_option](../../../../services/api/app/socai2/investigation_war_room_options.py) 按原答顺序投影。已有取舍却无法核实来源的候选不可办。

[办理合同](../../../integration/case-war-room-actions.openapi.json)沿用 `GET /api/v1/socai2/cases/{case_id}/war-room/actions`。每个 `questions[].candidates[].feedback_checks[]` 仅含六项。任务 `task_id` 和修订 `task_revision_id` 均为 UUID，`revision` 是正整数版号，`decision` 为 `adopted | partial | pending | not_adopted`，`reason` 与 `impact` 为非空白原文。旧服务缺字段与空数组都不能解读为「未采纳」。

[产品设计](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/war-room-product.md#在候选答复里核对人工任务反馈)对应 [02 平台和 Web](02.md)。先装兼容读取，再装[原生服务和调度器](07.md)。首次打开原反馈时还多查了一次调查任务，返回 404。按页签区分两类任务号后，[08 独立核对](08.md#原生平台和页面分开核实)的 41 份已记录同源响应均为 GET 200。四个时点的 32 份平台响应与原生一致，两案各 13 张业务表和合计 217 份调查工件保持不变。两案目标均恰为当前版，旧版跳转另在受控浏览器验证。平台全局就绪仍返回既有 503。

## 大案处理到了哪一步

[整案与原题设计](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/batch-analysis.md#r4-本轮整案与原题连续核查设计)的前两步已加载。验收范围如下。

- [05 分组](05.md)的 [check_part](../../../../services/api/app/socai2/case_group_contract.py) 按计划版本、实际请求和成员归属校验。v2 只允许一个有序观察数组，正反两号不能相同。v1 保持旧协议。隔离库中用受控模型核 C3、C6 两组和[跨组综合](../../../../services/api/app/socai2/case_group_synthesis.py)，末组独有的反向依据保留。临时库和网络[已回收](06.md)。
- [07 初判](07-diagnosis.md)定位到 HTTP 读取超时。只有普通非分组 C3 首次请求经 [complete_c3_initial](../../../../services/api/app/socai2/baseline_analysis_model.py) 在本机把读等待设为 600 秒，仍受整轮剩余时间和收尾预留限制。[受控验证](07-fix.md)未覆盖真实慢响应。原轮是否送达和用量仍未知。

[两个 32 条旧案的冻结计量](08.md#05-两次旧案的离线计量各能证明什么)均按 31 + 1 分组。各组局部预留较 v1 多 31 令牌。第一案 C3 原综合预检为 77,922，超过 65,536，未发。[后续复用历史引用的离线复算](../investigation-v2-closure-20261214-01/06.md)改过输入，单次为 59,708，按原组宽对照的 C3、C6 综合分别为 63,589 和 61,326。第二案 C3 没有有效内容，C6 综合含预留为 65,338，仅余 198。原轮只发首组且未通过校验。

**接下来**先按题级调用前的实际材料预留收尾预算，再分案验证完整初判后的跨组综合与同题多包。单独回应的逐条取舍、迟到反馈变更与撤回、异人改派、正式确认及人工判断保护各自留待实测。
