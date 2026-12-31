# 调查数据库对象与写入职责

[当前结构字典](../design/socai2-data-contract-current.json) · [迁移及依赖](../../deploy/database/CURRENT.md) · [业务操作](../integration/README.md)

按 21 已部署的调查库迁移 161 核对。下表覆盖 `socai2` 的 73 张表和 3 个视图，按用途分组。视图不作为写入入口。文档未逐表验证读写权限或当前数据量。

| 业务 | 关系名 | 查询和写入边界 |
|---|---|---|
| 告警与分诊 | `alerts`、`alert_materials`、`alert_assessments`、`alert_objects`、`alert_source_refs`、`ingress_versions` | 保存来源及材料、观察对象和各版判断。当前分诊和人工反馈分别回查 |
| 平台投递与湖接收 | `platform_detection_deliveries`、`platform_detection_receipts`（视图）、`platform_detection_sources`（视图）、`lake_alert_deliveries`、`lake_alert_delivery_attempts`、`lake_alert_receipts` | 不同来源分别核对投递、接收和历史尝试。平台已发送不能代替已接收 |
| 事件、归属与诊断 | `incidents`、`incident_alerts`、`incident_diagnoses`、`incident_initial_waits`、`membership_changes`、`membership_conflicts`、`membership_decisions`、`membership_history`、`membership_reviews` | 当前成员、首次等待、归并依据、冲突、订正与发布诊断 |
| 关联查询与联合研判 | `clue_index`、`clue_index_coverage`、`clue_index_entries`（视图）、`joint_candidates`、`joint_members`、`joint_runs`、`joint_work` | 线索覆盖与候选对独立于正式事件归属。人工选择后才运行联合研判 |
| 资产与风险 | `asset_finding_queries`、`asset_finding_refs`、`asset_identity_links`、`risk_factors`、`risk_versions`、`risk_work` | 登记映射及查询依据。风险等级、判定和实际业务影响分别解释 |
| 建案与范围 | `cases`、`case_alerts`、`case_alert_exclusions`、`case_incidents`、`case_preparations`、`case_investigation_plans`、`case_plan_starts` | 案件、接收关系、明确排除、准备材料、计划与启动回执 |
| 调度与变化 | `analysis_tasks`、`analysis_attempts`、`analysis_subject_state`、`change_events`、`change_offsets`、`change_receipts`、`change_streams`、`change_targets`、`work_changes` | 异步任务、尝试、在途及待处理变化，按实际覆盖判断是否消费 |
| 执行与结果 | `runs`、`run_members`、`run_steps`、`artifacts`、`results`、`result_members`、`baseline_source_revisions`、`context_items` | 冻结输入、步骤、工件及结果。报告及攻击链通过对应的业务接口读取 |
| 当前判断与人工协作 | `case_assessments`、`case_assessment_members`、`case_assessment_sources`、`comments`、`tasks`、`task_revisions`、`activities`、`activity_targets` | 各版正式判断及其来源、覆盖、委托、修订和操作记录。人工任务与分析任务分别计数 |
| 知识与案内记忆 | `knowledge_queries`、`knowledge_revisions`、`knowledge_uses`、`memory_events`、`memory_heads` | 检索和引用按来源与步骤核对，案内问题按序号及版本核对 |
| 响应及会话 | `response_advice_tasks`、`response_advice_attempts`、`response_links`、`conversations`、`messages` | 建议登记和尝试可按主体读取。表存在不能证明处置回写或案件专用对话已经开放 |

## 3 后端接手边界

平台通过[业务合同](../integration/README.md)办理，避免按表跨层拼接当前判断。基础资产、用户和租户信息按平台来源读取。原始观察、历史引用、模型结论与人工采用各自保留版本。迁移前的职责分析仅用于[历史追溯](https://github.com/Dinines/socai2/blob/6a58c925cb55d2f7b03984746c5a0cdd7c1f1aa3/docs/investigation/investigation-table-scope.md)。
