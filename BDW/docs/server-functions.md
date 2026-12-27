# BDW 服务端功能清单

适用版本为 Linux x86_64 站点监测包 `ebpf1.0.2-rc.10` 配套的 Scala HTTP 服务。rc.10 是采集和调度程序的版本。服务端 [Maven 项目](../server/pom.xml) 仍为 `bdw-server:1.0-SNAPSHOT`，交付时按制品摘要确认。本目录从 Scala 和协议源码重新打包，版本字符串不标识某一次构建。

[客户端功能](agent-functions.md) · [安装与验收](install.md) · [SOCAI 接手事项](socai-handoff.md) · [服务端工程](../server/)

## 1　职责与数据流

| 参与方 | 输入和职责 | 可核对的结果 |
| --- | --- | --- |
| 客户端 | 调度进程主动登记、拉配置、取任务、上报心跳与清单。采集进程负责实时检测及告警上报 | 本地生效的规则、上报请求、与本次标识对应的回执 |
| BDW 服务端 | 接受 HTTP 请求，处理登记授权、规则组装、调查分派及回传、目录比对、告警和事件归并 | PostgreSQL 业务记录、Redis 状态与 HTTP 回执 |
| SOCAI 后端待承接 | 维护设备配置和规则，发布手动调查，查询结果、展示在线状态、生成告警描述和对接平台事件 | 依据业务表和标识读回。当前 Scala 工程不提供这些页面或管理 API |

[HttpServer.appRoutes](../server/src/main/scala/com/bdw/http/HttpServer.scala) 在一个端口挂载 [控制器](../server/src/main/scala/com/bdw/http/controller/)。普通探针接口使用 HTTP，GET 从请求头取参数，POST 提交 JSON，按 [Protobuf 消息定义](../server/src/main/resources/protobuf/bdw_report.proto) 经 ScalaPB 转换。探活返回固定文本，文件下载返回文件流。服务端启用了请求流式接收，常规上报处理仍会读取完整正文。未提供 gRPC、HTTPS 或第二个交互终端监听端口。

[ProbeService](../server/src/main/scala/com/bdw/application/ProbeService.scala) 调用 [应用层](../server/src/main/scala/com/bdw/application/) 和 [PostgreSQL 存储层](../server/src/main/scala/com/bdw/storage/postgres/)，配合 [Redis 存储层](../server/src/main/scala/com/bdw/storage/redis/) 管理锁、事件索引、调查窗口与目录基线。发布普通调查由管理侧先创建任务记录，客户端主动轮询领取，服务端不会主动连接探针。

**编号分开使用。** `S-HTTP` 是本文路由索引，`P` 是客户端周期任务，`I` 是调查枚举，`S-SRC` 是检测来源，`S-AL` 对应告警类别。比如 P-09 负责领取任务，I-09 是内核模块检查，S-HTTP-09 接收周期进程清单，三者无同号调用关系。

## 2　HTTP 入口与回执

### 登记、资料、心跳与规则

| 编号 | HTTP 与关键函数 | 输入 | 处理和业务输出 |
| --- | --- | --- | --- |
| S-HTTP-00 | GET `/AgentPing` · `bdw_mg_AgentController` | 无 | HTTP 200，正文 `BDW_PONG`。不查授权、数据库或 Redis，不注册、不写心跳 |
| S-HTTP-01 | POST `/AgentOnBoard` · `DeviceRegistration.processAgentOnBoard` | `AgentOnBoardRequest`，含 `agent_guid, license_guid, agent_version` 和设备资料 | 在注册锁和数据库事务中核对授权、设备及绑定，返回 `AgentOnBoardResponse(agent_guid,status,code)`。登记版本来自本次调度启动 |
| S-HTTP-02 | POST `/AgentInfoReport` · `DeviceRegistration.processInfoReport` | 同一消息，资料含 `name, agent_category, agent_kernel_version, adapter_info, ip_interface_mac_pair` | 只更新已有 `0508_device` 的名称、类别、内核、网卡、状态和联系时间，版本只补空值。恰好更新一行才返回 `Online`，明确携带不同绑定授权时拒写 |
| S-HTTP-03 | POST `/AgentStatus` · `Heartbeats.addMonitorStatus` | `BdwStatus(agent_guid,uuid,time,status[])`，每项含 `name,pid,status,start_at,memory,detail,cpu` | `HeartbeatRepository.insert` 生成心跳 UUID，按探针时间写 `agent_heartbeat`，同一事务刷新设备联系时间。成功 `BdwResp.code=0` |
| S-HTTP-04 | GET `/AgentRulesDownload` · `AgentRules.queryAgentRulesByCategory` | 请求头 `query_guid,agent_guid,device_category` | `AgentRulesQueryResponse` 回显查询编号并返回三类 IOC 与设备设置。`rule_version` 为空。服务端没有收到客户端已应用该配置的回执 |

