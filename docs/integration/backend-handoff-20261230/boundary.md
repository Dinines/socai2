# BDW 边界管理交接

[P077](../../requirements/ai-soc2-requirements.md#p77)、[P174](../../requirements/ai-soc2-requirements.md#p174)、[P394–398](../../requirements/ai-soc2-requirements.md#p394)。已有探针、采集服务、部署说明和字段设计。当前核对的 SpiritHub 平台路由与 Web 生成类型没有这组管理资源。后续平台承接页面所需业务与定时工作，BDW 保留探针通信与实际采集，socai2 接告警后的调查链。

**拟议前缀** `/api/v1/socai2/boundary`。本章所有管理地址仍需实现。细节以[页面需求](../../design/bdw-boundary-requirements.md)、[字段字典](../../design/bdw-boundary-fields.md#platform)和[来源映射](../../design/bdw-boundary-management.md#alerts)为依据。[可供前端模拟的请求与回包](examples/boundary.proposed.json)采用拟议 JSON 命名，演示下载、列表、详情、任务、关联告警和配置读回。示例版本和制品摘要均为占位，不可用于下载校验。

## 第一步，接通来源和告警

1. 站点配置唯一确定租户、站点和 BDW 来源实例。设备列表以一次安装的 `agent_guid` 为准，资产档案另有 `assets.id`。同名、同 IP、重装都不自动合并。未登记资产允许展示已有观察。
2. 设备列表按服务端时钟与 `0508_device.last_online_timestamp` 判定。默认间隔小于 3 小时在线，等于或超过 3 小时离线，空、非正或未来时间未知。先算状态再筛选和分页。最近心跳独查 `agent_heartbeat`。在线、进程健康、业务风险彼此独立。
3. 单路读取 BDW 源告警。`alert.uuid` 保持原串作为 `external_id`，租户、稳定来源实例和该值映射稳定的 `source_alert_id`。关联模板 `alert.category = alert_template.id`，后端按模板和原字段生成标题与说明，保存来源原件、模板依据、时点及等级映射。缺字段保留缺口。不要由 UI 重做检测或标题拼装。
4. 接入既有 RawAlert / source-v1 → Fusion → 平台告警与事件 → 按现有策略调查。接入方保留游标、来源映射、接收回执及实际平台 `alert_id`。重复读取保持同一映射。源事件 `incident_uuid` 只查 BDW 成员。禁止把源事件当平台事件，不能按源事件号删并告警。
5. `inv_id` 可回查产生告警的设备任务。触发任务与任务返回产生的新告警分别关联。页面只在能核对平台告警 ID 时跳转 `GET /api/v1/socai2/alerts/{alert_id}`。接入中、接入失败、未核实分列。无需改动现有告警接口。

## 资源分工与最小验收

为方便阅读，`D` 表示 `/devices/{agent_guid}`。编号沿用原设计。

| 阶段与功能 | 拟议 HTTP | 输入和返回 | 页面验收 |
|---|---|---|---|
| P0 · 10 下载 | GET `/client-packages`、`/client-packages/{release_id}/download` | 受控发行标识、`display_version`、平台架构、要求、文件名、字节数、摘要、是否可下载及原因。下载复核后仅返回安装包 | 无设备也可查。只有一个下载按钮，禁用项显示原因。不得让浏览器提交文件路径 |
| P0 · 1 列表 | GET `/devices` | `search/category/status/page/size` → `as_of,total,items[]`。名称、类型、探针 ID、网卡、展示版、状态和最后联系 | 无设备、筛选无结果、接口失败分开。版本从受控映射取得，无法映射标未知 |
| P0 · 2 详情 | GET `D` | 同一来源下的注册时间、系统、内核、接口、最近联系、最近心跳与三个进程状态 | 列表和详情同口径。未回传的厂商或固件不补值 |
| P0 · 8 关联 | GET `D/alerts` | 窗口、等级、分页 → 源告警、源事件、取证引用、接入状态及平台告警 ID | 同一源事件两条警各自可查。未接入记录禁用跳转 |
| P1 · 3 运行信息 | GET `D/runtime` | 类别、时间和分页 → 进程、服务、连接、计划任务的接收时间、任务与结果状态 | 查详情再看受控原文。未收到、保留期外、失败分列 |
| P1 · 4、6 设置及目录 | GET、PATCH `D/settings` | 只提交修改项。网络开关、单张网卡、采集及刷新周期、目录、扩展名和启动项，明确单位。设备类别只读 | 保存后重读。无客户端回执只能标已保存。无差异告警不能推断校验正常 |
| P1 · 5 名单 | GET、POST `/rules/{kind}`，DELETE `/rules/{kind}/{id}` | 网络白、网络黑、文件黑。作用域限全部、类别或指定探针 | 详情只读适用规则。管理页增删后读回。适用不代表已下发 |
| P1 · 7.1 取证 | GET `D/modules`，GET、POST `D/investigations`，GET `D/investigations/{uuid}` | 仅列已批准只读模块，按模块表 ID 提交，逐项返回任务 UUID。按设备和任务双重核对 | 区分手动、周期、告警触发。受理后查原任务，不按时间猜结果，不自动创建平台案件 |
| 后置 · 7.2、9 | 实时调查与升级 HTTP 尚未定稿 | 另行验证站点能力、任务状态与实际回执 | 默认不开放操作。客户端下载不等于升级 |

**第一批联验**　用一个已关联探针、一个无有效时间的注册记录、两条同源事件告警，核对列表计数与详情、一次接收映射、已接入跳转和待接入空态。再核同一来源记录重复读取没有新增告警。以上为正常业务验收设计，尚未连接真实 BDW 数据源。
