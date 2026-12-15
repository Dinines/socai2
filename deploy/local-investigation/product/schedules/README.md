# 本机调查定时任务管理

在本仓库根目录运行下列命令。默认只读，显示当前所选本机站的租户汇总。中文清单按[站点选择](local-sf.toml)的 `display_timezone` 标出时区，JSON 时间为 UTC。清单不含连接串、身份、任务号或业务正文。

```sh
.local/conda-envs/socai2/bin/python -B deploy/local-investigation/product/schedules/manage.py --config deploy/local-investigation/product/schedules/local-sf.toml
```

单看题级索引状态、需要程序读取时也可使用以下写法。

```sh
D=deploy/local-investigation/product/schedules
P=.local/conda-envs/socai2/bin/python
"$P" -B "$D/manage.py" --config "$D/local-sf.toml" --json history status
"$P" -B "$D/manage.py" --config "$D/local-sf.toml" --json list
```

## 各项工作怎样看

| 工作 | 执行条件、核验及操作 |
| --- | --- |
| 本机调度器 | 沿[原站](../service/local-sf.toml)和[调度器](../dispatcher/local-sf.toml)选择唯一容器。核本机 Docker、启动命令、镜像、配置文件与容器内挂载内容、单锁、原进程数据库活动、队列依赖和未存回执。读实际 `dispatcher.json` 的 `enabled` 和 `dispatch.poll_interval_seconds`。此间隔从每轮结束开始等待，未记录的下次唤醒显示未知 |
| 事件复查 | 由同一调度器按登记主体的 `next_check_at` 扫描。周期来自已挂载 `analysis-tasks.json` 的 `incident_check_interval_seconds`。最近检查仅按当前进程日志尾段中独立的事件检查回执，没找到则显示未知。原手动诊断沿 `POST /api/v1/socai2/incidents/{incident_id}/diagnose` |
| 在办案件续查 | 同一调度器按 `case_check_interval_seconds` 及登记到期值复查。分配新材料、原题和活动判断按业务规则执行。单独回应不触发新案。无独立的扫描完成回执时最近检查显示未知。人工调查沿 `POST /api/v1/socai2/cases/{case_id}/investigations` 或原题按钮 |
| 告警分诊 | 新告警接入触发，首次诊断、人工升案及人工办理另按原入口受理。告警无周期复查 |
| 原任务重试 | 仅原任务明确可重试、资格有效且未耗尽次数时，按原冻结策略和更晚的依赖要求等待。清单分列当前策略、实际 `next_retry_at` 和最近重试结果。未知不会自动成为可重试。补队列和回执入库不算新轮 |
| 题级历史告警 | 同一调度器在业务和回执优先条件下办理，见下表。管理命令只转交[同一个控制器](../history-reference/schedule.py)，不启动新调度进程 |
| 其他入口 | Fusion 依消息接入，刷批和清扫归原服务。SpiritHub 资产同步与扫描由平台管理。完整 API 的摘要、保留清理、邮件、审批和投递等不由调查 HTTP 启动。Agents、情报和湖服务另按各自入口。系统加载保活和健康探测不等同业务周期。详见[归属盘点](../../../../docs/operations/evidence/investigation-v2-scheduled-delivery-20261215-01/09-schedules.md#其他执行入口) |

**时间与结果。** 在相同租户只读可重复读事务里汇总原登记、任务、尝试。待检查数含已登记但资格过期或关闭的主体，合格到期另列，资格按最近正常完成或创建时点和 `automatic_window_seconds` 核。到期检查有可能只推进检查时间。最近正常完成不能用到期点倒推，最近结束的尝试也可能是跳过、失败或未知。无变化只统计已登记的 `no_changes` 任务，不推断未受理的扫描结果。周期受理和所有来源的受理分列。个案细查沿[原分析任务查询](../../../../services/api/investigation_http/external_routes/analysis_tasks.py)的 `update_state`、任务和尝试。单独看检查、受理或执行不能证明交付完整、结论成立或已采用。

**更改间隔。** 事件和案件无独立暂停键。调整其周期或重试须在获准范围内同步当前实际挂载的生命周期文件和所有使用端，空闲重载、核对文件摘要、单锁和原任务。已登记的到期时间按原流程更新，不批量改库。调度器轮询节奏另调 `dispatch.poll_interval_seconds`。不要关闭整个调度器来模拟暂停单类业务。

## 仅控制题级历史告警维护

以下均为独立操作，按需要选一项。先读状态中的 `available`、`actions`、`pending` 和 `last_result`。在上面的命令后将 `history status` 部分替换为下列其一。

| 参数 | 效果 |
| --- | --- |
| `history check` | 排一次核对，读取原件和点集，不生成嵌入、不写向量。等 `checked` 后核待写、待退、缺口、总点和保留数 |
| `history enable` | 开启自动维护，查看下次到期，不提前执行 |
| `history disable` | 暂停自动维护，保留已受理请求和既有清单 |
| `history interval --seconds 3600` | 设置正整数秒，重新读取生效间隔和到期点。暂停时仍暂停 |
| `history run-now` | 仅在核清范围并明确需要更新时排一次实际维护。可能写入或退出点；若暂停，办完保持暂停 |

控制回执 `accepted=true` 仅表示控制器受理。看到 `queued`、`waiting`、`running` 时只查原请求。检查不会改动最近完整维护尝试时间或重排到期。失败先核原因；`unknown` 或命令超时须核原意图和执行回执，不得重发。未装配只有状态查询。命令成功或受理返回 0，明确拒绝返回 1，参数、接线、查询或回执异常返回 2。若终端出现异常，先只读复查。

## 本机装配与回退

1. 先核原专用集合、授权边界、原库和角色、实际点集、旧清单、原签收与消费者，确认只有该调度器负责维护。沿用原始历史配置、取材、清单及向量密钥的只读挂载。独立准备[暂停示例](../history-reference/schedule.example.json)的私有副本。用真实已核摘要替换占位符，开关保持关闭，时间间隔和执行时限按配置。
2. [可选覆盖](compose.history.example.yaml)只叠加到同一 dispatcher。显式指定五个本机绝对路径。`SCHEDULE_PROFILE` 为私有配置，`SCHEDULE_CONTROLLER` 为正式 `history-reference/schedule.py`，`SCHEDULE_PREVIOUS_RECEIPT` 为已签收写入回执，`SCHEDULE_READY` 为服务就绪文件。以上只读。`SCHEDULE_STATE` 为本机持久、仅原进程使用、原用户可写的独立 0700 目录。首次为空，恢复时继续使用原目录。禁止另启执行器或把历史样本拷到调度状态目录。
3. 核实际 Compose 叠加前后差异，保留原启动配置和摘要。获准后在空闲时只重建涉及新增挂载的调度容器，复核实际挂载、单锁和轮询。初次核暂停，再做 `check`。在结果明确、无待办、范围和版本符合要求后才决定启用。后续控制状态持久保存，不反复改初始化配置。首个自然执行须以实际回执为准。
4. 需要回退时先暂停并确认无待办、无在途和无未明意图。若发生过交接，先核最后有效回执和当前点集，不得直接恢复旧静态清单。按已核版本恢复代码、原覆盖和启动摘要，并复核使用端。保留所有运行状态和证据，不清集合或卷。详见[题级维护边界](../history-reference/README.md)。
