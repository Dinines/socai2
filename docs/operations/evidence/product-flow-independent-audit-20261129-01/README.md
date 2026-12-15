# 告警、事件与 Case 产品流程独立审计

2026-11-29。按本轮讨论，成功入库的告警必须归属一个事件，单条告警也要开始分析。首个 Case 由分析员决定创建。后续有新材料时，先更新事件，再提示已有 Case。两层都应能手动检查和按时间自动检查。本次核对了正式前端、平台转发、调查 HTTP、核心执行、持久化和读取，只登记差异。

**流程结论**　单告警归属、首轮分诊和诊断、人工建案及异步首轮任务均已接通。事件和 Case 的更新接口能实际产生任务和结果。目标版事件详情缺手动入口。新材料到达后，两层页面也没有完整呈现“什么变了、哪一层还在等”。普通手动 Case 检查早于事件更新的问题按分析员要求暂缓。流程核验回执（本机留存 `checks.json`）

**端口与后续复核**　下文 09:16 的“正式 Web”是 21 的 **8080**。北京时间 09:28，该端口仍返回旧包。09:44 在同一端口复核，实际首页与目标版一致，容器内全部预期静态资源也已匹配。旧包问题保留为历史部署记录。业务能力、调查阶段及新发现另见[产品设计审计](design-audit.md)和分时部署与设计核验回执（本机留存 `design-checks.json`）。

## 21 实际部署与旧版本

以下比对针对父项目 `SpiritHub@63688c2883c7` 及其固定的 `server@789faaa365e1`。流程审计时本机 V1.1 后续提交 `1c53ae5b7911` 涉及交接、部署说明和任务记录，接受功能验证的服务源码与固定提交一致。本表首轮观测时间为北京时间 09:16，Web 和独立 Swagger 的复核时间在相应行注明。[发布记录](../main-pinned-release-21-20261128-01/README.md) · 部署核验（本机留存 `checks.json`）

| 对象 | 21 只读核验 | 对产品的影响 |
| --- | --- | --- |
| 网关、Fusion、联合调度器 | 镜像和所核配置与发布记录一致。Fusion 和调度器源码逐文件匹配，联合调度进程为一个。活动窗口为 7 天，事件每 4 小时、Case 每 6 小时检查 | 这两个间隔是检查节奏。有新材料且满足处理条件才产生新一轮调查 |
| 原生调查 HTTP、平台 API | 调查核心与 HTTP 包、平台后端包逐文件匹配。两个服务的在线合同均含所核的 9 个建案、手动更新和查询操作。旧的同步告警分析、Case prepare 和 Run start 写入口均已退出 | 当前建案、提交任务和查状态已有正式后端入口 |
| 正式 Web（21 的 8080，09:16） | 当时服务健康，运行镜像与切换前镜像相同。首页及整套静态资源与目标候选不匹配。已从当时的包追到“准备新一轮”和“启动调查”的点击处理，它们分别向旧 prepare/start 发 POST。包中未检出“检查更新”“再次调查”“重新诊断”文案 | 此次前后端版本差异持续至 09:28 的观测。09:44 已核对到目标 Web 资源 |
| 独立 Swagger（18080） | 对比实际服务的 HTTP 方法及路径，独立文档 82 个，原生调查 HTTP 87 个。文档缺人员目录、Case 信息汇总、Case 调查历史列表、调查历史定位及成员关系读取 5 个 GET。09:48 再次比对，仍缺同 5 个查询 | 按独立文档对接会漏掉已经可用的查询，包括本轮已读回的调查历史。复核回执（本机留存 `design-checks.json`） |
| ClickHouse 已落湖告警交付 | 正式进程快照未见独立的 `app.workers.lake_alert_delivery`。部署说明将这一 worker 单列。Fusion 与调查调度器各自运行 | 如果某个来源只写湖，需要单独确认谁负责把新告警交给调查库。此次未观测该来源从新增记录抵达事件的全过程 |

## 按分析员的操作核对

