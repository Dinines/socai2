# 事件与案件异步提交接口

本页只说明对已有事件或案件明确发起检查和再次执行。新案见[首轮调查](case-initial-http.md)。在途更新按[变化记录](change-updates.openapi.json)核对，主动案确认和扩围走[独立操作](case-workspace-actions.md)。

[模块接口与调用顺序](README.md) · [平台合同](spirithub-socai2.openapi.json) · [原生合同](../design/socai2-independent-api-v2.openapi.json)

## 目标功能与路径

| 功能 | POST 路径 | 操作结果 |
| --- | --- | --- |
| 事件检查更新或重新诊断 | `/api/v1/socai2/incidents/{incident_id}/diagnose` | 持久受理成功返回202及task_id/status_url；不等待诊断完成 |
| 案件检查更新或再次调查 | `/api/v1/socai2/cases/{case_id}/investigations` | 持久受理成功返回202及task_id/status_url；已验证重复key、参数错误、真实执行/保存/读回；无变化跳过不产生Run，再次调查生成新Run |

case_id 和 incident_id 指向已有主体。普通检查使用以下请求体。

```json
{"operation_key":"00000000-0000-4000-8000-000000000701","mode":"check"}
```

| 输入字段 | 类型及含义 |
| --- | --- |
| operation_key | 必填UUID，表示本次操作；相同操作重放沿用原key。换对象或mode但复用同key返回409 |
| mode | 必填check或rerun。check要求调查核心检查当前材料是否变化，无变化可跳过；rerun明确要求重新分析，仍遵守主体状态和统一调度 |
| question_continuation | 本地候选的可选对象，适用于 Case 的 `mode=rerun`。调用方选定原题与本轮目标后提交下表四个必填字段。 |

| 选题字段 | 取值来源 |
| --- | --- |
| `source_run_id` | 原题所在的本案基础调查 Run ID。 |
| `source_context_artifact_id` | 原 Run 输入清单所指的 C1 冻结工件 ID。 |
| `source_question_id` | 该工件 `questions[].id` 中的原题键。 |
| `target_question_id` | 当前 C1 问题模板中承担接续的目标键。 |

原题路径、原文和原范围由服务端核验并冻结。提交后按回执的 `status_url` 读取 `request.question_continuation`。取得实际 Run 后，沿 `run.input_artifact_id` 读清单，在 `source_materials` 内定位该 Run 的 `socai2.baseline-context.v1` 工件，再读 `update_context.question_continuation`。前、后轮问题分别按 `source_question_path` 和 `target_question_path` 打开。原题 Run 和用于常规结果比较的 Run 可各自独立。[本地验收及快照入口](../operations/evidence/case-question-continuation-20261207-01/README.md)

不接收额外请求字段或查询参数。业务来源固定user、记录人来自服务配置；调用方不传tenant、actor、kind、source、队列、模型参数、比较对象或自选时间窗。

## 成功回执与后续读取

目标返回202：

```json
{
  "task_id":"00000000-0000-4000-8000-000000000702",
  "subject_type":"incident",
  "subject_id":"00000000-0000-4000-8000-000000000703",
  "status":"accepted",
  "status_url":"/api/v1/socai2/incidents/00000000-0000-4000-8000-000000000703/analysis-tasks/00000000-0000-4000-8000-000000000702"
}
```

| 输出字段 | 含义 |
| --- | --- |
| task_id | 已保存的原任务ID，同key同内容不多建 |
| subject_type、subject_id | 真实受理对象的类型和ID |
| status | 固定accepted，表示受理回执，不表示已经开始或完成 |
| status_url | [任务详情GET](analysis-tasks-http.md)的真实相对路径；继续读取实际状态、尝试、Run和结果 |

即使任务之后已经完成或跳过，重放相同POST仍返回原受理回执；最新状态读status_url。事件批已验证跳过后重放仍为accepted回执、GET如实为skipped，不创建新任务或Run；Case也已验证完成/跳过后的原key重放，21类记录摘要保持不变。

读取业务对象不必等待模型完成：对象、关联和异步任务先保存，尚未实际执行时Run可以为空，结果列表可以为空；HTTP仍用accepted表达等待。执行前才冻结本轮材料；失败保留对象、原有效结果和失败记录，不能因为最新任务失败就清空旧结论，也不能因旧结论存在就把最新任务显示为完成。GET不启动分析。

