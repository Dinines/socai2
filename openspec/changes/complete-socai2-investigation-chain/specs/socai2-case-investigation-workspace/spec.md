## ADDED Requirements

### Requirement: 调查详情按工作目的收纳原有页面

SpiritHub 案件详情 SHALL 提供案情总览、图谱与证据、问题与协作、历史记录四个一级入口。二级导航只显示当前组，保留原有十一项业务页、默认页、单页加载和读写边界。

#### Scenario: 直接进入历史调查后回看

- **WHEN** 使用者带指定轮次或结果直达案件调查历史、刷新、切换页面或返回
- **THEN** 按 URL 选中历史记录与调查历史，直达与返回保留原定位和列表状态，不额外打开其他页面或重放操作

#### Scenario: 导航与任务标识分开

- **WHEN** 从分析进度切入人工任务，或从人工任务返回案件页
- **THEN** 不在两类任务之间透传同名参数。收起和展开目录保留当前页与可访问名称，小屏可进入各组

### Requirement: 先确定响应类型再生成建议

三层建议 SHALL 只采用统一的新合同。动作目录预先确定核实取证、终端、网络、身份、修复、协作、观察与暂缓七类共二十种具体动作，以及每种动作允许的对象和必要依据。模型只能选择本次明确提供的对象、证据和动作。类别和目的由程序确定，未知码、错误对象、缺证、跨范围和执行字段必须拒绝。程序不得从自由正文推断动作或将未识别动作改成人工任务。

#### Scenario: 建议读取者根据类型消费

- **WHEN** 下游读取任一告警、事件或案件的合格建议
- **THEN** 无需解析正文即可获知唯一首选、具体动作、对象类型、适用范围、原判断版本、优先级及操作风险。监测必须有观测窗口和升级条件，暂不干预必须有重开条件，不能成为接受风险或执行授权

#### Scenario: 发布后独立会话

- **WHEN** 新分诊或整次诊断正式发布，或案件采用一个新判断版本
- **THEN** 按已提交的源版本独立生成一次建议。分组中间结果和重复读取不触发。建议失败保留源判断，晚到建议不得替换其他版本

### Requirement: 独立响应建议任务按原版存读

服务 SHALL 在源事务中幂等登记建议任务，仅在源事务成功后按租户独立消费。建议请求和每次结果保留独立版本。查询为纯读取，分开任务状态与交付完整度，不返回后台模型材料或发起处置。

#### Scenario: 重放和失败不改变上游

- **WHEN** 同一源判断重复登记、生成失败、执行未知或晚于新判断完成
- **THEN** 不重复创建任务，不重做上游判断。失败可显式重试并保留原尝试，未知不自动重发，迟到建议只能在原版查看

#### Scenario: 按来源查询当前和历史建议

- **WHEN** 查询告警、事件或调查的 response-advice
- **THEN** 无参数仅取当前有效版本。指定历史时告警及事件核对同主体原运行与结果，案件核对原判断及可选的运行结果对。无来源、过期、未生成、排队、执行、失败和完整性异常可区分，来源错配不得泄漏另一主体

### Requirement: 每个主体独立提供有依据的响应建议

新版本告警、事件、案件分析 SHALL 各自交付本主体首选建议，包含目标、动作、时机、理由、依据、影响、条件及效果核查。不能借用其他主体、轮次或旧核实项补齐。新建议不授权任何审批、处置或升级。

#### Scenario: 证据只能支持核实

- **WHEN** 尚无法确认处置对象或行为性质
- **THEN** 给出限定到本条材料的核查方式、核查依据及后续判断条件。无法形成有效建议则如实记录交付缺口，不改告警原有核实项和升级判断

#### Scenario: 当前判断不同于最新轮次

- **WHEN** 读取当前或历史建议
- **THEN** 严格绑定实际来源、主体、运行、结果与适用范围。人工改判无对应建议时不借最新结果，旧数据不回填，失败、未知和未生成分开显示

### Requirement: 案件图谱中独立保存与复核攻击链

攻击链 SHALL 从原轮证据构建，节点和边各自标明确认程度、正反证据及时间依据。人工处理追加版本与审计，不改变原观察和历史报告。

#### Scenario: 打开调查图谱和切换对象关系

- **WHEN** 用户从案件打开调查图谱，或在攻击链路与对象关系间切换
- **THEN** 未指定场景时默认展示攻击链路，保留显式轮次。当前链只读取采用判断对应的已存版本，无唯一来源时可明确指定历史轮，读取不触发生成

#### Scenario: 共享对象但没有传播依据

- **WHEN** 两条活动仅有共同对象、战术或时间邻近
- **THEN** 允许展示关联线索，不生成已确认传播关系，时间不明保持未知

#### Scenario: 仅有告警且缺少主机行为

- **WHEN** 当前轮只有告警时间、标签或共同账号，无法定位跨记录的活动关联
- **THEN** 展示线索和证据缺口，复用案件故事与对象关系入口，不生成主机内部行为、传播箭头或确认路径

#### Scenario: 有会话关联但未证明传播

- **WHEN** 明确的同源会话证据支持两条活动属于同一会话，尚无影响或传播依据
- **THEN** 复核只限定该会话联系，不能确认恶意性、传播方向或其他关系

#### Scenario: 人工按原版复核

- **WHEN** 人工在指定链版本确认、修正、补充或排除节点和边
- **THEN** 核验同案来源和版本后另存复核结果，记录操作人、依据与理由，原版可读。旧版本不能覆盖新版本，依赖失效证据的建议需重评

#### Scenario: 复核后的报告与受影响建议

- **WHEN** C6 报告已发布，复核修正或排除一项活动
- **THEN** 报告保留当时链版本，当前视图标注变更，仅将直接引用该活动相同材料和字段的当前案件建议标为待重评，历史建议与其他建议保持原样

#### Scenario: 针对多个候选选择复核重点

- **WHEN** 分析服务针对已采用原版显式请求核查重点
- **THEN** 只可标注该原版现有候选对应的待核问题。无候选、放弃、失败和换版不产生当前提示，不改变事实、活动联系、整案判断或建议

#### Scenario: 还原原轮的 ATT&CK 来源

- **WHEN** 冻结材料有合法 ATT&CK ID，或冻结有效分诊指向同告警同轮并已校验的解释
- **THEN** 案件活动只展示该成员的检测标注或此前分诊判断及出处。每类来源可打开冻结材料或原分诊解释的对应字段。原件身份、版本或字段不匹配时不得回退到现行告警内容。不同成员、不同版本和无成员归属的查询行不得套用。标签不能改变行为证据、连接方向、人工状态或触发模型

#### Scenario: 标记可能入口或关键活动

- **WHEN** 分析员对当前可核实活动核对原件并提交修正
- **THEN** 可以记录或撤回可能入口、关键活动和人工阶段，作为人工研判另存。纯告警、字段冲突、已排除、待补证活动和关系不能直接标注。排除、补充或改为待补证时撤下当前标记及失效说明，保留补充时新写的待核线索。联系因端点变化转为待补证时撤下旧说明，再次确认不能复活已失效的研判。可回看各历史版

#### Scenario: 展开单次复核变化

- **WHEN** 分析员查看当前或历史修订版的复核记录
- **THEN** 按指定版及同轮直接前版展示本次决定、有效标记与关联变化。区分直接办理和端点变化引起的待补证。默认折叠，不主动读取历史，原版不显示复核对照。无法核验时不得替换为其他轮或生成猜测内容

#### Scenario: 从活动定位同轮对象

- **WHEN** 分析人员从有原始观察的活动打开涉及对象
- **THEN** 原图按本案、本轮、本版活动的同条记录和依据字段定位对象及已保存的观察关系。不得因名称相同、邻接或标签相同带入其他记录。定位不可验证时保持空态，不替换成整案图。可主动查看整轮关系或回到原版活动，不推断受损、传播或新联系

#### Scenario: 观察证据与传播结论分开

- **WHEN** 原始活动、上下游判断、人工标记和联系同时可见
- **THEN** 逐项区分记录性质、缺口和复核状态。原版报告提供当时可查的活动摘要与依据，未证实的攻击入口、传播和影响范围保持未知。人工复核不改历史报告

### Requirement: 既有同源平台显式启用调查办理

已有受信读取与精确受信来源的平台 SHALL 可以独立启用本案协作、人工整案判断与采用、人工任务。各自来源必须和调查服务完全同源。既有会话、路由权限、私密凭据中的令牌、用户和租户绑定校验不减。配置这些能力不授权其他操作，不改变其他模式默认行为。

#### Scenario: 同源启用并有明确对应

- **WHEN** 平台已显式启用一项，调用者具备原权限和有效绑定，当前原生办理身份与配置相符
- **THEN** 仅该组登记的路径和方法进入既有专门处理。写前核同案、租户和操作者，写后核原回执。其余原有受信转发保持原请求与处理路径

#### Scenario: 配置冲突、用户不符或未启用

- **WHEN** 未启用受信读取、启用来源与既有来源不一致或既有受信模式缺令牌
- **THEN** 拒绝无效配置。未启用的新操作不因原有信任自动获准。无绑定、无权限或原生身份不符时拒绝写入，不降级到通用写入，不代替用户改绑定

### Requirement: 案件卡片显示案件等级分类及当前整案判断

案件调查列表 SHALL 在原队列卡片中以文字显示案件自身等级、案件分类和当前整案判断及来源，保留优先级和办理状态。E02 的平台合同 SHALL 保持原生页面投影中可空的人工判定及前版引用。卡片不逐案补查详情，不从事件、告警、优先级、分类、判断正文或未采用的调查结果推断等级与判定。

#### Scenario: 改判与修改分类独立读回

- **WHEN** 分析员修改案件资料、保存人工改判或明确采用 AI 结果，并回到案件列表
- **THEN** 按原筛选重新读取队列，保留仍在列表中的选中态逻辑。等级与 P 优先级分别显示，分类按案件字段显示。仅在判断编号与有效来源可核对时，人工显示人工判定，AI 显示唯一采用的模型判定。改判不联动修改分类或等级

