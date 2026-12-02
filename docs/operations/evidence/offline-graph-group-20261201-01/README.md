# 可选身份图配置：本地入口、保存与只读探针

基线 `b1e625f52ca8ffc649ebca6d51604dc32bfbd333`，活动分支 V1.1。本批仅推进既有统一配置计划中的身份图连接组，未接现场、真实 Neo4j 或业务数据，没有提交、构建介质或部署。

## 实际入口和范围

- `deployment/configure-site.sh --site <绝对路径> [--config <绝对JSON路径>]`：知识组后、剩余设置前处理图组；文件和交互共用 `connections.graph = {enabled, profile}`。未启用时不问连接项，启用时填原生 `uri/username/password/database`，沿当前独立读取器的 `neo4j` 数据库合同。
- 图文件为 `$SITE/dispatch-secrets/identity-graph.json`，按0600保存。dispatcher 沿原秘密目录挂载和 `AISOC_IDENTITY_GRAPH_CONFIG_FILE=/run/secrets/identity-graph.json` 加载，配合 `SOCAI2_SOURCE_GRAPH_ENABLED`；没有新建账号、权限或复制其它组件密码。
- 保存前用原 `_identity_read_config()` 和 `get_identity_read_session()` 检查。后者独立 READ_ACCESS 会话只执行固定 `RETURN 1 AS ok`，核一行整数1，退出时关闭；不调用全局图驱动、初始化或迁移。不接受任意查询。
- probe 查询总时限取已有策略 `query_transport.query_timeout_seconds`，新建时从同版默认策略取得，后续从实际 runtime 策略取得。原驱动内部连接设置保持，不据本步声称清理全仓硬编码。
- 保存后的 `configured` 只校验文件，不重复连接。显式 `deployment/check-site.sh --site <绝对路径> --stage graph` 或 `--stage services` 才核连接。错误停止，不覆盖原有效配置；宿主 EXIT 清理临时含密码文件和草稿，原文件保留。

旧站缺少管理组时不接管已有手工 profile/env；显式管理后零改保存不重写字节或密码，关闭保留 profile。可选 JSON 不加入必需 `FILES/runtime` 或原两项文本 `SECRET_FILES`，不增加 Compose 挂载。Bolt URI 不进入只接 HTTP(S) 的允许名单解析。

身份图平台接口在原平台 app 进程，standalone 调查 HTTP 不新增图路由或假接线。外部平台如需读取，应显式取得同一受控文件并挂载、设置原专用环境变量。图 schema 来源仍为固定 revision 随包的 `deployment/source/schemas/graph-schema.yaml`，本步不自动应用该文件。

## 直接验证和独审

7个方法首轮全部通过：3项配置/宿主检查、1项直接受影响的原向导检查、3项原生探针检查。

- 两输入同值，私密文件与 dispatcher 设置保存/读回，查询时限派生，未接管旧配置、零改字节/密码和关闭保留。
- 实际宿主图组代码用命令替身核成功与失败、失败先于保存、EXIT 删除临时秘密；没有调用 Docker 或外部服务。
- 原生文件验证使用真实加载器；正常/认证失败使用驱动替身，核 READ_ACCESS、固定查询、配置时限、连接关闭、不触全局驱动或迁移。configured 校验原文件及权限而不联网。
- Ruff、shell语法和受影响 diff 空白检查通过；OpenSpec strict 通过。复用此前知识/其它存储组结果，不重复测试。

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=services/api:deploy/offline/standalone:deploy/offline/standalone/tests .local/conda-envs/socai2/bin/python -m unittest -q test_site_graph_group test_site_wizard.WizardTests.test_fresh_alias_update_and_existing_password_preservation
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=deploy/offline/standalone/tests .local/conda-envs/socai2/bin/python -m unittest test_site_graph_probe
```

未参与实现者已限定源码独审通过，核输入→原生探针→保存→读回、旧值保留、秘密文件处理、实际挂载及固定 revision 打包接线，未见剩余阻断。独审没有重跑测试或读取私密回执。

## 候选和未验边界

冻结公开源位于 `.local/offline-image-validation-20261201/graph-configuration-source-01/source/`；[source.sha256](source.sha256) 共82份代码、模板、直接测试及图调用依赖。清单 SHA-256 为 `a3d657c026d966cf623fd6896a8e69499add367448cdde0cbd8f1e68ec1995ab`。它是未发布源码交接，不是新提交或安装介质，旧 K2 的70份候选未改写。

结束独立绑定核对确认82条均为唯一路径，冻结目录恰82份，无缺失或额外文件；冻结副本及活动工作树逐一匹配清单摘要，实际 HEAD 与上述基线一致。前述限定源码独审绑定此同一候选。

本地替身通过不代表真实 Neo4j 登录、schema 或同租户关系通过；即使真实 `RETURN 1` 通过，也只证明相应连通，不能证明调查可用数据。唯一指南、新包、现场连接与已知关系检查仍由规划会话负责。Kafka 仍保留原 preflight 停点，本批未读取待审的新诊断或重新执行；没有告警、Case 或模型调用。