**授权与版本。** [DeviceRepository](../server/src/main/scala/com/bdw/storage/postgres/DeviceRepository.scala) 锁定 `0508_license_management` 授权行，检查 `unvalid_timestamp`、正容量以及在容量内的已用量。首次登记把设备、`agent_license_binding` 和一次额度占用一起提交，返回 `NewlyOnBoard`。同探针、同授权、有效绑定且已有占用时，即使满额也可重连，返回 `Online`。无效或过期授权、已有设备缺匹配绑定等返回 `UnValidLicense`，满额新增返回 `ErrorOnBoard`。业务拒绝也可能返回 `code=0`，必须核对标识、状态、有效绑定及用量。

调度重连只在版本非空且变化时改 `agent_version`，包括回退后的实际版本。迟到的采集资料不能覆盖已登记版本。重连和补报时，空白资料保留原列，网卡映射还将文本 `null` 视为缺失。**版本更新仅说明调度报告了该版本，不能证明两个进程均工作正常。**

**心跳与在线。** 按进程名包含 `bdw_client`、`bdw_daemon`、`bdw_sch` 分别取最后一个匹配项，写 `cle_*`、`daemon_*`、`sch_*` 三组字段，每组存 PID、名称、状态、启动时间、常驻内存和详情。未上报的组留空。表中没有 CPU 或版本列，旧 `shell_*` 列未写入，不能据此判断维护进程状态。上报失败或没有刷新对应设备时回滚。

成功登记、资料更新、心跳、规则查询以及完成处理的直接告警会刷新 `0508_device.last_online_timestamp`。探活、调查领取与回传、周期清单、目录比对、流量和下载不计。管理端按服务端时间与该毫秒值之差判断，在 3 小时内在线，满 3 小时离线。缺失、非正值或未来时间为未知，未登记另列。最近一次心跳另查 `agent_heartbeat`。

### 告警、调查、周期上报与旧下载

| 编号 | HTTP 与关键函数 | 输入 | 返回与持久化 |
| --- | --- | --- | --- |
| S-HTTP-05 | POST `/AlertReport` · `AlertProcessing.processAlert` | `AlertReport` 的 `uuid,agent_guid,timestamp,detection_source,alert_template_category,alert_level` 及分支字段 | `AlertResponse(code=0,api=0)`。先提交告警和事件，再判断是否创建四项调查，最后刷新联系时间 |
| S-HTTP-06 | GET `/InvEnumerate` · `InvestigationTasks.claimInvTasks` | 请求头 `uuid,agent_guid,ts`，其中 `uuid` 是轮询批次 | `ClientInvCommandResp`，非空批次返回原探针、批次与时间，每项含 `inv_uuid,category,para,command`。领取即转 `processing` |
| S-HTTP-07 | POST `/InvResReport` · `InvestigationTasks.finishInvTask` | `ClientInvResultResp(agent_guid,inv_uuid,category,result_raw,alert_raw)` | `ServerResponse(agent_guid,inv_uuid,code)`。按原任务写结果、时间、状态及适用的专项告警。服务端判断使用 `result_raw` |
| S-HTTP-08 | POST `/ScheduleFolderInfo` · `ScheduledReports.insertScheduleReportFolderInfo` | `uuid,agent_guid,timestamp,monitor_path,host_status,base_host_id,info[]`，每项取 `file_path,file_name,md5` | Redis 建基线或比对，差异经过滤后可产生 S-AL-04。回执为 `ScheduleTaskResponse`，请求 UUID 长度不大于 3 时改用新 UUID |
| S-HTTP-09 | POST `/ScheduleProcessList` · `insertScheduleReportProcessList` | `ProcessListInfoResp.raw_info` | 新增 `ProcessLS` 周期行。缺失、空串和全空白均拒绝 |
| S-HTTP-10 | POST `/ScheduleServiceList` · `insertScheduleReportServiceList` | `ServiceListInfoResp.raw_info` | 新增 `ServiceLS` 周期行，允许显式空串 |
| S-HTTP-11 | POST `/ScheduleTaskList` · `insertScheduleReportScheduleTaskList` | `ScheduleTaskListInfoResp.raw_info` | 新增 `ScheduleTaskLS` 周期行，允许显式空串 |
| S-HTTP-12 | POST `/ScheduleNetworkList` · `insertScheduleReportNetworkList` | `NetworkListInfoResp.raw_info` | 新增 `NetLS` 周期行，允许显式空串。不展开结构化连接数组 |
| S-HTTP-13 | POST `/ScheduleNetworkTraffic` · `insertScheduleReportNetworkTraffic` | `uuid,agent_guid,info[]`，每项 `name,tx,rx` | 按服务端时间逐网卡写 `0514_device_traffic`，整批提交，成功回显 UUID 和 0。空数组零行，重复上报可追加 |
| S-HTTP-14 | GET `/AgentDownload` · `bdw_mg_AgentDownloadController` | 旧下载请求头 `remoteUrl` | 旧路由保留，成功返回文件流，缺文件或非普通文件返回 400。未限定制品目录，也未核对任务或设备。应在接入层限制此旧路由，不用作 SOCAI 分发入口 |

