# 05 · War Room 人工办理对接合同

本批 `investigation-war-room-actions-20261213-01`。供 04 平台桥接、02 产品、03 装配和 01 规格对齐。**字段与路由已冻结，供 02、04 开工。部署另验**。按 [本步设计](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/war-room-product.md) 复用原生用例，原 War Room、告警交接及图谱合同不变。

## 路由与类型

[原生 OpenAPI 增量](../../../integration/case-war-room-actions.openapi.json)仅含以下四条新增操作及其引用类型。[原 War Room GET](../../../integration/case-war-room.openapi.json)单独保留。

下表相对原生 `W = /api/v1/socai2/cases/{case_id}/war-room`。04 沿现有平台案件前缀转接同一相对路径。路径中的 case_id、question_id 均为 UUID。新增四条为原生 OpenAPI 增量，均无 query，拒绝额外参数、额外 body 字段及路径外的重复题号。成功均为 HTTP 200 JSON，以下为原生响应本体。

| 方法和路径 | 输入 | 成功返回 |
| --- | --- | --- |
| GET W | 沿用可选 sequence、since_sequence | 原 WarRoom |
| GET W/actions | 无 body，只取最新 | WarRoomActions |
| POST W/questions | OpenBody | ActionReceipt |
| POST W/questions/{question_id}/assign | AssignBody | ActionReceipt |
| POST W/questions/{question_id}/confirm | ConfirmBody | ActionReceipt |

以下为字段合同。UUID 为字符串，Text 至少含一个非空白字符，Count 为非负整数，Version 为正整数，时间为含时区的 ISO 8601 字符串。所有字段必传或必返，空列表用 `[]`，明确可空处用 `null`。

```ts
type WarRoomActions = {
  case_id: UUID, sequence: Count, tenant_id: UUID, actor_id: UUID,
  read_only_reason: "case_closed" | null,
  catalog: CatalogOption[], catalog_reason: "case_closed" | "no_catalog" | "no_available_question" | null,
  assignees: { user_id: UUID, display_name: string }[],
  questions: QuestionActions[]
}
type CatalogOption = {
  option_id: UUID, run_id: UUID, text: string, evidence_requirements: string[],
  scope: {
    kind: "whole_case" | "selected_alerts" | "explicit_objects",
    alert_ids: UUID[], object_keys: string[],
    window_start: string | null, window_end: string | null, limitations: string[]
  }
}
type QuestionActions = {
  question_id: UUID, version: Version, assignment_version: Count, assignee_id: UUID | null,
  can_assign: boolean, candidates: CandidateOption[],
  candidate_reason: "case_closed" | "no_candidate" | "candidate_stale" | "revision_pending" | null
}
type Finding = "support" | "counter" | "unrelated"
type CandidateOption = {
  option_id: UUID, run_id: UUID, version: Version, sequence: Version,
  verdict: "supported" | "refuted" | "unresolved", answer: string,
  change_reason: string, gaps: string[], next_step: string | null,
  fields: {
    ref: string, direction: "support" | "counter" | "context" | "unknown", reason: string,
    field: { alert_id: UUID, material_id: UUID, revision: Version, path: string,
             role: "observation" | "source_label" },
    inflow_sequence: Version | null, allowed_findings: Finding[]
  }[],
  required_checks: { inflow_sequence: Version, alert_id: UUID, refs: string[] }[]
}
type OpenBody = { operation_key: UUID, option_id: UUID, proposition: Text, next_step: Text }
type AssignBody = { operation_key: UUID, expected_assignment_version: Count, assignee_id: UUID | null }
type ConfirmBody = {
  operation_key: UUID, option_id: UUID, expected_version: Version, reason: Text,
  checks: { ref: Text, finding: Finding, reason: Text }[]
}
type ActionReceipt = { case_id: UUID, question_id: UUID, operation_key: UUID, sequence: Version }
```

## 选项、身份与提交