#### Scenario: 暂无有效判定或依据不足

- **WHEN** 一行只有系统说明、历史判断、缺判定字段、未能核对当前版本或尚无判断
- **THEN** 卡片 SHALL 表达相应空态或未核实状态，仍可读取已有案件等级、分类、运行状态和告警数量。未核实的提交不得作为已保存判定展示

#### Scenario: 手动刷新时所选案件已有更新

- **WHEN** 点击已有的案件列表刷新，服务返回所选案件的新版本，右侧卷宗仍停留在该案旧版
- **THEN** 列表 SHALL 保留当前筛选和选择，仅对仍打开且落后的该案详情补读一次。无变化不额外取详情，不新增通知或自动刷新机制

### Requirement: War Room 显示本人可办的调查和研判操作

产品 SHALL 使用现有案件详情、整案进展和原题位置，提供可区分的回应、整案人工研判、模型结果显式采用、提问与发起调查、候选确认。用户不得手填内部定位或冒充操作者。

#### Scenario: 人只需要说明或另行改判

- **WHEN** 当前整案判断待复核，或某一原题尚无候选
- **THEN** 页面 SHALL 允许原目标旁只填文字保存回应，说明下轮自动参考、不单独触发调查，并按原作者、时间与版本回看。整案判断旁另提供修改判断及填写理由的操作，提交后显示独立人工版本、原 AI 判断和来源。保留原有题答及分派，不能将回应读成改判

#### Scenario: 最新调查与当前人工判断并列

- **WHEN** 新 AI 整案结果已保存且当前判断来自独立人工研判
- **THEN** War Room SHALL 保持顶部人工判断，在旁边显示最新结果、差异、范围与原轮查阅，提供保留当前及显式预览采用合格结果的通路。平台仅按受信映射接已约定操作，预览、退出、过期或不符合条件不换版。成功后刷新须读到新采用来源和旧人工版本

#### Scenario: 在没有新告警时自己决定新题何时调查

- **WHEN** 分析员从同案目录登记具体问题或待调查方向，暂时没有可核材料也未另填下一步
- **THEN** 页面 SHALL 允许登记，显示待查、立即调查入口和原周期办理方式。发起后按同题读取受理状态、已核范围、各类查询结果或缺口、下一步及可复核候选。同一输入已受理时显示现有状态，不重复提交模型工作。候选确认与原题回应保持独立

### Requirement: 在当前判断和每个具体问题旁独立回应

SpiritHub SHALL 在原 War Room 的当前判断及每个具体问题旁提供「人工回应」及历史查阅，沿实际登录和本案映射接调查服务。只要求使用者填写一段文字。

#### Scenario: 无可用调查工具或候选仍能说明核实情况

- **WHEN** 用户从整案判断或问题旁提交线下核实情况、未知事项或下一步
- **THEN** 页面 SHALL 自动携带当时目标和版本，直接提交非空纯文本。没有可用候选、未作答或待复核时不得隐藏入口。成功后依回应编号按需翻页，回读目标、作者、时间、原文与版本，其他同案查阅者刷新可见。旧版回应与当前版本明确分开
- **AND** 平台 SHALL 在现有受信范围内单独转发同案回应的读取与提交，核对实际会话、租户及用户，回应不依赖办理选项查询或候选存在。不得要求手填内部标识、选择结论或上传凭据。页面不得显示成已核证据、正式结论、完成分派或已确认候选

### Requirement: 通过真实平台会话在 War Room 办理原题

SpiritHub SHALL 在原 War Room 通过调查业务 HTTP 提供目录提问、直接分派及显式确认候选，保留既有只读浏览与历史回看。仅受信 GET 的配置不得自动获得写入能力。

#### Scenario: 从真实选项开始办理并读回

- **WHEN** 登录用户在已配置本案操作的工作台显式提问、分派、改派、清空或确认
- **THEN** 平台 SHALL 核实登录映射的租户及用户与原生应用身份一致，写前再核，仅按显式配置转发指定操作。页面仅允许选择服务提供的同案同序号可用对象并填写必要业务输入。提问须填写具体问题或调查方向，下一步可选。确认前须展示候选、依据、反证与缺口，并支持填写理由及必要的成员核查。成功后以回执序号 `S` 读回本案 `(S−1, S]` 的操作人、变化类别与受影响原题，再刷新最新正式状态、历史与可办选项
- **AND** 页面 MUST NOT 要求手填内部标识，或把处理人当作提出人或确认人。没有真实目录、办理人或候选时不得合成选项。冲突及读取失败应明确显示，不假定写入成功

#### Scenario: 仅写方向即可登记并核对回执

- **WHEN** 用户从当前案件目录选题，填写具体问题或调查方向，留空下一步
- **THEN** 页面 SHALL 允许提交，平台仅在登记操作允许省略 `next_step` 或传 `null`。其他字段、受信身份和候选确认校验保持。回执区间的缺省下一步应为 `null`，原话、提问人、题号和未答状态一致才展示登记成功
- **AND** 已填的下一步 SHALL 保留原文。页面不得用补造的下一步、已受理、调查中或已作答替代未填和未答状态

#### Scenario: 在原题显式发起并读取实际进度

- **WHEN** 用户在当前可办理的案件点本题「立即调查」，服务允许按该题版发起
- **THEN** 平台 SHALL 沿 War Room 受信配置和写前身份复核，只转发一次 `POST /cases/{case_id}/war-room/questions/{question_id}/investigate`。只收 `operation_key` 和正整数 `expected_version`，不接受查询参数。必须核上游 202 和本案任务回执，操作未知不得重发
- **AND** 页面 SHALL 在受理后重新读取本案 `actions`，即使记忆序号未变。按题号、题版与任务核对进度。任务受理、实际执行、已核范围、候选待确认和正式答复分别显示。缺来源、任务未绑定、题版变化或回执未知时保持可查，不得把旧范围或未查当成新题结果

#### Scenario: 整案修改和补充核实分开

- **WHEN** 分析员进入 War Room 的整案进展、核实记录或调查问题
- **THEN** 当前判断旁 SHALL 只提供「修改整案判断」作为改判入口。弹窗显示原判断与版本，要求判定、正文和修改理由，明确保存为新版本和旧版回看，不提供重复回应入口。独立「核实记录」区 SHALL 显示对应判断版与「补充核实情况」，原题提供「回应此问题」
- **AND** 保存核实情况和问题回应 SHALL 仍绑定各自真实版本，只读、无有效目标、空记录、历史记录和读取失败分别处理。页面不得伪造无目标的整案写入、改变当前判断或问题答复，也不得触发分析

#### Scenario: 浏览与显式写入分开

- **WHEN** 用户只浏览历史、选择候选预览、刷新、取消或切换案件
- **THEN** 工作台 SHALL 保持只读并隔离上下文。任何查询不得自动发起分析、确认题答、执行响应或采用整案。切案后不得沿用旧案选择
- **AND** 从「查看判断原轮」快速返回原案最新 War Room 时，页面 SHALL 重新读取本案适用的办理选项和回应。原案原版仍满足条件时，无需整页刷新即可恢复相应入口。切案、换版、历史只读、不可办理或旧请求迟到时 MUST NOT 复用陈旧视图、目标或选择。返回、重读与刷新不得发送或重放业务写入

### Requirement: Workspaces distinguish effective risk from round opinions and show changes

4173/4177 SHALL 从相同后端生效值展示事件/Case 的严重程度及优先级；列表、详情、筛选/统计及导出同源，指定 Run 读取当轮意见。页面 SHALL 同时可查当前来源/依据、本轮意见及未应用原因、人工优先级及系统建议，不能用演示数据或当前值补历史空项。自动上调/人工升降/降低建议 SHALL 有可追溯时间线；生效修改和活动同事务保存，重复操作不重复提醒。

#### Scenario: An automatic escalation is opened from the header
- **WHEN** 当前等级中→高，用户从页头变更提示进入时间线
- **THEN** 看到真实前后值、时间、理由和来源Run，并可打开该轮意见；人工历史不被抹掉，旧轮次不读最新值冒充原意见

#### Scenario: The model recommends a downgrade without applying it
- **WHEN** 当前高、本轮建议中
- **THEN** 页面显示“建议中，当前高，未自动降低”，普通提示而非执行错误；同等级无变更提示，相同未应用建议的逐轮记录保留但不重复弹提醒；测试来源继续紫色

### Requirement: The audit workspace reads task time without replacing file logs

4177 SHALL 展示受理、确认入队、任务/尝试开始及本地结束、当前实际步骤与耗时、原状态/原因，均来自任务HTTP及真实关联。排队、准备、实际执行、预约重试、本地结束且远端unknown SHALL 分开；缺时间保持未知。页面 SHALL NOT 伪造卡死判定、堆栈或作为文件日志唯一载体。

#### Scenario: A waiting task has no confirmed enqueue or Run
- **WHEN** 已受理任务尚无确认入队时间，也无真实Run
- **THEN** 显示受理事实及未确认/未记录状态，不将等待时间写成执行时间，不借用另一任务步骤；后台异常沿配置日志文件排查

### Requirement: Internal audit flow exposes preserved node details beside the flow

4177 内部调查查阅页 SHALL 在宽屏左侧显示紧凑流程、右侧显示所选节点详情，在窄屏按上下顺序可用。详情 SHALL 来自该节点实际保存的步骤、Run 和工件，分开显示模型提示词、输入消息和约束、原答、执行/校验失败原因以及原件入口。缺失、跳过、未分派、零行和部分交付 MUST 保留实际含义，不推断成功或补造输出；选择节点不得产生模型调用或业务写入。

#### Scenario: A deep model call failed before choosing an action
- **WHEN** Deep 模型已调用但因校验失败未生成有效动作
- **THEN** 流程保留可点击的实际模型调用，右侧可查原提示词、输入、原答及校验错误，未记录动作保持未记录

#### Scenario: The reviewer switches run or selects an absent node
- **WHEN** 用户切换模块/轮次或选择没有记录的节点
- **THEN** 清除上一节点内容并显示所选轮次的空态，不把其他轮次输入输出留在详情区；节点可通过键盘选择，原件仍可单独查阅