**四类周期清单。** S-HTTP-09 至 12 由 `ProbeService.withInventory` 校验非空 `agent_guid,uuid`，接受采集状态 `code=0` 和历史成功值 1，缺正文均拒绝。[ScheduledReports](../server/src/main/scala/com/bdw/application/ScheduledReports.scala) 调用 `ScheduledReportRepository.insertScheduleRawInfo`，在 `0531_inv_task_all` 新建 `source=schedule,status=finished` 的独立行，正文写 `raw_res`，创建与完成时间取服务端毫秒值。成功要求回执 `code=0` 且 UUID 一致。重复编号不会覆盖首行。

**拒写与空响应。** 通用 `ReportHandler` 对解析或处理失败返回 HTTP 400、`code=3`。告警入口读正文失败对应 `api=2, code=1`。当前 [AlertReportService](../server/src/main/scala/com/bdw/http/service/AlertReportService.scala) 将解析和处理异常统一包装，[控制器](../server/src/main/scala/com/bdw/http/controller/bdw_da_AlertReportController.scala) 中的 `code=2` 分支在普通 JSON 格式错误时不会命中。实测只发送 `{`，收到 HTTP 400 和 `{"api":2,"code":3}`，没有告警入库。登记、规则查询、调查领取和目录接口存在返回默认消息的异常分支。不能只看 HTTP 200 或默认 0，尤其要核对回显标识、任务状态及实际入库。

## 3　规则下发和周期编号

[RuleRepository](../server/src/main/scala/com/bdw/storage/postgres/RuleRepository.scala) 读取规则，[AgentRules](../server/src/main/scala/com/bdw/application/AgentRules.scala) 组装整份响应。客户端校验后替换本地配置，采集端按周期复读，规则写入后可能再等约 300 秒。管理端改配置时须分别核对数据库值、下载内容和实际生效结果。

| 编号 | 函数和表 | 匹配范围与输出 |
| --- | --- | --- |
| S-RULE-01 | `readIPWhiteLists / readIPBlackLists`，`0508_ip_white_list / 0508_ip_black_list` | 合并全局、对应类别和指定探针。`net_ioc` 规则形如 `id,地址:端口_进程`。端口 0 转通配，白名单保留非空进程名，黑名单进程通配。当前查询未按 `status` 过滤 |
| S-RULE-02 | `readFileBlackLists`，`0508_file_black_list` | 全局、对应探针及类别，类别范围兼容 `group` 和 `category`。`file_ioc[]` 返回 `id,file_name,full_path,md5`。空路径或摘要转空串 |
| S-RULE-03 | `readCommandRules`，`0508_command_rule_list` | 按唯一 `id` 升序读全部规则，恢复等号，输出 `command_ioc[]` 的 `id,level#command`。等级不控制先后。客户端按下发次序首命中，下载专用判断优先 |
| S-RULE-04 | `queryAgentConfigStatus / fromQueryArrayToAgentRulesQueryResponse`，`0508_device` | 按 `agent_guid` 取 `sys_module,rc_d,bpf_on,if_name,netstat_bash_on,max_kb,max_perc` 和目录、后缀、周期。`file_check_freq` 小时转秒，`rules_update` 映射为 `rule_update`，与 `schedule_investigation` 一起由分钟转秒 |

`file_watch_list` 与 `file_check_extension` 控制客户端实时监听。`file_check_list` 指定定时目录，服务端差异后缀另看 `BDW_FOLDER_EXTENSION_INCLUDE`。设备列表字段按英文逗号拆分，NULL 与空串效果不同，空后缀项可能匹配任意文件。网络关闭时无需网卡，启用时需要真实网卡。不要依赖下发后再自动挑选。

rc.10 增强模式下，客户端识别程序类规则标记及真实程序参数，历史来源仍按文本处理。服务端只存取表达式和命中说明。此次交付的 44 条命令定义中 31 条应用了程序条件。新站初始规则已配套，存量规则变更须单独核验，不能从版本号推断规则已更新。

| 周期编号 | 调度动作和服务端去向 | 交互安装初始间隔 |
| --- | --- | --- |
| P-01 | 缓存同步占位，无请求 | 无业务上报 |
| P-02 | 下载规则 → S-HTTP-04 | 30 分钟，设备可下发 |
| P-03 | 目录基线或比对 → S-HTTP-08 | 12 小时，设备可下发 |
| P-04、P-05、P-06、P-07 | 依次对应网络、进程、计划任务、服务清单 → S-HTTP-12、09、11、10 | 各 2 小时，设备可下发。明确停用的项目不报 |
| P-08 | 网卡统计 → S-HTTP-13 | 10 分钟 |
| P-09 | 有空位时轮询调查 → S-HTTP-06，逐项回传 → S-HTTP-07 | 3 秒 |
| P-10 | 独立进程心跳 → S-HTTP-03 | 1 小时 |

