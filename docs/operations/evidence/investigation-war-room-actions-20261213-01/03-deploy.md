# 03 · 本机平台和 Web 装配

2026-12-13 · **平台两读四写配置及离线装配核验通过，未执行部署。** 按[原三项办理设计](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/war-room-product.md#在办案件人工提问分派与确认候选)和[独立人工回应设计](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/war-room-product.md#回应整案判断或具体问题)分别在实施前通过严格校验。保留现有工作树、平台真实登录、只读用户映射、原生身份以及 Web 同源代理。

## 首步配置与原三项核验

- [平台启动器](../../../../deploy/local-investigation/product/platform/README.md#可选的-war-room-人工办理)新增 `--check` 和可选 `--war-room`。沿用原站私密目录的 `platform.env`、`native.env`、`platform-user.json`、`users.json`、`native-identity.json` 核对登录绑定、原生用户、租户与上游选择。只读挂载保留原工作树后端和用户映射文件。未加载平台登录凭据。
- 本批私密子目录 `03-deploy/` 内的 `war-room.env` 仅含 [04 指定的](04-bridge.md#03-装配) `SPIRITHUB_SOC_HTTP_WAR_ROOM_WRITE_ORIGIN`，与原生上游完全一致。启动器两种模式均通过 Compose 静默校验。比对实际渲染配置，办理模式仅在平台 API 增加这一项，平台库、挂载、端口和网络保持一致。未设置 `SPIRITHUB_SOC_HTTP_TRUSTED_ORIGIN`。已核环境变量不能隐式开启写入，空值、地址不符、重复键或夹带全局写配置均拒绝。
- 离线使用关联工作树的 `Settings`、`SocBridge` 及已选平台映射装配两种模式，禁止发出网络请求。受信读模式关闭办理，显式选择后启用。已逐项比对桥接操作清单与 [05 合同](05-contract.md#路由与类型)、[原生 OpenAPI](../../../integration/case-war-room-actions.openapi.json) 的方法和路径，仅为同案 `GET /war-room/actions`、`POST /war-room/questions` 和题下的 `POST /assign`、`POST /confirm`。处理人由 05 提供，产品按 `assignees[].{user_id,display_name}` 选择。未核验实际请求或页面操作。
- [Web 选择说明](../../../../deploy/local-investigation/product/web/README.md#更新生产构建)改用本批文件。按[上版交付](../investigation-war-room-live-20261213-01/03-web.md)核 Web 现有镜像、源码与静态资源指纹、代理配置、Compose 归属和健康状态。平台 API、平台库实际配置和健康状态同样通过。已核本机 Node、npm、已装构建依赖及缓存底座。现有代理覆盖四条路由，无需新增转发或浏览器写开关。
- 本批 `03-deploy/before.json`、`03-deploy/web/web.toml` 和 `03-deploy/web/rollback.env` 已保存并读回，回退文件解析后与运行的 Web 版本匹配。私密目录和文件分别为 0700 和 0600，均在 Git 忽略范围。平台启动器 Ruff 检查通过。

## 加入回应后的同批装配

沿用本批专用配置，未增加开关、挂载或代理规则。已同步[平台检查清单](../../../../deploy/local-investigation/product/platform/README.md#装配前检查两项读取与四项写入)和 [Web 版本选择说明](../../../../deploy/local-investigation/product/web/README.md#更新生产构建)。

1. 对照 [05 回应合同](05-replies.md#路由与字段)、[原生回应 OpenAPI](../../../integration/case-war-room-replies.openapi.json) 与 [04 新版桥接](04-bridge.md#人工回应增量)，在指定工作树离线导入实际 FastAPI 路由，核桥接白名单、包内 `bridge_contract.json`、平台注册方法及 `schemas/platform-api.v1.json`。原四条与 `GET /replies`、`POST /replies` 合成两读四写，方法、路径、分页及请求和响应类型一致。原 `GET /war-room` 单独保留。
2. 复核两份 Compose 选择和实际映射，用隔离传输替身在出站前截断。只读模式允许查询回应，四项写入均被拒绝。办理模式下，两类回应各自先读同案 `replies` 核身份，不依赖 `actions`。未放开整案采用，写入未送达上游。以上均为离线检查。
3. 已核 `GET /replies` 仅接受 `limit`、`offset`，拒绝目标、版本、当前状态和重复参数。`POST /replies` 不接受查询参数。已核现有同源代理传递查询和正文，禁止自动重试。
4. 02 更新的 `web/src/shared/api/generated/live.ts` 已与平台六项操作逐一对齐。已核查询参数和提交类型，回读类型含 `next_offset`、`reply_id`、`target`、`is_current`。页面需沿 `next_offset` 查 `reply_id`，按 `target` 分组并按 `is_current` 区分当前与旧版。实际页面分组、独立保存及原判断和题答保持不变由 02、05 另验。

## 待交接

原生由 05 核验并装配。待 04 和 02 各自直接验证通过、总协调安排切换后，再核对当时的原站和本批源码，定向加载平台 API，独立构建并切换 Web。Web 配置回退选用本批 `web/rollback.env`。平台关闭办理时原站启动器省略 `--war-room`，仍加载当时工作树。仅 02 在 07 交接后办理真实案件。03 基线只含 Web、平台 API 及平台库，不包含 07 管理的调查执行器。

收尾复核时，Web、平台 API 和平台库的容器、启动时间与配置均与准备前一致。本步未构建新镜像，未重建或重启服务、创建账户、访问业务接口或改写业务记录。真实登录复验、本机运行路由、实际办理与按号读回另验。
