# Case 知识检索与使用交接

更新于 2026-12-10。本功能由 C2 执行检索；C3、Deep、C6 消费对应 Run 的冻结片段。用途／条件筛选、模型去重和按任务选取已随 21 `v1.2-20261112-r3` 发布并读回，见[前批用途筛选验收](../../openspec/changes/archive/2026-11-12-refine-purpose-aware-knowledge-use/validation.md)及 [PROGRESS](../../PROGRESS.md)。

当前核心`v1.2-20261113-r1`已发布按任务整理的知识输入与新导入完整JSON分块，见[核心回执](../operations/evidence/fixed-investigation-release-20261113-01/README.md)；独立HTTP同步状态以PROGRESS为准。沿用原r5分诊后同步，其本地／生产证据边界由[历史知识交接](historical-alert-knowledge-handoff.md)补充，与技术解释／取证指导共用存储，通过目的标签及适用条件隔离选择；不需要为每个用途新建物理知识库。

## 输入、检索与消费

| 位置 | 目标与输入 | 输出与边界 |
| --- | --- | --- |
| C2 技术解释 | 冻结材料中的命令、进程、动作；标题/规则明确标为 source_label；使用 technical_explanation 模板、资料类型与目的标签 | 技术功能、适用条件及解释边界的片段；不证明本案发生、恶意或授权 |
| C2 取证指导 | 同一冻结材料，使用 investigation_guidance 模板及独立类型/标签过滤 | 日志、字段、上下文及验证方法片段；模型建议仍只能用当前合法候选执行 |
| C2 历史案例参考 | 冻结事件时间、主题、排除本案成员，按historical_case_reference独立筛选 | 原历史范围内的观察、判断和人工原文，不能证明本案事实 |
| C3 | 按当前问题选取本轮片段及必要原文引用 | 有依据的解释、未知与最多两项补查；引用不等于合理使用 |
| Deep | 当前问题与依赖可见的本轮片段 | 回答、交接或合法候选选择；本次不新增动态再检索 |
| C6 | 必要事实、对应业务问题的知识、有效前序及其依据；工具只给业务结果 | 结论/建议和引用；失败结论保持未采用，知识不成为独立案件观察 |

已部署的[用途筛选与任务选取](../../openspec/changes/archive/2026-11-12-refine-purpose-aware-knowledge-use/tasks.md)：每个有主题的成员三个目的，相同目的／文本／命名空间／过滤范围与适用字段合并，最多 12 条查询；每次最多获取 8 个候选，技术／方法最多各 2 块，历史最多 1 卡，余弦阈值保持 0.45。相似度只排序候选，不能绕过适用条件。C2 复用原工具额度与来源排序，不循环补搜；无主题、未接入、未查、原始查空、全部筛除、失败分别记录。

文档沿原入口使用 `knowledge:<目的>` 与 `applies:<字段语义键>=<值>` 标签。例如 `applies:ocsf.process.name=powershell.exe`，路径与规范化由 profile 定义。至少一个主题条件匹配且无冲突；声明条件缺失时排除，明确带 `applicability:generic` 的技术／方法资料可保留未知条件，但仍须主题匹配且无冲突。旧文档不自动改标，仍可直接读回。

C3／Deep／C6 按块身份和内容版本去重，原检索行保持；`source_map[].knowledge.origins` 记录所有原路径和用途。Deep 的可选目的为取证指导／历史参考，按问题成员与原查询主题映射选取，历史空成员范围不代表全案通用；前序引用的卡片及其分诊／反馈原角色优先恢复。C6按同一业务问题的用途和原成员选择未决问题的可选知识；Deep/C6授权问题默认不追加可选知识，前序必要引用仍恢复。知识上限分别为 12,000／8,000／8,000 字符，预算不足省略整条可选内容，不裁正文；必要依赖仍受现有整体输入上限约束。

