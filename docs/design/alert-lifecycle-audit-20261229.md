# socai2 告警到案件的独立静态审计

2026-12-29 · 对应[当前处理流程](alert-lifecycle-20261229.md)。审计对象为本机 `codex/case-workspace-advice` 工作树，含 `4c2b0e1c5` 之后已有改动。范围为接收、归并、分诊、诊断、案件、知识、记忆和人工的衔接。未修改业务代码，未读取业务样本，未运行服务、测试、数据库或真实模型。下列为源码可以推导的条件和已有保护，发生频率、运行影响及现场开关未验证。

**结论**　主路径可追到业务结果与历史读回。暂不能判定代码和业务均无问题。优先核实材料版本、证据归属、自动更新与当前判断之间的差异。这三件事会直接影响调查人员看到的攻击链。

## 一　结果是否属于当前材料和当前对象

### 1. 事件普通诊断可能在换版后仍被判有效，手动检查也可能跳过

- 条件为通用 Fusion 保留同一告警身份、材料换版、成员不变、新旧均无可用分诊且反馈相同，I 走普通 `recently_linked` 单次诊断。不可变湖入口的同 UID 冲突会被挡住。
- [优先级选择](../../services/api/app/socai2/incident_priority.py#L159)在成员未超限时返回普通策略。[I 变更摘要](../../services/api/app/socai2/incident_inputs.py#L80)只在活动优先级选择中带材料身份。[保存比较](../../services/api/app/socai2/stage_inputs.py#L16)优先看摘要。[发布](../../services/api/app/socai2/stage_results.py#L304)和[读回](../../services/api/app/socai2/stage_inputs.py#L86)可能都未识别新材料。分批综合有额外核对，[Case 取得 I](../../services/api/app/socai2/case_incident_material.py#L39)也有按策略核对版本的分支，不能泛化到全部模式。
- [Case 普通摘要](../../services/api/app/socai2/case_update_inputs.py#L53)的成员项也可能只有空分诊和空反馈。若适用诊断、委托反馈等同样未变且无原题首查，普通手动 `check` 可以跳过。[准入选择](../../services/api/app/socai2/analysis_dispatch_store.py#L134)仅将活动判定用于周期检查。已启用活动策略的周期任务有另一条检测路径，`rerun` 不受无变化判重约束。
- **直接复核**　固定成员、先无分诊再更正原件。分别核旧 I 的有效性、手动检查、周期检查、显式重跑与 Case 对旧 I 的取用。对照同版重放。预期同版不新增分析，已变更材料可定位到失效原因。

### 2. 同材料约束在人工反馈和同对象历史上不一致

- [反馈写入](../../services/api/app/socai2/subject_management.py#L76)绑定当时的材料，换版后指针可以留在旧版。[I 来源查询](../../services/api/app/socai2/stage_inputs.py#L63)按反馈指针取值，[大模型输入](../../services/api/app/socai2/incident_model_boundary.py#L121)只为分诊应用可用性判断。旧版反馈仍可能以成员人工陈述进入新版事件分析。
- [历史告警查询](../../services/api/app/socai2/baseline_enrichment_sources.py#L125)按最新材料找对象，但按两个最新指针取分诊和反馈，未同步限制判断对应的材料。若对象已纠正，另一告警查新对象时可能带回旧对象上的判断。A 和 Case 的历史背景都要复核。
- [C1](../../services/api/app/socai2/baseline_context.py#L291)对跨版反馈记录限制，而[Case 判变](../../services/api/app/socai2/case_update_inputs.py#L55)只把同版反馈纳入摘要。应分别追踪原件保留、模型可见和可当作当前证据的范围。
- **直接复核**　同身份换对象，保留旧分诊和旧反馈。分别读 I 最终模型输入、A 的历史结果、C2 与 C3。预期可追旧版，当前观察与旧判断不得错配。

### 3. 其他告警的历史人工反馈可能独自支撑本警判断

- 即使没有换版，[单警背景查询](../../services/api/app/socai2/alert_basic_executor.py#L206)也可带入同对象其他告警的人工意见。[来源映射](../../services/api/app/socai2/alert_basic_contract.py#L225)把它标为 `human_statement`。
- [输出约束](../../services/api/app/socai2/alert_output_adapter.py#L30)、[技术映射](../../services/api/app/socai2/alert_attck.py#L77)和[保存校验](../../services/api/app/socai2/stage_results.py#L281)主要验证角色、路径和来源合法性，未区分该反馈究竟说明哪个告警的行为。由此存在仅凭其他告警陈述通过当前映射校验的通路。提示文字要求依据本轮行为，程序约束仍有缺口。
- **直接复核**　只引用另一告警的反馈，尝试提交本警确定性结论及 ATT&CK 映射。预期映射不发布，确定性结论要求补足本警依据或转待核。另验本警当前有效的人工反馈与原始观察仍可正常使用。

### 4. 共享经验卡有效，不代表其中每个判断都有效

- 典型条件为材料更正后仍保留原分诊，随后添加同新材料的人工反馈，并且另行导入、建索引、被共享知识路径实际召回。普通反馈保存本身不会立即完成这一串动作。
- [构卡](../../services/api/app/socai2/knowledge_history.py#L40)逐项记录可用性，但允许保留两种判断。[共享检索](../../services/api/app/socai2/knowledge_source.py#L153)把二者提升为独立字段。[普通 Case 输入](../../services/api/app/socai2/case_model_boundary.py#L142)与[字段省略规则](../../services/api/app/socai2/case-input-v1.json#L1703)可能留下两项判断而移除适用性提示。[题级历史](../../services/api/app/socai2/investigation_context_history.py#L67)已有逐项筛选可供对照。
- **直接复核**　旧分诊加新反馈、新分诊加旧反馈分别经过普通 C3 和题级取材，核最终请求和来源映射。旧项可供后台追溯，当前参考只能放行可用项。

### 5. 材料更正时间与调查窗口可能使用不同的时钟

[持久化](../../services/fusion/app/services/socai2_sink.py#L131)保留首次告警主记录。[活动比较](../../services/api/app/socai2/investigation_activity.py#L121)读取当前材料的时间，允许补充、移动和撤销。[C1 查询窗口](../../services/api/app/socai2/case_execution_input.py#L34)与[缺少行为时的告警线索时间](../../services/api/app/socai2/case_attack_chain.py#L458)仍可来自原主记录。更正后可能按新时间判变，却查询了旧窗口。此问题不涵盖所有带原始时间的行为节点。

**直接复核**　分别更正、补齐、撤销发生时间，核活动快照、查询参数和链路线索。缺时应明确未知，旧 Run 应保留原时间。要保留既有告警展示字段语义，优先在内部另行定义冻结材料的有效发生时间。

### 6. 湖内可见的文件哈希可能没有进入情报查询

[湖解析](../../services/fusion/app/services/lake_ingress.py#L316)可以留下文件哈希。[湖接收字段](../../services/fusion/app/services/lake_alert_receiver.py#L64)未开放 `file_hash` 投影。[对象索引](../../services/fusion/app/services/socai2_projection.py#L119)依赖该字段并查原件算法，补充投影未覆盖文件哈希。[情报选择](../../services/api/app/socai2/baseline_enrichment_sources.py#L40)依赖有效对象和算法。因此原件保留哈希也可能没有对应查询，不能读成“情报未命中”。

**直接复核**　检查带明确算法和缺少算法的原生结构，依次核原件、材料、对象、查询选择及回执，不按字符串长度猜算法。

## 二　更新和接收边界

| 发现 | 触发条件、已有保护与后果 | 最小验证 |
|---|---|---|
| 7. 当前判断已过期，周期检查却没有新工作 | [时效函数](../../services/api/migrations/125_socai2_baseline_input_freshness.sql#L23)比较实际版本身份。[案件触发](../../services/api/app/socai2/investigation_activity_trigger.py#L129)过滤晚到 A 和仅换 ID 的诊断。原采用判断可保留，[当前链路](../../services/api/app/socai2/case_attack_store.py#L299)经[来源校验](../../services/api/app/socai2/response_advice_sources.py#L278)可能提示过期，历史轮仍可查。这是两条策略衔接的业务空档 | 先采用，后到 A 或同内容新版 I。核当前判断、过期原因、历史链和下次扫描。区分需要补查、仅版本变化和已排队 |
| 8. 已解决事件在归并窗口内仍可能收新成员 | [Redis 归并](../../services/fusion/app/services/correlator.py#L52)和[成员写入](../../services/fusion/app/services/socai2_sink.py#L153)不查看事件处理状态。若索引仍有效，新警可能留在已解决事件。周期诊断跳过已关闭主体，开放 Case 的接收检查另行执行 | 关闭事件后在索引有效期内到一条同键新警，分别看事件列表、处理状态、I、现有在办案接收。需明确产品希望新开事件还是提示重新办理 |
| 9. 归并可能过宽或分裂 | [归并键](../../services/fusion/app/models/alert.py#L161)优先源 IP 和首个上游战术。共享出口、同战术下的不同对象可能合并，同一活动跨战术可能分开。窗口按索引建立计时，乱序或晚到可落不同组 | 对照相同源不同目标、同主机不同战术、无对象和窗口边界。检查真实归并依据，不能据同事件画传播边 |
| 10. 并行写者可能分叉或丢失摘要增量 | [归并器](../../services/fusion/app/services/correlator.py#L41)分开读取和写入 Redis。多个写者共用归并键时可能各建事件或互相覆盖摘要。同范围[湖队列锁](../../services/fusion/app/services/lake_alert_delivery.py#L124)已降低该范围风险，不能泛化为单范围必现 | 若部署确有同键并行写者，定向核两条不同告警的事件 ID、成员表及摘要数量 |
| 11. 单个异常事件可能拖住后续检查 | [事件扫描](../../services/api/app/socai2/analysis_incident_executor.py#L124)按到期顺序处理，部分异常向外抛出，事务中的下次检查时间也回滚。首项持续失败时后项可能反复延迟。对照 [Case 扫描](../../services/api/app/socai2/case_update_scanner.py#L113)分步提交方式 | 先判断异常种类和事务边界，再核后一个到期主体是否得到检查。不把依赖整体不可用误判为单条故障 |
| 12. 湖投递可能在登记新警前因范围过大停止 | [湖扫描](../../services/fusion/app/services/lake_alert_delivery.py#L85)按租户、来源和映射版本对范围内记录去重后统计，曾投递和非告警也占上限。[投递顺序](../../services/fusion/app/services/lake_alert_delivery.py#L228)先扫再登记再处理队首。超限是显式保护，不能据此认定丢失消息 | 用[现有读取限制测试](../../services/fusion/tests/test_lake_delivery_read_limits.py#L66)核边界，另看实际范围是否具备持续前进条件。避免以清库或简单提高上限替代设计 |
| 13. 可选原平台知识管理按标题删除 | 仅当接入[原平台知识接口](../../services/api/app/api/v1/endpoints/knowledge_base.py#L353)才涉及。分片 ID 先查标题，再按租户和标题删全部分片。同租户独立同名文档可能一并受影响。残留向量命中缺失原件会导致[共享知识查询失败](../../services/api/app/socai2/knowledge_source.py#L129) | 后续只在隔离条件核同标题不同文档、文档版本和索引失效。独立调查 HTTP 未发现直接挂载此管理入口，不能宣称现场已发生 |

## 三　分步验收建议

1. **先验完整主路径。** 新告警新事件 → A、I 独立完成，交换完成次序 → 新成员进原事件 → 人工选整事件升案 → C1 到 C6 → 当前判断和历史读回。逐项比对成员、材料、引用、任务、轮次、交付和采用关系。并列只选单警的分支。
2. **再验更正与反馈。** 同版重放、不可变入口冲突、通用换版、跨版反馈、A 晚到、I 仅换 ID、手动与周期检查。核对旧判断哪里失效、下一轮是否真的执行、是否提示原因。
3. **再验人工与记忆。** 开题、委托反馈、更正、撤回、候选确认、受影响原题回到待复核。核同对象历史、经验卡及其他 Case 的人工判断不能冒充本案直证。
4. **最后验链路和结案。** 无关系证据时允许独立活动。仅同会话无箭头。节点排除后关联边失效，原报告不改。核结案、重开与新成员到达的交互。

以上均为后续验证项，本次没有完成运行验收。优先级先按错误采用和错误归因，再按业务停滞及可见性，最后按实际启用的可选集成安排。
