# 第一步　从新告警诊断到 Case 再次接手

审计日期为 2026-12-03。范围是本地 V1.1 工作树的正常服务端入口、保存与读取合同。依据为控制流和定向离线测试。目标环境实际任务时序、页面呈现和模型结论质量仍待运行证据核验。

## 分析员经历的完整流程

**新告警先有自己的判断，事件再解释一组告警，Case 处理需要持续跟进的问题。** 服务端为每条新入库告警登记独立的告警分诊任务（A）。若此次入站同时创建事件，还会登记事件首次诊断任务（I）。A 和 I 的执行资格按各自的主体判断，因此 I 首轮可能先拿到原始成员材料，稍后才读到 A 的分诊。若告警归入已有事件，新告警仍会登记 A，I 的后轮由有效业务材料的变化驱动。[入站登记](../../../services/fusion/app/services/socai2_sink.py#L176) · [调度资格](../../../services/api/app/socai2/analysis_dispatch_store.py#L48) · [事件更新检查](../../../services/api/app/socai2/analysis_incident_executor.py#L78)

```mermaid
flowchart TD
    In["新告警入站、去重并关联事件"] --> A["登记单告警分诊 A"]
    In --> Event{"事件是否首次形成"}
    A --> AR["保存这条告警的分诊、依据与建议"]
    Event -->|新事件| I["登记首次事件诊断 I"]
    Event -->|已有事件新增成员| Check["周期检查或分析员手动检查"]
    AR -. 可用分诊进入事件输入 .-> I
    AR -. 晚到分诊成为可比较的变化 .-> Check
    Check -->|符合条件且材料有变化| I2["登记事件后轮诊断"]
    I --> IR["保存事件判断、已覆盖成员和待核问题"]
    I2 --> IR
    In --> Select["分析员选择告警或事件，创建或关联 Case"]
    Select -->|新建| C["新建 Case 登记首轮调查"]
    Select -->|关联到已有 Case| Member["保存成员、归属与范围变化"]
    IR --> Follow["已关联事件的当前接收 Case 检查新材料和成员"]
    Follow -->|符合更新条件| C2["登记 Case 后轮调查"]
    C --> Work["领取时冻结本轮输入，初判、按需补查、最终综合"]
    C2 --> Work
    Work --> Read["再次打开 Case，读取结果、来源、人工任务及当前采用判断"]
    Member --> Read
```

图中“登记”表示任务已受理。事件输入取领取时可用且与材料相符的分诊。A 后到时是否再起 I，还取决于该告警是否在本轮选择范围、事件是否可检查、程序是否检测到有效变化。图中的自动跟随只适用于已经建立接收关系的 Case。[事件材料选择](../../../services/api/app/socai2/incident_inputs.py#L6) · [分诊与材料配对](../../../services/api/app/socai2/stage_inputs.py#L124) · [Case 跟随条件](../../../services/api/app/socai2/case_update_scanner.py#L28)

## 模块交接

| 产品动作 | 谁处理、交给谁 | 分析员接手时应能区分 |
| --- | --- | --- |
| 接收告警，决定归入哪个事件 | Fusion 去重和相关，保存告警材料与事件成员关系。同一事务登记相应的首次任务。 | 告警已归并、告警正在分诊、事件正在诊断是三个状态。[入站处理](../../../services/fusion/app/services/fusion_engine.py#L149) · [任务登记](../../../services/fusion/app/services/socai2_analysis_tasks.py#L24) |
| 判断一条告警 | A 独立调用模型。成功时保存该告警的判断、置信度、理由、证据和建议；更新当前分诊指针还要满足新鲜度等条件。供告警详情和相关事件读取。 | 告警原始观察、检测附带的标签和分诊意见具有不同证据角色。单条告警的判断有自己的依据和状态。[A 调用](../../../services/api/app/socai2/alert_basic_executor.py#L134) · [结果及指针](../../../services/api/app/socai2/stage_results.py#L312) |
| 解释一个事件 | I 读取选择范围内的成员材料及有效分诊、反馈，形成事件结论、成员覆盖、跨成员发现和待核事项。I 接收既定成员关系，Case 可冻结适用于本案范围的诊断材料。 | 全事件包含哪些告警、本轮选入哪些、模型实际研判了哪些，需要分别可读。跨成员发现保留原范围。[I 调用](../../../services/api/app/socai2/incident_diagnosis_executor.py#L144) · [覆盖计算](../../../services/api/app/socai2/incident_delivery.py#L32) · [Case 接收事件材料](../../../services/api/app/socai2/case_incident_material.py#L157) |
| 启动持续调查 | 分析员显式选择告警或整个事件创建根 Case。新建 Case 登记首轮调查。将事件关联到 Case 会指定当前接收者；只选个别告警时，其他成员有各自的关联范围。 | “有一个事件”“已有 Case 引用该事件”“这个 Case 接收事件后续变化”分别有证据。达到容量条件时还可能创建关联续案。[建案与关联](../../../services/api/app/socai2/case_relations.py#L35) · [接收归属](../../../services/api/app/socai2/case_allocation.py#L98) · [新案首轮](../../../services/api/app/socai2/case_allocation.py#L195) |
| 解释、补查、形成候选结论 | Case 冻结本轮材料。初判提出解释和未决问题，确定查询可直接执行，Deep 可围绕单问题读取新证据，证据图由程序从留存材料构建，最终综合给出本案判断和建议。 | 一次模型建议、一次真实查询、一个查询结果、一次人工反馈和一项实际处置，各自记录来源。后续人工工作可以关联回 Case。[Case 编排](../../../services/api/app/socai2/baseline_executor.py#L91) · [人工任务](../../../services/api/app/socai2/human_task_service.py#L81) |
| 退出后再次接手，决定采用或关闭 | 历史、Run、结果、成员关系和任务各有读取入口。采用预览核对当前范围、新鲜度和未完工作，显式采用后才记录该操作；关闭与重开有独立入口。 | 本轮产出、系统收尾、当前采用的判断、案件生命周期分别可查。公共调查提交支持检查与重跑，Case 自由提问接口仍为预留。[历史与采用](../../../services/api/investigation_http/external_routes/cases.py#L208) · [任务读取](../../../services/api/investigation_http/external_routes/tasks.py#L44) · [调查提交](../../../services/api/investigation_http/analysis_submission_contracts.py#L11) · [提问路由](../../../services/api/investigation_http/external_routes/case_ai.py#L42) |

## 新告警加入已有 Case 时的三个分支

1. **同一个事件新增了成员。** 新告警先有自己的 A 任务。事件检查比较选定成员和有效分诊等业务材料。适用的事件诊断可用后，自动跟随才会向当前接收 Case 分配新增成员，过滤同一续案链已有或人工排除的告警。有已完成前序时，Case 自动检查比较适用的事件分析和有效人工反馈，再决定是否受理后轮调查。[事件变化](../../../services/api/app/socai2/incident_inputs.py#L36) · [跟随与受理](../../../services/api/app/socai2/case_update_scanner.py#L81) · [自动比较](../../../services/api/app/socai2/case_update_inputs.py#L73)
2. **分析员只选中一条新告警加入已有 Case。** 这次操作改变所选成员和案件范围；若仍由已有 Case 接收，分配回执只为新创建的 Case 登记首轮任务。后续手动检查会考虑成员及可用业务材料。分析员应能分别看见“已加入案件”和“哪一轮已分析它”。[显式关联](../../../services/api/app/socai2/case_relations.py#L54) · [分配回执](../../../services/api/app/socai2/case_allocation.py#L195) · [手动检查取材](../../../services/api/app/socai2/analysis_case_executor.py#L87)
3. **新告警到达时已有 Run 在执行，或分析员此前已退出。** 已领取的 Run 按冻结输入保存结果，新材料由后续符合条件的 Run 使用。重新打开 Case 可以读取案件历史、待办和冻结材料。公共提问路由的当前状态表明，“恢复办理一个 Case”与“恢复一段能直接追问模型的聊天”需要分别审计。[冻结与读回](../../../services/api/app/socai2/baseline_store.py#L274) · [同主体执行控制](../../../services/api/app/socai2/analysis_task_store.py#L149) · [案件故事](../../../services/api/investigation_http/external_routes/story.py#L35)

## 产品判断与下一步

保留 A、I 和 Case 三层。A 回答单条告警是否值得关注及依据，I 回答哪些成员支持同一个事件解释以及还有哪些差异，Case 承担持续核查、人工协作和判断修订。产品最需要补清的交接有两处。

- **A 晚于首次 I 时，后续接手人能否看清 I 用了哪版分诊。** 产品期望按 A → I 阅读。现有调度允许 I 使用当时可得材料先出结果，后来的有效分诊可触发新一轮检查。建议在事件读取处优先核对已用、缺失、迟到后已更新三种情况，借此决定是否真的需要增加等待策略。[事件读回](../../../services/api/app/socai2/stage_reader.py#L58)
- **新成员到达后，如何从上轮未决问题继续。** 案件历史、成员、来源和人工任务已有持久化入口。下一步应核实系统能否从当前待核问题定位上轮依据、本轮新增告警及查询结果、受影响的判断和仍缺的材料。只有这些依赖明确后，才适合评估连续对话、选择性取回及上下文压缩。[后续审计计划](investigation-product-design-audit-plan-20261203.md)

厂商对照提供四个可用于产品走查的操作。Defender XDR 允许从事件查看告警、资产和证据，适合核对 I 到原始成员的回查。Microsoft Sentinel 让分析员围绕假设记录查询和发现，适合核对 Case 的未决问题。SentinelOne 的 Threat Center 区分检测时端点状态和当前状态，可用来检查跨轮时间语义。CrowdStrike 的 Falcon 演示从潜在涉及对象进一步核实实际活动，可用来检查事件成员、可能影响与已有证据支持的影响范围。[Defender XDR](https://learn.microsoft.com/en-us/defender-xdr/investigate-incident-cases) · [Microsoft Sentinel](https://learn.microsoft.com/en-us/azure/sentinel/hunts) · [SentinelOne](https://www.sentinelone.com/blog/feature-spotlight-introducing-the-new-threat-center/) · [CrowdStrike Falcon](https://www.crowdstrike.com/en-us/resources/tech-hub/endpoint-security/falcon-insight-xdr-walkthrough/)

## 验证记录

显式选择仓库 Case 调查策略，运行五个已有测试函数，含参数化情形，共 **9 项通过**。覆盖告警五字段恢复、事件拒用过期告警分诊及配对回执、Case 等待可用事件业务变化、非当前接收事件变更的手动检查，以及有效人工反馈触发更新。第一次单独运行 A 的检查时，进程未指定调查策略而在准备阶段终止，选择策略后定向复验通过。受理顺序、在途 Run 冻结和公共入口的判断来自控制流核对。本轮没有在线上重放新告警，实际延迟与真实模型判断质量未验证。[告警测试](../../../services/api/tests/test_socai2_alert_model_boundary.py#L180) · [事件测试](../../../services/api/tests/test_socai2_incident_model_boundary.py#L147) · [Case 测试](../../../services/api/tests/test_socai2_case_update_inputs.py#L63)
