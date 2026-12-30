# 边界管理 · 边界设备功能与字段对照

2026-12-27 · 字段备查　[副本接口和调查分类验收](bdw-service-verification.md) · [本期需求](bdw-boundary-requirements.md) · [架构与交互](bdw-boundary-management.md) · [数据库与配置](bdw-database.md)

前八项保留旧 Java 与 MySQL 字段用于追溯。目标读取新版 PostgreSQL 专属 schema，旧接口不再调用。第 9、10 项分别说明已安装探针升级和首次下载。[SOCAI2 拟议管理接口](#platform)汇总页面操作和输入输出。

| 对象 | 用哪个标识 | 用途 |
| --- | --- | --- |
| 边界设备 | 指被监测的防火墙、IPS 等。BDW 当前上报和设备表中未见独立、跨重装稳定的硬件标识 | 页面称「边界设备」，名称、类型、网卡和系统信息描述被监测对象。首期沿用注册记录展示，不另建设备台账 |
| 探针客户端 | `0508_device.agent_guid` 是客户端安装标识。旧 Java 把它映射为字符串 `Device.id` | 在同一租户、站点和 BDW 来源内，按探针查状态、设置、名单、取证和告警。界面称「探针标识」 |
| SOCAI 原有资产 | [`assets.tenant_id` 与 `assets.id`](../../services/api/app/models/asset.py#L15)，资产 ID 是 UUID | 继续由原资产模块管理。有明确关联时才引用。无关联也可查看边界设备，不按名称、IP 或 MAC 自动合并，不创建或回填资产 |

**一条注册记录对应一个探针标识。** 旧安装脚本曾组合主机名和 UUID。新版[安装器](../../deploy/bdw/install/client/native/installer.cpp)默认生成独立 UUID，可指定未占用的安装标识，写入 `maintenance.json` 和 `work/client-config.json`。同一台边界设备重装后可能出现新的探针记录，不能把探针数当成去重后的设备数。原接口中的 `/device/{id}`、`deviceId`、`deviceIds[]` 都沿用探针标识。旧探针的指定名单、任务和目录基线不会仅因同名就归到新探针。

**建议先复用现有客户端、服务端和表结构。** 客户端已有启动配置取证和目录采集，服务端已有变量规则检查与 Redis 基线比对。首期展示可查的证据和变化，未找到稳定来源的辅助字段先不加。

| 入口 | 复用范围 | 需要区分的地方 |
| --- | --- | --- |
| [1　边界设备列表](#list) | 名称、探针标识、类型、网卡地址、状态、最后联系、探针版本 | 网卡地址没有管理口标记 |
| [2　边界设备详情](#device) | 系统信息、网卡、部署时间、探针心跳 | 系统原文按内容解析，心跳明细只查到表 |
| [3　运行信息](#runtime) | 进程、服务、网络连接、计划任务、敏感配置 | 结果主要是文本，按返回内容展示 |
| [4　探针设置](#settings) | 监控网卡、两个开关、定时设置 | 写入、下发与生效分别判断 |
| [5　名单与检测](#rules) | 主动外联和文件检测使用现有三类名单 | 文件按类型下发、白名单进程条件已隔离验证，待站点核对 |
| [6　目录与持久化监控](#directory) | 路径、周期、目录差异、启动配置异常 | 首次建基线有实现，未见最近成功比对时间的查询字段 |
| [7.1　模块调查](#evidence) | 预定义模块、任务状态、结果、环境变量配置 | 启动文件里的变量与进程运行时环境分开 |
| [7.2　实时调查](#live-investigation) | 当前边界设备、会话状态、实时返回、结束原因 | SOCAI 管理会话，任务进度与连接状态分开 |
| [8　关联告警](#alerts) | 来源、时间、等级、对象和依据 | 只接新告警，处置沿用 SOCAI |
| [9　探针升级](#upgrade) | 已注册探针、对应签名发行和确认回执 | 基础首装默认关闭升级 |
| [10　客户端下载](#downloads) | 站点可见的通用客户端、大小和校验摘要 | 无需已有注册记录，不创建任务 |

**读表说明**　旧业务接口来自 BDW Java 应用 OpenAPI，路径省略站点前缀 `/api`。分页结果读 `payload.data[]`，详情读 `payload`。这些接口只供核对已有字段，目标部署由 SOCAI 现有后端承接所需业务和定时处理。探针接口继续由 `bdw-svc` 提供。文中「已有」指已有对应结构或代码，实机效果另行核对。

<a id="list"></a>

## 1　边界设备列表

依据 [P077](../requirements/ai-soc2-requirements.md#p77)。`GET /device` 返回 `Device` 分页。使用 `page`、`size`、`search`、`category`、`status`，按名称或探针标识搜索，按类型和在线状态筛选。类型和状态沿用 `GET /dict/deviceCategory`、`GET /dict/deviceStatus`。

| 页面字段 | MySQL 列 | Java 返回字段 | 取值与复用判断 |
| --- | --- | --- | --- |
| 探针标识 | `0508_device.agent_guid` | `Device.id` | 已有主键，作为 `/device/{id}` 的路径参数。保留原串 |
| 边界设备名称 | `0508_device.name` | `Device.name` | 已有，来自主机名。名称不作关联键 |
| 边界设备类型 | `0508_device.category` | `Device.category` | 已有，探针读取 `device_category` 并上报 `agent_category`。按现有字典展示 |
| 网卡地址 | `0508_device.mac_address` | `Device.macAddress` | 仅含有效配置网卡配对时取 `ip_addr`。其余地址依据 `adapter_info` 的明确条目展示，多网卡保留对应关系 |
| 在线状态 | `0508_device.status` | `Device.status` | 旧 Java 刷新该列。SOCAI 按[三小时联系窗口](#contact-window)计算，缺时间为未知 |
| 最后联系时间 | `0508_device.last_online_timestamp` | `Device.lastOnlineTimestamp` | 已有，服务端在注册、信息上报、心跳、取规则等路径更新。不能当作最近一次心跳 |
| 探针版本 | `0508_device.agent_version` | `Device.agentVersion` | 后端按 `agent_version` 精确映射为 [`display_version`](#versions)，列表和详情一致。只表示探针版本 |

<a id="contact-window"></a>

### 从哪次请求算在线

SOCAI 后端在列表、筛选、分页前计数、统计和详情使用同一个服务端时间和站点配置。以 `0508_device.last_online_timestamp` 的 Unix 毫秒计，**间隔小于 3 小时为在线，满 3 小时为离线**。空、非正值或未来时间显示未知，未注册单独判断。旧 `status` 列可能滞后。最近心跳另外查 `agent_heartbeat`，探针时钟可能有偏差。可用[只读验收 SQL](../../deploy/bdw/install/acceptance.sql)核对。

| BDW HTTP 路径 | 更新最后联系时间的条件 |
| --- | --- |
| POST `/AgentOnBoard` | 注册或重连通过授权校验并成功写设备。拒绝注册不计 |
| POST `/AgentInfoReport` | 已注册的探针资料成功更新一行。资料上报按条件触发，无单独两小时任务 |
| POST `/AgentStatus` | 心跳与设备更新同事务成功。任一写入失败均回滚 |
| GET `/AgentRulesDownload` | 服务端正常处理取规则并刷新联系时间。客户端下载后是否应用成功需另查 |
| POST `/AlertReport` | 支持的来源完成告警处理后再更新设备。单有告警行不能证明最后联系也已刷新 |

地址预检 `GET /AgentPing` 不更新最后联系时间。调查领取和回传、四类清单、流量、目录比对及升级包下载不作为刷新依据。规则更新和心跳负责定期联系，注册、资料和告警按实际需要触发。每小时心跳允许漏掉一次仍有机会在三小时内恢复。每两小时联系一次若漏一次，下次成功可能已相隔四小时，故不建议两个定期请求都设到上限。最后联系只能说明探针有请求成功，无法证明每个采集模块健康。

**周期录入**　新站规则拉取默认 30 分钟，管理接口限定 1–120 分钟。进程、网络、服务和计划任务清单共用 120 分钟。新站目录基线默认为 12 小时。三项按原单位保存，由 BDW 换成秒下发。已部署站点以实际设备设置为准，旧的零值含义不变。新版交互包的心跳 3600 秒、网卡流量 600 秒和领取调查 3 秒是安装预设，现有下发接口不改变这三项。详见[首装配置](../../deploy/bdw/install/client/schedule.json)及[接口职责](bdw-server-functions.md)。

<a id="device"></a>

## 2　边界设备详情

`GET /device/{id}` 为旧 Java 详情口径。40、30、20、20 字节截取仅是历史版本的注册行为。现行 `POST /AgentOnBoard` 和 `POST /AgentInfoReport` 使用[共同的精简资料](bdw-report-size.md)，只更新同一探针记录，最多报告四张网卡。没有单独的资料采集时间时不拿最后联系时间代替。

| 页面字段 | MySQL 列 | 业务接口字段 | 客户端来源与能展示的范围 |
| --- | --- | --- | --- |
| 部署时间 | `0508_device.deploy_timestamp` | `Device.deployTimestamp` | 服务端首次插入时记录，表示该库的首次注册时间 |
| 系统、内核版本 | `0508_device.kernel_version` | `Device.kernelVersion` | `cr17b` 起上报系统名、内核发行号和架构。旧版为系统命令组合文本。两者都不等同于固件版本 |
| 厂商、型号、固件版本 | 同上，未见独立列 | 同上，未见独立属性 | 有明确厂商、型号或固件标注时才展示相应项。硬件厂商、系统版本和产品固件含义不同。未返回则省略，无需补录 |
| 网卡列表与地址 | `0508_device.adapter_info` | `Device.adapterInfo` | 旧记录是 `ip addr` 文本。新资料是[最多四张网卡的简要信息](bdw-report-size.md)，无须按固定列数解析，不由此下发监控网卡 |
| 监控网卡的 IPv4、MAC | `0508_device.mac_address` | `Device.macAddress` | `ip_interface_mac_pair` 是 JSON 字符串，结构为 `[网卡名].ip_addr`、`[网卡名].mac_addr`。取本次选中的配置网卡及可用 IPv4、MAC，缺项可为空。无配对为 `null` 文本，旧值截断或无效时不推断 |
| 管理地址 | 未见管理口标志或独立列 | 无专用属性 | 显示「网卡地址」。`if_name` 选择的是监控网卡，不能据此认定管理地址 |
| 最近心跳 | `agent_heartbeat.agent_guid`、`agent_heartbeat.timestamp` | 未见专门的心跳查询 | `POST /AgentStatus` 的 `agent_guid`、`time`。按同一探针取最新一条，时间来自探针 |
| 探针运行状态 | `agent_heartbeat.cle_state`、`agent_heartbeat.sch_state`、`agent_heartbeat.daemon_state` | 同上 | 采集和调度取同一条心跳。旧 daemon 列不代表 M，缺测保留未知。进程状态不能代表整机健康 |
| 探针进程资源 | `agent_heartbeat` 的 `cle_*` 和 `sch_*` 两组 `pid/comm/state/start_time/rss/detail` | 同上 | `rss` 单位 KiB，启动时间是探针本地时间文本，无时区。Linux 状态对应采样瞬间。进程身份无法核实时整组为空 |

[第 56 步隔离候选](../../openspec/changes/refactor-bdw-client-runtime/verification56.md)中，S 取自身和采集进程从启动以来的平均 CPU 占用。分子为用户态和内核态用时，分母为该进程已运行时长，一个核满载为 100%，多线程可高于 100%。心跳 `cpu` 为整数百分数，不能取值时用 -1。PostgreSQL 没有独立 CPU 列，`cle_detail`、`sch_detail` 的 `cpu_lifetime_pct` 保留三位小数，取不到为 `unknown`。旧心跳详情格式不同，字段缺失不补 0。不用此值代表瞬时负载、宿主整机占用或判断上下线。

<a id="runtime"></a>

## 3　运行信息

依据 [P136](../requirements/ai-soc2-requirements.md#p136)、[P143](../requirements/ai-soc2-requirements.md#p143)。用所选行的探针标识查 `POST /investigation/list`，用 `deviceId`、`source`、`createdTimestamp` 或 `completedTimestamp` 限定来源与时段。按 `uuid` 打开 `GET /investigation/{uuid}`。通用字段见[第 7 项](#evidence)。

**四类定时资料共用 `0531_inv_task_all`。** 客户端把命令输出拼成 `raw_info`，服务端写入 `0531_inv_task_all.raw_res`，业务层返回 `InvestigationDTO.rawRes` 或 `Investigation.rawRes`。以下明细名来自客户端结构定义，用于对照含义。当前写入路径没有逐项存列，也没有承诺返回同名 JSON。能从结果稳定读出的才拆列，其余保留为取证材料。

**周期清单以本次探针、`source='schedule'` 和类别分别取最近一次及上一次。** 按 `created_timestamp DESC, id DESC` 排序，对照 [验收查询](../../deploy/bdw/install/acceptance.sql)。不存在本次记录时保留上次完成时间，不能从最后联系时间推断本轮成功。第 58 步起，进程空白正文不能作为有效清单，其他三类允许明确查空。缺正文、真实空串与有记录分开。相邻两次编号不同也可能内容相同。告警调查另按 `source='alert'` 和告警标识关联。

| 资料及探针上报 | `0531_inv_task_all.category` | 需要展示的字段与客户端对应名 | 现有能力与限制 |
| --- | --- | --- | --- |
| 进程 · `POST /ScheduleProcessList` | `ProcessLS` | 进程名 `process_name`、PID `process_id`、账号 `account_name`、程序路径 `image_file_name`。可展开 `command_line`、`current_directory`、`md5`、`p_process_id`、`p_image_file_name` | 已有进程清单文本，父进程、路径和哈希只按实际结果展示 |
| 服务 · `POST /ScheduleServiceList` | `ServiceLS` | 服务名 `name`、启动类型 `start_type`、服务类型 `service_type`、账号 `account_name`、进程号 `pid`、启动命令 `command_line` | 已有服务清单。启动类型不能表示当前运行状态 |
| 网络连接 · `POST /ScheduleNetworkList` | `NetLS` | 协议 `proto`、本地 `local_addr/local_port`、对端 `remote_addr/remote_port`、连接状态 `state` | 已有连接文本。主动外联及名单判断看[检测告警](#alerts)，不从一条普通连接推断 |
| 计划任务 · `POST /ScheduleTaskList` | `ScheduleTaskLS` | 内容 `task`、周期 `freq`、账号 `account_name`，以及 `rc_d` 目录的文件、路径、MD5 | 已有任务和文件清单。异常依据另看[启动配置和目录变化](#directory) |
| 敏感配置 · `POST /InvResReport` | `CheckBashrc` | 启动文件、变量名、可核实的来源、命中原因、核查时间 | 复用[环境变量取证](#evidence)。范围限已支持的启动文件，不能把探针设置当成边界设备的敏感配置 |

定时路径的 `source` 为 `schedule`，`created_timestamp`、`completed_timestamp` 均由服务端入库时填写。页面标「接收时间」。同一类别可以有多次上报，按类别分别选取结果。旧列表查询未声明 `category` 筛选参数，不能把整页第一条当成每一类最新结果。

已有的 `GET /device/{id}/networkTraffic` 读取 `0514_device_traffic.agent_guid`、`0514_device_traffic.adapter_name`、`0514_device_traffic.tx`、`0514_device_traffic.rx`、`0514_device_traffic.timestamp`，对应 `DeviceTraffic.deviceId`、`adapterName`、`tx`、`rx`、`timestamp`。它是网卡收发统计，不能替代连接清单，首期不单设页面。

<a id="settings"></a>

## 4　探针设置

旧 Java 从 `Device` 读取，用两个请求体。类型和开关由 `POST /device/{id}/probeSetting` 保存，周期和目录由 `POST /device/{id}/scheduledTask` 保存。`GET /AgentRulesDownload` 是探针拉取规则和配置的接口。

| 设置项 | MySQL 列 | Java 请求字段，返回同名 | 客户端与复用判断 |
| --- | --- | --- | --- |
| 边界设备类型 | `0508_device.category` | `DeviceProbeSettingRequest.category` | 旧接口允许写入。注册、信息上报和取规则均会带回客户端类型，平台首期只展示，避免单改库造成规则范围不一致 |
| 监控网卡 | `0508_device.if_name` | `DeviceProbeSettingRequest.ifName` | 服务端为单个名称字符串，客户端安装模板是 0 或 1 个名称的数组。开启必须指定，关闭可清空；资料展示的四张上限另计 |
| 流量监控 | `0508_device.bpf_on` | `DeviceProbeSettingRequest.bpfOn` | 已有 `bpf_on`，`on/off` |
| 网络关联进程命令行 | `0508_device.netstat_bash_on` | `DeviceProbeSettingRequest.netstatBashOn` | 已有 `netstat_bash_on`，`on/off`，仅在可取得进程信息时有值 |
| 规则刷新周期 | `0508_device.rules_update` | `ScheduledTaskRequest.rulesUpdate` | 库中为分钟，服务端换算成秒下发 `rule_update`。客户端本地键为 `rules_update` |
| 定时采集周期 | `0508_device.schedule_investigation` | `ScheduledTaskRequest.scheduleInvestigation` | 库中为分钟，下发 `schedule_investigation` 为秒，控制四类资料定时上报。手动任务轮询另有本地频率 |

**保存与生效分开。** `rule_update`、`schedule_investigation`、目录 `file_check_freq` 按秒下发。调度成功保存后重排变化项，下一次校验使用新目录。实时目录、后缀及网络采集设置等到采集进程复读生效。仅当 `bpf_on` 开启且有可用的 `if_name` 时抓包，明确清空网卡会停止抓包。见[配置实际使用点](bdw-client-events.md#配置何时真正生效)。页面仍只显示保存值，未增加生效回执。

<a id="rules"></a>

## 5　名单与检测

依据 [P394–395](../requirements/ai-soc2-requirements.md#p394)、[P396](../requirements/ai-soc2-requirements.md#p396)。只保留查询、新增、移除。以下三条资源路径均已有 `GET` 列表、`POST` 创建和 `DELETE` 末尾追加 `/{id}` 的删除方法。

| 名单 | 业务路径与边界设备视角 | 规则表与条件列 | 创建字段 → 列表字段 |
| --- | --- | --- | --- |
| 网络白名单 | `/ioc/whitelist/network` · `GET /device/{id}/ipWhitelist` | `0508_ip_white_list.address`、`0508_ip_white_list.port`、`0508_ip_white_list.process_name` | `IpWhitelistCreateRequest` → `IpWhiteList`。`address` 必填，`port`、`processName` 可选 |
| 网络黑名单 | `/ioc/blacklist/network` · `GET /device/{id}/ipBlacklist` | `0508_ip_black_list.address`、`0508_ip_black_list.port` | `IpBlacklistCreateRequest` → `IpBlackList`。`address` 必填，`port` 可选，无进程条件 |
| 文件黑名单 | `/ioc/blacklist/file` · `GET /device/{id}/fileBlacklist` | `0508_file_black_list.file_name`、`0508_file_black_list.file_path`、`0508_file_black_list.md5` | `FileBlacklistCreateRequest` → `FileBlackList`。`fileName` 必填，`filePath`、`md5` 可选 |

| 三张名单表的公共字段 | 业务请求 | 列表返回及用法 |
| --- | --- | --- |
| `id`、`created_timestamp` | 新增时无需填写 | `id`、`createdTimestamp`。删除用该名单的规则 ID |
| `scope` | `scope` 必填，字典为 `GET /dict/blackwhiteListScope` | `scope`。全局 `global`、按类型 `category`、指定边界设备 `device`（目标为所选行的探针） |
| `category` | 按类型选 `categories[]` | 每条返回 `category`，对应边界设备类型 |
| `device_id` | 指定对象选 `deviceIds[]`，选项取 `GET /dict/allDevices` 的 `DeviceDTO.id`、`name`、`category`、`status` | 每条返回 `deviceId`，按 `0508_device.agent_guid` 关联 |
| `status` | 创建请求无该属性 | 表和列表有 `status`，所查下载 SQL 未按它过滤。首期不提供单条停用 |

**名单如何使用**　主动外联先查黑名单，命中报 1 号，即使同时命中白名单也保留黑名单告警。未命中黑名单再查白名单，匹配不上报 2 号。端口 0 表示通配。网络白名单为空会使未中黑名单的受检外联都落入名单外，启用前需提示。特定资源获取命令只用首个有效 IPv4 查白名单，名单外报 25 号。该分支不检查端口和进程，详见[匹配与关联](bdw-rule-flow.md)。

- **主动外联**　`bdw-svc` 将两类网络名单下发为 `net_ioc.white_list_hs_rule` 和 `net_ioc.black_list_hs_rule`。客户端识别命中黑名单、未命中白名单。[独立副本](bdw-rule-flow.md)保留非空 `process_name`，普通程序名称或路径与程序首项匹配。空串或者缺省允许所有进程。下载命令分支仍只看 IP。
- **文件检测**　`file_path` 下发到 `file_ioc[].full_path`。客户端把该目录和 `file_name` 拼成完整路径，未给目录时查已有搜索目录。页面区分「所在目录」和「文件名」，沿用 MD5，不新增只填哈希的模式。
- **类型范围**　例如只给某一类边界设备发文件黑名单。现站 Java 的 `FileBlackListServiceImpl.addFileBlacklist` 设置 `scope=category`，同站 `bdw-svc` 的 `queryFileBlackLists` 查 `scope=group`。未见中间转换，按原值保存的规则可能选不到。此差异仅涉及按类型下发文件黑名单，网络名单、全部和指定对象的取值一致。保留原三个选项，不新增分组。原站未试写。1.42 副本已用独立测试规则核对两种标记均能按指定类型读取，并排除其他类型。

<a id="directory"></a>

## 6　目录完整性与持久化监控

依据 [P174](../requirements/ai-soc2-requirements.md#p174)、[P398](../requirements/ai-soc2-requirements.md#p398)。设置沿用边界设备详情和 `POST /device/{id}/scheduledTask`，无需新建策略表。

| 设置项 | MySQL 列 | 业务读写字段 | 实际用途 |
| --- | --- | --- | --- |
| 实时监控目录 | `0508_device.file_watch_list` | `ScheduledTaskRequest.fileWatchList` | 客户端文件变化监控，区别于定时基线目录 |
| 基线校验目录 | `0508_device.file_check_list` | `ScheduledTaskRequest.fileCheckList` | 每个目录单独生成并上报文件清单 |
| 校验周期 | `0508_device.file_check_freq` | `ScheduledTaskRequest.fileCheckFreq` | 库中为小时，下发 `file_check_freq` 为秒。生效限制见[探针设置](#settings) |
| 文件类型 | `0508_device.file_check_extension` | `ScheduledTaskRequest.fileCheckExtension` | 只选客户端实时监听目录内的文件名后缀。服务端定时比对另用 `folder_extensions` 配置 |
| 系统模块目录 | `0508_device.sys_module` | `ScheduledTaskRequest.sysModule` | 客户端 `CheckKernelModule` 使用的检查路径 |
| 计划任务及启动目录 | `0508_device.rc_d` | `ScheduledTaskRequest.rcD` | 定时 `ScheduleTaskLS` 收集该目录的文件清单与哈希 |

列表型配置在旧业务接口中是字符串。服务端读取 `file_watch_list`、`file_check_list`、`file_check_extension` 后按逗号拆成列表。不要把定时任务请求中的其他旧设置清空。

| 希望看到的结果 | 探针和服务端依据 | 表与业务读取方式 | 首期处理 |
| --- | --- | --- | --- |
| 首次建立基线 | `POST /ScheduleFolderInfo` 带 `agent_guid`、`monitor_path`、`timestamp`、`info[].file_path/file_name/md5`。常规分支首次收到文件清单时，`processFolderCompare` 按探针标识和目录在 Redis 保存路径、哈希及比较集合 | Redis 的 `_hset` 和 `_set`，未见独立 MySQL 基线行或业务查询接口 | 继续使用已有基线能力。首轮无告警不能据此展示「建基线成功」 |
| 目录变化、时间、变化前后哈希 | 再次上报时比较路径和 MD5，差异经过过滤后生成 `ScheduleFolderCheck` 告警 | `alert.folder_path`、`alert.timestamp`、`alert.detail` → `Alert.folderPath`、`Alert.timestamp`、`Alert.detail`。解析明细数组 `file_name`、`kind`、`oldMd5`、`newMd5` | 已有。`new_file` 为新增，`del_file` 为删除，`mod_file` 为修改。明细中的 `file_name` 是比较时拼出的路径 |
| 最近一次成功比对时间 | 本次请求有时间，未见每次无变化也写成功记录的路径。客户端遍历超过 2,000 项会提前返回，[实测](../../openspec/changes/refactor-bdw-client-runtime/coverage.md#目录异常的隔离复核)会将部分结果提交并建基线 | 差异告警只记录有变化的那次。四类定时资料不含目录成功回执 | 仅显示「最近变化时间」。不以告警、心跳或配置保存时间推算最近成功比对 |
| 启动项异常 | `CheckBashrc` 检查配置变量，`ScheduleTaskLS` 提供清单。启动目录已在校验范围时可复用目录变化告警 | `0531_inv_task_all.raw_res`、`0531_inv_task_all.alert_res`、`alert.detail`、`alert.inv_id` | 已有部分判定依据。显示实际命中的异常或文件变化。计划任务清单本身不作恶意判定 |

<a id="evidence"></a>

## 7　边界设备调查取证

边界设备详情提供模块调查与实时调查两种方式。均由 SOCAI 现有后端承接，发起调查不自动创建 SOCAI Case。

### 7.1　模块调查

<a id="manual-dispatch"></a>

**SOCAI 后端怎样发布一次手动调查**　以下是接入要求。以普通只读进程清单为例。业务接口使用[拟议管理接口](#platform)的前缀。客户端与 BDW 服务端继续使用已有 HTTP 接口。

1. 选择边界设备。服务端确定已授权的站点、租户和 BDW 来源，再用 `0508_device.agent_guid` 选中这次安装。`assets.id`、IP、主机名都不能代替它。调用 `GET /devices/{agent_guid}/modules`，只列该设备类别和模块 `scope` 匹配、已批准且定义完整的模块。
2. 发起。页面通过 `POST /devices/{agent_guid}/investigations` 传所选模块 ID 数组，带上模块定义要求的目标参数。后端重新检查模块和设备，只接受预定义模块及对应参数。普通进程清单不需要目标参数。模块表的主键、客户端调查编号 I-04、周期清单 P-05 含义不同。
3. 入队。每个选中模块独立生成任务 UUID，插入同一站点的 `0531_inv_task_all`。提交成功后按模块返回创建结果及 UUID，前端显示待领取。提交发生超时先按该 UUID 核实，不能盲目重发。旧 Java 的布尔返回值不足以追踪多项目。
4. 领取。探针有空位时默认每 3 秒主动请求 `GET /InvEnumerate`，与四类清单周期无关。BDW 按探针在同一事务领取最多 50 个非周期 `created` 任务，置 `processing`，返回每项 `inv_uuid`。批次号不能用来查单项。处理繁忙或离线时可继续等待，领取响应丢失可能滞留在处理中。
5. 回传。探针向 BDW 提交 `POST /InvResReport`。校验同一探针、任务 UUID、任务类别、非周期来源及 `processing`。错误关联或重复回传被拒绝。普通进程清单更新原行的 `raw_res`、`completed_timestamp` 和 `finished`。专项检查按命中情况另存 `alert_res` 与 `alert_ids`。
6. 读回。SOCAI 详情接口 `GET /devices/{agent_guid}/investigations/{uuid}` 同时限定来源、探针和任务 UUID。手动列表限定 `source=manual`。原文为空、未回传、明确报错分别展示。`finished` 表示收到结果，无法单独证明采集完整。无独立失败值时不虚构成功或失败。不要取同名最新一条代替本任务。

| 新建行的字段 | 后端填写方式 |
| --- | --- |
| `id`、`uuid` | 主键自增，任务 UUID 逐项唯一，长度上限 96 |
| `agent_guid` | 当前安装标识，任务表上限 64，超长拒绝并提示，不截断 |
| `category` | 查 `0511_investigation_module.id` 后取该行 `name`，本例为 `ProcessLS` |
| `status`、`source`、`created_timestamp` | `created`、`manual`、服务端 Unix 毫秒 |
| `para`、`read` | 按模块核实参数，无参默认空串，未读为 0 |
| `completed_timestamp`、`raw_res`、`alert_res`、`alert_ids` | 新建普通任务留空，由回传流程填写 |

**验收**　同一探针已有周期进程清单时再创建手动进程清单，按返回 UUID 读回手动行，确认周期行未改变。换探针读取同一 UUID 不应得到结果。参见[服务端 S-HTTP-06、07](bdw-server-functions.md)。以下接旧接口字段对照。

依据 [P397](../requirements/ai-soc2-requirements.md#p397)。按 `source` 和 `category` 区分普通模块、交互式终端和升级任务。本节列出旧接口作为字段对照，新站由 SOCAI 提供业务接口。

| 操作 | 业务接口及字段 | 关联表与取值 |
| --- | --- | --- |
| 选择取证项目 | `GET /dict/investigationModule` → `InvestigationModuleDTO` 的 `id`、`name`、`description`、`category`、`introduction` | `0511_investigation_module.id`、`name`、`description`、`category`、`introduction`。`base_64_command` 留在后台 |
| 发起取证 | `POST /device/{id}/addModuleInvestigation` 的 `DeviceModuleInvestigationRequest.moduleIds` 是整数数组。旧响应为布尔值 | 路径带入所选行的探针标识。旧 Java 还按 `0511_investigation_module.scope` 筛选可用模块。模块 ID 用于选模块，任务实际用 `0531_inv_task_all.category` 关联 `0511_investigation_module.name`，不填模块分类或数字 ID |
| 查看进度 | `POST /investigation/list` → `InvestigationDTO`。`page`、`size` 必填，可按 `deviceId`、`source`、`status`、时间段查询 | 任务列表读回 `uuid`，再查看详情。探针 `GET /InvEnumerate` 领任务，`POST /InvResReport` 回传 |
| 打开结果 | `GET /investigation/{uuid}` → `Investigation`。列表已有 `rawRes`、`alertCount`，详情另有 `alertRes`、`para` | 用 `uuid` 打开，不按时间猜测哪条是新任务。`alert_ids` 未作为同名属性返回 |

| 需要的字段 | MySQL 列 | Java 详情字段 | 复用判断 |
| --- | --- | --- | --- |
| 任务标识、目标探针标识 | `0531_inv_task_all.uuid`、`0531_inv_task_all.agent_guid` | `Investigation.uuid`、`Investigation.deviceId` | 任务 UUID 与表内自增 `id` 分开。任务表的 `agent_guid` 限 64 字符，注册表为 100 字符，长探针标识需核对，不能截串关联 |
| 取证项、来源 | `0531_inv_task_all.category`、`0531_inv_task_all.source` | `Investigation.category`、`Investigation.source` | 保留手动、定时、告警触发的区别 |
| 发起时间、完成时间 | `0531_inv_task_all.created_timestamp`、`0531_inv_task_all.completed_timestamp` | `Investigation.createdTimestamp`、`Investigation.completedTimestamp` | 手动任务使用服务端任务时间，定时清单见[第 3 项](#runtime) |
| 执行进度 | `0531_inv_task_all.status` | `Investigation.status` | 已有 `created`、`processing`、`finished`。模块任务已结束仍需查看实际回传内容，未见独立失败原因列 |
| 原始材料、命中依据 | `0531_inv_task_all.raw_res`、`0531_inv_task_all.alert_res` | `Investigation.rawRes`、`Investigation.alertRes` | 按模块展示必要且脱敏的结果。无结果、未完成、无命中分开 |
| 对应告警 | `0531_inv_task_all.alert_ids`、`alert.inv_id` | `Investigation.alertCount`、`Alert.invId` | 任务中的告警标识可来自触发或生成环节。查任务生成的告警优先用 `invId` 对应任务 `uuid`，计数不当作 ID |

#### 环境变量取证和异常告警

**`command.json` 决定回传的哪些环境变量赋值要生成告警。** 触发点是服务端收到 `CheckBashrc` 结果。探针定期领取任务，常规的进程、网络、服务、计划任务四类定时上报不经过这条规则。复用取证结果和关联告警，无需环境变量管理页面。

| 环节 | 现有代码与字段 | 对应结果 |
| --- | --- | --- |
| 客户端取证 | `doCheckBashrc` 读取 `/root/.bashrc`、`/etc/profile`，另提取前者中的 `nohup` 行。`POST /InvResReport` 带 `agent_guid`、`inv_uuid`、`category`、`result_raw` | 保留任务的 `0531_inv_task_all.raw_res`。页面显示可核实、已脱敏的配置证据 |
| 服务端判断 | `BashrcCheck.checkEnv` 解析赋值行。`dangerousKeys` 指定检查哪些变量名，`valueCheck` 是匹配变量值的正则表达式 | 同一条规则中有变量名和值匹配才产生告警说明。`reason` 提供原因，`suggestion` 提供建议，同时保留命中变量名和所在行 |
| 保存与查询 | `finishInvTask` 汇总命中说明，经 `insertAlertFromCheckBashrc` 写关联告警。`alert.detection_source` 为 `Investigation`，`alert.category` 为 `24`，`alert.inv_id` 关联任务 UUID | `0531_inv_task_all.alert_res` 保存命中说明，`0531_inv_task_all.alert_ids` 保留关联标识。直接复用取证详情和现有告警入口 |

**文件归属和部署缺口**　Scala 服务端 `bdw-svc` 读取相对路径 `app/command.json`。这里的 `app/` 是目录名，Java 后端 `app` 负责发起任务和查询结果。1.12 运行进程的工作目录为 `/app`，所需的 `/app/app/command.json` 不存在。1.42 的 `bdw-svc/app/command.json` 已有相应结构。加载失败时返回空的判定文本，原始结果仍可入库。只看到取证完成而没有告警，不能据此判定配置正常。该文件与数据库命令规则表 `0508_command_rule_list` 用途不同。已从 1.42 单独留存原文件并完成校验，迁移时需核对容器内位置。

**来源可追到 2025-04-29。** 服务端 `v1.0` 分支的 `5c539aa` 把旧的 `getBashrcAlertAttry` 调用改为 `BashrcCheck.checkEnv`，同一提交加入 `command.json` 和 `app/command.json`，两者在 Git 中内容相同。`BashrcCheck.scala:103` 指向后者，`DaMySQLHandler.scala:1771` 调用检查。所查 Dockerfile 仅复制 JAR，现站 JAR 里也没有该文件。源码有规则不代表容器已带上。

**1.42 副本**　Dockerfile 增加规则文件，启动时按 `BDW_ENV_RULES` 加载和校验。已核对正常加载、配置错误和告警文本保存，见[隔离测试](bdw-service-verification.md)。

这是启动文件中的变量配置。未从这条路径证实逐进程运行时环境、所有用户配置或任意启动项检测。旧应用是否可选该模块、目标机能否返回预期内容需实机核对。无需为此预先扩展客户端或新增变量表。

<a id="live-investigation"></a>

### 7.2　实时调查（交互式终端）

本次明确迁入。SOCAI 后端负责会话管理，前端在边界设备详情里发起、查看实时返回和结束会话。旧站交互过程见[架构对照](bdw-boundary-management.md#terminal)。

| 需要的信息 | 已有依据 | SOCAI 的处理 |
| --- | --- | --- |
| 调查对象 | `0508_device.agent_guid`、`0531_inv_task_all.agent_guid` | 按当前站点、来源和探针确定调查对象，显示对应的边界设备 |
| 任务及进度 | `0531_inv_task_all.uuid`、`source`、`category`、`status` | 沿用任务关联。与模块调查分别展示，已领取不表示已连接 |
| 会话及状态 | 旧接口有 `sessionId`，任务表没有实时连接状态列 | 由 SOCAI 返回当前会话状态，区分等待、已连接、已结束、连接失败或超时 |
| 实时返回 | 来自当前会话 | 展示本次调查的实际返回，不从普通模块的 `raw_res` 推断 |
| 开始、结束及原因 | `created_timestamp`、`completed_timestamp` 是任务时间。旧任务表无独立的会话结束原因列 | SOCAI 区分主动关闭、空闲超时和异常中断，结束后更新任务。不能用 `finished` 推断交互成功 |

<a id="alerts"></a>

## 8　关联告警

探针 `POST /AlertReport`、目录比对和取证检测都会产生源告警。旧 Java 的 `POST /alert/list`、`GET /alert/{id}` 用于核对来源。列表请求 `AlertSearchParams` 带 `page`、`size`，按 `deviceId` 查询当前探针，可选 `timestamp` 或 `detectionTimestamp` 的 `start/end`、`alertLevel`、`invId`。页面打开 SOCAI 已有告警详情。

| 页面字段 | MySQL 列或关联 | Java 返回字段 | 复用判断 |
| --- | --- | --- | --- |
| 源告警标识、探针标识 | `alert.uuid`、`alert.agent_guid` | `Alert.uuid`、`Alert.agentGuid` | 按来源保留原串。查询时 `deviceId` 对应 `agent_guid`，详情路径参数是源告警 `uuid` |
| 发生时间、检测时间 | `alert.timestamp`、`alert.detection_timestamp` | `Alert.timestamp`、`Alert.detectionTimestamp` | 普通上报保留探针时间和服务端检测时间。调查产生的告警可由服务端填两个时间 |
| 等级、来源、类别 | `alert.alert_level`、`alert.detection_source`、`alert.category` | `Alert.alertLevel`、`Alert.detectionSource`、`Alert.category` | 保留旧等级与检测来源。查询的来源枚举比服务端写入种类少，不能依赖它筛全目录和取证告警 |
| 名称、原因 | `alert.category` 关联 `alert_template.id`，再取 `alert_template.category`、`alert_template.desc`、`alert_template.command_encoded` | `Alert.title`、`Alert.description`、`Alert.alertTemplate` | 旧 Java 用模板类别作标题、模板描述和实际字段生成说明。源告警表无同名标题、描述列 |
| 主动外联 | `alert.src_address`、`alert.src_port`、`alert.dst_address`、`alert.dst_port`、`alert.protocol`、`alert.process_name` | `Alert.srcAddress`、`srcPort`、`dstAddress`、`dstPort`、`protocol`、`processName` | 已有源和目标端点、协议、可选进程。`alert.direction` 与 `Alert.direction` 有定义，但所查插入语句未写该列 |
| 名单命中与依据 | `alert.category`、`alert.ioc`、`alert.detail`、`alert.command` | `Alert.category`、`ioc`、`detail`、`command` | 可区分黑名单命中与白名单外联等类型，未见通用的命中规则 ID 列。无需用当前名单反推历史命中 |
| 文件与目录 | `alert.folder_path`、`alert.file_name`、`alert.md5`、`alert.detail` | `Alert.folderPath`、`fileName`、`md5`、`detail` | 普通文件命中看路径、文件名及哈希。目录差异解析 `detail`，不要求顶层文件名非空 |
| 对应取证 | `alert.inv_id` 关联 `0531_inv_task_all.uuid` | `Alert.invId` | 仅有明确关联时展示取证任务。`alert.incident_uuid` 保留原上游含义 |
| 处理状态、查看详情 | SOCAI 既有告警 ID、处理状态 | BDW 的 `Alert.read`、`Alert.misreport` 只对应 `alert.read`、`alert.misreport` | 沿用 SOCAI 已有告警和办理流程。原站的已读或误报标记不能替代办理状态 |

触发调查与调查产生告警分别展示。`source=alert` 的自动任务在创建时由 `alert_ids` 引用触发告警，后续命中可改变该字段，历史指向不明时不猜测。取证新告警回查 `alert.inv_id → 0531_inv_task_all.uuid`。BDW 可能按资源获取的目标与文件名归并内部事件，详情按当前源记录核对，保留平台已确认的告警身份，不能按事件号删并告警。

<a id="alert-rendering"></a>

### 8.1　后端怎样从源告警生成标题和描述

**先按编号查模板，再把这一条告警的字段填到模板中。** Scala 负责检测、归并和写库。SOCAI2 的接入程序接手旧 Java 的 `generateAlertTitleAndDescription`。页面直接读已生成的纯文本。下文是对接要求和已验证的离线示例，尚未接通平台消费。

按配置绑定的来源实例和 `alert.uuid` 读取单条源告警。SQL 中 `$1` 绑定源标识，按探针查询时另加 `a.agent_guid` 条件。

```sql
SELECT a.uuid, a.agent_guid, a.category AS template_id, a.alert_level,
       a.detection_source, a."timestamp", a.detection_timestamp,
       a.src_address, a.src_port, a.dst_address, a.dst_port, a.protocol,
       a.folder_path, a.file_name, a.md5, a.command, a.detail, a.ioc,
       a.inv_id, a.incident_uuid, t.id AS matched_id, t.category AS title,
       t."desc" AS pattern, t.command_encoded
FROM bdw.alert AS a
LEFT JOIN bdw.alert_template AS t ON t.id = a.category
WHERE a.uuid = $1;
```

1. **确定标题。** `a.category` 是数字，`t.id` 是模板主键，`t.category` 是原始标题。由后端取 `t.category → RawAlert.title`。保留 `a.detection_source` 核实来源。调查任务号、告警类别号、检测来源是三套标识。
2. **确定正文。** 只替换 `t."desc"` 中列出的具名占位符。用 `{src_addr} → a.src_address`、`{dst_addr} → a.dst_address`，其余七个 `src_port`、`dst_port`、`folder_path`、`file_name`、`md5`、`command`、`detail` 取同名列。保留模板原来的文字、标点和字段顺序。结果写入 `RawAlert.description`，不得用标题、IOC、当前规则或模型改写代替缺失的原始依据。
3. **只在模板需要时解码命令。** `command_encoded = 1` 时对非空 `a.command` 做一次标准 Base64 解码，再按 UTF-8 严格解码。值为 0 时原样取用，尤其是 8 号的文件动作。不得解码整个模板、调查结果或 `detail`。只扫描模板一次，字段值内的花括号不再次展开。按纯文本输出，浏览器转义显示。命令文本只作证据。
4. **缺项可追查。** SQL NULL 或空串的占位字段仅在展示处标明“未提供”，同时在核对记录里列缺失列名，保留有效的 0 和原始内容。模板不存在、标题或格式缺失、出现未知占位符、编码标记不明、解码失败时，保留来源和错误原因供处理，不能静默丢行或当作已完成接入。等级单独按核准映射处理。不能用模板编号推定等级。
5. **固定接入时的原始依据。** 保留当时的源字段及所用模板四列，供核对接入时的描述。源表只保留当前模板，若首次读取前模板已变更，只能说明所用版本。将源告警标识原样保留为 `external_id`，按[来源身份规则](bdw-boundary-management.md#alerts)生成稳定的 `source_alert_id`。模板修改、事件改归属和重复读取都不产生另一个源告警。接入查询、异常及核对信息复用后台现有记录，不给冻结的页面合同加字段。

**14 种模板逐项核对。** 以 1.12 现有四列定义为准，正文始终从数据库读。下表按正文顺序列明变量，供实现和验收对照。

| 编号 | 标题 `t.category` | 正文占位符 | 后端核对项 |
| --- | --- | --- | --- |
| 1 | `IOCsIPBlackList` | `{src_addr}`、`{src_port}`、`{dst_addr}`、`{dst_port}` | 命中黑名单。端口取告警时的实际值 |
| 2 | `IOCsIPOutOfWhiteList` | 同 1 | 主动连接在白名单外，保留模板 2 自己的文案 |
| 3 | `IOCsFile` | `{folder_path}`、`{file_name}`、`{md5}` | 按告警行展示。实际匹配用了哪几项查 `ioc`，不能从展示列倒推 |
| 4 | `IOCsPath` | `{folder_path}`、`{detail}` | 保留差异数组原文。详情可按 `kind` 分新增、删除、变更，取每项的 `file_name/oldMd5/newMd5`，不能只看可能为空的顶层列 |
| 5 | `IOCsCommand` | `{command}`、`{detail}` | 解码命令。规则说明来自写入时的 `detail`，当时未查到就保持缺失 |
| 6 | `BehaviorTraffic` | 无 | 固定正文。仅验证了显式协议上报，周期流量统计没有触发这类告警的分支 |
| 7 | `Investigation` | 无 | 固定正文。仅协议兼容，不能把每个调查任务显示成 7 号告警 |
| 8 | `FolderWatching` | `{folder_path}`、`{command}`、`{file_name}` | `command` 是文件操作原文，直接填入 |
| 20 | `CheckSupProcess` | `{detail}` | 7 号调查，可疑进程与原始套接字 |
| 21 | `CheckBracketedProcess` | `{detail}` | 8 号调查，方括号进程与 RSS |
| 22 | `CheckKernelModule` | `{detail}` | 9 号调查，内核模块签名标识差异 |
| 23 | `CheckKernelSyms` | `{detail}` | 10 号调查，可疑内核符号 |
| 24 | `CheckBashrc` | `{detail}` | 11 号调查，命中环境变量规则的说明 |
| 25 | `RemoteResourceGet` | `{command}` | 解码命令。目标 IP 参与了关联，源告警的 `dst_address` 仍可能为空，不能由命令反填该列 |

[离线参考函数](../../deploy/bdw/alerts/description.py) 的输入是未改写的告警行和对应的模板四列，输出是标题、纯文本描述和缺失列名。SQL 结果若按别名展开，需要把 `matched_id/title/pattern/command_encoded` 映回模板对象的 `id/category/desc/command_encoded`，告警的 `template_id` 映回 `category`。本机核对程序逐条对照读回的模板、源字段和渲染结果，未写回 BDW。另见[异常输入测试](../../deploy/bdw/alerts/test_description.py)。

<a id="bdw-event-link"></a>

### 8.2　告警怎样归入事件，后端怎样查

**先确定是哪一条告警，再查它当前归属的事件。** 在同一来源和探针内，用 `alert.uuid` 找到告警，经 `alert.incident_uuid = incident.incident_uuid` 核对事件。用相同的事件标识回查成员，按源时间和标识排序。事件成员可能在稍后的下载告警到达时变化，取详情时要重读归属。成员查询可用下式。

```sql
SELECT member.uuid, member.category, member.detection_source, member."timestamp",
       member.incident_uuid, i.first_alert_at, i.last_alert_at, member.inv_id
FROM bdw.alert AS seed
JOIN bdw.alert AS member ON member.agent_guid = seed.agent_guid
                        AND member.incident_uuid = seed.incident_uuid
LEFT JOIN bdw.incident AS i ON i.incident_uuid = member.incident_uuid
WHERE seed.uuid = $1
ORDER BY member."timestamp", member.uuid;
```

| 触发来源 | BDW 在同一探针内查什么 | 结果和限制 |
| --- | --- | --- |
| 1、2 网络 | 目标 IP | 同 IP 的不同端口、TCP 与 UDP 可以同组 |
| 3、8 文件 | 文件名 | 不同目录的同名文件可能同组。路径或 MD5 匹配条件不等同于事件归并条件 |
| 25 远程资源获取 | 目标 IP 和文件名末段 | 先看 IP 和文件名各自是否已有事件。都没有则新建，只有一侧有则沿用它，两侧各有不同事件则以 IP 事件为主，已有文件告警改归该事件。无可用文件名时仅按 IP 关联 |
| 4 目录、5 普通命令 | 4 按监控路径，5 按编码后的整条命令 | 各用自己的条件，普通命令文本中出现地址或路径也不会自动承担 25 号的连接作用 |
| 20–24 调查命中 | 每条命中告警独立建事件 | `alert.inv_id → 0531_inv_task_all.uuid` 用于查产生告警的调查，不拿这个编号合并事件 |

例如，同一探针先出现一个白名单外的连接和一个目录新文件，会先得到 IP 事件和文件事件。若之后收到能同时指出该 IP 和该文件名的 25 号，原先两件事才会合到一起。若白名单只允许该 IP 的另一端口，连接会报 2 号，命令按 IP 已在白名单中便没有 25 号。独立文件仍可报 8 号，在没有既有关联的情况下两条各自成组。一次下载可能带来创建、修改等多条文件告警，验收按类别、每条成员与共同事件核对，不能固定要求恰好三行。关联说明线索相符，下载是否成功须另有传输和文件证据。

- **区分四种时间。** 客户端实时文件按动作和目标在 5 分钟固定时间段内去重。BDW Redis 普通键初建有效期 86400 秒，同键复用不续期。自动调查按探针判断距上次直接告警是否至少 60 秒，受抑制也更新判断时间，4 号有效差异单独触发四类任务。以上均不决定数据库保留期限。BDW 维护不清理告警和事件。
- **调查关系单查。** 告警触发调查时，`source='alert'` 的任务初始由 `alert_ids` 指向触发它的告警，可能是一条告警带四个任务。该列为文本，只有能明确识别标识时才关联。调查产生的新告警通过 `inv_id` 回查。不要把任务直接联入告警列表导致重复计数。
- **平台事件沿用 SOCAI2。** BDW 的 `incident_uuid` 保留作来源证据。平台 [Fusion](../../services/fusion/app/services/fusion_engine.py) 先按告警身份去重。[关联键](../../services/fusion/app/models/alert.py)在租户内优先按源 IP、主机名、用户名、域名选第一个可用主体，结合首个战术，四者均缺时使用该告警自身的稳定标识。[关联器](../../services/fusion/app/services/correlator.py)按实际配置的窗口、事件摘要和成员数决定是否加入已有平台事件。两套归并条件不同，同一个 BDW 事件不会保证落在同一个平台事件里。不得拿目标 IP 冒充源 IP、覆盖平台事件编号或据此创建 Case。

[名单与六种到达顺序](bdw-rule-flow.md) · [1.42 到 1.12 的留存复验](../../openspec/changes/adapt-bdw-service-postgresql/site45.md)

<a id="versions"></a>

## 平台展示版本

下载、设备列表与详情、升级都由后端按受控发行元数据提供中性版本。映射依据是对应平台、架构及完整构建号与发行记录的明确绑定。原始构建号保留在协议、数据库和发布记录中，供后端核验、判断兼容性与升级顺序。禁止根据字符串前缀、文件名、当前下载版本或下载时间推断，禁止将原值放入页面响应、组件明细或错误提示。

- 首装发行、已注册设备及升级候选分别返回 `display_version`，来源依次是受控包清单、设备实际上报、经核准的签名发行。下架只撤销下载，保留历史版本映射。
- 升级任务将内部 `from_version`、`target_version`、`running_version` 分别映射为 `from_display_version`、`target_display_version`、`running_display_version`。未确认运行版本时不能用目标版本代填。
- 无唯一映射时对应展示字段为 `null`，页面显示「版本待核实」。不据此发布首装包或创建升级任务，已有设备资料与任务状态仍可查看。

<a id="upgrade"></a>

## 9　已注册探针升级

此处操作对象是已注册的安装实例。区别于[首次安装包](#downloads)。基础 DDL 不含下列升级增量，首装管理者默认关闭在线升级。站点和探针的能力未确认时显示「升级未启用」或「能力待核实」，不提交任务。不能仅因看到版本号或压缩包就显示可用。

| 页面动作 | 输入与返回字段 | 读写来源和限制 |
| --- | --- | --- |
| 查看可用升级 | 当前 `agent_guid`，目标发行标识、适用平台、架构、`display_version` | 仅展示已批准、兼容且版本更高的同分支升级发行。按 `agent_update_release`、`t_agent`、`t_attachment` 及签名包核对。首装压缩包不参与升级 |
| 提交升级 | 探针、`request_id`、`package_id`、到期时间。操作者来自当前会话 | 复用 `create_agent_update`，按相同探针和请求号去重。页面返回 `task_id`、`from_display_version`、`target_display_version`、`state` |
| 查进度与结果 | 同一探针及 `task_id` | `get_agent_update` 读取 `agent_update_task` 和最新 `agent_update_report`。显示 `created_at`、`expires_at`、`claimed_at`、`last_report_at`、`finished_at`、`running_display_version`、组件就绪情况及可公开的错误码。时间是带时区时间戳，勿按设备毫秒值处理 |

正常阶段依次为已创建、已领取、已验包、切换中、确认中、成功。超期、切换前失败、已回退、回退失败单独显示。缺回执时保留最后可证实阶段，标待确认。成功按新任务启动回执核定，旧 13 号任务、版本上报和心跳均不能替代。详见[升级 DDL 和协议](../../deploy/bdw/update/README.md)与[同分支切换验收](../../openspec/changes/refactor-bdw-client-runtime/switch27.md)。

<a id="downloads"></a>

## 10　首装客户端下载

初次接入可能连一条设备记录都没有。建议由平台读取**私有发布清单与专用只读目录**，首版只展示一个完整安装包和一个「下载安装包」按钮。沿用现有登录及站点范围。兼容性提示和安装步骤随页面及包内 README 提供。无需新建附件表、版本上传页、匿名下载站或探针任务。

| 字段 | 类型及用法 | 来源 |
| --- | --- | --- |
| `release_id` | 字符串，站点内唯一绑定一份不可变首装制品。换包用新标识 | 平台受控清单。不能用路径、来源站点凭据或升级任务号代替 |
| `display_version` | 字符串，公开的中性发行版本 | [受控版本映射](#versions)。发布前核对实际程序、模板和清单。页面不显示技术分支 |
| `platform`、`arch`、`requirements` | 系统、架构、适用条件文本 | 发行说明。首版为 Linux x86_64。核对厂商型号、系统版本和安装权限。目标机不需要 Python，网络能力由目标机自动检测 |
| `filename`、`size_bytes` | 展示文件名、整包字节数。大小由前端格式化 | 仅允许 `bdw-client-linux-x86_64.tar.gz`，大小与实际文件校验一致 |
| `sha256` | 完整 64 位十六进制摘要，支持复制核验 | 对应发行包外部可信清单中该压缩包一行。包内清单另行核验解压后的程序和安装期检查工具 |
| `available`、`reason` | 布尔值及不可下载原因，正常时原因可空 | 当前授权范围、发布状态和完整性检查。未发布项不列出，已发布但文件缺失、长度或摘要不符时禁用并提示联系运维 |

**建议的下载合同**　在当前站点上下文，以 `/api/v1/socai2/boundary` 为拟定前缀。以下资源尚未注册。

| 请求 | 返回与异常 |
| --- | --- |
| `GET /client-packages` | `items[]` 为空或仅有一项，只含上表字段。成功但无可用版本与清单加载失败分开显示。没有设备也可正常使用 |
| `GET /client-packages/{release_id}/download` | 服务端再次检查站点可见性和制品完整性，按同一文件流返回 `application/gzip`、`Content-Length` 与 `Content-Disposition: attachment`。未知、下架或不属于当前站点的标识不返回文件。缺失、校验不符时停止分发，提示刷新或联系运维 |

**交付限制**　只读发布目录仅发布一个[通用客户端包](bdw-boundary-requirements.md#download)。解压后统一进入 `client/`，不选择构建目录。不得将整个构建目录映射成静态资源。前端不能指定文件路径、远程 URL、宿主机或任意附件。不能复用旧 `/AgentDownload` 或新升级任务的受控下载地址。不要发送服务端包、全量发布清单、真实站点配置、密钥、授权值或预设探针身份。浏览器下载完成不写设备表、授权用量或升级任务。包内提供 `site.example.json`，复制到目标机包外私有目录的 `site.json` 后填写现场参数，无需填版本。

<a id="platform"></a>

## SOCAI2 拟议管理接口

以下按页面需要给出**拟议资源与读写字段**，便于前后端分工。沿用上面拟定的前缀。页面筛选字段与存储列的对照见各节。旧 Java 路径只作字段依据。平台按已校验的站点、租户和来源范围查询，若站点有多个 BDW 来源，必须先唯一确定来源，再解析 `{agent_guid}`、规则或任务编号。不能依赖 UUID 在所有库全局唯一。

| 对应页面 | 拟议资源 | 必要输入和返回 |
| --- | --- | --- |
| 列表与详情 | `GET /devices`、`GET /devices/{agent_guid}` | 列表按关键词、类别、在线状态、分页，返回当前页和总数。列表与详情均使用 `display_version`。详情返回第 2 节的资料和同一条最新心跳，不携带全量原始结果 |
| 运行信息 | `GET /devices/{agent_guid}/runtime` | 类别、起止时间、分页。返回各类资料的任务 UUID、来源、类别、接收时间、结果状态。点开后按任务 UUID 取原文。拿不到资料时区分未收到、超出保留期有据可查、查询失败 |
| 设置和目录 | `GET/PATCH /devices/{agent_guid}/settings` | 第 4、6 节字段，返回保存值和单位。数组与库中逗号分隔文本双向转换。设备类别只读，省略项不变。目录变化从第 8 节对应源告警读取 |
| 规则管理、适用规则 | `GET/POST /rules/{kind}`、`DELETE /rules/{kind}/{id}` | 类型限网络白、网络黑、文件黑。按作用域或指定探针查适用规则，新增带条件和作用域，返回实际规则 ID。删除按类型与 ID，读回结果。无单条停用按钮 |
| 模块取证 | `GET /devices/{agent_guid}/modules`、`POST /devices/{agent_guid}/investigations` | 仅返回本站该类型支持的已批准模块。提交模块 ID 数组，按模块定义核对必需的目标参数。返回每个模块的创建结果与任务 UUID。不能按提交时间猜测任务 |
| 调查记录与原文 | `GET /devices/{agent_guid}/investigations` 及其 `/{uuid}` 详情 | 来源、状态、类别、时间、分页。详情按设备和任务共同核验，返回实际结果、命中依据和明确关联。列表不返回大段原文 |
| 关联告警 | `GET /devices/{agent_guid}/alerts` | 时间范围、等级、分页，返回源摘要、取证关系、接入状态及可用的平台告警 ID。已有平台列表没有探针标识筛选，设备范围用此查询承担 |
| 实时调查 | 设备下的会话操作与状态查询 | 见 7.2。页面只根据实际会话证据展示。接口在会话能力独立联调后确定 |
| 探针升级 | 设备下的适配发行查询、创建和查询升级任务 | 见第 9 节。安装版、可升级版本、下载与确认结果分开。无升级能力时说明并禁用 |

**与平台告警合同的关系**　[现有列表与详情](../../services/api/investigation_http/external_routes/pages.py)按平台告警 ID 查详情。`GET /api/v1/socai2/alerts/{alert_id}` 保持原合同。设备页按来源关联成功后打开同一条记录。普通平台列表没有专用 `agent_guid` 筛选，不能拿全文搜索或当前一页过滤代替。若要在原告警中心新增来源或探针专用筛选参数，先按仓库约定单独核对影响并确认，首版不改原合同。

## 核对结论与证据

设备、配置、名单、普通取证及源告警复用 BDW 基础表，首装下载使用发行清单。启用在线升级时需另装升级增量。平台侧需要保存接入进度和告警标识对应关系，不能用 BDW 既有表的存在代替平台接入。旧心跳、流量、任务结果、告警、事件不搬。未增加资产同步、模块编辑、授权页面或新告警流程。

| 依据 | 已核对内容 |
| --- | --- |
| `arm-test/install-client.sh:364–403`、`install-offline.sh:336–375` | 探针标识生成及写入客户端配置。UUID 可由工具生成，缺工具时允许手填 |
| `arm-test/bdw-arm/` 下的 `schedule/src/schedule_task_http.h:396–510,547–956,1206–1213,1349–1357`、`alert_report/src/alert_report.cc:143–179`、`structure/include/http_stru.h:516–533` | 注册与完整信息上报的差异、网卡结构、心跳、定时资料、启动文件取证 |
| 同一客户端的 `schedule/src/folder.h:196–285,363–400`、`sys/confid.h:411–443,455–686`、`net_detect/net_detect.h`、`file/file_check.h` | 文本结果、目录遍历、定时器、配置更新、两类检测 |
| `bdw-svc` 工作树（HEAD `1276030`）的 `grpc/daily/DaHandler.scala`、`DaMySQLHandler.scala`、`BashrcCheck.scala` 及 `bdw_report.proto` | 探针协议、名单筛选、任务领取和结果写入、目录基线、变量检查。`DaMySQLHandler.scala` 的 715–869、990–1065、1141–1414、1737–1817、1885–1931 行为主要核对位置 |
| 现站 `bdw_prod` DDL、`/api/v3/api-docs`、`bdw_backend.jar` 和 `bdw-server.jar` | 核对表列、接口、Java 实体映射、查询关联、服务端关键 SQL 和方法。未读取现场业务记录或执行真实取证，未写入名单、修改配置或切换服务 |
