# BDW 边界设备监测

[平台首批任务](../docs/integration/backend-handoff-20261230/boundary.md) · [拟议接口](../docs/integration/backend-handoff-20261230/boundary-p0.proposed.openapi.json) · [采集表和映射](docs/socai-handoff.md)

本目录说明探针与采集端已有能力。平台仍需开发 5 项只读查询和 1 项后台告警接入任务。独立管理端的接口不能直接当作 SpiritHub 已开放路径。

本目录包含 Linux x86_64 客户端和 Scala HTTP 服务端。可以单独取出 `BDW/` 使用。客户端主动联系服务端，获取规则和调查任务，回传清单、告警与调查材料。服务端负责登记、规则组装、告警关联和自动调查。SOCAI 负责把这些能力接入现有管理、告警和调查页面。

| 你要做什么 | 从哪里开始 |
| --- | --- |
| 在 1.42 用已有依赖重新编译、打包，或迁到另一台构建机 | [编译与制品](docs/build.md) · [构建配置](build/42.conf) · [构建脚本](build.sh) |
| 安装服务端或新增探针，核对注册、心跳、告警、调查和到期清理 | [现场安装手册](docs/install.md) · [Compose](server/deploy/compose.yaml) · [环境配置模板](server/deploy/.env.example) |
| 查客户端做了什么、采集方式怎么选、定时器和进程怎样配合 | [Agent 功能清单](docs/agent-functions.md) · [C++ 源码](agent/) |
| 查 HTTP、告警模板对应逻辑、事件归并、Redis、任务及入库 | [Server 功能清单](docs/server-functions.md) · [Scala 源码](server/src/main/scala/com/bdw/) |
| 给 SOCAI 做边界管理、下发普通调查、展示告警和下载客户端 | [SOCAI 后端与页面交接](docs/socai-handoff.md) · [建表模板](server/db/001_bdw.sql.in) · [授权绑定](server/db/agent-registration-binding.sql) |
| 按功能做接口分析和数据库测试 | [请求、回执与页面预期](docs/examples/README.md) · [六组临时表读写示例](docs/examples/boundary.sql) |

## 先编译

将完整目录放到 **1.42 构建账号的普通可写目录**。以下命令从仓库根目录执行。无需旧项目源码、补丁、IDE 或运行中的数据库。

```bash
cd BDW
bash build.sh 42 all
```

可把 `all` 换成 `agent` 或 `server`。第一项输出到 `out/agent/out/bin/`，第二项输出到 `out/bdw.jar`。构建脚本会读取构建机上的工具链、C++ 依赖和 Maven 缓存。**编译无需站点文件，打包需要本站初始化 SQL 和环境变量规则。** 材料来源和命令见[打包说明](docs/build.md#pack)。

## 运行时分工

```text
边界设备                                          BDW 服务端                   SOCAI
bdw_maintenance ── 本地管理
  ├─ bdw_sch    ─ 登记、心跳、拉配置、领取和回传 ─→ HTTP ─→ PostgreSQL bdw ←─ 管理与查询
  └─ bdw_client ─ 资料、网络、命令、文件告警 ─────→ HTTP ─→ Redis              告警接入、事件联查
```

- 新站使用已有 PostgreSQL 和 Redis。先按手册一次性建表，填 `.env`，用 `docker compose up -d` 启动一个应用容器。增加客户端只需在目标机运行 `bash bdw.run`，按向导输入地址和授权等信息。
- 客户端版本为 `ebpf1.0.2-rc.10`。一个安装包按本机能力选择采集方式。网络监测与进程关联默认关闭。旧终端只读禁用，监测包不开放在线升级。历史任务编号、预留接口和当前可用功能在两份功能清单中分开标识。
- `agent_guid` 标识一次探针安装，不能作为 SOCAI 的 `assets.id`。平台要做的管理接口、告警接入和下载页见交接文档，尚未包含在这次源码交付中。
- 不提交编译依赖、二进制包、站点数据、运行配置和凭据。已有站点保留原库、Redis、身份和配置，不要重放新站 SQL。
