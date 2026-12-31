# 告警、事件与 Case 前后端交接

**平台后端从[交接清单](docs/integration/backend-handoff-20261230/README.md)开始。** [运营指标](docs/integration/backend-handoff-20261230/statistics.md) · [BDW 边界管理](docs/integration/backend-handoff-20261230/boundary.md) · [安全助手功能场景](docs/integration/backend-handoff-20261230/assistant-functional-scenarios.md) · [接口索引](docs/integration/backend-handoff-20261230/routes.csv)。已登记、待转发、预留与拟议接口分开列示。下方分批记录的接口数量和环境仅适用于各自验收日期。

2026-12-30 · [21 归并与调查验收](docs/operations/evidence/flow-enable-21-20261230-01/README.md) · [上批发布](docs/operations/evidence/flow-release-21-20261230-01/README.md)。告警交接字段保持。平台同触发活动可合并，页面按服务端实际归属展示。案件有有效主结论时，即使报告部分交付，也要展示已保存结论、影响、待核项和缺口。

- [经验审核](docs/integration/experience-review.openapi.json)按推荐项读取 `selectable_conditions_available`。显式为假提示配置不可用，真且 `selectable_conditions` 为空表示暂无可选条件。旧响应缺字段按原列表展示。
- [独立响应建议](docs/integration/response-advice.md)按当前来源、任务状态和 `review_hint` 展示。提示非空时单列“程序复核提示”，保留失败或未知状态。不得将提示展示为模型建议或处置结果。本站新批告警、事件、案件均有模型建议。异常提示经本地替身和组件验证。

