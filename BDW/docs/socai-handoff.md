# SOCAI 边界管理开发交接

平台先按[首批职责与验收](../../docs/integration/backend-handoff-20261230/boundary.md)对照[5 个拟议查询](../../docs/integration/backend-handoff-20261230/boundary-p0.proposed.openapi.json)。本页说明采集端数据与身份关系。新增告警通过后台任务接入，在取得调查服务回执并核实映射后才提供平台告警跳转。设置、名单及设备取证分后续批次联验。

**适用范围为 rc.10 离线监测包。** BDW 已提供客户端、Scala HTTP 服务、PostgreSQL 存储和 Redis 关联。SOCAI 需要接手原 Java 管理端中用得到的查询、设置、名单、普通模块调查、告警接入及首装包分发。本文中的平台资源是开发约定，尚未交付页面、管理 API、下载站或平台告警消费程序。监测包禁用实时终端，不允许在线升级。两项均不开放提交入口。

[测试用例与页面预期](examples/README.md) · [可运行的数据库示例](examples/boundary.sql) · [安装](install.md) · [客户端功能](agent-functions.md) · [服务端功能](server-functions.md) · [告警模板](#templates) · [事件与调查联查](#relations) · [验收](#acceptance)

## 1. 数据流和身份

| 环节 | 负责方 | 交接边界 |
| --- | --- | --- |
| 注册、心跳、采集、取配置、领任务、回传 | 客户端主动请求 BDW 服务端 | 沿用探针 HTTP 协议。SOCAI 不代探针发请求，尤其不能用取规则接口给页面做预览 |
| 授权扣量、检测、目录基线、事件归并、自动调查 | BDW 服务端 | 写入专用 PostgreSQL 模式。Redis 保存基线、事件键和调查判断时间，管理页无需直接访问 Redis |
| 设备、规则和调查页面 | SOCAI 前端与业务后端 | 浏览器只调用平台。后端内部适配模块按已配置的来源连接 BDW 库，读业务记录，仅写下文明确的设置、名单和手动任务 |
| 统一告警中心 | SOCAI 接入与 Fusion | 只接入新增源告警，回执映射到平台告警。办理状态、平台事件和 Case 沿用现有流程 |

在平台数据源配置中绑定租户、站点、稳定来源实例、连接及模式。以下 SQL 以 `bdw` 为模式示意，实际模式来自受控配置，查询值使用绑定参数。数字开头的表名须加双引号。BDW 表本身没有平台租户列，不能把同一个未隔离的数据范围映射给多个租户。列表、详情、写入和读回必须先唯一确定来源，不能在多个库中按标识试查。接入测试只读。平台接入停用、连接失败、设备离线分别展示。

新站按 [15 张基础表的结构模板](../server/db/001_bdw.sql.in)生成安装用 SQL，另执行[注册绑定增量](../server/db/agent-registration-binding.sql)。基础表中预置命令规则、文件黑名单、调查模块、告警模板、全局网络黑名单和授权。白名单及设备、运行记录留空。`t_agent` 和 `t_attachment` 保留空结构，首装分发不依赖这两张表。既有库先核对结构与绑定，禁止为接入重跑初始化。

| 对象 | 身份与关系 |
| --- | --- |
| 边界设备 | 被监测的防火墙、IPS 等机器。当前列表按每次安装的注册记录展示，允许同名、多网卡和重装后的多条记录 |
| 探针 | 安装时生成 `agent_guid`，注册后对应 `"0508_device".agent_guid`。旧接口的设备 ID、三张名单的 `device_id` 均指向它。重启沿用，重新安装可能变化，不自动转移名单、基线和历史 |
| 资产 | SOCAI 原有 `assets.id`。仅有明确对应关系时提供资产跳转。不得以探针标识、地址、MAC 或主机名自动合并 |
| 授权 | 按 `agent_license_binding.agent_guid` 查当前安装，`revoked_at IS NULL` 表示分配关系未撤销。服务端按 `license_guid` 在 `0508_license_management` 另查 `unvalid_timestamp, license_capacity, license_consumption`。首次注册扣量，有效绑定重连不重复扣量。下载、卸载都不调整授权。页面不返回授权原值 |
| 调查、告警、事件 | 任务 `"0531_inv_task_all".uuid`、源告警 `alert.uuid`、源事件 `incident.incident_uuid` 各有含义。平台告警 ID、平台事件 ID、Case ID 分开保留，不能互代 |

## 2. 页面与平台资源

边界管理只设「边界设备」「规则管理」两个导航入口。列表工具栏和首次空状态共用「下载客户端」子页。已注册探针的资料、运行信息、设置、取证和告警放在设备详情。查询失败保留错误提示，筛选无结果提供清除筛选，只有确实未注册时才引导首次安装。

下表省略拟定前缀 `/api/v1/socai2/boundary`。分页沿用平台现有约定，先限定来源、对象及筛选条件，再算总数和分页。接口按业务用途接入平台，调查核心不反向依赖边界页面。

| 页面 | 拟议请求 | 输入和返回 |
| --- | --- | --- |
| 边界设备 | `GET /devices` | 名称或探针标识关键词、类型、在线状态、分页。返回总数和当前页的标识、名称、类型、网卡地址、中性版本、联系时间和在线状态 |
| 概况与心跳 | `GET /devices/{agent_guid}` | 同一安装的注册资料、最近一条心跳及采集、调度两个进程的资源信息 |
| 运行信息 | `GET /devices/{agent_guid}/runtime` | 类别、时间范围、分页。返回清单的 UUID、类别、来源、接收时间、状态及内容是否可用。原文按任务详情取 |
| 探针设置 | `GET`、`PATCH /devices/{agent_guid}/settings` | 下节可写字段及单位。只改提交项，返回重新读取的保存值 |
| 规则管理与设备适用规则 | `GET`、`POST /rules/{kind}`，`DELETE /rules/{kind}/{id}` | 类型仅网络白、网络黑、文件黑。按范围或探针查询。新增返回实际规则 ID，删除后读回。设备详情只读 |
| 模块选择与创建 | `GET /devices/{agent_guid}/modules`，`POST /devices/{agent_guid}/investigations` | 列适用模块。传模块 ID 数组和模块要求的目标参数，逐项返回创建结果及任务 UUID |
| 调查列表与详情 | `GET /devices/{agent_guid}/investigations`，同路径追加 `/{uuid}` | 按来源、类别、状态、时间分页。详情核对探针和 UUID，按权限展示原文、判断依据和已证实的告警关系 |
| 关联告警 | `GET /devices/{agent_guid}/alerts` | 时间范围、等级、分页。返回每条源告警的标题、说明、时间、对象、事件和取证关系、接入状态及已确认的平台告警 ID |
| 首装包 | `GET /client-packages`，`GET /client-packages/{release_id}/download` | 无需探针标识。返回当前授权范围的发行信息或对应文件流 |

设备列表按来源查询，不在浏览器用当前页数据二次筛选。设备页的已接入告警打开既有 `GET /api/v1/socai2/alerts/{alert_id}` 对应详情。未确认平台 ID 时保留源告警和接入状态，无可用跳转。当前 `GET /api/v1/socai2/alerts` 没有探针标识、来源、资产或事件类型专用筛选参数，不能用 `q` 或当前页二次筛选代替。关联告警列表先按探针查源库，再用已有映射打开平台详情。详见[用例 P01](examples/README.md#platform)。

**后端核对顺序。** 先按下表选取测试目标。数据库用例会打印对应的查询结果，不需要等待边界管理 API 开发完成。

| 需求位置 | 功能 | 测试用例 |
| --- | --- | --- |
| 第 3 节 | 设备、心跳和周期清单 | [B01、H02、H04](examples/README.md) |
| 第 4 节 | 保存设置、名单增删、规则下发 | [B02、B03](examples/README.md#writes) 和 [H03](examples/README.md#http) |
| 第 5 节 | 发布无参调查、按任务读回、区分周期记录 | [B04](examples/README.md#writes) |
| 第 6–8 节 | 模板展示、同事件成员、直接调查和平台跳转 | [B05、B06](examples/README.md#cases) 和 [P01](examples/README.md#platform) |

## 3. 设备、在线与周期清单

**在线用最后联系时间，健康状况看最近一次实际采样。** 列表、筛选、统计、详情使用同一平台服务端时刻。按 Unix 毫秒计算，间隔满 3 小时离线。未注册单独判断。旧设备表 `status` 可能滞后，无需搬运旧 Java 定时刷新逻辑。

```sql
-- $1 为本次查询的统一 now_ms，$2 为站点窗口毫秒值，当前为 10800000。
SELECT d.agent_guid, d.name, d.category, d.agent_version, d.last_online_timestamp,
       CASE WHEN d.last_online_timestamp IS NULL OR d.last_online_timestamp <= 0
                  OR d.last_online_timestamp > $1 THEN 'unknown'
            WHEN $1 - d.last_online_timestamp >= $2 THEN 'offline'
            ELSE 'online' END AS contact_status
FROM bdw."0508_device" d;
```

更新联系时间的五条路径分别为注册或重连通过的 `/AgentOnBoard`、已注册资料修改成功的 `/AgentInfoReport`、与设备更新时间一起提交的 `/AgentStatus`、正常处理取规则的 `/AgentRulesDownload`、完成支持来源处理后刷新设备的 `/AlertReport`。地址预检 `/AgentPing`、领取和回传调查、清单、目录比对、流量上报都不算。源告警可能先于联系时间更新提交。取规则成功也无法证明应用成功。

| 详情区 | 查询与解释 |
| --- | --- |
| 概况 | 从 `0508_device` 取 `deploy_timestamp`（在该库首次注册）、`name`、`category`、`kernel_version`、`adapter_info`、`mac_address`。网卡简报最多四张，配对信息按网卡名下的 `ip_addr/mac_addr` 读取。兼容缺项、旧文本和无效 JSON。监控口不能推定为管理口，内核版本不能代替固件，厂商、型号和资料采集时间须有独立依据 |
| 心跳 | 限定 `agent_heartbeat.agent_guid`，按 `"timestamp" DESC NULLS LAST, uuid DESC` 取同一行的 `cle_*`、`sch_*`。时间取自探针，`date_time` 由同一毫秒值生成并截到秒。读取 `pid/comm/state/start_time/rss/detail`。RSS 单位 KiB，启动时间是本地文本。`cpu_lifetime_pct` 在详情文本中，表示生存期平均、单核 100%，可高于 100%。缺值或 unknown 不补零。旧 `daemon_*` 不代表维护进程 |
| 网卡流量 | `"0514_device_traffic"` 按 `agent_guid, adapter_name` 读 `tx, rx, "timestamp"`。它提供收发统计，不能推定单条连接、进程或流量异常告警 |
| 四类周期清单 | `"0531_inv_task_all"` 限定 `agent_guid`、`source='schedule'`，按 `category` 分组后各取最近两条，顺序为 `created_timestamp DESC, id DESC`。时间为服务端接收时间。保留 `uuid,status,completed_timestamp,raw_res`，历史与最近一次分别查 |

清单类别为 `ProcessLS`（进程）、`NetLS`（连接）、`ServiceLS`（服务）、`ScheduleTaskLS`（计划任务）。结果是文本，稳定可解析的字段才拆列。未收到、处理中、完成但正文缺失、明确为空、有内容分别表示。进程正文全空无效，其余三类允许明确查空。服务启用状态与当前运行状态分开。环境配置取证另查 `CheckBashrc`。随服务端包的 [acceptance.sql](../server/db/acceptance.sql) 按四类预置返回位置，即使设备未注册也可能返回四行，须检查每行状态、编号和实际内容。

## 4. 设置与名单

写入前按来源及 `agent_guid` 读取原设备，合并提交项校验，只更新指定列并核对影响行数。省略保持原值，显式清空单独处理。注册资料、授权、版本、设备类别、最后联系时间和未开放设置不接受页面改写。

| `0508_device` 可写列 | 存储和下发 |
| --- | --- |
| `bpf_on, if_name, netstat_bash_on` | 开关存 `on/off`，网络和进程关联默认关。网络启用时指定一张有效网卡，库内为单个名称，关闭允许留空。网卡摘要可能不完整，实际可用性由探针核验 |
| `rules_update` | 分钟，默认 30，平台输入 1–120。服务端换为秒下发 `rule_update` |
| `schedule_investigation` | 分钟，默认 120，换为秒控制四类周期清单。与手动调查领取无关 |
| `file_check_freq` | 小时，默认 12，换为秒控制目录基线比对 |
| `file_watch_list, file_check_list, file_check_extension` | 分别为实时监听目录、基线目录、实时后缀。页面数组与英文逗号分隔文本转换。校验空元素和分隔符，显式清空列表写 SQL NULL，对应下发空集合。后缀列表含空串可能放行所有非空名称 |
| `sys_module, rc_d` | 系统模块检查目录、启动配置及计划任务取证目录 |

**保存示例 B02。** 假设只改规则周期、基线周期和后缀，其他列保持原值。以下为后端参数化 SQL，`$1` 至 `$4` 依次绑定 45、12、`conf,ini` 和已核准的探针标识。应用层先校验数组再拼接。核对恰好返回一行，事务提交后按同一标识重读，保存值与预期一致才提示「已保存」。未匹配设备时不插入注册行。

```sql
UPDATE bdw."0508_device"
SET rules_update = $1, file_check_freq = $2, file_check_extension = $3
WHERE agent_guid = $4
RETURNING agent_guid, rules_update, file_check_freq, file_check_extension;
```

三列周期在现有库中均限制到最大 127，规则刷新另受平台 120 分钟限制。不要把秒直接写入这些列。目录列表拼接后各限 2048 字符，实时后缀串和网卡名各限 256，模块与启动目录各限 255。入库长度与目标机能否识别需分别核对，超出列长不截断写入。

心跳 3600 秒、网卡流量 600 秒、调查领取 3 秒是安装预设，当前规则接口不下发这三项。已有安装按实际配置核对。BDW 读取规则时下发完整适用集合。调度写入后采集进程可能再等约 300 秒复读，未提供每版应用回执。平台写库读回只能显示「已保存」。不得用在线、`rule_version` 空串或设置保存时间显示「已生效」。

| 名单表 | 条件字段 | 判定 |
| --- | --- | --- |
| `0508_ip_white_list` | 必填 `address`，可选 `port, process_name` | 网络分支的端口 0 通配，进程留空通配。普通进程名对程序首项的文件名，完整路径对程序首项全路径。未知进程不能证明符合具体进程条件 |
| `0508_ip_black_list` | 必填 `address`，可选 `port` | 端口 0 通配，无进程条件。网络先查黑，命中报 1。未中黑再查白，未中白报 2。白名单为空需提示所有受检且未中黑的主动外联都会进入 2 号判断 |
| `0508_file_black_list` | 必填 `file_name`，可选所在目录 `file_path` 和 `md5` | 指定目录时拼文件名。未指定时在基线目录和监听目录依次查找，不递归。指定摘要时还须匹配，不能仅填摘要。与实时后缀过滤独立 |

三表均以 `id` 标识行，保留 `created_timestamp`。新增作用域取 `scope=global`、`category` 配 `category`、`device` 配 `device_id=agent_guid`。多选目标逐行对应。设备适用集合取三者并集，文件表兼读旧 `group` 类型范围。下载查询未统一按 `status` 过滤，首期不加停用按钮。删除时核对来源、表种类及 ID。命令规则 `0508_command_rule_list` 和服务端环境规则 `command.json` 保留原用途，本期不提供编辑器。

**名单示例 B03。** 新增仅限单台探针的文件名单时，将选中的安装标识绑定到 `$1`，文件名、目录、可选摘要和服务端毫秒时间依次绑定到 `$2…$5`。返回的 `id` 用于同一来源的读回和删除。下面第二条语句独立绑定探针和规则 ID。规则不属于该探针时返回零行。

```sql
INSERT INTO bdw."0508_file_black_list"
       (scope, device_id, file_name, file_path, md5, created_timestamp)
SELECT 'device', d.agent_guid, $2, $3, $4, $5
FROM bdw."0508_device" d WHERE d.agent_guid = $1
RETURNING id, scope, device_id, file_name, file_path, md5;

SELECT id, file_name, file_path, md5 FROM bdw."0508_file_black_list"
WHERE scope = 'device' AND device_id = $1 AND id = $2;
```

**目录变化有两条路径。** 实时监听的文件名按后缀区分大小写。移入和改名按目标名称的创建处理，与同一目录、名称和动作的创建在同一 5 分钟固定时间段内去重，修改、删除分开。定时目录比对用服务端 `BDW_FOLDER_EXTENSION_INCLUDE`，普通基线保存在 Redis，差异见 4 号告警。最近变化时间可以从告警取得。无告警时既不能判定首次基线已建，也不能证明最近一次比对成功或启动项正常。

## 5. 发布并读回普通手动调查

1. 查询 `"0511_investigation_module"`，按目标设备类别、模块 `scope`、已批准范围及定义完整性筛选。返回 `id,name,description,category,introduction` 和必要的目标参数说明。执行定义保留在服务端。仅允许下表中的本站可用模块，未知名称、缺定义和越界参数均拒绝。
2. 提交时按来源重查设备与模块。模块主键用于选择，任务 `category` 写模块 `name`。模块分组 `category`、调查枚举值、定时任务号、告警模板号不能相互替换。领取时服务端按任务类别联查模块名，定义若在等待期间变更，不能声称执行的一定是提交时的定义。
3. 每项生成独立 UUID，提交后返回对应模块及任务 UUID。状态不明先按该 UUID 核实，避免重复发布。未提交的项目明确返回失败。列表按来源区分手动、周期与告警触发，展开按同源、同探针、同 UUID 查询。

| 调查编号 | 模块名称 | 输出与限制 |
| --- | --- | --- |
| 1、2、4、5 | `NetLS`、`ScheduleTaskLS`、`ProcessLS`、`ServiceLS` | 分别返回网络、计划任务、进程、服务原文。与同名周期行独立 |
| 3、6 | `ProcessDetail`、`ServiceDetail` | 仅按模块定义接受对应目标。目标或参数约束未确认时不开放 |
| 7–11 | `CheckSupProcess`、`CheckBracketedProcess`、`CheckKernelModule`、`CheckKernelSyms`、`CheckBashrc` | 保存原文，命中时分别生成 20–24 号告警。没有告警也可能是采集材料缺失 |

| 新建 `0531_inv_task_all` 行 | 写入责任 |
| --- | --- |
| `id, uuid, agent_guid` | 主键自增，UUID 逐项唯一且最长 96 字符，任务表探针标识最长 64 字符，超过时拒绝，不能截断 |
| `category, source, status, created_timestamp` | 对应模块名、`manual`、`created`、服务端 Unix 毫秒 |
| `para, read` | 经模块定义校验的目标参数最长 256 字符，无参为空串，初始未读为 0 |
| `completed_timestamp, raw_res, alert_res, alert_ids` | 新建时留空，后续由 BDW 回传流程填写 |

**手动调查示例 B04。** 选择测试模块 501 时，先从已批准范围确认它对应无参 `ServiceLS`。写入和读回示例见[临时表脚本](examples/boundary.sql)的 B04。以下详情查询分别绑定探针标识、创建时返回的任务 UUID 和预期模块名。不要用最近完成的一条同名清单替代当前任务。

```sql
SELECT uuid, category, source, status, created_timestamp, completed_timestamp, raw_res
FROM bdw."0531_inv_task_all"
WHERE agent_guid = $1 AND uuid = $2 AND category = $3 AND source = 'manual';
```

同一探针有一条完成的周期清单和一条刚创建的手动调查时，运行信息展示周期结果，手动调查页显示「待领取」，任务原文为空。错探针或错来源应查不到该手动任务。模块的 `scope` 没有在建表模板中定义固定取值，不能直接套用名单的范围枚举。

探针有空位时主动调用 `GET /InvEnumerate`。服务端锁定当前探针的非周期待领行，一批最多 50 项，同事务改为 `processing`。响应内每项 `inv_uuid` 对应任务 UUID，批次号不能用于查详情。离线或繁忙时可能等待，领取响应丢失可能停在处理中，平台不得自行改成完成。

回传 `POST /InvResReport` 必须匹配探针、任务、类别、非周期来源和处理中状态。服务端更新同一行的 `raw_res, completed_timestamp, status='finished'`，专项命中还会写 `alert_res, alert_ids` 及告警、事件。重复或错配回传拒绝。页面将「已收到结果」、原文为空、明确报错、实际命中分开显示。仅凭 `finished` 不能宣告取证完整。敏感配置和命令按平台已有权限受控展示，列表不携带长原文。

<a id="templates"></a>
## 6. 源告警标题与描述

**由后端生成纯文本，前端只转义展示。** 数字 `alert.category` 关联 `alert_template.id`，模板的 `category` 才是标题。用左联保留缺模板的记录。下例用于探针详情，批量接入按来源读取，保留没有设备资料的异常项。

```sql
SELECT a.uuid, a.agent_guid, a.category AS template_id, a.alert_level,
       a.detection_source, a."timestamp", a.detection_timestamp,
       a.src_address, a.src_port, a.dst_address, a.dst_port, a.protocol,
       a.process_name, a.folder_path, a.file_name, a.md5, a.command,
       a.detail, a.ioc, a.inv_id, a.incident_uuid,
       t.id AS matched_id, t.category AS title, t."desc" AS pattern, t.command_encoded
FROM bdw.alert a
LEFT JOIN bdw.alert_template t ON t.id = a.category
WHERE a.agent_guid = $1 AND a.uuid = $2;
```

1. 核对 `matched_id = template_id`，标题取 `title`。正文只解析当时取得的 `pattern`，保持原顺序与标点。下表列出变量名，模板形态为 `{变量名}`。`{src_addr}`、`{dst_addr}` 分别取 `src_address`、`dst_address`，其余七项取同名列。
2. 仅在模板引用 `command` 且 `command_encoded=1` 时，将非空命令按标准 Base64 严格解码一次，再严格读取 UTF-8。当前对应 5、25。标记为 0 时原样使用。不要解码 `detail`、调查原文或整段模板。扫描模板一次，替换值中的花括号、反斜线和 HTML 字符按文字保留。
3. 引用字段为 NULL 或空串时，展示为「未提供」并在后台记录缺失列名，保留有效的 0。模板缺失、标题或正文缺失、括号错误、未知占位符、编码标记未知或解码失败，记录源标识和失败原因，保留原件待处理，不标为接入成功。不要用当前名单、规则说明或模型补写旧证据。
4. 保存本次采用的源字段与模板四列 `id, category, desc, command_encoded` 供追溯。源表只有当前模板，无法保证首次接入前的历史版本。下表用于核对覆盖面，实际显示文案每次按对应模板取得。

| ID | 模板标题 | 正文变量，按出现顺序 | 业务含义 |
| --- | --- | --- | --- |
| 1 | `IOCsIPBlackList` | `src_addr, src_port, dst_addr, dst_port` | 主动外联命中黑名单，展示告警时的实际端口 |
| 2 | `IOCsIPOutOfWhiteList` | `src_addr, src_port, dst_addr, dst_port` | 非黑名单且白名单外，保留本模板文案 |
| 3 | `IOCsFile` | `folder_path, file_name, md5` | 文件名单命中，匹配条件以 `ioc` 记录为准 |
| 4 | `IOCsPath` | `folder_path, detail` | 目录差异。正文保留明细，详情另读数组 `file_name, kind, oldMd5, newMd5`。类型为 `new_file/del_file/mod_file`。顶层文件名可空 |
| 5 | `IOCsCommand` | `command, detail` | 解码后的命令和写入时的规则说明。缺说明时如实展示 |
| 6 | `BehaviorTraffic` | 无 | 固定正文，仅有协议兼容。网卡统计没有自动触发此告警的阈值 |
| 7 | `Investigation` | 无 | 固定正文，仅有协议兼容。普通调查完成不产生此告警 |
| 8 | `FolderWatching` | `folder_path, command, file_name` | 实时文件动作，`command` 直接显示，不解码 |
| 20 | `CheckSupProcess` | `detail` | 调查 7 的可疑进程与原始套接字证据 |
| 21 | `CheckBracketedProcess` | `detail` | 调查 8 的方括号进程与驻留内存证据 |
| 22 | `CheckKernelModule` | `detail` | 调查 9 的模块标识与参考标识差异。缺少完整参考时不能判正常 |
| 23 | `CheckKernelSyms` | `detail` | 调查 10 的候选内核符号全名命中 |
| 24 | `CheckBashrc` | `detail` | 调查 11 的环境变量名称及值命中同一服务端规则。独立于命令采集来源 |
| 25 | `RemoteResourceGet` | `command` | 远程资源获取命令。关联用过的 IP 未必写入 `dst_address`，不能从正文反填 |

<a id="relations"></a>
## 7. 源事件、调查与告警的双向联查

设备页以每条 `alert.uuid` 为单位计数。列表先分页，再查关联。点开时按同一来源、探针和源告警重读当前事件。下载告警可以迟到，早先的文件事件可能已并入网络事件。没有事件或事件行异常时保留所选告警，分别标示缺失或待核实。

```sql
-- $1 为探针标识，$2 为源告警标识。左联保留没有有效事件的起点。
SELECT s.uuid AS selected_uuid, s.incident_uuid, i.is_deleted,
       i.first_alert_at, i.last_alert_at, m.uuid AS member_uuid,
       m.category, m.detection_source, m."timestamp", m.inv_id
FROM bdw.alert s
LEFT JOIN bdw.incident i ON i.incident_uuid = s.incident_uuid
LEFT JOIN bdw.alert m ON m.agent_guid = s.agent_guid
                     AND m.incident_uuid = i.incident_uuid AND i.is_deleted = 0
WHERE s.agent_guid = $1 AND s.uuid = $2
ORDER BY m."timestamp" NULLS LAST, m.uuid;
```

| 类别 | 同一探针内的 BDW 关联依据 |
| --- | --- |
| 1、2 | 目标 IP。不同端口、TCP 与 UDP 仍可能同组 |
| 3、8 | 文件名。不同目录同名文件仍可能同组 |
| 25 | 目标 IP 与文件名末段。仅一侧已有事件就复用，都没有则新建。双方事件不同，以 IP 事件为主，文件侧成员改归主事件。没有可用文件名时只关联 IP |
| 4、5 | 分别按监控路径、编码后的整条命令。普通命令文本里出现地址或路径也不会承担 25 的关联作用 |
| 20–24 | 每条专项命中独立建事件，按 `inv_id` 找到产生它的调查 |

网络分支和命令分支分别判定。识别为资源获取且能取得有效 IPv4 时，命令侧只用首个有效 IP 查白名单，忽略端口和进程，名单外报 25。两种结果都结束该命令判断，不同时报普通 5。不能提取 IP 时仍可按普通命令规则处理，不做域名补查。命令规则按 ID 升序下发，首次匹配决定命中。增强来源按实际程序与参数识别程序类规则，历史来源依赖可见的命令文本。平台不重复执行匹配。

| 同一探针下载到监听目录，目标文件符合后缀 | 网络告警 | 命令告警 | 文件告警 | 无既有关联时的期望 |
| --- | --- | --- | --- | --- |
| 黑白均未命中 | 2 | 25 | 8 | 有相同目标 IP 和文件名时同一事件 |
| 仅中黑名单 | 1 | 25 | 8 | 同上，黑名单优先 |
| 白名单仅 IP 对应，端口不符且未中黑 | 2 | 无 | 8 | 两个事件，缺少 25 建立关联 |
| 只中白名单且网络条件符合 | 无 | 无 | 8 | 文件事件 |
| 黑白均命中 | 1 | 无 | 8 | 两个事件 |

以上假设三种采集均可用，实际动作可能产生多条 8，核对每个成员和共同事件，不固定为三行。普通关联键初建有效期 86400 秒，复用不续期，文件键改绑另处理。关联表示线索重合，传输成功需单独证据。

**分别查询两个方向，避免事件成员和任务联表后相乘。**

```sql
-- 方向一。选定告警直接触发了哪些自动调查。$2 为源告警标识。
SELECT t.uuid, t.category, t.status, t.created_timestamp, t.completed_timestamp,
       octet_length(t.raw_res) AS result_bytes
FROM bdw.alert a
JOIN bdw."0531_inv_task_all" t ON t.agent_guid = a.agent_guid
                              AND t.source = 'alert' AND t.alert_ids = a.uuid
WHERE a.agent_guid = $1 AND a.uuid = $2
ORDER BY t.created_timestamp, t.id;

-- 方向二。某项调查产生了哪些告警。此处 $2 为任务 UUID。
SELECT a.uuid, a.category, a.incident_uuid, a.detection_timestamp
FROM bdw."0531_inv_task_all" t
JOIN bdw.alert a ON a.agent_guid = t.agent_guid AND a.inv_id = t.uuid
WHERE t.agent_guid = $1 AND t.uuid = $2
ORDER BY a.detection_timestamp, a.uuid;
```

- 直接告警先提交告警和事件，再独立判断自动调查。以探针为单位，首次或距上一次直接告警至少 60 秒才建四项，窗口内也刷新判断时间。四项为 `NetLS, ProcessLS, ServiceLS, ScheduleTaskLS`，同一事务提交。4 号有效差异另行逐项触发，可能部分成功。20–24 不递归触发。首条触发告警与最新成员可能不同。
- `alert_ids` 为文本，自动调查创建时指向触发告警，专项命中时也可能记录产出的告警。只用可明确识别的关系，不按子串、时间或同事件猜测。没有对应任务应查触发顺序和写入结果，不能借用另一条告警的任务。
- 随服务端包的 [acceptance-chain.sql](../server/db/acceptance-chain.sql) 以触发告警为起点，为四类模块预留位置。验收逐类核对不同任务 UUID、`source='alert'`、`finished`、完成时间、`result_check` 及实际正文。返回四行可能全是 `not_created`，不能据此认定调查完成。

## 8. 接入平台告警中心

1. 只从已绑定来源接收新增 `alert`。原有事件、心跳、流量、清单和调查结果只提供上下文。按已有原始告警通道提交一条 `RawAlert`。输入为单层 JSON，`schema_version=v1`、`identity_version=source-v1`、`tenant_id`、`source_alert_id` 等字段同级，不要把输入包在 `alert` 字段下。只有下游融合回执才包含嵌套的 `alert` 对象，见[输入和读回示例](examples/README.md#platform)。同源不另开重复 Syslog 或标准化事件入口。
2. 固定 `tenant_id, source, connector_id`，保留 `external_id=alert.uuid` 原串。源标识可能不是标准 UUID，按租户、稳定来源实例和原标识得到稳定 UUID 类型的 `source_alert_id`，重读、模板变更或事件迁移沿用原映射。输入 `id` 可同 `source_alert_id`，最终跳转使用 Fusion 确认的规范 ID。提供的 `connector_id` 必须对应同一租户已登记的连接器。
3. `title, description` 取第 6 节结果。`alert_level` 原值保留，按核准映射填 `severity`，允许 `info/low/medium/high/critical`，缺映射不得套模型默认值。`timestamp` 与 `detection_timestamp` 分别对应发生、检测时间，核实来源后转带时区的 `event_time, created_at`。源和目标地址按各自实际列传递，`file_hash` 有明确摘要才填。保留 `raw_event` 的源依据，无证据不补资产、主体、战术或评分。
4. 在接入侧跟踪未确认源标识与平台 ID。不能只按设备时间或任意 UUID 排序推进。从融合回执顶层读取 `persist_outcome` 和 `alert_row_id`。结果为 `inserted` 或 `duplicate` 且用 `alert_row_id` 读回同源平台记录后再记完成。原始标识和稳定 UUID 分别核对 `alert.external_id`、`alert.source_alert_id`。结果不明先查回执，重投不改写首次原文。模板异常、映射缺失和目标不可用要能按来源追溯。
5. BDW 的 `incident_uuid` 只保留为来源关系。Fusion 按自身主体、战术和时间窗口归并，不能保证一个 BDW 事件对应一个平台事件。按平台 `incident_id` 查平台事件，Case 沿用已有办理流程。BDW 的 `read/misreport` 不替代平台办理状态。

## 9. 客户端下载

首版在本站只读发行目录发布一份通用 `bdw-client-linux-x86_64.tar.gz`。运维单文件 `bdw.run` 用于离线交付，页面不提供第二个包或采集方式选择。页面不接受路径、远程 URL 或任意附件，不分发服务端包、整份清单、站点策略、授权或预设探针身份。

- 列表返回 `items[]`，为空或一项。字段为 `release_id, display_version, platform, arch, requirements, filename, size_bytes, sha256, available, reason`。Linux x86_64、整包字节数、64 位十六进制 SHA-256、安装提示均由受控发行信息提供。未发布、制品失效和清单读取失败分别提示。
- `release_id` 唯一绑定文件，换包换标识。下载时再次核对站点范围、上架状态、完整长度与摘要，按同一文件返回 `application/gzip`、`Content-Length`、附件文件名。未知、越界、撤销或校验失败均停止分发，不能回落到另一个包。
- 后端按平台、架构和完整构建标识精确查受控版本映射，列表、详情、下载页统一用中性 `display_version`。没有唯一映射则设备页显示「版本待核实」，禁止据此发布。原始版本保留在协议、库和后台记录，不在页面响应、错误提示中暴露。下架不删除历史映射。
- 页面步骤为核验摘要、解压进入 `client/`、运行 `bash install.sh`、按向导填入配置并在目标机启动。无需 Python。安装器自动探测，不要求用户选择技术分支。下载和安装都不会预建注册行。按本次探针标识返回列表核对首次注册、心跳和监控设置。

<a id="acceptance"></a>
## 10. 开发顺序和验收边界

| 顺序 | 直接验收 |
| --- | --- |
| 1. 来源与下载 | 空设备列表仍能取到唯一合规包，核对字节和摘要。撤销后旧链接不可用。只下载不增设备、授权用量或任务。来源连接失败和空库不同 |
| 2. 设备与设置 | 相同名称、不同安装各取自己的记录。最后联系差 3 小时整为离线，未来或缺值为未知。只改一个周期，核对其他列未变和探针下一次实际下载单位。保存后无回执不宣告生效 |
| 3. 名单与监控 | 核对全局、类型、指定探针及不适用对象。空白名单、进程未知、端口不符、文件名与路径和摘要四种组合、改名移入和重复动作分别验证。定时差异与实时文件告警独立 |
| 4. 手动调查 | 同一探针已有周期清单时发起同类手动任务，逐项按 UUID 确认原任务完成且周期行未改。换探针或来源不能取到结果。明确区分未领、已领未回、空正文和实际材料 |
| 5. 告警接入 | 14 种模板逐一核对占位符、零端口、空说明、字段内花括号、非法编码和模板缺失。6、7 仅验兼容渲染。未核准等级不提交。重复接收得到同一平台 ID，详情与告警中心一致 |
| 6. 事件与调查 | 用第 7 节的下载组合核对网络、命令、文件各自结果。先有两个事件再收到 25 时重查成员。选直接触发告警读四类调查的编号、完成状态和结果。再用专项命中反查原任务，确认两种关系均未串联 |

**平台团队仍需实现管理资源与页面、受控数据源及分发、告警接收与回执关联。** 接入前确认可用模块与参数清单、版本和等级映射。现有安装测试无法替代这些验收。旧 Java 账号角色、独立管理站、通用命令编辑、在线升级和实时终端均不随本包交付。

数据保留由运维单独启用。默认仅对满足条件的已完成无关联周期清单和网卡流量保留 6 个月，心跳保留 1 个月。手动调查、自动调查、在办及有关联的清单保留。BDW 维护不负责清理告警、事件。无明确清理证据时，历史缺项只能显示未查到。

**实现核对入口**　[注册与心跳](../server/src/main/scala/com/bdw/application/ProbeService.scala) · [规则及范围](../server/src/main/scala/com/bdw/storage/postgres/RuleRepository.scala) · [任务领取与回传](../server/src/main/scala/com/bdw/storage/postgres/InvestigationRepository.scala) · [告警处理](../server/src/main/scala/com/bdw/application/AlertProcessing.scala) · [目录与定时报送](../server/src/main/scala/com/bdw/application/ScheduledReports.scala) · [事件键](../server/src/main/scala/com/bdw/storage/redis/IncidentStore.scala)
