# 统一分析记录查询接口

`GET /api/v1/socai2/analysis-runs` 提供跨主体目录。用 `run_id` 进入[单轮记录](run-records-http.md)。当前关联、当轮输入和正式判断分别查询。

[模块接口与调用顺序](README.md) · [平台合同](spirithub-socai2.openapi.json) · [原生合同](../design/socai2-independent-api-v2.openapi.json)

## 功能和调用结果

后端可一次查到告警分诊、事件诊断和案件调查记录，不必先列出全部对象再拼历史。没有案件关联、失败、结果未知、尚无结果的分析记录也会返回。每项提供对象、任务、执行和交付状态、冻结输入数量、时间及详情/结果链接；同时返回整个筛选范围的统计。

## 输入参数

所有参数都可省略。

| 参数 | 含义和规则 |
| --- | --- |
| subject_type | alert告警、incident事件、case案件；省略则查询三类 |
| subject_id | UUID；提供时必须同时提供subject_type |
| run_kind | alert_basic告警分诊、incident_diagnosis事件诊断、baseline完整案件调查、ai_question历史AI记录、targeted定向调查；只读存在的记录，不代表对应启动能力已交付 |
| intent | initial首次、check检查更新、rerun重跑、targeted定向、synthesis综合；取真实任务意图。无任务关联的历史记录不命中此筛选 |
| state | pending_update待启动、running执行中、unknown执行结果未知、completed已完成、failed失败、cancelled已取消 |
| time_from、time_to | 带时区时间，按Run.requested_at筛选，前闭后开；不是任务submitted_at。开始必须早于结束 |
| limit | 单页数量；默认50、最大100来自显式读取profile。没有整份目录的总量截断 |
| cursor | 上页next_cursor；保持全部筛选不变，可变更合法页大小。按requested_at DESC、run_id DESC排序 |

非法枚举、无时区日期、反向/相等时间窗、未知参数、重复参数、超限页大小及跨筛选游标返回422。合法但无匹配记录返回200和空列表。

## 输出字段

| 字段 | 含义 |
| --- | --- |
| items | 本页分析记录；每项字段见下表 |
| total | 全部筛选命中的Run数，不是本页条数 |
| next_cursor | 下一页游标；没有下一页为null |
| observed_at | 本页和统计的数据库观察时间 |
| statistics | 同一只读快照内、全部筛选范围的统计，翻页不缩小统计范围 |

| items中的字段 | 含义 |
| --- | --- |
| run_id | 一次分析记录的ID；同一任务重试可产生多个Run |
| subject_type、subject_id、subject_title | 实际分析对象的类别、ID和当前标题；标题可空 |
| run_kind | 本次执行类型，与输入run_kind枚举相同 |
| task_id、intent | 从同租户attempt.run_id关联到真实task.id/intent；历史没有关联时明确为null，不根据trigger推测 |
| state | Run真实执行状态，枚举同输入state；unknown不改写为成功或失败 |
| delivery_state | none没有交付、partial部分交付、complete完整交付、unknown未知；与执行状态分别表示 |
| requested_at、started_at、ended_at | Run请求、开始、结束时间，未记录为null；任务本地结束不伪造unknown Run的结束时间 |
| input_member_count | 本次冻结输入成员数，未知为null；只有明确保存的空数组才为0，不取主体当前成员数 |
| results | 实际保存的结果引用，无结果为[]；同Run多个Case结果版本全部保留 |
| detail_url | 读取该Run详情的相对HTTP地址 |

results每项为`{result_type,id,source_run_id,kind,url}`。result_type为alert_assessment、incident_diagnosis或case_result；id为结果ID，source_run_id等于所在项run_id，kind为保存的结果种类。url指向真实结果入口：告警/事件在Run详情的result中，Case结果有独立详情。步骤和原件沿[完整目录接口](run-records-http.md)继续读取。

| statistics字段 | 统计口径 |
| --- | --- |
| total_runs | 全部筛选命中的Run数，与total相同 |
| by_state | 所有Run状态的数量，未出现为0 |
| by_delivery_state | none/partial/complete/unknown各自数量，未出现为0 |
| without_related_case_count | 当前没有实际案件关联的Run数量 |
| related_case_count | 当前实际关联的不同案件数，多Run、多关联路径去重 |

Case Run关联自身；告警沿case_alerts；事件取case_incidents显式关联和共享告警成员关联的并集。关系表示当前观察，不冒充执行时关系，不包含候选案件。结果版本和关联数量不放大Run计数。

只有已存在Run的分析进入本目录；任务已受理但尚未创建Run时不造一行记录。每页与统计使用同一只读快照，跨HTTP分页不承诺永久冻结；变更筛选需重新取第一页。

## 未升级调查

从 `c173-release-20261121-04` 起，正式接口已提供「未升级调查」字段。数据库使用迁移 135。

| 页面位置 | 返回字段 | 呈现方式 |
| --- | --- | --- |
| 调查运行顶部「未升级调查」 | `statistics.not_escalated_count` | 当前查询全部筛选范围内，保存了明确不升级决定的 Run 数。无匹配时为 0，翻页时沿用相同筛选范围。 |
| 调查运行卡片「未升级调查」 | `items[].escalation_decision` | 值为 `"not_escalated"` 时展示。无该决定时为 `null`，包括增量前的历史记录。 |

不升级决定与本轮自动分诊结果同事务保存。原答完整且正常结束、分诊结果已采用、判定为正常行为或误报、无核实建议且置信度达到 profile 门槛时，程序给出明确决定。初始门槛为 0.85。现有 `without_related_case_count` 反映当前没有实际 Case 关联的运行数。

正式 API 已与 PostgreSQL 核对计数和卡片标记。同一发布镜像在隔离库确认了明确不升级的正例、空标记及分页统计。[正式读回](../operations/evidence/c173-escalation-release-20261121-04/README.md)

## 请求和响应示例

调用示例

```http
GET /api/v1/socai2/analysis-runs?subject_type=alert&intent=initial&limit=1
```

[请求与完整JSON示例](../operations/evidence/run-directory-http-20261114-01/examples.json)来自本机隔离库实际ASGI读回，包含正常分页、历史null、意图筛选、无Run任务空集和参数错误。示例UUID是保留的合成样本，仅在该隔离库存在，不是21的测试数据。

错误有两种结构：字段校验为422 `{"detail":[...]}`；业务参数/游标错误为422 `{"detail":{"code":"invalid_cursor","message":"分页游标无效或不属于当前查询","context":{}}}`，code也可为invalid_input。读取配置或数据库不可用为503，code为service_unavailable；接口不返回虚假任务ID或执行成功回执。

## 数据依赖和验证

配置、开关及验收范围见[运行说明](../../deploy/aisoc21/flow-runtime.md)和[项目进展](../../PROGRESS.md)。[原批次验证记录](https://github.com/Dinines/socai2/blob/6a58c925cb55d2f7b03984746c5a0cdd7c1f1aa3/docs/integration/run-directory-http.md)保留当时的接口和现场限制。
