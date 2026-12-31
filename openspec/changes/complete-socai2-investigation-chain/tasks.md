# 当前工作清单与任务

2026-11-25当前落点：[五会话分工](integration-coordination-audit-20261124.md#当前会话分工与任务对齐)保持，指定OCSF组告警第4步三笔单条、两笔批量正常管理/反馈及独审已通过，负责人8181人工查看已开始，本轮[截图反馈](alert-chain-acceptance-plan-20261124.md#11月25日人工查看反馈侧栏结论与置信度来源)已完成侧栏/检测卡展示修正及精确告警原因定位；[12项功能字段](alert-required-fields-review-20261125.md)已由核心确认并独审；Fusion 常驻及独立交付评分配置已启用，首次接收正例由后述单条补验取得。负责人现已明确授权补齐接收规则映射、源置信度展示和 AI 空值说明，按[本轮分步方案](alert-chain-acceptance-plan-20261124.md#11月25日本轮补规则映射源置信度和-ai-空值说明)由模块会话实施、统筹独审；规则映射候选及同源快照已通过直接检查和独审；同材料来源展示和 AI 空值说明均已通过8181读回及独审，AI 提示候选也通过；负责人再次授权后，两文件21限定发布已完成：新调度器加载新提示并正常调度，独立规则接收源码安装及加载通过。统筹另行SSH核运行配置、挂载和指纹，发布后8181同一告警／材料只读显示核对通过，[本轮限定独审](../../../docs/operations/evidence/alert-rule-source-confidence-20261125-01/independent-release-resume-review.json)收口。上轮零执行审核超时回执保留；该发布步骤未覆盖首接收与新模型，由后述单条补验接续。负责人随后明确允许原批准组1条仅换测试UID，已完成[单条正常链补验及独审](../../../docs/operations/evidence/alert-score-first-receive-20261125-01/independent-closeout.json)：1次Kafka ACK、首次created、规则与Fusion分数／因子持久保存、正式HTTP及8181详情／刷新同源读回通过。新提示的真实A请求仅1次，Run completed／交付complete，原答confidence仍为null并一致保存；AI数值正例未取得，null理由语义未验，未追加采样。4177同Run已读回；既有自动I另运行1次，未手动扩Case。当前交负责人再看8181，后置模型质量及其他告警缺口保持。[事件功能、测试方法、接口与分工规划](incident-integration-acceptance-plan-20261125.md)已按负责人最新要求改为先实施页面：4173为主基准，8181列表及预览已按[页面回执](incident-list-preview-handoff-20261125.md)完成修改和限定独审，告警本批 Git/21 已完成，负责人已明确继续事件；页面2上轮10项定向检查、类型检查、隔离Chrome和[限定独审](../../../docs/operations/evidence/incident-detail-ui-20261125-01/independent-review.json)保留原范围；负责人随后指出详情内容出入及列表占位，模板复核确认产品对齐未完成，已按[人工反馈复核](incident-integration-acceptance-plan-20261125.md#人工反馈复核详情内容与列表占位)重开。当前先核原因，再按概览、关系图、列表聚合和明细页逐步修正。本步没有业务写入、模型调用、提交、推送或后端部署。事件页原任务保持未完成；Case及跨模块联合验收后置，既有自动处理保持。告警相似历史候选及定向检查通过，非空/续页/双边原件等缺证仍按[独立验收表](alert-chain-acceptance-plan-20261124.md)记录，不扩大为全库或整模块通过。[统一Run交接](backend-resume-handoff-20261124.md)保留为必要依赖参考。组织者负责方案及独立验收，具体修改仍由模块会话执行；[11-24组织审计](integration-coordination-audit-20261124.md)、[11-19接入审计](independent-integration-audit-20261119.md)及历史失败保持原范围，不以规划完成核销业务任务或change结束验收。

主调查 **31/41**，全部任务编号、描述及勾选状态保持。当前程序交付和未完项分别见[PROGRESS](../../../PROGRESS.md)、[问题清单](../../../docs/investigation/current-issues.md)及[11-14评审](../../../docs/investigation/investigation-current-review-20261114.md)。逐批实施流水已移入[11-14整理前任务记录](../../../docs/handoff/history/2026-11-14-investigation-cleanup/snapshots/openspec/changes/complete-socai2-investigation-chain/tasks.md)，旧失败和验收边界不变。

## 当前范围与顺序

- [x] [21 功能接通与直接验收](investigation_interfaces/flow-enable-21-20261230.md) 八项已验。平台四警三事件，双成员案件部分交付，八份建议可读。湖侧三项联验材料转待复核，已恢复轮询。

- [x] [21 本轮交付与新批验收](investigation_interfaces/flow-release-21-20261230.md) 已完成发布和验证。调查部分交付，模型建议有未通过项。

**案件工作台与响应建议** · 2026-12-28 · [阶段设计与逐步验收](investigation_interfaces/case-workspace-and-advice.md)。第 1 至 14 步、第 16 至 17 步已按本地范围验收。第 15 步反例实测遇模型超时，未生成正式结果。真实模型输入和正文局限见第 12、15 步。攻击链路及人工标记已在本机发布。真实模型、测试替身与现场边界分开记录，未更新 21。

- [x] 1. 整合 SpiritHub 案件详情为四个常用入口，保留 11 个页面及深链，核分组、切换、折叠、返回和任务隔离。[本地验证及边界](investigation_interfaces/case-workspace-and-advice.md#第一步本地验证)
- [x] 2a. 固定三层建议动作、类别和对象条件，校验模型选择、范围、交付结构与机器合同，直接采用新规范。[合同及序列化读回](investigation_interfaces/case-workspace-and-advice.md#响应建议类型与合同验证)
- [x] 2b. [三层独立建议任务、工件及只读端口](investigation_interfaces/response-advice-tasks.md)，验证同主体、同判断版本、同轮存读，以及无来源、越界、迟到和未生成。[隔离 PostgreSQL 与接口验证](investigation_interfaces/response-advice-tasks.md#本地直接验证)
- [x] 3. 告警首选建议生成与详情读取，核良性、缺证和原有升级判定。[硅基流动分诊、独立建议、落库与页面验证](investigation_interfaces/response-advice-alert.md#本地直接验证)
- [x] 4. 事件整体建议生成与详情读取，核单次及分批成员覆盖和例外。[事件真实模型、内部操作和页面验证](investigation_interfaces/response-advice-incident.md#本地直接验证)
- [x] 5. [案件建议生成与资料页读取](investigation_interfaces/response-advice-case.md)，核采用来源、人工改判、固定轮回看和三层精简展示。[本地验收](investigation_interfaces/response-advice-case.md#本地直接验证)
- [x] 6a. [案件图谱活动与候选路径](investigation_interfaces/attack-chain-v1.md)，核同轮依据、仅告警、缺图和无依据不连边，验证发布与原版读回。
- [x] 6b. 案件读取与调查图谱默认攻击链路，核定向选轮、证据查看和对象关系切换。
- [x] 7. [节点与关系复核](investigation_interfaces/attack-chain-v1.md#人工复核与版本)，核新旧版本、证据、协作返回和过期提交。
- [x] 8. [本机发布与独立复核](../../../docs/operations/evidence/case-attack-chain-20261228-01/README.md)。核对报告原版可回查、单项复核前后版和仅直接引用的当前案件建议待重评。完成[交接](../../../docs/integration/case-attack-chain.md)与本地记录。其他调查任务仍按原范围推进，整个 change 未归档。

**攻击链路的来源和人工标记** · [范围、依赖与验收](investigation_interfaces/attack-chain-context.md) · [本机回执](../../../docs/operations/evidence/case-attack-context-20261229-01/README.md)。

- [x] 9a. 从冻结的成员材料和同版分诊解释取得 ATT&CK 标注。核原件、角色、版本、落库与读回。
- [x] 9b. 复核增加可能入口与关键活动的人工标注和撤回，核证据、版本及办理限制。
- [x] 9c. 图谱内分开展示证据与研判，核原件、产品桥接、标记和回看。
- [x] 9d. 原版报告补活动及依据摘要。核受控 C6、产品页面、独立审查和本机发布，保留旧案。

**原轮活动与对象图** · [方案和验收](investigation_interfaces/attack-chain-objects.md) · [查阅回执](../../../docs/operations/evidence/case-attack-objects-20261229-01/README.md)

- [x] 10a. 依冻结字段定位活动涉及对象，核同名隔离和原图约束。
- [x] 10b. 接入对象关系原图、原件与返回定位，核旧路径及空态。
- [x] 10c. 本机五案验证、独立审查、交接及本机查阅。

**案件复核前后变化** · [业务目标与步骤](investigation_interfaces/attack-chain-review-diff.md) · [本机回执](../../../docs/operations/evidence/case-attack-review-diff-20261229-01/README.md)

- [x] 11a. 核对相邻版本，区分直接复核、标记及联动变化。
- [x] 11b. 按需展开复核记录，核无额外读取及历史定位。
- [x] 11c. 原五案本机复验、独审、交接及发布。

**链路与建议真实模型联验** · [材料、边界及验收](investigation_interfaces/attack-chain-live-case.md) · [本机记录](../../../docs/operations/evidence/case-attack-full-sf-20261229-01/README.md)

- [x] 12a. 核对隔离数据库、模型配置、分词和运行条件。
- [x] 12b. 新测试案经真实模型调查，验证链路、报告、采用与独立建议。
- [x] 12c. 本机产品、数据库与 4177 读回、审查、交接。

**案件来源筛选** · [范围和验收](investigation_interfaces/case-source-scope-projection.md) · [同材料对照](../../../docs/operations/evidence/case-source-scope-20261229-01/README.md)

- [x] 13a. 核对材料路径、引用及三个阶段的多传现象。
- [x] 13b. 精确过滤接入来源，核对原件、业务字段和引用隔离。
- [x] 13c. 同材料离线重建、对照原案、审查和交接。

**案件活动时间与建议** · [处理范围与验收](investigation_interfaces/case-activity-time.md) · [本机回执](../../../docs/operations/evidence/case-activity-time-20261229-01/README.md)

- [x] 14a. 新建议明确活动时区，发生时间与建议时机分开。
- [x] 14b. 链路时间对照和建议回到本轮原版。
- [x] 14c. 独立新批生成验证、复审、本机发布和交接。

**案件网络归属与会话依据** · [范围和验收](investigation_interfaces/case-network-boundary.md) · [中断记录](../../../docs/operations/evidence/case-network-boundary-20261229-01/README.md)

- [x] 15a. 明确成员联系问题的网络归属依据，直接验证输入范围。
- [x] 15b. 用同账号同地址、不同会话的新案件做一次真实反例联验。
- [x] 15c. 结果和原轮读回、4177、页面与独立检查。

**中断调查和链路入口** · [范围和验收](investigation_interfaces/case-interrupted-chain.md) · [本机回执](../../../docs/operations/evidence/case-interrupted-chain-20261229-01/README.md)

- [x] 16a. 从无采用判断的链路页回到同案历史，简化中断说明并验证。
- [x] 16b. 第七案与原有完成案例两端读回，独立审查与本机交付。

**从原报告查看活动和独立建议** · [范围和验收](investigation_interfaces/case-report-links.md) · [本机回执](../../../docs/operations/evidence/case-report-links-20261229-01/README.md)

- [x] 17a. 区分报告提议与采用后建议，固定同一来源。
- [x] 17b. 报告按原版活动定位，保留原件和下载。
- [x] 17c. 案件实测、独立审查、本机交付。

**第七案超时与不同会话验证** · [诊断、设计与验收](investigation_interfaces/case-siliconflow-timeouts.md) · [本机回执](../../../docs/operations/evidence/case-sf-timeouts-20261229-01/README.md)

- [x] 18a. 分清两次中断，验证实际策略、流停滞保护与只读回放。
- [x] 18b. 第八案独立执行及存读。初判完成，最终输出仍停滞，完整验收未通过，转 18b1。
- [x] 18b1. 核对收尾结构说明、抑制单 token 重复的请求和保留原合同。
- [x] 18b2. 第九案模型收尾完整，逐句校验拒收。保留失败及未验下游。
- [x] 18b3. C6 标准流式单句约束与原始答复只读复核。
- [x] 18b4. 约束生效后以独立案件验证真实判断、采用、链路与建议。
- [x] 18c. 核对本机页面与运行记录，整理对接设计和回执，独立审查。

**调查报告阅读版** · [设计与验收](investigation_interfaces/case-readable-report.md)

- [x] 19a. 从同一交付整理业务摘要、活动和依据，核阅读版导出与证据边界。
- [ ] 19b. 接入现有报告页并验证原件、原版定位、待核问题、建议、下载和本机页面。
- [ ] 19c. 完成本机版本核实、对接交接与独立审查。

**案件详情第二轮** · [页面、合同边界及分步验证](investigation_interfaces/case-workspace-and-advice.md#案件详情第二轮)。只在本地开发验证。

- [x] 20a. 案件详情改为单排导航，报告一级入口和调查记录顺序、旧路径及上下文定位通过直接验证。 7 个组件测试文件、148 项通过，`npm run typecheck` 通过。首测组件变量重名，次测发现重复全部任务入口，均已修正。未以本步验证时间线内容及站点。
- [x] 20b. 攻击链路按真实大类与证据关系展示，核多节点、分支交叉、孤立活动、复核和原版。 链路图、对象与证据定位 4 个文件 39 项和类型检查通过。17 活动、20 联系为组件构造，验证同端点双联系、分支、交叉、未连线、邻接高亮与只读原版。首测 JSX、类型及重复入口问题已修正。
- [x] 20c. 仅用告警与关联事件构成时间线，核发生时间、身份与不完整状态。 时间线及相关页 7 个文件 77 项、类型检查通过。混排、缺时、不可信事件、起止冲突、权限、截断及分批读取均有定向用例。旧案件故事从调查记录进入。
- [x] 20d. 概览优先呈现判断和建议，War Room 组织题下任务并保留独立任务和反馈入口。 8 个文件 153 项及类型检查通过。包括首屏顺序、任务跨页及旧版反馈回原题、题外任务、原题缺失及回执状态。仅组件测试使用模拟写接口。
- [x] 20e. 本机产品入口、交互和交接核验，区分模拟用例与真实服务结果。 [release20c 验收记录](../../../docs/operations/evidence/case-detail-navigation-20261229-01/README.md)。244 项定向测试、类型检查和构建通过。7 案本机读取，4 种宽度下逐页核对。混合事件、复杂图和题下反馈用独立浏览器测试资料。未提交业务写入，未发布到 21。
- [x] 20f. 在 War Room 里办理问题、委托、讨论与附件，核对反馈、来源和关闭后的页面位置。 8 个测试文件共 138 项及类型检查通过。任务原位编辑与版本阅读复用现有抽屉，核对题下反馈、第二页任务和未关联任务。实际浏览器见 20j。
- [x] 20g. 处理记录原位查看，主导航回到栏目起点，核验固定链接和链路图例。 导航、图谱、历史、处理记录等 8 个文件 132 项及类型检查通过。直达地址保留查询与锚点，主导航回栏目起点，报告保留固定版本。
- [x] 20h. 在成员告警下同时核对对象与证据，验证无对象的证据及按告警筛选。 6 个文件 70 项及类型检查通过，含无对象证据、共用证据、定位失败、分页与材料换版。成员表的资产请求在对象分页单测中隔离。
- [x] 20i. 时间线补充原件事实，核验来源、缺失、权限、时间和成员定位。 5 个文件 44 项及类型检查通过。核对错告警、错原件、无权限、首屏有界读取、未知时间和事件区间。
- [x] 20j. 本机产品复核、浏览器验收与交接，不发布到 21。 [本机页面验收](../../../docs/operations/evidence/case-detail-flow-20261229-01/README.md)。`release20f` 实际响应已核对构建，7 案与 4 种宽度导航通过。最终 22 个测试文件 249 项、类型检查和构建通过。独立任务人员目录为空，有反馈任务和复杂链图使用模拟材料，未提交业务写入。
- [x] 20k. 移除案件手工发布证据入口、弹窗及专用前端请求，核对有编辑权限时的目录、原件和轮次浏览。 证据与原件 2 个测试文件 11 项通过，含可编辑案件不显示发布按钮、来源定位及按轮次读取。本机页面与 20l 合并复查。
- [x] 20l. 统一案件页头及 War Room 操作尺寸，验证点击、窄屏和桌面布局，合并 20k 在本机验收。 [本机操作与证据复查](../../../docs/operations/evidence/case-detail-actions-20261229-01/README.md)。`release20i` 的案件页头与 War Room 操作均高 36 px。通过 7 个文件 130 项、类型检查、构建及 6 种宽度检查，实测证据切换与原件引用，未发布到 21。
- [x] 20m. 按调查问题组织委托、反馈和下一步，验证筛选、当前人、版本及返回原题。独立任务按需展开。 5 个文件 117 项分步核对通过，类型检查通过。旧版和取消委托不计入当前反馈，筛选时可从进展定位原题，加载失败不生成空任务列表。
- [x] 20p. 清点平台案件路径下每个方法和地址，按真实调用和保存对象给出保留、合并、条件显示或不开放的理由，另列跨域与停用入口。与生成合同逐条比对，核对原生和平台特殊路由。 [清单](../../../docs/integration/case-workspace-actions.md) 对照生成合同 58 个路径、70 个操作，缺失、额外及重复均为 0。另核对管理、问题、任务、平台文件、计划和预留路由。只说明合同与可达性。
- [x] 20q. 统一列表和详情的案件管理能力，移除隐式编辑与重复提问入口，按对象区分判断、问题、任务和链路复核。核对管理、结案、只读、原题链接和回读。 9 个文件 161 项及类型检查通过，覆盖不同页签同一表单、结案与重开互斥、未完任务确认、原题登记和委托、原链接返回。前端替身验证，未写真实案件。
- [x] 20n. 将判断补充说明和复核放到概览，独立阶段稿归报告，最近调查发现归记录，保留办理、来源和只读历史。 7 个文件 143 项及类型检查通过。判断版本、补充说明、原题回应、切案、只读和阶段稿按各自来源核对，前端替身覆盖保存后读回。
- [x] 20o. War Room 保留进展摘要、调查问题和案件讨论，核对判断与反馈各自来源、附件、不同宽度及本机产品操作，不发布到 21。 [本机核对](../../../docs/operations/evidence/case-workspace-actions-20261229-01/README.md)使用真实只读站点和隔离模拟的非空问题。13 个文件 194 项、类型检查、构建及 1440、1024、390 宽度通过。办理写入用前端替身验证。
- [x] 20r. 区分案件办理与历史响应计划审批。案件内报告只按需读历史审阅和回执，核对指定来源、无记录、无读取条件和独立入口不变。 专项 3 文件 33 项、联合 15 文件 221 项和类型检查通过。七个本机报告未显示案件内审批操作。受限记录由组件替身核对。[验证范围](../../../docs/operations/evidence/case-workspace-actions-20261229-01/README.md)。
- [x] 20s. 取消案件办理期限。先收口原生资料读写、案件视图和 CSV 字段，验证分类更新、清空、旧字段拒绝、版本冲突及落库读回。再同步平台和前端合同，清理管理、列表、详情及导出，验证重提、任务期限独立、宽窄屏显示和本机预览。 [本机验证与边界](../../../docs/operations/evidence/case-classification-20261229-01/README.md)。案件分类接口、列表、资料、导出及管理入口已对齐。保留 V1 物理列，未迁移数据或发布到 21。
- [ ] 20t. [本机复杂案例](investigation_interfaces/case-workspace-and-advice.md)由真实 Kafka OCSF 告警开始，核入站及 Fusion、告警和事件，再到人工升案、调查、攻击链和本机页面。区分原样本与合成扩展，未验部分单列。 [两批回执](../../../docs/operations/evidence/case-kafka-ocsf-20261229-01/README.md)核对到草稿。两案初判调用状态均未知，整案正式发布未通过。
- [x] 20u. [对象与证据](investigation_interfaces/case-workspace-and-advice.md)自动登记原件中的冻结对象，按成员及材料版本验证，避免把未加载成员当作未关联。单独核对旧案原件查阅与新案正式关联，不改写旧目录。 [7 份原件与 29 条真实对象引用、历史原案及宽窄屏复核](../../../docs/operations/evidence/case-kafka-ocsf-20261229-01/README.md#对象与证据页修正)通过。

**事件综合 V5 修订 3 部署到 21** · [实施与验收](investigation_interfaces/implementation-plan.md#事件综合-v5-修订-3-部署到-21) · [本批结果](../../../docs/operations/evidence/investigation-v2-incident-v5-release-20261217-01/README.md)

- [x] 00、09 · 核新旧协议、范围与独立验收，提交候选，保留未提交工作和回退版本。
- [x] 07 · 核对 21 调查 HTTP 服务、调度器、加载的修订与非计费验证。
- [x] 08 · 仅一件合成小案，检查 Kafka 增量、分诊、事件、升级、首次调查、记忆及读取。
- [x] 00 · 核验[实测边界与交接](../../../docs/operations/evidence/investigation-v2-incident-v5-release-20261217-01/README.md)，分开记录 21 真实单案、隔离分批检验与尚未验证的真实大案。

远端核对随本批提交执行，以快进后 main、V1.1 与 SpiritHub 的 server 引用三方读回为准。

**事件综合 V5** · [分工、合同与验收](investigation_interfaces/incident-synthesis-v5.md) · [实施次序](investigation_interfaces/implementation-plan.md#事件综合-v5-实施次序)

- [x] 00、02、05、08 · 对照 V4 实测和实际局部字段，界定三方职责、直接绑定、预算、接收、调查读回及验收口径。
- [x] 08、02 · 显式版本、同轮候选分组、冻结范围与独立预算预检，保留旧单次及 V1–V4。见[规划与交接复核](../../../docs/operations/evidence/investigation-v2-incident-v5-20261216-01/README.md#规划和交接复核)。
- [x] 02、05、08 · 直接绑定、反证与改判校验、原件签收和拒因通过小案及[56 条同源离线对照](../../../docs/operations/evidence/investigation-v2-incident-v5-20261216-01/README.md)。
- [x] 05 · 隔离 PostgreSQL 验事件采用和全量调查读回，另核部分入案、证据范围、仅重排与方向变化。见[存读和记忆验收](../../../docs/operations/evidence/investigation-v2-incident-v5-20261216-01/README.md)。
- [x] 08、05、00 · [同源模拟局部加单次真实综合](investigation_interfaces/implementation-plan.md#事件综合-v5-单次真实复验)执行与时序核对完成。[本批失败记录](../../../docs/operations/evidence/investigation-v2-incident-v5-live-20261216-01/README.md)显示等待响应头超时，未取得原答、用量或签收结果。没有重试。
- [x] 05 · [综合超时核验](../../../docs/operations/evidence/investigation-v2-incident-v5-timeout-20261216-01/05.md)通过。隔离调度已核局部记录、最后一步未知、旧判断与 C1 读回。已更正异常测试夹具。
- [x] 08、02、00 · 核实[本机网关的可观测边界](../../../docs/operations/evidence/investigation-v2-incident-v5-timeout-20261216-01/08.md)与[同源模拟输出负担](../../../docs/operations/evidence/investigation-v2-incident-v5-timeout-20261216-01/02.md)。显式沿用只做断网对照，未切新协议。
- [x] 02、08 · [单次隔离回放与网关计时](design.md#事件综合回放的网关计时)。同一随机标识摘要核上游等头、正文未齐、完整返回及旧配置兼容。见[回环验收](../../../docs/operations/evidence/investigation-v2-incident-v5-timeout-20261216-01/08.md)。
- [x] 02、00 · 客户端结束回执固定当时可见的网关阶段，另读晚到记录，核实快照、原超时和单发次数不变。见[客户端复核](../../../docs/operations/evidence/investigation-v2-incident-v5-timeout-20261216-01/02-client.md)及[联合复核](../../../docs/operations/evidence/investigation-v2-incident-v5-timeout-20261216-01/README.md#联合复核)。
- [x] 08、05、00 · [同源 56 条单次真实综合与分段计时](investigation_interfaces/implementation-plan.md#事件综合-v5-分段计时实测)。[本次计时与单发复核](../../../docs/operations/evidence/investigation-v2-incident-v5-timed-20261216-01/README.md)完成，210.750 秒收到完整答复，业务拒收。
- [x] 02、05、08、00 · [输入与输出约束核对](investigation_interfaces/implementation-plan.md#事件综合-v5-输入输出核对)。[离线复核](../../../docs/operations/evidence/investigation-v2-incident-v5-io-review-20261216-01/README.md)确认旧提示与原拒因保持，新提示减 115 个聊天令牌，单题完整覆盖与拆题拒绝均通过。
- [x] 02 · [显式沿用本轮判断](investigation_interfaces/implementation-plan.md#事件综合-v5-继承与局部保留)，检查资格、短行、原件与逐条恢复。[53 条沿用与 3 条完整单答](../../../docs/operations/evidence/investigation-v2-incident-v5-reuse-20261216-01/02.md)已逐条核实。
- [x] 08 · 精简重复引用，核版本、同项来源归属、正反方向、真实路径与同源 56 条计量。[新旧三版与完整投影](../../../docs/operations/evidence/investigation-v2-incident-v5-reuse-20261216-01/08.md)已核对。
- [x] 05 · 保留关系拆题时独立有效的成员分析，核隔离保存、读回和不发布边界。[5 条隔离库与 56 条模拟件](../../../docs/operations/evidence/investigation-v2-incident-v5-reuse-20261216-01/05.md)已读回。
- [x] 00 · 核对三项在同一批数据中的组合、旧版兼容和实际证据。[联合验收](../../../docs/operations/evidence/investigation-v2-incident-v5-reuse-20261216-01/README.md)通过，498 项定向测试及隔离数据库另验。
- [ ] 08、05、00 · 真实模型业务验收仍待通过。复核新版提示下单题完整覆盖、本人依据、例外、改判及签收结果。
- [ ] 08、00 · 从 Kafka 进入，核完整真实事件整轮、共用时限、实际采用及调查读取。

**事件综合 V4 单次真实复验** · [预检、单发与验收](investigation_interfaces/implementation-plan.md#事件综合-v4-单次真实复验)

- [x] 08、02、00 · [同源 56 条预检与单发](../../../docs/operations/evidence/investigation-v2-incident-v4-live-20261216-01/08.md)完成。完整绑定 V4，单次调用 278.862 秒后返回，输入 4,807、输出 9,179 个令牌。
- [x] 05、00 · [独立读回](../../../docs/operations/evidence/investigation-v2-incident-v4-live-20261216-01/05.md)已核原答结构、支持与来源、正式拒因、有效材料和耗时。
- [ ] V4 真实综合通过业务签收。[本批未通过](../../../docs/operations/evidence/investigation-v2-incident-v4-live-20261216-01/README.md)，52 段判断无引用，另测规范化和逐条展开长度均超对应上限。保留原答，不重试。

**事件综合的独立判断与证据范围** · [设计](design.md#事件综合的独立判断与证据范围) · [步骤](investigation_interfaces/implementation-plan.md#事件综合的独立判断与证据范围)

- [x] 02 · [特殊成员独立判断、单项范围及版本选择](../../../docs/operations/evidence/investigation-v2-incident-scopes-20261216-01/02.md)通过，保留原有预算和旧版读取。
- [x] 05 · [事件原件接收和调查 C1](../../../docs/operations/evidence/investigation-v2-incident-scopes-20261216-01/05.md)按独立判断、证据方向和实际范围核验，四条隔离数据库存读通过。
- [x] 08、00 · [56 条同源离线核验](../../../docs/operations/evidence/investigation-v2-incident-scopes-20261216-01/08.md)和[定向回归](../../../docs/operations/evidence/investigation-v2-incident-scopes-20261216-01/README.md)通过。旧 V3 真实答复保持拒收，本步 V4 仅用模拟答复。真实复验另列。

**新版事件综合单次真实验证** · [预检、单发和验收](investigation_interfaces/implementation-plan.md#新版事件综合单次真实验证)

- [x] 02、08、05、00 · [核路由与真实单发](../../../docs/operations/evidence/investigation-v2-incident-v3-live-20261216-01/08.md)、[独立读回](../../../docs/operations/evidence/investigation-v2-incident-v3-live-20261216-01/05.md)完成。两批局部为模拟结果，真实综合一次，146.821 秒返回，实报 9,762 个令牌。
- [ ] V3 真实综合通过业务签收。[本次未通过](../../../docs/operations/evidence/investigation-v2-incident-v3-live-20261216-01/README.md)，3 条特殊成员错误共用文本，跨批必需依据 0/2，发现与待核问题的声明范围超出引用覆盖。原答原样保留，不重发。

**事件综合复用判断原文** · [字段与版本](investigation_interfaces/batch-analysis.md#事件综合复用判断原文) · [执行顺序](investigation_interfaces/implementation-plan.md#事件综合复用判断原文)

- [x] 02 · [事件综合选版与预算](../../../services/api/tests/test_socai2_incident_synthesis_compact.py)、[按成员展开及拒收](../../../services/api/tests/test_socai2_incident_synthesis_templates.py)已通过。原 V1、V2 按冻结版本读取。
- [x] 05 · [隔离 PostgreSQL 存读](../../../docs/operations/evidence/investigation-v2-incident-members-20261215-01/05.md)已核四成员共用原文、独立证据、事件诊断采用和 C1 冻结材料。
- [x] 08、00 · [56 条独立同源对照](../../../docs/operations/evidence/investigation-v2-incident-members-20261215-01/08.md)与[定向复验](../../../docs/operations/evidence/investigation-v2-incident-members-20261215-01/README.md)通过。该批为模拟答复重编码，后续真实综合单列记录。

**事件综合回放的客户端分段计时** · [设计](design.md#事件综合回放的客户端分段计时) · [验收步骤](investigation_interfaces/implementation-plan.md#区分事件综合超时的客户端阶段)

- [x] 02 · 在现有单发客户端记录观察到的阶段与耗时，核发送、返回、超时、未知和防重，保持业务与历史不变。[工具手册与命令行摘要](../../../tools/testdata/incident_synthesis_replay/README.md#从客户端回执定位等待阶段)
- [x] 08、00 · 以本机替身独立核实响应头前后超时与正常返回，回读私有记录，核未重试和验收边界。[三个回环场景](../../../docs/operations/evidence/investigation-v2-replay-timing-20261215-01/08.md)和[85 项定向检查](../../../docs/operations/evidence/investigation-v2-replay-timing-20261215-01/README.md)通过。上次真实超时仍没有可签收结果。

**事件最终综合单阶段回放** · `investigation-v2-incident-synthesis-replay-20261215-01` · [设计与非目标](design.md#事件最终综合单阶段回放) · [验收顺序](investigation_interfaces/implementation-plan.md#只回放事件分批的最终综合)

- [x] 02 · 从明确的冻结合成材料重建事件与全部已签收局部，默认离线复核同版综合、全员、正反来源和跨包关系。核缺基线、缺答复和错配边界。[13 项对照](../../../docs/operations/evidence/investigation-v2-incident-synthesis-replay-20261215-01/02.md)及[离线读回](../../../docs/operations/evidence/investigation-v2-incident-synthesis-replay-20261215-01/08.md)通过。
- [x] 07、02 · 核同版计量、仅综合引导变化、正式封装和校验。用替身验证单发、超限、重复、错误和未知保护，私有回执可独立读取。[断网单发演练](../../../docs/operations/evidence/investigation-v2-incident-synthesis-replay-20261215-01/07.md)通过，真实生成零次。
- [ ] 00 统筹 · 前置通过且本批获准后，仅在本机用上述模拟局部实调一次最终综合，按真实结果核签收。[本机唯一一次尝试](../../../docs/operations/evidence/investigation-v2-incident-synthesis-replay-20261215-01/README.md#本机单次真实综合)客户端超时，用量未知，无答复可验收，未重发。该项保留未通过。
- [x] 09 · 独核实际请求与回执、成员、跨包核对、反证及交付界限。记录未验和失败，不改变原轮或正式业务。[独审](../../../docs/operations/evidence/investigation-v2-incident-synthesis-replay-20261215-01/09.md)完成。离线与替身通过，唯一一次实调本地超时，上游接收、生成和用量未知，未取得可签收答复。

**21 已部署版本的真实模型单案首查** · `investigation-v2-live-model-20261215-01` · [本次范围](design.md#21-真实模型单案首查) · [验收顺序与停止条件](investigation_interfaces/implementation-plan.md#21-一批中性告警的真实模型首查)。只验现有行为，保留本批记录。

- [x] 07 · 核现役配置与隔离范围，一批三条中性材料经 21 Kafka、Fusion 形成独立新事件，按号核真实 27B 分诊、诊断、签收与保存。[三条分诊和一轮诊断均已保存](../../../docs/operations/evidence/investigation-v2-live-model-20261215-01/07.md#分诊事件升案)
- [x] 07 · 仅由该事件申请一次无人工首题的调查。核实际 C1–C6 及可选步骤、报告、当前指针、记忆和来源读回。分列上游失败和后续可用结果。[执行、报告和当前判断读回通过，整案部分交付，无题级调用](../../../docs/operations/evidence/investigation-v2-live-model-20261215-01/08.md#首次升案与调查)
- [x] 查阅及独审 · 按本批快照核 4177，09 对照实际执行、用量、质量、交付及未验范围。未执行、拒收与未知不得按成功核销。[核回 113 件工件，三项交付缺口及一项质量提示保留](../../../docs/operations/evidence/investigation-v2-live-model-20261215-01/09.md)

**调查 V2 本次提交与 21 部署** · `investigation-v2-release-21-20261215-01` · [范围](design.md#调查-v2-完整版本交付到-21) · [检查顺序](investigation_interfaces/implementation-plan.md#调查-v2-发布到-21-的验收顺序)

- [x] 00、02、07、09 · 核两仓最新主线、调查候选范围、隔离单案、平台合同与构建、兼容检查和独立复核。登记未验项与不同于原分支的合并内容。 [候选复核](../../../docs/operations/evidence/investigation-v2-release-21-20261215-01/09.md)
- [x] 07 · 补[21 专用计量及打包](design.md#21-的模型计量与随包依赖)。核原计量合同、受控资产摘要、镜像依赖、分阶段窗口和拒绝路径，明确生成与计量的边界。 [候选复核](../../../docs/operations/evidence/investigation-v2-release-21-20261215-01/09.md)
- [x] 02 · 对照[调查专用身份](design.md#21-的调查专用办理人绑定)验证隔离三组办理、错误拒绝、原绑定不变和 21 只读身份核对。[双库、平台受控合同及现站预检](../../../docs/operations/evidence/investigation-v2-release-21-20261215-01/02.md)
- [x] 00 · 提交并推送调查相关更新，核 socai2 主线和版本分支同提交、SpiritHub 主线 `server` 指向同一服务端版本。 [远端引用](../../../docs/operations/evidence/investigation-v2-release-21-20261215-01/receipt.md#远端引用和实际提交)
- [x] 07、02 · 核 21 原私网代理不变、调查专用硅基流动 27B 网关与分词、数据库、旧案、消费与任务状态和回退条件。未核实的身份映射不得用于办理。 [现场回读](../../../docs/operations/evidence/investigation-v2-release-21-20261215-01/07-site.md)
- [x] 07、02 · 分步核迁移 137、完整服务与记忆装载、平台同源桥接、Web 版本和受信办理边界，保留每步读回和必要回退结果。 [实证](../../../docs/operations/evidence/investigation-v2-release-21-20261215-01/receipt.md#21-生效版本与业务读回)
- [x] 02、09 · 发布后按[21 隧道登录入口](design.md#21-案件页经本机隧道进入登录)仅修站点代理配置，私有入口核精确配对、错配和直达，再核原隧道匿名登录页可达及业务保护。保留初测和未验范围。 [实证](../../../docs/operations/evidence/investigation-v2-release-21-20261215-01/02-site.md#正式站与本机隧道的来源配对)
- [x] 09、00 · 按实际版本与现场证据独立核原记录、业务读取、身份、调度和未验证范围，同步交接。本次交付不自动关闭原变更。 [实证](../../../docs/operations/evidence/investigation-v2-release-21-20261215-01/receipt.md)

**本地阶段提交前的单案链路核验** · `investigation-v2-precommit-20261215-01` · [场景、依赖和通过条件](investigation_interfaces/implementation-plan.md#本地阶段提交前的单案链路核验)。只验现有行为与计划提交的文件，不新增产品需求。

- [x] 08 · 在原兼容测试中精确核对已确认的案件列表、任务合同增量，分开验证旧冻结件和新协议。消除本机私有夹具依赖，保留旧拒绝、跨成员及来源保护，禁网定向复验。 [验收](../../../docs/operations/evidence/investigation-v2-precommit-20261215-01/08.md)
- [x] 07 · 清点实际提交候选，独立装配临时 Kafka、PostgreSQL、Redis，原生首查与同题续查顺序执行。核反馈、记忆、题版与整案结果落库及读回，保留生成替身和现场的区别。 [验收](../../../docs/operations/evidence/investigation-v2-precommit-20261215-01/07.md)
- [x] 02、07、09 · 对照最终候选的两仓清单、入口、合同和定向证据。独核同一案的版本链、真实与替身范围及临时资源回收，分开登记本地提交条件、发布和后续事项。 [21 接线前的两仓候选及单案独审](../../../docs/operations/evidence/investigation-v2-release-21-20261215-01/09.md)

- [x] 02 · [既有同源平台兼容验收](investigation_interfaces/implementation-plan.md#既有同源平台兼容验收)及产品主线合同、类型和构建核对。未核准人员关系时不切换线上写入。 [验收](../../../docs/operations/evidence/investigation-v2-precommit-20261215-01/02.md)

- [x] 02 · 单独核 [4188 负责人目录](design.md#本机负责人目录与办理身份) 缺配置的 503。新装按原范围显式选择，隔离验证同租户多人改派、查空和拒绝，现场只读或只绑定已获准的现有身份。[范围及验证顺序](investigation_interfaces/implementation-plan.md#本机负责人目录的独立验收) [验收](../../../docs/operations/evidence/investigation-v2-precommit-20261215-01/02.md) 缺合格投影，实站仍为 503。

**本机定时任务与报告交付** · `investigation-v2-scheduled-delivery-20261215-01` · [范围](design.md#周期维护任务管理与交付完整性) · [步骤](investigation_interfaces/implementation-plan.md#周期维护和交付判定的分步验收)

- [x] 06 · [维护控制](investigation_interfaces/02-history.md#题级历史告警的定时维护)区分未装配和暂停，单锁调度验证到期、调频、手动受理、业务优先、超时与未知停写。[隔离直验](../../../docs/operations/evidence/investigation-v2-scheduled-delivery-20261215-01/06.md)
- [x] 06 · 在隔离 PG 与题级专库验证授权内新增版本、失效退出、无变化零写以及下一题实际取材与原题不变。[双轮核对](../../../docs/operations/evidence/investigation-v2-scheduled-delivery-20261215-01/09.md)
- [x] 08 · [调查完整性](investigation_interfaces/delivery-completeness.md)验证正常精简和待核与实质缺口的正反对照，原生写后复查报告、执行、采用与旧案边界。[两案对照](../../../docs/operations/evidence/investigation-v2-scheduled-delivery-20261215-01/08.md#可直接对照的两组案例)
- [x] 07 · 以执行入口和实配为据交付本机任务清单及管理命令，验证状态、操作范围、停启调频与生效边界，对接 06 的唯一入口。[任务分类](../../../docs/operations/evidence/investigation-v2-scheduled-delivery-20261215-01/09-schedules.md) · [管理联验](../../../docs/operations/evidence/investigation-v2-scheduled-delivery-20261215-01/07.md#隔离直验)
- [x] 07、09 · 分开核对本机只读预检和隔离联验、专库定向回收、操作说明与[装载前独审](../../../docs/operations/evidence/investigation-v2-scheduled-delivery-20261215-01/09.md)。此步不切换常驻站。
- [x] 07 · [本机暂停装配](investigation_interfaces/implementation-plan.md#本机暂停装配和启用)后核正式加载、单锁轮询、管理入口、原范围真实只读检查与业务路径不变。[暂停实核](../../../docs/operations/evidence/investigation-v2-scheduled-delivery-20261215-01/09.md#本机装配后复核)
- [x] 07、09 · 确认零差异后启用本机 3600 秒周期，复查状态、下一到期和零写边界。现场两次只读检查均零差异，完整刷新及新题取材按隔离证据验收。[独立复核与未验边界](../../../docs/operations/evidence/investigation-v2-scheduled-delivery-20261215-01/09.md#本机装配后复核)

**本机平台搜索依赖** · `investigation-v2-platform-search-20261215-01` · [范围](design.md#本机平台搜索依赖) · [步骤](investigation_interfaces/implementation-plan.md#本机平台搜索依赖的启动和验收)。

- [x] 02、09 · [平台专属 OpenSearch](../../../docs/operations/evidence/investigation-v2-platform-search-20261215-01/02.md)在本机定向启动。[独立复核](../../../docs/operations/evidence/investigation-v2-platform-search-20261215-01/09.md)确认原完整就绪检查从 503 恢复为 200，仅平台容器回环可达，两案同源只读不变。已留[恢复说明](../../../deploy/local-investigation/product/platform/README.md#本机平台搜索依赖)，未演练整机或平台重建，未导入数据或改变其他站点。

**事件综合与调查记忆** · [本批结果](../../../docs/operations/evidence/investigation-v2-parallel-20261215-01/README.md) · [范围和接口](design.md#事件综合和调查记忆的四条验收路径) · [验收顺序](investigation_interfaces/implementation-plan.md#四条路径的直接验证与联合装载)。隔离验业务，本机装载后只读。未调用真实模型或插件，未修改现役历史索引、原轮和共享环境。

- [x] 05 · [事件综合四键还原](../../../docs/operations/evidence/investigation-v2-parallel-20261215-01/05.md)及[同案查阅](../../../docs/operations/evidence/investigation-v2-parallel-20261215-01/08.md)通过。56 条的原上界 12,507 字节降至 10,715，隔离事件 55 + 1、调查 28 + 28 均签收及采用。收尾完整，整案仍部分交付。
- [x] 06 · [题级增量维护和下一轮](../../../docs/operations/evidence/investigation-v2-parallel-20261215-01/06.md)及[六个命令](../../../docs/operations/evidence/investigation-v2-parallel-20261215-01/07.md#六个命令的直接验收)通过。隔离库更正、新增、精确退出与原题新旧版本读回，历史只作参考。分诊不自动同步。
- [x] Hindsight、04 · [方向复核](../../../docs/operations/evidence/investigation-v2-parallel-20261215-01/hindsight.md)与[原生接口](../../../docs/operations/evidence/investigation-v2-parallel-20261215-01/04.md)通过。隔离案从原题发现并逐项提交，保留反证、旧版和同键回执，核下一轮取材与拒绝路径。
- [x] 02 · [War Room](../../../docs/operations/evidence/investigation-v2-parallel-20261215-01/02.md)已对照人工与新 AI，隔离核显式采用、原题分歧与阶段稿按版查阅。本机 4188 只读核两案及无稿空态。
- [x] 09、07 · [独审](../../../docs/operations/evidence/investigation-v2-parallel-20261215-01/09.md#本机装载后复核)和[本机装载](../../../docs/operations/evidence/investigation-v2-parallel-20261215-01/07.md#正本复验与实际装载)通过。原生与平台各新增三路，旧路、旧案及配置保持。临时库已回收。原有兼容断言差异及整站就绪 503 保留。

**大案顺行、分段综合与超时隔离** · `investigation-v2-mock-flow-20261215-01` · [合同](design.md#大案的分段综合与超时隔离) · [步骤和证据](investigation_interfaces/implementation-plan.md#隔离验证大案顺行及异常)。仅本机，隔离生成替身不替代真实模型验收。

- [x] 05a · [均衡分组与上界](../../../docs/operations/evidence/investigation-v2-mock-flow-20261215-01/05a.md)及[标题修正复核](../../../docs/operations/evidence/investigation-v2-mock-flow-20261215-01/09.md#均衡分组和综合上界)通过。原材料分组入口用实配分词，普通初判仍单包。另验隔离库与替身存读，三种尺寸覆盖同一标题下共享行换序和增补。
- [x] 06a · [受控策略 6 → 10 次](../../../docs/operations/evidence/investigation-v2-mock-flow-20261215-01/06.md#06a--调查额度)与[独立核对](../../../docs/operations/evidence/investigation-v2-mock-flow-20261215-01/09.md#调用次数与独立局部)通过。生成和计量替身下原题从受阻到完成一次，收尾仍有三次，整轮实际 6 对 7。常驻加载见本节末项。
- [x] 06b · [中间局部超时](../../../docs/operations/evidence/investigation-v2-mock-flow-20261215-01/06.md#06b--一个独立组超时)在两种策略下均已核。保守占额，第一、三组已核，第二组仍未知，原组未重发，缺组不综合不采用。后续独立案件可受理。
- [x] 05b · [两段关系核查](../../../docs/operations/evidence/investigation-v2-mock-flow-20261215-01/05b.md)和[独审](../../../docs/operations/evidence/investigation-v2-mock-flow-20261215-01/09.md#两包关系核对与末轮综合)通过。保留可行原分界。另一案收尾综合真实计量超限，分 76 + 80 项后完整签收并回查。反向错号时保留已核 76 项，不发最终综合。
- [x] 07、08 · [隔离库顺行](../../../docs/operations/evidence/investigation-v2-mock-flow-20261215-01/07.md)与[四案读回](../../../docs/operations/evidence/investigation-v2-mock-flow-20261215-01/08.md)完成。54 条同案走过事件分批和调查分组，另案验证事件超时后无诊断升案、关系分段和反证。均为模拟生成、部分交付。单列 56 条事件发前保护。
- [x] 09、07 · [阶段独审](../../../docs/operations/evidence/investigation-v2-mock-flow-20261215-01/09.md#正式位置与旧轮)和[仅本机装载](../../../docs/operations/evidence/investigation-v2-mock-flow-20261215-01/07.md#仅本机原生装载)通过。16 处正式文件与最终候选相符，原生双端已加载新轮 10 次，原三轮仍为 6 次。核原锁、重复轮询、旧轮指针和临时资源清理。[本批汇总和边界](../../../docs/operations/evidence/investigation-v2-mock-flow-20261215-01/README.md)保留原真实失败，不更新 21。

**案件级记忆与大案调查** · [并行边界、装载和真实验收](design.md#独立新案的人工判断参考和大案跨组验收)。两条线的隔离验证可并行，真实任务按各自准备情况串行，不把上一批结果计入本次。

- [x] 06 · [独立新案取材](investigation_interfaces/02-history.md#独立新案参考历史人工整案判断)的[专库与替身核验](../../../docs/operations/evidence/investigation-v2-case-memory-20261215-01/06.md)共 15 项通过，覆盖两种方向、换版排除、范围与读回。[09 装载前复核](../../../docs/operations/evidence/investigation-v2-case-memory-20261215-01/09.md#装载前复核)对照正式 05，四种 C6 预检在历史让位后保持原请求、令牌预留和分组结果。
- [x] 05 · [原容量下分组与综合](../../../docs/operations/evidence/investigation-v2-large-case-20261215-01/05.md)隔离验证通过。56 个成员经实际分词自然分成 55 + 1，生成使用替身，按号读回 30 件。[09 独核](../../../docs/operations/evidence/investigation-v2-large-case-20261215-01/09.md#装载前结论)核过强关联、编号、例外与容量边界。真实大案另验。
- [x] 09、07 · [05 本机装载](../../../docs/operations/evidence/investigation-v2-large-case-20261215-01/07-deploy.md)、[受控前案读回](../../../docs/operations/evidence/investigation-v2-case-memory-20261215-01/08-prior.md)及 [06 限定装载](../../../docs/operations/evidence/investigation-v2-case-memory-20261215-01/07.md#限定装载)通过。[09 核对](../../../docs/operations/evidence/investigation-v2-case-memory-20261215-01/09.md#正式位置与装载范围)确认 13 件原位一致，旧轮、原策略及单锁保留，实际新案另验。
- [x] 07、08、09 · [独立新案实测](../../../docs/operations/evidence/investigation-v2-case-memory-20261215-01/README.md)核准案件记忆选取与实际使用。C3、C6 均收到独立前案的有效人工判断，原答作了有限对照，案外判断没有来源号。原轮已采用、部分交付。逐句证据另有 6 句仅标签的缺口，按[单独校验](design.md#收尾逐句核对支持来源)处理。
- [ ] 07、08、09 · [首批 40 条实测未通过](../../../docs/operations/evidence/investigation-v2-large-case-20261215-01/09.md#调查原轮结果)。事件无有效诊断，C3 读超时，C6 首组拒收，未发末组与综合。产品与 4177 已核，保留原轮，不重派。后续新版按独立批次验。

**大案的事件分批与整案收尾** · `investigation-v2-large-case-20261215-02` · [范围与顺序](design.md#事件局部的材料定位与待核缺口) · [协议及直接验收](investigation_interfaces/batch-analysis.md#事件局部引用和业务缺口分离)。[原轮](../../../docs/operations/evidence/investigation-v2-large-case-20261215-01/08.md#入站与事件诊断)保留首组拒收，第二组与综合未发。与调查跨组验收分开。

- [x] 05 · [旧轮回放和新版校验](../../../docs/operations/evidence/investigation-v2-large-case-20261215-02/05.md#新局部的直接校验)定向 28 项通过。旧 39 项仍拒收，空池不发，有材料可待核，人工陈述不能作为独立观察。两组与综合预留共 73,982，原上界保持。
- [x] 05、09 · [隔离 PostgreSQL 和替身](../../../docs/operations/evidence/investigation-v2-large-case-20261215-02/05.md#保存与读取)及[独审](../../../docs/operations/evidence/investigation-v2-large-case-20261215-02/09.md#隔离存读与实测差距)通过。5 轮 34 件读回一致，C1 只取有效综合，专库和临时网络已回收。
- [x] 05、09 · [调查局部 v3](../../../docs/operations/evidence/investigation-v2-large-case-20261215-02/05-group.md#直接验证和保存读回)非挂载复核通过。三种可见观察组合、旧版和拒因、两组与综合预留、例外与按号读回已核。生成使用替身，真实综合仍待验。
- [x] 06、09 · [普通初判枚举](../../../docs/operations/evidence/investigation-v2-large-case-20261215-02/06-c3.md#可以确认的效果)及[联合装载前复核](../../../docs/operations/evidence/investigation-v2-large-case-20261215-02/09.md#调查候选与联合装载前复核)通过。15 件候选联核，首调封装等价、历史可退让，组计划与补核隔离。旧轮离线计量节省 6,179 令牌，读超时未证实解决。
- [x] 06、09 · [收尾逐句核对支持来源](../../../docs/operations/evidence/investigation-v2-large-case-20261215-02/06-c6.md)及[联合复核](../../../docs/operations/evidence/investigation-v2-large-case-20261215-02/09.md#收尾逐句核验及最终候选)通过。旧轮按旧版复原，副本拒收 4 个父单元、23 个保留。普通、综合和合法补核分别验过签收、正式读回与采用守卫，均限本机隔离检查。
- [x] 07、09 · [四项联合装载](../../../docs/operations/evidence/investigation-v2-large-case-20261215-02/07-deploy.md)及[正式位置复核](../../../docs/operations/evidence/investigation-v2-large-case-20261215-02/09.md#联合装载与事件原轮)完成。本机 27 个正式位置，121 项定向通过，旧结果保留。
- [x] 07、08、09 · [唯一新批入站与分诊](../../../docs/operations/evidence/investigation-v2-large-case-20261215-02/08.md#事件前后)完成。40 条归入 1 起事件，40 次分诊完整。后续输入继承模型原答中的标记词，严格扫描未过。
- [ ] 07、08、09 · [事件局部和综合未通过](../../../docs/operations/evidence/investigation-v2-large-case-20261215-02/README.md)。首局部超时，实际送达和用量未知，无诊断。第二组与综合未发，不重派。
- [x] 07、08、09 · [无题升案与范围读回](../../../docs/operations/evidence/investigation-v2-large-case-20261215-02/08.md#正常升案与调查初判准备)核对通过。40 份原件与分诊可用，保留诊断缺口，局部未作结论。
- [ ] 07、08、09 · [整案初判与跨组综合未通过](../../../docs/operations/evidence/investigation-v2-large-case-20261215-02/09.md#真实调查终态)。初判能放入窗口但读取超时。收尾 35 + 5 首局部也超时，0 组签收、8 项关系未核，第二组与综合未发。无正式结果，不重派。
- [x] 08、09 · [桌面和原件读回](../../../docs/operations/evidence/investigation-v2-large-case-20261215-02/08.md#本机读回)通过。原生事件历史首次只读超时，延长读取等待后确认仅有未知尝试，无诊断。4188 展示未知、部分交付与无结果，[4177](http://127.0.0.1:4177/#20261215T034249854205Z)共 653 份工件一致。执行失败保留，未追加模型验证。

**案件卡片读回改判和案件等级** · `investigation-v2-case-list-20261215-01` · [字段、调用与直接验收](investigation_interfaces/war-room-product.md#从案件列表读回改判和案件等级) · [同案和跨案改判影响核对](investigation_interfaces/02-history.md#改案后谁会参考这次判断)

- [x] [03 平台合同](../../../docs/operations/evidence/investigation-v2-case-list-20261215-01/03.md)与 [02 案件卡片](../../../docs/operations/evidence/investigation-v2-case-list-20261215-01/02.md)定向检查通过，平台 API 和 [4188 静态站](../../../docs/operations/evidence/investigation-v2-case-list-20261215-01/07.md)已分别装载。[08 两案读回](../../../docs/operations/evidence/investigation-v2-case-list-20261215-01/08.md#4188-新版现场)8 次左右一致。[09 终审](../../../docs/operations/evidence/investigation-v2-case-list-20261215-01/README.md#09-独立核对)核过改动和装载范围。换版刷新由组件覆盖，未在站点写入。全局合同原有 18 处差异及就绪 503 仍保留。

**仅同句同向重复时保留收尾判断** · `investigation-v2-conclusion-20261215-01`。[设计](design.md#收尾逐句重复引用) · [顺序与证据](investigation_interfaces/implementation-plan.md#收尾逐句重复引用的直接验收)。

- [x] [05 收尾逐句校验](../../../docs/operations/evidence/investigation-v2-conclusion-20261215-01/05.md#直接验证和交接)定向 129 项通过。[09 禁网独核](../../../docs/operations/evidence/investigation-v2-conclusion-20261215-01/09.md#收尾签收与保存)覆盖目录题和结论正反方向，4 种无诊断、4 种原长超限及 20 种缺证或不一致均拒绝。
- [x] [05 保存及重开](../../../docs/operations/evidence/investigation-v2-conclusion-20261215-01/05.md#原件对照)与 [08 独立复核](../../../docs/operations/evidence/investigation-v2-conclusion-20261215-01/08.md#冻结证据及独立判据)同版相符。首轮只在离线复算新增结论及重复警示，21 个位置保留 17 个不同编号，续轮 41 个不变。[文字来源](../../../docs/operations/evidence/investigation-v2-conclusion-20261215-01/08.md#文字标记的产生与继承)已分层，原严格检查保持未过。
- [x] [06 新调查 C3/C6 系统引导](../../../docs/operations/evidence/investigation-v2-conclusion-20261215-01/06.md)定向 66 项通过。[09 复核](../../../docs/operations/evidence/investigation-v2-conclusion-20261215-01/09.md#新旧两版系统引导)确认旧 C1 省键、原请求逐字重建、业务输入和 Deep 不变，新引导按版本冻结。禁网核对四次计量入参和两份 C6 预检，实际生成单列。
- [x] [07 本机定向装载](../../../docs/operations/evidence/investigation-v2-conclusion-20261215-01/07.md#两端装载)原生 API 与调度器，原策略、路由、锁及心跳核对通过。[09 复核](../../../docs/operations/evidence/investigation-v2-conclusion-20261215-01/09.md#本机装载和旧案)正式位置 8 件一致。首轮失败及续轮已采用、部分交付保持，旧题答未变。
- [x] [07 唯一新案首轮](../../../docs/operations/evidence/investigation-v2-conclusion-20261215-01/07.md#首轮真实收尾)从 Kafka 走到真实模型收尾，6 次生成。结论实际触发同句重复，原始 36 处保留 33 个不同依据及质量警示。整案已采用，仍部分交付。[08 读回](../../../docs/operations/evidence/investigation-v2-conclusion-20261215-01/08.md#分层结论与回放)与 [09 终审](../../../docs/operations/evidence/investigation-v2-conclusion-20261215-01/09.md#新案首轮终审)通过，分诊静态标记及影响项覆盖不足保留。

**本机修正后的一次联验** · `investigation-v2-stage-live-20261215-01`。[沿用桌面办理流程和原题协议](investigation_interfaces/implementation-plan.md#本机修正后的一次联验)。只验新案，原案和三次隔离结论保留。

- [x] [07 入站和首轮](../../../docs/operations/evidence/investigation-v2-stage-live-20261215-01/07.md#入站与调度)、[02 本人权限与实际目录](../../../docs/operations/evidence/investigation-v2-stage-live-20261215-01/02.md#首轮未采用时如何提问)已核。3 条告警同一新事件，分诊、诊断完整，无题升案。首轮收尾同句重复被拒，执行失败、部分交付。无可选题仍能提问。
- [x] [02 在 4188 本人办理 6 笔](../../../docs/operations/evidence/investigation-v2-stage-live-20261215-01/02.md#六笔办理与一次手动续查)。题版 1、分派版 3、任务修订 2，回应及委托两种来源分别读回。仅显式委托新增人工任务 1 件。
- [x] [02 手动调查 1 次，07 只调度原受理](../../../docs/operations/evidence/investigation-v2-stage-live-20261215-01/07.md#同题续查与整案采用)。续查已完成、部分交付，整案判断指向续轮，旧轮失败保留。全链 9 次生成，实报 69,096 令牌。
- [x] [08 修正 4177 首查回放](../../../docs/operations/evidence/investigation-v2-stage-live-20261215-01/08.md#4177-只读回放修正)。先核同版绑定和 4 份快照，18 项定向检查通过，9 种无效情形拒绝。首轮 113/113 和确认后的续轮快照 178/178 份工件相符，旧索引和文件保留。
- [x] [08 原题 v2 实发与审核](../../../docs/operations/evidence/investigation-v2-stage-live-20261215-01/08.md#单题协议及材料边界)9 项观察、回应及委托各 1 项均唯一，形成 1 个候选。[C6 合并](../../../docs/operations/evidence/investigation-v2-stage-live-20261215-01/08.md#同句唯一与跨句合并)跨句保留 41 个依据。首轮结论同句重复拒收与整案文字检查未过保留。
- [x] [02 同一账号演练确认 1 次](../../../docs/operations/evidence/investigation-v2-stage-live-20261215-01/02.md#本机合成案自动化演练)。[07 原生读回](../../../docs/operations/evidence/investigation-v2-stage-live-20261215-01/07.md#题级确认与常驻恢复)及 [08 确认前后核对](../../../docs/operations/evidence/investigation-v2-stage-live-20261215-01/08.md#确认后的题答)通过。第 2 版为正式未决，仍有 2 项缺口。调查任务、调用数及整案指针不变。业务理由只有核查依据和限制。
- [x] [09 本次独立终检](../../../docs/operations/evidence/investigation-v2-stage-20261215-01/README.md#修正后本机联验)。本机本人操作流程通过，整案仍为部分交付。保留旧案、三次隔离结论及真人签字、跨人、R4 和共享环境边界。

**同一验收步骤的人工取舍修正** · `investigation-v2-stage-fix-20261215-03`。[冻结设计](design.md#单题单包的人工取舍按来源逐项约束) · [直接验收和顺序](investigation_interfaces/implementation-plan.md#人工取舍重复的单步修正与复核)。

- [x] [06 正本定向 148 项](../../../docs/operations/evidence/investigation-v2-stage-fix-20261215-03/06.md#直接验证)通过。新单题单包有人工来源时按别名约束两类取舍，核同类多项、漏重错号、来源及原列表读回。
- [x] [06 依冻结协议复核](../../../docs/operations/evidence/investigation-v2-stage-fix-20261215-03/06.md#直接验证)旧候选、旧拒收和 v1 观察完整但委托取舍重复的拒收，保留未知。仅受控验证符合既有补核入口的同题 v2 取舍格式。旧版、分包和实际调用范围不变。
- [x] [07 本机原生 API 和调度器](../../../docs/operations/evidence/investigation-v2-stage-fix-20261215-03/07.md#切换与验收)已加载 4 个变更模块，原策略、单锁、心跳和两旧案读回正常。
- [x] 06 [新隔离案的真实单题和模拟确认](../../../docs/operations/evidence/investigation-v2-stage-fix-20261215-03/06.md#本机独立真实原题)。[08 独立读回](../../../docs/operations/evidence/investigation-v2-stage-fix-20261215-03/08.md)与 09 复核均通过。观察 9/9，回应和委托反馈各 1/1，取舍均待核。产生 1 个可办候选，模拟确认后仍未决。[临时资源已回收](../../../docs/operations/evidence/investigation-v2-stage-fix-20261215-03/06.md#留存与回收)。

**本机阶段验收中的原题和报告修正** · `investigation-v2-stage-fix-20261215-01`。[设计](design.md#原题未形成候选与整案收尾缺项) · [同一验收步骤下的依赖与证据](investigation_interfaces/implementation-plan.md#原题拒收与同轮收尾缺项的定向修正)。

- [x] 09 对照[原题拒收](../../../docs/operations/evidence/investigation-v2-stage-20261215-01/08.md#逐字段核查未通过)、[页面实际首因](../../../docs/operations/evidence/investigation-v2-stage-20261215-01/02.md#终轮只读复核)和[收尾父项上限](../../../docs/operations/evidence/investigation-v2-stage-20261215-01/08.md#整案目录题有一处父项超限)完成中间审阅。保留原结果。
- [x] [02 组件验证](../../../docs/operations/evidence/investigation-v2-stage-fix-20261215-01/02.md#源码与直接验证) 99 项通过。核题级未核全、首因和查看路径，同轮往返、无轮号与原可办候选。
- [x] [06 观察字段 v1](../../../docs/operations/evidence/investigation-v2-stage-fix-20261215-01/06.md#直接验收) 正本 125 项通过，核九项映射、拒收、人工取舍存读、旧拒收与旧候选重建。受控答复与真实生成分列。
- [x] [05 收尾汇总](../../../docs/operations/evidence/investigation-v2-stage-fix-20261215-01/05.md#冻结原轮的隔离复算) 离线保留 41 个依据并按号重开，定向 120 项通过。另查 C3 旧路径 18 项通过，改前同样失败的 1 项保留。
- [x] [07 本机三端装载](../../../docs/operations/evidence/investigation-v2-stage-fix-20261215-01/07.md#装载与独立读回)和[02 两案只读](../../../docs/operations/evidence/investigation-v2-stage-fix-20261215-01/02.md#原案和旧候选的桌面复验)通过。拒收案与旧候选案均未改变。
- [ ] v1 真实单题签收未通过。[首笔](../../../docs/operations/evidence/investigation-v2-stage-fix-20261215-01/06.md#隔离生成及边界)执行和用量未知。[独立新案](../../../docs/operations/evidence/investigation-v2-stage-fix-20261215-02/06.md#结果)观察 9/9，委托反馈 1 个来源收到 2 条取舍，审核拒收，无候选。保留两笔，不补发。

**本机桌面办理到原题记忆的阶段验收** · `investigation-v2-stage-20261215-01`。[现有需求、依赖和逐步判定](investigation_interfaces/implementation-plan.md#本机桌面办理到原题记忆的阶段验收)。仅一个新案，不替代整版验收。

[首轮](http://127.0.0.1:4177/#20261214T162904485675Z)和[手动续查](http://127.0.0.1:4177/#20261214T164519959687Z)均执行完成、部分交付。原题模型对两条陈述各回一项 `adopted`，仅留在审核，未签收题答。[入站标记检查通过，生成正文严格筛查未通过](../../../docs/operations/evidence/investigation-v2-stage-20261215-01/07.md#业务正文严格筛查未通过)。[06 六项隔离旁证](../../../docs/operations/evidence/investigation-v2-stage-20261215-01/06.md)不能替代第二人实测。

- [x] [02、07 投递前核本机](../../../docs/operations/evidence/investigation-v2-stage-20261215-01/07.md#入站前)现役版本、原身份、空闲、预算和独立来源。
- [x] [07 唯一 Kafka 批次](../../../docs/operations/evidence/investigation-v2-stage-20261215-01/07.md#kafka事件及首次升案)，核新事件和无题升案，首轮真实模型保存、读回和状态。
- [x] [02 桌面本人自由提问](../../../docs/operations/evidence/investigation-v2-stage-20261215-01/02.md#从首次调查到手工续查受理)、默认跟进与手动分派，逐笔核回执及零额外触发。
- [x] [02、07 同题当前版](../../../docs/operations/evidence/investigation-v2-stage-20261215-01/08.md#人工办理后手动续查前)独立回应一条、委托本人一件和独立反馈，逐笔核原版来源、任务与零额外触发。
- [x] [02 手动发起一次原题调查](../../../docs/operations/evidence/investigation-v2-stage-20261215-01/07.md#人工动作与同题受理)，07 只推进对应受理并核终态。
- [x] [08 独立核真实请求和原答](../../../docs/operations/evidence/investigation-v2-stage-20261215-01/08.md#整案续查和原题分别读回)对两来源的取舍、持久化与候选，分列 C1、C3、C6、整案判断及 4177 两轮。
- [ ] 本批原题确认条件未达。[实际读回](../../../docs/operations/evidence/investigation-v2-stage-20261215-01/02.md#终轮只读复核)候选和正式答复均为 0，未确认。不得在旧案补办。
- [x] [09 本机独立阶段审计](../../../docs/operations/evidence/investigation-v2-stage-20261215-01/README.md)。按 R1–R7 与三项规则汇总原案和各次修正验证，原案拒收和 R4 仍保留。修后 Kafka 新案与 4188 同账号演练单列在本页联验，未代签真人业务意见。

**桌面案件调查操作审计** · `investigation-v2-desktop-audit-20261214-01`。[本机复验](../../../docs/operations/evidence/investigation-v2-desktop-audit-20261214-01/README.md)于 2026-12-15 完成，按[操作路径与业务标准](investigation_interfaces/implementation-plan.md#桌面案件调查操作审计与复验)分别核算只读实站和组件。

- [x] [09 合同核对](../../../docs/operations/evidence/investigation-v2-desktop-audit-20261214-01/09.md)。按页面路径核 SpiritHub 平台、原生 HTTP 用例与保存字段，列清执行、交付、判断、候选及任务的独立状态。
- [x] [02、08 桌面首轮](../../../docs/operations/evidence/investigation-v2-desktop-audit-20261214-01/08.md#修正前)。复核无判断案和已有候选案的操作、布局、刷新、回退和失败提示，保留可复现路径与影响。
- [x] 09 按已复现项补[设计](design.md#桌面案件调查状态与同案导航)、[规格](specs/socai2-investigation-data/spec.md#requirement-桌面案件调查应按保存状态定位原轮并保留操作范围)和[分项验收](investigation_interfaces/war-room-product.md#桌面调查的状态刷新与回看)。
- [x] [02 组件验证](../../../docs/operations/evidence/investigation-v2-desktop-audit-20261214-01/02.md#按路径核对) 区分正在调查、执行结果未知、无结果和已采用判断，核列表、顶部、概览与原轮过程。
- [x] [02 组件验证](../../../docs/operations/evidence/investigation-v2-desktop-audit-20261214-01/02.md#按路径核对) 案内刷新和往返，进度定位、列表筛选、原题与任务修订保持，核当前查询及无写入。
- [x] [02 对象分页组件验证](../../../docs/operations/evidence/investigation-v2-desktop-audit-20261214-01/02.md#按路径核对)和[09 独立离线核对](../../../docs/operations/evidence/investigation-v2-desktop-audit-20261214-01/09.md#静态站切换前的实现核对)通过，核首批空、继续翻页、更正后旧游标失效、资产按需及同一对象身份。
- [x] [08 本机复测](../../../docs/operations/evidence/investigation-v2-desktop-audit-20261214-01/08.md#对象与证据)按[对象与证据分页设计](investigation_interfaces/war-room-product.md#对象与证据按需读取)核按轮不查对象、未读页可达、重读次数与资产按需。
- [x] [02 组件验证](../../../docs/operations/evidence/investigation-v2-desktop-audit-20261214-01/02.md#按路径核对) 顶部提问复用 War Room，核可办、取消、仅登记和旧范围入口，避免重复入口。
- [x] [07 本机静态站装载](../../../docs/operations/evidence/investigation-v2-desktop-audit-20261214-01/07.md#切换后读回)核 46 条入口与 204 份同源脚本和样式，未改其他服务。
- [x] 02、08、09 已按 [3 案 33 次目录查阅](../../../docs/operations/evidence/investigation-v2-desktop-audit-20261214-01/08.md#修正后同站复测)和[独立终检](../../../docs/operations/evidence/investigation-v2-desktop-audit-20261214-01/09.md#装载后终检)核状态、定位、刷新及只读边界。同标签筛选返回通过。预览后关页，取消与登记仅核组件，异人改派和实案提交未验。

**连续调查首批** · `investigation-v2-continuity-20261214-01`。[设计及接口](design.md#连续调查的分组核查与候选反馈读回)、[阶段次序和直接验收](investigation_interfaces/implementation-plan.md#连续调查首批并行验证与后续依赖)已对齐。[首批已完成定向验证和本机装载](../../../docs/operations/evidence/investigation-v2-continuity-20261214-01/README.md)。现场只读复核两个旧案，没有新模型调用。

- [x] [05 整案局部核查 v2](../../../docs/operations/evidence/investigation-v2-continuity-20261214-01/05.md) · 互斥方向、v1 兼容、编码上界、跨组关联与后组例外，隔离保存读回。
- [x] [07 C3 时限定位](../../../docs/operations/evidence/investigation-v2-continuity-20261214-01/07-diagnosis.md) · 只读核真实生效层及不可证明项，保留旧请求未知和原用量边界。
- [x] [07 C3 定向处理](../../../docs/operations/evidence/investigation-v2-continuity-20261214-01/07-fix.md) · 依据定位结论做必要的有界配置或传递修正，验余量、旧策略兼容与未知不再发。
- [x] [06 候选取舍原生合同](../../../docs/operations/evidence/investigation-v2-continuity-20261214-01/06.md) · 还原原题及修订、六字段只读投影、旧工件和错误来源、原生 OpenAPI 与直接读回。
- [x] [02 平台和复核弹窗](../../../docs/operations/evidence/investigation-v2-continuity-20261214-01/02.md) · 兼容旧响应和新数组，按任务冻结修订定位，宽窄屏、无写入及 06 合同对照。
- [x] [02、07 本机兼容装载](../../../docs/operations/evidence/investigation-v2-continuity-20261214-01/07.md) · 先平台和 Web，后原生与对应组件。核版本、配置及回退。
- [x] [02 任务跳转](../../../docs/operations/evidence/investigation-v2-continuity-20261214-01/02.md) · [页签区分任务号](investigation_interfaces/war-room-product.md#本机直验补充按页签区分任务号)双向复现及修复，保留首次多余 404，核现有调查深链、人工修订和原题返回。
- [x] [02、08 前批案只读核对](../../../docs/operations/evidence/investigation-v2-continuity-20261214-01/08.md) · 同一取舍从原答到界面及原任务修订，空态与旧案对照。未确认、无重派。
- [x] [09 首批独立复核](../../../docs/operations/evidence/investigation-v2-continuity-20261214-01/README.md) · 核各步实证、边界、交接和未验项。

**连续调查第二批** · `investigation-v2-continuity-20261214-02` 按[设计](design.md#连续调查第二批的收尾预留与原题独立回应)和[直接验收次序](investigation_interfaces/implementation-plan.md#连续调查第二批的步骤与验收)推进。

- [x] [05 核题前 C6 动态预检](../../../docs/operations/evidence/investigation-v2-continuity-20261214-02/05.md)、三项保护额度和正式收尾重核，独立保存读回。
- [x] [06 同题当前版独立回应取舍](../../../docs/operations/evidence/investigation-v2-continuity-20261214-02/06.md)（受控模型）、正确来源与旧版兼容，单独保存和仅回应到期不触发，独立保存读回。
- [x] [06 后补任务差集与显式续核受理设计](investigation_interfaces/task-memory.md#第三步首查后到达的委托结果怎样续核设计未实施)，说明去重与存量首查兼容，不含写入验收。
- [x] [03 全新大案组材与原额度预估](../../../docs/operations/evidence/investigation-v2-continuity-20261214-02/03.md)，25 条材料，活动结果分区已核，未触发整案分组。
- [x] 05、06、07 联合合同与同轮保护验收，临时环境回收，本机定向装载和实际版本核对。[07 装载与旧案核验](../../../docs/operations/evidence/investigation-v2-continuity-20261214-02/07-deploy.md)
- [x] 07 唯一新案从 Kafka 开始真实执行，原受理项即时调度，记录逐步结果和用量。[实跑记录](../../../docs/operations/evidence/investigation-v2-continuity-20261214-02/07.md)保留事件与 C3 未知，C6 单次部分交付，未产生正式判断。
- [x] [08 原轮独立核对并追加 4177](../../../docs/operations/evidence/investigation-v2-continuity-20261214-02/08.md)，区分执行、交付、原题、采用及缺口。
- [ ] 05、07、08 真实完整初判后收尾跨组综合，后组例外和关联可追，[25 条新案](../../../docs/operations/evidence/investigation-v2-continuity-20261214-02/07.md)初判超时，C6 实际单次，仍待验。
- [x] [09 第二批独立复核](../../../docs/operations/evidence/investigation-v2-continuity-20261214-02/09.md)与[交接](../../../docs/operations/evidence/investigation-v2-continuity-20261214-02/README.md)，保留原失败和未验项。

**本机新 Case 单次窗口** · `investigation-v2-continuity-20261214-03`。[设计](design.md#本机新调查的单次窗口)和[直接验收](investigation_interfaces/implementation-plan.md#本机新调查单次窗口的准备和验收)仅限本机新调查。[本机单次准入](../../../docs/operations/evidence/investigation-v2-continuity-20261214-03/README.md)已验，未发长请求生成。

- [x] 07 只读核生成实际映射、分词来源及目标可用容量，区分启动回显和服务能力。[容量与依赖核对](../../../docs/operations/evidence/investigation-v2-continuity-20261214-03/07.md)
- [x] [05 非挂载候选按阶段准入](../../../docs/operations/evidence/investigation-v2-continuity-20261214-03/05.md)，核双次计量强匹配、旧策略与摘要、预检及正式重核和原保护不变。
- [x] 07 仅为本机 V2 API 与调度器切换独立完整策略和分词端点，核两端装载、旧实例及共享模板原样保留、旧案和调度不变，不发生成。[实装与正式计量](../../../docs/operations/evidence/investigation-v2-continuity-20261214-03/07.md#装载后读回)
- [x] [09 独立复核](../../../docs/operations/evidence/investigation-v2-continuity-20261214-03/09.md)和[交接](../../../docs/operations/evidence/investigation-v2-continuity-20261214-03/README.md)，区分理论余量、只读计量和真实生成证据。

**连续调查后续独立步骤** · 每项按实际触发与读回另验。

- [ ] [收尾逐句引用合并](../../../docs/investigation/current-issues.md#收尾逐句引用合并后超过父项上限)先做受控离线还原验证，限 C6 内部汇总与签收合同，保留全部有效依据、每句约束和未知状态。

- [ ] 05、07、08 同题多包和最终综合真实生成，单独留证。
- [ ] 06 单独回应真实取舍、迟到反馈新增、修改和撤回后显式续核，依次独立验收。
- [ ] 02 依对应内核进展核变化读回、人工改判保护与显式选择。异人改派沿原未验项。

**本机 War Room 三项 P0 修正与新案复测** · `investigation-v2-war-room-kafka-20261214-02`。按[设计](design.md#原题核查任务反馈与收尾中断后的独立复核)与[实施次序](investigation_interfaces/implementation-plan.md#三项修正与新案真实复测)并行完成前三项，全部直接验证后才做本机联合实跑。前批结果保持原状。

- [x] 06 本题关联任务反馈 · [隔离库和受控模型](../../../docs/operations/evidence/investigation-v2-war-room-kafka-20261214-02/06.md)核冻结修订、范围、同题选材、单包和跨包引用与取舍、保存读回、错题错版排除和修订变化拒办。新案真实模型效果由 08 另核。
- [x] 05 题级候选与整案收尾 · [独立完成凭证及受控确认](../../../docs/operations/evidence/investigation-v2-war-room-kafka-20261214-02/05.md)已核正常、仅后续 C6 中断、题级未知、在途和依赖失效。[前批旧案只读](../../../docs/operations/evidence/investigation-v2-war-room-kafka-20261214-02/02-fix.md#本机切换与前批旧案只读复核)已核准确提示与预览，未正式确认，未改变原判断。
- [x] 07 C6 有限时限 · [时限定位与直接验证](../../../docs/operations/evidence/investigation-v2-war-room-kafka-20261214-02/07-fix.md)及[本机装载](../../../docs/operations/evidence/investigation-v2-war-room-kafka-20261214-02/07-deploy.md)完成。仅流式 C6 独立上限 600 秒，保留整轮余量和旧配置兼容。原版同有的 4 项测试失败保留。
- [x] 03 新案备料，07 本机装载与一次 Kafka 入站 · [独立输入](../../../docs/operations/evidence/investigation-v2-war-room-kafka-20261214-02/03.md)、[原生装载](../../../docs/operations/evidence/investigation-v2-war-room-kafka-20261214-02/07-deploy.md)、[本机 Web](../../../docs/operations/evidence/investigation-v2-war-room-kafka-20261214-02/02-fix.md)及[首轮交接](../../../docs/operations/evidence/investigation-v2-war-room-kafka-20261214-02/07.md#首轮调查)已核。3 条告警合 1 起事件，升案后首轮执行完成，部分交付，系统采用首轮判断。
- [x] 02 同案自由题及任务反馈 · [本人实际办理](../../../docs/operations/evidence/investigation-v2-war-room-kafka-20261214-02/02.md#新案办理)已核默认跟进、清空后分回本人、显式委托、完成反馈和一次手动受理。没有单独追加回应，异人改派未验。
- [x] 07 首次续查 · [真实模型与运行恢复](../../../docs/operations/evidence/investigation-v2-war-room-kafka-20261214-02/07.md#续查实测)已核，唯一受理的原任务执行完成，部分交付，当前判断指向续查。两轮流式收尾均在 300 秒内返回，未重派，常驻单锁和轮询恢复。
- [x] 08 两轮独立读回 · [同题反馈、当前判断与 4177 两轮核对](../../../docs/operations/evidence/investigation-v2-war-room-kafka-20261214-02/08.md)。同版任务反馈在题级原答有明确取舍，候选可办 1、正式答复 0。整案当前采用续查结果，两轮均部分交付。页面未单列完整取舍，未证明反馈单独改变结论。
- [x] 09 独立复核 · [本机 P0 修正及新案实测](../../../docs/operations/evidence/investigation-v2-war-room-kafka-20261214-02/README.md)核过程序、直接验证、实际加载、同题取舍、整案引用、页面和两轮记录。保留原失败和[未验项](../../../docs/investigation/current-issues.md#自由题的任务反馈与候选办理)，本步不归档整个变更。

**本机 Kafka 至 War Room 反馈续查** · `investigation-v2-war-room-kafka-20261214-01`。按[同一案件的两轮实跑](investigation_interfaces/implementation-plan.md#kafka-到自由提问及反馈续查的本机实跑)核[07 真实链路](../../../docs/operations/evidence/investigation-v2-war-room-kafka-20261214-01/07.md)，保留原批与模型质量边界。

- [x] 07 入站与首轮 · [真实链路记录](../../../docs/operations/evidence/investigation-v2-war-room-kafka-20261214-01/07.md#首轮读回)已核。3 条告警一次投递，共 1 个事件，逐条分诊及诊断通过。无附带问题升案，首轮完成、整案部分交付。首轮快照交 08 采毕后开放 02。
- [x] 02 本人办理 · [本机 4188](../../../docs/operations/evidence/investigation-v2-war-room-kafka-20261214-01/02.md#现场验收)已核自由题登记、默认本人、清空再分给本人、显式委托和第 2 修订反馈。没有既有受理，页面在原题发起 1 次续查。未额外录入同文回应。
- [ ] 02 异人改派 · 本案除本人外无可选人员，未新建账号。待同案有第二位实际可选人员时核改派前后跟进人和分派历史，分别核两人的同案查阅。
- [x] 07 最早一次续查的执行及核对 · 仅运行本案已受理的同一任务。[续查实测](../../../docs/operations/evidence/investigation-v2-war-room-kafka-20261214-01/07.md#续查实测)已查 C1、原题与整案实际调用、候选及采用路径，复核原锁和轮询恢复。仅核销本次执行及查证。C6 已发后超时，保留执行未知、部分交付及用量未报。
- [x] 前批暴露的取材与办理问题已在[本机新版本](../../../docs/operations/evidence/investigation-v2-war-room-kafka-20261214-02/README.md)直接验证。前批当时题级未带入反馈，收尾中断使候选无法办理，原答及错误保留。旧案仅复验可预览，新案另证题级取舍。整案总判断受何影响仍未证实。
- [x] 08 只读复验 · [同案两轮独立读回](../../../docs/operations/evidence/investigation-v2-war-room-kafka-20261214-01/08.md)核实 C3 和 C6 请求含反馈，原题核查未带入，已接收内容未证实引用。按[本机查阅范围](investigation_interfaces/implementation-plan.md#kafka-到自由提问及反馈续查的本机实跑)补齐 4177 自由题、追问与原目录来源显示，已核两轮快照、旧记录与 HTTP 读回。仅核销本次查阅，保留超时、无可办理候选及反馈使用缺口。

**本机自由提问与人工核实** · `investigation-v2-manual-questions-20261214-01`。先按[原生合同及产品验收](investigation_interfaces/war-room-product.md#本轮原生合同与直接验收)逐项核输入、保存和读取。目录题原证据保留。

- [x] 06 案内记忆 · [独立库内核验收](../../../docs/operations/evidence/investigation-v2-manual-questions-20261214-01/06.md)通过。独立题、目录题和父题来源，登记与首任同事务，原键兼容。手动和到期沿真实题号受理，复核实际范围与候选来源。
- [x] 05 原生办理 · [登记与分派](../../../docs/operations/evidence/investigation-v2-manual-questions-20261214-01/05.md#登记和办理)通过。原答和历史按真实来源读取，隔离库 HTTP 回读、拒绝错版、旧操作回放及三份 OpenAPI 已核。
- [x] 02 登记体验 · [平台和产品验证](../../../docs/operations/evidence/investigation-v2-manual-questions-20261214-01/02.md#平台和登记)覆盖独立提问、基础题、原答、追问、首任及历史。真实无目录旧案打开后取消，任务页跳转和取消返回用隔离响应验证。
- [x] 05 任务存读 · [原生委托与反馈](../../../docs/operations/evidence/investigation-v2-manual-questions-20261214-01/05.md#委托反馈及原题版本)通过。按本案题号和题版显式委托，关联随修订保留。已核普通任务兼容、拒绝本案无此题和错版、反馈不改答及后续新题版保留旧任务来源。
- [x] 02 任务反馈 · 本机显式选用同源 E38/E40，核身份、版本、普通任务和旧令牌路径。[独立库验证关联反馈](../../../docs/operations/evidence/investigation-v2-manual-questions-20261214-01/02.md#关联任务和产品候选)，[最终成品](../../../docs/operations/evidence/investigation-v2-manual-questions-20261214-01/02.md#最终-web-成品)核宽窄屏按版本回题。
- [x] 07 自由提问本机原生装配 · 按[联合窗口](investigation_interfaces/implementation-plan.md#自由提问与人工任务的本机联合切换)在旧平台停写时定向装入原生 API 和调度器。[装配记录](../../../docs/operations/evidence/investigation-v2-manual-questions-20261214-01/07.md)已核正式路径 40 项、三份合同 10 路、旧题与原任务、单锁及自然轮询。已通知 02 恢复同版产品，未新增常驻业务。
- [x] 本机装载及独立验收 · [09 本步独立复核](../../../docs/operations/evidence/investigation-v2-manual-questions-20261214-01/README.md)已核清单、依赖、在途、合同及前后端加载记录。保留旧记录，区分常驻只读、独立库写入与隔离响应。平台完整就绪仍为 503。

- [x] **04 原生网络活动的历史对照** · [取材与回核](investigation_interfaces/memory-context.md#04-网络活动的取材和原库回核)已接入正式源码。[隔离清单和原库读回](../../../docs/operations/evidence/investigation-v2-closure-20261214-01/04.md)区分未查、查空、命中和排除。40 项定向回归通过。常驻 3 项受审原件均非网络活动，保留原配置，本项未核销常驻网络历史的启用及真实模型取用。

**本机同轮跨案参考与作战室人工办理。** [本版范围及已定规则](../../../docs/investigation/v2-release-acceptance.md)对应[原步骤、依赖及验证](investigation_interfaces/implementation-plan.md#三项已定需求的依赖与验收边界)。三项规则已由用户确认，按本机范围和原有依赖逐项推进，不涉及共享站或远端。07 将原题候选以待确认状态交给 02，02 在同案复核确认，05 独立查回。只更新本机必要服务，保留既有改动、原库和旧案。回执放 `docs/operations/evidence/` 下各自批次的 `编号-用途.md`，私密材料只进 `.local/validation/` 对应目录。

[06 前置验证](../../../docs/operations/evidence/investigation-v2-history-live-20261213-01/06-ready.md)和[07 实际同轮请求与读回](../../../docs/operations/evidence/investigation-v2-history-live-20261213-01/07-run.md#调查原轮)已留证。历史截断，整案部分交付且严格扫描未通过。办理已完成原生、平台、组件直接验证，[原生装配](../../../docs/operations/evidence/investigation-war-room-actions-20261213-01/05-deploy.md)时只读核验，随后已核[同案七笔](../../../docs/operations/evidence/investigation-war-room-actions-20261213-01/05-live.md)。原八步中的快速返回修正后复验通过。此后同一人在原案追加人工判断，页面和原库已核。真实后续 AI 对照、显式采用、回应进入下一次调查、跨人办理及待查新题另验。以下按直接验证、部署与现场实证分别记录，不据局部通过核销整案质量。

- [x] **06 调查直接验证** · `investigation-v2-history-live-20261213-01`。按[同轮历史合同](investigation_interfaces/memory-context.md#常驻调查同轮取用跨案参考)核执行器、专用配置、排除、来源核验、请求投影与任务读取。[69 项定向及断网装配](../../../docs/operations/evidence/investigation-v2-history-live-20261213-01/06-ready.md)通过。实际入模见下一项。
- [x] **07 同轮历史参考实证** · [单 dispatcher 装配](../../../docs/operations/evidence/investigation-v2-history-live-20261213-01/07-deploy.md)及[新案实际请求](../../../docs/operations/evidence/investigation-v2-history-live-20261213-01/07-run.md#调查原轮)已核。Kafka 到原题，实际请求带经同租户原库回核的案外参考。历史截断，题级单包、候选保存及用量与任务读回通过。交接时未确认，后续确认见 02 与 05 办理回执。整案 `partial` 及[严格标记扫描未通过](../../../docs/operations/evidence/investigation-v2-history-live-20261213-01/07-run.md#严格标记扫描)保留，不核销。
- [x] **05 原生接口与限定部署核对** · `investigation-war-room-actions-20261213-01`。[三项办理](../../../docs/operations/evidence/investigation-war-room-actions-20261213-01/05-native.md)与[回应](../../../docs/operations/evidence/investigation-war-room-actions-20261213-01/05-replies.md#原生实施与验收)合计 51 项通过。[运行版本与同案只读](../../../docs/operations/evidence/investigation-war-room-actions-20261213-01/05-deploy.md)已核选题、人员、候选和回应目标。05 未代办，后续现场写入由 02 在产品完成。
- [x] **04 平台和 02 产品直接验证** · [61 项转发检查](../../../docs/operations/evidence/investigation-war-room-actions-20261213-01/04-bridge.md#本批平台验收)、[78 项组件及离线桌面和窄屏](../../../docs/operations/evidence/investigation-war-room-actions-20261213-01/02-ui.md#联合直接验证)通过，含原三项办理及独立回应。旧平台路由断言与原生历史基线差异保留，未计入成功。
- [x] **02 办理与 05 独立核验，限本机同案单人七笔** · [浏览器提交和回执](../../../docs/operations/evidence/investigation-war-room-actions-20261213-01/02-live.md#已完成且不重做的办理)与[同库核对](../../../docs/operations/evidence/investigation-war-room-actions-20261213-01/05-live.md)一致。整案、未答无候选的新题及原题各回应一次，提问、分派给本人、清空、确认原题各一次。作者、时间、原文、目标和版本可查。确认后原题先前回应仍在旧版，新题未答、未分派，整案判断和原轮调用不变。
- [ ] **05、04、02 真实跨人协作** · 仅一位可办理人，跨人改派和由第二个真实同案用户独立刷新核原作者、时间、目标及换版留存均未验。单人回查和模拟双身份不能代替。
- [x] **03 本机基础办理加载** · [运行核验](../../../docs/operations/evidence/investigation-war-room-actions-20261213-01/03-live.md#运行核验)已核平台 API、4188 静态资源、受信身份、同源认证和原两读四写。未启用全局写。完整就绪检查仍为 503，不含业务写入、交互或新增三项扩展。
- [x] **02 单人查阅与查依据** · [桌面与窄屏](../../../docs/operations/evidence/investigation-war-room-actions-20261213-01/02-live.md#只读查看和窄屏)核过原题图谱的字段、角色、方向、版本与原件，未答题不借用。自然周期旧案仅回看首答、暂停、复答、返回最新和采用预览，未改案或提交采用。
- [x] **02 快速返回交互复验** · [八步第一步](../../../docs/investigation/v2-release-acceptance.md#分析员同案验收脚本)首查曾丢失入口。[03 仅更新 Web](../../../docs/operations/evidence/investigation-war-room-actions-20261213-01/03-return.md#实际读回)后，[02 桌面及窄屏](../../../docs/operations/evidence/investigation-war-room-actions-20261213-01/02-live.md#修正版快速返回实点通过)按[原要求](investigation_interfaces/war-room-product.md#从判断原轮快速返回)核同案同版重读、无需刷新恢复获准操作、切案往返、刷新对照与零业务写入。已确认候选未重开。返回期间真实并发换版未验。

- [x] **仅回应时的保存与到期检查，限隔离验证** · `investigation-v2-reply-memory-20261213-01`。[06 隔离实库](../../../docs/operations/evidence/investigation-v2-reply-memory-20261213-01/06-periodic.md)核整案判断和已答原题各仅新增回应，保存及到期均无新增调查、尝试或模型调用。再加有效人工任务反馈，原扫描器登记一项周期检查，止于受理。未运行新调查。
- [ ] **回应进入下一次真实调查** · 06 已在项目内核选材与归属，使用测试替身。[执行器已核装载](../../../docs/operations/evidence/investigation-war-room-review-20261213-01/07-live.md#06-取材与未验项)，真实下轮另验。人工改判不触发本项核查。06、07 按[实际 C1 冻结与选材](investigation_interfaces/task-memory.md#人工回应与各次实际输入)另核有效触发的 C3、对应题与 C6 请求和原版回查。误触发、串题、身份或版本丢失、把陈述当作观察时停止。
- [x] **05 人工改判与保护的隔离验证** · `investigation-war-room-review-20261213-01`。[隔离副本及真实 PostgreSQL](../../../docs/operations/evidence/investigation-war-room-review-20261213-01/05-native.md)定向 6 项通过。已核 137 兼容与原指针保留、本人追加与冲突、前后版、两种启动顺序的自动采用保护及系统收尾。固定交付输入，未验证本机常驻服务或真实新结果，旧合同差异保留。
- [x] **第七步项目内回迁复验** · [05 原生](../../../docs/operations/evidence/investigation-war-room-review-20261213-01/05-project.md) 6 项和[06 取材](../../../docs/operations/evidence/investigation-v2-reply-memory-20261213-01/06-project.md) 251 项定向通过。独立 PostgreSQL 已核 137 兼容、判断保护、原回应归属、跨题隔离和按任务读回。固定交付输入与模型替身仅核本步，保留历史合同差异及独立综合超限。
- [x] **第七步平台和页面直接检查** · [04 转发](../../../docs/operations/evidence/investigation-war-room-review-20261213-01/04-bridge.md#定向检查与未验范围) 76 项含本步 15 项，[02 组件](../../../docs/operations/evidence/investigation-war-room-review-20261213-01/02-ui.md#直接验证) 94 项与四组离线浏览器通过。[03 配置选择](../../../docs/operations/evidence/investigation-war-room-review-20261213-01/03-prepare.md#实际核验)及[候选镜像](../../../docs/operations/evidence/investigation-war-room-review-20261213-01/03-web.md#离线核验与实际边界)核验通过。尚未计入实际加载或真实办理。
- [x] **第七步常驻库与调查服务加载** · [05 已应用增量 137](../../../docs/operations/evidence/investigation-war-room-review-20261213-01/05-migration.md)并核旧指针和原件保留。[05 原生 HTTP](../../../docs/operations/evidence/investigation-war-room-review-20261213-01/05-live.md)单文件只读挂载同版 ORM，核运行版本、原案七笔与原 GET。[07 单 dispatcher](../../../docs/operations/evidence/investigation-war-room-review-20261213-01/07-live.md)沿原目录挂载定向重载，核取材与判断版本、原配置、单实例和自然轮询。未新增调查，无人工改判或采用。
- [x] **第七步平台和 Web 实际加载** · 依[第七步本机顺序](investigation_interfaces/implementation-plan.md#第七步人工改判回迁与本机验收)，[03 核平台及 4188 实载](../../../docs/operations/evidence/investigation-war-room-review-20261213-01/03-live.md)，保留基础办理四项，[两条专用写操作](../../../docs/operations/evidence/investigation-war-room-review-20261213-01/04-bridge.md#03-配置交接)限于另存判断和采用，不开通用写。完整平台 `/health/ready` 仍返回既有 503。
- [x] **本机本人追加人工判断与独立读回** · [02 桌面保存一次、同身份窄屏只读](../../../docs/operations/evidence/investigation-war-room-review-20261213-01/02-live.md)，[05 复核服务与原库](../../../docs/operations/evidence/investigation-war-room-review-20261213-01/05-review.md)。人工版指向原 AI 版，正文、理由、作者、时间可查，原回应仍归原版，题答与分派保留，未新增调查或模型调用。[08 实点改判前后两份快照](../../../docs/operations/evidence/investigation-war-room-review-20261213-01/08.md)，原判断与新增人工版均可回看。
- [ ] **人工整案研判及保护** · 已核本人追加与固定输入保护。还须以真实同案后续 AI 结果验证人工版仍在顶部，最新调查及差异单列。回执未知先查，旧记录丢失、静默替换或额外调用均停止。
- [ ] **保留或显式采用最新 AI** · 依赖人工版保护。05 核复用预览与采用，04、03 核仅开启相应受信操作，02 核保留、退出、失效和合格结果的采用前后。须有改判后的真实同案新结果、原版和人工选择读回。无合格后续结果不采用，固定交付、原轮预览或已追加人工版均不能核销新 AI 对照与显式采用。扩大通用写或未采用即切换均不通过。
- [x] **02 人工目录方向登记候选与隔离回读** · 按[登记及验收顺序](investigation_interfaces/war-room-product.md#先验目录问题登记与记忆读回)验证原生登记与旧题回放、平台转发、生成类型和页面。未填下一步可保存，已填原话保留。按序号读回未答，零新增调查和模型调用。[02 原生、平台、组件和独立数据库验收](../../../docs/operations/evidence/investigation-v2-p0-live-20261214-01/02.md)仅限非挂载副本。
- [ ] **人工目录方向登记原位和本机验证** · 按[接续范围](../../../docs/operations/evidence/investigation-v2-p0-live-20261214-01/02.md#接续范围)核原位源码和加载版本，真实登录在本案只填方向，核登记前后原题及下一步、原作者、任务和调用。按题首查保持独立验收。
- [x] **05 按题受理 HTTP** · [原生发起](investigation_interfaces/task-memory.md#原生受理和按题读回的直接验收)已核回执、同案任务、版本和身份边界。[候选受理验收](../../../docs/operations/evidence/investigation-v2-p0-live-20261214-01/05.md#受理验收)。
- [x] **05 办理页按题读取** · [独立库与原生 HTTP 联验](../../../docs/operations/evidence/investigation-v2-p0-live-20261214-01/05.md#同轮结果与确认)已核目录题对应任务、实际尝试和 C1、已查字段、候选与人工确认。[原生版本已加载](../../../docs/operations/evidence/investigation-v2-p0-live-20261214-01/07-room.md)，真实办理另验。
- [x] **06 人工首查共用受理** · 按[第一步](investigation_interfaces/task-memory.md#人工新题的两步直接验收)核保存零生成、旧题兼容、无新增告警的立即与到期受理、回执复用、回应不触发。[隔离库受理](../../../docs/operations/evidence/investigation-v2-p0-live-20261214-01/06.md)已核同题只受理一次，旧题和仅回应未自动发起。
- [x] **06 首查冻结和题级执行** · 依赖共用受理，按[第二步](investigation_interfaces/task-memory.md#人工新题的两步直接验收)核任务、尝试、实际 C1、原题及结果或缺口的同轮读回。首查候选须凭本题同版同材料、原受理及同轮核查记录才能人工确认，核回放、错题与重复拒收。保留原材料触发和原限额。[受控生成与独立读回](../../../docs/operations/evidence/investigation-v2-p0-live-20261214-01/06.md)已核手动一题、到期两题，按题还原命题和来源、人工确认与错题拒收。真实新题执行另验。
- [x] **02 原题立即调查的受信转发与页面候选** · 按[先转发再接页面](investigation_interfaces/war-room-product.md#按题发起的转发与页面实施)核同案身份、202 回执、同版刷新、实际范围和待确认候选。[02 直接验证](../../../docs/operations/evidence/investigation-v2-p0-live-20261214-01/02-investigate.md)保留隔离边界，原位和本机另验。
- [x] **02 整案修改与核实记录分区候选** · 按[入口调整](investigation_interfaces/war-room-product.md#整案修改与核实记录分区)核原判断与理由、判断版核实记录、题下回应、只读与空态、跨版定位、宽窄屏和原请求不变。核验写入[02 分区验收](../../../docs/operations/evidence/investigation-v2-p0-live-20261214-01/02-review.md)，自由题和人工任务见[后续本机验收](../../../docs/operations/evidence/investigation-v2-manual-questions-20261214-01/README.md)。
- [x] **07 目录原题受理本机原生装配** · 按[切换与恢复](investigation_interfaces/implementation-plan.md#目录原题受理的本机原生装配)核候选来源、原位指纹、空闲窗口和旧题保护。仅做原生双端加载、正式定向检查和旧轮只读验收。[07 原生装配](../../../docs/operations/evidence/investigation-v2-p0-live-20261214-01/07-room.md)。 原生双端加载通过，32 项正式定向检查、办理合同和 34 个旧任务核回，常驻未发生成或新增业务。
- [x] **02 平台与 4188 本地同版加载** · 按[本机加载](investigation_interfaces/war-room-product.md#平台与-4188-本机加载)核选定路径、版本和回退材料。连同 [03 图谱](../../../docs/operations/evidence/investigation-v2-p0-live-20261214-01/03-graph.md)离线构建。07 原生通过后依次核平台、Web 实际加载和既有入口。结果见[02 本机验收](../../../docs/operations/evidence/investigation-v2-p0-live-20261214-01/02-live.md)，浏览器接口隔离，真实业务另验。
- [ ] **待查人工题立即或到期受理** · 以方向登记及原题读回为前置。06 核[任务登记前共用受理](investigation_interfaces/task-memory.md#受理执行与实际冻结)、无新告警双入口、后续无变化不再执行、按题读回覆盖和缺口。04、02 依合同接入口，07 核实际调用。重复受理、无新增被跳过、误查旧题、查空报安全或未知重发时停止。
- [ ] **三项已定需求的产品与实案核验** · 本人追加和快照已核。其余场景各自直接通过并核实际装配后，02、07 逐项对照[新场景](../../../docs/investigation/v2-release-acceptance.md#三项业务规则怎样验收)，08 按落库快照回查。分列下轮采用人工参考、人工判断与后续 AI 差异及显式采用、立即与自然周期核题。客户端验证不能代替真实调用及保存。多人场景另核两份独立身份，分派和回应均不能重复触发。任一未具备或失败的分支保留未验或失败。

- [ ] **R4 独立大案首轮** · `investigation-v2-batches-live-20261213-01`。[本次未通过](../../../docs/operations/evidence/investigation-v2-batches-live-20261213-01/07-run.md#L49)。40 项分诊通过，同事件初诊用户消息超长，事件模型零调用。[4177 独立事件查阅](../../../docs/operations/evidence/investigation-v2-batches-live-20261213-01/08.md)已核全部成员链接和一次分诊往返，无已发布诊断或 Case。[09 下界检查](../../../docs/operations/evidence/investigation-v2-batches-live-20261213-01/09-diagnosis.md)及[单一可逆表达](../../../docs/operations/evidence/investigation-v2-batches-live-20261213-01/09-projection.md)已核，完整正文仍超限。保留原失败与旧轮冻结，不重派。[事件级分批](investigation_interfaces/03-incidents.md#事件级分批与整事件综合)已通过下列隔离验收，该轮未启用事件 8 次上限，[后续本机已调整](../../../docs/operations/evidence/investigation-v2-p0-live-20261214-01/07.md)。[同题多包及综合](investigation_interfaces/batch-analysis.md#本机首轮同题多包实证)未进入实证。
  - [x] **仓内事件调用上限与离线验证** · 07 按[原策略的单项调整](investigation_interfaces/implementation-plan.md#仓内事件调用上限与离线验证)将 `incident_diagnosis.max_model_calls` 从 2 调至 8。[离线核验](../../../docs/operations/evidence/investigation-v2-event-budget-20261214-01/07-policy.md)通过。其他额度充足时允许第 8 次，拒绝第 9 次。旧冻结和其他额度不变。该步只验上限。当时常驻站保留原事件 2 次上限，未重放原案。R4 实案仍未通过。
  - [x] **P0 · 06 活动记忆与持久化** · 按[活动策略](investigation_interfaces/implementation-plan.md#p0-接线约定)保存事件与 Case 各自范围。[定向和跨事务核验](../../../docs/operations/evidence/investigation-v2-activity-20261214-01/README.md#分层核验)已核同版重送、累计与更正、例外及原件按版回查。收到的活动版本不替代任务处理或逐题核查。
  - [x] **P0 · 05 接收与分析分离** · [独立库核验](../../../docs/operations/evidence/investigation-v2-activity-20261214-01/README.md#分层核验)通过。新策略先接收并标待核，旧策略仍等当前终态。核过锁内资格、重放、旧答和容量续案。[错版与迟到诊断](../../../docs/operations/evidence/investigation-v2-activity-20261214-01/README.md#复查与修正)按冻结原件版本及实际交集验过。
  - [x] **P0 · 09 事件与调查增量触发** · [两层触发与冻结复验](../../../docs/operations/evidence/investigation-v2-activity-20261214-01/README.md#复查与修正)通过。累计不顺延，例外与有效反馈优先，执行前核重，上一轮成功仅推进冻结范围。已核运行中新增成员保留原期限、无新增时不重登和旧版独立执行器兼容。原预算与人工判断沿用既有规则。

  **三项串联核验。** 按[接线步骤](investigation_interfaces/implementation-plan.md#p0-接线约定)已核[隔离 Kafka 旧配置、到期与例外三条路径](../../../docs/operations/evidence/investigation-v2-activity-20261214-01/README.md#入口验证与范围)和[原生任务读回](../../../docs/operations/evidence/investigation-v2-activity-20261214-01/README.md#串联核验)。时钟受控，模型与外部查询为替身。常驻站后续已按[本机装配](../../../docs/operations/evidence/investigation-v2-groups-live-20261214-01/07.md)启用活动策略，真实节省比例未验。原 R4 大案仍未通过。

  - [x] **P1 · 40 条告警的事件初诊** · 按[事件容量实施与接口](investigation_interfaces/03-incidents.md#p1-事件容量的实施与接口)核原失败、整轮预检、局部和跨批综合、同轮保存读回。原单次路径、原失败记录与现有 Case 范围分开核对。 [本机验收](../../../docs/operations/evidence/investigation-v2-incident-batches-20261214-01/README.md)覆盖原批离线复核及新批 Kafka 至调查 C1。模型回答和外部查询为替身，未核销 R4。

  - [x] **09 事件重要告警筛选** · 按[本批约定](investigation_interfaces/implementation-plan.md#r4-三个模块的联合验收)验证历史例外、版本、未核和当前选择回查。[目录与覆盖](../../../docs/operations/evidence/investigation-v2-case-memory-20261214-01/09.md)和[隔离 Kafka 同案](../../../docs/operations/evidence/investigation-v2-case-memory-20261214-01/03.md)已读回，生成与查询为替身。
  - [x] **06 调查整案记忆压缩** · 核 C3 和 C6 的可逆表达、逐成员回查、例外及原预算。[两阶段输入和引用](../../../docs/operations/evidence/investigation-v2-case-memory-20261214-01/06.md)和[隔离 Kafka 同案](../../../docs/operations/evidence/investigation-v2-case-memory-20261214-01/03.md)已读回，生成与查询为替身。
  - [x] **05 续案记忆交接** · 核满额后剩余成员分配、冻结和原链回查，前案只作参考。[同事务交接](../../../docs/operations/evidence/investigation-v2-case-memory-20261214-01/05.md)和[隔离 Kafka 同案](../../../docs/operations/evidence/investigation-v2-case-memory-20261214-01/03.md)已读回，生成与查询为替身。

  - [ ] **Case 连续扫描的整案压缩与关联核查** · [分步设计与验收](investigation_interfaces/implementation-plan.md#同一事件持续产生大量同类告警)。复用 Fusion 的归属与原件，先区分已接收、待核与该轮是否调用模型，再按活动归并重复观察，核跨组例外与前后版依据，明确整案未核范围。题级分包通过不等于本项完成。 [事件筛选、案内压缩和续案交接](../../../docs/investigation/v2-event-case-compression.md)已完成三项直接验收。[前批独立复核](../../../docs/operations/evidence/investigation-v2-groups-live-20261214-01/09.md)覆盖压缩仍超限后的分组与跨组核验。[前批验收](../../../docs/operations/evidence/investigation-v2-followthrough-20261214-01/README.md)已核 5 条活动和例外，隔离库以实配分词和受控生成核了 40 条单次与 42 条自然分组。[前批 32 条常驻实跑](../../../docs/operations/evidence/investigation-v2-closure-20261214-01/README.md)已核真实输入和拒发。事件未诊断，C3 与 C6 局部能放下，综合预检均超限，原题有候选，当前仅系统不确定判断。[两项历史引用修正](../../../docs/operations/evidence/investigation-v2-closure-20261214-01/09.md#修正后独立验收)已核本机加载和同轮冻结计量，事件与初判可单次，收尾仍需分组。原轮无有效诊断和初判，复算仅适用各自阶段。[新一批 32 条](../../../docs/operations/evidence/investigation-v2-p0-live-20261214-01/08.md)事件单次通过并带到调查，C3 未知，C6 首组拒收。真实跨组综合与完整模型交付仍未通过。
    - [x] **05 整案跨组综合** · 核原题、端点、例外、正反方向与原交付合同。 [局部、综合和错引拒收](../../../docs/operations/evidence/investigation-v2-groups-live-20261214-01/05.md)定向检查通过。
    - [x] **06 整案分组执行** · 核 C3 和 C6 压缩后容量分流、原额度、步骤、落库及原轮读取。 [隔离库验收](../../../docs/operations/evidence/investigation-v2-groups-live-20261214-01/06.md)使用受控计量和生成，5 条、40 条两轮各 6 次，另验额度不足时收尾不发局部。
    - [x] **07 本机常驻站装配** · 核原服务、分组实装、预算、执行版本和入口。 [切换后核对](../../../docs/operations/evidence/investigation-v2-groups-live-20261214-01/07.md#本机切换结果)已验调度器、原生调查 HTTP、同一旧轮与公开合同。
    - [x] **03 本机 Kafka 真实流程** · 按[逐层验收](investigation_interfaces/implementation-plan.md#整案超量分组与本机真实流程)核全新真实调用及结果读回，分组与单次分列。 [5 条告警、1 起事件和 1 轮调查](../../../docs/operations/evidence/investigation-v2-groups-live-20261214-01/03.md)已走通，[08 同案读回](../../../docs/operations/evidence/investigation-v2-groups-live-20261214-01/08.md)确认已采用有效判断。执行完成，整案交付为 `partial`，活动均未归类，初判与收尾各单次，题级仅单包。只核销真实流程和读回。
    - [x] **05 C6 分句与父项状态** · [范围、顺序和验收](design.md#c6-分句与父项状态) · [05 接口](investigation_interfaces/05-cases.md#c6-分句与父项状态)。[本批受控验证](../../../docs/operations/evidence/investigation-v2-followthrough-20261214-01/05.md) 130 项通过。单次与分组综合的生成分支已通过离线语法编译及 20 项匹配核验。单句提示已加强，原逐句接收检查仍生效。保留[上轮三项失败](../../../docs/operations/evidence/investigation-v2-groups-live-20261214-01/09.md#生成与接收约束的差距)，真实模型复验另记。
    - [x] **07 活动入口与收尾版本部署** · [按序预检与切换](investigation_interfaces/implementation-plan.md#同类网络活动与收尾的本机复验)。先核网络活动的同组、异结果、原件归属和与 06 共用的容量边界。待 05、06 冻结且前序通过，再只处理本机受影响服务，按原预算复核新进程、接口、旧轮、锁、轮询及回退路径。[装配记录](../../../docs/operations/evidence/investigation-v2-followthrough-20261214-01/07.md)分列预检与实际部署。
    - [x] **03 新批活动和实配收尾** · 依赖 07 版本核验，由 07 按[实际流程](investigation_interfaces/implementation-plan.md#同类网络活动与收尾的本机复验)唯一投递并升案一次。核同案正反材料、活动组、C3/C6 压缩与拒收、同轮问题与参考、用量和当前判断，按[实跑记录](../../../docs/operations/evidence/investigation-v2-followthrough-20261214-01/03.md)分别判定执行与交付。 本条仅登记实跑和分项核验完成。原任务失败，整案部分交付，核心结论未获采用。
    - [x] **08 指定原轮独立查阅** · 依赖 03 的终态任务和唯一轮次定位。按[原轮核验](investigation_interfaces/implementation-plan.md#同类网络活动与收尾的本机复验)核原生 HTTP、数据库与本机 4177 同一新案，旧批保留。[读回记录](../../../docs/operations/evidence/investigation-v2-followthrough-20261214-01/08.md)区分已采用、候选、缺口与未发。 本批已核三处同案、活动归并和例外，整案执行失败、部分交付，C6 原答未闭合，未采用当前判断。仅核销独立查阅。

    - [x] **05 整案跨组综合复用同一来源枚举** · [等价条件](design.md#整案跨组综合的来源枚举复用)与[原位验证](../../../docs/operations/evidence/investigation-v2-followthrough-20261214-01/05-sources.md)。仅复用综合报文中等价的允许集合，3,186 项匹配、离线编译与原位 141 项受控测试通过。真实分组生成另验。
    - [x] **06 自然容量触发与跨组综合读回** · 按[直接验证](investigation_interfaces/implementation-plan.md#整案综合容量的直接验证)核 5、40、42 条同案活动和单次余量。[隔离受控生成](../../../docs/operations/evidence/investigation-v2-followthrough-20261214-01/06.md)保留首次拒发，原限额下新轮 42 条自然分组，合计 5 次，C6 完整、整案部分交付。真实分组生成另验。
    - [x] **06 同活动不同结果对照** · 按[独立步骤](investigation_interfaces/implementation-plan.md#活动结果对照的直接验证)完成[代表与原件读回](../../../docs/operations/evidence/investigation-v2-followthrough-20261214-01/06.md#不同结果的对照与原件读回)。原活动两种结果均已进入综合消息，来源标签未扩大引用范围。正式路径 44 项定向检查、同报文重计及原轮只读复查通过。
    - [x] **07 分组正式版本常驻核验** · 按[合入后核验](investigation_interfaces/implementation-plan.md#分组改动合入后的常驻核验)复核五处业务差异、两端同版、单锁、旧轮与[本轮失败记录](../../../docs/operations/evidence/investigation-v2-followthrough-20261214-01/03.md)保留。[装配与回退](../../../docs/operations/evidence/investigation-v2-followthrough-20261214-01/07.md)不触发生成。
    - [x] **09 活动归并与收尾独立复核** · [本批记录](../../../docs/operations/evidence/investigation-v2-followthrough-20261214-01/09.md)核分组等价、角色、余量及原轮保留。只核销检查工作，实跑有缺口。
    - [x] **05 普通 C6 一次核心补答** · [范围](design.md#普通-c6-缺核心时一次补答)与[直接验收](investigation_interfaces/implementation-plan.md#普通-c6-一次核心补答的直接验证)。[受控验证及原位复核](../../../docs/operations/evidence/investigation-v2-closure-20261214-01/05.md)已核首答、额度、时限、缺失核心和跨连接读回。合格补答保留部分交付，未知不重派。上批失败保留，常驻实模另验。
    - [x] **07 网络大案预检及调查版本加载** · [先事件再调查](investigation_interfaces/implementation-plan.md#网络大案先验证事件再切换调查)核实可用容量、来源、锁、配置、回退和正式部署，留[装配与旧轮读取](../../../docs/operations/evidence/investigation-v2-closure-20261214-01/07.md)。
    - [x] **03 网络大案独立真实执行** · 原生 Kafka 唯一新批，事件终态后经原身份手工升案。事件超量拒发须保留原计量和缺口，独立判定是否有可用诊断及 C1、C3 是否如实处理。[本轮实录](../../../docs/operations/evidence/investigation-v2-closure-20261214-01/03.md)分列真实模型、分组触发、核题、收尾、交付及未覆盖项。 已实跑至终态并逐项核回。32 条分诊完成，事件未能生成诊断，C3、C6 均在综合预检拒发，原题有 1 份候选。仅核销本次独立执行和记录，真实跨组综合与完整交付未通过。
    - [x] **08 网络大案同轮读回** · 依赖 03 本次终态和原始回执。[独立查阅](../../../docs/operations/evidence/investigation-v2-closure-20261214-01/08.md)核原件、原轮、原题、采用状态及 4177，旧轮保持不变。 已核本批 32 份原件、同一调查首轮、题级 1 候选、原生 HTTP 和快照。事件和整案生成均未发，系统登记不确定判断，整案执行失败、部分交付。仅核销读回。
    - [x] **03 事件历史引用与原限额复测** · 按[直接验收](investigation_interfaces/implementation-plan.md#事件历史引用的直接验收)核实超限后同回执复用、精确依赖、角色、原位置和分批回退。[正式路径及独立库](../../../docs/operations/evidence/investigation-v2-closure-20261214-01/03-incident.md)已核，原轮实配复计 62,642 / 65,536，独立 PG 受控生成和原生读回通过。旧别名回放 4 项既有失败保留。真实新轮另验。
    - [x] **06 整案历史判断引用** · 按[直接验收](investigation_interfaces/implementation-plan.md#整案历史判断引用的直接验收)验证同版同主体投影、发起者与原号读回、依赖保护和两阶段真实计量。保留原失败，未发模型的复算与真实新轮分列。 [冻结复算及正式路径](../../../docs/operations/evidence/investigation-v2-closure-20261214-01/06.md)和隔离 PG 一案核验通过。受控生成下 C3 两个展示号均已引用并按 6 个原位置回查，真实新轮整案另验。
    - [x] **07 历史引用调整后的本机装配** · [核同版和回退](investigation_interfaces/implementation-plan.md#历史引用调整后的本机装配)，依赖 03 和 06 验收与原位复核。只加载原服务并核原轮、策略和输入合同，[装配记录](../../../docs/operations/evidence/investigation-v2-closure-20261214-01/07-capacity.md)不计作真实生成验收。 已核 332 份源码、本机双端、原配置、两批 41 个任务及本批 34 份原账本。仅核销冻结计量复核和装配，无新生成。
    - [x] **09 网络大案独立复核** · [事件原计量](../../../docs/operations/evidence/investigation-v2-closure-20261214-01/09-incident.md)和[调查原轮复算](../../../docs/operations/evidence/investigation-v2-closure-20261214-01/09.md)核实正式装配、原请求、来源分层和容量上限。事件 2 次仍不足分组。8 次仅离线假设，未改现站。手动推进仅本批，原轮询已恢复。[修正后复核](../../../docs/operations/evidence/investigation-v2-closure-20261214-01/09.md#修正后独立验收)核实事件原号和三类许可集合、两阶段各 992 个历史位置及精确依赖、综合预留和双端实装。事件单次 62,642，初判单次 59,708，收尾单次 73,487，需分组，综合含预留 61,326。仅核销独立复核，未发新模型请求。
    - [x] **07 本机事件 8 次策略与回退** · [实施与恢复](investigation_interfaces/implementation-plan.md#本机事件预算切换与新一轮网络活动)。核对上一版 332 份源码、双端同源策略和 09 独立复核，仅切换事件单轮次数。确认配置摘要、原锁与轮询、原生合同、旧轮和当前指针。[07 装配记录](../../../docs/operations/evidence/investigation-v2-p0-live-20261214-01/07.md)。 仅 1 字节变化，已核双端实际加载和单锁、两批 41 个旧任务与 34 份原账本，未重派。
    - [x] **03 网络活动新批手动执行** · 依赖 07 本机双端核验，唯一新批 32 条从 Kafka 进入 Fusion，按本批原任务就绪次序手动推进，逐项核分诊、同事件诊断、一次带题升案和真实调查。恢复原站后单列分组是否发生、真实生成、交付与未达项。[03 执行记录](../../../docs/operations/evidence/investigation-v2-p0-live-20261214-01/03.md)。 已完成原轮执行、恢复和分项读回，32 条分诊与事件已完成，调查 C3 超时未知、C6 首组正反引用相同被拒，完整交付未过。
    - [x] **08 网络活动新批独立读回** · 依赖 03 终态及身份冻结。仅查本批原件、任务、计量、调用、判断、采用、记忆与例外，独立核对实际交付和缺口，取得落库快照后保留旧批并核本机 4177 新收录。[08 读回](../../../docs/operations/evidence/investigation-v2-p0-live-20261214-01/08.md)已核 34 个任务、当前指针和[4177 本轮](http://127.0.0.1:4177/#20261214T111909865957Z)。事件完整，调查任务失败、Run 未知、部分交付，未生成候选或整案判断。仅核销本次读回。
    - [x] **09 本机事件单轮调用上限独立校核** · `investigation-v2-p0-live-20261214-01` 按[本机单项调整](design.md#本机事件单轮调用上限与冻结边界)核 07 候选只改事件 2 次至 8 次。用真实分词器对照 32 条原轮的单次和分组规划，验证新旧冻结、单轮次数、令牌、时限和旧轮保留。[离线校核通过](../../../docs/operations/evidence/investigation-v2-p0-live-20261214-01/09-budget.md)。两者单次同为 62,642，原始超限投影仅在候选可规划两局部加综合，预留 68,031。现场加载与真实生成另验。
    - [ ] **真实模型收尾与整案完整交付** · [上一批原轮](../../../docs/operations/evidence/investigation-v2-followthrough-20261214-01/03.md#c6-的失败位置与边界)收到 `stop` 时原答未闭合，保留 8 个单元和 12 项缺口，原任务失败且当前判断为空。[前批 32 条](../../../docs/operations/evidence/investigation-v2-closure-20261214-01/03.md#同一事件手工升案和调查)C3、C6 均在生成前停止，未触发补答，调查任务失败、交付部分，当前仅有系统不确定判断。[本机新批](../../../docs/operations/evidence/investigation-v2-p0-live-20261214-01/08.md)事件已通过，C3 超时且送达未知，C6 第一组正反引用重合而被拒收，未执行第二组或综合。无当前判断和可采用结果。保留各批原结果，不重派、不反复采样、不放宽校验。真实分组综合、父子状态与单句、完整交付、采用和原件回查仍待验。同题多包与常驻网络历史另验。

- [x] **08 运行记录查阅** · [跨案新批冻结与实点](../../../docs/operations/evidence/investigation-v2-history-live-20261213-01/08.md)已核原轮请求、历史参考和原件、两题前后版及人工确认来源。回应另在原库活动和目标记录核对，4177 无单独回应面板。历史截断、整案部分交付和严格标记扫描未通过保留。

**前批通过范围**

- [x] **本机周期续核部署核验通过。** `investigation-v2-periodic-live-20261213-01` 已核[原 dispatcher](../../../docs/operations/evidence/investigation-v2-periodic-live-20261213-01/07-deploy.md#本步结果)和[调查 HTTP](../../../docs/operations/evidence/investigation-v2-periodic-live-20261213-01/05-deploy.md)的实际版本、工作流装配与同库同租户读回，原配置和单调度保持。按[本机运行核验](investigation_interfaces/task-memory.md#先核本机运行版本)仅确认部署。本机两波 Kafka 自然周期另见下一项。
- [x] **再验两波 Kafka 自然周期同案。** [本机同案流程](investigation_interfaces/task-memory.md#部署通过后走同一案)通过。人工带目标升案，第二波由原调度触发[事件重诊](../../../docs/operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#事件自然周期)和[在办调查续查](../../../docs/operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#调查自然周期)。已核入案暂停、两轮 C6 前同题候选、用量、显式复核、[四版三稿](../../../docs/operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#原题复答和阶段稿)、[原生 HTTP](../../../docs/operations/evidence/investigation-v2-periodic-live-20261213-01/05-read.md#人工复答后的-war-room-终态)、[原版 4188 暂停现场](../../../docs/operations/evidence/investigation-v2-periodic-live-20261213-01/02.md#暂停现场核验)和[4177 冻结查阅](../../../docs/operations/evidence/investigation-v2-periodic-live-20261213-01/08.md#查阅验收)。[两轮整案](../../../docs/operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#两轮整案交付边界)均为 `partial`，续轮比较缺本轮依据，正文质量未验，原轮未用跨案历史。

- [x] **在办 Case 的周期续核已实现并通过直接验证。** 06 按[同轮合同](investigation_interfaces/task-memory.md#持续跟随的后续接线)接入扫描专用登记、服务来源核验和冻结待核题。[240 项定向检查通过](../../../docs/operations/evidence/investigation-v2-periodic-20261213-01/README.md#验证记录)，核过原轮预算、无适用题零生成、候选或原因读回、人工确认及旧用户兼容。[本步验收范围](investigation_interfaces/task-memory.md#本步直接验收与部署实证)限新增入案主例及定向替身。部署结果见上项，同案新增已核自然周期，换版完整周期和真实模型跨包综合未验。

- [x] [War Room 整案进展首屏](investigation_interfaces/war-room-product.md#产品首屏的整案进展)完成产品组件接线和[离线验证](../../../docs/operations/evidence/investigation-war-room-progress-20261213-01/README.md)。只读复用已有案件判断、原轮结果、案内记忆和人工任务，按原身份和修订查回依据。46 项测试及全量类型检查通过。常驻站见下一项，各来源是否纳入同一轮仍须另核。
- [x] [4188 整案进展与同题对照](investigation_interfaces/war-room-product.md#4188-整案进展与同题对照)。`investigation-war-room-live-20261213-01` 经[02 直接验证](../../../docs/operations/evidence/investigation-war-room-live-20261213-01/02-ui.md#直接验证)后，[03 仅更新本机 Web](../../../docs/operations/evidence/investigation-war-room-live-20261213-01/03-web.md#实际读回)。[02 真实登录同案](../../../docs/operations/evidence/investigation-war-room-live-20261213-01/02-live.md#真实浏览器核验)在桌面与窄屏核过四项进展、同题两次答复、上次依据、复答后回看暂停、返回最新与图谱。采用来源和最近结果分属不同轮次仅经离线组件验证。本步仅验产品查阅，整个变更仍未完成。

- [x] **同轮题级核查已接入 Case 执行器并完成直接验证。** [06 实施合同](investigation_interfaces/task-memory.md#同轮调用合同)及[直接验证](../../../docs/operations/evidence/investigation-v2-task-execution-20261213-01/README.md#直接验证)。`C4.routing` 提交后按受信任务核题，候选或原因先保存，C6 计入本轮题级消耗。首轮、普通续轮、本人确认及按版读回已验。217 项通过（含新增 7 项），存储、网关、外部补查和整案生成为替身。另有一项事件诊断替身缺 `run.kind` 未通过，单列后置。
- [x] **本机同案功能验收。** [07 前批用户检查](../../../docs/operations/evidence/investigation-v2-inrun-20261213-01/07-run.md)按[同案顺序](investigation_interfaces/implementation-plan.md#本轮同案顺序验收)走通 Kafka 多警、同事件人工升案、两轮 C6 前单包候选、普通检查自动选回原题、旧答沿用和显式复核。四版记忆、三份草稿已按号核对。08 已核[4177 新快照](http://127.0.0.1:4177/#20261213T034357978893Z)及[可见范围](../../../docs/investigation/v2-test-data.md#L5)，题级查工件原件，阶段稿仅见索引。题级两轮 `complete`，整案均 `partial`，未评内容准确率。该批未验证周期核题、跨案历史、分批综合或发布。保留[前版首轮失败](../../../docs/operations/evidence/investigation-v2-task-memory-20261213-01/07-run.md)及原答。
- [x] **同轮用量直接读回。** [原轮对账](../../../docs/operations/evidence/investigation-v2-inrun-20261213-01/07-run.md#L40)确认详情每轮漏计一次题级调用，整案 `execution` 已正确。[轮次详情、调查历史列表及指定轮次卡片](investigation_interfaces/task-memory.md#轮次用量读回)已共用同轮汇总。[06 替身检查](../../../docs/operations/evidence/investigation-v2-run-usage-20261213-01/README.md#直接检查)通过 22 项，HTTP 合同基线另有无关差异未通过。[07 实库](../../../docs/operations/evidence/investigation-v2-inrun-20261213-01/07-usage.md#结果)和[05 本机 HTTP](../../../docs/operations/evidence/investigation-v2-inrun-20261213-01/05-usage.md)已按原轮只读核对。两轮三个读口每轮均为 3 次，token 与原交付一致。保留原步骤、两种工具计数和计价口径，未重发。
- [ ] **保留上批未通过结论** [统一题级核查](investigation_interfaces/memory-run.md#本步验收状态)。第二包执行未知，未发综合，原批不重发，与新批分开记录。
- [x] [按任务核验绑定与只读选题](investigation_interfaces/task-memory.md#复用已有只读选题)。06 已实现 `CaseService.preview_investigation_task_memory`，新增 5 项，含正常路径共 12 项通过，Ruff 和 OpenSpec 严格校验通过。限内存替身和只读调用，未发起生成或真实投递。

- [x] [按待核变化接续原题](investigation_interfaces/pending-continuation.md)。[本机 Kafka 两波复核](../../../docs/operations/evidence/investigation-v2-continuation-20261213-01/README.md)已验普通检查空业务参数、自动关联原题、按轮取材、旧答暂停和四版读回。定向 119 + 11 项通过，同轮多题与换版两项修复已独立复验。两轮报告部分交付。该批未验周期扫描、自动调用题级核查、无目标自动出题及产品写入交互。

- [x] [本机常驻产品站与会话分工](investigation_interfaces/product-alignment.md)。Web、真实平台登录、转发和原生 HTTP 已连接原调查库。[本机浏览器 13 项检查](../../../docs/operations/evidence/investigation-v2-site-20261212-01/README.md)覆盖队列一致、空态、缺案错误及关联页面主列表。见[用户反馈与顺序](../../../docs/investigation/current-issues.md#调查-v2-产品问题)。
- [ ] [常驻站非空同案读回](../../../docs/operations/evidence/investigation-v2-site-20261212-01/06.md)。常驻站已有本批 Kafka 合成案件可查。自然业务案件的详情、题目和图谱仍单列待验。
- [x] [首题登记和跨轮沿用](investigation_interfaces/opening-goal.md)。[从 Kafka 到同案复核](../../../docs/operations/evidence/investigation-opening-20261212-01/README.md)走过首批两条、事件升级、首题及首答、增量一条、原案续查、旧答暂停、复核与两站读回。57 项定向测试通过。两份报告均为部分交付，原题未决。升级目标和人工角色记录由内部用例提交，产品写入口另验。

2026-12-12 调查重构按[已确认的整体流程与模块顺序](alert-investigation-overview-20261212.md#模块之间如何交接)推进。已有[告警接收、辨重与分诊](alert-intake-triage-design-20261212.md)及[六模块的函数与接口设计](investigation_interfaces/README.md)。[需求到函数的设计审计](investigation_interfaces/design-audit.md)已登记待补合同。V2 当前按[单一应用场景及分步计划](investigation_interfaces/implementation-plan.md)推进。已完成[开源选型](investigation_interfaces/open-source.md)与[同来源双题本地验证](../../../docs/operations/evidence/memory-scope-20261212-01/README.md)，结构校验与模型质量结论分开。[首步按轮读取目录](investigation_interfaces/first-read.md)已通过 17 项直接测试及[隔离 PostgreSQL 读回](../../../docs/operations/evidence/investigation-catalog-20261212-01/postgres.md)。[原题、答案与更正存取](investigation_interfaces/question-storage.md)已接入案级工件，[54 项定向测试及 25 项隔离库检查](../../../docs/operations/evidence/investigation-memory-20261212-01/README.md)通过。[在办事件跟随与逐题待核](investigation_interfaces/incident-inflow.md)已通过 58 项定向测试与 [26 项隔离库检查](../../../docs/operations/evidence/investigation-inflow-20261212-01/README.md)。[自动跟随补验](../../../docs/operations/evidence/investigation-inflow-auto-20261212-01/README.md)另 18 项通过，事件输入拦截后以失败终结。[进度图](alert-investigation-progress.svg)标明本轮 05 和其余待接项。[新轮人工复核与同题更新](investigation_interfaces/recheck.md)已通过 82 项定向测试及[最终批 28 项隔离库核对](../../../docs/operations/evidence/investigation-recheck-20261212-01/README.md)。[原件换版检查](investigation_interfaces/material-revision.md)已通过 99 项定向测试及[最终批 34 项真库核对](../../../docs/operations/evidence/investigation-revision-20261212-01/README.md)。[记忆模块图](investigation-memory-progress.svg)单独展示已验和未接入范围。[替代版复核和只读投影](investigation_interfaces/replacement.md)已与[本机 4177](../../../docs/operations/evidence/investigation-memory-4177-20261212-01/README.md)对接。保留既有告警交接与人工升级，不引入新审批。原任务编号与勾选状态保持。

- [x] [完整单包逐题作答](investigation_interfaces/memory-answers.md)已接内部服务。实际一次生成，两题中一题保留候选、一题退回，原题未改写。[验收记录](../../../docs/operations/evidence/investigation-answers-20261212-01/README.md)。
- [x] [同题开源接入验证](investigation_interfaces/open-source-trial.md)已在本机验证 Graphiti 嵌入式时序查询、Hindsight 显式撤回后刷新、Lossless Claw 按题压缩和原件展开。[三路读回](../../../docs/operations/evidence/investigation-oss-20261212-01/README.md)按来源对照，实际范围只到隔离验证。
- [x] [定向补核](investigation_interfaces/memory-followup.md)已接入内部服务，隔离库验证按父分析号只发一次、合格题保留、两项新旧判断可查。原漏项已答，两项仍有异议。[程序验证与模型结果](../../../docs/operations/evidence/investigation-followup-20261212-01/README.md)分列。
- [x] [Hindsight 固定问题刷新](investigation_interfaces/hindsight-refresh.md)已接内部服务，按题保留更正前后的文档、来源和用量。旧接线两次真实刷新，来源完整但原生文档无法作为题答直接解析。[本机记录](../../../docs/operations/evidence/investigation-hindsight-20261212-01/README.md)。
- [x] [插件与主调查次数分开](investigation_interfaces/hindsight-refresh.md#插件用量与调查次数分开)。[本机双刷新](../../../docs/operations/evidence/investigation-hindsight-20261212-01/README.md#插件独立计量验收)已验主调查用量、步骤与上限不变，两轮结构化结果均已读回。
- [x] [Hindsight 每轮调用计划和字段核验](investigation_interfaces/hindsight-refresh.md#本轮先计划再按字段核验)。两轮原题和字段号核对通过。更正后对未变字段的历史分歧已有单独核验，[原记录与离线复核](../../../docs/operations/evidence/investigation-hindsight-20261212-01/README.md#固定题逐字段核验)分列，未自动采用。
- [x] [人工逐项复核证据方向](investigation_interfaces/direction-review.md)。在[两组隔离库](../../../docs/operations/evidence/investigation-directions-20261212-01/README.md)验证补核和固定题刷新后的提交、保存、读回、下一轮取材与 4177 追溯。未决为模拟意见，真实分歧另列。
- [ ] 处理[固定题刷新后的证据方向分歧](../../../docs/investigation/current-issues.md#调查-v2-hindsight-结构化题答未完成)和[补核后仍未解决的证据方向冲突](../../../docs/investigation/current-issues.md#调查-v2-单包作答的漏核和方向冲突)，并核实[分批核查的方向分歧](../../../docs/investigation/current-issues.md#调查-v2-分批核查的方向分歧)。真实模型综合质量仍未验，保留现有失败和未执行记录。
- [x] [调查图谱产品入口](investigation_interfaces/investigation-graph.md#产品页入口和题目来源)。四个只读场景已接原关系图和 War Room。常驻站已核交付资源，[隔离演练浏览器 21 项](../../../docs/operations/evidence/investigation-graph-entry-20261212-01/README.md)通过。
- [x] [03 调查历史中的重复 IP](investigation_interfaces/investigation-graph.md#调查历史中的重复-ip)。仅原轮图按来源范围折叠，已验筛选计数、方向与角色、逐项来源、切回原图及共享入口隔离。[本步交接](../../../docs/operations/evidence/investigation-v2-p0-live-20261214-01/03-graph.md)记录本机源码、隔离浏览器与定向组件，运行站构建另交 02。
- [ ] [报告组合图第一步](investigation_interfaces/investigation-graph.md#逐步实施与直接验收)。先按一份已保存报告和一道题只读展示判断、正反引用、实体属性及原材料位置。用更正前后两版核对方向、暂停与历史，不混入其他题或实时匹配。后续当前题、变更对照、活动关系和探索按文中顺序逐步验收。
- [x] [阶段报告关键实体](investigation_interfaces/report-entities.md)已接内部只读查询，按原版观察列出逐属性引用和范围。[隔离库两版对照](../../../docs/operations/evidence/investigation-report-entities-20261212-01/README.md)原有 18 项和实体 12 项通过，另验跨轮冲突与缺失属性。
- [x] [阶段报告关键证据与来源](investigation_interfaces/report-evidence.md)已接内部索引和逐字段展开。按答复实际取材轮次回查，同一字段保留各题方向。[隔离库原稿复验](../../../docs/operations/evidence/investigation-report-evidence-20261212-01/README.md)通过 18 项检查。原稿可展开，更正后的新稿拒绝已撤回的引用，未改原稿或案件。
- [x] [阶段报告草稿与依据覆盖](investigation_interfaces/stage-report.md)已接内部保存及按编号回查。[隔离 PostgreSQL 两版对照](../../../docs/operations/evidence/investigation-stage-report-20261212-01/README.md)通过 31 项检查。撤回一项支持依据后，受影响题在新稿待核，原稿、旁题和独立批次核查保留。未发布完整报告或改写案件判断。
- [x] [War Room 读取完整性](investigation_interfaces/war-room-product.md)核对空案与缺失记录、题号与序号引用。[7 项组件测试和产品全链读回复验](../../../docs/operations/evidence/investigation-war-room-http-20261212-01/README.md)通过。
- [x] [War Room 产品读取](investigation_interfaces/war-room-product.md)已接 SpiritHub 案件页、平台转发、原生 GET、CaseService 与 PostgreSQL。[本机联合验收](../../../docs/operations/evidence/investigation-war-room-http-20261212-01/README.md)验证同案默认和指定区间、刷新与原题定位。身份采用合成测试会话。既有全量合同差异保留，未部署至 21。
- [x] [War Room 首屏交接](investigation_interfaces/war-room-handover.md)已提供变化与分派索引、同题逐次答复方向和待跟进顺序。[服务验收](../../../docs/operations/evidence/investigation-handover-20261212-01/README.md)通过 10 项定向测试与 27 项隔离 PostgreSQL 检查。
- [x] [4177 首屏变化与下一步](investigation_interfaces/war-room-handover.md)已按同份导出分列进展、分派与待跟进。[页面验收](../../../docs/operations/evidence/4177-war-room-handover-20261212-01/README.md)61 项直接回归、桌面与窄屏通过。
- [x] [War Room 共享调查视图](investigation_interfaces/war-room.md)已接内部只读服务与 [4177 查阅](http://127.0.0.1:4177/#war-room)。[隔离 PostgreSQL 43 项检查及浏览器核对](../../../docs/operations/evidence/investigation-war-room-20261212-01/README.md)通过。新告警按批计数，逐题可回查正式答复、变化和待核项。直接改派只变更分派记录。未接聊天、在线同步或外部接口。
- [x] [4177 工作台入口](investigation_interfaces/4177-war-room-navigation.md)按快照识别 War Room，[直达、旧链和无数据边界](../../../docs/operations/evidence/4177-war-room-navigation-20261212-01/README.md)本机通过。
- [x] [4177 问题阅读路径](investigation_interfaces/4177-war-room-navigation.md)区分当前回答、取材、候选和人工确认，折叠历史。[定向回归、桌面与窄屏实点及旧短链复核](../../../docs/operations/evidence/4177-war-room-navigation-20261212-01/README.md)通过。
- [x] [同题综合压缩与原件回溯](investigation_interfaces/summary-compression.md)已接实际综合请求与只读展开。[隔离 PostgreSQL 43 项检查](../../../docs/operations/evidence/investigation-compression-20261212-01/README.md)通过，合成案三项支持共享原文、唯一反证单列、四项均可按原版展开。[4177 合成演练](http://127.0.0.1:4177/#compression)可逐项回查。旧计划离线重验通过，未验真实模型质量。
- [x] [逐题确认候选](investigation_interfaces/confirm-candidate.md)已接内部预览和显式确认。单包与分包均经定向测试。[隔离 PostgreSQL 38 项检查](../../../docs/operations/evidence/investigation-confirm-20261212-01/README.md)通过，模拟逐条核查新增告警后保留未决答复、旧版本及下一步。[4177 可对照原判断和人工意见](http://127.0.0.1:4177/#confirmed)。未验真实人工判定或模型质量。
- [x] [按原题增量续查](investigation_interfaces/incremental-analysis.md)。[两轮隔离库验证](../../../docs/operations/evidence/investigation-incremental-20261212-01/README.md)通过，第二轮四包沿用三包，新增核查和整题综合共两次替身调用。已验保存、重放、读回及 4177 来源跳转。未验真实增量模型效果。
- [x] [跨批次核查同一原题](investigation_interfaces/batch-analysis.md)已接显式服务和 4177，逐包留原答，按题综合。两批替身综合生成未决候选，本机模型因两批方向分歧未综合。[程序和读回验证](../../../docs/operations/evidence/investigation-batches-20261212-01/README.md)已完成，未自动采用。
- [x] **本机题级历史独立取材已通过隔离验证。** [配置与调用](investigation_interfaces/memory-context.md#本机题级历史召回的独立接入)已接上原入口。[40 项定向检查及真实隔离实测](../../../docs/operations/evidence/investigation-v2-history-runtime-20261213-01/README.md#直接验收)核过 LangGraph、本机 Ollama、Qdrant、PostgreSQL、旧版排除及保存读回。临时环境已清理，常驻站未启用。
- [x] **为原 dispatcher 提供题级历史可选装配。** [`--history-config`](investigation_interfaces/memory-context.md#本机-dispatcher-的可选历史配置)已接入。[3 项定向用例、Ruff 及断网探针](../../../docs/operations/evidence/investigation-v2-history-runtime-20261213-01/06-dispatcher.md#验证)通过，核过默认关闭、显式选择、只读挂载、真实工厂与原策略。常驻站未启用，周期批次配置未改。
- [x] **本机专用历史来源部署与独立回核。** `investigation-v2-history-local-20261213-01` 的[服务部署](../../../docs/operations/evidence/investigation-v2-history-local-20261213-01/03-service.md#实际部署和核验)与[按清单索引、独立检索及原库回核](../../../docs/operations/evidence/investigation-v2-history-local-20261213-01/06-read.md#交接和执行)已验。[52 项检查、Ruff 和断网装配](../../../docs/operations/evidence/investigation-v2-history-local-20261213-01/06-read.md#定向验证)通过。有效引用已确认，结果上限截断和适用性排除使库内检索为 `partial`。[验收范围](investigation_interfaces/memory-context.md#本机专用历史来源的部署与回核)不含常驻站切换、真实跨案命中或 Kafka 周期同案。

- [x] [题级调查上下文](investigation_interfaces/memory-context.md)已接入 LangGraph 与 Qdrant。整案和分批保留相同的必查依据，历史卡独立引用，过期提交被拦截。[160 项服务测试、10 项编排测试及两批隔离库验收](../../../docs/operations/evidence/investigation-context-20261212-01/README.md)通过。该步仅验证取材，生成由单包作答步骤验证。
- [ ] 后置[复杂成员调整](investigation_interfaces/membership.md)，不阻塞本轮调查记忆及开源集成。
- [x] 在原题逐字段核对替代版，验证写入、退回、幂等和隔离库回放。[121 项定向测试及最终批 32 项 PostgreSQL 检查](../../../docs/operations/evidence/investigation-replacement-20261212-01/README.md)通过。
- [x] 从冻结导出生成单案记忆的当前态和逐次前后变化，已验旧案、乱序和破损记录。[投影测试](../../../docs/operations/test_processing_audit_memory_data.py)

- [x] 4177 从已签收的题级引用定位本题查询原始行，并显示本题无签收回答的收尾回执。40 项直接测试与浏览器读回通过。硅基流动的单题诊断引用了同一原始行的 8 个字段并保留了认证待核项。[验收记录](../../../docs/operations/evidence/case-question-answer-20261208-01/README.md)
- [x] 在现行时限内取得正式 C6 的题级签收并核对已存限制。最终批次在 277.7 秒完整返回，已从 PostgreSQL 与 4177 读回。目标题未引用本题查询，认证待核项未通过。[验收与原题](../../../docs/operations/evidence/case-complete-c6-20261208-01/README.md)
  - [x] 用同一份合成材料定位完整请求的时间消耗，核验首次生成、已闭合部分和本地签收，按实际证据验证正式入口。
  - [x] C6 聊天流接收已实现。定向用例验证超时前正文、题级字符区间与采用保护。真实完整批次经原题读回，较早的两个未知批次分别留存。
- [x] 核对 C6 常驻说明与输出合同，按指定历史基线的可用性收束比较说明。四项合同核对、七项证据结构检查通过。结果（本机留存 `../../../docs/operations/evidence/case-task-input-structure-20261208-01/checks.json`）
- [x] 修正 Deep/C6 的重复分组和 C6 重复的覆盖统计说明。同材料回放消除 7 行重复标题，36 个来源与原答 23 个签收单元逐项一致，两个相关测试文件共 53 项通过。[去重验收](../../../docs/operations/evidence/case-model-input-dedup-20261208-01/README.md)
- [ ] 按判断职责构造单题输入和输出，以同材料换任务、同任务换业务字段验证选材、引用、反证和待核事项，再评估全案收尾的组合方式。[设计](investigation-optimization-design-20261207.md#按题取证和全案收尾的输入输出设计)
  - [x] 收紧现有单题调用的补查来源，核验本题直接查询、确有回执的显式复用及跨题字段依赖。同一份冻结材料换题，本题的 8 个查询观察字段在相邻题中为 0。硅基流动签收回答引用其中 7 个，全部对回同一条实际查询行。[本步设计](investigation-optimization-design-20261207.md#单题调用怎样取得本题查询) · [原题及验收](../../../docs/operations/evidence/case-deep-question-evidence-20261208-01/README.md)
  - [x] 按本题选用的业务行或显式引用关联背景查询回执。两题各移出 6 份无关状态，原件经 HTTP 和 PostgreSQL 核对一致。真实单题回答、3 条限制和所引原行已读回。92 项定向测试及 54 项子测试通过。[本步设计](investigation-optimization-design-20261207.md#单题何时需要全案背景查询的状态) · [验收及回答](../../../docs/operations/evidence/case-deep-background-20261208-01/README.md)
  - [x] 核对上轮 21 个引用与原句，单题按判断签收支持与反证。最终硅基流动实测 3 句、9 个引用，7 个查询字段核回同一行。6 对同值材料字段在输入中各展示一次，4177 已打开实际引用及同值原路径。163 项定向用例通过。[本步设计](investigation-optimization-design-20261207.md#单题回答怎样说明每个判断的依据) [验收与原题](../../../docs/operations/evidence/case-deep-statements-20261208-01/README.md)
  - [x] 用同一份三句原答与三项待核实测硅基流动 C6。五题和总判断重复同一组 7 个原路径，前序 9 个引用在交接时失去逐句关联；已核对三项待核的去向及两阶段的原字段入口。[本步设计](investigation-optimization-design-20261207.md#整案收尾怎样沿用已签收的三句判断) · [原题及验收](../../../docs/operations/evidence/case-c6-statement-handoff-20261208-01/README.md)
  - [x] 将 C4 签收原句、每句支持与反证及原题待核带到 C6。用同一份材料复验了三句的 4、3、2 个字段、题级三项待核及历史兼容。硅基流动本轮三题复用四项材料，两题无引用，五题及总判断 14 句均无句级依据。[实测设计](investigation-optimization-design-20261207.md#整案收尾怎样沿用已签收的三句判断) · [本批原题及验收](../../../docs/operations/evidence/case-c6-signed-statements-20261208-01/README.md)
  - [x] C6 各题及总判断已逐句签收支持、反证和待核状态。本机硅基流动同材料复验得到 10 句，工作台逐句核对了 10 处支持和 6 句无引用待核。检测事实、行为性质、影响各选 4、0、1 个字段。原答仍有重复编号，保留质量记录。[收尾输出设计](investigation-optimization-design-20261207.md#c6-五题及总判断的逐句交付) · [原句及验收](../../../docs/operations/evidence/case-c6-output-statements-20261208-01/README.md)

- [x] 从原题查回后轮实际执行的直接查询。46 项定向测试与正式批次 21 项核对通过。隔离 ClickHouse 的命中和查空均由 PostgreSQL、正式 HTTP 和本机 4177 读回。另从已落库的两个明确建议核对了同一份回执的复用。[验收及原题入口](../../../docs/operations/evidence/case-question-query-20261208-01/README.md)

- [x] C3 缺节补答只发送待补字段用到的输出规则。两种协议及 77 项定向测试通过，历史真实原答兼容。独立 PostgreSQL 中初答 13 项及补答 1 项均已按原文核对，正式接口读回 9 份工件，工作台已登记。[本步设计](investigation-optimization-design-20261207.md#c3-缺节补答只携带待补字段的输出规则) [验收回执](../../../docs/operations/evidence/case-c3-supplement-schema-20261208-01/README.md)
- [x] C3 补答按待补章节选择冻结正文及可见来源，并共用完全相同的前序字段。129 项定向通过。同一受控首答分别经两批硅基流动补答，最终 13 项首答和 2 条建议已落库，两题引用可追到同一原字段。[实测及工作台](../../../docs/operations/evidence/case-c3-supplement-material-20261208-02/README.md) [本步设计](investigation-optimization-design-20261207.md#c3-补答按待补章节选择冻结的业务正文)
- [x] C3 补建议按待核问题关联到冻结材料的对象原字段。138 项定向通过。同材同首答经硅基流动补答一次，两条建议分别引用 10、2 项。Chrome 已逐项核回原材料值及查询回执，事实题引用范围偏宽，正文质量待核。[设计](investigation-optimization-design-20261207.md#c3-补建议时按原题和冻结材料恢复对象字段) · [验收与工作台](../../../docs/operations/evidence/case-c3-question-objects-20261209-01/README.md)

- [x] Deep 查询成功后的选材、签收与原值读回。关系题旧材料 6 个字段降至 5 个，本题新查询保留 8 个字段。67 项定向通过。相同请求的独立受控案签收 3 句，工作台逐项打开 4 处支持与反证。[本步设计](investigation-optimization-design-20261207.md#deep-查回结果后怎样按原题续答) · [双批次验收](../../../docs/operations/evidence/case-deep-continuation-20261209-01/README.md)
  - [x] 从真实硅基流动续答核对判断与依据。首次等待约 300 秒，未知回执保留。相同请求在新批次 17.41 秒完成，签收 3 句，支持分别为 1、3、2 处，反证均为 0。整题待核、两条限制和两种解释在工作台与原答一致，6 处引用全部打开核回。[真实续答、超时定位及逐句读回](../../../docs/operations/evidence/case-deep-real-continuation-20261209-02/README.md)
  - [x] 让同一份关系题原答进入真实 C6，核对三句、两条待核和两种解释在五题及总判断的去向。17 句均可从工作台查阅，13 处支持均核回原值。五题两两没有原字段交集。两句复述查询结果却漏引查询字段，同句重复填号也仍存在。[本次收尾与逐句原件](../../../docs/operations/evidence/case-c6-relation-lineage-20261209-01/README.md)
  - [x] 已验证跨原记录陈述的逐句签收诊断与工作台回查。同材料硅基流动 C6 共 13 句，3 句仍有 6 处漏引。20 处模型支持和 6 处待核字段均逐句点回原值。关系题与影响题仍共用三个字段，生成质量保留未通过。[实测回执](../../../docs/operations/evidence/case-c6-query-field-citations-20261209-01/README.md)
  - 本批 C6 引用完整性保留未通过，按负责人意见停止为同一原答追加模型采样。后续优先修正可由程序确定的输入问题。
  - [x] Deep 和 C6 从同轮 C2 冻结回执重新选择 C3 因容量省略的知识。固定回执换序后，相关深查各选入一次，授权依据题排除。C6 可沿两条原路径读回。[本步设计](investigation-optimization-design-20261207.md#按当前问题重选被-c3-预算省略的知识) · [本地核验](../../../docs/operations/evidence/case-knowledge-stage-selection-20261209-01/README.md)
  - [x] 在同一份受控告警材料上用硅基流动实测一次关系题。指引用于第二句的核查方法，保留一项待核。两句的六处引用已在工作台逐一回查。[本步设计](investigation-optimization-design-20261207.md#单题深查如何使用取证指引) · [验收](../../../docs/operations/evidence/case-deep-guide-use-20261209-01/README.md)
  - [x] 同材料完成真实嵌入、向量候选、适用性筛选及关系题输入核对。原指引成为 1 个候选，因缺少可比较主题被 C2 排除。工作台已打开原回执。[本步设计](investigation-optimization-design-20261207.md#原指引经过真实向量检索后能否进入关系题) · [实测](../../../docs/operations/evidence/case-live-guide-retrieval-20261209-01/README.md)
  - [x] 作者声明的调查题及成员参与取证指引选材。同材料两份同文候选只选中带声明的一份，五道 Deep 题仅关系题收到，C6 两种待核状态分别收到 1/0 份。工作台已读回原件。[本步设计](investigation-optimization-design-20261207.md#作者声明取证指引适用于哪道题) · [本机实测](../../../docs/operations/evidence/case-authored-question-guidance-20261209-02/README.md)
  - [x] 同材料生成一次真实 C6，工作台逐句核对 7 句及 10 处支持原值。原答无指引编号，关系题仍待核，受控 C3 的共用占位不足以验证具体待核继承。已离线复现错题引用可被签收。[本步设计](investigation-optimization-design-20261207.md#带题号的指引在-c6-正文中如何使用) · [本机实测](../../../docs/operations/evidence/case-final-authored-guidance-20261209-01/README.md)
  - [x] C6 按本轮冻结的题号和成员签收显式指引引用。三组原答回放中，授权题越界引用被拒收，关系题合法引用通过。独立 Run 保留同答的 7 句判断；工作台已打开拒收回执、完整原答、指引原版本和逐句原字段。[设计](investigation-optimization-design-20261207.md#c6-如何签收带题号的指引引用) · [验证记录](../../../docs/operations/evidence/case-final-guide-citation-scope-20261209-01/README.md)
  - [x] 用含取证指引的真实关系题深查原答完成硅基流动 C6。一条待核逐字成为原题第 2 句，状态保留待核；逐段对读未见转为事实。工作台已打开深查和收尾原答、签收回执及两句深查的六处原值。[本步设计](investigation-optimization-design-20261207.md#真实深查的待核在收尾时是否仍归原题) · [逐项验收](../../../docs/operations/evidence/case-deep-guide-pending-c6-20261209-01/README.md)
  - [x] 同材料四篇不同正文均经向量召回，C2 选中影响题和关系题指引各一篇。五道题按题取材，实际关系题请求只含关系题指引一次。落库后已核对四篇原行和版本，从工作台逐项打开候选决定、入选原文及实际请求。[本机验收](../../../docs/operations/evidence/case-multidoc-guide-retrieval-20261209-01/README.md)
  - 上一批关系题在单次 300 秒时限触发 `ReadTimeout`，没有收到正文。该次原答和用量继续记为未知。超时回执（本机留存 `../../../docs/operations/evidence/case-multidoc-guide-retrieval-20261209-01/checks.json`）
  - [x] 同一请求在独立批次只发送一次，7.762 秒收齐硅基流动原答。唯一一句判断的两条支持各自从工作台点回原值，反证为空。入选指引在请求中出现一次，此句及引用的 C3 前序分析均未显式引用该原行。指引正文、身份与版本已从 C2 核对。[逐句验收](../../../docs/operations/evidence/case-multidoc-guide-deep-answer-20261210-01/README.md)
  - [x] 用真实 Deep 原答走一次 C6 并核对部分签收。第 1 项在原题保留片段，第 2 项未能确认，第 3 项逐字保留。五题和总判断共 9 句，均未显式引用指引或深查原答。工作台查回 24 处句内原字段。第 2 条建议和严重性意见未签收，本次未生成整案 Result。[本步验收](../../../docs/operations/evidence/case-relation-three-pending-c6-20261210-01/README.md)
  - [x] C6 对同一材料已证实等价的原始与标准化字段合行。用原批冻结输入复现全部派发正文，修复后 12 行合为 6 行，其余正文逐行相同。离线浏览器逐句核对 24 处原值和等价路径。[本步设计](investigation-optimization-design-20261207.md#收尾怎样展示同一材料的两个等价原字段) · 离线回执（本机留存 `../../../docs/operations/evidence/case-relation-three-pending-c6-20261210-01/mirror-readback.json`）
  - [x] 合行后用同一份材料向硅基流动派发一次 C6。五题及总判断共 9 句，三句仍引用同样的 7 个原路径。第 1、3 项待核在原题找到改写，第 2 项只能在其他位置明确定位。第 4 条补查建议的知识引用越题被拒，Result 部分交付，21 处原值均从工作台逐句读回。[本步设计](investigation-optimization-design-20261207.md#字段合行后真实收尾是否仍跨题复用同一批依据) · [真实验收](../../../docs/operations/evidence/case-c6-mirror-live-20261210-01/README.md)

- [x] 新 Run 显式承接原题。隔离 PostgreSQL 与正式 HTTP 的 25 项核对、54 项定向用例通过。本机 4177 从第三轮目标题回到第一轮指定原题并返回，普通比较仍指向第二轮。[本步验收与入口](../../../docs/operations/evidence/case-question-continuation-20261207-01/README.md)

- [x] 按原问题接手。Case 快照已按来源 Run 和原题关联回答、补查、依据和人工修订。24 个定向及相关用例通过，本机 4177 浏览器已沿一道已保存的未决问题打开原件。[验收与问题入口](../../../docs/operations/evidence/case-question-handoff-20261207-01/README.md)

- [x] 事件诊断进入已有 Case。42 个定向用例通过。当前接收 Case 的新增成员已在隔离 PostgreSQL 走通分配、受理和冻结，正式 HTTP 读回相同材料，本机 4177 已登记包含前后两轮的快照。[验收回执](../../../docs/operations/evidence/incident-case-handoff-20261207-01/README.md) · [本步设计](design.md#后续工作顺序) · [优化分步顺序](investigation-optimization-design-20261207.md#交付顺序与成效判据)
- [x] 修复新一轮 C3 的事件研判选材。同一冻结材料下，仅属案外的研判在常规输入及相邻题中为 0 条，点名原件的追问取回 1 条，错误角色在原题待核。已从业务 HTTP 与本机 4177 查回案内、联合、案外及历史原件。[本步设计](investigation-design-roadmap-20261203.md#第一步按本轮范围选择事件研判) · [本地验收](../../../docs/operations/evidence/case-c3-incident-scope-20261210-01/README.md)
- [x] 中断报告沿用领取时冻结的前轮选择。首次中断与前轮失败的两案已在本机真库走通，C6 明细、JSON 和 Markdown 一致。已从业务 HTTP 和 4177 打开直接前轮并核对原采用来源。[第二步设计](investigation-design-roadmap-20261203.md#第二步实施与验收安排) · [本地验收](../../../docs/operations/evidence/case-interrupted-comparison-fix-20261210-01/README.md)
- [x] 告警及事件历史读回当轮签收的有效片段与缺口。分别从公共接口和 4177 核对原件，并验证前轮采用指针、旧回执和损坏来源。[第三步设计](investigation-design-roadmap-20261203.md#第三步实施与验收安排) · [本地验收](../../../docs/operations/evidence/stage-partial-history-20261210-01/README.md)
- [x] C3、单题深查与实际派发按同一冻结绑定筛选可查对象、来源与有效时间窗。混合窗口已落库读回，产品快照用冻结合同验证，来源时长上限及工作台原题跳转通过。[本机验收](../../../docs/operations/evidence/case-query-binding-eligibility-20261210-01/README.md)。[第四步设计](investigation-design-roadmap-20261203.md#第四步实施与验收安排)
- [x] 模型选中查询后，明确失效的绑定可在原题改选。无可选项或续答无法发出时保留待核及原回执。改选、无可用项、结果未知、模型预算预留均已本机读回。[查询改选与交接验收](../../../docs/operations/evidence/case-query-source-handoff-20261210-01/README.md)
- [x] C2 在原知识查询预算内优先覆盖新增或更换材料成员及未决题，记录未查范围，验证同主题合并、存储原件与工作台回读。[第五步第一段设计](investigation-design-roadmap-20261203.md#第五步第一段在现有知识查询预算内选择范围) · [本机真库、向量检索、业务回读及 4177 验收](../../../docs/operations/evidence/case-knowledge-query-budget-20261210-01/README.md)。
- [x] C2 逐项排除索引过期的知识候选，验证同批有效指引进入对应后续问题，并从工作台按来源返回冻结原文。[第五步第二段设计](investigation-design-roadmap-20261203.md#第五步第二段同批知识候选逐篇核对版本) · [同批两篇指引、真实关系题请求及原文回查](../../../docs/operations/evidence/case-stale-guide-isolation-20261210-01/README.md)。
- [x] C2 PostgreSQL 全文命中按冻结版本、明示用途和实际成员交给 C3。两篇同题命中中一篇进入硅基流动实际请求，另一篇逐行保留原因，二者从 4177 查回原文。旧回执缺字段另经定向回放。[第五步第三段设计](investigation-design-roadmap-20261203.md#第五步第三段让-postgresql-全文命中安全交给-c3) · [本机验收与模型引用结果](../../../docs/operations/evidence/case-fulltext-knowledge-handoff-20261210-01/README.md)
- [x] 4177 已按单次模型请求核对两种协议的知识引用、原答路径及字段签收。历史硅基流动关系题与同正文的 Responses 回放均定位到第 2 句的支持字段。已核实真实零引用、缺少原答、正文无法解析三种状态，并从浏览器打开原答、签收回执与冻结指引。[第五步第四段设计](investigation-design-roadmap-20261203.md#第五步第四段从两种模型原答读回本次知识引用) · [本地验收](../../../docs/operations/evidence/case-knowledge-response-protocol-20261210-01/README.md)
- [x] 从日常案件列表不带案号走查已结案的未完人工任务。已核对任务负责人、结案原理由和可打开的编辑表单，定位到列表缺少直接筛选的交班问题。[走查设计](investigation-design-roadmap-20261203.md#不给案号的未完人工任务交班验收) · [浏览器与保存读回](../../../docs/operations/evidence/closed-case-task-handover-20261211-01/README.md)
- [x] 实施案件列表的「已结案且有未完人工任务」筛选和未完数直达入口。用同一对已结案样本从日常列表无案号验收负责人、结案原理由和编辑表单。[实施与复验](investigation-design-roadmap-20261203.md#不给案号的未完人工任务交班验收) · [两案直接验收](../../../docs/operations/evidence/closed-case-task-entry-20261211-01/README.md)
- [x] 在 4177 当前判断旁显示采用来源的快照时效、具体反馈版次及原文入口。同案更正前后及缺时效的旧快照已在本机 Chrome 实点通过。[设计和通过条件](investigation-design-roadmap-20261203.md#4177-当前判断的快照提示) · [三份快照和核对结果](../../../docs/operations/evidence/assessment-freshness-4177-20261211-01/README.md)
- [x] 用带两项待核的关系题真实原答比较 C3、C4 和 C6。新增的是一条查询行的两个字段，关系判断与范围相同，两项待核均在原题。增强原题判断的收益本案未证实。[逐句实点与正式结果](../../../docs/operations/evidence/case-relation-deep-gain-20261212-01/README.md)
- [x] [正常业务审计修复第 1 步及本地验收](normal-business-audit-repairs-20261202.md)。A/I/C6 拒收错类型的逐项数组，已从隔离 PostgreSQL 读回独立有效内容及相应业务状态。
- [x] [正常业务审计修复第 2 步](normal-business-audit-repairs-20261202.md)。C3 首次未发送的容量拒绝传到父步骤，现役 Case 任务以原容量原因程序收尾，已独立读回。
- [x] [正常业务审计修复第 3 步](normal-business-audit-repairs-20261202.md)。旧 Case 已证实止于输入失败时，首次恢复受理一次普通检查，原账本和后续业务变化已独立读回。
- [x] [正常业务审计修复第 4 步](normal-business-audit-repairs-20261202.md)。已确认后台字段在 A/I/C3/Deep/C6 真实请求和来源目录中排除，厂商同名观察按原件核对通过。
- [x] [正常业务审计修复第 5 步](normal-business-audit-repairs-20261202.md)。Case 四个入口的来源工件链接已按实际归属生成，正确与错误归属均经 HTTP 验收。
- [x] [正常业务审计修复第 6 步](normal-business-audit-repairs-20261202.md)。ATT&CK 映射的生成引用与接收角色一致，合法、空、无效及历史缺值均经数据库、列表和详情读回。
- [x] [正常业务审计修复第 7 步](normal-business-audit-repairs-20261202.md)。证据角色已按路径及类型判定，历史无效引用与新发布角色已在本地数据库和 HTTP 验收。
- [x] [正常业务审计修复第 8 步](normal-business-audit-repairs-20261202.md)。裸 OCSF 的复数战术和子技术已沿真实湖、告警材料及事件聚合验收。
- [x] [正常业务审计修复第 9 步](normal-business-audit-repairs-20261202.md)。标准文件哈希与旧指纹数组的单值、冲突和 IOC 均已在独立 ClickHouse 读回。
- [x] [正常业务审计修复第 11 步](normal-business-audit-repairs-20261202.md)。4177 打包合同和查询代理支持原生多选告警导出，独立数据库和两条真实 HTTP 路径下载一致。
- [x] [正常业务审计修复第 12 步](normal-business-audit-repairs-20261202.md)。单次湖扫描通过真实 ClickHouse 与 PostgreSQL 登记验收，普通新增、版本选择及不完整时无部分登记均已读回。
- [x] [审计后续补充：Case 最终模型请求确认未发出](normal-business-audit-repairs-20261202.md)。C6 失败的暂时性分类已沿四处持久记录传到同一任务，现有一次重试、到期及未知不重派均已本机验收及独审。

告警本批交付见[Git 与 21 发布方案](alert-git-21-release-20261125.md)和[实际回执](../../../docs/operations/evidence/alert-git-21-release-20261125-01/README.md)：已审范围、必要构建、模块部署及工程独审完成，Git 目标和父项目引用由固定同步脚本核对。正式页面业务正文未复验；既有 8181 业务证据沿原范围复用。主调查原任务勾选不变，事件/Case 联验及整个 change 不随此批核销。

本轮告警截图补项沿[查询跳过原因与耗时方案](alert-chain-acceptance-plan-20261124.md#11月25日截图复核查询跳过原因与耗时)单步推进：

- [x] 定位截图固定旧 A：三项确实未执行，原因为没有支持的冻结对象；原 null 返回和冻结输入保持。
- [x] 告警查询表及现有抽屉显示已保存跳过原因、未执行耗时和完整计划参数入口；一个定向用例覆盖两个代表，类型检查及8181同轮三行／一个抽屉读回通过。
- [x] 统筹独立核源字段、代码及同轮页面证据，登记旧接收路径漏选与新批已查询的范围差异，[本步独审](../../../docs/operations/evidence/alert-query-skipped-display-20261125-01/independent-review.json)通过；不核销历史运行或整模块。

当前按用户要求[拆开告警独立工作与后续依赖](alert-chain-acceptance-plan-20261124.md#按现有信息和实际依赖拆分)：第1步固定A Run、第2步列表主体、第3步详情/已有材料已按各自限定范围独审，账号实际登录正例按用户要求暂缓，正式历史/无富化等缺证保持。第4步按[已确认规则](alert-chain-acceptance-plan-20261124.md#用户确认后的规则与执行步骤)的正常管理/人工反馈已完成：指定OCSF组从Kafka交接到8181，三笔单条保存和两笔明确勾选反馈均通过页面、PG/E30及实际保存意图独审；标签替换/清空、负责人无理由修改、误报关闭和待复核重开通过，四条独立反馈与原AI/材料/冻结输入/未选中对照保持。[第4步结束独审](../../../docs/operations/evidence/integration-coordination-audit-20261124-01/alert-management-ocsf-step4-closeout.json)。11月25日原连接复查恢复，28081/28084目标、认证及实际版本独审通过，当前负责人已开始查看8181，先处理截图反馈，不自动展开其他独立项。此前合成夹具方案撤回，授权清理的PG旧30条及专属关联、湖27条已验收，当前指定10条和52上下文保留；只使用该组，不另造告警、不重投已确认ACK。事件/Case/调查关联接入和联合验收继续后置；其余告警独立评论、历史材料目录、UID原文、相关/相似正式非空正例与持续接收按原单步继续登记，资产等待[OCSF关联ID合同](../../../docs/investigation/current-issues.md#待沟通ocsf-资产关联-id)。负责人显示可读性问题未修复，本组负责人使用当前表单，旧表单实际运行正例未覆盖；不开展极端竞争/压力/复杂故障测试。保留原失败和历史证据，只在既有任务记录实际完成，不以第4步通过核销告警全部需求或整个change；下列历史分步安排仍按其原适用时点查阅。

**湖3a–3f及4a–4c限定步骤已完成；[4c当前回执](../../../docs/operations/evidence/lake-alert-delivery-4c-20261119-01/README.md)验证同批湖的持久登记、接收后确认、同文幂等、失败/unknown不越过及HTTP读取。负责人11-20调整优先级：S1–S3创建/意见/人工管理已通过候选验证，S4页面/只读尾项/最终审计已通过；负责人澄清正式产品采用4173功能/设计，须接通全部非暂缓功能的HTTP/真实数据库，再从已有真实告警中新选一批跑一轮。125项P1合同核对与S5/S6候选验收/限定独审已完成，SF05建议展示亦已通过候选页面/真实读取与限定独审；SF06采用Result依据/原范围/未决项已完成限定验收；SF06人工版本/工件来源链已候选验证；SF04 候选已验。告警取数与跳转在隔离 PG/TCP 通过。P3 正式环境预检完成。已选定 1 条新真实告警并保存原文版本。下一步核同版发布包与配置，最终只保留一套通过验收的正式入口、合同和数据库表。SF07和登录移出本期，外部数据接口由业务后端供给，正式版本和新真实告警一起最终验收。** 我方主线为字段映射→增量迁移→完整写入→持久确认→聚合验收→基本查询→已有告警→必要取证及Case。对方直写和HTTP迁移、字段S1–S7及各change收口分别保留，一次推进一个可验步骤。

5a本轮已完成[设备名称/主机名映射单步](lake-evidence-tools-design-20261119.md#5a本轮单步设备名称和主机名分别解释)：核5001字段与现有资产关联路径，修正新湖行投影的名称/主机名假冲突，保留真实列冲突；[回执](../../../docs/operations/evidence/device-name-mapping-5a-20261120-01/README.md)记录25项直接检查及重入后同一5001实存快照的前后投影/保存读回通过。设备UID匹配仍需业务资产库键合同；本轮已获准每类1–2条，并完成11类各1条语义分析/自动映射预演，原字段待审阻断在此范围内已解除；未新增5001工具或改变告警交接合同，未部署。本步结束后再按依赖推进工具。

本轮已完成[中文主机名查询与取证入口单步](lake-evidence-tools-design-20261119.md#5a当前实施单步中文主机名查询与取证入口)：共享校验/比较、HTTP与两代目录接线、40项定向检查、同一已存5001的真实TCP搜索及完整原文读回均通过，41项实际断言见[回执](../../../docs/operations/evidence/unicode-hostname-query-5a-20261120-01/README.md)。不增加5001工具，正式服务未发布；4001业务定位仍按网络审计/访问控制，后续实现以共用解析模块和类别模板为当前方向。

本轮已按负责人要求完成[逐类行为、分析角度及映射缺口设计](lake-evidence-tools-design-20261119.md#按行为含义设计工具2026-11-20本轮讨论落实)，用同11条原件及当前纯投影复核通过。频次/时间是适用问题之一；配置、文件流转、检测证据、扫描和资产快照各按语义处理。负责人随后明确采用[共用解析模块与类别模板](lake-evidence-tools-design-20261119.md#当前实施方向共用解析模块与类别模板)：一套执行器按class_uid等配置完成映射→结构化事实→条件描述，多类能力复用同一实现。该方向保留，字段交接优先后再补配置Schema及共用解析/渲染、统一接线和适用派生算子；不按类别复制代码，不把设计当已实现能力。

### 当前工作清单

| 工作项 / 原归属 | 当前状态 | 下一动作及依赖 | 责任与完成判据 |
| --- | --- | --- | --- |
| 对外消息交接 / IA01 | 交接材料已备；尚未对外发送或确认正式切换 | 按[交接](../../../docs/integration/spirithub-18024-handoff-20261118.md)提出直写要求，提供地址、Topic及配置；沿已确认的全局 `metadata.uid`/无更新合同，确认发送环境和切换范围。当前转发可供我方继续开发 | 我方交消息合同，对方确认生产端实现；验证实际送达与重叠去重 |
| 湖3a：字段与映射定稿 / 3.7、3.21 | **已完成限定步骤**；非湖功能验收 | [机器字典](lake-ingress-contract-v1.json)覆盖48旧列+14新增列（较原候选补device_ip），[3a SQL参考](lake-ingress-add-columns-v1.sql)已由3b注册005实现，正式表未执行；入湖400天及重试刷新已由负责人确认 | [6组合成规则及读回](../../../docs/operations/evidence/lake-contract-3a-20261119-01/README.md)通过，实际类型/DDL及保存已在3b隔离库验证 |
| 湖3b–3f：迁移、完整写入、确认、验收和查询 / 3.7、3.21，查询涉及3.10 | **3b–3f限定步骤已完成**；正式持续接入尚未发布 | [3b回执](../../../docs/operations/evidence/lake-schema-3b-20261119-01/README.md)及[3c回执](../../../docs/operations/evidence/lake-ingress-3c-20261119-01/README.md)已保存；3c的81项程序检查、原生库8组+1项边界通过；[3d回执](../../../docs/operations/evidence/lake-consumer-3d-20261119-01/README.md)新增真实Kafka/ClickHouse三组及91项定向检查通过；[3e回执](../../../docs/operations/evidence/lake-replay-3e-20261119-01/README.md)完成真实指定Topic固定范围聚合验收，真实报告留21、30项定向检查通过；[3f回执](../../../docs/operations/evidence/lake-query-3f-20261119-01/README.md)新增29项定向检查、原生库/TCP HTTP合成及3e同批真实数据检索→完整原文读回；候选82操作保留正式80合同。按[3a–3f计划](clickhouse-lake-design-20261119.md#7-实施顺序与每步完成出口)每次一小步。保留旧数据、完整JSON及未知类别；写入成功再确认；直接读取现有Kafka固定范围 | 我方；聚合数量/身份/湖内内容摘要核对通过，失败不越位，来源及主机/IP可查回完整记录，才称全量落湖可检索 |
| 已有告警分类及A/I适配 / 3.7、3.21，IA03 | **4a–4c限定步骤通过**；初诊执行未验 | [4b回执](../../../docs/operations/evidence/lake-alert-receive-4b-20261119-03/README.md)保留首次接收、长正文和初诊accepted证据；[4c回执](../../../docs/operations/evidence/lake-alert-delivery-4c-20261119-01/README.md)新增76项定向检查、131新装/重复升级及同批湖真实CLI→PG→HTTP；先登记再接收，持久证明后确认，重试不新增，失败/unknown阻断后项 | 我方；按依赖推进必要工具及一条Case，初诊只登记；每轮上限外仍为待处理，未开启正式持续派发或执行模型 |
| 必要取证工具及Case / 3.7、3.10、3.30，IA04 | **5a中文查询/工具入口及实际原文读回已通过**；共用解析设计保留，实施顺延 | [接线及验证方案](lake-evidence-tools-design-20261119.md)已形成；同批湖盘点通过后，按最新要求完成[ES目标类JSON全量导出/本机下载核验](../../../docs/operations/evidence/es-target-json-export-5a-20261119-01/README.md)。随后[本机JSON结构审计](../../../docs/operations/evidence/json-structure-design-5a-20261119-01/README.md)完成全量扫描、原件不变及报告读回；partial/缺失/数组、字段映射及固定查询方案已补。11-20按负责人提供分布[11类各下载一条完整JSON及生成真实值审阅页](../../../docs/operations/evidence/class-samples-tool-design-5a-20261120-01/README.md)，补齐原范围遗漏的四类；随后完成[实际值/字段需求/现有适配与C4行投影对照](../../../docs/operations/evidence/sample-field-mapping-5a-20261120-01/README.md)，私有报告读回、原件未变及6项合成检查通过。负责人确认5001在原库按UID也未找到后，已按授权完成[历史批次同库重入及5001完整读回](../../../docs/operations/evidence/history-lake-reload-20261120-01/README.md)，旧查空保留。设备资料交资产库，不再首增5001；本轮获准读取每类1–2条后，已完成[11类各1条语义分析与自动映射预演](../../../docs/operations/evidence/sample-semantics-5a-20261120-01/README.md)。Unicode主机名查询与工具入口已按本步回执验收，下一步以共用配置解析/描述模块承载网络审计、认证、合规等类别能力，避免逐类复制实现；发现类需数组对象/查询/投影完整接线。规则未进正式链 | 我方；5b核真实查询及完整原文，5c核C4保存/HTTP读取，再按依赖进入Case；查询和模型质量分开，现有正文失败不追认 |
| Spirit Hub new web 四页与 HTTP 联调 / 3.12，IA06–07 | 21 已验正式告警落库和 A/I。8181 已验材料、来源、合成告警资产匹配、两名测试人员的分配改派及正式勾选 CSV。正式 26 条已通过三档翻页和跨页勾选导出，ATT&CK 已通过新告警真实 HTTP 及页面联验。[正式分页](es-ocsf-test-chain-20261124.md#8181-正式分页与跨页导出) · [映射接入](design.md#接入分诊-attck-映射) | 历史目录及历史来源待接口。Q04 当前为两名测试人员的联验范围，单独评论待接线。[逐页验收计划](design.md#逐页联调与完整验收计划) | 我方负责四页、必要接线及同源读回，平台 API 提供登录、人员及资产。以页面、HTTP 和对应库的一条完整链及独立审计收口 |
| 严重程度、优先级、任务时间与文件日志 / S1–S7，3.10、3.12、3.23、3.30 | S1–S3创建/意见/人工管理已通过候选真实PG/HTTP；S4页面、直接验收及限定独审通过；P1全功能合同已核，S5/S6候选已验，SF及外部接线缺口按原步骤接通后再跑新批 | S1–S6已验；按[全功能接通方案](http-real-data-connection-20261120.md)已完成P1/S5/S6，SF06人工版本/工件来源链已候选验证；SF04 已候选验证，告警取数与跳转已通过[取数与跳转回执](../../../docs/operations/evidence/product-http-navigation-20261120-01/README.md)。后续每次推进一个可验证步骤。当前值/本轮意见/人工覆盖各自保留 | 我方及对应页面；每步真实保存和HTTP/页面读取，复用当前调度及部分交付能力；最终复用证据完成该功能链 |
| 字段方案未覆盖的SF04–SF07 / 3.10、3.12、3.30，IA08–09 | SF05已通过[候选展示及限定独审](../../../docs/operations/evidence/recommendation-display-sf05-20261120-01/README.md)；SF06采用Result依据/原范围/未决项也已限定验收，其余不随S1–S7核销 | SF06人工版本/工件来源链已候选验证；SF04在候选已完成保存/读回。告警取数及实际跳转参数、响应已验证，SF07 移出本期 | 我方与页面分别负责产出/投影；新增业务判定能保存读回，已有内容不靠额外模型生成或演示值补齐 |
| 流式/D5写侧及内部可信HTTP的既有交付收口 / 各自原任务 | 有分步验收及限定结构审计；整体未核销。正式核心/HTTP为11-17 r1、4177为D6/r9；最新D5写侧未完成同版交付 | 按[流式收口](../schedule-streaming-investigation-updates/closeout-scope-20261118.md)核原2.2–2.5/2.7/3.1覆盖，再处理3.2/4.1；[可信HTTP](../trust-internal-investigation-http/tasks.md)保留独审/交付余项。当前上游已无旧认证，不因旧任务未勾选倒称线上仍需auth/me | 我方；分别完成必要证据、完整审计、获准发布/实际读回及Git/父项目同步。独立change不必等待新增湖功能全部完成，具体依赖按原范围处理 |
| 主调查剩余整体验收与收口 / 3.7、3.10、3.12、3.14、3.16、3.21、3.23、3.30、4.1–4.2 | 原任务未完成，已有局部交付可复用 | 真实知识的适用使用、H对后轮影响、自动消费和产品操作按原未验范围保留；只补本功能直接缺口，引用/正文质量后置不重复采样 | 我方；有真实完成证据才核销相应任务，主change结束审计和归档单独判定，不用文档整理或子change通过代替 |

当前接通入口：[全功能HTTP/真实数据接通](http-real-data-connection-20261120.md)，复用3.12/3.23/3.30/S7。P1已将125项F按现行接口、Schema、端口及存储映射，并复用真实读取证据；10项整行暂缓、其余普通功能保留。S5任务入队/当前步骤已完成候选保存、HTTP/页面验收及限定独审；S6文件日志也已通过实际保存/读回及限定独审；SF05建议正文、目标、审批要求及来源绑定已完成65项直接检查、真实HTTP/PG/浏览器验收和限定独审；SF06人工版本/工件来源链已候选验证；SF04 已候选验证，告警取数与跳转已通过候选验收。P3 正式环境及配置已通过只读预检。已通过[新批选样](../../../docs/operations/evidence/product-real-alert-input-20261121-01/README.md)。下一步核同版发布包和运行配置。[正式验收预检](../../../docs/operations/evidence/product-acceptance-preflight-20261121-01/README.md)。P1/S5/S6/SF05不核销3.12或S7。新真实批次在直接缺口通过后执行，不把有限service页面或S4 runner当完整产品验收。

前批按[SF06单步方案](http-real-data-connection-20261120.md#p2本轮单步sf06采用来源的依据范围和未决项)已完成采用Result依据、原范围及未决项的71项直接检查、真实HTTP/PG/浏览器验收和[限定独审](../../../docs/operations/evidence/assessment-basis-sf06-20261120-01/independent-review.md)。非Result来源完整正文、SF04/SF07与最后新真实批不随本步核销。

随后[人工版本/工件来源链](../../../docs/operations/evidence/assessment-source-http-sf06-20261120-01/README.md)完成候选验收及限定独审：current/page-data/history增补task_id/run_id，H冻结版本及两级工件沿原GET完整读取。91项直接检查、实际PG/HTTP和317项三端浏览器检查通过；3次H写已确认、1个pending Run仅作存储关联，0调查执行/模型。临时服务已停，旧环境/原件保持。preview HTTP和人工采用工作流未验（来源为手工PG夹具）；不核销SF04/SF07、整个SF06、完整产品及最后新真实告警轮次，后续 SF04 验收如下。

[SF04业务判定](subject-business-verdict-20261120.md)通过[本机限定验收](../../../docs/operations/evidence/subject-business-verdict-sf04-20261120-01/README.md)。事件和 Case Result 保存四态 `business_verdict`，旧记录为空，当前 Case 读取已采用 Result。134 新装、升级和历史重放通过。实际 HTTP 核对两轮事件、两份新 Case Result、旧版采用及跨主体错误。页面定向测试通过。正式版本与新真实告警一轮合并验收。

[后续流程与接口设计](remaining-flow-interface-design-20261121.md)细化本节剩余任务的环境、现有及拟议接口、数据来源和验收。沿已有 5b、5c 和后续关联任务实施。

### 已完成、可以直接复用

| 事项 | 可复用结论和边界 |
| --- | --- |
| 独立审计、现场版本与消息/接口合同核对 | IA01–IA11已登记，已区分线上、本地未发布和目标设计；HTTP以当前80操作合同为准，SpiritHub完整差异已校准为19/19；旧阶段一待发布描述已注明历史适用时点 |
| Kafka只读类型盘点 | 程序已完成合成检查及21固定范围扫描、私有保存、原环境读回；报告留21。程序完成不等于已判定所有类别用途，也不等于已落湖 |
| ClickHouse表结构与实施规划 | 已核23.8/48列，统一表+公共查询列+完整JSON方案及3a–3f的依赖/验收已写清；3a已定稿14列及48旧列映射，入湖400天/重试刷新已在3b真实测试库确认；新装/升级62列一致，3c完整保存及3d消费/确认已在隔离合成链验证，3e真实固定范围已入隔离库并聚合核对通过，3f完成来源/时间浏览、角色过滤及完整原文关联；正式DDL/持续消费未发布 |
| 既有调查、HTTP与4177分步交付 | 沿原限定证据复用，阶段一已并入后续发布，4177当前D6/r9；已发布查阅页不能替代最新D5写侧、产品页或整个change收口 |

### 4a–4c限定步骤完成

4c范围与判据见[实施安排](lake-alert-selection-20261119.md#4c实施安排2026-11-19)，[直接回执](../../../docs/operations/evidence/lake-alert-delivery-4c-20261119-01/README.md)已通过：有界湖扫描→持久登记→4b接收→数据库证明后确认；同文幂等，失败/unknown阻断后项，原尝试保留。131新装/重复升级、真实worker进程接续及同批湖的独立PG/HTTP均已验证。合成HTTP脚本误用4b大正文断言的失败保留，修正后仅只读复验；不重派接收。未启动初诊模型或正式消费者。

[3f回执](../../../docs/operations/evidence/lake-query-3f-20261119-01/README.md)已完成3e同批数据的只读基础检索与完整原文关联。限定tenant/source/mapping和窗口；selector可省略以检索没有可用对象字段的材料，指定时区分设备/源/目的host/IP。先去重后分页，可靠发生时间与入湖时间区分，完整材料引用精确到事件版本。新增两项候选HTTP读取入口及内部C4 v2接线，旧80操作合同不变。

29项定向检查、原生库/TCP HTTP合成验证及同批真实数据读回通过。01包缺静态资源、02真实对象入口检查未通过均保留；03补来源/时间浏览后复验通过，实际角色/类别覆盖仅在21私有报告内按present/not_present/verified如实记录。没有重放Kafka或执行模型，正式48列表和服务保持。

[4a设计与结果](lake-alert-selection-20261119.md)已形成显式profile、纯判定及只读报告程序。负责人随后确认metadata.uid全局唯一、告警没有更新；当前v2已按该合同实现，64项定向检查、3e同批原生库判定/私有保存读回通过。首批v1和中间02证据保留，最终03修正partial身份冲突分组；实际分布和判定留21，不推断已全面验证全局唯一性。

[4b完整接收与存取](lake-alert-selection-20261119.md#4b实施安排2026-11-19)已通过：真实湖候选→现有RawAlert/Fusion→独立PG完整材料/冻结湖引用/首次A/I任务→实际HTTP读取；同文重试不新增或覆盖人工字段，同ID异文待核。正文及首次结果快照改用显式预算，超过1MiB、精确数字和旧v1兼容已验；迁移130为内部增量，公开告警合同保持。01/02及03中间失败均保留，实际原件和统计留21。4c随后完成本页所述持久交付；下一步按依赖推进其他类别、必要工具及一条Case。正式消费、初诊模型执行、产品联验、字段S1–S7、主change审计/统一交付仍未核销。

### 需要沟通的具体事项

2026-11-24 [ES 真实 OCSF 告警调查链验收](es-ocsf-test-chain-20261124.md)已产出完整测试数据集并通过一对多归并预演。上下文直写独立测试湖及现有三类 C4 tool 实查均通过，下一步以同样本 Kafka 消费与 A/I/Case 调查读回对照。

5a原只读盘点见[回执](../../../docs/operations/evidence/lake-tools-design-5a-20261119-01/README.md)，最小清单保持在本机受控`.local/reviews/`。负责人随后要求先下载ES目标类数据并处理JSON，现已完成全量导出/下载及本机核验，文件在`.local/exports/es-target-json-20261119-01/`。现已完成JSON全量结构扫描及私有/待审报告保存读回，报告位于`.local/reviews/json-structure-design-5a-20261119-01/`；6项合成检查通过。11-20负责人直接提供11类分布并要求实际样本，现已每类下载一条至`.local/exports/class-samples-20261120-01/`，含完整JSON和真实值审阅页；原报告保持原范围。负责人随后明确设备由资产库负责，按实际字段和值核映射后再选工具；现已完成逐样本纯入湖/C4投影对照和本机实际值矩阵，见[本步回执](../../../docs/operations/evidence/sample-field-mapping-5a-20261120-01/README.md)。上游partial与我方解析状态分开，2004无partial不记缺陷；源码差距已登记。此前真实值未进入Codex；负责人最新明确允许每类读取1–2条，本轮已完成11类各1条的实际语义核对及23组规则预演，详见本轮回执。新规则和新工具尚未进入正式业务链。

| 事项 | 当前建议 / 需要的答复 | 责任和影响 |
| --- | --- | --- |
| 保留期（已确认） | 本次新接入每次入湖400天，重试刷新；旧映射保留原口径，不新增首次入湖列 | 3b同步表TTL与清理条件，后续真实回放验收；不重复请求该选择 |
| 来源身份及直写切换 | 身份已确认：metadata.uid全局唯一、告警没有更新，v2已落实；直写/转发重叠须保持该ID和正文。发送环境、CA及切换范围仍需对接，OCSF角色/is_alert实际映射按覆盖核实 | 不重复索要身份确认；我方落实消息合同，双方继续直写切换；现有转发可用于开发验证 |
| 真实统计的后续使用 | 实际类别和字段覆盖报告已留21；如需Codex据统计判断新工具优先级，只需经用户脱敏确认的类别/告警标记及覆盖结构统计，无需原始正文、账号、主机或IP | 依根AGENTS数据边界；只影响相应类别判断，不阻止公共Schema/代码准备，不把聚合视为自动可外传 |
| 产品对接 | 对方按当前Swagger确认迁移范围和联调时间，指出来源字段/身份/附件等归属问题；我方提供当前请求/响应/状态码合同 | 双方；合同准备可先，业务写入/查询就绪后验证具体流程，不把本地设计当线上返回 |

### 明确后置与执行规则

人工定向分析、手动全案综合、知识后台异步维护沿[原后置范围](../schedule-streaming-investigation-updates/deferred-scope.md)保留未实施；AI对话、外部真实响应等沿各自原范围。引用及模型正文质量保持NOT_PASSED，不反复采样作为本轮前置。性能/容灾专项、全OCSF类别工具和ClickHouse版本升级不混入此次接入。

每轮只实施一个有直接验收出口的步骤；每个change在本范围实施、验证、交接及未参与实现者结束审计完成后，按当批获准范围统一发布和读回，再同步Git/父项目引用。普通内部接线不另设权限审批，冻结告警交接合同如需变化按既有规则具体确认。本清单不授权部署、推送或启动消费者，也不重置历史失败与未完成项。

## 尚未完成

调查流程独立审计的四项 P1 由[持续更新变更的分步任务](../schedule-streaming-investigation-updates/tasks.md#独立审计-p1-分步任务)统一承接。四项已完成本机分步和[贯通验证](../../../docs/operations/evidence/case-audit-p1-linked-20261212-01/README.md)，使用隔离 PostgreSQL 及受控模型替身，未部署。五项 P2 见[问题清单](../../../docs/investigation/current-issues.md#独立审计-p2-登记)。

[字段与运行记录设计](subject-field-audit-20261118.md)承接负责人 2026-11-18 确认：严重程度自动只升不降、人工升降、时间线、优先级五档映射及人工覆盖、任务时间和文件异常日志。归 3.10、3.12、3.23、3.30，11-20恢复实施，S1–S6候选已验；告警取数和跳转参数已通过[真实数据接通方案](http-real-data-connection-20261120.md)中的候选验收。SF06 人工版本及工件来源链已候选验证，S7 保持。业务必需字段缺失仍是功能缺口，待复核不豁免。以下 S1–S7 是原任务内部的顺序子步骤，不另开 change，不核销原任务或其他 SF 缺口。

### 字段与运行记录分步实施

完整依赖、输入→处理→保存→读取判据和证据见[定稿 §8](subject-field-audit-20261118.md#8-分步实施与直接验收)。本轮已完成S6实际文件日志候选验收及限定独审，SF06人工版本/工件来源链已候选验证；SF04 与告警取数及跳转已候选验证。后续实施前重新 strict 校验，每次只推进一步并由测试模块跟进其直接验证，汇报通过项/问题/未验范围。主 change 的原 31/41 历史统计不因新增子步骤或文档定稿变为完成。

- [x] S1（3.12）配置/增量存储及 I/Case 创建严重程度、优先级；保存后列表/详情/过滤同源读回，旧记录不伪造回填。[132/原生保存/实际HTTP回执](../../../docs/operations/evidence/subject-risk-s1-20261120-01/README.md)通过；候选未发布，后轮意见续由S2完成，人工管理续由S3完成。
- [x] S2（3.10/3.30）I/C6 独立等级意见及自动只升不降，复用部分交付恢复；上调/降级建议、缺单元继续、重放/人工修订/过期及冻结范围保护经真实隔离PG/TCP验证，[回执与独立复核](../../../docs/operations/evidence/subject-risk-s2-20261120-01/README.md)。新direct I自身风险输出不使输入立即过期，真实材料变化仍过期；旧失败保留。仅受控响应，真实模型及完整C1–C6留S7，人工API续由S3完成，候选未发布。
- [x] S3（3.12）人工等级/优先级修改、撤销优先级覆盖、版本与幂等已通过[真实隔离PG/TCP及限定独立复核](../../../docs/operations/evidence/subject-risk-s3-20261120-01/README.md)：人工降低后新轮仍能升、运行期间人工保护、同键回执、单次版本及整批冲突回滚通过；Case null拒绝，Incident null带理由恢复当前规则。候选82操作及告警合同保持，0真实模型；两次脚手架失败保留，静态67→69，正式未发布。
- [x] S4（3.12）时间线、当前值/本轮意见及4173/4177交互已通过[S4直接验收及限定独审](../../../docs/operations/evidence/subject-risk-s4-20261120-01/README.md)：28项浏览器尾项、162项最终PG/HTTP审计及14GET通过；旧记录保持，实际快照静态69→71。原审批超时和程序/夹具失败保留，恢复后按独立证据收口；0新Run/模型、正式未发布。
- [x] S5（3.12）任务/尝试入队及起止、真实当前步骤和服务端耗时已通过[候选直接验收及限定独审](../../../docs/operations/evidence/analysis-task-times-s5-20261120-01/README.md)：真实隔离PG/Redis/TCP、4173/4177四阶段64项浏览器检查、重试/unknown/旧null/准备跳过及I容量来源补验通过；静态71→75覆盖5个保存Run，旧记录/原静态载荷保持。仅受控执行器，0模型/新真实告警；133及当前源未正式发布。
- [x] S6（3.12）实际文件异常日志、轮转和必要服务接线已通过[候选直接验收及限定独审](../../../docs/operations/evidence/analysis-file-logs-s6-20261120-01/README.md)：一次实际Redis拒连、1任务/1尝试输入失败的PG→文件关联、持久挂载/退出后保留、轮转及写失败stderr通过；72项根侧离线与18项独立文件/旧控制台检查通过。按最新澄清不新增脱敏专项，业务原件保持。0Run/模型，无新4177 Run，正式未发布；不核销S7或主change。
- [ ] S7（3.10/3.12/3.23/3.30）复用前步证据补一条本功能完整链及必要真实 I/C6 代表；测试模块复核、交接和遗留范围明确，不将局部验收当主 change 完成或发布授权。

### 其他既有未完范围

Spirit Hub new web 按[逐页联调与完整验收计划](design.md#逐页联调与完整验收计划)推进 3.12。后续业务正例由后端从入库经 Fusion 告警和视图到事件生成，前端通过 HTTP 核验。人员目录和用户管理是前端可准备测试数据的范围。以下为该任务的验收步骤。

- [x] 应用 136 及 Fusion 所需列权限，完成一条新批次真实写入，核正式 PostgreSQL、HTTP 列表、同 ID 详情和当前材料。[正式读回](design.md#正式告警入站与平台转发收口)
- [x] 以告警验收四页共用的 C173 转发。同版转发已进本机 Spirit Hub 源码及 21，21 项单测通过，已核固定上游、租户对应、匿名 401 和替身零上游身份预检。8181 正常登录后，正式列表、同 ID 详情及当前材料均返回 200，页面数据与 HTTP 一致。[正式回执](../../../docs/operations/evidence/c173-formal-alert-readback-20261123-01/README.md#spirit-hub-共享转发)
- [x] [后端完整入站批次的 8181 告警首段](es-ocsf-test-chain-20261124.md#spirithub-8181-实际页面读回)已用真实登录和页面通过。与正式 18024 的列表、详情、材料、当前分诊、来源及资产一致，资产命中及 AI ATT&CK 非空另待代表数据。
- [x] 使用后端新批次逐项只读复测 Spirit Hub new web 的已知问题。实际页面、HTTP 和空态已见[复测结果](es-ocsf-test-chain-20261124.md#spirithub-8181-已知问题复测)。业务写请求为零，复现的问题及待正例的范围保留。
- [x] 按 [4173 告警翻页与材料合同](design.md#告警列表翻页与材料合同核对)接通 8／15／25 条和上一页／下一页。正式单页容量、边界、当前材料和来源已通过 8181 验收。受控响应的多页游标、选择和重试通过，历史版本目录及历史来源已登记缺口。
- [x] 用后端 26 条正式告警按同批时窗复验 8／15／25 三档第二页和返回，实际跨页勾选两条，CSV 恰好两条。[8181 读回](es-ocsf-test-chain-20261124.md#8181-正式分页与跨页导出)
- [x] 按[勾选告警 CSV 导出](design.md#勾选告警-csv-导出)提供 E54 本地候选。定向测试和独立 PostgreSQL 的实际 HTTP 核对通过，含重复 `ids`、租户交集、CSV 同源及缺省兼容。
- [x] 8181 勾选导出已接入同一 E54，跨页选中范围和无勾选筛选导出通过定向测试。
- [x] 用实际 E54 候选验证勾选后的 CSV 仅含所选告警，以同一筛选的无勾选导出对照。8181 独立浏览器下载内容核对通过。
- [x] 按 E54 分阶段发布授权切换 21 调查 HTTP。正式就绪、同租户勾选与缺省 CSV、在运依赖和前版回退点通过。Q04 所需的正式管理接口和业务操作者前置已只读核实。
- [x] 8181 使用正式会话勾选合成告警并下载，正式 E54 返回 200，实际 CSV 只包含所选告警。
- [x] 按[管理告警弹窗对齐](design.md#管理告警弹窗对齐)接通告警页入口、右侧预览管理入口及概况表单。14 项前端测试、类型检查及实际登录后的预览入口和三字段核对通过。
- [x] 按[告警列表预览底部与详情概况对齐](design.md#告警列表预览底部与详情概况对齐)核 4173 与 8181 的告警侧栏关联区、按钮顺序、管理取消及打开同 ID。独立浏览器、15 项前端定向测试及类型检查通过。
- [x] 核 8181 告警侧栏的贴右布局、概览区块顺序、HTTP 详情摘要、对象与资产标签及相邻告警切换。独立浏览器已与 4173 比对，真实对象／资产接口返回 200，测试对象及标签读回通过。相邻告警切换由定向测试覆盖。
- [x] 核 8181 告警侧栏的「发生了什么」。真实告警描述及同一告警的活动回退已读回，相邻记录切换和单一区块核对通过。
- [x] 核 8181 告警概况的同轮解释及引用、MITRE ATT&CK、关联 Case、相关告警有值及空态，保留研判与人工反馈入口。23 项定向测试及 TypeScript 通过，实际 HTTP 两类原件返回 200，所引用的字段值已比对。
- [x] 按[告警详情引用表格与材料空态](design.md#告警详情引用表格与材料空态)核真实原件解析、字段值及原件回查。真实两类原件响应和定向测试通过。
- [x] 逐项核告警的原始文本、标准化和富化材料，以及响应建议与审批执行回执的内容或空态。真实材料和响应已读回，关联目录 404 时本告警分诊可见。
- [x] 将告警原始数据页收敛为 OCSF 原文和有实际内容时的富化入口。已用 8181 实际材料核 OCSF 正文、空态、富化正文和旧链接。
- [ ] 使用后端无富化内容的代表材料，复核原始数据页隐藏富化入口的浏览器表现。
- [ ] 与「推进调查前后端对接」核按事件 UID 提供 OCSF 原文的 HTTP 合同，接口可用后用同一告警及材料版本验收 OCSF 原文。
- [ ] 相似历史请求、嵌套响应、游标及平台合同候选已接通，独立定向检查通过；8181 默认/显式窗口的实际空态及无效游标已有回执。正式非空、真实续页和双边原件仍缺证，现场声明未统一交付，保持未勾选。[独立结论](alert-chain-acceptance-plan-20261124.md#本轮独立验收结论f03-05)
- [ ] 按已确认的 `/analysis-runs` 合同补齐 Spirit Hub 的 GET 转发及页面接线，按实际告警相关关系复验响应页的关联事件／案件读取。本批新样本建议已呈现，同一 Run 的 21 目录、步骤、工件返回 200，8181 目录及 Run 上下文仍返回 404。
- [x] 按[8181 平台会话代理恢复](design.md#8181-平台会话代理恢复2026-11-24)恢复专用 28081 转发，并核平台就绪、正常登录、刷新会话及告警读回。浏览器登录和刷新后列表均返回 200。
- [x] 用正式 Q04 选项验证分配和改派，核实际管理 PATCH、列表、概况和评论活动读回。8181 的正常登录、右侧预览保存及刷新通过。
- [x] 核管理告警「保持不变」的当前负责人显示名与 Q04 同 ID 候选一致。8181 真实 HTTP、搜索及未分配状态已核，21 项定向测试和 TypeScript 通过。
- [x] 原批正式分配、改派、状态修改与人工判定四次保存及8181同ID读回通过。[原批复测](es-ocsf-test-chain-20261124.md#8181-正式告警管理与人工判定)。11月25日指定OCSF组按简化规则补齐三笔单条及两笔批量反馈，关闭/重开、逐条反馈、原AI/冻结输入及对照经PG/E30/UI独审通过，当前交负责人人工查看；负责人名称可读性和旧表单实际页面正例边界保留。[本步结束独审](../../../docs/operations/evidence/integration-coordination-audit-20261124-01/alert-management-ocsf-step4-closeout.json)
- [ ] 接通并复验独立评论。已有评论随分配写入活动的证据，单独评论待服务端接线。
- [x] 按[告警资产与负责人供给核对](design.md#告警资产与负责人供给核对)完成正式 HTTP 及 8181 核对。资产和对象均返回 200 空结果，未分配状态一致，人员目录 404，旧人员绑定在正式租户无对应。
- [x] 正式库新增一条已授权合成告警，核当前主机对象后写入一条同租户测试资产和两个标签。`records/assets` 的对象、名称、资产 ID 和标签已由 8181 列表、预览及同 ID 概况核对。
- [x] 本轮后端新资产正例按真实 4001 根端点索引命中同租户库存，正式资产记录与 8181 两标签及 `+1` 显示通过。[正式资产标签复测](es-ocsf-test-chain-20261124.md#8181-正式资产标签复测)
- [x] 按[交付告警列表的 ATT&CK 类别与判定](design.md#交付告警列表的-attck-类别与判定)核一条正式告警属性及分诊写入来源。8181 本机候选显示唯一当前判定和 ATT&CK 类别，真实 HTTP 读回及 14 项受控验证通过。
- [x] 按[分诊 ATT&CK 映射接入](design.md#接入分诊-attck-映射)在 8181 的告警列表和概况使用 `triage.attck_mappings`。13 项定向测试、类型检查和浏览器受控 HTTP 验证通过，覆盖同一告警的战术、技术、来源和检测标签兜底。
- [x] 21 发布后按[分诊 ATT&CK 映射接入](design.md#接入分诊-attck-映射)联验本轮两条新告警。复用服务端保存证据。8181 正常登录后，两条列表与同 ID 详情均返回 200，分别通过 AI 映射和无标签空态的页面核对。
- [ ] 接通真实来源的 ATT&CK 规范化与湖告警接收投影。调查对接会话先与负责人确认变更范围和兼容方式，再按源、保存和同 ID HTTP 用正例核对。
- [x] 按本批两名 Spirit Hub 测试人员接通 Q04 同租户业务投影。真实隔离库和 HTTP 通过，21 已核启用来源、不可登录投影、两名目录、按 ID 读取、分页、越界空态、业务操作者和 E54 回退点。见[发布及联调回执](design.md#告警资产与负责人供给核对)。
- [x] 按已获准范围登记两名无角色 Spirit Hub 测试人员。创建返回 201，两名均经原生启用人员目录读回。
- [x] 两名测试人员的正式 Q04 真实选项及同租户业务身份已核，同一条合成告警的分配、改派和 8181 页面读回通过。
- [ ] 告警页按已确认功能逐项验收。已完成正式列表、同 ID 详情、当前材料、来源、三档分页、跨页导出、正式资产命中和两标签显示。资产主表、标识、台账和旧 SOC 标签关系已核。相关告警待共享对象正例，汇总历史材料等接口缺口。
- [ ] 事件页挂载后验列表和归并、成员与关联、诊断受理和实际结果。按[11-25事件规划](incident-integration-acceptance-plan-20261125.md)逐项对应15项功能、测试方法、HTTP及通过条件；4173→8181列表/预览页面修改、5项定向用例、类型检查和实际空态交互已通过，统筹源码/证据独审通过（[回执](incident-list-preview-handoff-20261125.md)）；详情五页签（页面2）曾完成10项定向检查/类型检查/隔离Chrome和源码证据独审（[回执](incident-detail-ui-handoff-20261125.md)），人工反馈后复核确认内容及交互仍未对齐，本项重开并逐页修正；列表/摘要活跃数、未知状态及成员检测源候选已接入，读取3项、页面3项、21现存事件只读聚合与受控浏览器通过，[限定独审](../../../docs/operations/evidence/incident-member-aggregates-20261125-01/independent-review.json)通过候选范围；11-26已合并E29直读限定发布21，统筹正式HTTP与8181列表/摘要同事件字段核验通过。此前全部数0未复现，历史原因不追认；本次指定事件数值与保存关系一致。队列压缩E57静态代理候选已补，6项定向检查及[独审](../../../docs/operations/evidence/incident-grouping-proxy-20261125-01/independent-review.json)通过，正式上游GET为200；负责人再次反馈后，E57已在当前Q09版本上限定发布21，原合同/路由保持，统筹SSH实际加载/配置及8181卡片压缩率、告警/事件数均独验通过（[回执](../../../docs/operations/evidence/incident-grouping-live-20261125-01/README.md)）；按负责人明确入口完成事件列表资产/标签及事件摘要候选，预览图标右置、紧凑资产列和两列事实/限量预览等经3项定向用例及受控Chrome、[限定独审](../../../docs/operations/evidence/incident-preview-assets-20261125-01/independent-review.json)通过；实际8181业务连读未验，独立分类及全量调查统计缺供。关系图按4173恢复圆形图标、三栏/曲线/类型分组及来源联动，1项定向用例、类型检查、受控Chrome及[限定独审](../../../docs/operations/evidence/incident-graph-design-20261125-01/independent-review.json)通过，8181实际模块已核；随后I容量计量误拦及中文提示候选经29项核心/1项页面直接检查、冻结请求离线复算和[限定独审](../../../docs/operations/evidence/incident-diagnosis-capacity-20261125-01/independent-review.json)通过，核心随后按负责人明确授权限定发布21并经独立运行读回，旧失败保持；本轮唯一新诊断已completed/完整交付并采用，真实容量检查、旧失败保持、PG/HTTP独立读回和4177通过（[回执](../../../docs/operations/evidence/incident-diagnosis-live-20261125-01/README.md)）；两项正文来源别名问题及正文质量未检不报通过，E23同Run复用已限定发布，8181诊断正文/最近尝试/整页刷新与PG一致；运行详情Q09事件身份适配已限定发布并经实际加载/配置独核，8181新完成及旧失败Run概览的身份、状态和正文/空态均通过独立验收；原失败保持，没有追加模型调用。其余部分字段/条件/导出列仍缺接线，真实管理保存及事件整体验收未完成。此前新批告警关联的事件详情、成员及已发布诊断已读回；独立菜单的 `/incidents/query` 返回422，现行 `/incidents` 已有筛选/游标/统计合同，列表适配、归并/任务转发、筛选全集导出、等级撤销理由及诊断覆盖展示等仍待本阶段接线与复验。Case写入/页面联合验收保持后置。
  - [x] 按[11-26步骤5方案](incident-integration-acceptance-plan-20261125.md#步骤-5-的-e29-保存诊断投影草案)实现 E29 保存诊断及独立最近尝试。在步骤4已审候选上完成三项直接用例和事件合同检查，给平台/前端交接 OpenAPI，按实际21底稿冻结两步合并的限定发布候选。[候选回执](../../../docs/operations/evidence/incident-saved-diagnosis-read-20261126-01/http-candidate.json)
  - [x] 完成11-26页面反馈五步及无测试补偿审核：图谱默认适配、右侧去重、事件聚合/E29保存直读统一发布与实际8181独验，以及删除列表资产对象补偿。[限定收口](../../../docs/operations/evidence/incident-saved-diagnosis-read-20261126-01/README.md)。不核销其余事件功能、Case和正文质量。
  - [x] 按负责人后续明确选择精简关系图对象/分组右栏，保留所选类型、原值、材料引用说明及告警/连线来源入口，删除空资料和重复告警列表。一个既有图用例、类型检查及统筹实际8181对象/告警/连线独验通过。[限定回执](../../../docs/operations/evidence/incident-graph-selection-clarity-20261126-01/independent-review.json)
  - [x] 概览资产卡复用既有原生资产查询的完整去重结果，替换固定缺供文案。一个既有概览用例、类型检查及统筹实际8181数字/原入口/同事件资产ID去重对照通过；无新增后台字段、查询或补偿。[限定回执](../../../docs/operations/evidence/incident-overview-asset-count-20261126-01/independent-review.json)
  - [x] 战术正例来源核查与本地独立副本准备：批准原件没有标准检测标签，原组全量AI映射回执未覆盖；仅换UID及新增原生标签的私密副本差异与目录对应经统筹核对。[核心回执](../../../docs/operations/evidence/alert-incident-tactics-example-20261126-01/core-review.json) · [独立样例检查](../../../docs/operations/evidence/alert-incident-tactics-example-20261126-01/independent-example-review.json)。未投递或宣称真实标签链路通过。
  - [x] 通用原生标签映射候选已完成：两份生产源码，复用8项直接检查并增加一条标准路径贯通用例；具体私密副本输入→接收→材料组装及序列化读回通过，统筹独审通过。没有新配送查询、HTTP合同变化或测试特判。[独审回执](../../../docs/operations/evidence/alert-incident-tactics-example-20261126-01/independent-candidate-review.json)
  - [x] 已按明确授权将两处修正更新21受控单次链路，唯一Kafka发布/落湖/首次created通过；统筹独核实际源码、三个阶段加载、保存与三次HTTP读回，实际8181告警检测标签及关联事件卡/计数一致。原组保持，既有自动A/I完成，4177记录及入口可读；无手动重派，源标签正例不代替AI能力。[限定回执](../../../docs/operations/evidence/alert-incident-tactics-example-20261126-01/README.md)
  - [x] 按负责人最新追问，只读确认缺标签的设置、入站代码、A模型/校验及事件设计口径：限定一笔原组当前A原答非空，但Schema允许的source_label引用被接收规则拒收，解析与保存一致；提示冲突、标准行为角色缺口及事件仅聚合源标签分开登记。统筹在同一私密快照独立复算24项工程关系通过，未新投递或调用模型；原因确认不代表修复/AI质量通过。[核查步骤](incident-integration-acceptance-plan-20261125.md#负责人追问现有数据为何一直没有战术标签) · [独核](../../../docs/operations/evidence/alert-incident-tactics-example-20261126-01/independent-root-cause-review.json)
  - [x] 按负责人最新顺序先以4173理清调查功能、页面交互及样式来源，再完成每F项的数据/方法/接口/保存读回/整页通过标准和分工：17组88项、七类数据包、70个引用操作及逐页差异清单已合并，统筹规划核对和strict通过。实际视觉、业务操作及新数据尚未执行，不把规划收口当迁移完成。[总规划](investigation-test-plan-20261126.md) · [逐项矩阵](investigation-test-matrix-20261126.md) · [逐页理解](investigation-page-migration-checklist-20261126.md) · [规划核对](../../../docs/operations/evidence/investigation-test-plan-20261126-01/planning-review.json)
  - [ ] 按负责人“开始推进”实施Case列表、完整预览及同案公共页头/分组导航第一步；前端迁移整组可见结构与必要交互，HTTP/平台核同源读取和必要转发，统筹以实际8181已有数据独验。新建/管理真写及模型首轮另记后续，不将入口/组件检查计作业务闭环。[本步范围与判据](case-list-migration-20261126.md)
    - [x] 本组前端实现及10项定向检查、类型检查；Case活跃成员统计的混合状态/空成员PG检查；平台新增3条普通GET与分配回执合同、现有目录隔离均完成。
    - [x] 统筹核8181真实空列表、12默认/18可选列、创建弹窗打开取消、日期/单值筛选/指标/排序保持及选列恢复；当前登录态Case运行目录读取正常。无新增业务数据或模型调用。[独审回执](../../../docs/operations/evidence/case-list-migration-20261126-01/coordinator-review.json)
    - [x] 随下述唯一建案，8181真实有值列表、预览、公共页头、6成员和显式事件身份已独验；右预览1280×720下宽455且无横向溢出，打开回到同案。管理写入仍待P3，首轮成功未通过。
    - [ ] 浏览器下载结果未独验，原生同条件CSV已验。类别/检测源/资产总量及未支持筛选缺口保留，不将本组或整个change标完成。
  - [ ] 按负责人“创建case进行测试，逐步推进”，沿确认原组OCSF在8181唯一提交一笔Case；核分配回执、正式成员/事件、initial_task和实际首轮Run，再独验有值列表/预览/页头。只跟正常首轮，不另投递或重派，不将受理/工件当模型质量通过。[第二步范围](case-list-migration-20261126.md#第二步一笔真实建案与首轮读回)
    - [x] 修正式成员选择客户端接线及 `incident_link` 中文显示，直接检查与实际8181读取通过；唯一UI提交创建一Case、6成员、1显式事件、1首轮任务，持久回执/PG/HTTP的18项关系由统筹独算通过。
    - [x] 首轮自动执行的真实失败已保存并从8181读回：1Run、partial、系统结果、0模型请求；`capacity_exceeded` 保留，不冒称模型调查成功。[读回独核](../../../docs/operations/evidence/case-create-readback-20261126-01/coordinator-persistence-review.json)
    - [x] 用同笔保存请求核容量准入口径，完成仅生产计量函数的通用协议能力候选、34项直接检查及统筹双阶段原输入独立重算；完整wire预算与原输入保持，原失败不改写。[候选独审](../../../docs/operations/evidence/case-create-readback-20261126-01/coordinator-capacity-candidate-review.json)
    - [x] 11-27按明确发布/重试授权完成21唯一调度的单文件计量修正及同案一次新调查。独立实际加载、24项HTTP/PG关系及17项8181/4177检查通过：1task/attempt/新Run，C3/C6真实调用、保存及当前采用一致。Run仍partial，原失败和引用/覆盖限制保留，正文质量未检查，不核销完整Case或change。[本步回执](../../../docs/operations/evidence/case-capacity-live-retry-20261127-01/README.md)
  - [ ] 按负责人要求详细对照同一Case全部子页，先理清4173再逐页迁移；使用包含多个事件的既有参考，功能与展示一起验，不把当前旧界面或缺接口误当目标。[当前第三步](case-list-migration-20261126.md#第三步当前顺序先完整核对case全部子页)
    - [x] 完成10个子页、5个固定Run视图及直接浮层的源码/HTTP/平台对照；统筹实页确认4173参考含两个显式事件、三轮调查，保存默认页、同轮视图和切轮身份观察，并纠正故事单值等级/焦点详情与8181旧交集逻辑的混淆。[详细对照](case-detail-4173-8181-comparison-20261126.md) · [原型独核](../../../docs/operations/evidence/case-story-capacity-live-20261126-01/coordinator-prototype-review.json)。11-27补齐十页/五视图字段路径、预期状态和交互，以及逐层接口错误索引，统筹核对证据边界；这是需求及合同审阅，不是全部页面完成。[字段矩阵](../../../docs/operations/evidence/case-info-migration-20261127-01/frontend-four-page-field-review.md) · [错误定位](../../../docs/operations/evidence/case-info-migration-20261127-01/http-four-page-contract-review.md)
    - [x] 在验收标签重新登录后补看8181同案10个子页，并复现故事页请求失败与空时间线并存；未就绪的初次挂载观察不计实况。仅完成对照，读取错误留对应页，不计业务通过。
    - [ ] 第三事件折叠、成员级独立证据及同轮多Result不由当前参考冒充覆盖。逐页必要接线、真实保存/读回与视觉验收尚未完成。
    - [x] 按[第四步](case-list-migration-20261126.md#第四步完整迁移案件故事单页)完成完整案件故事：关联视图/真实全案摘要/焦点关系，平台本机普通转发，4173布局与交互及统筹实际8181读回；不扩大其他子页或正式21发布。 [本机整页验收](../../../docs/operations/evidence/case-story-migration-20261126-01/README.md)。
    - [x] 按[调查历史单页设计](case-history-migration-20261126.md)完成完整卡片目录、精确原轮与Result深链、切轮/返回、普通本机接线和统筹8181独立验收；保留CaseEvidence及五视图正文的独立迁移范围，不发布21或新派调查。
    - [ ] 按[案件关系图阶段方案](case-graph-migration-20261127.md)逐步迁移，不将 G1 当作整个关系图功能通过。
      - [x] G1 两 GET、只读底图/快照适配和三栏圆形图已挂载本机；统筹源独审、同源HTTP/PG及普通8181材料/选择/缩放/图层独验通过。真实案仅覆盖成员底图，保存快照及完成基线正例仍限既有隔离与定向替身。[本步回执](../../../docs/operations/evidence/case-graph-migration-20261127-01/README.md)
      - [ ] G2 E66 探索与 G3 E68 保存/显式加入未实施。
    - [x] 按[案件资料单页方案](case-info-migration-20261127.md)迁移四卡、摘要/成员与右栏详细信息、真实源标签柱形图和对象预览；必要只读摘要接线及同案 HTTP/PG、普通8181独验通过。管理真写和采用仍另步验收，阶段有值仅定向用例覆盖。
    - [x] 案件资料复核的保存来源阅读已补齐：原指针的依据、未决、状态/引用/原范围、原来源与有据定级已挂载8181；统筹20项直接读回通过。失败仅简短状态，详细原因按最新指令在4177查阅。前轮外框验收保持原范围，跨轮聚合和真实修复后调查仍另步。
    - [ ] 案件资料剩余跨轮调查/结论覆盖、指定轮范围差异和原材料/来源快照合计先定正式同义聚合，再独立实现及验收；不以当前采用覆盖或已加载成员数替代。调查事件类别缺同义字段仍登记。
  - [ ] 接收数据链路只读审计后，独立复核 AUDIT-01 的 synthetic_page_data 标记是否影响 material_role；确认后按独立小步移除生产测试特判，直接核 OCSF 角色及证据发布/读回，保留原审计和旧数据。当前待复核，不与资料页/计量发布混改。[原审计](../../../docs/operations/evidence/data-lineage-readonly-audit-20261127-01/audit.json)
  - [ ] 按11-27负责人新指令推进主机上下文Case更新及两轮测试，复用合适的本地mock模板准备多元且带ATT&CK源标签的独立OCSF数据；沿现有功能规划分步执行，不为样例增加生产补偿逻辑。[两轮方案](host-context-scenario-20261126.md#2026-11-27-两轮案件更新测试)
    - [ ] M0 核当前模板/OCSF/工具合同，冻结首段与追加段数据、活动、原生资产种子及隔离预期，直接离线及统筹独立核对。包与入站核对已完成、统筹24项结构核对通过；实际模型视图仍有已识别后台来源/租户字段缺口，不能勾选整体。
    - [x] M0a 完成一个事件多告警的[I输入审计](incident-input-field-audit-20261127.md)：最终messages字段→判断用途→必要/条件/后台→表达与来源范围，复核既有去重和简单共用信息规则。统筹7项引用/成员/原件核对通过；该项只核审计和最小方案；后续I入站筛选见M0b，公共主机共享按复杂度合评暂不做，M0及两轮实际链路仍未完成。
    - [x] M0b 按[复杂度合评](incident-input-field-audit-20261127.md#复杂度合评与本轮实施范围)完成I专用已识别入站后台块的一项配置过滤；6项定向检查通过，统筹[18项本地工程对照](../../../docs/operations/evidence/incident-input-m0b-20261127-01/coordinator-review.json)通过。旧I/A输入保持，新包I仅移除指定后台引用，Case业务表示保持；Case文件指纹变化和旧冻结拒混用如实记录。跨成员主机共享暂不做，未发布/投递/调用真实模型，不核销M0整体或两轮实际链路。
    - [x] M0c 按[Case 输入容量方案](case-input-capacity-20261128.md)完成首步同材料 OCSF 文本镜像选择及 C3→C6 交接；本机生成结构的直接验证和统筹[源码及独立交接核验](../../../docs/operations/evidence/case-input-m0c-20261128-01/README.md)通过。只收口该本地步骤；真实容量、模型业务验收及后续选材复核仍待，不核销 M0 整体。
    - [x] M0d 完成[Case 输入方案第二步](case-input-capacity-20261128.md#第二步剩余输入用途与已知入站台账)用途复核及明确入站台账筛选；未知兄弟、明确依赖、旧 source 行为及 M0c 保持。本机生成结构的 C3→JSON 存读→C6 和统筹[源码/独立交接核验](../../../docs/operations/evidence/case-input-m0d-20261128-01/README.md)通过；只收口本地步骤，实际容量与业务验收待办。
    - [ ] M0e：按 [容量分步方案](case-input-capacity-20261128.md) 完成真实请求容量及后续业务验收。第三步 B 工具修正、C 新批入口/连接收尾保持；D 已完成原输入离线消息检查诊断与私密独立核对，[操作回执](../../../docs/operations/evidence/case-input-guard-audit-20261128-01/README.md)。实际诊断仅按用户限定回传，尚未实施检查/预算/路由修改；容量与真实 Case 业务验收仍待。
    - [x] M0f：按负责人最新两步顺序完成 [Case unmapped 过滤](case-input-capacity-20261128.md#第一步-m0fcase-材料的-unmapped-选择边界) 的本地实现及[限定独审](../../../docs/operations/evidence/case-input-unmapped-m0f-20261128-01/README.md)。核 C3/Deep/C6、已有包装、不可见依赖、观察正文装配回流、原件保持及 JSON 保存读回；只收口本地步骤。统筹已另批执行同冻结材料的 tokenizer 复验并完成连接收尾，最小结果及独立核对已由负责人确认审阅脱敏并获准在当前统筹会话读取，实际数据不进入 Git；未据此核销 M0e 的模型生成、数据库或页面业务验收。已按本批条件性授权提交并推送 V1.1（`6282e34db69eb0072044809b0418a9ccba3ae9fe`），不实施第二方案、提高预算、重跑模型或发布 21。
    - [ ] M0g：按负责人明确的 [Kafka 起点单批真实验证](case-input-capacity-20261128.md#m0g过滤修正后的-kafka-起点单批真实验证) 从发布者经 A/I 到新建 Case 和完整首轮执行，同步审计 8181→SpiritHub→调查 HTTP→核心→PG 字段、执行和读取。依最新授权定向清理相关旧测试记录，沿现有库与页面路由，不新建额外库；原始 OCSF 和预算不变，不复用旧结论。G1 定向 PG、湖和缓存清理及最终只读核验已独核。G2 候选源码权限限定修复及独审完成，单次 Kafka 发送/落湖与扫描限额修正后的原生接收、PG 材料/成员链已独核；A/I 自动调度及同批页面、HTTP/PG 证据已保存。最小诊断已按负责人授权限定读取，原生 E01 门控修正及独审完成，历史失败单列保留。首窗口已恢复原服务并独验；同一候选再次启用和实际加载已独核，唯一 E01 已受理且单案/initial_task/PG 同源关联已独核。已跟该首轮至终态，并保存过滤/保存检查及同批 HTTP/PG、页面回读证据；最小报告已获负责人审阅脱敏及当前统筹会话限定读取确认；原报告冻结，材料脚本引用层级窄核验及统筹独核已完成，新增结果按另一次脱敏授权限定读回并留私密证据。候选停止、原服务恢复和统筹新 SSH 独验已完成。业务和模型质量尚未判通过，不能以终态或工件存在替代。
  - [x] M0g-SCAN：按[扫描执行限额设计](lake-delivery-read-limits-20261128.md)完成可选完整 delivery.read_limits、旧配置兼容与绑定保持，直接验证和独审通过；21 独立接收子进程加载精确候选文件，处理此前已落湖原件，原生身份/PG 原件/成员链已独核。原 Fusion 源码未覆盖，未重发 Kafka、改旧账本或扩大模型预算。本项只收口本步修正和临时运行验证，不表示整个 change 完成或常驻服务已发布。
  - [ ] M0g 后续：当前单笔 Case 完成后，按[模型异常处理与事件输出审计](case-input-capacity-20261128.md#m0g-后续模型异常处理与事件输出审计)先核 A/I/C3/Deep/C6 已有输入超限、输出截断/结构异常、无返回/超时处理及实际接线，再审 I 的结论型输出与增长约束；先出源码/合同差距及首步方案，再逐步实施。已开始源码/合同审计，不新增模型采样或改变本批预算。
    - [ ] M1 正常Kafka首段接入、必要资产与查询接线，正式建立独立Case并验唯一首轮实际保存/读取。按负责人最新部署手册顺序暂留后续，不因D0文档完成而开始投递。
    - [ ] M2 首轮结束后追加关联告警/活动并更新同案，按实际check规则执行后轮，核范围差异、固定比较、旧轮保持与当前采用。
    - [ ] M3 独立验8181源标签/成员/前后轮/采用及4177固定输入输出，记录部分交付和质量限制，不以接口成功核销完整质量。
  - [ ] 按11-27最新[部署阶段安排](deployment-readiness-20261127.md)先评估全模块和实际远端main、交付21调查服务手册，再手工部署测试及恢复；平台只交代码，不部署。
    - [x] D0只读盘点与实际main合并模拟：含未提交内容的候选39文件冲突；21一次快照无在途/冻结/队列阻断，原Git和服务不改。[工程评估](../../../docs/operations/evidence/investigation-release-readiness-20261127-01/README.md)
    - [x] D0手册第一版经HTTP/核心限定静态核对，修正项目隔离、挂载、失败恢复、可信写入和单案边界；[核对回执](../../../docs/operations/evidence/investigation-release-readiness-20261127-01/manual-review.json)。此项只核D0文档。
    - [x] D1完整包/profile、新空库、原生依赖及批准输入准备；统筹SSH独立核10告警/材料、5事件/10成员、15待执行任务与原文一致，Case/Run/attempt0；37份候选配置、原服务及45份只读文件保持。[D1回执](../../../docs/operations/evidence/investigation-manual-d1-20261127-01/README.md)
    - [ ] D2调查业务未通过：按手册停启候选并只建一Case，保存/HTTP/4177固定轮数据读取一致；A10/I4完成、I1失败，Case因C3/C6上下文容量超限failed/partial，模型0；不重收或重跑。[回执](../../../docs/operations/evidence/investigation-manual-d2d3-20261127-01/README.md)
    - [x] D3已恢复原两个精确容器及连接，统筹SSH独核原镜像/配置/45只读文件、唯一原dispatcher、原合同/健康和固定材料；两候选停，旧失败/原库/原容器与本批新库证据保留。[恢复独验](../../../docs/operations/evidence/investigation-manual-d2d3-20261127-01/coordinator-restored-services.json)
- [ ] 案件页挂载后验列表与成员、建案首轮、后轮、证据、任务保存及当前采用。正式建案 201，8181 菜单、详情、成员和告警／事件同案回链通过。首轮完成并部分交付，8181 历史同轮及报告三条建议通过，任务入口及案件审批查询均为 404，完整结果和响应回执正例仍待验。[正式案件回链](es-ocsf-test-chain-20261124.md#8181-正式案件回链与响应)
- [x] 按[事件诊断固定轮次入口计划](incident-integration-acceptance-plan-20261125.md#q09-固定轮次身份适配)完成基于 21 实际源码的 Q09 候选及新完成、旧失败两类隔离验证，交付基线补丁和测试。
- [x] 完成平台 Q09 独审与 21 仅平台 API 发布，核对实际源码、健康、契约、配置及其他容器状态。[发布回执](../../../docs/operations/evidence/incident-diagnosis-live-20261125-01/platform-q09-api-release.json)
- [ ] 由统筹完成限定发布后的 8181 新完成、旧失败 Run 页面读回。
- [ ] 调查分析挂载执行页后验统一目录、统计和指定 Run 的步骤、工件及回链。
- [ ] 完整测试跑通代表业务链，提交 F 功能实现与验收结论、主机及资产数据等缺口。验收与独立结束审计完成后收口。

[SpiritHub 日志接入与产品接口联验](spirithub-integration-check-20261118.md)覆盖 3.7、3.12、3.21 中的一条真实历史告警链路。已核 21 上的清洗、两端消息合同、分诊和读回。8080 的读取修复已在独立 SpiritHub 源码内定向验证。[回执](../../../docs/operations/evidence/spirithub-real-replay-20261118-01/README.md)

按负责人关于大量工具返回的补充，第16节已本地实现：保留现有查询/请求容量边界，补普通查询字段按记录关联的共同值展示及内部身份筛选；1项已有字段检查及1项正常隔离库替身保存/读取流程通过，结果/当前评估GET一致。[07批证据](../../../docs/operations/evidence/model-input-selection-20261112-07/README.md)明确区分合成预览、实际替身请求、accepted/partial结果与前置脚本失败；不新增翻页、模型摘要或压力测试，真实模型质量和旧失败不追认。

第14/15节已依次完成 Deep/C6 的本地程序筛选和[完整输入预览](../../../docs/operations/evidence/model-input-selection-20261112-06/README.md)，7项不同直接检查通过；范围/引用补充定向复验及限定独审通过。该批没有新模型/数据库/HTTP调用；随后07批替身保存读取证据如上。固定05批已补实际导入与真实固定流程失败读回证据；07批补了一次接受并采用的C6保存读取，正文质量仍未通过，保持表结构及接口合同，不提前勾选以下整体任务。

3.7/3.21 的[湖3a](clickhouse-lake-design-20261119.md)已完成：48旧列映射、14新增列、精确内容版本与角色/时间合同、候选增量SQL及6组合成规则验证。负责人确认新接入按每次入湖400天、重试刷新，旧行不改；3b已完成迁移/新装/条件TTL与清理谓词同步，并通过受控23.8测试库读回。3c新裸入口适配/完整保存已验，3d实际Kafka/持久确认已在合成隔离链验证，3e真实固定范围聚合验收已通过，3f同批查询及完整原文读回已验，原任务不提前勾选。

3.7/3.21 的本阶段顺序按[11-19 最新接入计划](spirithub-integration-check-20261118.md#2026-11-19-最新接入方向及本阶段步骤)：对方直写指定 Kafka、我方全量落湖；现场合同核对、只读类型盘点及后续实施规划已完成。落湖及基本查询通过后，再依次接已有告警、必要工具和产品链路；对外消息/接口合同准备可先行，后续逐步验证，原任务不提前勾选。

- [ ] 3.7 完成正常 Kafka/Fusion→A/I/C→H→下一轮 C 的实际业务闭环，确认人工版本进入输入并影响依据或待核事项，结果保存后可读。已有链路和 H 传递证据复用；真实知识使用、完整结论质量及远端模型对照未验范围仍保留，对照不作为下一功能前置。
- [ ] 3.10 补齐 A/I/C3/Deep/C6 的结论依据、来源/范围、查询状态和效果边界。当前 Case 子范围由 ground-case-conclusions 处理审计 A01/A02；来源角色与有限纠正复用，A/I 其余范围仍保留，不随子 change 完成整项勾选。不另建通用语义评判或复杂测试框架。
- [ ] 3.12 完成当前 Case/H 正常操作和产品页面数据对应。F01–F28 的存储/读取与证据目录已验范围复用，实际 HTTP 写操作及 H 进入后轮已有限定证据，自动反馈复核另由流式 change 实施；P01–P04 产品页面非当前后端前置，4177 不代替产品页面；普通评论、附件引用及[E65案件故事](../archive/2026-11-13-query-case-story/validation.md)已独立交付，不核销本任务整体；[E66案件候选](../archive/2026-11-13-query-case-exploration-candidates/validation.md)已独立交付，[探索保存E67–E69](../archive/2026-11-13-save-case-exploration/validation.md)已独立交付，[E70相似历史复核](../archive/2026-11-13-query-alert-review-candidates/validation.md)已独立交付，[E71同主机近期查询](../archive/2026-11-13-query-alert-host-recency/validation.md)已独立交付，外部响应仍后置，Q对话按负责人要求暂缓。
- [ ] 3.14 由 [enable-purpose-aware-case-knowledge](../archive/2026-11-11-enable-purpose-aware-case-knowledge/tasks.md)接通 C2 按目标的本地嵌入检索、后续模型使用及 4177 展示，完成适用真实知识从既有导入/索引/检索入口进入调查并合理用于补查或解释。已有资产、SOP 和全文检索证据保留；查空或直接 seed 不代替实际使用，身份图/UEBA 等未验范围单列，不提前勾选整体任务。
- [ ] 3.16 核验加入实质人工材料后，必要事实、所选 H 版本、原计划及指定比较进入下一轮 C3/C6；可选历史不挤占必需输入。第19节已完成本地字段选择、H实际source_refs修复及[冻结C01离线预览](../../../docs/operations/evidence/case-human-input-20261113-01/README.md)，2项直接检查通过；H字段补齐后仅定向复验1项，限定独审通过。随后[隔离库H保存读取](../../../docs/operations/evidence/case-human-persistence-20261113-01/README.md)补齐C3/Deep/C6、指定基线、原计划与H/结果/当前判断读回，模型和查询全替身，限定独审通过；两次验证脚本问题保留，第二批仅只读补完余项，没有第三次流程。随后06批无H/核查H/限定模拟H三场景13次真实调用均拒收，H归因和范围有实际证据，完整结论质量与有效授权正向采纳仍未通过；07批复用H01及原A/I，C6一次纠错后接受并采用，完整质量仍未通过；不可用比较改由程序冻结装配并经直接检查/替身存取，旧边界保持。原文/范围/旧失败保持，不重派旧Run或提前勾选。
- [ ] 3.21 补齐自动处理的实际消费、分诊及应触发的后续业务。代码/镜像/配置来源、公共表读取及 Fusion 归并已有证据，网关超时已按当前策略修正；Agents 暂停，自动消费尚未验收，保留原位点与 unknown。必要接线随功能处理。
- [ ] 3.23 继续验收 A 的输入覆盖和正文依据，保留描述、人工正文、未知业务值、0/false/有效空列表。五字段映射与保存/读取已接入；历史截断、重复引用和语义问题仍保留，整体未核销，五字段不套用于 I/Case。
  - [x] 按[告警分诊 ATT&CK 映射](alert-attck-mappings-20261123.md)接通 A 的独立映射输出、保存及列表详情读回。34 项定向检查及 2 项隔离 PG 验收通过。正式两条新告警已验证保存和同 ID 读回，非空样本的标签语义验收未通过。
- [x] 3.23a 补齐[调查运行页的未升级调查](http-real-data-connection-20261120.md#调查运行页的未升级调查)。迁移 135、分诊保存、按筛选统计与正式读回已完成。真实告警及合成正例分别通过隔离联验。[正式发布](../../../docs/operations/evidence/c173-escalation-release-20261121-04/README.md)
- [ ] 3.30 完成 Case C1/C3/Deep/C6 的实际结论质量与业务闭环。ground-case-conclusions 只交付当前 Deep/C6 依据与 C3 补查约束；来源范围/角色等已交付证据复用，实际知识与产品操作继续按 3.7/3.10/3.12/3.16 共用一条相应功能链的证据，不重复执行或提前勾选整体完成。
- [ ] 4.1 主调查实施达到范围后，由未参与实现者完成结束审计，修正实际阻塞，保留失败、unknown 和暂缓项。各独立 change 的限定审计不替代主调查审计。
- [ ] 4.2 主调查实施和审计达标后再同步规格并归档；当前仍未满足，不因本轮资料整理而勾选。

本轮固定流程的四项直接修复、一次真实 A/I→Case 和保存读回见[2026-11-12 验证](fixed-flow-validation-20261112.md)。A2 修后仅离线重建，C6 建议 Schema 随拒收补齐；原 Result partial/rejected/null 保留。上述未完任务不因此勾选，流式继续后置。

## 已完成的限定范围

- [x] 21 Fusion 和 UEBA 的 Kafka 协议切换。两套现用镜像的合成收发通过，实际客户端已切换，原消费组稳定，已提交位点读回。[免 SSL 接入设计](design.md#21-kafka-免-ssl-接入) · [实测回执](../../../docs/operations/evidence/c173-kafka-plaintext-20261121-01/README.md)

- [x] 21 UEBA 已恢复运行，原容器身份已核对。前轮停用及恢复保留在[运行回执](../../../docs/operations/evidence/c173-ueba-disabled-20261121-01/README.md)。

以下仅保留交付内容；原始任务描述、调用数量、历史失败和对应回执集中在[整理前任务记录](../../../docs/handoff/history/2026-11-11-local-cleanup/investigation-change/tasks.md)，没有重新执行或扩大验收结论。

- [x] 1.1 归并后台、设计和预览到普通项目目录，保留迁移与备份记录。
- [x] 1.2 承接已确认调查表及独立数据库验证；当前表设计由字段字典和迁移 123–126 描述。
- [x] 1.3 承接 C 存储、C1–C6 手动执行及 Case HTTP/读取组件。
- [x] 1.4 承接 Fusion writer、Case 桥接和 A/I 冻结、发布及新鲜度读取。
- [x] 2.1 提供 Q 发送、保存和采用三个明确未实现的预留接口。
- [x] 2.2 核验 Q 占位响应、请求边界和无业务执行，导出 OpenAPI。
- [x] 2.3 同步调查范围、规格与实施记录；CLI 检查不代表功能完成。
- [x] 3.1 接通 A 基本查询/分诊，保存真实请求、返回、步骤、用量和解释。
- [x] 3.2 接通 I 事件诊断，保存成员范围、诊断、发现/待核及来源。
- [x] 3.3 完成告警/事件字段 DTO 和读取出口；产品页面交互另验。
- [x] 3.4 接通显式事件关联和成员移动，保持租户、命名空间、范围和历史。
- [x] 3.5 实现 H 任务/版本写读、冻结引用和显式 prepare，保存 H 不自动执行 C。
- [x] 3.6 接通必要外部来源适配，区分缺源、空结果、失败与不确定；替身验证不代表厂商实连。
- [x] 3.8 实现 C6 资源预留及必要输入容量处理，unknown 用量保持未知。
- [x] 3.9 接通直接 query 与问题级 Deep 分流、绑定和引用。
- [x] 3.11 提供 Case 集合、指标、筛选分页、判断覆盖和 H 历史读取。
- [x] 3.13 建立本机独立数据环境并验证数据路径，原环境/数据保留。
- [x] 3.15 C6 不因 C3 失败被直接阻断；系统收尾与业务判断分开，unknown 不追认成功。
- [x] 3.17 完成三组新增案例的本地链路与读取；原事实扩大问题及质量失败保留。
- [x] 3.18 完成正式数据的本机只读 profile 接入及限定读取验证。
- [x] 3.19 完成三条演练告警的 Fusion、Case 调查及读取；不代表模型整体质量通过。
- [x] 3.20 按明确授权补齐既有只读函数访问，并完成字段/关联核对。
- [x] 3.22 A/I 按有效结果区分交付完整性，待核与执行状态单列。
- [x] 3.24 4177 提供告警输入输出对比及实际原件入口。
- [x] 3.25 完成一次告警任务指令对照，未采用的退化方案及原结果保留。
- [x] 3.26 完成九份冻结材料的一轮告警测试及工作台整理，正文问题单列。
- [x] 3.27 完成事件结构模板和四块输出适配的限定离线验证。
- [x] 3.28 完成事件候选的一次真实模型调用及输入/输出展示。
- [x] 3.29 完成事件输入输出接入、字段兼容、保存/读取及发布，正文质量问题保留。
- [x] 3.31 完成当前流程发布、功能/表字段/API 交接及远端/父项目同步。
- [x] 3.32 完成 4177 左侧流程与右侧节点详情，实际提示词、输入输出、错误和空态可查。

## 阶段一既有交付记录（历史适用时点）

**阶段一当前状态：已并入后续正式发布；不是仍待首次发布。** 2026-11-19现场核正式核心/HTTP为11-17 r1、4177为D6 0.6.2/r9。阶段一七步的原本地验证保留为当时证据；当前发布和读回沿[PROGRESS](../../../PROGRESS.md)及[本轮现场回执](../../../docs/operations/evidence/investigation-integration-audit-20261119-01/README.md)。主任务31/41及全部原任务勾选保持；最新D5写侧与change整体收口另按流式change，不把阶段一旧“待发布”重新当作当前限制。

[阶段一稳定交接](stage1-problems-and-plan-20261114.md#10-阶段一稳定交接与统一目标版本)保留11-14本地阶段的目标及安排。之后的正式发布已发生，当前组件版本以现场回执为准；独立HTTP及Swagger保持各自归属，后续统一交付不增加旧客户端兼容层或临时表。

当前4177入口按21正式D6/r9运行；历史三案静态页及旧快照仅供追溯，不作为当前默认批次或新的执行指令。查看方式见[工作台说明](../../../deploy/investigation-test/README.md)，当前版本及静态可达性见本轮现场回执。

阶段一已完成评审确认的程序修正：8192下C3单次七部分/最多5发现、一次缺字段补答、结论与引用问题分别存取、补查能力分流、模块原件完整留存及4177业务结论展示。引用正确性及生成约束优化继续后置，不能仅因引用错误否定、删除或降级模型原结论；后续更新另归[流式change](../schedule-streaming-investigation-updates/tasks.md)，不重新打开阶段一。

具体阶段目标、交付物和通过条件见[11-14实施规划](../../../docs/investigation/investigation-implementation-plan-20261114.md)。阶段1的RV01问题记录/合同衔接、RV02/RV04及RV12当前展示归本change既有任务，阶段2–5归流式change，阶段6引用及正文质量继续后置。限定修复验收不核销本change整体；全部编号和勾选状态保持，不另建任务树。

[阶段一详细设计](stage1-problems-and-plan-20261114.md)及调查/查阅页规格增量已同步；引用失败置空、引用纠错及丢弃前序结论的旧目标规则已调整。按负责人补充的[全项目分步规则](../../../openspec/README.md#阶段规划与分步执行)，先说明阶段整体目标、效果、测试和验收，再逐步实施；不把本表所有工作合成一次执行。

步骤1 A/I已完成[本地保存读取验收](../../../docs/operations/evidence/stage1-ai-retention-20261114-01/README.md)。**步骤2：Case C3/Deep/C6原结论保留、引用独立记录、下游和采用**也已完成，实施前目标与验证安排见[详细设计第8节](stage1-problems-and-plan-20261114.md#8-整体实施顺序预期效果与验证安排)。[步骤2回执](../../../docs/operations/evidence/stage1-case-retention-20261114-01/README.md)：59项直接检查通过，1项修改前同样失败的历史查询展示断言登记后置；新隔离PG完成C3→Deep→C6、报告/Result及自动采用，54次GET、4次采用请求通过，原文/原判定、引用诊断、下游质量提示与hash可对照。当前人工选择、旧预览令牌和新材料stale保护保持。共6次模型替身（含2A+1I夹具），0次真实模型/外部来源调用；验收脚本错误保留，后续仅读回同一已完成Run，没有重派旧Run。

已完成**步骤3：C3一次七部分、8192额度、最多5个核心发现**；目标、实现顺序、0/5/6项边界和新隔离PG保存读取安排已先写入[详细设计](stage1-problems-and-plan-20261114.md#本轮步骤3c3七部分8192额度及最多5个核心发现)。[第三步回执](../../../docs/operations/evidence/stage1-c3-contract-20261114-01/README.md)：48项直接检查、实际8192请求与5发现保存、C6读取原文及44次GET通过；仅1次C3和1次C6替身，另含2A+I夹具共5次，0次真实模型/外部来源调用。旧冻结及C6容量兼容，空补查无追加调用；补答机制仍留步骤4，Run总预算及其他阶段配额不动。步骤3当轮在保存读取验收后停止，未部署、提交或推送，主调查31/41及整体任务勾选保持。

已完成**步骤4：C3截断/缺项最多一次只补缺失字段**。实施前目标及安排见[第四步设计](stage1-problems-and-plan-20261114.md#本轮步骤4c3有界缺字段补答及可追溯合并)；[实际回执](../../../docs/operations/evidence/stage1-c3-completion-20261114-01/README.md)记录65项不同直接检查、一次真实模型补followups及19次GET。新隔离Run导入历史真实首答并计其usage，原Case/Run和前六字段保持，原答/补答/合并逐字段可追溯；无模型替身，首答length/失败及引用问题继续保存。新补答10,998tokens，含历史首答共22,116；Run预算、8192/最多5及C6预留保持。三个生成前脚本错误及回滚保留；步骤4当轮止于该步，未执行Deep/C6、发布或提交推送，主31/41不变。

已完成**步骤5：补查目标与能力分流**。目标及安排见[第五步设计](stage1-problems-and-plan-20261114.md#本轮步骤5补查目标与能力分流)；[回执](../../../docs/operations/evidence/stage1-followup-routing-20261114-01/README.md)记录44项直接检查、经用户授权的6条演练湖记录及新隔离Run真实C3→认证查询→C6→47次GET。新增湖上下文实际进入C6，Result accepted/uncertain/partial，human不建任务；原计划和引用问题继续保存。首轮传输脚本错误前已生成的C3及unknown保留，33次读取已核，两Run共3次真实模型；未重复写湖或重派旧Run。预算、C6预留及C3合同/补答策略保持；查询目标描述过宽仍属质量未过，不因单次认证查询宣称其他类型已查。步骤5当轮止于补查分流，未推进后续步骤或发布，主31/41不变。

已完成**步骤6：各模块原件完整留存、关联和读取**，实施前目标、步骤及验证安排见[第六步安排](stage1-problems-and-plan-20261114.md#第六步实施安排原件关联与读取)。只解除原件字节拒存/拒读及取得后删行，逐模块复核不可变关联；模型/查询额度保持，C5图限制独立配置。复用已有真实Run，新增超1 MiB原件的隔离PG保存及HTTP读取核size/hash，不新调模型或写湖；该批止于步骤6，步骤7已在后续独立批次完成。[回执](../../../docs/operations/evidence/stage1-original-retention-20261114-01/README.md)：30项离线及8项隔离PG直接检查；7份大于旧1 MiB的原件及26次GET，历史8Run/176工件/77来源关联/73次GET通过，原答和unknown保持；新Run配置原文可还原。原模型/查询预算和C6预留保持。仅存取夹具，0次模型调用，实际4177及服务未发布；主任务31/41及勾选保持。

**历史本地步骤记录（2026-11-14，文末“未发布”只指当时）：** **步骤7：同Run结论、分项状态及原件查阅**已完成本地直接验收，实施前目标与安排见[第七步设计](stage1-problems-and-plan-20261114.md#第七步实施安排同run结论分项状态与原件查阅)。[回执](../../../docs/operations/evidence/stage1-viewer-20261114-01/README.md)：14项离线检查、11份快照的33Run/221步骤/542工件逐值读回及21项实际浏览器检查通过；正常结束、引用问题与采用分离，C3初/补/合并、527227字符完整展开、宽窄屏和切换空态可查。取消I占位无结论的说明已修正并复验。阶段一七步限定本地证据已齐，0新模型/业务写入，21及实际4177未发布；主change31/41、质量NOT_PASSED及整体任务勾选保持，未做结束审计、归档或推送。

| 原任务归属 | 阶段一细化工作 | 直接验收入口 |
| --- | --- | --- |
| 3.10、3.23、3.30 | A/I/C3/Deep/C6原判定与引用诊断分开，装配/下游/采用不隐式丢结论；同列表去重 | 复用旧原答，核保存/读取/下游及采用的原文和独立问题记录 |
| 3.30 | C3七部分、8192/最多5；边界解析、一次字段补答、冻结上下文及可追溯合并 | 完整输出路径、旧截断原答与受控补答，额度和失败边界直接断言 |
| 3.7、3.30 | query/Deep/待补材料按实际能力流转 | 一条实际来源取证到结果存取，缺来源明确未验 |
| 3.12及既有查阅范围 | 模块输入/原答/处理/输出、超限原件存取、同Run结论及分项状态 | 同一代表流程关联和超旧阈值原件读回、4177实际查看 |

任务编号及勾选状态保持；上表是原任务的实施细化，不新增另一套复选任务，也不核销整体模型质量或产品页面范围。

负责人已明确引用正确性与模型正文质量后续解决，不再为已后置问题追加采样；引用错误不作为结论错误的证明，原答、原业务判定及质量问题分别保留，旧拒收、unknown及`NOT_PASSED`不追认。真实解析、主体身份和程序保存/读取故障仍需修正，引用质量不单独阻断业务结论交付。各页面AI对话暂缓，E19/E20仍501；自动消费、真实响应及产品页面未验范围单列，不因资料归档勾选完成。

## M0g 前端分配回执接线

- [x] 完成本地前端候选，修正告警、事件创建及关联 Case 的共有入口。按[接线方案与直接验证](spirithub-frontend-precommit-audit-20261128.md#告警与事件发起-case-的分配回执接线)复用正式分配回执与 E03/Q31，核创建、关联、失败边界和实际接收案导航。实施前严格校验、类型检查及 10 项定向组件检查通过。
- [x] 统筹独核两文件源码。精确挂载到 8181 并与当前生成类型做组合类型检查，结果和指纹见[本步回执](spirithub-frontend-precommit-audit-20261128.md#告警与事件发起-case-的分配回执接线)。后续固定轮读取、概览和采用按各自步骤推进。

## Case 调查概览后轮接线

- [x] Case 调查概览的独立候选接入正式检查更新和再次调查。按[确认方案和结果](case-multirun-frontend-handoff-20261127.md#下一轮按钮的最小修正)复用受理任务及固定轮读回。初版六项检查通过，挂载前修正 Q31 终态的同案 Q36 缓存刷新，一个直接用例与最终组合类型检查通过。
- [x] 统筹独核最终候选并精确挂载 8181。六文件与五项组合依赖按[挂载指纹](/Users/lychee/Documents/project/socai2/.local/validation/spirithub-case-overview-20261128-02/8181-mounted.json)核对通过。
- [ ] 实际平台新 POST 上线及普通入口待核验。实际任务沿统筹已发起的原身份查验。

## 直接证据入口

### 当前版本离线配置文档整理（2026-11-29）

原步骤整理部署文档。后续按负责人要求增加本地镜像打包和验证，范围与验收见[部署安排](main-pinned-release-21-20261128.md#当前版本的离线配置交接2026-11-29)。

- [x] 核对六组件及可选工作台的配置加载入口、精确字段、填写分类和离线依赖，形成[统一清单](../../../docs/operations/offline-deployment-configuration-20261129.md)与四份逐项附录。
- [x] 同步本项目及父项目部署手册/配置导航工作区，完成模块源码交叉审阅与字段、约束、链接静态核对；OpenSpec strict 通过。记录完整打包入口缺口，不代替实际部署与 Case 验收。
- [x] 按部署依赖重写指南并设计各模块最小测试。交付从指定提交构建、导出和断网检查镜像的命令，已在本机实际打包、重新导入并核对全部 14 个 amd64 镜像。[本机核验与归档指纹](main-pinned-release-21-20261128.md#离线镜像包本机核验2026-11-29)
- [x] 补齐独立 Compose、ZooKeeper 和空库初始化材料。最终包 11 个镜像全部通过本机重新加载和禁网入口检查。一个全新 Compose 项目通过数据库初始化、服务就绪、调用方连接及调查 HTTP／4177 空列表读回。[准备机实装记录](main-pinned-release-21-20261128.md#本次独立介质和准备机空库实装)
- [x] 42 按包内文档完成首次空库安装，实测 43 模型和 tokenizer。UEBA 首次处理一条行为。首次 Fusion 因拒收表缺两列而停止，保留原告警 ACK 供后续原位续验。[首次停止记录](main-pinned-release-21-20261128.md#42-现场执行记录)
- [x] 4177 五步合包并在本地新库验收。新包 11 镜像通过离线验证，实际共享行为同时写入 ClickHouse 与 UEBA 基线，拒收行可按 Kafka 原坐标及原因读回。新建的 ClickHouse 凭据与两份权限为 0600 的角色连接文件一致。[准备机验收](main-pinned-release-21-20261128.md#从仓库根目录冻结-4177-并续验)
- [x] 42 原位升级并导出两份已实连的 ClickHouse 角色文件。原消息逐字节、位点及后续保存结果均已核对；原告警、事件、一个 Case 各完成一次首轮执行。PG、调查 HTTP 和 4177 同一结果读回通过。Case 的业务交付记录为 partial，原因已登记，保留原 Run。[现场结果与部分交付原因](main-pinned-release-21-20261128.md#42-原位升级与原告警调查结果)

### 离线验收方法与工作台查阅（2026-11-29）

沿 [可见验收与清理安排](main-pinned-release-21-20261128.md#离线部署后的可见验收与定向清理2026-11-29)逐步实施，不改业务合同。按负责人最新分工，第 2、3 步、8080 恢复及后续部署测试统一转交「梳理调查服务部署依赖」；当前统筹只继续 4177，原执行会话已停在安全边界。5 个工具源码草稿未测试，不提前勾选。

- [x] 第 1 步：明确 4177 动态读取、每条告警的任务/Run/原件入口及 `lyc` 标识；同步部署用法、源码核对和独立审阅。3 项既有本地直接检查、链接及 strict 通过；独审两处文字修正后通过。见[本步结果](main-pinned-release-21-20261128.md#第-1-步结果与独立审阅)，不代替现场新验或后续脚本。
- [ ] 第 2 步：交付裸 OCSF 最小测试包、显式 Kafka 发送和保存 ID 清单；旧 RawAlert 验收 CLI 不冒充新链。
- [ ] 第 3 步：在明确历史不可变表维护范围后交付按来源与批次限定的清理预览/apply；不复用整表重置、不删除混合或共享数据。[源码审计与待验证方案](scoped-test-cleanup-audit-20261129.md)已记录，不代表脚本或真实删除验收通过。

### 统一站点配置（2026-11-29）

负责人经部署规划会话指定统筹负责代码，沿[统一配置方案](site-configuration-20261129.md)按步推进；现场仍由规划会话安排。

- [x] U1：核已有站点的实际连接与凭据，导入私密 `site.json`，保留原文件和密码；四项受控本地检查、包清单接线及限定源码独审通过。独审指出的覆盖/实际绑定/原子备份问题均已修正，不代表 U2/U3 或现场已更新。
- [x] U2：新装和更新统一从主配置派生，保留已有凭据、证书和未改参数；依赖/角色/入口/并发接线、基准与入口核对及编码修正通过 10 项受控本地检查和限定独立源码复审，手册和包清单同步；未进行现场部署或真实连接。
- [x] U3：准备机与原站点导入、无变更更新、模块实际加载、依赖连接及原 Case 的 HTTP/4177 读回已完成。统筹按负责人获准范围独立复核通过，原密码、配置、容器、卷和 Kafka 位点保持；本次提交复用既有验证，不再重测。[公开验收记录](../../../docs/operations/evidence/unified-site-config-20261129/README.md)
- [x] U4 按固定 `main`（`51963fa4`）打出自有服务离线包。核对了 5 个自建镜像的运行文件、6 个第三方镜像摘要、69 份同版安装文件和 72 项校验清单。现场配置与已有验证沿用 U3。见[介质、核对结果及 4177 版本说明](site-configuration-20261129.md#u4-交付结果)。
- [x] U5：两种离线新装模板及内置 PG/全部调用方默认密码认证、无 TLS，去掉新装证书及 OpenSSL 依赖；三个定向及十个既有配置检查、限定源码独审通过，旧站点和外部显式 TLS 保留。已交规划核包，未实连、提交或重新打包。[本步范围和直接验收](site-configuration-20261129.md#u5-新装-postgresql-默认使用密码且关闭-tls2026-11-30)
- [x] U6：三份已有图库 schema、知识 profile 和嵌入服务示例已按固定 Git 来源加入 standalone 安装归档和校验清单；一轮临时归档的路径/字节/校验检查和规划限定源码复核通过，已交其接续成包。不改变服务/数据供应方式，未提交或改动 U4 包。[本步范围与结果](site-configuration-20261129.md#u6-随包公开知识与图库文件2026-11-30)
- [ ] U7.1（按负责人最新范围停止）：原合并 Python/Docker CLI/Compose 方案只形成未发布草稿和本地构建产物，直接入口验收未执行；正式打包挂接已撤出，不按通过核销。目标机 Docker/Compose 改为前置条件，缺少则不部署；本轮补充交付沿用已验 Python 独立包。[范围调整与实际停点](site-configuration-20261129.md#u7-无宿主-python-的统一与分步部署2026-11-30实施前安排)
- [ ] U7.2（本轮不启动）：统一/分步入口、组件阶段、只读检查及原生一次性初始化尚未交付；后续如继续，先按宿主已有 Docker/Compose 的范围调整实现方案，保留已有站点和外部依赖边界。
- [ ] U7.3：完成必要本地隔离验证、随包清单及规划的手册/限定独审交接，分清代码、介质与现场实际版本；不重跑既有业务验收。
- [x] U8.1：按[无宿主 Python 空库初始化安排](site-configuration-20261129.md#u8-空库初始化取消宿主-python-前提2026-11-30)，由宿主 shell 调度 Docker/Compose 和数据库客户端、已验 Python 镜像仅渲染与核文件。候选 03 的 profile/湖 AST 两项源码发现及限定复核闭合；第二批全新项目的真实 PG/湖表/Topic、读写账号、完成标记及配置保留读回通过，重复调用在数据库前拒绝。规划对获准报告和同一候选 80 份文件（其中 77 份安装文件）限定独审通过，准确目录/清单已交接。首轮失败和半完成项目保留；本步不发布、不改原 r2/Python v2 或现场，不恢复 U7 合并工具。[实际结果](../../../docs/operations/evidence/offline-shell-initialize-20261130-01/README.md#第二批准备机复验通过)
- [x] U8.2：现场操作单已从固定 Git revision 归档到 `deployment/offline-deployment-steps.md`，沿原安装文件枚举纳入 `SHA256SUMS`；一次临时 Git 夹具的固定来源、目标字节/路径及原清单验证、规划单独限定复核均通过。正式包须固定包含新文档的实际提交，夹具不是发布基线；独立于 U8.1 数据库验收，不改镜像或旧包。[本步安排](site-configuration-20261129.md#u82-现场操作单随新包交付独立材料步骤)

### 交互配置与定向清理（2026-11-30）

- [ ] U9.1：按[阶段安排](site-configuration-20261129.md#u9-交互配置分阶段检查与定向清理2026-11-30)交付 configure-site.sh/check-site.sh，复用统一配置与纯 Python 镜像，保留密码/未改项，修网关别名与策略映射，直接验证配置生成/更新/检查及 pending/失败边界，交规划限定独审。首轮无宿主 Python 交互的 9 项核对及下列混合 Kafka 单组件验收已通过。后续配置入口修改仍待通过同版整体验收。
- [x] U9.1 混合 Kafka 单组件：按[混合存储续接](site-configuration-20261129.md#u91-混合存储单步续接2026-12-01)修正显式存储检查对全站标记的错误依赖；保留全内置 pending 与半完成初始化拒绝，定向验证计划及隔离组件只读正/反读回，再交规划限定复核。第三批四次创建和分区检查通过，缺失 Topic 在预期断言被拒，配置与集合保持，规划已核对冻结源码及获准回执。[命令、退出码及第三批结果](../../../docs/operations/evidence/offline-mixed-storage-check-20261201-01/README.md#第三批复验)
- [x] U9.1 PG 共用密码：按[单步安排](site-configuration-20261129.md#u91-新站-postgresql-一次输入共用密码2026-12-01)，新站两种模板和交互复用 owner 一次输入、统一派生五项 PG 凭据及全部调用文件；本地两项 CLI 检查已核两入口保存/读回及既有多密码保留，建库脚本只核源码复用已存凭据。规划对 16 份绑定文件、派生及旧站边界限定独审通过，未重测或发布。[独审回执](../../../docs/operations/evidence/offline-pg-shared-password-20261201-01/README.md#独审与交接)；组内即时登录另项未完，不以配置检查替代。
- [x] U9.1 CH 共用密码：按[单步安排](site-configuration-20261129.md#u91-新站-clickhouse-一次输入共用密码2026-12-01)，新站两模板与交互复用 lake_admin 一次输入、派生现有三个 CH 账号及调用/导出文件；复用两项 CLI 检查核保存/读回、PG 独立输入和既有多密码保持。规划核 16 份绑定文件与范围后限定独审通过，不改账号权限或外部服务，不重测/发布。[独审回执](../../../docs/operations/evidence/offline-ch-shared-password-20261201-01/README.md#限定独审)
- [ ] U9.1 配置选择与 PG 组：按[本步实施和结果](site-configuration-20261129.md#u91-postgresql-选择和组内检查实施2026-12-01)，已接两种输入的 PG 模式/四账号检查、失败停止和 pending，保存/读回及旧站保持通过；8 项代码检查、3 项原驱动检查和一次本机隔离真实 PG 登录通过。shell 的 Docker 边界用替身验证，新的 Linux 完整入口未实跑，整体保留未完；清后重建意图留初始化步骤，不同时展开其他组件。
- [ ] U9.1 其余依赖逐组接线：依次接 Redis、CH、Kafka 的显式自建/复用与实际检查，复用已验探针；配置 Fusion 输入 Topic 默认及外部发布者的可达 listener，按步做必要读回。
- [ ] U9.1 CH 组：按[单项安排](site-configuration-20261129.md#u91-下一单项clickhouse-选择和组内检查2026-12-01实施前安排)完成两种输入、显式 mode、一次密码、Native 双身份检查和保存/读回接线；12 个不同直接测试方法及限定源码独审通过，旧值、失败停止及 pending 保持。宿主/客户端本批使用替身，原查询实连证据复用，同版完整 Linux 入口仍交规划验收，未部署。[本批证据](../../../docs/operations/evidence/offline-clickhouse-group-20261201-01/README.md)
- [ ] U9.1 初始化模式：复用 U8 原生安装链，逐步补混合组件准备及明确库/schema/表范围的清后重建；复用保留、新建同名停止。隔离目标直接验清理/建表/读回及范围外保留，不清空原失败批次或共享队列。
- [x] U9.1 混合站 PG 单项（本地）：按[本步安排](site-configuration-20261129.md#u91-混合站-postgresql-单项初始化2026-12-02实施前安排)接齐显式 bundled PG + existing CH/Kafka 的原生初始化、独立回执及读取/维护。4项新增和1项原检查通过，限定独审通过；未生成全站完成或触碰外部存储。[本批记录](../../../docs/operations/evidence/offline-pg-component-20261202-01/README.md)。宿主 Docker/psql 使用替身，同版真实 PG 与整套 Linux 入口仍交规划验收，整体混合初始化未完成。
- [x] U9.1 混合站 CH 单项（本地）：按[本步安排](site-configuration-20261129.md#u91-混合站-clickhouse-单项初始化2026-12-02实施前安排)接齐显式 bundled CH + existing PG/Kafka 的原湖初始化、AST 读回、独立标记及等待范围；3项新增、原 AST 和原 PG 共5方法首轮通过，限定独审通过，交规划。[本批记录](../../../docs/operations/evidence/offline-ch-component-20261202-01/README.md)。Docker/CH/AST 用替身，真实 CH 和完整 Linux 入口另验，不核销整体混合初始化。
- [x] U9.1 默认运行配置兼容（本地）：按[本步修正](site-configuration-20261129.md#u91-默认运行配置与初始化兼容2026-12-02单步修正)让初始化识别随包已有探针字段，保留原8项必需与旧文件兼容；实际模板解析及原shell替身共3方法首轮通过，独审与126份源码绑定通过，已交规划。[本批记录](../../../docs/operations/evidence/offline-initialization-runtime-20261202-01/README.md)。完整Linux/真实DB另验，Kafka 单项未实施。
- [x] U9.1 混合站 Kafka 单项（本地）：按[本步安排](site-configuration-20261129.md#u91-混合站-kafka-单项初始化2026-12-02实施前安排)，接齐显式 bundled Kafka + existing PG/CH 的四 Topic 准备、原参数及描述读回、独立标记和等待范围；3项新增及原CH共4方法首轮通过，限定源码独审通过，交规划。[本批记录](../../../docs/operations/evidence/offline-kafka-component-20261202-01/README.md)。Docker/Kafka 为命令替身，真实 broker、发布方可达及完整 Linux 另验，整体混合初始化仍未核销。
- [ ] U9.1 Kafka 组与宿主监听：按[本步安排](site-configuration-20261129.md#u91-kafka-分组与自建宿主入口2026-12-01单项实施)接两输入与只读 Topic 检查、显式模式及公共监听、旧站保持、所有 Compose 入口同序选择和固定归档；本地配置/Compose 解析及一次隔离外部 metadata 读回后交规划限定验收，不发业务消息。
- [x] U9.1 生成模型配置组：按[并行单组安排](site-configuration-20261129.md#u91-生成模型配置组2026-12-01并行单组)统一两输入、显式网关模式、原生策略和 provider/tokenizer/gateway 只读检查；保存/读回及旧值保持直接核对、宿主接线与独立源码审核完成，不触发生成请求。10 项直接受影响方法通过，使用本地替身，完整 Linux 入口及真实端点验证不在本步结论内。[本地结果](../../../docs/operations/evidence/offline-model-group-20261201-01/README.md)
- [ ] U9.1 模型及可选配置收口：核真实上游、调查 alias/策略/计量的一次输入接线，知识沿 K1–K3、图沿实际 profile 与挂载逐项处理；不把当前 Ollama 实现或随包公开文件记为 vLLM/图数据已经接通。
- [x] U9.1 可选身份图配置（本地）：按[本单步安排](knowledge-configuration-group-20261201.md#下一单步可选身份图配置与只读连接检查)，文件/交互共用原四字段与独立读取会话，私密可选文件、dispatcher、保存读回及只读探针已接齐；7项直接方法首轮通过，限定独立源码审核通过，已交规划。真实登录/同租户关系、新包和部署仍另验，不创建服务、账号/schema或导图。[本批结果](../../../docs/operations/evidence/offline-graph-group-20261201-01/README.md)
- [x] U9.1 最终策略保存前校验（本地）：按[单步安排](site-configuration-20261129.md#u91-最终策略保存前校验2026-12-02单步安排)在共用临时文件核对中复用固定版本原生策略解析器，非法最终预算拒绝后已生效文件不变、新站不落地；3项新增及1项原更新检查首轮通过，固定来源归档与限定独审通过。[本批记录](../../../docs/operations/evidence/offline-policy-presave-20261202-01/README.md)。没有重复连接或业务检查，同版完整 Linux 入口及部署另验。
- [x] U9.1 两项自建顺序初始化（本地）：按[本步安排](site-configuration-20261129.md#u91-两项自建混合站顺序初始化2026-12-02实施前安排)复用单项入口，允许另一自建组件的匹配完成记录，保留半完成/目标变化/外部与 all 边界。2项新增及原PG共3方法首轮通过，限定独审通过；仅文件/helper和夹具读回，不是实连。[本批记录](../../../docs/operations/evidence/offline-mixed-components-20261202-01/README.md)交规划，真实混合实装和整体 U9.1 另验。
- [x] U9.1 同包原生探针启动（本地）：按[单步安排](site-configuration-20261129.md#u91-同包原生探针启动修正2026-12-02单步安排)已修七组同包标准输入启动，3项宿主边界检查及限定源码独审通过；第三批同包镜像禁网启动/import 定向脚本退出0。前两批失败原件保留，不推断其具体原因；本项不代表42首错关联或完整安装通过。[本步记录](../../../docs/operations/evidence/offline-probe-entry-20261202-01/README.md)
- [ ] U9.1 共用宿主执行顺序：前述各步通过后将文件/交互汇入同一检查、依赖准备、应用部署及读回流程，保留纯 Python 文件处理和宿主 Docker/Compose 边界；统一交规划做必要联验及独审，不重复已有业务测试。
- [ ] U9.2：按 U9 服务清理边界实现本项目容器/网络定向清理，卷及配置保留；本机隔离验证后交规划，不与配置步骤同时实施。
- [ ] U9.3：核已保存批次清单及 PG/湖/Redis 草稿后，完成 `lyc` + tenant + 实际批次身份的定向清理与读回；不删共享 Kafka Topic/offset，不宣称当前草稿可用。

### 知识 embedding OpenAI 兼容接入（分组实施，2026-12-01）

已登记[源码差距、最小配置与验收安排](site-configuration-20261129.md#知识-embedding-的-openai-兼容接入评估2026-12-01)。本站已确认 vLLM、内网直连、embedding 无鉴权；不再询问 API Key。负责人随后明确按配置组多 agent 并行，现依[知识组边界](knowledge-configuration-group-20261201.md)先完成 K1 的必要协议接线；K2/K3 保持后续，不以本地替身检查或既有生成模型验收替代真实知识检索。

- [x] K1：共用 embedding 客户端的显式 OpenAI 兼容协议及本站无鉴权接线已完成；旧缺省 Ollama profile/请求及指纹保留，规格 strict、3 项新增与2项既有直接合同检查通过，未参与实现者限定源码独审通过。原 Qdrant 认证合同不变，未新增其他站点 embedding 鉴权能力；K2 后续进展见下条，K3 未启动。[代码与验证边界](knowledge-configuration-group-20261201.md#k1-本地实现与直接验证)
- [ ] K2：依[本轮配置组安排](knowledge-configuration-group-20261201.md#k2-本轮落点可选知识组的配置保存和探针接线)，本地文件/交互、可选profile保存读回、原生探针及固定来源清单接线已完成，8项直接方法与限定独立源码审核通过，原站未改文件/密码保持；集合缺失明确待索引。真实 embedding/向量连接、同文件管理端部署及新介质仍待规划验收，因此整体不勾选。[本地结果和交接边界](knowledge-configuration-group-20261201.md#k2-本地配置步骤结果与外部管理端交接)。K3 不以替身结果代替。
- [ ] K3：服务方提供实际参数后，一份中性文档写入现有 PG/新 Qdrant 集合、一次同租户真实语义查询，核对分块及内容哈希并独立验收；不新增告警、Case 或生成模型调用。

### 4177 执行查阅核对（2026-11-29）

沿[本阶段核对与本轮安排](workbench-inspection-20261129.md)，只修改既有只读页面和必要接线；部署及真实测试由「梳理调查服务部署依赖」负责。

- [x] 本轮：核三类主体执行、原件与错误入口，补齐旧 Run 的实际任务/尝试关联；12 项本地直接检查通过，独审补正来源跳转 task_id 和旧尝试徽标，定向 4+1 项复验及限定复审通过。不以 `latest_run_id` 覆盖所选轮次，不代表现场已部署。
- [x] 第二步：解除损坏测试账本对 capabilities/页面初始化的阻断，账本错误仍保留，告警/事件/Case 读取不变；4 项定向本地检查、限定 Ruff/diff/strict 和源码独审通过。未部署，统一交规划会话现场核验。
- [x] 第三步：补齐模型已保存响应的空/异常 choices 展示，完整原答及失败原因可查，不误报读取失败；8 项相关本地检查、语法/diff/strict 和限定源码独审通过，统一交规划会话部署及真实测试。
- [x] 第四步：按[目录空态方案](workbench-inspection-20261129.md#第四步目录读取不完整与未保存分开)修正输入/输出/提示词/原答的读取状态，区分未读全、已有引用但未读到、完整目录无引用；5 项定向本地检查、语法/diff/strict 和限定源码独审通过，交规划会话统一部署与真实测试。
- [x] 第五步：修正完整工件正文入口对空/异常模型 choices 的直接遍历，保持三类主体原件、失败原因及下载可查；3 项 Node、1 项静态挂载检查、语法/diff/strict 与限定源码独审通过，交规划会话统一部署核对。
- [x] 第六步：按既有 Responses 协议补齐提示词及两处原答预览，保留原生状态/错误与完整原件；7 项本地检查通过，独审补正无正文消息的状态展示，定向 5 项复验及限定复审通过，交规划会话统一部署，不新增真实模型测试。
- [ ] 现场交接：发布后复用已有正常流程和历史失败核对实际页面；不新增过度测试，不把本地替身通过写成现场通过。

- [当前程序功能交付](../archive/2026-11-11-ground-case-conclusions/validation.md)、[Case 来源范围与纠正](../archive/2026-11-10-fix-case-evidence-scope-and-recovery/validation.md)、[Finding 角色参照批次](../archive/2026-11-10-align-case-finding-evidence-roles/validation.md)。
- [Case 实际流程与 H 传递](../../../docs/handoff/history/2026-11-14-investigation-cleanup/documents/openspec/changes/complete-socai2-investigation-chain/case-current-flow-20261110.md)、[发布与交接核验](../../../docs/handoff/history/2026-11-14-investigation-cleanup/documents/openspec/changes/complete-socai2-investigation-chain/release-current-20261110.md)、[4177 节点详情](../../../docs/handoff/history/2026-11-14-investigation-cleanup/documents/openspec/changes/complete-socai2-investigation-chain/workbench-node-inspector-20261110.md)。
- [事件接入](../../../docs/handoff/history/2026-11-14-investigation-cleanup/evidence/incident-boundary-integration-20261108-01/summary.json)、[字段及模型交接](../../../FRONTEND_BACKEND_HANDOFF.md)。
- [历史任务与计划](../../../docs/handoff/history/2026-11-11-local-cleanup/investigation-change/tasks.md)保留各批验收边界，旧 r13/5.3 未随本轮核销；Q 实际业务仍后置。

## S1：模型输入 guard 的明确未发送回执（2026-11-28）

设计与源码审计：[model-failure-contract-audit-20261128.md](model-failure-contract-audit-20261128.md)。独立统筹已核准这一窄步；不发布、不推送，不扩展信封错误、timeout 或 I 输出设计。

- [x] 明确五阶段当前处理及 S1 范围，取得未参与实施者的设计复核。
- [x] 补规格增量并完成实施前严格校验。
- [x] 归一 LLMContractViolation 的未发送事实，接通 A/I/Case 本地回执及 C3 汇总/预算必要接线。
- [x] 定向验证实际入口、原件保存/读取、无重试与未知分支不变，记录未覆盖边界。
- [x] 独立结束审计并回报本步结果；本地完成不表示 change 归档或已发布。

本步结果：[本地验证](../../../docs/operations/evidence/model-input-guard-s1-20261128-01/verification.json) · [独立验收](../../../docs/operations/evidence/model-input-guard-s1-coordinator-20261128-01/review.json)。仅本地 S1 收口，真实 PG/在线服务/4177 快照未验；其余 change 任务不受影响。

## S2：已返回但无效的模型 JSON 信封（2026-11-28）

设计：[model-failure-contract-audit-20261128.md §9](model-failure-contract-audit-20261128.md#9-s2-设计已返回的无效-json-信封)。仅本地 S2，S1 及前轮修改保留，不进入 S3 或 I 输出设计。

- [x] 统筹独审最小设计及规格增量，实施前 strict validate 通过。
- [x] 实现调查专用信封接收边界及 A/I/Case 明确错误/交付回执，接通既有读取空态。
- [x] 复用本地替身做直接验证，记录失败、精确增量及未验边界，不建库、不动 21、不调用真实模型。
- [x] 统筹独立结束审计后收口本步，不发布/推送，不核销整个 change。

本步结果：[本地直接验证](../../../docs/operations/evidence/model-envelope-s2-20261128-01/verification.json) · [统筹独审](../../../docs/operations/evidence/model-envelope-s2-coordinator-20261128-01/review.json)。仅本地 S2 收口，实际 PG/HTTP/4177/模型未验，整个 change 未完成。

## S3：实际模型调用异常的本地结束回执（2026-11-28）

短设计：[model-failure-contract-audit-20261128.md §11](model-failure-contract-audit-20261128.md#11-s3-短设计模型调用异常的本地结束回执)。先独审设计再实施；仅本地，不进入 I 输出设计。

- [x] 统筹独审调用边界、发送事实三值、原重试/预算语义及直接测试，实施前 strict 通过。
- [x] 归一网关精确零时限未发送事实并直接验证必要预算接线。
- [x] 补齐 A/I/Case 实际模型调用异常的保存/读取，验证取消传播、非预期异常与无伪造回执。
- [x] 补动态原答页两种 `raw=null` 空态，完成相邻直接检查并记录精确增量/未验边界。
- [x] 统筹独立结束审计后收口本步；不建库、不动 21、不调用真实模型、不发布/推送。

本步结果：[验证状态](../../../docs/operations/evidence/model-local-end-s3-20261128-01/verification.json) · [源码增量指纹](../../../docs/operations/evidence/model-local-end-s3-20261128-01/source-increment-manifest.json) · [统筹正式独审](../../../docs/operations/evidence/model-local-end-s3-coordinator-20261128-01/review.json)。S3 已本地收口；真实 PG/HTTP/4177/模型仍未验，不核销整个 change。

## I：事件诊断输出职责与结构审计（2026-11-28）

仅源码/结构审计与最小方案，不修改提示、Schema、预算、模型算法或外部合同，不将业务/模型正文或录制材料作为证据。

- [x] 核对实际提示、候选 Schema、单元接收、装配、保存及页面/Case 读取依赖。
- [x] 区分随成员数增长的正文、模型判断和程序可恢复事实；给出最小结论型候选与兼容影响。
- [x] 统筹独立核对审计与方案，记录通过/限制；方案不作为已实施成果。

交付：[I 输出结构审计与最小方案](incident-output-structure-audit-20261128.md) · [统筹正式独审](../../../docs/operations/evidence/incident-output-structure-coordinator-20261128-01/review.json)。本轮审计收口，方案未实施；不核销整个 change。实施、实际模型与页面接线验收另行按已确认范围逐步推进。

## S1/S2/S3：21 限定发布与单笔 Case（2026-11-28）

用户已要求继续已有发布并测试；按[发布准备 §13](model-failure-contract-audit-20261128.md#13-s1s2s3-限定发布与单笔-case-验证安排)将已验前轮材料窄修纳入原候选，新批独立准备并经源审后逐步切换，独立加载核验后才提交同 Case 的一笔全新 rerun。旧批次和旧 operation key 不复用，I 输出精简不进入发布，本执行线程不操作根 PROGRESS 或 Git/index。

- [x] 核当前 21 运行源码/配置与本地审核增量，准备精确候选清单、必要依赖、发布/恢复步骤及单笔入口。[准备交接](../../../docs/operations/evidence/model-exception-release-prep-20261128-01/README.md)及 17 文件候选/受控切换入口经统筹源级独审；本地必要校验回执留本批私密目录。单笔提交后的平台/原生路径映射窄核对另存 §13，不以准备勾选追认正常任务成功。
- [x] 统筹独立审查准备材料和配置保持范围后，执行获准的限定切换并核实际加载。仅核销候选切换与加载：本批最小加载报告经负责人审阅脱敏后允许统筹读取，独立源码/profile 指纹检查通过；后续正常 Case 未通过，不代表新版已正式验收保留。
- [x] 将已验 `case_previous_analysis.py` 窄修纳入原 17 项候选，在 `.local/validation/model-exception-release-rerun-prep-20261128-01/` 独立保存现役核对、18 项源差异、配置保持、恢复方案和本批 sender；统筹源审后按前步回执门控切换，提交任务前由统筹另起 SSH 独立核验加载。[本批独审](../../../docs/operations/evidence/previous-normalization-release-coordinator-20261128-01/review.json)核实际加载通过，首个缺参数的核验失败原件保持，不以首批回执替代本批。
- [x] 已确认材料所在 Case 通过 21 已发布的正式原生 HTTP 入口完成本批唯一 `mode: rerun` 任务的执行、保存和限定读回。使用全新冻结 operation key、独占 intent 仅发送一次；真实 task/attempt/Run 已完成，结果 accepted/uncertain/partial 并被当前 Case 采用，冻结材料及 PG/8181 同源检查通过。仅核销该正常执行链，不代表完整交付或模型正文质量通过；原生新 lookup 的 404 及 4177 尾项见下一项。未复用旧 key/intent、再建案或重派旧任务；8181 普通 POST 的上线边界仍单列。
- [ ] 统筹独立验收本批回执并交接，正常测试通过后保留获准新版；不清库、不扩预算/重试。Git/main/父项目后续由统筹处理，本执行线程不并行操作。

首批任务在形成实际 Run 前因前轮材料一致性校验停止，原服务恢复、旧失败及原回执保持；未将本批成功回写为首批通过。其修正见下述 P1–P3。本批新任务已执行完成，实际部分交付保留；原生新 lookup 路由尚未随 HTTP 发布，4177 私密导出和实际动态读取核对在负责人新增授权范围内收尾。最终交接与统一发布仍未核销，详见[§13.5](model-failure-contract-audit-20261128.md#135-本批已获准结果与剩余边界)。


## 前轮程序观察材料保存/读取一致性（2026-11-28）

设计与分步边界：[previous-analysis-material-consistency-20261128.md](previous-analysis-material-consistency-20261128.md)。统筹已完成 P1 独核，选定 P2 仅重放既有原生受理归一化；不实施键序兼容、v3 或配置变更。

- [x] P1：strict 校验、保存/读取源码核查、结构复现及本 task 既有引用/时点证据的私密定向对照已交统筹独核；运行分类保留原私密报告。
- [x] P2：仅修改 `case_previous_analysis.py` 的程序 observed 重建分支，复用原生 normalized 后保持全文相等及原错误；C3/C6 原生受理保存/读取直接用例完成，既有工件已执行一次本地重放，实际结论由统筹在私密报告独核；统筹已允许源级收口，工程证据见 `docs/operations/evidence/previous-analysis-normalization-p2-20261128-01/README.md`。
- [x] P3：3 项原生受理→本地文件存读、真实正文改变拒绝，以及既有 PG 工件的一次本地重放和独立结束审计通过；范围是本地读取修正，不代表新的生产 Case 或模型质量通过。

[统筹独审](../../../docs/operations/evidence/previous-analysis-normalization-coordinator-20261128-01/review.json)通过本步限定范围；16 项既有检查通过，1 项旧夹具 profile 漂移在修正前后同点失败，保留后置。本步不新增真实模型任务或部署；运行原件继续留私密文件，整个 change 和发布验收尚未收口。

## 固定 main 完整部署与单笔 Case（2026-11-28）

负责人已明确授权按刚推送的两个提交部署 21 全部相关组件。沿 [本批分步安排](main-pinned-release-21-20261128.md) 实施，已结束的局部发布记录保留，不代替本批结果。

- [x] D1 固定两个 SHA，完成现役只读盘点、恢复点和逐组件完整部署准备。第 05 份获准回执确认核心候选配置修正、新 D3 定义及平台完整 API/Web 候选、制品与原生迁移接续证明通过；当时的 Fusion 标签校验失败作为历史记录保留，后续切换见 D3。[阶段回执](../../../docs/operations/evidence/main-pinned-release-21-20261128-01/README.md)
- [x] D2 完整调查 HTTP 部署及实际加载/原生路径核对。新镜像完整 app/investigation_http、健康、Q34/Q35/Case POST 注册通过；既有 Case 的 Q31/Q34/Q35 同案同 Run 读取由统筹独立核对。见 [本批阶段回执](../../../docs/operations/evidence/main-pinned-release-21-20261128-01/README.md)。
- [x] D3 Fusion、调查执行、LLM 代理逐项切换及实际加载核对。第 06 份获准回执确认 Fusion/dispatcher 同版切换、唯一 dispatcher、全部实际源码/配置及 gateway 核对通过；旧失败保留。[阶段回执](../../../docs/operations/evidence/main-pinned-release-21-20261128-01/README.md)
- [ ] D4 正式 SpiritHub 平台后端和前端部署，依负责人最新指令直接核正式 8080。平台迁移/API 已通过；报告 07 确认原 Web 恢复且 API 保持。报告 09/10 确认打包权限修正的本机候选与独立读取通过，修正及两边文档已提交并核远端 main；报告 12 已确认正式 Web 切换及 Web/API 实际加载、8080 正式 HTTP 独立核验通过；报告 15 曾确认本机 8080 经既有 Windows SSH 跳板恢复并核健康/静态身份；负责人随后再次反馈不可达，最新恢复回执尚待审阅。后续由「梳理调查服务部署依赖」接续通道、平台访问绑定及正式页面验收，不重复部署/迁移/API，也不切本机 8181。
- [ ] D5 由「梳理调查服务部署依赖」按最新模拟 OCSF 一轮完整链安排唯一 Case，保存与 HTTP/PG 同源核对；替代此前既有材料额外 rerun 的待办，保留旧 intent/任务及失败，不重发未知请求。
- [ ] D6 独立实际版本及正式 8080 页面验收、最小报告和当前交接。

## 本机 4177 分层与调查记忆（2026-12-12）

限[运行记录页](investigation_interfaces/4177-memory-view.md)，按步直接验收，不更改服务端和历史批次。

- [x] 4177-M1 展示告警、事件、调查的六步和分流回路，按快照单列本案记录、缺项与原步骤入口，[隔离核对](../../../docs/operations/evidence/4177-memory-view-20261212-01/README.md)通过。
- [x] 4177-M2 接入按题的本次变化、当前记忆、前后对照与依据。保留旧详情、目录和原件入口。[隔离保存、读回和浏览器验收](../../../docs/operations/evidence/4177-memory-view-20261212-01/README.md)通过。
- [x] 4177-M3 两份隔离 PostgreSQL 导出已加入本机 4177 静态副本。既有登记与归档保留，Chrome 实点和 92 项页面及读取测试通过。[两案入口和联调记录](../../../docs/operations/evidence/investigation-memory-4177-20261212-01/README.md)

## 告警到持续调查重构 R1–R6

2026-12-29 · 已批准分会话推进。[实施合同](investigation_interfaces/alert-investigation-implementation-20261229.md#实施约定)是派工及验收入口。第一阶段按 01 R1a → 02 R1b 顺序交付，分别验证新一轮取材与已冻结案件依赖。每步一会话，主会话核输入、处理、保存、读回和边界，通过后交下一步。沿用 19、20 系列和[现有页面操作](../../../docs/integration/case-workspace-actions.md)，不重复开发。历史验收和原主调查计数保持原范围。

- [x] R1a. [01 主验收](../../../docs/operations/evidence/incident-selection-r1a-20261229-01/README.md)通过。普通、优先、分批、手工和周期检查、最终冻结、迟到发布、当前与历史读取及下一轮 C1 取材已核。29 项隔离 PostgreSQL、132 项离线通过。旧全量合同比较仍有 20s 去期限差异，本步前后对外 OpenAPI 一致。未部署。
- [x] R1b. [02 主验收](../../../docs/operations/evidence/case-dependencies-r1b-20261229-01/README.md)通过。核已冻结调查、案外入选依赖、有效时间、撤回再恢复、晚到查询、人工改判及重审、在途收尾和历史读回。72 项隔离 PostgreSQL、63 项离线通过。迁移 139 已验新装及升级，对外接口不变。新增调度策略未开启，未部署。
- [x] R2a. [03 主验收](../../../docs/operations/evidence/evidence-qualification-r2a-20261229-01/README.md)通过。按来源角色、材料版和原范围复核分诊、诊断、案件及原题。已验经验卡混版、哈希、原件与目录、ATT&CK、风险建议和补答。112 项隔离 PostgreSQL、1 项 C1 快照、418 项离线通过。另有 4 项历史预算及旧配置回放在改前改后均失败。外部接口不变，未部署。
- [x] R2b. [04 主验收](../../../docs/operations/evidence/knowledge-memory-r2b-20261229-01/README.md)通过。复核知识文档、题级清单、记忆及可选 Hindsight。已验撤回、索引残留、错误引用、历史截止、旧案迁入和逐版读取。限已接入的服务端路径，平台管理和线上切换未验。
- [x] R3a. 05 只读对照和 06 正式写入均通过本机验收。已核对来源、成员历史、重放、并发归属、首次任务及变化记录。
  - [x] 05 [归并只读对照主验](../../../docs/operations/evidence/membership-preview-r3a-20261229-01/README.md)通过。重投与同身份异文、强弱依据、歧义、时间、不可接收目标、规则换版及只读前后差异均已核对。
  - [x] 06 [正式归属主验](../../../docs/operations/evidence/membership-write-r3a-20261229-01/README.md)通过。归属决定、成员、历史、版本、首次任务与变化同事务提交。迁移 142、并发与幂等、湖回执和投影建案范围已在本机隔离库复验，未发布。
- [x] R3b. 07 [人工归属纠正主验](../../../docs/operations/evidence/membership-review-r3b-20261229-01/README.md)通过。预览、提交和历史，双边风险、变化、非空检查和空事件停诊，旧案保留、接收判重、排除、续案及引用原题复核已在本机验收。迁移 143 未发布。既有案件期限合同差异单列。
- [x] R4a. 08 [变化接收主验](../../../docs/operations/evidence/change-receipts-r4a-20261229-01/README.md)。按可靠位置分批续读。已核重送、检查失败与占锁隔离、执行未知查回、实际选材与覆盖、事件和案件读取。本机 144 升级与新装已验，4 项既有失败单列。
- [x] R4b. 09 [首次与累计主验](../../../docs/operations/evidence/incident-initial-wait-r4b-20261229-01/README.md)。首批登记与放行、固定累计截止、强反证优先、分诊晚到与等价判断、告警仅首次分诊及迁移 145 本机通过。独立 32 项通过，4 项既有回归失败单列。
- [x] R4b. 10 [新增与在途主验](../../../docs/operations/evidence/inflight-updates-r4b-20261229-01/README.md)及[完整复验](../../../docs/operations/evidence/inflight-updates-r4b-20261229-02/README.md)。第 08 至 10 步独立业务 91 项，143、144 升级各 1 项，服务端回归 389 项通过。原 4 项失败已查证并更新测试。修正优先改判、启动前解决、分批管理变化和连续接收。146 新装与升级均已在本机验证，21 未切换。
- [x] R4b. 10 [本机联调](../../../docs/operations/evidence/inflight-updates-r4b-local-20261230-01/README.md)。平台与页面接入只读进度。两处本机库保护升级至 146，4188 与 51190 的真实页面、刷新、历史入口及访问边界已核。实站无新明细，非空验证单列。
- [x] R4b. 10 [部分调查报告](../../../docs/operations/evidence/case-partial-report-20261230-01/README.md)已在本机验收。指定案件按原轮查看已存分析、初判超时与执行未知、所需依据和限制。51190 浏览器及历史 7 轮、4188 装载和匿名拒绝、七类记录只读复核通过。未重跑调查或发布到 21。
- [x] R4c. 11 [成员和跟随](../../../docs/operations/evidence/implementation-11-29-20261230-01/README.md)已通过本机主验。整事件接收、单警隔离、排除、续案、跨案移动、原题及反馈版本、旧引用通知、未知执行止重和未扩围均已核。147 仅本机。
- [x] R4d. 12 [人工反馈](../../../docs/operations/evidence/implementation-11-29-20261230-01/README.md)。冲突整批拒绝，重放原回执，改派不误拒。无材料或分诊失败仍可人工判定。本机隔离库、平台桥和页面组件通过。
- [x] R4e. 13 [人工和自动升案](../../../docs/operations/evidence/implementation-11-29-20261230-01/README.md)。有目标、无目标、分案与原题重放、人工自动并发及异常保护本机通过。独立开关默认关，实际风险发布衔接见 27。
- [x] 14 [来源合同](../../../docs/operations/evidence/implementation-11-29-20261230-01/README.md)。原生直报和正式派生分开，触发窗、规则版和全部来源经两端合同与实际规则验证。待投递记录归 15。
- [x] 15 [平台投递](../../../docs/operations/evidence/implementation-11-29-20261230-01/README.md)。本机真实 PostgreSQL、Kafka 正常发送、显式重放与丢确认通过。已提交意图与实际消费分开，真实下游接纳交 16。
- [x] 16 [Fusion 接收](../../../docs/operations/evidence/implementation-11-29-20261230-01/README.md)。148 隔离升级、重放和新装通过。真实两端收发、超时追认、冲突、共享证据及租户隔离通过。
- [x] 17 [上下游联验](../../../docs/operations/evidence/implementation-11-29-20261230-01/README.md)。完成普通日志触发至案件和原始来源定位联验。增加独立分析状态读口，保留历史和人工结论。
- [x] 18 [列表筛选](../../../docs/operations/evidence/implementation-11-29-20261230-01/README.md)。列表与 CSV 共用过滤，旧游标、未登记资产、跨页多选和导出限额通过。
- [x] 19 [对象提取](../../../docs/operations/evidence/implementation-11-29-20261230-01/README.md)。149 的索引与原件同事务，历史无覆盖与零条有效线索可区分。
- [x] 20 [线索回查](../../../docs/operations/evidence/implementation-11-29-20261230-01/README.md)。三种详情共享只读线索能力。真实双告警写入后进程及文件路径回查通过。
- [x] 21 [已登记资产](../../../docs/operations/evidence/implementation-11-29-20261230-01/README.md)。已登记资产的双库只读映射、发现去重、原生分诊及回读通过，C2 已接线。
- [x] 22 [未登记目标](../../../docs/operations/evidence/implementation-11-29-20261230-01/README.md)。未登记目标可以按观察时间和实际服务读取已有发现。
- [x] 23 [告警知识](../../../docs/operations/evidence/implementation-11-29-20261230-01/README.md)。按告警解释缺口触发全文查询，同轮请求与真实引用分别保存。
- [x] 24 [事件知识](../../../docs/operations/evidence/implementation-11-29-20261230-01/README.md)。复用分诊有效引用，只为同事件一个组合问题补查。
- [x] 25 [案件知识](../../../docs/operations/evidence/implementation-11-29-20261230-01/README.md)。按题留存实际取材、送入与引用，混合检索按同版合并，单题显式采纳已接内部命令。
- [x] 26 [告警风险分级](../../../docs/operations/evidence/implementation-11-29-20261230-01/README.md)。新增独立风险查询，原分诊、严重度和人工优先级保留。
- [x] 27 [事件风险分级](../../../docs/operations/evidence/implementation-11-29-20261230-01/README.md)。分级与诊断回执独立触发，首案仍默认关闭。
- [x] 28 [跨事件候选](../../../docs/operations/evidence/implementation-11-29-20261230-01/README.md)。程序发现强弱关联、撤回失效候选，页面可选，未触发模型。
- [x] 29 [人工联合研判](../../../docs/operations/evidence/implementation-11-29-20261230-01/README.md)。人工提交和重复点击、两端结果、程序兜底以及业务关系保护通过。
- [x] A. [审计修复](investigation_interfaces/alert-investigation-implementation-20261229.md#114审计中影响日常办理的修复) 案件结案、协作版本、复核人及管理读取。 [主验通过](../../../docs/operations/evidence/implementation-11-29-20261230-01/README.md)。
- [x] B. 首版人工判断与概览，无模型结果时也可办理。 [主验通过](../../../docs/operations/evidence/implementation-11-29-20261230-01/README.md)。
- [x] C. 响应建议来源无效时单条失败，后续继续领取。 [主验通过](../../../docs/operations/evidence/implementation-11-29-20261230-01/README.md)。
- [x] R4. 30 [立案与准备](../../../docs/operations/evidence/implementation-30-33-20261230-01/README.md)。原入口保留，五类对象可立案，准备与正式任务分开。
- [x] R4. 31 [自动取证与共用规划](../../../docs/operations/evidence/implementation-30-33-20261230-01/README.md)。主动案自动取证后等确认，普通案沿用原目标自动规划。
- [x] R4. 32 [范围调整与成员选入](../../../docs/operations/evidence/implementation-30-33-20261230-01/README.md)。人工调整或采纳建议后按新范围重新准备。调查已开始时登记增量，单警按材料版选入。
- [x] R4. 33 [分方式启动与交付](../../../docs/operations/evidence/implementation-30-33-20261230-01/README.md)。普通案自动执行，主动案确认后启动一次。扩围自动登记增量。完整与部分报告均可读回，缺证据时不写确定结论。
- [x] R5. 34 [原题复核](../../../docs/operations/evidence/implementation-34-48-20261230-01/README.md)。原题首查、按反馈复核和人工复答分开，原有候选核验与历史保留。
- [x] R5. 35 [整案分析](../../../docs/operations/evidence/implementation-34-48-20261230-01/README.md)。同案在途轮结束后按新范围取证并派发一次，收窄后限制后续来源，过期或局部结果受保护。
- [x] R5. 36 [攻击路径](../../../docs/operations/evidence/implementation-34-48-20261230-01/README.md)。程序核通信方向，模型推测和人工确认分开存。新增活动、关系可只填理由。
- [x] R5. 37 [风险与影响](../../../docs/operations/evidence/implementation-34-48-20261230-01/README.md)。案件概览区分当前等级、本轮意见、影响与缺口。人工判断不沿用旧模型影响。
- [x] R5. 38 [原报告与证据](../../../docs/operations/evidence/implementation-34-48-20261230-01/README.md)。九项原版内容随发布保存，材料和链版本固定。
- [x] R5. 39 [人工复核版](../../../docs/operations/evidence/implementation-34-48-20261230-01/README.md)。生成独立复核版，排除断链、人工补录和旧版本保持均已核查。
- [x] R5. 40 [报告交接](../../../docs/operations/evidence/implementation-34-48-20261230-01/README.md)。平台桥接、案件查看、复核、版本下载均已接入。
- [x] R5. 41 [多人委托](../../../docs/operations/evidence/implementation-34-48-20261230-01/README.md)。同题多笔独立委托、失败单项重试和原题催办已接入。
- [x] R5. 42 [多人反馈复核](../../../docs/operations/evidence/implementation-34-48-20261230-01/README.md)。按任务修订返回核对状态，先后反馈和撤回不会误用旧版。
- [x] R5. 43 [交班与定位](../../../docs/operations/evidence/implementation-34-48-20261230-01/README.md)。交班页聚合未交与待核，可跨页查看任务及当时核对版。
- [x] R5. 44 [经验推荐](../../../docs/operations/evidence/implementation-34-48-20261230-01/README.md)。同一活动只计一次，保留重要改判和相反依据。
- [x] R5. 45 [经验发布](../../../docs/operations/evidence/implementation-34-48-20261230-01/README.md)。调查经验草稿、确认、检索、撤回已贯通至两端服务和审核页面。
- [x] R5. 核对三层响应建议结构及调查服务站点身份，按[最新范围](investigation_interfaces/flow-34-48.md)验收。见[验收记录](../../../docs/operations/evidence/implementation-34-48-20261230-01/README.md#调整后的服务端验收)。
- [ ] 46　响应来源与计划关联。按项目负责人最新范围暂缓，移出 R5 本次验收。
- [ ] 47　处置回执。按项目负责人最新范围暂缓，移出 R5 本次验收。
- [ ] 48　结果回案。按项目负责人最新范围暂缓，移出 R5 本次验收。
R6 以[统计和联验方案](investigation_interfaces/flow-49-57.md)为准，按上一步结果逐步核验，见[交付记录](../../../docs/operations/evidence/implementation-49-57-20261230-01/README.md)。

- [x] R6. 49 告警统计与首次发现、人工接手耗时。
- [x] R6. 50 事件归并、诊断和整事件升案统计。
- [x] R6. 51 调查工作、尝试、交付和结案统计。
- [x] R6. 52 模型请求、用量和时延统计。
- [x] R6. 53 知识检索、引用、经验推荐和采用统计。
- [x] R6. 54 人工操作、委托、期限和实际改判统计。
- [x] R6. 55 已核响应建议结构和时间依据。原响应执行统计按最新范围暂缓。
- [x] R6. 56 主流程联验及平台接口、页面和历史反查。
- [x] R6. 57 未参与实现者独立审计与问题复验。

### 01–57 评审后的修订

[逐步设计](investigation_interfaces/flow-close-01-06.md) · [复验](../../../docs/operations/evidence/flow-close-01-06-20261230-01/README.md)。上方原勾选仅表示先前各批局部验证。

- [x] 修订 01　35 已确认范围的再次调查与更新检查。
- [x] 修订 02　31 主动调查资产背景与已有发现。
- [x] 修订 03　25 逐题知识显式采纳和双端交互。
- [x] 修订 04　51–53 增量、模型与主动知识统计。
- [x] 修订 05　56 两端合同、受控业务链和本机部署联验。
- [x] 修订 06　57 独立结束审计及复验。

### 案情展示调整

- [x] 案情结论优先，待确认计划可直接操作，已执行计划可展开查阅。核对前端用例、构建、两个本机入口与部分交付。

### 本机事件建议与案情复核

- [x] 事件响应建议与同类接口的读取性能，连接设置、真实接口与耗时复核。
- [x] 案情页终态与填写人工判断按钮，页面与部署复验。

### 21 分诊、诊断与调查报告复核（2026-12-31）

- [x] 对齐原联调批次的接收、阶段时限、签收原因、交付标记和当前读回，保留原始回执。
- [x] 分诊与诊断。补充无判断复核信息和成员范围提示，使用隔离 PostgreSQL 与模拟模型验证超时、结果异常、无核心及正常读回，当前查询不重派。
- [x] 案件交付。校对预算、输入筛选和报告缺口，定向检查依据缺失仍部分交付，展示去重不误报。
- [x] 21 发布与新批次。核验挂载与配置、旧失败回读，验证新告警接收、归并、分诊、事件诊断、升案、报告、建议与 4177 记录，单列未通过项。

- [x] 冻结点审计。分别验证触发来源合同及正常归并、风险参数与快照、漏配旧查询和新版隔离、主动案业务字段及敏感内容检查。21 只切换涉及进程，检查消费进度和实际生效配置后进行独立新批次测试。
- [x] 1.2 配置与交付。核对现用队列、时间限制与来源文件，将本次使用的配置组装文件纳入离线安装源，按发布树核对归档、安装 SQL、配置加载及文档链接。记录 21 升级、读回、回退的操作顺序与未验范围。
- [x] 结束审计补验。核实已建轮次遇到可重试连接失败时，当前建议不把排队重试当作最终失败。独立读回任务、当前提示和指定轮次，不改重试次数或派发顺序。
- [x] 昇腾现场交接。按 95 现场部署记录、问题台账和模型复测更正手册。核对早期应用 32K、复测服务 256K 与任务预算。按站点标明预设值、必填项、配置来源、网关与知识、队列、升级及逐步测试条件。在隔离目录用交付模板新装渲染，读回站点和真实策略，检查配置重复应用及手册命令。仅验证配置及本轮 21 实测，不将 21 写成现场通过。

[1.2 直接验收及未通过项](../../../docs/operations/evidence/release-v12-20261231-01/README.md) · [昇腾配置与测试步骤](../../../docs/operations/ascend-1.2.md#checks)。21 已按新批次检查，正式报告未通过。昇腾只完成 T0，T1–T7 未执行。整个 change 未归档。

### 昇腾旧站全新安装交接

- [x] 在 1.2 主手册和离线指南标出现场重装顺序，列明专用资源、共用依赖、旧数据清退、空站门槛和验收方法。用本批临时 PostgreSQL 核对独占旧数据移除、新库空态与非目标保留，校验文档与交接入口。
- [ ] 下次现场部署时执行旧版退役、全新安装、空态检查和 T1–T7。现场回执留待执行后记录。

[本机隔离清理演练](../../../docs/operations/ascend-1.2.md#clean-install)使用两个临时 PostgreSQL 16 容器依次模拟旧站与新站。已核验旧专用卷移除、新库无旧标记、当前安装 SQL 至 161、八项业务表计数为零、独立对照卷内容不变。演练后本批容器和卷均已移除。未执行现场清理。
