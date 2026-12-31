# 21 告警归并和调查运行配置

适用本轮已装迁移 161 与平台 0095 的原生服务。安装包包含配置组装函数。站点需提供现用策略、投递路由、湖来源与受控知识配置。示例文件不能代替来源登记。部署回执见 [21 功能接通](../../docs/operations/evidence/flow-enable-21-20261230-01/README.md)。

## 配置与发布顺序

1. 核对调查 HTTP 专用办理人、调查租户、调度器租户和平台调查绑定。在原租户下为平台规则投递登记独立接入连接器，核对接收路由使用的连接器 ID 与租户。保留原平台账户、原投影租户和其他来源。检查生产者与消费者的 Kafka 集群 ID 及目标主题。
2. 从现用文件生成归并策略。调用 [flow_membership.bind](flow_membership.py)，依次传入已解析的现有成员配置、[活动规则](flow-membership.json)、平台投递路由、湖选取和接收配置。将结果交给 Fusion 的 `MembershipPolicy.model_validate_json` 校验。遇已有同域但字段不一致要核对来源合同。HTTP、调度器、Fusion 和湖接收进程的 `SOCAI2_MEMBERSHIP_CONFIG_FILE` 选择同一份输出。保留其他域、接收窗口、迟到容差和容量。
3. 用 [flow_query_policy.upgrade](flow_query_policy.py) 对各角色当前运行 TOML 分别升级，参考 [调查策略](../local-investigation/investigation-policy.toml)。为已接入的四路背景和两次后续取证，抬升 `case.max_tool_calls` 至至少 6，`alert_basic.max_tool_calls` 至至少 4，`incident_diagnosis.max_tool_calls` 及 `incident_diagnosis.max_rows_per_query` 至至少 1。挂到各自 `SOCAI2_INVESTIGATION_POLICY`，用 `active_policy()` 核对。各角色的模型、事件综合、超时及原有更高额度保留原选择。
4. HTTP 与调度器显式设置 `SOCAI2_SOURCE_KNOWLEDGE_ENABLED`、`SOCAI2_KNOWLEDGE_PROFILE`，只读挂载对应配置和配置指定的向量服务密钥文件。两端均要能调用嵌入服务与已有索引。用 `knowledge_config.load()` 和 `Vectors.check()` 验证。经验发布还需核对实际写入会话的文档写权。仅挂到调度器不能完成审核发布。
5. 用 [flow_history.enable](flow_history.py) 输入记忆文件及已核对的知识文件原始字节。输出分别供调度器的 `SOCAI2_INVESTIGATION_MEMORY_PROFILE` 和调度器、HTTP 的 `SOCAI2_INVESTIGATION_HISTORY_PROFILE` 读取。文档模式可指向同一份知识文件，按历史用途过滤并排除本案。保持指纹和原同步策略，不设置引用模式专用的 manifest 和 schedule。读历史不自动发布人工经验。
6. HTTP 和调度器通过 `SOCAI2_ASSET_LOCAL_PROFILE` 指定 [本地漏洞时效](../local-investigation/asset-local-policy.json)。本地清单中的 `metadata.source_namespace` 必须实际匹配观察域，来源、外部标识、版本和有效时段可核。独立本地引用不生成平台链接。对接外部清单须提供 [资产平台配置](asset-platform.example.toml) 的真实来源与组织映射，未登记资产另需合格扫描范围，禁止用猜测的来源、IP 或组织代填。
7. 先检查新实例的实际挂载和加载结果，保留前版。接收服务和调查可用后再切换平台生产者。页面目录从当前 Nginx 的有效 `root` 核定，回读页面和实际引用的主脚本、经验及建议脚本。避免在准备探针中启用消费者。

## 平台投递和回执

投放前先用同一批候选逐条检查两条路径。平台规则能够生成告警时，湖侧仍可能因为缺少来源标题而阻塞。模拟普通活动时核对 `is_alert` 的真实语义。确需同时验证湖告警时，应提供符合当前来源约定的完整投影。若 `adapt_alert` 返回 `source_title_missing`，先修正合成输入再投放。已入站数据按原回执处理，不改写历史正文。见[本次合成批验证](../../docs/operations/evidence/module-contracts-21-20261231-01/README.md)。

平台 projector 读取 `SPIRITHUB_DETECTION_DELIVERY` 的 JSON。其字段为 `tenant_id`、`source`、`connector_type`、`connector_id`、`topic`、`timeout_seconds` 和 `poll_seconds`。租户必须等于选定的调查目标。若调查专用绑定和平台旧账户租户不同，显式配置 `SPIRITHUB_DETECTION_INVESTIGATION_TENANT_ID` 为已经核对过的调查租户，原 `SPIRITHUB_SOC_TENANT_ID` 仍负责平台投影。未单选时沿用原一致性约束。

新命中在投影事务中写投递表。发送确认后状态是 `sent`。核对 Fusion 接收时在受控环境为现有 `spirithub.detections.receipts` 命令注入 `SPIRITHUB_DETECTION_RECEIPTS_DATABASE_URL`，使用只读连接，按投递 ID 调用。命令核对同源、连接器、告警身份、告警版本与投递回执，确认后写 `consumed`。结果未知时先读回，不盲重发。当前未安装常驻回执对账作业。

## 直接验收

- 从标准活动主题投放前，同时检查平台规则和湖接收。带有 `is_alert=true` 的活动还可能成为原生湖告警候选。先用原生 `select_alert` 与 `adapt_alert` 对照站点投影规则核对来源标题和严重性。缺项先修正投放材料或改用隔离环境。已有不完整记录须保留原文、选取决定和接收尝试，不能用默认标题、改写历史或绕过队首来通过验证。
- 同一触发事件上的多个平台规则在无冲突且可接收时归入同一事件。不同触发事件共享地址仍分开。OCSF 接入沿用来源合同内的强活动规则。每个告警一次首次分诊，每个新事件一次首诊，重投不重新选事件。新规则仅影响后续来件。
- 先核对投递 ID 与回执的告警 ID，再检查触发活动和实际成员。不能按连接器全量计数代替本批核对。升案前读回同一事件最新版本。请求已发但结果未知时，按原操作键和实际结果恢复。
- 在 `knowledge_queries` 和执行步骤核实按需检索。无需求、命中、查空、无法查询应分别记录。经验审核按每条 `selectable_conditions_available` 和 `selectable_conditions` 区分配置缺失与确无选项，兼容旧响应缺字段。
- 独立响应建议 GET 按 `source_state`、`state`、`error_code` 和 `review_hint` 展示。没有正式分诊或诊断且本次调用未交付可用判断时，当前查询可同时返回 `missing`、`not_generated` 和 `review_hint`。程序复核提示不构成模型建议和处置，不追加任务。具体见[响应建议](../../docs/integration/response-advice.md)。
