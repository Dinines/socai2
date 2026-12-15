# 函数索引

[按业务主线阅读](README.md) · [请求与返回接口](ports.md) · [共同上下文与失败类型](shared.pyi)

本索引按设计签名整理。点击业务动作查看调用规则，点击函数名定位完整签名，点击输入或输出类型查看字段。下表省略每个调用的首参 `ctx: Context` 和失败返回 `Failure`。最后一列列出关联调用，“异步”表示提交后再交给下游。带条件的分支以各节说明为准，空白表示本设计未展开其他业务函数。

## 告警接收与分诊

| 业务动作 | 入口和子函数 | 输入 | 成功输出 | 关联调用 |
| --- | --- | --- | --- | --- |
| [接收告警](01-intake.md#L9) | [`accept_alert`](intake.pyi#L64) | `command` [AcceptAlert](wire.pyi#L17) | [Receipt](wire.pyi#L38) | [`check_delivery`](intake.pyi#L66)<br>[`inspect_report`](intake.pyi#L67)<br>[`classify_report`](intake.pyi#L68)<br>[`commit_receipt`](intake.pyi#L69) |
| [批量接收](01-intake.md#L18) | [`accept_batch`](intake.pyi#L65) | `commands` list[[AcceptAlert](wire.pyi#L17)] | list[[Receipt](wire.pyi#L38)] | [`accept_alert`](intake.pyi#L64) |
| [核对投递](01-intake.md#L13) | [`check_delivery`](intake.pyi#L66) | `command` [AcceptAlert](wire.pyi#L17) | [Receipt](wire.pyi#L38) 或 None |  |
| [校验原件](01-intake.md#L14) | [`inspect_report`](intake.pyi#L67) | `command` [AcceptAlert](wire.pyi#L17) | [Inspected](intake.pyi#L26) |  |
| [辨重与版本判定](01-intake.md#L15) | [`classify_report`](intake.pyi#L68) | `report` [Inspected](intake.pyi#L26) | [Admission](intake.pyi#L33) |  |
| [保存接收结果](01-intake.md#L16) | [`commit_receipt`](intake.pyi#L69) | `report` [Inspected](intake.pyi#L26)<br>`decision` [Admission](intake.pyi#L33) | [Receipt](wire.pyi#L38) | [`append_change`](intake.pyi#L243)<br>异步 [`regroup_alert`](intake.pyi#L75)<br>异步 [`notify_urgent`](intake.pyi#L101)<br>异步 [`prepare_triage`](intake.pyi#L102) |
| [重新核实待定报告](01-intake.md#L19) | [`recheck_held`](intake.pyi#L70) | `receipt_id` str<br>`command` [AcceptAlert](wire.pyi#L17) | [Receipt](wire.pyi#L38) | [`get_receipt`](intake.pyi#L71)<br>[`accept_alert`](intake.pyi#L64) |
| [查询接收回执](01-intake.md#L20) | [`get_receipt`](intake.pyi#L71) | `query` [GetReceipt](wire.pyi#L31) | [Receipt](wire.pyi#L38) |  |
| [读取告警快照](01-intake.md#L21) | [`get_alert`](intake.pyi#L72) | `query` [GetAlert](wire.pyi#L49) | [Snapshot](wire.pyi#L72) |  |
| [读取实际观察](01-intake.md#L21) | [`get_observations`](intake.pyi#L73) | `facts_ref` str | list[[Evidence](shared.pyi#L42)] |  |
| [计算分组键](01-intake.md#L16) | [`group_key`](intake.pyi#L74) | `occurred_at` str 或 None<br>`facts` list[[Evidence](shared.pyi#L42)] | [GroupKey](intake.pyi#L41) 或 None |  |
| [更新告警组](01-intake.md#L28) | [`regroup_alert`](intake.pyi#L75) | `expected` [AlertChanged](wire.pyi#L141)<br>`rule_ref` str | [Snapshot](wire.pyi#L72) | [`get_observations`](intake.pyi#L73)<br>[`group_key`](intake.pyi#L74)<br>[`append_change`](intake.pyi#L243) |
| [展开告警组](01-intake.md#L29) | [`get_group`](intake.pyi#L76) | `group_id` str<br>`as_of` str | [GroupView](intake.pyi#L47) |  |
| [统计归并效果](01-intake.md#L30) | [`group_counts`](intake.pyi#L77) | `rule_ref` str<br>`start` str<br>`end` str<br>`as_of` str | [GroupCounts](intake.pyi#L56) |  |
| [紧急通知](01-intake.md#L34) | [`notify_urgent`](intake.pyi#L101) | `snapshot` [Snapshot](wire.pyi#L72) | list[[Ack](shared.pyi#L21)] |  |
| [准备分诊](01-intake.md#L36) | [`prepare_triage`](intake.pyi#L102) | `work` [TriageWork](intake.pyi#L80) | [TriageJob](wire.pyi#L114) | [`get_alert`](intake.pyi#L72)<br>[`get_observations`](intake.pyi#L73)<br>[`collect_context`](intake.pyi#L103)<br>[`plan_history`](intake.pyi#L104)<br>[`history_for_triage`](intake.pyi#L105)<br>[`freeze_job`](intake.pyi#L106) |
| [收集业务上下文](01-intake.md#L40) | [`collect_context`](intake.pyi#L103) | `snapshot` [Snapshot](wire.pyi#L72)<br>`facts` list[[Evidence](shared.pyi#L42)] | list[[Background](intake.pyi#L85)] |  |
| [规划历史查询](01-intake.md#L41) | [`plan_history`](intake.pyi#L104) | `snapshot` [Snapshot](wire.pyi#L72)<br>`facts` list[[Evidence](shared.pyi#L42)] | [FindHistory](wire.pyi#L85) 或 None |  |
| [执行分诊历史查询](01-intake.md#L42) | [`history_for_triage`](intake.pyi#L105) | `work` [TriageWork](intake.pyi#L80)<br>`query` [FindHistory](wire.pyi#L85) 或 None | [HistoryPage](wire.pyi#L105) | [`find_history`](history.pyi#L104) |
| [冻结分诊输入](01-intake.md#L44) | [`freeze_job`](intake.pyi#L106) | `basis` [Basis](intake.pyi#L91) | [TriageJob](wire.pyi#L114) | 异步 [`run_triage`](intake.pyi#L183) |
| [运行分诊](01-intake.md#L48) | [`run_triage`](intake.pyi#L183) | `job` [TriageJob](wire.pyi#L114) | [TriageResult](wire.pyi#L130) | [`begin_attempt`](intake.pyi#L184)<br>[`build_triage_input`](intake.pyi#L185)<br>[`call_triage_model`](intake.pyi#L186)<br>[`check_triage_reply`](intake.pyi#L187)<br>[`derive_factors`](intake.pyi#L232)<br>[`score_alert`](intake.pyi#L233)<br>[`finish_attempt`](intake.pyi#L189) |
| [登记运行尝试](01-intake.md#L52) | [`begin_attempt`](intake.pyi#L184) | `job` [TriageJob](wire.pyi#L114) | [Attempt](intake.pyi#L146) 或 [TriageResult](wire.pyi#L130) |  |
| [构造模型输入](01-intake.md#L53) | [`build_triage_input`](intake.pyi#L185) | `attempt` [Attempt](intake.pyi#L146) | [Prepared](intake.pyi#L152) | [`expand_hit`](history.pyi#L111) |
| [调用分诊模型](01-intake.md#L54) | [`call_triage_model`](intake.pyi#L186) | `attempt` [Attempt](intake.pyi#L146)<br>`prepared` [Prepared](intake.pyi#L152) | [Reply](intake.pyi#L159) |  |
| [校验分诊答复](01-intake.md#L55) | [`check_triage_reply`](intake.pyi#L187) | `attempt` [Attempt](intake.pyi#L146)<br>`prepared` [Prepared](intake.pyi#L152)<br>`reply` [Reply](intake.pyi#L159) | [Checked](intake.pyi#L164) | [`check_mapping`](intake.pyi#L188) |
| [核实映射依据](01-intake.md#L55) | [`check_mapping`](intake.pyi#L188) | `prepared` [Prepared](intake.pyi#L152)<br>`mapping` [Mapping](intake.pyi#L131) | list[[EvidenceRef](shared.pyi#L37)] |  |
| [保存本轮结果](01-intake.md#L56) | [`finish_attempt`](intake.pyi#L189) | `attempt` [Attempt](intake.pyi#L146)<br>`result` [Checked](intake.pyi#L164) 或 [Failure](shared.pyi#L11)<br>`factors` [Factors](intake.pyi#L194) 或 None<br>`risk` [Risk](wire.pyi#L56) 或 None | [TriageResult](wire.pyi#L130) | [`register_uses`](history.pyi#L113)<br>[`append_change`](intake.pyi#L243) |
| [查看分诊尝试](01-intake.md#L62) | [`get_attempt`](intake.pyi#L190) | `query` [GetAttempt](wire.pyi#L123) | [TriageResult](wire.pyi#L130) |  |
| [读取分诊判断](01-intake.md#L62) | [`get_assessment`](intake.pyi#L191) | `assessment_ref` str | [Assessment](intake.pyi#L174) |  |
| [提取评分依据](01-intake.md#L55) | [`derive_factors`](intake.pyi#L232) | `basis` [Basis](intake.pyi#L91)<br>`checked` [Checked](intake.pyi#L164) 或 None | [Factors](intake.pyi#L194) |  |
| [计算告警风险](01-intake.md#L55) | [`score_alert`](intake.pyi#L233) | `factors` [Factors](intake.pyi#L194)<br>`policy_ref` str 或 None | [Risk](wire.pyi#L56) |  |
| [读取评分依据](01-intake.md#L70) | [`get_factors`](intake.pyi#L234) | `factors_ref` str | [Factors](intake.pyi#L194) |  |
| [排列告警优先级](01-intake.md#L71) | [`prioritize_alerts`](intake.pyi#L235) | `changes` list[[AlertChanged](wire.pyi#L141)] | [PriorityView](intake.pyi#L215) |  |
| [重新评分](01-intake.md#L70) | [`rescore_alert`](intake.pyi#L236) | `expected` [AlertChanged](wire.pyi#L141)<br>`basis_ref` str | [Snapshot](wire.pyi#L72) | [`derive_factors`](intake.pyi#L232)<br>[`score_alert`](intake.pyi#L233)<br>[`append_change`](intake.pyi#L243) |
| [登记人工反馈](01-intake.md#L72) | [`record_feedback`](intake.pyi#L237) | `expected` [AlertChanged](wire.pyi#L141)<br>`feedback` [Feedback](intake.pyi#L206) | [Snapshot](wire.pyi#L72) | [`append_change`](intake.pyi#L243) |
| [读取人工反馈](01-intake.md#L72) | [`get_feedback`](intake.pyi#L238) | `feedback_ref` str | [Feedback](intake.pyi#L206) |  |
| [保存待核问题](01-intake.md#L73) | [`save_review`](intake.pyi#L239) | `expected` [AlertChanged](wire.pyi#L141)<br>`review` [Review](intake.pyi#L220) | [Snapshot](wire.pyi#L72) | [`append_change`](intake.pyi#L243) |
| [查看待核问题](01-intake.md#L73) | [`get_review`](intake.pyi#L240) | `review_ref` str | [Review](intake.pyi#L220) |  |
| [直接分配问题](01-intake.md#L74) | [`assign_review`](intake.pyi#L241) | `question` [QuestionRef](shared.pyi#L33)<br>`assignee_ref` str 或 None | [Ack](shared.pyi#L21) |  |
| [撤回失效依据](01-intake.md#L75) | [`invalidate_basis`](intake.pyi#L242) | `withdrawn` [EvidenceRef](shared.pyi#L37) | list[[AlertChanged](wire.pyi#L141)] | [`append_change`](intake.pyi#L243) |
| [写入告警变化](01-intake.md#L16) | [`append_change`](intake.pyi#L243) | `previous_no` int<br>`snapshot` [Snapshot](wire.pyi#L72) | [AlertChanged](wire.pyi#L141) | 异步 [`publish_alert_change`](intake.pyi#L244) |
| [投递变化消息](01-intake.md#L82) | [`publish_alert_change`](intake.pyi#L244) | `change` [AlertChanged](wire.pyi#L141)<br>`target` Literal['history', 'incidents'] | [Ack](shared.pyi#L21) | 异步 [`index_alert`](history.pyi#L99)<br>异步 [`consume_alert`](incidents.pyi#L86) |

## 历史告警记忆

| 业务动作 | 入口和子函数 | 输入 | 成功输出 | 关联调用 |
| --- | --- | --- | --- | --- |
| [更新历史索引](02-history.md#L13) | [`index_alert`](history.pyi#L99) | `change` [AlertChanged](wire.pyi#L141) | [Ack](shared.pyi#L21) | [`get_alert`](intake.pyi#L72)<br>[`get_observations`](intake.pyi#L73)<br>[`build_entry`](history.pyi#L100)<br>[`commit_entry`](history.pyi#L101) |
| [生成历史记录](02-history.md#L15) | [`build_entry`](history.pyi#L100) | `snapshot` [Snapshot](wire.pyi#L72)<br>`observations` list[[Evidence](shared.pyi#L42)] | [Entry](history.pyi#L16) |  |
| [保存历史版本](02-history.md#L16) | [`commit_entry`](history.pyi#L101) | `entry` [Entry](history.pyi#L16)<br>`previous_no` int | [Ack](shared.pyi#L21) |  |
| [记录处置效果](02-history.md#L17) | [`record_disposition`](history.pyi#L102) | `disposition` [Disposition](history.pyi#L51) | [Ack](shared.pyi#L21) |  |
| [历史对照](02-history.md#L23) | [`find_history`](history.pyi#L104) | `query` [FindHistory](wire.pyi#L85) | [HistoryPage](wire.pyi#L105) | [`get_history_page`](history.pyi#L109)<br>[`collect_candidates`](history.pyi#L105)<br>[`rank_entries`](history.pyi#L106)<br>[`compare_entry`](history.pyi#L107)<br>[`save_history_page`](history.pyi#L108) |
| [检索候选](02-history.md#L28) | [`collect_candidates`](history.pyi#L105) | `query` [FindHistory](wire.pyi#L85) | [Candidates](history.pyi#L37) |  |
| [排序与去重](02-history.md#L29) | [`rank_entries`](history.pyi#L106) | `query` [FindHistory](wire.pyi#L85)<br>`batch` [Candidates](history.pyi#L37) | [Candidates](history.pyi#L37) |  |
| [对照关键差异](02-history.md#L30) | [`compare_entry`](history.pyi#L107) | `query` [FindHistory](wire.pyi#L85)<br>`entry` [Entry](history.pyi#L16) | [Comparison](history.pyi#L41) |  |
| [冻结历史结果](02-history.md#L31) | [`save_history_page`](history.pyi#L108) | `query` [FindHistory](wire.pyi#L85)<br>`selected` [Candidates](history.pyi#L37)<br>`comparisons` list[[Comparison](history.pyi#L41)] | [HistoryPage](wire.pyi#L105) |  |
| [读取原查询结果](02-history.md#L27) | [`get_history_page`](history.pyi#L109) | `query_id` str | [HistoryPage](wire.pyi#L105) |  |
| [查看查询覆盖](02-history.md#L32) | [`get_coverage`](history.pyi#L110) | `coverage_ref` str | [Coverage](history.pyi#L28) |  |
| [展开原始依据](02-history.md#L32) | [`expand_hit`](history.pyi#L111) | `query_id` str<br>`hit` [HistoryHit](wire.pyi#L98) | [HistoryDetail](history.pyi#L61) | [`resolve_evidence`](shared.pyi#L101) |
| [登记引用关系](02-history.md#L47) | [`register_uses`](history.pyi#L113) | `uses` list[[Use](history.pyi#L67)] | [Ack](shared.pyi#L21) |  |
| [定位失效影响](02-history.md#L48) | [`invalidate_uses`](history.pyi#L114) | `event_id` str<br>`withdrawn` list[[EvidenceRef](shared.pyi#L37)]<br>`reason_ref` str | [Impact](history.pyi#L75) | 异步 [`publish_impact`](history.pyi#L115) |
| [通知受影响模块](02-history.md#L49) | [`publish_impact`](history.pyi#L115) | `impact` [Impact](history.pyi#L75) | [Ack](shared.pyi#L21) | 异步 [`invalidate_basis`](intake.pyi#L242)<br>异步 [`invalidate_incidents`](incidents.pyi#L92)<br>异步 [`append_delta`](shared.pyi#L99)<br>异步 [`flag_review`](response.pyi#L206) |
| [发布复盘经验](02-history.md#L54) | [`publish_lesson`](history.pyi#L116) | `lesson` [Lesson](history.pyi#L82) | [Ack](shared.pyi#L21) | [`register_uses`](history.pyi#L113) |
| [检索核查方法](02-history.md#L54) | [`recall_lessons`](history.pyi#L117) | `query` [LessonSearch](history.pyi#L93) | list[[Lesson](history.pyi#L82)] |  |
| [撤回已发布经验](02-history.md#L54) | [`withdraw_lesson`](history.pyi#L118) | `lesson_id` str<br>`revision` int<br>`reason_ref` str | [Impact](history.pyi#L75) | 异步 [`publish_impact`](history.pyi#L115) |

## 事件关联与诊断

| 业务动作 | 入口和子函数 | 输入 | 成功输出 | 关联调用 |
| --- | --- | --- | --- | --- |
| [消费告警变化](03-incidents.md#L11) | [`consume_alert`](incidents.pyi#L86) | `change` [AlertChanged](wire.pyi#L141) | [Ack](shared.pyi#L21) | [`read_changes`](incidents.pyi#L87)<br>[`get_observations`](intake.pyi#L73)<br>[`find_incidents`](incidents.pyi#L88)<br>[`associate_alert`](incidents.pyi#L89)<br>[`commit_association`](incidents.pyi#L91) |
| [补读跳过的变化](03-incidents.md#L11) | [`read_changes`](incidents.pyi#L87) | `change` [AlertChanged](wire.pyi#L141) | list[[Snapshot](wire.pyi#L72)] | [`get_alert`](intake.pyi#L72) |
| [查找候选事件](03-incidents.md#L12) | [`find_incidents`](incidents.pyi#L88) | `snapshot` [Snapshot](wire.pyi#L72)<br>`observations` list[[Evidence](shared.pyi#L42)] | list[[Candidate](incidents.pyi#L32)] |  |
| [判断活动联系](03-incidents.md#L13) | [`associate_alert`](incidents.pyi#L89) | `snapshot` [Snapshot](wire.pyi#L72)<br>`candidates` list[[Candidate](incidents.pyi#L32)] | [Association](incidents.pyi#L38) |  |
| [人工核实归属](03-incidents.md#L15) | [`resolve_assignment`](incidents.pyi#L90) | `review` [AssignmentReview](incidents.pyi#L49) | [Ack](shared.pyi#L21) | [`commit_association`](incidents.pyi#L91) |
| [保存成员关系](03-incidents.md#L14) | [`commit_association`](incidents.pyi#L91) | `decision` [Association](incidents.pyi#L38) | [Ack](shared.pyi#L21) | [`route_change`](incidents.pyi#L277)<br>异步 [`diagnose_incident`](incidents.pyi#L160) |
| [复核失效事件](03-incidents.md#L16) | [`invalidate_incidents`](incidents.pyi#L92) | `impact` [Impact](history.pyi#L75)（导入名 `HistoryImpact`） | [Ack](shared.pyi#L21) | [`route_change`](incidents.pyi#L277) |
| [查看归属判断](03-incidents.md#L20) | [`get_association`](incidents.pyi#L93) | `ref` str | [Association](incidents.pyi#L38) |  |
| [读取事件版本](03-incidents.md#L20) | [`get_incident`](incidents.pyi#L94) | `query` [GetIncident](incidents.pyi#L20) | [IncidentView](incidents.pyi#L62) |  |
| [读取事件变化](03-incidents.md#L20) | [`get_impact`](incidents.pyi#L95) | `change_ref` str | [Impact](incidents.pyi#L75) |  |
| [查事件处理回执](03-incidents.md#L20) | [`get_change_receipt`](incidents.pyi#L96) | `origin_ref` str | [Ack](shared.pyi#L21) |  |
| [运行事件诊断](03-incidents.md#L24) | [`diagnose_incident`](incidents.pyi#L160) | `job` [IncidentJob](incidents.pyi#L56) | [Diagnosis](incidents.pyi#L149) | [`get_incident`](incidents.pyi#L94)<br>[`plan_comparisons`](incidents.pyi#L161)<br>[`find_history`](history.pyi#L104)<br>[`expand_hit`](history.pyi#L111)<br>[`prepare_incident`](incidents.pyi#L162)<br>[`call_incident_model`](incidents.pyi#L163)<br>[`check_diagnosis`](incidents.pyi#L164)<br>[`score_incident`](incidents.pyi#L165)<br>[`finish_diagnosis`](incidents.pyi#L166) |
| [选择对照范围](03-incidents.md#L25) | [`plan_comparisons`](incidents.pyi#L161) | `incident` [IncidentView](incidents.pyi#L62)<br>`job` [IncidentJob](incidents.pyi#L56) | list[[FindHistory](wire.pyi#L85)] |  |
| [构造诊断输入](03-incidents.md#L26) | [`prepare_incident`](incidents.pyi#L162) | `job` [IncidentJob](incidents.pyi#L56)<br>`incident` [IncidentView](incidents.pyi#L62)<br>`history` list[[HistoryPage](wire.pyi#L105)] | [IncidentRequest](incidents.pyi#L115) |  |
| [调用事件模型](03-incidents.md#L27) | [`call_incident_model`](incidents.pyi#L163) | `request` [IncidentRequest](incidents.pyi#L115) | [IncidentReply](incidents.pyi#L137) |  |
| [验证诊断结果](03-incidents.md#L27) | [`check_diagnosis`](incidents.pyi#L164) | `request` [IncidentRequest](incidents.pyi#L115)<br>`reply` [IncidentReply](incidents.pyi#L137) | [CheckedDiagnosis](incidents.pyi#L142) |  |
| [计算事件风险](03-incidents.md#L28) | [`score_incident`](incidents.pyi#L165) | `incident` [IncidentView](incidents.pyi#L62)<br>`checked` [CheckedDiagnosis](incidents.pyi#L142) 或 None | [Risk](wire.pyi#L56) |  |
| [保存诊断](03-incidents.md#L29) | [`finish_diagnosis`](incidents.pyi#L166) | `job` [IncidentJob](incidents.pyi#L56)<br>`result` [CheckedDiagnosis](incidents.pyi#L142) 或 [Failure](shared.pyi#L11)<br>`risk` [Risk](wire.pyi#L56) | [Diagnosis](incidents.pyi#L149) | [`register_uses`](history.pyi#L113)<br>[`route_change`](incidents.pyi#L277) |
| [读回诊断](03-incidents.md#L29) | [`get_diagnosis`](incidents.pyi#L167) | `job_id` str | [Diagnosis](incidents.pyi#L149) |  |
| [读回诊断输入](03-incidents.md#L29) | [`get_diagnosis_input`](incidents.pyi#L168) | `request_ref` str | [IncidentRequest](incidents.pyi#L115) |  |

## 分流与升级

| 业务动作 | 入口和子函数 | 输入 | 成功输出 | 关联调用 |
| --- | --- | --- | --- | --- |
| [办理分流](03-incidents.md#L14) | [`route_change`](incidents.pyi#L277) | `change` [Impact](incidents.pyi#L75) | [Routing](incidents.pyi#L271) | [`affected_cases`](incidents.pyi#L278)<br>[`route_case`](incidents.pyi#L279)<br>[`remaining_scopes`](incidents.pyi#L281)<br>[`evaluate_promotion`](incidents.pyi#L282)<br>[`ensure_opening`](incidents.pyi#L284) |
| [查受影响调查](03-incidents.md#L45) | [`affected_cases`](incidents.pyi#L278) | `change` [Impact](incidents.pyi#L75) | list[[CaseImpact](incidents.pyi#L230)] |  |
| [更新原调查](03-incidents.md#L46) | [`route_case`](incidents.pyi#L279) | `change` [Impact](incidents.pyi#L75)<br>`impact` [CaseImpact](incidents.pyi#L230) | [Route](incidents.pyi#L251) | [`build_case_delta`](incidents.pyi#L280)<br>[`append_delta`](shared.pyi#L99)<br>异步 [`flag_review`](response.pyi#L206) |
| [生成调查变化](03-incidents.md#L46) | [`build_case_delta`](incidents.pyi#L280) | `change` [Impact](incidents.pyi#L75)<br>`impact` [CaseImpact](incidents.pyi#L230) | [CaseDelta](shared.pyi#L50) |  |
| [查独立范围](03-incidents.md#L48) | [`remaining_scopes`](incidents.pyi#L281) | `change` [Impact](incidents.pyi#L75)<br>`cases` list[[CaseImpact](incidents.pyi#L230)] | list[[PromotionScope](incidents.pyi#L242)] |  |
| [评估自动升级规则](03-incidents.md#L57) | [`evaluate_promotion`](incidents.pyi#L282) | `incident` [IncidentRef](shared.pyi#L25)<br>`scope_ref` str<br>`policy` [PromotionPolicy](incidents.pyi#L212) | [Evaluation](incidents.pyi#L219) |  |
| [人工升级事件](03-incidents.md#L56) | [`promote_incident`](incidents.pyi#L283) | `request` [PromoteIncident](incidents.pyi#L178) | [Promotion](incidents.pyi#L198) | [`get_incident`](incidents.pyi#L94)<br>[`ensure_opening`](incidents.pyi#L284) |
| [确保同范围只开一次](03-incidents.md#L58) | [`ensure_opening`](incidents.pyi#L284) | `request` [PromoteIncident](incidents.pyi#L178)<br>`evaluation_ref` str 或 None | [Promotion](incidents.pyi#L198) | [`append_delta`](shared.pyi#L99) |
| [人工确认去向](03-incidents.md#L49) | [`decide_route`](incidents.pyi#L285) | `decision` [RouteDecision](incidents.pyi#L264) | [Route](incidents.pyi#L251) | [`route_case`](incidents.pyi#L279) |
| [读回分流详情](03-incidents.md#L50) | [`get_routing`](incidents.pyi#L286) | `change_ref` str | [Routing](incidents.pyi#L271) |  |
| [查询升级结果](03-incidents.md#L60) | [`get_promotion`](incidents.pyi#L287) | `request_id` str | [Promotion](incidents.pyi#L198) |  |
| [读取首题与目标](03-incidents.md#L59) | [`get_opening`](incidents.pyi#L288) | `reason_ref` str | [Opening](incidents.pyi#L190) |  |
| [查看升级范围](03-incidents.md#L60) | [`get_promotion_scope`](incidents.pyi#L289) | `scope_ref` str | [PromotionScope](incidents.pyi#L242) |  |
| [查询规则命中](03-incidents.md#L60) | [`get_evaluation`](incidents.pyi#L290) | `evaluation_ref` str | [Evaluation](incidents.pyi#L219) |  |
| [查看办理记录](03-incidents.md#L50) | [`get_route`](incidents.pyi#L291) | `route_ref` str | [Route](incidents.pyi#L251) |  |

## 持续调查与问题记忆

| 业务动作 | 入口和子函数 | 输入 | 成功输出 | 关联调用 |
| --- | --- | --- | --- | --- |
| [定位受影响问题](05-cases.md#L11) | [`locate_impact`](cases.pyi#L98) | `delta` [CaseDelta](shared.pyi#L50) | [Impact](cases.pyi#L23) |  |
| [消费调查变化](05-cases.md#L13) | [`apply_delta`](cases.pyi#L99) | `delta` [CaseDelta](shared.pyi#L50) | [Ack](shared.pyi#L21) | [`read_delta`](shared.pyi#L100)<br>[`get_opening`](incidents.pyi#L288)<br>异步 [`schedule_run`](cases.pyi#L310) |
| [保存新问题](05-cases.md#L24) | [`open_question`](cases.pyi#L100) | `item` [NewQuestion](cases.pyi#L30) | [QuestionRef](shared.pyi#L33) | [`append_delta`](shared.pyi#L99) |
| [直接分配或取消分配](05-cases.md#L25) | [`assign_question`](cases.pyi#L101) | `change` [Assignment](cases.pyi#L40) | [Ack](shared.pyi#L21) |  |
| [补答与人工更正](05-cases.md#L28) | [`submit_feedback`](cases.pyi#L102) | `feedback` [Feedback](cases.pyi#L46) | [Ack](shared.pyi#L21) | [`append_delta`](shared.pyi#L99)<br>异步 [`flag_review`](response.pyi#L206) |
| [请求补证](05-cases.md#L26) | [`request_evidence`](cases.pyi#L103) | `request` [EvidenceRequest](cases.pyi#L56) | [Ack](shared.pyi#L21) |  |
| [登记补证结果](05-cases.md#L27) | [`record_evidence`](cases.pyi#L104) | `result` [EvidenceResult](cases.pyi#L64) | [Ack](shared.pyi#L21) | [`append_delta`](shared.pyi#L99)<br>异步 [`flag_review`](response.pyi#L206) |
| [查看调查进展](05-cases.md#L84) | [`get_progress`](cases.pyi#L105) | `case_id` str | [CaseProgress](shared.pyi#L79) |  |
| [回查具体问题](05-cases.md#L85) | [`get_question`](cases.pyi#L106) | `case_id` str<br>`question` [QuestionRef](shared.pyi#L33) | [QuestionDetail](cases.pyi#L81) | [`read_question_memory`](memory.pyi#L235) |
| [登记调查运行](05-cases.md#L34) | [`schedule_run`](cases.pyi#L310) | `request` [RunRequest](cases.pyi#L108) | [RunResult](cases.pyi#L299) | 异步 [`run_investigation`](cases.pyi#L311) |
| [运行整案或增量调查](05-cases.md#L36) | [`run_investigation`](cases.pyi#L311) | `request` [RunRequest](cases.pyi#L108) | [RunResult](cases.pyi#L299) | [`freeze_basis`](cases.pyi#L312)<br>[`plan_units`](cases.pyi#L313)<br>[`prepare_unit`](cases.pyi#L314)<br>[`analyze`](cases.pyi#L315)<br>[`validate_answers`](cases.pyi#L316)<br>[`summarize`](cases.pyi#L317)<br>[`plan_reconciliation`](cases.pyi#L320)<br>[`assemble_report`](cases.pyi#L321)<br>[`publish_report`](cases.pyi#L322) |
| [冻结调查依据](05-cases.md#L40) | [`freeze_basis`](cases.pyi#L312) | `request` [RunRequest](cases.pyi#L108) | [Basis](cases.pyi#L115) | [`read_processing_cut`](memory.pyi#L227)<br>[`freeze_memory`](memory.pyi#L231) |
| [选择整案或分批](05-cases.md#L41) | [`plan_units`](cases.pyi#L313) | `basis` [Basis](cases.pyi#L115) | [Plan](cases.pyi#L137) |  |
| [准备单批材料](05-cases.md#L42) | [`prepare_unit`](cases.pyi#L314) | `basis` [Basis](cases.pyi#L115)<br>`unit` [Unit](cases.pyi#L128) | [Prepared](cases.pyi#L235) | [`select_context`](memory.pyi#L237)<br>[`select_knowledge`](continuity.pyi#L131)<br>[`find_history`](history.pyi#L104)<br>[`expand_hit`](history.pyi#L111)<br>[`expand_summary`](cases.pyi#L319) |
| [调用调查模型](05-cases.md#L43) | [`analyze`](cases.pyi#L315) | `prompt` [AnalysisInput](cases.pyi#L189) | [AnalysisOutput](cases.pyi#L230) |  |
| [验证逐题答复](05-cases.md#L44) | [`validate_answers`](cases.pyi#L316) | `prepared` [Prepared](cases.pyi#L235)<br>`output` [AnalysisOutput](cases.pyi#L230) | [Reviewed](cases.pyi#L241) | [`map_checks`](memory.pyi#L238)<br>[`record_checks`](memory.pyi#L232) |
| [按题压缩记忆](05-cases.md#L45) | [`summarize`](cases.pyi#L317) | `basis` [Basis](cases.pyi#L115)<br>`reviewed` [Reviewed](cases.pyi#L241) | list[[Summary](cases.pyi#L251)] |  |
| [回查摘要](05-cases.md#L71) | [`get_summary`](cases.pyi#L318) | `case_id` str<br>`summary_ref` str | [Summary](cases.pyi#L251) |  |
| [展开原始依据](05-cases.md#L72) | [`expand_summary`](cases.pyi#L319) | `case_id` str<br>`summary_ref` str | list[[Evidence](shared.pyi#L42)] | [`resolve_evidence`](shared.pyi#L101) |
| [规划跨批核查](05-cases.md#L46) | [`plan_reconciliation`](cases.pyi#L320) | `basis` [Basis](cases.pyi#L115)<br>`summaries` list[[Summary](cases.pyi#L251)] | list[[Unit](cases.pyi#L128)] |  |
| [组装阶段报告](05-cases.md#L47) | [`assemble_report`](cases.pyi#L321) | `basis` [Basis](cases.pyi#L115)<br>`reviews` list[[Reviewed](cases.pyi#L241)] | [StageReport](cases.pyi#L287) |  |
| [发布调查判断](05-cases.md#L48) | [`publish_report`](cases.pyi#L322) | `basis` [Basis](cases.pyi#L115)<br>`report` [StageReport](cases.pyi#L287) | [RunResult](cases.pyi#L299) | [`check_question_basis`](memory.pyi#L233)<br>[`publish_question_progress`](memory.pyi#L234)<br>[`register_uses`](history.pyi#L113)<br>[`enqueue_update`](cases.pyi#L323) |
| [通知处置复核](05-cases.md#L14) | [`enqueue_update`](cases.pyi#L323) | `update` [CaseUpdate](shared.pyi#L90) | [Ack](shared.pyi#L21) | 异步 [`consume_update`](response.pyi#L187) |
| [查看运行状态](05-cases.md#L86) | [`get_run`](cases.pyi#L324) | `case_id` str<br>`run_id` str | [RunResult](cases.pyi#L299) |  |
| [读取阶段报告](05-cases.md#L87) | [`get_report`](cases.pyi#L325) | `case_id` str<br>`report_ref` str | [StageReport](cases.pyi#L287) |  |
| [回查待评估措施](05-cases.md#L88) | [`get_recommendation`](cases.pyi#L326) | `case_id` str<br>`recommendation_ref` str | [Recommendation](cases.pyi#L275) |  |

## 处置与结案

| 业务动作 | 入口和子函数 | 输入 | 成功输出 | 关联调用 |
| --- | --- | --- | --- | --- |
| [消费调查进展](06-response.md#L40) | [`consume_update`](response.pyi#L187) | `update` [CaseUpdate](shared.pyi#L90) | [Ack](shared.pyi#L21) | [`get_progress`](cases.pyi#L105)<br>[`get_response`](response.pyi#L202)<br>[`assess_change`](response.pyi#L188)<br>[`hold_affected`](response.pyi#L189) |
| [比较依据变化](06-response.md#L42) | [`assess_change`](response.pyi#L188) | `update` [CaseUpdate](shared.pyi#L90)<br>`view` [ResponseView](response.pyi#L130) | [Recheck](response.pyi#L70) |  |
| [暂缓受影响步骤](06-response.md#L43) | [`hold_affected`](response.pyi#L189) | `change` [Recheck](response.pyi#L70) | [Ack](shared.pyi#L21) |  |
| [提出处置方案](06-response.md#L13) | [`propose_plan`](response.pyi#L190) | `request` [PlanRequest](response.pyi#L31) | [Plan](response.pyi#L50) | [`get_progress`](cases.pyi#L105)<br>[`get_report`](cases.pyi#L325)<br>[`get_recommendation`](cases.pyi#L326)<br>[`classify_plan`](response.pyi#L191)<br>[`register_uses`](history.pyi#L113) |
| [确定审核方式](06-response.md#L14) | [`classify_plan`](response.pyi#L191) | `report` [StageReport](cases.pyi#L287)<br>`request` [PlanRequest](response.pyi#L31) | [Controls](response.pyi#L43) |  |
| [查方案版本](06-response.md#L15) | [`get_plan`](response.pyi#L192) | `plan` [PlanRef](response.pyi#L18) | [Plan](response.pyi#L50) |  |
| [作出处置决定](06-response.md#L16) | [`decide_plan`](response.pyi#L193) | `request` [DecisionRequest](response.pyi#L56) | [Decision](response.pyi#L63) | [`get_plan`](response.pyi#L192)<br>[`write_decision_feedback`](response.pyi#L194) |
| [回写批准拒绝或暂缓](06-response.md#L17) | [`write_decision_feedback`](response.pyi#L194) | `decision` [Decision](response.pyi#L63) | [Ack](shared.pyi#L21) |  |
| [登记执行单](06-response.md#L25) | [`release_step`](response.pyi#L195) | `request` [ReleaseRequest](response.pyi#L78) | [WorkOrder](response.pyi#L84) | [`get_plan`](response.pyi#L192)<br>[`get_progress`](cases.pyi#L105)<br>异步 [`dispatch_step`](response.pyi#L196) |
| [执行前复核与派发](06-response.md#L26) | [`dispatch_step`](response.pyi#L196) | `order_id` str | [WorkOrder](response.pyi#L84) | [`get_order`](response.pyi#L197)<br>[`get_progress`](cases.pyi#L105) |
| [查原执行单](06-response.md#L27) | [`get_order`](response.pyi#L197) | `order_id` str | [WorkOrder](response.pyi#L84) |  |
| [登记执行结果](06-response.md#L28) | [`record_execution`](response.pyi#L198) | `receipt` [Execution](response.pyi#L92) | [Ack](shared.pyi#L21) | [`get_order`](response.pyi#L197)<br>异步 [`write_feedback`](response.pyi#L200) |
| [分对象验证效果](06-response.md#L29) | [`verify_effect`](response.pyi#L199) | `data` [EffectInput](response.pyi#L110) | [Effect](response.pyi#L122) | [`get_order`](response.pyi#L197)<br>[`get_incident`](incidents.pyi#L94)<br>[`linked_dispositions`](response.pyi#L201)<br>异步 [`write_feedback`](response.pyi#L200) |
| [反馈原问题](06-response.md#L28) | [`write_feedback`](response.pyi#L200) | `execution` [Execution](response.pyi#L92)<br>`effect` [Effect](response.pyi#L122) 或 None | [Ack](shared.pyi#L21) | [`append_delta`](shared.pyi#L99)<br>异步 [`flag_review`](response.pyi#L206) |
| [关联历史处置依据](06-response.md#L31) | [`linked_dispositions`](response.pyi#L201) | `data` [EffectInput](response.pyi#L110)<br>`result` [Effect](response.pyi#L122) | list[[Disposition](history.pyi#L51)] | 异步 [`record_disposition`](history.pyi#L102) |
| [查看处置全程](06-response.md#L32) | [`get_response`](response.pyi#L202) | `case_id` str | [ResponseView](response.pyi#L130) |  |
| [复核结案条件](06-response.md#L50) | [`check_closure`](response.pyi#L203) | `request` [CloseRequest](response.pyi#L144) | [ClosureCheck](response.pyi#L151) | [`get_progress`](cases.pyi#L105)<br>[`get_report`](cases.pyi#L325)<br>[`get_response`](response.pyi#L202) |
| [确认结案](06-response.md#L51) | [`close_case`](response.pyi#L204) | `request` [CloseRequest](response.pyi#L144)<br>`basis_token` str | [Closure](response.pyi#L158) | [`check_closure`](response.pyi#L203) |
| [读取原结案记录](06-response.md#L52) | [`get_closure`](response.pyi#L205) | `closure_id` str | [Closure](response.pyi#L158) |  |
| [登记迟到材料](06-response.md#L30) | [`flag_review`](response.pyi#L206) | `signal` [ReviewSignal](response.pyi#L164) | [Ack](shared.pyi#L21) | [`get_closure`](response.pyi#L205) |
| [查看待复查事项](06-response.md#L54) | [`list_reviews`](response.pyi#L207) | `closure_id` str | list[[ReviewSignal](response.pyi#L164)] |  |
| [维持重开或另办](06-response.md#L55) | [`resolve_review`](response.pyi#L208) | `request` [ReviewDecision](response.pyi#L173) | [ReviewResult](response.pyi#L180) | [`get_closure`](response.pyi#L205)<br>[`list_reviews`](response.pyi#L207)<br>[`append_delta`](shared.pyi#L99) |
| [审核复盘经验](06-response.md#L56) | [`approve_lesson`](response.pyi#L209) | `closure_id` str<br>`draft_ref` str<br>`reason` str | [Lesson](history.pyi#L82) | [`get_closure`](response.pyi#L205)<br>[`publish_lesson`](history.pyi#L116) |

## 共同读写

| 业务动作 | 入口和子函数 | 输入 | 成功输出 | 关联调用 |
| --- | --- | --- | --- | --- |
| [保存调查材料变化](README.md#L5) | [`append_delta`](shared.pyi#L99) | `delta` [CaseDelta](shared.pyi#L50) | [CaseDelta](shared.pyi#L50) | [`locate_impact`](cases.pyi#L98)<br>[`enqueue_update`](cases.pyi#L323)<br>异步 [`apply_delta`](cases.pyi#L99) |
| [回读指定变化](README.md#L80) | [`read_delta`](shared.pyi#L100) | `case` [CaseRef](shared.pyi#L29) | [CaseDelta](shared.pyi#L50) |  |
| [解析原件及版本](README.md#L81) | [`resolve_evidence`](shared.pyi#L101) | `ref` [EvidenceRef](shared.pyi#L37) | [Evidence](shared.pyi#L42) |  |

## V2 按题恢复记忆与压缩

| 业务动作 | 入口和子函数 | 输入 | 成功输出 | 关联调用 |
| --- | --- | --- | --- | --- |
| [核对接收、分流与索引位置](memory-contract.md) | [`read_processing_cut`](memory.pyi#L227) | `domain_ref` str<br>`include_history` bool | [ProcessingCut](memory.pyi#L25) | [`freeze_basis`](cases.pyi#L312) |
| [延续原题与拆分范围](memory-contract.md) | [`link_question`](memory.pyi#L228) | `link` [QuestionLink](memory.pyi#L43) | [Ack](shared.pyi#L21) | [`open_question`](cases.pyi#L100) |
| [登记本案中的字段用途](memory-contract.md) | [`bind_memory`](memory.pyi#L229) | `binding` [Binding](memory.pyi#L61) | [Ack](shared.pyi#L21) | [`register_uses`](history.pyi#L113) |
| [按字段定位失效范围](memory-contract.md) | [`apply_field_change`](memory.pyi#L230) | `change` [FieldChange](memory.pyi#L80) | [ChangeImpact](memory.pyi#L87) | [`invalidate_uses`](history.pyi#L114)<br>[`locate_impact`](cases.pyi#L98)<br>[`append_delta`](shared.pyi#L99) |
| [冻结本轮各题的必核项](memory-contract.md) | [`freeze_memory`](memory.pyi#L231) | `basis` [Basis](cases.pyi#L115)<br>`cut` [ProcessingCut](memory.pyi#L25) | [MemoryBasis](memory.pyi#L111) | [`read_processing_cut`](memory.pyi#L227) |
| [存逐项与跨批核验](memory-contract.md) | [`record_checks`](memory.pyi#L232) | `batch` [CheckBatch](memory.pyi#L137) | [Ack](shared.pyi#L21) | [`map_checks`](memory.pyi#L238) |
| [检查题目依赖是否仍有效](memory-contract.md) | [`check_question_basis`](memory.pyi#L233) | `frozen` [MemoryBasis](memory.pyi#L111)<br>`question` [QuestionRef](shared.pyi#L33) | [BasisDecision](memory.pyi#L143) | [`read_processing_cut`](memory.pyi#L227) |
| [同一事务保存独立题进展](memory-contract.md) | [`publish_question_progress`](memory.pyi#L234) | `frozen` [MemoryBasis](memory.pyi#L111)<br>`question` [QuestionRef](shared.pyi#L33)<br>`reviews` list[[Reviewed](cases.pyi#L241)] | [QuestionPublication](memory.pyi#L149) | [`check_question_basis`](memory.pyi#L233)<br>[`register_uses`](history.pyi#L113) |
| [恢复原题及人工补记](memory-contract.md) | [`read_question_memory`](memory.pyi#L235) | `case_id` str<br>`question` [QuestionRef](shared.pyi#L33) | [QuestionMemory](memory.pyi#L185) | [`get_answer`](memory.pyi#L240) |
| [读指定轮次的核查记录](memory-contract.md) | [`get_run_memory`](memory.pyi#L236) | `case_id` str<br>`run_id` str | [RunMemory](memory.pyi#L221) | [`get_run`](cases.pyi#L324) |
| [选材、压缩与预算](memory-contract.md) | [`select_context`](memory.pyi#L237) | `frozen` [MemoryBasis](memory.pyi#L111)<br>`unit_id` str | [ContextSelection](memory.pyi#L208) | [`expand_summary`](cases.pyi#L319) |
| [还原模型局部代号](memory-contract.md) | [`map_checks`](memory.pyi#L238) | `prepared` [Prepared](cases.pyi#L235)<br>`reviewed` [Reviewed](cases.pyi#L241) | [CheckBatch](memory.pyi#L137) | [`validate_answers`](cases.pyi#L316) |
| [按时点查调查进展](memory-contract.md) | [`read_memory_at`](memory.pyi#L239) | `case_id` str<br>`sequence` int 或空 | [MemoryView](memory.pyi#L200) | [`read_question_memory`](memory.pyi#L235) |
| [读某一版答案](memory-contract.md) | [`get_answer`](memory.pyi#L240) | `case_id` str<br>`answer_ref` str | [AnswerVersion](memory.pyi#L158) | [`resolve_evidence`](shared.pyi#L101) |

## V2 上下游接续用例

| 业务动作 | 入口和子函数 | 输入 | 成功输出 | 关联调用 |
| --- | --- | --- | --- | --- |
| [从告警查归属和候选](ports.md#v2-的调查读取与内部调用) | [`get_alert_routing`](continuity.pyi#L122) | `alert_id` str | [AlertRouting](continuity.pyi#L19) | [`get_association`](incidents.pyi#L93)<br>[`get_routing`](incidents.pyi#L286) |
| [预览人工调查范围](ports.md#v2-的调查读取与内部调用) | [`preview_promotion`](continuity.pyi#L123) | `incident` [IncidentRef](shared.pyi#L25)<br>`limits` [Limits](continuity.pyi#L25) | [ScopePreview](continuity.pyi#L33) | [`get_incident`](incidents.pyi#L94)<br>[`get_promotion_scope`](incidents.pyi#L289) |
| [排除、重加或停止跟随](ports.md#v2-的调查读取与内部调用) | [`change_membership`](continuity.pyi#L124) | `command` [MembershipChange](continuity.pyi#L42) | [Ack](shared.pyi#L21) | [`append_delta`](shared.pyi#L99) |
| [记录无调查的独立办结](ports.md#v2-的调查读取与内部调用) | [`record_resolution`](continuity.pyi#L125) | `resolution` [Resolution](continuity.pyi#L50) | [Ack](shared.pyi#L21) | [`get_route`](incidents.pyi#L291) |
| [读当时的办结理由](ports.md#v2-的调查读取与内部调用) | [`read_resolutions`](continuity.pyi#L126) | `query_id` str<br>`comparison_ref` str | list[[Resolution](continuity.pyi#L50)] | [`get_history_page`](history.pyi#L109) |
| [将未核点转为只读或人工任务](ports.md#v2-的调查读取与内部调用) | [`plan_evidence`](continuity.pyi#L127) | `gap` [Gap](continuity.pyi#L62) | [QueryPlan](continuity.pyi#L71) | [`request_evidence`](cases.pyi#L103) |
| [执行已确认的只读补证](ports.md#v2-的调查读取与内部调用) | [`execute_read`](continuity.pyi#L128) | `request_ref` str<br>`query_ref` str | [EvidenceResult](cases.pyi#L64) | [`record_evidence`](cases.pyi#L104) |
| [登记事件或调查风险提示](ports.md#v2-的调查读取与内部调用) | [`notify_review`](continuity.pyi#L129) | `source_ref` str<br>`revision` int<br>`reason_ref` str | [Notice](continuity.pyi#L79) | [`get_notice`](continuity.pyi#L130) |
| [查通知结果](ports.md#v2-的调查读取与内部调用) | [`get_notice`](continuity.pyi#L130) | `notice_ref` str | [Notice](continuity.pyi#L79) |  |
| [按本题用途选择参考](ports.md#v2-的调查读取与内部调用) | [`select_knowledge`](continuity.pyi#L131) | `snapshot_ref` str<br>`question` [QuestionRef](shared.pyi#L33)<br>`purpose` str | list[[KnowledgeUse](continuity.pyi#L88)] | [`prepare_unit`](cases.pyi#L314) |
| [按冻结版本读报告正文](ports.md#v2-的调查读取与内部调用) | [`get_report_view`](continuity.pyi#L132) | `case_id` str<br>`run_id` str<br>`report_ref` str | [ReportView](continuity.pyi#L108) | [`get_report`](cases.pyi#L325)<br>[`get_recommendation`](cases.pyi#L326) |
| [列历次结案与复查](ports.md#v2-的调查读取与内部调用) | [`list_archives`](continuity.pyi#L133) | `case_id` str | list[[Archive](continuity.pyi#L117)] | [`get_closure`](response.pyi#L205)<br>[`list_reviews`](response.pyi#L207) |