### Requirement: Internal audit views separate business conclusions from execution and citation quality

4177 SHALL 优先展示当前source_run_id实际保存的A判断/理由、I摘要/诊断及Case结论，运行状态、交付完整性、引用质量、材料缺口和采用状态分别呈现。stage_output_saved SHALL 表示正常保存结束，不作为错误或业务结论。模型原答、程序派生输出和当前采用判断须角色明确；纯引用错误不隐藏原业务结论，历史失败状态不追认为成功。

#### Scenario: A saved stage finishes normally with citation diagnostics
- **WHEN** A/I/C结果正常保存且有独立引用问题
- **THEN** 同Run原结论可直接读取，质量问题并列显示，正常结束不报错；未采用分析不冒充当前判断

#### Scenario: A selected Run has no saved business result
- **WHEN** 所选Run没有同主体且source_run_id匹配的已保存业务结果，或只留下没有结论正文的取消/未完成记录
- **THEN** 明确显示本轮没有已保存业务结论，保留该Run原答/错误/空态入口，不用其他Run、当前采用或模型原答推断替代
- **AND** 采用状态分别说明保存时回执和快照中的当前采用；缺少当前判断来源时显示未核对，不推断已采用或未采用
- **AND** 已存在的取消/未完成记录仍展示其原状态，不把记录存在解释成已有业务结论

#### Scenario: C3 needed a section completion
- **WHEN** 同C3阶段保存初答、补答及合并结果
- **THEN** 每次实际输入/请求/原答和程序合并分别可查，字段来源可追溯，失败及未补字段如实显示

#### Scenario: Large module input is opened
- **WHEN** 用户展开超过预览长度的本Run原件
- **THEN** 沿原件入口读取完整内容，折叠只影响展示，不裁剪原件；切换Run清空旧详情，读取无业务写入或模型调用

### Requirement: Page data readiness is independent of investigation workflow maturity

本轮页面数据合同 SHALL 以字段可持久保存/回查、来源关联及确定派生规则验收，允许通过真实数据库读回与导出交接，不要求先完成模型质量、VPN对照、实时页面写表或跨域接线。已有字段但当前无样例 SHALL 标为未产生数据，不当成结构缺口。原页面模板保持，允许必要字段绑定及缺值呈现适配；缓存、示例文案和演示值不能作为唯一业务数据来源。

Case列表“判定” SHALL 为current_assessment.conclusion的读取别名，携带其来源、时间和适用范围，与资料/概览同源，不新增重复determination存储。无当前判断返回null；系统收尾保留system身份，技术原因从执行记录读取。分类 SHALL 只从独立Case管理字段读取，证据/威胁计数 SHALL 使用版本化证据合同及计数状态，真实数据路径不得继承Incident分类或沿用演示数组长度计算。

#### Scenario: Data contracts are verified while a later model improvement remains pending
- **WHEN** 管理字段、当前判断、独立证据及来源已在隔离数据库保存并可按合同导出，而模型或流程仍待优化
- **THEN** 可以单独交接数据合同并继续前后端开发，模型质量任务仍保留未完成；不能把此交接说成全部页面功能或调查质量已验收

#### Scenario: A historical case has no current assessment or evidence index
- **WHEN** 读出旧Case而两个当前指针均为空
- **THEN** 判定与证据计数返回各自真实缺值及状态，原告警/材料仍可回查；不借最新Run正文、Incident分类或0计数填补

### Requirement: Real workflow exports can drive the existing review pages

按用户最新阶段目标，系统 SHALL 支持将合成输入经真实入湖、Fusion、A/I/C/H及后续C得到的保存记录导出到既有页面，不要求先完成实时服务页面接线。导出 SHALL 保留环境／租户／原Case与Run身份、冻结输入、完整查询和模型工件、结果、人工任务版本及实际当前判断来源，并附导出时间和源文件摘要；合成输入与真实执行 SHALL 分开标记，不把预置回答当模型结果。

页面 SHALL 使用原布局和阅读方式，按独立来源身份追加导出案例，不覆盖既有记录或本地编辑。不存在的字段明确缺失；unknown用量不得补零，pending_update不得充当活跃Run，系统交接不得充当有效模型结论。无法从导出取得实际依据状态时 SHALL 显示未核对，不根据成员相同自行推断current。

#### Scenario: A completed workflow is exported for product review
- **WHEN** 新构造的案例已通过真实管道和模型处理，并导出数据库及相关工件
- **THEN** 用户可在既有告警、事件、Case及每轮页面回查真实保存值和来源，页面字段缺口单列；不会为了凑齐展示补造内容，也不会自动执行模型或业务写回

#### Scenario: A pipeline phase fails before model execution
- **WHEN** 合成入湖或上下游某阶段失败
- **THEN** 保留该批实际回执并核查服务可用性、授权、数据格式与程序行为后归因；不将服务／配置问题直接归为业务代码问题，不将失败批次标作端到端成功

### Requirement: Service-backed case pages use authoritative saved state

现有Case页面 SHALL 通过同一数据适配层明确区分本地演示、真实流程导出和新服务数据，保留已确认布局。本阶段以真实导出回查作为必要验收；下列服务写入、启动和并发合同仅适用于显式服务模式，不要求完成服务表单写入才通过导出验收。服务模式 MUST 从正式API读写真实Case/Run/Result/Task，不用localStorage模拟成功，服务错误不得回退样例；既有本地记录不得自动迁移或删除，导出模式不得把本地操作宣称为已写回服务。接口沿用认证与权限，不将模型凭据下发页面。

#### Scenario: A service write fails
- **WHEN** 用户在服务模式保存H或启动调查而接口返回错误
- **THEN** 页面显示真实错误并保留可编辑输入，不写本地成功结果、不生成假Run，不自动重试启动

### Requirement: Case queue and metrics share defined server-side semantics

系统 SHALL 提供有权限边界的Case集合GET，支持标题/完整ID搜索、状态/严重程度/负责人/指标筛选、固定业务更新时间与ID排序及1至50条稳定分页，返回items、筛选后total、next_cursor和总体metrics。cursor SHALL 绑定筛选及排序；指标 SHALL 对本租户有权读取的全部案件计算，独立于表格筛选和分页，不按任务/Run条数代替Case数。列表与指标应取同一只读快照，GET不得改状态或业务时间。

四指标 SHALL 沿PRD8.1的待分配、处理中、高严重程度和待人工跟进规则，只纳入新建/处理中案件；负责人未知不得当作未分配，待人工任务按Case去重。

Case队列每项 SHALL 返回来自正式同租户 `case_alerts` 成员关系的全部告警数 `member_count`，并提供 `active_member_count`，只计告警当前处理状态为 `new` 或 `in_progress` 的成员。统计 SHALL 在服务端覆盖本案全部成员，不受页面已载入成员、可视行数或本次队列分页限制；`completed`、`unknown` 不计活跃。正常读取到空成员集合为零；旧版本响应缺少活跃统计时产品 SHALL 保持未提供，不补零。本增量仅扩展Case队列项，不改变冻结告警DTO或持久化表。

Case列表的关联威胁 SHALL 使用现有 `page_data.evidence.threat_count` 及 `state`，保留部分覆盖和缺索引/不可用含义；不得由本页告警行、战术标签或风险值临时推导。CSV仍按当前已支持的公开列选择，不能提交未被导出合同接受的页面列名。

#### Scenario: One case has several open human tasks
- **WHEN** 一个处理中Case有多项未开始/进行中的H，另有已解决Case仍留未完成任务
- **THEN** 待人工指标只将前一个Case计一次，后者不计；翻页和搜索不改变总体指标

#### Scenario: A queue filter changes
- **WHEN** 用户点击指标或改变筛选条件
- **THEN** 使用新筛选重新从首页读取，旧cursor不得混用；结果total按新条件计算，保留总体指标口径

#### Scenario: A successor finds unfinished work after case closure
- **WHEN** 接班人从日常案件列表选择「已结案且有未完人工任务」
- **THEN** 列表和导出 SHALL 使用案件范围 `metric=resolved_with_open_tasks`。服务端在总数、排序和分页前选取同租户已结案且 `open_task_count > 0` 的案件，未完数只计当前版本为未开始或进行中的任务，原有四项总体指标各自保持原口径。
- **AND** 正数 SHALL 链接到该案的人工任务待办页。从该页能查看任务负责人、同案结案活动和任务编辑表单，返回案件列表保留筛选。打开这些入口不改变任务版本或案件状态。

#### Scenario: A Case contains members in different handling states
- **WHEN** 同一Case包含新建、处理中、已完成和未知状态的正式成员，队列只返回本案一项
- **THEN** `member_count`覆盖全部正式成员，`active_member_count`仅计新建和处理中成员；页面展示同一项的真实两种数量，旧响应没有活跃字段时显示未提供

### Requirement: Current assessment shows coverage and investigation-basis status separately

案件资料及调查概览 SHALL 读取current_assessment的实际结论、来源、时间及覆盖成员；不得由最新Run标题或零散评分合成当前判断。覆盖与input_freshness SHALL 分开显示：current为“本轮调查依据未变化”，stale为“调查依据已更新，需重新调查”，unverified为“暂无法核对调查依据”，附实际原因和受跟踪范围说明。current MUST 不宣称结论正确或全部外部数据最新；过期不删除旧判断。

#### Scenario: An accepted partial assessment covers only some members
- **WHEN** 有效partial被采用，但当前判断未覆盖全部成员
- **THEN** 显示适用X/Y及未覆盖成员，同时按实际输入比较显示依据状态；不得因采用或current显示整案全部查清

#### Scenario: Human evidence is revised after adoption
- **WHEN** H结果或范围变化使当前判断的受跟踪输入过期
- **THEN** 展示更新原因、原判断及来源，并提供显式准备新一轮入口，不自动改结论、结案或启动