## 4　告警从哪里产生

### 检测来源与类别

[AlertProcessing.processAlert](../server/src/main/scala/com/bdw/application/AlertProcessing.scala) 对直接上报的请求 UUID 取 UTF-8 字节的 MD5 十六进制串，作为 `alert.uuid`。`timestamp` 来自客户端，`detection_timestamp` 取服务端时间。`pid` 无对应告警列。**`detection_source` 决定分支，`alert_template_category` 决定直接写入的 `alert.category`**。除了命令分支识别 25 号外，没有通用的来源与模板配对检查。指定类别能入库不证明对应检测器存在。

| 编号与来源 | 分派函数及限制 |
| --- | --- |
| S-SRC-00 · `Unknown_s` | 直接上报拒绝。与模板 0 分开 |
| S-SRC-01 · `RealTimeNetwork` | `processAlertFromRealTimeNetwork`，通常写 1、2 |
| S-SRC-02 · `RealTimeCommand` | `processAlertFromRealTimeCommand`，25 走下载分支，其他走普通命令 |
| S-SRC-03 · `RealTimeFileWatching` | `processAlertFromRealTimeFileWatching`，通常写 8 |
| S-SRC-04 · `ScheduleFileCheck` | `processAlertFromScheduleFileCheck`，通常写 3 |
| S-SRC-05 · `ScheduleFolderCheck` | 直接上报拒绝，改由 S-HTTP-08 根据差异产生 4 |
| S-SRC-06 · `Investigation_1` | 直接上报拒绝，S-HTTP-07 判定命中后以 `Investigation` 写入 20–24 |

| 编号与类别 | 触发条件 | 关键字段与关联方式 |
| --- | --- | --- |
| S-AL-00 · `Unknown_t` | 模板未指定，来源可处理时可能写 0 | 没有独立检测逻辑 |
| S-AL-01 · `IOCsIPBlackList` | 客户端监测到的主动外联命中黑名单 | 写源、目标地址和端口、协议及进程名。`process_name` 也写入 `command`。IOC 和事件键取目标 IP |
| S-AL-02 · `IOCsIPOutOfWhiteList` | 受监测外联未中黑名单且未获白名单放行 | 同 1 号存储。客户端网络判断黑名单优先，服务端不重算。仅端口或进程不同不会拆事件 |
| S-AL-03 · `IOCsFile` | 客户端文件 IOC 命中，`ioc_rules_match` 为 1 文件名、2 文件名加路径、3 文件名加 MD5、4 三者齐全 | 保存 `file_name,folder_path,md5`，按类型生成 IOC，路径取 `folder_path`。其他匹配号拒绝。关联只用文件名及探针 |
| S-AL-04 · `IOCsPath` | S-HTTP-08 基线比对后有符合服务端后缀的差异 | 一次报告生成一条 `compromised`，告警号直接取本次回执 UUID。IOC 取监控路径。`detail` 数组含 `file_name,newMd5,oldMd5,kind`，区分 `new_file,mod_file,del_file`。按探针和监控路径关联 |
| S-AL-05 · `IOCsCommand` | 客户端普通规则命中，`processCommandRule` 接收 `process_name,rule_id` | 把上报的命令证据按 UTF-8 编为 Base64，写 `command` 和 IOC。按规则 ID 查 `description` 写 `detail`。按编码命令关联，不重新跑正则 |
| S-AL-06 · `BehaviorTraffic` | 仅保留协议类别 | P-08 只落流量统计，没有根据增量、速率或持续时间自动产生 6 号的逻辑 |
| S-AL-07 · `Investigation` | 仅保留协议类别 | 专项判定使用 20–24，不能将调查完成统一记成 7 号 |
| S-AL-08 · `FolderWatching` | 客户端上报符合实时监听条件的文件动作，包括移入和改名后命中 | `folder_path,file_name` 写路径和文件 IOC。`command=file_event`，固定 `watching`。不同目录同名文件可能共用事件 |
| S-AL-25 · `RemoteResourceGet` | 客户端下载专用判断提取首个有效 IP，命中白名单放行，未放行时上报 | `processRemoteResourceGet` 将命令证据编码入库，保留上报文件名。`dst_addr` 和文件名末段参与关联，地址列及 `detail` 不填。该请求不再产生一条 5 号 |