Case已知未发送的连接故障按冻结策略最多自动重试一次，仍查询原task；不用再次POST制造新任务。结果未知的超时不自动重试，旧Run保留unknown而本地已结束任务可为failed。具体等待、耗尽和原件读取见[任务重试说明](analysis-tasks-http.md#case已知故障的一次重试)。

受理只调用调查核心AnalysisTaskService.submit，事务提交后才生成回执；HTTP不直接操作Redis或启动模型。调查侧负责将已持久任务补入队列，入队暂时失败不撤销已保存任务。事件真实handler领取、执行、保存及读回已本地验证；服务发布仍按整个change统一进行。

调用顺序：提交E37 → GET status_url → 如有latest_run_id/结果链接，读取事件诊断详情 → 需要原件时沿trace进入步骤和工件目录。`check`无变化返回任务`skipped`、`reason_code=no_changes`且无Run；`rerun`本批保存独立的新Run和诊断，旧诊断/输入不覆盖。失败或unknown沿原状态显示，不把202当完成，也不自动换key反复提交。`input_selection`和`analysis_coverage`的每个字段、部分覆盖及空值含义见[事件读取指南](incident-analysis-http.md)。

Case 调用顺序：`POST /cases/{case_id}/investigations` → GET 回执的status_url → 任务attempts中的run_url和results中的url → E12/E14返回的previous_run_url、comparison_result_url。链接只取本轮冻结记录，不随最新调查漂移，具体空值和比较原因见[结果读取指南](run-records-http.md)。

Case 本轮真实受理示例（隔离开发数据，不是21可运行样本）：

```json
{"task_id":"131d7607-99c7-4952-907d-25ed17d50b39","subject_type":"case","subject_id":"32ddf37a-6f0c-5571-b22c-40eef480a37f","status":"accepted","status_url":"/api/v1/socai2/cases/32ddf37a-6f0c-5571-b22c-40eef480a37f/analysis-tasks/131d7607-99c7-4952-907d-25ed17d50b39"}
```

[请求及固定operation_key](../operations/evidence/case-update-http-20261115-01/sample.json)、[实际20次请求/保存回执](../operations/evidence/case-update-http-20261115-01/admission-pg-01.json)保留原批。该回执的accepted永远表示原受理身份。现initial和rerun均completed，各有一个Run/Result；check为skipped/no_changes、attempts/results为空、latest_run_id=null。终态重放仍返回上面的原回执，GET保留实际终态。见[41次终态读取/原key回放](../operations/evidence/case-update-http-20261115-01/execution-read-pg-03.json)及[实际终态/比较示例](../operations/evidence/case-update-http-20261115-01/examples.json)。HTTP不启动消费；已结束样本不重复执行。

## 错误

| HTTP / code | 含义和处理 |
| --- | --- |
| 404 / subject_not_found | 路径中的对象不存在 |
| 409 / operation_conflict | 同一类任务的操作键已用于不同主体、模式或选题。按原任务回执读取。 |
| 404 / baseline_not_found、case_question_not_found | 该案查不到来源轮次，或原工件缺少指定的问题键。 |
| 409 / case_question_source_mismatch、case_question_ambiguous、frozen_c1_context_not_available、frozen_c1_context_invalid | 来源工件不匹配、原题键重复，或冻结清单与工件无法核验。 |
| 422 / case_question_target_invalid | 本轮模板未定义所选目标键。 |
| 409 / subject_closed | 对象已关闭，按原管理流程重开后再明确发起新操作 |
| 409 / empty_scope | 事件或案件没有可分析成员 |
| 422 / 字段校验detail数组 | UUID、mode、必填字段不合法，或额外请求字段 |
| 422 / invalid_input | 不支持的查询参数等输入错误 |
| 503 / service_unavailable | 受理配置不可用或数据库保存未确认；不返回虚假task_id。同key重放可恢复已持久的原受理身份 |

业务错误为`{"detail":{"code":"operation_conflict","message":"同一操作编号已用于不同请求","context":{}}}`。核心operation_key_conflict及subject_scope_empty仅在HTTP适配层映射为目标code；不修改内部调用合同。

## 配置与验证材料

配置、开关及验收范围见[运行说明](../../deploy/aisoc21/flow-runtime.md)和[项目进展](../../PROGRESS.md)。[原批次验证记录](https://github.com/Dinines/socai2/blob/6a58c925cb55d2f7b03984746c5a0cdd7c1f1aa3/docs/integration/analysis-submission-http.md)保留当时的接口和现场限制。
