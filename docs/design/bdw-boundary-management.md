# BDW 系统架构、数据交互与 SOCAI 接入分工

2026-12-26 · 1.42 服务端副本隔离验证，尚未切站　[客户端函数和服务端验收](bdw-service-verification.md) · [PostgreSQL 适配](bdw-postgresql.md)　[本期需求与功能脑图](bdw-boundary-requirements.md) · [数据库与配置](bdw-database.md) · [逐项字段和接口](bdw-boundary-fields.md)

**目标部署不保留 BDW Java 业务后端。** 所有需要延续的业务功能统一并入 SOCAI 现有后端，包括首装包分发、升级管理、边界设备与状态、运行资料、探针配置、规则管理、模块调查、实时调查和告警接入。新站不部署 `bdw_backend.jar`，也不通过代理调用旧站 Java 接口。

**目标架构**　保留 BDW 探针、Scala 服务端 `bdw-svc`、Redis 和规则文件。探针只走 HTTP，SOCAI 后端通过受控内部连接访问 BDW 专属 PostgreSQL schema（以站点配置为准），[实时调查](#live-socai)的会话由 SOCAI 后端管理。下文第 1 节记录旧站实现，第 2 节起说明迁移目标。1.12 原服务保留。1.42 仅使用独立副本和临时库测试。

![BDW 现有架构及接入 SOCAI 后的业务分工](bdw-architecture.svg)

[查看架构图](bdw-architecture.svg) · [组件职责](#parts-now) · [数据如何流转](#flows) · [实时调查](#terminal) · [Java 定时任务与停用影响](#java-jobs) · [接入分工](#parts) · [数据取舍](#tables) · [迁移备查](#steps)

<a id="parts-now"></a>

## 1　现有系统如何工作

### 1.1　各部分职责

| 位置 | 组件 | 做哪些事 | 和谁交互 |
| --- | --- | --- | --- |
| 边界设备 | `bdw_daemon` 守护进程 | 监测采集、调度进程是否运行及资源使用情况，在原机制下维持进程运行 | 设备本地进程及配置，不访问 BDW 数据库 |
| 边界设备 | `bdw_client` 采集进程 | 上报主机和网卡资料。监测主动外联、文件变化、命令行为及文件指标。将检出的告警排队上报 | 读取本地配置和规则，与 `bdw-svc` 通信 |
| 边界设备 | `bdw_sch` 调度进程 | 注册、发心跳、拉规则、定期采集四类清单、网卡收发量和目录文件信息。轮询取证任务并回传结果 | 使用探针 HTTP 接口，和采集进程共用本地配置。各项定时频率独立 |
| 边界设备 | `bdw_shell` | 由调度进程按需启动，承担交互式终端通信 | 主动向 Java 后端建立 TCP 连接。普通模块取证不依赖此进程 |
| 站点服务 | `bdw_server` 服务容器中的 `bdw-server.jar` | 对应 Scala 工程 `bdw-svc`。校验注册、接收上报、选取规则、派发任务、比对基线、执行取证判定、保存告警和内部事件 | `HttpServer` 提供 HTTP/HTTPS。服务端读写 MySQL、Redis，按需加载规则文件 |
| 站点管理 | `app` 容器中的 `bdw_backend.jar` | Java 业务后端。维护设置、三类名单和取证模块，创建任务，查询资料，生成告警标题和说明，查询内部事件，刷新在线状态。另有登录、用户、授权、安装包、终端与 Syslog 外发功能 | 提供 `/api` 下的管理接口，读写同一 `bdw_prod`。不负责探针注册通信 |
| 浏览器入口 | `bdw-web` 与 Nginx | 提供旧管理页面、静态文件和业务 API 代理 | 浏览器请求交给 Java 后端。页面能打开只证明 Web 入口可访问 |
| 存储 | MySQL `bdw_prod` | 25 张表，211 列。注册和设置、名单、模块、取证任务、告警和内部事件由相应组件共享 | [数据表的用途和读写关系](bdw-database.md) |
| 运行状态 | Redis | 注册锁、目录基线、事件关联、部分告警触发取证的时间控制 | 已确认 `bdw-svc` 使用。未把 Redis 当作告警和任务的历史库 |
| 文件 | 客户端配置、服务端配置、`app/command.json`、附件 | 分别负责站点连接、采集配置、变量规则及安装授权材料 | 仅复制 SQL 或 JAR 无法覆盖所有文件。见[非数据库材料](bdw-database.md#files) |

### 1.2　探针与服务端的 14 个 HTTP 接口

探针发起请求。`GET` 拉取时服务端在响应中返回规则或任务。客户端不会向管理页面请求数据。旧源码中的部分处理类位于 `grpc/daily`，下表依据实际 HTTP 路由整理。副本中这些业务逻辑已迁入 `application`，见[逐接口输入、输出与回读](bdw-service-verification.md)。

| 接口 | 请求方及用途 | 服务端处理与结果 |
| --- | --- | --- |
| `POST /AgentOnBoard` | 调度进程注册或重连 | 读取授权，校验有效期和容量。按 `agent_guid` 插入或更新注册信息。新注册占用授权额度 |
| `POST /AgentInfoReport` | 采集进程发送主机、系统和网卡信息 | 更新已注册的 `0508_device`，这一路可补充初次注册裁短的信息 |
| `POST /AgentStatus` | 调度进程上报探针各进程状态 | 写 `agent_heartbeat` 并更新最后联系时间。边界设备列表的在线标志还依赖 Java 刷新逻辑 |
| `GET /AgentRulesDownload` | 调度进程携带探针标识和边界设备类型拉取规则 | 读取 `0508_device` 配置、网络黑白名单、文件黑名单和命令规则。按范围返回，客户端更新本地配置 |
| `POST /ScheduleProcessList` | 采集进程清单 | `ProcessLS` 写入定时取证记录 |
| `POST /ScheduleServiceList` | 采集服务清单 | `ServiceLS` 写入定时取证记录 |
| `POST /ScheduleNetworkList` | 采集网络连接 | `NetLS` 写入定时取证记录。普通连接不直接形成告警 |
| `POST /ScheduleTaskList` | 采集计划任务和配置目录资料 | `ScheduleTaskLS` 写入定时取证记录 |
| `POST /ScheduleNetworkTraffic` | 采集网卡收发统计 | 单独写入 `0514_device_traffic`，与网络连接清单分开 |
| `POST /ScheduleFolderInfo` | 上报目录、文件路径、名称和 MD5 | Redis 建基线或比对，符合条件的差异写 `alert` 并关联取证 |
| `POST /AlertReport` | 采集进程上报实时网络、文件监控、文件指标和命令告警 | 服务端按检测来源处理，写入 `alert`，维护 `incident`，部分情况追加取证 |
| `GET /InvEnumerate` | 调度进程按探针领取待处理任务 | 将任务类型与模块名称匹配，返回任务并标记 `processing` |
| `POST /InvResReport` | 调度进程按任务 UUID 回传结果 | 保存原始结果、完成时间和状态。部分模块额外生成告警 |
| `GET /AgentDownload` | 旧安装包下载通道 | 旧接口仅下载文件，新增[探针升级确认](bdw-client-upgrade.md)已联调独立领取和实包暂存，安装确认待接入 |

<a id="flows"></a>

### 1.3　从一次操作看前后如何交互

| 业务动作 | 现有交互顺序 | 最后从哪里看到结果 |
| --- | --- | --- |
| 接入与状态 | 安装脚本生成探针标识 → 调度进程注册 → 采集进程补报信息 → 调度进程发心跳 → Java 按最后联系时间刷新在线状态 | `GET /device`、`GET /device/{id}` 查询注册与状态。心跳明细保存在独立表 |
| 保存配置 | 业务后端接收 `POST /device/{id}/probeSetting` 或 `POST /device/{id}/scheduledTask` → 写 `0508_device` → 探针下次拉取 → 在本地应用支持的设置 | 读取注册表能核对保存值。下载和运行中的定时器是否变化需另核 |
| 维护名单 | 业务后端用 `/ioc/whitelist/network`、`/ioc/blacklist/network`、`/ioc/blacklist/file` 维护规则 → 服务端选取适用名单 → 客户端本地匹配 | 按探针查适用规则。命中或白名单外的连接由探针报告，查看源告警 |
| 查运行信息 | 调度进程定时发送四类清单 → 服务端把 `raw_info` 写入 `0531_inv_task_all.raw_res`，来源为 `schedule` | `POST /investigation/list`、`GET /investigation/{uuid}`。按探针、类别、时间查看原始材料。目前主要是文本 |
| 目录变化 | 探针按目录生成清单 → 服务端按探针和目录与 Redis 基线比较 → 将实际变化写入 `alert.detail` | 查看新增、删除、修改路径及新旧 MD5。无变化不一定留下成功时间记录 |
| 取证 | 业务后端选预定义模块 → 创建任务 → 探针轮询领取并回传 → 服务端保存原始结果并按模块检查 | 取得任务 UUID 后查进度、结果与关联告警。详细过程见下文 |
| 产生告警 | 探针直接上报告警，或服务端从目录比对、取证结果产生告警 → 写 MySQL → Java 关联模板和探针 | 旧 `POST /alert/list`、`GET /alert/{id}`、`POST /event/list`。SOCAI 接入后只消费新告警 |

### 1.4　环境变量取证如何变成告警

1. 用户选中一条探针注册记录。业务后端通过 `GET /dict/investigationModule` 提供可选模块，`POST /device/{id}/addModuleInvestigation` 接收模块 ID 并创建任务。任务从 `created` 开始。
2. `bdw-svc` 收到该探针的 `GET /InvEnumerate` 后，按 `0531_inv_task_all.category = 0511_investigation_module.name` 左连接模块定义。返回任务时写 `processing`，不代表取证已完成。
3. `bdw_sch` 处理 `CheckBashrc`，读取启动配置，经 `POST /InvResReport` 回传结果。客户端不读取服务端的告警规则文件。
4. `bdw-svc` 的 `BashrcCheck.checkEnv` 按 `app/command.json` 中的变量名和值匹配条件判断，生成原因和建议。任务结果写入 `raw_res`，状态改为 `finished`。命中时写 `alert_res`、`alert_ids` 和 `alert`，并以 `alert.inv_id` 关联任务。
5. 业务后端按任务 UUID 查询原始结果与告警。现站缺少判定文件，取证完成和变量检查正常必须分开判断。该规则文件已经独立留存，未改变现场。

**另一个方向是告警触发取证。** 普通告警分支会按探针检查触发间隔，目录差异也可直接创建网络、进程、服务、计划任务四类取证。与手动任务共用任务表和领取接口。BDW 取证不自动创建 SOCAI Case。

<a id="terminal"></a>

### 1.5　旧站的实时调查与模块调查

旧页面有「模块调查」和「交互式终端」。两者共用调查任务表，也都由客户端的 `bdw_sch` 定期向 `bdw-svc` 领任务。服务端在轮询响应中返回任务，随后两条路径分开。

| 环节 | 模块调查，如进程和环境变量 | 实时调查，即交互式终端 |
| --- | --- | --- |
| 发起 | 业务后端选已有模块，创建取证任务 | Java 先查有无可复用的连接。新建连接时先准备 TCP 监听，再把终端任务记入 `0531_inv_task_all`，等待探针接入 |
| 领取 | `bdw_sch` 取回模块任务，按类型执行 | `bdw_sch` 识别 `RemoteClient`，按需启动独立程序 `bdw_shell` |
| 交互 | 客户端把结果回传给 `bdw-svc`，服务端保存原始材料并按模块判定 | `bdw_shell` 主动连接 Java。页面通过 Java 与探针实时交互。连接和页面会话的对应关系保存在 Java 进程内 |
| 结束 | `bdw-svc` 回写任务结果、完成时间及关联告警 | 最后一个会话关闭或空闲清理时，Java 关闭连接并回写任务状态、完成时间。等候连接超时也可能写为已结束 |
| 迁移归属 | SOCAI 接手创建和查询，领取、执行、回传由原组件负责 | SOCAI 后端接管会话全过程。旧站活动会话不跨站点迁移 |

**状态的含义**　终端任务到 `processing` 仅表示服务端已处理领取请求，不能据此显示「已连接」。`finished` 也可能来自连接超时。终端交互内容不走普通模块的 `raw_res` 回传流程。切换前要区分正在使用的会话与未结束的历史任务，不能指望重启后由空闲清理任务自动修正旧记录。

**实现依据**　1.42 的 `arm-test/bdw-arm/` 下，`schedule/src/bdw_sch.cc` 调用 `scheduleFetchInvTask`，`schedule/src/schedule_task_http.h` 中的 `doInv` 将终端分给 `doRemoteClient`。`shell/CMakeLists.txt` 将 `shell/src/bdw_shell.cc` 单独编为 `bdw_shell`，其中 `get_shell` 发起 TCP 连接。1.12 的 Java 包中，`TerminalController` 和 `TerminalServiceImpl` 负责会话，Scala 包中的 `InvEnumerateService`、`DaHandler`、`DaMySQLHandler` 负责领任务。尚未在实际边界设备上发起交互。

<a id="java-jobs"></a>

### 1.6　Java 后端有哪些定时任务，停用后会怎样

核对 1.12 的 `app` 容器启动包 `bdw_backend.jar`，检查了包内 212 个应用类。入口 `BwdApplication` 启用 Spring 定时调度与异步执行。找到以下 **3 个业务定时方法**，均标注 `@Async` 和 `@Scheduled(fixedDelay = 60000)`。60 秒是调度间隔，在线判定时限和终端空闲时限各自配置。未见另行注册的业务调度器或后台轮询线程。

| 定时方法 | 旧站实际处理 | SOCAI 后端如何承接 |
| --- | --- | --- |
| `DeviceServiceImpl.refreshAllDeviceStatus` | 依据 `last_online_timestamp` 和 `bdw.device-online` 刷新 `0508_device.status`。旧列表按库中状态筛选，返回记录和详情还会重新判断 | 按[最后联系满 3 小时离线](bdw-boundary-fields.md#contact-window)统一计算列表、筛选、统计和详情状态。如还有系统直接读状态列，由 SOCAI 同步刷新该列 |
| `LogPushServiceImpl.autoPushAlertToSyslogServer` | 读 `t_log_push`、`t_log_push_level`，筛选符合条件的告警，关联模板和外发记录，发送后记 `t_alert_push_record` | SOCAI 直接接入新告警。旧外发设置仅封存。如果站点确有其他接收方，需要延续的外发也归 SOCAI |
| `TerminalServiceImpl.clearIdleConnectionOnSchedule` | 检查各终端连接的最后活动时间，清理空闲连接、会话映射，结束对应终端任务 | SOCAI 后端负责实时调查的空闲超时、会话清理和任务结束。普通模块取证单独处理 |

**另外几个容易混淆的地方**

- `UserServiceImpl.init` 在应用启动时按需初始化旧站角色、管理员及其关联。SOCAI 沿用平台身份即可。
- 旧接口 `scheduledTask` 负责保存周期和目录配置。实际的周期采集、取规则、领任务由 `bdw_sch` 驱动。没有发现 Java 定时执行探针采集、目录比对、普通取证超时清理或历史告警清理的任务。
- 停用 Java 还会停掉旧页面的管理 API，包括授权导入、安装包维护与升级任务创建、名单和配置维护、手动调查、告警模板展示及旧事件查询。注册时的授权校验在 `bdw-svc`。两个容器共用安装包目录，撤下旧应用时需保留仍被引用的文件。
- 现场 Compose 中，`app` 和 `bdw_server` 分别依赖数据库与 Redis，未声明后者依赖前者。以上结论来自部署结构和代码，未停用 Java 验证，也未核实外部接收方是否在用。

<a id="parts"></a>

## 2　四部分分别怎么迁

| 部分 | 现在做什么 | 接入时做什么 | 继续沿用 |
| --- | --- | --- | --- |
| SOCAI 前端 | 使用边界设备和规则管理两个入口 | 设备列表及空状态提供客户端下载，详情提供调查、关联告警和按需升级。分别显示任务进度与会话状态 | 原导航、筛选表格、告警详情、事件、Case |
| SOCAI 业务后端 | 承接旧 Java 后端中所有需要延续的功能 | 在现有项目内增加边界管理模块，负责首装包分发、查询、状态、配置、名单、模块调查、实时调查、升级管理和新告警接入 | 平台身份、资产关联和现有告警链。不改变调查核心和冻结告警字段 |
| BDW 服务端 | 复用 Scala 与 HTTP 数据合同 | 使用独立副本，配置 PostgreSQL 专用模式、Redis、环境变量规则文件和 HTTP 端口。核对规则下载、结果保存和服务重启后的基线 | 现有注册、检测、任务领取、回传和告警生成。不把这部分移植到 SOCAI |
| BDW 客户端 | 现有版本先保留。只核对适用设备和配置 | 原端点不变则沿用。端点变化时按同设备更新配置，新设备使用统一首装包 | 原守护、采集、定时任务、上报协议。无已证实缺口前不合并或重编译 |

### 2.1　SOCAI 前端复用现有告警流程

功能按[页面脑图和需求表](bdw-boundary-requirements.md)组织。设备列表及首次进入时的空状态打开同一个[客户端下载子页](bdw-boundary-requirements.md#download)，设备详情另有已注册探针的升级入口。边界设备详情提供运行信息、配置、目录检查、模块调查、实时调查和关联告警。规则管理入口统一维护三类名单。新告警沿用已有告警详情、事件和 Case。

一条注册记录关联的是探针安装标识。边界设备与原有资产各自管理，不根据 IP、主机名推断它们的唯一对应关系。

### 2.2　SOCAI 业务后端接手什么

新版[服务端首装](../../deploy/bdw/install/server/README.md)只有探针 HTTP 对外，PostgreSQL 和 Redis 处于内部网络。发布下载页面可独立进行。查设备和提交管理操作前还要配置受控的内部 PG 访问，核对该来源的数据隔离、模板、模块和策略。不要通过改造探针接口或在浏览器中连接 PG 来代替。SOCAI2 显示设置时直接读保存值，不能替探针调用会更新最后联系时间的规则下载接口。

原平台业务入口保持 `前端 → 业务后端`。新增功能由业务后端内部的 BDW 适配模块负责。每个接入配置绑定站点、租户和数据源，使用独立 BDW 连接。浏览器不直连数据库，不持有探针共享配置。BDW 的探针标识按来源区分，`Device.id`、`deviceId` 和名单的 `device_id` 都引用探针标识。

| 旧 Java 后端功能与核对入口 | 新模块最小职责 |
| --- | --- |
| `GET /device`、`GET /device/{id}`、`DeviceServiceImpl.refreshAllDeviceStatus` | 查询和筛选。按最后联系时间与站点心跳时限计算状态，缺少时间显示未知。原服务端主要更新最后联系时间，不能一直读取旧的在线标志 |
| `POST /device/{id}/probeSetting`、`…/scheduledTask` | 验证设备归属和字段，保留原单位、开关与可空语义。配置保存后读回。服务端下次响应规则查询时携带配置 |
| `/ioc/whitelist/network`、`/ioc/blacklist/network`、`/ioc/blacklist/file` | 名单查询、添加和移除。保留旧作用域及关联键。网络按类型使用 `category`。原站文件黑名单写入 `category`，原服务端筛选 `group`，副本兼容两者，仍须匹配指定类型。不能只改 `status` 就假设规则已停用 |
| `POST /device/{id}/addModuleInvestigation`、`/investigation/list`、`GET /investigation/{uuid}` | 选已批准模块，按原约定将模块标识解析为任务类别，生成独立任务 UUID。按探针标识、任务 UUID 读回状态和结果。旧服务在领取时用任务 `category` 关联模块 `name`，不能简单填模块 ID |
| `TerminalServiceImpl` 交互式终端 | [实时调查](#live-socai)纳入 SOCAI 后端，负责会话建立、状态与实时返回、主动结束、超时清理和任务收尾 |
| `AlertServiceImpl.generateAlertTitleAndDescription` | 按 [14 个模板的字段和编码规则](bdw-boundary-fields.md#alert-rendering)生成标题和描述，保留原文。按[告警当前归属](bdw-boundary-fields.md#bdw-event-link)读取事件成员。表中缺失的内容不补造。标题或等级无法可靠映射时列出接入异常 |
| `LogPushServiceImpl.autoPushAlertToSyslogServer` | 旧定时推送归 Java 后端。新方案默认直接读 BDW 新告警并走 SOCAI 已有告警入口，关闭同源重复转发。无需另建 Syslog 管理页 |
| 旧安装包和版本管理 | 按只读发布清单仅分发 `bdw-client-linux-x86_64.tar.gz`，下载、设备、升级页面均使用[中性展示版本](bdw-boundary-fields.md#versions)。升级用签名发行和升级任务库函数，不能让浏览器直连旧文件下载路由。见[首装下载](bdw-boundary-fields.md#downloads)与[探针升级](bdw-boundary-fields.md#upgrade) |
| `/license`、`/admin/investigationModule` | 初装时按站点准备授权及模块定义。先不迁旧管理页面，不在前端开放自由命令 |

<a id="live-socai"></a>

**实时调查由 SOCAI 后端负责**

从「边界管理 → 边界设备 → 详情 → 实时调查」进入交互式终端。SOCAI 后端按选中的站点和探针关联调查任务与会话，向前端提供连接状态、实时返回和结束原因。主动结束、连接失败、意外中断或空闲超时后，要释放会话并更新任务。沿用现有任务表，见[字段与状态](bdw-boundary-fields.md#live-investigation)。

验收时，目标站点没有部署旧 Java 应用，也无法调用旧站 API。应能独立完成一次模块调查和一次实时调查，核对结果与目标探针一致、会话能结束、空闲后能清理。仅有一条任务记录不能算实时调查通过。

<a id="alerts"></a>

**新告警怎么进入 SOCAI**

1. 边界告警和其他来源在 SOCAI 同一个告警中心展示。新站采用 PostgreSQL 中仅有结构和核准配置的 `bdw` 模式，只将 `bdw.alert` 的新增记录送入已有告警链。设备、心跳、定时快照和取证结果提供上下文。原 `incident_uuid` 只作上游关联，不能覆盖 SOCAI 的事件或 Case。
2. 复用 [RawAlert / source-v1](../integration/component-handoff-current.md#告警输入格式) 和 [Fusion 模型](../../services/fusion/app/models/alert.py)。`alert.uuid` 是字符串。原样保留作 `external_id`，以租户、稳定的来源实例和原标识得到稳定 `source_alert_id`，满足 UUID 合同。重复读取沿用原映射。`agent_guid` 关联探针注册记录，`inv_id` 关联任务。保留原始材料，分别核实发生时间、检测时间和原等级的含义。
3. 在接入侧记录接收进度、源标识与平台告警 ID。首批在空库上处理未确认记录，不能拿任意字符串 UUID 排序或单用设备时间推进。下游确认新增或重复且可以读回后才记为完成。状态不明先查已有结果。同一告警只走一条入口，不能同时投递原始告警和 OCSF 候选路径。
4. 正式站点沿用其有效的接入配置。未核实的消息通道、等级映射或平台设备关系要单独验明。BDW 原机上独立 Kafka 的状态不作为本方案依赖。调查引擎仅按任务读取必要证据，不接收完整设备配置或整包任务回执。

### 2.3　Scala 服务端只保留 HTTP 入口

1. 使用通过[探针协议和存储验收](bdw-service-verification.md)的 `bdw-svc` 副本，移除 gRPC 服务和 HTTPS 监听。ScalaPB 仍负责 HTTP JSON 消息转换。目标站点不部署旧前端 `bdw-web` 和 Java 业务后端 `app`。旧站的[三项定时工作](#java-jobs)按实际需要并入 SOCAI。
2. 在新站的 PostgreSQL 中建立独立的 `bdw` 模式，按[全量表结构转换说明](bdw-postgresql.md)核对各表和索引，单独配置 Redis。通过站点配置指定数据库、模式、Redis、规则文件路径和 HTTP 端口。核对容器内实际加载配置。保留数据卷，配置容器日志轮转，避免日志再次挤占数据库空间。
3. 保持客户端原有 14 条 HTTP 路由。管理类包括 `AgentOnBoard`、`AgentInfoReport`、`AgentStatus`、`AgentRulesDownload`、`AgentDownload`。业务类包括 `AlertReport`、`InvEnumerate`、`InvResReport` 以及目录、进程、服务、计划任务、网络连接、流量六类 `Schedule…` 上报。新[升级任务](bdw-client-upgrade.md)按独立 HTTP JSON 设计，未接线。
4. 延续现有服务的告警生成、内部关联、自动调查、目录比对和任务状态更新。服务端的 `CheckBashrc` 还依赖源码中的 `bdw-svc/app/command.json`。现站进程在 `/app` 下读取相对路径 `app/command.json`，该位置缺文件。已从 1.42 单独留存，并核对原件和校验文件。副本按 `BDW_ENV_RULES` 在启动时校验，镜像内默认交付路径为 `/app/app/command.json`。新站不复制旧 Redis 目录基线，需要在确认可信的设备状态上重建。首轮建基线和后续真实变化分开验收。重启后核对基线仍可用。
5. 核对授权有效期、额度和标识。源码中容量判断早于设备是否已存在的判断，满额设备重连有被拒的风险。先核对目标版本，必要时只修此处。新站不沿用旧站已用计数来推算可用授权，也不自行重置或扩大发放额度。

### 2.4　BDW 客户端何时需要动

[第一轮客户端副本](bdw-client-runtime.md)已在 Linux x86_64 编译，主机资料、流量、队列、周期任务、完整配置、规则快照和告警编号在隔离环境验收。探针仍主动请求，服务端保留 [14 个入口](bdw-service-plan.md#probe)。[下载、网络与文件的内部归并](bdw-rule-flow.md#association)在 Scala 服务内完成。原探针无需为这项关联修改协议。

| 场景 | 做法 |
| --- | --- |
| 仅 SOCAI 接入原站 | 原服务地址、协议和授权均可用时，保持客户端原样。先验证最近上报和设置领取 |
| 现有设备切到新服务 | 备份原配置，保留 `agent_guid`。确认使用 HTTP、新站端口及有效授权。原来启用 HTTPS 的设备需要先调整连接配置。更新实际使用的地址，按现有服务方式加载配置。重新核对同一设备的注册、上报与规则。原 IP 变更后不假设探针已自动跟随 |
| 新边界设备 | 厂商确认支持后使用同一个 Linux x86_64 完整包安装。生成独立探针标识，核对网卡、设备类型和采集范围。注册成功后再套用相应策略 |
| 协议或能力确实缺失 | 先检查配置、现成模块和回传路径。只有确认目标机型不兼容、采集端缺失指定能力等情况才另评估改代码或构建 |

**统一首装要求**　从[客户端下载页](bdw-boundary-requirements.md#download)取得整包，解压进入 `client/`。安装时无需选择构建目录、填写版本或指定采集方式。关闭网络监测且网卡为空时跳过网络能力检查，开启时由目标机按有效网卡和实际能力自动判定。

**安装与升级**　[客户端安装说明](../../deploy/bdw/install/client/README.md)使用新目录、独立 UUID、外部摘要与显式托管方式，默认关闭在线升级。已注册探针的升级需另行准备独立能力和签名包。不要用重装替代升级。

**旧部署文档和脚本对照**

- `arm-test/install.md` 与 `INSTALL_GUIDE.md` 说明了安装目录、离线包、服务地址、生成客户端配置、注册守护服务、核对设备上线等步骤。`bdw_daemon` 负责进程管理，已部署的客户端与调度程序继续使用原有协议。两套安装脚本均引用 `bdw_shell`，安装包里有此程序不能证明现场实时调查可用。
- `install-offline.sh` 和 `install-client.sh` 都会生成探针标识并替换配置占位符。前者所查版本固定关闭 SSL，后者可选择 SSL，并有本地或下载两种路径。安装器没有统一重写 `license_guid`。应核对实际交付包的模板和生效文件，不把开发目录里的固定配置直接当成正式模板。
- `client-config.json` 中的 `ssl_on` 决定选用 `server_addr` 或 `server_addr_ssl`，同时核对证书路径、`device_category`、`if_name`、`license_guid`、`agent_guid`。部署文档列出的旧 Web 端口、安装器下载端口、管理网页和探针通信端口用途不同。迁移时以实际映射为准，不能把网页入口或本机 SSH 转发地址填给设备。
- 同一设备换地址优先改配置。无必要地重复安装可能生成新标识，按探针指定的名单、授权消费、任务关联和目录基线都可能受影响。尚未在指定厂商设备上执行安装或切换。

<a id="tables"></a>

<a id="data-migration"></a>

## 3　MySQL 到 PostgreSQL 的结构与数据迁移清单

[数据库迁移清单](bdw-data-migration.md)逐项列出本站的 15 张表和初值。[旧库字典](bdw-database.md)用于查原 25 张表、211 列与 Redis 关系。

1.12 的独立 PostgreSQL 已用包内 `001_bdw.sql` 重建。只复制文件黑名单、命令规则、调查模块、告警模板，另登记本站授权和测试黑名单。旧探针设置不导入，首次上线重新注册。旧站身份、评论、外发等十张表不建。版本与附件两张表仅建空结构。

<a id="steps"></a>

## 4　原站切换顺序和通过条件

本节是原站迁移核对清单。平台页面按[接入任务](../../openspec/changes/integrate-bdw-boundary-management/tasks.md)独立推进，首装下载先于第一台设备注册。

| 步骤 | 交付内容 | 直接验证 |
| --- | --- | --- |
| 1. 固定来源与材料 | 已完成需求、部署包和数据库结构核对及选择性留存。后续明确目标站点、支持的厂商版本和一台试点设备 | 核对配置、镜像、授权及原探针标识。先确认数据库快照能够在新库使用 |
| 2. 独立准备服务 | 新库建表，按范围导入规则、模块和模板。配置有效授权和独立 Redis，选用[已验新版 Docker 首装制品](../../openspec/changes/adapt-bdw-service-postgresql/install31.md)，按需预览[周清理范围](../../deploy/bdw/retention/README.md) | 不依赖旧 Java 应用即可启动，确认规则能按范围读取，历史告警、心跳和事件为空 |
| 3. 只接一台设备 | 复用原包和原标识，改必要站点配置。验证注册、心跳、规则领取和定时上报 | 核对配置写入、客户端领取、库中结果。同一探针标识重连不产生第二条注册记录。服务状态正常且厂商设备原功能不受影响 |
| 4. 接 SOCAI 边界设备查询 | 接入边界设备列表、详情以及规则管理 | 同一探针能查到注册信息、状态、进程、服务与网络材料。对缺失和过期材料明确提示 |
| 5. 管理配置与调查 | 保存探针配置、名单和目录策略，分别验证模块调查和实时调查 | 核对规则范围、目录变化、取证结果与目标探针。按[实时调查验收](#live-socai)核对交互、结束与超时清理 |
| 6. 接一条新告警 | 走单一路径进入原告警流程，关联设备与原始依据 | 设备侧异常到 SOCAI 告警详情可读回。同一源记录重投只形成一个平台告警。设备心跳、普通快照不进入告警，事件与 Case 沿用既有机制 |
| 7. 分批切换 | 确认 SOCAI 已独立承接需要的功能，核对外部接收方和旧状态列的使用方，在旧会话结束后分批切换 | 在无旧 Java 依赖的目标站点核对状态、策略、两类调查与告警。失败时先停新来源派发，保留回执与新站记录，恢复该设备原端点和配置。旧站不删库 |

上述为接入顺序。服务端已在 1.42 独立副本完成 HTTP 与 PostgreSQL 隔离联调。1.12 独立部署和选定数据导入已完成，SOCAI 接入和切站另行验收。

## 5　接入前必须分清的几件事

| 已核对 | 对 SOCAI 的影响 |
| --- | --- |
| Java 后端刷新在线状态、构造告警标题、创建任务，还负责 Syslog 外发与交互式终端 | SOCAI 现有后端统一接手所需功能。实时调查除了任务记录，还要管理会话 |
| 同一批配置，业务端写库、服务端下发、客户端使用是三个动作 | 文件黑名单按类型的范围、网络白名单进程条件和周期更新仍需实机核对。[具体字段差异](bdw-boundary-fields.md#rules) |
| 旧站缺环境变量规则文件，新站已部署 `command.json` | 取证回传和实际规则命中分别验证 |
| 旧站和源代码均能定位 MySQL、Redis 与探针 HTTP 接口 | 本次未确认其他消息中间件是该路径的必需依赖。不能仅因宿主机上有相关容器就把它列入部署清单 |

<details>
<summary>原件对应与业务验收要点</summary>

已核对原件正文与分段编号。P059、P060、P076–077 说明要解决的盲区。防火墙拦截外来流量属于原产品的检测。BDW 要回答的是防火墙自身的进程在连接谁、启动项或关键文件是否异常。两类来源分开标识，统一进入 SOCAI 的告警工作台。

| 原件条款 | 必须带到 SOCAI 的能力 | 沿用的功能与直接验收 |
| --- | --- | --- |
| [2.3 · P077](../requirements/ai-soc2-requirements.md#p77) | 在厂商支持的指定设备和版本上部署轻量探针，不改变原产品核心功能。展示资产、状态和风险 | 复用安装包、注册、设备信息上报和心跳。用一台获准设备核对身份、类型、版本、最后联系时间和设备原业务是否正常 |
| [3.3.1 · P136、P143](../requirements/ai-soc2-requirements.md#p136) | 采集设备自身的进程、网络连接、服务、敏感配置 | 沿用定时上报与取证结果。边界设备详情可按时间查看。敏感配置需明确允许采集的项目，逐项核对实际返回，不能以有配置页面代替 |
| [3.3.2 · P174](../requirements/ai-soc2-requirements.md#p174)、[4.5 · P394–395](../requirements/ai-soc2-requirements.md#p394) | 检测主动外联和持久化异常，外联结合黑白名单 | 保留 IP、端口、进程条件、作用范围及已有检测。用受控外联核对名单命中与未命中。另以获准的启动配置或计划任务变化验证持久化告警，不能只查外联 |
| [4.5 · P396](../requirements/ai-soc2-requirements.md#p396) | 文件路径、文件名和哈希可配置、可检测 | 保留文件黑名单、实时后缀和周期目录检查。分别验证三类条件和限定设备，确认目标设备收到规则。现有文件指标使用 MD5，不扩称支持其他算法 |
| [4.5 · P397](../requirements/ai-soc2-requirements.md#p397) | 可调取进程列表、环境变量等证据 | 保留预定义调查模块、设备领任务、结果回传与查询。先做只读取证。进程列表沿用现有模块，启动文件的环境变量沿用 `CheckBashrc`。核对模块、服务端判定规则和实际返回 |
| [4.5 · P398](../requirements/ai-soc2-requirements.md#p398) | 指定关键目录建立基线，定期比对文件更改 | 探针生成目录信息，`bdw-svc` 用 Redis 建立和比较基线。按设备核准初始状态，至少完成一次后续比对，核对文件变化、原始依据和对应告警 |
| [P142–149](../requirements/ai-soc2-requirements.md#p142)、[P166–169](../requirements/ai-soc2-requirements.md#p166)、[P392](../requirements/ai-soc2-requirements.md#p392) | 接入状态、规范化、告警展示、筛选和原始依据可追溯 | 将 BDW 登记为一个来源。源级配置、启停、测试和异常提示沿用平台数据源管理，缺项在接入处补。设备告警能按原始标识反查，告警、事件与 Case 继续由 SOCAI 办理 |

**范围依据**　[P397](../requirements/ai-soc2-requirements.md#p397) 列举的环境变量和进程列表沿用模块调查。本次另明确将[实时调查](#live-socai)一并迁入 SOCAI 后端。首期不重建旧首页大屏、独立告警和事件工作台、评论与误报流程、独立调查中心、用户角色体系、任意命令编辑、在线升级控制台。授权记录与安装材料按部署需要保留。设备类型统计、长期流量排行、外发 Syslog 管理和旧系统的模块编辑界面不列为首期必做项。[P139](../requirements/ai-soc2-requirements.md#p139) 要求平台能接收 Syslog，不能由此推出必须复制 BDW 的外发配置页面。

</details>

### 核对依据与限制

- 产品边界以 [AI SOC2.docx](../requirements/AI%20SOC2.docx) 为准。旧[需求矩阵](../requirements/socai2-requirements-matrix-20261022.md#req-p143)把探针和原始检测列为上游能力。这里说明如何接入 BDW，原有验收状态不因此改变。
- 原站核对了前端发布包的菜单与表单、OpenAPI、`bdw_backend.jar` 的控制器与调度方法、`bdw-server.jar` 的路由与处理方法、`bdw_prod` 的表结构。旧页面代码与接口能证明职责划分，未逐项点击登录后的业务页面，也未执行取证、规则变更或真实检测。
- 参考工程为 `bdw-svc/src/main/scala/com/bdw/` 下的 `http/HttpServer.scala`、`grpc/daily/DaHandler.scala`、`DaMySQLHandler.scala`，以及 `arm-test/bdw-arm/` 下的 `sys/confid.h`、`schedule/src/schedule_task_http.h`、`alert_report/src/alert_report.cc`。源码与部署包分别核对，不能推定分支和现场镜像完全一致。
- 需补实机证据的重点是敏感配置与环境变量的取证范围、持久化命中、目录从建基线到变更告警的完整过程、客户端在指定厂商版本上的兼容性，以及脱离旧 Java 应用后的联网运行。不要将配置存在、API 可用或设备在线计为检测验收。