#### Scenario: Review an adopted judgment in a saved 4177 snapshot
- **WHEN** 审查人在 4177 打开案件快照的「当前判断」
- **THEN** 主栏 SHALL 并列显示当时采用的判断及其唯一基础调查来源在同一份快照中的依据时效。人工反馈已更正且能定位时，主栏 SHALL 列出对应任务、冻结和当时现行的修订版次，可分别打开采用判断及反馈原文。来源不唯一或快照缺该轮时效记录时 SHALL 显示「未核对」，不得借用其他轮次或另一次 HTTP 观察的状态。

### Requirement: Pending and active baseline work remain distinct in the UI

页面 SHALL 分别展示待启动pending与running/unknown，允许同案活跃轮和下一pending同时可见；按钮 SHALL 使用服务端start_eligibility及真实回执。准备和启动 MUST 由用户明确触发，结束或刷新不得自动接续。服务冲突后应刷新状态并保留用户意图，不自动重派。

#### Scenario: Scope changes while a baseline is running
- **WHEN** 当前轮冻结A/B，用户加入C形成下一pending
- **THEN** 页面分别显示正在调查A/B与待启动A/B/C，旧轮结果保留原范围，当前轮结束后下一轮仍需点击启动

#### Scenario: An unknown run occupies the active slot
- **WHEN** 服务端报告unknown并拒绝新启动
- **THEN** 页面显示执行状态待核实及不能启动的实际原因，不改为已失败、已完成或提供自动重试

### Requirement: Human-task forms preserve explicit scope and immutable history

服务模式H表单 SHALL 对接任务及revision合同：完成须非空结果和明确result_scope，区分负责人、实际完成者/时间与修改者/时间，保留历史版本及来源Result。编辑 SHALL 携带expected_row_version及Case范围前提，冲突不得覆盖远端。元数据修改保留原完成事实，修改结果/范围/引用需重新确认；成员移出后的历史声明不自动缩小或扩大。

result_scope SHALL 显式列非空成员；对象仅在explicit_objects种类必须非空，其他种类允许不选对象；时间窗口 SHALL 允许两端同时null，填写时须成对有效。页面 MUST NOT 将对象或已知时间窗口变为所有H完成操作的统一必填项。

#### Scenario: A user completes a task then requests another investigation
- **WHEN** 用户明确保存有范围的人工结果
- **THEN** 先显示人工结果保存成功而非结论已更新，再允许显式prepare与start；保存H本身不得产生调查调用或pending

#### Scenario: Two users edit the same task revision
- **WHEN** 保存请求的预期任务版本已过期
- **THEN** 显示冲突、保留尚未保存的输入并提供读取当前版本的方式，不静默覆盖或本地记成功

#### Scenario: The confirmed member is known but the time window is not
- **WHEN** 用户填写非空结果、选择selected_alerts及本案成员A，对象为空且时间窗口两端为null，其他身份/版本校验有效
- **THEN** 可以完成保存，明确显示未提供对象或时间窗口，不强迫填造这些值，不扩大到其他成员

### Requirement: Investigation reading preserves real outcomes and deferred actions

历史/结果/材料页 SHALL 使用同Case同Run的已存结果与冻结来源，分别呈现目的、模型结论或系统交接、变化/影响、覆盖/限制及用量；字段缺失明确未提供，未知用量不补零。现有成员关联/移动动作 SHALL 使用正式事务接口和预期范围版本，保留旧轮。Q、响应执行、未接探索保存及通用管理 SHALL 明确不可用，不在服务模式模拟成功。

#### Scenario: Final synthesis is unavailable
- **WHEN** Run结束但仅有系统交接、预算停止或无有效模型结论
- **THEN** 页面展示实际停止原因与已保存材料，不把completed、报告存在或最新时间当成有效案件判断，也不覆盖已有判断的展示身份

#### Scenario: A user reaches a deferred AI entry
- **WHEN** 用户打开AI入口而Q仍为预留501
- **THEN** 显示AI问答暂未开放，不插入虚构模型回答、Run或已保存结果

### Requirement: Saved recommendations retain their body, target and source in read-only views

4173实际记录/Case服务模式和4177 SHALL 通过既有HTTP或同源导出显示建议原文及原始目标，动作类别不得替代正文。审批要求 SHALL 保留需要、无需及未知三态；来源引用与限制可展开。当前Case SHALL 仅从当前采用记录引用的Result读取建议，按来源分别显示；指定Run SHALL 校验主体、Result及source_run_id，不借最新或其他轮次补值。建议出现、采用来源或无需审批 SHALL NOT 表示已审批或已执行。

#### Scenario: Current adoption differs from the latest investigation
- **WHEN** 当前采用来源引用的Result与最新Run结果不同，用户随后打开另一指定Run
- **THEN** 当前来源区保留所引用Result的建议，轮次区只展示所选Run的建议；刷新或迟到响应不混用二者，正文和目标默认可读

#### Scenario: Recommendation reading fails or has no saved content
- **WHEN** Result读取失败、身份不匹配，或成功读取的结果没有建议
- **THEN** 失败显示可重试错误且不冒称空结果；成功空结果明确未保存建议，Incident未决问题不被转换为响应动作，unknown或缺失审批要求不显示无需审批

### Requirement: Adopted result basis preserves original scope and unresolved state

4173/4177 SHALL 按当前采用来源的Result分别展示已保存发现、支持引用、反证、问题与影响范围；所选Run展示自己的Result。发现和问题正文 SHALL 保持原文，观察/推断/待核/撤回及open/answered/unresolved/not_attempted分别呈现，不把已回答问题列为未解决。原Scope的告警、对象、时间窗、限制 SHALL 保持；当前成员覆盖另行计算。尚未读取或读取失败的来源 SHALL 明确其当前状态，不以空数组或其他轮次替代。技术结束原因 SHALL 留在执行信息，不作为业务未决事实。

#### Scenario: An adopted source includes a member later removed from the Case
- **WHEN** 当前判断引用的Result包含已移出成员，用户另选后续Run
- **THEN** 当前判断仍显示采用来源的原范围，当前覆盖单列；所选Run仅显示本轮依据和问题，切换/刷新不混用来源

#### Scenario: Saved questions are answered or not attempted
- **WHEN** 所采用Result同时保存已回答、未尝试或未解决的问题，以及已撤回的发现
- **THEN** 已回答问题和原回答单独可读，未尝试/待核保持真实状态，撤回发现不冒充有效支持；空列表、缺字段和读取失败分别显示

#### Scenario: A Run ends with a technical stop code
- **WHEN** 已保存Run带有stop_reason且其业务Result没有对应未决内容
- **THEN** 结束码仍可在执行详情回查，但不被导入或再次拼接到业务未决项/限制，旧导出原件不改写

### Requirement: Adopted human revisions and artifacts have readable frozen sources

Case详情、page_data与采用历史 SHALL 在原采用来源引用上增补构造现有读取路由所需的`task_id`、`run_id`，按同tenant/Case及被引用的版本/工件解析，其他来源类型返回null。人工来源 SHALL 读取指定TaskRevision的正文、状态、原Scope和引用，不改读任务current版本。工件 SHALL 按其原Run归属或Case级归属读取原正文并保留availability，不能将任意工件伪装为Result或自动采用新判断。4173/4177 SHALL 保持引用身份和正文来源，导出原件不改写，未知/未读取/读取失败与已读取空正文分别显示。

#### Scenario: The adopted human revision precedes the current task revision
- **WHEN** 当前采用引用旧人工版本，而任务current已经指向更新版本
- **THEN** HTTP来源提供旧版本的task_id，页面通过现有冻结版本GET显示旧版本正文、范围和引用；不使用current正文替代

#### Scenario: Adopted artifacts have different ownership and availability
- **WHEN** 采用来源分别指向Run级或Case级工件，某个工件为外部存储或读取失败
- **THEN** HTTP来源提供真实run_id或null，页面选择对应现有路由并验证返回Case/Run/工件身份；保留已成功来源，失败可只读重试，不用其他工件或Result填补

### Requirement: Event and Case results expose a saved business verdict

I 事件诊断和 C6 Case 综合 SHALL 在现有模型响应中独立输出 `business_verdict`，枚举为 `malicious`、`benign`、`false_positive`、`needs_review`。判定 SHALL 随该轮有效诊断或 Case Result 保存并通过现有 HTTP 提供，与结论正文、确定性、严重程度、人工分类及采用状态独立。原告警合同保持。缺失、非法或未能形成业务结果时 SHALL 保留可用原答与交付状态，未记录的业务判定返回 null。

#### Scenario: A completed diagnosis explicitly requires review
- **WHEN** 该轮诊断已保存且模型明确给出 `needs_review`
- **THEN** 当前诊断或指定轮次按原归属返回 `needs_review`，页面可显示待复核，旧记录缺判定时仍为 null

#### Scenario: A Case retains an older adopted result
- **WHEN** 当前采用指向一个旧的有效模型 Result，另有更新轮次或人工分类
- **THEN** 当前判断只读取该采用源的判定，指定 Result 显示自己的判定，人工分类不替代两者；没有唯一有效模型来源的采用记录返回 null

#### Scenario: The verdict unit is absent or invalid
- **WHEN** 新模型答复的判定缺失、非法或重复，仍有可用的结论单元
- **THEN** 保留可用结论与原答，标明部分交付，不由正文或现有属性猜测判定；未发布的候选判定不能成为当前判断

### Requirement: Internal investigation changes preserve the existing business presentation contract

提示词、工具及内部执行工件演进 SHALL 由后端reader/export适配到既有业务DTO，保持Case/Run/Result/Task身份、来源关系、枚举与coverage/freshness/unknown语义；MUST NOT 要求页面解释新内部主张或步骤才能显示当前判断。实际模型判断与执行原因 SHALL 分别读取业务字段和执行记录。Case严重程度/分类/状态只读取其实际管理来源，缺值不得从模型正文推断填充；图谱共现不冒充已证实因果。公开合同如需变更 SHALL 显式规划兼容，不借内部适配静默改变。

#### Scenario: A prompt or tool changes while the saved output contract stays compatible
- **WHEN** 新Run增加工具或使用新的内部结果版本并完成合法保存
- **THEN** 原页面布局仍能读取其当前判断、历史、材料、图谱及H，技术原因在执行详情回查；旧版本仍按原来源读取，不被补造或覆盖

