# 05 · 整案人工判断与保护的原生合同

依据[版本与自动采用保护](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/war-room-product.md#版本与自动采用保护)。本批仅约定人工判断和与 AI 结果的对照。R4 期间仅在隔离副本验证，不表示常驻 HTTP 或平台已更新。下文 `C` 代表 `/api/v1/socai2/cases/{case_id}`。

## 追加人工判断

新增 `POST C/assessments`，无 query。JSON 只收下列必填字段。前端只让人填写判定、判断原文和修改理由。

| 字段 | 类型与来源 |
| --- | --- |
| `operation_key` | UUID，一次明确提交一个键，未知结果保留原键和原意图 |
| `expected_assessment_id` | UUID，来自同案 `GET C` 的 `case.current_assessment_id`。无当前判断时不能改判 |
| `expected_scope_revision` | 非负整数，来自同一次读取的 `case.scope_revision` |
| `human_verdict` | `malicious / benign / false_positive / needs_review`，沿用整案判定枚举 |
| `conclusion`、`reason` | 各为非空白纯文本，保留换行。理由至多 4000 字符 |

成功 HTTP 200 返回 `case_id, previous_assessment_id, assessment_id` 三个 UUID 和整数 `assessment_revision, case_row_version`。作者来自可信用户，服务生成时间。案锁内同人同键同意图返回原回执，即使已换版也不切回。仅在办且版本、范围仍相符时新增一版。校验失败不写入。

- 422 表示缺字段、空白、非法类型或枚举、多余字段或 query。403 表示非用户或操作者不属当前租户。404 表示当前范围内无此案。
- 409 的 `detail` 可为 `assessment_version_conflict`、`case_scope_revision_conflict`、`case_reopen_required`、`operation_key_conflict`。冲突时保留输入，重读当前判断和范围，不自动重提。
- 原 `C/war-room/replies` 只回应，仍绑定原目标版本。保存说明、登记人工判断和确认原题候选是三个独立动作。

## 读回及对照

| 原入口 | 04、02 取数 |
| --- | --- |
| `GET C` | `current_assessment.value` 原有 `id, revision, scope_revision, origin, validity, conclusion, reason, actor, adopted_by, formed_at, adopted_at`，增加可空 `human_verdict, previous_assessment_id`。作者显示取 `actor.name_snapshot`。人工版 `origin=human`，`current_assessment.business_verdict` 保持空。成员表示研判适用范围，不表示已查证每项材料 |
| `GET C/assessments?limit=&offset=` | 可省参数，默认 20、0。按修订倒序分页，`items[]` 增加同名两字段。按 `previous_assessment_id` 和同案 `id` 追前版，必要时沿 `next_offset` 续读。原 AI 版保留 `business_verdict, conclusion, sources[].result_id, results[].id, results[].source_run_id`。新人工版不挂模型来源，旧版缺字段读作未知 |
| `GET C/history` | 按 `next_cursor` 续读，区分在途轮、无有效结论、系统说明、人工保存与最新有模型结论的整案轮。用同条 `run.id` 和 `result.source_run_id` 核对，取 `result.id, business_verdict, conclusion, delivery_state, validation_state`。由 `GET C/runs/{run_id}` 和 `GET C/results/{result_id}` 核范围、成员、限制与缺口。不把上轮来源当最新结果 |
| `GET C/results/{result_id}/adoption-preview` | 无 query，取 `current_assessment, candidate, source_run, review_token, can_adopt, refusal_reasons, input_freshness, requires_pending_work_acknowledgement`。核同案、当前版、候选、范围、覆盖和时效。预览或保留当前不写入 |
| `POST C/results/{result_id}/adopt` | 沿用 `operation_key, expected_review_token, reason`，需要时显式传 `acknowledge_pending_work`。成功回执含原 `result_id` 及前后判断标识、修订和案件行版，随后刷新详情与历史。采用后来源仍为模型，`adopted_by` 是采用者。过期、未确认或不可采用不切换 |

当前为人撰写的判断时，无论新轮在改判前还是之后启动，模型交付与系统说明均保留原人工指针。单列模型新结果及差异，只有明确采用并通过原审核才切换到模型版。旧版回应、题答和分派不迁移。平台只放行上述具体路径，禁止透传作者、时间和任意内部命令。