**下载示例的判定。** 同一探针下载到受监控目录，白名单外可能产生 25、2、8，命中黑名单可能产生 25、1、8。25 号同时连接 IP 和文件名两个键，三个来源可归到同一事件。仅命中白名单时仍可有文件告警。黑白同时命中时网络按黑名单报 1，命令侧因白名单放行而缺少 25，此时 1 和 8 不会只因发生在同一时间就合并。文件创建及修改可以分别留行。25 号只证明命令分支命中，不能单独证明文件下载成功。

### Redis、事件与调查抑制

A 表示当前 `agent_guid`，B 表示基准探针，P 表示监控目录。以下键均位于站点独用 Redis 逻辑库。告警行唯一性、复用事件和抑制重复调查是三个不同判断。

| 编号 | 关键函数及键 | 何时建立、更新或失效 |
| --- | --- | --- |
| S-REDIS-01 | `RegistrationLock.withLock`，`agent_board` | 每次注册以独立持有者标识执行 `SET NX EX`，30 秒过期，未取得时每 2 秒再试。结束以 Lua 核对持有者再释放。无续租或等待上限 |
| S-REDIS-02 | `AlertPersistence.withSingleKeyIncident`，JSON 键含 `agent` 和 `ip / file_name / command / file_path` 之一 | 未命中时用告警号建事件并绑定键。普通复用要先确认事件存在，再更新事件和新增告警。有效期 86400 秒，普通复用不续期 |
| S-REDIS-03 | `IncidentStore.readRemoteKeys / bindRemoteKeys`，目标 IP、可选文件名键及 `bdw:incident:keys:<事件号>` | 25 号双键均无则新建，有一侧则复用，均有且不同以 IP 事件为主，迁移文件侧全部告警并移除旧事件。文件名缺失或路径以斜杠结束只用 IP。新键和改绑的文件键设 86400 秒，反向索引迁移其他仍指向旧事件的键并保持其剩余期限 |
| S-REDIS-04 | `InvestigationWindow.onAlert`，`<A>_inv_p` | 按服务端秒计时。首次或距上次至少 60 秒才创建四个调查。窗口内跳过建单，仍刷新时间，因此持续告警会延后下一次自动调查。无 TTL。目录差异另行建单 |
| S-REDIS-05 | `FolderComparison.compare / FolderBaselineStore.saveBaseline`，`<B>:<P>_hset`、`<B>:<P>_set` | 普通设备 B=A，首次按相对路径写摘要哈希及“摘要_路径”集合。`host_status=suspicious` 时 B 取 `base_host_id`，指定基准不存在则跳过。两个基线键均无 TTL |
| S-REDIS-06 | `saveCurrent / currentOnly / baselineOnly / clearCurrent`，`<A>:<B>:<P>_set_curr` | 当前集合与基线求双向差集，查旧摘要判增改，基线独有且尚未登记的路径判删除。正常结束删除临时集合，不用本次结果覆盖原基线。临时键无 TTL，异常中断可能残留 |

**S-OPS-02 持久化。** [AlertRepository.withIncidentTransaction](../server/src/main/scala/com/bdw/storage/postgres/AlertRepository.scala) 用 PostgreSQL 事务级咨询锁按探针串行处理。`insertAlertTable` 写独立告警，`insertIncidentID / updateIncidentIDTs` 新建或更新事件并恢复活动标志，按 `alert.incident_uuid = incident.incident_uuid` 读回。同一请求 UUID 的重复插入会撞主键，不同请求即使复用事件也分别留行。Redis 在相应 SQL 成功后、数据库提交前写入，二者没有共同事务。

**S-OPS-03 自动调查。** `AlertProcessing.finishAlert` 在直接告警提交后另起事务。窗口允许时，`insertInvestigationFromAlert` 为 `NetLS, ScheduleTaskLS, ProcessLS, ServiceLS` 各建一条独立任务，四项同事务，`source=alert,status=created,alert_ids=触发告警 UUID`。建单失败可保留已提交告警。目录差异直接调用四次插入，不经过窗口，也没有四项整组回滚保证。两种路径都应查实际触发告警，不能拿同事件最新告警代替。

## 5　调查任务与结果

[InvestigationTasks](../server/src/main/scala/com/bdw/application/InvestigationTasks.scala) 管理领取、回传及判定，[InvestigationRepository](../server/src/main/scala/com/bdw/storage/postgres/InvestigationRepository.scala) 负责行锁与存储。`0531_inv_task_all.category` 存枚举名称，`0511_investigation_module.name` 用于关联定义。模块表主键、线上调查枚举、任务 UUID 含义各异。