#### Scenario: An H and member-change loop is reviewed through an export
- **WHEN** H及成员关联/移动通过现有服务或驱动保存，真实流程及新旧版本随后导出
- **THEN** 既有页面能回查保存值、成员范围变化、pending/活跃轮与判断依据状态；导出模式不宣称本地页面操作已写回服务，实时表单不是本阶段必要验收条件

### Requirement: Spirit Hub provides four investigation product pages

Spirit Hub new web SHALL 在现有应用外壳内挂载 4173 demo web 的告警、事件、案件和执行四页，分别使用告警、事件、案件和调查分析入口。`web` SHALL 从可编辑源码独立本地运行并支持热更新，复用所选环境的平台服务。其他页面 SHALL 沿用各自的页面记忆和状态逻辑。四页的业务数据 SHALL 完全通过 `socai2` 版本配套的 HTTP 合同读取和写入，沿用告警交接字段和主体、任务、Run、Result 的既有身份与状态含义。

#### Scenario: Spirit Hub forwards an authorized investigation page request
- **WHEN** 用户通过 Spirit Hub 打开告警、事件、案件或调查分析并请求 C173 业务数据
- **THEN** 平台校验自己的会话、路由权限与租户，再经四页共用的可信 HTTP 接线转发。转发不得调用已退役的调查上游 `/api/v1/auth/me`。未登录的页面请求由平台原入口拒绝。

#### Scenario: An analyst paginates the alert list
- **WHEN** 用户打开告警列表、翻页或调整每页条数
- **THEN** 页面默认按告警时间降序、每页 8 条，提供 8、15、25 条及上一页／下一页，按 HTTP 游标和筛选总数展示当前页。调整容量、筛选或排序时从首段读取，上一页使用已读页，当前页全选以当前页告警为范围。

#### Scenario: An analyst reads the alert category and verdict
- **WHEN** 用户查看交付的告警列表，又或者以现有人工反馈操作保存了新的判定
- **THEN** ATT&CK 类别来自 `derived.tactics[].label`，无值显示「未记录」。列表、概况和告警预览各呈现一条当前判定，优先取实际保存的 `facts.disposition`，否则采用当前有效的 `triage.verdict`。无有效结论时显示「尚未判定」，实际返回待复核时呈现「待复核」。人工修改保存后，以保存读回结果更新当前判定和来源。

#### Scenario: An analyst previews an alert from the alert list
- **WHEN** 用户从告警列表打开某条告警的右侧预览
- **THEN** 预览按 4173 贴右布局依次呈现「发生了什么」、告警信息、受影响实体和已读取的事件及 Case 关系。「发生了什么」优先展示来源描述，描述为空时在同一区块展示同一告警已读取的处理活动。底栏按「管理告警」「打开告警页」排列。可用的管理操作打开当前告警的管理表单，详情操作打开同一告警的概况。

#### Scenario: An analyst reviews the explanation and related records of an alert
- **WHEN** 用户打开告警概况
- **THEN** 页面保留研判栏，并以已发布分诊的理由及同轮保存的解释正文展示「发生了什么」。已有的来源引用在表格中展示字段、原件值和来源，同一原件共用入口，可回查被引用版本或同轮工件。ATT&CK、相关告警和 Case 分区展示各自 HTTP 结果，并区分查询空态与读取失败。

#### Scenario: An analyst reads the AI conclusion in the alert list sidebar
- **WHEN** 用户从告警列表打开右侧预览并查看告警信息中的 AI 分诊
- **THEN** 该区域只展示已发布分诊结论，不展开分诊理由或置信度；无分诊时保留明确空态。完整告警详情仍按原合同展示同轮解释及独立的来源检测、AI 分诊置信度，不能用其他分数补造缺失值。

#### Scenario: An analyst distinguishes a missing detection score from a missing rule
- **WHEN** 用户查看告警概况的检测卡且检测分数缺失
- **THEN** 页面按既有 `material.detection.confidence_state` 显示未提供、未计算、未启用、计算失败或历史值未核实，未知状态才显示未记录。检测规则使用独立标签，不能把规则名称或 ID 接在检测置信度标签后；有效零值保持为零。

#### Scenario: An analyst reviews the current owner in alert management
- **WHEN** 用户打开单条告警的管理表单，且当前负责人在人员目录中有对应记录
- **THEN** 「保持不变」括号内按当前负责人 ID 显示与候选人相同的显示名，随着候选搜索及分页保留身份含义。

#### Scenario: An analyst opens the alert's original data
- **WHEN** 用户打开告警原始数据并查看一个材料版本
- **THEN** 默认显示该版本 HTTP 返回的 OCSF 原文或其空态。材料接口返回实际富化内容时，页面提供富化数据入口。

#### Scenario: An analyst reviews an alert query skipped before execution
- **WHEN** 告警 A 查询步骤保存为 `skipped`，并已返回原因及计划参数
- **THEN** 查询列表和现有抽屉展示保存的原因，已知原因用中文解释，未知或缺失原因不猜测。没有实际开始记录时用时显示“未执行”；存在有效起止时间时保留实际耗时。跳过记录不得显示为成功查空或零耗时。
- **AND** 已保存参数标为计划参数，预览可沿明确入口打开完整参数；不修改原步骤、参数、返回条数或冻结输入，也不触发新的查询或模型调用。已执行查询继续区分成功零行、有结果、失败和未知。

#### Scenario: An analyst opens the investigation directory
- **WHEN** 有对应页面访问条件的用户在 Spirit Hub 打开调查分析
- **THEN** 侧栏可进入运行目录，目录展示 `analysis-runs` 提供的列表和统计，能沿响应打开指定轮次的步骤、工件和所属告警、事件或案件

#### Scenario: An analyst reloads a database-backed subject
- **WHEN** 用户筛选列表、打开详情或从关联入口返回指定告警、事件或案件
- **THEN** 页面按同一主体身份呈现实际 HTTP 返回的保存字段、关联和历史，并分别表达空列表、未生成、待复核及读取失败

#### Scenario: An analyst submits a diagnosis or Case investigation
- **WHEN** 诊断、建案首轮或后轮请求返回成功受理回执
- **THEN** 页面使用回执中的案件、任务和后续 Run 或结果链接，按实际保存进度更新；重新打开仍能读取同一对象及指定轮次

### Requirement: Incident detail follows the agreed 4173 product structure

SpiritHub 事件详情 SHALL 按 4173 的事件头部和「事件概览、关联分析、成员告警、涉及对象、处理活动」五页签组织。概览 SHALL 分开呈现 ATT&CK 阶段、事件说明/判定、告警时间线与共同线索、关联 Case；成员、对象和活动 SHALL 沿原型表格与分类布局使用现有 HTTP 来源。未供字段、尚未加载、查空和读取失败 MUST 分开；不得复制原型样例值、伪造库存、攻击因果或执行成功。原有身份、材料及 Run 绑定和告警交接合同 SHALL 保持。

#### Scenario: An analyst opens incident detail from the list
- **WHEN** 用户从事件列表/预览打开某事件或直接访问其五页签
- **THEN** 头部、页签及各区沿同一事件 ID；刷新和页签切换保持身份，成员告警及材料链接指向其原身份，关联 Case 读取不创建新 Case

#### Scenario: A detail section lacks a source value or its request fails
- **WHEN** 对应字段未供、列表仍有后续游标或某区请求失败
- **THEN** 页面保持原型的分区和表头并显示对应状态，不以已加载数量冒充总量、不用活动时间补最近更新时间，也不把失败显示成成功空结果

#### Scenario: Detail presentation is validated before live integration
- **WHEN** 使用受控前端响应核验事件详情结构、页签及来源跳转
- **THEN** 结果只记为页面和请求适配验证，不计实际21数据、管理保存、诊断生成或 Case 联合验收通过

#### Scenario: Product alignment is reviewed against the prototype
- **WHEN** 核验8181事件详情与4173的产品对齐
- **THEN** 逐区比较用户内容、字段含义、顺序、主次、入口和交互；仅出现相同页签或标题、类型检查及组件用例通过不构成产品对齐通过，人工指出的内容差异须保留并逐步复验

### Requirement: Incident member activity and detection sources are aggregated for list and detail

事件列表和详情 SHALL 在事件专属derived中返回`active_member_count`、`unknown_status_member_count`和`detection_sources`，分别基于同租户当前事件的全部实际成员统计，不受成员分页影响。活跃 SHALL 仅计告警`new/in_progress`；`completed`不计，`unknown`单独统计。检测源 SHALL 沿告警既有`connector_type ?? source_namespace`取值，去重并稳定排序。原`member_count`和告警交接合同 MUST 保持。

#### Scenario: An incident contains alerts in different handling states
- **WHEN** 读取具有活跃、已关闭或未知状态成员的事件
- **THEN** 列表和详情使用相同聚合，全部数包含所有成员，活跃不包含已关闭或未知，未知数单列；事件状态和模型执行状态不改变成员处理统计

#### Scenario: Members share detection sources or there are no members
- **WHEN** 当前事件成员的检测源重复，或当前事件没有成员
- **THEN** 重复来源只返回一次，没有成员返回实际计数0和空来源数组；不回落到事件主体来源或原型样例

#### Scenario: A frontend receives a response without the new aggregate fields
- **WHEN** 事件响应缺少新字段或返回null
- **THEN** 列表与摘要明确显示未提供，保留已有成员总数，不能将缺值补成0；已供0和空数组与未提供分开

### Requirement: Incident detail reads the adopted diagnosis and latest attempt from saved data

E29 SHALL 在事件详情专属响应中提供可空的 `published_diagnosis` 和 `latest_attempt`。同一只读快照内，已采用诊断 SHALL 从 `latest_diagnosis_id` 指向的同租户、同事件、已完成保存结果读取，并核对来源 Run 的事件和类型。该投影 SHALL 只提供结果和来源 Run 标识、保存摘要、结论及页面使用的待核问题原文。最近尝试 SHALL 独立沿事件诊断 Run 的 `requested_at DESC, id DESC` 读取第一条保存的 Run 状态、交付状态、停止原因和固定链接标识。

