# 离线新装 PostgreSQL 账号密码默认值

范围及负责人选择见 [U5](../../../../openspec/changes/complete-socai2-investigation-chain/site-configuration-20261129.md#u5-新装-postgresql-默认使用密码且关闭-tls2026-11-30)。本轮只修改源码、两种新装模板和手册；已交付 U4 介质及现场服务保持。

## 实现与直接验证

- 新装生成器不再创建 TLS 目录或执行 OpenSSL。Compose 通过原 PostgreSQL 镜像入口、已有账号密码启动，显式设置 `ssl=off`，没有证书挂载。
- HTTP 读写 URL、dispatcher profile、Fusion 和 UEBA（含迁移）明确选择无 TLS。HTTP/dispatcher 的明文数据库选择使用现有配置项，不修改应用通用规则。
- 旧站点导入/更新仍只从保存配置派生，不套用新装默认值；已有 TLS、证书、密码和未改文件保留。已有 PG 继续使用原介质 Compose。外部库明确的 TLS 选择保留，内置新装服务端与客户端选择冲突时在生成前停止。

三个定向测试通过：

1. 两种公开模板各生成受控临时站点，核文件、主配置和无变化读回；生成时禁止外部命令调用。按现有调用路径处理连接参数后，使用真实 SQLAlchemy/asyncpg 参数解析，在打开网络连接前拦截，确认 HTTP 读写、dispatcher、Fusion、UEBA 运行及迁移均为无 TLS。默认 Compose 命令和挂载同步核对。
2. 旧 TLS 夹具导入及零变更更新保留全部原有文件、证书、密码、SSL 选择和 CA 路径。夹具证书是保留行为用的文件替身，不是 TLS 握手验收。
3. 外部 PG 显式 TLS 配置生成和读回保持；相同强制 TLS 设置用于默认内置 PG 时在写入前拒绝。

受影响的既有导入四项、更新六项通过，复用原测试并保留旧 TLS 夹具。未开展全仓回归。Ruff、差异空白检查和 OpenSpec strict 通过。

执行入口：

```sh
.local/conda-envs/socai2/bin/python -m unittest discover -s deploy/offline/standalone/tests -p test_site_postgres.py -v
.local/conda-envs/socai2/bin/python -m unittest discover -s deploy/offline/standalone/tests -p test_site_config.py -v
.local/conda-envs/socai2/bin/python -m unittest discover -s deploy/offline/standalone/tests -p test_site_update.py -v
```

## 验收边界

本轮没有启动数据库或业务服务，没有访问 1.42/21、创建数据库、投递告警、调用模型或运行 Case。上述驱动检查不建立 TCP/数据库连接；真实新装登录与现场加载仍由部署规划按后续授权验收。原有 U1–U3 真实连接记录仅适用于原版本和现场，不冒充本次无 TLS 新装的连接结果。

部署规划会话完成未参与本步代码实现的限定源码复核：沿 HTTP 读写归一化、dispatcher 的 secret DSN/connect_args、Fusion 原生 DSN 适配、UEBA 运行与 Alembic 的独立 DSN/环境参数核对，两种新装默认、外部显式 TLS 及旧站点零变更保留范围内未见阻断。独审未重跑测试或访问现场，沿用上面的三个新增及十个原检查结果；没有将驱动参数解析视为实际联网。

U5 本地代码、文档及限定独审已交规划核包。源码未提交或重新打包，未改写 U4 目录及其校验清单。