固定流程知识筛选和接收修复已随核心r1发布：已选知识按适用成员作参考，不计本案成员/结论/影响的直接观察覆盖；C3/C6接收与纠错一致。合并条目的目的、成员范围来自同一origin，必要前序引用依赖保留。[05批](../operations/evidence/fixed-investigation-20261112-05/README.md)已有实际导入/索引、知识引用保存读取，C6拒收原答不追认；[10批](../operations/evidence/fixed-investigation-20261113-10/README.md)已保存并采用C6，但知识合理使用仍未通过。

知识正文整理已包含在核心r1：新导入可无损解析的完整JSON对象/数组保留一个原文块，普通文本仍沿既有分段，超过索引上限仍拒绝、不扩大预算。C3/Deep/C6按已识别结构选择说明、平台、日志及核查方法原文，内部对象/版本字段留后台；普通正文及未知结构不做语义改写。845字符原文生成448字符[模型正文](../operations/evidence/model-input-selection-20261112-05/knowledge-model-content.txt)的旧离线记录保持；随后05批的实际导入/索引与10批的实际消费分别有独立证据。

旧碎片不自动合并或重写；完整原件需显式重新导入/索引。HTTP字段、关联和存储表不变，新导入返回块数可能变化。API分块与处理侧投影已经一同进入已发布核心，独立HTTP沿冻结来源同步。最新10批中C3、影响Deep、C6各选入一张448字符卡，授权Deep没有附加可选卡；进入输入不等于正确使用，NOT_PASSED保持。

## 作者如何标注取证指引适用的调查题

本机已验收到 C6 的输入组装。[同材料对照与工作台回查](../operations/evidence/case-authored-question-guidance-20261209-02/README.md)

在知识导入的 `tags` 里保留现有取证指导用途标签，再按配置的适用条件前缀填写 `question=<调查题 ID>`。例如，本机 profile 使用 `applies:question=member_relationships` 表示该指引用于核查成员关系。适用多道题就添加多个标签。知识作者使用案件问题合同里的稳定题号，每个 Run 的实际题目和成员范围由 C1 冻结。程序生成的 `coverage` 不接收取证指引。

C2 在向量入围后检查题号、查询成员和文档声明的技术条件。题号匹配且其余必要条件均满足，才可按该题选入。缺少题号的既有文档沿用技术主题匹配。知识回执的 `applicability.declared_questions` 保存作者声明，`applicability.question_scopes` 保存本次实际命中的题号与成员；在工作台的 C2 知识查询里可以核对候选、原文、标签和版本。

同一文档版本的正文在一次模型输入里只出现一次，`purposes[].question_ids` 显示该次任务适用的题号。单题深查按本题选材，整案收尾按仍需核查的问题选材。已有判断显式引用的方法可沿冻结引用恢复，来源角色为方法指导。现行问题级用途策略对授权题另有限制，作者标签不能扩大它。

多篇文档竞争时，C2 按本次同一用途查询的候选顺序检查适用条件。通过条件的候选占用配置中的 `limit`，名额已满的适用候选在回执中记为 `purpose_result_limit`。不同题号的取证指引共用该次查询的名额。Deep 从本轮 C2 已返回的知识原行按题选材。在工作台的 C2 候选列表查看排名和排除原因，在 Deep 的实际请求中查看送入的文档。有签收正文时，可再核对每句话实际引用了哪篇。[不同正文的本机核验](../operations/evidence/case-multidoc-guide-retrieval-20261209-01/README.md)

在工作台展开关系题的一句话，可点开它列出的每条支持和反证。若来源是前序分析，可继续检查前序原文的显式引用。某篇指引进入请求、未被该句显式引用时，可以从 C2 的入选知识原行查看全文与版本。[一次真实原答的点击记录](../operations/evidence/case-multidoc-guide-deep-answer-20261210-01/README.md)

