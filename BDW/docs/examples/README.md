# BDW 后端接口与数据库测试用例

[后端需求及字段](../socai-handoff.md) · [BDW 服务接口](../server-functions.md) · [可运行 SQL](boundary.sql)

**按要验证的功能选入口。** B01–B06 用临时表验证 SOCAI 后端将来需要做的数据库操作。H01–H05 对应已实现的 BDW HTTP 接口。平台告警详情用例 P01 沿用已有 SOCAI 接口。三组测试可以独立执行，不共享记录。

## 一、在 PostgreSQL 看页面对应的数据

在已建好 `bdw` 表结构的**测试库**执行。无需接入真实探针或启动应用。从 `BDW/` 目录运行，替换容器名、用户名和库名。已有本机 psql 时选第二种方式即可。

```bash
docker exec -i postgres-db psql -X -v ON_ERROR_STOP=1 -U bdw_app -d soc -f - < docs/examples/boundary.sql
```

```bash
psql -X -v ON_ERROR_STOP=1 -U bdw_app -d soc -f docs/examples/boundary.sql
```

脚本用 `LIKE ... INCLUDING ALL` 复制表定义，不读取业务行。所有写操作都指向当前会话的 `pg_temp`，自增列使用独立序列。每段先显示功能和关键结果，再断言预期，成功时最后输出 `PASS B01-B06`。失败时按 B 编号定位，连接退出会回滚。脚本使用 psql 元命令，不能整份粘贴到普通 SQL 窗口。

<a id="cases"></a>
### 用例和页面预期

下表请求省略拟议前缀 `/api/v1/socai2/boundary`。请求体仅演示字段含义，尚无可调用的平台边界管理路由。示例使用同一测试来源下的 `demo-a`、`demo-b` 和 `demo-c`。设备名和 ID 均为虚构。

| 编号与功能 | 拟议操作 | 页面应该显示什么 | 数据库检查 |
| --- | --- | --- | --- |
| B01 设备列表、心跳详情 | `GET /devices`，展开 `demo-a` | 甲在线、乙离线、丙未知。甲的采集 PID 为 102，调度 PID 为 202 | 甲有两条心跳但只占一行，乙恰好满 3 小时。缺少心跳的设备仍展示 |
| B02 修改采集设置 | `PATCH /devices/demo-a/settings` | 规则 45 分钟、基线 12 小时、后缀 conf 和 ini。仅提示已保存 | 读回 45 和 12。下发时换为 2700 和 43200 秒。再清空后缀，库中为 NULL，乙仍为 conf |
| B03 新增、查询及撤销文件黑名单 | 在 `/rules/{kind}` 选择文件黑名单，新增后按返回的 ID 删除 | 甲可见 `/srv/example/demo.ini`，同类别乙不可见。未配置 MD5，删除后甲也不可见 | `scope=device`，`device_id=demo-a`。即使同一文件名也按所属表和实际主键删除 |
| B04 手动调查与运行信息 | `POST /devices/demo-a/investigations` 选择模块 501，再读任务详情 | 同一服务清单显示手动待领取一条、定时已完成一条。新任务不展示旧结果 | 生成独立 UUID，类别取模块名 `ServiceLS`。同一 UUID 换成乙查询无结果 |
| B05 告警模板与缺失处理 | `GET /devices/demo-a/alerts`，展开 `a-file` 和 `a-net` | 前者标题为 `FolderWatching`，正文为「/srv/example 中 创建 demo.ini」。后者保留源告警并提示缺模板 | 左联匹配 8 号，动作按原文显示。故意未提供 2 号模板，检查其告警未被内联过滤 |
| B06 事件成员与自动调查 | 从 `a-file` 打开事件，再分别查看各成员的直接调查 | `event-1` 共有 3 条告警。网络告警 4 项、文件告警 0 项、下载告警 0 项 | 先按探针与事件查成员，再按每条告警 UUID 统计 `source=alert` 的直接任务。4 项均待领取，不能显示已完成 |

