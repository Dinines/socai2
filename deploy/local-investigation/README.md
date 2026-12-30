# 本机隔离验证与配置入口

2026-11-15。本机用于中间程序验证，最终整体验收在21从Kafka开始。当前主线为第1–7步及F1–F5修复后的统一A/I/Case执行；部署参数见[处理链](../../docs/operations/deployment-processing.md)、[数据湖与数据库](../../docs/operations/deployment-datastores.md)和[模型](../../docs/operations/deployment-models.md)，不再把旧分阶段A/AI样例或历史直接start命令作为操作入口。

## 当前选用配置

| 配置 | 用途与填写方式 |
| --- | --- |
| [analysis-aic-dispatch.example.json](analysis-aic-dispatch.example.json) | 唯一联合调度模板；部署确认tenant/DB/Redis/路径，普通PG URL显式postgresql+asyncpg，TLS/超时按asyncpg参数；其余一般保留。enabled默认false |
| [analysis-aic-executors.example.json](analysis-aic-executors.example.json) | 当前策略、事件100条、扫描批量、补查前后各1小时/50条 |
| [analysis-aic-executors.activity.example.json](analysis-aic-executors.activity.example.json) | 可选的联合执行器配置，仅增加 `incident.activity`，用于同一目标主机的端口扫描观察 |
| [analysis-tasks.json](analysis-tasks.json) | 重试1次/60秒、I4小时、Case6小时、活动7天、分页 |
| [case-allocation.json](case-allocation.json) | Case100条续建及来源分页 |
| [investigation-policy-case-v1.toml](investigation-policy-case-v1.toml) | 当前A/I/Case输入合同；A/Deep 输出 8192，I 输出 12288，C3/C6 输出 16384；A/I总131072、Case总393216；输入文件随包冻结 |
| [case-model-calls.example.toml](case-model-calls.example.toml) | 仅本机新调查可选。将所选完整策略的 `case.max_model_calls` 从 6 改为 10。此示例只说明单项改动，不能单独加载，加载程序不会自动合并 |
| [knowledge-profile.json](knowledge-profile.json) | 启用知识时提供embedding/Qdrant/私密key；其余检索参数通常保留 |

**硅基流动案件策略。** 把[片段](case-siliconflow.example.toml)按表合入选定的标准 Chat Completions 完整策略，显式指定 `SOCAI2_INVESTIGATION_POLICY` 绝对路径，避免后加载的模型环境文件覆盖它。首轮前核对有效策略快照与网关超时。C3 初判读取及 C6 整流上限各 600 秒，仍受整案剩余时间限制。可选 `model.case_json_temperature` 仅影响 C3 / C6 计量阶段，范围 0 至 1，默认 0。可选 `model.case_stream_max_structure_whitespace` 为正整数，默认关闭，只在标准协议 C6 流中检查 JSON 字符串外的连续布局空白。可选 `model.c6_stream_frequency_penalty` 仅随 C6 流式请求发送，接受大于零且不超过 2 的数值，默认省略。可选 `model.c6_stream_single_sentence` 为布尔值，默认关闭。启用时仅限定 C6 流式陈述的中文句界，保留原文逐句核验。上述四项不能直接并入 vLLM 模板。出现 `CaseStreamLayoutStall` 时保留前缀，按执行未知核查，不自动重发。详见[第七案诊断、启用和回退](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/case-siliconflow-timeouts.md)。