C6 签收时也按题核对显式引用。问题判断的支持与反证都须有适用的本题成员，后续指令列出的每个目标成员都须能从该来源的本题范围中查到。若同一版本有多个用途，每种用途的题号和成员从同一条出处核对。范围表随后台请求保存，模型只看到一次指引正文。

在工作台打开该题的「签收回执」，可从 `invalid_units` 查到被拒收的原答位置。`c6_knowledge_question_outside_scope` 表示题号不适用，`c6_knowledge_member_outside_scope` 表示目标成员超出该题适用范围。原始回答保留该项；合法引用可从本题指令点回 C2 的知识行、版本和适用范围。[本机工作台验收](../operations/evidence/case-final-guide-citation-scope-20261209-01/README.md)

## 数据与字段对应

本项无数据库迁移，告警前后端合同不变；调查当前28表/450列来自独立的空表清理，V1 29表/462列保留作基线，见[表职责](investigation-table-scope.md)。知识表及下列存取字段不受本次模型输入整理影响。

| 信息 | 保存和读取位置 |
| --- | --- |
| 文档原文 | `public.aisoc_kb_documents`：`id/tenant_id/title/doc_kind/source_url/tags/chunk_index/chunk_total/content/created_at/updated_at`；核心r1新导入完整JSON按上述规则保留完整块，普通文本沿原分段；字段与旧数据保持 |
| 索引 | 独立 Qdrant 集合，point ID 为 PG 块 ID；payload 为 `tenant_id/doc_id/content_sha256/doc_kind/purposes/embedding_model/dimension`。hash 覆盖原文和身份/分类元数据 |
| C2 实际请求 | `run_steps.actual_args` 及 `tool_request/tool_response.actual_args.parameters.selectors[]`：`purpose/purpose_label/value/source_paths/filters/limit/score_threshold/use/profile_sha256`，仍保留成员与 object_key |
| C2 命中 | `tool_response.rows[]`：`record_id/object_key/namespace/purpose/purpose_label/use/similarity/content_sha256/limitations/record`；record 为当时 PG 回读原文，模型视图不使用 similarity/hash 作为业务依据 |
| 目标回执 | C2 `source_snapshot.sources[]` 按 `artifact_id` 关联知识工件，`source_metadata` 内保存模型/维度/集合/profile hash、`queries[]` 状态/数量/截断及 `calls[]` 请求回执；不扩展冻结 tool_exchange 顶层合同 |
| 选入依据 | selector 的 `facets/candidate_limit`；命中行的 `applicability/query_alert_ids/query_source_paths`；`source_metadata.queries[].candidates` 保存身份/hash、相似度、选入／筛除原因及匹配／冲突／未知条件，全部筛除为 `outcome=filtered` |
| 模型输入映射 | `model_request.payload.source_map` → 同 Run 知识工件 `$.rows.N`，沿用非观察 `source_label` 角色；实际请求 body 保存片段 |
| 输出使用关系 | 解析对应 `model_response` 原答中的 source/evidence/support/counter IDs；不能以输入出现代替输出引用，更不能以引用代替校验接受或质量通过 |

知识块变化或删除后，旧索引命中不能当成现有原文；回读身份/hash 不一致时失败并保留错误，不静默回退检索。当前没有自动监听文档变化或自动重建索引；改文档后对指定块显式索引。

## HTTP 与配置

可选知识源已启用且没有选用向量配置时，C2 使用冻结告警标题在本租户的流程文档中做 PostgreSQL 英文全文检索。全文来源支持的文档类型、取证指导标签及适用条件由随服务打包的规则文件定义。每行保存原文、版本指纹和实际匹配的标题字段。用途标签与文档条件均通过后，C3 才按原题、成员和预算选择。缺指导标签、条件冲突或原题不符分别记在该行的 `input_exclusion`。旧行缺少身份、版本或用途时，C3 在 `omissions[].missing_fields` 保存缺项与原行引用。[全文来源规则](../../services/api/app/socai2/knowledge-fulltext-v1.json) · [本机业务与浏览器读回](../operations/evidence/case-fulltext-knowledge-handoff-20261210-01/README.md)

