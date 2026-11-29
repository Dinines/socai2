# 当前进度

已完成两个 main 的源码交付与远端读回：socai2 `789faaa365e1c291ca49069815cda19fd1320059`（main/V1.1），SpiritHub `63688c2883c731cf78e5aff65e9b7b5c918e5556`（main），父树 `server` 指向该 socai2 提交。源码核对见 [完整 main 交付记录](docs/operations/evidence/main-integration-20261128-01/README.md)。负责人随后明确授权按这两个固定提交部署 21 六组件并验一笔已有材料 Case；现按 [完整部署安排](openspec/changes/complete-socai2-investigation-chain/main-pinned-release-21-20261128.md) 逐组件推进。调查 HTTP 已切换，统筹独立核对新镜像、完整 app/investigation_http 源码、健康及 Q34/Q35/Case POST 注册通过。第 06 份获准回执确认 Fusion、调查执行器、LLM 代理实际加载独立核验通过，平台数据库原生迁移及后端切换完成；正式 Web 在就绪等待时限内未通过，8181 和单笔 Case 仍受该前置阻断。实际切换按依赖串行，保留原容器和配置作为恢复点。

原有逐轮内容已保留到 [完整 main 交付前快照](docs/handoff/history/2026-11-28-main-integration/README.md)，历史失败、授权范围和未验项不改写为通过。当前入口仍为 [OpenSpec 任务](openspec/changes/complete-socai2-investigation-chain/tasks.md) 和 [前后端交接](FRONTEND_BACKEND_HANDOFF.md)。

## 本轮完整源码与发布交接

| 范围 | 当前安排与证据入口 |
| --- | --- |
| socai2 | 纳入当前所有调查核心、原生 HTTP、Fusion、查阅工作台的生产源码和直接测试，包含 V1.1 已提交的输入过滤依赖、S1/S2/S3 模型异常处理、前序材料归一化、Case 故事/历史/资料等读取及部署/迁移依赖。见 [核心/Fusion/模型清单](openspec/changes/complete-socai2-investigation-chain/core-fusion-model-git-handoff-20261128.md)、[HTTP 完整清单](openspec/changes/complete-socai2-investigation-chain/http-complete-delivery-handoff-20261128.md)。 |
| SpiritHub | 实际 8181 源树已冻结为提交 `837ea616`，在普通独立工作树与远端 main `83a4f5ef` 合并；保留主线扫描、PDF、助手及其他模块更新。前端与平台 bridge/合同/配置一起整合，类型由最终 OpenAPI 生成。见 [整合计划](openspec/changes/complete-socai2-investigation-chain/spirithub-frontend-precommit-audit-20261128.md)、[前端交接](openspec/changes/complete-socai2-investigation-chain/spirithub-frontend-release-handoff-20261128.md)。 |
| 配置与包 | 实际凭据、运行 profile、原始材料、模型原答和生成的工作台快照留本机受控位置；生产源码、配置结构/模板、依赖、迁移及手册入 Git。4173 本机录制与混合演示修改整组保留，不作为生产实现提交；生产组件不依赖该组原型文件。 |
| 最新版本发布 | [21 完整 main 部署手册 §12](docs/operations/investigation-manual-deployment-21-20261127.md#12-完整-main-版本发布2026-11-28)给出组件产物、构建入口、监听/连接字段、依赖顺序、最小验收与回退。本轮沿现有库升级，不额外建库；历史 D1/D2/D3 新库演练仅保留为记录。 |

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

本轮下一步：提交已通过的 Web 打包修正与两边部署文档，再按保存的原配置只切换正式 Web，完成平台及8181读回。负责人已授权读取报告 10：上一笔独立读取在取得文件前失败；沿已绑定引用重新读回后，全部公共文件与冻结制品一致，前后镜像身份保持，独立候选验收通过。报告 09 的构建、原 UID 配置/静态读取、公共权限与 recipe 核对继续有效，不再重建候选。原 Web 已恢复，API 保持；旧失败保留，迁移/API及其他已通过组件不重放。两边文档与最小 Dockerfile 补丁已通过限定源码独审，自有文档首笔提交为 `1c53ae5b7`，本次提交补齐复验回执和父修正。实际过程见 [本批阶段回执](docs/operations/evidence/main-pinned-release-21-20261128-01/README.md)。

8181 和单笔 Case 尚未完成本批验收。Case 条件入口源码独审已通过，正式平台、dispatcher 及四组就绪必须与实际读回同源；原有条件释放/只读跟踪目录保留。Web 成功后用新回执与新本地步骤目录接续，业务操作沿已冻结的 operation key，先查既有 send-intent 与跟踪绑定，不重发未知请求。原型及其他并行修改不混入本批提交。
