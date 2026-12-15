# 本机调查产品站

[案件工作台](http://127.0.0.1:4188/cases) · [部署验收](../../../docs/operations/evidence/investigation-v2-site-20261212-01/README.md) · [职责和顺序](../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/product-alignment.md)

这是本机 Docker 常驻读站。前端是 SpiritHub 工作台生产构建。平台以真实登录提供同源 API，调查 HTTP 从原有 `socai2-local-sf` 站点的调查数据库读取。平台账户和调查业务上下文分别管理，未启用依赖上游个人令牌的转发写入。复用原调查站，本机 dispatcher 已在[首题与显式续查](../../../docs/operations/evidence/investigation-opening-20261212-01/README.md)基础上更新并固定为[待核题接续版本](../../../docs/operations/evidence/investigation-v2-continuation-20261213-01/README.md)，未切换 21。4177 独立查阅站及临时合成预览均不参与本产品取数。

## 使用和核查

从 socai2 根目录执行。实际配置使用本机受控目录，不能粘贴完整环境、凭据和业务返回。平台登录文件 `platform-login.json` 只在本机保存，包含 `username, password`。用户自行修改密码后不得使用过期文件测试。

```sh
P=.local/validation/investigation-v2-site-20261212-01
C=deploy/local-investigation/product
PY=.local/conda-envs/socai2/bin/python
docker compose --env-file "$P/native-compose.env" -f "$C/native/compose.yaml" ps
docker compose --env-file "$P/platform.env" --env-file "$P/native.env" -f "$C/platform/compose.yaml" -f "$C/platform/compose.bridge.yaml" ps
docker compose --env-file "$P/web-release.env" -f "$C/web/compose.yaml" ps
```

## 依赖与维护顺序

1. **业务数据。** 保持原站调查库、受控业务上下文、网络和镜像可用。参考[核心读回](../../../docs/operations/evidence/investigation-v2-site-20261212-01/06.md)执行 `service/check.py`。退出码 2 表示缺少可核验案件，不能补造案号。
2. **调查 HTTP。** 按[原生服务说明](native/README.md)准备或核对运行配置和路由。该服务只给本机和指定容器网络使用，独立服务的业务上下文没有个人登录，不能将此端口当作前端入口。
3. **平台与映射。** 按[平台说明](platform/README.md)复用真实平台库。首次初始化、准备[真实用户映射](../../../docs/operations/evidence/investigation-v2-site-20261212-01/04.md)及加载映射有先后顺序。首次准备空映射、平台登录、用户绑定与最终应用启动都需核对。无映射或缺少写凭据时按原错误返回。
4. **产品 Web。** 按 [Web 发布与核对](web/README.md)复用镜像。前端源码更新后按工作树重新构建，校对实际容器和静态资源。只刷新浏览器不会把源代码变更发布到 Web。
5. **真实登录。** 平台检查命令 `"$PY" -B "$C/platform/login.py" "$P" --via-web`。浏览器验收使用当前脚本（本机留存 `../../../docs/operations/evidence/investigation-v2-site-20261212-01/site-check.cjs`），先从受控环境提供 `CHROME_EXE` 和 `PLAYWRIGHT_LOCATION`，再执行 `node docs/operations/evidence/investigation-v2-site-20261212-01/site-check.cjs "$P"`。此脚本会正常登录并退出验收会话。

所有新服务使用 `unless-stopped`，需要本机 Docker 引擎、原站和源码所在工作树保持可用。容器常驻独立于聊天窗口，未做机器重启演练。完整平台就绪还依赖[平台专属 OpenSearch](platform/README.md#本机平台搜索依赖)，仅能从平台 API 的回环访问。重建平台 API 前先按该节说明处理搜索容器，重建后绑定新身份并复验。分别检查完整就绪、产品登录和调查读取。
