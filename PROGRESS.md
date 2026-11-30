# 当前进度

两个远端 main 最新已核：socai2 `51963fa4e566965b211c768e4070e9183083eaf3`（main/V1.1），SpiritHub `d54a46ac1a1026286f3b92013654d1c34d8392db`（main），父树 `server` 指向该 socai2 提交。最新交付为统一配置工具、离线安装依赖、部署手册及 U1–U3 验收记录；之前的 Web 打包修正已包含在其历史中。源码提交不代表现场镜像已经重建；本批调查运行源码仍为 `789faaa365e1c291ca49069815cda19fd1320059`，静态业务制品仍为 `63688c2883c731cf78e5aff65e9b7b5c918e5556`，与打包修正分开绑定。源码核对见 [完整 main 交付记录](docs/operations/evidence/main-integration-20261128-01/README.md)。负责人随后明确授权按这两个固定提交部署 21 六组件并验一笔已有材料 Case；现按 [完整部署安排](openspec/changes/complete-socai2-investigation-chain/main-pinned-release-21-20261128.md) 逐组件推进。调查 HTTP 已切换，统筹独立核对新镜像、完整 app/investigation_http 源码、健康及 Q34/Q35/Case POST 注册通过。第 06 份获准回执确认 Fusion、调查执行器、LLM 代理实际加载独立核验通过，平台数据库原生迁移及后端切换完成。报告 12 现已获准读取：修正后的正式 Web 已成功切换，Web/API 现役镜像、完整源码/静态文件、配置、8080 发布端口及正式 HTTP 读取全部通过独立核验；报告 15 曾确认经既有 Windows SSH 跳板恢复本机 8080，health 和页面静态身份通过；负责人随后再次反馈不可达，最新恢复回执及后续部署测试已转交「梳理调查服务部署依赖」。正式平台访问绑定续接、登录后页面与单笔 Case 仍待验收。实际切换按依赖串行，保留原容器和配置作为恢复点。

原有逐轮内容已保留到 [完整 main 交付前快照](docs/handoff/history/2026-11-28-main-integration/README.md)，历史失败、授权范围和未验项不改写为通过。当前入口仍为 [OpenSpec 任务](openspec/changes/complete-socai2-investigation-chain/tasks.md) 和 [前后端交接](FRONTEND_BACKEND_HANDOFF.md)。

## 本轮完整源码与发布交接