**整案流式收尾的等待时限。** 本机[当前模板](investigation-policy-case-v1.toml#L3)为 C6 流式请求单独设置 `c6_stream_timeout_seconds = 600`。可选值是正整数，上限为 Case 总时限。省略时沿用 `single_model_timeout_seconds`。网关等待和 HTTP 传输都取该值与本轮剩余时间中的较小值。前序分析为收尾预留的 300 秒保持不变。分组、跨组综合和补核心沿用非流式时限。遇到超时保留已收片段和真实用量，未报用量保持未知，禁止根据片段重发。上线时先核双端代码支持此键，再在同一空闲窗口更新实际策略并重载。回退时先恢复原策略，再恢复原代码。

**整案初判的读等待。** 本机[模板](investigation-policy-case-v1.toml#L4)将普通 C3 首次请求的 `c3_read_timeout_seconds` 设为 600。可选值为正整数秒，不能超过 Case 总时限。省略时沿用 `single_model_timeout_seconds`。读等待约束两次接收数据之间的间隔，实际还受扣除收尾预留后的绝对剩余时间限制。连接、写入和连接池等待仍受通用时限约束。分组局部及综合、补答、纠正、再分析和题级调用不使用这个键。读取超时且无派发证据时保留未知，不补发。更新前先核原生 HTTP 与调度器均支持此键，在空闲窗口装载并核实新快照。回退时先恢复原策略，再恢复原代码，保留历史快照。

**本机新调查的调用上限。** 同一轮的初判、实际执行的补查或补核、原题、分组及综合、收尾共用额度。两阶段各两组加一次综合需要 6 次，再核一道原题需 1 次或多次。核题前按收尾实际所需与保底额度取大。单次窗口、整轮令牌、时限、工具与插件口径保持原值。只在没有在途任务时同步切换本机 API 与调度器，复核两端策略摘要及新轮的限额快照。回退时同步恢复原完整策略。旧轮快照、共享模板、21 与离线包保持原样。

**事件诊断调用上限。** 显式加载[仓内共享策略](investigation-policy-case-v1.toml#L30)后，新事件 Run 的 `incident_diagnosis.max_model_calls` 上限为 8 次。告警上限仍为 2 次，共享模板中的 Case 上限为 6 次。事件每轮共用 131,072 令牌和 300 秒。每次仍核 60,000 字符保护、准备字节和 65,536 令牌的上下文，并预留 12,288 输出令牌与 1,024 安全余量。

**事件分批综合 V5。** 如需启用，将[可选配置段](incident-synthesis-v5.example.toml)完整加入一份独立的调查策略，显式选择该策略。它只改变新分批计划的综合步骤，分别限制原答和交付投影的字节数。单次和整轮令牌限制仍单独计量。没有此段时沿用原规划，旧轮回放按原协议执行。删除该段后新轮恢复原策略。仓内示例不会自动加载。

启用后新建的 V5 分批轮次使用内部修订 3，版本与范围由程序冻结，无需追加设置。发布需使用同版[事件清单](analysis-incident-release-fragment.json)及[调查联合清单](analysis-case-release-fragment.json)，包含成员和引用还原逻辑。历史轮次按原版读取。未决关系拆题且其余校验通过时，成员分析只供查阅失败历史，现有采用结果保持。详见[版本与结果读取](../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/incident-synthesis-v5.md#兼容及失败定位)。

**无需另配分批开关。** [事件执行器](../../services/api/app/socai2/incident_diagnosis_executor.py#L163)优先沿用原单次合同。仅明确的消息过长、准备字节超限或上下文超限会进入分批评估，独立于下文的 `incident.activity`。程序保持每名成员完整，按来源角色合并相同字段表达，保留逐条引用。发送前同时预留 N 次局部与 1 次综合，最少需 3 次。若旧上限为 2，单次可用仍正常走原路径，需分批时首批不发。8 次上限不保证 7 批均能容纳。局部不单独发布，综合须检查例外、正反依据与跨批关系两端，提交时再核版本。

策略按进程加载，每轮保存策略快照和限额。仓内模板变更不会更新常驻站的独立配置，旧轮沿用原冻结值。[本次离线核验](../../docs/operations/evidence/investigation-v2-event-budget-20261214-01/07-policy.md)仅覆盖策略和预算判断。[事件分批验收](../../docs/operations/evidence/investigation-v2-incident-batches-20261214-01/README.md)分列原冻结输入离线测量、独立库及新批 Kafka 到 C1 读回。回答使用替身，不表示常驻进程已切换或真实模型验收通过。

模板中有默认值不代表字段可删；严格loader仍要求完整键集。地址、库、租户和秘密文件必须按本批明确配置，不继承终端环境或自动回落正式库。PG目标使用账号密码，不要求客户端CA；生产模板require保留服务器TLS，本机实际传输模式必须据该隔离服务确认，不拿无TLS连接冒称验证了require。

C4 湖查询使用本请求独占连接。当前源码的两份 `investigation-policy*.toml` 已加入 `[query_transport]`：`query_timeout_seconds=20`、`connect_timeout_seconds=10`、`send_receive_timeout_seconds=25`、`close_timeout_seconds=5`。四项均为正数，查询时限至少1秒，并受本 Run 剩余时限约束；关闭观察超时只记异常，仍须等待线程退出后才能释放名额。实际启用 C4 查询必须显式提供此表，不从其它环境回落。下一次统一打包需冻结该策略及 `app/db/clickhouse_owned.py`；旧发布包保留，不因模板更新宣称21已加载。

## 告警响应建议

本节同时说明事件和调查开关。三层处理规则见[设计说明](../../docs/design/response-advice.md)。

先完成[迁移 138 和角色授权](../database/response_advice.sql)。[联合调度模板](analysis-aic-dispatch.example.json)的 `response_advice_policy_file` 指向容器内的绝对路径。按清单将 [策略示例](response-advice.example.toml) 复制到对应位置，示例默认关闭。省略整个选择项则不登记也不消费。已选择时路径必须绝对且策略可读有效。要开启时在所选文件中设置 `enabled = true`，启动该配置的调度进程。默认只对已采用的新告警分诊生效。要同时消费事件，在同一文件再设置 `incident_enabled = true`。单次诊断与分批最终综合共用已采用发布点，分组结果不触发。三层均不补旧版。关闭时保留查询和历史记录。

案件登记需同时打开 `enabled` 和 `case_enabled`，不依赖事件开关。为 HTTP 写端的 `SOCAI2_RESPONSE_ADVICE_POLICY_FILE` 和联合调度的 `response_advice_policy_file` 指定同一份策略文件的挂载绝对路径。离线新装从调度模板同步该路径。人工采用和改判由 HTTP 写端登记，自动采用由调查执行器登记，均由调度进程消费。已装迁移 138 的库也需要重放当前[角色授权脚本](../database/response_advice.sql)，以便消费端核对成员及任务反馈版本。建议配置缺失或错误不能使人工判断写入失败，需检查登记日志及任务实际生成情况。

消费者沿用调度租户和 `dispatch.poll_interval_seconds` 空闲间隔。模型走同一调查策略与租户网关，使用 Deep 输出档，单独受 `deadline_seconds`、`max_total_tokens` 和 `max_attempts` 限制。一次尝试只有一次请求，失败不会触发自动重派。检查发布后的任务、独立尝试和[建议 GET](../../docs/integration/response-advice.md#调查服务查询)，不可仅凭进程存活判定已生成。

## 可选的活动策略

[本机联合发布清单](analysis-case-release-fragment.json)同时列出两份执行器模板和活动模块。选一份模板复制到本机受控配置目录，将唯一联合调度配置的 `executor_config_file` 指向副本的绝对路径。副本里的 `investigation_policy_file` 与进程的 `SOCAI2_INVESTIGATION_POLICY` 选择同一份策略文件。继续通过 `SOCAI2_CASE_ALLOCATION_CONFIG_FILE` 指定分配策略。打包示例不会切换常驻配置，也无需增加调度器。

核对清单时沿 `requires` 读取前置片段。[案件分配清单](case-allocation-release-fragment.json)已收录负责锁内接收复核的 `case_relations.py`，联合清单无需重复列出它。[本机 dispatcher 覆盖配置](product/dispatcher/prepare.py#L131)将整个 `services/api/app` 只读挂载至 `/app/app`。下方离线检查同时核对清单依赖、挂载目标和模块导入位置，不能据此判定运行中的进程已加载修改。

原模板省略 `incident.activity`，在办案自动接收仍等当前事件的终态回执。选用新模板后，事件和 Case 共享一份只读策略，在办案可先接收符合条件的成员。接收、是否启动分析、分析实际覆盖的范围分别记录。显式填入 `null`、空对象、缺项或无效策略会在联合工厂装配时失败。

扫描示例采用 `version` 为 `v1` 的策略。字段均从材料根按 JSON 指针选取，可用 `/ocsf_json/…` 或 `/detection/…`。三个路径数组均须非空，`result_path` 只填一个指针。

| 字段 | 本例含义 |
| --- | --- |
| `group_paths` | 按 OCSF 类别、活动、源 IP 和协议分组 |
| `scope_paths`、`object_paths` | 目标 IP 限定范围，目标端口区分范围内的对象 |
| `result_path` | 比较来源记录的 `status_id`，保留原字段角色，不据此判定攻击成败 |
| `window_seconds` | 86400 秒，按事件时间划分固定 UTC 日窗口 |
| `count_threshold` | 20，同组告警成员数从低于阈值变为达到或超过阈值时优先核查，端口去重数单列 |
| `max_wait_seconds` | 21600 秒，从首次发现可积累的待核变化起算，后续同类新增不顺延，到期由首次合资格检查受理 |

窗口、计数阈值和等待时间均为可调的正整数示例。按来源实际提供的字段调整指针。缺必需字段或时间不可用的成员单列，不能按同类重复合并。新范围、新结果或材料更正需独立判变。

在仓库根目录运行 `PYTHONPATH=services/api .local/conda-envs/socai2/bin/python -B -m pytest -q services/api/tests/test_socai2_activity_config.py` 可离线核对联合工厂及配置拒绝行为，不启动调度或访问业务库。

## 现有隔离资源与证据

本机原临时盘PG发生空间耗尽后，已完整复制到磁盘绑定新容器`socai2-case-trigger-db-20261115`，入口127.0.0.1:28413、库v12_upgrade_dev；34表计数核对一致，旧容器/数据和失败记录保留，见[复制核对](../../docs/operations/evidence/case-trigger-fix-20261115-01/storage-copy-readback.json)。这里包含业务支撑表；socai2目标业务Schema本身为32表521列。私密连接位于本机`.local`，不写进文档。

[第7步及F1–F5证据](../../openspec/changes/schedule-streaming-investigation-updates/stage7-case-updates-design-20261115.md)明确真实PG/Redis、模型替身与真实模型的边界。不能把这些程序检查当21完整Kafka验收；测试缩短检查周期只改独立测试profile，不修改正式6小时/7天默认。

已有本机run.py/config.py及remote只读工具仍保留原用途，它们不是当前完整流式部署入口。未重构路径中的历史固定环境和证书要求不由局部修改冒称全仓已清理；本轮实际连接、HTTP和调度使用上述明确目标配置。[SSH接入说明](../../docs/operations/mac-ssh-relay-20261107.md)用于网络接入，不把SSH密钥当成PG账号认证。

## 保存和读取

新数据库沿[当前安装/增量入口](../database/CURRENT.md)，不能清库绕过结构核验。一次执行开始前保存最新适用材料与范围，结束只更新实际结果；旧原答、失败、unknown和范围保持。查看时通过[HTTP指南](../../FRONTEND_BACKEND_HANDOFF.md)读task、Run、结果、工件；pending对调用方透明。

调查用例取得落库快照后按[记录页用法](../../deliverables/investigation-validation-20261106/README.md#调查运行记录页)导入新记录并保留原批次。当前实际4177仍为原三案快照，仓库新卡片不等于已发布。新增W1账本的配置、CLI和全部9项参数见[测试服务入口](../investigation-test/README.md)。

完整部署和读回状态统一见[PROGRESS](../../PROGRESS.md)；整理前说明在[历史快照](../../docs/handoff/history/2026-11-15-deployment-docs/README.md)，不作为当前启动命令。

## S6 文件日志候选

[候选打包片段](operational-logs-release-fragment.json)接当前API/Fusion和dispatcher的异常文件日志；[配置模板](operational-logging.example.json)给出INFO、20 MiB、10份。正式服务尚未切换。

新装或升级当前dispatcher源码时，所选JSON必须增加绝对`logging_profile_file`；四份`analysis*dispatch.example.json`已同步。日志profile中明确服务、实例、持久目录、级别和轮转参数；先配置文件再连接Redis/PG。旧冻结源码/旧批次profile不追改。API/Fusion以环境配置文件的`SOCAI2_LOGGING_PROFILE_FILE`选择自己的profile，内部只读query应用和独立lake delivery进程也沿此入口初始化，不因模块导入启动消费者。

三个进程使用独立service名称，并各自挂载只读profile和其声明的可写持久目录；文件名为`service.instance.pid.jsonl`。沿现有受控部署准备目录属主，不更改共享服务目录权限。HTTP打包器的`logging_directory_mount`详见[配置字典](../http-service/CONFIGURATION.md#文件日志候选配置s6)。调查回执目录与日志目录分别保存，日志不替代完成回执。

错误记录含程序事件码、真实task/attempt/Run/step引用和异常类型/调用栈位置；未取得任务的依赖失败没有task字段。普通日志不复制第三方异常正文、请求/告警或模型材料，既有凭据保护保持；按负责人要求不新增业务数据脱敏或通用脱敏模块。调试原件沿原受控工件读取，业务数据不改写。