2026-12-15 · [本机 4188 案件列表](http://127.0.0.1:4188/cases) → 在办案件 → 协作与跟进 → **War Room**。[分歧复核与阶段稿](docs/operations/evidence/investigation-v2-parallel-20261215-01/README.md) · [原题办理和记忆验收](docs/operations/evidence/investigation-v2-stage-20261215-01/README.md) · [前批桌面三案复测](docs/operations/evidence/investigation-v2-desktop-audit-20261214-01/README.md) · [前批本机装配](docs/operations/evidence/investigation-v2-manual-questions-20261214-01/README.md) · [分析员指南](docs/investigation/v2-case-design.md#分析员从哪里开始) · [验收入口](docs/investigation/v2-release-acceptance.md)。

**先看案件列表。** 左卡和右卷宗分别显示案件等级、分类及当前判断。等级取 `case.severity`，与 P 优先级、事件等级分开。分类取 `case.classification`。E02 队列用 `case.current_assessment_id` 核对 `page_data.assessment`。有效人工版只读 `human_verdict`，AI 只读唯一采用结果的 `business_verdict`。缺值不从正文推断。平台补齐可空的人工判定和 `previous_assessment_id`，原生合同不变。

改判或采用 AI 后，核对保存结果再刷新列表缓存。已打开列表要查其他会话的更新，点「刷新」。同版不补读详情，选中案版本领先右侧卷宗时只补读该案。[两案同版已现场核对，换版补读由组件核对](docs/operations/evidence/investigation-v2-case-list-20261215-01/README.md)。该次只更新本机平台 API 和 4188 静态站。

**改判影响谁。** War Room 改判只更新本案的判断版本。以后同一对象出现相同活动，独立新案的普通初判和收尾可在时间、范围及材料版本都匹配时参考已采用的人工误报或恶意判断。它没有本案依据编号，不直接改新告警、事件或案件分类。[本机实测](docs/operations/evidence/investigation-v2-case-memory-20261215-01/README.md)看到原答对照了历史，不能据此说判断方向发生变化。告警人工反馈仍走[原有独立入口](docs/operations/evidence/investigation-v2-case-verdict-history-20261215-01/README.md)，改案、关闭及题下委托不会代填。

**历史告警怎样更新。** 本机[题级 Qdrant 维护](docs/operations/evidence/investigation-v2-scheduled-delivery-20261215-01/README.md)已启用，原调度器按一小时间隔在空闲时复核获准范围，核准变更后才向后续核题提供新版参考。反馈保存不立即写点，旧题包保留原版本。新增范围仍走[显式准入](deploy/local-investigation/product/history-reference/README.md#维护已交接的题级历史告警)。[管理命令](deploy/local-investigation/product/schedules/README.md#仅控制题级历史告警维护)分列最近检查、刷新尝试、下次到期。现场两次只读检查均无变化，尚未观察自然刷新。

**看来源和状态。** 标签用于定位来源。前批 6 句只引标签却标为已支持，旧判保留。本机[新版逐句检查](docs/operations/evidence/investigation-v2-large-case-20261215-02/06-c6.md)要求每句自身有有效支持。与标签并列的有效依据仍可使用，仅标签可保留待核。[首批大案](docs/operations/evidence/investigation-v2-large-case-20261215-01/README.md)调查执行未知、部分交付、无当前判断。[新批](docs/operations/evidence/investigation-v2-large-case-20261215-02/README.md)的事件 `result` 仅记录一次状态未知的尝试，诊断和当前指针为空，覆盖计数未知。人工升案后，调查初判与收尾也超时。[4188 只读实测](docs/operations/evidence/investigation-v2-large-case-20261215-02/08.md#本机读回)显示执行未知、部分交付和无结果，留有报告不等于已采用。不能从局部或既有工件推断整案完成，对外 HTTP 不变。

**56 条事件怎样回查。** [模拟回放](docs/operations/evidence/investigation-v2-parallel-20261215-01/08.md)可从事件综合点到 C1、C3 和收尾两组。短键只用于内部综合请求及原答，对外继续读取原成员字段与诊断。收尾签收完整、判断已采用仍可能显示整案部分交付。原批模拟时主动关闭了六项背景来源，另有一项保护性省略。实际站点以当轮来源回执为准。读新报告时分别核对执行、[交付完整性](docs/operations/evidence/investigation-v2-scheduled-delivery-20261215-01/08.md)、待核项和采用。合规未决或无损去重可以完整交付，必需材料未读、漏题或未分析仍属缺口。

**大案分组与覆盖范围。** 本机调查主生成上限为每轮 10 次，旧轮按原限额。分词、取材和插件内部调用不另扣这 10 次。 看报告成员数时，还要看当前判断实际覆盖哪些成员。[隔离读回](docs/operations/evidence/investigation-v2-mock-flow-20261215-01/08.md#按案核对)中一案有 40 名成员，判断只覆盖 2 名。另一案核完 156 项关系，业务上仍全部未决。某一组执行未知后，其余独立组可继续核查，依赖缺组的综合停止，不显示为已采用。查阅用 [4177 模拟专页](http://127.0.0.1:4177/simulated/investigation-v2-mock-flow-20261215-01/)，与原现场记录分开。

**从案件页查进度。** 可编辑的在办案可从顶部「提出调查问题」打开 War Room 表单。War Room 和人工任务页沿用本页入口。查看调查进度进入原轮处理过程，查看判断原轮按已采用的结果定位。只有 `running` 表示运行中，`unknown` 保留原轮和交付状态，不按读回时刻推算耗时。同标签返回保留列表筛选。跨标签按题版和任务修订定位，未验证携带筛选。[字段、读回与返回范围](openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/war-room-product.md#桌面调查的状态刷新与回看)沿用现有 API，限定对象、告警、结果的对话接口仍为 501。

**对象与证据。** 切到「按调查」不读取对象和资产。按对象查阅每批最多读取 5 个原生页，可继续加载。点击「查看匹配资产」才按对象身份和材料版读取。刷新重核详情和已加载范围。[现场读取次数](docs/operations/evidence/investigation-v2-desktop-audit-20261214-01/08.md#对象与证据)与[首批为空和换版的离线核对](docs/operations/evidence/investigation-v2-desktop-audit-20261214-01/09.md#静态站切换前的实现核对)分开验收。

**无基础题也能继续。** [本机前批案](docs/operations/evidence/investigation-v2-stage-live-20261215-01/02.md#首轮未采用时如何提问)首轮已失败且未采用，`catalog_reason=no_catalog`、`can_open=true`。从「调查概览 → 提出调查问题」只写想查的方向，默认本人跟进。人工委托在题下「交给人核实」另建，执行人需另选。只登记、回应或提交反馈均不会立即启动调查。实际点击一次原题「立即调查」后，按受理关联的轮次看进度。

**候选怎样成为正式答复。** 在原题点「复核候选答复」，核查字段、任务修订和未决事项，写明确认依据后点「确认为本题正式答复」。[前批同账号办理](docs/operations/evidence/investigation-v2-stage-live-20261215-01/02.md#本机合成案自动化演练)第 1 版候选退出，第 2 版正式答复仍未决。「此前回应」可查第 1 版，原任务保留旧题版和第 2 修订，点「查看当前原题」返回当前卡片。确认不启动新调查或替换整案判断。可到 [4177 本次续轮](http://127.0.0.1:4177/#20261214T180523557360Z)查当前题卡和确认来源。演练性质仅记在验收记录中，未代分析员签字。

**整案依据与原题分开看。** [本机收尾更新](docs/operations/evidence/investigation-v2-conclusion-20261215-01/README.md)仅涉及整案初判和收尾，沿用原页面和对外接口。已签收的逐句结果中，同一句同一方向多次引用一个编号只计一个依据，原位置和重复警示可回查。原题字段漏核、重核仍按原题协议处理。[新案首轮](docs/operations/evidence/investigation-v2-conclusion-20261215-01/09.md#新案首轮终审)已采用，仍部分交付。另一个前批案后来发生人工改判，原轮仍按当时版本查阅。

**「本题未核全」怎样查。** 展开原题的「查看进度」，先读首个停止原因。出现「同一字段有多条核查结果」时，可查原始材料、独立回应和任务反馈。点「查看本轮调查过程」打开实际核题轮，点「返回原题」恢复题卡和进度。按同一题版的 `investigation.run_id` 定位，缺轮号不跳最新轮。可见的首因来自 `stop_reason`，无法从首因推断其余缺项。整案已采用仍可能没有原题候选。[原案和旧候选实测](docs/operations/evidence/investigation-v2-stage-fix-20261215-01/02.md#原案和旧候选的桌面复验)。

**任务反馈与题级答复。** 对可办理的候选，在原题点「复核候选答复 → 任务反馈对本题的影响」，逐条核对取舍、理由和对答复的影响。「查看原反馈」按人工任务和原修订打开新页，错题错版不回退到最新版。前批[真实模型取舍](docs/operations/evidence/investigation-v2-war-room-kafka-20261214-02/README.md#从哪里核实)已在[本机 4188 只读核对](docs/operations/evidence/investigation-v2-continuity-20261214-01/README.md)，未提交正式答复。模型在该题采纳一条反馈，不代表整案采纳该陈述。

[办理查询](docs/integration/case-war-room-actions.openapi.json) `GET /api/v1/socai2/cases/{case_id}/war-room/actions` 的 `questions[].candidates[].feedback_checks[]` 只含 `task_id`、`task_revision_id`（UUID）、`revision`（正整数）、`decision`（`adopted | partial | pending | not_adopted`）、`reason` 和 `impact`（非空白原文）。旧端缺字段或新端给 `[]` 都不显示取舍段，不推定「未采纳」。已有取舍却无法核清来源的候选不开放办理。人工任务页的 `task` 只定位人工任务，其他页签的同名参数用于调查任务，跨页签不混传。[修订查询与跳转约定](openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/war-room-product.md#本机直验补充按页签区分任务号)不改变确认写入。

**明确采纳知识。** 同一候选的 `knowledge_refs[]` 列出可供复核的引用，默认不勾选。确认请求可传 `knowledge_item_ids`，不传或空列表均不新增采纳。按 `adopted_knowledge_item_ids` 回显实际采纳，已撤回条目不能新增采纳，历史确认按原回执重放。仅检索、展示和引用都不计人工采纳。

**区分两类人工材料。** 「回应此问题」只追加本题陈述，保存和仅新增回应时的周期检查都不派发。下次有效调查中，实际入包的当前版回应由模型逐条核对。[修正前原题审核](docs/operations/evidence/investigation-v2-stage-20261215-01/08.md#人工材料进入原题的证据)分别保留直接回应 `reply_checks` 与委托反馈 `feedback_checks` 的原答取舍。两者均是人工陈述。原题拒收时没有可展示的候选取舍，题级审核可在 [4177 修正前续查轮](http://127.0.0.1:4177/#20261214T164519959687Z)追溯。[修正后新案](docs/operations/evidence/investigation-v2-stage-live-20261215-01/08.md#单题协议及材料边界)已按原题版和委托修订分别核对两条取舍，外部办理合同未扩展。弹窗的「任务反馈对本题的影响」只对应「交给人核实」的委托结果。额度需留给整案时，沿用 `investigation.stop_reason` 表示原题尚未核完，不能显示为模型未采纳。

**内部生成格式不改变页面字段。** [本机新协议](docs/operations/evidence/investigation-v2-stage-fix-20261215-03/07.md#切换与验收)只给完整一题一包且有应核人工来源的新题启用。每个当版回应和有效任务修订按各自编号核一次。审核后按冻结顺序读回原有列表。页面按既有候选合同核 `feedback_checks[]`，不接收内部编号对象，不把 `reply_checks` 当任务反馈。旧候选按原版重建。

[25 条实跑](docs/operations/evidence/investigation-v2-continuity-20261214-02/08.md)中，`prior_model_execution_unknown` 表示上一步初判执行未知，原题尚未核查，无候选或正式答复。报告保留的 3 道系统分析题与该人工原题分开。整案无可采用结果时，保留空态和阶段缺口。

[本机新调查的单次窗口](docs/operations/evidence/investigation-v2-continuity-20261214-03/README.md)为 81,920，原接口字段不变。展示容量时取当轮对应阶段的冻结计量，保留旧值及缺失状态。准入预估与模型实报用量分开展示。

**仅收尾中断时。** 若显示「本题可复核，整案收尾未完成」，服务已核本题独立成功、材料有效且仅后续收尾中断。显式确认只写本题。[前批同案复查](docs/operations/evidence/investigation-v2-war-room-kafka-20261214-02/02-fix.md#本机切换与前批旧案只读复核)只预览后取消。核查记录不完整、仍在运行或已失效的候选不能办理。

**提问与跟进。** 「提出问题」可直接写「想查什么」，「建议怎么查」选填。可改选跟进人，省略时由服务取受信提出人。「从基础题选」可查看原答、范围和依据，题下「追问」会另建问题。登记本身不生成答复或任务。满足受理条件后，点「立即调查」或等周期。只记录已知情况用题下「回应此问题」，有可用候选时再复核确认。

**委托与回查。** 原题点「交给人核实」，明确事项和执行人。另一条路径「人工任务 → 去 War Room 提问」只打开同案表单。任务的「查看当前原题（关联时第 N 版）」或追问的「查看当前原题（追问时第 N 版）」定位当前题卡，历史用「前后对比 → 回看当时」。任务列表按任务与修订读反馈。改派执行人不改问题跟进人，反馈不替代答复或整案判断。

**原题证据方向。** 从「证据方向有分歧」定位当前题，再点「复核证据方向」。逐项核对原答、模型建议和保留的正反依据，选择支持、反证、仅作背景或暂不决定并写明理由。暂不决定时需选未决，写明缺口和下一步。「提交本题答复」只更新原题，完成后回看复核记录。无可用刷新来源时不提供办理选项。

**查看阶段稿。** 在 War Room 的「调查问题与来源」点「查看阶段稿」，默认读最近一份，也可选择旧稿。稿中题版和当时答复固定。没有已保存稿件时显示空态，不会现场生成或发布。

**[新增三条合同](docs/integration/case-war-room-reviews.openapi.json)。** 原生与平台共用 `W=/api/v1/socai2/cases/{case_id}/war-room`。[办理字段、拒绝和重读](openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/war-room-product.md#本批接口交接)适用于下列入口。

| 入口 | 调用与核对 |
| --- | --- |
| `GET W/direction-reviews` | 可按 `question_id` 定位。只使用同案当版选项。无可办理来源时读原因，仍可查已有复核记录 |
| `POST W/questions/{question_id}/direction-reviews` | 只提交操作键、选项、预期题版、逐项选择及题答。服务核身份、案、题、来源和题版。提交后用回执序号按题核读。结果未知不自动重发，题版变化需重选 |
| `GET W/stage-reports` | 不指定编号取最近稿。`report_id` 指定当时版本，找不到或不属本案时返回 404，不回退到最新稿 |

[本机两案](docs/operations/evidence/investigation-v2-parallel-20261215-01/02.md)只读查阅，均无已存阶段稿。新旧稿切换、办理写入和改判保护分别在模拟页面、平台转发与原生专库核对。未用实案提交分歧或采用判断。平台调查路径可用，[完整就绪检查](docs/operations/evidence/investigation-v2-parallel-20261215-01/09.md#本机装载后复核)在该批因 OpenSearch 不可达返回 503。后续[本机单独启用专属搜索依赖](docs/operations/evidence/investigation-v2-platform-search-20261215-01/09.md)后，原探针返回 200，调查接口和旧案版本保持。平台容器重建后按[恢复步骤](deploy/local-investigation/product/platform/README.md#本机平台搜索依赖)重新绑定，保留搜索专用卷。

**原办理合同。** [原生装配](docs/operations/evidence/investigation-v2-manual-questions-20261214-01/07.md#实际装配)包含 War Room 读取、办理与人工任务三份公开合同。[平台本机配置](deploy/local-investigation/product/platform/README.md#可选的人工任务写入)只将已核对的同一身份用于 E38 创建和 E40 修改。保留原令牌路径及案件范围、题版和任务行版检查。默认跟进取自受信本人。可选人员不等于有另一位真实登录用户。

**整案判断。** 「当前判断 → 修改整案判断」填写判定、正文和理由，点「保存为新判断」。有后续 AI 结果时，核对范围、依据和限制。关闭「预览采用」会保留人工判断，只有写明采用理由并点「确认采用」才会改用该结果，原判断留在历史。补充说明用「核实记录 → 补充核实情况」。前版[02 本人桌面保存一次、窄屏只读](docs/operations/evidence/investigation-war-room-review-20261213-01/02-live.md)，[05 查原库](docs/operations/evidence/investigation-war-room-review-20261213-01/05-review.md)确认旧回应留在原版，题答及分派保留，没有新调查或模型调用。

**改判前基础办理已核七笔。** [03 运行核验](docs/operations/evidence/investigation-war-room-actions-20261213-01/03-live.md#运行核验)覆盖平台、Web、同源认证和两读四写。沿[原操作合同](docs/operations/evidence/investigation-war-room-actions-20261213-01/05-contract.md#路由与类型)及[回应读写](docs/operations/evidence/investigation-war-room-actions-20261213-01/05-replies.md#路由与字段)，[02 真实登录办理](docs/operations/evidence/investigation-war-room-actions-20261213-01/02-live.md)后由[05 查原库](docs/operations/evidence/investigation-war-room-actions-20261213-01/05-live.md)。三次回应保留原话、作者、时间和原版本。新题登记、分派给本人及清空后仍未答。原题候选已确认一次，旧回应按原版可见，整案判断及任务调用均不变。桌面、窄屏和查依据通过。[原轮快速返回](openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/war-room-product.md#从判断原轮快速返回)首次未通过。[03 定向更新 Web](docs/operations/evidence/investigation-war-room-actions-20261213-01/03-return.md#实际读回)后，[02 实点](docs/operations/evidence/investigation-war-room-actions-20261213-01/02-live.md#修正版快速返回实点通过)已核无需刷新重读同案选项及回应、恢复获准入口、切案往返和刷新结果一致，零业务写入。已确认候选未重开。跨人改派、查阅及返回期间真实并发换版未验。原生、平台、前端分别通过[51 项](docs/operations/evidence/investigation-war-room-actions-20261213-01/05-replies.md#原生实施与验收)、[61 项](docs/operations/evidence/investigation-war-room-actions-20261213-01/04-bridge.md#本批平台验收)、[78 项和离线窄屏](docs/operations/evidence/investigation-war-room-actions-20261213-01/02-ui.md#联合直接验证)，保留旧合同差异。

**新增规则与原办理分列。** [仅回应不触发](docs/operations/evidence/investigation-v2-reply-memory-20261213-01/06-periodic.md)通过隔离实库检查。保存及到期均无新调查，另有有效人工任务反馈时原扫描器可正常登记。未执行下一轮。[06 项目复验](docs/operations/evidence/investigation-v2-reply-memory-20261213-01/06-project.md)已在独立库核[选材与来源](openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/task-memory.md#人工回应与各次实际输入)，模型使用替身。[05 项目复验](docs/operations/evidence/investigation-war-room-review-20261213-01/05-project.md)已核人工判断保护、旧回应归属和单文件挂载配置。[04 专用来源](docs/operations/evidence/investigation-war-room-review-20261213-01/04-bridge.md#03-配置交接)仅用于另存判断和显式采用。[04 桥接](docs/operations/evidence/investigation-war-room-review-20261213-01/04-bridge.md#定向检查与未验范围)、[02 离线页面](docs/operations/evidence/investigation-war-room-review-20261213-01/02-ui.md#直接验证)、[03 配置](docs/operations/evidence/investigation-war-room-review-20261213-01/03-prepare.md#实际核验)和[候选镜像](docs/operations/evidence/investigation-war-room-review-20261213-01/03-web.md)直接检查已过。[常驻库 137](docs/operations/evidence/investigation-war-room-review-20261213-01/05-migration.md)已核原件与指针保留。[原生 HTTP](docs/operations/evidence/investigation-war-room-review-20261213-01/05-live.md)已核同版 ORM 单文件只读挂载及原案读取。[单 dispatcher](docs/operations/evidence/investigation-war-room-review-20261213-01/07-live.md)沿原目录挂载加载同版 ORM 与回应取材，原配置和实际轮询已核。[平台及 4188 实际加载](docs/operations/evidence/investigation-war-room-review-20261213-01/03-live.md)通过，通用写仍关闭。该次办理验收时完整平台 `/health/ready` 返回 503。[本步验收](openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/implementation-plan.md#第七步人工改判回迁与本机验收)不含真实下轮取材、新 AI 到来后的人工版保护、差异对照和显式采用，均待另验。人工目录题下一步可选、立即调查或原周期受理沿既有[业务合同](openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/war-room-product.md#本版已定的人工研判与主动调查)另验。

**前批调查与只读产品验收。** [待核题关联](openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/pending-continuation.md)沿用同案的原题和旧答。[取材与核查](openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/memory-run.md)已有显式内部调用，前批续轮未完成综合。分析候选、正式答复和报告交付分别读取，执行未知或未综合不能表示核查完成。前版显式入口依赖整案完成，本机首轮 C6 超时未进入题级。当前[同轮接线](openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/task-memory.md#同轮调用合同)已在必要补查后、C6 前核题，按任务读回。

[前批用户检查](docs/operations/evidence/investigation-v2-inrun-20261213-01/07-run.md)由用户分别发起事件和调查的增量检查，已核两轮单包、四版记忆和三稿，整案交付均为 `partial`。[周期服务续核](docs/operations/evidence/investigation-v2-periodic-20261213-01/README.md#已验证的业务行为)已通过定向替身验证。[本机部署核验](openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/task-memory.md#先核本机运行版本)通过。[本机新批同案](docs/investigation/v2-case-design.md#新告警何时改变调查)已核[事件自然重诊](docs/operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#事件自然周期)及[在办调查自然续查](docs/operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#调查自然周期)，这两次检查均由调度发起。告警归入事件时仍显示原范围答复，纳入在办调查并影响原题后才暂停。[原生 HTTP](docs/operations/evidence/investigation-v2-periodic-live-20261213-01/05-read.md#人工复答后的-war-room-终态)已核四版和区间变化。[两轮 C6 整案交付](docs/operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#两轮整案交付边界)均为 `partial`，续轮比较缺本轮依据。正文质量与完整换版周期未验。

[专用历史来源](docs/operations/evidence/investigation-v2-history-local-20261213-01/06-read.md#交接和执行)已部署并按清单实读，独立库内检索 `partial`。[事后按冻结题检索](docs/operations/evidence/investigation-v2-history-local-20261213-01/06-cross-read.md)取到案外参考，未写回。自然周期案保留未查询状态。[后续跨案新批](docs/operations/evidence/investigation-v2-history-live-20261213-01/07-run.md#调查原轮)已核实际入模，交给产品时仍为候选，后续由本人确认。历史截断、整案部分交付，[严格标记检查](docs/operations/evidence/investigation-v2-history-live-20261213-01/07-run.md#严格标记扫描)未通过。

**前批 War Room 查阅版** 先读整案，采用来源与最新进展分列。原题读正式记忆，候选生成后旧答保持暂停，复核人显式确认后才显示新答。[新版整案首屏与同题对照](docs/operations/evidence/investigation-war-room-live-20261213-01/02-ui.md#直接验证)通过直接验证，[03 已更新本机 4188 Web](docs/operations/evidence/investigation-war-room-live-20261213-01/03-web.md#实际读回)。[新版真实登录、桌面与窄屏同案实点](docs/operations/evidence/investigation-war-room-live-20261213-01/02-live.md#真实浏览器核验)通过，含原题对比、历史依据、回看暂停、返回最新及图谱跳转。新版用复答后的历史位置核对暂停。原版的[首答](docs/operations/evidence/investigation-v2-periodic-live-20261213-01/02.md#首答现场核验)和[暂停现场](docs/operations/evidence/investigation-v2-periodic-live-20261213-01/02.md#暂停现场核验)单列。已采用和最近调查分属不同轮次的情况仅经组件验证。操作见[同题对照与依据](docs/investigation/v2-case-design.md#怎样对照同一题的两次答复)。

[轮次用量读回](openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/task-memory.md#轮次用量读回)沿用详情和两种卡片原字段，[前批本机 HTTP](docs/operations/evidence/investigation-v2-inrun-20261213-01/05-usage.md)与[本批续轮读回](docs/operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#同一轮次的观察与读回)分别核对。题级主分析逐次计入，插件独立，页面不另加题级次数。[前批自然周期 4177 快照](http://127.0.0.1:4177/#20261213T130229457622Z)已核原题、四版记忆和 War Room，见[冻结查阅记录](docs/operations/evidence/investigation-v2-periodic-live-20261213-01/08.md#查阅验收)。题级执行查工件原件，三稿只展示索引。暂停旧答仅作历史判断，复核人显式确认才写正式答复，阶段稿按原版读回。页面无需串联调用、选择最新轮次或补交身份。该自然周期步骤未新增公开路由、前端提交项或告警字段。[同案改判前的 4177 原 AI 版](http://127.0.0.1:4177/#20261213T152341891725Z)已另核[原轮历史引用、两题变化和确认来源](docs/operations/evidence/investigation-v2-history-live-20261213-01/08.md)。[改判后人工版](http://127.0.0.1:4177/#20261213T164925457767Z)与[原版对照实点](docs/operations/evidence/investigation-war-room-review-20261213-01/08.md)通过。两份快照分别打开「War Room → 整案判断与来源」。人工版点「查看当时采用的判断 → 查看完整原始记录」核人工判定及前版。人工版无单一模型来源轮次，调查依据时效显示「未核对」。原版点「查看采用来源的调查结果」回到原轮。4177 无并排对照和独立回应面板，回应归属查活动与目标记录，原话可从 4188 查看。人工升级事件仍可不填调查目标。

离线部署接线统一见[当前版本配置总清单](docs/operations/offline-deployment-configuration-20261129.md)：平台 Origin/bridge、调查 HTTP 监听、数据库/Redis/来源一致性、模型与任务预算及全部私密文件引用分别填写；单机站点另提供[统一生成与更新入口](deploy/offline/standalone/README.md#已有站点导入及更新统一配置)，各模块仍读取原生派生文件，现有密码和未改参数保留；10 项本地文件检查及限定独审通过，规划已完成 U3 原站点导入、更新及实际加载/连接核验，统筹限定独立验收通过。[公开验收记录](docs/operations/evidence/unified-site-config-20261129/README.md)保留本批范围；未新增模型或业务测试。

当前完整部署以 [PROGRESS](PROGRESS.md) 和 [21 手册 §12](docs/operations/investigation-manual-deployment-21-20261127.md#12-完整-main-版本发布2026-11-28)为准。2026-11-29 负责人指定直接发布并验收正式 8080；本机 8181 不再作为本批切换目标。下列日期批次中的端口、版本与“当前”仅代表当时快照，不替代本轮六组件的实际加载回执。

**2026-11-25 历史验收。** 该批调查 HTTP 与独立 Swagger 版本不同，接口数量仅适用于当时环境。[告警发布回执](docs/operations/evidence/alert-git-21-release-20261125-01/README.md)

告警本批：Q04 负责人目录、E48–E51 管理/反馈和 E54 勾选导出按已确认合同交付；无理由改派、单条标签、明确选中批量、最后成功保存及显式字段更新保持。固定 Run 的 Q27–Q29 已接平台代理；同轮 ATT&CK 随最近已发布 AI 分诊展示，新鲜度与采用资格单独返回。规则名称/ID、OCSF 源置信度、Fusion 分数和 AI 自评各保留来源及空值含义。现有 8181 业务验收复用，本次发布独立核版本、源码和接口状态，未采集正式页面业务正文。

C173 历史联调见[该批清单](docs/integration/c173-backend-handoff-20261121.md)。[五会话职责](openspec/changes/complete-socai2-investigation-chain/integration-coordination-audit-20261124.md#当前会话分工与任务对齐)保持。11-26事件反馈的正式E27/E29接线与8181独立验收已通过：列表统计来自真实成员，概览/摘要直接读取E29保存诊断与独立最近尝试；E23/E25按需历史入口保持。关系图默认视角、右侧资料和列表/摘要原生资产展示已收口，额外对象补资产逻辑已删除。[本批合同、部署及验收](docs/operations/evidence/incident-saved-diagnosis-read-20261126-01/README.md)。告警现有字段合同保持；不为测试或页面补值增加分支，具体长期规则见AGENTS.md。

11-26后续截图已收口两项8181展示：关系图对象/分组右栏明确所选类型和材料引用关系，去除空资料及重复告警列表；概览涉及资产数沿已有E30缓存及 useIncidentAssets 完整集合按asset_id去重，不用匹配边total冒充数量。两项均经实际页面独验，无HTTP合同变更。最新战术原因核查已独验：事件 derived.tactics 只汇总检测源标签，批准原组未供；一笔A原答非空但因Schema/接收角色约束不一致被拒收，同Run解析/保存一致，另确认提示冲突及标准行为角色缺口。I输出无战术字段，事件页未接AI映射；不要把告警AI attck_mappings 混入检测源字段。原生OCSF映射随后已按明确授权用于21受控单次链路，唯一副本的保存/HTTP及8181检测标签与事件计数通过，原组保持；不宣称常驻服务全局换版或AI质量通过。负责人随后明确先理解4173整页功能与样式再迁移，当前以[调查功能/测试/迁移前规划](openspec/changes/complete-socai2-investigation-chain/investigation-test-plan-20261126.md)及88项矩阵为准；主机多行为数据包保留候选，尚未生成。[本轮方案与回执](openspec/changes/complete-socai2-investigation-chain/incident-integration-acceptance-plan-20261125.md#负责人追问现有数据为何一直没有战术标签)。

2026-11-18 历史记录。21 当时部署processing-20261117-r1、完整HTTP `acceptance-http-20261117-r1`、同版Swagger及4177 r9（0.6.2）。**当时正式 API 为[18024](http://192.168.1.21:18024)，Swagger为[18080](http://192.168.1.21:18080/)，80个业务操作，无登录或Token要求，公共告警字段合同不变。** 正式aisoc仍32表521列；调查历史按授权备份清理，账号/租户/来源配置保留。[发布与核零](docs/operations/evidence/acceptance-release-20261117-01/README.md)之后，已完成[新两段完整测试](docs/operations/evidence/acceptance-fullflow-21-20261117-01/README.md)。

本批2告警/3上下文形成1事件、1Case各两轮。477份HTTP成功回执、142份累计工件、真实首轮201建案和后轮202检查及比较身份已核；[HTTP模块11组独立复核](docs/operations/evidence/acceptance-fullflow-21-20261117-01/independent-http-review.json)通过。8次模型均stop，4项自动引用问题和1项人工比较正文问题仍保留，两轮Case均accepted/uncertain/partial。质量问题不阻断合法下游，程序通过不代表模型质量通过。

[统一设计§12](openspec/changes/schedule-streaming-investigation-updates/test-service-and-4177-http-20261115.md#12-测试模块与调查工作台统一需求2026-11-17)的工作台任务1/2已发布：[4177](http://127.0.0.1:4177/viewer/)默认Case，事件/告警各自列表；Case及事件按实际轮次查看，告警显示单次分诊。Case“进程活动及后续外联调查”首轮冻结1条、后轮2条，上游沿用/新增、HTTP接入、C3具体领域、C4查询、C6原答及问题均可查。[实际浏览器](docs/operations/evidence/acceptance-fullflow-21-20261117-01/viewer-browser-01.json)与[代理读回](docs/operations/evidence/acceptance-fullflow-21-20261117-01/viewer-http-verification.json)通过。后台tenant/来源关联保存，8份模型输入无控制身份。

[统一材料及Docker入口](tools/testdata/ACCEPTANCE.md)3a–3d已完成并用于本批：首段检查通过后显式append，同一Case续跑，程序按保存ID去重汇总并生成[输入/Schema/原答报告](docs/operations/evidence/acceptance-fullflow-21-20261117-01/results/report-01/report.md)。[测试模块10组限定独审](docs/operations/evidence/acceptance-fullflow-21-20261117-01/independent-test-review.json)通过；未新增业务路由/告警DTO。4b[来源识别子步](docs/operations/evidence/workbench-test-source-20261117-01/README.md)随后完成本机验证与限定独审：新来源配置以lyc开头，页面通过现有HTTP按所选Run冻结来源识别，全量/部分测试分别标识，无需先发布账本；后台来源/tenant保留，20项A/I/C3/Deep/C6消息检查无注入的控制标记。[报告指定主体/Run跳转](docs/operations/evidence/workbench-deeplink-20261117-01/README.md)随后通过本机验收与限定复核：report/session可选独立展示配置，Case首轮/后轮精确打开，缺失或错环境不回落latest；原HTTP合同不变。4b现已按负责人要求[发布21并读回](docs/operations/evidence/workbench-4b-release-20261117-01/README.md)：新页面、配置和验收工具已上线，辅助账本保持。[最终报告](docs/operations/evidence/workbench-4b-release-20261117-01/report-02/report.md)可直接打开同Case两轮，实际4177核冻结1/2、紫色逐轮来源、刷新/重载及错误目标不回latest。旧来源telemetry-channel-02显式兼容，新来源默认lyc；本批0新业务写/模型，[测试模块最终限定独审](docs/operations/evidence/test-workbench-4b-release-20261117-01/independent-release-review-01.json)7组通过、无未关闭发现。D5a现已完成[11-18本机有效Deep答案存取及独立复核](docs/operations/evidence/deep-unit-continuation-d5a-20261118-01/README.md)：C3/Deep两次受控回放、真实C6一次，17步骤52工件及1Result经70次ASGI GET逐值读取；独立另70 GET通过。仅本机隔离库，正式HTTP合同及21/4177服务未改，不把ASGI或本机静态新增视作实际页面异常验收。[D5b第一步](docs/operations/evidence/c6-unit-continuation-d5b-20261118-01/README.md)随后完成C6截断接收/保存：两条本机代表、142 GET与90项直接检查通过，6次模型回放/0真实生成。新增C6 stage_delivery和有版本retained_output经既有工件接口读回；完整Delivery与部分字段分开，缺核心为null/unavailable，缺成员不借前序正文。静态55→57。[D5b第二步](docs/operations/evidence/c6-adoption-comparison-d5b-20261118-01/README.md)已用21正式库的独立测试租户完成三轮受控链、71+211次ASGI GET及采用HTTP：R3保留失败R2身份、comparison_result_id=null，R2有效片段进入R3 C3/C6；人工较新判断和过期token保护通过。新增previous_analysis_material冻结副本走现有工件读取，公开合同不变；本机静态58→59，代码未部署、实际4177异常展示未验，独立存取复核通过，另215 GET及19表只读核准。[D5c局部依赖](docs/operations/evidence/local-dependency-d5c-20261118-01/README.md)现已在21独立租户完成：已知可选失败后初答/Deep进入C6，graph_snapshot失败回执与graph_artifact_id=null的Result沿现有工件/结果接口读回；C1硬失败保留任务错误，无Run。当前代码还修复本机完成时间早于数据库起点时的自动收尾，原时间/失败原因保持。3task/1Run、19步骤53工件，主27+1/独立51+1 ASGI GET通过，本机静态59→61；公开DTO/告警合同不变，未部署或验实际4177。[D5c第二步](docs/operations/evidence/transport-continuation-d5c-20261118-01/README.md)随后完成调用中断/unknown：严格本地结束回执、原件和完整查询行沿既有工件接口读回；C6候选保留但unknown无Result且不可采用/比较，C6无正文明确系统兜底，N=1下一任务完成。主72/独立137 ASGI GET、静态61→65，原失败保留；公开DTO不变且未部署。[D6本轮候选展示](docs/operations/evidence/http-viewer-d6-20261118-01/README.md)已通过21已存四代表的117次真实TCP GET与浏览器：当前Run局部目录/原件失败保留成功内容、可GET重试；stage_delivery展示缺项，unknown经C6回执引用完整报告且不当作Result。42 JS/15 HTTP及限定独审通过；本批422页长错配与临时连接池超限已修验，0新任务/模型。随后[D6正式发布](docs/operations/evidence/workbench-d6-release-20261118-01/README.md)将工作台更新为0.6.2/r9，四异常代表117 GET/14浏览器检查通过，恢复日常后的13 GET与首轮/后轮冻结1/2输入通过。临时API只换测试context，按负责人要求沿用正式连接池及入口；三个临时服务已停止，日常上游/tenant/账本及核心保持。D5写侧新改动未随本次工作台发布替换核心；D6完整覆盖及change结束审计仍待。旧失败与原答保留离线，清理前记录见[历史快照](docs/handoff/history/2026-11-17-acceptance-release/FRONTEND_BACKEND_HANDOFF.md)。

| 接入事项 | 当前入口 |
| --- | --- |
| 当前工作安排 | [工作清单、责任及依赖](openspec/changes/complete-socai2-investigation-chain/tasks.md#当前范围与顺序)：湖3a–3f及4a–4c限定步骤已验，5a取证工具[接线/查询验证设计](openspec/changes/complete-socai2-investigation-chain/lake-evidence-tools-design-20261119.md)进行中；已全量下载ES目标类JSON并完成本机校验；[结构扫描/报告读回](docs/operations/evidence/json-structure-design-5a-20261119-01/README.md)及6项合成检查通过，partial/数组与字段/查询方案已补，11-20负责人提供11类分布后，已[每类下载一条完整JSON并生成实际值审阅页](docs/operations/evidence/class-samples-tool-design-5a-20261120-01/README.md)；按最新要求已完成[实际值与字段需求/当前映射对照](docs/operations/evidence/sample-field-mapping-5a-20261120-01/README.md)，原件未变且报告保存读回；已增加直接显示原值、分开存储/取证环节的简明页；随后完成[5001单条精确湖查询与实际保存说明](docs/operations/evidence/class5001-storage-review-20261120-01/README.md)，负责人确认UID诊断后，已按授权[清理原目标测试湖旧记录并重入22580条历史消息](docs/operations/evidence/history-lake-reload-20261120-01/README.md)，同库整批及5001原UID/完整原文读回通过；旧查空保留，最新说明页沿新回执读取。设备资料由资产库提供；本轮[名称/主机名投影修正](docs/operations/evidence/device-name-mapping-5a-20261120-01/README.md)已在本机通过25项检查和同一5001实存快照前后保存读回，资产UID匹配合同仍待，未发布。当前发现类材料、哈希兼容、账号角色和partial规则差异已登记；本轮已获准每类读取1–2条，[11类各1条语义分析与23组自动映射预演](docs/operations/evidence/sample-semantics-5a-20261120-01/README.md)完成；[中文主机名查询及工具入口](docs/operations/evidence/unicode-hostname-query-5a-20261120-01/README.md)已通过40项定向检查和41项实际断言，同一已存5001经候选TCP查询命中并完整读回，旧冻结及告警字段不变。4001按负责人说明及同条实际样本定位为网络审计/访问控制记录；正常连接覆盖未证实。本轮已按11类实际行为、调查问题及映射缺口完善设计并复核当前投影；最新方向为共用配置解析与描述模块：按class_uid等配置提取结构化事实并套用条件描述模板，多类工具能力复用同一执行器；先共用模块/多类配置，再统一接线与适用汇总；该实现按最新要求顺延，先补S1–S5交接字段；当前运行文案仍旧，正式服务未发布。全局metadata.uid、无更新合同保持；对方直写与接口迁移、字段及各change收口分别推进 |
| 11-19 独立接入审计 | [审计、双方沟通清单及推进顺序](openspec/changes/complete-socai2-investigation-chain/independent-integration-audit-20261119.md)：消息信封/分类、全量落湖、桥接旧鉴权、19个未接入口及19个退役代理、字段缺口；已按21现场85个SpiritHub入口校准，提供同版Swagger/请求响应Schema。对方直写指定Kafka、我方全量落湖；未改变已发布合同 |
| 日志湖取数 | 21 已上线湖表 005 和两个读取接口。表结构为 62 列，包含 14 个公共列及 48 个旧列映射。正式湖查询与 ClickHouse 读回一致，产品查询及原文跳转见本版合同。中文主机名的规则及早期验证沿原回执查阅。[表结构设计](openspec/changes/complete-socai2-investigation-chain/clickhouse-lake-design-20261119.md) · [湖查询接口验证](docs/operations/evidence/lake-query-3f-20261119-01/README.md) · [主机名 Schema](docs/operations/evidence/unicode-hostname-query-5a-20261120-01/selector-openapi.json) · [正式读回](docs/operations/evidence/c173-bounded-json-20261121-01/README.md) |
| 已有告警接收与完整材料 | [4b接收回执](docs/operations/evidence/lake-alert-receive-4b-20261119-03/README.md)、[4c持久交付回执](docs/operations/evidence/lake-alert-delivery-4c-20261119-01/README.md)及[配置/读取合同](deploy/aisoc21/lake-alert-receive-4b/README.md)：同批湖经持久登记、独立PG首次接收、数据库证明后确认及实际HTTP读回；全局metadata.uid、同文幂等、异文待核，失败/unknown阻断后项。明确is_alert=true时，可按显式initial_activity_ids接收Unknown/Create/Other，原活动值不改。原外部告警字段/路径不变，完整正文与lake_ref在既有ContentView中；初诊任务status=accepted，无分析attempt/Run，未执行模型。内部交付尝试另存131，不与初诊执行混同；正式服务尚未发布 |
| 字段业务完整性（当前优先） | S1创建读取、S2独立意见及S3人工管理已通过候选真实隔离PG/TCP；[S3操作合同及同版OpenAPI](docs/integration/subject-risk-fields-s3-20261120.md)、[回执/限定独立复核](docs/operations/evidence/subject-risk-s3-20261120-01/README.md)。人工等级/优先级及撤销覆盖、版本幂等、批量原子性和后轮保护已接线；Case等级null拒绝，Incident null恢复必须带理由。`risk.current`与`latest_opinion`分开，系统建议不覆盖人工优先级，旧行GET不初始化。告警合同及候选82操作保持，正式18024/18080未更新，0真实模型。[S4页面候选](docs/integration/subject-risk-pages-s4-20261120.md)已完成直接验收及限定独审，旧记录保持（[回执](docs/operations/evidence/subject-risk-s4-20261120-01/README.md)）。负责人确认告警/事件/调查采用当前设计，下一步[现有HTTP接真实数据并新选真实告警跑一轮](openspec/changes/complete-socai2-investigation-chain/http-real-data-connection-20261120.md)；[S5任务时间/当前步骤](docs/operations/evidence/analysis-task-times-s5-20261120-01/README.md)已通过候选PG/Redis/TCP、两页四阶段及限定独审；133未发布；[S6文件日志](docs/operations/evidence/analysis-file-logs-s6-20261120-01/README.md)已通过独立Redis失败、任务/尝试落库关联及限定独审，0Run/模型，不新增脱敏专项。[SF05建议展示](docs/operations/evidence/recommendation-display-sf05-20261120-01/README.md)已通过候选页面/真实读取及限定独审，[SF06采用Result的依据/原范围/未决项](docs/operations/evidence/assessment-basis-sf06-20261120-01/README.md)也已通过限定验收；[人工版本/工件来源HTTP链](docs/operations/evidence/assessment-source-http-sf06-20261120-01/README.md)已候选存取/页面验证，[业务判定](docs/operations/evidence/subject-business-verdict-sf04-20261120-01/README.md)已候选验证。告警取数与跳转参数已通过候选 PG/TCP 验收。S7 真实模型整链在最终验收 |
| HTTP接口、字段、示例、错误 | [21 Swagger](http://192.168.1.21:18080/)、[同版OpenAPI](http://192.168.1.21:18080/handoff/openapi.json)、[本轮合同](deploy/aisoc21/acceptance-release-20261117-01/contract/openapi.json) |
| 完整部署配置 | [完整核心release](deploy/aisoc21/acceptance-release-20261117-01/release.json)、[当前4177 D6/r9配置](deploy/investigation-test/releases/workbench-d6-20261118-01/release.json)、[仍沿4b的验收工具配置](deploy/investigation-test/releases/workbench-4b-20261117-01/release.json)、[HTTP profile](deploy/aisoc21/acceptance-release-20261117-01/http-profile.json)、[部署步骤](deploy/http-service/README.md) |
| 任务及执行读取 | [统一分析记录](docs/integration/run-directory-http.md)、[任务列表/详情](docs/integration/analysis-tasks-http.md)、[步骤/工件完整分页](docs/integration/run-records-http.md) |
| 受理及Case关系 | [异步提交](docs/integration/analysis-submission-http.md)、[Case首轮](docs/integration/case-initial-http.md)、[分配与关联查询](docs/integration/case-allocation-http.md) |
| 真实执行展示 | [4177](http://127.0.0.1:4177/viewer/)，经SSH隧道访问21，只读业务HTTP与测试账本；来源标识按本轮冻结告警识别，报告指定Run直达，紫色测试标识不进入分析模型 |
| 配置及字段合同 | [配置索引](docs/operations/configuration.md)、[数据库当前入口](deploy/database/CURRENT.md)、[页面字段/跳转](deliverables/investigation-validation-20261106/frontend-data-navigation-contract.md) |

告警入站后自动登记首次分诊，事件诊断及Case首轮/更新经唯一联合调度器执行。HTTP受理返回task时Run可为空，沿task→attempt→Run→steps/artifacts完整分页和返回的content_url读取；建案不再调用旧E11/E13，旧手动告警E36已退役。查询不会启动分析。Case更新用正式check/rerun语义，不能以重新建案替代。

D1–D4c改变模型业务视图及异常材料接线，公开告警字段和租户/来源关联保持。新C1的incident.analysis_material冻结原I主体、Run和来源工件；读取不得用latest替换。Result.source_answer是对话回答来源，null合法；C6原答通过实际Run、模型步骤与Result.delivery的来源查阅。执行状态、交付完整性、待复核、采用状态及质量分别解释。

预算保持窗口65536，A/I/Deep输出8192、C3/C6输出16384，I4h/Case6h与7天窗口不变。早期「新02」增量仅验证显式 HTTP check。[本机 V2 新批](docs/operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#调查自然周期)另验了事件与调查两层自然触发，适用范围限于本机该批。厂商/UEBA/graph等未配置来源仍显示真实未查或失败原因。完整当前状态见[PROGRESS](PROGRESS.md)，之前候选端口及逐批验证细节保存在[本轮更新前快照](docs/handoff/history/2026-11-16-release-r4/FRONTEND_BACKEND_HANDOFF.md)。

推荐调用关系：`产品前端 → 业务后端 → 调查HTTP API`。资产库存及人员目录由业务后端维护；owner_id/assignee_id必须是同租户有效用户UUID。基础连接、tenant和actor来自显式服务配置，模型输入不包含后台tenant_uid；原始告警及关联仍保存。

### 按业务调用

以下表格只保留原71操作交接基线供历史追溯，不是当前调用步骤。E11/E13/E36在当前版本均已退役，建案/首轮使用[当前指南](docs/integration/case-initial-http.md)，后续检查和再次调查使用[异步提交指南](docs/integration/analysis-submission-http.md)。路径省略`/api/v1/socai2`；参数和返回以18080当前80操作合同为准。

| 类别 | 功能和调用顺序 | 返回结果与注意点 |
| --- | --- | --- |
| 告警读取 | E26 `GET /alerts` → E28 `GET /alerts/{alert_id}` → E22 `GET /alerts/{alert_id}/analysis`；E24 读指定 Run，E32/E33 读步骤/工件 | 分开读取告警事实、当前有效分诊和历史尝试；材料正文用 E31 |
| 告警分析（历史同步入口；当前已退役） | E36 `POST /alerts/{alert_id}/analyze` | 仅记录旧流程；当前由入站登记自动任务，不调用此路径 |
| 事件读取/分析 | E27 列表 → E29 详情 → E23 诊断目录 → E25 指定 Run；E37 `POST /incidents/{incident_id}/diagnose` | 事件成员/对象等用 E30 分区读取；归并关系不等于攻击因果 |
| 创建调查 | E01 `POST /cases`，传标题、`operation_key` 和所选 `alert_ids/incident_ids` → E03 详情、E12 Run | 返回 Case、范围版本和 `pending_run_id`；创建本身不启动调查 |
| 启动/读取调查 | E13 `POST /cases/{case_id}/runs/{run_id}/start`，带 `operation_key/expected_scope_revision` → E12 Run → E14 正式结果 | start 会等待本次执行返回；连接超时或未知先查原 Run，不换 key 重跑。结果包含结论、发现、未解决问题及建议 |
| 再次调查 | E11 `POST /cases/{case_id}/baseline/prepare` → E13 start | 显式准备并启动；人工任务保存、重开 Case 均不自动启动 |
| 自由提问、目录题、追问 | `GET /cases/{case_id}/war-room/actions` → `POST /cases/{case_id}/war-room/questions` → 按记忆序号读回 | 传 `operation_key, proposition`，可选 `next_step, assignee_id`。目录定位 `option_id` 与追问定位 `parent_question_id, expected_parent_version` 互斥。均不传则是独立题。新回执的 `assignment_sequence` 紧随 `sequence`，分别核登记和首次分派。旧键无分派序号时不补写。[原生合同](openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/war-room-product.md#本轮原生合同与直接验收) |
| 人工任务 | E38 创建 → E39/E41 读取 → E40 `PUT /cases/{case_id}/tasks/{task_id}` 完整修订 → E42/E43 读历史 | 创建核案件范围版。由原题显式委托时传 `origin_question_id, expected_question_version` 与执行人，不能混用整案结果或发现。原题版按 `origin_question_version` 读回。修订核任务行版，不覆盖来源。完成须填写结果正文及适用范围。普通任务可不关联问题。[任务合同](docs/operations/evidence/investigation-v2-manual-questions-20261214-01/05.md#委托反馈及原题版本) |
| 告警人工判定 | E28读版本 → E48单条或E49批量提交 → E28/E30读回 | 判定及理由追加保存，误报/正常关闭，已关闭改真实威胁/需跟进恢复处理中；模型分诊保留 |
| 告警管理 | E50单条或E51批量 → E28/E30读回 | 负责人、标签、状态；人工关闭必填reason，不覆盖原判定 |
| 事件管理 | E52单条或E53批量 → E29/E30读回 | 负责人、状态、标签、人工严重度；解决和等级覆盖需理由，不改变成员等级 |
| 调查基本管理 | E44 `GET /cases/{case_id}/management` → E45 `PATCH` 同路径 → E03/E44 读回 | 可改标题、说明、负责人、严重度、标签、处理状态；只更新显式提交字段 |
| 关闭/重开 | E44 读条件和版本 → E46 `POST /cases/{case_id}/close` 或 E47 `POST /cases/{case_id}/reopen` → E17 读活动 | running/unknown 阻止关闭；未完任务要求明确确认及理由。重开恢复处理中，不重派调查 |
| 采用已有调查结果 | E63预览→E21提交operation_key/expected_review_token/reason及必要未完工作确认→E03/E64/E17读回 | 新增判断并保留旧版本；原Result、任务/Run及处理状态保持。[调用指南](docs/integration/result-adoption-http.md) |

调查没查清的内容直接写在调查结论里，例如“尚未确认这次登录是否由本人操作”。需要找人确认时，用户再建“联系本人核实登录”的任务；不会自动把每个疑问变成待办。

告警涉及设备时，调查服务到业务后端维护的现有资产库存中查找，找到就返回设备信息和标签，没找到返回空列表。查询路径是 `GET /alerts/{alert_id}/records/assets`（加上前述业务前缀），事件用 `GET /incidents/{incident_id}/records/assets`。文档编号E30只是方便查找同一个分区读取接口；`assets`填在路径最后，不是新增服务、数据表或查询参数。资产创建和标签维护由业务后端负责。

案件候选E66已发布本机和21并各11次GET读回：按当前成员或指定真实告警/对象查一层候选，返回匹配原件、时间范围和归属；明确加入复用E08。规则、字段和错误见[候选查询指南](docs/integration/case-exploration-http.md)。[E67–E69保存恢复](docs/integration/case-exploration-save-http.md)已实现并发布：读取底图、保存、恢复，固定原图/展开/画布，版本冲突409，不改变成员和Run。本机27次功能验证及两端各6GET读回通过；21本轮仅只读，未实测生产保存写入。

案件故事E65只读查询已发布本机和21并读回：`GET /cases/{case_id}/story`支持搜索、告警等级筛选和游标分页，返回原告警、调查及人工完成修订。字段、跳转及错误见[故事查询指南](docs/integration/case-story-http.md)。AI对话继续暂缓。

2026-11-27 本机 Case 单页迁移（资料页保存来源阅读已补齐，聚合缺口仍待）：案件故事整页已独验；调查历史新增 Case 范围目录和精确 Run 定位两条普通 GET，前端已挂载卡片目录和固定轮入口，原 E10/R1/已有 POST/告警合同保持。原SSH转发已恢复，另存恢复后HTTP/PG读回与8181功能独验，卡片、原轮及返回已通过；新反馈的读取慢已完成一次只读定位，重复来源/范围读取与父Case串行仍待修正，未发布21。字段、范围和后续验收见[调查历史本步回执](docs/operations/evidence/case-history-migration-20261126-01/README.md)。 案件关系图 G1 随后完成本机 E67/E69 两 GET 接线及8181独验：原生来源/材料同源，默认读图不再走旧对象接口，三栏及窄容器折行、圆形图、选择和按需材料通过；已有接口/告警合同保持。[G1回执](docs/operations/evidence/case-graph-migration-20261127-01/README.md)。探索与保存未接入，本机只读服务不能冒充可写来源。案件资料随后完成只读单页迁移与独验：新增原生info-summary/平台Q36，仅供当前材料对象、源标签计数、活动范围及同目录Run数；E03保持。64875/28085和8181均已加载本机候选，统筹同源HTTP/PG及页面核对通过。[资料页回执](docs/operations/evidence/case-info-migration-20261127-01/README.md)。资料复核随后补齐原位依据/未决、原范围/状态/引用及有据定级，20项普通8181直接检查通过；跨轮覆盖/材料聚合和调查类别仍缺。按负责人明确授权，21核心计量修正及同案一笔新调查另批完成，模型Result已保存并自动采用，8181新判断及4177原轮输入/输出/原答经独验一致；整体仍partial，引用与材料限制保留，正文质量未检查。[重试独验](docs/operations/evidence/case-capacity-live-retry-20261127-01/README.md)。管理/手工采用真实写入、对象证据、概览、固定Run正文及历史提速仍未验完；十个子页按字段和接口逐项对照4173，不以通用404文案代替错误定位。

[E70告警相似历史复核](docs/integration/alert-review-http.md)已发布：默认按当前告警发生时间回看30天，返回最近候选及对象/战术来源；用户核对后才用E48/E49反馈。23次本机功能GET通过，正式本机8GET命中3条，21既有记录5GET为空候选，均无业务写入或模型调用。同主机最近7条已由[E71](docs/integration/alert-host-http.md)提供，匹配不要求战术相同。

### 请求、版本和错误

内部默认可信，调用不需要登录、Token或角色校验；JSON请求使用 `Content-Type: application/json`。租户及记录操作人由服务配置提供。下例只示范 Case 管理；替换 Case ID、当前版本和本次操作 UUID 后调用：

```http
PATCH /api/v1/socai2/cases/{case_id}/management
Content-Type: application/json

{
  "operation_key": "00000000-0000-4000-8000-000000000901",
  "expected_row_version": 3,
  "title": "核实异常登录",
  "handling_status": "in_progress"
}
```

成功返回 `{"case": <保存后的完整 CaseView>, "changed": true或false}`；从 `case.row_version` 取得下次管理写入的版本。省略字段保持原值；`description/owner_id=null` 清空，`tags=[]` 清空标签。S3候选的等级修改须带`severity_reason`且拒绝`severity=null`，详见[当前等级管理合同](docs/integration/subject-risk-fields-s3-20261120.md)；旧部署的null行为不能套用候选。其他接口的请求结构不同，不能把此版本参数套用所有接口。

- `operation_key`：每次逻辑写入一个 UUID，同一意图重试沿用；改变输入后使用新 key。
- `409`：版本冲突、运行阻塞或状态不允许等；保留用户输入，读取最新对象后按 `detail` 处理。不要直接无限重试。
- `404`：对象不存在或不属于指定父主体；检查 Case/Run/材料之间的真实 ID 关系。
- `422`：参数/枚举/必填项不合法；`detail` 可能是字段错误数组，也可能是业务错误字符串。
- `501`：E19助手提问、E20保存回答尚未实现，按负责人2026-11-13要求暂缓；E21采用已有基础调查结果已实现。
- `503` 或执行请求超时：先读取原 Run；服务错误 `detail` 可能为对象，不能假定统一是字符串。
- E02/E26/E27现支持筛选、排序、分页；告警时间按event_time，事件至少一条成员告警在窗口内，Case按business_updated_at。带时区时间前闭后开；缺值始终排序在后。告警/事件filtered_total是筛选数，total/overall_stats是整体；Case total是筛选数、metrics是整体。新条件用next_cursor续页，改条件清空；旧无新增条件的before_id保留，不能混用。完整参数见[列表用法](deliverables/investigation-validation-20261106/http-handoff/README.md#列表查询怎么用)。

告警/事件写入的参数、批量选择、完整返回及错误见[后端测试指南](docs/integration/backend-test-guide.md#告警人工判定与告警事件管理)。

“已实现”只描述接口业务是否存在；当前未完成的问答及真实响应等见[接口实施计划](docs/investigation/http-implementation-plan-20261112.md)。真实模型结论质量仍未整体验收通过；页面修改不在这次后端交接范围。

后续按功能流程推进，必要读写接线与配置随功能处理。告警相关的前后端字段合同保持稳定；字段名、类型、含义、关联和接口返回确需调整时先列明影响并确认。下表保留已核验的运行配置，配置当前值不构成后续功能开发的权限前置。

本项[分诊后历史知识同步](openspec/changes/archive/2026-11-12-sync-saved-alert-knowledge/validation.md)已完成本地直接流程、独审及 21 r5 发布读回；采用原 Run trace／工件读取表达同步状态，不新增告警 DTO 字段。历史卡片及同步字段见[知识交接](docs/investigation/historical-alert-knowledge-handoff.md)。

本轮D6交接范围以[完整change范围核对](openspec/changes/schedule-streaming-investigation-updates/closeout-scope-20261118.md)为准：普通H更新/上一轮比较、任务/Run/结果及HTTP/4177读取属于本期；人工定向分析、手动全案综合、知识后台异步维护[后置且未实施](openspec/changes/schedule-streaming-investigation-updates/deferred-scope.md)。工作台独立发布不代表最新写侧同步交付；当前未归档；[独立结构及关键接线审计](openspec/changes/schedule-streaming-investigation-updates/audit.md)已完成，限定结论不新增业务验收。

2026-11-20产品采用范围已对齐：[125项功能逐项现行HTTP/存取映射](docs/integration/product-api-data-requirements-20261114.md#7-125项逐项归属)及[结构清单](docs/integration/product-api-data-requirements-20261114.coverage.json)是本轮接入入口。稳定F编号保留；请求/返回Schema、端口和来源表可逐项追到，旧71操作包仅作历史参考。115项非整行暂缓功能已定位76个操作，不等于产品全部接好；风险132及任务时间133仍属未发布候选；S6文件日志候选已验；SF05候选建议展示已验，4173 Alert实时服务入口不在本步完成范围；SF06人工版本/工件来源已补task_id/run_id并候选验证；SF04已验证候选保存和返回。取数及跳转参数已通过候选验收。业务后端供给接口和最终版本联验见下节。正式80操作、候选82操作及同路径字段差异须按部署版本选择，不用候选字段宣称正式已支持。

### 本期产品取数与跳转

**案件详情开发分支**　`codex/case-workspace-advice` 保留七项一级入口。本机可看[问题与协作](http://127.0.0.1:51190/cases/493003aa-c91e-4055-96ad-32f88005fbb7/war-room)，未发布到 21。原定位链接继续按指定版本读取，点主导航回到对应栏目起点。已打开的固定报告保留当前结果。详见[交互说明](openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/case-workspace-and-advice.md#案件详情第三轮)和[本机验收](docs/operations/evidence/case-detail-flow-20261229-01/README.md)。案件页头及 War Room 标题旁的操作统一高度，正文链接保持紧凑。[操作与证据复查](docs/operations/evidence/case-detail-actions-20261229-01/README.md)为前次记录。

[案件管理与协作接口取舍](docs/integration/case-workspace-actions.md) · [本机办理路径](./docs/operations/evidence/case-workspace-actions-20261229-01/README.md)。先看当前判断，材料充分时按既有条件直接结案。只在有疑点时进入 War Room。列表侧栏和详情页头使用同一份「管理案件」表单，资料、案件分类、结案或重开共用入口。案件状态、问题答复、整案判断、攻击链复核和响应计划各有保存对象，未增加通用审核。 [案件分类更新](docs/operations/evidence/case-classification-20261229-01/README.md)移除案件资料、列表与导出中的 `due_at`，PATCH 不再接受该字段，任务期限保留。

| 案件内入口 | 地址与取数 |
| --- | --- |
| 概览 | `case-info` 按当前采用判断读取建议。正文先展示结论、覆盖及变动，依据、采用记录及管理字段可展开。复核、修改整案判断、此前版本及补充说明都在概览办理。补充说明按判断版本保存，不修改结论 |
| 时间线 | 以 `event_time` 排列告警，关联事件核对 `kind` 和 `facts.id` 后取 `derived.first_activity_at`、`last_activity_at`。未知时间单列。可读告警按成员及原件 ID 成对确认后取账号、两端、动作和结果，按发生时间先读 12 份材料，手动加载后续。事件独立每 12 个加载。点告警进入本案对应证据 |
| 攻击链路 | `attack` 读当前或指定版。节点、关系与证据一一对应，`scene=relations` 沿用对象图。详见[攻击链路合同](docs/integration/case-attack-chain.md) |
| 告警与证据 | `alerts` 与 `evidence` 共用成员、对象、证据页，支持 `?alert=<alert_id>` 和 `evidenceView=runs`。自动目录以每份已登记原件为一条，`object_keys` 取同租户、同告警和同材料版本的冻结对象，按键去重，超过 50 个标明部分可用。页面按成员、材料版本和对象键核实直接关联。仅有原件引用时可从对应来源打开原件，不据此判定对象。按 `source_refs[].id` 查原版，多个 JSON Pointer 共用抽屉。分页明确已读范围，其余条目仍能查阅。无手工上传入口。[03 服务端本机复验](docs/operations/evidence/evidence-qualification-r2a-20261229-01/README.md)已核手工目录每项的原件与对象绑定。案件取材时按项核对历史判断所用材料版。风险建议因引用越界被拒时，页面沿用当前有效等级，原答留作回查。外部合同未变，未在 21 发布。[本机核查](docs/operations/evidence/case-kafka-ocsf-20261229-01/README.md) |
| 问题与协作 | `war-room` 统一登记新问题。指定跟进人只更新本题归属，委托核实创建任务。按 `handover.followup_question_ids` 筛选需跟进问题，列表「有未完任务」统计案件。题下按同案 `origin_question_id` 和关联时版本显示委托、反馈。未匹配的任务在同页另列。普通点击就地读版本或编辑，评论、附件仍属全案。保留 `tasks?task=…&revision=…` 的人工任务定位和 `comments` 直达。其他页面的 `task` 指分析任务 |
| 调查报告 | `investigations?view=report` 优先保留从调查记录明确选取的轮次和结果。没有明确选择时只自动打开可唯一核对的采用来源，其他情况选取轮次。报告里的活动回到同一结果的原版。「查看阶段稿」按案打开，不切换报告。历史提议只在明确查看时取关联响应记录，案件报告不提供审批或执行。部分交付或中断的全案调查按[部分报告合同](docs/integration/case-partial-report.openapi.json)读取本案本轮，超时及执行未知分别说明。没有正式结果时保留 `run`，不添加 `result`。查看中断详情与[本机验收](docs/operations/evidence/case-partial-report-20261230-01/README.md) |
| 调查记录 | `investigations` 看每轮调查，按需展开最近调查发现，`overview` 看进度，`story` 看综合记录。页头「处理记录」打开案件操作抽屉，关闭保留当前页面。原 `activities` 直达地址归到记录栏目 |

按原地址打开指定页。人工任务页的 `task` 只代表人工任务，跨到其他页时不能带入分析任务查询。[三层响应建议设计](docs/design/response-advice.md)和[接口合同](docs/integration/response-advice.md)已经本地校验，开发使用新[动作目录](docs/integration/response-advice.catalog.json)及[交付 Schema](docs/integration/response-advice.delivery.json)。按具体动作码、对象类型和建议顺序消费。禁止从原核实项、未决问题、案件旧提案或正文推断动作。原生调查服务已在本地验证[三层建议查询](docs/integration/response-advice.md#调查服务查询)与[OpenAPI 片段](docs/integration/response-advice.openapi.json)。先判断来源版本，再看任务和交付状态。告警已接独立生成、平台同路径 GET 和详情展示。[告警接入与验收](openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/response-advice-alert.md#本地直接验证)。概览仅首选，响应页按顺序显示完整建议，区分原分诊核实项。同主体、同分诊结果、同运行及材料修订方可展示。事件层也已接通，详情以当前诊断指针和已发布结果及运行为准，无诊断或版本不符不借用历史建议。事件建议独立放在「响应建议」页签，概览不请求。调查在「案件资料」按已采用判断展示，固定版只供回看。人工判断不绑定模型运行。三层默认仅展示行动和时机，后台操作清单只供处理角色按当前任务读取。见[案件接口与内部操作](docs/integration/response-advice.md#案件层接入)及[本机验收](openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/response-advice-case.md#本地直接验证)。

[攻击链路与人工复核](docs/integration/case-attack-chain.md)已在本机产品页验证。[不同会话样例](http://127.0.0.1:51190/distinct)显示两项活动、不连线。点「复核记录」核对第 2 版，原报告的两项活动仍回到第 1 版。采用后有 3 条独立核实建议，未执行处置。[调查到建议的读取顺序](docs/integration/case-attack-chain.md#从调查到建议的对接顺序) · [等待、停滞与分句设计](openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/case-siliconflow-timeouts.md) · [实测限制](docs/operations/evidence/case-sf-timeouts-20261229-01/README.md#质量与边界)。原有对外字段不变。

[接口](docs/integration/case-attack-chain.openapi.json)通过案件业务端口提供当前和固定版读取、单项复核。调查图谱默认展示攻击链路，切换对象关系沿用原轮。C6 报告留原版，复核只追加新版本。当前案件建议按直接引用显示需重评条目。活动的 `mappings` 分检测标签和原分诊判断，点击按各自冻结身份读取。修正可带 `marks` 标注可能入口或关键活动。历史 C6 报告不随复核变更。展开「复核记录」才按本版前驱核两版差异。活动内的「查看涉及对象」按同一记录和字段定位原轮对象图，沿用现有读取接口。[本机示例](http://127.0.0.1:51190/context) · [真实模型案例](http://127.0.0.1:51190/live) · [同案建议](http://127.0.0.1:51190/cases/3e1c37a5-d691-4d00-8e1e-0feacf31e74b/case-info)在「查看依据与风险」内可[核对本轮原版活动时间](docs/operations/evidence/case-activity-time-20261229-01/README.md) · [读回与限制](docs/operations/evidence/case-attack-context-20261229-01/README.md)。[中断案](docs/operations/evidence/case-network-boundary-20261229-01/README.md)现可[从链路页进入调查历史](docs/operations/evidence/case-interrupted-chain-20261229-01/README.md)。没有正式结果时，草稿不作可复核原版，建议等待采用。[报告页](docs/operations/evidence/case-report-links-20261229-01/README.md)可按原版活动定位，采用后的独立建议与调查提议分开，固定跳转后可直接阅读建议。21 未部署本次变更。

**[BDW 边界管理与接入](docs/integration/backend-handoff-20261230/boundary.md)（拟议）**　[页面分工与需求依据](docs/design/bdw-boundary-requirements.md) · [页面查询和管理接口草案](docs/design/bdw-boundary-fields.md#platform) · [首装下载字段](docs/design/bdw-boundary-fields.md#downloads)。从边界设备列表及空状态进入下载子页，按已注册探针查看运行信息、配置、调查与升级。[运行信息](docs/design/bdw-boundary-fields.md#runtime)按各类定时清单的完成时间显示，保留查空与未接收的区别。设备侧关联告警使用平台已确认的告警 ID 打开原详情。既有资产和告警字段不变。上述接口未上线，勿用旧 Java 路径接线。

平台安全助手沿用现有快捷入口。[功能场景](docs/integration/backend-handoff-20261230/assistant-functional-scenarios.md)说明用户问题与期望答案，[查询索引](docs/integration/backend-handoff-20261230/assistant-scenarios.csv)按同一编号列出可复用的业务查询和需另行确认的操作。

[12 月 23 日三页接口历史验证](docs/integration/page-assistant-21/README.md)提供 37 种业务调用、两项人工任务操作、请求示例和 21 实测结果。先看[原题反馈复验](docs/integration/page-assistant-21-question-check.md)区分人工任务办结、候选采用和正式确认。

表内路径均为 `/api/v1/socai2` 下的 GET。使用响应中的业务 ID 和链接。告警、事件和 Case 的取数与跳转已在候选 HTTP 和隔离 PostgreSQL 对照验证。[告警取数与跳转验收](docs/operations/evidence/product-http-navigation-20261120-01/README.md)

| 页面操作 | HTTP 取数 | 参数取自 |
| --- | --- | --- |
| 告警列表、点开告警 | `/alerts`、`/alerts/{alert_id}` | 列表行的 `facts.id` 给详情。续页用 `next_cursor`，保持筛选及排序条件。详情分别读 `triage`、`feedback`。 |
| 告警原始材料、分区或关联主体 | `material.content_url`、`section_urls` | 当前原文按 `material.content_url`。事件、Case、关联告警分区的 `items[].id` 分别给相应详情。工件分区用工件行的 `content_url`。 |
| 同主机、历史复核候选 | `/alerts/{alert_id}/same-host-alerts`、`/alerts/{alert_id}/review-candidates` | 查询用当前告警 ID。打开候选详情用 `items[].alert.id`。 |
| 告警或事件分析轮次 | `analysis_url`、`/alerts/{alert_id}/analysis/runs/{run_id}`、`/incidents/{incident_id}/analysis/runs/{run_id}` | 当前显示沿目录的 `current`。指定轮次按所选 `run.id`。旧告警原文用这份分诊结果的 `result.input_material_id` 请求 `/alerts/{alert_id}/materials/{material_id}`。 |
| 事件成员及接收 Case | `/incidents/{incident_id}`、`section_urls.members`、`section_urls.cases` | 打开成员告警或 Case 用对应分区 `items[].id`。接收案标记用 `is_active_receiver` 或事件的 `case_receiving.active_case_id`。 |
| Case 详情及返回关联主体 | `/cases/{case_id}`、`/cases/{case_id}/page-data` | 返回事件用 `linked_incidents[].incident_id`，返回成员告警用 `members[].alert_id`。打开当前采用的模型结果用 `current_assessment.sources[].result_id`。 |
| Case 详情 → 案件材料 → 案件关系图 | `/cases/{case_id}/attack` | 未选场景沿用原底图和 `run`。`scene=basis&qid=…` 读取本题引用，`changes` 使用同案 War Room 区间，`relations` 为底图，`clues` 主动读取候选。[字段与来源](openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/investigation-graph.md#产品页入口和题目来源) · [本机正式入口](http://127.0.0.1:4188/cases) |
| Case 详情 → 调查历史 → 调查关系图 | `/cases/{case_id}/investigations?run=…&view=graphs`，按原轮已选结果读取图工件 | 同一来源范围内重复的观察 IP 默认合并显示。点节点或连线查看逐项引用，选「查看原图」恢复原记录。原节点数与原关系条数按筛选结果计算，不作资产或告警统计。[本机源码与隔离验证](docs/operations/evidence/investigation-v2-p0-live-20261214-01/03-graph.md) |
| Case 详情 → 协作与跟进 → War Room | `/cases/{case_id}/war-room` | 首屏以当前 `case.id` 读默认区间。点「主要疑点」或从「调查问题与来源」展开原题。按 `handover` 的序号与题号回到本案 `changes` 和 `questions`。点「前后对比」以当前 `sequence` 为终点、同题 `previous_answer_sequence` 为 `since_sequence`。默认区间起点时本题可能已暂停。`before` 不含旧依据，「查看上次依据」与「回看当时」另按对应 `sequence` 单点读取。「返回最新」关闭面板，「查依据」按本题进入图谱。分派与业务变化分列。响应案号不符、序号缺失或交接引用不全时提示重试。仅零序号且记录与统计全空时展示空态。[产品分层与字段](openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/war-room-product.md) · [本机联调](docs/operations/evidence/investigation-war-room-http-20261212-01/README.md)，未发布至 21 |
| Case 历史、指定轮次和结果 | `/cases/{case_id}/history`、`/cases/{case_id}/runs/{run_id}`、`/cases/{case_id}/results/{result_id}` | 历史行按 `run.id` 和可用的 `result.id` 打开。指定轮次的 `result_ids` 给结果详情。比较用 `previous_run_url` 或 `comparison_result_url`，预览采用用 `/cases/{case_id}/results/{result_id}/adoption-preview`。 |
| Case 冻结材料、图和报告 | `/cases/{case_id}/runs/{run_id}/materials/{material_id}`、`/cases/{case_id}/runs/{run_id}/artifacts/{artifact_id}` | 材料取所选轮次的 `members[].material_id`。图和报告取 `result.graph_artifact_id` 或 `result.report_artifact_id`，轮次取 `result.source_run_id`。 |
| 21 调查服务统一 Run 目录及原件 | `/analysis-runs?subject_type={type}&subject_id={id}`、目录行的 `detail_url`、`results[].url` | 21 调查 HTTP 已提供，当前 Spirit Hub 没有统一目录、步骤及工件目录的转发。8181 先沿前述主体分析和 Case 历史接口读 Run。21 的告警或事件轮详情加 `/trace` 可取 `steps_url`、`artifacts_url`，Case 轮详情直接提供这两个字段。 |
| 人工任务、指定反馈版本或附件 | `/cases/{case_id}/tasks/{task_id}`、`/cases/{case_id}/tasks/{task_id}/revisions/{revision_id}`、`/cases/{case_id}/attachments/{attachment_id}` | 任务和版本各用所选行的 `id`。附件记录用附件目录行的 `id`，附件内容由业务后端按 `file_id` 提供。 |
| 分析任务进展 | 主体的 `analysis-tasks` 目录、任务的 `status_url` | 受理后沿 `status_url`，有 `latest_run_id` 时可打开该轮。 |

本轮代表性反例中，资源归属不匹配返回 `404`，非法 UUID 或跨 Run 复用目录游标返回 `422`。目录返回空 `items` 时按空态处理。告警交付边界为现有取数接口，页面点击交付边界为正确参数对应的 HTTP 响应。

2026-11-24 核对在运 18024 与 Spirit Hub 转发。旧 `/runs?alert_id=…` 在平台仍有入口，调查 HTTP 返回 404。统一 `/analysis-runs?subject_type=alert&subject_id=…` 在调查 HTTP 返回 200，在 8181 返回 404。告警的实际关联事件取 `section_urls.incidents`。案件取 `section_urls.cases` 的告警直接成员关系，以及关联事件的 `section_urls.cases` 中 `explicit_incident_link=true` 的显式关系。按 Case ID 去重，分别读其 `history.items[].run`。本次对照告警的 A 及关联 I 目录和指定轮次均返回 200，案件关联为空。

人员选择、资产目录由业务后端提供。人员返回可写回的人员 ID 和显示名，资产返回库存 ID 及既有对象匹配键。实际入口、参数和错误由供给方明确。负责人 11-21 确认附件联调移出本期。正式版本统一和新真实告警一轮合并为最终验收。

21 现场预检已确认正式 HTTP 与 Swagger 同一合同，共 80 个业务操作。HTTP 与调度连接同一 `aisoc.socai2`，32 张调查基础表与代码清单一致。历史清理后正式接口保持可用，告警、事件和 Case 列表均以真实空态通过。最终将 HTTP、Swagger 与交接文档统一到验收通过的版本，数据库在这套正式表上原位升级。[正式验收预检](docs/operations/evidence/product-acceptance-preflight-20261121-01/README.md)

本版事件诊断和 Case Result 已提供 `business_verdict`。旧记录与未获有效判定的记录返回 `null`，模型明确待复核返回 `needs_review`。案件按当前有效判断的来源取值，人工判定读 `human_verdict`，已采用模型结果读 `business_verdict`。接口字段位置和验证见[业务判定合同](docs/integration/product-api-data-requirements-20261114.md#sf04事件与case业务判定)及[正式读回](docs/operations/evidence/c173-bounded-json-20261121-01/README.md)。

## 1 接手入口

| 内容 | 权威资料 |
| --- | --- |
| 产品功能与规则确认 | [逐页功能清单](deliverables/investigation-validation-20261106/frontend-feature-list.md)：目的、操作结果、后端实现状态与接口；[规则记录：D01–D07 全部已确认](docs/design/investigation-product-decisions.md)；[产品需求](docs/design/alert-incident-case-product-requirements.md) |
| 功能对应字段及跳转 | [F01–F28 字段／J01–J14 跳转附录](deliverables/investigation-validation-20261106/frontend-data-navigation-contract.md) |
| 字段到存储、关联及读取 | [服务端数据交接](docs/investigation/socai2-page-data-handoff-20261106.md) |
| 该批调查表与写入边界 | 正式 `aisoc.socai2` 应用增量 130–135，实际为 35 张表、566 列。[正式验收](docs/operations/evidence/c173-escalation-release-20261121-04/README.md) |
| HTTP字段审计来源 | [基于原三份资料的核对结论](deliverables/investigation-validation-20261106/http-handoff-audit/README.md)：先按告警22/事件15/调查88项，原43操作/522字段已审，Case管理增加4操作/10字段，前批告警/事件管理增加6操作/8字段，前批列表封套增加2字段，前批新增3个CSV操作，前批新增E57归并统计，前批E58/E59普通评论、本批E60–E62附件引用；该历史批次为71操作，原JSON有542个固定字段出现位置，E57新增12个、评论新增22个、附件引用新增37个、采用新增42个、故事查询新增13个、候选查询新增35个、保存恢复新增22个、告警相似复核新增27个、同主机近期查询新增12个（合计764）与35组既有动态说明；新graph/view_state展示JSON见E67–E69指南，CSV另说明104个允许列；字段说明已合入当前Swagger |
| HTTP逐项对接与在线文档 | 调查 HTTP 18024 为 83 操作，Swagger 18080 仍为旧 82 操作。[告警发布回执](docs/operations/evidence/alert-git-21-release-20261125-01/README.md) |
| HTTP功能验证与后续实施 | [本机路由/真实隔离库验证](openspec/changes/complete-socai2-investigation-chain/http-functional-validation-20261112.md)：31项检查、43操作回执，模型为替身，真实质量未核销；[未实现功能计划](docs/investigation/http-implementation-plan-20261112.md)。[统一独立入口验收](openspec/changes/archive/2026-11-12-serve-investigation-api/validation-20261112.md)已完成本机/21 TCP Case/H与SQL读回，详见下表 |
| JSON 与 HTTP 合同 | HTTP 请求和响应以在运 OpenAPI 为准。数据库与原件可以查阅既有 JSON Schema。[在运 OpenAPI](http://192.168.1.21:18024/openapi.json) · [前版合同快照](deploy/aisoc21/c173-release-20261121-04/contract/openapi.json) · [原件 JSON Schema](docs/design/socai2-json-contracts-20261103.schema.json) |
| 对外与内部接口边界 | [架构说明](docs/design/investigation-http-boundary.md)：列表/详情和显式业务提交属于独立对外HTTP，调查步骤/组件调用单独维护。当前提交合同为异步diagnose/investigations；旧analyze及prepare/start外部入口已退役，内部能力按自身归属保留 |
| 有值、空值与原件 | [字段取数样例](deliverables/investigation-validation-20261106/page-field-samples.md)、[运行记录及离线材料](deliverables/investigation-validation-20261106/README.md) |
| 程序流程和模型职责 | [执行账本](docs/investigation/current-execution-ledger.md)、[每个模型环节的输入输出](docs/investigation/model-input-output-current-20261109.md) |
| 模型输入字段选择 | [第32节C3程序分工](docs/operations/evidence/case-c3-coverage-20261113-01/README.md)与[10批发布基线固定链路](docs/operations/evidence/fixed-investigation-20261113-10/README.md)已本地直接核验：C3模型五项业务问题，程序补coverage，保存/HTTP读取仍六问；Deep/C6按各自任务取材料。1新Run/5次生成，C6一次纠错后accepted/uncertain/partial并成为第3版current，4次ASGI/SQL读回一致；原A/I、H、失败及旧结果保持。HTTP字段和数据库表不变，调用方无需改合同；10批验收后已发布核心r1，独立18024已同步并完成两端既有记录读回。正文质量NOT_PASSED。11-14按负责人要求新跑[三案展示](docs/operations/evidence/fixed-investigation-20261114-01/README.md)，1案待复核并采用、2案拒收未采用；当时两端4177和4173显示三案快照；现已撤出活动展示，按页首清理回执处理。不以输入预览或结构接收追认质量。 |
| 当前固定流程与流式更新 | [第1–7步及当前任务](openspec/changes/schedule-streaming-investigation-updates/tasks.md)沿各批证据；D1–D4c已发布r4，新02正常完整链已通过，8–10后置，D5a存取完成、D5b接收/保存及21独立三轮采用/比较直接通过；限定独审通过，D5c局部依赖、时钟及调用中断/unknown两步已通过21直接/限定独审；D6候选及正式0.6.2/r9实际TCP/浏览器四代表、日常两轮均通过；完整覆盖及change结束审计仍待 |
| 已有问题与完成边界 | [问题清单](docs/investigation/current-issues.md)、[OpenSpec 任务](openspec/changes/complete-socai2-investigation-chain/tasks.md) |

## 2 当前运行环境

历史六组件整栈发布沿 [部署手册第 12 节](docs/operations/investigation-manual-deployment-21-20261127.md#12-完整-main-版本发布2026-11-28)，实际完成范围见 [PROGRESS](PROGRESS.md) 与 [本批分步回执](docs/operations/evidence/main-pinned-release-21-20261128-01/README.md)。使用现有业务库和 SSH 接入；以下按日期保留的端口、镜像和演练状态只代表当时快照，不作为此次加载版本或新建库指令。

### 2026-11-27 环境记录

2026-11-27核对：21当前HTTP 18024为`socai2-http-incident-saved-diagnosis-read-20261126-01`（83操作），唯一联合调度为`socai2-analysis-incident-diagnosis-live-20261125-01`；Swagger 18080仍使用旧`c173-release-20261121-04`（82操作）。业务前缀为`/api/v1/socai2`，正式调查库为`aisoc.socai2`。本轮先出[21调查服务手工部署与恢复手册](docs/operations/investigation-manual-deployment-21-20261127.md)，经现有SSH跳板接入；新库、候选和人工停启尚未执行，平台只交代码。实际模块边界及未验项见[发布评估](docs/operations/evidence/investigation-release-readiness-20261127-01/README.md)。

### 2026-11-18 环境记录

| 项目 | 当前值与用途 |
| --- | --- |
| 目标 | 21，SSH 别名 `sting-infra21` |
| 核心与旧服务 | processing-20261117-r1的Fusion和唯一联合调度器运行，旧r4、旧Agents及旧独立消费者停止；实际容器和镜像见本轮发布回执 |
| 数据库 | 正式aisoc.socai2为32表521列，普通密码/TLS require；当前身份沿r4配置，旧候选或本机历史库不混用 |
| HTTP / Swagger | 192.168.1.21:18024/18080运行acceptance-http-20261117-r1，业务前缀/api/v1/socai2，80操作、无鉴权。旧18424/18480候选停止；本批真实两段完整链已通过，质量和未覆异常分开记录 |
| 本机与旧入口 | 本机最近观察18024接隔离`v12_upgrade_dev`，本次未操作。21旧主/独立入口也在停止清单内，不作为可用替代入口。部署与架构见[profile](deploy/http-service/README.md) |
| 调用上下文 | 候选内部默认可信，租户及记录操作人由`SOCAI2_HTTP_CONTEXT_FILE`指定；无需登录、Token或角色。候选tenant/actor已实际建立并与应用配置核对 |
| 页面读取 | 候选配置`SOCAI2_PAGE_READ_ENABLED=true`、`SOCAI2_ANALYSIS_READ_ENABLED=true`；包括 Case/H 的 GET；列表空态及S01真实A/I/Case非空结果已读回，H等其他场景按原证据范围 |
| Case HTTP 写入 | 候选`SOCAI2_CASE_API_ENABLED=true`；同库普通writer受控连接、TLS及零行更新回滚已验。成功建案衔接Kafka实际落库及A/I处理后的事件，保存并读回Case及首轮任务；空库就绪不算成功写验收 |
| 自动消费 | 21新版Fusion及唯一联合调度器运行，旧Fusion/投影/Agents停止；本批已实际消费5条新材料并完成A/I/Case，HTTP启动不隐式启用消费者 |
| 配置 | 当前版本[HTTP profile](deploy/aisoc21/acceptance-release-20261117-01/http-profile.json)及[部署说明](deploy/http-service/README.md)；凭据留在受控私有文件，不继承旧容器连接 |

模型单次时限 300 秒，Case 整轮 1500 秒，最终阶段预留 300 秒；单 Run 的调用与容量限制读取策略。租户累计调用、token、未结算数量配额不限制。失败、unknown 和待复核按实际状态保存。

`aisoc_app` 获授调查表 SELECT、两个只读函数 EXECUTE 及 `public.assets/public.users` SELECT。工作台使用 `socai2_prod_reader`，按需处理使用 `socai2_prod_processor`，入站来源读取使用 `socai2_prod_ingress`。只读账号、处理账号和数据库 owner 各按职责使用。

## 3 数据库与字段关系

原正式库123–127为**28表、450列**，原职责和字典见[调查表范围](docs/investigation/investigation-table-scope.md)、[机器字典](docs/design/socai2-data-contract-current.json)。当前21候选已应用128/129，为**32表、521列**，实际迁移及身份见[供给回执](docs/operations/evidence/streaming-candidate-20261115-01/database-prepare-01.json)。下表保留原主体关系，新增分析任务/尝试/主体状态及排除关系沿[当前结构入口](deploy/database/CURRENT.md)。业务后端通过HTTP对接，不需要复制调查表或旧AiSOC公共支撑表。

| 功能 | 权威表及主要关联 |
| --- | --- |
| 告警事实与分诊 | `alerts` 的当前材料／分诊／人工反馈指针连接 `alert_materials`、`alert_assessments`；同材料的来源和对象在 `alert_source_refs`、`alert_objects` |
| 事件与诊断 | `incidents → incident_alerts → alerts`；诊断指针连接 `incident_diagnoses`，诊断尝试按 `runs.incident_id` 查 |
| Case 范围 | `cases → case_alerts/case_incidents`；成员关系与显式事件关系分别展示 |
| 冻结输入和执行 | `runs → run_members/run_steps/artifacts`；Run 固定材料版本，步骤按 `seq/parent_step_id` 组织 |
| 正式结果及当前判断 | `results/result_members` 保存各轮结果；`cases.current_assessment_id → case_assessments → case_assessment_sources/case_assessment_members` 给采用依据和覆盖范围 |
| 人工确认 | `tasks → task_revisions`；范围、正文、完成人和完成时刻读取选中的版本 |
| 活动与读取保留 | `activities → activity_targets`；`comments`、`response_links` 有读取/关联用途，完整协作和真实处置写入未交付 |
| 问答依赖保留 | `conversations/messages` 仍被当前结果及发布校验引用；问答业务未开放 |

所有关联同时限定租户和父主体。显示名称、主机名和厂商编号不能替代 UUID。当前材料、历史冻结材料与外部来源分别读取。告警交接字段调整按 [AGENTS.md](AGENTS.md#调查数据库-v1-与人工确认)先列影响并确认；其他功能所需内部调整按 OpenSpec 推进。

需要独立部署调查服务时，按[服务部署说明](deploy/http-service/README.md)及[数据库安装入口](deploy/database/CURRENT.md)执行；普通业务联调只配置HTTP地址。

## 4 页面读取合同

**[05 归并只读对照](docs/operations/evidence/membership-preview-r3a-20261229-01/README.md)已在本机验收。** 对照仅供 Fusion 内部核验，无新增页面接口。事件列表、详情、告警关联和成员统计继续依据数据库的当前关系。首次决定与后续人工移动后的当前归属可以不同。不能将只读建议当作已归入或已新建，也不能据此派发诊断。

**[06 正式归属](docs/operations/evidence/membership-write-r3a-20261229-01/README.md)已在本机验收。** 页面仍从当前关系读取事件和成员，对外调查 OpenAPI 不变。新警各自登记一次分诊，只有新建事件才登记首次诊断。已有事件新增成员由既有跟随流程接收，不能据此展示为已重诊或已重跑调查。同一身份异文保留首份材料，不将冲突当作告警更新。通过旧投影命令建案时，本地事件保留跟随，仅上游存在的事件按本次选中的告警入案。未在 21 切换。

**[07 人工纠正归属](docs/operations/evidence/membership-review-r3b-20261229-01/README.md)已在本机验收。** 以 `/api/v1/socai2/alerts/{alert_id}/` 为前缀，先 POST `membership-preview` 传目标事件或拆出意图，展示前后成员、风险等级、案件、原题和诊断影响。确认后 POST `membership-reviews` 原样带回预览标识、版本和意图，附操作键、理由与依据。遇版本冲突刷新预览，结果不明沿用原请求。GET `membership-history` 分页查各段关系和回执。纠正不移除旧案告警，实际接收案以回执为准。空事件保留历史，不把待检查或待复核展示为已重跑。原路径和字段不变，未在 21 切换。

**[08 变化接收](docs/operations/evidence/change-receipts-r4a-20261229-01/README.md)。** 在 `/api/v1/socai2` 下新增 `GET /incidents/{subject_id}/updates` 和 `GET /cases/{subject_id}/update-status`。支持 `limit,cursor,change_id,run_id`，游标失效后刷新首页。区分已收、已处理、入选、已核和待核。实际接收案看 `receiving_case_ids`，原尝试中断与实际执行结果分别看 `attempt_outcome`、`execution_state`。案件筛选只影响明细和覆盖统计，全案判断与输入时效独立展示。旧库没有历史回执时保留空值。原路径与字段不变，本机已验，21 未切换。

**[09 首次诊断与普通新增累计](docs/operations/evidence/incident-initial-wait-r4b-20261229-01/README.md)。** `/api/v1/socai2/incidents/{subject_id}/analysis-tasks/{task_id}` 的 GET 详情可返回 `initial_wait`。用 `first_batch` 看首批成员，`deadline_at` 是原等待截止，`ready_at` 是最早计划放行时间，`reason_code` 区分等待与放行原因。旧任务无记录时省略，实际开始看执行尝试。事件 `updates` 中的 `items[].deadline_at` 是普通新增的累计截止，`next_check_at` 是下次检查时间。均不作为办理期限。原路径和告警字段保留，配置默认不等首批分诊。本机已验，21 未切换。

**[10 新增与在途](docs/operations/evidence/inflight-updates-r4b-20261229-01/README.md)。** 接口及字段结构不变。在事件 `updates`、案件 `update-status` 中按每项的 `received`、`processed`、`selected`、`verified` 和 `pending` 分开显示进度。`work_in_progress` 表示仍有任务在办，`awaiting_check` 表示原轮结束后待检查，`activity_wait` 沿用普通累计截止。按 `next_action` 展示后续动作。执行未知等原回执，旧轮完成只代表本轮结束。看诊断历史时同时核 `is_current_pointer` 与 `freshness`，未核项保留。仅改负责人和重复通知不新开模型任务。[完整复验](docs/operations/evidence/inflight-updates-r4b-20261229-02/README.md)已通过本机读回。改标签或仅办理单警也不单独触发。若事件在领取后、启动前已解决，任务为 `skipped`，原因 `closed_before_start`。输入阶段可留未启动的失败尝试，无 Run，不计为模型失败。[本机联调](docs/operations/evidence/inflight-updates-r4b-local-20261230-01/README.md)已在 4188 与 51190 装载至 146。平台与前端同步[两条原生只读接口](docs/integration/change-updates.openapi.json)，在事件和案件概览进入「变化与核验」。51190 首页和示例链接选择历史调查轮次，普通详情仍按当前资格。21 未切换。

**[11 成员与跟随](docs/operations/evidence/implementation-11-29-20261230-01/README.md)。** 事件接收案按有效关系接新警，单警案不自动接收。已结案只留变化，其他引用过旧诊断的案件保留待核提示。原 `update-status` 在成员变化的 `after_ref` 中按实际记录给出记忆序号、原题和反馈关联。分析执行未知时，成员仍能接收，旧调查不重派。

**[12 人工反馈](docs/operations/evidence/implementation-11-29-20261230-01/README.md)。** 新界面单条、批量统一调用 `POST /api/v1/socai2/alerts/feedback-reviews`。附各自的 `expected_row_version`、`expected_material_id`、`expected_feedback_id`，两个指针缺失时显式传 null。以材料和反馈的真实变化决定 409，负责人变化不影响提交。原接口保留。

**[13 人工和自动升案](docs/operations/evidence/implementation-11-29-20261230-01/README.md)。** 单事件首次升案调用 `POST /api/v1/socai2/incidents/{incident_id}/investigation-cases`，携创建键、标题、描述、所见行版和可选 `opening_goal`。返回 `allocation` 与 `opening`。按实际接收案导航，`update-status.opening` 读取未指定、已保存待登记或已登记。重复提交仍回首次回执。已有接收案提示回原案。多选及从告警建案沿用原入口。

**[14 来源合同](docs/operations/evidence/implementation-11-29-20261230-01/README.md)。** 平台只从实际触发且新建的正式告警生成 `ProjectionResult.detection_alerts`，以 `source-v1` 送 Fusion。`source_alert_id` 标识正式告警，`source_event_ids` 保存日志引用，`field_metadata.platform_detection` 是传输标志，`raw_event` 中保留版本、窗口和证据定位。普通命中、重投或冷却无新派生。

**[15 平台投递](docs/operations/evidence/implementation-11-29-20261230-01/README.md)。** 正式规则触发且配置 `SPIRITHUB_DETECTION_DELIVERY` 时，平台同事务保存告警、来源和投递意图。默认不发送。Kafka 确认只到 `sent`，超时 `unknown` 不自动重发。平台运维入口 `python -m spirithub.detections.receipts <delivery_id>` 只按配置的只读接纳证明确认，不能凭字符串判断。

**[16 Fusion 接收](docs/operations/evidence/implementation-11-29-20261230-01/README.md)。** 从 `platform_detection_receipts` 核对原投递、告警及平台版，`platform_detection_sources` 按 `source_index` 回查触发时全部原始日志引用。异文留冲突，不再发布旧警冒充本次接纳。保留外部直报。

**[17 上下游联验](docs/operations/evidence/implementation-11-29-20261230-01/README.md)。** 新增 `GET /api/v1/socai2/{alerts|incidents|cases}/{subject_id}/analysis-status`，可带 `run_id`。`verdict` 与 `result_id` 只指该轮，`current_result_id` 是另行指明的现有结果，`human_assessment_id` 标记人工判断。页面按 `stage`、`explanation`、`missing` 和 `next_step` 展示，有判断但查询失败同样提示。状态接口异常或串轮时只提示无法核对，可手工刷新只读状态，不阻断原件和人工入口。

**[18 列表筛选](docs/operations/evidence/implementation-11-29-20261230-01/README.md)。** 列表与导出可分别传 `source`、`asset`、`event_type`，只显示当前材料命中。`total` 及统计保持全租户，结果数取 `filtered_total`。平台对 `/alerts/export` 支持原生同名重复 `ids`，勾选时页面只送 ID 与排序。列表、其他查询字段仍是单值。

**[19 对象提取](docs/operations/evidence/implementation-11-29-20261230-01/README.md)。** 只读索引按同租户和材料标识定位，`source_path` 指向原件，设备与时间保留出处。旧 `alert_objects` 不增加检索专用对象。用于第 20 步，不改变旧页面或模型输入。

**[20 线索回查](docs/operations/evidence/implementation-11-29-20261230-01/README.md)。** `GET /api/v1/socai2/{alerts|incidents|cases}/{subject_id}/clues`。不传 `object_id` 只取可选对象和覆盖，带对象回查。成对传 `time_from` 和 `time_to`。依据取 `hits[].source_paths`，`coverage` 与 `unindexed_count` 分开。404 或 409 重新读取范围。展开“关联告警线索”后才读取，不写成员、不派模型。

**[21 已登记资产](docs/operations/evidence/implementation-11-29-20261230-01/README.md)。** 启用 `SOCAI2_ASSET_PLATFORM_FILE` 只读已登记资产与已有发现。无配置按未启用处理。资产工具工件 `asset_context` 分列匹配、发现、适用范围和缺口，仅可信有效项进入研判。

**[22 未登记目标](docs/operations/evidence/implementation-11-29-20261230-01/README.md)。** 可选 `[scans]` 通过已核配置限制历史任务和域，默认关闭。没有有效登记核对时不认定未登记。`mapping_status`、`scan_coverage` 与发现依据分列，关联不改变资产和告警关系。

**[23 告警知识](docs/operations/evidence/implementation-11-29-20261230-01/README.md)。** `SOCAI2_SOURCE_KNOWLEDGE_ENABLED` 显式开启才使用，沿用外部判定合同。`knowledge_ledger.read_basis` 按 Run 和步骤读回选择、送入、引用。缺口未获回答时仍保留原业务材料。

**[24 事件知识](docs/operations/evidence/implementation-11-29-20261230-01/README.md)。** 成员范围、原始分诊和知识引用分别保留。相同解释合并展示，组合资料仅用于事件综合，不触发跨事件模型。原查询合同不变。

**[25 案件知识](docs/operations/evidence/implementation-11-29-20261230-01/README.md)。** `knowledge_ledger.read_basis` 依据 C2 工具步骤读取。原题用 `knowledge_answer.read_answer_basis` 按分析和题版读取。采纳必须明确给出知识项，查看或引用不算采纳。本步未新增页面命令。

**[26 告警风险分级](docs/operations/evidence/implementation-11-29-20261230-01/README.md)。** `GET /risk-levels?kind=alert` 与 `/risk-levels/alert/{subject_id}?revision=`。列表查本页用逗号分隔的 `ids`，按等级排序不传 `sort_by`。原有 CSV 导出沿用时间排序。等级空值显示待评估，请求失败显示不可用。

**[27 事件风险分级](docs/operations/evidence/implementation-11-29-20261230-01/README.md)。** `/risk-levels` 支持 `kind=incident`，返回事件专有页，原诊断、当前案件接收和人工优先级保留。详情可切换版本看等级变化和依据，自动升案决定另在业务活动记录中。

**[28 跨事件候选](docs/operations/evidence/implementation-11-29-20261230-01/README.md)。** `GET /incidents/{incident_id}/joint-candidates`。`available` 表明当前是否已刷新，强候选返回 `scope_token`，弱项、排除项只能查看原因。仅勾选不会派发。

**[29 人工联合研判](docs/operations/evidence/implementation-11-29-20261230-01/README.md)。** `POST /incidents/{incident_id}/joint-runs` 人工确认选中范围后提交。同路径 GET 与 `GET /joint-runs/{run_id}` 查历史及详情。记录同时返回程序事实、排除、缺口、路径、模型建议和失效标志，未知不自动重发。

**[审计 A 案件读写与办理人](docs/operations/evidence/implementation-11-29-20261230-01/README.md)。** 结案后不能新增评论、附件、探索快照、任务、修改管理资料、分类或证据。原未完任务可以继续办理。评论、附件和任务保留自身记录，不单独推进案件版本。管理页只展示符合合同的阻塞运行，未结束尝试仍限制结案。

**[审计 B 首版人工判断](docs/operations/evidence/implementation-11-29-20261230-01/README.md)。** `POST /cases/{case_id}/assessments` 的 `expected_assessment_id` 仍必填。仅在最新详情确认没有当前判断时传 `null`，回执 `previous_assessment_id` 同样为空。旧版提交仍报冲突。155 与服务、平台和页面需一同交付。

**[审计 C 响应建议来源校验](docs/operations/evidence/implementation-11-29-20261230-01/README.md)。** 响应建议来源校验失败时仅该条记失败，后台下一轮可继续领取其他任务。无效来源不增加调用次数，已派发但结果未知的任务不会自动重发。

**[30 立案与准备](docs/operations/evidence/implementation-30-33-20261230-01/README.md)。** 案件列表「主动立案」保存后进入原案件概览。原入口保留。POST `/cases/proactive`，GET `/cases/{case_id}/preparation`。人工线索单列，原件由系统查询核对。

**[31 自动取证与共用规划](docs/operations/evidence/implementation-30-33-20261230-01/README.md)。** GET `/cases/{case_id}/investigation-plan`。案情页优先展示当前判断与可用的确认轮报告。已有判断、调查记录或已启动计划时，计划和范围明细默认收起，主动案待确认时展开。展开后可查问题、观察、来源与缺口，编辑和确认沿用原有条件。`preparation.status` 由两值扩为字符串，独立计划的事件时间允许为空。 计划可返回 `asset_background`，按对象与观察时间显示资产身份、已有发现、来源状态和缺口。未登记的对象也可查已有发现。这里不会触发扫描、登记资产或将相关告警选入案件。

**[32 范围调整与成员选入](docs/operations/evidence/implementation-30-33-20261230-01/README.md)。** POST `/cases/{case_id}/scope` 和 `/select-alert`。调整主对象与时间窗、接受建议追加对象、选入一条告警分别操作。准备结构新增可选附加对象、增量授权与理由。

**[33 分方式启动与交付](docs/operations/evidence/implementation-30-33-20261230-01/README.md)。** 主动案在案情页核对范围和问题，可补写问题，再确认当前计划。确认后报告优先展示判断、结论、影响和未核事项。任务标识和补写问题从执行详情展开。确认轮保留原结果，再次调查按轮次查阅。GET、POST `/cases/{case_id}/plan-start` 查询或确认，以 `scope_version`、`plan_version` 对应正式任务。报告单列 `delivery`、`model_status`、`adoption`、成员覆盖、观察、引用和缺口。历史页按所选结果读取 `report_artifact_id` 对应的 `socai2.confirmed-report.v1` 原件，原件不推断当前采用状态。调查任务结束仍可部分交付，结案用原管理入口。

**[34 原题复核](docs/operations/evidence/implementation-34-48-20261230-01/README.md)。** 原题首查沿用 `investigate`。`actions` 的原题可带 `recheck`，`POST …/questions/{question_id}/rechecks` 受理，按工作 ID 读取，`POST …/rechecks/{work_id}/answer` 人工复答。旧修订留在原工作，过期时刷新。

**[35 整案分析](docs/operations/evidence/implementation-34-48-20261230-01/README.md)。** 范围变化后查 `preparation` 与 `plan-start`。已在执行的旧轮保持历史，新范围等旧轮结束自动接续。未覆盖项留在报告，采用前核当前范围和判断。 主动案确认后，即使成员数为零，也可按当前确认的对象和时间窗调用 `POST /cases/{case_id}/investigations`。传 `mode=check` 时材料未变会跳过，`mode=rerun` 另存本次结果。两者都不替换首次确认记录。要扩大范围请先在案情页确认变更。

**[36 攻击路径](docs/operations/evidence/implementation-34-48-20261230-01/README.md)。** 沿用 `attack-chain/reviews`，已有项和 `add_activity`、`add_relation` 三选一。人工新增与确认只需理由，可选原件。通信与传播分开，推测可隐藏，原版及人工版按 `version_id` 定位。

**[37 风险与影响](docs/operations/evidence/implementation-34-48-20261230-01/README.md)。** `CaseDetail.risk_impact` 可空。按判断来源读取影响和前次差异。优先级与风险独立，不显示数值综合分。剩余风险没有明确记录时显示未记录。

**[38 原报告与证据](docs/operations/evidence/implementation-34-48-20261230-01/README.md)。** `GET /cases/{case_id}/results/{result_id}/reports` 和 `/{report_id}`。原版固定本轮九项及引用，旧结果可继续读取原文件。

**[39 人工复核版](docs/operations/evidence/implementation-34-48-20261230-01/README.md)。** 在原版列表路径 POST 人工复核，按报告 ID 回读同一版。使用 [版本合同](docs/integration/case-report-editions.openapi.json)，显示人工理由、待核和差异。

**[40 报告交接](docs/operations/evidence/implementation-34-48-20261230-01/README.md)。** 平台案件调查页原报告入口保留，新增九项报告的版本选择、证据定位、按原版复核与 Markdown 下载，空列表保留旧文件和部分交付入口。

**[41 多人委托](docs/operations/evidence/implementation-34-48-20261230-01/README.md)。** 按人分别创建任务，期限只挂任务。催办会打开带执行人和对应任务的原题讨论草稿，用户确认后留在讨论记录中，不发送外部通知。

**[42 多人反馈复核](docs/operations/evidence/implementation-34-48-20261230-01/README.md)。** `QuestionActions.feedback_reviews` 逐笔提供任务、修订、核对状态、原因、已核依据和所涉答复。已核表示覆盖该条反馈，不能据此认定多方一致。

**[43 交班与定位](docs/operations/evidence/implementation-34-48-20261230-01/README.md)。** 在原题的委托交班区并列展示反馈，按任务和修订跳转，交班统计包含原题升版后仍有效的未交事项。复核不自动改变结案、整案采用或节点确认。

**[44 经验推荐](docs/operations/evidence/implementation-34-48-20261230-01/README.md)。** `GET /experiences/recommendations` 只读取当前候选。按来源、判断和材料版本展示独立支持数与反例，候选发生变化须重新核对。未确认内容不是正式知识。

**[45 经验发布](docs/operations/evidence/implementation-34-48-20261230-01/README.md)。** 知识库页按需打开调查经验，人工选择可核的适用条件、填写正文、限制及有效期后保存草稿。显式发布内部知识后才同步调查库。`/knowledge/investigation-experiences` 管理平台状态，调查端[经验合同](docs/integration/experience-review.openapi.json)回读实际可用性。启用需在 HTTP 处理进程配置 `SOCAI2_KNOWLEDGE_PROFILE` 及配套向量服务，未配置不开放泛用经验。

**响应建议**　本轮按[三层响应建议合同](docs/integration/response-advice.md)交接。读取已保存的建议和依据，保留人工来源。计划关联、动作执行、回写和结果页本轮暂缓。调查站点身份取自平台上已绑定的人员与租户，业务调用不再预先请求调查服务的身份接口。

**[R6 运营统计](docs/integration/soc-operations-metrics.md)**　调查侧和 SpiritHub 统一使用 `GET /api/v1/socai2/statistics/catalog` 读取指标、口径、单位、维度和缺口。用同前缀下的 `alerts`、`incidents`、`investigations`、`models`、`knowledge`、`human` 取汇总、按日趋势与分页明细。首屏取 `as_of`，其余资源和翻页复用。用 `metric` 定位分母和缺项，`dimension`、`group` 拆分。比例乘 100 展示百分比。空值与零分开，未知费用不补零。MTTD 目前仅对有源头时间凭证的平台警可算。结案时间不代表响应或恢复。已同步只读入口和生成类型，不新增页面或替换平台总览。[公式与单位](docs/integration/soc-operations-metrics.catalog.json) · [OpenAPI](docs/integration/soc-operations-metrics.openapi.json) · [定向验收](docs/operations/evidence/implementation-49-57-20261230-01/README.md)。 调查的 `increment_works` 专指扩围增量，与 `rerun_works` 分开。联合研判和调查规划按实际派发回执计数，主动准备阶段的知识检索可单独核查。

告警说明合同有两个属性待核对。运行 Schema 中 `alert_explanation` 的 `attck_catalog_version`、`attck_mappings` 定义与设计 Schema 和字段字典存在差异。三份文件在本轮之前已有同样差异。后续需核对已确认的告警说明合同，明确应以哪份定义为准。[结构对照回执](docs/operations/evidence/case-knowledge-query-budget-20261210-01/README.md)

后续业务后端通过 **HTTP** 对接，不要求直连调查库或照搬旧 AiSOC 表。完整参数、示例、错误及缺口以[本次HTTP交接包](deliverables/investigation-validation-20261106/http-handoff/README.md)为入口；原OpenAPI保留为结构来源。

下列路径均以 `/api/v1/socai2` 为前缀。前端优先沿响应中的身份和内容链接取数；完整参数、返回类型和限制以 OpenAPI 为准。

告警 `triage` 为最新已发布 AI 分诊，`feedback` 独立提供人工判定、理由与记录人。候选接口的 `triage.attck_mappings` 返回同一已完成 Run 保存的映射，即使该轮 `freshness` 为 `stale` 也继续提供。每项含 `tactic_id`、`tactic_name`、`technique_id`、`technique_name` 和 `source_refs`。显式无映射为 `[]`，旧工件缺字段或映射不可用为 `null`。前端按已保存 AI 战术优先、`derived.tactics` 检测标签兜底，独立展示人工判定。21 现网仍按原有效性限制返回映射，两条发布用例的落库、同 ID 读回及 8181 页面已核对。新口径通过本地验收，待配套发布。[最新展示口径和验证](openspec/changes/complete-socai2-investigation-chain/alert-attck-mappings-20261123.md#最新分诊与人工判定的展示)

Q04 `/people` 已向本批两名启用的 Spirit Hub 测试人员接通。列表用 `q`、`offset`、`limit`，按 ID 读取用 `user_id`。`items[].id` 即现有管理 PATCH 的 `owner_id`。保存时沿用详情的 `facts.row_version` 和独立 `operation_key`。正式首次分配、改派及按负责人筛选通过，8181 从右侧预览保存改派后，列表、概况和时间线读回一致。[范围及验收](openspec/changes/complete-socai2-investigation-chain/design.md#告警资产与负责人供给核对)

| 页面需要的数据 | GET 路径与说明 |
| --- | --- |
| 告警／事件列表和详情 | `/alerts`、`/incidents` 及 `/{id}`；列表默认 20、上限 50，按返回游标分页 |
| 成员、对象、来源、资产、活动、相关告警、响应 | `/alerts/{id}/records/{section}`、`/incidents/{id}/records/{section}`；默认 50、上限 200，按 `next_offset` 分页 |
| 告警材料 | `/alerts/{id}/materials/{material_id}`；保留版本、hash、原描述与结构字段，正文受限时返回 availability |
| A/I 尝试与步骤 | `/{alerts或incidents}/{id}/analysis`、`/{alerts或incidents}/{id}/analysis/runs/{run_id}`；在该完整 Run 路径下追加 `/trace` 或 `/artifacts/{artifact_id}` |
| Case 队列、资料与资料字段 | `/cases`、`/cases/{case_id}`、`/cases/{case_id}/page-data`；队列的筛选总数和全租户 metrics 分开 |
| Case 历史及指定结果 | `/cases/{case_id}/history`、`/cases/{case_id}/runs/{run_id}`、`/cases/{case_id}/results/{result_id}`；历史默认 20、上限 100 |
| Case 工件与冻结材料 | `/cases/{case_id}/runs/{run_id}/artifacts/{artifact_id}`、同 Run 下 `/materials/{material_id}` |
| 非 Run 来源工件 | `/alerts/{id}/artifacts/{artifact_id}`、`/incidents/{id}/artifacts/{artifact_id}`、`/cases/{case_id}/artifacts/{artifact_id}`；按真实归属读原文 |
| Case 活动 | `/cases/{case_id}/activities`；含案件、成员和显式事件的匹配活动，去重并保留目标前后值 |
| 人工任务及版本 | `/cases/{case_id}/tasks`、`/cases/{case_id}/tasks/{task_id}`、`/cases/{case_id}/tasks/{task_id}/revisions`、`/cases/{case_id}/tasks/{task_id}/revisions/{revision_id}` |

“相关告警”按**同租户、同类型、同命名空间、同对象键**匹配当前材料，可跨 Case；它不表示因果关系。错误父主体返回404，正文不可用按实际状态处理。Case Run 的成员、步骤、工件和结果集合分别检查总数及截断标志。

标准化页签沿告警详情的 `material.content_url` 读取 `content_json.ocsf_json`，历史轮用 `result.input_material_id` 定位当时的材料。2026-11-24 用已有 OCSF 联调样本核对 21 详情和同版材料，均返回 200。`availability=available`，OCSF 对象与留存入站正文一致，`metadata.uid` 与该版材料的 `alert_source_refs.source_event_id` 一致。接口按租户、告警 ID、材料 ID 读取 `aisoc.socai2.alert_materials`。`content_text` 对应单独保存的 `raw_text`。只有 `raw_json` 的对照材料仍可返回 200，其中 `ocsf_json=null` 表示该版没有已保存的标准化正文。已发布的 21 湖原文入口按精确 `record_ref` 读取指定 `aisoc.raw_events` 版本，当前平台未转发此入口。

原分诊核实项读告警分析 `current.explanation.content.recommendations`，空数组仅表示该轮没有保存核实项。当前响应建议独立读 `GET /api/v1/socai2/alerts/{id}/response-advice`，不要从核实项或响应记录推导。`/alerts/{id}/records/responses` 的空 `items` 表示该告警当前没有已关联的响应记录。该接口参数是 `limit`、`offset`，`include_related` 不会把事件或 Case 的响应纳入该结果。查无材料由相应资料接口的 404 表达，读取失败按服务状态展示。

## 5 状态、交付和空态

本机 [P1-01 取材核验](docs/operations/evidence/case-incident-analysis-coverage-20261212-01/README.md)沿用既有告警交接字段。Case 工件中，事件原选入范围和实际覆盖分别看 `diagnosis_scope.input_selection` 与 `diagnosis_scope.analysis_coverage`，总体判断在本案的关联看 `case_covered_alert_ids`。交付完成或已选入不能推出该成员已分析。无可信覆盖时保留缺口，逐条发现仍保留自身原范围。此口径的本轮改动未发布到 21。

以下为[本机贯通验证](docs/operations/evidence/case-audit-p1-linked-20261212-01/README.md)及分步验收后的服务端口径，未发布到 21。

| 场景 | 页面及对接方应如何读回 |
| --- | --- |
| [I 已本地终结](docs/operations/evidence/case-incident-terminal-receipt-20261212-01/README.md) | `analysis_material` 可以有真实来源且 `units=[]`。以 `diagnosis_usable` 判断诊断可用性。读取 `receipt.execution` 保留发送三态和远端未知。[容量预检](docs/operations/evidence/case-incident-capacity-receipt-20261212-01/README.md)的 `kind=program`、`call_state=skipped`、`response=null` 表示未发送，原件只有请求。 |
| [周期检查](docs/operations/evidence/case-incident-update-eligibility-20261212-01/README.md) | 执行前重新核对输入后，`skipped` 可带 `no_changes` 或 `automatic_attempts_stopped`，没有新 Run 或模型输出。后继仅在有新成员需要分配时创建。 |
| [手动移动](docs/operations/evidence/case-move-effective-target-20261212-01/README.md) | 请求目标或其实际接收案为源案时，整批返回 422，`detail.code=case_move_requires_different_target`。保留原案成员，不展示成功或部分成功。 |
| [人工反馈](docs/operations/evidence/human-feedback-source-scope-20261212-01/README.md) | 进入完成态、撤回后再完成或修改确认内容时同时复核范围和全部来源。来源不存在返回 404 `task_source_reference_not_found`，越案返回 422 `task_source_reference_outside_case`，两者均取字符串 `detail`。管理编辑、撤回、历史修订和原成功重放保留原口径。新调查按修订分别判断适用性，失效来源和陈述可追溯。 |

| 要表达的含义 | 取值来源和展示规则 |
| --- | --- |
| 业务处理状态 | 告警／事件／Case 的状态字段；Run 结束不自动关闭案件 |
| 机器执行状态 | `run.state/stop_reason`；有工件不代表执行成功，unknown 保持未知 |
| 交付完整性 | `run.delivery_state`；`none/partial/complete/unknown` 与待复核分开 |
| 事件交付说明 | `result.diagnosis.delivery_assessment.reasons/member_coverage` 给出正式诊断的交付说明。部分分析见下方阶段历史读法 |
| 事件待复核 | `delivery_assessment.review_items.state` 为 `required/none_listed/unknown`；成员、发现及问题 ID 分别列出 |
| 采用与新鲜度 | `is_current_pointer/valid_for_current_input/freshness` 以及 Case 当前判断来源；完整保存不保证当前仍可采用。[01 本机验证](docs/operations/evidence/incident-selection-r1a-20261229-01/README.md)中事件旧摘要仍可查，指针为真且当前有效为假时仅作历史展示。[02 本机验证](docs/operations/evidence/case-dependencies-r1b-20261229-01/README.md)后，案件应分别展示原报告、`input_freshness.state/reasons`、当前判断及 `can_adopt`。旧轮完成不保证可采用。人工判断后刷新采用预览，按新令牌和现有确认条件办理。仅看报告日期不能决定是否覆盖人工判断 |
| 业务判定和模型质量 | 判定取该环节有效结果，`accepted` 是程序校验／采用状态，不能作为准确率或正文质量结论 |

告警和事件的 `/analysis` 与 `/analysis/runs/{run_id}` 都通过 `partial_analysis` 展示局部材料。先看 `available`。旧式回执的 `artifact_id` 和 `content` 沿用原值。新版 `content.source_schema_version` 为 `socai2.stage-delivery.v1`，`artifact_id` 指向签收回执。`retained_units` 只列签收允许查阅的单元，`missing_units` 和 `invalid_units` 分别给出缺失与未通过签收的路径和原因。每个单元的 `original_artifact_id` 可通过同主体、同 Run 的 `/artifacts/{artifact_id}` 读取，再按 `original_content_path` 和左闭右开的字符区间 `value_span` 定位原值。`available=false` 时展示 `reason`。前轮采用判断继续从 `current` 读取。[本地逐项验收](docs/operations/evidence/stage-partial-history-20261210-01/README.md)

**仅事件综合 V5 修订 3 的失败历史。** 事件的 `partial_analysis.available=true` 且 `content.schema_version=socai2.incident_member_review.v1`、`content.process_only=true` 时，展示为“成员分析，仅供复核”。`artifact_id` 指向本轮综合答复。按 `content.failures[].path` 定位未决发现，`relations[]` 给出被拆开的关系与两端，`questions[]` 给出相关题的路径与范围。`members[]` 含状态、判断、限制、支持、反证与原文位置。按成员读取各自的 `support` 和 `counterevidence`，共用原答位置不代表依据共用。核对失败时 `available=false`，不得从原始答复自行拼接。该轮执行失败，交付仍为 `none`，整事件判断继续读 `current`。告警侧沿用原合同。[接口与范围](openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/incident-synthesis-v5.md#兼容及失败定位)

**阶段一状态：本地验收完成，待统一发布。** 七步开发实施及直接验证已收口，以下保留逐步验收范围；统一发布和发布后验证见[阶段一交付待办](openspec/changes/complete-socai2-investigation-chain/stage1-problems-and-plan-20261114.md#发布与发布后验证待办)。后续调度问题不计入阶段一待办或关闭条件。

A/I v4原结论保留已通过[阶段一步骤1保存读取验收](docs/operations/evidence/stage1-ai-retention-20261114-01/README.md)：引用问题不删除或改判原业务结论，未知引用不伪造证据，引用解析所得的空集合不以虚构依据补齐；引用诊断在既有E32/E33工件链的`model_response.content_json.citation_review`读取，原答另关联`original_response_artifact_id`，最终结果仍从原分析入口读取。A解释模板的真实事实来源不表示模型原引用正确，需与原声明区分。HTTP字段、类型和枚举不变，质量未检查/有问题与交付完整性分开；当前20261117-r1包含上述实现；原本机证据仍只代表当批，21新业务实证见页首两段测试。

Case C3 v3/Deep v2/C6 v2已通过[步骤2保存、读回及采用验收](docs/operations/evidence/stage1-case-retention-20261114-01/README.md)，同样仅本地待发布。Case `model_response.content_json.payload`保留`raw/derived/citation_review`，原答工件、请求、步骤和hash可追溯；C3汇总在`basis.citation_review`，Deep汇总及C6 report_json在`citation_review`。模型原结论和原状态沿原Result、当前判断与历史接口读取；实际证据链接可以为空，不能把空链接当成模型未分析或把采用当成质量通过。后续模型接收相关原内容及简短质量提示，角色仍为prior_analysis。54次GET、4次采用请求通过，真实stale与人工选择保护保留；该步骤2批次未改C3额度或补答。

[步骤3 C3正常输出合同](docs/operations/evidence/stage1-c3-contract-20261114-01/README.md)也已完成本地保存读取验收：当前Case策略将C3输出额度设为8192，新请求一次要求七部分，`c3_output`配置最多5发现并以`socai2.c3-output.v1`冻结到请求边界；提示、生成Schema与接收共用该值。48项直接检查和44次GET通过，5项原文继续进入C6，原答/派生/独立诊断仍沿既有工件接口读取。旧冻结工件、C6容量、告警字段和HTTP合同保持；该步骤3批次未实施补答；补答及内部展示后来已由步骤4/7分别完成，21发布仍待办，不代表真实模型质量通过。

[步骤4有界补答](docs/operations/evidence/stage1-c3-completion-20261114-01/README.md)已本地验收：初答、补答仍各有独立model请求/原答/响应，另存`source_snapshot`类型的`c3_section_completion`保留/合并工件，C3汇总在`basis.section_completion`给出工件ID、缺失字段和`field_origins`。合并是程序装配，不冒充单次模型原答；原length/失败保留，已完成字段不被覆盖。补答失败时C3保留部分原分析及缺项供C6读取，不派发半条计划。真实内网模型仅补followups、新隔离库19次GET通过；历史首答不重派，C6及采用未在本批重验，现有预算保持。HTTP字段、迁移及告警合同不变，仍未发布。

C3 补答的请求详情显示本次待补字段的规则、按题关联的对象字段短号和实际发送的材料。前序回答里的 `shared_prior_fields` 列明共用字段及其原归属，`all_listed` 指该节本次列出的各项。每条建议实际引用的来源见对应签收单元的 `resolved_refs`。在工作台「按原问题接手」展开「本题补查建议」可直接查看字段原值，并打开同版本材料或整份查询回执。工作台同时保留两份原答及合并结果。[格式验收](docs/operations/evidence/case-c3-supplement-schema-20261208-01/README.md) · [同材两题的逐项读回](docs/operations/evidence/case-c3-question-objects-20261209-01/README.md)

[步骤5补查分流](docs/operations/evidence/stage1-followup-routing-20261114-01/README.md)已本地验收。C4 `followup_dispatch.routes[].activity`及Deep汇总的`activity`以`socai2.followup-activity.v1`提供程序装配的实际活动：方式、query原答/投影工件、工具、状态、返回数量、是否复用及data/empty/not_queried/failed/unknown；`new_query_attempt_count`不能当问题已回答或资料已证实。原计划目标/方式/绑定保持，human不自动建任务，graph不计外部取证。新Case真实认证查询返回2条、湖上下文实际进入C6，Result accepted/uncertain/partial及47次GET一致；首轮unknown及33次读取保留。按负责人补充授权，21湖已写6条合成演练数据，程序/HTTP尚未发布。预算、C6预留及告警合同不变。

[步骤6原件存取](docs/operations/evidence/stage1-original-retention-20261114-01/README.md)已通过本地保存读取。既有Case/A/I工件详情及告警材料详情不再因超过1 MiB拒读，`content_json/content_text`仍返回完整原件，工件按原size/hash核对；列表仍为元数据。后台A/C2/C4回执的`rows`保持原数量上限，额外探测行单独留在`overflow_rows`，完整已取得行按两段顺序拼接；不能将额外行当模型已使用材料。新Run输入工件通过source_refs关联`socai2.runtime-policy.v1`完整配置快照。阶段input指针为空时从同Run输入及子步骤沿不可变ID读取，禁止读latest补历史。历史未保存配置、未收到正文、unknown分别保留。新批7份大原件、26次GET及历史8Run/176工件/73次GET通过，告警字段与HTTP Schema不变，未发布；节点预览和结论展示已由后续步骤7完成本地验收。


[步骤7内部展示](docs/operations/evidence/stage1-viewer-20261114-01/README.md)已本地验收：同主体/source_run_id的原结论直接显示，执行、交付、引用问题、待核和保存时/当前采用分开；取消I仅有记录无正文时明确未保存结论。C3初答/补答/合并及来源分开，长原件按配置预览后完整展开；14项离线、11快照逐值读回和21项实际浏览器检查通过。本机4178预览，实际4177与核心/独立HTTP未发布，产品页面接线不据此判完成，固定HTTP合同未改。

阶段一[接口影响评估](docs/operations/evidence/stage1-viewer-20261114-01/http-impact.md)明确固定Schema相同也存在读侧兼容依赖：接口侧在同一只读PG快照对比旧/新freshness_sql，旧判stale、新判current；旧正式reader还会按1 MiB门槛拒读新大原件。核心与独立API须在整体交付时同步读侧及动态工件解释，不能只更新生成端。可信认证及docs20候选属于接口侧另一范围，不能当作本阶段字段变化。 当前收口口径见[阶段一统一目标版本交接](openspec/changes/complete-socai2-investigation-chain/stage1-problems-and-plan-20261114.md#10-阶段一稳定交接与统一目标版本)：本地验收完成，待统一发布；不开展旧版兼容层或双轨工程。

`null` 表示未记录或不可得；空数组表示对应集合为空；`0/false` 是有效值。未查、失败、成功查空分别显示，查空不证明安全。费用和 token 未知不能填零。已保存证据目录的条目数、威胁数与没有目录分别处理；威胁数为零不等于“已证明无威胁”。报告建议不得显示为已执行响应。

## 6 Case 与人工反馈操作

**首题来源和接续。** [Kafka 同案验收](docs/operations/evidence/investigation-opening-20261212-01/README.md)已覆盖本机 4188 的非空只读链。`CaseCreateWithGoal` 是内部单事件升级命令，由提交人选题并填写命题和下一步。首个有效 C1 绑定后由服务登记一题，提出人沿用升案提交人。复核人另按候选和材料显式确认答复，不能从题目处理人推断这两个身份。普通 `POST /cases` 仍用 `CaseCreate`，前端不发送 `opening_goal`。产品升案目标表单仍未接入。已有案件内的[提问和委托](docs/operations/evidence/investigation-v2-manual-questions-20261214-01/README.md)独立于升案，从 War Room 办理。展示按 War Room 的案内 `question_id` 关联，避免用 C1 题键代替。[题目状态显示](openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/war-room-product.md#应用与页面合同)统一将 `refuted` 展示为「与证据不符」。`needs_review` 为「待复核」，旧答仅可回看，当前依据暂停。`unresolved` 为「未决」，已有正式答复，仍需跟进。仅改显示映射，接口枚举、正文、历史原件及字段角色「反证」不变。首屏整案「待复核」来自已采用结果的 `business_verdict`，与题目状态分别读取。

4177 已保存快照的案件页顶部可点「当前判断」。导出时的依据状态取本案采用来源所对应调查的逐轮时效记录；有人工反馈更正时，主栏列出任务名、冻结版及导出时的现行版，点击可看原文。「查看当时采用的判断」按原采用指针打开。缺少逐轮时效或无法唯一确定来源时显示「未核对」。[三份快照的浏览器验收](docs/operations/evidence/assessment-freshness-4177-20261211-01/README.md)

案件列表可在「案件范围」选「已结案且有未完人工任务」，列表与 CSV 均使用 `metric=resolved_with_open_tasks`。当前任务版本为未开始或进行中才计入 `open_task_count`，服务端先筛选再分页。「待人工跟进」仍统计新建、处理中的案件。卡片和卷宗摘要中正数直达该案「人工任务」的待办页。任务负责人取当前版本的 `assignee_id`，空值显示「未分配」，结案理由从「处理活动 → 结案 → 变更详情 → 解决说明」查回。[查询参数](docs/integration/case-queue-metric.openapi.json) · [上轮两案盲走验收](docs/operations/evidence/closed-case-task-entry-20261211-01/README.md)

本地候选已支持从一道历史问题发起 Case 重查。在 `mode=rerun` 请求中可传 `question_continuation`，指定来源轮次、来源 C1 工件、原问题键和本轮目标键。任务详情回显选择，实际 Run 的 C1 保留原文、原范围和两端路径。本机 4177 的 Case 快照可在原题与后轮目标间双向打开。[字段与错误合同](docs/integration/analysis-submission-http.md) · 查看已验收的例子（本机留存 `docs/operations/evidence/case-question-continuation-20261207-01/question.html`）

本机 4177 快照现可从历史原题直接打开后轮的查询返回。直接执行按该 Run 的 `C4.query` 工具步骤、`question_id` 和 `output_artifact_id` 核对。复用时再按 `C4.routing` 的 `followup_index` 找到原 C3 建议，核对绑定、原始返回和投影。目标问题显示执行状态、实际返回行数、首条业务记录及原件入口。明确跳过、结果未知和回执缺失各自有对应显示。打开带实际查询回执的原题（本机留存 `docs/operations/evidence/case-question-query-20261208-01/question.html`）

原题的「本题深查发起的查询」沿同一 Run 的 `C4.deep` 父步骤及 `question_id` 找到查询。直接查询和深查查询都能打开已核验的请求与原始回执。缺窗跳过显示未查询，行数未知。已执行并返回零行显示查空。[本机原题与点击记录](docs/operations/evidence/case-query-binding-eligibility-20261210-01/README.md)

深查因查询来源不可用而转人工时，原题在对应的失败或未查询回执旁显示「本题待人工核实」、实际停止原因及深查交接记录。前端按同轮同题的深查父步骤、末次查询回执与查询投影核对该入口。明确失败后改选成功的查询仍分别显示原回执。[改选及交接的工作台原题](docs/operations/evidence/case-query-source-handoff-20261210-01/README.md)

本机 4177 可从 C6 题级回答的已签收观察定位查询原始行，查看行内字段和完整工具回执。C6 已结束而未签收本题回答时，原题和承接题显示该阶段回执及实际调用状态。本次真实 Run 可从原题读回超时，单题诊断另存。[原题与收尾验收](docs/operations/evidence/case-question-answer-20261208-01/README.md)

单题调查（`C4.deep`）的签收回答也可从题目打开。从回答的字段引用可以定位本题实际查询或明确复用的原行。前序判断若引用另一题的某个字段，页面标明这是前序引用，并提供字段原值与原行入口。同一行的多个字段指向同一个原行入口。本机已从保存的回答逐项核对 7 个字段及对应的 1 条查询行。查看本题回答和原始行（本机留存 `docs/operations/evidence/case-deep-question-evidence-20261208-01/question.html`） 单题模型请求只列与可见业务行或明确引用对应的全案背景查询状态。可通过现有工件读取接口查看原回执，缺席于单题消息不能解释为查空。[六份后台回执与本轮原题](docs/operations/evidence/case-deep-background-20261208-01/README.md)

使用逐句引用格式的单题回答已在本机工作台按判断显示。可展开每句话的支持和反证，查看同一条查询的多个字段及原行。原始材料与 OCSF 为完整同值对象时，各字段保留两个原路径，页面标明实际引用的字段和可复核的同值位置。历史原答继续按当时签收的范围读回。逐句回答与字段入口（本机留存 `docs/operations/evidence/case-deep-statements-20261208-01/question.html`）

历史题级格式的 C6 按题保存引用，总判断单独保存自己的依据。本批五题都能打开所选材料字段，同页 C4 栏可从原判断打开所引查询行。前端展示和引用计数应保留这两种粒度，避免把 C4 的逐句证据标成 C6 实际选取的依据。[整案实测与原题入口](docs/operations/evidence/case-c6-statement-handoff-20261208-01/README.md)

C6 请求保留 C4 各句签收的支持、反证及整题待核。前轮从原题能打开题级引用，其实际粒度见[交接实测](docs/operations/evidence/case-c6-signed-statements-20261208-01/README.md)。

新 C6 五道模型题及整案总判断分别按句签收。工作台可用每句的「本句链接」直达，再按支持、反证展开同版本材料的原字段和原值。没有来源的待核句显示两组均为空。引用其他题取得的查询字段时，展示原行及其真实归属。正式结果接口仍给出各题汇总正文和引用；逐句方向经同一 Run 的阶段签收回执、冻结请求及原答工件读取。整案总判断有独立入口，程序生成的覆盖题单列。本批六个入口（本机留存 `docs/operations/evidence/case-c6-output-statements-20261208-01/question.html`）

当前创建/关联Case按[分配与首轮任务合同](docs/integration/case-initial-http.md)读取 `allocations` 中每个实际Case及其 `initial_task.status_url`；新案首轮已持久受理，不再调用旧prepare/start。后续通过 `POST /cases/{case_id}/investigations` 明确提交 `operation_key` 与 `mode=check/rerun`，再独立GET任务状态和实际Run。人工任务仍通过POST创建、PUT修订，使用返回的 `row_version/current_revision_id`；保存反馈不等于调查已完成。[4173接线验证](docs/operations/evidence/http-real-data-20261120-01/README.md)只覆盖本次现有调用链，真实批次与模型质量按各自回执判断。

人工采用与未完任务、后续调查及结案的规则见[AD01–AD06](docs/investigation/result-adoption-and-pending-work.md)。调查核心统一资格、未完工作确认、预览时效、幂等和判断历史；HTTP复用核心提供E21/E63/E64，两端服务及Swagger已同步。[后端调用指南](docs/integration/result-adoption-http.md)。采用只改变当前判断，不结束任务、Run或案件；无数据库迁移或告警字段变化。

人工结果来自 `tasks.current_revision_id → task_revisions`。每轮领取时冻结所选修订到输入工件 `task_revisions/source_materials`，正文、范围和 human_statement 归属保持，旧修订及历史输入不被覆盖。Result 的六项结论/校验/发现/问题/建议仍使用原字段合同。前次 Case/H 批次没有表列、枚举、告警交接字段或 HTTP DTO 变化。

前批本地完整路径及21原登录方式下的Case/H写读已通过；本轮可信方式另见新验收记录；产品页面交互仍需对应前端承接。[配置示例](deploy/aisoc21/case-http.env.example)说明功能写入连接，普通 API 的 DATABASE_URL 保持；不增加权限设计或确认环节。

Case基本管理现新增E44–E47：GET/PATCH `/cases/{case_id}/management`、POST `/close`与`/reopen`。局部修改省略保持；description/owner_id为null清空，tags=[]清空；等级按[S3候选合同](docs/integration/subject-risk-fields-s3-20261120.md)带理由且不允许null，旧批次的清空等级行为不代表当前候选。结案拦截running/unknown；未完人工任务须确认并填写理由，任务保留。重开恢复in_progress，不自动调查；当前结案字段清空，旧理由和前后值可从E17活动读取。所有写入带行版本及幂等键，已在本机/21各20次TCP及SQL验证。该历史批次未验页面；S4候选风险属性页面见[当前页面交接](docs/integration/subject-risk-pages-s4-20261120.md)。见[本项验收](openspec/changes/archive/2026-11-12-manage-investigation-cases/validation.md)。

## 7 知识能力与当前交付范围

**[04 知识与记忆](docs/operations/evidence/knowledge-memory-r2b-20261229-01/README.md)已在本机验收。** 对外 OpenAPI 保持不变。检索回执与历史引用仍可查看。仅检索过的文档撤回不会使案件失效，已引用的资料撤回后按既有依据状态展示变化，旧预览需重新读取。原题列表会排除失效候选，旧操作提交时服务端重核。仅改派不撤销仍有效的答复。无需前端补算版本或过滤历史。上线前需执行迁移 140、141 并按租户转存旧案，尚未在 21 切换。

本机 4177 在模型节点或所属阶段的「输出」按单次请求显示知识引用。每条显式引用写明原答字段路径、该来源是否获签收，并可打开本次原答、签收回执和冻结指引。已解析且无引用、缺少原答、正文无法解析分别展示。[双协议及真实原答验收](docs/operations/evidence/case-knowledge-response-protocol-20261210-01/README.md)

本地 C2 全文检索的回执以 `source_metadata.retrieval_method=postgresql_english_full_text` 标识。工作台在「知识库 → 输出」逐行展示处置、原因和原文。C3 的「输入」可查实际送入模型的行、对应原件和未送入的原因。旧回执缺少版本或用途时，按原行列出缺项。本批两篇均可点回原文，其中一篇进入硅基流动请求，原答显式引用为零。[全文命中与 C3 回查](docs/operations/evidence/case-fulltext-knowledge-handoff-20261210-01/README.md)

本地 C2 若确认索引指纹与本租户原文不符，会在对应 `source_metadata.queries[].candidates[]` 记录 `excluded`、`knowledge_index_content_hash_mismatch` 和两个指纹。同批符合条件的指引仍可入题。在 4177 原题展开「本题深查请求中的指引」，可按该次模型请求定位冻结正文。判断是否引用该篇需另查原答及签收。[两篇指引与关系题验收](docs/operations/evidence/case-stale-guide-isolation-20261210-01/README.md)

本地 C2 知识工具的已选查询在 `actual_args.parameters.selectors`，因预算未查的范围在 `knowledge_query_plan.deferred_queries`（同属 `parameters`）。逐项实查从 `source_metadata.queries` 读取。出现 `query_scope_complete=false` 时，即便所有实查都为零，摘要也只标记 `partial_empty`。4177 知识节点的「输入」可展开该轮关联的冻结原字段，「输出」可核对命中原文和未查范围。[本地验收](docs/operations/evidence/case-knowledge-query-budget-20261210-01/README.md)

调查可按技术解释、取证指导、历史案例参考三个目的检索知识。资料原文和向量索引分别保存，查询后回读原文及校验内容；具体输入输出见[知识交接](docs/investigation/case-knowledge-handoff.md)、[历史卡片字段](docs/investigation/historical-alert-knowledge-handoff.md)。知识是参考材料，不是本案发生过某行为的证据。

历史固定流程已交付分诊后知识同步；本期第10步后台异步维护后置；候选已完成S01的A/I及Case首轮调度，这不代表知识异步维护已交付。知识维护属于独立组件能力，不在当前80项调查HTTP中；[组件指南](docs/integration/component-handoff-current.md)的旧主API入口须结合暂停状态读取，不能在本轮直接调用。

当前版本共有80个HTTP操作；E19提问、E20保存回答仍未实现，保留501合同。各页面AI对话（助手入口、提问/追问、会话历史、回答读取/保存）继续暂缓；告警分诊、事件诊断、Case调查及结果采用按既定范围推进。其他后置能力见[实施计划](docs/investigation/http-implementation-plan-20261112.md)，不扩展旧AiSOC功能。

API功能测试和模型结论质量分别验收：Case及告警/事件管理分别完成HTTP和数据库读回，真实完整调查的模型质量仍未通过。自动分析消费者未启用；显式调用后的内部流程由程序执行。当前部署、验收证据和后续工作以[PROGRESS](PROGRESS.md)为准，历史失败不改写；现有页面只用于测试。

### 三类列表完整导出

E54告警、E55事件、E56调查均为`GET /api/v1/socai2/{alerts|incidents|cases}/export`。输入沿用对应列表筛选和排序，加可选`columns`字段路径；不传分页参数。结果为全部命中的CSV附件、实际数量与观察时间，超过配置上限明确报错，不截断。三类公开列分别39/34/31项，逐列含义与默认列、空值/转义规则、下载例子见[HTTP指南](deliverables/investigation-validation-20261106/http-handoff/README.md#完整列表导出)。资产维护及模型流程不受影响。

E54 的勾选导出接受 `?ids=<UUID>&ids=<UUID>`。每个值取自选中行 `facts.id`，输出为当前租户中这些 ID 与已有筛选的交集，按原排序下载。省略 `ids` 时运行完整筛选导出。两种正式下载均已读回，8181 正式勾选下载的实际文件仅含所选告警。[发布及验收](openspec/changes/complete-socai2-investigation-chain/design.md#勾选告警-csv-导出)

经 4177 只读代理访问 E54 时沿用相同的重复 `ids` 参数。工作台本地候选已验收单选与双选下载，选中集合、CSV 字节、内容类型及文件名与直连一致。部署状态以当前进展为准。[第十一步验收](openspec/changes/complete-socai2-investigation-chain/normal-business-audit-repairs-20261202.md)

### 事件顶部归并统计

E57 `GET /api/v1/socai2/incidents/grouping-summary`输入为可选告警来源和真实发生时间范围，返回总告警、已归并、未归并、去重事件及处理中事件数、压缩比例和观察时间。压缩以已归并告警为分母，空分母为null；顶部统计独立于表格关键词/负责人筛选。[逐字段说明及例子](deliverables/investigation-validation-20261106/http-handoff/README.md#事件归并统计)。

### Case普通评论

E58 `POST /cases/{case_id}/comments` 接收operation_key及非空白body，保存原文、实际作者和时间；E59 `GET` 同路径按limit/offset读取。前缀仍为`/api/v1/socai2`。同键同意图返回原评论，改意图409；E17可读活动。评论不自动作为已核实事实，任务、Run和案件判断保持；本批不含附件上传或下载。[输入输出及逐字段说明](deliverables/investigation-validation-20261106/http-handoff/README.md#case普通评论)。

### Case附件引用

附件是用户为案件补充的文件，例如工单PDF、截图或日志。业务后端负责上传/保存/下载；本服务用E60 `POST /cases/{case_id}/attachments`登记后端已保存的file_id、名称、类型、大小和可选哈希。E61 `GET`同路径分页查询，E62 `GET /cases/{case_id}/attachments/{attachment_id}`读取单项；E17查活动。返回id是关联ID，file_id用于业务后端下载。availability=managed_by_backend不表示本服务已探测文件存在或下载成功；附件不自动变成已核实事实或触发调查。[完整对接步骤](deliverables/investigation-validation-20261106/http-handoff/README.md#case附件引用)与[两端验收](openspec/changes/archive/2026-11-13-link-case-attachments/validation.md)已同步。