| 范围 | 当前安排与证据入口 |
| --- | --- |
| socai2 | 纳入当前所有调查核心、原生 HTTP、Fusion、查阅工作台的生产源码和直接测试，包含 V1.1 已提交的输入过滤依赖、S1/S2/S3 模型异常处理、前序材料归一化、Case 故事/历史/资料等读取及部署/迁移依赖。见 [核心/Fusion/模型清单](openspec/changes/complete-socai2-investigation-chain/core-fusion-model-git-handoff-20261128.md)、[HTTP 完整清单](openspec/changes/complete-socai2-investigation-chain/http-complete-delivery-handoff-20261128.md)。 |
| SpiritHub | 实际 8181 源树已冻结为提交 `837ea616`，在普通独立工作树与远端 main `83a4f5ef` 合并；保留主线扫描、PDF、助手及其他模块更新。前端与平台 bridge/合同/配置一起整合，类型由最终 OpenAPI 生成。见 [整合计划](openspec/changes/complete-socai2-investigation-chain/spirithub-frontend-precommit-audit-20261128.md)、[前端交接](openspec/changes/complete-socai2-investigation-chain/spirithub-frontend-release-handoff-20261128.md)。 |
| 配置与包 | 实际凭据、运行 profile、原始材料、模型原答和生成的工作台快照留本机受控位置；生产源码、配置结构/模板、依赖、迁移及手册入 Git。4173 本机录制与混合演示修改整组保留，不作为生产实现提交；生产组件不依赖该组原型文件。 |
| 最新版本发布 | [21 完整 main 部署手册 §12](docs/operations/investigation-manual-deployment-21-20261127.md#12-完整-main-版本发布2026-11-28)给出组件产物、构建入口、监听/连接字段、依赖顺序、最小验收与回退。本轮沿现有库升级，不额外建库；历史 D1/D2/D3 新库演练仅保留为记录。 |
| 离线配置交接 | 五项 4177 修正随 `20261129t064449294016z-amd64` 完成本地空库验证及 42 原位升级。42 原库、卷、密码和 Kafka 消息保留，两份 ClickHouse 读写连接文件已用对应角色实连。沿原 ACK 使用 43 模型完成分诊、事件诊断与一次 Case 调查，三份结果均经 PG、HTTP、4177 读回。Case 首轮已结束，校验 accepted、结论 uncertain、交付 partial。C2 三个可选背景来源关闭，C6 还登记输入省略、拓扑和待核事项，保持原现场及停止原因。[现场结果与回执](openspec/changes/complete-socai2-investigation-chain/main-pinned-release-21-20261128.md#42-原位升级与原告警调查结果) · [部署与凭据说明](docs/operations/offline-deployment-configuration-20261129.md) |
| 部署后测试与 4177 查阅 | [日常查看方法](deploy/investigation-test/README.md#日常查看告警与执行信息)已完成源码核对、3 项既有本地直接检查及限定独审：4177 通过调查 HTTP 读取告警/事件/Case 及其已保存任务、Run、步骤和工件，日常不要求手工导出。统筹负责 4177 展示、接口接线及页面问题；部署文档、离线打包、8080 访问、模拟投递、清理与后续部署测试统一交给「梳理调查服务部署依赖」。负责人随后经规划会话明确将统一站点配置的代码修改交统筹，规划提供需求并保留现场部署职责。投递 3 个文件及清理 2 个文件已形成未测试草稿，尚无完整 CLI、真实投递或清理验收，[后续两步](openspec/changes/complete-socai2-investigation-chain/main-pinned-release-21-20261128.md#离线部署后的可见验收与定向清理2026-11-29)保持未完成。 |

4177 的[已保存执行查阅修正](openspec/changes/complete-socai2-investigation-chain/workbench-inspection-20261129.md)按步推进：旧 Run 沿真实 task/attempt 读取；损坏账本不阻断初始化；异常模型响应、目录未读全与未保存分开；完整工件正文保留原件、错误和下载。前五步本地直接检查及限定源码独审通过，已交规划会话统一提交、打包部署。继续核任务、历史轮次、冻结来源和完整目录后，第六步补齐既有 Responses 协议的提示词/原答预览，保留原生状态、未完成原因和错误，不从有正文推断成功；7 项本地直接检查通过；独审补正空正文消息状态后，5 项定向复验和限定复审通过。本步源码、用法及未验边界已一并交规划会话。本会话未部署、未新增真实测试，现场实际加载与查阅由规划会话统一核验，未宣称每条真实记录均已通过。

[统一站点配置](openspec/changes/complete-socai2-investigation-chain/site-configuration-20261129.md)已在原 1.42 用 `20261129t103630298778z-amd64` 工具执行导入和显式更新。运维维护私密 `~/socai2-42-site/site.json`。本批部署只读核验了现有模块、依赖和原 Case，操作中没有重建容器或投递消息。准备机与现场的合并报告已获负责人审阅脱敏及限定读取确认，统筹独立复核通过：模块加载、依赖连接、原 Case 的 HTTP/4177 一致性及密码、配置、容器、卷、Kafka 位点保留均通过。代码、部署手册及[公开验收记录](docs/operations/evidence/unified-site-config-20261129/README.md)按本轮授权同步两个 main，复用已有验证，不重复测试。[操作手册](deploy/offline/standalone/README.md#已有站点导入及更新统一配置) · [本批操作及报告位置](openspec/changes/complete-socai2-investigation-chain/site-configuration-20261129.md#u3-原站点部署与最小验证)

整合中发现的实际阻断按最小范围修正：原生 HTTP 日志接入回到 adapter 边界，保持真实日志和错误响应；合同测试精确识别已确认的事件判定与既有描述增量，不改告警合同。平台合同以当前原生注册为准，保留事件详情已发布诊断/最近尝试；不能复活已经退役的公开 prepare/start 或手动告警执行入口。没有新增按测试样本分支、虚构默认值或用于伪装成功的业务实现。

最终源码核对：原生 HTTP 定向 4 项、平台 bridge 定向 34 项、前端受影响失败项的定向复验、类型检查及生产构建通过。三个 OpenSpec change 严格校验通过；平台 212 条非 SOC 路径及 378 个可达组件与 main 保持一致。前端构建保留主线扫描模块混合导入及分块大小提示，未另开无关优化。

## 最近真实执行与独立验收

- S1/S2/S3 输入拒绝、无效响应及无回复/超时/取消的本地处理与动态查阅已完成定向验证和独审。前序材料修正只复用已有引用归一化，不改原件、范围、摘要或正文校验；旧 profile 夹具失败及原批次失败保留。
- 最近一笔原生 Case 重跑已完成；C3/C6 有完整 JSON 原答，真实模型结果已保存并由当前 Case 采用。实际结论为待核实、部分交付，正文质量未审，不能称为完整交付或准确性通过。8181 调查概览、历史与固定结果页已核对保存来源。
- 原生固定 Run 的 Case 定位在该批返回 404，源码核明是冻结 HTTP 未注册新 Q34/Q35 路由；当时只切执行器，不能用通用 Run 详情替代该接口追认。当前完整 HTTP 源码已含依赖，仍须在整栈正式发布后核实际加载和同源读回。
- 4177 的新增最小报告已获负责人审阅脱敏与限定读取授权。统筹已核实际动态请求、同 Run/步骤目录、所选模型输入/输出及保存错误读取；私密离线归档与动态服务分开。只读首个配置页，工件目录未读全，没有浏览器视觉验收或额外模型调用。

原始运行回执及模型正文留在受控批次中，不随本次源码推送。代码/替身检查、真实 PG/HTTP 读回、浏览器显示和模型正文质量分别记录。

## 仍需保留的工作边界

| 项目 | 状态 |
| --- | --- |
| 事件输出精简 | 已完成 [结构审计与最小方案](openspec/changes/complete-socai2-investigation-chain/incident-output-structure-audit-20261128.md)，逐成员正文造成增长的原因已明确；提示、输出 Schema 和装配仍未实施，不混入当前发布。 |
| 完整线上组合 | main 整合与本地检查不能替代普通平台 POST、Q34/Q35、全部页面字段及实际容器加载验收。发布时按最终同版完整包核对，保留已知 404 和旧失败。 |
| 产品迁移剩余项 | 保留主线正式结果采用预览及令牌流程，本轮没有追加真实采用写入。部分引用/响应/附件与图的交互按 [逐页对照](openspec/changes/complete-socai2-investigation-chain/case-detail-4173-8181-comparison-20261126.md)、[当前问题](docs/investigation/current-issues.md)保持各自已验/未验口径；Case AI 写入仍为保留接口，G1 图保持只读，不以本次提交核销整个页面或 change。 |
| 后续模型与数据功能 | 事件输出方案、按环节提取/向量查询、两轮多行为数据、知识适用与后轮影响等依原任务推进。已决定后置的模型正文质量不追加采样追认；程序阻断继续按实际问题修复。 |
| OpenSpec 收口 | `complete-socai2-investigation-chain`、流式范围及内部可信 HTTP 仍保留未完成任务。本批是负责人明确要求的完整源码阶段交付，不归档未完成的 change。 |

本机 8080 当前可达性尚待确认：报告 15 曾确认经既有 Windows SSH 跳板恢复及健康/静态身份通过，但负责人随后再次反馈无法访问，不能沿用旧回执宣称当前正常。平台会话已收口新一轮恢复和执行会话退出后的复核，无在途操作；新私密回执的实际值尚未获本会话审阅，已连同源码、持续化方案及读取范围交给「梳理调查服务部署依赖」。后续由该会话核对当前通道及是否持续受管。操作说明见 [本机 SSH 接入](docs/operations/mac-ssh-relay-20261107.md)。

本轮下一步：由「梳理调查服务部署依赖」接续 8080 恢复核验、未完成工具与一轮真实 Kafka→告警分诊→事件诊断→Case→8080/4177 验收；不再叠加旧安排中的额外 Case，已有 send-intent 与任务绑定保留，未知请求不重发。原调查核心、HTTP、平台执行会话均已停在安全边界，后续由新负责人调度。当前会话处理 4177 展示与接线。统一配置 U3 已独立验收通过，代码、手册及获准记录已同步 socai2 main 与 SpiritHub main 的 server 引用。规划已从固定 main（`51963fa4`）打出离线包 `20261129t134730944847z-amd64`，核对 11 个镜像和 72 项校验清单。1.42 已移除六个应用容器供负责人手动重部署，五个基础服务继续运行，原卷、密码和应用镜像保留。[清理回执](openspec/changes/complete-socai2-investigation-chain/site-configuration-20261129.md#142-手动重部署前的服务清理2026-11-30)。新包的 4177 取自固定 main，现场此前冻结的五处修正仍随原 U3 介质保留。[介质位置、同版核对与工作台差异](openspec/changes/complete-socai2-investigation-chain/site-configuration-20261129.md#u4-交付结果)。11-30 新增的 U5 已按负责人选择将离线内置 PG 新装默认改为账号密码、无 TLS，旧站点配置保留；三个定向检查及十项既有配置检查通过，规划限定源码独审未见阻断，已交其核包；代码随本批 Git 交付，尚未实连或更新 U4 包。[本步记录](docs/operations/evidence/standalone-pg-password-default-20261130/README.md)。U6 已补入三份公开知识/图库文件的固定 Git 打包来源，临时归档的路径、字节及校验清单核对和规划限定源码复核通过，已交其接续成包；代码随本批 Git 交付，未修改 U4 包或服务。[U6 记录](openspec/changes/complete-socai2-investigation-chain/site-configuration-20261129.md#u6-随包公开知识与图库文件2026-11-30)。U7 已补齐无宿主 Python 的统一/分步部署方案、规格与任务，实施前 strict 通过；固定工具来源获取遇到代理 503，规划只读核明 Python 缓存可用，尚缺 Docker CLI/Compose 可追溯离线来源，按要求停在实际构建前。两个新入口和配置维护包装尚未交付或实跑，待来源恢复后先完成 U7.1；未改代理、U4 或现场。本批按负责人继续指令执行[Git 交付](openspec/changes/complete-socai2-investigation-chain/git-delivery-preparation-20261130.md)：4177 修正和部署修正已分别提交为 `2bea6ff4f`、`5c0974e54`，最后一笔纳入页面助手两份接口文档、交接入口和本段状态。代码基线以包含本段的 socai2 提交为准，统一同步 `V1.1/main`，SpiritHub `main` 仅更新 `server` 引用；不重建介质、不部署。案件问答的两个 POST 仍返回 501，文档不代表功能已接通。原型、投递/清理草稿及其他并行修改保留；步骤未验和模型质量边界保持。实际过程见 [本批阶段回执](docs/operations/evidence/main-pinned-release-21-20261128-01/README.md)。