1. **创建。** 自动任务见 S-OPS-03。手动任务由 SOCAI 后端按已选模块创建，写独立 `uuid`、探针 `agent_guid`、模块 `category`、已核对的 `para`、`source=manual`、`status=created`、`read=0` 及 `created_timestamp`。任务标识上限 96，任务表探针字段上限 64。管理侧须拒绝超长值，不能截断标识。
2. **领取。** `getClientInvTasks` 按探针筛选非 `schedule` 的 `created` 行，左连模块取 `base_64_command`，`FOR UPDATE OF t SKIP LOCKED` 最多 50 条，无固定返回顺序。`updateInvStatus` 在同一事务置 `processing`。请求批次号与每项 `inv_uuid` 不同。缺定义时命令可为空，未知名称会回落 `Udf`，不能据此放宽管理侧模块校验。
3. **回传。** `lockProcessing` 要求同探针、同任务 UUID、同枚举名称、非周期且处于 `processing`。不匹配或重复完成拒绝。`finishLocked` 保存 `raw_res`、`completed_timestamp` 和 `finished`。领取后中断或丢响应可能停留在 `processing`。完成只说明收到了材料。
4. **专项告警。** 命中时 `insertAlert` 写一条 `Investigation` 来源、`compromised` 等级的告警，事件号等于新告警 UUID。`alert.inv_id` 指向任务，`finishWithAlert` 将 `alert_res,alert_ids` 写回同一任务，三者在同一事务。该告警不再递归发起调查。未命中时 `finishWithoutAlert` 只保存结果及完成状态。

| 编号和线上类别 | 输入及判定函数 | 输出或限制 |
| --- | --- | --- |
| I-00 · `Unknown_c` | 未知类别 | 回传拒绝 |
| I-01 · `NetLS` | 网络连接 | S-INV-01，保存原文。也是自动调查项 |
| I-02 · `ScheduleTaskLS` | 计划任务 | S-INV-01，保存原文。也是自动调查项 |
| I-03 · `ProcessDetail` | 目标进程详情 | S-INV-01，保存原文 |
| I-04 · `ProcessLS` | 进程列表 | S-INV-01，保存原文。也是自动调查项 |
| I-05 · `ServiceLS` | 系统服务列表 | S-INV-01，保存原文。也是自动调查项 |
| I-06 · `ServiceDetail` | 指定服务详情 | S-INV-01，保存原文 |
| I-07 · `CheckSupProcess` | `getCheckSupProcessAlertAttry` 解析客户端筛选的原始套接字进程材料。全文至少 10 字符。取进程名、正整数 PID 和最后一列，行尾为右圆括号时取倒数第二列 | S-AL-20。按三项去重后汇总有效行，不重新查套接字。坏行跳过 |
| I-08 · `CheckBracketedProcess` | `getBracketedProcessAlertAttry` 要求正整数 PID、第三列 RSS 有限且大于 0，第四列同时含左右方括号。只在后续参数出现括号不算 | S-AL-21。按 PID 和第四列去重，坏行不阻断后续有效行 |
| I-09 · `CheckKernelModule` | `getKernelModuleAlertAttry` 取 `####` 前材料，按 `----` 分为参考、模块名和标识三段。参考单行且长于 30 字符，名称不重复，逐项标识完整且数量一致。按十六进制标识去冒号并统一大小写比较 | S-AL-22。汇总差异模块。缺参考、只有清单或任一项无效则不比较。未核验签名真实性 |
| I-10 · `CheckKernelSyms` | `getKernelSysCallAlertAttry` 仅解析单独的 `--raw--` 行之前的候选，按完整行去重，取第三列与 `kernel-symbols.txt` 区分大小写整名比较 | S-AL-23。汇总完整命中行。没有分段且达到 80000 个 UTF-8 字节时，舍弃未结束的尾行。资源异常会报错 |
| I-11 · `CheckBashrc` | `BashrcCheck.checkEnv` 逐行处理启动配置，去掉开头的 `export` 和值两端引号，按首个等号拆分，同名取后值。变量名精确匹配，正则匹配完整值 | S-AL-24。原因、变量、行和建议组成的文本长于 10 字符才写告警，不执行配置内容 |
| I-12 · `RemoteClient` | 历史实时会话，S-INV-02 | 监测包禁用。不根据任务已领取推断会话成功 |
| I-13 · `AgentUpdate` | 历史更新分支，S-INV-02 | 不等于新版升级任务，不能证明切换成功。监测包不开在线升级 |
| I-14 · `Udf` | 旧自定义类别，S-INV-02 | 无专项判定，适用的普通回传只保存原文。当前无新的管理发布入口 |
| I-15 · `ServerTransfer` | 服务端枚举保留，S-INV-02 | 无对应的客户端执行分支，不用作重启或维护编号 |

S-INV-01 对应通用材料保存，S-INV-02 表示特殊或保留类别在服务端的默认处理边界，不承诺客户端有对应的普通回传。专项函数见 [InvestigationChecks](../server/src/main/scala/com/bdw/application/InvestigationChecks.scala) 与 [BashrcCheck](../server/src/main/scala/com/bdw/application/BashrcCheck.scala)。20–24 是服务端判定后赋的库内类别，不需要增加探针直接上报的 `AlertTemplate` 枚举。没有告警时要区分符合条件但无差异、没有可比材料和任务未完成。

