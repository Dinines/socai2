# 调查 V2 · 首轮和续轮按调查任务核查原题

## 连续调查中怎样核对原题的人工材料

2026-12-14 · `investigation-v2-continuity-20261214-01`。前批[本机真实模型](../../../../docs/operations/evidence/investigation-v2-war-room-kafka-20261214-02/README.md)已完成自由提问、委托核实、反馈提交和手动首查。原题模型明确采用反馈并说明理由和局限，内部有 1 份可办候选，未执行人工确认。整案报告中有问题引用了该反馈，无法据此推断整案判断因它而变化。独立的「回应此问题」未在该次录入。[第一步已在本机装载](../../../../docs/operations/evidence/investigation-v2-continuity-20261214-01/README.md)，从候选可回查该次修订。[第二步已通过受控验收](../../../../docs/operations/evidence/investigation-v2-continuity-20261214-02/06.md)，真实模型使用独立回应须另验。第三步只完成受理设计。早期计划若与本节有差异，以本节区分的现状和后续设计为准。

### 哪些变化会进入下一轮

用 `case_id / question_id / version` 识别某案某版原题，`assignment_version` 只记录跟进人。案内序号可因其他题变化而推进。受理绑定任务和当时范围版，实际执行再按 `task_id / attempt_id / run_id / context_artifact_id` 固定 C1，包括适用成员和原件版本。冻结后发生的变动留给后轮，查看当时结论按原轮回查。问题的当前答复、模型候选和整案采用判断分别读取。

