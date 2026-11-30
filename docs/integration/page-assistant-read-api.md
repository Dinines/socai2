# 页面上的“询问 AI”可以做什么

案件页已有“询问 AI”入口，调查结果旁也有“围绕此结果提问”。目前可以打开提问面板，接入问答时可以用下面的接口取数。

所有路径的公共前缀是 `/api/v1/socai2`。花括号里填页面当前或用户选中的编号（UUID）。下列 GET 都不需要请求体。

## 告警

| 想看什么 | 接口与参数 | 主要返回 |
| --- | --- | --- |
| 这条告警报了什么？ | `GET /alerts/{alert_id}`，传当前告警编号。问主机时用同一编号查 `GET /alerts/{alert_id}/records/objects`。 | 详情的 `facts` 含标题 `title`、说明 `description`、发生时间 `event_time` 和等级 `severity`。对象列表 `items[]` 中，`object_type=host` 的 `raw_value` 是材料里记录的主机值。 |
| 有哪几轮分诊？ | `GET /alerts/{alert_id}/analysis`，传告警编号。 | `entries[]` 列出各轮的请求时间 `run.requested_at`、状态 `run.state` 和编号 `run.id`。选中一轮后，用它的编号作下一步的 `run_id`。 |
| 选中的这轮为什么这么判？ | `GET /alerts/{alert_id}/analysis/runs/{run_id}`，传告警编号和所选轮次编号。 | `result.verdict` 是判定，`result.rationale` 是理由，`result.recommendations` 是建议。`result.score_state=available` 时可显示 `result.confidence`。若 `result` 为空，展示 `run.state` 并说明该轮尚无已保存判定。 |

要看当轮用到的告警材料，把上述结果的 `result.input_material_id` 填入 `GET /alerts/{alert_id}/materials/{material_id}`。返回材料的可读状态 `availability` 和已保存的正文 `content_json`、`content_text`。

## 事件

| 想看什么 | 接口与参数 | 主要返回 |
| --- | --- | --- |
| 这个事件发生了什么？ | `GET /incidents/{incident_id}`，传事件编号。在事件详情页可以直接取当前编号。 | `facts.title` 是标题，`derived.member_count` 是关联告警数。已有采用的诊断时，`published_diagnosis.conclusion` 给出结论，`published_diagnosis.open_questions` 给出待核问题。 |
| 涉及哪些告警、哪些主机？ | 查告警用 `GET /incidents/{incident_id}/records/members`，查主机用 `GET /incidents/{incident_id}/records/objects`。两者都传同一个事件编号。 | 告警列表 `items[]` 给出 `id` 和 `title`。对象列表取 `object_type=host` 的行，`raw_value` 是记录的主机标识，`alert_id` 可追到来源告警。 |

若用户从告警开始查事件，用 `GET /alerts/{alert_id}/records/incidents` 取关联事件。`items[]` 中所选事件的 `id` 就是 `incident_id`。

## 案件与调查

| 想看什么 | 接口与参数 | 主要返回 |
| --- | --- | --- |
| 案件现在什么结论？还有哪些人工事项？ | `GET /cases/{case_id}` 查案件。问人工事项时，再用同一案件编号查 `GET /cases/{case_id}/tasks`。 | `case.handling_status` 是案件状态，`page_data.determination` 是当前采用的结论，尚未采用时为空。任务列表的 `items[].current` 给出事项标题 `title` 和状态 `state`。 |
| 上次看的那轮有结果了吗？ | `GET /cases/{case_id}/investigations/{run_id}`，传案件编号和所选轮次编号。 | `item.state` 是执行状态，`item.delivery_state` 是交付状态，`item.result_refs[].id` 是已产生的结果编号。首次查看报当前状态，以后与上次看到的状态和结果编号比较。 |
| 后来又开了新一轮案件调查吗？ | `GET /analysis-runs`，查询参数为 `subject_type=case`、`subject_id={case_id}`、`run_kind=baseline`。 | `items[]` 按请求时间倒序返回本案的基础调查。与所选轮次比较，`requested_at` 更晚、`run_id` 不同的记录就是后续轮次。 |
| 这一轮为什么还要复核？ | `GET /cases/{case_id}/results/{result_id}`，传案件编号和结果编号。在所选轮次的 `item.result_refs[]` 中选 `result_type=case_result` 的一项，用它的 `id`。 | `result.conclusion` 给出该结果的结论，`result.findings[]` 给出发现和依据，`result.questions[]` 给出问题及状态，`result.source_run_id` 标明是哪一轮。 |

**现有“询问 AI”占位接口**

| 动作 | 接口与参数 |
| --- | --- |
| 发送问题 | `POST /cases/{case_id}/ai/messages`。路径传案件编号，请求体必填 `question`（问题）、`operation_key`（本次操作的 UUID），可选 `conversation_id`（会话编号）。 |
| 保存回答 | `POST /cases/{case_id}/ai/messages/{message_id}/save`。路径传案件编号和回答消息编号，请求体必填 `title`、`conclusion`、`operation_key`。 |

这两个 POST 对有效请求均返回 HTTP `501`，`detail.code` 为 `case_ai_not_implemented`。完整字段和分页方式见[开发参考](page-assistant-api-reference.md)。
