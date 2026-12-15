# 04 · 整案人工改判与显式采用

2026-12-13 · **平台候选版的整案改判和显式采用接线及定向验证通过，未部署。** 已核[版本与自动采用保护](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/war-room-product.md#版本与自动采用保护)、[05 原生合同](05-contract.md)及[隔离验证交接](05-native.md)，实施前严格校验通过。04 仅在指定 SpiritHub 关联树更新后端、平台合同、同步工具和定向测试。原基本办理版保持运行。

## 03 配置交接

平台专用 `SPIRITHUB_SOC_HTTP_CASE_REVIEW_WRITE_ORIGIN`，默认不设，值须与 `SPIRITHUB_SOC_HTTP_BASE_URL` 的受控原生 origin 相同。要求已有 `SPIRITHUB_SOC_HTTP_TRUSTED_READS=true`、原私有用户映射及租户，禁止同时配置全请求 `SPIRITHUB_SOC_HTTP_TRUSTED_ORIGIN`。与基础办理的 `SPIRITHUB_SOC_HTTP_WAR_ROOM_WRITE_ORIGIN` 分开，原四项不自行获得新能力。配置仅覆盖同案 `POST /cases/{case_id}/assessments`、`POST /cases/{case_id}/results/{result_id}/adopt`，不开放其他路径。两条写均沿用调查更新权限，提交前 GET 同案 `war-room/replies?limit=1` 核案件、租户和用户。关闭该配置返回 403 `soc_case_review_disabled`。上线须先核 05 增量及原生版本。

## 02 合同交接

04 负责关联 SpiritHub 树中的 Python 后端、桥接合同、`schemas/platform-api.v1.json` 和操作清单。仅由 02 生成 `web/src/shared/api/generated/live.ts`，已只读核对生成后的操作名和类型。在关联树 `web/` 下执行 `node tools/openapi/node_modules/openapi-typescript/bin/cli.js ../schemas/platform-api.v1.json -o src/shared/api/generated/live.ts`。

- 新增 `socai2_human_assessment`，使用 `Socai2HumanAssessmentRequest`、`Socai2HumanAssessmentReceipt`。原 `socai2_E21` 继续使用 `Socai2ResultAdoptionRequest`、`Socai2ResultAdoptionReceipt`。
- 原 `socai2_assessments` 的 `items[]` 和 `socai2_adoption_preview` 的 `current_assessment` 共用 `Socai2AdoptedAssessment`。新增 `human_verdict`、`previous_assessment_id` 均可缺省或为空。详情 `Socai2CaseDetail.current_assessment` 沿用原生的可空对象，按 [05 字段合同](05-contract.md#读回及对照) 核对 `value` 下的两字段。`generated/socai2.ts` 既有映射自动去除类型前缀。
- 05 的 OpenAPI 片段只包含新 POST。已据同批 05 接口定义同步读回字段和详情说明，定向 `--check --human-assessment` 通过。与本步修改前比较，平台和桥接只增加一条 POST、两个新类型，修改上述两个读模型。清单仅新增该 POST。原 GET、原采用、基础办理和告警接口保持，04 未写 Web。

## 身份、写入及读回

- `backend/src/spirithub/config.py` 和 `soc/bridge.py` 校验指定来源和路径，`api/routes/socai2.py` 继续使用实际登录与案件权限，拒绝额外查询参数。`soc/bridge_schemas.py` 分开校验两个请求及回执，不允许浏览器指定作者、租户、时间或其他命令。原生身份与登录映射不符时拒绝提交。不得用来源配置替代 05 实际业务身份和同案校验。
- 人工研判原样提交所见的判断和范围版本、判定、正文及理由，回执核案件、原版及新修订。显式采用原样提交所见预览凭据、理由和本人实际确认的待办选项，核案件、原结果及前后版。实际版本、范围、预览时效与同键重读由 05 在事务内复核。平台不替换预览凭据，不默认确认待办，不以最新指针否决已成功的同键回执。
- 详情、判断历史、调查历史和原结果预览均为 GET。新人工判断的人工判定与模型判定分列，保留未扩展的旧记录。采用成功后应能查到新模型来源、采用者及先前人工版本。冲突保留原生 409 及安全错误码。写后回执错位或结果未知先回读，不自动重发。

## 定向检查与未验范围

| 检查 | 本批结论 |
| --- | --- |
| 两份桥接与 API 测试 | `backend/tests/soc/test_bridge.py` 和 `backend/tests/api/test_socai2.py` 按 `case_review or case_history` 通过 15 项。连同上一批桥接、令牌和 War Room 相关用例共 76 项通过。首次来源测试同时触发原办理保护，调整测试为单独开启复核配置后通过。未放宽运行校验 |
| 身份和读回 | 隔离 FastAPI、HTTP 替身验证会话及权限、原配置关闭写入、同案逐次映射、伪造字段与空白拒绝、原文换行、前版与范围冲突、预览变更、待办未确认、采用前后读回、原键重读与错误回执不重试。模拟读回覆盖平台字段传递，自动采用保护及实际持久化见 [05 独立验证](05-native.md) |
| 合同与静态核对 | `scripts/sync_socai2_contract.py --check --human-assessment` 读取本批 05 片段。用同批 05 读模型定义核对 FastAPI 输出。基础办理的三个片段检查均通过。平台 FastAPI、合同和清单按方法与路径逐项核对 15 条相关操作通过。变更范围 Ruff、运行模块严格 mypy、差异空白检查通过 |

本批 04 未修改 socai2 服务源码、原库、运行配置或 Web，未重启、部署、调用模型、投递任务或访问实案。未做全量历史合同核销。实际验收仍需 05 回迁及增量、[03 定向加载](03-prepare.md)、[02 真实页面办理](02-ui.md)，核人工改判、真实新 AI 结果不覆盖、对照保留和本人明确采用后的同案历史。原站基础七笔和隔离验证均不能代替这一步。多人独立登录未验。立即调查与新题流程不在本步范围。
