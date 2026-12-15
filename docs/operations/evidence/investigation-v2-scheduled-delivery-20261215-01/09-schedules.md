# 本机调查任务盘点与管理入口交接

2026-12-15 · [本步范围](../../../../openspec/changes/complete-socai2-investigation-chain/design.md#周期维护任务管理与交付完整性) · [步骤](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/implementation-plan.md#周期维护和交付判定的分步验收)

本页记录装配前盘点。现行查看及操作方法见[管理命令](../../../../deploy/local-investigation/product/schedules/README.md)，验证结果见[本批记录](README.md)。

## 调查站实际怎样触发

本机调查有一个调度器。原装配的事件复查和在办案件续查均按各自业务时间到期。Qdrant 的题级历史告警维护是本次新增的第三类周期工作，盘点时未装配。控制命令、配置示例和隔离运行都不能证明现场已启用。

本次只读核过本机安装目录的 `dispatcher.json` 和它指向的 `analysis-tasks.json`。后者与[仓内生命周期配置](../../../../deploy/local-investigation/analysis-tasks.json)一致。下表节奏来自磁盘配置，调度进程单锁与重复轮询见[上一批本机核验](../investigation-v2-parallel-20261215-01/07.md)。管理入口须再核正在运行的文件、进程与同租户调度状态，未核实的时刻与业务结果留空。

| 工作与归属 | 何时执行 | 如何查证与管理 |
| --- | --- | --- |
| [调度主循环](../../../../services/api/app/socai2/analysis_dispatcher.py) | [运行器](../../../../services/api/app/socai2/analysis_dispatch_runtime.py)按显式配置与进程锁启动。每轮先收存回执、运行到期检查、补队列和领任务，结束后等待 60 秒。 | 看实际配置 `enabled`、锁、心跳、依赖和未交回执。修改 `dispatch.poll_interval_seconds` 影响轮询，不改变业务到期时间。关闭该进程影响所有三类分析。 |
| [事件复查](../../../../services/api/app/socai2/analysis_incident_executor.py) | 每个已登记事件按 `next_check_at` 到期，`incident_check_interval_seconds` 为 4 小时。判变后才可能提交。 | 看资格、到期、最近正常完成、实际受理与尝试。已关闭、资格过期、未变化、既有停止条件等须分开。需要时沿原事件诊断操作。 |
| [案件续查](../../../../services/api/app/socai2/case_update_scanner.py) | 每个已登记案件按 `next_check_at` 检查，`case_check_interval_seconds` 为 6 小时。先核当前材料分配，再核待查问题和活动变化。 | 看同案资格与任务，人工单独回应不触发。手动整案调查和原题立即核查沿原入口，登记、受理、执行和结果分列。 |
| [题级历史告警维护](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/02-history.md#题级历史告警的定时维护) | 新设计仅在空闲且装配验证通过时按配置到期，示例 3600 秒。手动请求也由同一调度器办理。 | 07 原样转交 06 的状态、检查、按需刷新、启停和调频。专库范围、清单、互斥、时限与写后未知保护不能被管理入口绕过。 |
| [原任务等待与重试](../../../../services/api/app/socai2/analysis_task_store.py) | 原明确可重试失败、未过资格且有余次才可安排，配置最多重试 1 次，至少 60 秒，并受更晚的上游要求约束。 | 看原任务 `next_retry_at`、实际尝试和终态。等待、补队列与回执落库都不算新业务周期。未知不得据此重发。 |

事件和案件的自动资格窗为 7 天，以最近正常完成或尚未完成时主体创建时间为起点。已关闭、过期、未登记与原停止原因另看资格。两类扫描都能在未创建任务时推进检查时间，正常完成也可重排下次检查。不能由下次到期减去间隔反推上次扫描。告警无周期资格。首接分诊、首次诊断、人工升案及人工操作是独立触发路径。

## 给 07 的最小实现接口

1. 独立入口在 `deploy/local-investigation/product/schedules/`，不新增计时器。默认只读，以单独选择的本机配置定位站点，核调度器入口、实际挂载与装载状态。分开显示配置、运行器健康、业务检查和每类最近执行。清单显示归属、触发、间隔、当前状态、最近检查时间、最近完成或失败、下次到期、等待原因与支持的操作。范围和时区明确，区分未知、未配置和不适用，敏感值不入清单。
2. 单主体沿 [GET 分析任务](../../../../services/api/investigation_http/external_routes/analysis_tasks.py) 的 [update_state、任务与尝试](../../../../services/api/investigation_http/analysis_task_contracts.py) 查资格、关闭或停止原因、完成、检查、重试与结果。按租户汇总时可由显式只读连接读 `analysis_subject_state`、`analysis_tasks`、`analysis_attempts` 的时间、类别和状态计数。区分所有已登记主体的检查与合格主体的待办，不按分页首页推断总数。最新提交、最近结束的尝试、正常完成和未知结果各有含义。内存 `last_status.periodic_checks` 会被后一个检查器覆盖，不是分类扫描历史。缺检查回执则时间未知。禁止触发业务来填空。
3. [既有主动操作](../../../../services/api/investigation_http/external_routes/analysis_submissions.py)为同一主体的 `POST /api/v1/socai2/incidents/{incident_id}/diagnose` 与 `POST /api/v1/socai2/cases/{case_id}/investigations`，仍按原操作意图和去重合同办理。无按类别单独暂停的既有业务开关，不用改库、改状态或关闭整个调度器来模拟。调整生命周期间隔需同步实际消费同份策略的服务并经空闲重载核实，已登记到期值依原规则更新。公共模板与其他站点保持不动。
4. 题级维护转交 `history-reference/schedule.py`，显式传入同一配置。未装配只可查状态。暂停可排一次检查或显式单次，结束后仍暂停。只检查不写向量。对比待办、正在执行、检查结果、最终刷新和下次到期。启停和调频不得抹去已受理或未核实的写入。与旧案人工判断的 PG 参考相互独立。
5. 这一阶段只在隔离库办理动作，实站只读预检。独审通过后本机装载与启用分开验收。启用前核对已有回执、受控专用目录、完整点集、唯一写方及消费路径、现有授权范围，另记录是否启用的决定。未装配或未启用不得宣称已自动刷新。

## 其他执行入口

| 归属 | 本次核定范围 |
| --- | --- |
| 本机 Fusion | [启动入口](../../../../deploy/local-investigation/fusion_app.py)启动 [Kafka 消费器](../../../../services/fusion/app/workers/consumer.py)，按消息处理。湖写入器的定期刷批及已装配时的空闲会话清扫是内部维护，不能据此判定有新调查。 |
| SpiritHub 平台 | [原平台部署](../../../../deploy/local-investigation/product/platform/compose.yaml)显式关闭资产定时同步与扫描。资产同步工作器的周期选择与已入队作业领取由平台自身管理。 |
| 完整 API | [全量服务启动入口](../../../../services/api/app/main.py)按各开关注册 OAuth 刷新、周摘要、保留清理、邮件接入、狩猎、影子核对、审批到期、自治漂移、War Room 同步、报告排期和 Webhook 交付。回溯狩猎为消息消费。这些开关不由本站[调查 HTTP 入口](../../../../services/api/investigation_http/main.py)启动。 |
| 其他独立程序 | [Agents](../../../../services/agents/app/main.py)有狩猎、剧本清扫和旧调查回收，[情报服务](../../../../services/threatintel/app/main.py)注册订阅源，[完整 Fusion](../../../../services/fusion/app/main.py)按条件刷新历史统计，[湖告警投递](../../../../services/fusion/app/workers/lake_alert_delivery.py)独立轮询。各自按原服务与部署配置核查，本批未检查共享环境是否启用。 |
| 操作系统与脚本 | 本机分词的 launchd 配置为加载启动和保活，未配置日历或固定间隔。仓内调查部署脚本与本机按项目路径限定的 launchd 项未见额外业务定时。一次性部署自检、健康探测、日志轮转与遇错重启均不算业务排期。本次未盘点个人或其他项目任务，未核外站系统定时。 |