- **04 身份**。平台先核真实登录和受控映射，按已配置的本机受信上游及明确开启的三项写白名单办理。原生独立站 BusinessContext 是固定受控身份，不提供登录。04 核实映射的调查 tenant_id、upstream_user_id 与原生 actions 的 tenant_id、actor_id 一致，写前也须匹配。原生从服务上下文取操作者、校验同租户用户。仅受信读配置不开放写。禁止浏览器指定操作者、租户、任意 HTTP 目标或转发身份头。身份不合或未开写时保留原 GET，禁用操作并说明原因。
- **02 选择**。仅最新视图使用 actions，按 case_id、sequence 对齐 W，按 question_id 对齐 questions[].current 的两个版本。不同步时刷新。历史截止、比较视图、切案或能力读取失败时禁止沿用选择。结案时 read_only_reason 为 case_closed，目录、人员、候选为空，can_assign 为 false。可操作时相应 reason 为 null。空列表与读取失败分开。
- **提问**。从本案有效冻结轮次经 read_investigation_catalog 取业务题，仅列可新增项，展示题干、范围和证据要求。option_id 稳定绑定本案、Run、C1 和目录键，服务还原并重验来源，按 OpenQuestion 登记。人只选目录项、填写命题和下一步。无目录与全部已登记分开。题号取回执，不用目录文本匹配。
- **分派**。assignees 只取下节限定的真实人员，提交时重验归属及选择范围。按选中题的 assignment_version 直接分派或改派，明确传 null 清空。无人可选不虚构账号，有原办理人仍允许清空。仅改变分派关系。
- **候选**。按本案实际任务和轮次已保存的单包或分包题级来源，经 read_investigation_candidate 对原题和当前材料复核。option_id 绑定本案、原题、版本与冻结候选来源，由服务解析。无来源、过期、材料修订待处理时分别提示。不得用 C6、阶段稿、当前正式答复、同文题或跨案建议替代。candidate.sequence 为候选依据的记忆位置，可能早于 actions.sequence。提交用该题 version，其他题登记或分派变化不直接使候选过期。确认前不改变正式答复。
- **核查**。逐项展示 fields 的方向、理由、角色与依据版本。每个 required_checks 元素必须从其 refs 中选一个 observation，按该 ref 的 allowed_findings 选方向并单独填理由。支持和反证沿原方向，背景只可选 unrelated，未知方向只在未决时允许三种选择。非可选字段 allowed_findings 为空。无待核成员时 checks 传空数组。另填总体 reason。服务在写事务内重验并用 ConfirmCandidate 还原原答和引用，禁止回填或改写候选正文、内部工件号、analysis_id 或来源对象。未决答复仍可待跟进。
- **选项号**。目录与候选的 option_id 均由原生端生成并在对应集合解析，仅作选择。重复请求能按原始绑定核对原回执，不能因选项已被使用而重复写或误报过期。浏览器无须手输任何 ID。三项写均不调模型，不改变整案采用、报告发布和结案。

## 办理人配置及消费

- 04、02 只消费 `GET W/actions` 的 `assignees[].{user_id,display_name}`。选中后原样送 user_id 至 assign 的 assignee_id，清空送 null。页面不再请求 /people 组装选项，不让用户输入标识。仅一人可分派和清空，保留改派现场未验。
- 05 优先复用 `SOCAI2_OWNER_DIRECTORY_PROFILE_FILE` 和 read_owner_directory 的租户、名单与 SpiritHub 人员投影规则，返回真实投影 display_name。原 /people 缺配置时的 503 口径保持不变。
- 05 支持单独显式配置 `SOCAI2_WAR_ROOM_ASSIGNEE_PROFILE_FILE` 指向容器内只读私密 JSON，严格字段 `{tenant_id:UUID,user_id:UUID}`。仅用于已在平台映射、目录中无投影的本机操作者。05 在装配前核既有 platform-user.json、users.json、native-identity.json 和原生受信上下文的同一映射，只投影调查侧两字段。无需新账号、令牌或人员数据写库。文件仅留本批私密目录并以 0600 只读挂载。原生按租户、上下文操作者和 public.users 同一有效账号重验，取库中真实 username 作为显示名。按用户去重，目录优先，不枚举同租户所有账号。
- 无任一配置时无可选人员，禁止猜测或默认自领。已配置却损坏或读取失败时明确报错，不放宽到其他来源。04 在真实登录后独立校验绑定与三项写范围，不能靠显示名判断登录。

## 回读与失败

每个意图由页面生成一次 operation_key，按原案、原操作者、同键同内容防重。同键换内容冲突。写成功按回执 sequence 读 `GET W?sequence=S&since_sequence=S-1`（实际发送计算后的整数，首条起点为 0）。核该题 changes[].kind 为 opened、assigned 或 answered，核 actor_id、affected_question_ids 和对应 current、依据、历史。随后刷新最新 W 与 actions。原题提出人取 origin_sequence 对应 opened 的 actor_id。读取最新时即便 sequence 为 0 也省略截止参数。

原生业务错误沿用 `{"detail":{"code":string,"message":string,"context":{}}}`，参数校验也可为 422 的 detail 数组。04 透传状态与安全错误码，02 不回显输入原件。

| 状态 | 处理 |
| --- | --- |
| 401 / 403 | 登录、可信映射或写入不可用，停止提交 |
| 404 | case_not_found、memory_question_not_found、memory_assignee_not_found 等，重新读取可用范围 |
| 409 | operation_key_conflict、resolved_case_memory_read_only、memory_question_exists、memory_option_stale、memory_assignment_conflict、memory_version_conflict、memory_candidate_stale、memory_revision_pending、memory_context_changed、memory_material_changed 等，重读后由人重新判断 |
| 422 | invalid_input、memory_candidate_coverage、memory_candidate_direction 或字段校验，提示补齐或修正 |
| 5xx / 超时 / 断连 | 区分读取失败与写结果未知，先回读，不自动重发。确需复核原提交只用原键原内容 |

本步仅冻结合同。后续依次核原生 OpenAPI、三类来源和命令、同键回读及冲突、平台映射和产品真实操作。本批实际新案仅由 02 在 07 交付待确认候选后办理。
