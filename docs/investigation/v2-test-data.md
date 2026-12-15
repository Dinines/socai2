# 调查 V2 验证记录与复查入口

2026-12-13 · 本机 · [设计与记忆交接](v2-memory-handoff.md) · [当前问题](current-issues.md#调查-v2-产品问题) · [同一变更的任务](../../openspec/changes/complete-socai2-investigation-chain/tasks.md)

**2026-12-13 · [4177 同案两轮题级核查与四版记忆](http://127.0.0.1:4177/#20261213T034357978893Z)** · [两轮执行与三份草稿的服务读回](../operations/evidence/investigation-v2-inrun-20261213-01/07-run.md)

| 查阅目标 | 4177 实际可见范围 |
| --- | --- |
| 原题、旧答与复核 | 打开「当前记忆」，从同一原题下方的历次变化依次查第 1 条登记、第 2 条确认首答、第 3 条新告警入案后暂停旧答、第 4 条复核确认。第 3 条可回看第 2 条的正式回答。War Room 的「正式回答」和「上次回答」分别回到第 4、2 条。这里的序号指全案记忆记录。 |
| 两轮题级执行 | 两次均为单包核查。分别展开第 2、4 条的「人工确认候选」，可回到取材与候选原件。请求、返回和题级核验保存在「工件原件」，可按 `analysis_id` 对照。题级调用没有单独的整案步骤行，仅数步骤会漏掉这次调用。 |
| 整案执行 | 在「按原题查阅各轮记录」点两轮各自的轮次链接，核对同轮原题、执行步骤与交付。两轮都已执行完成，整案交付均为**部分交付**。前批首轮中断仍保留在下面的独立快照。 |
| 三份阶段草稿 | 「工件原件」中可按 `socai2.investigation-stage-report.v1` 找到三份索引，对应首答后、暂停后和复核后。索引保留题目版本、答复位置和校验摘要。已逐份对照服务读回，**4177 不能直接展开草稿全文**，也没有据此发布报告。 |

**2026-12-13 · [4177 首轮中断快照](http://127.0.0.1:4177/#20261213T025943004760Z)** · [本批任务与题级读回](../operations/evidence/investigation-v2-task-memory-20261213-01/07-run.md)

「当前记忆」可查已登记、尚未回答的原题。整案首轮的 C6 步骤记录了 `ReadTimeout`，错误码为 `call_timeout`，模型侧是否执行未知。该轮在工作台显示为「执行待确认」「部分交付」。

同轮题级 `read` 回执为 `not_started`，题级核查未启动。没有写入首答，没有投递增量，续查、复核和阶段草稿均未执行。下方两波入案和人工复核来自其他批次。

**2026-12-13 · [4177 原批实测 · 两波入案、分包续查与人工复核](http://127.0.0.1:4177/#20261213T015902616153Z)** · [本批执行记录与三份报告草稿核对](../operations/evidence/investigation-v2-memory-run-20261213-01/README.md) · [四波多告警场景设计（尚未执行）](v2-scenario-design.md)

打开「当前记忆」，从同一原题下方的历次变化进入第 3 条，核对新增告警入案后旧答暂停。再看第 4 条，人工角色独立复核后仍未决，可点回对应依据。点「War Room」查看交接，或在「按原题查阅各轮记录」点末轮的轮次链接查实际执行。

续轮自动分为两包。第二个模型请求超时（`call_timeout`），执行结果未知（`unknown`）。跨批综合未发起，候选数为 0。人工复核独立于模型综合，不能据此判定综合成功。整案两轮均为部分交付，严格标记扫描未通过。4177 验收仅覆盖冻结记录追加与上述查阅路径。

**2026-12-13 · [4177 新告警自动接续原题](http://127.0.0.1:4177/#20261212T225729387090Z)**。从「当前记忆」进入原题，看「本次变化」第 3 条暂停旧答和第 4 条复核。此批由调查服务在普通检查时匹配原题，调用方未提供原题号或原工件号。正式初答和复核由脚本按人工角色提交。见[执行顺序与限制](../operations/evidence/investigation-v2-continuation-20261213-01/README.md)。

**2026-12-12 · 本批可直接查阅 [4177 从 Kafka 到同案复核](http://127.0.0.1:4177/#20261212T152947705779Z) 和 [4188 案件工作台](http://127.0.0.1:4188/cases)。** 4177 冻结导出时点，4188 用真实登录读常驻库。本批从同一案件读取。其他历史快照不自动导入常驻库。

首批两条告警进入同一事件，带目标人工升级后自动登记首题。正式初答后再投一条，仍回到原案。展开记忆第 3 条看旧答暂停，第 4 条看复核后仍未决。初答与复核由脚本按人工角色显式提交。[执行顺序、业务入口和交付限制](../operations/evidence/investigation-opening-20261212-01/README.md)包括真实模型调用、人工动作、部分交付说明和只读核对命令。

| 去哪里 | 数据从哪里来 | 可以验证到哪一步 |
| --- | --- | --- |
| [4177 冻结工作台](http://127.0.0.1:4177/) | 既有演练经原生查询导出的单案快照，部分保留真实模型或插件调用的记录 | 当时的问题、变化、工件、答复和来源。打开页面不会重新分析，刷新也不会收到后续业务变化 |
| [隔离库验收目录](../operations/evidence/) | 分批准备的合成输入或上批受控导出的副本。部分步骤由脚本模拟人工操作或模型返回 | 按各批回执核对服务调用、保存、再次读取和历史保留。临时库已按批清理，回执与脚本保留 |
| [4188 登录](http://127.0.0.1:4188/login) → [案件](http://127.0.0.1:4188/cases) | 常驻 Web、平台登录、同源转发、调查 HTTP 和本机原业务库 | [原联合验收](../operations/evidence/investigation-v2-site-20261212-01/README.md)通过真实登录、队列一致、空态、缺案及刷新。后续 Kafka 案例已验非空同案。自然业务实案另验 |

## 采集来源和新旧批次

- **新批只允许采集源的 `source`、`connector_type` 以 `lyc` 开头。** 两项都按配置识别，来源和租户关联留在后台。其他进入字段均不得带测试痕迹，包括题名、正文、标识、主机、用户、命令、产品名、命题、下一步和答案。这个要求也适用于脚本、人工输入、派生记录和展示文字中的业务值。只核对来源前缀不够。
- **下列快照和隔离演练均按旧批查阅。** 合成输入、真实数据库、真实模型调用可同时存在。脚本直接登记的题目和答复不能证明普通建案流程会自动产生这些记录。旧批没有按上述全字段口径重新验收，不改原件、原答、失败或来源，不计入本轮新批通过项。
- 核对新批要从本批采集和关联凭据出发，在本机检查全部进入字段，再沿告警 → 事件 → 人工升级的 Case → 同案原题核对版本、处理和读回。后续新增或更正沿在办调查核对。缺少来源、实际执行或同案证据时保留未验。业务值、原件、截图、日志和从数据提取的摘要只留受控本机，交接只列结构、通过状态和非私密路径。

## 4177 可以直接查看的记录

以下为本批之前的留存记录。

本次通过本机 Chrome 逐一打开下列 **18 个短链接**，均唯一命中对应登记，详情路径一致。逐页实点“当前记忆”或“War Room”，核对目标位置和专题栏目。取材与首答另核对工件入口。只读检查，没有重跑原批次。

短链接指向工作台，`#memory-current`、`#memory-changes`、`#memory-question-N` 属于打开后的详情页。需要保留当时版本时，点“单独打开”保存详情地址。查看本机当前登记版本时用下表短链接。

| 想核对什么 | 直接打开 4177 | 查看方法与边界 |
| --- | --- | --- |
| 在办事件跟随、原题跨轮复核 | [新增告警入案](http://127.0.0.1:4177/#inflow) · [原件换版](http://127.0.0.1:4177/#replacement) | 从“本次变化”看前后状态，再到“当前记忆”回查上次答复、原轮次和字段版本。区分新成员入案与原材料变化。[两份快照说明](../operations/evidence/investigation-memory-4177-20261212-01/README.md) |
| 组织下一轮材料 | [首次取材](http://127.0.0.1:4177/#context) · [复验](http://127.0.0.1:4177/#context-final) | 从原题到“工件原件”对照整案与分批取材。隔离 PostgreSQL、LangGraph、本机嵌入及 Qdrant 验过检索和来源，历史参考与本案依据分开。[取材回执](../operations/evidence/investigation-context-20261212-01/README.md) |
| 一次作答及定向补核 | [首答](http://127.0.0.1:4177/#answers) · [补核](http://127.0.0.1:4177/#followup) | 首答查请求、原答与逐题核验工件，补核看原题下的前后对照。使用真实生成，仍有方向分歧。候选、退回和正式回答分别读取。[首答](../operations/evidence/investigation-answers-20261212-01/README.md) · [补核](../operations/evidence/investigation-followup-20261212-01/README.md) |
| 固定题刷新与失败保留 | [更正前后](http://127.0.0.1:4177/#hindsight) · [调用上限](http://127.0.0.1:4177/#hindsight-budget) · [独立计量](http://127.0.0.1:4177/#hindsight-counts) · [调用计划与复核](http://127.0.0.1:4177/#hindsight-plan) | 在原题下展开各次刷新和调用计划。四份独立快照分别保留文档解析、调用受限、计量及字段核验记录。未发请求、结果未知和事后离线复核分别看。[Hindsight 验收](../operations/evidence/investigation-hindsight-20261212-01/README.md) |
| 对争议方向作人工复核 | [补核后](http://127.0.0.1:4177/#directions-followup) · [固定题刷新后](http://127.0.0.1:4177/#directions-refresh) | 查看原标注、模型方向、人工意见和正式答复。两组均从上批原件恢复并模拟人工输入，验证未决也能留档。真实争议仍待裁定。[复核回执](../operations/evidence/investigation-directions-20261212-01/README.md) |
| 分批核查与综合 | [替身](http://127.0.0.1:4177/#batches-stub) · [本机模型](http://127.0.0.1:4177/#batches) | 展开各包的核查和综合步骤。替身走到综合候选，本机模型有方向分歧，未发起综合。不能合并成一次通过。[分批对照](../operations/evidence/investigation-batches-20261212-01/README.md) |
| 后续入案、沿用、人工确认 | [增量续查](http://127.0.0.1:4177/#incremental) → [逐题确认](http://127.0.0.1:4177/#confirmed) | 先看旧包复用来源和新增核查，再核对候选、人工确认与更新后的题答。增量用替身，确认由脚本模拟。确认后仍可尚无定论。[续查](../operations/evidence/investigation-incremental-20261212-01/README.md) · [确认](../operations/evidence/investigation-confirm-20261212-01/README.md) |
| 综合消息压缩与展开 | [压缩回查](http://127.0.0.1:4177/#compression) | 展开“跨批综合”下的压缩记录，按引用回到相应版本的支持依据和反证。验证替身路径的来源保留，未验真实综合质量。[回执](../operations/evidence/investigation-compression-20261212-01/README.md) |
| 交班、改派与题答来源 | [War Room](http://127.0.0.1:4177/#war-room) | 看本段进展、分工变化及下一步。点题名进当前回答，点记录号看前后状态，点依据查原件。分派变化与问题版本分开。仅有共享投影的快照提供该入口。[首屏验收](../operations/evidence/4177-war-room-handover-20261212-01/README.md) |

## 隔离验证和可运行入口

以下链接指向既有回执或脚本。**查原记录直接打开回执。** 运行历史脚本可能新建容器、恢复受控导出、写入隔离库或发起模型调用。表中模式用于识别原验证路径，本次只查脚本和证据，未执行历史批次。新口径验收另用独立输入与批次，不直接沿用旧脚本中的业务值。

| 功能 | 已有证据及入口 | 复验所需条件和未覆盖项 |
| --- | --- | --- |
| 冻结目录、登记题答、分派与更正 | [目录读回](../operations/evidence/investigation-catalog-20261212-01/postgres.md) · [案内保存](../operations/evidence/investigation-memory-20261212-01/README.md) · 保存脚本（本机留存 `../operations/evidence/investigation-memory-20261212-01/run.sh`） | 项目 Python 和独立 PostgreSQL。目录脚本仅在原验证机。按案、轮次、问题和版本复读原件。覆盖显式写入、历史与幂等，普通流程首次自动登记仍须独立证明 |
| 跟随和影响范围 | [入案](../operations/evidence/investigation-inflow-20261212-01/README.md) · [扫描跟随](../operations/evidence/investigation-inflow-auto-20261212-01/README.md) · [跨轮复核](../operations/evidence/investigation-recheck-20261212-01/README.md) · [换版](../operations/evidence/investigation-revision-20261212-01/README.md) · [替代版复答](../operations/evidence/investigation-replacement-20261212-01/README.md) | 各批独立库内显式构造关联、触发跟随或更新，自动检查使用输入拦截替身。核受影响题暂停、旧答仍可读、未涉及题保留。未证明常驻消费、即时传播或自动复答 |
| 检索、生成与组件 | 取材脚本（本机留存 `../operations/evidence/investigation-context-20261212-01/run.sh`） · 首答脚本（本机留存 `../operations/evidence/investigation-answers-20261212-01/run.sh`） · 补核脚本（本机留存 `../operations/evidence/investigation-followup-20261212-01/run.sh`） · 刷新脚本（本机留存 `../operations/evidence/investigation-hindsight-20261212-01/run.sh`） · [三路开源对照](../operations/evidence/investigation-oss-20261212-01/README.md) | 取材涉及嵌入、向量库和本机配置。首答、补核 `supplement`、刷新 `refresh` 涉及真实调用。补核 `restore` 只还原到隔离库。Hindsight、Graphiti 和 Lossless Claw 的独立验证不代表正式链路已启用 |
| 候选、复核与复用 | 方向复核（本机留存 `../operations/evidence/investigation-directions-20261212-01/run.sh`） · 分批（本机留存 `../operations/evidence/investigation-batches-20261212-01/run.sh`） · 续查（本机留存 `../operations/evidence/investigation-incremental-20261212-01/run.sh`） · 确认（本机留存 `../operations/evidence/investigation-confirm-20261212-01/run.sh`） · 压缩（本机留存 `../operations/evidence/investigation-compression-20261212-01/run.sh`） | 方向复核的 `refresh` 和 `followup` 还原对应旧导出，不调用模型。分批 `stub` 为替身，`local` 会调用本机模型。续查、确认和压缩各有 `prepare`、`verify` 模式，需按各自原输入条件核对 |
| War Room、产品 HTTP 与图谱 | [改派](../operations/evidence/investigation-war-room-20261212-01/README.md) · [交接索引](../operations/evidence/investigation-handover-20261212-01/README.md) · [合成身份产品联调](../operations/evidence/investigation-war-room-http-20261212-01/README.md) · [图谱实点](../operations/evidence/investigation-graph-entry-20261212-01/README.md) | 交接脚本（本机留存 `../operations/evidence/investigation-handover-20261212-01/run.sh`） 的 `verify` 依赖受控导出和隔离 PostgreSQL。产品联调另需临时平台和前端。图谱的查依据、看关系、看变化、找线索已有隔离演练，临时预览地址不作为常驻入口 |
| 阶段报告、正反证和实体 | [草稿](../operations/evidence/investigation-stage-report-20261212-01/README.md) · [证据](../operations/evidence/investigation-report-evidence-20261212-01/README.md) · [实体](../operations/evidence/investigation-report-entities-20261212-01/README.md) | 各批脚本 `verify` 在隔离库核对更正前后的版本。证据和实体回溯依赖已保存草稿及同版材料。这里只提供内部验收记录，未证明报告发布、整案采用或报告组合图已上线 |

## 如何复查

1. **只读快照。** 先从表格点入，核对选中案件、详情栏目和原件跳转。同一快照内对照题目、答复、证据及变化序号。切换执行轮次不会改变整案记忆的导出时点。若 4177 不在线，按[原站复验说明](../operations/evidence/investigation-memory-4177-20261212-01/README.md#本机复验)核对静态目录和监听状态，避免重复启动或重做导出。
2. **检查页面。** 在仓库根目录使用已有 Chrome 和可解析的 `playwright-core`。下方入口检查（本机留存 `../operations/evidence/4177-war-room-navigation-20261212-01/browser.cjs`）只访问本机站点，覆盖筛选、确认、历史、原件和窄屏。需要比较更新前的详情时，另按[首屏检查](../operations/evidence/4177-war-room-handover-20261212-01/README.md#本机复验)传入本机留存的旧索引。两项均无需模型或数据库。

   ```sh
   node docs/operations/evidence/4177-war-room-navigation-20261212-01/browser.cjs http://127.0.0.1:4177/
   ```

3. **核对隔离验证。** 从相应回执确认依赖、上批保存范围、脚本模式及是否会调用外部组件。只有仓库代码时不能重建原机私有导出。获准开展新批后，在独立目录和隔离库按新口径准备输入，比较保存后新连接的读取、历史原件及缺失态。日志留在 `.local`，只清理本批临时资源。不要把演练副本导入常驻库。
4. **核对常驻站。** 先核对 4188 登录和案件页面地址。真实登录及站点读回以[站点记录](../operations/evidence/investigation-v2-site-20261212-01/README.md)为准。有可读案件后，按[同案只读检查](../operations/evidence/investigation-v2-site-20261212-01/06.md#可复用检查)和[产品读链](v2-memory-handoff.md#本轮读链的直接验收)，对照同一案、同一记忆位置的服务、原生 `GET /api/v1/socai2/cases/{case_id}/war-room`、平台 GET 与页面。图谱从“案件详情 → 案件材料 → 案件关系图”进入，也可点 War Room 原题的“查依据”。队列为空、案件无记忆、缺少引用及读取失败分别记录。

同案流程与读回的结论以各批回执为准，未评估模型准确率。继续跟踪[单包作答与补核](current-issues.md#调查-v2-单包作答的漏核和方向冲突)、[分批核查的方向分歧](current-issues.md#调查-v2-分批核查的方向分歧)、[刷新受限和旧快照的配置身份缺口](current-issues.md#调查-v2-hindsight-结构化题答未完成)。