#### Scenario: A more recent diagnosis attempt fails after an earlier result is adopted
- **WHEN** 当前采用指针仍指向已完成保存结果，另有更晚的失败 Run
- **THEN** E29 继续返回采用指针对应的保存正文和来源 Run，同时在 `latest_attempt` 返回最近失败的 Run 和其保存状态。8181 概览刷新分别跟随两个来源。

#### Scenario: No adopted diagnosis can be read for the event
- **WHEN** 当前采用指针为空，或指针对应的结果未完成、不可见或来源 Run 归属无法核对
- **THEN** E29 的 `published_diagnosis` 为 `null`，既有采用指针和独立的 `latest_attempt` 如实返回。

#### Scenario: Incident overview and history are opened in their respective views
- **WHEN** 用户进入事件概览或事件摘要，或按需打开诊断历史和指定轮次
- **THEN** 概览及摘要 SHALL 直接使用 E29 保存字段，E27 列表继续使用事件聚合合同。E23、E25 SHALL 保留历史、固定 Run、新鲜度及旧失败原义，告警合同继续沿原响应。

### Requirement: Incident queue grouping is reachable through the platform proxy

SpiritHub SHALL 显式转发调查 HTTP 已有的 `GET /incidents/grouping-summary`，静态汇总路径在事件 UUID 详情路径前匹配，不将 `grouping-summary` 校验为事件 ID。代理 SHALL 保留既有来源/时间条件和完整汇总响应；统计口径由调查读取层负责，不在前端或平台代理按当前列表页重算。原事件详情 UUID 校验、告警交接合同及业务写入路由 MUST 保持。

#### Scenario: An analyst opens the incident queue compression card
- **WHEN** 事件列表读取无条件或带既有来源/时间条件的归并汇总
- **THEN** 平台代理调用同名调查 HTTP 汇总路径并保留参数与响应，不能报事件资源地址无效，也不触发诊断、模型或业务写入

#### Scenario: Grouping has no denominator or its request fails
- **WHEN** 调查 HTTP 返回实际零计数及空压缩率，或汇总读取失败
- **THEN** 真实零和空压缩率沿原合同展示，失败保持读取失败，不补造0或根据已载入事件行数猜测压缩率

### Requirement: Incident list assets and preview use the agreed product structure

SpiritHub事件列表 SHALL 将预览图标放在事件标题右侧，资产和资产标签沿同事件原生资产查询读取，不固定显示未提供。事件摘要 SHALL 按4173真实导入事件的标题/状态、事件概述、事实、解决说明、资产、关联告警和底部动作组织；保留已有事件聚合并明确空态。列表与摘要资产区 MUST 只展示真实资产，不通过额外对象匹配/未匹配合并补入原始主机或IP。原始对象留在涉及对象与关系图功能中；未完整加载的集合不得用当前页或匹配边数冒充资产总数。

#### Scenario: An analyst opens the incident preview from its title row
- **WHEN** 用户点击事件标题右侧预览图标或事件行
- **THEN** 摘要保持该事件身份，概述/判定/优先级使用实际保存字段，未知字段不复制样例；底部先打开事件关联分析页，再提供已有管理入口

#### Scenario: Asset matches or members span more than the preview
- **WHEN** 同一资产有多条对象匹配边，或对象/成员尚有后续页
- **THEN** 库存资产按asset_id去重，资产区预览前五项、成员前四项并可查看全部；只有完整集合的去重数量能称总量，部分集合标明已载入。资产区不得额外读取对象来补齐展示

#### Scenario: An asset read is empty, missing or failed
- **WHEN** 对象/资产读取成功为空、仍在加载、缺供字段或返回失败
- **THEN** 页面分别表达实际状态；失败/未供不得显示0或无资产，原始对象未匹配库存不等于没有涉及对象

#### Scenario: The overview displays the number of involved assets
- **WHEN** 概览沿已有同事件资产查询读取涉及资产
- **THEN** 只有成功且完整的集合 SHALL 展示按asset_id去重的数量，完整空集合显示0；分页未完、缺供或失败保持真实状态，不自动遍历分页，不把对象数或匹配边数当资产总数，保留原资产页入口

### Requirement: Detection-source labels reach incident stage coverage

已提供的检测来源标签 SHALL 经正常入站与材料保存进入既有事件成员聚合，保留源标签与AI映射的不同来源角色。标签传递不得依赖测试样例或新增页面补值。

#### Scenario: A detection source explicitly provides OCSF native tactics
- **WHEN** 正常入站的OCSF Detection Finding在 `finding_info.attacks[].tactic.uid` 或对应技术字段明确提供标签
- **THEN** 通用投影 SHALL 从同一冻结原件传递已提供的标签到既有RawAlert及材料检测标签字段，事件沿既有当前成员聚合展示；既有根标签兼容和类型问题语义保持，不由厂商自由文本或AI推断补造标签，不更改原件或回填历史材料

### Requirement: Incident relationship graph preserves the original product design

事件关联分析 SHALL 沿4173的三栏关系工作区展示圆形类型图标节点、曲线关联、图例、自动/网格布局、类型多选、同类型显示分组、缩放及时间回放。告警、对象和边的选择 SHALL 联动右侧业务上下文，保留已读取事件成员及当前材料的准确来源。共享告警/Case图及公共字段合同 MUST 保持。

#### Scenario: An analyst focuses an alert, object or relationship
- **WHEN** 用户在左栏、画布或关系列表选择一项
- **THEN** 画布和右栏联动到该项及其真实关联，告警按发生时间排序，未知时间置后；筛选或回放移除该项时不能残留其他视图的详情

#### Scenario: The inspector explains a selected address without repeating alerts
- **WHEN** 右侧显示选中的IP或其它材料对象/分组
- **THEN** SHALL 用明确的已选类型与原值说明当前选择，不显示空的对象资料或重复的相关告警列表；保留分组成员、左栏既有高亮及告警/连线来源入口。材料引用关系不得被改写为攻击角色或因果关系

#### Scenario: The analyst groups or filters objects
- **WHEN** 用户切换对象类型或相似节点分组
- **THEN** 分组只折叠同类型节点的显示，保留namespace/type/key精确对象身份、各成员及材料来源边；不得将此显示分组称作已计算相似度或攻击路径

#### Scenario: Only part of an incident graph has loaded
- **WHEN** 成员或对象仍有未载入页、读取失败或缺少发生时间
- **THEN** 页面分别说明已载入范围、读取状态及未知时间，不能以当前画布节点数冒充全量成员或资产总数；失败不显示为真实空图

### Requirement: Case relationship reading preserves authoritative bases and the agreed three-column design

The Case relationship page SHALL read the saved exploration through E69 and, only when no snapshot exists, read E67. A saved snapshot SHALL retain its frozen base, actual expanded relationships and sources. A requested completed baseline SHALL keep its original Run, Result and graph identities. Missing or failed reads SHALL NOT be treated as an empty graph or replaced with another investigation. Member graphs SHALL use only the returned alerts and material-version objects and SHALL NOT infer relationships from sample values or narrative text.

The page SHALL follow the 4173 three-column layout with an alert list, circular-node graph and selected-item inspector. Selection, grouping, layout, zoom and reset SHALL preserve real node/source identities and fit the default visible graph in its container. Source contents SHALL load on demand. The inspector SHALL omit empty object details and duplicate complete alert lists. Read-only migration SHALL keep deferred exploration actions visibly unavailable without calling legacy unsupported endpoints.

#### Scenario: A Case has no completed baseline or saved exploration
- **WHEN** E69 returns no snapshot and E67 returns the member base
- **THEN** the page shows the actual member alerts and material objects with only their proven associations in the three-column view
- **AND** it does not call the legacy objects route or display a read failure as zero relationships

#### Scenario: A saved exploration is reopened after another investigation
- **WHEN** E69 returns a saved snapshot
- **THEN** the page uses its original base, saved expansion sources and supported view state without replacing its Run with the latest investigation

#### Scenario: A selected completed baseline has no readable graph
- **WHEN** E67 returns the selected identity with graph_state unavailable
- **THEN** the page retains that identity and communicates the missing graph without substituting member or other-round content

#### Scenario: A node or relationship source is opened
- **WHEN** an analyst selects a node or relationship and opens its source
- **THEN** the page uses its original alert/material or Run/artifact identity and preserves the chosen graph when returning

### Requirement: Incident diagnosis failures remain understandable and traceable

事件诊断失败 SHALL 用中文说明已知原因，并保留同Run的执行状态、交付状态及原始回执入口；显示修正不得触发重试或改写采用状态。

#### Scenario: The latest incident diagnosis failed its context admission check
- **WHEN** 最近一次诊断尝试返回`model_context_capacity_exceeded`
- **THEN** 页面显示“诊断容量检查未通过”，保留实际失败/交付状态和查看本次诊断入口；不显示已生成诊断、不自动重试，旧Run原因保持可追溯

### Requirement: Case information follows the prototype with authoritative current-scope data

The Case information page SHALL present four linked metrics, a foldable case summary and member preview in the main column, and Case details, ATT&CK coverage and involved objects in the secondary column. It SHALL follow the 4173 page hierarchy and narrow-container layout. The management entry SHALL be named 管理案件. The Case form SHALL omit any deadline. The page SHALL NOT retain the previous five-cell scope block or duplicate standalone classification action as the target design.

Current member statistics SHALL be computed from the same Case and latest material identities. Object counts SHALL deduplicate namespace/type/key. Investigation counts SHALL use the same saved relationship scope as the Case investigation directory without reading each card or revalidating each investigation merely to count. Source tactic coverage SHALL count distinct member alerts per actual detection label. The page SHALL display that coverage as a bar chart, without inferring tactics from categories, AI text or sample values. Missing data and read errors SHALL NOT become zero.