B04 的模块编号、范围及定义仅供临时表演示，未执行任何指令。B05 的 SQL 核对模板和原始字段，正文为后端渲染的期望值。B06 预置已归并的结果供联查，未在该 SQL 中触发 Redis 关联或实际调查。验证真实触发时，另按[服务端验收](../server-functions.md#checks)选取实际告警查回。

<a id="writes"></a>
### 写入和拒绝示例

**B02 只传本次修改项。** 先按来源和标识读取原行，再校验并更新。第二次请求只清空后缀，不改变规则周期。

```json
{"rules_update":45,"file_check_freq":12,"file_check_extension":["conf","ini"]}
```

```json
{"file_check_extension":[]}
```

**B03 限定单台探针。** 文件名与所在目录分开，摘要不填时无摘要条件。

```json
{"scope":"device","device_id":"demo-a","file_name":"demo.ini","file_path":"/srv/example","md5":null}
```

**B04 选择已批准的无参服务清单。** 请求不带执行定义、状态、来源或结果。返回每项的实际任务标识。成功示意如下。

```json
{"module_ids":[501]}
```

```json
{"items":[{"module_id":501,"uuid":"00000000-0000-4000-8000-000000000501","category":"ServiceLS","source":"manual","status":"created"}]}
```

平台实现后再测下列拒绝条件。临时表演示不覆盖 HTTP 参数校验。

| 操作 | 页面反馈及数据库预期 |
| --- | --- |
| 提交 `rules_update=121`，或打开网络监测但未选网卡 | 提示具体字段，原配置不变。数据库列能容纳 121，平台限制为 120 |
| 文件名单只传 MD5，或设备范围未选探针 | 拒绝新增，重新查询无新规则 |
| 模块不在核准范围、参数不合规，或选错来源 | 对应项目不建任务。禁止按其他站点的同名模块补建 |
| 写入请求返回前连接中断 | 先按已分配的任务 UUID 查原任务，结果不明时不能换新 UUID 重复下发 |

<a id="http"></a>
## 二、实测 BDW 接口及落库

仅针对独立测试服务。下列路径直接指向 BDW HTTP 服务。使用一次性测试库中准备好的探针 `demo-a`，类别 `VPN`，规则刷新 45 分钟、基线 12 小时、后缀 `conf,ini`。这些行须在测试服务连接中可见，上一节临时表不能提供它们。每次新测换独立编号。请求示例中的毫秒值用于固定预期，新测可替换为本次采样时间。

| 编号与功能 | 实际请求 | 成功或拒绝判据 |
| --- | --- | --- |
| H01 安装握手 | `GET /AgentPing` | HTTP 200，正文 `BDW_PONG`。不更新最后联系，不代表登记成功 |
| H02 心跳 | `POST /AgentStatus`，正文见下 | HTTP 200，`code` 为字符串 `"0"`。新增一行心跳，设备最后联系刷新。换未登记标识返回 400，心跳行数不变 |
| H03 取配置 | `GET /AgentRulesDownload`，请求头见下 | 回显查询号，规则周期 2700、目录基线 43200，后缀为数组。此接口更新联系时间，不用于平台设置预览 |
| H04 定时服务清单 | `POST /ScheduleServiceList`，正文见下 | 首次回显 `scheduled-1`、`code=0`，定时结果已完成。相同编号换正文重发返回 400，原正文不变 |
| H05 告警报文拒绝 | `POST /AlertReport`，正文仅一个左花括号 `{` | HTTP 400，`{"api":2,"code":3}`，没有新增告警。解析失败不能按 2 号业务告警理解 |

**H02 心跳请求与读回。** 采集与调度来自同一份采样。心跳行主键由服务端生成，请求的 `uuid` 不能直接当作心跳行主键。

```json
{"agent_guid":"demo-a","uuid":"sample-1","time":1799996400000,"status":[{"name":"bdw_client","pid":102,"memory":8192},{"name":"bdw_sch","pid":202,"memory":4096}]}
```

```sql
SELECT h.uuid, h."timestamp" AS heartbeat_ms, h.cle_pid, h.sch_pid,
       h.cle_rss, h.sch_rss, d.last_online_timestamp AS contact_ms
FROM bdw.agent_heartbeat h JOIN bdw."0508_device" d USING (agent_guid)
WHERE h.agent_guid='demo-a' AND h."timestamp"=1799996400000;
```

**H03 请求头与关键返回字段。** 以下只列要断言的响应字段。核对下发值与 B02 的存储单位，客户端是否已应用须另查本机。

```http
GET /AgentRulesDownload HTTP/1.1
Host: bdw.example.test:8090
agent_guid: demo-a
device_category: VPN
query_guid: query-a
```

```json
{"query_guid":"query-a","rule_update":2700,"file_check_freq":43200,"file_check_extension":["conf","ini"]}
```

**H04 周期清单与读回。** 第一次提交后按原编号重发，仅把 `raw_info` 换成 `changed`。结果仍应只有第一条，且完成时间非空。

```json
{"agent_guid":"demo-a","uuid":"scheduled-1","code":0,"raw_info":"demo.service active"}
```

```sql
SELECT uuid, category, source, status, completed_timestamp, raw_res
FROM bdw."0531_inv_task_all"
WHERE agent_guid='demo-a' AND uuid='scheduled-1' AND source='schedule';
```

<a id="platform"></a>
## 三、平台告警详情跳转 P01

**接入前先检查消息。** 沿用 B05 的 `a-file`，下列为合成的原始告警输入。例子假设测试站点已核准示例等级，标识和时间均为示意。只用于本地校验消息结构，实际投递应按本站来源、连接器、等级映射和完整源依据构造。输入顶层没有 `alert` 包装。

```json
{
  "schema_version": "v1",
  "identity_version": "source-v1",
  "tenant_id": "00000000-0000-4000-8000-000000000001",
  "connector_id": "00000000-0000-4000-8000-000000000002",
  "source": "lyc_boundary_demo",
  "connector_type": "lyc_boundary_demo",
  "source_alert_id": "00000000-0000-4000-8000-000000000003",
  "external_id": "a-file",
  "title": "FolderWatching",
  "description": "/srv/example 中 创建 demo.ini",
  "severity": "low",
  "event_time": "2027-01-15T08:00:00.002Z",
  "created_at": "2027-01-15T08:00:01.000Z",
  "raw_event": {"agent_guid":"demo-a","category":8,"folder_path":"/srv/example","command":"创建","file_name":"demo.ini"}
}
```

**接入后按平台 ID 跳转。** 当 `persist_outcome` 为 `inserted` 或 `duplicate` 时，读取融合回执顶层的 `alert_row_id`，按以下步骤核实。

1. 调用 `GET /api/v1/socai2/alerts/{alert_row_id}`，核对 `facts.id`、`facts.vendor_alert_id`、`facts.source_alert_id` 与 `facts.connector_id`。其中 `vendor_alert_id` 应为 `a-file`。
2. 使用详情返回的 `section_urls.incidents` 读取关系。对有权限的 `items[].id` 调用 `GET /api/v1/socai2/incidents/{incident_id}`。没有平台事件时仍展示已有告警。
3. 未收到持久化回执时只展示源告警和接入状态，不用 `a-file` 或 BDW 的 `event-1` 拼平台链接。

**本轮验证范围。** 在隔离 PostgreSQL 16.15 中连续执行两次 B01–B06，检查结果与回滚。H01–H05 使用当前源码构建的 Scala 应用和独立 PostgreSQL、Redis 验证。P01 的输入示例通过本地消息和模型校验，详情跳转按现有路由和字段核对，未向平台投递测试数据。拟议的边界页面、参数拒绝和渲染效果仍待管理端实现后验收。