## 6　部署、配置和数据保留

**S-OPS-01 启动。** 监测包只连接服务端的一个 HTTP 端口。部署侧使用已有 PostgreSQL、Redis 和外部网络，按 [Compose](../server/deploy/compose.yaml) 启动一个 `app`。参数从 [环境模板](../server/deploy/.env.example) 复制到站点私有文件，实际读取项见 [BConfig](../server/src/main/scala/com/bdw/config/BConfig.scala)。`BashrcCheck.verifyRules` 和 `PostgresPool.verifySchema` 在开放 HTTP 前运行，启动检查只覆盖部分表，不能替代业务读回。

| 配置 | 含义及影响 |
| --- | --- |
| `BDW_PROJECT, BDW_NETWORK, JAVA_IMAGE, LISTEN_IP, BDW_HTTP_PORT` | 应用独立项目名、既有网络、Java 11 镜像及客户端可达的受控 HTTP 入口。仅在受控管理网使用 |
| `PG_HOST, PG_PORT, PG_DATABASE, PG_SSLMODE, PG_SCHEMA, PG_USER, PG_PASSWORD` | Compose 组装 `PG_JDBC_URL`，模式名和账号分开传入。独用模式不得选 `public` 或 `socai2`。`PG_MAX_CONNECTIONS, PG_WAIT_MS, PG_CONNECT_MS` 控制池容量及超时 |
| `REDIS_ADDR, REDIS_PORT, REDIS_PASSWORD, REDIS_DATABASE` | 连接 Redis，使用独立逻辑库。已有基线和事件键需要保留，迁移关系表不会自动迁移 Redis 状态 |
| `BDW_FOLDER_EXTENSION_INCLUDE` | S-AL-04 按完整路径末尾区分大小写匹配，多个后缀用英文逗号分隔，避免出现空项。与实时目录后缀、文件黑名单相互独立。旧 `file_extension_exclude` 表的读取函数未接入当前判断 |
| `BDW_ENV_RULES` | Compose 在容器内固定为 `/srv/command.json`，部署时提供所挂载的文件。文件为非空数组，每项含 `dangerousKeys,valueCheck,reason,suggestion`。缺文件、无规则或规则非法可阻止启动。供 I-11 使用，与命令行 IOC 规则不同 |

**新站模式。** [基础模板](../server/db/001_bdw.sql.in) 经构建机生成交付用 `001_bdw.sql`，再单独应用[绑定增量](../server/db/agent-registration-binding.sql)。已有模式按实际结构只补缺项。不要用源模板、测试夹具或历史导出直接重建运行库。

| 用途 | 表及初始状态 |
| --- | --- |
| 6 组初值 | `0508_file_black_list`、`0508_command_rule_list`、`0511_investigation_module`、`alert_template` 使用本站确认的定义。`0508_ip_black_list` 和 `0508_license_management` 使用本站初值 |
| 9 张基础空表 | `0508_ip_white_list`、`0508_device`、`agent_heartbeat`、`0514_device_traffic`、`0531_inv_task_all`、`alert`、`incident`、`t_agent`、`t_attachment` |
| 1 张独立绑定表 | `agent_license_binding`，以 `agent_guid` 为主键，记录对应授权、绑定和撤销时间。新站首装为空，存量站按既有占用核对 |

**独立的保留期任务。** [配置](../server/deploy/retention/config.sql)和[例程](../server/deploy/retention/routines.sql)单独部署，默认启动应用不会安排删除。无 `pg_cron` 时可用宿主机每周调用，先预览，单项月数设 0 即关闭。排除告警、事件、手动、告警触发及在办的调查。

| 编号 | 函数 | 筛选与结果 |
| --- | --- | --- |
| S-OPS-04 | `bdw_retention_cutoff / bdw_purge_schedule` | 按 UTC 自然月求截止点，仅选严格早于截止且至少 13 位的正毫秒时间，按批提交 |
| S-OPS-05 | `bdw_expired_schedule_ids` | 按 `completed_timestamp` 保留四类已完成周期清单 6 个月，排除有告警结果、告警引用或被 `alert.inv_id` 引用者 |
| S-OPS-06 | `bdw_expired_traffic_ids` | 按服务端 `timestamp` 保留网卡统计 6 个月，保留设备资料 |
| S-OPS-07 | `bdw_expired_heartbeat_ids` | 按探针 `timestamp` 保留心跳 1 个月，不改设备最后联系时间，注意探针时钟偏差 |

## 7　管理边界与未启用项