Adopted judgment, formal business verdict, system explanation, saved sources, coverage and input freshness SHALL keep their separate existing meanings. The latest Result SHALL NOT replace the adopted pointer. Source drawers SHALL retain the saved parent Run/task and exact Result/revision/material identity. Independent evidence counts SHALL exclude raw alert materials and source snapshots.

#### Scenario: An analyst reads the Case information overview
- **WHEN** the ordinary authenticated page loads an existing Case
- **THEN** its four metrics and object/tactic previews use authoritative current-scope reads and links retain that Case
- **AND** a partial or unavailable source remains distinguishable from a confirmed empty result

#### Scenario: Current members supply source detection tactics
- **WHEN** current material detection labels are available
- **THEN** each displayed bar represents the actual distinct-alert count for its label, with the counting meaning visible
- **AND** a Case with no recorded labels displays the correct empty state without fabricated stages or nonzero values

#### Scenario: The adopted record contains a system explanation or an original saved source
- **WHEN** the summary renders that record or the analyst opens a source
- **THEN** the system explanation is not labelled a formal judgment and the source uses its original parent and saved version
- **AND** opening, folding or cancelling a drawer does not write business data or start an investigation

#### Scenario: An analyst reads saved reasoning without opening each source drawer
- **WHEN** the Case information summary is expanded and its adopted sources can be read
- **THEN** exact Result sources show their original title and Run link, saved findings, unresolved findings and questions inline, with original states and expandable scope, references, counterevidence and limitations
- **AND** saved empty lists, missing fields, source identity mismatches and read failures remain distinct, while answered questions and impact boundaries remain readable
- **AND** human revision and artifact sources preserve their saved parent identities, source notes and availability; current revisions and latest Results never replace the adopted sources

#### Scenario: A system closing note follows a failed source investigation
- **WHEN** the adopted record is a system-only explanation and its exact saved source Run reports failure
- **THEN** the page states that this source investigation failed without forming a formal conclusion and links the original investigation; detailed stop reasons, error codes and execution receipts are read in the 4177 investigation workbench
- **AND** record scope and freshness remain visible without being presented as effective analytical coverage, and reading never retries the investigation

#### Scenario: Case grading has persisted provenance
- **WHEN** the Case has saved severity or structured risk metadata
- **THEN** the information page shows the current level and its saved provenance separately from an unapplied model opinion, preserves any exact opinion source, and marks missing reason or investigation category fields explicitly
- **AND** management classification, related incident values and prototype fixture values are not substituted for an absent investigation category or grading rationale

### Requirement: 在案件工作台读取本案 War Room

SpiritHub 案件工作台 SHALL 通过原有平台案件读入口转发 `GET /api/v1/socai2/cases/{case_id}/war-room` 至调查业务 HTTP，沿用同案共享投影的字段、比较区间和错误。读取 MUST NOT 发起调查、创建记忆、改动分派或依赖静态导出。

#### Scenario: 工作台切换案件与跟进问题
- **WHEN** 使用者从案件详情查看 War Room 或换到另一宗案件
- **THEN** 系统 SHALL 只显示响应案号一致的当案信息，能从业务进展定位问题，分别回查分派、有效判断、反证、缺口和下一步。当前案无已保存记忆与读取失败分别显示，不能用上个案件补齐

#### Scenario: 交接记录缺失
- **WHEN** 同案响应缺少有效记忆序号、交接索引丢失所指问题或变化，或零序号与实际内容矛盾
- **THEN** 工作台 SHALL 提示调查记录不完整并允许重试。只有明确的零序号、空集合和空统计才显示本案暂无调查记录

#### Scenario: 平台按指定记忆区间查询
- **WHEN** 调用方提供或省略 `sequence` 和 `since_sequence`
- **THEN** 平台 SHALL 保留合法参数及原生错误，调查服务在同一只读快照内校验案号和记忆后返回 WarRoom。未知、重复参数或非法区间须拒绝。相同端点及比较基准的答复应与直接服务一致

#### Scenario: 先查整案进展，再按题追溯
- **WHEN** 分析员打开或刷新案件作战室
- **THEN** 首屏 SHALL 先显示案件已存判断的来源、形成时间、适用性和成员范围，分开呈现同案调查、材料变化、疑点及人工任务。已保存的调查结果只有核对原案与原轮后才能展示其发现。系统说明、未采用结果、已暂停答复和人工反馈 MUST NOT 补作当前判断。无题或单项读取失败时，独立来源仍可查
- **AND** 读页 MUST NOT 生成新的摘要、触发调查或修改任务。问题的区间、答复和分派仍可展开，未确认的输入覆盖不得由时间顺序推断

#### Scenario: 在原题按需对照上次正式答复与本段进展
- **WHEN** 分析员在案件作战室查看上次答复或本段进展
- **THEN** 页面 SHALL 按同案、同题及服务返回的正式答复位置和区间终点查询，按原变化序号回看当时状态。历史答复和历史依据须与当前答复、待核原因及当前依据分开。未决答复与暂停待核须有明确区别
- **AND** 页面 SHALL NOT 将默认区间起点、时间推测、其他问题或失配响应当作上次正式答复。无上次记录或局部查询失败时，既有整案进展与原题仍可读。浏览和返回不改变业务状态

### Requirement: 调查历史中可按 IP 切换显示原轮关系

案件调查历史的原轮关系图 SHALL 仅在同案同一轮的当前图内，按已筛选的观察节点和同一来源及网络范围折叠可规范化的明确 IP。显示分组 MUST NOT 改写原对象、告警、引用、已保存布局或推断主机身份、添加关系。

#### Scenario: 在同一来源范围重复看到同一对 IP
- **WHEN** 已保存的多条关系的两端、方向、类型、强度、来源范围及证据角色分别一致
- **THEN** 画布 SHALL 显示重复节点与关系的原始数量及单位，选择后可逐项查原告警和引用，并可恢复原图

#### Scenario: 区分原始身份与不同关系
- **WHEN** 存在不同材料、网络范围、未知地址、非 IP 对象、不同角色、反向关系或同址两端
- **THEN** 页面 SHALL 隔离不同范围及不明确的对象，保留角色、方向、关系类型、强度与自环。调整筛选后只按可见原项计数。其他共享图入口保持原行为

### Requirement: 在案件关系图按原题查看已有记忆

SpiritHub SHALL 在既有案件关系图提供查依据、看关系、看变化、找线索四个入口。War Room SHALL 可直接打开指定原题，区分基础调查题干、登记命题与正式答复。只读浏览 MUST NOT 新增问题、写入业务变化、发起模型调用或自动纳入候选。

#### Scenario: 查阅题答的来源和变化
- **WHEN** 分析员从案件关系图或 War Room 选择本案中的题目
- **THEN** 页面 SHALL 标明记忆位置，按该版题答列出支持与反证的字段路径、角色和材料版本。待复核题不使用已暂停的引用。题号缺失时不可将其他题的答复显示在该题下。变化按本案归属定位受影响题并分开显示改派

#### Scenario: 保留底图和主动查询候选
- **WHEN** 打开原案件关系图、指定原调查轮次或主动进入找线索
- **THEN** 页面 SHALL 保留已有底图和旧轮次直链。候选读取使用独立的查询范围，保留匹配来源并区分无候选与调用失败。案外匹配不可视为本案正式依据

### Requirement: 以本机真实服务提供常驻案件工作台

本机产品入口 SHALL 使用固定配置、真实平台认证、同源 API 与本地调查服务及原有业务库。产品页面 MUST NOT 依赖临时演练令牌、测试鉴权、合成快照、会话进程或 4177 静态页提供案件数据。

#### Scenario: 从固定入口查阅调查
- **WHEN** 本机分析员登录并打开有权读取的案件详情、War Room 和案件关系图
- **THEN** 页面 SHALL 按同案通过平台和调查服务查询原有数据。空记录、未授权、服务异常须区分，关闭浏览器后服务仍可用。未登录不可读案件，业务服务及凭据不能直接暴露给前端

#### Scenario: 只读站点没有上游个人令牌
- **WHEN** 平台显式开启受信 GET，未设置受信全请求来源，用户的本机私有映射只有真实用户和租户绑定
- **THEN** 平台 SHALL 校验实际登录与身份映射后才能执行受信 GET，缺少令牌的其他转发须在发往上游前拒绝。非受信模式与全请求受信模式不得误用此类无令牌映射

### Requirement: 事件最终判断触发建议并保存具体操作

告警与事件的完整或部分建议 SHALL 同步保存按建议顺序排列的具体操作，绑定版本、目标、范围和受信参数，供后续响应模块按能力选择。用户页面 SHALL 展示业务描述、条件和验证，隐藏技术参数和内部标识。暂不干预只能保留人工复核条件。当前阶段不得自动执行。

#### Scenario: 多组成员只形成一份事件级建议

- **WHEN** 事件经分组处理后发布最终诊断
- **THEN** 只为最终采用版本登记一次独立任务，分组中间结果不生成建议。操作不得超出原版成员和证据范围

#### Scenario: 响应模块读回同一版本的操作

- **WHEN** 内部消费者按事件或告警及任务获取建议对应操作
- **THEN** 只有当前匹配的已完成任务可返回受信操作参数。普通详情不展示参数或内部字段路径，过期或不匹配操作不得作为当前操作返回

### Requirement: 案件按已采用判断生成建议

系统 SHALL 在案件正式采用新判断后独立生成该版本的建议并按项保存具体操作。资料页 SHALL 仅呈现业务描述和必要条件，不展示内部操作定义或触发执行。

#### Scenario: 采用模型结果后再人工改判

- **WHEN** 案件采用一轮有效结果，之后形成新人工判断
- **THEN** 两个判断分别关联唯一建议任务。当前页只展示新判断的建议，旧版按原判断查询，后台只允许读取仍有效的当前操作

#### Scenario: 仅有草稿或未采用结果

- **WHEN** 新轮尚未采用或页面仅回看资料
- **THEN** 不得为它生成建议或借用其他轮次的建议

### Requirement: 事件建议单列并精简阅读

事件详情 SHALL 在独立的响应建议页签呈现建议，事件概览不重复展示建议。三层建议默认 SHALL 简短展示具体行动和时机。

