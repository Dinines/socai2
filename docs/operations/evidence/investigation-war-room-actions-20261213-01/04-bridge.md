# 04 · SpiritHub 人工办理转发

2026-12-13 · **平台两读四写接线与定向验证通过，已具备交 03、02 的条件。** 原 War Room GET 单独保留。原三项办理与独立回应均在实施前通过各自的 OpenSpec 严格校验。[原三项规格](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/war-room-product.md#在办案件人工提问分派与确认候选)和 [05 合同](05-contract.md)沿用。04 未部署或操作真实案件。

## 03 装配

- 平台新增 `SPIRITHUB_SOC_HTTP_WAR_ROOM_WRITE_ORIGIN`，默认不设。启用时从本机私密配置指向与 `SPIRITHUB_SOC_HTTP_BASE_URL` 完全相同的原生 origin。要求 `SPIRITHUB_SOC_HTTP_TRUSTED_READS=true`，不得同时设置 `SPIRITHUB_SOC_HTTP_TRUSTED_ORIGIN`。沿用原先只读挂载的私有用户映射、租户和实际登录。
- 仅对 [05 合同](05-contract.md#路由与类型) 的提问、分派、确认及 [独立回应](05-replies.md) 四项 POST 启用。每次提交前分别 GET 同案 `actions` 或 `replies?limit=1`，核实同案、映射的调查用户及租户。05 配置原生固定身份与办理人来源，平台不组装名单。装配条件见 [03 回执](03-deploy.md)。

## 02 接入

- 平台前缀、相对路径、成功回执及业务错误码按 05 合同。读取沿用 `INVESTIGATIONS_READ`，写入沿用 `INVESTIGATIONS_UPDATE`。未开启办理时 `actions` 及四项提交返回 403 `soc_war_room_actions_disabled`，有真实读取映射仍可读原 War Room 及回应。缺映射或身份不符返回 403 `soc_identity_unmapped` 或 `soc_identity_mismatch`。写入结果未知须先回读，禁止自动重试。
- 操作名为 `socai2_war_room_actions`、`socai2_war_room_open`、`socai2_war_room_assign`、`socai2_war_room_confirm`。平台已提供 `Socai2WarRoomActions`、`Socai2OpenBody`、`Socai2AssignBody`、`Socai2ConfirmBody`、`Socai2ActionReceipt`。02 可在关联树 `web/` 执行 `node tools/openapi/node_modules/openapi-typescript/bin/cli.js ../schemas/platform-api.v1.json -o src/shared/api/generated/live.ts`。04 不写 Web。

## 首步验证

1. 配置及桥接已实现。关联树现有 Python 3.12 环境下，`backend/tests/soc/test_bridge.py`、`backend/tests/api/test_socai2.py` 本步选取的 41 项隔离测试通过，覆盖原读、令牌、只读映射、写入范围、逐次核验、冲突和未知回执。配置与桥接的 Ruff、严格 mypy 检查通过。未连真实上游。
2. 已用 [原生 OpenAPI 增量](../../../integration/case-war-room-actions.openapi.json) 同步平台。关联树 `scripts/sync_socai2_contract.py --check --war-room-actions` 及原 `--check --war-room` 分别对对应原生片段通过。对比生成前的结构，`backend/src/spirithub/soc/bridge_contract.json`、`schemas/platform-api.v1.json` 只增四条路由和十二个新组件，`docs/refactoring/go-backend/inventory.json` 仅增四条 Python 接口记录，原读、告警及共享结构均未动。
3. 关联树 `backend/src/spirithub/api/routes/socai2.py` 沿用平台会话、路径和权限校验，`soc/bridge.py` 和 `soc/bridge_schemas.py` 核对三项提交及回执中的案件、题号、操作键和正序号。提问的题号从回执取得。使用 FastAPI 本地测试应用与 HTTP 替身，最终 52 项定向测试通过，含上述第一步。覆盖四条接口、参数越界、未登录与权限、错租户与错用户、写前读取失败不提交、分派与清空、原样传递核查、冲突、回执错位与断连不重发。原生 4xx 状态及安全错误码保留，写后断连或回执不符返回 `soc_submission_unknown`。
4. 运行时生成的原 GET 及四条新接口逐条核对平台 OpenAPI 和清单归属通过。只读确认 02 的 `live.ts` 已含上述四个操作及五个类型。变更涉及的 Python 文件 Ruff、四个运行模块严格 mypy 和 `git diff --check` 均通过。真实平台会话、同案保存和按号回读由 03、02 后续实测。

## 整案复核边界

War Room 的 `CaseRoomProgress.tsx` 由当前已采用版本定位来源，可经「案件资料」的「形成依据」或单一结果对应的「查看判断原轮」复核。平台已有 GET `/cases/{case_id}/assessments`、`/results/{result_id}` 和 `/results/{result_id}/adoption-preview`。原轮 `RunViews.tsx` 在条件满足时提供「采用此结果」，`AdoptResultDialog.tsx` 只接受对已保存结果的采用理由及必要确认。`case_adoption.py` 复核原有整案结果并追加判断版本，不接收重写的结论。

仅从源码及本机配置结构核对，原整案 `POST /cases/{case_id}/results/{result_id}/adopt` 在平台注册，但本机映射无令牌且未启用全请求受信，也不在四项操作范围内，发送前将被拒绝。未点击采用，未发现整案判断正文的人工新建或改写接口。原题确认和人工回应均不更新整案判断。

## 人工回应增量

已核 [01 规格](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/war-room-product.md#回应整案判断或具体问题) 和 [05 冻结合同](05-replies.md)，本步实施前严格校验通过。沿用 03 的相同配置，新增 `socai2_war_room_replies` 读取、`socai2_war_room_reply` 追加。写前单独读取同案回应页核实身份，不依赖目录、候选或其他操作。未部署。

[原生回应片段](../../../integration/case-war-room-replies.openapi.json) 与关联树 `scripts/sync_socai2_contract.py --check --war-room-replies` 核对通过。平台已含 `Socai2ReplyBody`、`Socai2Reply`、`Socai2ReplyPage`、`Socai2ReplyItem` 及两种目标与已保存判断版类型。清单按方法与路径分别登记 GET、POST。相较第一步产物仅增上述两项操作及七个类型，原 GET、原办理和告警合同不变。只读确认 02 的 `live.ts` 已含新增操作和类型。

## 本批平台验收

- 三个原生片段的定向同步检查通过。关联树实际 FastAPI 应用生成的七条 War Room 操作与平台 OpenAPI、清单按方法及路径逐一核对通过。Ruff、严格 mypy 和 `git diff --check` 通过。
- 最终两份测试文件中 **61 项定向测试通过**，包含原三项和独立回应。回应覆盖整案判断及原题、未提供候选或目录时独立提交、逐次身份重核、只读模式、分页、原文及换行保留、目标混填、空白或越界、伪造作者、跨案及回执错位。回应以 `reply_id` 回读并按目标核版，不要求正式题答序号。另有上节记录的既有非 War Room 路由断言未通过，未修改该断言。
- 两个独立的模拟登录映射及对应上游身份读回同一回应，原作者和旧版标记保留。此项仅为本地 FastAPI 与 HTTP 替身验证。真实持久化归 05，实际加载及同案操作归 03、02，未以单账号刷新认定真实多人验证。
- 仅本机的 `.local/validation/investigation-war-room-actions-20261213-01/open-war-room.html` 已静态核对本批 07 同案指针、站点配置、注册路由和 War Room 页签。单一手动链接且不传来源，无脚本、自动跳转或凭据，文件权限 0600，目录 0700，Git 忽略。未访问页面或改动旧跳板。

## 既有差异

额外检查 `backend/tests/api/test_socai2.py::test_released_operations_and_native_attachment_boundary` 未通过。其断言只允许附件注册不由平台通用桥接提供，原合同还含平台未注册的 `POST /cases/{case_id}/response-links`。对照本分支原有路由与原生合同，差集前后一致。本批新增四条均已注册，未开放无关写入口或修改原断言。该项交总协调记录。