下表的业务写入均在本机临时 PostgreSQL 16 执行。请求经过固定平台路由、真实 SocBridge、原生调查 HTTP 和业务适配器。使用合成告警及分析员身份，按真实任务调用执行器，替换了模型、外部查询和令牌测量。任务受理、Run、成员关系、结果及页面读取来自真实数据库。线上只读核对运行组件、静态包和接口合同。[平台转发](https://github.com/wangjuelong26/SpiritHub/blob/63688c2883c731cf78e5aff65e9b7b5c918e5556/backend/src/spirithub/api/routes/socai2.py#L263) · [原生更新入口](../../../../services/api/investigation_http/external_routes/analysis_submissions.py) · 分项回执（本机留存 `checks.json`）

| 场景 | 接口、保存和读取的实际结果 |
| --- | --- |
| 第一条告警进入事件 | 从 Fusion 入库器提交并重放同一条告警，只得到一个事件归属。新告警登记首轮分诊，新事件登记首轮诊断，未产生 Case。分诊执行后，告警详情的当前分诊指针与任务结果一致。另一次事件诊断执行后，事件详情的已发布指针、来源 Run 与最近尝试也能对应。测试从已给定的 Fusion 关联决定开始。[入库事务](../../../../services/fusion/app/services/socai2_sink.py#L89) · [归属唯一约束](../../../../deploy/database/init_socai2_v1.sql#L2048) |
| 分析员创建首案 | 目标页面的“新建案件”调用创建接口。实调 `POST /cases` 返回 Case 和 `allocations[].initial_task.task_id`，首轮任务已可查询。同一操作重放返回同案同任务。[建案页面](https://github.com/wangjuelong26/SpiritHub/blob/63688c2883c731cf78e5aff65e9b7b5c918e5556/web/src/features/soc-cases/CaseSelectionDialog.tsx#L44) · [首轮任务登记](../../../../services/api/app/socai2/case_allocation.py#L204) |
| 手动更新事件 | `POST /incidents/{incident_id}/diagnose` 的普通检查与强制重跑都受理为异步任务。相同请求重放得到同任务，复用同一操作键改模式触发冲突。输入不变时普通检查跳过，没有新模型调用。目标事件详情未提供提交操作。[事件详情](https://github.com/wangjuelong26/SpiritHub/blob/63688c2883c731cf78e5aff65e9b7b5c918e5556/web/src/features/security-events/IncidentWorkbenchDetail.tsx#L97) |
| 定时更新事件 | 给同一个事件加入第二条告警，使扫描器到达已保存的检查时间，产生周期检查任务。执行后得到新的诊断 Run 和结果，事件详情返回该轮诊断。[事件扫描器](../../../../services/api/app/socai2/analysis_incident_executor.py#L78) |
| 手动更新 Case | 目标 Case 页“检查更新”“再次调查”分别提交 `check`、`rerun`。实调 `POST /cases/{case_id}/investigations` 后可查状态，同一操作重放不重复建任务。已有完成结果且输入不变时，普通检查跳过，没有新 Run 或模型调用。事件尚未完成更新时存在下文的越序问题。[Case 页面](https://github.com/wangjuelong26/SpiritHub/blob/63688c2883c731cf78e5aff65e9b7b5c918e5556/web/src/features/soc-cases/CaseInvestigationOverview.tsx#L124) |
| 定时更新及读取 Case | 在事件新诊断已保存后，驱动到期的 Case 扫描器，真实执行 Case 周期任务至完成。任务详情、Case 调查历史列表以及按 Run 定位的详情能读回同一轮，任务关联正式结果。[Case 扫描器](../../../../services/api/app/socai2/case_update_scanner.py#L60) · [历史查询](../../../../services/api/investigation_http/external_routes/case_investigations.py#L30) |

## 差异、影响与优化顺序

| 优先级 | 差异及证据 | 建议的后续验收 |
| --- | --- | --- |
| 历史 P1，09:44 已核新包 | **09:16 正式 Web 用旧镜像。** 当时 Case 页的“准备新一轮”和“启动调查”调用旧写入口。已沿打包后的点击处理追到具体 POST，并在与 21 相同版本的平台路由和原生路由各调用一次，两条旧路径均返回 404。原运行包与 HTTP 回执（本机留存 `checks.json`） | 09:44 已重新核对 8080 实际首页及容器内全部预期静态资源。正式分析员登录后的写入操作未在这次只读核验中执行。部署复核（本机留存 `design-checks.json`） |
| P1 | **目标版事件页缺手动检查。** 路由挂载的组件只读诊断。错误态“刷新事件与诊断”执行的是重新读取。另有能提交 `check/rerun` 的组件，但产品路由未挂载它。对目标事件详情的渲染测试也未出现两个操作。[详情诊断区](https://github.com/wangjuelong26/SpiritHub/blob/63688c2883c731cf78e5aff65e9b7b5c918e5556/web/src/features/security-events/IncidentDetailContext.tsx#L109) · [已有提交组件](https://github.com/wangjuelong26/SpiritHub/blob/63688c2883c731cf78e5aff65e9b7b5c918e5556/web/src/features/investigations/AnalysisTasks.tsx#L37) | 在实际事件详情触发一次普通检查，读到任务受理以及完成、无变化或失败结果，页面刷新后仍能定位同一任务。 |
| 暂缓，保留原复现 | **普通手动 Case 检查可早于事件更新。** 在一个按整事件关联的 Case 中，同一事件又收到一条告警，旧诊断未覆盖它。自动跟随等待，Case 成员关系未新增。此时人工提交普通检查，任务准备阶段就将新告警写入 Case。现有代码按用户来源跳过自动路径的事件终态检查，而上一版设计明确允许手动检查看到全部当前材料。[执行器](../../../../services/api/app/socai2/analysis_case_executor.py#L73) · [跟随条件](../../../../services/api/app/socai2/case_update_scanner.py#L28) · [原设计](../../../../openspec/changes/schedule-streaming-investigation-updates/stage7-case-updates-design-20261115.md#L63) | 本轮按用户意见登记为暂缓，保留原观察，移出近期优化及验收顺序。 |
| P2 | **变化提示不完整。** Case 能提示已保存结论的输入或覆盖范围变旧。事件详情能显示上次发布和最近尝试。任务读取还提供自动资格、到期和下次检查时间。现有字段和目标页面未完整表达“哪笔新材料正在等事件”“哪个关联事件已更新、Case 可以检查”。[任务状态合同](../../../../services/api/investigation_http/analysis_task_contracts.py#L81) · [Case 现有提示](https://github.com/wangjuelong26/SpiritHub/blob/63688c2883c731cf78e5aff65e9b7b5c918e5556/web/src/features/soc-cases/CaseInfoAssessment.tsx#L60) | 用同一条晚到告警依次验证事件待更新、事件完成而 Case 待更新、Case 已覆盖三个状态。分析员能看见变化来源以及适用的手动操作。 |
| P2 | **同一告警追加原始材料可能不触发重诊。** 入库器能保存新材料版本，但事件变化比较使用入选告警 ID、可用分诊和反馈。三者都不变时，单纯材料修订不会改变该摘要。同主体更新的持续接入在既有任务中另有后置边界。[材料修订](../../../../services/fusion/app/services/socai2_sink.py#L144) · [变化比较](../../../../services/api/app/socai2/incident_inputs.py#L36) · [持续接入边界](../../../../openspec/changes/schedule-streaming-investigation-updates/tasks.md#L75) | 先确定哪些修订有业务意义，再分别验证新成员、同一成员新增证据、完全重复投递，确认前两类在应触发时可跟踪、重复投递不空跑。 |
| P2 | **交接材料仍教调用旧接口。** 根交接表写着 `pending_run_id` 和 prepare/start，实调返回首轮任务，线上双方合同已无这两个旧操作。独立 Swagger 还缺 5 个已部署 GET。[交接表](../../../../FRONTEND_BACKEND_HANDOFF.md#L50) · 合同差异清单（本机留存 `checks.json`） | 对齐建案示例、任务轮询、结果定位和独立 Swagger，使用文档能从创建走到调查结果。 |

湖告警交付是否影响正式业务，取决于正式来源走哪条入口。后续可选一个明确依赖湖交付的来源，从交付登记追到告警、事件和首轮任务，才能判断实际覆盖。独立 worker 的进程快照不能推断其他来源停收。[湖交付入口](../../../../services/fusion/app/services/lake_alert_delivery.py#L73) · [部署说明](../../../../deploy/aisoc21/lake-alert-delivery-4c/README.md#L3)

在这些流程问题之后，还有两个已知产品边界。事件诊断的输出约束随入选成员数增长，大事件的覆盖和结果长度宜结合实际预算观察。本轮没有测量线上模型准确率或容量失败率。Case 内的 AI 问答及保存回答是明确预留的 501 接口，常规 Case 调查已单独验证。[事件输出约束](../../../../services/api/app/socai2/structured_output.py#L102) · [已有容量设计记录](../../../../openspec/changes/complete-socai2-investigation-chain/incident-output-structure-audit-20261128.md#L51) · [Case AI 预留入口](../../../../services/api/investigation_http/external_routes/case_ai.py#L42)

## 验证范围

- 本机综合检查采用原生迁移 123–136。合成输入覆盖入库重放、普通与强制触发、操作键冲突、输入不变、同事件后到成员以及跨层顺序。测试主动推进时钟或把合成 Case 的下次检查置为到期，直接驱动扫描器和任务执行器。Redis 轮询、真实模型与外部厂商查询、正式用户登录和 21 上的业务写入未纳入实测。
- 定向复验通过 46 项调查核心测试、28 项 Fusion 测试和 4 项目标 Web 组件测试。两个相关 OpenSpec 严格校验通过。页面测试在固定父提交的临时副本中运行，覆盖事件详情和 Case 的无变化、读回及提交后刷新场景。测试和部署明细（本机留存 `checks.json`）
- 仅将审计报告及结构化核验回执写入仓库。没有变更产品源码、既有交接文档或部署，没有操作正式告警、Case、模型或消费者。临时数据库已移除。
