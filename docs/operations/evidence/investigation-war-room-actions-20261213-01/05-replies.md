# 05 · War Room 人工回应合同

2026-12-13 · **供 02、04 对接，字段和路由已冻结。** [原生回应 OpenAPI 增量](../../../integration/case-war-room-replies.openapi.json)已导出。沿用[原生 War Room 合同](05-contract.md)的路径前缀、真实会话映射和错误格式，三项已有操作各自独立。

## 路由与字段

`W = /api/v1/socai2/cases/{case_id}/war-room`。04 桥接相同相对路径。原生成功响应均为 HTTP 200 JSON。UUID 为字符串，Version 为正整数，Count 为非负整数。下列字段均必需，明确可空处用 null。

| 方法与路径 | 输入 | 返回 |
| --- | --- | --- |
| GET W/replies | 仅可选 query limit 与 offset，默认 20、0，范围 1 至 100、0 至 100000。无 body | ReplyPage |
| POST W/replies | 无 query，只接受 ReplyBody | Reply |

GET 取本案全部回应。依照[已定稿规格](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/war-room-product.md#回应整案判断或具体问题)，按返回的 target 区分对象及版本。沿 next_offset 读至目标或末页，不能只查第一页。重复或额外参数返回 422，结果为空时保持空列表。

```ts
type AssessmentTarget = { kind: "assessment", assessment_id: UUID }
type QuestionTarget = { kind: "question", question_id: UUID, version: Version }
type ReplyBody = {
  operation_key: UUID,
  target: AssessmentTarget | QuestionTarget,
  body: string
}
type Reply = {
  reply_id: UUID, case_id: UUID,
  target: (AssessmentTarget & { revision: Version }) | QuestionTarget,
  body: string, author_id: UUID, author_name_snapshot: string, created_at: string
}
type ReplyPage = {
  case_id: UUID, tenant_id: UUID, actor_id: UUID,
  read_only_reason: "case_closed" | null,
  items: (Reply & { is_current: boolean })[],
  total: Count, next_offset: Count | null
}
```

## 02 页面

- 在「当前判断」旁及每道题旁独立提供「人工回应」。唯一人工输入为一段纯文本，1 到 20000 字符，至少一个非空白字符，保留原文和换行，按正文显示，无需额外填写理由、命令、授权结果、外部查询、引用、结论或选择候选。
- 整案回应从案件详情 `case.current_assessment_id` 取目标，须与当前判断 `current_assessment.value.id` 一致。服务按本案当前已采用判断解析 revision，页面按返回值核对所见判断修订。待复核可回应。无已采用判断或只有系统收尾说明时不虚构目标。无需输入题号或指定某轮 C6。
- 逐题回应取最新 `GET W` 对应 `questions[].question_id` 和 `current.version`。未答、待复核、无候选、未分派均可回应。无需填写 assignment_version 或记忆序号。仅分派变化或另一题变化不影响本题回应。
- 每次用户提交生成一个 operation_key。提交成功按 reply_id 回读 GET，其他人刷新可见。GET 仅查本案，按 created_at、reply_id 升序分页，next_offset 为 null 表示结束。按目标及版本展示作者快照、含时区 ISO 8601 时间和原文。is_current 仅表示目标是否仍是当前判断或当前题版。旧版按原目标和 revision 或 version 标注，保留查看，不能挪到新版本。切案清空选择，历史比较和结案只读。
- 回应不等同于候选确认、正式答复、独立证据、任务完成或结案。成功后不改整案判断、题答状态、依据、分派、版本、记忆序号或用量，不触发模型或外部执行。

## 04 桥接与 05 持久化

- GET 使用原案件读取映射。POST 只将本路由纳入本批 War Room 写白名单，沿用实际登录、受信来源、对应租户及用户。写前可直接 GET 同案 replies（limit=1）核对 case_id、tenant_id、actor_id，不依赖 actions、目录、候选或任何外部接口。作者和时间由服务端确定，浏览器不得传入。
- 05 复用现有案件活动及目标记录，以专用动作和结构化目标保存原文、作者快照、服务端时间和操作回执。案锁内核对所属租户、当前判断或题版，独立追加，无需修改旧记忆、评论正文或数据库结构。原判断按 assessment_id 精确对齐，题号与题版须同时一致，禁止从文字或时间猜测关联。按原案、原作者、同键同内容返回首份 Reply，换目标或内容冲突，未知结果先回读，不自动重发。
- 沿用原生 RecordError 及 422 校验数组。401/403 表示登录、映射或写入不可用。404 为 case_not_found、memory_question_not_found。409 为 assessment_version_conflict、memory_version_conflict、resolved_case_memory_read_only、operation_key_conflict，提示刷新并由人重新判断。422 拒绝空白、越界、目标混填、伪造作者或额外字段。5xx、断连或超时先核原提交。

## 原生实施与验收

2026-12-13 · 本步实施前和实施后 OpenSpec 严格校验通过。原生实现及离线验证就绪，未更新服务或操作常驻业务。

- [外部路由](../../../../services/api/investigation_http/external_routes/cases.py) 经 [CaseOperations](../../../../services/api/investigation_http/ports.py)、[CaseService](../../../../services/api/app/socai2/case_service.py) 接入[独立回应存储](../../../../services/api/app/socai2/investigation_replies.py)。使用既有 activities 与 activity_targets 在同一事务保存 `war_room_reply_created` 及结构化回执，按租户、案件、动作和成功目标读取。未加表、迁移、配置项或其他业务动作。
- [回应直接验证](../../../../services/api/tests/test_socai2_war_room_replies.py) 4 项通过。隔离 ASGI 和内存 SQLite 执行真实活动写入与分页查询，同案两位受控身份分别写读，覆盖已采用判断、无候选未答题、旧答暂停待复核、改派及另题不影响本题、换版保留、旧键重放、错案错题与伪造作者拒绝、结案只读。复核前后原 War Room GET 及案件、判断和记忆记录不变。没有候选服务、外部工具或模型依赖。
- 连同[原三项](05-native.md)共 51 项定向检查通过。原生完整 OpenAPI 对照仅增加两份交接片段所列操作和类型，已复核原历史基线仍为同三处差异。新增文件 Ruff 和跟踪文件差异空白检查通过。
- 仍需本机 PostgreSQL、平台真实身份及浏览器核验。沿用[原三项装配](../../../../deploy/local-investigation/product/native/README.md#war-room-人工办理)。本步不另开写入口配置，定向加载待 00 协调，实际办理由 02 单写。