| 输入 | 现有调用与记忆变化 | 何时调查 |
| --- | --- | --- |
| 同事件有新告警 | [refresh_current → follow_current](../../../../services/api/app/socai2/case_update_scanner.py) 仅跟随接收该事件的在办案，排除链内已归属和已排除成员。`Allocator.receipt → append_incident_inflow → apply_change` 记本批新增、受影响题和原件定位。固定成员题不因范围外到达而失效，尚未冻结范围的自由题按首次 C1 定范围 | 先收材料，再按在办资格、活动策略和业务变化判断。启用活动策略时，普通累积沿首次待处理时间等到期，实质变化或有效业务信号在符合条件的扫描受理，无变化跳过。仅收到一条新告警不保证立即调用 |
| 原件换版或字段更正 | [refresh_revisions](../../../../services/api/app/socai2/investigation_memory_store.py) 对有效依赖调用 `find_revisions`。同一告警不增加成员。连续版本字段值、类型和角色未变可保留原依据。发生变化或无法核实则记录 `MaterialRevision`，涉及的题保留旧答位置、暂停旧依据并记待核字段。显式 `FieldCorrection` 撤下原字段，保留更正原因和历史 | 换版和新成员分别沿 `pending_revision_sequences / pending_inflow_sequences` 进入有资格的后续核查。只记录更正不直接调模型，缺替代字段或不能证明范围连续时保留原因，不自动把更正当成新证据 |
| 人工提出新题 | `open_human_question` 保存登记、首任和待查标记。改派只变分派版。追问另有题号，父题答复和委托不会自动继承 | 手动「立即调查」与到期 `check_updates` 共用 [accept_question_work](../../../../services/api/app/socai2/investigation_question_work.py)。未认领且可核的题即使没有新告警也可首次受理。已认领按原任务回查，单纯再选目录、改派或刷新页面不重复调用 |
| 委托核实后提交结果 | `HumanTaskService.write` 将任务创建时的原题号与题版留在创建活动。后续修订保存完成者、时间、结果原话及明确范围。`freeze_task_feedback` 在 C1 取该案当前可用的已完成修订。普通人工任务可供整案参考，不能串到某一道题 | 保存时不调模型。有效结果正文、范围或来源变化可通过 [business_view](../../../../services/api/app/socai2/case_update_inputs.py) 进入整案变化比较。整案启动不保证已查过的原题再次入选。本题修订过期后怎样续核见下文 |
| 独立人工回应 | [save_reply](../../../../services/api/app/socai2/investigation_replies.py) 核当前题号及题版，或当前整案判断及修订，仅追加活动。`freeze_replies` 按案锁下的已提交原话区分当前版、历史版、范围不适用和安全限制。题下回应只给同题，整案回应不进题包 | 不创建任务、改变题版或正式答复。单独回应在保存和到期时均不触发。另有新材料、新问题或手动调查时按实际选择的对象参考，不承诺每轮重查原题 |
| 人工修改整案判断 | [assess](../../../../services/api/app/socai2/case_adoption.py) 校验预期判断和范围版，追加人工结论、原因和前版指针，保留原判断。题级确认只更新该题 | 改判本身不启动模型。后续结果单独保存，[自动采用检查](../../../../services/api/migrations/137_socai2_human_assessment.sql) 保护人工版及运行中更新的判断。人工比较来源、差异和适用成员后，经 `preview_result_adoption → adopt_result` 显式选择新结果 |
| 成员容量满且仍有新成员 | [save_handoffs → read_handoff → freeze_handoff](../../../../services/api/app/socai2/case_successor_handoff.py) 绑定前案、记忆截止序号、未决题、原答和正反依据位置、已采用判断、原回应与活动。已暂停的答复只留历史位置 | 续案独立首轮。前案仅作参考，不复制指派、人工任务、候选、采用状态或成员覆盖。上下文不足走分包或保留缺口，不能据此另开续案。详见[满额续案](#满额续案的前案参考) |

**旧答的变化。** [apply_change](../../../../services/api/app/socai2/investigation_memory.py) 只推进受影响题的版本。旧答从当前答复移到 `previous_answer_sequences`，待核题按 `historical_answers` 对照上次正式判断。撤回的字段不能再充作支持、反向依据或检索主题。不因未交付候选清除待核项。确认时核新增成员覆盖、替代版本及本人明确的判断，`AnswerVersion` 落库后才更新当前答复。无关题和历史工件保持原样。

### 题包、整案与预算怎样衔接

1. `BaselineStore.claim` 在 C1 先冻结 `first_check` 或 `memory_continuations` 等业务来源，再冻独立回应和任务来源。自由题在初次实际冻结前可以没有目录键和范围。到期扫描先查未受理新题，再决定整案变化。首次受理、题级实际选中和最终回答分别记录。
2. `C4.routing → resolve → TaskDecision.request() → prepare_context` 将冻结题号、题版、待核差集与成员交给 [ContextWork](../../../../services/api/app/socai2/investigation_context_packets.py)。不可删必查字段或唯一反向依据来塞进人工说明。按题计算完整原话成本，先装适用任务反馈，再装独立回应，各自记录实际入选包和递延包。原话不跨题，不截半句。只核过局部包时不能算本题已答。
3. 单包 `prepare_questions / review_answers` 与跨包 `prepare_batch_input / review_batch` 分别核映射。任务反馈在完整单题或最终综合时按局部引用核一次。跨包先分析原始观察，只有各必需包齐备才综合。单独回应可随局部进入，综合按原回应号去重。修订、原话、来源或依赖改变时不可沿用受影响的旧核对。原题的 `checks` 只含可绑定的材料字段，人工材料不计作直接观察。
4. 与 05 约定，整案 C3/C6 分组与同题分包分别记账。[第二批预检](../../../../docs/operations/evidence/investigation-v2-continuity-20261214-02/05.md)只在原题已选且无前置阻断时，在 `TaskDecision.final_preflight` 记录实际 C6 预估及依据，沿用 `final_reservation` 留足同轮额度。无法完成核题时保留 `TaskMemoryReceipt.reason`、已查和未核范围、最后正式版本与缺口，等后续有效触发。已受理不等于已回答。C6 只用自身冻结输入，不把候选或题级取舍当整案依据，也不自动重发失败或未知请求。 [25 条原轮](../../../../docs/operations/evidence/investigation-v2-continuity-20261214-02/08.md)因初判执行未知，在预检前停止，不能把缺省预检字段读成预留为零。

### 第一步　从候选追到当次核过的任务修订

与 02 冻结的最小增量。复用 `GET /api/v1/socai2/cases/{case_id}/war-room/actions`。原答已有取舍，办理查询现把它与同题当次任务修订一起返回。第一步不新增模型请求、写接口或表，不改旧工件、候选身份、确认请求及其哈希。06 接原生调查服务、HTTP 和 [OpenAPI](../../../../docs/integration/case-war-room-actions.openapi.json)，02 接平台转发和产品页面。

| 调用与输入 | 输出和边界 |
| --- | --- |
| [read_actions](../../../../services/api/app/socai2/investigation_war_room_actions.py) → `candidate_index / candidate_choices → current_candidate(store, case, state, source, question_id, lock=False)` | `load_candidate` 由 `source.kind / analysis_id` 复核原始请求、响应、题级检查及单包或综合签收，得到 `review, mapping, result_artifact_id, context`。沿原 C1、题版和材料校验；仅 C6 中断时沿既有独立完成凭证，不以整轮状态代替原题核验 |
| [verify_question_additions](../../../../services/api/app/socai2/investigation_task_feedback.py) 已核冻结重建和当前修订，返回同题已送入的来源映射 | `context.sources[review.question].task_feedback[]` 只取 `reason=task_feedback` 且有实际入选包的记录。核 `original.update_context.question_task_origins[task_id]` 的原题号、题版、修订 ID、`original.tasks[task_id].revision` 的实际序号、完成状态、人工角色、范围、成员材料及原话指纹。只在同一准备工件和题别名内按 `ref` 与 `review.feedback_checks` 一一相配，不靠顺序、正文相似、标题或最新任务列表 |
| `CandidatePreview.feedback_sources` 作为内部只读映射，保留原有 `feedback_checks`。由 [candidate_option(case_id, preview)](../../../../services/api/app/socai2/investigation_war_room_options.py) 逐项投影 | `questions[].candidates[].feedback_checks[]` 按原答顺序输出下表六字段。外层 `question_id / version` 和候选 `option_id / run_id / version` 不变。不得把新字段写回 `QuestionReview`、原题答复或确认指纹。原始局部编号不对外 |
| 02 用 `/cases/{caseId}/tasks?task={task_id}&revision={task_revision_id}` 跳转到原修订 | [GET /api/v1/socai2/cases/{case_id}/tasks/{task_id}/revisions/{revision_id}](../../../../services/api/investigation_http/external_routes/tasks.py) 读该版正文、原范围、完成人和时间。详情不可读时显示无法回查，不回退到当前修订。只展开、取消或查看历史不写业务记录 |

| `CandidateFeedbackCheck` | 类型与取值来源 |
| --- | --- |
| `task_id` | UUID，同案已验冻结任务 |
| `task_revision_id` | UUID，来源的 `revision_id`，详情定位使用它 |
| `revision` | 正整数，该任务当次修订序号，供人查看 |
| `decision` | 原答的 `adopted / partial / pending / not_adopted`，分别表示采用、部分采用、仍待核、未采用。只解释本题对该份反馈的取舍 |
| `reason`、`impact` | 两个非空字符串，逐字保留原答的理由和影响，不从候选正文抽取或补写 |

新原生返回数组。无反馈、整条未选入或旧工件没有逐项核对记录时为 `[]`，仅表示没有可展示的取舍。旧原生服务可能缺此字段，平台按旧合同兼容。已有取舍却来源缺失、错题、重复、角色不符或原答缺项时，沿 `memory_candidate_invalid` 拒绝该候选，不用空数组掩盖。任务后续修订变化走 `memory_candidate_stale`。提交 `POST …/questions/{question_id}/confirm` 仍由 `_append → current_candidate(lock=True) → confirmation_command` 在案锁内复验，正式答复沿原指针回查。

**第一步验收。** 用隔离库分别核正常签收与仅 C6 中断后的可办候选。对照原答、`QuestionReview`、内部预览、原生 GET、平台透传和原修订详情，六字段须完全一致。两条任务正文相同而修订不同，打乱来源顺序仍各指原版。改派不改题版或冻结来源。改任务修订后，旧选项查询和确认都拒绝。错题、漏项与伪造引用拒绝。没有反馈的旧包仍按旧流程读取。只读前后核同一操作键、题版、候选键、原工件摘要、正式答复和模型调用数未变。原生合同对照运行时 OpenAPI 和既有五个办理操作，再交 02 核相同题版的页面入口。

### 第二步　独立回应如何影响原题

[第二批隔离验证](../../../../docs/operations/evidence/investigation-v2-continuity-20261214-02/06.md)覆盖单包、跨包综合、获准纠正、候选复验和原题确认。现有外部接口不新增字段。「回应此问题」是面向某一题版的人工陈述。「交给人核实」的结果来自任务修订。即使两者内容相同，来源、范围和核对结果仍分别保留。整案判断的回应只走原整案路径。

| 处理位置 | 输入与选择 | 产出及验收 |
| --- | --- | --- |
| [freeze_replies](../../../../services/api/app/socai2/investigation_reply_context.py) | 案锁内读取人工回应和当时题版，按来源、适用范围、内容保护区分可用、范围外和未入选。包含题级回应的新 C1 在 `update_context.question_reply_review` 记 `socai2.question-reply-review.v1` | `human_replies` 原回应含作者、原文、时间和目标。无版本标签的旧 C1 按旧协议重建，不回填核对，不借用之后的新回应 |
| `select_reply_inputs(context, sources) → question_reply_sizes(selected, sources) → attach_question_replies` | 只取同案、同题、目标种类为 `question` 的回应。当前题版优先，然后按原有时间顺序从近到远选择，历史只保留带 `historical` 标记的背景。先保住必要观察，预算算到完整回应和引用开销，不为此多拆一个模型请求 | `PreparedContext.sources[q].human_replies[]` 记录 `reply_id, author_id, position, target_kind, question_id, version, version_status, reason, packets, deferred`。位置指向本次 C1 回应数组，从 1 开始。只在整条装入时保存 `statement_sha256`，只有当前版实际入选者才保留 `ref`。预算不足记 `packet_budget`，不能冒充本轮已核 |
| [单包](../../../../services/api/app/socai2/investigation_answer_review.py)、[分包](../../../../services/api/app/socai2/investigation_batch_projection.py)及[允许的定向纠正](../../../../services/api/app/socai2/investigation_followup.py) | 模型在 `human_statements` 看到 `role, target, created_at, body`，带 `ref=qN.rM` 的当前版回应要求对照本题观察核实，说明对答复或下一步的实际影响。局部包仅用于背景比较，不作整题取舍。综合按冻结回应身份去重，取实际入选各包的并集。纠正只发需复核的原题 | [review_replies](../../../../services/api/app/socai2/investigation_reply_review.py)逐条核原答 `reply_checks[{ref, decision, reason, impact}]`，方向沿用 `adopted / partial / pending / not_adopted`，必须各有理由和影响。缺项、重复、借用他题、拿任务或观察编号作回应均拒绝本题。未被纠正的其他题保留原答。没有送入的回应不要求取舍 |
| [候选复验](../../../../services/api/app/socai2/investigation_candidates.py)及确认 | 对照实际请求、原答、核查工件和 C1，依原预算重建，按同一题包的别名一一核对。跨包检查最终综合取舍，不能用局部发现补缺 | `QuestionReview.reply_checks` 和内部 `CandidatePreview.reply_checks / reply_sources` 留下模型取舍及回指。观察 `checks`、任务 `feedback_checks` 分开。新回应不追改旧候选。确认仍指向原核查工件，不改正式题答结构 |

**触发和未核。** 单独保存人工回应不创建调查。仅多一条回应时，周期到点也不新增调查。下次有效发起才按新的 C1 取材。若收尾需要保留本轮剩余额度，题级请求未发送，保留 C1 和原题未核原因。本轮不能产生取舍、候选或正式答复。保存了 C1、生成过核查工件、实际已核、人工确认和模型答得正确是分开的结论。

### 第三步　首查后到达的委托结果怎样续核（设计，未实施）

**当前约束。** [question_work / accept_question_work](../../../../services/api/app/socai2/investigation_question_work.py) 的首查索引 `_accepted` 只允许每题一份 `war_room_first_check`。已受理原题继续返回原任务，有候选的原题也不会再首查。只把旧任务标为已办或再次调用原入口不能证明核过后补的材料。本步只定义显式续核的接口与验收，不增加轮询、不迁移旧记录、不改本批受理写入。

#### 按原题取得差集

1. 拟由 `verified_task_basis(store, case_id, question_id, version) → ReviewBasis | Gap` 定位同题同版最近一份有实际原答、通过来源复验的完整核查。依据为原受理号、Run、C1、准备与结果工件、范围版、成员材料摘要，以及逐项核过的任务修订。对照原请求与原答，按原来入包的修订重建。只核当时内容，不把今天的任务修订冒作原依据。已用反馈后续过期仍可作历史基线，不能据此确认旧候选。无可复验基线时单列缺口。超预算未入包与调用被阻断须有实际回执，无法验证的损坏工件不充当空基线。
2. 拟由 `feedback_delta(store, case_id, question_id, version, basis, *, lock) → FeedbackDelta` 查同案任务创建时的归属及其当前有效修订。复用 [任务读取](../../../../services/api/app/socai2/human_task_service.py)及[原题适用范围](../../../../services/api/app/socai2/investigation_task_feedback.py)的检查。先核题号、题版、原始授权范围和成员材料，再核状态、原话、实际完成人与来源。比较时关联任务身份、完成状态、原话摘要、规范化的适用成员和对象、时间界限及来源身份。成员集合仅排序，原文、限制和时间不能改写。记录修订 ID 和序号供追溯，不把修订号或标题变化本身算成实质差异。
3. 输出保留 `case_id, question_id, question_version, scope_revision, material_digest, basis_result_id, changes[], gaps[], delta_digest`。每条变化含 `task_id, kind, before_revision_id, after_revision_id, before_digest, after_digest`。差集按任务身份排序后对业务内容和适用范围求稳定摘要。缺口保留原阻断凭证和原因。原题版或材料已变时重新走材料变化流程，先前任务不自动转挂新题版。

| 本题上次核过的内容与当前有效内容对比 | 处理 |
| --- | --- |
| 原来未核过、现在新完成且适用 | `added`，列明新修订。原来仅递延的任务保留未核原因，同条不得同时计为已核 |
| 已核任务的陈述、适用范围或有效来源实质改变 | `changed`，保留前后指针，下一次只把适用的新陈述发给模型 |
| 已核任务明确撤回、重开或不再适用 | `withdrawn`，保留撤回及原依据位置。旧陈述不作为有效输入。读取失败不能推断为撤回 |
| 仅改标题、跟进人、操作键，或追加独立回应 | 不产生任务差集。既有候选仍按当前修订严格验真，旧修订失效后不可直接确认 |
| 已正式答复并推进题版、其他题目、普通任务或从未适用的记录 | 不形成新题版的任务增量。原正式答复和整案人工判断继续保留 |

#### 显式受理和复验顺序

| 入口 | 计划行为与结果 |
| --- | --- |
| `question_work(...)` → `feedback_delta(..., lock=False)` | 在既有首查索引之外读取续核记录，只在有效变化或可复验的未核缺口存在时给在办原题显式续核机会。原首查尚未结束、在途执行未知或来源不可复验时，保留原任务和阻断状态。禁止把受理当成已作答 |
| `accept_question_work(..., question_id, expected_version, operation_key, actor_id)` | 人工入口先按旧 `war_room_investigate` 的操作键和意图核原回执。同键同请求原样返回，冲突沿原错误拒绝。只有显式请求在案锁内核当前题版、范围和差集。仅因这项变化到期扫描不派发新的题级续核，已有整案判变规则不变 |
| 拟增 `accept_feedback_recheck(store, case, question, basis, delta, actor) → task_id` | 去重键含案、题、题版、范围版、材料摘要、基线结果及差集摘要，显式缺口再含其固定原始凭证。命中相同差集时复用原受理，即使用户换了操作键。不同差集须在上一笔状态已知且核对新基线后再受理。无差集无缺口沿用原任务。新任务与独立的 `war_room_feedback_recheck` 受理记录在案锁下同事务提交，记录源首查号和实际选材修订。保留原 `_accepted` 的按题唯一约束，新增续核索引按差集键查询 |
| [派发取证](../../../../services/api/app/socai2/analysis_dispatch_store.py) → [C1 绑定](../../../../services/api/app/socai2/investigation_first_check.py) → [原题选择](../../../../services/api/app/socai2/investigation_task_memory.py) | 旧任务继续按 `read_work` 核首查。续核必须有独立受理和真实任务绑定，不能把一次普通周期无变化当新受理。冻结时重读同题版、原范围与实际修订，逐项复验，变化或不可用均留缺口，不能静默替换输入。另存续核凭证和原题来源，不改旧 C1 或首查受理 |
| [候选证明](../../../../services/api/app/socai2/investigation_first_check.py) → [办理进度](../../../../services/api/app/socai2/investigation_war_room_progress.py) | 续核用本轮受理、尝试、Run、题版、材料及真实原答逐层回指。只有确实签收的新候选供复核。旧候选不得覆盖新核查，未生成时说明原因。人工确认仍需原题与修订有效，不能自动改正式答复或整案判断 |

**后续写入验收。** 用同一在办原题首查，补一份适用的人工任务反馈，保存零调用，显式发起一次。以不同操作键再点，同一差集须复用同一任务。签收后对照原题请求和原答的任务修订，验证改内容和撤回各自的差异与失效，元数据变化不派发，旧首查仍可回读。另核同案其他题、已正式答复的新题版、仅回应的周期和整案人工判断保持原状。以上结果须在后续专门实施后实测。

## 直接提问的记忆与实际作答

本节细化[提出问题与人工任务怎样配合](war-room-product.md#提出问题与人工任务怎样配合)。保留既有目录题、建案目标和按题受理。新问题不要求先有基础调查、目录或已知可用证据。范围限案内记忆、首查和既有材料变化后的原题续查，人工任务关联与产品办理由 05、02 负责。不改变基础调查题集、告警字段、外部数据源、模型预算或时限。

### 登记和首任跟进

05 在原生办理层核当前案、用户和可选目标，把目录选项还原到真实 C1，把下列字段传给 `OpenHumanQuestion`。身份从登录态取得。调用 `investigation_memory_store.open_human_question(store, case_id, command, actor)`，返回原 `MemoryReceipt` 和首次分派序号。人工题号按案和登记操作键稳定生成。

| 登记来源 | 输入及冻结 | 原文和历史 |
| --- | --- | --- |
| `manual` | 仅 `operation_key, proposition` 必需。可给 `next_step, assignee_id`。无目录的源轮次、C1、目录键、路径、范围均为空 | 标题使用提问原文。无证据要求时留空，不造取材包 |
| `catalog` | 在上述字段外成组传入 `run_id, context_artifact_id, question_key`，核同案同轮原题及业务角色 | 原题干、证据要求、适用范围和实际方向分别保留。不同方向各有题号。相同方向重复登记不增加记录 |
| `followup` | 成对传入 `parent_question_id, expected_parent_version`，不得与目录三元组混用 | 读取同案父题并核题版，保存 `parent_question_id, parent_version`。父题原答、跟进人、候选和任务不复制。按登记前一序号可回看父题当时记录 |

在案锁内原子写入 `opened`、首任 `assigned` 和待查登记。跟进人缺省时取登录人，明确指定同一人等价。登记序号为 `receipt.sequence`，首次分派序号为 `assignment_sequence = receipt.sequence + 1`，成功时为该案最新记忆位置。题版与分派版独立，初始各为 1。改派仅推进分派版。确认失败、错父题版本、非法来源和不可选人员均不留下半笔记录。原键核人、案、原文、来源和跟进人，同键同请求再读首任分派，不因后续改派重写历史。已有旧键继续走 `OpenQuestion`，旧事件无新登记标识，保留原序号和分派历史。仅保存、查看、回应、分派和任务反馈不调用模型。

### 执行和回读

1. 复用 `investigate_question` 和到期扫描的案锁、原业务键、原策略及任务回执。无目录题按案内真实题号、登记序号、题版、当时案范围和成员材料指纹受理。已认领题不重复派发。仅有回应和改派不另开调查。无有效材料可核时保留阻断原因，不能借用另一题。
2. 首次进入实际 C1 时，在 `update_context.first_check.questions[]` 固定人工题号、原始命题、题版、实际范围和路径，记录任务、尝试、Run 及 C1 工件定位。独立题和追问不加入 `context.questions` 的基础题集，不捏造历史来源轮次。登记事件始终不变。按题保存该次真实冻结定位，重放到相应记忆位置后仅供内部取材和后续引用使用，原始提出来源仍为 `manual` 或 `followup`。后续真实材料入案按原题创建待核差集，已有作答和原件仍按原轮回看。
3. 执行器按实选题号在 C4 路由后、C6 前走原核题计划。原文 `proposition` 定义本题需要核对的判断，目录要求仅用于对应的目录题。提问、查证建议和回应均不能作观察证据。主模型实际请求仍按题提供核查范围、相关原字段、已存人工参考和必要旧结论。需要返回每题方向、答案、依据、缺口和下一步。未执行、没有证据、未查到和未知保留原意。候选只在任务、尝试、原题、版本、材料及生成轮均匹配时供本人确认。不会因候选生成而改写正式答案或整案判断。

### 06 两步验收

1. 先用本批独立 PostgreSQL 无目录案验证直接登记、默认本人、改派、指定他人、错父版与同键重放。另核一条目录来源可提出两个不同方向、旧键回放不补首任。按独立读连接核原文、序号、提出人、首任、父题当时版本和旧题证据，核登记零新模型任务。
2. 存读通过后，核同案立即和到期两路受理。直接读取原始题号、C1、调用决策、实际请求和正式答案标志，核原文进入调用、题目无串用、二次到期不重发、真实新增成员沿原题进入续查。生成、计量与外查替身单独标记。05 的受信 HTTP、02 的转发、常驻加载另验。

本批 [06 验收记录](../../../../docs/operations/evidence/investigation-v2-manual-questions-20261214-01/06.md)区分非挂载候选、原位与常驻服务。02、05、06 共享本批单独创建的临时 PostgreSQL 实例和私网，各使用独立库。联合验收完成并确认各方释放连接后，只清理本批创建的实例和网络并核对。

2026-12-13 · [本机部署](#先核本机运行版本)已核，显式用户检查与[自然周期同案验收](#部署通过后走同一案)分别记录。**[周期服务接续](#持续跟随的后续接线)已实现，[240 项定向检查通过](../../../../docs/operations/evidence/investigation-v2-periodic-20261213-01/README.md#验证记录)。[本机两层自然触发与同题复核](periodic-case-flow.md)及两站读回通过。两轮整案仍为部分交付，内容质量未验。** 前批用户同案功能已验，整案部分交付，三处用量已通过实库和本机 HTTP 复核。见[任务顺序](../tasks.md#当前范围与顺序)、[原设计步骤 1–9](05-cases.md#L32)、[用户路径直接验收](#同轮接线直接验收)及[周期验证边界](#本步直接验收与部署实证)。

## 满额续案的前案参考

2026-12-14 · [处理流程与两个容量边界](../../../../docs/investigation/v2-event-case-compression.md) · [本机分步验收](../../../../docs/operations/evidence/investigation-v2-case-memory-20261214-01/05.md)。同一告警换版不增加成员。成员刚好填满时仍保留在原案，只有另有待分配的新成员才会沿现有分配链开续案。模型超出上下文或本轮预算不改变成员归属。带调查目标的首次升案仍须一次落入单案。

| 步骤 | 输入和处理 | 输出及读取 |
| --- | --- | --- |
| 在办案分配 | [跟随](../../../../services/api/app/socai2/case_relations.py)交给 [Allocator.receipt](../../../../services/api/app/socai2/case_allocation.py) 的 `followed_incident_id` 标明本次入案来源。同批既填满原案又溢出时，先按原逻辑写入新增并暂停受影响答案，再按链顺序冻结交接 | 仅对新建且有前案的分配项调用 [save_handoffs](../../../../services/api/app/socai2/case_successor_handoff.py)。与成员、接收关系、独立首轮任务共用原事务。重放读取原分配回执 |
| 绑定版本 | 用现有 `source_snapshot` 工件和 `socai2.case-successor-reference.v1` 保存根案、前案、续案、冻结时间、范围版、原案记忆截止序号和上一交接指针。按题号保留来源案、题版和原回应指纹。按已采用判断 ID 与活动版本绑定原范围和指纹 | 已有续案没有该工件时返回空，不根据今天的前案重建。下一次接续保留尚未解决的不同原题、各目录近期有效项和最近可用判断与活动引用。更早版本沿上一份工件查询，避免嵌套复制 |
| 回查与取材 | [CaseService.read_successor_handoff(tenant_id, case_id)](../../../../services/api/app/socai2/case_service.py) 返回 `reference, questions, assessment, human_replies, activity` 或空。按原案、根案、版本和指纹核对。原题支持和反证位置带原件、版本、原告警、角色和字段路径。恢复已暂停题的待核范围，保留上次回答序号，不恢复其正文为有效答案 | [BaselineStore.claim](../../../../services/api/app/socai2/baseline_store.py) 在 C1 将同一结果写入 `update_context.predecessor_reference`。后来的前案变更不改变冻结版本。前案判断仍注明模型或人工来源、适用范围和原因，回应按原题或原判断版本绑定 |
| 初判和综合 | [add_reference](../../../../services/api/app/socai2/case_successor_view.py) 在本案必查项及人工回应之后，按剩余容量提供判断、优先待核的题答与缺口、前案人工陈述和活动趋势。整项放不下或保护不通过时保留未选原因。只用于提示待查方向，原题、原告警和原件 ID 留在后台 | 不生成本案证据号，前案不增加本案成员、核查覆盖或正式答复。工具目录或封装挤占余量时撤回前案区。已知令牌容量不足时，[ModelSteps.call](../../../../services/api/app/socai2/baseline_reasoning.py) 在首发前最多整段移除一次，记录理由和初次计量，再对最终请求计量及准入。不能绕过计量失败、既有安全检查、期限或本轮预算 |

本项没有增加模型调用目的或新调用。调查的每一项正式判断仍须根据本案证据形成。调查没有自动提交前案的分派、任务或人工改判。此次只提供内部查询，外部 HTTP 合同和 War Room 不变。

## 人工回应和待查新题如何进入原轮

**要解决的问题。** 在办案没有新告警时，人工新题仍需首次调查。仅回应补充的是某一版的说明，不产生待查任务。已有答案仅在其依据受影响时自动进入待核。沿用[本版规则](../../../../docs/investigation/v2-release-acceptance.md#三项业务规则怎样验收)和[原生操作合同](war-room-product.md#给使用者的动作与原生边界)，下文 `W` 指 `/api/v1/socai2/cases/{case_id}/war-room`。

| 先验什么 | 通过条件 |
| --- | --- |
| 无新增告警 | 分别用待查新题实测立即调查、自然到期。保存时零生成。同题两路相遇受理一次，均能读回同一任务和本题结果。下次到期输入不变，无新任务和调用 |
| 只有回应，随后有真实调查 | 回应保存和单独到期均不触发，旧答不暂停。另有有效触发时，核原回应、C1、每次实际请求及读回。错版、串题、把说明当证据均不通过 |
| 新题与旧题同案 | 同轮分别看首查、受影响原题、无变化已答题。前两者各有候选或可定位的未核原因，后者不重算。只确认其中一题，另一题状态和旧版仍可查 |

**现状。** [自然周期](periodic-case-flow.md)已核材料变化后的原题接续。人工新题支持手动首查和到期受理，`next_step` 可选。独立回应已核隔离库取材，实际下轮取舍仍待验。前批[原题采用的反馈](#连续调查中怎样核对原题的人工材料)来自受委托的人工任务。两种入口需分别取证。

### 受理、执行与实际冻结

| 分层与数据方向 | 调用和落点 |
| --- | --- |
| War Room → 原生用例 → 案内记忆 | `POST W/questions` 沿 `CaseService.apply_war_room_action(tenant_id, case_id, body, *, actor, question_id=None)`。目录选项解析到原 Run、C1 和题键。保存非空 `proposition`，允许方向暂无数据。自由题、目录题和追问均可不填 `next_step`，命令、事件、回放同口径。按原回执的 `question_id, sequence` 关联提出人、题版及明确的待首查来源。无此来源的旧题不凭“未答”自动补登记 |
| 登录用户或到期扫描 → 同一受理事务 | `POST W/questions/{question_id}/investigate`，只收 `operation_key, expected_version`。原 `check_updates(executor, tenant_id, now)` 仍按在办资格和 `next_check_at` 选案。两路在任务登记前共用 `accept_question_work(store, case, *, operation_key=None, actor_id=None, question_id=None, expected_version=None, material=None)`。手动传身份、题号和题版，返回已有或新建任务号。周期传本轮材料，没有新题时返回空并继续整案判变。用户出自会话，周期沿受信扫描同事务登记，复用时保留原发起人 |
| 调度 → Case 执行器 → 题级服务 | `CaseTaskExecutor.prepare(context)` 绑定实际尝试和 C1。C2、C3、必要补查与图谱收尾后，在 `C4.routing` 提交和 C6 之间调用一次 [run_task](#同轮调用合同)。`TaskDecision.request()` 按冻结题号生成 `MemoryContextRequest` 交给 [run_investigation_memory](memory-run.md#函数输入和保存)。页面和扫描器不拼取材包，不直调模型 |
| 原轮工件 → 原生读用例 → War Room | `CaseService.read_investigation_task_memory(tenant_id, case_id, task_id, run_id)` 读 `decision, context, gaps, analysis, candidate_source, questions, calls, reason`。由 `GET W/actions` 按题关联受理、进行状态、已查范围、依据、缺口、下一步与停止原因。未绑定 Run 时只报实际受理状态 |

**请求与业务分开判同。** [原任务登记](../../../../services/api/app/socai2/analysis_task_store.py)的指纹包含操作者、来源与载荷，保留原校验。现版首查按案、题号核已认领项。以下按完整差集判同是后续续核设计，尚未覆盖迟到的任务反馈。

1. 先查发起操作的 `operation_key`。比对原案、发起身份、来源、题号与预期题版等请求内容。相同则直接读原受理，键相同却换题、换版或换人均拒绝。原键回读不重算今天的范围。
2. 新操作逐题查业务键。键取 `tenant_id, case_id, question_id, question_version, scope_revision` 和相关成员及材料版本、待核位置、相对已核范围的差集与原因（首次或依据变化）的稳定指纹。首查无需增量。操作者、发起方式、操作键、分派、回应、全案序号和处理回执不产生差集。
3. 先占用的一路建任务。后到的一路对已占、已处理或未知项沿原记录读回，不以另一身份重调 `_accept`。多题只给未占的有效项建任务。无论新建或复用，同事务写案内受理回执，保存请求指纹和逐题的“操作键 → 业务键 → 原 `task_id`”。不改原任务来源，只有实际新建的周期任务取得扫描凭据。

**C1 才确定查什么。** [原增量比较](../../../../services/api/app/socai2/case_update_inputs.py)继续处理事件和有效任务反馈。扫描器在“材料未变”跳过前查未受理的新题，[尝试开始](../../../../services/api/app/socai2/analysis_dispatch_store.py)和[最终准备](../../../../services/api/app/socai2/analysis_case_executor.py)再核本任务已受理的题。回应不进 `business_view`，不放宽停止或时限。受理只记意图。C1 在案锁内核在办、任务、尝试、Run、策略和当前材料，记录相对受理的差异，按实际输入再次判同。受理快照与实际冻结各记 `question_version, scope_revision`，由 `task_id, attempt_id, run_id` 串联。已被覆盖、错绑或失效时逐题留因，不能换题、回退建案首题或用题名猜测。没有其他有效工作则停止。

- **首次核查。** 在 C1 的 `update_context.first_check` 单列首查清单。以受理、案内题号和题版定位 `origin` 的登记 Run、C1、题键和路径，逐一核当轮目标键与路径、题干、依据要求、全案范围及材料版。冻结两端、记忆位置和首查原因。`resolve` 和 [select_questions](../../../../services/api/app/socai2/investigation_context_inputs.py) 只认已绑定条目。无增量不造 `memory_continuations`。
- **有变化的原题。** 仍按[待核清单](pending-continuation.md#多题与原件校验)逐题核 `pending_inflow_sequences, pending_revision_sequences` 及换版字段。旧答暂停，沿 `previous_answer_sequences` 取最近正式答复作历史判断，与原字段、新成员和替代版对照。没有本题换版依据时保留 `memory_recheck_material`，不能借另一题的凭据。
- **同案多题。** 立即入口限定所选题，既有显式接续保持原指定范围。普通到期检查可把尚未认领的首次清单和受影响原题合在一次 Case 任务，按案内题号去重。同题首查前已有变化时按实际 C1 覆盖并保留变化位置，不重复选。已完成题跳过，受阻项记入 `blocked_questions`，其余合格题共用一次主分析决定。题级取材覆盖不足时仍按原规则阻断，不把未送出的题算成已核。

### 原生受理和按题读回的直接验收

05 按[产品合同](war-room-product.md#页面请求和服务读回)分两步接线。保留 02 已验的人工方向登记，依赖 06 的 `investigate_question`、`question_work`、`read_first_check` 和原有 `read_task`。候选仅在本批未挂载目录验证，使用 06 提供的独立 05 库和新主体，受控生成与真实站点分列。[05 记录](../../../../docs/operations/evidence/investigation-v2-p0-live-20261214-01/05.md)核实际加载、HTTP、跨连接读回、未验项及移交。

1. **手动发起。** `POST W/questions/{question_id}/investigate` 经 AnalysisSubmissions 端口调用同案受理，仅接 `operation_key, expected_version`，发起人来自业务会话。校验 202 原任务、同案 GET、同键重复、错版、附加身份与查询拒收，无模型或正式答复。核专用 OpenAPI 及其他办理合同。
2. **回到本题。** `GET W/actions` 按题读申请和本任务实际尝试，受理时只给受理题版及范围版。实际 C1 首查清单绑定后另给冻结版次。按题级核查回执/候选核原范围、来源、缺口和下一步，字段只能还原到实际引用的成员。单题独享的查询才可归该题，无可归属记录时列表为空，未查不能标成查空。无本版绑定保持空，已受理、执行中、已有核查、受阻与执行未知保持分列。用独立连接核任务、尝试、原题版本、候选或缺口及正式答复未变。原确认操作、人工版保护及页面和真实执行另验。

### 人工新题的两步直接验收

本次 06 在 [同批证据](../../../../docs/operations/evidence/investigation-v2-p0-live-20261214-01/06.md)区分候选、正式目录与真实执行。02 保留目录入口的 `next_step` 可省略合同。05 接原生 HTTP 和页面需要的逐题投影。06 不改对外路由，不生成正式答复，不启用新的模型或入库方式。

1. **登记与共用受理。** `apply_action` 仅在首次人工提问时同事务附登记题号和原序号，不发任务。旧请求回放不反向增加登记。新增 `AnalysisTaskService.investigate_question(tenant_id, case_id, question_id, *, operation_key, expected_version, actor_id)`，返回既有 `task_id, subject_type, subject_id, status`。原周期先核在办资格，再在材料无变化判断之前调用同一用例。案内活动保存题版、原目录定位、范围版、成员及材料摘要和原任务。相同操作键回原回执，异人、异题、异版冲突报 `operation_key_conflict`。新请求遇错版报 `memory_version_conflict`，非可核题源报 `memory_recheck_not_needed` 或原有来源错误。锁内复用既有任务，不能改原来源或跨题复用。用本批独立 PostgreSQL 核仅保存、手动与到期先后命中、同键读回、仅回应和旧题不自动受理。先记录结果再接执行。
2. **冻结与执行。** 绑定当前任务、尝试与原登记后才允许绕过单纯无材料变化的跳过条件。沿原停止判定处理停查。C1 按实际目录和成员核同，保存 `update_context` 的首查清单，区别既有 `memory_continuations`。在原执行位置按任务清单逐题选回，从原目录题干、原命题、适用范围和当前材料核查，沿用 C4 后同轮题级输入、输出和限额。原题或范围失效保留原因，不能退回其他题。独立连接按同任务同轮读回，核首查来源、候选或缺口、无重复受理。真实模型和 HTTP 另外验证。

**第二步的确认边界。** 原候选按题源轮次核对，没有增量时跨轮将被拒绝。人工首查按任务受理记录、实际尝试、C1 的 `first_check` 及同轮题级调用读回核实。只有同一个原题、同题版、范围版和成员原件均相符时才允许按现有候选入口确认。候选预览和确认只在这一分支携带可回放的内部首查依据，保留旧版合同和原校验。确认后用独立连接核登记轮、生成轮、正式答复和人工原因，验证重复确认及错题不会产生新答复。缺项时继续沿用 `memory_candidate_stale`、`memory_recheck_link` 或 `memory_candidate_invalid`。没有核查记录的未执行、未知和缺口状态不能提交确认。

候选仅放入本批非挂载目录，独立进程验证真实路径与指纹。02、05、06 共享本批唯一临时实例和私网，各用独立库，不连接常驻数据或发真实模型。收齐各库结束回执后按创建标记和 ID 定向清理。候选验证和常驻执行结束由 00、07 协调原位核对。

### 人工回应与各次实际输入

**回应是参考。** `POST W/replies` 经 `CaseService.reply_to_war_room(tenant_id, case_id, body, *, actor)` 只追加案内活动 `war_room_reply_created`。按 `reply_id` 回查 `author_id, author_name_snapshot, created_at, body` 和目标判断修订或题版，不推进题答序号。`GET W/replies` 供人查阅。执行器在 [C1 案锁内](../../../../services/api/app/socai2/investigation_reply_context.py)从同案持久记录冻结 `update_context.human_replies`，不依赖页面分页。改判或题答换版后旧回应标为历史，冻结后写入留给后轮，读回不重选。

| 实际请求 | 选材及逐次核对 |
| --- | --- |
| C3 初判、C6 整案研判 | 各自选取相关整案及原题回应，供辨别需核实的解释、对照判断与未核事项。核 `case_boundary.human_replies` 的来源、位置或省略原因。题级候选正文不进 C6 |
| 单包、局部与必要综合 | 只取本题相关原话。核 `sources[题内别名].human_replies` 的入选包、递延包与原因，逐次对照原请求和响应。 |

每次入选的 `human_statements` 只含人工角色、对象与版本、时间和原话。作者及内部键留后台。回应不计观察、反证、覆盖或任务完成，不确认题答或采用判断。

**容量取舍。** 沿[原轮预算](#同轮额度如何交给-c6)保留综合和 C6 预留，插件独立计量。无回应时不动原计划。有回应且首包已满，首次发出前只允许调整相邻分界，逐包重核实际容量、原顺序和成员、字段、版本、位置映射。不能硬拆原件、删必查项或唯一反证、改原话、增加包数或调用。仍装不下按原边界逐包记递延，后包及综合各看实发，未发或未选入不计已读。案外参考单列，核原库版本和排除范围，保留截断状态。

**候选如何避免误判过期。** [current_candidate](../../../../services/api/app/socai2/investigation_candidates.py) 在预览及锁内确认时调用 [verify_question_additions](../../../../services/api/app/socai2/investigation_task_feedback.py)。先核业务题、来源、前答和依据版本，再按原 C1、原包顺序和容量重建任务反馈与独立回应，复核来源、版本、各包入选与递延位置、原话及指纹。冻结后仅追加独立回应不改变当时的候选。已经入选的任务修订变化会导致旧候选失效。

### 结果、停止与原版回查

- **缺口也要收尾。** 按题记适用范围、实际已查对象与时段、查询来源、结果状态和未核原因。无可用入口记不可查，未执行记尚未查询，成功返回空集才记查空，失败与结果未知分列。页面展示缺什么及下一步，不能据查空判安全。无适用材料时留缺口，不造引用。有材料但结论未决可给待复核候选。已处理输入与实际已核边界分存，无候选、未决、到期或重复点击本身均不再发起。只有新的有效差集才重评，未知执行不自动补发。
- **确认才更新正式答复。** 按题读 `verdict, answer, change_reason, gaps, next_step` 与对应依据。沿[本人确认](#分析结果怎样交给复核人)核候选来源、题版和逐项检查。换版仍需原替代版复核。候选、显式确认和整案采用分别保存，题级完成不代表 C6 完整。按 `read_investigation_memory(tenant_id, case_id, sequence=...)` 还原登记、首答、暂停、复答。题版、答复位置、分派版、整案修订和 Run 各自独立，旧稿按原位置读。

**跨轮无增量首答（提议）。** 当前预览和[确认回放](../../../../services/api/app/socai2/investigation_confirmation.py)对普通首答要求登记轮，[写答](../../../../services/api/app/socai2/investigation_memory.py)也按登记轮绑定字段。仅对受理已核、尚无正式答复、无待核入案或换版且命中当轮首查清单的题，增加以下来源。

1. 由取材工件关联首查条目。预览复核原登记与实际 C1，将已验的首查引用经 `CandidatePreview → confirmation_command → CandidateConfirmation` 带入 `AnswerVersion.confirmation`。沿用原分析、取材和结果号，补存实际 C1 号、目标题键与路径、范围版和首查条目指纹。服务端解析，客户端不能指定。
2. 锁内确认时经 `prepare_change` 传递该受信依据，`_answer` 核原 `origin` 后按实际首查轮目录绑定支持与反证。仍记首答，原登记不动，不造复核、更正或新增成员检查。普通 `WriteAnswer` 不接受跨轮指定。
3. 回放按当时记忆前缀由 `validate_confirmation` 核题版、首查引用和候选工件链。存储读取与[报告证据](../../../../services/api/app/socai2/investigation_report_evidence.py)按冻结两端回核实际原件，不用当前指针。错绑拒绝，缺原版标无法复验。无首查引用的旧记录沿原规则。

- **压缩只影响本次输入。** [原件、题答和案情概览](memory-contract.md#compression)分层。按材料版和字段路径回查原件，题答保留支持、反证、例外与缺口，概览按案内序号重建。同题跨包仅在局部齐备后综合。[重复支持观察](summary-compression.md)的整组路径、类型、原值、角色、用途和方向一致且有节省时才用 `shared_values / value_ref`，各成员引用、时间和理由仍保留。反证、例外和未解项单列。按 `SummaryRef(analysis_id, step_number)` 经 `read_investigation_summary / expand_investigation_summary` 展开至原包原字段。原版缺失则标无法复验，不用新版或摘要代证，不另发总结请求。

[事件分批](03-incidents.md#事件级分批与整事件综合)仍是上游设计，按事件版和完整成员诊断是否存在共同活动。这里按已建 Case 的同一题版和冻结材料核命题。题级分包无法解决事件初诊超限，事件局部结论也不能充当本案已核依据。

**最小贯通验收（待做）。** 原轮登记两题并向第一题回应，无新增告警。立即受理第一题，周期遇到两题时只新增第二题，再点第二题复用周期任务。原操作键读回同一任务，换题拒绝。新轮 C1 后追加回应。核原包入选或递延，候选仍可预览，改动原话或首查指向须拒绝。本人只确认第一题，按序号回看原登记和新轮正式首答，展开新轮原字段。第二题不随之确认，输入未变再次到期不重发。

### 已有证据和未验边界

**独立验证批 `investigation-v2-reply-memory-20261213-01`。** 前批[七笔原库核对](../../../../docs/operations/evidence/investigation-war-room-actions-20261213-01/05-live.md)只证明提交这些操作时没有新增模型调用。[06 的单独到期检查](../../../../docs/operations/evidence/investigation-v2-reply-memory-20261213-01/06-periodic.md)通过 26 项定向测试，并在隔离 PostgreSQL 和 Redis 核整案判断、已答原题两种目标。取各自登记的到期时间执行原扫描，保存及到期均无新增任务、尝试、Run、步骤、工件或调用，旧答未暂停。再加入有效人工任务反馈，原扫描器登记受信周期任务，未运行新调查。验证未使用模型。隔离双身份读回不计为 4188 跨人实证。

**项目内验证与进程加载通过，真实下轮待验。** [06 回迁及联合验证](../../../../docs/operations/evidence/investigation-v2-reply-memory-20261213-01/06-project.md)通过 251 项定向检查。独立 PostgreSQL 升至 137，已核 C1 按当时题版和判断版冻结回应，改判后旧回应按历史人工陈述使用。单包和[分批三种对照](../../../../docs/operations/evidence/investigation-v2-reply-memory-20261213-01/06-context.md#直接检查)已核原件、来源、反证、递延及候选读回。网关、分词、用量为替身。独立密集材料在综合时仍超单消息限制，去掉回应也超限，保留未通过记录。[07 已核单 dispatcher 加载与自然轮询](../../../../docs/operations/evidence/investigation-war-room-review-20261213-01/07-live.md)，未增业务任务。另有有效触发时，07 须核真实请求与读回。本批不在原跨案批补写回应或重派调查，独立大案止于事件初诊，原失败保留。另一批[人工改判](implementation-plan.md#第七步人工改判回迁与本机验收)已在同一受控办理案[追加一版判断](../../../../docs/operations/evidence/investigation-war-room-review-20261213-01/05-review.md)，未新增调查或模型调用，不能用作回应进入真实下轮的实证。非私密状态留 `docs/operations/evidence/investigation-v2-reply-memory-20261213-01/`，配置和私密材料仅留 `.local/validation/investigation-v2-reply-memory-20261213-01/`。

以上三个验收场景须按实际触发、冻结、调用、保存和读回分别留证。缺少真实来源、重复执行或无容量依据地漏选回应时，该项不通过。原办理八步不能替代新增场景。

## 本步业务结果

[07 本机同案实证](../../../../docs/operations/evidence/investigation-v2-inrun-20261213-01/07-run.md#分步记录)从 Kafka 多警、同事件人工升案到续轮普通检查，两轮均由执行器在 C6 前保存单包候选，C6 运行中和结束后按同一任务读回。首轮确认后第 2 版在增量入案时暂停，第 3 版当前答复为空。普通 `check` 未指定题号，按待核清单选回原题，第 2 版只作历史判断。逐项复核后显式确认第 4 版，四版记忆和后三版对应的三份未发布草稿已按号核对。

[实测边界](../../../../docs/operations/evidence/investigation-v2-inrun-20261213-01/07-run.md#实测边界与复核)为两轮题级 `complete`，两轮整案均保存且结构通过，交付 `partial`。两次确认保留未决边界，未评准确率。前批未触发跨案历史查询、插件刷新、周期任务核题或跨包综合。整案原件已含题级用量，另见[轮次用量读回](#轮次用量读回)。

[前批原回执](../../../../docs/operations/evidence/investigation-v2-task-memory-20261213-01/07-run.md)中首题已登记，C3 完成，C6 调用超时且结果未知，任务失败，整案部分交付。记忆停在第 1 版，题级未调用，未投续波。原案、原配置和未知回执保留，不补跑，不解除失败轮限制。

[原图](implementation-plan.md#主流程与数据方向)要求先冻结原题和依据，核查后再综合。题级取材依赖当轮输入清单、C1、范围和成员材料、原题及记忆版、策略和可用额度。它不读本轮 C3 结论或 C6 报告作为答题依据。[前版显式入口](#已完成任务的显式入口与兼容)仅接受已完成任务。**已装配题级能力的 Case 执行器在补查收尾后、C6 前发起同一题级用例。** C6 继续负责整案交付，候选不作为已确认事实送给 C6。

## 06 的应用入口

### 同轮调用合同

| 顺序 | 06 接线位置与输入 | 本步行为 |
| --- | --- | --- |
| 1 装配 | [executors](../../../../services/api/app/socai2/analysis_case_executor.py#L234) 复用 `task_service.sessions`。通过与显式入口共用的 [task_memory_runtime](../../../../services/api/app/socai2/investigation_task_application.py#L15) 配置工作流，注入 `CaseService` | 按已选择的 `SOCAI2_INVESTIGATION_MEMORY_PROFILE` 载入取材配置和 `run_memory_graph`，沿用站点原策略与租户网关。核对实际 dispatcher 运行环境可加载 agents 适配及其依赖。旧环境未选用题级配置时保持基础流程，不能把未装配记为已核查。无须切换库或改预算 |
| 2 发起 | [调度器](../../../../services/api/app/socai2/analysis_dispatcher.py#L111) 传入 `AttemptContext`。[CaseTaskExecutor.execute](../../../../services/api/app/socai2/analysis_case_executor.py#L209) 取得 `Claim`，为 [BaselineExecutor](../../../../services/api/app/socai2/baseline_executor.py#L129) 注入本次任务的 `before_finalize`，调用 `run_task(..., current=CurrentAttempt(attempt_id, claim, actor.user_id, scan))` | 在 `C4.routing` 写入事务提交后、`service.finalize` 之前等待调用一次。此时必要补查和已有图构建已收尾。回调从任务上下文取得租户、案、任务、尝试和已绑定 Run。普通基础执行器无回调时行为保持。不要接在 C1 登记事务、扫描、任务结束通知或验证脚本上 |
| 3 校验 | 仅此回调向 [run_task](../../../../services/api/app/socai2/investigation_task_run.py#L227) 传入执行中的尝试。[bind](../../../../services/api/app/socai2/investigation_task_budget.py#L335) 经 [resolve](../../../../services/api/app/socai2/investigation_task_memory.py#L440) 核验[当前绑定](../../../../services/api/app/socai2/investigation_task_memory.py#L98)。复用同一套解析、预算、取材、认领及读回函数 | 在锁内核唯一 `case_investigation` 任务、该尝试、`Claim.run_id` 与输入清单。任务、尝试本地状态和 Run 均为 `running`，尝试尚无结果。`C4.routing` 已完成，未开始 C6。核同案、C1、策略、在办范围、成员及当前材料。运行中资格仅限此内部调用，禁止从外部请求传入放行标志 |
| 4 选题与取材 | 首轮取本轮 C1 实际登记的未答题。续轮优先有效显式选择，否则取已冻结的待核题。冻结决定时核案内序号、题版、待核序号和依据版本 | 经 `TaskDecision.request() → run_investigation_memory` 走[原取材与分析](#选题与实际取材)。续轮只取同题上一正式答复作历史判断，重新核原字段及增量。无目标且无适用题维持原 C1–C6，不补题、不取材、不发额外模型。可判定的无题、材料或预算阻断保留原因，继续按原规则准备 C6 |
| 5 保存与收尾 | [主分析决定](../../../../services/api/app/socai2/investigation_task_budget.py#L335)、[取材与分析回执](../../../../services/api/app/socai2/investigation_memory_run.py#L114)、[单包](../../../../services/api/app/socai2/investigation_answer_store.py#L40)或[分批](../../../../services/api/app/socai2/investigation_batch_store.py#L61)认领和逐题结果在进入 C6 前独立提交。[按任务读取](../../../../services/api/app/socai2/investigation_task_run.py#L135)从原件恢复 `TaskMemoryReceipt` | [finalize](../../../../services/api/app/socai2/baseline_service.py#L133) 进入 C6，读取同轮消耗并按原职责综合，不能据候选补写栏目。整案结果与题级交付各记实际状态。按 `InvestigationTaskMemory.read(case_id, task_id, run_id)` 读已保存的候选或原因，不依赖后来整案成功，不续发，不把候选写成正式记忆 |

**用户身份。** 已验路径接 `case_create / initial` 和 `user / check、rerun` 的正常任务。`prepare` 将核验后的同租户提交人保存在本次 `AttemptContext.case_actor`。运行时再核 `task.submitted_by == run.requested_by == actor.user_id`，并做现有用户校验。任务提交人承担本次分析请求，执行者是调查应用。该身份不产生任何人工复核、采用或发布记录。缺少可核验用户的任务不得借用建案人、处理人或占位用户。周期任务须核对[扫描登记和服务来源](#先证明这条任务来自扫描器)，不能复用用户身份。前批未验无人值守。

**单一入口和防重。** 一个租户、案、目标 Run 只有一份主分析决定。沿用 `operation(run_id)`、`context_operation(run_id)` 和按取材工件派生的分析键。已存在决定、停止回执或认领时依原规则读回或拒绝。显式 `run` 和预览都不能拿到运行中资格。原显式入口保留已完成任务合同，遇本轮已有决定不另派发。失败和未知轮只可读取已保存的状态，不得借更换入口、取材号或操作号追加。新批正常验收只触发调查任务，后续调用 `read` 查证，禁止再用显式 `run` 完成缺段。

### 同轮额度如何交给 C6

1. 按 [原轮核算](../../../../services/api/app/socai2/investigation_task_budget.py#L236) 校验策略快照、`Run.limits` 和已计模型步骤，使用 [reservation_for](../../../../services/api/app/socai2/baseline_capacity.py#L34) 读本轮 `C1.executor.final_reservation`。原 `deadline_at` 和调度执行时限保持不变。冻结记忆与计划时先核剩余时间，取材、计量、认领和发送均不得侵占 C6 预留。执行未知或余量无法核实沿既有停止约束。
2. 单包预留 C6 的 `model_calls, reserved_tokens, seconds`。分批在此基础上叠加尚需的题级综合预留，实际发送综合时仍保留 C6。完整计划所需次数含综合，不重复加算。对每次调用先计已用量，再核本次测量及剩余预留。单包、分批的实际超时都受剩余时间裁剪。余量不足保留未发送原因，不能挪用 C6 额度或从题级起点重算期限。
3. **让 C6 看见题级消耗。** 现有题级工件挂在案上，单读 `run_steps` 会漏计。[task_charges](../../../../services/api/app/socai2/investigation_task_run.py#L192) 通过 [_saved_result](../../../../services/api/app/socai2/investigation_task_run.py#L144) 读回 `calls`，按分析号和步骤号核算本轮主分析用量。仅计本轮新增的题级步骤，不把 `decision.baseline` 再加一次。在 [ModelSteps.call](../../../../services/api/app/socai2/baseline_reasoning.py#L173) 内，C6 计量前和发送前各调一次 [_admission](../../../../services/api/app/socai2/baseline_reasoning.py#L146)。[BaselineDelivery.model_usage](../../../../services/api/app/socai2/baseline_delivery.py#L46) 汇总时使用同一口径。不伪造模型步骤。已知用量用实报，缺报仅按可核预留占额，未知用量不报零。插件仍独立计量。C6 实际输入另计，预留不代表一定能发或一定成功。

### 轮次用量读回

[原 D25–D28](../../../../docs/investigation/socai2-case-api-20261104.md#L67)按本轮已领取的模型尝试统计，排除计划和跳过项。模型步骤与题级工件分别存储，题级主分析已使用同一轮预算，属于本轮直接调用。[07 修正前对账](../../../../docs/operations/evidence/investigation-v2-inrun-20261213-01/07-run.md#L40)中每轮 C3、C6 各一次，题级一次。整案 `execution.model_calls` 已为 3，`read_run.usage.model_calls` 当时只有 2。差异在读取端，两个已知 token 小计之和与原交付相符。

**本轮详情与两种调查历史卡片现共用同一汇总。** [CaseService.read_run](../../../../services/api/app/socai2/case_service.py#L213) 已在同租户只读快照中调用 [CaseReader.run](../../../../services/api/app/socai2/case_reader.py#L371)。[run_usage](../../../../services/api/app/socai2/case_reader.py#L157) 仅为本案基础调查用 `task_charges(store, case_id, run_id)` 读取与 C6 一致的本轮主分析认领。按分析号和步骤号只计一次，只把 `steps + charges` 和 `models + len(charges)` 交给 [usage_totals](../../../../services/api/app/socai2/case_reader.py#L133)。`models` 仍取原全量分组计数。保留 `steps`、截断标记、工具数、工件和原 `execution`，不可再往交付总数加题级。读取不要求启用生成配置，不触发分析或写回。

[调查历史列表和指定轮次卡片](../specs/case-investigation-history/spec.md#L21)均报告该轮调用与用量。[CaseInvestigationService.read / lookup](../../../../services/api/app/socai2/case_investigations.py#L130)共用 `cards → measurements`。用已核过归属的 `scope.case_id` 和 `refs`，仅为 `subject_type=case` 且 `run_kind=baseline` 且 `subject_id` 与本案一致的可见 Run 合入该轮同一组 `task_charges`。不得把另一轮或同案总额分摊给卡片。保持 [CaseInvestigationUsage](../../../../services/api/investigation_http/case_investigation_contracts.py#L11) 四字段和空值语义，卡片不增费用字段。详情 `tool_calls` 排除计划及跳过项，卡片 `tool_record_count` 保持全部已存工具记录数。原列表范围、排序、分页、结果引用与预览不动。

- 只计已持久化的同轮题级尝试。无决定、未认领、无适用题、前版任务完成后单独发起的分析和插件不增加本轮计数。原步骤中 `planned / skipped` 继续排除。保持原 token 与计价字段。缺报增加 `unknown_token_calls`，保留 `known_total_tokens`，`total_tokens` 为 `null`。未计价增加 `unpriced_model_calls`，不以预留量或零代替实报。
- **直接验收。** 逐轮比对详情、列表中对应项、指定轮次卡片的 `model_calls, known_total_tokens, unknown_token_calls, total_tokens`。实报齐备时，调用数和总 token 与该轮 `execution` 一致，步骤列表不增加题级行，工具两种计数各自不变。补查无题级调用和用量未知的读取，原有已知小计、未知数及未计价数正确。07 在更新后的读取端按原案及原 Run 只读复核两轮三个读口，保留旧回执，不重发模型或消息。不改前端、告警、事件、其他统计或预算。

[06 用量直接检查](../../../../docs/operations/evidence/investigation-v2-run-usage-20261213-01/README.md#直接检查)通过 22 项，含新增 5 项。已核真实读口和替身工件，覆盖首轮、普通续轮、分批、混合主体、无绑定和未知用量。另查 HTTP 合同基线未通过，差异在案件列表 GET 参数及任务创建、更新说明，未涉及三个用量路径。保留失败记录，不改其他接口。[07 实库](../../../../docs/operations/evidence/investigation-v2-inrun-20261213-01/07-usage.md#结果)和[05 本机 HTTP](../../../../docs/operations/evidence/investigation-v2-inrun-20261213-01/05-usage.md)已按原案两轮只读复核通过。详情、列表对应项和指定轮次卡片每轮均计 3 次。四个用量字段逐项相符，调用数、总 token 与交付 `execution` 一致。题级各计一次，未新增步骤。详情未计价数每轮相应增加 1，原已计费用和工具数口径不变。本批实报齐备，缺报分支只由替身验证。原交付仍为 `partial`，没有重发。

## 本步直接验收

### 同轮接线直接验收

[06 直接验证](../../../../docs/operations/evidence/investigation-v2-task-execution-20261213-01/README.md#直接验证)通过 217 项，含[本步新增 7 项](../../../../services/api/tests/test_socai2_investigation_task_execution.py)。Ruff 和 OpenSpec 严格校验通过。运行真实执行器和题级编排，存储、模型网关、外部补查与整案生成使用替身。已核候选在 C6 前可读、同题续查、显式确认后按版读回及阶段稿。此处验证 C6 准入和用量核算。真实生成、同案三份草稿和整案交付另见 [07 前批用户检查](../../../../docs/operations/evidence/investigation-v2-inrun-20261213-01/07-run.md)。另有一项事件诊断用例的替身缺 `run.kind`，该项未通过，单列后置。

- 06 从真实执行器入口用已有存储和网关替身走首轮与用户普通检查续轮。核调用次序为 C1 登记或冻结、基础调查与必要补查收尾、题级结果持久化、C6，最后任务收尾。进入 C6 时按指定任务和 Run 已能读取候选或原因。无需预览、外部拼请求或第二次发起。
- 首轮核一项原目标，复核人用[原确认入口](#分析结果怎样交给复核人)显式提交。新增入案后普通检查不带 `question_continuation`，同题旧答为历史判断，依据按新轮重核。分别核题级候选、正式记忆序号和按版草稿。无目标无适用题、前版无扫描来源标记的周期任务保持基础流程，无额外生成。
- 核各轮原截止时间、C6 预留、实际题级调用和 C6 可用余量。仅有 C6 余量时题级零发送。按真实包数核必要综合。任务完成后查原决定，显式入口不得第二次派发。保持已有失败轮保护，不做失败恢复试验。
- 07 已核对执行器版本、取材配置和站点原策略，按[同案顺序](implementation-plan.md#本轮同案顺序验收)收证。保留旧批失败与原答。用量详情修正另按上文只读核对。

## 已完成任务的显式入口与兼容

[06 前版直接验证](../../../../docs/operations/evidence/investigation-v2-task-memory-20261213-01/README.md)与[07 前版装配](../../../../docs/operations/evidence/investigation-v2-task-memory-20261213-01/07-runtime.md)覆盖以下显式入口，不能证明同轮阶段已经实现。

### 前版显式命令与共用读回

1. 受信应用以同租户的当前用户构造 [`InvestigationTaskMemory(tenant_id=..., actor=...)`](../../../../services/api/app/socai2/investigation_task_application.py)。首轮任务号取[建案回执](../../../../services/api/app/socai2/case_allocation.py)中本案的 `allocations[].initial_task.task_id`，普通检查取 `AnalysisTaskService.submit` 回执，周期来源取已登记的任务。按同案 [AnalysisTaskService.read_task](../../../../services/api/app/socai2/analysis_tasks.py) 的 `attempts[].run_id` 核对已完成的指定轮次。调用方只传 `case_id, task_id, run_id`，不查最新 Run，不提供 C1、题号、题版、操作键或运行依赖。
2. `run(case_id, task_id, run_id)` 经 [CaseService.run_investigation_task_memory](../../../../services/api/app/socai2/case_service.py#L258) 进入 [run_task](../../../../services/api/app/socai2/investigation_task_run.py#L227)。验证发起人后，[bind](../../../../services/api/app/socai2/investigation_task_budget.py#L335) 在案锁内调用 [resolve](../../../../services/api/app/socai2/investigation_task_memory.py#L440)，核对任务、尝试、Run、输入清单、C1、策略、题版和材料，持久化 `TaskDecision`。首轮只选择本轮登记的未答原题，续轮优先显式指定，否则从冻结清单选择有效项。无题或不满足额度时保存原因。
3. 提交决定后，`TaskDecision.request()` 用本轮 C1、原记忆序号和选定题号生成 `MemoryContextRequest`，首轮和续轮都交 [run_investigation_memory](memory-run.md#函数输入和保存)。应用已注入取材工作流，分析按需加载租户网关。完整单包执行逐题分析，多包执行局部或整题核查并在满足条件时综合。缺必核项保留缺口。预览不参与发起。
4. `read(case_id, task_id, run_id)` 经 [CaseService.read_investigation_task_memory](../../../../services/api/app/socai2/case_service.py#L264) 进入 [read_task](../../../../services/api/app/socai2/investigation_task_run.py#L135)。按案和 Run 找决定并核对任务号，循取材操作回执和工件号调用 `read_memory_result(..., allow_unclaimed=True)`，核对原绑定和题版。首次返回也走此读法。读旧轮不重新选题，不触发模型或写入。

| `TaskMemoryReceipt` | 使用方式 |
| --- | --- |
| `decision.binding, decision.baseline, decision.limits` | 回查任务、尝试、原轮与题版，核对已计模型步骤、可核预留与原轮上限。未创建决定时返回 `not_started` |
| `context, gaps, state, reason, issues` | 取材号、覆盖与缺口。区分已有决定 `decided`、取材后未认领 `prepared`、阻断 `blocked` 以及 `returned / not_sent / failed / unknown`。逐题阻断同时看 `decision.binding.blocked_questions` |
| `analysis, calls, questions, candidate_source` | 分看执行、交付、时效、每次用量和逐题 `candidate / rejected`。有候选才返回 `candidate_source`。核查返回不代表每题都有候选。历史工件可查不代表现在仍可确认 |

**装配。** [应用处理器](../../../../services/api/app/socai2/investigation_task_application.py) 读取 `SOCAI2_INVESTIGATION_MEMORY_PROFILE` 指向的配置，校验 `observation_paths, max_packet_bytes, max_concurrency, use_history`。使用 `get_case_write_sessions()` 构造 `CaseService`，由 `TaskMemoryRuntime` 固定取材配置与 [run_memory_graph](../../../../services/agents/app/investigation_v2/memory_graph.py)。07 已验证在同一运行环境加载 `app.socai2` 和 `agents.app.investigation_v2`。沿用站点 `SOCAI2_INVESTIGATION_POLICY` 和原包配置，完整策略快照一致才可沿原轮执行。入口构造和网络连通不证明实际任务已通过策略核验。

**前版触发分界。** 受信应用可对已完成任务显式发起一次，选题到候选之间无人工拼装或二次确认。扫描、调度器收尾和查看任务均不追加生成。[周期任务自主接续](#持续跟随的后续接线)使用独立于此显式入口的受信来源验证。正式答复和阶段稿分别按下文显式操作。[上一批](memory-run.md#本步验收状态)第二包未知，原结论不变，不重发。

## 接在哪一层

| 已有路径 | 事实及约束 |
| --- | --- |
| 建案和显式任务 | [建案](../../../../services/api/app/socai2/case_allocation.py#L204)登记 `initial / case_create` 和提交人。[业务检查与重查](../../../../services/api/investigation_http/adapters/analysis_submissions.py#L12)以 `source=user` 提交，只有用户重查可携带 `question_continuation`。空参数检查仍是显式请求。 |
| 周期任务 | [dispatcher.tick](../../../../services/api/app/socai2/analysis_dispatcher.py#L270)调用各执行器的 `check_updates`。[Case 扫描](../../../../services/api/app/socai2/case_update_scanner.py#L105)检查到期、资格、换版与事件跟随，比较材料及停止条件，符合时登记 `check / periodic`。扫描本身不调模型，后续执行器核对登记后按冻结待核题接续。用户检查不能用作周期触发证据。 |
| 领取和冻结 | [CaseTaskExecutor.prepare](../../../../services/api/app/socai2/analysis_case_executor.py#L144)在案锁内由 `store.claim` 保存 C1、策略和输入清单，自动检查可能回滚跳过。有效尝试先 `bind_in_transaction`，再 `ensure_opening`，同事务提交。当前只返回基础调查 `Claim`。它的 `input_artifact_id` 指向输入清单，真正的 C1 号须从 `read_context_record` 取得。 |
| 执行和结束 | [执行器工厂](../../../../services/api/app/socai2/analysis_case_executor.py#L234) 选定题级配置时注入 `CaseService(task_service.sessions, task_memory=memory)`，未配置时沿用 `BaselineService`。[C4.routing 提交后](../../../../services/api/app/socai2/baseline_executor.py#L129) 等待本任务回调完成，随后 `finalize → case_outcome`，调度侧 [finish_attempt](../../../../services/api/app/socai2/analysis_task_store.py#L257) 收尾。 |

### 复用已有只读选题

06 已交付[预览和只读解析](../../../../services/api/app/socai2/investigation_task_memory.py)。新增 [5 项直接测试](../../../../services/api/tests/test_socai2_investigation_task_memory.py)，连同原正常路径共 12 项通过，Ruff 和 OpenSpec 严格校验通过。证据范围仅内存替身和只读调用，未覆盖生成、投递或按任务保存读回。

`CaseService.preview_investigation_task_memory(tenant_id, case_id, task_id, run_id, *, actor) → TaskMemoryPreview`。使用现有 `transaction(tenant_id, readonly=True)` 的一次可重复读快照。只传定位与受信身份，不收题号、操作键、配置路径、工作流或网关。只读事务内使用 `case(lock=False)`、普通查询和 `current_materials_match(..., lock=False)`。避开会加行锁的 `AnalysisTaskStore.attempt`、`BaselineStore.run`、`find_revisions` 和写入型 `ensure_opening`。不调用刷新、取材、查历史、计量、认领或生成，不写活动、工件、任务或题答。预览与执行共用解析逻辑，执行重新核对，禁止把预览结果当作写入凭据。

| 字段 | 取值和来源 |
| --- | --- |
| `task_id, attempt_id, run_id, input_artifact_id, context_artifact_id, policy_artifact_id, scope_revision` | 唯一已提交绑定。输入清单、实际 C1、策略工件分别返回，不能互换。只核策略归属和版本，不计算可用额度。 |
| `selection, sequence, questions` | `opening / explicit / pending / none`，读取时的案内序号，有序的选中项。每项只含案内 `question_id, version`、原 `source_run_id, source_context_artifact_id, source_question_id`、本轮 `target_question_id` 及两类待核序号。无记忆时序号可为零，不创建取材请求。 |
| `blocked_questions, reason` | 有原题但不能接续时保留题号与原因。区分无适用题、已核完和全阻断。部分受阻则保留其他可核题。身份、绑定或冻结来源损坏沿用服务错误，不返回空成功。 |

### 身份与绑定

1. 显式入口发起者必须是受信调用上下文中的同租户 `Actor`，由 `CaseService.actor` 校验。分别保留原任务来源及 `submitted_by`、首题登记人、本次核查发起者、后续明确复核人。题级执行归调查服务，生成结果归对应分析工件，发起者只为本次命令负责。没有代替人提交复核的授权含义。
2. [AutomaticCaseActor](../../../../services/api/app/socai2/case_update_scanner.py#L20) 是服务身份，`user_id=None`。仅在[已核验扫描来源](#先证明这条任务来自扫描器)的本轮运行决定内执行题级取材与分析。没有题级决定或认领的已完成周期 Run，仍可在有效用户上下文中按原条件显式核查。显式入口不接受服务身份，也不能借用原创建人、提交人、处理人或占位账号。周期任务已有服务决定时只读原结果，不另发。
3. 显式入口与预览以同租户、同案、`case_investigation`、指定任务和 `attempt.run_id` 唯一匹配尝试及基础 Run。仅[同轮内部回调](#同轮调用合同)核验受信执行中的绑定。显式入口和预览的任务和目标 Run 均须 `completed`，目标尝试为 `ended / completed`。跳过、未绑定、运行中、失败、未知、错案或多义均拒绝。不得用最近成功记录替换目标轮。报告交付 `partial` 不改变执行终态。
4. 核对 `attempt.input_artifact_id == run.input_artifact_id`，用 `read_context_record` 解析清单中唯一有效 C1。清单还必须引用 `attempt.policy_artifact_id`，该工件须是同案同轮完整的 `socai2.runtime-policy.v1` 快照，内容摘要有效且 `policy_id == run.limits.policy_version`。核当前在办、Case／Run／C1 范围版、成员集合和冻结材料指针。不能用当前配置或同案另一轮工件补缺。

## 服务如何选题

在同一快照读取当前记忆和冻结来源。按下表顺序匹配，指定来源有误不得回退。预览允许随当前记忆变化，不能当作已派发操作的历史回执。

| 本轮来源 | 只读决定 |
| --- | --- |
| 显式 `question_continuation` | 只认用户 `rerun` 请求与目标 C1 一致的显式选择。按原 Run、原 C1、原题键及路径唯一定位案内题，核原题干、范围、依据要求和目标业务键、路径。用 `verify_continuation`、`check_members` 核题源和范围，另按下文核题版及材料。不得从题名猜测或用另一题补位。 |
| 普通续轮的 `memory_continuations` | 用 `read_plan`、`pending_request` 的跳过规则和 `linked_entry(current=True)` 核对冻结题版、来源与两类待核序号。逐题保留原清单阻断。已复核且无新增变化的题跳过，剩余题可独立选中。待核版本或批次已变则拒绝旧轮，不把新批次补入旧清单。 |
| 本轮实际登记首题 | 无上述选择时，按 `read_opening` 的 `goal_id` 查原记忆操作回执，复用[原登记校验](../../../../services/api/app/socai2/investigation_opening.py#L30)。按回执序号找到唯一受影响的原题。仅当原 Run 和 C1 同时属于本轮、仍为初始未答版且无待核变化才选 `opening`。 |
| 无适用题 | 无目标、旧登记属于别轮且无选择、仅改派或已无待核时返回空选题和原因。目标存在但必要回执或原件损坏须拒绝。 |

### 登记轮失败与显式接续

[`ensure_opening`](../../../../services/api/app/socai2/investigation_opening.py#L70) 在绑定事务内登记，基础执行随后失败也保留原题号、登记人、原 Run、C1 和失败记录。后轮拿到同一回执不能重新登记或迁移来源。**显式入口与预览要求目标轮已完成，原题来源只要求原绑定和原件可核实。** 同轮内部回调只按[运行中的尝试绑定](#同轮调用合同)校验目标轮，不给失败轮补跑。

- 同任务另一次尝试成功但无增量、无显式选择，返回 `none`，说明原题属于别轮。不得将旧登记当成功尝试的新首题，也不得给已冻结的重试轮补填选择。
- 另一个已完成轮若原本就显式接续该未答首题，允许预览为 `explicit`。要求原登记可核、`applicability=unanswered`、题版仍为初始版，无既往答复或待核项，原轮与目标轮范围版、成员及各自材料号和版本一致且可用。此时不调用要求已有待核的 `_scope_members`。当前[候选预览](../../../../services/api/app/socai2/investigation_candidates.py#L98)及[逐项复核](../../../../services/api/app/socai2/investigation_recheck.py#L60)不能据此确认无增量的跨轮首答。这个异常分支仍只支持定位，在候选来源核验可用前不送分析或改答。
- **已答且无新增或换版待核时，不选入本任务的题级分析。** 显式整案重查保持原行为，原题返回 `memory_recheck_not_needed`，不回退去查其他题。未决答复、已有复核史、改派和单独的下一步都不能替代新增或换版凭据。仅需更正、无本步可处理批次时保留原待办。

### 题版与材料连续性

1. [显式链接](../../../../services/api/app/socai2/case_question_continuation.py#L25)的 `version` 是协议版，没有冻结案内题版。显式预览按当前快照返回 `sequence`、`question.version`、`pending_inflow_sequences`、`pending_revision_sequences`，不能声称是 C1 当时的题版。发起分析须在服务端重新核实并绑定这一组值和题源，保存及认领时再核。变化则拒绝旧决定，不能凭旧链接消除新待核。
2. 任一路径有待核新增或换版时，用原轮与目标轮的目录按题执行 [`check_pending_materials`](../../../../services/api/app/socai2/investigation_recheck.py#L225)。覆盖原成员、已核成员和本次新增。以本题已核替代版为比较基准。只有本题待核序号、旧材料号和字段路径能关联换版记录，且目标版本、材料对应关系通过 `_validate_version`，才允许换版。其余成员的材料号和版本必须连续。不得借用同案另一题的换版记录。原件不可用、换版无依据或成员不一致时保留阻断，不降为普通新增。两类待核同时存在时一并返回，后续正式复核仍须 `ReplaceAnswer` 覆盖全部。

## 选题与实际取材

**首轮。** 按原题 `text, proposition, scope, evidence_requirements` 明确判断对象与缺口。冻结证据给出成员、时间、观察路径、值与来源角色，`applicability, pending, next_step` 解释调查进度。真实的依据由本轮 C1 和允许的字段路径决定。

**续轮。** [任务取材](../../../../services/api/app/socai2/investigation_context.py#L151) 核对绑定后调用 [historical_answers](../../../../services/api/app/socai2/investigation_context_inputs.py#L95)。对 `needs_review` 的题，按 `previous_answer_sequences[-1]` 从同案变更中取同题最后一版正式 `AnswerVersion`。后台保留 `historical_answer_sequence`，模型视图标 `answer.role=historical_judgment`，带入原判断、变化理由、其他解释、限制与争议。暂停的正反依据按实际字段标 `paused_support / paused_counter`，新成员以 `new_alert_pending` 标出。旧答用于比较，当前证据重新核查。未确认候选不进入旧答。

**可选历史参考。** 本案历史答复从正式记忆按版读取。跨案历史知识另看 `context.history_status`。07 前版装配时启用了检索但本机缺知识配置，[recall_history](../../../../services/api/app/socai2/investigation_context_history.py#L116) 返回 `not_queried`。06 另备关闭检索的[取材配置](../../../../docs/operations/evidence/investigation-v2-task-memory-20261213-01/context.json)。[前批用户检查](../../../../docs/operations/evidence/investigation-v2-inrun-20261213-01/07-run.md#实测边界与复核)两轮跨案历史均未查询。此状态不表示查询为空，不阻断取用案内旧答。本批周期任务也未查询跨案历史。事后[复用续轮冻结题](../../../../docs/operations/evidence/investigation-v2-history-local-20261213-01/06-cross-read.md)独立查询，返回有效案外参考，状态 `partial`。原站未启用，原取材、答案与任务状态均未改。

**分析。** `run_memory_graph` 编排取材和分包，`PreparedContext` 冻结输入和覆盖。完整单包逐字段给方向、理由和整题判断。多包按原计划，只有同题跨包才在局部齐备后综合关联和冲突。校验后将 `verdict, answer, change_reason, gaps, next_step` 及对应依据存为候选或退回项。逐次字段和调用目的见[调用表](memory-run.md#每轮模型任务)。

### 分析结果怎样交给复核人

1. 对 `questions[].status=candidate` 的原题，复核人用 `candidate_source` 和对应 `question_id` 调 [read_investigation_candidate](../../../../services/api/app/socai2/case_service.py#L376)。预览重核当前题版、原件、适用范围和当时所用的旧答版本。取材记录仍可按任务读取。
2. 复核人本人以受信身份显式提交 [write_investigation_memory(ConfirmCandidate)](../../../../services/api/app/socai2/investigation_memory_store.py#L367)，传来源、案内题号、预期题版、操作键、确认理由。新增成员按批次逐项给 `checks[].ref, finding, reason`。[确认转换](../../../../services/api/app/socai2/investigation_confirmation.py#L34) 首答走 `WriteAnswer`，增量走 `RecheckAnswer`，保留原候选和本人核查依据。换版仍须 `ReplaceAnswer`。无候选时独立人工意见须单列，不能充作模型候选或候选确认。
3. 按写入回执的 `sequence` 查正式记忆。首答后、增量待核及复核后三个时点分别显式调用 [prepare_investigation_stage_report](../../../../services/api/app/socai2/case_service.py#L411)，取当时的 Run、C1 和记忆序号。按 [report_id](../../../../services/api/app/socai2/investigation_stage_report_store.py#L151) 读取原索引和同版记忆。待核稿只保留旧答位置，正式答复以该时点有效版本为准。阶段稿不自动发布，案件采用仍由独立业务操作决定。

## 预算和执行顺序

**共用约束。** 同轮运行增加[整案最终综合预留和用量回计](#同轮额度如何交给-c6)。预览不创建绑定。实际发起后按任务回查原决定，不依赖最新记忆。

1. 保持 [基础执行器](../../../../services/api/app/socai2/baseline_executor.py#L97) 的 C3 整案初判、按需 C4 和 C6 综合报告。题级分析仅按原命题逐字段核查，输入、模型职责和返回沿用[现有调用计划](memory-run.md#每轮模型任务)。不重跑 C3 或 C6，不把整案结论当逐字段证明，不再调模型决定选路。
2. [原轮核算](../../../../services/api/app/socai2/investigation_task_budget.py#L236) 读取 `Run.limits`、尝试的策略工件和原轮模型步骤。按 C1 中 `query_preparation` 的 `query_window, log_query` 还原 `case_execution`，核对策略快照和版本。用 `accounted_steps` 和 `budget_reason` 核算当时已执行的模型步骤。同轮调用只计已发生的 C3 与实际 C4 模型步骤并预留 C6，前版已完成任务还要扣除已执行的 C6。无法核余量、执行未知、策略不符或到期时停止。
3. 将原绝对 `deadline_at`、总次数、总 token 限制及已计步骤传至单包和分批的计量、认领与发送。配置、计量、实际请求都受剩余时间约束。先核本次完整计划所需次数，局部调用逐次计量并为后续综合预留次数、token 和时间。每次只扣一次，不另领整轮预算。核查未全、局部失败或未知时按原计划保留缺口，禁止用未执行的综合充当答案。
4. **保存和防重。** 以 Run 和固定用途派生稳定操作键。在同一案锁下用 `store.event` 将 `investigation_task_memory_bound` 写入活动回执，保存任务、尝试、Run、C1、策略引用、发起人、profile 摘要、选题与序号、阻断原因及派生的取材操作键。相同意图重放按号读，主体或配置冲突拒绝。进入取材前释放事务。取材和分析沿用原认领与工件，按取材操作回执找到 `prepared_artifact_id`，不复制包、原答或正式题答。认领前停止用 `investigation_task_memory_stopped` 记录原因。题级工件属于案，按正文中的原轮标识核对，不能只用工件表的 `run_id` 查。
5. **防重范围为同租户、同案、同一目标 Run 的主分析。** 既有单包和分批身份按取材号派生，单靠该号不能防止跨工件重发。任务首次绑定和调查认领须在同一案锁内检查该轮的实际来源及既有认领。已有独立分析则保留原引用，不再建立并发任务分析。任务已绑定后只允许一份主分析计划，独立补核按父分析单独防重。原操作只读回，已认领未知不重发。未绑定任务核查的轮次保留原用例，不追改旧记录。

以下列出与既有独立入口的兼容边界。当前任务只发起主分析，不另做补核、批次续用或插件刷新专项。

| 入口 | 识别与计量规则 |
| --- | --- |
| `prepare_investigation_context`、`prepare_pending_investigation_context` 和读取 | 取材本身无调查生成，不占生成名额。换取材号、切换单包或分批都不能产生新的任务预算。 |
| `run_investigation_memory`、`analyze_investigation_context`、`analyze_investigation_batches` | 由已保存的 `PreparedContext.run_id` 解析目标轮。统一入口与直接调用在底层认领处共用上述约束。单包一次，分批按实际局部、整题、综合调用各计一次，不能重复计算入口本身。 |
| [独立补核](memory-followup.md) `supplement_investigation_analysis` | 按父分析反查目标轮。有效单包的遗漏或方向冲突允许显式补核一次，保留独立分析号，任务入口不自动发起。任务已绑定时，补核时限与原轮绝对截止时间取较早者，合计基础步骤、父分析及本次补核，父请求只计一次。未绑定轮沿用补核自己的时限和父子共享上限。 |
| [批次续用](incremental-analysis.md) `continue_investigation_batches` | 防重看本次目标取材所属 Run，不能借旧分析号绕过本轮认领。首版任务核查不自动续用，已绑定轮不再启动独立续用。其他目标轮继续按原合同显式核验。旧局部沿用不重复扣费，新查和综合计入目标轮，不能借用来源轮余量。 |
| [插件刷新](hindsight-refresh.md#插件用量与调查次数分开) `refresh_investigation_question` | 按插件自己的取材号、题号、认领、时限与用量核算。插件调用不占主调查次数，不受主调查次数上限约束，不形成调查分析的已认领标记。刷新不能替代调查候选或解除调查未知。LangGraph 编排、检索及嵌入不计作调查生成。 |

## 持续跟随的后续接线

**本步已实现并通过定向替身验证，主例覆盖新成员入案。** 已有在办案因新成员入案或引用材料换版暂停旧答时，周期检查在原轮查同一道题。复核人按原任务读候选或未核原因，不必再发一次用户检查。这里的自动化止于核查。首题、正式记忆、整案采用、报告与结案保留各自原流程。

### 先证明这条任务来自扫描器

[通用提交](../../../../services/api/app/socai2/analysis_tasks.py#L100)也会转交 `source`。仅凭 `periodic`、空用户、摘要或 `AutomaticCaseActor` 对象无法证明扫描来源。采用以下最小约束。

- **登记时留凭据。** [`check_updates → _register_check`](../../../../services/api/app/socai2/case_update_scanner.py#L94) 复用 [AnalysisTaskStore._accept](../../../../services/api/app/socai2/analysis_task_store.py#L73)。只为扫描实际新建的任务同事务写入 `case_periodic_registered` 回执，按任务号派生操作键定位，绑定租户、案、任务号、原操作键、不可变请求指纹、来源及意图、`AutomaticCaseActor.snapshot()`。通用 `submit / accept` 不接受可开启该能力的参数，也不凭同键命中为已有任务补标。保留现有请求载荷与对外合同，不以准备时会更新的 `observed_input_digest` 作身份证明。
- **执行时核来源。** 候选资格先按本案持久标记和库内任务核对，在本轮 `bind` 再核该标记、当前尝试和冻结输入。未标记的旧周期任务、通用提交的同名任务维持原基础路径，不认领题级执行。标记与任务不符时拒绝服务核查，不能退回用户身份。服务决定记来源引用，按任务与候选读回时可核本次登记，不依赖调度进程内存。

### 周期任务的执行与读回

| 步骤 | 已有调用与输入 | 本步接线和通过条件 |
| --- | --- | --- |
| 1 登记与冻结 | [扫描器](../../../../services/api/app/socai2/case_update_scanner.py#L105) 依现有到期、在办、停止及材料变化规则，经 `refresh_current` 和上述专用登记写入任务。[CaseTaskExecutor.prepare](../../../../services/api/app/socai2/analysis_case_executor.py#L144) 重验输入并冻结 C1 | 扫描不直接调用模型。仅接 `kind=case_investigation, subject_type=case, intent=check, source=periodic`，空请求载荷，`submitted_by` 与基础 Run 的 `requested_by` 皆空。沿用准备阶段已有跳过规则。未产生 Run 时不产生题级决定 |
| 2 核服务来源 | 执行器从本次 `AttemptContext.case_actor` 取得 `AutomaticCaseActor`，随 `CurrentAttempt` 在 `before_finalize` 交 `run_task` | `C4.routing` 已提交且 C6 未开始。按[同轮绑定](#同轮调用合同)在案锁内回查同租户、同案唯一任务、尝试和基础 Run 的状态、类型、身份及本次新认领的 `Claim`，核输入清单、C1、策略工件、范围版、成员与材料。服务来源与库内绑定必须同时成立，空提交人、传入快照或调用标志均不能授权 |
| 3 只选待核原题 | `bind → resolve` 只读本轮 C1 的 `update_context.memory_continuations` 及当前案内记忆 | 只选 `pending` 中题源、题版、范围、待核入案或换版序号与现行材料仍匹配的题。即使整案发生变化，只要未影响原题或没有清单就不回退到首题，不接受显式选题。用原题、命题、证据要求、原字段与新增或替代材料逐项核对。暂停旧答只从同题上一正式版读取，标作 `historical_judgment`。未受影响题不变 |
| 4 同轮分析 | `TaskDecision.request() → run_investigation_memory` 共用原[取材与模型分工](memory-run.md#每轮模型任务) | 同一案、同一 Run 共用 `operation(run_id)` 和一次主分析认领。只走原单包或必要分包路径。无适用题、全阻断或预算不足时保留原因，适用题和受阻题分列。无适用题不取材、不生成，按原规则继续 C6。绑定损坏按原错误返回，不能伪作无题 |
| 5 读回与人工复核 | C6 前独立保存决定、取材与结果或停止回执。`InvestigationTaskMemory.read(case_id, task_id, run_id)` 按号还原 `TaskMemoryReceipt` | 分开读 `decision.binding`、发起身份、`reason / blocked_questions / gaps`、`calls`、`questions` 和 `candidate_source`。有候选时按来源与题号走 `read_investigation_candidate`。人按[原复核规则](#分析结果怎样交给复核人)显式确认可确认的候选。待换版仍要逐项核对替代字段，不能用确认快捷入口跳过。服务本身不写正式答复，旧答保持暂停，既有版本可读 |

### 服务工件怎样兼容用户工件

- **用户路径保持原样。** `case_create / initial`、`user / check、rerun` 继续要求受信同租户用户，提交人、请求人和当前运行用户一致。旧工件仍要求 `actor_id` 为用户 UUID 且和原创建记录相符。旧版无服务字段，按原序列化、原操作键、指纹和摘要验证，不回填，不因新增可空字段改变旧摘要。
- **服务路径单独判别。** 仅上述内部执行回调可建立服务身份，沿用 [AutomaticCaseActor.snapshot()](../../../../services/api/app/socai2/case_update_scanner.py#L20) 的类型、服务名、版本及空用户。[`ServiceOrigin`](../../../../services/api/app/socai2/investigation_periodic.py#L27) 保存有版本的登记快照并绑定 `tenant_id, case_id, task_id, attempt_id, run_id`、任务来源及意图，已有字段可通过同一决定引用。用户与服务两种身份互斥。服务版用户列 `actor_id / created_by` 为空，服务身份进入后台操作记录和请求指纹，不能把空值转为 UUID、字符串或假用户，不进入模型业务视图。
- **全程可核。** `TaskDecision`、`PreparedContext`、单包请求及 `MemoryAnalysisRecord`、分批 `BatchClaim` 和相关回执均须能核回同一身份和来源。分片可沿原分析号回查认领，逐项核创建列、所属轮、取材号和决定。取材、两类分析、`_saved_result`、候选复核与用量读取共用同一判别。缺快照、混入用户、错服务或错绑定不得派发或将其读成有效候选。保留现有外层工件查找键及稳定防重键。
- **入口不放宽。** 仅在当前运行决定和原 `in_flight` 绑定下允许服务执行取材和主分析。不把服务主体开放给预览、已完成任务的显式 `run`、独立取材、补核、续包、插件或人工记忆写入。不改变原用户入口与终态校验。已存在服务决定时，人工按号读取，不换用户重复发起。只读验证使用持久化绑定，无须运行中的上下文，不能因任务已结束而读不到原候选。

### 原轮计划和额度

沿用 C1 冻结的待核清单、`C1.executor` 原轮计划与 `final_reservation`。C3 负责整案初判，C4 只补必要依据，已有图和路由提交后才核待核原题，C6 保留整案综合。题级实际选题、已用步骤、剩余额度、预留或未发原因记入同一 `TaskDecision` 和原执行回执。按[同轮额度](#同轮额度如何交给-c6)沿用原 `limits` 和绝对截止时间，先核 C3 与实际补查消耗，预留 C6 次数、令牌和时间，分包时另保留必要综合。余量不足不另开轮次。C6 只接题级计量，候选不作事实。执行及三个用量读口按本轮分析号和步骤号各计一次，插件独立计量。无新增模型步骤或重试。

### 本步直接验收与部署实证

[06 直接回执](../../../../docs/operations/evidence/investigation-v2-periodic-20261213-01/README.md#验证记录)记录 240 项通过，Ruff、独立导入和严格校验通过。实际使用扫描器、执行器、题级编排和读写代码。存储、尝试绑定、整案外部执行和模型网关使用替身。05 独立只读复核未发现存储与 HTTP 直接阻断，整项变更的结束审计另计。

1. **已验新增入案主例。** 复用[执行器定向用例](../../../../services/api/tests/test_socai2_investigation_task_execution.py)及已有存储、网关替身。从 `check_updates` 的实际登记路径取得任务，交实际执行器，首答已确认，新成员入案后旧答暂停。核 C1 冻结待核、C4 路由提交、同题取材、候选持久化、C6 的先后。C6 内和任务结束后按原任务与 Run 读到同一服务来源、候选及用量。确认前没有新正式答复，随后由受信用户按原入口逐项复核，按版查回暂停前后和复答，确认人是实际用户。
2. **已验直接受影响的分支。** 沿用单包、分批和旧用户读回用例，核服务工件可读，旧用户指纹和确认规则不变。对照通用提交的 `check / periodic` 同样空用户、无扫描标记时不核题，错绑定不得派发。扫描任务存在整案变化但无受影响原题，以及仅够 C6 时，核题级零发送、未核原因可读，基础流程继续。显式入口不能借服务身份或同轮另发。核题级消耗与 C6 预留，保留既有用户首轮、普通续轮和未装配兼容。
3. **部署与真实触发分别核对。** 换版只复用既有待核和替代字段用例，未跑完整换版周期。两包加综合的验证使用替身，真实模型跨包综合与质量未验。真实 Kafka 周期接续须另有已加载版本、增量入站、自然扫描登记的任务及尝试、同轮服务决定、候选或原因、共享用量和人工读回证据。既有用户 `check`、构造任务或替身均不能代替。本次直接验证不包含部署。下节另有新批部署和自然周期实证，旧批不重跑。

## 本机部署与自然周期同案验收

2026-12-13 · `investigation-v2-periodic-live-20261213-01` · **本机两波 Kafka 自然周期同案流程通过。** 目标是在本机原有服务中，让新告警经过事件和调查两次自然周期，在同一案内暂停并续核原题，核到人工确认、报告和交接读回。前批用户检查和本次替身验证均保留原结论。

**适用规格。** 复用[同轮服务绑定、预算与读回](../specs/socai2-investigation-data/spec.md#L1777)、[在办成员跟随](../specs/socai2-investigation-data/spec.md#L1870)、[案内记忆与阶段稿](../specs/socai2-investigation-data/spec.md#L2066)、[同轮计量与 4177](../specs/case-investigation-history/spec.md#L33)和[产品 War Room](../specs/socai2-case-investigation-workspace/spec.md#L485)。本次只部署和验证既有实现，不增接口、存储、模型步骤或页面，不改共享扫描策略、预算与其他业务。

### 先核本机运行版本

**部署核验。** [原 dispatcher](../../../../docs/operations/evidence/investigation-v2-periodic-live-20261213-01/07-deploy.md#本步结果)和[调查 HTTP](../../../../docs/operations/evidence/investigation-v2-periodic-live-20261213-01/05-deploy.md)已核实际加载版本。调度进程唯一且持锁，原策略、预算及周期不变，题级工作流和服务来源校验已装配。HTTP 健康与同库同租户核对通过。只读复查使用前批 War Room 和用量记录，新批真实触发须另凭自然登记、运行和读回结果判定。

1. 在当前工作树通过 `openspec validate complete-socai2-investigation-chain --strict --no-interactive` 后，核本机原 dispatcher 和调查 HTTP 的实际服务归属、版本、配置挂载、在途工作与保留方式。仅在不打断在途工作的条件下定向同步这两个服务。保留既有库、数据、消费者及其他服务，不另开 dispatcher，不操作 21。
2. **部署通过条件。** 核运行进程实际加载本次扫描登记、题级服务身份、任务读回和同轮计量代码。dispatcher 的题级工作流、原模型与取材配置可用，调查 HTTP 能按原有接口只读访问同库同租户。核唯一活跃调度、原扫描配置与调度正常、服务健康。只读核验不发 Kafka、不调模型。记录版本和装配一致性、实例数与读回检查状态。仅构建成功或存活探针正常不足以开始新案。
3. 按原配置等候事件与 Case 各自到期。确需缩短周期时，仅允许经证明与其他业务隔离的本机文件配置，仍由原单 dispatcher 执行，单列配置差异、隔离依据及恢复核对。不能隔离则继续原周期。不得修改共享节拍、业务到期时间或直接调扫描函数。

### 部署通过后走同一案

**本机同案验收。** [首轮](../../../../docs/operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#首轮同一任务)带目标升案后登记原题、保存候选，复核人确认第 2 版。第二波完成分诊并进入原事件时，调查仍在首答范围。[事件到期重诊](../../../../docs/operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#事件自然周期)后，[调查到期接收入案](../../../../docs/operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#调查自然周期)，暂停旧答到第 3 版。扫描登记和 `decision.service_origin.registration` 一致，`binding.selection=pending` 选回原题。第 2 版仅作历史判断。两轮均在 `C4.routing` 提交后、C6 前保存单包候选，按任务读回一致。未手动发起检查。

[显式复答与阶段稿](../../../../docs/operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#原题复答和阶段稿)已核第 4 版复答、四版记忆和后三版草稿索引及正文。[调查 HTTP](../../../../docs/operations/evidence/investigation-v2-periodic-live-20261213-01/05-read.md#人工复答后的-war-room-终态)核同题前后状态。两轮各三次自有调用，题级 `complete`，整案均 `partial`。续轮比较另有[缺本轮依据的提示](periodic-case-flow.md#续轮-c6-比较段为何仍待核)。[正文质量未验](../../../../docs/operations/evidence/investigation-v2-periodic-live-20261213-01/07-run.md#两轮整案交付边界)。原两轮未用跨案历史，[另行只读检索](../../../../docs/operations/evidence/investigation-v2-history-local-20261213-01/06-cross-read.md)未回填原轮。

**两站读回。** 原版 4188 核过[首答](../../../../docs/operations/evidence/investigation-v2-periodic-live-20261213-01/02.md#首答现场核验)和[暂停](../../../../docs/operations/evidence/investigation-v2-periodic-live-20261213-01/02.md#暂停现场核验)。[新版 4188](../../../../docs/operations/evidence/investigation-war-room-live-20261213-01/02-live.md#真实浏览器核验)在复答后从原题查看上次依据、回看暂停和返回最新，桌面及窄屏通过。采用与最近结果分属不同轮次仅经组件测试。[本批 4177 快照](http://127.0.0.1:4177/#20261213T130229457622Z)已核四版、三稿索引、两轮用量与原件，见[冻结查阅记录](../../../../docs/operations/evidence/investigation-v2-periodic-live-20261213-01/08.md#查阅验收)。

| 次序 | 实际操作 | 本段通过条件与下段依赖 |
| --- | --- | --- |
| 第一波 | 独立批次从原 Kafka 入口发送两条高危观察。仅 `source / connector_type` 使用约定的 `lyc` 前缀，其余业务字段无测试标记 | 核真实接收、两条分诊、归入同一事件和覆盖这两条成员的事件诊断。未就绪等待原调度，不补任务、不手工检查 |
| 升案与首答 | 受信用户带目标将该事件升为调查。由正常首轮任务登记原题并核查，按任务读回，人工显式复核并生成首份阶段稿 | 核首题只登记一次，C4 路由提交后、C6 前已保存可复核候选。按号核整案结果及交付，核记忆登记、首答、对应草稿后才投第二波 |
| 第二波与自然触发 | 从同一采集入口发送一条关联的低危增量。只观察原事件与同一在办案的自然周期 | 核分诊、同一事件新增成员及覆盖增量的 `incident_diagnosis / check / periodic` 任务和诊断。核同案跟随、新增入案、旧答暂停。以[扫描登记](#先证明这条任务来自扫描器)及 `case_investigation / check / periodic` 实际任务、尝试、Run 证明本次服务来源。两层均不得手工 `check / rerun`、改到期、预置任务或代填扫描来源 |
| 续轮与复核 | 读取 C1 待核清单和服务决定，按原案、任务与轮次读候选。人工确认前留暂停版阶段稿和旧答读回证据。再由受信用户逐项复核、确认并生成复答版阶段稿 | 必须自动选回同一原题，上一正式答复仅作历史判断。核候选持久化早于 C6、服务没有代人确认。按序号读登记、首答、暂停、复答四个时点和后三份草稿。若仅有阻断原因，保留回执，不能代填候选或记作全程通过 |
| 对账和交接 | 两轮核原计划、实际模型调用目的与输入输出、已用与 C6 预留。查整案结果、报告及记忆，在同案范围核 4188 和 4177 | 执行回执与详情、历史列表、指定轮次卡片用量一致，题级调用逐次计一次，插件独立。4188 从原产品登录核 War Room 原题、进展、待核及复核后变化。4177 从新快照核原轮步骤、四版记忆、War Room 及三稿索引，全文由服务内部按号读取。分别记录两站可见范围。新版首屏由[产品站独立实点](war-room-product.md#4188-整案进展与同题对照)核对 |

**结论和证据。** 部署、真实触发、题级候选、人工确认、整案交付、内容质量及两站读回逐项判定。保留 `partial` 与未决范围，条件未触发的跨包综合和换版另列。失败或未知保留停点，不重复投递或重发未知调用。不得用用户任务、脚本拼装题级请求或另建案例补齐自然周期证据。继续按原规则保留旧批，候选不自动转正。整案采用另核，不执行正式发布或结案。

私密原件、配置及关联核对只进 `.local/validation/investigation-v2-periodic-live-20261213-01/`，目录 `0700`、文件 `0600`。正式回执进 `docs/operations/evidence/investigation-v2-periodic-live-20261213-01/`，只写结构、检查状态和非敏感证据路径。业务字段值、标识、原文、提取摘要、日志及凭据不得带入回执或会话。

## 前版直接验收

以下为前版显式应用的直接验收，保留原引用。当前步骤见[同轮接线直接验收](#同轮接线直接验收)。

[06 直接验证](../../../../docs/operations/evidence/investigation-v2-task-memory-20261213-01/README.md#直接验证)共 178 项通过，含新增应用验证 8 项，Ruff 与 OpenSpec 严格校验通过。应用测试实际走服务、LangGraph、序列化和读回，存储与模型网关使用替身。07 已核装配，同案实证止于首轮 C6 超时，未执行题级分析。

| 责任与顺序 | 必须见到的结果 |
| --- | --- |
| 06 应用装配 | 由真实应用处理器从配置创建服务并调用，调用端只传案、任务和指定轮次。定向测试可在网关边界使用替身，复用已有选题测试。验证不依赖现场脚本查库、预览返回或手工构造取材请求。 |
| 06 首答前与续轮 | 以两次已完成任务分别发起。首轮命中原登记，显式保存正式首答并有新成员入案后，普通续轮命中同一案内题和新 C1。取材能查到旧答的历史角色及待核依据。只调用一次统一入口，无额外选题模型或 C3/C6。 |
| 06 预算与保存 | 对照原冻结策略、绝对截止时间和基础模型步骤核实际余量。够用时核实际计划和请求，余额不足不发送并可读原因。按任务和指定 Run 读回取材工件、分析号、逐题结果与候选来源。换到新一轮后仍能按旧绑定读取。未知不重发。 |
| 07 同案实证 | 用本机独立新批经同一应用入口，不向入口传执行依赖。按真实容量核单包或多包，只有同题跨包且局部有效才核综合。无历史入口记未查询，插件独立计量。限定条件未出现时不声称对应分支通过。 |
| 06、07 交给复核 | 单包以 `CandidateSource(kind="single", analysis_id)`、分批以 `kind="batch"` 和案内题号衔接现有预览及显式复核。按版读回正式记忆和阶段草稿。候选、正式答复、案件采用、报告发布分开验收，基础交付为部分时仍标部分。 |

07 仅按新批实际经过的分支保留应用调用、保存和读回证据。业务值和日志仅存本机，非私密状态进本批回执。