#### Scenario: 按需查看依据

- **WHEN** 分析员从概览切到响应建议并展开某一项
- **THEN** 保留业务顺序，展开后可读依据、风险和验证条件。不得改变操作关联或触发新生成

### Requirement: 调查员按任务使用单排案件导航

案件详情 SHALL 依次提供概览、时间线、攻击链路、告警与证据、问题与协作、调查报告、调查记录。处理记录从页头进入。原有定位地址必须可查，切换入口不得串用任务类型、案件、轮次、结果或版本。

#### Scenario: 进入报告后查调查过程
- **WHEN** 从案件页进入报告或打开既有固定结果链接
- **THEN** 报告为一级入口，保留固定结果与原版依据。无唯一可核验来源时提供按轮次选择，不能代选最新报告。调查记录位于报告之后，可单独查各轮状态和过程

#### Scenario: 调查和操作穿插在告警之间
- **WHEN** 案件含告警、关联事件、调查、人工反馈与处理操作
- **THEN** 时间线只展示成员告警和关联事件，未知时间单列。缺资料或读取未完成时不能声称完整。调查记录和页头处理记录仍可分别查阅

#### Scenario: 多条活动在图上交叉或来源有限
- **WHEN** 链路包含同会话、父子进程、独立活动和告警线索
- **THEN** 按结构化类型选通用图标，动作文字可读。仅使用同版关系及端点，区分无方向和有方向关系。交叉不创建节点或关系，点选可核对直接联系及原有复核依据。缺少关系时不从时间、标题、共同对象或模型判断推断

#### Scenario: 由协作问题跟进人工任务
- **WHEN** 用户查看当前判断、响应建议并进入问题与协作
- **THEN** 默认打开 War Room，题下可查相应任务与反馈，独立任务可单独访问。建议、提问和委托保持独立身份，浏览不得触发业务写入

#### Scenario: 案件协作和查阅操作时保留上下文
- **WHEN** 在 War Room 办理任务或查阅案件评论与附件，或在任意栏目点页头处理记录
- **THEN** 任务、讨论和附件在协作页可见。查看操作明细不替换当前栏目，关闭保留原位置。已保存的深链接能核对原目标，点主导航可回到对应栏目起点

#### Scenario: 从时间线核对成员的原始依据
- **WHEN** 调查员在时间线查看告警并选择本案成员
- **THEN** 只取有读取权限和身份匹配的材料事实。案件内可一起查成员、对象和证据，未提取对象的已登记证据仍可查。没有关联键时不推断归属，跨成员证据不缩成单成员独有依据

#### Scenario: 按对象检查告警原件和证据目录
- **WHEN** 自动登记已冻结告警原件且该版本存在对象记录
- **THEN** 每份原件仍只计一次。按租户、告警及材料版本登记真实对象键并去重，达到目录条目上限时明确提示未全部登记。原件出现对象不产生风险判断或威胁归属
- **AND** 对象页按明确的材料和对象键展示关联，原件可从相同成员和版本的来源查阅，缺少对象键时不推断判定。未读完材料前不将其他条目标为无关联

#### Scenario: 从案件详情查看证据与操作
- **WHEN** 有编辑权限的调查员查看告警与证据或进入 War Room
- **THEN** 案件内只浏览证据目录和来源，保留按对象与按调查切换，不提供手工发布证据索引或上传索引文件的入口。案件页头及 War Room 标题旁的操作采用一致的按钮高度、字号和图标尺寸，窄屏收起文字后仍可识别操作

#### Scenario: 同案的管理与审核对象
- **WHEN** 用户从列表或任意案件页签管理同一案件
- **THEN** 管理表单按可办理条件提供相同的资料、分类和结案或重开操作。状态和负责人摘要不另开编辑入口。正式判断、问题答复和攻击链复核各在原对象办理，不能互相完成或新增通用审核

#### Scenario: 案件管理不再设置办理期限
- **WHEN** 调查员查看案件列表、卷宗或概览，或通过「管理案件」修改分类
- **THEN** 页面不提供案件截止时间、到期提醒或相应的导出选项。列表使用业务更新时间，分类保存只提交分类、版本、操作标识及来源说明。冲突后重读版本并保留编辑草稿。任务期限独立管理

#### Scenario: 登记问题、跟进和委托
- **WHEN** 用户想请他人核对一项事实或提出新的调查问题
- **THEN** War Room 统一承接新问题，追问保留原题。问题跟进人与受托执行人分别处理，只有明确发起调查才提交该题调查任务。原题、原链路与任务链接可返回来源，允许独立任务，浏览或打开表单不写入业务数据

#### Scenario: 接手一条调查问题和多项委托
- **WHEN** 调查员进入 War Room 并查看本人负责或受托的事项
- **THEN** 可以从进展摘要找到需跟进问题，在同一问题核对跟进人、任务执行人、原版反馈和当前答复。任务完成不自动解决问题或改变整案判断。旧版反馈不计入当前版进度，缺失与读取失败不解释成零。未关联任务仍可办理，案件讨论与附件保持全案范围

#### Scenario: 从概览补充说明、从报告查阶段稿
- **WHEN** 调查员补充判断说明或查阅已保存的调查资料
- **THEN** 说明归属指定整案判断版本，在概览办理并可追溯。调查记录可回看调查发现，报告页提供独立的阶段稿入口。查阅操作不改已选结果和已采用版本

### Requirement: 案件建议与链路对照同一活动的时间

案件工作台 SHALL 在活动时间可确定时标明显示时区，按同一轮次将建议与原版链路联系起来。新建议区分原始发生时刻和后续办理时机。

#### Scenario: 有来源偏移的活动跨日
- **WHEN** 案件材料的活动时间带有时区偏移或已知毫秒单位
- **THEN** 原版链路按工作台北京时间显示，可核对同一时刻的 UTC。新建议按有时区的记录定位活动，办理时机不以历史发生时间替代
- **AND** 未知单位、时区或时间有冲突时不得猜测。未标时区的历史原答不得改写

#### Scenario: 从固定案件建议查看本轮活动
- **WHEN** 用户展开已绑定轮次和结果的案件建议依据
- **THEN** 可进入该轮原版链路，保留固定历史语义。没有唯一轮次和结果不显示此入口。需要重评的直接引用另行定位对应复核项

### Requirement: 中断的全案调查保留历史入口

案件工作台 SHALL 允许在没有采用判断时查看同案的调查历史。执行结果未知时，页面 SHALL 区分中断的记录和可以复核的已发布链路。

#### Scenario: 一个未完成的全案调查，没有其他已采用判断
- **WHEN** 用户查看当前攻击链路
- **THEN** 提示尚无采用判断并可打开同案调查历史，不自动代选轮次。仅已完成的全案调查可在链路选择器中切换

#### Scenario: 回看执行回执不确定且无正式结果的全案调查
- **WHEN** 调查详情返回执行结果未知并有执行回执不确定的原因
- **THEN** 使用可读说明呈现原因一次。保留独立交接正文和交付状态，不显示本轮原版入口，不生成或补发调查、复核及建议

### Requirement: 全案报告区分调查时的提议与采用后建议，并定位原版活动

全案报告 SHALL 保留调查当时的原始提议和证据。采用后建议的入口 SHALL 绑定可验证的同案、结果、轮次和采用判断。保存的时间摘要 SHALL 只指向该报告原版的对应活动。

#### Scenario: 报告提议与独立建议不同
- **WHEN** 分析员打开一份已有采用判断的全案报告
- **THEN** 调查当时的提议使用描述性文字，保留已有复核入口。采用后建议独立链接到固定来源，无法核实匹配不得跳到其他版本。报告读取不得触发生成或执行

#### Scenario: 案件内查阅曾经提出的响应计划
- **WHEN** 用户在案件内查阅含有原提议的调查报告
- **THEN** 可按原提议及读取条件查看已有关联审阅与执行记录，不在案件内提供计划导入、审批或执行。独立工作台的计划操作仍有各自的入口，案件流程不增加审核步骤

#### Scenario: 从已复核案件的旧报告回到单项依据
- **WHEN** 报告保留了原版链路引用及明确的活动标识
- **THEN** 从时间摘要定位只读原版的对应活动，不能代换为最新复核版。缺少或冲突的引用不得猜测，保留报告原件和下载能力

#### Scenario: 同一调查轮次保留多份结果
- **WHEN** 选中的全案结果没有可核对的报告正文引用
- **THEN** 不得把另一结果的报告当成本次报告。显式绑定的结构化原件可以查阅。保存回执不作为未完成事项

### Requirement: 案情优先展示判断与调查报告

案情页 SHALL 优先展示已有的案件判断和可用的调查结果，保留人工确认和查阅计划的能力。

#### Scenario: 已执行或已有结论

- **WHEN** 案件已经有当前判断或确认轮次报告
- **THEN** 当前判断先于调查计划明细，报告中的判断、结论、影响与缺口先于任务标识、计划问题和逐条观察
- **AND** 计划明细可展开，部分交付保留缺口，已有人工判断不因显示某轮结果而改变

#### Scenario: 计划待确认

- **WHEN** 主动案当前计划需要人工确认
- **THEN** 默认展示计划与核对入口，确认动作仍受现有范围、版本、任务和可操作状态约束

### Requirement: 事件建议与调查状态的实际读取

系统 SHALL 在保留原有证据核对、权限和查询语义的前提下，支持仅对本机调查 HTTP 的 PostgreSQL 连接设置 JIT 策略。案件界面 SHALL 区分待准备、执行、交付和人工采用。

#### Scenario: 打开安全事件响应

- **WHEN** 读事件当前建议、诊断目录或指定轮次
- **THEN** 调查服务按当前连接配置核对原始资料后返回已存状态，不在读取中启动模型或处置，未指定配置的部署沿用数据库默认值

#### Scenario: 主动调查已结束

- **WHEN** 确认轮任务已结束，报告部分交付且没有采用记录
- **THEN** 页面不再使用准备中的刷新提示，保留缺口和未采用说明，允许办理时人工判断按钮图标和文字保持同行