| 编号 | Scala 当前职责 | SOCAI 待接手或未启用项 |
| --- | --- | --- |
| S-OPS-08 | 注册、查询与下发配置、调查领取和结果保存 | 管理设备列表、配置、规则、授权与模块，按联系时间展示状态，创建及查询手动任务。`agent_guid` 标识一次客户端安装，不能替代 SOCAI `assets.id` |
| S-OPS-09 | 保存告警证据及 BDW 内部事件号，不按模板渲染文案 | 管理端按 `alert.category = alert_template.id` 取标题、`desc` 和 `command_encoded`，按字段与编码标记处理证据。按探针及事件号查成员。平台接收、平台事件与 Case 需独立关联。旧 Java 账号、角色、外发和会话管理不在本交付内 |
| S-OPS-10 | 保留旧下载和受配置控制的升级模块，`t_agent` 及 `t_attachment` 只保留空结构 | 首装文件分发、升级任务创建和进度查询属于管理侧。监测包禁用终端，不接收在线升级。保留源码和数据库结构不代表已启用 |

**U 系列仅用于与既有设计对照。** [AgentUpdateController](../server/src/main/scala/com/bdw/http/controller/AgentUpdateController.scala) 在没有指定升级密钥文件时不挂载升级路由。显式指定却无法通过配置校验会阻止启动。监测包未部署这套流程，没有新增维护会话编号，也不能把 `/AgentOnBoard` 或 `/AgentStatus` 当作升级成功回执。

| 编号 | 功能及输入输出 |
| --- | --- |
| U-01、U-07 | 管理端拟按探针、包、请求编号创建任务，按独立 `task_id` 查询阶段与版本。当前 Scala 不提供管理创建和查询 HTTP |
| U-02 | POST `/AgentUpdate/claim`，`AgentUpdateRepository.claim` 核对 `agent_guid,protocol,platform,arch,running_version,instances` 及签名时效，领取至多一个任务，无任务为 204 |
| U-03 | GET `/AgentUpdate/{task_id}/package`，`AgentPackageController` 核对任务与安装身份，另需配置包目录，返回关联制品 |
| U-04、U-05 | 客户端维护程序负责暂停新任务、收尾、切换、就绪确认及失败回退。服务端不直接重启客户端进程 |
| U-06 | POST `/AgentUpdate/{task_id}/report`，`AgentUpdateRepository.recordUpdate` 按 `seq,stage,package_id,running_version,components,error_code` 记录回执，返回任务号、已确认序号和状态 |

<a id="checks"></a>
## 8　如何验证一条业务链

[接口测试 H01–H05](examples/README.md#http)提供探活、心跳、取规则、上报服务清单和错误报文的请求、回执与读库方法。[数据库用例 B01–B06](examples/README.md#cases)展示管理端需要读写的字段及对应页面结果。

优先按 `agent_guid`、本轮开始时间、告警 UUID、事件号和任务 UUID 核对。两份 SQL 只用于读回，不会触发采集。按现场实际模式替换表前缀。

| 目标 | 验收动作和判定 |
| --- | --- |
| 登记与复连 | 用[登记及周期查询](../server/db/acceptance.sql)核对 `registered`、`has_active_binding` 及启动后新心跳。核对设备版本和实际进程 PID，同一安装重启不再次扣量。返回四行仅代表预设的四个检查位置 |
| 实际规则与检测 | 对照数据库规则、客户端下载和实际命中。对程序类规则分别检查真实程序和只包含程序名的参数。网络流量统计与网络 IOC 告警分别查询 |
| 告警归并 | 按本次探针、时间和目标确认各条独立告警，再对照 `incident_uuid` 及未删除事件。核对缺少 25 号时的白名单对照，不能只按时间判断关联 |
| 自动调查 | 用[触发告警及调查查询](../server/db/acceptance-chain.sql)填直接触发的告警号和探针。逐类核对 `source=alert`、四个任务 UUID、`finished`、时间顺序以及材料长度和内容。无法用同名 `source=schedule` 行代替 |
| 专项调查 | 先确认领取时的任务和对应模块，再按同一 `inv_uuid` 读回原文。命中时双向核对 `alert_ids`、`alert.inv_id` 与独立事件，未命中时核对材料是否足够判断 |

**证据范围。** 前期在原站核对过真实下载、自动调查、实际程序命中和重复告警。也曾以离线监测包在隔离环境核对首装、登记、心跳、命令告警、停启及卸载，并以相同采集、调度和 JAR 复验了下载、黑白名单、文件关联与四项调查。7–11 号判定曾使用受控材料分项验证。当轮没有逐条在原站重跑全部模板，亦未启用在线升级或实时终端。

**已知限制。** 前期隔离审计发现空目录首次建档可能漏报首个新增文件，目录调查可能只写入部分任务，两个探针重复请求编号可能冲突，倒序告警可能使事件首末时间不能覆盖全部成员。另有 Redis 选错逻辑库时借用连接未归还的记录。部署时核对逻辑库和真实读写，判定时查各条告警、任务与实际材料。后续的客户端切换和命令规则更新不构成这些服务端问题已修复的证据。