- 原 `POST /api/v1/kb/ingest` 返回各块 ID；`GET /api/v1/kb/documents/{id}` 读回基本字段。既有 `/kb/query` 保持文本检索路径，不作为本次 C2 向量检索证明。
- 新 `POST /api/v1/kb/index` 请求 `{"document_ids":["块 UUID"]}`，用原认证及 settings:write 接线。成功返回 `state/profile_sha256/collection/documents/calls`；失败返回 503 与 `detail.code/document_storage_unchanged=true`，正文保存与索引成败分开。
- `SOCAI2_KNOWLEDGE_PROFILE` 指向[配置](../../deploy/local-investigation/knowledge-profile.json)。当前使用本地 `qwen3-embedding:0.6b` 原生 1024 维；不补零或截断到其他空间。配置后的源失败不会回退为文本检索成功。
- 安装/升级：确认已有嵌入服务、专用集合名及原生维度；API 和处理入口挂载同一 profile 和受控 Qdrant key，并配置所需主机 allowlist。经原导入入口保存适用资料，按返回块 ID 索引，再核真实 C2 回执。启用分诊后历史同步时，处理身份需知识表 SELECT/INSERT，按[历史卡片交接](historical-alert-knowledge-handoff.md)执行配置及增量脚本。不重建既有情报/组织记忆集合，不清库。
- 凭据只在受控文件，不写入文档、索引 payload、模型请求和页面。[生产 profile](../../deploy/aisoc21/production-v1.2.toml)的 knowledge 段定义挂载；[配置示例](../../deploy/aisoc21/production-profile.example.toml)保留显式启用说明。未配置环境保持其既有文本来源，不能据此宣称目的向量检索已启用。

## 4177

当前本地版本可从原题、深查模型节点或 C2 有效行打开该次保存的文档正文。已确认过期的索引在候选回执中保留文档标识、原索引和本次 PG 指纹。如有过期命中且本次交付零行，C2 来源摘要为 `stale_filtered`，对应的来源截断或未查范围仍独立记录。[本机实测](../operations/evidence/case-stale-guide-isolation-20261210-01/README.md)

左侧 C2 的「知识库」节点按用途展示查询、来源路径、候选选择、命中原文、摘要、相关度、实际调用和错误。全部筛除有单独说明，历史回执缺少用途时显示未记录。模型节点可查实际提示词、Schema、输入、原答、校验、错误以及知识合并和省略原因。

在模型或阶段节点选择「输出」，按单次请求查看哪些资料进了输入、原答哪一句显式引用了它，以及该字段的来源是否获签收。工作台按 Chat Completions 或 Responses 的实际正文位置读取四类引用数组，分别显示已解析但未引用、未保存原答、正文无法解析和归属无法核实。不完整原答可单列独立核实的签收片段。点击「打开本次模型原答」「打开本次签收回执」或「打开冻结原文」可查对应工件。查看页面只读取已保存记录。[字段及浏览器核验](../operations/evidence/case-knowledge-response-protocol-20261210-01/README.md)

前批用途筛选的本地一次流程有 9 条查询／5 行（3 唯一块），排除 6 次条件冲突和 2 次过期卡候选，跨目的正文合并 2 次。6 次模型调用的原答保存；C6 纠正仍拒收，Result partial/rejected、conclusion=null，模型质量 NOT_PASSED。前序已接受结果未引用知识、两个 Deep 为全案问题，因此知识依赖恢复及缩小问题范围只由直接检查支持，不能扩大实际链路结论。该批生产 7 次业务 HTTP 与 3 个只读目的查询通过，4177 当时 39 份记录，浏览器实际显示筛除与合并关联。前批失败及回执保留，不据条件过滤宣称合理使用质量通过。A/I 新检索、Deep 动态再检索、独立处置检索及自动消费不在本次交付范围。
